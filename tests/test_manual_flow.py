"""The manual way: Find leads (with a count), Start sending (paced), named emails first, replies sent at once."""
from datetime import timedelta

from salesagent import auditor, campaigns, db, hunter, mailboxes, mailer, plans
from salesagent.schedule import iso
from test_api import Api, client  # noqa: F401  (fixture)
from test_campaigns import SEO, add_campaign, add_mailbox, queue_cold
from test_pipeline import TUE_9AM_CHICAGO, make_lead


def test_cold_emails_are_paced_per_mailbox(conn, cfg):
    cfg["sending"].update(warmup=None, gap_minutes=3)
    campaigns.ensure_default(conn, cfg)
    mailboxes.ensure_main(conn)
    a, b = add_mailbox(conn, "a@rank.example", 50), add_mailbox(conn, "b@rank.example", 50)
    cid = add_campaign(conn, mailboxes_=[a, b])
    queue_cold(conn, cid, 6, "p")
    sent = []
    sender = lambda to, s, body, irt=None, mailbox=None, **kw: sent.append(mailbox["smtp_user"]) or f"<{len(sent)}>"
    nop = lambda *_: None
    assert mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sender=sender, sleep=nop) == 2           # one per mailbox
    assert mailer.send_due(conn, cfg, TUE_9AM_CHICAGO + timedelta(minutes=1), sender=sender, sleep=nop) == 0   # too soon
    assert mailer.send_due(conn, cfg, TUE_9AM_CHICAGO + timedelta(minutes=3), sender=sender, sleep=nop) == 2
    assert sorted(set(sent)) == ["a@rank.example", "b@rank.example"]
    # a campaign can choose another gap
    s = campaigns.get(conn, cid)
    camp_settings = {**SEO, "sending": {"gap_minutes": 10}}
    conn.execute("UPDATE campaigns SET settings=? WHERE id=?", (__import__("json").dumps(camp_settings), s["id"]))
    conn.commit()
    assert mailer.send_due(conn, cfg, TUE_9AM_CHICAGO + timedelta(minutes=7), sender=sender, sleep=nop) == 0
    assert mailer.send_due(conn, cfg, TUE_9AM_CHICAGO + timedelta(minutes=13), sender=sender, sleep=nop) == 2


def test_replies_are_never_paced(conn, cfg):
    cfg["sending"]["gap_minutes"] = 30
    campaigns.ensure_default(conn, cfg)
    for i in range(3):
        lid = make_lead(conn, status="replied", company=f"R{i}", domain=f"r{i}.example", email=f"x@r{i}.example")
        db.add_message(conn, lid, "reply", "Re: hi", "thanks", status="approved")
    assert mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sender=lambda *a, **k: "<id>", sleep=lambda *_: None) == 3


def test_workday_window(cfg):
    from zoneinfo import ZoneInfo
    from salesagent.schedule import in_window
    m = campaigns.merged(cfg, {"id": 9, "settings": '{"sending": {"window": "workday"}}', "name": "x", "status": "active",
                               "account_id": 1, "is_default": 0, "mailbox_ids": None, "pricing": "none", "mode": "auto"})
    afternoon = TUE_9AM_CHICAGO + timedelta(hours=6)          # 15:00 in Chicago
    assert in_window(m, ZoneInfo("America/Chicago"), afternoon)
    assert not in_window(cfg, ZoneInfo("America/Chicago"), afternoon)     # default: the lead's morning


def test_send_now(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    lid = make_lead(conn, status="replied", company="Now", domain="now.example", email="x@now.example")
    mid = db.add_message(conn, lid, "reply", "Re: hi", "thanks", status="approved")
    assert mailer.send_now(conn, cfg, mid, sender=lambda *a, **k: "<id>") is True
    cold = db.add_message(conn, lid, "first", "hi", "body", status="approved", step=1)
    assert mailer.send_now(conn, cfg, cold, sender=lambda *a, **k: "<id>") is False                 # cold emails keep their pace

    def down(*a, **k):
        raise OSError("smtp down")
    mid2 = db.add_message(conn, lid, "reply", "Re: hi", "again", status="approved")
    assert mailer.send_now(conn, cfg, mid2, sender=down) is False
    assert conn.execute("SELECT status FROM messages WHERE id=?", (mid2,)).fetchone()[0] == "approved"   # stays queued


def test_named_people_come_first():
    found = ["info@acme.com", "rohit@acme.com", "ceo@acme.com", "hello@acme.com", "privacy@acme.com", "owner@gmail.com"]
    assert auditor.clean_emails(found, "acme.com")[:3] == ["ceo@acme.com", "rohit@acme.com", "info@acme.com"]


def test_team_pages_are_read_first():
    from bs4 import BeautifulSoup
    html = '<a href="/contact">Contact</a><a href="/about-us">About</a><a href="/our-team">Team</a><a href="/blog">Blog</a>'
    links = auditor.contact_links(BeautifulSoup(html, "html.parser"), "https://acme.com/")
    assert links[-1].endswith("/contact") and "/blog" not in str(links) and len(links) == 3


def test_find_target_and_scaling(conn, cfg, monkeypatch):
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn, settings={**SEO, "hunter": {"maps": {"niches": ["dentist"], "cities": ["Leeds"]}}})
    rows = [{"company": f"Co {i}", "website": f"https://co{i}.example", "niche": "dentist", "city": "Leeds", "source": "maps"}
            for i in range(50)]
    seen = {}

    def fake_maps(scfg):
        seen["per"] = scfg["hunter"]["maps"]["per_search"]
        yield from rows
    monkeypatch.setitem(hunter.SOURCES, "maps", fake_maps)
    for k in list(hunter.SOURCES):
        if k != "maps":
            monkeypatch.setitem(hunter.SOURCES, k, lambda scfg: iter(()))
    assert hunter.run(conn, cfg, campaign_id=cid, target=12) == 12                   # draft campaign, stops at the count
    assert seen["per"] >= 18
    assert conn.execute("SELECT COUNT(*) FROM leads WHERE campaign_id=?", (cid,)).fetchone()[0] == 12


def test_find_cap(conn, cfg):
    assert plans.find_cap(conn, 1, cfg) == plans.FIND_PER_CLICK_OWNER


def test_routes(client, monkeypatch):  # noqa: F811
    from salesagent.web import app as webapp
    a = Api(client)
    c = webapp.conn()
    cid = campaigns.default_id(c)
    calls = {}
    monkeypatch.setattr(hunter, "run", lambda conn, cfg, **kw: calls.setdefault("find", kw) and 0)
    r = a.post(f"/campaigns/{cid}/find", {"count": 50000})
    assert r.status_code == 202 and r.get_json()["count"] == plans.FIND_PER_CLICK_OWNER
    assert a.get(f"/campaigns/{cid}/find").get_json()["cap"] == plans.FIND_PER_CLICK_OWNER
    st = a.get(f"/campaigns/{cid}/sending").get_json()
    assert {"ready_leads", "waiting_approval", "queued", "per_day", "gap_minutes"} <= set(st)
    assert a.post(f"/campaigns/{cid}/start-sending", {}).status_code == 400                 # needs confirm
    lid = make_lead(c, status="in_sequence", company="Draft Co", domain="draft.example", email="d@draft.example", campaign_id=cid)
    db.add_message(c, lid, "first", "hi", "body", status="draft", step=1, scheduled_at=iso(TUE_9AM_CHICAGO))
    r = a.post(f"/campaigns/{cid}/start-sending", {"confirm": True})
    assert r.status_code == 202
    import time
    for _ in range(50):
        job = a.get(f"/jobs/{r.get_json()['job']['id']}").get_json()
        if job.get("job", job).get("status") != "running":
            break
        time.sleep(0.05)
    assert c.execute("SELECT status FROM messages WHERE lead_id=?", (lid,)).fetchone()[0] == "approved"
    assert campaigns.get(c, cid)["status"] == "active"


def test_start_sending_writes_emails_while_paused(conn, cfg):
    from salesagent import sequencer
    campaigns.ensure_default(conn, cfg)
    db.set_setting(conn, "autopilot_paused", "1")
    make_lead(conn, status="ready", company="Paused Co", domain="paused.example", email="a@paused.example")
    assert sequencer.tick(conn, cfg, TUE_9AM_CHICAGO) == 0                                   # the global pause holds
    assert sequencer.tick(conn, cfg, TUE_9AM_CHICAGO, write_when_paused=True) == 1           # Start sending writes them
    assert mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sender=lambda *a, **k: "<id>", sleep=lambda *_: None) == 0   # but nothing goes


def test_daily_goal_keeps_searching(conn, cfg, monkeypatch):
    import json
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn, settings={**SEO, "hunter": {"maps": {"niches": ["dentist"], "cities": ["Leeds"]}, "daily_leads": 7}})
    conn.execute("UPDATE campaigns SET status='active' WHERE id=?", (cid,))
    conn.commit()
    rows = [{"company": f"D {i}", "website": f"https://d{i}.example", "niche": "dentist", "city": "Leeds", "source": "maps"} for i in range(30)]
    for k in list(hunter.SOURCES):
        monkeypatch.setitem(hunter.SOURCES, k, (lambda scfg: iter(rows)) if k == "maps" else (lambda scfg: iter(())))
    hunter.run(conn, cfg, campaign_id=cid)
    assert conn.execute("SELECT COUNT(*) FROM leads WHERE campaign_id=?", (cid,)).fetchone()[0] == 7
    assert json.loads(campaigns.get(conn, cid)["settings"])["hunter"]["daily_leads"] == 7


def test_auto_goal_follows_the_mailboxes(conn, cfg):
    cfg["sending"].update(warmup=None, daily_limit=10)
    campaigns.ensure_default(conn, cfg)
    mailboxes.ensure_main(conn)
    a = add_mailbox(conn, "a@rank.example", 10)
    cid = add_campaign(conn, mailboxes_=[a])
    camp = campaigns.get(conn, cid)
    assert hunter.auto_goal(conn, cfg, camp) == int(-(-20 // hunter.DEFAULT_FIT))      # 2 days x 10 / 0.3
    for i in range(8):
        make_lead(conn, status="ready", company=f"W{i}", domain=f"w{i}.example", email=f"x@w{i}.example", campaign_id=cid)
    assert hunter.auto_goal(conn, cfg, camp) == int(-(-12 // hunter.DEFAULT_FIT))      # 8 already waiting
    for i in range(12):
        make_lead(conn, status="ready", company=f"V{i}", domain=f"v{i}.example", email=f"x@v{i}.example", campaign_id=cid)
    assert hunter.auto_goal(conn, cfg, camp) == 0                                       # enough waiting: no search
    b = add_mailbox(conn, "b@rank.example", 10)
    conn.execute("UPDATE campaigns SET mailbox_ids=? WHERE id=?", (f"[{a}, {b}]", cid))
    conn.commit()
    assert hunter.auto_goal(conn, cfg, campaigns.get(conn, cid)) > 0                   # more mailboxes, more leads


def test_start_sending_preview_writes_drafts_and_sends_nothing(conn, cfg):
    from salesagent import sequencer
    campaigns.ensure_default(conn, cfg)
    mailboxes.ensure_main(conn)
    cid = campaigns.default_id(conn)
    for i in range(5):
        make_lead(conn, status="ready", company=f"P{i}", domain=f"p{i}.example", email=f"x@p{i}.example", campaign_id=cid)
    cfg["autopilot"] = True                                       # even on autopilot the preview only writes drafts
    out = sequencer.preview(conn, cfg, cid, want=2, now=TUE_9AM_CHICAGO)
    assert len(out["emails"]) == 2 and all(e["status"] == "draft" and e["subject"] and e["to"] for e in out["emails"])
    assert out["ready_leads"] == 3 and out["waiting"] == 2
    assert mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sender=lambda *a, **k: "<id>", sleep=lambda *_: None) == 0
    again = sequencer.preview(conn, cfg, cid, want=2, now=TUE_9AM_CHICAGO)
    assert [e["id"] for e in again["emails"]] == [e["id"] for e in out["emails"]]   # no new emails written twice


def test_preview_route(client, monkeypatch):  # noqa: F811
    from salesagent.web import app as webapp
    a = Api(client)
    c = webapp.conn()
    cid = campaigns.default_id(c)
    assert a.post(f"/campaigns/{cid}/sending-preview", {}).get_json() == {"emails": [], "waiting": 0, "ready_leads": 0}
    assert a.post("/campaigns/99999/sending-preview", {}).status_code == 404
