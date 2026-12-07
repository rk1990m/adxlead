"""Injection / SSRF review (Dec 2026): mail servers a customer types in, DNS rebinding on mail hosts, login redirect."""
import imaplib
import smtplib
import socket
import threading

import pytest

from salesagent import mailer, net
from salesagent.config import account_env
from salesagent.web import app as webapp

CUSTOMER = {"__account__": "2", "SMTP_USER": "me@cust.example", "SMTP_PASSWORD": "pw", "FROM_EMAIL": "me@cust.example"}


class Recorder:
    """Stands in for smtplib/imaplib classes: records that a connection was attempted."""
    calls = []

    def __init__(self, host, port, *a, **k):
        Recorder.calls.append((host, port))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __getattr__(self, name):
        return lambda *a, **k: ("OK", [b""])


@pytest.fixture
def recorder(monkeypatch):
    Recorder.calls = []
    for mod, names in ((mailer.smtplib, ("SMTP", "SMTP_SSL")), (imaplib, ("IMAP4_SSL",))):
        for n in names:
            monkeypatch.setattr(mod, n, Recorder)
    return Recorder.calls


@pytest.mark.parametrize("host,port", [("127.0.0.1", 25), ("169.254.169.254", 587), ("10.0.0.7", 465),
                                       ("localhost", 587), ("smtp.gmail.com", 6379)])
def test_customer_main_mailbox_smtp_server_must_be_public(recorder, host, port):
    """A customer saves SMTP_HOST/SMTP_PORT in Settings (PUT /settings/keys). Sending (Settings > Test email, every
    reply) used to connect there unchecked: internal port scan + error banners echoed back, or relay through the
    server's own MTA on 127.0.0.1:25."""
    with account_env({**CUSTOMER, "SMTP_HOST": host, "SMTP_PORT": str(port)}):
        with pytest.raises(net.BlockedURL):
            mailer.send("x@lead.example", "Hi", "Body")
    assert recorder == []


def test_customer_main_mailbox_imap_server_must_be_public(recorder):
    with account_env({**CUSTOMER, "IMAP_HOST": "169.254.169.254", "IMAP_PORT": "993"}):
        with pytest.raises(net.BlockedURL):
            list(mailer.fetch_inbox())
        ok, msg = webapp.run_integration_test("inbox")          # Settings > Test inbox
    assert not ok and "not reachable" in msg
    assert recorder == []


def test_customer_public_mail_server_still_works(recorder):
    with account_env({**CUSTOMER, "SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "587"}):
        mailer.send("x@lead.example", "Hi", "Body")
    assert recorder == [("smtp.gmail.com", 587)]


def test_owner_env_mail_server_is_trusted(recorder, monkeypatch):
    """The owner's own .env server may be a local relay: unchanged."""
    monkeypatch.setenv("SMTP_HOST", "localhost")
    monkeypatch.setenv("SMTP_PORT", "25")
    monkeypatch.setenv("SMTP_USER", "me@owner.example")
    mailer.send("x@lead.example", "Hi", "Body")
    assert recorder == [("localhost", 25)]


@pytest.fixture
def local_listener():
    """A TCP server on 127.0.0.1 that would answer like a mail server (stands in for an internal service)."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    seen = []

    def serve():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            seen.append(1)
            try:
                c.sendall(b"220 internal ESMTP\r\n* OK internal IMAP\r\n")
            except OSError:
                pass
            c.close()
    threading.Thread(target=serve, daemon=True).start()
    yield srv.getsockname()[1], seen
    srv.close()


def test_dns_rebinding_to_internal_mail_port_is_blocked(local_listener):
    """check_mail_host resolves the name once; smtplib/imaplib resolved it again. A name that answers a public IP to
    the check and 127.0.0.1 to the connection reached internal services. The guarded classes check the socket."""
    port, _seen = local_listener
    for cls in (smtplib.SMTP, smtplib.SMTP_SSL):
        with pytest.raises(net.BlockedURL):
            net.guarded_mail(cls)("127.0.0.1", port, timeout=5)
    with pytest.raises(net.BlockedURL):
        net.guarded_mail(imaplib.IMAP4_SSL)("127.0.0.1", port, timeout=5)


def test_own_mailbox_sending_uses_the_guarded_connection(monkeypatch, local_listener):
    port, _seen = local_listener
    monkeypatch.setattr(net, "check_mail_host", lambda *a, **k: None)     # the name looked public when checked
    mb = {"own_server": True, "smtp_host": "127.0.0.1", "smtp_port": port, "smtp_user": "a@b.example",
          "smtp_password": "pw", "from_email": "a@b.example"}
    with pytest.raises(net.BlockedURL):
        mailer.send("x@lead.example", "Hi", "Body", mailbox=mb)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHBOARD_USER", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "correct-horse-battery")
    webapp._conn = None
    webapp.app.config.update(TESTING=True, DB_PATH=str(tmp_path / "inj.db"))
    yield webapp.app.test_client()
    webapp._conn = None


@pytest.mark.parametrize("nxt", ["/\t/evil.example", "/\n/evil.example", "/\\evil.example", "//evil.example",
                                 "https://evil.example"])
def test_login_next_cannot_leave_the_site(client, nxt):
    r = client.post("/classic/login", query_string={"next": nxt}, data={"user": "admin", "password": "correct-horse-battery"})
    assert r.status_code == 302
    loc = r.headers["Location"]
    assert "evil.example" not in loc


def test_login_next_keeps_local_paths(client):
    r = client.post("/classic/login", query_string={"next": "/classic/leads"},
                    data={"user": "admin", "password": "correct-horse-battery"})
    assert r.headers["Location"].endswith("/classic/leads")
