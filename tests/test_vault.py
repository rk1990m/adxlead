"""Upload vault: only allowed file types, real content checks, quarantine, virus scan, nothing harmful gets in."""
import io
import zipfile

import pytest
from werkzeug.datastructures import FileStorage

from salesagent import db, vault
from test_api import Api, client  # noqa: F401  (fixture)


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_CLAMAV", "off")
    return db.connect(str(tmp_path / "v.db"))


def up(data, name):
    return FileStorage(stream=io.BytesIO(data), filename=name)


def xlsx(extra=None, types=b'<Types><Default Extension="xml" ContentType="application/xml"/></Types>'):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("xl/workbook.xml", "<workbook/>")
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return buf.getvalue()


def test_clean_csv_passes_and_is_logged_and_quarantine_is_emptied(conn):
    data, name = vault.receive(conn, up(b"company,website\nAcme,acme.com\n", "../../etc/leads.csv"), "leads_csv")
    assert data.startswith(b"company") and name == "leads.csv"
    row = conn.execute("SELECT status, purpose, sha256 FROM vault_files").fetchone()
    assert row["status"] == "clean" and row["purpose"] == "leads_csv" and len(row["sha256"]) == 64
    assert list(vault.vault_dir(conn).iterdir()) == []


@pytest.mark.parametrize("name,purpose", [("run.exe", "leads_csv"), ("list.xlsx", "leads_csv"), ("prices.xlsm", "price_list"),
                                          ("prices.txt", "price_list"), ("page.html", "price_list"), ("noext", "leads_csv")])
def test_only_allowed_types_per_purpose(conn, name, purpose):
    with pytest.raises(vault.Rejected):
        vault.receive(conn, up(b"a,b\n1,2\n", name), purpose)


@pytest.mark.parametrize("data", [b"MZ\x90\x00 fake exe", b"\x7fELF binary", b"%PDF-1.7", b"PK\x03\x04zip",
                                  b"<!DOCTYPE html><script>x</script>", b"#!/bin/sh\nrm -rf /", b"a,b\x00\x01\x02"])
def test_a_renamed_binary_or_page_is_not_a_csv(conn, data):
    with pytest.raises(vault.Rejected):
        vault.receive(conn, up(data, "leads.csv"), "leads_csv")


def test_eicar_virus_signature_is_blocked_owner_alerted_and_hash_remembered(conn):
    alerts = []
    bad = b"company\n" + vault.EICAR + b"\n"
    with pytest.raises(vault.Rejected) as e:
        vault.receive(conn, up(bad, "leads.csv"), "leads_csv", "a@b.example", lambda *a: alerts.append(a))
    assert e.value.malware and alerts and "blocked" in alerts[0][0]
    with pytest.raises(vault.Rejected, match="refused before"):
        vault.receive(conn, up(bad, "again.csv"), "leads_csv")
    assert list(vault.vault_dir(conn).iterdir()) == []


def test_size_cap(conn):
    with pytest.raises(vault.Rejected, match="under 2 MB"):
        vault.receive(conn, up(b"a" * (2 * 1024 * 1024 + 5), "p.csv"), "price_list")


def test_plain_xlsx_passes_but_macros_embeds_and_links_are_refused(conn):
    assert vault.receive(conn, up(xlsx(), "p.xlsx"), "price_list")[1] == "p.xlsx"
    for extra in ({"xl/vbaProject.bin": b"\xd0\xcf"}, {"xl/embeddings/oleObject1.bin": b"x"},
                  {"xl/externalLinks/externalLink1.xml": "<x/>"}, {"xl/activeX/activeX1.xml": "<x/>"},
                  {"xl/media/run.exe": b"MZ"}, {"../evil.xml": "<x/>"}):
        with pytest.raises(vault.Rejected):
            vault.receive(conn, up(xlsx(extra), "p.xlsx"), "price_list")
    with pytest.raises(vault.Rejected, match="macros"):
        vault.receive(conn, up(xlsx(types=b"<Types>application/vnd.ms-excel.sheet.macroEnabled.main+xml</Types>"), "p.xlsx"), "price_list")


def test_zip_bomb_and_fake_xlsx_are_refused(conn):
    with pytest.raises(vault.Rejected, match="far more data"):
        vault.receive(conn, up(xlsx({"xl/worksheets/sheet1.xml": b"0" * (30 * 1024 * 1024)}), "p.xlsx"), "price_list")
    with pytest.raises(vault.Rejected, match="real Excel"):
        vault.receive(conn, up(b"just text", "p.xlsx"), "price_list")


def test_clamav_verdict_is_used_when_installed(conn, monkeypatch):
    monkeypatch.setattr(vault, "clamav_scan", lambda path: "infected: Win.Test.Fake")
    with pytest.raises(vault.Rejected, match="virus scanner"):
        vault.receive(conn, up(b"a,b\n1,2\n", "x.csv"), "leads_csv")
    monkeypatch.setattr(vault, "clamav_scan", lambda path: "clean")
    vault.receive(conn, up(b"c,d\n3,4\n", "y.csv"), "leads_csv")
    assert conn.execute("SELECT scanner FROM vault_files WHERE status='clean'").fetchone()[0] == "built-in+clamav"


def test_upload_routes_go_through_the_vault(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("VAULT_CLAMAV", "off")
    a = Api(client)
    r = a.c.post("/api/v1/hunter/import", data={"file": (io.BytesIO(b"MZ\x90 not a csv"), "leads.csv")}, headers=a.h())
    assert r.status_code == 400 and r.get_json()["error"] == "file_refused"
    r = a.c.post("/api/v1/campaigns/parse-price-list", data={"file": (io.BytesIO(xlsx({"xl/vbaProject.bin": b"x"})), "p.xlsx")}, headers=a.h())
    assert r.status_code == 400 and "macros" in r.get_json()["message"]


def test_newsletter_list_purpose_is_csv_only(conn):
    data, _ = vault.receive(conn, up(b"email,name\nanna@shop.example,Anna\n", "list.csv"), "newsletter_csv")
    assert data.startswith(b"email")
    for bad in (up(b"a,b\n1,2\n", "list.xlsx"), up(b"MZ\x90\x00 fake exe", "list.csv")):
        with pytest.raises(vault.Rejected):
            vault.receive(conn, bad, "newsletter_csv")


def test_help_screenshot_purpose_redraws_and_keeps_nothing(conn):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (2400, 1200), (10, 20, 30)).save(buf, "JPEG")
    (img, w, h), name = vault.receive(conn, up(buf.getvalue(), "my screen.jpg"), "help_screenshot")
    assert img.startswith(b"\xff\xd8\xff") and max(w, h) == 1600
    assert not any(vault.vault_dir(conn).iterdir())          # quarantine copy deleted
    with pytest.raises(vault.Rejected):
        vault.receive(conn, up(b"GIF89a....", "s.gif"), "help_screenshot")


def test_master_list_is_its_own_purpose_csv_only(conn):
    data, _name = vault.receive(conn, up(b"title,website\nAcme,acme.com\n", "maps.csv"), "master_csv")
    assert data.startswith(b"title") and conn.execute("SELECT purpose FROM vault_files").fetchone()[0] == "master_csv"
    for bad in (up(b"MZ\x90\x00", "maps.csv"), up(b"title\nAcme\n", "maps.xlsx")):
        with pytest.raises(vault.Rejected):
            vault.receive(conn, bad, "master_csv")
