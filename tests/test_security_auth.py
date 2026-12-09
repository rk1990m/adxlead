"""Security review: sign-in, sessions and tenant isolation (attacks that worked before their fix).

- A removed team member's old cookie must not come back to life when SQLite hands the same user id to the next person.
- An account waiting for the owner's approval (pending) must not search or send by pressing the run buttons.
- A suspended account's owner must not change integrations through the owner-only routes.
- Two-step sign-in must fail closed when its saved secret can't be read.
"""
import pytest

from salesagent import db, twofa
from salesagent.web import app as webapp
from test_api import Api, client, seed  # noqa: F401  (fixture)
from test_isolation import sign_in_as, world  # noqa: F401  (fixture)


def _add_user(pc, account_id, email, role="member"):
    from werkzeug.security import generate_password_hash
    uid = pc.execute("INSERT INTO users (account_id, email, name, password_hash, role, email_verified_at, created_at) "
                     "VALUES (?,?,?,?,?,?,?)", (account_id, email, "Person", generate_password_hash("a long customer password"),
                                              role, db.now(), db.now())).lastrowid
    pc.commit()
    return uid


def _login(client, email):
    client.post("/api/v1/auth/logout")
    r = client.post("/api/v1/auth/login", json={"user": email, "password": "a long customer password"})
    assert r.status_code == 200, r.get_json()
    return {"X-CSRF-Token": r.get_json()["csrf"]}


def test_removed_member_cookie_does_not_return_when_the_user_id_is_reused(client, world):  # noqa: F811
    pc = webapp.platform_conn()
    owner_h = sign_in_as(client, 2)
    pc.execute("UPDATE users SET role='owner' WHERE email='user2@customer2.example'")
    pc.commit()
    member = _add_user(pc, 2, "removed@customer2.example")
    # the member signs in on their own browser and keeps the cookie
    other = webapp.app.test_client()
    _login(other, "removed@customer2.example")
    assert other.get("/api/v1/leads").status_code == 200
    # the account owner removes them ...
    client.post("/api/v1/auth/logout")
    owner_h = _login(client, "user2@customer2.example")
    assert client.delete(f"/api/v1/team/members/{member}", headers=owner_h).status_code == 200
    assert other.get("/api/v1/leads").status_code == 401
    # ... and later adds someone else: SQLite gives the new row the freed id
    new_uid = _add_user(pc, 2, "newhire@customer2.example")
    assert new_uid == member          # the id really is reused (no AUTOINCREMENT)
    # the old cookie must stay dead
    other = webapp.app.test_client()
    with other.session_transaction() as s:
        s.update(user="removed@customer2.example", uid=member, account_id=2, tv=0, csrf="x")
    assert other.get("/api/v1/leads").status_code == 401


def test_a_pending_account_cannot_search_or_send_with_the_run_buttons(client, world, monkeypatch):  # noqa: F811
    pc = webapp.platform_conn()
    pc.execute("UPDATE accounts SET status='pending', approved_at=NULL WHERE id=2")
    pc.commit()
    h = sign_in_as(client, 2)
    from salesagent import cli, hunter
    ran = []
    monkeypatch.setattr(cli, "work", lambda *a, **k: ran.append("work") or {})
    monkeypatch.setattr(cli, "find_and_prepare", lambda *a, **k: ran.append("find") or {})
    monkeypatch.setattr(hunter, "run", lambda *a, **k: ran.append("hunt") or 0)
    assert client.post("/api/v1/run/work", headers=h).status_code == 403
    assert client.post("/api/v1/run/find", headers=h).status_code == 403
    cid = world["tc"].execute("SELECT id FROM campaigns LIMIT 1").fetchone()[0]
    assert client.post(f"/api/v1/campaigns/{cid}/find", json={"count": 5}, headers=h).status_code == 403
    assert client.post(f"/api/v1/campaigns/{cid}/start-sending", json={"confirm": True}, headers=h).status_code == 403
    r = client.post("/api/v1/hunter/run", json={"sources": ["maps"]}, headers=h)
    assert r.status_code == 403
    assert ran == []
    # setting things up still works while waiting
    assert client.get("/api/v1/campaigns").status_code == 200


def test_a_suspended_owner_cannot_connect_integrations(client, world, monkeypatch):  # noqa: F811
    pc = webapp.platform_conn()
    sign_in_as(client, 2)
    pc.execute("UPDATE users SET role='owner' WHERE email='user2@customer2.example'")
    pc.execute("UPDATE accounts SET status='suspended' WHERE id=2")
    pc.commit()
    h = _login(client, "user2@customer2.example")
    r = client.post("/api/v1/crm/connect", json={"provider": "hubspot", "token": "pat-na1-x"}, headers=h)
    assert r.status_code == 403 and r.get_json()["error"] == "account_suspended"
    assert client.post("/api/v1/newsletter/domain", json={"domain": "customer2.example"}, headers=h).status_code == 403
    assert client.post("/api/v1/team/invite", json={"email": "a@customer2.example"}, headers=h).status_code == 403
    # the owner can still read their account, take their data out or close it
    assert client.get("/api/v1/account/export").status_code == 200


def test_two_step_sign_in_fails_closed_when_the_secret_cannot_be_read(client):  # noqa: F811
    Api(client)
    pc = webapp.platform_conn()
    db.set_setting(pc, twofa.KEY, "not-decryptable-garbage")
    assert twofa.enabled(pc) is True
    assert twofa.check(pc, "123456") is False
    client.post("/api/v1/auth/logout")
    r = client.post("/api/v1/auth/login", json={"user": "admin", "password": "api-test-password"})
    assert r.status_code == 401 and r.get_json()["error"] == "code_required"
    r = client.post("/api/v1/auth/login", json={"user": "admin", "password": "api-test-password", "code": "000000"})
    assert r.status_code == 401
    assert client.get("/api/v1/overview").status_code == 401


def test_an_account_cannot_take_over_another_accounts_public_link_token(world):  # noqa: F811
    pc = webapp.platform_conn()
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (3, 'Other', 'starter', ?, 'active')", (db.now(),))
    pc.commit()
    t3 = db.connect_tenant(3, world["path"])
    db.register_token(t3, "shared-token", "audit")
    t3.commit()
    db.register_token(world["tc"], "shared-token", "audit")     # account 2 tries to claim the same token
    world["tc"].commit()
    assert pc.execute("SELECT account_id FROM public_tokens WHERE token='shared-token'").fetchone()[0] == 3
    db.register_token(t3, "shared-token", "proposal")           # the holder itself may still update it
    t3.commit()
    assert pc.execute("SELECT kind FROM public_tokens WHERE token='shared-token'").fetchone()[0] == "proposal"


def test_padding_the_email_with_spaces_does_not_reset_the_per_user_lockout(client, world):  # noqa: F811
    sign_in_as(client, 2)
    client.post("/api/v1/auth/logout")
    for i in range(webapp.USER_MAX_FAILS):
        webapp._record_fail(f"user:user2@customer2.example")
    variant = "  User2@Customer2.example "
    r = client.post("/api/v1/auth/login", json={"user": variant, "password": "a long customer password"})
    assert r.status_code == 429
