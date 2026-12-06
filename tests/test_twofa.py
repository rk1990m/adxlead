"""Two-step sign-in for the owner: setup, login with code, recovery codes, replay guard, turning it off."""
import time

from salesagent import twofa
from salesagent.web import app as webapp
from test_api import Api, client  # noqa: F401  (fixture)


def test_rfc6238_reference_codes():
    # RFC 6238 appendix B, SHA-1, secret "12345678901234567890" (6-digit truncation of the published values)
    import base64
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert twofa.code_at(secret, 59 // 30) == "287082"
    assert twofa.code_at(secret, 1111111109 // 30) == "081804"
    assert twofa.code_at(secret, 1234567890 // 30) == "005924"


def test_window_and_replay(monkeypatch):
    s = twofa.new_secret()
    now = 1_800_000_000
    assert twofa.match(s, twofa.code_at(s, now // 30 - 1), now) is not None      # 30 s clock drift is fine
    assert twofa.match(s, twofa.code_at(s, now // 30 - 3), now) is None          # older codes are not
    step = now // 30
    assert twofa.match(s, twofa.code_at(s, step), now, after=step) is None       # same code twice: refused


def login(client, **extra):
    client.post("/api/v1/auth/logout")
    return client.post("/api/v1/auth/login", json={"user": "admin", "password": "api-test-password", **extra})


def test_owner_setup_login_recovery_and_disable(client):  # noqa: F811
    a = Api(client)
    assert a.get("/settings/2fa").get_json() == {"enabled": False, "recovery_left": 0}
    st = a.post("/settings/2fa/start").get_json()
    assert st["uri"].startswith("otpauth://totp/AdxLead") and st["secret"] in st["uri"]
    assert a.post("/settings/2fa/confirm", {"code": "000000"}).status_code == 400
    r = a.post("/settings/2fa/confirm", {"code": twofa.code_at(st["secret"], int(time.time() // 30))}).get_json()
    codes = r["recovery_codes"]
    assert r["enabled"] and len(codes) == 10
    stored = webapp.platform_conn().execute("SELECT value FROM settings WHERE key='owner_2fa'").fetchone()[0]
    assert st["secret"] not in stored and codes[0] not in stored                   # encrypted, codes only hashed

    r = login(client)
    assert r.status_code == 401 and r.get_json()["error"] == "code_required"
    assert login(client, code="123456").get_json()["error"] == "bad_code"
    webapp._fails.clear()
    assert login(client, code=codes[0]).status_code == 200                          # a recovery code works once
    assert login(client, code=codes[0]).get_json()["error"] == "bad_code"
    webapp._fails.clear()
    assert login(client, code=codes[1].upper()).status_code == 200

    classic = client.application.test_client()
    r = classic.post("/classic/login", data={"user": "admin", "password": "api-test-password"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/login")         # no way around the code
    assert classic.get("/classic/").status_code == 302

    h = {"X-CSRF-Token": login(client, code=codes[2]).get_json()["csrf"]}
    assert client.post("/api/v1/settings/2fa/disable", json={"password": "wrong", "code": codes[3]}, headers=h).status_code == 400
    r = client.post("/api/v1/settings/2fa/disable", json={"password": "api-test-password", "code": codes[3]}, headers=h)
    assert r.status_code == 200 and r.get_json()["enabled"] is False
    assert login(client).status_code == 200
    webapp._fails.clear()


def test_customers_cannot_reach_owner_2fa(client):  # noqa: F811
    from test_isolation import sign_in_as
    from salesagent import db
    Api(client)
    pc = webapp.platform_conn()
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'C', 'starter', ?, 'active')", (db.now(),))
    pc.commit()
    db.connect_tenant(2, webapp.app.config["DB_PATH"])
    h = sign_in_as(client, 2)
    assert client.get("/api/v1/settings/2fa").status_code == 403
    assert client.post("/api/v1/settings/2fa/start", headers=h).status_code == 403
