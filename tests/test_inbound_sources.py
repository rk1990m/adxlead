"""Inbound Phase 1+2: campaign goals, origin badges, suspicious holds, duplicates, ad/form sources, reply modes,
Direct proposal, Google Sheets, HubSpot forms. Cast: Sara Lee (Pixel Agency), Meera Shah (Bright Clinic),
Hope Carter, Ethan Brooks (Steadyleaf Goods), Chase Seller (RankRocket), Echo Bot, Felix Crane (Quickfox)."""
import json
from datetime import datetime, timezone

import pytest

from salesagent import booking, campaigns, closer, crm, db, deals, goals, inbound, mailer, notify, sheets
from test_api import Api, client, seed  # noqa: F401  (fixture)
from test_campaigns import add_campaign

NOW = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)          # 11:30 in India: open hours
NIGHT = datetime(2026, 12, 8, 18, 0, tzinfo=timezone.utc)       # 23:30 in India
PRICES = [{"id": "react", "name": "React developer", "price": 2400, "billing": "monthly", "description": "Full-time React engineer"},
          {"id": "seo", "name": "SEO audit", "price": 300, "billing": "one_time", "description": "Website SEO check"}]


@pytest.fixture
def env(monkeypatch):
    told, sent, alerts = [], [], []
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://link.zara.example")
    monkeypatch.setattr(notify, "owner", lambda subject, body="", cfg=None, **kw: told.append((subject, body)) or True)
    monkeypatch.setattr(mailer, "send", lambda to, *a, **k: sent.append(to) or "<m@x>")
    monkeypatch.setattr(booking, "_tell_user", lambda conn, cfg, subject, text, cal=None, email=True: alerts.append((subject, text)))
    inbound._ip_hits.clear()
    return {"told": told, "sent": sent, "alerts": alerts}


def good_reply(monkeypatch, text="Thanks - happy to help. Here are the next steps."):
    monkeypatch.setattr(closer, "analyse", lambda c, lead, t, cfg: {"category": "interested", "confidence": 0.95,
                        "needs_human": False, "reason": "", "reply": text})
    monkeypatch.setattr(closer.quality, "review", lambda *a, **k: {"ok": True, "score": 90, "notes": []})


def camp_with(conn, cfg, settings=None, **kw):
    campaigns.ensure_default(conn, cfg)
    return add_campaign(conn, name=kw.pop("name", "Pixel Help"), settings=settings or {}, **kw)


def replies(conn, lid):
    return conn.execute("SELECT * FROM messages WHERE lead_id=? AND kind='reply' ORDER BY id", (lid,)).fetchall()


def past_first_ten(conn, cid):
    for i in range(inbound.FIRST_APPROVALS):
        conn.execute("INSERT INTO inbound_log (campaign_id, channel, email, result, created_at) VALUES (?, 'form', ?, 'new', ?)",
                     (cid, f"p{i}@old.example", "2026-01-01T00:00:00+00:00"))
    conn.commit()


# ---------------------------------------------------------------- goals
def test_goal_lines_missing_setup_and_words(conn, cfg):
    cid = camp_with(conn, cfg, {"goal": "appointment"})
    lcfg = campaigns.for_lead(conn, cfg, {"campaign_id": cid})
    assert goals.missing(lcfg) == ["booking"]                       # no booking page or link yet
    lines = goals.prompt_lines(conn, None, lcfg, "Can I see the dentist on Friday?")
    assert "Don't promise or invent any link" in lines and "owner will get back" in lines
    assert "Set up a booking page or booking link" in goals.owner_note(lcfg)
    cid2 = camp_with(conn, cfg, {"goal": "admission", "inbound": {"form_link": "https://school.example/apply"}}, name="School")
    l2 = campaigns.for_lead(conn, cfg, {"campaign_id": cid2})
    assert goals.missing(l2) == [] and "https://school.example/apply" in goals.prompt_lines(conn, None, l2)
    assert goals.words_for({"goal": "appointment"})["meeting_booked"] == "Appointment"
    assert goals.words_for({"goal": "appointment", "words": {"lead": "Pet owner"}})["lead"] == "Pet owner"   # own words win
    assert goals.prompt_lines(conn, None, campaigns.for_lead(conn, cfg, {"campaign_id": campaigns.default_id(conn)})) == ""


def test_reservation_and_callback_lines(conn, cfg):
    cid = camp_with(conn, cfg, {"goal": "reservation"}, payment={"provider": "link", "link_url": "https://pay.bistro.example/advance"})
    lcfg = campaigns.for_lead(conn, cfg, {"campaign_id": cid})
    assert goals.party_and_date("Table for 4 on Saturday please") == (4, "Saturday")
    assert goals.party_and_date("We'd like to come") == (None, None)
    full = goals.prompt_lines(conn, None, lcfg, "Table for 4 on Saturday please")
    assert "4 people on Saturday" in full and "https://pay.bistro.example/advance" in full
    part = goals.prompt_lines(conn, None, lcfg, "Can we book for 6?")
    assert "which day and time" in part and "how many people" not in part
    cb = camp_with(conn, cfg, {"goal": "callback"}, name="Plumbers")
    ccfg = campaigns.for_lead(conn, cfg, {"campaign_id": cb})
    assert goals.callback_promise(ccfg, NOW) == ("within 10 minutes", True)
    assert goals.callback_promise(ccfg, NIGHT)[0].startswith("first thing tomorrow")
    assert "within 10 minutes" in goals.prompt_lines(conn, None, ccfg, "call me", NOW)


# ---------------------------------------------------------------- origin, suspicious, duplicates
def test_origin_badges_and_what_is_kept(conn, cfg, env):
    cid = camp_with(conn, cfg, {"offer": {"website": "https://pixelhelp.example"}})
    own = inbound.from_form({"name": "Sara Lee", "email": "sara@pixelagency.example", "message": "Need a React dev",
                             "budget": "5k", "utm_source": "google", "utm_medium": "cpc", "utm_campaign": "React Q4", "_t": "21"},
                            {"Origin": "https://www.pixelhelp.example"}, "https://pixelhelp.example")
    assert own["origin"] == "verified" and own["source"] == "google_ads" and own["answers"] == {"budget": "5k"}
    other = inbound.from_form({"email": "x@y.example", "message": "hi"}, {"Referer": "https://elsewhere.example/p"},
                              "https://pixelhelp.example")
    assert other["origin"] == "received" and other["source"] == "website"
    r = inbound.receive(conn, cfg, cid, None, lead_shape=own, now=NOW)
    lead = db.get_lead(conn, r["lead_id"])
    assert r["result"] == "new" and lead["origin"] == "verified" and lead["inbound_source"] == "google_ads"
    assert json.loads(lead["form_answers"]) == {"budget": "5k"} and lead["ad_name"] == "React Q4"
    assert json.loads(lead["utm"])["utm_campaign"] == "React Q4"
    body = conn.execute("SELECT body FROM messages WHERE lead_id=? AND kind='inbound'", (lead["id"],)).fetchone()[0]
    assert "Form answers:\n- budget: 5k" in body and "Came from: React Q4" in body
    z = inbound.from_json({"name": "Meera Shah", "email": "meera@brightclinic.example", "platform": "Instagram",
                           "ad_name": "Clinic leads", "lead_id": "fb-1", "Which treatment?": "Braces"})
    assert z["source"] == "facebook_ads" and z["origin"] == "received" and z["answers"] == {"Which treatment?": "Braces"}
    rz = inbound.receive(conn, cfg, cid, None, lead_shape=z, now=NOW)
    assert rz["result"] == "new"                                       # no message: form answers are enough
    assert inbound.receive(conn, cfg, cid, None, lead_shape=z, now=NOW)["result"] == "duplicate"   # same platform lead id
    again = inbound.from_json({"email": "meera@brightclinic.example", "message": "Hello again"})
    assert inbound.receive(conn, cfg, cid, None, lead_shape=again, now=NOW)["result"] == "duplicate"   # within 10 minutes


def test_suspicious_leads_are_held_then_released(conn, cfg, env, monkeypatch):
    cid = camp_with(conn, cfg)
    good_reply(monkeypatch)
    cases = {"throwaway": {"email": "felix@mailinator.com", "message": "Need a quote"},
             "fast": {"email": "echo@quickfox.example", "message": "Need a quote", "_t": "1"},
             "phone": {"email": "chase@rankrocket.example", "message": "Need a quote", "phone": "1111111111"},
             "gibberish": {"email": "hope@carter.example", "message": "xkqzvbrtplmnwqzxvbrtp ghjkl"}}
    held = {}
    for k, form in cases.items():
        r = inbound.receive(conn, cfg, cid, None, lead_shape=inbound.from_form(form), now=NOW)
        assert r["result"] == "held", k
        held[k] = r["lead_id"]
        assert replies(conn, r["lead_id"]) == []                         # nothing sent to a fake lead
        assert db.get_lead(conn, r["lead_id"])["status"] == "disqualified"
    monkeypatch.setattr(inbound, "mail_check", lambda d: False)
    nomx = inbound.receive(conn, cfg, cid, None, lead_shape=inbound.from_form({"email": "a@nomail.example", "message": "hi"}), now=NOW)
    assert nomx["result"] == "held" and "takes no mail" in nomx["why"][0]
    monkeypatch.setattr(inbound, "mail_check", lambda d: True)
    for i in range(5):
        inbound.receive(conn, cfg, cid, None, lead_shape=inbound.from_form({"email": f"p{i}@many.example", "message": "hi"}),
                        ip="203.0.113.9", now=NOW)
    sixth = inbound.receive(conn, cfg, cid, None, lead_shape=inbound.from_form({"email": "p6@many.example", "message": "hi"}),
                            ip="203.0.113.9", now=NOW)
    assert sixth["result"] == "held"
    assert not conn.execute("SELECT 1 FROM inbound_log WHERE ip_hash LIKE '203.%'").fetchone()        # never the IP itself
    assert inbound.release(conn, cfg, held["fast"], now=NOW)
    lead = db.get_lead(conn, held["fast"])
    assert lead["origin"] == "received" and lead["status"] in ("interested", "replied") and len(replies(conn, lead["id"])) == 1
    assert not inbound.release(conn, cfg, held["fast"])                 # not held any more


# ---------------------------------------------------------------- reply modes, callback, Direct proposal
def test_reply_modes(conn, cfg, env, monkeypatch):
    good_reply(monkeypatch)
    instant = camp_with(conn, cfg, {"inbound": {"reply_mode": "instant"}}, name="Fast")
    always = camp_with(conn, cfg, {"inbound": {"reply_mode": "always"}}, name="Careful")
    past_first_ten(conn, always)
    r1 = inbound.receive(conn, cfg, instant, None, lead_shape=inbound.from_json({"email": "sara@pixelagency.example",
                                                                                 "message": "Need help with our site"}), now=NOW)
    assert replies(conn, r1["lead_id"])[-1]["status"] == "sent" and "sara@pixelagency.example" in env["sent"]
    r2 = inbound.receive(conn, cfg, always, None, lead_shape=inbound.from_json({"email": "meera@brightclinic.example",
                                                                                "message": "Need help with our site"}), now=NOW)
    m = replies(conn, r2["lead_id"])[-1]
    assert m["status"] == "escalated" and "Always ask" in m["note"]


def test_callback_goal_alerts_the_owner_with_an_honest_time(conn, cfg, env, monkeypatch):
    good_reply(monkeypatch)
    cid = camp_with(conn, cfg, {"goal": "callback"}, name="Plumbers")
    inbound.receive(conn, cfg, cid, None, lead_shape=inbound.from_json(
        {"name": "Hope Carter", "email": "hope@carter.example", "phone": "+91 98765 43210", "message": "Leaking pipe, call me"}), now=NIGHT)
    subject, text = env["alerts"][-1]
    assert subject == "Call back: Hope Carter" and "+91 98765 43210" in text and "first thing tomorrow" in text


def test_direct_proposal_off_drafts_on_sends_and_never_for_sensitive(conn, cfg, env, monkeypatch):
    good_reply(monkeypatch)
    pay = {"provider": "manual", "instructions": "Bank transfer: Example Bank 0000"}
    off = camp_with(conn, cfg, pricing="list", price_list=PRICES, payment=pay, name="Off")
    on = camp_with(conn, cfg, {"inbound": {"direct_proposal": True}}, pricing="list", price_list=PRICES, payment=pay, name="On")
    seen = {}
    real = closer.analyse
    monkeypatch.setattr(closer, "analyse", lambda c, lead, t, lcfg: seen.setdefault(lead["id"], lcfg.get("_inbound_note")) and
                        {"category": "interested", "confidence": 0.95, "needs_human": False, "reason": "", "reply": "Thanks!"}
                        or {"category": "interested", "confidence": 0.95, "needs_human": False, "reason": "", "reply": "Thanks!"})
    a = inbound.receive(conn, cfg, off, None, lead_shape=inbound.from_json(
        {"email": "sara@pixelagency.example", "message": "We need a React developer for our agency"}), now=NOW)
    d = conn.execute("SELECT * FROM deals WHERE lead_id=?", (a["lead_id"],)).fetchone()
    assert d["status"] == "draft" and json.loads(d["quote"])["lines"][0]["id"] == "react"
    assert json.loads(d["quote"])["discounts"] == [] and "being prepared" in seen[a["lead_id"]]
    assert any(s.startswith("Proposal ready to send") for s, _ in env["told"])
    b = inbound.receive(conn, cfg, on, None, lead_shape=inbound.from_json(
        {"email": "ethan@steadyleaf.example", "message": "Looking for a React developer, full-time"}), now=NOW)
    d = conn.execute("SELECT * FROM deals WHERE lead_id=?", (b["lead_id"],)).fetchone()
    assert d["status"] == "sent" and db.get_lead(conn, b["lead_id"])["status"] == "proposal_sent"
    assert "on its way" in seen[b["lead_id"]]
    c = inbound.receive(conn, cfg, on, None, lead_shape=inbound.from_json(
        {"email": "felix@quickfox.example", "message": "React developer - can you give a discount and sign our NDA?"}), now=NOW)
    assert not conn.execute("SELECT 1 FROM deals WHERE lead_id=?", (c["lead_id"],)).fetchone()
    assert replies(conn, c["lead_id"])[-1]["status"] == "escalated"
    vague = inbound.receive(conn, cfg, on, None, lead_shape=inbound.from_json(
        {"email": "hope@carter.example", "message": "What do you do?"}), now=NOW)
    assert not conn.execute("SELECT 1 FROM deals WHERE lead_id=?", (vague["lead_id"],)).fetchone()
    monkeypatch.setattr(closer, "analyse", real)


def test_uploaded_leads_are_marked_and_get_no_inbound_flow(client, monkeypatch):  # noqa: F811
    a = Api(client)
    r = a.post("/leads", {"company": "Steadyleaf Goods", "website": "https://steadyleaf.example", "email": "ethan@steadyleaf.example"})
    assert r.status_code == 201 and r.get_json()["lead"]["origin"] == "uploaded"
    assert a.get("/inbound").get_json()["items"] == []                    # uploaded people never show as inbound


# ---------------------------------------------------------------- Google Ads webhook + routes
def test_google_ads_webhook_route(client, env):  # noqa: F811
    from salesagent.web import app as webapp
    a = Api(client)
    c = webapp.conn()
    cid = campaigns.default_id(c)
    assert a.post(f"/campaigns/{cid}/inbound/google", {"key": "short"}).status_code == 400
    assert a.post(f"/campaigns/{cid}/inbound/google", {"key": "zara-google-key-1"}).get_json()["google_key_set"] is True
    info = a.get(f"/campaigns/{cid}/inbound").get_json()
    assert info["google_url"].endswith("/google") and info["google_key_set"] is True
    token = info["url"].rsplit("/", 1)[1]
    lead = {"lead_id": "g-1", "api_version": "1.0", "form_id": 44, "campaign_id": 99, "google_key": "zara-google-key-1",
            "gcl_id": "x", "brand_new_field": {"x": 1},
            "user_column_data": [{"column_id": "FULL_NAME", "string_value": "Meera Shah"},
                                 {"column_id": "EMAIL", "string_value": "meera@brightclinic.example"},
                                 {"column_id": "PHONE_NUMBER", "string_value": "+919876543210"},
                                 {"column_name": "Which service?", "string_value": "Website speed", "column_id": "SERVICE"}]}
    assert client.post(f"/in/{token}/google", json={**lead, "google_key": "wrong"}).status_code == 403
    assert client.post(f"/in/{token}/google", json={**lead, "is_test": True}).get_json()["ok"] is True
    assert not c.execute("SELECT 1 FROM leads WHERE email='meera@brightclinic.example'").fetchone()   # test lead: not kept
    assert client.post(f"/in/{token}/google", json=lead).status_code == 200
    row = c.execute("SELECT * FROM leads WHERE email='meera@brightclinic.example'").fetchone()
    assert row["origin"] == "verified" and row["inbound_source"] == "google_ads" and row["phone"] == "+919876543210"
    assert json.loads(row["form_answers"]) == {"Which service?": "Website speed"}
    items = a.get("/inbound").get_json()["items"]
    assert items[0]["email"] == "meera@brightclinic.example" and items[0]["source_label"] == "Google Ads"
    assert items[0]["need"].startswith("Which service?")
    assert a.get("/inbound/report").get_json()["rows"][0]["source"] == "google_ads"


def test_campaign_saves_goal_and_inbound_options(client):  # noqa: F811
    a = Api(client)
    r = a.post("/campaigns", {"name": "Bright Clinic", "settings": {"goal": "appointment",
                              "inbound": {"reply_mode": "instant", "direct_proposal": True, "form_link": "http://x"}}})
    assert r.status_code == 400                                          # registration link must be https
    r = a.post("/campaigns", {"name": "Bright Clinic", "settings": {"goal": "appointment", "inbound": {"reply_mode": "nope"}}})
    s = r.get_json()["campaign"]["settings"]
    assert s["goal"] == "appointment" and s["inbound"]["reply_mode"] == "first10" and s["inbound"]["direct_proposal"] is False
    assert any(g["id"] == "reservation" for g in a.get("/goals").get_json()["goals"])


def test_release_and_fake_routes(client, env):  # noqa: F811
    from salesagent.web import app as webapp
    a = Api(client)
    c = webapp.conn()
    cid = campaigns.default_id(c)
    held = inbound.receive(c, webapp.cfg(), cid, None, lead_shape=inbound.from_form({"email": "echo@quickfox.example",
                                                                                     "message": "hi", "_t": "0.5"}))
    other = inbound.receive(c, webapp.cfg(), cid, None, lead_shape=inbound.from_form({"email": "felix@foxfake.example",
                                                                                      "message": "hi", "_t": "0.5"}))
    assert a.get("/inbound?status=held").get_json()["items"][0]["why_held"]
    assert a.post(f"/inbound/{held['lead_id']}/release", {}).status_code == 400
    assert a.post(f"/inbound/{held['lead_id']}/release", {"confirm": True}).status_code == 200
    assert a.post(f"/inbound/{other['lead_id']}/fake", {"confirm": True}).status_code == 200
    assert db.is_suppressed(c, "felix@foxfake.example", 1)


# ---------------------------------------------------------------- Google Sheets
class Sheet:
    def __init__(self, rows):
        self.rows = rows


def test_sheet_rows_become_leads(conn, cfg, env, monkeypatch):
    cid = camp_with(conn, cfg)
    data = [["Full Name", "Email Address", "Mobile", "Requirement", "City"],
            ["Sara Lee", "sara@pixelagency.example", "+44 7700 900123", "React developer", "London"]]
    monkeypatch.setattr(sheets, "values", lambda sid, tab="", http=None: data)
    assert sheets.suggest(data[0]) == {"Email Address": "email", "Mobile": "phone", "Requirement": "message", "Full Name": "name"}
    with pytest.raises(sheets.SheetError):
        sheets.clean_mapping({"Full Name": "name"})
    with pytest.raises(sheets.SheetError):
        sheets.sheet_id("not a link")
    sid = sheets.sheet_id("https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit#gid=0")
    src = inbound.source_for(conn, cid)
    conn.execute("UPDATE inbound_sources SET sheet_id=?, sheet_map=?, sheet_row=1 WHERE id=?",
                 (sid, json.dumps(sheets.suggest(data[0])), src["id"]))
    conn.commit()
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", json.dumps({"client_email": "adxlead@proj.iam.gserviceaccount.com",
                                                                  "private_key": "x"}))
    assert sheets.poll(conn, cfg) == 1
    lead = conn.execute("SELECT * FROM leads WHERE email='sara@pixelagency.example'").fetchone()
    assert lead["inbound_source"] == "google_sheet" and lead["origin"] == "received" and lead["phone"] == "+44 7700 900123"
    assert json.loads(lead["form_answers"]) == {"City": "London"}
    assert sheets.poll(conn, cfg) == 0                                   # row 2 already read
    data.append(["Hope Carter", "hope@carter.example", "", "SEO audit", "Leeds"])
    assert sheets.poll(conn, cfg) == 1
    assert sheets.account_email() == "adxlead@proj.iam.gserviceaccount.com"


def test_sheet_token_is_signed_by_the_service_account(monkeypatch):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", json.dumps({"client_email": "a@p.iam.gserviceaccount.com", "private_key": pem}))
    sheets._token.update(value=None, exp=0)
    got = {}

    class Http:
        def post(self, url, data=None, timeout=None):
            got.update(url=url, data=data)
            return type("R", (), {"status_code": 200, "json": lambda self: {"access_token": "ya29.t", "expires_in": 3600}})()
    assert sheets.access_token(Http(), now=1_800_000_000) == "ya29.t"
    head, claims, sig = got["data"]["assertion"].split(".")
    import base64
    body = json.loads(base64.urlsafe_b64decode(claims + "=="))
    assert got["url"] == sheets.TOKEN_URL and body["iss"] == "a@p.iam.gserviceaccount.com" and body["scope"] == sheets.SCOPE
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    key.public_key().verify(base64.urlsafe_b64decode(sig + "=="), f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
    sheets._token.update(value=None, exp=0)


# ---------------------------------------------------------------- HubSpot forms
def test_hubspot_form_submissions_pulled(conn, cfg, env, monkeypatch):
    cid = camp_with(conn, cfg)
    src = inbound.source_for(conn, cid)
    conn.execute("UPDATE inbound_sources SET hubspot_form='abcd-1234-form', hubspot_after='1000' WHERE id=?", (src["id"],))
    conn.commit()

    class Fake(crm.HubSpot):
        def __init__(self):
            pass

        def submissions(self, form_id, after_ms):
            subs = [{"submittedAt": 2000, "pageUrl": "https://pixelhelp.example/contact",
                     "values": [{"name": "firstname", "value": "Sara"}, {"name": "lastname", "value": "Lee"},
                                {"name": "email", "value": "sara@pixelagency.example"},
                                {"name": "message", "value": "React developer please"}, {"name": "team_size", "value": "12"}]}]
            return [s for s in subs if s["submittedAt"] > int(after_ms)]
    monkeypatch.setattr(crm, "client", lambda c, http=None, sleep=None: Fake())
    assert crm.pull_forms(conn, cfg) == 1
    lead = conn.execute("SELECT * FROM leads WHERE email='sara@pixelagency.example'").fetchone()
    assert lead["origin"] == "verified" and lead["inbound_source"] == "hubspot" and lead["contact_name"] == "Sara Lee"
    assert json.loads(lead["form_answers"]) == {"team_size": "12"}
    assert crm.pull_forms(conn, cfg) == 0                                # newer than the last one only
