"""Customer sign-up, verification, sign-in, password reset and the owner's approve / suspend / ban."""
import time

import pytest

from salesagent import accounts, auditor, db
from salesagent.web import app as webapp
from test_api import Api, client  # noqa: F401  (fixture)

GOOD = {"name": "Priya Shah", "company": "Rank Studio", "email": "priya@rankstudio.example", "password": "blue river morning walk",
        "accept_terms": True}


@pytest.fixture
def mail(monkeypatch):
    sent = []
    monkeypatch.setattr(accounts, "send_verify", lambda email, name, link, sender=None: sent.append(("verify", email, link)))
    monkeypatch.setattr(accounts, "send_reset", lambda email, link, sender=None: sent.append(("reset", email, link)))
    return sent


def signup(client, **kw):  # noqa: F811
    data = {**GOOD, "started_at": (time.time() - 30) * 1000, **kw}
    csrf = client.get("/api/v1/auth/me").get_json()["csrf"]
    return client.post("/api/v1/auth/signup", json=data, headers={"X-CSRF-Token": csrf})


def post(c, url, data, **headers):
    """POST with the session's CSRF token, like the app does."""
    csrf = c.get("/api/v1/auth/me").get_json()["csrf"]
    return c.post(url, json=data, headers={"X-CSRF-Token": csrf, **headers})


def token_from(link):
    return link.split("token=", 1)[1]


@pytest.mark.parametrize("change,reason", [
    ({"email": "priya@gmail.com"}, "free_email"),
    ({"email": "x@mailinator.com"}, "disposable"),
    ({"email": "not-an-email"}, "bad_email"),
    ({"password": "short"}, "weak_password"),
    ({"password": "password123"}, "weak_password"),
    ({"accept_terms": False}, "terms"),
    ({"company": ""}, "missing"),
    ({"name": "Win cash at bit.ly/x spam.com"}, "bad_name"),
    ({"company": "Visit https://spam.example now"}, "bad_name"),
])
def test_signup_refuses_bad_input(client, mail, change, reason):  # noqa: F811
    r = signup(client, **change)
    assert r.status_code == 400 and r.get_json()["error"] == reason
    assert webapp.platform_conn().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


def test_signup_needs_a_domain_that_receives_email(client, mail, monkeypatch):  # noqa: F811
    monkeypatch.setattr(auditor, "has_mx", lambda d: False)
    assert signup(client).get_json()["error"] == "no_mx"


def test_bots_are_silently_ignored(client, mail):  # noqa: F811
    assert signup(client, website_url="http://spam.example").get_json() == {"ok": True}       # honeypot
    assert signup(client, started_at=time.time() * 1000).get_json() == {"ok": True}           # filled in under 3 s
    assert webapp.platform_conn().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0 and mail == []


def test_signups_are_rate_limited_per_network(client, mail):  # noqa: F811
    for i in range(3):
        assert signup(client, email=f"p{i}@studio{i}.example").status_code == 200
    r = signup(client, email="p9@studio9.example")
    assert r.status_code == 429 and r.get_json()["error"] == "rate_limited"


def test_full_flow_pending_until_approved_then_trial_starts(client, mail):  # noqa: F811
    pc = webapp.platform_conn()
    db.set_setting(pc, "signup_auto_approve", "0")           # owner approves by hand
    assert signup(client).get_json() == {"ok": True}
    acct = pc.execute("SELECT * FROM accounts WHERE domain='rankstudio.example'").fetchone()
    user = pc.execute("SELECT * FROM users WHERE email=?", (GOOD["email"],)).fetchone()
    assert acct["status"] == "pending" and acct["plan"] == "trial" and user["terms_version"]
    assert user["password_hash"] != GOOD["password"]
    # one account per business domain
    assert signup(client, email="other@rankstudio.example").get_json()["error"] == "domain_taken"
    # can't sign in before confirming the email
    r = post(client, "/api/v1/auth/login", {"user": GOOD["email"], "password": GOOD["password"]})
    assert r.status_code == 403 and r.get_json()["error"] == "unverified"
    kind, to, link = mail[0]
    assert kind == "verify" and to == GOOD["email"] and link.startswith("https://adxlead.com/verify?token=")
    assert post(client, "/api/v1/auth/verify", {"token": token_from(link)}).get_json() == {"ok": True}
    assert post(client, "/api/v1/auth/verify", {"token": token_from(link)}).status_code == 400   # single use
    r = post(client, "/api/v1/auth/login", {"user": GOOD["email"], "password": GOOD["password"]})
    assert r.status_code == 200
    me = client.get("/api/v1/auth/me").get_json()
    assert me["authenticated"] and me["account_status"] == "pending" and me["workspace"]["kind"] == "customer"
    assert me["is_admin"] is False and client.get("/api/v1/admin/overview").status_code == 403
    assert db.accounts_to_run(pc) == [1]                     # pending: nothing runs or sends
    # the owner approves: the trial starts and the account runs
    owner = Api(webapp.app.test_client())
    assert owner.post(f"/admin/accounts/{acct['id']}/status", {"status": "active"}).get_json()["status"] == "active"
    row = pc.execute("SELECT * FROM accounts WHERE id=?", (acct["id"],)).fetchone()
    assert row["trial_ends_at"] and acct["id"] in db.accounts_to_run(pc)


def _active_customer(client, mail):  # noqa: F811
    signup(client)
    pc = webapp.platform_conn()
    post(client, "/api/v1/auth/verify", {"token": token_from(mail[0][2])})
    acct = pc.execute("SELECT id FROM accounts WHERE domain='rankstudio.example'").fetchone()["id"]
    accounts.set_status(pc, acct, "active")
    post(client, "/api/v1/auth/login", {"user": GOOD["email"], "password": GOOD["password"]})
    return acct


def test_suspend_blocks_the_app_and_ban_ends_everything(client, mail):  # noqa: F811
    acct = _active_customer(client, mail)
    pc = webapp.platform_conn()
    assert client.get("/api/v1/leads").status_code == 200
    accounts.set_status(pc, acct, "suspended", "high bounces")
    # suspension signs everyone out; after signing in again the app says why
    assert client.get("/api/v1/leads").status_code == 401
    post(client, "/api/v1/auth/login", {"user": GOOD["email"], "password": GOOD["password"]})
    r = client.get("/api/v1/leads")
    assert r.status_code == 403 and r.get_json()["error"] == "account_suspended"
    assert acct not in db.accounts_to_run(pc)
    accounts.set_status(pc, acct, "banned", "spam")
    assert client.get("/api/v1/auth/me").get_json()["authenticated"] is False
    r = post(client, "/api/v1/auth/login", {"user": GOOD["email"], "password": GOOD["password"]})
    assert r.status_code == 403 and r.get_json()["error"] == "banned"
    # the banned business can't come back with another address
    assert signup(webapp.app.test_client(), email="new@rankstudio.example").get_json()["error"] == "banned_domain"


def test_owner_account_cannot_be_changed(client):  # noqa: F811
    with pytest.raises(ValueError):
        accounts.set_status(webapp.platform_conn(), 1, "banned")


def test_password_reset_is_private_single_use_and_signs_out_other_sessions(client, mail, monkeypatch):  # noqa: F811
    _active_customer(client, mail)
    monkeypatch.setenv("APP_URL", "https://app.adxlead.example")
    other = webapp.app.test_client()
    post(other, "/api/v1/auth/login", {"user": GOOD["email"], "password": GOOD["password"]})
    assert other.get("/api/v1/leads").status_code == 200
    anon = webapp.app.test_client()
    csrf = anon.get("/api/v1/auth/me").get_json()["csrf"]
    assert post(anon, "/api/v1/auth/forgot", {"email": "nobody@nowhere.example"}).get_json() == {"ok": True}
    assert post(anon, "/api/v1/auth/forgot", {"email": GOOD["email"]}).get_json() == {"ok": True}
    kind, _to, link = mail[-1]
    assert kind == "reset" and link.startswith("https://app.adxlead.example/reset?token=")   # configured, never the Host header
    tok = token_from(link)
    assert post(anon, "/api/v1/auth/reset", {"token": tok, "password": "short"}).status_code == 400
    assert post(anon, "/api/v1/auth/reset", {"token": tok, "password": "green hills after rain"}).get_json() == {"ok": True}
    assert post(anon, "/api/v1/auth/reset", {"token": tok, "password": "another long password"}).status_code == 400
    assert other.get("/api/v1/leads").status_code == 401                                 # old sessions end
    assert post(client, "/api/v1/auth/login", {"user": GOOD["email"], "password": "green hills after rain"}).status_code == 200


def test_reset_requests_are_rate_limited(client, mail):  # noqa: F811
    _active_customer(client, mail)
    before = len(mail)
    anon = webapp.app.test_client()
    csrf = anon.get("/api/v1/auth/me").get_json()["csrf"]
    for _ in range(6):
        post(anon, "/api/v1/auth/forgot", {"email": GOOD["email"]}, headers={"X-CSRF-Token": csrf})
    assert len(mail) - before == 3


def test_customer_password_change_bumps_sessions(client, mail):  # noqa: F811
    _active_customer(client, mail)
    csrf = client.get("/api/v1/auth/me").get_json()["csrf"]
    other = webapp.app.test_client()
    post(other, "/api/v1/auth/login", {"user": GOOD["email"], "password": GOOD["password"]})
    r = post(client, "/api/v1/settings/password", {"current": GOOD["password"], "new": "a brand new long phrase"})
    assert r.get_json() == {"ok": True}
    assert client.get("/api/v1/leads").status_code == 200 and other.get("/api/v1/leads").status_code == 401


def test_customer_cannot_open_the_classic_dashboard(client, mail):  # noqa: F811
    _active_customer(client, mail)
    r = client.get("/classic/")
    assert r.status_code in (302, 303) and "/classic" not in (r.headers.get("Location") or "")


def test_account_status_changes_email_the_customer(platform_outbox, tmp_path):
    from salesagent import db as _db
    c = _db.connect(str(tmp_path / "s.db"))
    c.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'Studio', 'trial', ?, 'pending')", (_db.now(),))
    c.execute("INSERT INTO users (account_id, email, name, password_hash, email_verified_at, created_at) VALUES (2,'a@studio.example','A','x',?,?)", (_db.now(), _db.now()))
    c.execute("INSERT INTO users (account_id, email, name, password_hash, created_at) VALUES (2,'unverified@studio.example','B','x',?)", (_db.now(),))
    c.commit()
    accounts.set_status(c, 2, "active")
    assert [m[0] for m in platform_outbox] == ["a@studio.example"]
    assert "ready" in platform_outbox[0][1] and "free trial runs until" in platform_outbox[0][2]
    accounts.set_status(c, 2, "active")                      # no change: no email
    assert len(platform_outbox) == 1
    accounts.set_status(c, 2, "suspended", "Too many bounces")
    assert "paused" in platform_outbox[-1][1] and "Too many bounces" in platform_outbox[-1][2]
    accounts.set_status(c, 2, "active")
    assert "running again" in platform_outbox[-1][1]
    accounts.set_status(c, 2, "banned", "Spam")
    assert "closed" in platform_outbox[-1][1] and "no refund" in platform_outbox[-1][2]


def test_platform_mail_never_uses_a_customer_mailbox(monkeypatch):
    from salesagent import platform_mail as pm
    from salesagent.config import account_env
    monkeypatch.setenv("SMTP_HOST", "smtp.owner.example")
    monkeypatch.setenv("SMTP_USER", "sales@cloudesk.example")
    with account_env({"SMTP_HOST": "smtp.customer.example", "SMTP_USER": "c@cust.example", "__account__": "2"}):
        assert pm.mailbox()["smtp_host"] == "smtp.owner.example" and pm.mailbox()["from_name"] == "AdxLead"
        monkeypatch.setenv("PLATFORM_SMTP_HOST", "smtp.zoho.example")
        monkeypatch.setenv("PLATFORM_SMTP_USER", "no-reply@adxlead.example")
        monkeypatch.setenv("PLATFORM_SMTP_PASSWORD", "pw")
        mb = pm.mailbox()
        assert mb["smtp_host"] == "smtp.zoho.example" and mb["from_email"] == "no-reply@adxlead.example"


class _Resp:
    def __init__(self, code, data):
        self.status_code, self._d, self.text = code, data, str(data)

    def json(self):
        return self._d


def test_platform_mail_uses_resend_when_set(monkeypatch):
    from salesagent import platform_mail as pm
    for n in ("PLATFORM_SMTP_HOST", "PLATFORM_SMTP_USER", "PLATFORM_SMTP_PASSWORD"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("PLATFORM_RESEND_API_KEY", "re_test")
    monkeypatch.setenv("PLATFORM_FROM_EMAIL", "no-reply@adxlead.example")
    monkeypatch.setenv("PLATFORM_REPLY_TO", "support@adxlead.example")
    calls = []
    post = lambda url, **kw: calls.append((url, kw)) or _Resp(200, {"id": "em_1"})
    assert pm.provider() == "resend" and pm.configured()
    assert pm.send_resend("a@b.example", "Hi", "Body", http_post=post) == "em_1"
    url, kw = calls[0]
    assert url == "https://api.resend.com/emails" and kw["headers"]["Authorization"] == "Bearer re_test"
    assert kw["json"] == {"from": "AdxLead <no-reply@adxlead.example>", "to": ["a@b.example"], "subject": "Hi",
                          "text": "Body", "reply_to": "support@adxlead.example"}
    assert kw["headers"]["Idempotency-Key"]
    with pytest.raises(pm.PlatformMailError, match="403"):
        pm.send_resend("a@b.example", "Hi", "Body", http_post=lambda url, **kw: _Resp(403, {"message": "domain not verified"}))


def test_smtp_mail_carries_reply_to(monkeypatch):
    from salesagent import mailer
    sent = {}

    class FakeSSL:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, *a): pass
        def send_message(self, msg): sent["msg"] = msg

    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSSL)
    monkeypatch.setattr(mailer.net, "check_mail_host", lambda *a, **k: None)
    mb = {"own_server": True, "smtp_host": "smtp.hostinger.com", "smtp_port": "465", "smtp_user": "support@adxlead.example",
          "smtp_password": "pw", "from_email": "support@adxlead.example", "from_name": "AdxLead"}
    mailer.send("a@b.example", "Hi", "Body", mailbox=mb, reply_to="support@adxlead.example")
    assert sent["msg"]["Reply-To"] == "support@adxlead.example" and "AdxLead" in sent["msg"]["From"]


def test_admin_test_email_route(client, platform_outbox):  # noqa: F811
    from test_api import Api
    a = Api(client)
    assert a.post("/admin/platform-mail/test", {"to": "nope"}).status_code == 400
    r = a.post("/admin/platform-mail/test", {"to": "me@owner.example"})
    assert r.status_code == 200 and platform_outbox[-1][0] == "me@owner.example"


def test_open_signup_confirmed_email_starts_trial(client, mail):  # noqa: F811
    pc = webapp.platform_conn()
    assert signup(client).get_json() == {"ok": True}
    acct = pc.execute("SELECT * FROM accounts WHERE domain='rankstudio.example'").fetchone()
    assert acct["status"] == "pending" and acct["id"] not in db.accounts_to_run(pc)    # not before the email is confirmed
    assert post(client, "/api/v1/auth/verify", {"token": token_from(mail[0][2])}).get_json() == {"ok": True}
    row = pc.execute("SELECT * FROM accounts WHERE id=?", (acct["id"],)).fetchone()
    assert row["status"] == "active" and row["trial_ends_at"] and acct["id"] in db.accounts_to_run(pc)
    # a suspended account is never re-opened by confirming again
    accounts.set_status(pc, acct["id"], "suspended")
    uid = pc.execute("SELECT id FROM users WHERE account_id=?", (acct["id"],)).fetchone()["id"]
    assert accounts.auto_approve(pc, uid) is False
    owner = Api(webapp.app.test_client())
    assert owner.post("/admin/signup-auto-approve", {"on": False}).get_json()["on"] is False
    assert owner.get("/admin/overview").get_json()["platform"]["signup_auto_approve"] is False
