"""Plans: limits per account, owner unlimited, public plan list."""
import json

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


def test_monthly_new_leads_hold_at_send_time_even_after_bulk_approval(conn, cfg):
    """Drafts don't count toward the plan's new leads per month, so many drafts approved at once (Start sending)
    used to all go out. The send pass is the last gate: only `contacted_per_month` first emails are sent."""
    from salesagent import mailer
    from salesagent.schedule import iso
    from test_campaigns import SEO, add_campaign
    from test_pipeline import TUE_9AM_CHICAGO, make_lead
    cfg["sending"]["warmup"] = None
    cfg["sending"]["daily_limit"] = 50
    campaigns.ensure_default(conn, cfg)
    conn.execute("INSERT INTO accounts (id, name, plan, created_at) VALUES (2, 'Client', 'starter', ?)", (db.now(),))
    cid = add_campaign(conn, settings={**SEO, "sending": {"daily_limit": 50}})
    conn.execute("UPDATE campaigns SET account_id=2 WHERE id=?", (cid,))
    conn.commit()
    for i in range(4):
        lid = make_lead(conn, status="in_sequence", company=f"S{i}", domain=f"s{i}.example", email=f"p@s{i}.example",
                        campaign_id=cid, country="US", city="Chicago")
        db.add_message(conn, lid, "first", "hi", "body", status="approved", step=1, scheduled_at=iso(TUE_9AM_CHICAGO))
    import salesagent.plans as p
    orig = p.PLANS[0]["limits"]["contacted_per_month"]
    p.PLANS[0]["limits"]["contacted_per_month"] = 2
    try:
        sent = mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sleep=lambda *_: None, sender=lambda *a, **k: "<id>")
        assert sent == 2
        assert conn.execute("SELECT COUNT(*) FROM messages WHERE status='approved'").fetchone()[0] == 2    # wait for next month
        assert plans.first_emails_left(conn, 1) is None                        # the owner has no limit
    finally:
        p.PLANS[0]["limits"]["contacted_per_month"] = orig


def test_trial_sends_at_most_its_cold_emails_however_many_leads(conn, cfg):
    """Trial: any number of leads may be added, but only TRIAL rules 'emails' cold emails go out in total
    (firsts and follow-ups); the rest wait. Replies are never counted."""
    from salesagent import mailer
    from salesagent.schedule import iso
    from test_campaigns import SEO, add_campaign
    from test_pipeline import TUE_9AM_CHICAGO, make_lead
    cfg["sending"]["warmup"] = None
    cfg["sending"]["daily_limit"] = 50
    campaigns.ensure_default(conn, cfg)
    conn.execute("INSERT INTO accounts (id, name, plan, created_at) VALUES (2, 'Trial', 'trial', ?)", (db.now(),))
    cid = add_campaign(conn, settings={**SEO, "sending": {"daily_limit": 50}})
    conn.execute("UPDATE campaigns SET account_id=2 WHERE id=?", (cid,))
    conn.commit()
    for i in range(5):
        lid = make_lead(conn, status="in_sequence", company=f"T{i}", domain=f"t{i}.example", email=f"p@t{i}.example",
                        campaign_id=cid, country="US", city="Chicago")
        db.add_message(conn, lid, "followup" if i % 2 else "first", "hi", "body", status="approved", step=1,
                       scheduled_at=iso(TUE_9AM_CHICAGO))
    lid = make_lead(conn, status="replied", company="R", domain="r.example", email="p@r.example", campaign_id=cid, country="US", city="Chicago")
    db.add_message(conn, lid, "reply", "Re: hi", "Thanks", status="approved", step=0)
    import salesagent.plans as p
    orig = p.TRIAL["rules"]["emails"]
    p.TRIAL["rules"]["emails"] = 3
    try:
        sent = mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sleep=lambda *_: None, sender=lambda *a, **k: "<id>")
        assert sent == 4                                                # 3 cold emails + the reply
        assert plans.trial_emails_left(conn, 2) == 0
        assert conn.execute("SELECT COUNT(*) FROM messages WHERE status='approved'").fetchone()[0] == 2
        assert plans.trial_emails_left(conn, 1) is None                 # the owner has no such cap
    finally:
        p.TRIAL["rules"]["emails"] = orig


def test_mailboxes_over_the_plan_send_nothing(conn, cfg):
    """A plan with 1 mailbox (the trial): the main mailbox sends, a second one (added before a downgrade) never does."""
    from salesagent import mailboxes
    campaigns.ensure_default(conn, cfg)
    main = mailboxes.ensure_main(conn)
    conn.execute("INSERT INTO accounts (id, name, plan, created_at) VALUES (1, 'Owner', 'trial', ?) ON CONFLICT(id) DO UPDATE SET plan='trial'",
                 (db.now(),))
    conn.execute("INSERT INTO mailboxes (label, smtp_host, smtp_user, smtp_password, from_email, status, role, created_at, updated_at) "
                 "VALUES ('Extra', 'smtp.extra.example', 'x@extra.example', 'p', 'x@extra.example', 'active', 'cold', ?, ?)", (db.now(), db.now()))
    conn.commit()
    extra = conn.execute("SELECT * FROM mailboxes WHERE label='Extra'").fetchone()
    assert plans.mailbox_ids_in_plan(conn, 1) == {main}
    assert mailboxes.in_plan(conn, mailboxes.get(conn, main)) and not mailboxes.in_plan(conn, extra)
    camp = conn.execute("SELECT * FROM campaigns WHERE is_default=1").fetchone()
    conn.execute("UPDATE campaigns SET mailbox_ids=? WHERE id=?", (json.dumps([main, extra["id"]]), camp["id"]))
    camp = conn.execute("SELECT * FROM campaigns WHERE id=?", (camp["id"],)).fetchone()
    assert [r["id"] for r in mailboxes.for_campaign(conn, camp)] == [main]
    conn.execute("UPDATE accounts SET plan='owner' WHERE id=1")
    assert mailboxes.in_plan(conn, extra)                               # no limit: every mailbox sends
