"""AdxLead Bulk: newsletters through Amazon SES - audience rules, quota, test stages, pauses, SNS events, routes."""
import base64
import json
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy

import pytest
import responses

from salesagent import db, newsletter, plans, ses, webhooks_ses
from tests.test_api import Api, client, seed  # noqa: F401  (fixtures)

TOPIC = "arn:aws:sns:ap-south-1:123456789012:adxlead-ses"


class FakeSes:
    def __init__(self, verified=True):
        self.verified, self.sent, self.domains = verified, [], []

    def create_domain(self, d):
        self.domains.append(d)
        return {"exists": True, "verified": self.verified, "tokens": ["aaa", "bbb", "ccc"],
                "mail_from": f"bounce.{d}", "mail_from_status": "SUCCESS", "dkim_status": "SUCCESS"}

    def get_domain(self, d):
        return self.create_domain(d)

    def ensure_tenant(self, acct, d):
        return None

    def send_raw(self, raw, from_addr, to, tags=None, tenant=None):
        self.sent.append({"raw": raw, "from": from_addr, "to": to, "tags": tags})
        return f"ses-{len(self.sent)}"


@pytest.fixture
def a(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SES_ACCESS_KEY_ID", "AKIDEXAMPLE")
    monkeypatch.setenv("SES_SECRET_ACCESS_KEY", "secret")
    return Api(client)


def _c():
    from salesagent.web import app as webapp
    return webapp.conn()


def _cfg():
    from salesagent.web import api
    c = api.cfg()
    c.setdefault("offer", {})["postal_address"] = "B 273, Greater Noida, India"
    return c


def _people(c, n=1, start=0):
    ids = []
    for i in range(start, start + n):
        lid = seed(c, email=f"p{i}@client{i}.example", company=f"Client {i}", domain=f"client{i}.example", status="replied")
        db.add_message(c, lid, "inbound", "Re: hi", "Thanks", status="received")
        ids.append(lid)
    return ids


def _domain(c, fake):
    return newsletter.add_domain(c, "news.cloudesk.example", client=fake)


# ---------------------------------------------------------------- who may get it
def test_audience_only_people_with_a_relationship(a):
    c = _c()
    cold = seed(c, email="cold@found.example", domain="found.example", company="Found Co", status="in_sequence")    # found + emailed, no reply
    replied = _people(c)[0]
    won = seed(c, email="boss@won.example", domain="won.example", company="Won Co", status="won")
    inbound = seed(c, email="form@site.example", domain="site.example", company="Site Co", status="new")
    db.update_lead(c, inbound, origin="verified")
    fake = seed(c, email="bot@spam.example", domain="spam.example", company="Spam Co", status="disqualified")
    db.update_lead(c, fake, origin="suspicious")
    gone = _people(c, 1, start=5)[0]
    db.suppress(c, "p5@client5.example", "unsubscribed")
    emails = {r["email"] for r in newsletter.audience(c, list(newsletter.AUDIENCES))}
    assert emails == {"p0@client0.example", "boss@won.example", "form@site.example"}
    assert "cold@found.example" not in emails and cold and replied and won and gone
    counts = newsletter.audience_counts(c)
    assert counts["replied"] == 1 and counts["clients"] == 1 and counts["inbound"] == 1


def test_trial_and_plans_allowance(a, monkeypatch):
    assert plans.bulk_per_month({"id": "starter", "bulk_per_month": 1000}) == 1000
    assert [plans.bulk_per_month(p) for p in plans.PLANS] == [1000, 3000, 10000]
    assert plans.bulk_per_month(plans.TRIAL) == 0 and plans.bulk_per_month(plans.OWNER) is None
    c = _c()
    assert newsletter.allowance(c, _cfg())["left"] is None                              # the owner: no limit
    growth = next(p for p in plans.PLANS if p["id"] == "growth")
    monkeypatch.setattr(plans, "for_account", lambda *a, **k: growth)
    assert newsletter.allowance(c, _cfg())["left"] == 3000
    newsletter.add_credits(c, 5000, "pack")
    assert newsletter.allowance(c, _cfg()) == {"monthly": 3000, "used": 0, "monthly_left": 3000, "credits": 5000, "left": 8000}
    c.execute("UPDATE news_credits SET expires_at='2000-01-01T00:00:00+00:00'")
    assert newsletter.allowance(c, _cfg())["credits"] == 0                              # expired packs don't count


# ---------------------------------------------------------------- sending, test stages, pauses
def _newsletter(c, fake, n):
    _domain(c, fake)
    _people(c, n)
    cid = newsletter.create(c, _cfg(), "December news", "Hi {first_name},\nWe now build Next.js apps. https://cloudesk.example",
                            ["replied"], from_name="Rohit", from_local="news")
    newsletter.start(c, _cfg(), cid)
    return cid


def test_first_test_stage_sends_100_then_waits_and_moves_on(a):
    c, fake = _c(), FakeSes()
    _newsletter(c, fake, 130)
    t0 = datetime(2026, 12, 8, 10, tzinfo=timezone.utc)
    assert newsletter.tick(c, _cfg(), client=fake, now=t0) == 100
    assert newsletter.tick(c, _cfg(), client=fake, now=t0 + timedelta(hours=2)) == 0       # judged after 24 hours
    note = c.execute("SELECT note FROM news_campaigns").fetchone()["note"]
    assert "24 hours" in note
    assert newsletter.tick(c, _cfg(), client=fake, now=t0 + timedelta(hours=25)) == 30     # test 2 starts with the rest
    assert newsletter.state(c)["stage"] == "test2"
    assert c.execute("SELECT status FROM news_campaigns").fetchone()["status"] == "sent"


def test_message_has_domain_address_unsubscribe_and_no_tracking(a):
    c, fake = _c(), FakeSes()
    _newsletter(c, fake, 1)
    newsletter.tick(c, _cfg(), client=fake)
    sent = fake.sent[0]
    msg = message_from_bytes(sent["raw"], policy=policy.default)
    assert sent["from"] == "news@news.cloudesk.example" and msg["From"].endswith("<news@news.cloudesk.example>")
    assert msg["List-Unsubscribe"].startswith("<https://adxlead.test/u/") and msg["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    text = msg.get_body(("plain",)).get_content()
    assert "Hi Mike," in text and "B 273, Greater Noida, India" in text and "Unsubscribe: https://adxlead.test/u/" in text
    html = msg.get_body(("html",)).get_content()
    assert "<img" not in html and '<a href="https://cloudesk.example">' in html
    assert sent["tags"]["adxl_account"] == 1 and str(sent["tags"]["adxl_send"]).isdigit()


def test_bounces_pause_sending_and_suppress(a):
    c, fake = _c(), FakeSes()
    _newsletter(c, fake, 100)
    t0 = datetime(2026, 12, 8, 10, tzinfo=timezone.utc)
    newsletter.tick(c, _cfg(), client=fake, now=t0)
    ids = [r["id"] for r in c.execute("SELECT id FROM news_sends WHERE status='sent' ORDER BY id LIMIT 4")]
    alerts = []
    for sid in ids:
        newsletter.record_event(c, sid, "bounced", permanent=True)
    assert db.is_suppressed(c, c.execute("SELECT email FROM news_sends WHERE id=?", (ids[0],)).fetchone()[0])
    s = newsletter.check_health(c, notify_owner=lambda *x: alerts.append(x), now=t0 + timedelta(hours=1))
    assert s["stage"] == "paused" and "bounced" in s["paused_reason"]
    assert newsletter.tick(c, _cfg(), client=fake, now=t0 + timedelta(days=2)) == 0
    newsletter.resume(c, "test2")
    assert newsletter.state(c)["stage"] == "test2"


def test_soft_bounce_ignored_and_one_complaint_pauses(a):
    c, fake = _c(), FakeSes()
    _newsletter(c, fake, 50)
    newsletter.tick(c, _cfg(), client=fake)
    sid = c.execute("SELECT id FROM news_sends WHERE status='sent' LIMIT 1").fetchone()[0]
    newsletter.record_event(c, sid, "bounced", permanent=False)
    assert c.execute("SELECT status FROM news_sends WHERE id=?", (sid,)).fetchone()[0] == "sent"
    newsletter.record_event(c, sid, "complained")
    assert newsletter.state(c)["stage"] == "paused"


def test_send_needs_verified_domain_link_domain_and_address(a, monkeypatch):
    c = _c()
    _people(c, 2)
    with pytest.raises(newsletter.NewsError):
        newsletter.create(c, _cfg(), "Hi", "Body", ["replied"])                          # no domain yet
    _domain(c, FakeSes(verified=False))
    with pytest.raises(newsletter.NewsError, match="Verify"):
        newsletter.create(c, _cfg(), "Hi", "Body", ["replied"])
    _domain(c, FakeSes())
    cid = newsletter.create(c, _cfg(), "Hi", "Body", ["replied"])
    monkeypatch.setenv("PUBLIC_BASE_URL", "")
    with pytest.raises(newsletter.NewsError, match="link domain"):
        newsletter.start(c, _cfg(), cid)
    with pytest.raises(ses.SesError):
        ses.clean_domain("news.adxlead.com")


def test_quota_stops_sending(a, monkeypatch):
    c, fake = _c(), FakeSes()
    starter = {**next(p for p in plans.PLANS if p["id"] == "starter"), "bulk_per_month": 3}
    monkeypatch.setattr(plans, "for_account", lambda *a, **k: starter)
    _newsletter(c, fake, 5)
    assert newsletter.tick(c, _cfg(), client=fake) == 3
    assert newsletter.tick(c, _cfg(), client=fake) == 0
    assert "used up" in c.execute("SELECT note FROM news_campaigns").fetchone()["note"]
    newsletter.add_credits(c, 10, "pack")
    assert newsletter.tick(c, _cfg(), client=fake) == 2
    assert c.execute("SELECT used FROM news_credits").fetchone()[0] == 2


# ---------------------------------------------------------------- SES events from SNS
def _keypair():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "sns.amazonaws.com")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now).not_valid_after(now + timedelta(days=1)).sign(key, hashes.SHA256()))
    return key, cert.public_bytes(serialization.Encoding.PEM)


def _signed(key, msg):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    msg = {"SignatureVersion": "2", "SigningCertURL": "https://sns.ap-south-1.amazonaws.com/SimpleNotificationService-x.pem",
           "TopicArn": TOPIC, "Timestamp": "2026-12-08T10:00:00Z", **msg}
    msg["Signature"] = base64.b64encode(key.sign(webhooks_ses._string_to_sign(msg), padding.PKCS1v15(), hashes.SHA256())).decode()
    return msg


@pytest.fixture
def sns(monkeypatch):
    key, pem = _keypair()
    webhooks_ses._CERTS.clear()
    monkeypatch.setenv("SES_SNS_TOPIC_ARN", TOPIC)
    calls = []

    class R:
        status_code, content = 200, pem

    def fake_get(url, timeout=10):
        calls.append(url)
        return R()
    monkeypatch.setattr(webhooks_ses.net, "get", fake_get)
    return key, calls


def test_sns_bounce_through_the_route(a, sns):
    key, calls = sns
    c, fake = _c(), FakeSes()
    _newsletter(c, fake, 1)
    newsletter.tick(c, _cfg(), client=fake)
    sid = c.execute("SELECT id, email FROM news_sends").fetchone()
    event = {"eventType": "Bounce", "bounce": {"bounceType": "Permanent"},
             "mail": {"tags": {"adxl_account": ["1"], "adxl_send": [str(sid["id"])]}}}
    body = _signed(key, {"Type": "Notification", "MessageId": "m-1", "Message": json.dumps(event)})
    r = a.c.post("/webhooks/ses", data=json.dumps(body), content_type="text/plain")
    assert r.status_code == 200 and r.get_json()["result"] == "bounced"
    assert db.is_suppressed(c, sid["email"])
    assert a.c.post("/webhooks/ses", data=json.dumps(body)).get_json()["result"] == "duplicate"
    bad = dict(body, Message=json.dumps({**event, "bounce": {"bounceType": "Transient"}}))            # changed after signing
    assert a.c.post("/webhooks/ses", data=json.dumps(dict(bad, MessageId="m-2"))).status_code == 403
    other = _signed(key, {"Type": "Notification", "MessageId": "m-3", "Message": "{}", "TopicArn": "arn:aws:sns:x:1:evil"})
    assert a.c.post("/webhooks/ses", data=json.dumps(other)).status_code == 403


def test_sns_subscription_and_cert_host_rules(a, sns):
    key, calls = sns
    ok = _signed(key, {"Type": "SubscriptionConfirmation", "MessageId": "s-1", "Token": "t", "Message": "confirm",
                       "SubscribeURL": "https://sns.ap-south-1.amazonaws.com/?Action=ConfirmSubscription&Token=t"})
    assert a.c.post("/webhooks/ses", data=json.dumps(ok)).get_json()["result"] == "subscribed"
    assert calls[-1].startswith("https://sns.ap-south-1.amazonaws.com/?Action=ConfirmSubscription")
    evil = _signed(key, {"Type": "SubscriptionConfirmation", "MessageId": "s-2", "Token": "t", "Message": "x",
                         "SubscribeURL": "https://evil.example/steal"})
    assert a.c.post("/webhooks/ses", data=json.dumps(evil)).status_code == 403
    cert = dict(ok, MessageId="s-3", SigningCertURL="https://sns.evil.example.com/x.pem")
    assert a.c.post("/webhooks/ses", data=json.dumps(cert)).status_code == 403


# ---------------------------------------------------------------- routes
def test_routes_domain_create_test_send(a, monkeypatch):
    fake = FakeSes()
    monkeypatch.setattr(ses, "Client", lambda *x, **k: fake)
    c = _c()
    db.set_setting(c, "cfg:offer.postal_address", json.dumps("B 273, Greater Noida"))
    _people(c, 2)
    r = a.post("/newsletter/domain", {"domain": "https://News.Cloudesk.example/"})
    assert r.status_code == 200, r.get_json()
    recs = r.get_json()["domain"]["records"]
    assert recs[0] == {"type": "CNAME", "name": "aaa._domainkey.news.cloudesk.example", "value": "aaa.dkim.amazonses.com", "for": "DKIM"}
    assert any(x["type"] == "MX" and x["value"] == "feedback-smtp.ap-south-1.amazonses.com" for x in recs)
    r = a.post("/newsletter/campaigns", {"subject": "News", "body": "Hello {first_name}", "audience": ["replied", "evil"]})
    assert r.status_code == 200, r.get_json()
    cid = r.get_json()["id"]
    assert a.post(f"/newsletter/campaigns/{cid}/test", {"to": "rohit@cloudesk.example"}).status_code == 200
    assert fake.sent[-1]["to"] == "rohit@cloudesk.example"
    assert a.post(f"/newsletter/campaigns/{cid}/send", {}).status_code == 400                    # needs confirm
    ov = a.get("/newsletter").get_json()
    assert ov["stage"] == "test1" and ov["audience_counts"]["replied"] == 2 and ov["campaigns"][0]["total"] == 2


@responses.activate
def test_ses_client_signs_and_reads_quota(monkeypatch):
    monkeypatch.setenv("SES_ACCESS_KEY_ID", "AKIDEXAMPLE")
    monkeypatch.setenv("SES_SECRET_ACCESS_KEY", "secret")
    monkeypatch.setenv("SES_REGION", "ap-south-1")
    responses.get("https://email.ap-south-1.amazonaws.com/v2/email/account",
                  json={"ProductionAccessEnabled": True, "SendQuota": {"Max24HourSend": 50000, "MaxSendRate": 14, "SentLast24Hours": 3}})
    q = ses.Client().quota()
    assert q == {"production": True, "max_24h": 50000, "per_second": 14, "sent_24h": 3, "enforcement": None}
    auth = responses.calls[0].request.headers["authorization"]
    assert auth.startswith("AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/") and "/ap-south-1/ses/aws4_request" in auth
    assert "secret" not in auth


# ---------------------------------------------------------------- the customer's own list
def test_uploaded_list_needs_consent_and_gets_its_own_unsubscribe(a):
    import io
    c, fake = _c(), FakeSes()
    csv = b"Email,Name,Company\nanna@shop.example,Anna Lee,Shop Co\nANNA@shop.example,dup,\nnot-an-email,x,\ngone@shop.example,G,\n"
    db.suppress(c, "gone@shop.example", "unsubscribed")
    r = a.c.post("/api/v1/newsletter/contacts", data={"file": (io.BytesIO(csv), "list.csv"), "consent": "Signed up on our site"},
                 headers=a.h(), content_type="multipart/form-data")
    assert r.status_code == 400 and "Confirm" in r.get_json()["message"]                 # the consent box is required
    r = a.c.post("/api/v1/newsletter/contacts", data={"file": (io.BytesIO(csv), "list.csv"), "consent": "short", "confirm": "yes"},
                 headers=a.h(), content_type="multipart/form-data")
    assert r.status_code == 400                                                          # and how they agreed
    r = a.c.post("/api/v1/newsletter/contacts", data={"file": (io.BytesIO(csv), "list.csv"), "consent": "Signed up on our site",
                                                      "confirm": "yes"}, headers=a.h(), content_type="multipart/form-data")
    assert r.get_json() == {"added": 1, "duplicates": 1, "skipped": 1, "unsubscribed_or_bounced": 1,
                            "list": {"active": 1, "pending": 0, "unsubscribed": 0, "bounced": 0}}
    _domain(c, fake)
    cid = newsletter.create(c, _cfg(), "Hi", "Hello {first_name} at {company}", ["list"])
    newsletter.start(c, _cfg(), cid)
    assert newsletter.tick(c, _cfg(), client=fake) == 1
    msg = message_from_bytes(fake.sent[0]["raw"], policy=policy.default)
    assert "Hello Anna at Shop Co" in msg.get_body(("plain",)).get_content()
    unsub = msg["List-Unsubscribe"].strip("<>")
    token = unsub.rsplit("/u/", 1)[1]
    assert token.startswith("c1-")
    assert a.c.get(f"/u/{token}").status_code == 200                                     # asks first (mail scanners)
    assert c.execute("SELECT status FROM news_contacts").fetchone()[0] == "active"
    a.c.post(f"/u/{token}", data={"List-Unsubscribe": "One-Click"})
    assert c.execute("SELECT status FROM news_contacts").fetchone()[0] == "unsubscribed"
    assert db.is_suppressed(c, "anna@shop.example")
    assert a.c.get("/u/c1-999.badsignature").status_code == 404


def test_admin_overview_shows_bulk_state(a):
    c, fake = _c(), FakeSes()
    _newsletter(c, fake, 2)
    newsletter.tick(c, _cfg(), client=fake)
    acct = next(x for x in a.get("/admin/overview").get_json()["accounts"] if x["id"] == 1)
    assert acct["bulk"]["stage"] == "test1" and acct["bulk"]["sent_month"] == 2 and acct["bulk"]["monthly"] is None


def test_repeat_every_90_days_skips_people_who_heard_from_you_recently(a):
    c, fake = _c(), FakeSes()
    newsletter.resume(c, "full")
    _domain(c, fake)
    _people(c, 3)
    cid = newsletter.create(c, _cfg(), "Checking in", "Hi {first_name},\nAny new work coming up?", ["replied"], repeat_days=90)
    newsletter.start(c, _cfg(), cid)
    t0 = datetime(2026, 12, 8, 10, tzinfo=timezone.utc)
    assert newsletter.tick(c, _cfg(), client=fake, now=t0) == 3
    first = c.execute("SELECT * FROM news_campaigns WHERE id=?", (cid,)).fetchone()
    assert first["status"] == "sent" and first["next_run_at"].startswith("2027-03-08")
    assert newsletter.tick(c, _cfg(), client=fake, now=t0 + timedelta(days=30)) == 0          # not yet
    _people(c, 1, start=7)                                                                    # someone new since
    other = newsletter.create(c, _cfg(), "Other news", "Hi", ["replied"])                     # p0 heard from us 10 days ago
    c.execute("DELETE FROM news_sends WHERE campaign_id=? AND email!='p0@client0.example'", (other,))
    c.execute("UPDATE news_sends SET status='sent', sent_at=? WHERE campaign_id=?", ((t0 + timedelta(days=80)).isoformat(), other))
    c.execute("UPDATE news_campaigns SET status='sent' WHERE id=?", (other,))
    c.commit()
    assert newsletter.tick(c, _cfg(), client=fake, now=t0 + timedelta(days=91)) == 3
    copy = c.execute("SELECT * FROM news_campaigns WHERE parent_id=?", (cid,)).fetchone()
    got = {r[0] for r in c.execute("SELECT email FROM news_sends WHERE campaign_id=?", (copy["id"],))}
    assert "p0@client0.example" not in got and "p7@client7.example" in got and len(got) == 3
    assert copy["repeat_days"] == 90 and copy["next_run_at"]
    assert c.execute("SELECT next_run_at FROM news_campaigns WHERE id=?", (cid,)).fetchone()[0] is None
    newsletter.stop_repeat(c, cid)                                                             # stops the whole chain
    assert not c.execute("SELECT 1 FROM news_campaigns WHERE repeat_days IS NOT NULL").fetchone()
    with pytest.raises(newsletter.NewsError):
        newsletter.create(c, _cfg(), "x", "y", ["replied"], repeat_days=7)


def test_repeat_route_and_stop(a):
    c, fake = _c(), FakeSes()
    _domain(c, fake)
    _people(c, 1)
    r = a.post("/newsletter/campaigns", json={"subject": "Hi", "body": "Hello", "audience": ["replied"], "repeat_days": 60}).get_json()
    assert next(x for x in r["overview"]["campaigns"] if x["id"] == r["id"])["repeat_days"] == 60
    o = a.post(f"/newsletter/campaigns/{r['id']}/repeat-stop", json={}).get_json()["overview"]
    assert next(x for x in o["campaigns"] if x["id"] == r["id"])["repeat_days"] is None


def test_newsletter_links_the_business_name(a):
    cfg = _cfg()
    cfg["offer"].update(company="Cloudesk Work", brand_link="https://www.cloudesk.work")
    c = {"from_local": "news", "domain": "news.cloudesk.example", "from_name": "", "subject": "Hi", "reply_to": "",
         "body": "Hi {first_name},\nNews from Cloudesk Work."}
    _, raw = newsletter.build(cfg, c, {"name": "Sam", "company": "", "unsubscribe": "https://adxlead.test/u/x"}, "s@x.example")
    html = message_from_bytes(raw, policy=policy.default).get_body(("html",)).get_content()
    assert '<a href="https://www.cloudesk.work">Cloudesk Work</a>' in html
