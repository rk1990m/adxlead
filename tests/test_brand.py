"""A campaign's logo in its emails: upload through the vault, redrawn image, inline in the email, the right emails only."""
import email
import io

import pytest
from PIL import Image
from werkzeug.datastructures import FileStorage

from salesagent import brand, db, mailboxes, mailer, vault, campaigns, notify
from test_api import Api, client  # noqa: F401  (fixture)
from test_campaigns import TUE_9AM_CHICAGO, add_campaign, queue_cold, SEO, make_lead
from salesagent.schedule import iso


def png(w=800, h=240, fmt="PNG", ext=".png"):
    buf = io.BytesIO()
    im = Image.new("RGB", (w, h), (47, 58, 74))
    exif = Image.Exif()
    exif[0x010E] = "secret camera note"
    im.save(buf, fmt, **({"exif": exif} if fmt == "JPEG" else {}))
    return buf.getvalue()


@pytest.fixture(autouse=True)
def no_clam(monkeypatch):
    monkeypatch.setenv("VAULT_CLAMAV", "off")
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)


def test_logo_is_redrawn_small_without_metadata(conn):
    (out, w, h), _ = vault.receive(conn, FileStorage(io.BytesIO(png(fmt="JPEG")), "logo.jpg"), "logo")
    im = Image.open(io.BytesIO(out))
    assert im.format == "PNG" and (w, h) == im.size and w <= 400 and h <= 120
    assert b"secret camera note" not in out


@pytest.mark.parametrize("data,name", [(b"<svg onload=alert(1)>", "logo.svg"), (b"GIF89a....", "logo.gif"),
                                       (b"MZ\x90 exe", "logo.png"), (png(), "logo.jpg"), (b"\x89PNG\r\n\x1a\nbroken", "logo.png")])
def test_bad_or_disguised_images_are_refused(conn, data, name):
    with pytest.raises(vault.Rejected):
        vault.receive(conn, FileStorage(io.BytesIO(data), name), "logo")


def test_pixel_bomb_is_refused(conn):
    with pytest.raises(vault.Rejected, match="far too large"):
        vault.receive(conn, FileStorage(io.BytesIO(png(7000, 10)), "big.png"), "logo")


def test_email_carries_the_logo_inside_with_escaped_text(monkeypatch):
    sent = {}

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, *a, **k): pass
        def login(self, *a): pass
        def send_message(self, msg): sent["msg"] = msg

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setenv("SMTP_HOST", "smtp.example")
    monkeypatch.setenv("SMTP_USER", "me@rank.example")
    logo = {"png": png(200, 60), "width": 200, "height": 60, "alt": "Rank <Studio>"}
    mailer.send("a@b.example", "Hi", "Hello <b>there</b>\nSee https://rank.example/p.", logo=logo)
    msg = email.message_from_bytes(sent["msg"].as_bytes())
    types = [p.get_content_type() for p in msg.walk()]
    assert "text/plain" in types and "text/html" in types and "image/png" in types
    html = next(p for p in msg.walk() if p.get_content_type() == "text/html").get_payload(decode=True).decode()
    img = next(p for p in msg.walk() if p.get_content_type() == "image/png")
    assert f'cid:{img["Content-ID"].strip("<>")}' in html
    assert "&lt;b&gt;there&lt;/b&gt;" in html and "<b>" not in html and 'href="https://rank.example/p"' in html
    assert "Rank &lt;Studio&gt;" in html and "http" not in img.get("Content-Location", "")


def test_logo_only_on_replies_by_default_and_on_cold_when_chosen(conn, cfg):
    cfg["sending"]["warmup"] = None
    campaigns.ensure_default(conn, cfg)
    mailboxes.ensure_main(conn)
    cid = add_campaign(conn, settings={**SEO, "sending": {"daily_limit": 50}})
    brand.save(conn, cid, png(200, 60), 200, 60)
    queue_cold(conn, cid, 1, "c")
    lid = make_lead(conn, status="replied", company="R", domain="r.example", email="p@r.example", campaign_id=cid, country="US", city="Chicago")
    db.add_message(conn, lid, "reply", "Re: hi", "Thanks!", status="approved", step=0)
    got = []
    send = lambda to, s, b, irt=None, **kw: got.append((to, kw.get("logo"))) or "<id>"
    mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sleep=lambda *_: None, sender=send)
    by = dict(got)
    assert by["p@r.example"]["alt"] == "Rank Studio" and by["p@c0.example"] is None
    brand.set_show_in(conn, cid, "all")
    queue_cold(conn, cid, 1, "d")
    got.clear()
    mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sleep=lambda *_: None, sender=send)
    assert dict(got)["p@d0.example"] is not None


def test_logo_routes(client):  # noqa: F811
    a = Api(client)
    cid = campaigns.default_id(__import__("salesagent.web.app", fromlist=["conn"]).conn())
    assert a.get(f"/campaigns/{cid}/logo").get_json()["has_logo"] is False
    r = a.c.post(f"/api/v1/campaigns/{cid}/logo", data={"file": (io.BytesIO(png()), "logo.png")}, headers=a.h())
    assert r.status_code == 200 and r.get_json()["has_logo"] and r.get_json()["width"] == 400
    img = a.c.get(f"/api/v1/campaigns/{cid}/logo.png")
    assert img.status_code == 200 and img.mimetype == "image/png"
    assert a.post(f"/campaigns/{cid}/logo/show-in", {"show_in": "all"}).get_json()["show_in"] == "all"
    assert a.post(f"/campaigns/{cid}/logo/show-in", {"show_in": "everyone"}).status_code == 400
    r = a.c.post(f"/api/v1/campaigns/{cid}/logo", data={"file": (io.BytesIO(b"<svg/>"), "x.svg")}, headers=a.h())
    assert r.status_code == 400 and r.get_json()["error"] == "file_refused"
    assert a.c.delete(f"/api/v1/campaigns/{cid}/logo", headers=a.h()).get_json()["has_logo"] is False
    anon = client.application.test_client()
    assert anon.get(f"/api/v1/campaigns/{cid}/logo.png").status_code == 401


def test_business_name_links_to_its_site_in_every_email(monkeypatch, conn, cfg):
    sent = {}

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, *a, **k): pass
        def login(self, *a): pass
        def send_message(self, msg): sent["msg"] = msg

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setenv("SMTP_HOST", "smtp.example")
    monkeypatch.setenv("SMTP_USER", "me@rank.example")
    brand_pair = mailer.brand_link({"company": "Cloudesk Work", "brand_link": "https://www.cloudesk.work"})
    assert brand_pair == ("Cloudesk Work", "https://www.cloudesk.work")
    assert mailer.brand_link({"company": "Cloudesk Work", "brand_link": "javascript:alert(1)"}) is None
    assert mailer.brand_link({"company": "Cloudesk Work", "brand_link": "ftp://cloudesk.work"}) is None
    assert mailer.brand_link({"company": "Rank Studio", "website": "rankstudio.example/"}) == ("Rank Studio", "https://rankstudio.example")
    assert mailer.brand_link({"company": "Rank Studio", "website": "http://rankstudio.example"}) == ("Rank Studio", "https://rankstudio.example")
    assert mailer.brand_link({"company": "Rank Studio"}) is None
    mailer.send("a@b.example", "Hi", "Hi Sam,\nRohit from Cloudesk Work <here>.\n--\nCloudesk Work", brand=brand_pair)
    msg = email.message_from_bytes(sent["msg"].as_bytes())
    plain = next(p for p in msg.walk() if p.get_content_type() == "text/plain").get_payload(decode=True).decode()
    html = next(p for p in msg.walk() if p.get_content_type() == "text/html").get_payload(decode=True).decode()
    assert "Cloudesk Work" in plain and "<a" not in plain                          # the plain text keeps the same words
    assert html.count('<a href="https://www.cloudesk.work">Cloudesk Work</a>') == 2 and "&lt;here&gt;" in html
    sent.clear()
    mailer.send("a@b.example", "Hi", "No name here", brand=brand_pair)
    assert not sent["msg"].is_multipart()                                           # nothing to link: plain text only
    # the send pass passes the account's brand link with every email that names the business
    cfg["sending"]["warmup"] = None
    cfg["offer"]["brand_link"] = "https://www.cloudesk.work"
    campaigns.ensure_default(conn, cfg)
    mailboxes.ensure_main(conn)
    lid = make_lead(conn, status="replied", company="R", domain="r.example", email="p@r.example", country="US", city="Chicago")
    name = cfg["offer"]["company"]
    db.add_message(conn, lid, "reply", "Re: hi", f"Thanks! {name} can help.", status="approved", step=0)
    got = []
    mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sleep=lambda *_: None,
                    sender=lambda to, s, b, irt=None, **kw: got.append(kw.get("brand")) or "<id>")
    assert got == [(name, "https://www.cloudesk.work")]
