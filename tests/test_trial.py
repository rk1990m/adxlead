"""Trial plan: no searches (master data only), first 30 emails AI + automatic, then template + approval,
no AI on replies, one AI draft, 2 proposals, no bulk email, nothing new after it ends."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from salesagent import campaigns, closer, db, hunter, master, plans, sequencer, writer
from tests.test_pipeline import make_lead


def trial_account(conn, days_ago=0):
    created = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
    aid = conn.execute("INSERT INTO accounts (name, plan, created_at) VALUES ('Trial Co', 'trial', ?)", (created,)).lastrowid
    cid = conn.execute("INSERT INTO campaigns (name, status, is_default, pricing, settings, mailbox, account_id, created_at, updated_at) "
                       "VALUES ('Trial', 'active', 0, 'none', ?, '', ?, ?, ?)",
                       (json.dumps({"sources_own": True, "hunter": {"maps": {"niches": ["dentist"], "cities": ["Austin, TX"]}}}),
                        aid, created, created)).lastrowid
    conn.commit()
    return aid, cid


def test_rules_and_expiry(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    assert plans.rules(conn, 1) == {}                                 # owner: no extra rules
    aid, _ = trial_account(conn)
    r = plans.rules(conn, aid)
    assert r["ai_emails"] == 30 and r["search"] is False and r["expired"] is False
    old, _ = trial_account(conn, days_ago=15)
    assert plans.rules(conn, old)["expired"] is True


def test_first_30_emails_ai_and_automatic_then_template_and_approval(conn, cfg, monkeypatch):
    campaigns.ensure_default(conn, cfg)
    aid, cid = trial_account(conn)
    seen = []

    def fake_write(conn_, lead, step, c, prev=""):
        seen.append(bool(c.get("_no_ai")))
        return "Hi", "Body", {"score": 90, "ok": True, "notes": []}
    monkeypatch.setattr(writer, "write_reviewed", fake_write)
    now = datetime.now(timezone.utc)
    lid = make_lead(conn, status="ready", campaign_id=cid, company="T1 Co", domain="t1.example", website="http://t1.example", email="a@t1.example")
    sequencer.queue_step(conn, db.get_lead(conn, lid), 1, cfg, now)
    m = conn.execute("SELECT * FROM messages WHERE lead_id=?", (lid,)).fetchone()
    assert m["status"] == "approved" and seen == [False]               # early trial email: AI, goes by itself
    for i in range(29):
        db.add_message(conn, lid, "followup", "x", "y", status="sent")
    lid2 = make_lead(conn, status="ready", campaign_id=cid, company="T2 Co", domain="t2.example", website="http://t2.example", email="b@t2.example")
    sequencer.queue_step(conn, db.get_lead(conn, lid2), 1, cfg, now)
    m2 = conn.execute("SELECT * FROM messages WHERE lead_id=?", (lid2,)).fetchone()
    assert seen[-1] is True and m2["status"] == "draft" and "Trial" in m2["note"]


def test_expired_trial_queues_nothing(conn, cfg, monkeypatch):
    campaigns.ensure_default(conn, cfg)
    _, cid = trial_account(conn, days_ago=20)
    monkeypatch.setattr(writer, "write_reviewed", lambda *a, **k: pytest.fail("must not write"))
    lid = make_lead(conn, status="ready", campaign_id=cid, company="T3 Co", domain="t3.example", website="http://t3.example", email="c@t3.example")
    assert sequencer.queue_step(conn, db.get_lead(conn, lid), 1, cfg, datetime.now(timezone.utc)) is False


def test_trial_leads_come_from_master_only_never_the_owners(conn, cfg, monkeypatch):
    default = campaigns.ensure_default(conn, cfg)
    for i in range(4):
        master.upsert_company(conn, {"company": f"Smile {i}", "website": f"http://smile{i}.example", "domain": f"smile{i}.example", "city": "Austin, TX"},
                              source="maps", keyword="dentist", location="Austin, TX")
    conn.commit()
    owners = master.find_company(conn, domain="smile0.example")
    db.add_lead(conn, campaign_id=default, company="Smile 0", website="http://smile0.example", source="maps", company_id=owners["id"])
    aid, cid = trial_account(conn)
    monkeypatch.setattr(hunter, "_run_one", lambda *a, **k: pytest.fail("trial must not search"))
    monkeypatch.setattr(plans, "TRIAL", {**plans.TRIAL, "rules": {**plans.TRIAL["rules"], "leads": 2}})
    n = hunter.run(conn, cfg, campaign_id=cid)
    names = [r["company"] for r in conn.execute("SELECT company FROM leads WHERE campaign_id=?", (cid,))]
    assert n == 2 and "Smile 0" not in names


def test_no_ai_on_trial_replies(conn, cfg, monkeypatch):
    campaigns.ensure_default(conn, cfg)
    _, cid = trial_account(conn)
    lid = make_lead(conn, status="in_sequence", campaign_id=cid, company="T4 Co", domain="t4.example", website="http://t4.example", email="d@t4.example")
    monkeypatch.setattr(closer.llm, "available", lambda: True)
    monkeypatch.setattr(closer.llm, "ask_json", lambda *a, **k: pytest.fail("no AI on trial replies"))
    c = campaigns.for_lead(conn, cfg, db.get_lead(conn, lid))
    assert c["closer"]["auto_reply"] is False
    closer.analyse(conn, db.get_lead(conn, lid), "Sounds interesting, tell me more", cfg)


def test_one_ai_draft(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    aid, _ = trial_account(conn)
    plans.use_ai_draft(conn, aid)
    with pytest.raises(plans.NotInPlan):
        plans.use_ai_draft(conn, aid)
    plans.use_ai_draft(conn, 1)
    plans.use_ai_draft(conn, 1)                                        # owner: no limit
