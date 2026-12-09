"""End-to-end behaviour of Qualifier -> Sequencer -> Sender -> Closer -> Deals."""
import json
from datetime import datetime, timedelta, timezone

import pytest
import responses

from salesagent import closer, db, deals, llm, mailer, notify, qualifier, report, sequencer
from salesagent.schedule import in_window, iso, next_send_time
from zoneinfo import ZoneInfo

# Tuesday 15:00 UTC = 09:00 in Chicago (inside the window)
TUE_9AM_CHICAGO = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "owner", lambda *a, **k: sent.append(a) or True)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://leads.example.com")
    return sent


def make_lead(conn, status="audited", **kw):
    fields = dict(source="maps", company="Old Plumbing", email="jane@oldplumbing.com", domain="oldplumbing.com",
                  website="http://oldplumbing.com", country="US", score=70)
    fields.update(kw)
    lid = db.add_lead(conn, **{k: v for k, v in fields.items() if k not in ("score",)})
    db.update_lead(conn, lid, status=status, score=fields["score"], audit_token=f"tok{lid}")
    db.save_audit(conn, lid, fields["score"], [{"code": "not_mobile", "text": "The site is not set up for mobile phones."}], {})
    return lid


def claude(payload):
    return {"content": [{"type": "text", "text": json.dumps(payload)}]}


# ---------------------------------------------------------------- schedule
def test_send_window_in_prospect_timezone(cfg):
    chicago = ZoneInfo("America/Chicago")
    assert in_window(cfg, chicago, TUE_9AM_CHICAGO)
    assert not in_window(cfg, chicago, TUE_9AM_CHICAGO + timedelta(hours=4))
    nxt = next_send_time(cfg, chicago, TUE_9AM_CHICAGO + timedelta(hours=4))
    assert nxt.astimezone(chicago).date().isoformat() == "2026-12-09"
    assert in_window(cfg, chicago, nxt)
    friday_noon = datetime(2026, 12, 11, 18, 0, tzinfo=timezone.utc)
    assert next_send_time(cfg, chicago, friday_noon).astimezone(chicago).weekday() == 0  # Monday


# ---------------------------------------------------------------- qualifier
def test_qualifier_rules(conn, cfg):
    ok = make_lead(conn)
    no_email = make_lead(conn, company="NoMail", email=None, domain="nomail.com")
    low = make_lead(conn, company="Low", email="a@low.com", domain="low.com", score=5)
    rec = make_lead(conn, company="Bright Staffing", email="a@bs.com", domain="bs.com")
    cfg["qualifier"]["use_claude"] = False
    assert qualifier.run(conn, cfg) == 1
    st = {r["id"]: r["status"] for r in conn.execute("SELECT id, status FROM leads")}
    assert st[ok] == "ready" and st[no_email] == st[low] == st[rec] == "disqualified"
    assert db.get_lead(conn, ok)["contact_name"] == "Jane"  # from jane@...


@responses.activate
def test_qualifier_uses_claude_for_fit_and_contact(conn, cfg, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    responses.get("http://oldplumbing.com", body="<h1>Old Plumbing</h1><p>Mike Ross, Owner</p>")
    for p in ("/about", "/about-us", "/team"):
        responses.get("http://oldplumbing.com" + p, status=404)
    responses.post(llm.API_URL, json=claude({"fit": True, "reason": "local service business, outdated site",
                                             "contact_name": "Mike Ross", "contact_role": "Owner"}))
    lid = make_lead(conn)
    qualifier.run(conn, cfg)
    lead = db.get_lead(conn, lid)
    assert (lead["status"], lead["contact_name"], lead["contact_role"]) == ("ready", "Mike Ross", "Owner")


def _claude_site(responses_mod, url):
    responses_mod.get(url, body="<h1>Site</h1>")
    for p in ("/about", "/about-us", "/team"):
        responses_mod.get(url + p, status=404)


@responses.activate
def test_qualifier_saves_fits_score_and_tier(conn, cfg, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    _claude_site(responses, "http://oldplumbing.com")
    responses.post(llm.API_URL, json=claude({"fit": True, "reason": "hiring a full stack dev", "contact_name": None,
                                             "contact_role": None,
                                             "fits": {"firmographics": 22, "intent": 24, "timing": 20, "solution": 99}}))
    lid = make_lead(conn)
    qualifier.run(conn, cfg)
    lead = db.get_lead(conn, lid)
    assert lead["status"] == "ready" and lead["fits"] == 91          # 99 is clamped to 25
    assert json.loads(lead["fits_detail"])["tier"] == "hot"


@responses.activate
def test_qualifier_drops_low_fits_and_ignores_bad_fits(conn, cfg, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    _claude_site(responses, "http://low.com")
    _claude_site(responses, "http://odd.com")
    responses.post(llm.API_URL, json=claude({"fit": True, "reason": "big enterprise", "contact_name": None,
                                             "contact_role": None,
                                             "fits": {"firmographics": 5, "intent": 10, "timing": 10, "solution": 5}}))
    responses.post(llm.API_URL, json=claude({"fit": True, "reason": "ok", "contact_name": None, "contact_role": None,
                                             "fits": {"firmographics": "high"}}))
    low = make_lead(conn, company="Low Co", email="a@low.com", domain="low.com", website="http://low.com")
    assert qualifier.qualify_lead(conn, db.get_lead(conn, low), cfg) is False
    lead = db.get_lead(conn, low)
    assert lead["status"] == "disqualified" and lead["fit_reason"].startswith("low FITS score 30/100")
    odd = make_lead(conn, company="Odd Co", email="a@odd.com", domain="odd.com", website="http://odd.com")
    assert qualifier.qualify_lead(conn, db.get_lead(conn, odd), cfg) is True
    assert db.get_lead(conn, odd)["fits"] is None                      # unusable FITS = rules only, still ready
    assert qualifier.fits_tier(79) == "follow_up" and qualifier.fits_tier(40) == "nurture" and qualifier.fits_tier(0) == "recycle"


@responses.activate
def test_min_fits_zero_turns_the_gate_off(conn, cfg, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    cfg["qualifier"]["min_fits"] = 0
    _claude_site(responses, "http://oldplumbing.com")
    responses.post(llm.API_URL, json=claude({"fit": True, "reason": "ok", "contact_name": None, "contact_role": None,
                                             "fits": {"firmographics": 0, "intent": 5, "timing": 0, "solution": 0}}))
    lid = make_lead(conn)
    assert qualifier.qualify_lead(conn, db.get_lead(conn, lid), cfg) is True
    assert db.get_lead(conn, lid)["fits"] == 5


def test_sequencer_starts_hot_fits_leads_first(conn, cfg):
    plain = make_lead(conn, status="ready", company="Plain", email="a@plain.com", domain="plain.com", score=95)
    warm = make_lead(conn, status="ready", company="Warm", email="a@warm.com", domain="warm.com", score=40)
    hot = make_lead(conn, status="ready", company="Hot", email="a@hot.com", domain="hot.com", score=40)
    db.update_lead(conn, warm, fits=65)
    db.update_lead(conn, hot, fits=88)
    assert sequencer.tick(conn, cfg, TUE_9AM_CHICAGO) == 3
    order = [r["lead_id"] for r in conn.execute("SELECT lead_id FROM messages ORDER BY id")]
    assert order == [hot, warm, plain]


# ---------------------------------------------------------------- sequencer + sender
def run_sender(conn, cfg, now, sent):
    return mailer.send_due(conn, cfg, now=now, sender=lambda to, s, b, irt=None, **kw: sent.append((to, s, b, irt)) or f"<id{len(sent)}@x>",
                           sleep=lambda s: None)


def test_full_sequence_on_autopilot(conn, cfg):
    lid = make_lead(conn, status="ready", contact_name="Jane Doe")
    sent = []
    now = TUE_9AM_CHICAGO
    assert sequencer.tick(conn, cfg, now) == 1
    assert run_sender(conn, cfg, now, sent) == 1
    to, subject, body, irt = sent[0]
    assert to == "jane@oldplumbing.com" and body.startswith("Hi Jane,")
    assert "https://leads.example.com/audit/tok" in body and "unsubscribe" in body.lower()
    # nothing more until 3 days later
    assert sequencer.tick(conn, cfg, now + timedelta(days=1)) == 0
    for step, day in ((2, 3), (4, 10)):           # two follow-ups: +3 days, then +7
        now = TUE_9AM_CHICAGO + timedelta(days=day)
        while now.weekday() >= 5:
            now += timedelta(days=1)
        assert sequencer.tick(conn, cfg, now) == 1, step
        assert run_sender(conn, cfg, now, sent) == 1
        assert sent[-1][1].startswith("Re: ") and sent[-1][3] == "<id1@x>"  # same thread
    assert db.get_lead(conn, lid)["seq_step"] == 4
    sequencer.tick(conn, cfg, now + timedelta(days=8))
    lead = db.get_lead(conn, lid)
    assert lead["status"] == "nurture" and lead["next_action_at"]
    sequencer.tick(conn, cfg, now + timedelta(days=100))
    assert db.get_lead(conn, lid)["seq_step"] == 5


def test_sender_waits_for_window_and_respects_warmup(conn, cfg):
    cfg["sending"]["warmup"] = {"start": 2, "step": 1, "every_days": 3}
    for i in range(4):
        make_lead(conn, status="ready", company=f"C{i}", email=f"a@c{i}.com", domain=f"c{i}.com")
    night = TUE_9AM_CHICAGO + timedelta(hours=10)
    sequencer.tick(conn, cfg, night)
    sent = []
    assert run_sender(conn, cfg, night, sent) == 0  # outside window -> rescheduled
    morning = TUE_9AM_CHICAGO + timedelta(days=1, hours=2)
    assert run_sender(conn, cfg, morning, sent) == 2  # warm-up cap
    assert mailer.daily_cap(conn, cfg, morning + timedelta(days=6)) == 4


def test_paused_autopilot_sends_nothing(conn, cfg):
    make_lead(conn, status="ready")
    db.set_setting(conn, "autopilot_paused", "1")
    assert sequencer.tick(conn, cfg, TUE_9AM_CHICAGO) == 0
    assert run_sender(conn, cfg, TUE_9AM_CHICAGO, []) == 0


def test_manual_mode_creates_drafts(conn, cfg):
    cfg["autopilot"] = False
    make_lead(conn, status="ready")
    sequencer.tick(conn, cfg, TUE_9AM_CHICAGO)
    assert conn.execute("SELECT status FROM messages").fetchone()[0] == "draft"


# ---------------------------------------------------------------- closer
def contacted(conn, cfg):
    lid = make_lead(conn, status="ready")
    sequencer.tick(conn, cfg, TUE_9AM_CHICAGO)
    run_sender(conn, cfg, TUE_9AM_CHICAGO, [])
    return lid


def reply(body, mid="<r1@them>", frm="jane@oldplumbing.com", irt="<id1@x>", subject="Re: hello"):
    return {"from": frm, "subject": subject, "message_id": mid, "in_reply_to": irt, "body": body, "raw_body": body}


def test_interested_reply_auto_answered_with_booking_link(conn, cfg, monkeypatch, quiet):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    lid = contacted(conn, cfg)
    with responses.RequestsMock() as rsps:
        rsps.post(llm.API_URL, json=claude({"category": "interested", "confidence": 0.95, "needs_human": False,
                                            "reason": "wants a call",
                                            "reply": f"Great - pick a time here: {cfg['offer']['booking_link']}"}))
        rsps.post(llm.API_URL, json=claude({"score": 9, "notes": []}))       # the quality reviewer
        assert closer.run(conn, cfg, fetch=lambda: [reply("Sounds interesting, let's talk"), reply("dup")]) == 1
    assert db.get_lead(conn, lid)["status"] == "interested"
    r = conn.execute("SELECT * FROM messages WHERE kind='reply'").fetchone()
    assert r["status"] == "approved" and cfg["offer"]["booking_link"] in r["body"] and r["in_reply_to"] == "<r1@them>"
    assert quiet and "Interested" in quiet[0][0]
    # sequence follow-ups stopped
    sequencer.tick(conn, cfg, TUE_9AM_CHICAGO + timedelta(days=5))
    assert conn.execute("SELECT COUNT(*) FROM messages WHERE kind='followup' AND status!='skipped'").fetchone()[0] == 0


def test_sensitive_question_is_escalated(conn, cfg, monkeypatch, quiet):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    contacted(conn, cfg)
    with responses.RequestsMock() as rsps:
        rsps.post(llm.API_URL, json=claude({"category": "question", "confidence": 0.9, "needs_human": False,
                                            "reason": "asks", "reply": "Sure, we can sign that."}))
        closer.run(conn, cfg, fetch=lambda: [reply("Can you sign our NDA and send the contract?")])
    r = conn.execute("SELECT * FROM messages WHERE kind='reply'").fetchone()
    assert r["status"] == "escalated" and "NDA" in r["note"] and "Needs you" in quiet[0][0]


def test_unsubscribe_and_not_now_and_bounce_and_calendly(conn, cfg):
    a = contacted(conn, cfg)
    closer.process(conn, reply("Please remove me", mid="<u@x>"), cfg)
    assert db.get_lead(conn, a)["status"] == "unsubscribed" and db.is_suppressed(conn, "jane@oldplumbing.com")

    b = make_lead(conn, status="in_sequence", company="Later Co", email="bob@later.com", domain="later.com")
    closer.process(conn, reply("Not right now, maybe next quarter", mid="<n@x>", frm="bob@later.com", irt=""), cfg,
                   now=TUE_9AM_CHICAGO)
    assert db.get_lead(conn, b)["status"] == "nurture"

    c = make_lead(conn, status="in_sequence", company="Gone", email="x@gone.com", domain="gone.com")
    db.add_message(conn, c, "first", "hi", "b", status="sent", step=1)
    conn.execute("UPDATE messages SET sent_at=? WHERE lead_id=?", (db.now(), c))
    bounce = {"from": "mailer-daemon@googlemail.com", "subject": "Delivery Status Notification (Failure)",
              "message_id": "<b@x>", "in_reply_to": "", "body": "",
              "raw_body": "Final-Recipient: rfc822; x@gone.com\nStatus: 5.1.1"}
    assert closer.process(conn, bounce, cfg) == "bounce"
    assert db.get_lead(conn, c)["status"] == "bounced" and db.is_suppressed(conn, "x@gone.com")
    assert closer.process(conn, bounce, cfg) is None  # not processed twice

    d = make_lead(conn, status="interested", company="Meet Co", email="sam@meet.com", domain="meet.com")
    cal = {"from": "notifications@calendly.com", "subject": "New Event: Sam Lee - 15 Minute Meeting",
           "message_id": "<c@x>", "in_reply_to": "", "body": "", "raw_body": "Invitee Email:\nsam@meet.com\n"}
    assert closer.process(conn, cal, cfg) == "meeting"
    assert db.get_lead(conn, d)["status"] == "meeting_booked"


# ---------------------------------------------------------------- deals
def test_proposal_razorpay_and_payment(conn, cfg, monkeypatch, quiet):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_x")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "s")
    lid = make_lead(conn, status="meeting_booked", contact_name="Jane Doe")
    did = deals.create_proposal(conn, lid, [{"role": "full-stack-developer", "seats": 1}], cfg,
                                notes="Rebuild the booking page\nAdd online payments")
    d = deals.get_deal(conn, did)
    assert d["status"] == "draft" and "booking page" in d["scope"] and d["quote"]["first_payment"] == 3840

    with responses.RequestsMock() as rsps:
        rsps.post(deals.RAZORPAY_API + "/payment_links", json={"id": "plink_1", "short_url": "https://rzp.io/i/abc"})
        url = deals.send_proposal(conn, did, cfg)
        body = json.loads(rsps.calls[0].request.body)
    assert url == "https://rzp.io/i/abc" and body["amount"] == 384000 and body["currency"] == "USD"
    assert db.get_lead(conn, lid)["status"] == "proposal_sent"
    m = conn.execute("SELECT * FROM messages WHERE kind='proposal'").fetchone()
    assert "20% OFF New Year Discount" in m["body"] and "$3,840.00" in m["body"] and "https://rzp.io/i/abc" in m["body"]

    now = datetime.now(timezone.utc)
    with responses.RequestsMock() as rsps:
        rsps.get(deals.RAZORPAY_API + "/payment_links/plink_1", json={"status": "created"})
        assert deals.tick(conn, cfg, now=now + timedelta(days=3)) == (0, 1)  # follow-up 1
    with responses.RequestsMock() as rsps:
        rsps.get(deals.RAZORPAY_API + "/payment_links/plink_1", json={"status": "paid"})
        assert deals.tick(conn, cfg, now=now + timedelta(days=4))[0] == 1
    assert db.get_lead(conn, lid)["status"] == "won"
    assert conn.execute("SELECT COUNT(*) FROM messages WHERE kind='welcome' AND status='approved'").fetchone()[0] == 1
    assert any("WON" in s[0] for s in quiet)


def test_checkout_link_without_razorpay(conn, cfg):
    lid = make_lead(conn, status="meeting_booked")
    did = deals.create_proposal(conn, lid, [{"role": "backend-developer", "seats": 1}], cfg, billing="weekly", package="starter")
    assert deals.send_proposal(conn, did, cfg) == cfg["deals"]["checkout_url"]


def test_daily_report(conn, cfg):
    contacted(conn, cfg)
    text = report.build(conn, now=TUE_9AM_CHICAGO + timedelta(hours=1))   # the email was sent at the test's clock
    assert "Emails sent: first 1" in text and "Pipeline now" in text


def test_reply_with_risky_attachment_never_auto_answered(conn, cfg, monkeypatch, quiet):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    contacted(conn, cfg)
    msg = reply("Sounds interesting, see the attached brief")
    msg["attachments"] = [{"name": "brief.pdf.exe", "type": "application/pdf", "size": 10, "risk": "dangerous",
                           "reason": "double extension"}]
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.post(llm.API_URL, json=claude({"category": "interested", "confidence": 0.95, "needs_human": False,
                                            "reason": "wants a call", "reply": "Great, happy to talk."}))
        rsps.post(llm.API_URL, json=claude({"score": 9, "notes": []}))
        closer.run(conn, cfg, fetch=lambda: [msg])
    inbound = conn.execute("SELECT * FROM messages WHERE kind='inbound'").fetchone()
    assert "brief.pdf.exe" in inbound["attachments"] and "don't open" in inbound["note"]
    r = conn.execute("SELECT * FROM messages WHERE kind='reply'").fetchone()
    assert r["status"] == "escalated" and "risky attachment" in r["note"]


def test_opt_outs_and_declines_are_remembered_for_everyone(conn, cfg):
    from salesagent import master
    a = contacted(conn, cfg)
    closer.process(conn, reply("Please remove me", mid="<u2@x>"), cfg)
    sig = master.signals_for(conn, email="jane@oldplumbing.com")
    assert {s["kind"] for s in sig} == {"pitched", "unsubscribed"} and all(s["category"] for s in sig)
    b = make_lead(conn, status="in_sequence", company="Nope Co", email="no@nope.com", domain="nope.com")
    closer.process(conn, reply("Not interested, thanks", mid="<n2@x>", frm="no@nope.com", irt=""), cfg)
    assert db.get_lead(conn, b)["status"] == "lost"
    assert "declined" in {s["kind"] for s in master.signals_for(conn, email="no@nope.com")}
    assert "Please remove me" not in str(conn.execute("SELECT * FROM master_signals").fetchall())   # never the text
    master.erase(conn, "no@nope.com")
    assert master.signals_for(conn, email="no@nope.com") == []


def test_two_follow_ups_and_old_three_gap_settings():
    assert sequencer.gaps_of(None) == [3, 7]
    assert sequencer.gaps_of([3, 4, 7]) == [3, 7]
    assert sequencer.gaps_of([2, 5]) == [2, 5]
