"""AdxLead's own plans: Stripe (USD) and Razorpay (INR) checkout, signed webhooks, grace period, cancel."""
import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from salesagent import billing, db, plans
from salesagent.web import app as webapp
from test_api import Api, client  # noqa: F401  (fixture)


class Resp:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


@pytest.fixture
def platform(tmp_path, monkeypatch):
    monkeypatch.setenv("SAAS_STRIPE_SECRET_KEY", "sk_test_x")
    monkeypatch.setenv("SAAS_STRIPE_WEBHOOK_SECRET", "whsec_test")
    monkeypatch.setenv("SAAS_RAZORPAY_KEY_ID", "rzp_test_x")
    monkeypatch.setenv("SAAS_RAZORPAY_KEY_SECRET", "rzp_secret")
    monkeypatch.setenv("SAAS_RAZORPAY_WEBHOOK_SECRET", "rzp_whsec")
    c = db.connect(str(tmp_path / "p.db"))
    c.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'Studio', 'trial', ?, 'active')", (db.now(),))
    c.commit()
    return c


def fake_post(calls, replies):
    def post(url, **kw):
        calls.append((url, kw))
        for key, val in replies.items():
            if url.endswith(key):
                return Resp(val)
        raise AssertionError(url)
    return post


def test_usd_checkout_is_a_stripe_subscription_with_the_plan_price(platform):
    calls = []
    url = billing.checkout(platform, 2, "growth", "USD", "a@studio.example", "https://app.example",
                           http_post=fake_post(calls, {"/checkout/sessions": {"url": "https://checkout.stripe.com/x"}}))
    assert url == "https://checkout.stripe.com/x"
    data = calls[0][1]["data"]
    assert data["mode"] == "subscription" and data["line_items[0][price_data][unit_amount]"] == "14900"
    assert data["metadata[account_id]"] == "2" and data["metadata[plan]"] == "growth"
    assert data["success_url"].startswith("https://app.example/billing")


def test_inr_checkout_makes_the_razorpay_plan_once(platform):
    calls = []
    post = fake_post(calls, {"/plans": {"id": "plan_1"}, "/subscriptions": {"id": "sub_1", "short_url": "https://rzp.io/x"}})
    assert billing.checkout(platform, 2, "starter", "INR", "a@x.example", "https://app.example", http_post=post) == "https://rzp.io/x"
    billing.checkout(platform, 2, "starter", "INR", "a@x.example", "https://app.example", http_post=post)
    assert [u for u, _ in calls].count("https://api.razorpay.com/v1/plans") == 1
    plan_call = next(kw for u, kw in calls if u.endswith("/plans"))
    assert plan_call["json"]["item"]["amount"] == 199900 and plan_call["json"]["item"]["currency"] == "INR"
    sub = next(kw for u, kw in calls if u.endswith("/subscriptions"))
    assert sub["json"]["notes"] == {"account_id": "2", "plan": "starter", "currency": "INR"}


@pytest.mark.parametrize("status", ["pending", "suspended", "banned"])
def test_only_active_customer_accounts_can_pay(platform, status):
    platform.execute("UPDATE accounts SET status=? WHERE id=2", (status,))
    with pytest.raises(billing.BillingError):
        billing.checkout(platform, 2, "growth", "USD", "a@x.example", "https://app.example", http_post=fake_post([], {}))
    with pytest.raises(billing.BillingError):
        billing.checkout(platform, 1, "growth", "USD", "a@x.example", "https://app.example", http_post=fake_post([], {}))


def stripe_headers(body, secret="whsec_test"):
    ts = int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return {"Stripe-Signature": f"t={ts},v1={sig}"}


def stripe_event(eid, typ, obj):
    return json.dumps({"id": eid, "type": typ, "data": {"object": obj}}).encode()


def test_stripe_webhook_activates_only_with_signature_and_right_amount(platform):
    good = stripe_event("evt_1", "checkout.session.completed", {"metadata": {"account_id": "2", "plan": "growth"}, "payment_status": "paid",
                        "amount_total": 14900, "currency": "usd", "subscription": "sub_s", "customer": "cus_1"})
    assert billing.receive(platform, "stripe", good, stripe_headers(good, "wrong"))[0] == 400
    assert billing.receive(platform, "stripe", good, stripe_headers(good)) == (200, "plan growth active")
    acct = platform.execute("SELECT * FROM accounts WHERE id=2").fetchone()
    assert acct["plan"] == "growth" and acct["billing_status"] == "active" and acct["billing_subscription"] == "sub_s"
    assert billing.receive(platform, "stripe", good, stripe_headers(good)) == (200, "already handled")
    cheap = stripe_event("evt_2", "checkout.session.completed", {"metadata": {"account_id": "2", "plan": "agency"}, "payment_status": "paid",
                         "amount_total": 100, "currency": "usd"})
    assert "mismatch" in billing.receive(platform, "stripe", cheap, stripe_headers(cheap))[1]
    assert platform.execute("SELECT plan FROM accounts WHERE id=2").fetchone()[0] == "growth"


def test_failed_payment_has_a_grace_period_then_stops_the_account(platform):
    billing.activate(platform, 2, "growth", "stripe", "sub_s")
    end = int((datetime.now(timezone.utc) - timedelta(days=1)).timestamp())
    failed = stripe_event("evt_3", "invoice.payment_failed", {"subscription": "sub_s", "lines": {"data": [{"period": {"end": end}}]}})
    assert billing.receive(platform, "stripe", failed, stripe_headers(failed))[1] == "payment failed"
    assert plans.rules(platform, 2).get("expired") is not True            # still inside the grace days
    platform.execute("UPDATE accounts SET billing_period_end=? WHERE id=2",
                     ((datetime.now(timezone.utc) - timedelta(days=billing.GRACE_DAYS + 1)).isoformat(),))
    assert plans.rules(platform, 2)["expired"] is True
    paid = stripe_event("evt_4", "invoice.paid", {"subscription": "sub_s", "lines": {"data": [{"period": {"end": end + 40 * 86400}}]}})
    billing.receive(platform, "stripe", paid, stripe_headers(paid))
    assert plans.rules(platform, 2).get("expired") is not True


def test_razorpay_webhook_checks_signature_amount_and_subscription(platform):
    def send(eid, event, sub_id="sub_r", amount=599900):
        body = json.dumps({"event": event, "payload": {
            "subscription": {"entity": {"id": sub_id, "notes": {"account_id": "2", "plan": "growth"}, "current_end": int(time.time()) + 86400 * 30}},
            "payment": {"entity": {"amount": amount, "currency": "INR"}}}}).encode()
        sig = hmac.new(b"rzp_whsec", body, hashlib.sha256).hexdigest()
        return billing.receive(platform, "razorpay", body, {"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": eid})
    platform.execute("UPDATE accounts SET billing_subscription='sub_r' WHERE id=2")
    assert send("e1", "subscription.charged", amount=100)[1].startswith("amount mismatch")
    assert send("e2", "subscription.charged") == (200, "plan growth active")
    assert send("e3", "subscription.charged", sub_id="sub_other")[1] == "subscription doesn't match the account"
    assert send("e4", "subscription.cancelled")[1] == "cancelled"
    assert platform.execute("SELECT billing_status FROM accounts WHERE id=2").fetchone()[0] == "cancelled"


def test_billing_routes_for_customer_and_owner(client, monkeypatch):  # noqa: F811
    from werkzeug.security import generate_password_hash
    owner = Api(client)
    pc = webapp.platform_conn()
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'Studio', 'trial', ?, 'active')", (db.now(),))
    pc.execute("INSERT INTO users (account_id, email, name, password_hash, email_verified_at, created_at) VALUES (2,'a@studio.example','A',?,?,?)",
               (generate_password_hash("a long password here"), db.now(), db.now()))
    pc.commit()
    assert owner.get("/billing").get_json()["owner"] is True
    assert owner.post("/admin/accounts/2/plan", {"plan": "agency"}).get_json()["plan"] == "agency"
    assert owner.post("/admin/accounts/1/plan", {"plan": "agency"}).status_code == 400
    cust = webapp.app.test_client()
    csrf = cust.post("/api/v1/auth/login", json={"user": "a@studio.example", "password": "a long password here"}).get_json()["csrf"]
    b = cust.get("/api/v1/billing").get_json()
    assert b["plan"]["id"] == "agency" and len(b["plans"]) == 3
    assert cust.post("/api/v1/admin/accounts/2/plan", json={"plan": "agency"}, headers={"X-CSRF-Token": csrf}).status_code == 403
    monkeypatch.delenv("SAAS_STRIPE_SECRET_KEY", raising=False)
    r = cust.post("/api/v1/billing/checkout", json={"plan": "growth", "currency": "USD"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 400 and "aren't set up" in r.get_json()["message"]


def test_saas_webhook_route_is_reachable_without_a_form_token(client, monkeypatch):  # noqa: F811
    """Stripe and Razorpay post from their servers: no session, no CSRF token; the signature is the check."""
    monkeypatch.setenv("SAAS_STRIPE_WEBHOOK_SECRET", "whsec_test")
    Api(client)
    pc = webapp.platform_conn()
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'Studio', 'trial', ?, 'active')", (db.now(),))
    pc.commit()
    good = stripe_event("evt_route", "checkout.session.completed", {"metadata": {"account_id": "2", "plan": "growth"}, "payment_status": "paid",
                        "amount_total": 14900, "currency": "usd", "subscription": "sub_r", "customer": "cus_r"})
    anon = webapp.app.test_client()
    bad = anon.post("/webhooks/saas/stripe", data=good, headers={**stripe_headers(good, "wrong"), "Content-Type": "application/json"})
    assert bad.status_code == 400 and bad.is_json
    ok = anon.post("/webhooks/saas/stripe", data=good, headers={**stripe_headers(good), "Content-Type": "application/json"})
    assert ok.status_code == 200, ok.get_data(as_text=True)[:200]
    assert pc.execute("SELECT plan FROM accounts WHERE id=2").fetchone()[0] == "growth"


def test_bulk_packs_need_a_paid_plan_and_add_emails_after_a_signed_payment(platform):
    calls = []
    post = fake_post(calls, {"/payment_links": {"short_url": "https://rzp.io/l/pack"}})
    with pytest.raises(billing.BillingError, match="paid plan"):                       # trial: no packs
        billing.pack_checkout(platform, 2, "bulk10k", "a@studio.example", "https://app.example", http_post=post)
    platform.execute("UPDATE accounts SET plan='starter', billing_status='active' WHERE id=2")
    platform.commit()
    with pytest.raises(billing.BillingError):
        billing.pack_checkout(platform, 2, "bulk999", "a@studio.example", "https://app.example", http_post=post)
    assert billing.pack_checkout(platform, 2, "bulk10k", "a@studio.example", "https://app.example", http_post=post) == "https://rzp.io/l/pack"
    sent = calls[-1][1]["json"]
    assert sent["amount"] == 90000 and sent["currency"] == "INR" and sent["notes"] == {"kind": "bulk_pack", "account_id": "2", "pack": "bulk10k"}
    assert sent["callback_url"] == "https://app.example/billing?pack=1"

    def send(eid, amount, pack="bulk10k"):
        body = json.dumps({"event": "payment_link.paid", "payload": {
            "payment_link": {"entity": {"notes": {"kind": "bulk_pack", "account_id": "2", "pack": pack}, "currency": "INR"}},
            "payment": {"entity": {"amount": amount, "currency": "INR"}}}}).encode()
        sig = hmac.new(b"rzp_whsec", body, hashlib.sha256).hexdigest()
        return billing.receive(platform, "razorpay", body, {"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": eid})
    assert send("p1", 100)[1].startswith("amount mismatch")
    assert send("p2", 90000) == (200, "pack bulk10k added")
    assert send("p2", 90000) == (200, "already handled")                                 # retries don't add twice
    tc = db.connect_tenant(2, platform.execute("PRAGMA database_list").fetchone()[2])
    assert [tuple(r) for r in tc.execute("SELECT amount, source FROM news_credits")] == [(10000, "pack")]
    bad = json.dumps({"event": "payment_link.paid", "payload": {}}).encode()
    assert billing.receive(platform, "razorpay", bad, {"X-Razorpay-Signature": "nope", "X-Razorpay-Event-Id": "p3"})[0] == 400


def test_stripe_checkout_starts_the_plan_only_when_paid(platform):
    """Delayed payment methods fire checkout.session.completed with payment_status 'unpaid' before any money."""
    unpaid = stripe_event("evt_u", "checkout.session.completed", {"metadata": {"account_id": "2", "plan": "growth"},
                          "payment_status": "unpaid", "amount_total": 14900, "currency": "usd", "subscription": "sub_u"})
    assert billing.receive(platform, "stripe", unpaid, stripe_headers(unpaid)) == (200, "not paid yet")
    assert platform.execute("SELECT plan FROM accounts WHERE id=2").fetchone()[0] == "trial"
    paid = stripe_event("evt_a", "checkout.session.async_payment_succeeded", {"metadata": {"account_id": "2", "plan": "growth"},
                        "payment_status": "paid", "amount_total": 14900, "currency": "usd", "subscription": "sub_u"})
    assert billing.receive(platform, "stripe", paid, stripe_headers(paid)) == (200, "plan growth active")


def test_razorpay_replay_with_a_new_event_id_header_does_not_add_a_pack_twice(platform):
    """X-Razorpay-Event-Id isn't signed: the same signed body under a fresh header id must not credit again."""
    platform.execute("UPDATE accounts SET plan='starter', billing_status='active' WHERE id=2")
    platform.commit()

    def body(link_id, created):
        return json.dumps({"event": "payment_link.paid", "created_at": created, "payload": {
            "payment_link": {"entity": {"id": link_id, "notes": {"kind": "bulk_pack", "account_id": "2", "pack": "bulk10k"},
                                        "currency": "INR"}},
            "payment": {"entity": {"amount": 90000, "currency": "INR"}}}}).encode()

    def send(b, eid):
        return billing.receive(platform, "razorpay", b, {"X-Razorpay-Signature": hmac.new(b"rzp_whsec", b, hashlib.sha256).hexdigest(),
                                                         "X-Razorpay-Event-Id": eid})
    b1 = body("plink_1", 1)
    assert send(b1, "evt_a") == (200, "pack bulk10k added")
    assert send(b1, "evt_forged") == (200, "already handled")                          # replayed body, new header id
    assert send(body("plink_1", 2), "evt_b") == (200, "pack already added")            # same link, another event
    assert send(body("plink_2", 3), "evt_c") == (200, "pack bulk10k added")
    tc = db.connect_tenant(2, platform.execute("PRAGMA database_list").fetchone()[2])
    assert tc.execute("SELECT SUM(amount) FROM news_credits").fetchone()[0] == 20000


def test_usd_goes_through_razorpay_when_stripe_is_off(platform, monkeypatch):
    monkeypatch.delenv("SAAS_STRIPE_SECRET_KEY", raising=False)
    calls = []
    post = fake_post(calls, {"/plans": {"id": "plan_usd"}, "/subscriptions": {"id": "sub_u", "short_url": "https://rzp.io/u"}})
    assert billing.checkout(platform, 2, "growth", "USD", "a@x.example", "https://app.example", http_post=post) == "https://rzp.io/u"
    plan_body = calls[0][1]["json"]["item"]
    assert plan_body["currency"] == "USD" and plan_body["amount"] == 14900
    assert calls[1][1]["json"]["notes"]["currency"] == "USD"

    def send(eid, amount, currency):
        body = json.dumps({"event": "subscription.charged", "payload": {
            "subscription": {"entity": {"id": "sub_u", "notes": {"account_id": "2", "plan": "growth", "currency": "USD"},
                                        "current_end": int(time.time()) + 86400 * 30}},
            "payment": {"entity": {"amount": amount, "currency": currency}}}}).encode()
        sig = hmac.new(b"rzp_whsec", body, hashlib.sha256).hexdigest()
        return billing.receive(platform, "razorpay", body, {"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": eid})
    assert send("u1", 599900, "INR")[1].startswith("amount mismatch")
    assert send("u2", 14900, "USD") == (200, "plan growth active")
    assert platform.execute("SELECT billing_currency FROM accounts WHERE id=2").fetchone()[0] == "USD"
