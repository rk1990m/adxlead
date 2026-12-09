"""Security review of what an anonymous outsider (or another customer) can reach: public links, auth emails,
sign-up and outbound fetching. Every test here was a real break before its fix. All network is mocked."""
import time

import pytest

from salesagent import accounts, db
from salesagent.web import app as webapp
from test_api import client  # noqa: F401  (fixture)
from test_signup import GOOD, mail, post, signup, token_from  # noqa: F401  (fixtures/helpers)


def _customer(c, mail, email, company, password="blue river morning walk"):  # noqa: F811
    """A verified, active customer account signed in on client c. Returns its account id."""
    n = len(mail)
    assert signup(c, email=email, company=company, password=password).get_json() == {"ok": True}
    pc = webapp.platform_conn()
    post(c, "/api/v1/auth/verify", {"token": token_from(mail[n][2])})
    acct = pc.execute("SELECT account_id FROM users WHERE email=?", (email,)).fetchone()["account_id"]
    accounts.set_status(pc, acct, "active")
    assert post(c, "/api/v1/auth/login", {"user": email, "password": password}).status_code == 200
    return acct


# --------------------------------------------------------------------------- auth email links
def test_reset_link_never_uses_another_customers_dashboard_address(client, mail, monkeypatch):  # noqa: F811
    """A customer's own "Dashboard address" setting (DASHBOARD_URL is an account setting) must never become the host
    of AdxLead's auth emails. Before the fix a signed-in attacker set it to their site, asked for a password reset
    for a victim's email, and the victim's reset link (token) pointed at the attacker's host: account takeover."""
    monkeypatch.delenv("APP_URL", raising=False)
    monkeypatch.delenv("DASHBOARD_URL", raising=False)
    victim_client = webapp.app.test_client()
    _customer(victim_client, mail, "victim@victimco.example", "Victim Co")
    attacker = webapp.app.test_client()
    _customer(attacker, mail, "eve@evilco.example", "Evil Co")
    csrf = attacker.get("/api/v1/auth/me").get_json()["csrf"]
    r = attacker.put("/api/v1/settings/keys", json={"DASHBOARD_URL": "https://evil.example"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    assert post(attacker, "/api/v1/auth/forgot", {"email": "victim@victimco.example"}).get_json() == {"ok": True}
    kind, to, link = mail[-1]
    assert kind == "reset" and to == "victim@victimco.example"
    assert not link.startswith("https://evil.example"), link
    assert link.startswith("https://adxlead.com/reset?token=")
    # the owner's own address (process environment) is still used
    monkeypatch.setenv("APP_URL", "https://app.adxlead.example")
    post(attacker, "/api/v1/auth/forgot", {"email": "victim@victimco.example"})
    assert mail[-1][2].startswith("https://app.adxlead.example/reset?token=")


def test_account_status_email_link_ignores_customer_dashboard_address(monkeypatch):
    from salesagent.config import account_env
    monkeypatch.delenv("APP_URL", raising=False)
    monkeypatch.delenv("DASHBOARD_URL", raising=False)
    with account_env({"DASHBOARD_URL": "https://evil.example"}):
        assert accounts._app_link("/login") == "https://adxlead.com/login"


# --------------------------------------------------------------------------- sign-up
def test_unconfirmed_signup_cannot_squat_a_business_domain(client, mail):  # noqa: F811
    """Anyone could type ceo@bigcorp.example (MX exists) without owning the mailbox: the pending, never-confirmed
    account then held bigcorp.example forever and every real person there got "domain_taken"."""
    pc = webapp.platform_conn()
    assert signup(client, email="ceo@bigcorp.example").get_json() == {"ok": True}
    other = webapp.app.test_client()
    # within the confirmation window the domain is still held
    assert signup(other, email="real@bigcorp.example").get_json()["error"] == "domain_taken"
    old = accounts._iso(accounts._now() - accounts.timedelta(hours=accounts.VERIFY_HOURS + 1))
    pc.execute("UPDATE accounts SET created_at=? WHERE domain='bigcorp.example'", (old,))
    pc.execute("UPDATE users SET created_at=? WHERE email='ceo@bigcorp.example'", (old,))
    pc.commit()
    third = webapp.app.test_client()
    assert signup(third, email="real@bigcorp.example").get_json() == {"ok": True}
    assert pc.execute("SELECT COUNT(*) FROM users WHERE email='ceo@bigcorp.example'").fetchone()[0] == 0
    assert pc.execute("SELECT COUNT(*) FROM accounts WHERE domain='bigcorp.example'").fetchone()[0] == 1


def test_confirmed_or_approved_accounts_keep_their_domain(client, mail):  # noqa: F811
    pc = webapp.platform_conn()
    assert signup(client, email="ceo@keepco.example").get_json() == {"ok": True}
    post(client, "/api/v1/auth/verify", {"token": token_from(mail[-1][2])})
    old = accounts._iso(accounts._now() - accounts.timedelta(days=30))
    pc.execute("UPDATE accounts SET created_at=? WHERE domain='keepco.example'", (old,))
    pc.commit()
    other = webapp.app.test_client()
    assert signup(other, email="x@keepco.example").get_json()["error"] == "domain_taken"


# --------------------------------------------------------------------------- outbound fetching (net.fetch_page)
def _drip_server(headers_too=False):
    """A local server that answers one byte every 0.3 s (a hostile 'website')."""
    import socket
    import threading
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen()

    def handle(c):
        try:
            c.recv(4096)
            head = b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\nX-Pad: " + b"a" * 200 + b"\r\n\r\n"
            if not headers_too:
                c.sendall(head)
            for b in (head if headers_too else b"x" * 100000):
                c.sendall(bytes([b]) if isinstance(b, int) else b)
                time.sleep(0.3)
        except OSError:
            pass
        finally:
            c.close()

    def loop():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=handle, args=(c,), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()
    return srv, srv.getsockname()[1]


@pytest.mark.parametrize("headers_too", [False, True])
def test_fetch_page_has_a_total_deadline(monkeypatch, headers_too):
    """timeout= is per socket read: a site sending a byte every few seconds held the thread for hours, so anyone
    could tie up every web worker through the public website-audit tool. Now the whole call has a deadline."""
    import requests
    from salesagent import net
    srv, port = _drip_server(headers_too)
    monkeypatch.setattr(net, "check_url", lambda u: None)          # local test server only
    monkeypatch.setattr(net, "ip_allowed", lambda ip: True)
    t0 = time.monotonic()
    try:
        with pytest.raises(requests.Timeout):
            net.fetch_page(f"http://127.0.0.1:{port}/", timeout=1, max_seconds=2)
    finally:
        srv.close()
    assert time.monotonic() - t0 < 6


def test_fetch_page_still_blocks_internal_addresses_at_the_socket(monkeypatch):
    """DNS answer passes the check but the connection lands on 127.0.0.1 (rebinding): refused."""
    import socket as _s
    from salesagent import net
    real = _s.getaddrinfo
    monkeypatch.setattr(net, "resolve", lambda h: {"93.184.216.34"})
    monkeypatch.setattr(_s, "getaddrinfo", lambda h, *a, **k: real("127.0.0.1" if h == "rebind.example" else h, *a, **k))
    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"internal")

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(net, "ALLOWED_PORTS", {80, 443, port})
    try:
        with pytest.raises(net.BlockedURL):
            net.fetch_page(f"http://rebind.example:{port}/", timeout=2)
    finally:
        srv.shutdown()


# --------------------------------------------------------------------------- webhooks
@pytest.mark.parametrize("raw", [b"[]", b"1", b'"x"'])
def test_webhooks_refuse_non_object_json_without_a_500(client, raw):  # noqa: F811
    """A stranger posting a JSON list/number got a 500 (AttributeError) from the SES webhook before any check."""
    r = client.post("/webhooks/ses", data=raw, content_type="text/plain")
    assert r.status_code == 403
