"""M0 security: SSRF guard, encryption at rest, login throttling, sessions."""
import re
import socket

import pytest
import responses

from salesagent import auditor, crypto, db, net
from salesagent import settings_store as ss
from salesagent.web import app as webapp


# ---------------------------------------------------------------- SSRF
@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost/admin", "http://169.254.169.254/latest/meta-data/",
    "http://10.0.0.5/", "http://192.168.1.1/", "http://172.16.0.1/", "http://[::1]/", "http://0.0.0.0/",
    "http://100.64.0.1/", "http://[::ffff:127.0.0.1]/", "http://metadata.google.internal/",
    "http://example.com:43121/api", "http://example.com:22/", "file:///etc/passwd", "ftp://example.com/",
    "http://user:pass@example.com/",
])
def test_blocked_urls(url):
    with pytest.raises(net.BlockedURL):
        net.check_url(url)


def test_hostname_resolving_to_private_ip_is_blocked(monkeypatch):
    monkeypatch.setattr(net, "resolve", lambda h: {"93.184.216.34", "10.1.2.3"})
    with pytest.raises(net.BlockedURL):
        net.check_url("https://evil-rebind.example/")


def test_public_url_allowed():
    net.check_url("https://example.com/")
    net.check_url("http://example.com:80/x")


@responses.activate
def test_redirect_to_internal_address_is_blocked():
    responses.get("http://shop.example/", status=302, headers={"Location": "http://169.254.169.254/latest/"})
    with pytest.raises(net.BlockedURL):
        net.fetch_page("http://shop.example/")


@responses.activate
def test_redirects_followed_and_body_capped():
    responses.get("http://a.example/", status=301, headers={"Location": "/home"})
    responses.get("http://a.example/home", body="x" * 5000)
    r = net.fetch_page("http://a.example/", max_bytes=1000)
    assert r.url == "http://a.example/home" and r.content == b"x" * 1000


def test_socket_level_guard_blocks_rebinding():
    """Even if DNS check passed, a socket that ends up on a private IP is refused."""
    class FakeSock:
        def getpeername(self): return ("127.0.0.1", 80)
        def close(self): self.closed = True
    class Base:
        def _new_conn(self): return FakeSock()
    class Guarded(net._GuardedConnMixin, Base):
        pass
    with pytest.raises(net.BlockedURL):
        Guarded()._new_conn()


def test_auditor_disqualifies_internal_website(conn, cfg):
    lid = db.add_lead(conn, source="agency_reviews", company="Evil", website="http://169.254.169.254/latest/",
                      domain="169.254.169.254")
    assert auditor.audit_lead(conn, db.get_lead(conn, lid), cfg) is None
    assert db.get_lead(conn, lid)["status"] == "disqualified"


# ---------------------------------------------------------------- encryption at rest
def test_secrets_encrypted_in_database(conn):
    ss.set_env_value(conn, "RAZORPAY_KEY_SECRET", "test-very-secret-1234")
    raw = conn.execute("SELECT value FROM settings WHERE key='env:RAZORPAY_KEY_SECRET'").fetchone()[0]
    assert raw.startswith("enc:v1:") and "very-secret" not in raw
    assert ss.get_env_value(conn, "RAZORPAY_KEY_SECRET") == "test-very-secret-1234"


def test_plaintext_values_are_migrated(conn):
    db.set_setting(conn, "env:ANTHROPIC_API_KEY", "test-old-plain-key")
    db.set_setting(conn, ss.FLASK_SECRET_KEY, "old-plain-flask-secret")
    assert ss.migrate_plaintext(conn) == 2
    assert ss.migrate_plaintext(conn) == 0
    assert crypto.is_encrypted(db.get_setting(conn, "env:ANTHROPIC_API_KEY"))
    assert ss.get_env_value(conn, "ANTHROPIC_API_KEY") == "test-old-plain-key"


def test_key_rotation_and_wrong_key(conn, monkeypatch):
    from cryptography.fernet import Fernet
    old = __import__("os").environ["ADXLEAD_MASTER_KEY"]
    ss.set_env_value(conn, "SMTP_PASSWORD", "test-mailpass")
    new = Fernet.generate_key().decode()
    monkeypatch.setenv("ADXLEAD_MASTER_KEY", f"{new},{old}")      # rotation: old still decrypts
    assert ss.get_env_value(conn, "SMTP_PASSWORD") == "test-mailpass"
    monkeypatch.setenv("ADXLEAD_MASTER_KEY", new)                  # lost old key
    assert ss.get_env_value(conn, "SMTP_PASSWORD") == "" and ss.unreadable(conn, "SMTP_PASSWORD")


# ---------------------------------------------------------------- login + sessions
@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHBOARD_USER", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "correct-horse-battery")
    webapp._conn = None
    webapp.app.config.update(TESTING=True, DB_PATH=str(tmp_path / "sec.db"))
    yield webapp.app.test_client()
    webapp._conn = None


def test_lockout_after_five_failures(client):
    for _ in range(5):
        assert client.post("/classic/login", data={"user": "admin", "password": "wrong"}).status_code == 200
    r = client.post("/classic/login", data={"user": "admin", "password": "correct-horse-battery"})
    assert r.status_code == 429  # locked even with the right password
    webapp._fails.clear()
    assert client.post("/classic/login", data={"user": "admin", "password": "correct-horse-battery"}).status_code == 302
    assert webapp.conn().execute("SELECT COUNT(*) FROM events WHERE type='login_failed'").fetchone()[0] == 5


def test_password_change_logs_out_other_sessions(client):
    other = webapp.app.test_client()
    for c in (client, other):
        c.post("/classic/login", data={"user": "admin", "password": "correct-horse-battery"})
    assert other.get("/classic/").status_code == 200
    token = re.search(r'name="csrf" value="([^"]+)"', client.get("/classic/settings").get_data(as_text=True)).group(1)
    client.post("/classic/settings/password", data={"csrf": token, "current": "correct-horse-battery",
                                            "new": "new-long-password-1", "confirm": "new-long-password-1"})
    assert client.get("/classic/").status_code == 200      # this browser stays in
    assert other.get("/classic/").status_code == 302       # the other one is logged out


def test_secure_cookie_in_production(tmp_path, monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://adxlead.com")
    webapp._conn = None
    webapp.app.config.update(TESTING=False, DB_PATH=str(tmp_path / "p.db"))
    try:
        webapp.conn()
        assert webapp.app.config["SESSION_COOKIE_SECURE"] is True
        assert webapp.app.config["PERMANENT_SESSION_LIFETIME"].total_seconds() == 12 * 3600
    finally:
        webapp.app.config.update(TESTING=True, SESSION_COOKIE_SECURE=False)
        webapp._conn = None
