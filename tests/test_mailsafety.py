"""Incoming email safety: attachments are only listed and checked, never saved or opened; risky emails wait for a person."""
import io
import zipfile
from email.message import EmailMessage

from salesagent import db, mailsafety as ms, support
from test_support import fake_ai, pc, raw  # noqa: F401  (fixture)


def zip_with(name, data=b"x", encrypted=False):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(name, data)
    out = bytearray(buf.getvalue())
    if encrypted:                     # set the "encrypted" flag on the entry (local header + central directory)
        out[6] |= 1
        cd = out.rfind(b"PK\x01\x02")
        out[cd + 8] |= 1
    return bytes(out)


def test_html_becomes_plain_text():
    t = ms.html_to_text("<html><head><style>p{}</style></head><body><script>alert(1)</script><p>Hi &amp; bye</p>"
                        "<img src=x onerror=alert(2)><br>next</body></html>")
    assert "alert" not in t and "<" not in t and "Hi & bye" in t and "next" in t


def test_attachment_risks():
    no_scan = lambda path: "clean"
    assert ms.check_attachment("quote.pdf", "application/pdf", b"%PDF-1.7", no_scan)["risk"] == "ok"
    assert ms.check_attachment("setup.exe", "application/octet-stream", b"MZ..", no_scan)["risk"] == "dangerous"
    assert ms.check_attachment("invoice.pdf.exe", "application/pdf", b"x", no_scan)["risk"] == "dangerous"
    assert ms.check_attachment("invoice.pdf.js", "text/plain", b"x", no_scan)["risk"] == "dangerous"
    assert ms.check_attachment("report.xlsm", "", b"PK\x03\x04", no_scan)["risk"] == "dangerous"
    assert ms.check_attachment("photo.jpg", "image/jpeg", b"MZ\x90\x00", no_scan)["reason"].startswith("a program")
    assert ms.check_attachment("files.zip", "", zip_with("run.exe"), no_scan)["risk"] == "dangerous"
    assert ms.check_attachment("files.zip", "", zip_with("a.pdf", encrypted=True), no_scan)["risk"] == "unchecked"
    assert ms.check_attachment("files.zip", "", zip_with("a.pdf"), no_scan)["risk"] == "ok"
    assert ms.check_attachment("t.txt", "text/plain", ms.EICAR)["risk"] == "virus"
    hit = ms.check_attachment("brochure.pdf", "application/pdf", b"%PDF", lambda path: "infected: Win.Trojan.X")
    assert hit["risk"] == "virus" and "Trojan" in hit["reason"]


def test_scan_file_is_private_and_deleted(tmp_path, monkeypatch):
    from salesagent import vault
    monkeypatch.setattr(vault, "vault_dir", lambda conn=None: tmp_path)
    seen = []
    ms.scan_bytes(b"data", scanner=lambda p: seen.append((p, oct(p.stat().st_mode)[-3:], p.read_bytes())) or "clean")
    assert seen[0][1] == "600" and seen[0][2] == b"data" and not list(tmp_path.iterdir())


def test_links_and_verdict():
    links = ms.risky_links("see http://192.168.1.4/login and https://bit.ly/x and https://xn--pple-43d.com and "
                           "https://good.example/page and https://paypal.com@evil.example/")
    assert len(links) == 4
    assert ms.verdict([], []) == (False, "")
    hold, note = ms.verdict([{"name": "a.pdf", "risk": "ok", "reason": ""}], [])
    assert not hold and "not opened" in note
    hold, note = ms.verdict([{"name": "x.exe", "risk": "dangerous", "reason": ".exe files"}], [])
    assert hold and "don't open" in note


def test_message_attachments_listed_never_kept():
    m = EmailMessage()
    m["From"], m["Subject"] = "a@b.example", "files"
    m.set_content("hello")
    m.add_alternative("<p>hello <b>there</b></p>", subtype="html")
    m.add_attachment(b"MZ\x90", maintype="application", subtype="octet-stream", filename="update.exe")
    atts = ms.attachments(m, scanner=lambda p: "clean")
    assert atts == [{"name": "update.exe", "type": "application/octet-stream", "size": 3, "risk": "dangerous",
                     "reason": ".exe files can run code when opened"}]
    assert ms.text_of(m).strip() == "hello"


def with_attachment(name, data, body="How do I start a campaign?"):
    m = EmailMessage()
    dom = "rankstudio.example"
    m["From"], m["To"], m["Subject"], m["Message-ID"] = f"priya@{dom}", "support@adxlead.example", "Help", f"<{name}@x>"
    m["Authentication-Results"] = f"mx; dkim=pass header.d={dom}; spf=pass smtp.mailfrom={dom}; dmarc=pass"
    m.set_content(body)
    m.add_attachment(data, maintype="application", subtype="octet-stream", filename=name)
    return m.as_bytes()


def test_support_email_with_risky_attachment_waits_and_alerts(pc, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ms, "scan_bytes", lambda data, scanner=None: None)
    seen, alerts = [], []
    qid = support.process(pc, with_attachment("invoice.pdf.exe", b"MZ"), ask=fake_ai(seen), alert=lambda *a: alerts.append(a))
    row = pc.execute("SELECT * FROM support_messages WHERE id=?", (qid,)).fetchone()
    assert row["status"] == "escalated" and "invoice.pdf.exe" in row["note"] and "invoice.pdf.exe" in row["attachments"]
    assert not seen and alerts                                     # no AI draft, owner told
    assert pc.execute("SELECT COUNT(*) FROM support_messages WHERE direction='out'").fetchone()[0] == 0


def test_support_email_with_safe_attachment_is_answered(pc, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ms, "scan_bytes", lambda data, scanner=None: None)
    seen = []
    qid = support.process(pc, with_attachment("screenshot.png", b"\x89PNG\r\n"), ask=fake_ai(seen))
    row = pc.execute("SELECT * FROM support_messages WHERE id=?", (qid,)).fetchone()
    assert row["status"] == "new" and seen and "not opened" in row["note"]
