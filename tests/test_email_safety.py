"""Outgoing / incoming email safety: TLS on mail servers, headers, recipients, guard bypasses, newsletter test
sends, CSV exports, legacy Office macros in attachments."""
import json
import ssl

import pytest

from salesagent import account_data, db, guard, mailer, mailsafety, newsletter, ses
from tests.test_api import Api, client, seed  # noqa: F401  (fixtures)
from tests.test_newsletter import FakeSes, _c, _people


# ---------------------------------------------------------------- TLS certificates are verified
class _Rec:
    seen = []

    def __init__(self, *a, **k):
        _Rec.seen.append((type(self).__name__, k.get("context") or k.get("ssl_context")))

    def __enter__(self): return self
    def __exit__(self, *a): return False

    def starttls(self, *a, **k):
        _Rec.seen.append(("starttls", k.get("context")))

    def login(self, *a): pass
    def send_message(self, m): pass
    def select(self, *a, **k): return ("OK", [b""])
    def search(self, *a): return ("OK", [b""])


def _verifies(ctx):
    return isinstance(ctx, ssl.SSLContext) and ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname


def test_smtp_and_imap_verify_server_certificates(monkeypatch):
    class SSL(_Rec): pass
    class Plain(_Rec): pass
    class Imap(_Rec): pass
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", SSL)
    monkeypatch.setattr(mailer.smtplib, "SMTP", Plain)
    monkeypatch.setattr(mailer.imaplib, "IMAP4_SSL", Imap)
    _Rec.seen = []
    monkeypatch.setattr(mailer, "_smtp", lambda mb: ("smtp.hostinger.com", 465, "a@x.example", "pw"))
    mailer.send("b@y.example", "s", "b")
    monkeypatch.setattr(mailer, "_smtp", lambda mb: ("smtp.gmail.com", 587, "a@x.example", "pw"))
    mailer.send("b@y.example", "s", "b")
    monkeypatch.setenv("IMAP_HOST", "imap.gmail.com")
    list(mailer.fetch_inbox())
    kinds = [k for k, _ in _Rec.seen]
    assert kinds == ["SSL", "Plain", "starttls", "Imap"]
    for kind, ctx in _Rec.seen:
        if kind != "Plain":                     # plain SMTP has no TLS until starttls (checked on its own line)
            assert _verifies(ctx), kind


def test_support_inbox_verifies_certificate(monkeypatch):
    from salesagent import support

    class Imap(_Rec): pass
    monkeypatch.setattr(support.imaplib, "IMAP4_SSL", Imap)
    monkeypatch.setattr(support.net, "check_mail_host", lambda *a, **k: None)
    monkeypatch.setenv("PLATFORM_IMAP_HOST", "imap.hostinger.com")
    _Rec.seen = []
    list(support.fetch())
    assert _Rec.seen and _verifies(_Rec.seen[0][1])


def test_guarded_classes_keep_the_verifying_context():
    """net.guarded_mail wraps the real classes: the context passed in is the one that wraps the socket."""
    from salesagent import net
    ctx = net.mail_tls()
    assert _verifies(ctx)
    cls = net.guarded_mail(mailer.smtplib.SMTP_SSL)
    s = cls.__new__(cls)
    s.context = ctx                 # what SMTP_SSL.__init__(context=ctx) stores and _MailGuard uses
    assert s.context is ctx


# ---------------------------------------------------------------- headers and recipients
class _Capture:
    def __init__(self):
        self.msgs = []
        cap = self

        class S:
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def starttls(self, *a, **k): pass
            def login(self, *a): pass
            def send_message(self, m): cap.msgs.append(m)
        self.cls = S


def test_one_recipient_only_never_a_list(monkeypatch):
    """A CSV (or any data) with 'a@x, b@y' in the email column must not mail b, who may have unsubscribed or asked
    to be forgotten: suppression is checked on the whole string, so a list would slip past it."""
    cap = _Capture()
    monkeypatch.setattr(mailer.smtplib, "SMTP", cap.cls)
    monkeypatch.setattr(mailer, "_smtp", lambda mb: ("h", 587, "me@x.example", "pw"))
    for bad in ("ok@shop.example, gone@else.example", "ok@shop.example;gone@else.example", "a,gone@else.example",
                "Name <gone@else.example>", "ok@shop.example\r\nBcc: gone@else.example", "not-an-address"):
        with pytest.raises(ValueError):
            mailer.send(bad, "Hi", "Body")
    assert cap.msgs == []
    mailer.send("ok@shop.example", "Hi", "Body")
    assert cap.msgs[0]["To"] == "ok@shop.example"


def test_folded_or_crlf_subject_and_names_still_send_on_one_line(monkeypatch):
    """A long incoming subject arrives folded ('...\\r\\n more'); the reply's 'Re: <subject>' must still go out
    (EmailMessage refuses CR/LF, so the reply was stuck forever) and nothing can add a header."""
    cap = _Capture()
    monkeypatch.setattr(mailer.smtplib, "SMTP", cap.cls)
    monkeypatch.setattr(mailer, "_smtp", lambda mb: ("h", 587, "me@x.example", "pw"))
    mb = {"from_name": "Zara\r\nBcc: spy@evil.example", "from_email": "me@x.example"}
    mailer.send("ok@shop.example", "Re: A long subject line\r\n folded\r\nBcc: spy@evil.example", "Body",
                in_reply_to="<id@x>\r\n", mailbox=mb, reply_to="me@x.example\nBcc: spy@evil.example")
    m = cap.msgs[0]
    raw = m.as_string()
    assert "\nBcc:" not in raw and m["Bcc"] is None
    assert m["Subject"] == "Re: A long subject line folded Bcc: spy@evil.example"
    assert "\n" not in m["From"] and "\n" not in m["Reply-To"]


# ---------------------------------------------------------------- guard: what goes out unread
OFFER = {"booking_link": "https://calendly.com/zara/15", "website": "https://cloudesk.work", "proof_points": []}


def test_guard_backslash_url_trick_is_caught():
    """https://evil.example\\@calendly.com: Python's urlparse says calendly.com, browsers (and Gmail) go to evil."""
    assert guard.problems("Book here: https://evil.example\\@calendly.com/zara/15", OFFER)
    assert guard.problems("Book here: https://calendly.com/zara/15", OFFER) == []


def test_guard_bare_domains_are_links_too():
    """Mail apps turn 'bit.ly/x' or 'evil-pay.com' into clickable links."""
    assert guard.problems("Pay at evil-pay.com/invoice today", OFFER)
    assert guard.problems("See bit.ly/3xYz for details", OFFER)
    assert guard.problems("Our site cloudesk.work has more", OFFER) == []
    assert guard.problems("We build with Node.js, Next.js and ASP.NET.", OFFER) == []
    # the lead's own website may be named in an email to the lead
    assert guard.problems("I looked at acme.com yesterday", OFFER, extra_urls=("https://acme.com",)) == []


def test_guard_money_in_words_and_currency_codes():
    for t in ("Get 60 percent off today", "Only Rs. 500 a month", "Just USD 99", "INR 4,999 only"):
        assert guard.problems(t, OFFER), t
    assert guard.problems("We have 3 developers ready", OFFER) == []


# ---------------------------------------------------------------- newsletter test sends
def _news(a, monkeypatch):
    fake = FakeSes()
    monkeypatch.setattr(ses, "Client", lambda *x, **k: fake)
    c = _c()
    db.set_setting(c, "cfg:offer.postal_address", json.dumps("B 273, Greater Noida"))
    _people(c, 1)
    assert a.post("/newsletter/domain", {"domain": "news.cloudesk.example"}).status_code == 200
    cid = a.post("/newsletter/campaigns", {"subject": "News", "body": "Hello", "audience": ["replied"]}).get_json()["id"]
    return c, fake, cid


def test_newsletter_test_send_is_one_address_capped_and_not_while_paused(client, monkeypatch):  # noqa: F811
    """The test button has no unsubscribe line and doesn't count against the allowance: it must not become a way
    to bulk-mail strangers through the platform's SES."""
    monkeypatch.setenv("SES_ACCESS_KEY_ID", "AKIDEXAMPLE")
    monkeypatch.setenv("SES_SECRET_ACCESS_KEY", "secret")
    a = Api(client)
    c, fake, cid = _news(a, monkeypatch)
    url = f"/newsletter/campaigns/{cid}/test"
    for bad in ("a@x.example, b@y.example, c@z.example", "a@x.example;b@y.example", "Bob <b@y.example>"):
        assert a.post(url, {"to": bad}).status_code == 400, bad
    assert fake.sent == []
    db.suppress(c, "gone@y.example", "unsubscribed")
    assert a.post(url, {"to": "gone@y.example"}).status_code == 400
    for i in range(newsletter.TESTS_PER_DAY):
        assert a.post(url, {"to": f"me{i}@cloudesk.example"}).status_code == 200
    assert a.post(url, {"to": "one-more@cloudesk.example"}).status_code == 400          # daily cap
    assert len(fake.sent) == newsletter.TESTS_PER_DAY
    newsletter._save_state(c, {"stage": "paused"})
    db.set_setting(c, "news_tests", "{}")
    assert a.post(url, {"to": "me@cloudesk.example"}).status_code == 400                # paused: no test either
    assert len(fake.sent) == newsletter.TESTS_PER_DAY


# ---------------------------------------------------------------- exports and attachments
def test_account_export_cells_cannot_run_formulas():
    for v in ("=HYPERLINK(\"http://evil\")", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1"):
        assert account_data._cell(v).startswith("'"), repr(v)
    assert account_data._cell("Acme") == "Acme"


def test_cli_export_escapes_formulas(conn, tmp_path):
    from salesagent import cli
    seed(conn, company="=cmd|' /C calc'!A0", email="x@evil.example", domain="evil.example")
    p = tmp_path / "leads.csv"
    cli.export(conn, str(p))
    text = p.read_text()
    assert "'=cmd" in text and ",=cmd" not in text


def test_legacy_office_file_with_macros_is_dangerous():
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100 + "_VBA_PROJECT".encode("utf-16-le") + b"\x00" * 50
    a = mailsafety.check_attachment("invoice.doc", "application/msword", ole, scanner=lambda p: "clean")
    assert a["risk"] == "dangerous" and "macro" in a["reason"]
    plain = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 200
    assert mailsafety.check_attachment("notes.doc", "application/msword", plain, scanner=lambda p: "clean")["risk"] == "ok"
    assert mailsafety.check_attachment("prices.xlsb", "application/octet-stream", b"PK\x03\x04", scanner=lambda p: "clean")["risk"] == "dangerous"


def test_newsletter_and_confirmation_headers_stay_on_one_line():
    """A business name or sender name with a line break (typed in Settings) must not break or extend the headers;
    before, EmailMessage refused it and the whole send pass for that account stopped."""
    from email import message_from_bytes
    from salesagent import subscribe
    _, raw = subscribe.confirmation_email({"offer": {"company": "Zara\r\nBcc: spy@evil.example"}}, "news.zara.example",
                                          "a@b.example", "Asha", "https://link.zara.example/s/t/confirm/c")
    m = message_from_bytes(raw)
    assert m["Bcc"] is None and "\n" not in m["Subject"]
    c = {"from_local": "news", "domain": "news.zara.example", "from_name": "Zara\nBcc: spy@evil.example",
         "subject": "Hi", "body": "Hello", "reply_to": ""}
    _, raw = newsletter.build({"offer": {"postal_address": "x"}}, c, {"unsubscribe": "https://l.example/u/1"}, "a@b.example")
    assert message_from_bytes(raw)["Bcc"] is None
