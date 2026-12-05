"""How a proposal gets paid. Each campaign picks one:

- razorpay: a Razorpay Payment Link, paid status checked automatically (its own keys, or the main keys
  from Settings for the default campaign)
- stripe:   a Stripe Payment Link, paid status checked automatically (its own secret key)
- link:     a fixed checkout page you already have (PayPal, Wise, your own site); you mark it paid
- manual:   bank transfer or other instructions shown on the proposal; you mark it paid
- none:     no payment step on the proposal

Keys are stored with crypto.encrypt and only sent to the fixed API hosts below.
"""
import logging
from datetime import datetime, timedelta, timezone

from . import campaigns, crypto, net
from .config import env

log = logging.getLogger(__name__)

PROVIDERS = ("razorpay", "stripe", "link", "manual", "none")
INTERVAL = {"weekly": "week", "monthly": "month", "yearly": "year"}
RZP_PERIOD = {"weekly": "weekly", "monthly": "monthly", "yearly": "yearly"}
RZP_CYCLES = {"weekly": 260, "monthly": 120, "yearly": 10}   # Razorpay needs an end; about 5-10 years


def is_subscription(q):
    return q.get("kind") == "list" and bool(q.get("recurring"))


def _one_interval(q):
    if len(q.get("recurring") or []) > 1:
        raise RuntimeError("Weekly, monthly and yearly items can't be in one subscription. Send them as separate proposals.")
RAZORPAY_API = "https://api.razorpay.com/v1"
STRIPE_API = "https://api.stripe.com/v1"
ZERO_DECIMAL = {"JPY", "KRW", "VND", "CLP"}


def settings_for(cfg, camp):
    """Effective payment setup for a campaign. The default campaign with nothing chosen keeps the old
    behaviour: Razorpay with the keys in Settings (or the checkout link in config when there are none)."""
    p = campaigns.payment(camp)
    provider = p.get("provider")
    if not provider:
        if camp is None or camp["is_default"]:
            if env("RAZORPAY_KEY_ID"):
                return {"provider": "razorpay", "key_id": env("RAZORPAY_KEY_ID"), "key_secret": env("RAZORPAY_KEY_SECRET")}
            url = cfg.get("deals", {}).get("checkout_url")
            return {"provider": "link", "link_url": url} if url else {"provider": "none"}
        return {"provider": "none"}
    out = {"provider": provider, "link_url": p.get("link_url", ""), "instructions": p.get("instructions", "")}
    try:
        if provider == "razorpay":
            out["key_id"] = p.get("razorpay_key_id") or (env("RAZORPAY_KEY_ID") if camp["is_default"] else "")
            out["key_secret"] = crypto.decrypt(p.get("razorpay_key_secret", "")) or (env("RAZORPAY_KEY_SECRET") if camp["is_default"] else "")
        elif provider == "stripe":
            out["secret"] = crypto.decrypt(p.get("stripe_secret", ""))
    except crypto.SecretUnreadable:
        log.warning("Campaign %s: saved payment key can't be decrypted - re-enter it", camp["id"])
    return out


def _minor(amount, currency):
    return int(round(amount * (1 if currency.upper() in ZERO_DECIMAL else 100)))


def create_link(deal, lead, cfg, camp, http_post=None):
    """Returns (provider, link_id, url, meta). link_id/meta are set when paid status can be checked automatically.

    Price-list proposals on Stripe get our /pay/<token> address: each click opens a fresh Stripe Checkout with
    every item on its own line, recurring items as a subscription and the discount on the first payment only.
    On Razorpay, recurring items become a Razorpay Subscription with the one-time items as an add-on."""
    s = settings_for(cfg, camp)
    q = deal["quote"]
    currency = (q.get("currency") or cfg.get("deals", {}).get("currency", "USD")).upper()
    what = f"{cfg['offer'].get('company', '')} - proposal for {lead['company']}"[:250]
    post = http_post or net.post
    if s["provider"] == "stripe" and q.get("kind") == "list":
        if not s.get("secret"):
            raise RuntimeError("The Stripe secret key is missing for this campaign.")
        _one_interval(q)
        return "stripe", None, f"{env('PUBLIC_BASE_URL').rstrip('/')}/pay/{deal['token']}", {"checkout": True}
    if s["provider"] == "razorpay" and is_subscription(q):
        return (*_razorpay_subscription(deal, lead, q, currency, what, s, post), )
    if s["provider"] == "razorpay":
        if not s.get("key_id") or not s.get("key_secret"):
            raise RuntimeError("Razorpay keys are missing for this campaign.")
        days = int(cfg.get("deals", {}).get("proposal_valid_days", 14)) + 2
        body = {"amount": _minor(q["first_payment"], currency), "currency": currency, "description": what,
                "customer": {"name": lead["contact_name"] or lead["company"], "email": lead["email"]},
                "notify": {"email": False, "sms": False}, "reminder_enable": False, "reference_id": f"deal-{deal['id']}",
                "expire_by": int((datetime.now(timezone.utc) + timedelta(days=days)).timestamp()),
                "notes": {"lead_id": str(lead["id"]), "company": lead["company"][:250]}}
        r = post(f"{RAZORPAY_API}/payment_links", json=body, auth=(s["key_id"], s["key_secret"]), timeout=30)
        if r.status_code >= 300:
            raise RuntimeError(f"Razorpay error {r.status_code}: {r.text[:300]}")
        data = r.json()
        return "razorpay", data["id"], data["short_url"], {}
    if s["provider"] == "stripe":
        if not s.get("secret"):
            raise RuntimeError("The Stripe secret key is missing for this campaign.")
        auth = (s["secret"], "")
        r = post(f"{STRIPE_API}/prices", data={"currency": currency.lower(), "unit_amount": _minor(q["first_payment"], currency),
                                               "product_data[name]": what}, auth=auth, timeout=30)
        if r.status_code >= 300:
            raise RuntimeError(f"Stripe error {r.status_code}: {r.text[:300]}")
        r = post(f"{STRIPE_API}/payment_links", data={"line_items[0][price]": r.json()["id"], "line_items[0][quantity]": 1,
                                                      "metadata[deal_id]": str(deal["id"]), "metadata[lead_id]": str(lead["id"])},
                 auth=auth, timeout=30)
        if r.status_code >= 300:
            raise RuntimeError(f"Stripe error {r.status_code}: {r.text[:300]}")
        data = r.json()
        return "stripe", data["id"], data["url"], {}
    if s["provider"] == "link":
        return "link", None, s.get("link_url") or None, {}
    return s["provider"], None, None, {}


def _razorpay_subscription(deal, lead, q, currency, what, s, post):
    if not s.get("key_id") or not s.get("key_secret"):
        raise RuntimeError("Razorpay keys are missing for this campaign.")
    _one_interval(q)
    rec = q["recurring"][0]
    auth = (s["key_id"], s["key_secret"])
    one_time = sum(l["total"] for l in q["lines"] if l["billing"] not in INTERVAL)
    addon = round(one_time - sum(d["amount"] for d in q["discounts"]), 2)
    if addon < 0:
        raise RuntimeError("With a Razorpay subscription the discount can't be more than the one-time items. Lower the discount, or use Stripe.")
    r = post(f"{RAZORPAY_API}/plans", json={"period": RZP_PERIOD[rec["billing"]], "interval": 1,
             "item": {"name": what[:100], "amount": _minor(rec["amount"], currency), "currency": currency}}, auth=auth, timeout=30)
    if r.status_code >= 300:
        raise RuntimeError(f"Razorpay error {r.status_code}: {r.text[:300]}. Subscriptions must be enabled on your Razorpay account.")
    body = {"plan_id": r.json()["id"], "total_count": RZP_CYCLES[rec["billing"]], "quantity": 1, "customer_notify": 1,
            "notes": {"deal_id": str(deal["id"]), "company": lead["company"][:250]}}
    if addon > 0:
        body["addons"] = [{"item": {"name": "One-time items", "amount": _minor(addon, currency), "currency": currency}}]
    r = post(f"{RAZORPAY_API}/subscriptions", json=body, auth=auth, timeout=30)
    if r.status_code >= 300:
        raise RuntimeError(f"Razorpay error {r.status_code}: {r.text[:300]}")
    data = r.json()
    return "razorpay", data["id"], data["short_url"], {"razorpay_subscription": data["id"]}


def stripe_checkout(deal, lead, cfg, camp, http_post=None):
    """A fresh Stripe Checkout Session for this proposal. Returns (session_id, url, coupon_id)."""
    s = settings_for(cfg, camp)
    if s["provider"] != "stripe" or not s.get("secret"):
        raise RuntimeError("Stripe isn't set up for this campaign.")
    q = deal["quote"]
    _one_interval(q)
    cur = (q.get("currency") or "USD").lower()
    auth = (s["secret"], "")
    post = http_post or net.post
    page = f"{env('PUBLIC_BASE_URL').rstrip('/')}/proposal/{deal['token']}"
    sub = is_subscription(q)
    data = {"mode": "subscription" if sub else "payment", "success_url": page + "?paid=1", "cancel_url": page,
            "client_reference_id": f"deal-{deal['id']}", "metadata[deal_id]": str(deal["id"])}
    if lead["email"]:
        data["customer_email"] = lead["email"]
    for i, l in enumerate(q["lines"]):
        whole = float(l["qty"]).is_integer()
        k = f"line_items[{i}]"
        data[f"{k}[price_data][currency]"] = cur
        data[f"{k}[price_data][unit_amount]"] = _minor(l["unit_price"] if whole else l["total"], cur.upper())
        data[f"{k}[price_data][product_data][name]"] = (l["name"] if whole else f"{l['name']} ({l['qty']:g})")[:250]
        if l.get("description"):
            data[f"{k}[price_data][product_data][description]"] = l["description"][:300]
        if l["billing"] in INTERVAL:
            data[f"{k}[price_data][recurring][interval]"] = INTERVAL[l["billing"]]
        data[f"{k}[quantity]"] = int(l["qty"]) if whole else 1
    if sub:
        data["subscription_data[metadata][deal_id]"] = str(deal["id"])
    coupon = (deal.get("payment_meta") or {}).get("stripe_coupon")
    pct = sum(d["percent"] for d in q.get("discounts", []))
    if pct and not coupon:
        r = post(f"{STRIPE_API}/coupons", data={"percent_off": pct, "duration": "once", "name": "Discount"[:40]}, auth=auth, timeout=30)
        if r.status_code >= 300:
            raise RuntimeError(f"Stripe error {r.status_code}: {r.text[:300]}")
        coupon = r.json()["id"]
    if coupon:
        data["discounts[0][coupon]"] = coupon
    r = post(f"{STRIPE_API}/checkout/sessions", data=data, auth=auth, timeout=30)
    if r.status_code >= 300:
        raise RuntimeError(f"Stripe error {r.status_code}: {r.text[:300]}")
    out = r.json()
    return out["id"], out["url"], coupon


def is_paid(deal, cfg, camp, http_get=None):
    """A dict (truthy, may hold subscription_id) when paid, False when not yet, None when only the owner can tell."""
    s = settings_for(cfg, camp)
    provider = deal.get("payment_provider") or s["provider"]
    meta = deal.get("payment_meta") or {}
    get = http_get or net.get
    if provider == "stripe" and meta.get("checkout"):
        for sid in (meta.get("stripe_sessions") or [])[-10:]:
            r = get(f"{STRIPE_API}/checkout/sessions/{sid}", auth=(s.get("secret", ""), ""), timeout=30)
            r.raise_for_status()
            d = r.json()
            if d.get("status") == "complete" and d.get("payment_status") in ("paid", "no_payment_required"):
                return {"paid": True, "subscription_id": d.get("subscription") or ""}
        return False
    if provider == "razorpay" and meta.get("razorpay_subscription"):
        r = get(f"{RAZORPAY_API}/subscriptions/{meta['razorpay_subscription']}", auth=(s["key_id"], s["key_secret"]), timeout=30)
        r.raise_for_status()
        return {"paid": True, "subscription_id": meta["razorpay_subscription"]} if r.json().get("status") in ("active", "completed") else False
    link_id = deal.get("payment_link_id")
    if not link_id:
        return None
    if provider == "razorpay" and s.get("key_id"):
        r = get(f"{RAZORPAY_API}/payment_links/{link_id}", auth=(s["key_id"], s["key_secret"]), timeout=30)
        r.raise_for_status()
        return {"paid": True} if r.json().get("status") == "paid" else False
    if provider == "stripe" and s.get("secret"):
        r = get(f"{STRIPE_API}/checkout/sessions", params={"payment_link": link_id, "status": "complete", "limit": 1},
                auth=(s["secret"], ""), timeout=30)
        r.raise_for_status()
        return {"paid": True} if r.json().get("data") else False
    return None


def test(cfg, camp, http_get=None):
    """Checks the saved keys without charging anything. Returns a message; raises on failure."""
    s = settings_for(cfg, camp)
    get = http_get or net.get
    if s["provider"] == "razorpay":
        r = get(f"{RAZORPAY_API}/payment_links", params={"count": 1}, auth=(s.get("key_id", ""), s.get("key_secret", "")), timeout=20)
        if r.status_code >= 300:
            raise RuntimeError(f"Razorpay said {r.status_code}. Check the Key ID and Key Secret.")
        return "Razorpay keys work."
    if s["provider"] == "stripe":
        r = get(f"{STRIPE_API}/balance", auth=(s.get("secret", ""), ""), timeout=20)
        if r.status_code >= 300:
            raise RuntimeError(f"Stripe said {r.status_code}. Check the secret key.")
        return "Stripe key works."
    raise RuntimeError("Only Razorpay and Stripe keys can be tested. Other options need no keys.")
