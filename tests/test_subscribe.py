"""Newsletter sign-ups: website subscribe link with double opt-in, and the 'email me' tick on ad / website forms."""
import json
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy

import pytest

from salesagent import campaigns, db, inbound, mailer, newsletter, notify, subscribe
from tests.test_api import Api, client, seed  # noqa: F401  (fixtures)
from tests.test_newsletter import FakeSes, _c, _cfg, _domain, _signed, sns  # noqa: F401


@pytest.fixture
def a(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SES_ACCESS_KEY_ID", "AKIDEXAMPLE")
    monkeypatch.setenv("SES_SECRET_ACCESS_KEY", "secret")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://link.zara.example")
    subscribe._ip_hits.clear()
    inbound._ip_hits.clear()
    return Api(client)


def _link(a):
    r = a.post("/newsletter/subscribe-link", json={}).get_json()["subscribe"]
    assert r["url"].startswith("https://link.zara.example/s/")
    return r["url"].rsplit("/", 1)[1]


def _confirm_code(fake, to):
    raw = next(m["raw"] for m in fake.sent if m["to"] == to)
    text = message_from_bytes(raw, policy=policy.default).get_body(("plain",)).get_content()
    url = next(w for w in text.split() if "/confirm/" in w)
    return url, url.rsplit("/", 1)[1]


def test_sign_up_confirm_by_email_then_on_the_list(a):
    c, fake = _c(), FakeSes()
    _domain(c, fake)
    token = _link(a)
    a.c.post("/api/v1/auth/logout")
    r = a.c.post(f"/s/{token}", data={"email": "Meera@BrightClinic.example", "name": "Meera Shah", "_t": "9",
                                      "_page": "https://cloudesk.example/blog"})
    assert r.status_code == 200 and b"Check your inbox" in r.data
    ct = c.execute("SELECT * FROM news_contacts WHERE email='meera@brightclinic.example'").fetchone()
    assert ct["status"] == "pending" and ct["source"] == "website" and "cloudesk.example/blog" in ct["consent"] and ct["ip_hash"]
    assert newsletter.audience_counts(c)["list"] == 0                           # not before the click
    assert subscribe.send_confirmations(c, _cfg(), client=fake) == 1
    assert subscribe.send_confirmations(c, _cfg(), client=fake) == 0            # once
    sent = fake.sent[-1]
    assert sent["from"] == "news@news.cloudesk.example" and str(sent["tags"]["adxl_confirm"]) == str(ct["id"])
    url, code = _confirm_code(fake, "meera@brightclinic.example")
    assert url.startswith(f"https://link.zara.example/s/{token}/confirm/")
    page = a.c.get(f"/s/{token}/confirm/{code}")                                # a mail scanner opening the link
    assert page.status_code == 200 and b"Confirm subscription" in page.data
    assert c.execute("SELECT status FROM news_contacts WHERE id=?", (ct["id"],)).fetchone()[0] == "pending"
    done = a.c.post(f"/s/{token}/confirm/{code}")
    assert done.status_code == 200 and b"subscribed" in done.data
    row = c.execute("SELECT * FROM news_contacts WHERE id=?", (ct["id"],)).fetchone()
    assert row["status"] == "active" and row["confirmed_at"] and "Confirmed by email" in row["consent"]
    assert newsletter.audience_counts(c)["list"] == 1
    assert a.c.post(f"/s/{token}/confirm/wrong-code").status_code == 404
    assert a.c.post(f"/s/not-a-token/confirm/{code}").status_code == 404


def test_json_bots_bad_emails_rate_limit_and_redirect(a, monkeypatch):
    c = _c()
    cfg = _cfg()
    cfg["offer"]["website"] = "https://cloudesk.example"
    from salesagent.web import api as webapi, app as webapp
    monkeypatch.setattr(webapi, "cfg", lambda: cfg)
    monkeypatch.setattr(webapp, "cfg", lambda: cfg)
    token = _link(a)
    assert a.post("/newsletter/subscribe-link", json={"thanks_url": "https://evil.example/x"}).status_code == 400
    assert a.post("/newsletter/subscribe-link", json={"thanks_url": "https://cloudesk.example/thanks"}).status_code == 200
    a.c.post("/api/v1/auth/logout")
    j = a.c.post(f"/s/{token}", json={"email": "sara@pixelagency.example"})
    assert j.status_code == 200 and j.get_json()["ok"] is True and j.headers["Access-Control-Allow-Origin"] == "*"
    assert a.c.post(f"/s/{token}", json={"email": "nope"}).status_code == 400
    assert a.c.post(f"/s/{token}", json={"email": "x@mailinator.com"}).status_code == 400
    assert a.c.post(f"/s/{token}", data={"email": "bot1@spam.example", "website_url": "http://x"}).status_code in (200, 303)
    assert a.c.post(f"/s/{token}", data={"email": "bot2@spam.example", "_t": "0"}).status_code in (200, 303)
    assert not c.execute("SELECT 1 FROM news_contacts WHERE email LIKE 'bot%'").fetchone()
    r = a.c.post(f"/s/{token}", data={"email": "lee@shop.example"})
    assert r.status_code == 303 and r.headers["Location"] == "https://cloudesk.example/thanks"
    r = a.c.post(f"/s/{token}", data={"email": "kim@shop.example", "redirect": "https://evil.example/"})
    assert r.status_code == 200                                                 # never sent off-site
    assert a.c.post("/s/not-a-token", json={"email": "a@b.example"}).status_code == 404
    subscribe._ip_hits.clear()
    for i in range(subscribe.PER_IP_HOUR):
        a.c.post(f"/s/{token}", json={"email": f"p{i}@many.example"})
    assert a.c.post(f"/s/{token}", json={"email": "last@many.example"}).status_code == 429


def test_unsubscribed_can_come_back_only_by_confirming_and_bounced_stay_out(a):
    c, fake = _c(), FakeSes()
    _domain(c, fake)
    token = _link(a)
    db.suppress(c, "back@shop.example", "newsletter unsubscribe")
    c.execute("INSERT INTO news_contacts (account_id, email, consent, status, created_at, source) VALUES (1,'back@shop.example','x','unsubscribed',?, 'csv')",
              (db.now(),))
    c.execute("INSERT INTO master_emails (email, status, first_seen) VALUES ('dead@shop.example','invalid',?)", (db.now(),))
    c.commit()
    a.c.post("/api/v1/auth/logout")
    a.c.post(f"/s/{token}", data={"email": "back@shop.example"})
    a.c.post(f"/s/{token}", data={"email": "dead@shop.example"})
    assert c.execute("SELECT status FROM news_contacts WHERE email='back@shop.example'").fetchone()[0] == "pending"
    assert not c.execute("SELECT 1 FROM news_contacts WHERE email='dead@shop.example'").fetchone()
    assert db.is_suppressed(c, "back@shop.example")
    subscribe.send_confirmations(c, _cfg(), client=fake)
    _, code = _confirm_code(fake, "back@shop.example")
    a.c.post(f"/s/{token}/confirm/{code}")
    assert not db.is_suppressed(c, "back@shop.example")                         # their own, newer choice
    assert "back@shop.example" in {p["email"] for p in newsletter.audience(c, ["list"])}


def test_confirmation_needs_domain_link_domain_and_not_paused_and_expires(a, monkeypatch):
    c, fake = _c(), FakeSes()
    token = _link(a)
    a.c.post("/api/v1/auth/logout")
    a.c.post(f"/s/{token}", data={"email": "wait@shop.example"})
    assert subscribe.send_confirmations(c, _cfg(), client=fake) == 0            # no verified domain yet
    _domain(c, fake)
    s = newsletter.state(c)
    s["stage"] = "paused"
    newsletter._save_state(c, s)
    assert subscribe.send_confirmations(c, _cfg(), client=fake) == 0
    newsletter.resume(c, "test1")
    t0 = datetime.now(timezone.utc)
    assert subscribe.send_confirmations(c, _cfg(), client=fake, now=t0) == 1
    _, code = _confirm_code(fake, "wait@shop.example")
    c.execute("UPDATE news_contacts SET confirm_sent_at=?", ((t0 - timedelta(days=8)).isoformat(),))
    c.commit()
    assert a.c.post(f"/s/{token}/confirm/{code}").status_code == 404           # old link
    assert newsletter.allowance(c, _cfg())["used"] == 0                        # confirmations aren't bulk emails


def test_ad_form_tick_joins_the_list_and_no_tick_does_not(a, monkeypatch):
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)
    monkeypatch.setattr(mailer, "send", lambda *a, **k: "<m@x>")
    c = _c()
    cid = campaigns.default_id(c)
    token = inbound.source_for(c, cid)["token"]
    a.c.post("/api/v1/auth/logout")
    yes = {"name": "Asha Rao", "email": "asha@dentalcare.example", "platform": "facebook", "ad_name": "Winter offer",
           "Send me updates and offers by email": "Yes", "What do you need?": "A new website"}
    no = {"name": "Ravi Jain", "email": "ravi@autoparts.example", "platform": "facebook", "ad_name": "Winter offer",
          "Send me updates and offers by email": "No", "What do you need?": "A new website"}
    fake = FakeSes()
    _domain(c, fake)
    assert a.c.post(f"/in/{token}", json=yes).status_code == 200
    assert a.c.post(f"/in/{token}", json=no).status_code == 200
    row = c.execute("SELECT * FROM news_contacts WHERE email='asha@dentalcare.example'").fetchone()
    # the public link can't prove who ticked it: double opt-in, not on the list before the person's own click
    assert row["status"] == "pending" and row["source"] == "ad" and "Winter offer" in row["consent"] and row["lead_id"]
    assert newsletter.audience(c, ["list"]) == []
    assert not c.execute("SELECT 1 FROM news_contacts WHERE email='ravi@autoparts.example'").fetchone()
    assert subscribe.send_confirmations(c, _cfg(), client=fake) == 1
    _, code = _confirm_code(fake, "asha@dentalcare.example")
    s_token = subscribe.settings(c)["token"]
    assert a.c.post(f"/s/{s_token}/confirm/{code}").status_code == 200
    assert {p["email"] for p in newsletter.audience(c, ["list"])} == {"asha@dentalcare.example"}
    assert "ravi@autoparts.example" in {p["email"] for p in newsletter.audience(c, ["inbound"])}   # only by choice
    assert subscribe.consent_question({"Keep me posted?": "agree"}) == "Keep me posted?"
    assert subscribe.consent_question({"Your budget": "yes"}) is None


def test_confirmation_bounce_event_and_clear_keeps_signups(a, sns):
    key, _calls = sns
    c, fake = _c(), FakeSes()
    _domain(c, fake)
    token = _link(a)
    a.c.post("/api/v1/auth/logout")
    a.c.post(f"/s/{token}", data={"email": "gone@shop.example"})
    subscribe.send_confirmations(c, _cfg(), client=fake)
    cid = c.execute("SELECT id FROM news_contacts WHERE email='gone@shop.example'").fetchone()[0]
    event = {"eventType": "Bounce", "bounce": {"bounceType": "Permanent"},
             "mail": {"tags": {"adxl_account": ["1"], "adxl_confirm": [str(cid)]}}}
    body = _signed(key, {"Type": "Notification", "MessageId": "c-1", "Message": json.dumps(event)})
    assert a.c.post("/webhooks/ses", data=json.dumps(body)).get_json()["result"] == "bounced"
    assert c.execute("SELECT status FROM news_contacts WHERE id=?", (cid,)).fetchone()[0] == "bounced"
    assert db.is_suppressed(c, "gone@shop.example")
    c.execute("INSERT INTO news_contacts (account_id, email, consent, status, created_at, source) VALUES (1,'site@shop.example','x','active',?,'website')", (db.now(),))
    c.execute("INSERT INTO news_contacts (account_id, email, consent, status, created_at, source) VALUES (1,'csv@shop.example','x','active',?,'csv')", (db.now(),))
    c.commit()
    newsletter.clear_list(c)
    left = {r[0] for r in c.execute("SELECT email FROM news_contacts WHERE status='active'")}
    assert left == {"site@shop.example"}


def test_renew_kills_the_old_link(a):
    old = _link(a)
    new = a.post("/newsletter/subscribe-link/renew", json={"confirm": True}).get_json()["subscribe"]["url"].rsplit("/", 1)[1]
    assert new != old
    a.c.post("/api/v1/auth/logout")
    assert a.c.post(f"/s/{old}", json={"email": "a@shop.example"}).status_code == 404
    assert a.c.post(f"/s/{new}", json={"email": "a@shop.example"}).status_code == 200


def test_sign_up_redirect_backslash_trick_stays_on_site(a, monkeypatch):
    cfg = _cfg()
    cfg["offer"]["website"] = "https://cloudesk.example"
    from salesagent.web import api as webapi, app as webapp
    monkeypatch.setattr(webapi, "cfg", lambda: cfg)
    monkeypatch.setattr(webapp, "cfg", lambda: cfg)
    token = _link(a)
    a.c.post("/api/v1/auth/logout")
    r = a.c.post(f"/s/{token}", data={"email": "kim@shop.example", "redirect": "https://evil.example\\@cloudesk.example/"})
    assert r.status_code == 200 and "Location" not in r.headers               # a browser would have gone to evil.example
    r = a.c.post(f"/s/{token}", data={"email": "lee@shop.example", "redirect": "https://cloudesk.example/thanks"})
    assert r.status_code == 303 and r.headers["Location"] == "https://cloudesk.example/thanks"


def test_public_form_tick_cannot_put_strangers_on_the_list(a, monkeypatch):
    """Anyone can read the /in/<token> link from the customer's website HTML and post any address with a 'yes'.
    That must never make the customer newsletter a stranger: pending + one confirmation email, nothing more."""
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)
    monkeypatch.setattr(mailer, "send", lambda *a, **k: "<m@x>")
    c = _c()
    cid = campaigns.default_id(c)
    token = inbound.source_for(c, cid)["token"]
    a.c.post("/api/v1/auth/logout")
    tick = {"Send me updates and offers by email": "yes", "message": "Need a website"}
    # JSON claiming to be a Google Ads lead, and a form post with Google paid UTM tags: both still unverified
    assert a.c.post(f"/in/{token}", json={"email": "victim1@stranger.example", "platform": "google", **tick}).status_code == 200
    assert a.c.post(f"/in/{token}", data={"email": "victim2@stranger.example", "utm_medium": "cpc", "utm_source": "google",
                                          "_t": "9", **tick}).status_code in (200, 302, 303)
    # victim2 is attached to victim1's lead (same company domain): the tick is victim2's own, never victim1's again
    rows = {r["email"]: r["status"] for r in c.execute("SELECT email, status FROM news_contacts")}
    assert rows == {"victim1@stranger.example": "pending", "victim2@stranger.example": "pending"}
    assert newsletter.audience(c, ["list"]) == []
    # posting again doesn't re-send or activate
    a.c.post(f"/in/{token}", json={"email": "victim1@stranger.example", "platform": "google", **tick})
    assert c.execute("SELECT status FROM news_contacts WHERE email='victim1@stranger.example'").fetchone()[0] == "pending"


def test_verified_sources_still_join_at_once(a, monkeypatch):
    """Google Ads lead form webhook (key-checked), HubSpot and Google Sheet: the platform verified them."""
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)
    monkeypatch.setattr(mailer, "send", lambda *a, **k: "<m@x>")
    c = _c()
    cid = campaigns.default_id(c)
    assert a.post(f"/campaigns/{cid}/inbound/google", json={"key": "zara-google-key-1"}).status_code == 200
    token = inbound.source_for(c, cid)["token"]
    lead = {"lead_id": "g-9", "google_key": "zara-google-key-1", "campaign_name": "Spring",
            "user_column_data": [{"column_id": "FULL_NAME", "string_value": "Meera Shah"},
                                 {"column_id": "EMAIL", "string_value": "meera@brightclinic.example"},
                                 {"column_name": "Send me updates by email", "column_id": "Q1", "string_value": "Yes"}]}
    assert a.c.post(f"/in/{token}/google", json=lead).status_code == 200
    row = c.execute("SELECT * FROM news_contacts WHERE email='meera@brightclinic.example'").fetchone()
    assert row["status"] == "active" and row["source"] == "ad"
    shape = inbound.from_hubspot({"submittedAt": 1, "values": [{"name": "email", "value": "hub@clinic.example"},
                                                               {"name": "newsletter", "value": "yes"}]})
    inbound.receive(c, _cfg(), cid, None, channel="hubspot", lead_shape=shape)
    assert c.execute("SELECT status FROM news_contacts WHERE email='hub@clinic.example'").fetchone()[0] == "active"
