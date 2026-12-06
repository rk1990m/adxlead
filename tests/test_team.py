"""Team members, invites, data export and closing an account."""
import io
import zipfile

import pytest
from werkzeug.security import generate_password_hash

from salesagent import campaigns, crypto, db, settings_store as ss
from salesagent.config import tenant_config
from salesagent.web import app as webapp
from test_api import Api, client, seed  # noqa: F401  (fixture)


@pytest.fixture
def studio(client, platform_outbox):  # noqa: F811
    """Customer account 2 on the Growth plan (3 seats) with its owner signed in."""
    Api(client)
    pc = webapp.platform_conn()
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status, domain) VALUES (2, 'Rank Studio', 'growth', ?, 'active', 'rankstudio.example')", (db.now(),))
    pc.execute("INSERT INTO users (account_id, email, name, password_hash, role, email_verified_at, created_at) VALUES "
               "(2,'priya@rankstudio.example','Priya',?, 'owner', ?,?)", (generate_password_hash("owner long password"), db.now(), db.now()))
    pc.commit()
    tc = db.connect_tenant(2, webapp.app.config["DB_PATH"])
    campaigns.ensure_default(tc, tenant_config())
    seed(tc, company="Their Lead Co", domain="theirlead.example", email="ceo@theirlead.example")
    ss.set_env_value(tc, "SMTP_PASSWORD", "mailbox-secret-pw")
    tc.commit()
    return {"pc": pc, "tc": tc, "outbox": platform_outbox, "h": login(client, "priya@rankstudio.example", "owner long password")}


def login(client, email, pw):  # noqa: F811
    client.post("/api/v1/auth/logout")
    r = client.post("/api/v1/auth/login", json={"user": email, "password": pw})
    assert r.status_code == 200, r.get_json()
    return {"X-CSRF-Token": r.get_json()["csrf"]}


def token_from(outbox):
    body = outbox[-1][2]
    return body.split("/invite?token=")[1].split()[0]


def test_invite_accept_member_rights_and_remove(client, studio):  # noqa: F811
    h = studio["h"]
    r = client.post("/api/v1/team/invite", json={"email": "Sam@Freelance.example"}, headers=h)
    assert r.status_code == 200 and r.get_json()["used"] == 2 and r.get_json()["seats"] == 3
    to, subject, body = studio["outbox"][-1]
    assert to == "sam@freelance.example" and "Join Rank Studio" in subject and "Priya has invited you" in body
    tok = token_from(studio["outbox"])
    assert tok not in str(studio["pc"].execute("SELECT * FROM invites").fetchall())        # only a hash is kept
    for bad, why in ({"email": "sam@freelance.example"}, "already_invited"), ({"email": "x@mailinator.com"}, "disposable"), \
                    ({"email": "priya@rankstudio.example"}, "exists"), ({"email": "nope"}, "bad_email"):
        assert client.post("/api/v1/team/invite", json=bad, headers=h).get_json()["error"] == why

    client.post("/api/v1/auth/logout")
    anon = webapp.app.test_client()
    assert anon.get(f"/api/v1/auth/invite?token={tok}").get_json() == {"email": "sam@freelance.example", "account": "Rank Studio"}
    csrf = anon.get("/api/v1/auth/me").get_json()["csrf"]
    ah = {"X-CSRF-Token": csrf}
    assert anon.post("/api/v1/auth/accept-invite", json={"token": tok, "name": "Sam", "password": "short", "accept_terms": True}, headers=ah).get_json()["error"] == "weak_password"
    assert anon.post("/api/v1/auth/accept-invite", json={"token": tok, "name": "Sam", "password": "a long member password", "accept_terms": False}, headers=ah).get_json()["error"] == "terms"
    assert anon.post("/api/v1/auth/accept-invite", json={"token": tok, "name": "Sam", "password": "a long member password", "accept_terms": True}, headers=ah).status_code == 200
    assert anon.post("/api/v1/auth/accept-invite", json={"token": tok, "name": "Sam", "password": "a long member password", "accept_terms": True}, headers=ah).get_json()["error"] == "bad_token"

    mh = login(client, "sam@freelance.example", "a long member password")
    me = client.get("/api/v1/auth/me").get_json()
    assert me["role"] == "member"
    assert [l["company"] for l in client.get("/api/v1/leads").get_json()["items"]] == ["Their Lead Co"]   # same account data
    assert client.post("/api/v1/team/invite", json={"email": "z@z.example"}, headers=mh).status_code == 403
    assert client.get("/api/v1/account/export").status_code == 403
    assert client.post("/api/v1/account/close", json={"confirm": True, "password": "x"}, headers=mh).status_code == 403
    assert client.post("/api/v1/billing/checkout", json={"plan": "agency", "currency": "USD"}, headers=mh).status_code == 403
    assert client.get("/api/v1/team").get_json()["can_manage"] is False

    h = login(client, "priya@rankstudio.example", "owner long password")
    sam = next(m for m in client.get("/api/v1/team").get_json()["members"] if m["role"] == "member")
    owner = next(m for m in client.get("/api/v1/team").get_json()["members"] if m["role"] == "owner")
    assert client.delete(f"/api/v1/team/members/{owner['id']}", headers=h).get_json()["error"] == "owner"
    assert client.delete(f"/api/v1/team/members/{sam['id']}", headers=h).status_code == 200
    other = webapp.app.test_client()
    assert other.post("/api/v1/auth/login", json={"user": "sam@freelance.example", "password": "a long member password"}).status_code == 401


def test_seat_limit_and_daily_cap(client, studio):  # noqa: F811
    h = studio["h"]
    for i in range(2):
        assert client.post("/api/v1/team/invite", json={"email": f"p{i}@team.example"}, headers=h).status_code == 200
    r = client.post("/api/v1/team/invite", json={"email": "p9@team.example"}, headers=h)
    assert r.get_json()["error"] == "no_seats" and "3 team members" in r.get_json()["message"]
    inv = client.get("/api/v1/team").get_json()["invites"][0]
    assert client.delete(f"/api/v1/team/invites/{inv['id']}", headers=h).get_json()["used"] == 2
    old = token_from(studio["outbox"])
    inv2 = client.get("/api/v1/team").get_json()["invites"][0]
    assert client.post(f"/api/v1/team/invites/{inv2['id']}/resend", headers=h).status_code == 200
    assert webapp.app.test_client().get(f"/api/v1/auth/invite?token={old}").status_code == 400      # old link stops


def test_customer_cannot_touch_another_accounts_team(client, studio):  # noqa: F811
    pc = studio["pc"]
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (3, 'Other', 'agency', ?, 'active')", (db.now(),))
    uid = pc.execute("INSERT INTO users (account_id, email, name, password_hash, role, email_verified_at, created_at) VALUES "
                     "(3,'boss@other.example','Boss','x','member',?,?)", (db.now(), db.now())).lastrowid
    iid = pc.execute("INSERT INTO invites (account_id, email, token_hash, created_at, expires_at) VALUES (3,'a@b.example','h',?, '2999-01-01')",
                     (db.now(),)).lastrowid
    pc.commit()
    h = studio["h"]
    assert client.delete(f"/api/v1/team/members/{uid}", headers=h).status_code == 400
    client.delete(f"/api/v1/team/invites/{iid}", headers=h)
    assert pc.execute("SELECT cancelled_at FROM invites WHERE id=?", (iid,)).fetchone()[0] is None
    assert pc.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone()


def test_export_has_data_but_no_secrets(client, studio):  # noqa: F811
    r = client.get("/api/v1/account/export")
    assert r.status_code == 200 and r.mimetype == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.data))
    names = z.namelist()
    assert "leads.csv" in names and "account.json" in names and "settings.csv" not in names
    everything = b"".join(z.read(n) for n in names)
    assert b"Their Lead Co" in everything and b"priya@rankstudio.example" in everything
    assert b"mailbox-secret-pw" not in everything and crypto.PREFIX.encode() not in everything
    assert client.get("/api/v1/account/export").status_code == 429                     # one export per 10 minutes


def test_close_account_deletes_data_and_frees_the_domain(client, studio):  # noqa: F811
    h = studio["h"]
    path = db.tenant_path(2, webapp.app.config["DB_PATH"])
    assert path.exists()
    assert client.post("/api/v1/account/close", json={"confirm": True, "password": "wrong"}, headers=h).get_json()["error"] == "bad_password"
    assert client.post("/api/v1/account/close", json={"password": "owner long password"}, headers=h).get_json()["error"] == "confirm"
    r = client.post("/api/v1/account/close", json={"confirm": True, "password": "owner long password"}, headers=h)
    assert r.status_code == 200
    assert not path.exists()
    pc = studio["pc"]
    acct = pc.execute("SELECT status, name, domain FROM accounts WHERE id=2").fetchone()
    assert acct["status"] == "closed" and acct["domain"] is None and acct["name"] == "Closed account"
    assert pc.execute("SELECT COUNT(*) FROM users WHERE account_id=2").fetchone()[0] == 0
    assert client.get("/api/v1/leads").status_code == 401                               # signed out
    with pytest.raises(db.AccountClosed):
        db.connect_tenant(2, webapp.app.config["DB_PATH"])                               # never recreated
    assert 2 not in db.accounts_to_run(pc)
