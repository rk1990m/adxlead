"""Misuse controls for customer accounts: prohibited content, spammy text, account health, platform switch."""
from datetime import datetime, timedelta, timezone

import pytest

from salesagent import abuse, accounts, campaigns, db, mailer
from salesagent.config import tenant_config


def test_prohibited_categories_are_recognised_without_false_alarms():
    assert abuse.prohibited("Guaranteed returns", "Double your bitcoin in a week") == "get-rich schemes"
    assert abuse.prohibited("Hi", "We run an online casino with sports betting") == "gambling"
    assert abuse.prohibited("Account notice", "Your account will be suspended, verify your password here") == "phishing"
    assert abuse.prohibited("Quick question", "We build React apps for crypto exchanges and fintech teams.") is None
    assert abuse.prohibited("Website", "Your booking page loads slowly on phones.") is None


@pytest.fixture
def world(tmp_path):
    plat = str(tmp_path / "sales.db")
    pc = db.connect(plat)
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'Cust', 'starter', ?, 'active')", (db.now(),))
    pc.commit()
    tc = db.connect_tenant(2, plat)
    campaigns.ensure_default(tc, tenant_config())
    return pc, tc


def _lead(tc, i):
    return db.add_lead(tc, source="maps", company=f"Co{i}", domain=f"co{i}.example", email=f"a@co{i}.example")


def test_prohibited_email_is_held_even_after_approval(world, monkeypatch):
    pc, tc = world
    lid = _lead(tc, 1)
    mid = db.add_message(tc, lid, "first", "Easy money", "Guaranteed profits with forex signals.", status="approved", step=1)
    sent, owner = [], []
    monkeypatch.setattr(mailer, "send", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(mailer.notify, "owner", lambda *a, **k: owner.append(a))
    mailer.send_due(tc, tenant_config())
    row = tc.execute("SELECT status, note FROM messages WHERE id=?", (mid,)).fetchone()
    assert row["status"] == "held" and "acceptable use" in row["note"] and sent == [] and owner


def _sent_with(tc, n, bounced=0, unsub=0):
    when = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for i in range(n):
        lid = _lead(tc, 100 + i)
        db.add_message(tc, lid, "first", "Hi", "Hello there, a short note.", status="sent", step=1, sent_at=when)
        if i < bounced:
            db.log_event(tc, lid, "status:bounced", "x")
        elif i < bounced + unsub:
            db.log_event(tc, lid, "status:unsubscribed", "x")


def test_healthy_account_keeps_running(world):
    pc, tc = world
    _sent_with(tc, 40, bounced=2, unsub=2)
    assert abuse.check_account(pc, 2, tc, notify_owner=lambda *a: None) is None
    assert pc.execute("SELECT status FROM accounts WHERE id=2").fetchone()[0] == "active"


def test_too_many_bounces_pause_the_account_and_sign_everyone_out(world):
    pc, tc = world
    pc.execute("INSERT INTO users (account_id, email, password_hash, created_at) VALUES (2, 'u@c.example', 'x', ?)", (db.now(),))
    pc.commit()
    _sent_with(tc, 40, bounced=6)
    told = []
    reason = abuse.check_account(pc, 2, tc, notify_owner=lambda *a: told.append(a))
    assert "bounced" in reason and told
    acct = pc.execute("SELECT status, status_reason FROM accounts WHERE id=2").fetchone()
    assert acct["status"] == "suspended" and "automatically" in acct["status_reason"]
    assert pc.execute("SELECT token_version FROM users WHERE account_id=2").fetchone()[0] == 1
    assert 2 not in db.accounts_to_run(pc)


def test_too_many_unsubscribes_pause_the_account(world):
    pc, tc = world
    _sent_with(tc, 40, unsub=6)
    assert "unsubscribed" in abuse.check_account(pc, 2, tc, notify_owner=lambda *a: None)


def test_small_numbers_are_not_judged_and_the_owner_is_never_paused(world):
    pc, tc = world
    _sent_with(tc, 10, bounced=5)
    assert abuse.check_account(pc, 2, tc, notify_owner=lambda *a: None) is None
    assert abuse.check_account(pc, 1, pc, notify_owner=lambda *a: None) is None


def test_platform_switch_stops_every_customer_account(world):
    pc, _tc = world
    assert db.accounts_to_run(pc) == [1, 2]
    db.set_setting(pc, "platform_paused", "1")
    assert db.accounts_to_run(pc) == [1]


def test_admin_switch_and_health_in_overview(tmp_path, monkeypatch):
    from test_api import Api
    from salesagent.web import app as webapp
    from salesagent import notify
    monkeypatch.setenv("DASHBOARD_USER", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "api-test-password")
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)
    webapp._conn = None
    webapp.app.config.update(TESTING=True, DB_PATH=str(tmp_path / "api.db"))
    a = Api(webapp.app.test_client())
    pc = webapp.platform_conn()
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'Cust', 'starter', ?, 'active')", (db.now(),))
    pc.commit()
    db.connect_tenant(2, str(tmp_path / "api.db"))
    assert a.post("/admin/customers-paused", {"paused": True}).get_json()["paused"] is True
    o = a.get("/admin/overview").get_json()
    assert o["platform"]["customers_paused"] is True
    cust = next(x for x in o["accounts"] if x["id"] == 2)
    assert cust["health"]["sent"] == 0 and o["limits"]["bounce"] == abuse.MAX_BOUNCE_RATE
    webapp._conn = None
