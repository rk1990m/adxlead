"""AdxLead's own subscription billing for customer accounts (not the customers' payment links to their clients).

- India pays in rupees through Razorpay Subscriptions, everyone else in US dollars through Stripe Checkout.
- Keys are platform settings, separate from the owner's Cloudesk Work Razorpay keys: SAAS_STRIPE_SECRET_KEY,
  SAAS_STRIPE_WEBHOOK_SECRET, SAAS_RAZORPAY_KEY_ID, SAAS_RAZORPAY_KEY_SECRET, SAAS_RAZORPAY_WEBHOOK_SECRET.
- Webhooks (/webhooks/saas/stripe, /webhooks/saas/razorpay) are signature-checked, handled once per event
  (table saas_events), and the paid amount must match the plan price before a plan is switched on.
- A paid plan whose payment failed keeps working for GRACE_DAYS, then behaves like an ended trial (nothing new is
  found or sent; replies still arrive). A cancelled plan works until the end of the paid period.
Only api.stripe.com and api.razorpay.com are called.
"""
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone

from . import coupons, db, net, plans, webhooks
from .config import env

log = logging.getLogger(__name__)

STRIPE_API = "https://api.stripe.com/v1"
RAZORPAY_API = "https://api.razorpay.com/v1"
GRACE_DAYS = 7


class BillingError(Exception):
    pass


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat(timespec="seconds")


def configured():
    return {"stripe": bool(env("SAAS_STRIPE_SECRET_KEY")),
            "razorpay": bool(env("SAAS_RAZORPAY_KEY_ID") and env("SAAS_RAZORPAY_KEY_SECRET"))}


def paid_plan(plan_id, cfg=None):
    p = next((p for p in plans.all_plans(cfg) if p["id"] == plan_id and p.get("price_usd")), None)
    if not p:
        raise BillingError("Pick one of the plans on the pricing page.")
    return p


def minor_amount(plan, currency):
    """Price in cents (USD) or paise (INR)."""
    if currency == "INR":
        if not plan.get("price_inr"):
            raise BillingError("This plan has no rupee price.")
        return int(round(float(plan["price_inr"]) * 100))
    return int(round(float(plan["price_usd"]) * 100))


# ------------------------------------------------------------------ checkout
def checkout(conn, account_id, plan_id, currency, email, app_url, cfg=None, http_post=None, coupon=None, ip=None):
    """A payment page address for this account and plan. INR -> Razorpay; USD -> Stripe, or Razorpay (international
    cards, plan in USD) when Stripe isn't set up."""
    post = http_post or net.post
    account_id = int(account_id)
    if account_id == 1:
        raise BillingError("The owner account isn't billed.")
    acct = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    if not acct or acct["status"] in ("banned", "suspended", "pending"):
        raise BillingError("This account can't choose a plan right now.")
    plan = paid_plan(plan_id, cfg)
    currency = "INR" if str(currency).upper() == "INR" else "USD"
    amount = minor_amount(plan, currency)
    red = None
    if coupon:
        try:
            red = coupons.reserve(conn, account_id, coupon, plan["id"], currency, amount, ip=ip)
        except coupons.CouponError as exc:
            raise BillingError(str(exc))
    if currency == "USD" and env("SAAS_STRIPE_SECRET_KEY"):
        key = env("SAAS_STRIPE_SECRET_KEY")
        data = {
            "mode": "subscription", "client_reference_id": str(account_id), "customer_email": email,
            "success_url": f"{app_url}/billing?paid=1", "cancel_url": f"{app_url}/billing",
            "line_items[0][quantity]": "1", "line_items[0][price_data][currency]": "usd",
            "line_items[0][price_data][unit_amount]": str(amount),
            "line_items[0][price_data][recurring][interval]": "month",
            "line_items[0][price_data][product_data][name]": f"AdxLead {plan['name']}",
            "metadata[account_id]": str(account_id), "metadata[plan]": plan["id"],
            "subscription_data[metadata][account_id]": str(account_id), "subscription_data[metadata][plan]": plan["id"],
            "allow_promotion_codes": "false",
        }
        if red:
            # the payment page must not outlive the coupon hold, or late payers would go over max_uses
            data["expires_at"] = str(_hold_deadline(red))
        if red and red["free_months"]:
            # full price, first charge after the free days; Stripe saves the card now
            data["subscription_data[trial_period_days]"] = str(red["free_months"] * coupons.FREE_DAYS_PER_MONTH)
            data["payment_method_collection"] = "always"
            data["metadata[coupon_rid]"] = str(red["id"])
            data["subscription_data[metadata][coupon_rid]"] = str(red["id"])
        elif red:
            c = post(f"{STRIPE_API}/coupons", auth=(key, ""), timeout=30, data={
                "percent_off": str(_coupon_percent(conn, red)), "max_redemptions": "1", "name": "AdxLead discount",
                **({"duration": "repeating", "duration_in_months": str(red["months"])} if red["months"] else {"duration": "forever"})})
            c.raise_for_status()
            data["discounts[0][coupon]"] = c.json()["id"]
            data.pop("allow_promotion_codes", None)          # Stripe refuses both together
            data["metadata[coupon_rid]"] = str(red["id"])
            data["subscription_data[metadata][coupon_rid]"] = str(red["id"])
        r = post(f"{STRIPE_API}/checkout/sessions", data=data, auth=(key, ""), timeout=30)
        r.raise_for_status()
        return r.json()["url"]
    kid, ksecret = env("SAAS_RAZORPAY_KEY_ID"), env("SAAS_RAZORPAY_KEY_SECRET")
    if not (kid and ksecret):
        raise BillingError(("Card payments in US dollars" if currency == "USD" else "Payments in rupees")
                           + " aren't set up yet. Write to us.")
    free = bool(red and red["free_months"])
    rzp_plan = _razorpay_plan(conn, plan, red["amount_minor"] if red and not free else amount, (kid, ksecret), post, currency)
    notes = {"account_id": str(account_id), "plan": plan["id"], "currency": currency}
    body = {"plan_id": rzp_plan, "total_count": 120, "quantity": 1, "customer_notify": 1, "notes": notes}
    if red:
        notes["coupon_rid"] = str(red["id"])
        body["expire_by"] = _hold_deadline(red)          # can't be authorised after the coupon hold ends
    if free:
        # full-price plan; the mandate is authorised now and the first charge is after the free months
        body["start_at"] = int((_now() + timedelta(days=red["free_months"] * coupons.FREE_DAYS_PER_MONTH)).timestamp())
        notes["free_months"] = str(red["free_months"])
    r = post(f"{RAZORPAY_API}/subscriptions", auth=(kid, ksecret), timeout=30, json=body)
    r.raise_for_status()
    sub = r.json()
    if red:
        coupons.attach(conn, red["id"], sub["id"])
    # Remember the subscription as made for this account, but do NOT make it the account's subscription yet: an
    # opened-and-abandoned checkout used to replace billing_subscription, so the real (paid) subscription's halted /
    # cancelled events were then refused as "doesn't match" and the plan ran on for free. It becomes the account's
    # subscription when it is authorised or paid (activate()).
    _remember_subscription(conn, sub["id"], account_id, plan["id"])
    return sub["short_url"]


SUBS_SCHEMA = """CREATE TABLE IF NOT EXISTS saas_subscriptions (   -- Razorpay subscriptions made by checkout(), per account
    sub_id TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL,
    plan_id TEXT,
    created_at TEXT NOT NULL
)"""


def _remember_subscription(conn, sub_id, account_id, plan_id):
    conn.execute(SUBS_SCHEMA)
    conn.execute("INSERT OR IGNORE INTO saas_subscriptions (sub_id, account_id, plan_id, created_at) VALUES (?,?,?,?)",
                 (sub_id, int(account_id), plan_id, _iso(_now())))
    conn.commit()


def _made_for(conn, sub_id, account_id):
    conn.execute(SUBS_SCHEMA)
    return bool(sub_id and conn.execute("SELECT 1 FROM saas_subscriptions WHERE sub_id=? AND account_id=?",
                                        (sub_id, int(account_id))).fetchone())


def _hold_deadline(red):
    """Unix time the coupon hold of this reservation ends (at least 31 minutes ahead: Stripe's minimum is 30)."""
    made = datetime.fromisoformat(red["created_at"])
    end = made + timedelta(hours=coupons.HOLD_HOURS) - timedelta(minutes=1)
    return int(max(end, _now() + timedelta(minutes=31)).timestamp())


# ------------------------------------------------------------------ AdxLead Bulk packs (one-time, rupees)
def bulk_pack(pack_id):
    p = next((p for p in plans.BULK_PACKS if p["id"] == pack_id), None)
    if not p:
        raise BillingError("Pick one of the bulk email packs.")
    return p


def pack_checkout(conn, account_id, pack_id, email, app_url, cfg=None, http_post=None, now=None):
    """A Razorpay payment link for one bulk email pack. Only accounts on a paid plan (not the trial, not stopped)."""
    post = http_post or net.post
    account_id = int(account_id)
    if account_id == 1:
        raise BillingError("The owner account has no limit.")
    acct = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    if not acct or acct["status"] != "active":
        raise BillingError("This account can't buy packs right now.")
    plan = plans.for_account(conn, account_id, cfg)
    if plan["id"] in ("trial", "owner") or expired(acct):
        raise BillingError("Bulk email packs come with a paid plan. Choose a plan first.")
    pack = bulk_pack(pack_id)
    kid, ksecret = env("SAAS_RAZORPAY_KEY_ID"), env("SAAS_RAZORPAY_KEY_SECRET")
    if not (kid and ksecret):
        raise BillingError("Pack payments aren't open yet. Write to us and we'll add the emails for you.")
    ref = f"pack-{account_id}-{int((now or _now()).timestamp())}"
    r = post(f"{RAZORPAY_API}/payment_links", auth=(kid, ksecret), timeout=30, json={
        "amount": int(pack["price_inr"]) * 100, "currency": "INR", "accept_partial": False, "reference_id": ref,
        "description": f"AdxLead Bulk: {pack['emails']:,} emails (valid 12 months)",
        "customer": {"email": email or ""}, "notify": {"email": bool(email), "sms": False},
        "callback_url": f"{app_url}/billing?pack=1", "callback_method": "get",
        "notes": {"kind": "bulk_pack", "account_id": str(account_id), "pack": pack["id"]}})
    r.raise_for_status()
    return r.json()["short_url"]


def credit_pack(conn, account_id, pack, open_tenant=None):
    """Add the pack's emails to the account's own database."""
    from . import newsletter
    if account_id == 1:
        tc = conn
    elif open_tenant:
        tc = open_tenant(account_id)
    else:       # the customer's database next to this platform database
        main = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), None)
        tc = db.connect_tenant(account_id, main or None)
    newsletter.add_credits(tc, pack["emails"], "pack")


def _razorpay_pack(conn, event, open_tenant=None):
    payload = event.get("payload") or {}
    link = (payload.get("payment_link") or {}).get("entity") or {}
    pay = (payload.get("payment") or {}).get("entity") or {}
    notes = link.get("notes") or {}
    if notes.get("kind") != "bulk_pack":
        return None, "ignored"
    acct = int(notes.get("account_id") or 0)
    if acct <= 1 or not conn.execute("SELECT 1 FROM accounts WHERE id=? AND status!='closed'", (acct,)).fetchone():
        return None, "unknown account"
    pack = bulk_pack(notes.get("pack"))
    paid = int(pay.get("amount") or link.get("amount_paid") or 0)
    if paid != int(pack["price_inr"]) * 100 or (pay.get("currency") or link.get("currency")) != "INR":
        return acct, "amount mismatch: pack not added"
    # one payment link (or payment) = one pack, whatever event delivered it
    once = link.get("id") or pay.get("id")
    if once and not _claim(conn, "razorpay", f"pack:{once}", acct, "bulk_pack"):
        return acct, "pack already added"
    credit_pack(conn, acct, pack, open_tenant)
    return acct, f"pack {pack['id']} added"


def _coupon_percent(conn, red):
    row = conn.execute("SELECT percent FROM saas_coupons WHERE id=?", (red["coupon_id"],)).fetchone()
    return int(row["percent"])


def coupon_preview(conn, account_id, code, plan_id, currency, cfg=None, ip=None):
    plan = paid_plan(plan_id, cfg)
    currency = "INR" if str(currency).upper() == "INR" else "USD"
    full = minor_amount(plan, currency)
    try:
        p = coupons.check(conn, account_id, code, plan["id"], full, ip=ip)
    except coupons.CouponError as exc:
        raise BillingError(str(exc))
    return {"percent": p["percent"], "months": p["months"], "free_months": p["free_months"], "currency": currency,
            "full": full / 100, "price": p["amount_minor"] / 100}


def _razorpay_plan(conn, plan, amount, auth, post, currency="INR"):
    key = f"saas_rzp_plan:{plan['id']}:{amount}" + ("" if currency == "INR" else f":{currency}")
    cached = db.get_setting(conn, key)
    if cached:
        return cached
    r = post(f"{RAZORPAY_API}/plans", auth=auth, timeout=30,
             json={"period": "monthly", "interval": 1,
                   "item": {"name": f"AdxLead {plan['name']}", "amount": amount, "currency": currency}})
    r.raise_for_status()
    pid = r.json()["id"]
    db.set_setting(conn, key, pid)
    return pid


def cancel(conn, account_id, http_post=None):
    """Cancel at the end of the paid period."""
    post = http_post or net.post
    acct = conn.execute("SELECT * FROM accounts WHERE id=?", (int(account_id),)).fetchone()
    if not acct or not acct["billing_subscription"]:
        raise BillingError("There's no active subscription to cancel.")
    if acct["billing_provider"] == "stripe":
        r = post(f"{STRIPE_API}/subscriptions/{acct['billing_subscription']}", data={"cancel_at_period_end": "true"},
                 auth=(env("SAAS_STRIPE_SECRET_KEY"), ""), timeout=30)
    else:
        # a free-month subscription hasn't started a cycle yet: cancel it now (no charge ever comes);
        # the plan still runs to the end of the free months (billing_period_end is kept)
        at_end = 0 if acct["billing_status"] == "trialing" else 1
        r = post(f"{RAZORPAY_API}/subscriptions/{acct['billing_subscription']}/cancel", json={"cancel_at_cycle_end": at_end},
                 auth=(env("SAAS_RAZORPAY_KEY_ID"), env("SAAS_RAZORPAY_KEY_SECRET")), timeout=30)
    r.raise_for_status()
    conn.execute("UPDATE accounts SET billing_status='cancelling' WHERE id=?", (acct["id"],))
    conn.commit()
    return True


# ------------------------------------------------------------------ state changes
def activate(conn, account_id, plan_id, provider, subscription_id=None, customer_id=None, period_end=None, currency=None,
             status="active"):
    conn.execute("UPDATE accounts SET plan=?, billing_provider=?, billing_subscription=COALESCE(?, billing_subscription), "
                 "billing_customer=COALESCE(?, billing_customer), billing_status=?, billing_period_end=?, "
                 "billing_currency=COALESCE(?, billing_currency) WHERE id=? AND id != 1",
                 (plan_id, provider, subscription_id, customer_id, status, period_end, currency, int(account_id)))
    conn.commit()


def set_billing_status(conn, account_id, status, period_end=None):
    conn.execute("UPDATE accounts SET billing_status=?, billing_period_end=COALESCE(?, billing_period_end) WHERE id=? AND id != 1",
                 (status, period_end, int(account_id)))
    conn.commit()


def expired(acct, now=None):
    """True when a paid plan has stopped: cancelled and past its paid period, or unpaid beyond the grace days."""
    now = now or _now()
    status = acct["billing_status"] if "billing_status" in acct.keys() else None
    end_raw = acct["billing_period_end"] if "billing_period_end" in acct.keys() else None
    end = datetime.fromisoformat(end_raw) if end_raw else None
    if status == "cancelled":
        return not end or now >= end
    if status in ("past_due", "cancelling", "trialing"):
        # past_due: the grace days. cancelling / trialing: normally a webhook moves them on (cancelled, or the first
        # charge); if it never comes, the plan still stops GRACE_DAYS after its end instead of running for ever
        return bool(end) and now >= end + timedelta(days=GRACE_DAYS)
    return False


# ------------------------------------------------------------------ webhooks
def _claim(conn, provider, event_id, account_id, typ):
    try:
        conn.execute("INSERT INTO saas_events (provider, event_id, account_id, type, created_at) VALUES (?,?,?,?,?)",
                     (provider, event_id, account_id, typ, _iso(_now())))
        conn.commit()
        return True
    except Exception:
        return False                         # already handled (retries are normal)


def _account_for_subscription(conn, sub_id):
    row = conn.execute("SELECT id FROM accounts WHERE billing_subscription=? AND id != 1", (sub_id,)).fetchone() if sub_id else None
    return row["id"] if row else None


def _ts(v):
    return _iso(datetime.fromtimestamp(int(v), timezone.utc)) if v else None


def handle_stripe(conn, event, cfg=None):
    typ, obj = event.get("type"), (event.get("data") or {}).get("object") or {}
    if typ in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        # "completed" also fires for delayed payment methods (bank debits) before any money arrived
        # (payment_status "unpaid"); the plan starts only once Stripe says paid (then or via async_payment_succeeded)
        meta = obj.get("metadata") or {}
        if obj.get("payment_status") == "no_payment_required" and meta.get("coupon_rid"):
            return _stripe_free_start(conn, obj, meta, cfg)
        if obj.get("payment_status") != "paid":
            return None, "not paid yet"
        acct = int(meta.get("account_id") or obj.get("client_reference_id") or 0)
        plan = paid_plan(meta.get("plan"), cfg)
        if acct <= 1 or not conn.execute("SELECT 1 FROM accounts WHERE id=?", (acct,)).fetchone():
            return acct, "unknown account"
        rid = meta.get("coupon_rid")
        ok = coupons.expected_amounts(conn, rid, acct, minor_amount(plan, "USD"), "USD")
        paid = int(obj.get("amount_total") or 0)
        if not any(abs(paid - a) <= 1 for a in ok) or str(obj.get("currency", "")).lower() != "usd":
            return acct, "amount mismatch: plan not changed"
        if rid and paid < minor_amount(plan, "USD"):
            coupons.confirm(conn, rid)
            coupons.attach(conn, rid, obj.get("subscription"))
        activate(conn, acct, plan["id"], "stripe", obj.get("subscription"), obj.get("customer"), currency="USD")
        return acct, f"plan {plan['id']} active"
    if typ in ("invoice.paid", "invoice.payment_failed"):
        acct = _account_for_subscription(conn, obj.get("subscription"))
        if not acct:
            return None, "no account for subscription"
        line = ((obj.get("lines") or {}).get("data") or [{}])[0]
        end = _ts((line.get("period") or {}).get("end"))
        if typ == "invoice.paid" and obj.get("amount_paid") == 0 and conn.execute(
                "SELECT billing_status FROM accounts WHERE id=?", (acct,)).fetchone()[0] == "trialing":
            return acct, "free months invoice"              # the $0 trial invoice: still in the free months
        set_billing_status(conn, acct, "active" if typ == "invoice.paid" else "past_due", end)
        return acct, "renewed" if typ == "invoice.paid" else "payment failed"
    if typ == "customer.subscription.deleted":
        acct = _account_for_subscription(conn, obj.get("id"))
        if acct:
            set_billing_status(conn, acct, "cancelled", _ts(obj.get("current_period_end")))
        return acct, "cancelled"
    if typ == "customer.subscription.updated" and obj.get("cancel_at_period_end"):
        acct = _account_for_subscription(conn, obj.get("id"))
        if acct:
            set_billing_status(conn, acct, "cancelling", _ts(obj.get("current_period_end")))
        return acct, "cancelling at period end"
    return None, "ignored"


def _stripe_free_start(conn, obj, meta, cfg=None):
    """A free-month checkout finished: card saved, nothing paid, trial on the full-price subscription."""
    acct = int(meta.get("account_id") or obj.get("client_reference_id") or 0)
    plan = paid_plan(meta.get("plan"), cfg)
    if acct <= 1 or not conn.execute("SELECT 1 FROM accounts WHERE id=?", (acct,)).fetchone():
        return acct, "unknown account"
    rid = meta.get("coupon_rid")
    red = coupons.redemption(conn, rid)
    if not red or red["plan_id"] != plan["id"] or red["currency"] != "USD" or int(obj.get("amount_total") or 0) != 0 \
            or str(obj.get("currency", "")).lower() != "usd" or not obj.get("subscription"):
        return acct, "amount mismatch: plan not changed"
    if red["subscription_id"] is None and red["account_id"] == acct:
        coupons.attach(conn, rid, obj.get("subscription"))
    red = coupons.free_ready(conn, rid, acct, obj.get("subscription"))
    if not red:
        return acct, "amount mismatch: free months not valid"
    coupons.confirm(conn, rid)
    end = _iso(_now() + timedelta(days=red["free_months"] * coupons.FREE_DAYS_PER_MONTH))
    activate(conn, acct, plan["id"], "stripe", obj.get("subscription"), obj.get("customer"), end, "USD", status="trialing")
    return acct, f"plan {plan['id']} free until {end[:10]}"


def _switch_to_full_price(conn, red, plan, full, currency, sub_id, http_post=None):
    """The coupon's months are used: from the next cycle the subscription is on the full-price plan."""
    from . import notify
    kid, ksecret = env("SAAS_RAZORPAY_KEY_ID"), env("SAAS_RAZORPAY_KEY_SECRET")
    try:
        post = http_post or net.patch
        full_plan = _razorpay_plan(conn, plan, full, (kid, ksecret), http_post or net.post, currency)
        r = post(f"{RAZORPAY_API}/subscriptions/{sub_id}", auth=(kid, ksecret), timeout=30,
                 json={"plan_id": full_plan, "schedule_change_at": "cycle_end", "customer_notify": 1})
        r.raise_for_status()
        coupons.mark_switched(conn, red["id"])
    except Exception as exc:
        log.warning("coupon: moving subscription %s to full price failed: %s", sub_id, exc)
        notify.owner("A discounted subscription needs moving to full price",
                     f"Account {red['account_id']}: its coupon months are used, but Razorpay didn't accept the plan change "
                     f"({str(exc)[:200]}). Change subscription {sub_id} to the full {plan['name']} plan in Razorpay.")


def handle_razorpay(conn, event, cfg=None, open_tenant=None):
    typ = event.get("event", "")
    if typ == "payment_link.paid":
        return _razorpay_pack(conn, event, open_tenant)
    payload = event.get("payload") or {}
    sub = (payload.get("subscription") or {}).get("entity") or {}
    notes = sub.get("notes") or {}
    acct = int(notes.get("account_id") or 0) or _account_for_subscription(conn, sub.get("id"))
    if not acct or acct <= 1 or not conn.execute("SELECT 1 FROM accounts WHERE id=?", (acct,)).fetchone():
        return None, "unknown account"
    known = conn.execute("SELECT billing_subscription FROM accounts WHERE id=?", (acct,)).fetchone()["billing_subscription"]
    sid = sub.get("id")
    if not sid:
        return acct, "subscription doesn't match the account"
    if sid != known:
        # Another subscription than the account's current one: only one that checkout() made for this account, and
        # only to start (authorised / paid). Its failures and cancellations never touch the account's current plan.
        if not (typ in ("subscription.authenticated", "subscription.activated", "subscription.charged")
                and _made_for(conn, sid, acct)):
            return acct, "subscription doesn't match the account"
    end = _ts(sub.get("current_end"))
    if typ == "subscription.authenticated" and notes.get("coupon_rid"):
        # free months: the mandate is authorised, nothing charged yet; the plan runs until the first charge
        plan = paid_plan(notes.get("plan"), cfg)
        cur = "USD" if notes.get("currency") == "USD" else "INR"
        red = coupons.free_ready(conn, notes.get("coupon_rid"), acct, sub.get("id"))
        if not red or red["plan_id"] != plan["id"] or red["currency"] != cur:
            return acct, "free months not valid: plan not changed"
        start = _ts(sub.get("start_at")) or _iso(_now() + timedelta(days=red["free_months"] * coupons.FREE_DAYS_PER_MONTH))
        coupons.confirm(conn, red["id"])
        activate(conn, acct, plan["id"], "razorpay", sub.get("id"), sub.get("customer_id"), start, cur, status="trialing")
        return acct, f"plan {plan['id']} free until {start[:10]}"
    if typ in ("subscription.activated", "subscription.charged"):
        plan = paid_plan(notes.get("plan"), cfg)
        pay = (payload.get("payment") or {}).get("entity") or {}
        cur = "USD" if notes.get("currency") == "USD" else "INR"
        full = minor_amount(plan, cur)
        rid = notes.get("coupon_rid")
        red = coupons.redemption(conn, rid) if rid else None
        if red and (red["account_id"] != acct or (red["subscription_id"] and red["subscription_id"] != sub.get("id"))):
            rid, red = None, None                     # a coupon reserved for someone else or another subscription
        if typ == "subscription.charged":
            paid = int(pay.get("amount") or 0)
            if paid not in coupons.expected_amounts(conn, rid, acct, full, cur) or pay.get("currency") != cur:
                return acct, "amount mismatch: plan not changed"
            if red and paid < full:
                coupons.confirm(conn, rid)
                if coupons.count_charge(conn, rid):
                    _switch_to_full_price(conn, red, plan, full, cur, sub.get("id"))
        elif typ == "subscription.activated" and notes.get("coupon_rid"):
            # activated carries no amount: a discounted subscription starts only on its checked subscription.charged
            # (else a disabled / dropped / someone else's reservation would still switch the plan on)
            return acct, "waiting for the first charge"
        elif typ == "subscription.activated" and sid != known:
            return acct, "waiting for the first charge"
        activate(conn, acct, plan["id"], "razorpay", sub.get("id"), sub.get("customer_id"), end, cur)
        return acct, f"plan {plan['id']} active"
    if typ in ("subscription.halted", "subscription.pending"):
        set_billing_status(conn, acct, "past_due", end)
        return acct, "payment failed"
    if typ in ("subscription.cancelled", "subscription.completed"):
        set_billing_status(conn, acct, "cancelled", end)
        return acct, "cancelled"
    return acct, "ignored"


def receive(conn, provider, body, headers, cfg=None):
    """(http status, message). Platform database only."""
    try:
        if provider == "stripe":
            key = env("SAAS_STRIPE_WEBHOOK_SECRET")
            if not key:
                return 503, "not set up"
            webhooks.verify_stripe(body, headers.get("Stripe-Signature"), key)
        elif provider == "razorpay":
            key = env("SAAS_RAZORPAY_WEBHOOK_SECRET")
            if not key:
                return 503, "not set up"
            webhooks.verify_razorpay(body, headers.get("X-Razorpay-Signature"), key)
        else:
            return 404, "unknown provider"
    except webhooks.BadSignature as exc:
        log.warning("SaaS %s webhook rejected: %s", provider, exc)
        return 400, "bad signature"
    try:
        event = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return 400, "bad body"
    if not isinstance(event, dict):
        return 400, "bad body"
    event_id = event.get("id") or headers.get("X-Razorpay-Event-Id") or ""
    if not event_id:
        return 400, "no event id"
    typ = event.get("type") or event.get("event")
    # Razorpay's X-Razorpay-Event-Id header is NOT signed: a captured signed body replayed with a new header id would
    # be handled again (e.g. a bulk pack credited twice). Claim the signed bytes as well; real retries repeat both.
    if provider == "razorpay" and not _claim(conn, provider, "body:" + hashlib.sha256(body).hexdigest(), None, typ):
        return 200, "already handled"
    if not _claim(conn, provider, event_id, None, typ):
        return 200, "already handled"
    try:
        acct, result = (handle_stripe if provider == "stripe" else handle_razorpay)(conn, event, cfg)
    except BillingError as exc:
        acct, result = None, f"error: {exc}"
    conn.execute("UPDATE saas_events SET account_id=?, result=? WHERE provider=? AND event_id=?", (acct, result[:200], provider, event_id))
    conn.commit()
    if "mismatch" in result or result.startswith("payment failed"):
        try:
            from . import notify
            notify.owner(f"Billing: {result}", f"Account #{acct}, {provider} event {event_id}.")
        except Exception:
            pass
    return 200, result


def summary(conn, account_id, cfg=None):
    acct = conn.execute("SELECT * FROM accounts WHERE id=?", (int(account_id),)).fetchone()
    plan = plans.for_account(conn, account_id, cfg)
    return {"plan": {"id": plan["id"], "name": plan["name"]}, "status": acct["billing_status"] if acct else None,
            "provider": acct["billing_provider"] if acct else None, "period_end": acct["billing_period_end"] if acct else None,
            "currency": acct["billing_currency"] if acct else None, "has_subscription": bool(acct and acct["billing_subscription"]),
            "expired": expired(acct) if acct and plan["id"] not in ("trial", "owner") else False,
            "grace_days": GRACE_DAYS, "configured": configured(),
            "plans": [p for p in plans.public_list(cfg)], "bulk_packs": plans.BULK_PACKS,
            "bulk_per_month": plans.bulk_per_month(plan)}
