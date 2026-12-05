"""Campaigns: one per website/offer. Leads belong to one campaign and every agent uses its settings."""
import json

import pytest
import responses

from salesagent import campaigns, closer, crypto, db, deals, hunter, mailboxes, mailer, notify, payments, pricing, sequencer, site_import, writer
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


def add_campaign(conn, name="Rank Studio", settings=SEO, pricing="none", status="active", mode="settings", mailboxes_=None,
                 price_list=None, payment=None, currency="USD"):
    cur = conn.execute("INSERT INTO campaigns (name, status, is_default, pricing, settings, mailbox, mode, mailbox_ids, price_list, payment, currency, "
                       "created_at, updated_at) VALUES (?,?,0,?,?,'{}',?,?,?,?,?,?,?)",
                       (name, status, pricing, json.dumps(settings), mode, json.dumps(mailboxes_ or []), json.dumps(price_list or []),
                        json.dumps(payment or {}), currency, db.now(), db.now()))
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
    assert hunter.run(conn, cfg) == 1
    by = {r["company"]: r["campaign_id"] for r in conn.execute("SELECT company, campaign_id FROM leads")}
    assert by == {"physiotherapist co": seo}        # Cloudesk Work sells developers: its playbook skips Google Maps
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


def add_mailbox(conn, user, limit=None):
    cur = conn.execute("INSERT INTO mailboxes (is_main, label, from_name, from_email, smtp_host, smtp_user, smtp_password, daily_limit, status, "
                       "created_at, updated_at) VALUES (0, ?, 'Asha', ?, 'smtp.rank.example', ?, ?, ?, 'active', ?, ?)",
                       (user, user, user, crypto.encrypt("pw-" + user), limit, db.now(), db.now()))
    conn.commit()
    return cur.lastrowid


def queue_cold(conn, cid, n, prefix):
    ids = []
    for i in range(n):
        lid = make_lead(conn, status="in_sequence", company=f"{prefix}{i}", domain=f"{prefix}{i}.example", email=f"p@{prefix}{i}.example",
                        campaign_id=cid, country="US", city="Chicago")
        db.add_message(conn, lid, "first", "hi", "body", status="approved", step=1, scheduled_at=iso(TUE_9AM_CHICAGO))
        ids.append(lid)
    return ids


def test_campaign_rotates_its_mailboxes_and_keeps_one_per_lead(conn, cfg):
    cfg["sending"]["warmup"] = None
    campaigns.ensure_default(conn, cfg)
    mailboxes.ensure_main(conn)
    a, b = add_mailbox(conn, "a@rank.example", 1), add_mailbox(conn, "b@rank.example", 1)
    cid = add_campaign(conn, mailboxes_=[a, b])
    leads = queue_cold(conn, cid, 3, "r")
    calls = []
    sender = lambda to, s, body, irt=None, mailbox=None, **kw: calls.append((to, mailbox["smtp_user"], mailbox["smtp_password"])) or f"<{len(calls)}>"
    assert mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sleep=lambda *_: None, sender=sender) == 2   # each mailbox: 1 a day
    assert sorted(c[1] for c in calls) == ["a@rank.example", "b@rank.example"] and calls[0][2].startswith("pw-")
    first_lead = db.get_lead(conn, leads[0])
    assert first_lead["mailbox_id"] in (a, b)
    # the follow-up to that lead goes from the same mailbox even when the other has room
    db.add_message(conn, leads[0], "reply", "Re: hi", "thanks", status="approved")
    calls.clear()
    mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sleep=lambda *_: None, sender=sender)
    assert calls and calls[0][1] == mailboxes.get(conn, first_lead["mailbox_id"])["smtp_user"]


def test_main_mailbox_keeps_settings_limit(conn, cfg):
    cfg["sending"]["warmup"] = None
    cfg["sending"]["daily_limit"] = 1
    campaigns.ensure_default(conn, cfg)
    mailboxes.ensure_main(conn)
    cid = add_campaign(conn, settings={**SEO, "sending": {"daily_limit": 50}})   # uses the main mailbox
    queue_cold(conn, cid, 3, "m")
    assert mailer.send_due(conn, cfg, TUE_9AM_CHICAGO, sleep=lambda *_: None, sender=lambda *a, **k: "<id>") == 1


def test_closer_reads_every_mailbox(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    mailboxes.ensure_main(conn)
    add_mailbox(conn, "asha@rank.example")
    seen = []
    closer.run(conn, cfg, fetch=lambda mailbox=None: seen.append((mailbox or {}).get("smtp_user", "main")) or iter(()))
    assert seen == ["main", "asha@rank.example"]


def test_draft_and_stopped_campaigns_send_nothing_and_restart_resumes(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn, status="draft")
    lid = make_lead(conn, status="ready", campaign_id=cid)
    assert sequencer.tick(conn, cfg, TUE_9AM_CHICAGO) == 0
    campaigns.set_status(conn, campaigns.get(conn, cid), "active")
    assert sequencer.tick(conn, cfg, TUE_9AM_CHICAGO) == 1
    assert campaigns.set_status(conn, campaigns.get(conn, cid), "stopped") == 1      # queued email 1 cancelled
    assert db.get_lead(conn, lid)["status"] == "ready"
    campaigns.set_status(conn, campaigns.get(conn, cid), "active")
    assert sequencer.tick(conn, cfg, TUE_9AM_CHICAGO) == 1


def test_manual_mode_makes_drafts_and_escalates_replies(conn, cfg, monkeypatch):
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn, mode="manual")
    lid = make_lead(conn, status="ready", campaign_id=cid)
    sequencer.tick(conn, cfg, TUE_9AM_CHICAGO)
    assert conn.execute("SELECT status FROM messages WHERE lead_id=? AND kind='first'", (lid,)).fetchone()[0] == "draft"
    monkeypatch.setattr(closer, "analyse", lambda *a: {"category": "interested", "confidence": 0.99, "needs_human": False,
                                                        "reason": "", "reply": "Great, here is my link."})
    closer.handle_reply(conn, db.get_lead(conn, lid), {"subject": "Re", "body": "Yes", "message_id": "<x>", "in_reply_to": ""}, cfg, TUE_9AM_CHICAGO)
    assert conn.execute("SELECT status FROM messages WHERE lead_id=? AND kind='reply'", (lid,)).fetchone()[0] == "escalated"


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


PRICES = [{"id": "setup", "name": "SEO setup", "price": 500, "billing": "one_time", "description": "Audit and fixes"},
          {"id": "monthly", "name": "Monthly SEO", "price": 300, "billing": "monthly", "description": ""}]


def test_own_price_list_proposal_with_bank_transfer(conn, cfg):
    cfg["deals"]["max_extra_discount"] = 10
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn, pricing="list", price_list=PRICES, currency="GBP",
                       payment={"provider": "manual", "instructions": "Bank: Example Bank, account 0000"})
    lid = make_lead(conn, status="interested", campaign_id=cid)
    did = deals.create_proposal(conn, lid, [], cfg, items=[{"id": "setup"}, {"id": "monthly", "qty": 2}], extra_discount_percent=25)
    q = deals.get_deal(conn, did)["quote"]
    assert q["kind"] == "list" and q["subtotal"] == 1100 and q["discounts"][0]["percent"] == 10   # capped at 10%
    assert q["first_payment"] == 990 and q["recurring"] == [{"billing": "monthly", "label": "per month", "amount": 600}]
    assert deals.send_proposal(conn, did, cfg) is None
    body = conn.execute("SELECT body FROM messages WHERE kind='proposal'").fetchone()[0]
    assert "£990.00" in body and "Bank: Example Bank" in body and "Cloudesk" not in body
    deal = deals.get_deal(conn, did)
    assert deal["payment_provider"] == "manual" and deals.tick(conn, cfg) == (0, 0)


@responses.activate
def test_stripe_checkout_with_subscription_items_and_discount(conn, cfg, monkeypatch):
    from urllib.parse import parse_qs
    cfg["deals"]["max_extra_discount"] = 10
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn, pricing="list", price_list=PRICES, currency="GBP",
                       payment={"provider": "stripe", "stripe_secret": crypto.encrypt("sk_test_1")})
    lid = make_lead(conn, status="interested", campaign_id=cid)
    did = deals.create_proposal(conn, lid, [], cfg, items=[{"id": "setup"}, {"id": "monthly", "qty": 2}], extra_discount_percent=10)
    url = deals.send_proposal(conn, did, cfg)
    deal = deals.get_deal(conn, did)
    assert url == f"https://leads.example.com/pay/{deal['token']}" and deal["payment_meta"]["checkout"]
    assert "charged automatically" in conn.execute("SELECT body FROM messages WHERE kind='proposal'").fetchone()[0]
    responses.post("https://api.stripe.com/v1/coupons", json={"id": "co_1"})
    responses.post("https://api.stripe.com/v1/checkout/sessions", json={"id": "cs_1", "url": "https://checkout.stripe.com/c/cs_1"})
    lead = db.get_lead(conn, lid)
    sid, curl, coupon = payments.stripe_checkout(deal, lead, campaigns.for_lead(conn, cfg, lead), campaigns.get(conn, cid))
    assert (sid, coupon) == ("cs_1", "co_1")
    assert parse_qs(responses.calls[0].request.body)["duration"] == ["once"]
    body = parse_qs(responses.calls[1].request.body)
    assert body["mode"] == ["subscription"] and body["discounts[0][coupon]"] == ["co_1"]
    assert body["line_items[0][price_data][unit_amount]"] == ["50000"] and "line_items[0][price_data][recurring][interval]" not in body
    assert body["line_items[1][price_data][recurring][interval]"] == ["month"] and body["line_items[1][quantity]"] == ["2"]
    assert body["line_items[1][price_data][currency]"] == ["gbp"]
    deals.save_meta(conn, did, {**deal["payment_meta"], "stripe_sessions": ["cs_1"]})
    responses.get("https://api.stripe.com/v1/checkout/sessions/cs_1", json={"status": "complete", "payment_status": "paid", "subscription": "sub_9"})
    assert deals.tick(conn, cfg)[0] == 1
    assert db.get_lead(conn, lid)["status"] == "won" and deals.get_deal(conn, did)["payment_meta"]["subscription_id"] == "sub_9"


@responses.activate
def test_razorpay_subscription_with_one_time_addon(conn, cfg):
    import json as _json
    cfg["deals"]["max_extra_discount"] = 10
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn, pricing="list", price_list=PRICES, currency="INR",
                       payment={"provider": "razorpay", "razorpay_key_id": "rzp_test_k", "razorpay_key_secret": crypto.encrypt("s")})
    lid = make_lead(conn, status="interested", campaign_id=cid)
    did = deals.create_proposal(conn, lid, [], cfg, items=[{"id": "setup"}, {"id": "monthly"}], extra_discount_percent=10)
    responses.post("https://api.razorpay.com/v1/plans", json={"id": "plan_1"})
    responses.post("https://api.razorpay.com/v1/subscriptions", json={"id": "sub_1", "short_url": "https://rzp.io/i/sub"})
    assert deals.send_proposal(conn, did, cfg) == "https://rzp.io/i/sub"
    plan = _json.loads(responses.calls[0].request.body)
    sub = _json.loads(responses.calls[1].request.body)
    assert plan["period"] == "monthly" and plan["item"]["amount"] == 30000 and plan["item"]["currency"] == "INR"
    assert sub["plan_id"] == "plan_1" and sub["addons"][0]["item"]["amount"] == 42000   # 500 one-time - 80 discount
    responses.get("https://api.razorpay.com/v1/subscriptions/sub_1", json={"status": "active"})
    assert deals.tick(conn, cfg)[0] == 1 and db.get_lead(conn, lid)["status"] == "won"


def test_monthly_and_yearly_cant_share_a_subscription(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    plist = PRICES + [{"id": "yearly", "name": "Hosting", "price": 100, "billing": "yearly", "description": ""}]
    cid = add_campaign(conn, pricing="list", price_list=plist, payment={"provider": "stripe", "stripe_secret": crypto.encrypt("sk")})
    lid = make_lead(conn, status="interested", campaign_id=cid)
    did = deals.create_proposal(conn, lid, [], cfg, items=[{"id": "monthly"}, {"id": "yearly"}])
    assert deals.get_deal(conn, did)["quote"]["warning"]
    with pytest.raises(RuntimeError, match="separate proposals"):
        deals.send_proposal(conn, did, cfg)


def test_bank_transfer_subscription_gets_renewal_reminders(conn, cfg):
    from datetime import timedelta
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn, pricing="list", price_list=PRICES, payment={"provider": "manual", "instructions": "Bank: Example Bank"}, mode="auto")
    lid = make_lead(conn, status="interested", campaign_id=cid)
    did = deals.create_proposal(conn, lid, [], cfg, items=[{"id": "monthly"}])
    deals.send_proposal(conn, did, cfg)
    assert "send a reminder" in conn.execute("SELECT body FROM messages WHERE kind='proposal'").fetchone()[0]
    deals.mark_won(conn, deals.get_deal(conn, did), cfg, "Bank transfer", now=TUE_9AM_CHICAGO)
    due = deals.get_deal(conn, did)["payment_meta"]["renewals"]["monthly"]
    from salesagent.schedule import parse
    assert 28 <= (parse(due) - TUE_9AM_CHICAGO).days <= 31                         # same day next month
    assert deals.renewals(conn, cfg, TUE_9AM_CHICAGO + timedelta(days=10)) == 0
    assert deals.renewals(conn, cfg, TUE_9AM_CHICAGO + timedelta(days=32)) == 1
    msg = conn.execute("SELECT status, body FROM messages WHERE kind='renewal'").fetchone()
    assert msg["status"] == "approved" and "monthly payment" in msg["body"] and "Bank: Example Bank" in msg["body"]
    assert deals.renewals(conn, cfg, TUE_9AM_CHICAGO + timedelta(days=33)) == 0     # next one is a month later


def test_price_file_import_xlsx_and_csv(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["Service", "Price (USD)", "Billing", "Details"])
    ws.append(["Logo design", "$1,200", "one-time", "3 concepts"])
    ws.append(["Retainer", 900, "Monthly", ""])
    path = tmp_path / "prices.xlsx"
    wb.save(path)
    items = site_import.parse_price_file("prices.xlsx", path.read_bytes())
    assert [(i["name"], i["price"], i["billing"]) for i in items] == [("Logo design", 1200.0, "one_time"), ("Retainer", 900.0, "monthly")]
    items = site_import.parse_price_file("p.csv", b"name,price,billing\nAudit,99,once\n")
    assert items[0]["billing"] == "one_time"
    with pytest.raises(site_import.ImportError_):
        site_import.parse_price_file("p.pdf", b"x")
    with pytest.raises(site_import.ImportError_):
        site_import.parse_price_file("p.csv", b"name,price\nAudit,free\n")


def test_replies_go_from_the_warm_mailbox(conn, cfg, monkeypatch):
    from salesagent import crypto, mailboxes, mailer
    import json as _json
    c = campaigns.ensure_default(conn, cfg)
    mailboxes.ensure_main(conn)
    warm = conn.execute("INSERT INTO mailboxes (is_main, label, from_email, smtp_host, smtp_port, smtp_user, smtp_password, status, created_at, updated_at) "
                        "VALUES (0, 'Main domain', 'rohit@cloudesk.example', 'smtp.example.com', '587', 'rohit@cloudesk.example', ?, 'active', ?, ?)",
                        (crypto.encrypt("pw"), db.now(), db.now())).lastrowid
    camp = campaigns.get(conn, c)
    s = _json.loads(camp["settings"] or "{}")
    s.setdefault("sending", {})["reply_mailbox_id"] = warm
    conn.execute("UPDATE campaigns SET settings=? WHERE id=?", (_json.dumps(s), c))
    conn.commit()
    lid = make_lead(conn, campaign_id=c)
    db.update_lead(conn, lid, mailbox_id=mailboxes.main_id(conn))
    db.add_message(conn, lid, "reply", "Re: hi", "Thanks!", status="approved", in_reply_to="<x@them>")
    used = []
    monkeypatch.setattr(mailer.net, "check_mail_host", lambda *a, **k: None)
    mailer.send_due(conn, cfg, sender=lambda to, s, b, irt=None, mailbox=None, **kw: used.append(mailbox) or "<id>", sleep=lambda *_: None)
    assert used and used[0]["from_email"] == "rohit@cloudesk.example"
    assert db.get_lead(conn, lid)["mailbox_id"] == mailboxes.main_id(conn)      # cold mailbox stays the lead's own


def test_hot_leads_mailbox_from_settings(conn, cfg, monkeypatch):
    """A mailbox marked 'replies' in Settings answers hot leads for every campaign and never sends cold emails."""
    from salesagent import crypto, mailboxes, mailer
    c = campaigns.ensure_default(conn, cfg)
    main = mailboxes.ensure_main(conn)
    hot = conn.execute("INSERT INTO mailboxes (is_main, label, from_email, smtp_host, smtp_port, smtp_user, smtp_password, role, status, created_at, updated_at) "
                       "VALUES (0, 'Hot leads', 'rohit@cloudesk.example', 'smtp.example.com', '587', 'rohit@cloudesk.example', ?, 'replies', 'active', ?, ?)",
                       (crypto.encrypt("pw"), db.now(), db.now())).lastrowid
    camp = campaigns.get(conn, c)
    assert [b["id"] for b in mailboxes.for_campaign(conn, camp)] == [main]          # cold pool: main only
    conn.execute("UPDATE campaigns SET mailbox_ids=? WHERE id=?", (f"[{main}, {hot}]", c))
    conn.commit()
    assert [b["id"] for b in mailboxes.for_campaign(conn, campaigns.get(conn, c))] == [main]   # even when picked
    assert mailboxes.reply_mailbox(conn)["id"] == hot
    lid = make_lead(conn, campaign_id=c)
    db.update_lead(conn, lid, mailbox_id=main)
    db.add_message(conn, lid, "reply", "Re: hi", "Thanks!", status="approved", in_reply_to="<x@them>")
    used = []
    monkeypatch.setattr(mailer.net, "check_mail_host", lambda *a, **k: None)
    mailer.send_due(conn, cfg, sender=lambda to, s, b, irt=None, mailbox=None, **kw: used.append(mailbox) or "<id>", sleep=lambda *_: None)
    assert used and used[0]["from_email"] == "rohit@cloudesk.example"
    # main switched to hot-leads too: no cold mailbox is left, so cold emails have nowhere to go
    conn.execute("UPDATE mailboxes SET role='replies' WHERE id=?", (main,))
    conn.execute("UPDATE campaigns SET mailbox_ids='[]' WHERE id=?", (c,))
    conn.commit()
    assert mailboxes.for_campaign(conn, campaigns.get(conn, c)) == []


def test_campaign_shares_hot_leads_across_several_mailboxes(conn, cfg, monkeypatch):
    """A campaign can pick several hot leads mailboxes (an agency with 2-3 people): new hot leads are shared out,
    each lead keeps the person who first answered it, and none of them sends that campaign's cold emails."""
    from salesagent import crypto, mailboxes, mailer
    import json as _json
    c = campaigns.ensure_default(conn, cfg)
    main = mailboxes.ensure_main(conn)

    def box(addr, role="cold"):
        return conn.execute("INSERT INTO mailboxes (is_main, label, from_email, smtp_host, smtp_port, smtp_user, smtp_password, role, status, created_at, updated_at) "
                            "VALUES (0, ?, ?, 'smtp.example.com', '587', ?, ?, ?, 'active', ?, ?)",
                            (addr, addr, addr, crypto.encrypt("pw"), role, db.now(), db.now())).lastrowid
    asha, ravi = box("asha@agency.example", "replies"), box("ravi@agency.example")
    camp = campaigns.get(conn, c)
    s = _json.loads(camp["settings"] or "{}")
    s.setdefault("sending", {})["reply_mailbox_ids"] = [asha, ravi]
    conn.execute("UPDATE campaigns SET settings=?, mailbox_ids=? WHERE id=?", (_json.dumps(s), f"[{main}, {ravi}]", c))
    conn.commit()
    assert campaigns.for_lead(conn, cfg, {"campaign_id": c})["sending"]["reply_mailbox_ids"] == [asha, ravi]
    leads = []
    for n in range(4):
        lid = make_lead(conn, campaign_id=c, domain=f"hot{n}.example", website=f"http://hot{n}.example", email=f"a@hot{n}.example", company=f"Hot {n}")
        db.update_lead(conn, lid, mailbox_id=main)
        db.add_message(conn, lid, "reply", "Re: hi", "Thanks!", status="approved", in_reply_to=f"<{n}@them>")
        leads.append(lid)
    used = []
    monkeypatch.setattr(mailer.net, "check_mail_host", lambda *a, **k: None)
    send = lambda to, s, b, irt=None, mailbox=None, **kw: used.append(mailbox["from_email"]) or "<id>"
    mailer.send_due(conn, cfg, sender=send, sleep=lambda *_: None)
    assert sorted(used) == ["asha@agency.example"] * 2 + ["ravi@agency.example"] * 2
    first = {lid: db.get_lead(conn, lid)["reply_mailbox_id"] for lid in leads}
    for lid in leads:
        db.add_message(conn, lid, "reply", "Re: hi", "More", status="approved", in_reply_to="<y@them>")
    used.clear()
    mailer.send_due(conn, cfg, sender=send, sleep=lambda *_: None)
    assert {lid: db.get_lead(conn, lid)["reply_mailbox_id"] for lid in leads} == first     # same person keeps the thread
    # ravi is ticked for cold emails too, but answers hot leads in this campaign, so the cold pool is main only
    cold = make_lead(conn, campaign_id=c, domain="cold.example", website="http://cold.example", email="b@cold.example", company="Cold Co")
    db.add_message(conn, cold, "first", "Hello", "Hi", status="approved")
    used.clear()
    monkeypatch.setattr(mailer, "in_window", lambda *a, **k: True)
    mailer.send_due(conn, cfg, sender=lambda to, s, b, irt=None, mailbox=None, **kw: used.append(mailbox) or "<id>", sleep=lambda *_: None)
    assert db.get_lead(conn, cold)["mailbox_id"] == main


def test_default_campaign_takes_over_its_lead_sources_once(conn, cfg):
    """Settings has no Lead sources tab: the default campaign copies what it used, once, and then owns it."""
    import json as _json
    c = campaigns.ensure_default(conn, cfg)
    s = _json.loads(campaigns.get(conn, c)["settings"])
    assert s["sources_own"] and s["hunter"]["job_boards"]["search_terms"] == ["react developer", "shopify developer"]
    assert "maps" not in s["hunter"]                       # Cloudesk Work sells developers: no Maps targets copied
    cfg["hunter"]["job_boards"]["search_terms"] = ["something else"]
    campaigns.ensure_default(conn, cfg)
    m = campaigns.merged(cfg, campaigns.get(conn, c))
    assert m["hunter"]["job_boards"]["search_terms"] == ["react developer", "shopify developer"] and not m["hunter"]["maps"]["enabled"]
