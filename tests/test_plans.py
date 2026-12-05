"""Plans: limits per account, owner unlimited, public plan list."""
import pytest

from salesagent import campaigns, db, plans, sequencer
from salesagent.schedule import parse


def test_owner_has_no_limits(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    assert plans.for_account(conn, 1)["id"] == "owner"
    for _ in range(3):
        plans.check(conn, "campaigns")
    assert plans.room(conn, "contacted_per_month") is None


def test_starter_limits(conn, cfg):
    conn.execute("INSERT INTO accounts (id, name, plan, created_at) VALUES (2, 'Client', 'starter', ?)", (db.now(),))
    cid = conn.execute("INSERT INTO campaigns (name, status, is_default, pricing, settings, mailbox, account_id, created_at, updated_at) "
                       "VALUES ('C', 'active', 0, 'none', '{}', '{}', 2, ?, ?)", (db.now(), db.now())).lastrowid
    conn.commit()
    with pytest.raises(plans.LimitReached) as e:
        plans.check(conn, "campaigns", account_id=2)          # Starter: 1 campaign
    assert "Starter plan includes 1 campaigns" in str(e.value)
    # monthly new leads: with the room used up, step 1 isn't queued
    lid = db.add_lead(conn, source="maps", company="Acme", domain="acme.example", email="a@acme.example", campaign_id=cid, status="ready")
    import salesagent.plans as p
    orig = p.PLANS[0]["limits"]["contacted_per_month"]
    p.PLANS[0]["limits"]["contacted_per_month"] = 0
    try:
        assert sequencer.queue_step(conn, db.get_lead(conn, lid), 1, cfg, parse("2026-12-08T15:00:00+00:00")) is False
        assert conn.execute("SELECT COUNT(*) FROM messages WHERE lead_id=?", (lid,)).fetchone()[0] == 0
    finally:
        p.PLANS[0]["limits"]["contacted_per_month"] = orig


def test_public_plans_have_features():
    assert all(p["features"] and p["limits"]["contacted_per_month"] for p in plans.PLANS)
    custom = plans.all_plans({"saas": {"plans": [{"id": "starter", "price_usd": 59}]}})
    assert custom[0]["price_usd"] == 59 and custom[0]["features"]          # price changed, rest kept
