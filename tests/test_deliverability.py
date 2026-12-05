"""Mailbox deliverability: DNS health (SPF / DKIM / DMARC / MX) and automatic pause on high bounces."""
from datetime import datetime, timedelta, timezone

import pytest

from salesagent import campaigns, crypto, db, deliverability, mailboxes, mailer, notify

from test_pipeline import TUE_9AM_CHICAGO, make_lead
from salesagent.schedule import iso


def dns(records):
    return lambda name: records.get(name, [])


GOOD = {"acme.example": ["v=spf1 include:_spf.google.com ~all"], "_dmarc.acme.example": ["v=DMARC1; p=none"],
        "google._domainkey.acme.example": ["v=DKIM1; k=rsa; p=MIGf"]}


def check(records, host="smtp.gmail.com", domain="acme.example", mx=True):
    return deliverability.check_domain(domain, host, lookup=dns(records), has_mx=lambda d: mx)


def test_good_domain():
    r = check(GOOD)
    assert r["level"] == "ok" and not r["limited"] and r["dkim"]["selector"] == "google" and r["provider"] == "Google Workspace"


def test_missing_spf_and_dmarc_is_limited_with_fixes():
    r = check({})
    assert r["level"] == "bad" and r["limited"]
    fixes = {f["what"]: f for f in r["fixes"]}
    assert fixes["SPF"]["value"] == "v=spf1 include:_spf.google.com ~all"
    assert fixes["DMARC"]["host"] == "_dmarc" and "p=none" in fixes["DMARC"]["value"]
    assert "held to 10 a day" in r["summary"]


def test_spf_problems():
    assert check({**GOOD, "acme.example": ["v=spf1 a ~all", "v=spf1 mx ~all"]})["limited"]           # two records
    assert check({**GOOD, "acme.example": ["v=spf1 +all"]})["limited"]                             # anyone may send
    r = check({**GOOD, "acme.example": ["v=spf1 include:zoho.com ~all"]})                          # wrong provider
    assert r["level"] == "warning" and not r["limited"] and "_spf.google.com" in r["spf"]["warning"]


def test_dkim_not_found_is_only_a_warning_and_free_addresses_are_flagged():
    r = check({k: v for k, v in GOOD.items() if "_domainkey" not in k})
    assert r["level"] == "warning" and not r["limited"]
    free = deliverability.check_domain("gmail.com", "smtp.gmail.com", lookup=dns({}))
    assert free["free"] and free["limited"] and "own domain" in free["summary"]


def test_dns_failure_is_unknown_not_bad():
    def boom(name):
        raise deliverability.LookupFailed("timeout")
    r = deliverability.check_domain("acme.example", "", lookup=boom, has_mx=lambda d: True)
    assert r["level"] == "unknown" and not r["limited"]


def add_box(conn, user, limit=40):
    cur = conn.execute("INSERT INTO mailboxes (is_main, label, smtp_host, smtp_user, smtp_password, daily_limit, status, created_at, updated_at) "
                       "VALUES (0, ?, 'smtp.gmail.com', ?, ?, ?, 'active', ?, ?)", (user, user, crypto.encrypt("pw"), limit, db.now(), db.now()))
    conn.commit()
    return cur.lastrowid


def test_bad_domain_holds_the_mailbox_to_ten_a_day(conn, cfg):
    cfg["sending"]["warmup"] = None
    campaigns.ensure_default(conn, cfg)
    mailboxes.ensure_main(conn)
    mid = add_box(conn, "me@acme.example", 40)
    row = mailboxes.get(conn, mid)
    assert mailboxes.daily_cap(conn, row, cfg) == 40
    mailboxes.check(conn, row, lookup=dns({}))
    assert mailboxes.daily_cap(conn, mailboxes.get(conn, mid), cfg) == 10
    mailboxes.check(conn, mailboxes.get(conn, mid), lookup=dns(GOOD))
    assert mailboxes.daily_cap(conn, mailboxes.get(conn, mid), cfg) == 40


def test_high_bounce_rate_pauses_the_mailbox(conn, cfg, monkeypatch):
    alerts = []
    monkeypatch.setattr(notify, "owner", lambda subj, body, *a, **k: alerts.append(subj) or True)
    campaigns.ensure_default(conn, cfg)
    mailboxes.ensure_main(conn)
    mid = add_box(conn, "me@acme.example")
    now = datetime.now(timezone.utc)
    for i in range(20):
        lid = make_lead(conn, company=f"B{i}", domain=f"b{i}.example", email=f"x@b{i}.example", status="in_sequence")
        db.update_lead(conn, lid, mailbox_id=mid)
        db.add_message(conn, lid, "first", "hi", "b", status="sent", step=1, sent_at=iso(now - timedelta(days=1)))
        conn.execute("UPDATE messages SET mailbox_id=? WHERE lead_id=?", (mid, lid))
        if i < 1:
            db.set_status(conn, lid, "bounced")
    conn.commit()
    assert mailboxes.bounce_stats(conn, mailboxes.get(conn, mid)) == (20, 1)
    assert mailboxes.auto_pause(conn, cfg) == []                       # 5% is the limit, not over it
    lid = conn.execute("SELECT id FROM leads WHERE company='B1'").fetchone()[0]
    db.set_status(conn, lid, "bounced")
    assert mailboxes.auto_pause(conn, cfg) == [mid]                    # 10% -> paused
    row = mailboxes.get(conn, mid)
    assert row["status"] == "paused" and "2 of 20" in row["pause_reason"] and alerts == ["Mailbox paused: me@acme.example"]
    assert mailboxes.auto_pause(conn, cfg) == []                       # already paused: no second alert
