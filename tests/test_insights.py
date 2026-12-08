from datetime import datetime, timedelta, timezone

from salesagent import db, insights
from salesagent.schedule import iso

NOW = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)


def lead(conn, n, source="maps", niche="dentist", city="Austin, TX"):
    return db.add_lead(conn, company=f"Co {source} {niche} {n}", website=f"https://co{source}{n}{niche.replace(' ', '')}.example",
                       source=source, niche=niche, city=city)


def emailed(conn, lid, when=None):
    mid = db.add_message(conn, lid, "first", "Hi", "Body", status="sent")
    conn.execute("UPDATE messages SET sent_at=? WHERE id=?", (iso(when or NOW - timedelta(days=2)), mid))


def replied(conn, lid, category="interested"):
    mid = db.add_message(conn, lid, "inbound", "Re: Hi", "Yes please", status="received")
    conn.execute("UPDATE messages SET category=?, created_at=? WHERE id=?", (category, iso(NOW - timedelta(days=1)), mid))


def status(conn, lid, s):
    db.set_status(conn, lid, s)
    conn.execute("UPDATE events SET created_at=? WHERE lead_id=? AND type=?", (iso(NOW - timedelta(days=1)), lid, f"status:{s}"))


def test_attribution_counts_meetings_and_picks_best_only_with_enough_emails(conn):
    for i in range(25):
        lid = lead(conn, i, "maps")
        emailed(conn, lid)
        if i < 2:
            replied(conn, lid, "not_interested")
    for i in range(20):
        lid = lead(conn, i, "hiring")
        emailed(conn, lid)
        if i < 4:
            replied(conn, lid)
        if i < 2:
            status(conn, lid, "meeting_booked")
        if i == 0:
            status(conn, lid, "won")
    a = insights.attribution(conn, days=30, now=NOW)
    rows = {r["source"]: r for r in a["rows"]}
    hiring = rows["Hiring signal (job posts)"]
    assert hiring["emailed"] == 20 and hiring["replied"] == 4 and hiring["meetings"] == 2 and hiring["won"] == 1
    assert hiring["reply_rate"] == 20 and hiring["meeting_rate"] == 10
    assert rows["Google Maps and directories"]["reply_rate"] == 8
    assert a["best"] == "Hiring signal (job posts)" and a["note"] is None
    assert a["rows"][0]["source"] == "Hiring signal (job posts)"       # winners first


def test_attribution_says_too_early_with_few_emails(conn):
    lid = lead(conn, 1, "funding")
    emailed(conn, lid)
    replied(conn, lid)
    a = insights.attribution(conn, days=30, now=NOW)
    assert a["best"] is None and "Too early" in a["note"]
    # inbound leads are never emailed first: their rates use leads found
    lid = lead(conn, 2, "inbound")
    replied(conn, lid)
    row = next(r for r in insights.attribution(conn, days=30, now=NOW)["rows"] if r["source"] == "Contacted you first")
    assert row["found"] == 1 and row["reply_rate"] == 100


def test_icp_uses_interested_until_three_wins_and_flags_untargeted(conn, cfg):
    from salesagent import campaigns
    campaigns.ensure_default(conn, cfg)
    camp = campaigns.all_campaigns(conn)[0]
    campaigns.set_status(conn, camp, "active")
    a = lead(conn, 1, niche="dentist")
    b = lead(conn, 2, niche="Physiotherapy clinic", city="Denver, CO")
    replied(conn, a)
    replied(conn, b)
    r = insights.icp(conn, cfg)
    assert r["basis"] == "interested" and r["count"] == 2 and "interested" in r["note"]
    names = {n["name"]: n for n in r["niches"]}
    assert names["dentist"]["targeted"] is True                 # in the campaign's maps niches (test config)
    assert names["Physiotherapy clinic"]["targeted"] is False
    assert {c["name"]: c["targeted"] for c in r["cities"]}["Denver, CO"] is False
    for i in range(3):
        status(conn, lead(conn, 10 + i, niche="law firm"), "won")
    r = insights.icp(conn, cfg)
    assert r["basis"] == "won" and r["count"] == 3 and r["niches"][0]["name"] == "law firm" and r["note"] is None


def test_icp_empty(conn):
    r = insights.icp(conn)
    assert r["basis"] is None and r["niches"] == []


def test_weekly_once_a_week_and_off_switch(conn, cfg):
    sent = []
    sender = lambda subject, body, cfg=None: sent.append(body) or True
    start = NOW - timedelta(days=7)
    assert insights.send_weekly(conn, cfg, now=start, sender=sender) is False      # no leads yet: nothing sent
    lid = lead(conn, 1)
    emailed(conn, lid)
    replied(conn, lid)
    assert insights.send_weekly(conn, cfg, now=start + timedelta(days=1), sender=sender) is False   # within the week
    assert insights.send_weekly(conn, cfg, now=NOW, sender=sender) is True
    assert "Replies: 1 (interested: 1)" in sent[0] and "Leads emailed for the first time: 1" in sent[0]
    assert "http" not in sent[0]
    assert insights.send_weekly(conn, cfg, now=NOW + timedelta(days=3), sender=sender) is False
    db.set_setting(conn, "weekly_report", "off")
    assert insights.send_weekly(conn, cfg, now=NOW + timedelta(days=30), sender=sender) is False
    assert len(sent) == 1


def test_weekly_quiet_week(conn):
    lead(conn, 1)
    conn.execute("UPDATE leads SET created_at=?", (iso(NOW - timedelta(days=40)),))
    assert "Nothing happened this week" in insights.weekly(conn, now=NOW)
