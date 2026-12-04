"""Campaigns: one per website/offer. Leads belong to one campaign and every agent uses its settings."""
import json

import pytest

from salesagent import campaigns, closer, crypto, db, deals, hunter, mailer, notify, sequencer, writer
from salesagent.schedule import iso

from test_pipeline import TUE_9AM_CHICAGO, make_lead

SEO = {"offer": {"company": "Rank Studio", "website": "https://rank.example", "one_liner": "Local SEO for clinics, paid monthly.",
                 "sender_name": "Asha", "call_to_action": "Want the full keyword list?", "banned_phrases": ["guaranteed #1"]},
       "hunter": {"maps": {"niches": ["physiotherapist"], "cities": ["Leeds, UK"]}},
       "sequence": {"followup_days": [2, 2, 5]}, "sending": {"daily_limit": 7}}


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://leads.example.com")


def add_campaign(conn, name="Rank Studio", settings=SEO, mailbox=None, pricing="none", status="active"):
    cur = conn.execute("INSERT INTO campaigns (name, status, is_default, pricing, settings, mailbox, created_at, updated_at) "
                       "VALUES (?,?,0,?,?,?,?,?)", (name, status, pricing, json.dumps(settings), json.dumps(mailbox or {}), db.now(), db.now()))
    conn.commit()
    return cur.lastrowid


def test_default_campaign_created_once_and_old_leads_joined(conn, cfg):
    old = make_lead(conn, company="Before Campaigns", domain="before.example", email="a@before.example")
    assert db.get_lead(conn, old)["campaign_id"] is None
    cid = campaigns.ensure_default(conn, cfg)
    assert campaigns.ensure_default(conn, cfg) == cid
    camp = campaigns.get(conn, cid)
    assert camp["name"] == "Cloudesk Work" and camp["pricing"] == "cloudesk" and camp["is_default"]
    assert db.get_lead(conn, old)["campaign_id"] == cid
    new = make_lead(conn, company="After", domain="after.example", email="b@after.example")
    assert db.get_lead(conn, new)["campaign_id"] == cid          # new leads default to it


def test_merge_overrides_and_sources(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn)
    m = campaigns.merged(cfg, campaigns.get(conn, cid))
    assert m["offer"]["company"] == "Rank Studio" and m["offer"]["postal_address"] == cfg["offer"]["postal_address"]
    assert "guaranteed #1" in m["offer"]["banned_phrases"] and "offshore" in m["offer"]["banned_phrases"]
    assert m["hunter"]["maps"]["enabled"] and m["hunter"]["maps"]["niches"] == ["physiotherapist"]
    assert not m["hunter"]["job_boards"]["enabled"] and not m["hunter"]["hiring"]["enabled"]   # not set up -> off
    assert m["sequence"]["followup_days"] == [2, 2, 5] and m["sending"]["daily_limit"] == 7
    # the main offer's words never leak into another business
    assert "proof_points" not in m["offer"] and "sender_title" not in m["offer"] and "booking_link" not in m["offer"]
    assert m["offer"]["sender_name"] == "Asha" and not m["qualifier"]["ideal_customer"]
    d = campaigns.merged(cfg, campaigns.get(conn, campaigns.default_id(conn)))
    assert d["offer"] == {**cfg["offer"], "banned_phrases": cfg["offer"]["banned_phrases"]}
    assert d["hunter"]["job_boards"]["enabled"]                  # default campaign keeps the main sources


def test_hunter_tags_leads_with_the_campaign_that_found_them(conn, cfg, monkeypatch):
    default = campaigns.ensure_default(conn, cfg)
    seo = add_campaign(conn)
    add_campaign(conn, name="Paused one", status="paused")

    def fake_maps(c):
        niche = c["hunter"]["maps"]["niches"][0]
        return [{"source": "maps", "company": f"{niche} co", "website": f"https://{niche.replace(' ', '')}.example"}]
    monkeypatch.setattr(hunter, "SOURCES", {"maps": fake_maps})
    assert hunter.run(conn, cfg) == 2
    by = {r["company"]: r["campaign_id"] for r in conn.execute("SELECT company, campaign_id FROM leads")}
    assert by == {"dentist co": default, "physiotherapist co": seo}
    assert hunter.run(conn, cfg) == 0                            # same businesses: never added twice


def test_writer_uses_campaign_offer_without_cloudesk_text(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn)
    lid = make_lead(conn, campaign_id=cid)
    for step in (1, 2, 3, 4, 5):
        subject, body = writer.write(conn, db.get_lead(conn, lid), step, cfg)
        assert "Cloudesk" not in body and "developer" not in body.lower() and "trial" not in body.lower()
        assert "Asha" in body and cfg["offer"]["postal_address"] in body and "unsubscribe" in body
    assert "Local SEO for clinics" in writer.write(conn, db.get_lead(conn, lid), 1, cfg)[1]
    lid2 = make_lead(conn, company="Dev Lead", domain="devlead.example", email="x@devlead.example")
    assert "dedicated developer" in writer.write(conn, db.get_lead(conn, lid2), 1, cfg)[1]   # Cloudesk Work unchanged


def test_paused_campaign_gets_no_new_emails(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn, status="paused")
    lid = make_lead(conn, status="ready", campaign_id=cid)
    other = make_lead(conn, status="ready", company="Other", domain="other.example", email="o@other.example")
    assert sequencer.tick(conn, cfg, TUE_9AM_CHICAGO) == 1
    assert db.get_lead(conn, lid)["status"] == "ready" and db.get_lead(conn, other)["status"] == "in_sequence"


def test_own_mailbox_used_and_capped_separately(conn, cfg, no_sleep):
    cfg["sending"]["warmup"] = None
    cfg["sending"]["daily_limit"] = 1
    campaigns.ensure_default(conn, cfg)
    box = {"from_name": "Asha", "from_email": "asha@rank.example", "smtp_host": "smtp.rank.example", "smtp_user": "asha@rank.example",
           "smtp_password": crypto.encrypt("pw-123")}
    cid = add_campaign(conn, mailbox=box, settings={**SEO, "sending": {"daily_limit": 2}})
    for i in range(3):
        for camp in (cid, None):
            lid = make_lead(conn, status="in_sequence", company=f"C{i}{camp}", domain=f"c{i}{camp}.example", email=f"p@c{i}{camp}.example",
                            campaign_id=camp, country="US", city="Chicago")
            db.add_message(conn, lid, "first", "hi", "body", status="approved", step=1, scheduled_at=iso(TUE_9AM_CHICAGO))
    calls = []
    mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sleep=lambda *_: None,
                    sender=lambda to, s, b, irt=None, mailbox=None: calls.append(mailbox) or f"<{len(calls)}>")
    own = [c for c in calls if c]
    assert len(own) == 2 and own[0]["smtp_password"] == "pw-123" and own[0]["from_email"] == "asha@rank.example"
    assert len([c for c in calls if c is None]) == 1             # main mailbox keeps its own limit of 1


def test_closer_reads_each_campaign_mailbox(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    add_campaign(conn, mailbox={"smtp_host": "smtp.rank.example", "smtp_user": "asha@rank.example", "smtp_password": crypto.encrypt("x")})
    seen = []
    closer.run(conn, cfg, fetch=lambda mailbox=None: seen.append((mailbox or {}).get("smtp_user", "main")) or iter(()))
    assert seen == ["main", "asha@rank.example"]


def test_no_price_list_means_no_proposal(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn)
    lid = make_lead(conn, status="interested", campaign_id=cid)
    with pytest.raises(deals.NoPriceList):
        deals.create_proposal(conn, lid, [{"role": "full-stack-developer", "seats": 1}], cfg)


def test_shared_main_mailbox_uses_main_limit(conn, cfg):
    cfg["sending"]["warmup"] = None
    cfg["sending"]["daily_limit"] = 1
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn, settings={**SEO, "sending": {"daily_limit": 50}})   # no own mailbox
    for i in range(3):
        lid = make_lead(conn, status="in_sequence", company=f"S{i}", domain=f"s{i}.example", email=f"p@s{i}.example",
                        campaign_id=cid, country="US", city="Chicago")
        db.add_message(conn, lid, "first", "hi", "body", status="approved", step=1, scheduled_at=iso(TUE_9AM_CHICAGO))
    sent = mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sleep=lambda *_: None, sender=lambda *a, **k: "<id>")
    assert sent == 1
