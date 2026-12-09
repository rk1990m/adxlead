"""Security review (money and limits): each test is an attack that worked before its fix.

All payment providers are mocked; webhooks are signed with the test secrets from the fixtures."""
import hashlib
import hmac
import json
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from salesagent import billing, coupons, db, plans, pricing
from test_billing import Resp, fake_post
from test_api import client  # noqa: F401  (fixture)


PATHS = {}


@pytest.fixture
def pc(tmp_path, monkeypatch):
    monkeypatch.delenv("SAAS_STRIPE_SECRET_KEY", raising=False)
    monkeypatch.setenv("SAAS_RAZORPAY_KEY_ID", "rzp_test_x")
    monkeypatch.setenv("SAAS_RAZORPAY_KEY_SECRET", "rzp_secret")
    monkeypatch.setenv("SAAS_RAZORPAY_WEBHOOK_SECRET", "rzp_whsec")
    monkeypatch.setenv("SAAS_STRIPE_WEBHOOK_SECRET", "whsec_test")
    path = str(tmp_path / "p.db")
    c = db.connect(path)
    for i, dom in ((2, "studio.example"), (3, "other.example"), (4, "third.example")):
        c.execute("INSERT INTO accounts (id, name, plan, created_at, status, domain) VALUES (?, ?, 'trial', ?, 'active', ?)",
                  (i, f"A{i}", db.now(), dom))
    c.commit()
    PATHS[id(c)] = path
    return c


def rzp(pc, eid, event, sub_id, notes, amount=None, current_end=None):
    payload = {"subscription": {"entity": {"id": sub_id, "notes": notes,
                                           "current_end": current_end or int(time.time()) + 86400 * 30}}}
    if amount is not None:
        payload["payment"] = {"entity": {"id": "pay_" + eid, "amount": amount, "currency": notes.get("currency", "INR")}}
    body = json.dumps({"event": event, "payload": payload}).encode()
    sig = hmac.new(b"rzp_whsec", body, hashlib.sha256).hexdigest()
    return billing.receive(pc, "razorpay", body, {"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": eid})


def rzp_checkout(pc, acct, plan, sub_id, coupon=None, calls=None):
    calls = [] if calls is None else calls
    post = fake_post(calls, {"/plans": {"id": f"plan_{sub_id}"},
                             "/subscriptions": {"id": sub_id, "short_url": f"https://rzp.io/{sub_id}"}})
    billing.checkout(pc, acct, plan, "INR", "a@x.example", "https://app.example", http_post=post, coupon=coupon)
    return next(kw["json"] for u, kw in reversed(calls) if u.endswith("/subscriptions"))


GROWTH = 599900
STARTER = 199900


def _pay_growth(pc, sub="sub_1"):
    body = rzp_checkout(pc, 2, "growth", sub)
    assert rzp(pc, "e-" + sub, "subscription.charged", sub, body["notes"], GROWTH) == (200, "plan growth active")
    return body["notes"]


# ---------------------------------------------------------------- 1. abandoned checkout = paid plan forever (HIGH)
def test_abandoned_new_checkout_does_not_hide_a_failed_renewal(pc):
    """Pay once, open a second checkout and never pay it: the second checkout used to replace billing_subscription,
    so the real subscription's failure / cancellation events were dropped as 'doesn't match' and the plan ran free."""
    notes = _pay_growth(pc)
    rzp_checkout(pc, 2, "starter", "sub_abandoned")                     # opened, never paid
    assert rzp(pc, "h1", "subscription.halted", "sub_1", notes)[1] == "payment failed"
    assert pc.execute("SELECT billing_status FROM accounts WHERE id=2").fetchone()[0] == "past_due"


def test_abandoned_checkout_does_not_block_the_cancellation(pc):
    notes = _pay_growth(pc)
    pc.execute("UPDATE accounts SET billing_status='cancelling' WHERE id=2")
    pc.commit()
    rzp_checkout(pc, 2, "growth", "sub_abandoned")
    past = int((datetime.now(timezone.utc) - timedelta(days=1)).timestamp())
    assert rzp(pc, "c1", "subscription.cancelled", "sub_1", notes, current_end=past)[1] == "cancelled"
    assert plans.rules(pc, 2).get("expired") is True


def test_a_new_paid_subscription_still_replaces_the_old_one(pc):
    """Upgrades keep working: the new subscription that really pays becomes the account's subscription."""
    _pay_growth(pc)
    body = rzp_checkout(pc, 2, "agency", "sub_up")
    assert rzp(pc, "u1", "subscription.charged", "sub_up", body["notes"], 1699900) == (200, "plan agency active")
    acct = pc.execute("SELECT plan, billing_subscription FROM accounts WHERE id=2").fetchone()
    assert tuple(acct) == ("agency", "sub_up")
    # a subscription we never made for this account is still refused
    assert rzp(pc, "u2", "subscription.charged", "sub_forged", body["notes"], 1699900)[1] == \
        "subscription doesn't match the account"


def test_cancelling_or_trialing_without_a_closing_webhook_stops_after_grace(pc):
    """Defence in depth: a lost 'cancelled' / first-charge webhook must not leave a plan running for ever."""
    old = (datetime.now(timezone.utc) - timedelta(days=billing.GRACE_DAYS + 1)).isoformat()
    for status in ("cancelling", "trialing"):
        pc.execute("UPDATE accounts SET plan='growth', billing_status=?, billing_period_end=? WHERE id=2", (status, old))
        pc.commit()
        assert plans.rules(pc, 2).get("expired") is True, status
    soon = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    pc.execute("UPDATE accounts SET billing_status='trialing', billing_period_end=? WHERE id=2", (soon,))
    pc.commit()
    assert plans.rules(pc, 2).get("expired") is not True


# ---------------------------------------------------------------- 2. coupon kept alive by re-reserving (MEDIUM)
def test_activated_event_does_not_start_a_plan_for_a_dropped_coupon(pc):
    """Reserve a 1-use 50% code (sub A), reserve again (sub B: the first reservation is deleted, the use is not
    counted), then pay A. subscription.activated used to switch the plan on without any amount check."""
    _row, code = coupons.create(pc, 50, 0, 1, 30)
    a = rzp_checkout(pc, 2, "growth", "sub_a", coupon=code)
    rzp_checkout(pc, 2, "growth", "sub_b", coupon=code)
    assert not rzp(pc, "a1", "subscription.activated", "sub_a", a["notes"])[1].startswith("plan growth active")
    assert rzp(pc, "a2", "subscription.charged", "sub_a", a["notes"], 299950)[1].startswith("amount mismatch")
    assert pc.execute("SELECT plan FROM accounts WHERE id=2").fetchone()[0] == "trial"


def test_activated_event_does_not_start_a_plan_for_a_disabled_coupon(pc):
    """The owner turns a code off; a customer who still pays the discounted subscription must not get the plan from
    subscription.activated (which carries no amount) while subscription.charged says 'amount mismatch'."""
    row, code = coupons.create(pc, 50, 0, 5, 30)
    a = rzp_checkout(pc, 2, "growth", "sub_a", coupon=code)
    coupons.set_active(pc, row["id"], False)
    assert not rzp(pc, "d1", "subscription.activated", "sub_a", a["notes"])[1].startswith("plan growth active")
    assert rzp(pc, "d2", "subscription.charged", "sub_a", a["notes"], 299950)[1].startswith("amount mismatch")
    assert pc.execute("SELECT plan FROM accounts WHERE id=2").fetchone()[0] == "trial"


def test_discount_checkouts_expire_with_the_hold(pc, monkeypatch):
    """A reservation holds a use for HOLD_HOURS; the payment page must not outlive it (else late payers go over
    max_uses)."""
    _row, code = coupons.create(pc, 20, 0, 5, 30)
    body = rzp_checkout(pc, 2, "growth", "sub_h", coupon=code)
    assert 0 < body["expire_by"] - time.time() <= coupons.HOLD_HOURS * 3600
    monkeypatch.setenv("SAAS_STRIPE_SECRET_KEY", "sk_test_x")
    calls = []
    post = fake_post(calls, {"/coupons": {"id": "co_1"}, "/checkout/sessions": {"url": "https://checkout.stripe.com/c"}})
    billing.checkout(pc, 3, "growth", "USD", "a@x.example", "https://app.example", http_post=post, coupon=code)
    data = calls[-1][1]["data"]
    assert 0 < int(data["expires_at"]) - time.time() <= coupons.HOLD_HOURS * 3600


# ---------------------------------------------------------------- 3. coupon again after closing the account (MEDIUM)
def test_closed_and_reopened_domain_cannot_redeem_a_coupon_again(pc):
    _row, code = coupons.create(pc, 0, 0, 100, 60, free_months=3, plan_ids=["starter"])
    r = coupons.reserve(pc, 2, code, "starter", "INR", STARTER)
    coupons.confirm(pc, r["id"])
    # account 2 closes (domain cleared), the same business signs up again as account 5
    pc.execute("UPDATE accounts SET status='closed', domain=NULL WHERE id=2")
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status, domain) VALUES (5, 'Again', 'trial', ?, 'active', "
               "'studio.example')", (db.now(),))
    pc.commit()
    with pytest.raises(coupons.CouponError):
        coupons.reserve(pc, 5, code, "starter", "INR", STARTER)
    assert coupons.reserve(pc, 3, code, "starter", "INR", STARTER)        # other businesses still can


# ---------------------------------------------------------------- 4. race for the last use (verified, no break)
def test_parallel_reservations_never_exceed_max_uses(pc):
    _row, code = coupons.create(pc, 20, 0, 1, 30)
    wins, errors = [], []

    def go(acct):
        c = db.connect(PATHS[id(pc)])
        try:
            coupons.reserve(c, acct, code, "growth", "INR", GROWTH)
            wins.append(acct)
        except coupons.CouponError:
            pass
        except Exception as exc:                                         # "database is locked" etc.
            errors.append(exc)
    threads = [threading.Thread(target=go, args=(a,)) for a in (2, 3, 4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(wins) == 1, (wins, errors)


# ---------------------------------------------------------------- 5. proposal maths (LOW)
@pytest.mark.parametrize("field", ["qty", "extra"])
def test_nan_quantities_and_discounts_are_refused(field):
    plist = [{"id": "a", "name": "Item", "price": 100.0, "billing": "one_time"}]
    kw = {"extra_discount_percent": float("nan") if field == "extra" else 0, "max_extra_discount": 20}
    chosen = [{"id": "a", "qty": float("nan") if field == "qty" else 1}]
    try:
        q = pricing.list_quote(plist, chosen, "USD", **kw)
    except ValueError:
        return
    assert q["first_payment"] == q["first_payment"] and q["first_payment"] >= 0        # not NaN


def test_discount_cap_is_bounded(pc):
    q = pricing.list_quote([{"id": "a", "name": "Item", "price": 100.0, "billing": "one_time"}], [{"id": "a", "qty": 1}],
                           "USD", extra_discount_percent=500, max_extra_discount=500)
    assert q["first_payment"] >= 0


# ---------------------------------------------------------------- 6. a member raising the owner's discount cap (LOW)
def test_member_cannot_raise_the_discount_cap_and_cap_is_bounded(client, platform_outbox):  # noqa: F811
    from werkzeug.security import generate_password_hash
    from test_team import login
    from salesagent.web import app as webapp
    from test_api import Api
    Api(client)
    p = webapp.platform_conn()
    p.execute("INSERT INTO accounts (id, name, plan, created_at, status, domain) VALUES (2, 'Studio', 'growth', ?, 'active', "
              "'studio.example')", (db.now(),))
    for email, role in (("own@studio.example", "owner"), ("mem@studio.example", "member")):
        p.execute("INSERT INTO users (account_id, email, name, password_hash, role, email_verified_at, created_at) VALUES "
                  "(2, ?, 'X', ?, ?, ?, ?)", (email, generate_password_hash("a long password here"), role, db.now(), db.now()))
    p.commit()
    h = login(client, "mem@studio.example", "a long password here")
    r = client.put("/api/v1/settings/business", json={"deals.max_extra_discount": 100}, headers=h)
    assert r.status_code == 403
    h = login(client, "own@studio.example", "a long password here")
    assert client.put("/api/v1/settings/business", json={"deals.max_extra_discount": 500}, headers=h).status_code == 400
    assert client.put("/api/v1/settings/business", json={"deals.max_extra_discount": 15}, headers=h).status_code == 200
