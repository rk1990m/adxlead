"""Discount coupons: server-made codes stored as a keyed hash, the same answer for every miss, capped tries,
uses reserved under a lock, one coupon per account, and webhooks that only accept the discount that was reserved."""
import hashlib
import hmac
import json
import time

import pytest

from salesagent import billing, coupons, db
from salesagent.web import app as webapp
from test_api import Api, client  # noqa: F401  (fixture)
from test_billing import Resp, fake_post


@pytest.fixture
def pc(tmp_path, monkeypatch):
    monkeypatch.delenv("SAAS_STRIPE_SECRET_KEY", raising=False)
    monkeypatch.setenv("SAAS_RAZORPAY_KEY_ID", "rzp_test_x")
    monkeypatch.setenv("SAAS_RAZORPAY_KEY_SECRET", "rzp_secret")
    monkeypatch.setenv("SAAS_RAZORPAY_WEBHOOK_SECRET", "rzp_whsec")
    c = db.connect(str(tmp_path / "p.db"))
    for i in (2, 3, 4):
        c.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (?, ?, 'trial', ?, 'active')", (i, f"A{i}", db.now()))
    c.commit()
    return c


def growth_inr():
    return 599900


def test_codes_are_made_by_the_server_and_only_a_hash_is_kept(pc):
    row, code = coupons.create(pc, 20, 3, 5, 30, label="Launch")
    assert code.startswith("ADX-") and len(coupons.normalize(code)) == 15
    stored = pc.execute("SELECT * FROM saas_coupons").fetchone()
    assert coupons.normalize(code) not in json.dumps(dict(stored)) and stored["hint"] == coupons.normalize(code)[-4:]
    assert row["percent"] == 20 and row["used"] == 0
    for bad in [(0, 0, 5, 30), (51, 0, 5, 30), (20, 13, 5, 30), (20, 0, 0, 30), (20, 0, 5, 400), ("x", 0, 5, 30)]:
        with pytest.raises(coupons.CouponError):
            coupons.create(pc, *bad)


def test_every_miss_gives_the_same_answer_and_tries_are_capped(pc):
    row, code = coupons.create(pc, 20, 0, 5, 30, plan_ids=["agency"])
    msgs = set()
    for c in ("ADX-NOPE-NOPE-NO", code):                     # wrong code, and a real code for the wrong plan
        with pytest.raises(coupons.CouponError) as e:
            coupons.check(pc, 2, c, "growth", growth_inr())
        msgs.add(str(e.value))
    assert msgs == {coupons.GENERIC}
    for _ in range(coupons.TRIES_PER_HOUR):
        try:
            coupons.check(pc, 3, "ADX-AAAA-AAAA-AA", "growth", growth_inr())
        except coupons.CouponError:
            pass
    good, gcode = coupons.create(pc, 20, 0, 5, 30)
    with pytest.raises(coupons.CouponError, match="Too many tries"):
        coupons.check(pc, 3, gcode, "growth", growth_inr())   # even a right code waits once the cap is hit


def test_last_use_cant_go_twice_and_one_coupon_per_account(pc):
    row, code = coupons.create(pc, 30, 0, 1, 30)
    r = coupons.reserve(pc, 2, code, "growth", "INR", growth_inr())
    assert r["amount_minor"] == 419930
    with pytest.raises(coupons.CouponError):
        coupons.reserve(pc, 3, code, "growth", "INR", growth_inr())     # held by account 2
    assert coupons.reserve(pc, 2, code, "growth", "INR", growth_inr())   # their own hold doesn't block them
    coupons.confirm(pc, coupons.for_account(pc, 2)["id"])
    other, ocode = coupons.create(pc, 10, 0, 10, 30)
    with pytest.raises(coupons.CouponError):
        coupons.reserve(pc, 2, ocode, "growth", "INR", growth_inr())    # already used a coupon


def test_new_customers_only_and_disabling(pc):
    row, code = coupons.create(pc, 20, 0, 10, 30, new_only=True)
    pc.execute("UPDATE accounts SET billing_status='cancelled' WHERE id=4")
    pc.commit()
    with pytest.raises(coupons.CouponError):
        coupons.reserve(pc, 4, code, "growth", "INR", growth_inr())
    r = coupons.reserve(pc, 2, code, "growth", "INR", growth_inr())
    coupons.set_active(pc, row["id"], False)
    assert coupons.redemption(pc, r["id"])["status"] == "released"
    assert coupons.expected_amounts(pc, r["id"], 2, growth_inr(), "INR") == {growth_inr()}


def rzp(pc, eid, event, sub_id, amount, notes):
    body = json.dumps({"event": event, "payload": {
        "subscription": {"entity": {"id": sub_id, "notes": notes, "current_end": int(time.time()) + 86400 * 30}},
        "payment": {"entity": {"id": "pay_" + eid, "amount": amount, "currency": "INR"}}}}).encode()
    sig = hmac.new(b"rzp_whsec", body, hashlib.sha256).hexdigest()
    return billing.receive(pc, "razorpay", body, {"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": eid})


def test_razorpay_discount_then_full_price_after_the_months(pc, monkeypatch):
    row, code = coupons.create(pc, 20, 2, 5, 30)
    calls = []
    post = fake_post(calls, {"/plans": {"id": "plan_disc"}, "/subscriptions": {"id": "sub_c", "short_url": "https://rzp.io/c"}})
    assert billing.checkout(pc, 2, "growth", "INR", "a@x.example", "https://app.example", http_post=post, coupon=code) == "https://rzp.io/c"
    assert calls[0][1]["json"]["item"]["amount"] == 479920
    rid = calls[1][1]["json"]["notes"]["coupon_rid"]
    notes = {"account_id": "2", "plan": "growth", "currency": "INR", "coupon_rid": rid}
    # someone else's subscription can't borrow this reservation, and nobody may pay the discount without one
    pc.execute("UPDATE accounts SET billing_subscription='sub_x' WHERE id=3")
    pc.commit()
    assert rzp(pc, "x1", "subscription.charged", "sub_x", 479920,
               {"account_id": "3", "plan": "growth", "currency": "INR", "coupon_rid": rid})[1].startswith("amount mismatch")
    assert rzp(pc, "x2", "subscription.charged", "sub_x", 479920,
               {"account_id": "3", "plan": "growth", "currency": "INR"})[1].startswith("amount mismatch")
    patched = []
    monkeypatch.setattr(billing.net, "patch", lambda url, **kw: patched.append((url, kw)) or Resp({}))
    monkeypatch.setattr(billing.net, "post", lambda url, **kw: Resp({"id": "plan_full"}))
    assert rzp(pc, "c1", "subscription.charged", "sub_c", 479920, notes) == (200, "plan growth active")
    assert coupons.for_account(pc, 2)["status"] == "confirmed" and not patched
    assert rzp(pc, "c2", "subscription.charged", "sub_c", 479920, notes)[1] == "plan growth active"
    assert patched and patched[0][1]["json"] == {"plan_id": "plan_full", "schedule_change_at": "cycle_end", "customer_notify": 1}
    assert rzp(pc, "c3", "subscription.charged", "sub_c", 479920, notes)[1].startswith("amount mismatch")   # months used
    assert rzp(pc, "c4", "subscription.charged", "sub_c", growth_inr(), notes)[1] == "plan growth active"


def test_stripe_gets_a_one_use_coupon(pc, monkeypatch):
    monkeypatch.setenv("SAAS_STRIPE_SECRET_KEY", "sk_test_x")
    row, code = coupons.create(pc, 25, 3, 5, 30)
    calls = []
    post = fake_post(calls, {"/coupons": {"id": "co_1"}, "/checkout/sessions": {"url": "https://checkout.stripe.com/c"}})
    billing.checkout(pc, 2, "growth", "USD", "a@x.example", "https://app.example", http_post=post, coupon=code)
    assert calls[0][1]["data"] == {"percent_off": "25", "max_redemptions": "1", "name": "AdxLead discount",
                                   "duration": "repeating", "duration_in_months": "3"}
    data = calls[1][1]["data"]
    assert data["discounts[0][coupon]"] == "co_1" and "allow_promotion_codes" not in data and data["metadata[coupon_rid]"]


def test_routes(client, monkeypatch):  # noqa: F811
    from werkzeug.security import generate_password_hash
    owner = Api(client)
    pc = webapp.platform_conn()
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'Studio', 'trial', ?, 'active')", (db.now(),))
    pc.execute("INSERT INTO users (account_id, email, name, password_hash, email_verified_at, created_at, role) "
               "VALUES (2,'a@studio.example','A',?,?,?, 'owner')", (generate_password_hash("a long password here"), db.now(), db.now()))
    pc.commit()
    made = owner.post("/admin/coupons", {"percent": 20, "months": 0, "max_uses": 3, "days": 30, "label": "Friends"})
    assert made.status_code == 201
    code = made.get_json()["code"]
    listed = owner.get("/admin/coupons").get_json()["items"]
    assert listed[0]["hint"] == coupons.normalize(code)[-4:] and code not in json.dumps(listed)
    cust = webapp.app.test_client()
    csrf = cust.post("/api/v1/auth/login", json={"user": "a@studio.example", "password": "a long password here"}).get_json()["csrf"]
    h = {"X-CSRF-Token": csrf}
    assert cust.post("/api/v1/admin/coupons", json={"percent": 50, "max_uses": 9, "days": 9}, headers=h).status_code == 403
    assert cust.get("/api/v1/admin/coupons").status_code == 403
    bad = cust.post("/api/v1/billing/coupon", json={"code": "ADX-WRONG", "plan": "growth", "currency": "INR"}, headers=h)
    assert bad.status_code == 400 and bad.get_json()["message"] == coupons.GENERIC
    ok = cust.post("/api/v1/billing/coupon", json={"code": code.lower(), "plan": "growth", "currency": "INR"}, headers=h).get_json()
    assert ok["percent"] == 20 and ok["price"] == 4799.2 and ok["full"] == 5999
    cid = listed[0]["id"]
    assert owner.post(f"/admin/coupons/{cid}/active", {"on": False}).get_json()["coupon"]["active"] is False
    assert cust.post("/api/v1/billing/coupon", json={"code": code, "plan": "growth", "currency": "INR"}, headers=h).status_code == 400


# ------------------------------------------------------------------ free months with a card mandate
def starter_inr():
    return 199900


def rzp_sub(pc, eid, event, sub_id, notes, amount=None, start_at=None):
    sub = {"id": sub_id, "notes": notes, "start_at": start_at}
    payload = {"subscription": {"entity": sub}}
    if amount is not None:
        payload["payment"] = {"entity": {"id": "pay_" + eid, "amount": amount, "currency": "INR"}}
    body = json.dumps({"event": event, "payload": payload}).encode()
    sig = hmac.new(b"rzp_whsec", body, hashlib.sha256).hexdigest()
    return billing.receive(pc, "razorpay", body, {"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": eid})


def test_free_month_codes_need_a_plan_and_are_for_new_customers(pc):
    with pytest.raises(coupons.CouponError, match="plan"):
        coupons.create(pc, 0, 0, 100, 60, free_months=1)
    with pytest.raises(coupons.CouponError):
        coupons.create(pc, 0, 0, 100, 60, free_months=coupons.MAX_FREE_MONTHS + 1, plan_ids=["starter"])
    row, code = coupons.create(pc, 0, 0, 100, 60, free_months=1, plan_ids=["starter"], new_only=False)
    assert row["free_months"] == 1 and row["percent"] == 100 and row["new_only"] is True
    with pytest.raises(coupons.CouponError):
        coupons.check(pc, 2, code, "growth", growth_inr())                # only the plan it was made for
    assert coupons.check(pc, 2, code, "starter", starter_inr())["amount_minor"] == 0


def test_razorpay_free_month_takes_a_mandate_and_charges_full_price_later(pc):
    row, code = coupons.create(pc, 0, 0, 1, 60, free_months=1, plan_ids=["starter"])
    calls = []
    post = fake_post(calls, {"/plans": {"id": "plan_full"}, "/subscriptions": {"id": "sub_f", "short_url": "https://rzp.io/f"}})
    assert billing.checkout(pc, 2, "starter", "INR", "a@x.example", "https://app.example", http_post=post, coupon=code) == "https://rzp.io/f"
    assert calls[0][1]["json"]["item"]["amount"] == starter_inr()            # the FULL price plan, never a 0 plan
    sub_body = calls[1][1]["json"]
    start = sub_body["start_at"]
    assert 29 * 86400 < start - time.time() < 31 * 86400                     # first charge after the free month
    notes = sub_body["notes"]
    # the mandate is authorised: the plan runs, nothing charged, until the first charge
    res = rzp_sub(pc, "a1", "subscription.authenticated", "sub_f", notes, start_at=start)
    assert res[1].startswith("plan starter free until")
    acct = pc.execute("SELECT * FROM accounts WHERE id=2").fetchone()
    assert acct["plan"] == "starter" and acct["billing_status"] == "trialing" and acct["billing_period_end"]
    assert coupons.for_account(pc, 2)["status"] == "confirmed"
    # a 0 charge is never accepted; the full price is
    assert rzp_sub(pc, "a2", "subscription.charged", "sub_f", notes, amount=0)[1].startswith("amount mismatch")
    assert rzp_sub(pc, "a3", "subscription.charged", "sub_f", notes, amount=starter_inr())[1] == "plan starter active"
    assert pc.execute("SELECT billing_status FROM accounts WHERE id=2").fetchone()[0] == "active"
    # the one use is gone, and another account can't borrow the reservation for its own subscription
    with pytest.raises(coupons.CouponError):
        coupons.reserve(pc, 3, code, "starter", "INR", starter_inr())
    pc.execute("UPDATE accounts SET billing_subscription='sub_y' WHERE id=3")
    pc.commit()
    stolen = dict(notes, account_id="3")
    assert rzp_sub(pc, "a4", "subscription.authenticated", "sub_y", stolen, start_at=start)[1].startswith("free months not valid")
    assert pc.execute("SELECT plan FROM accounts WHERE id=3").fetchone()[0] == "trial"


def test_turned_off_free_code_doesnt_start_an_unpaid_plan(pc):
    row, code = coupons.create(pc, 0, 0, 5, 60, free_months=1, plan_ids=["starter"])
    calls = []
    post = fake_post(calls, {"/plans": {"id": "plan_full"}, "/subscriptions": {"id": "sub_g", "short_url": "https://rzp.io/g"}})
    billing.checkout(pc, 2, "starter", "INR", "a@x.example", "https://app.example", http_post=post, coupon=code)
    coupons.set_active(pc, row["id"], False)
    notes = calls[1][1]["json"]["notes"]
    assert rzp_sub(pc, "g1", "subscription.authenticated", "sub_g", notes)[1].startswith("free months not valid")
    assert pc.execute("SELECT plan FROM accounts WHERE id=2").fetchone()[0] == "trial"


def test_stripe_free_month_is_a_trial_on_the_full_price(pc, monkeypatch):
    monkeypatch.setenv("SAAS_STRIPE_SECRET_KEY", "sk_test_x")
    row, code = coupons.create(pc, 0, 0, 5, 60, free_months=1, plan_ids=["starter"])
    calls = []
    post = fake_post(calls, {"/checkout/sessions": {"url": "https://checkout.stripe.com/f"}})
    billing.checkout(pc, 2, "starter", "USD", "a@x.example", "https://app.example", http_post=post, coupon=code)
    assert len(calls) == 1                                                   # no Stripe coupon is made
    data = calls[0][1]["data"]
    assert data["subscription_data[trial_period_days]"] == "30" and data["payment_method_collection"] == "always"
    assert data["line_items[0][price_data][unit_amount]"] == "4900"
    rid = data["metadata[coupon_rid]"]
    session = {"payment_status": "no_payment_required", "amount_total": 0, "currency": "usd", "subscription": "sub_s",
               "customer": "cus_1", "metadata": {"account_id": "2", "plan": "starter", "coupon_rid": rid}}
    assert billing.handle_stripe(pc, {"type": "checkout.session.completed", "data": {"object": session}})[1].startswith(
        "plan starter free until")
    assert pc.execute("SELECT billing_status FROM accounts WHERE id=2").fetchone()[0] == "trialing"
    # a no-payment checkout without a free code reserved for it starts nothing
    other = dict(session, subscription="sub_t", metadata={"account_id": "3", "plan": "starter", "coupon_rid": rid})
    assert billing.handle_stripe(pc, {"type": "checkout.session.completed", "data": {"object": other}})[1].startswith(
        "amount mismatch")
    assert pc.execute("SELECT plan FROM accounts WHERE id=3").fetchone()[0] == "trial"


def test_free_month_code_through_the_routes(client):  # noqa: F811
    from werkzeug.security import generate_password_hash
    owner = Api(client)
    pc = webapp.platform_conn()
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'Studio', 'trial', ?, 'active')", (db.now(),))
    pc.execute("INSERT INTO users (account_id, email, name, password_hash, email_verified_at, created_at, role) "
               "VALUES (2,'a@studio.example','A',?,?,?, 'owner')", (generate_password_hash("a long password here"), db.now(), db.now()))
    pc.commit()
    assert owner.post("/admin/coupons", {"free_months": 1, "max_uses": 100, "days": 60}).status_code == 400   # no plan
    made = owner.post("/admin/coupons", {"free_months": 1, "max_uses": 100, "days": 60, "plans": ["starter"], "label": "First 100"})
    assert made.status_code == 201 and made.get_json()["coupon"]["free_months"] == 1
    cust = webapp.app.test_client()
    csrf = cust.post("/api/v1/auth/login", json={"user": "a@studio.example", "password": "a long password here"}).get_json()["csrf"]
    ok = cust.post("/api/v1/billing/coupon", json={"code": made.get_json()["code"], "plan": "starter", "currency": "INR"},
                   headers={"X-CSRF-Token": csrf}).get_json()
    assert ok["free_months"] == 1 and ok["price"] == 0 and ok["full"] == 1999
