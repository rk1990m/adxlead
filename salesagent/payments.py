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
    """Returns (provider, link_id, url). link_id is set only when paid status can be checked automatically."""
    s = settings_for(cfg, camp)
    q = deal["quote"]
    currency = (q.get("currency") or cfg.get("deals", {}).get("currency", "USD")).upper()
    what = f"{cfg['offer'].get('company', '')} - proposal for {lead['company']}"[:250]
    post = http_post or net.post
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
        return "razorpay", data["id"], data["short_url"]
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
        return "stripe", data["id"], data["url"]
    if s["provider"] == "link":
        return "link", None, s.get("link_url") or None
    return s["provider"], None, None


def is_paid(deal, cfg, camp, http_get=None):
    """True/False when the provider can tell, None when only the owner can (link, manual, none)."""
    s = settings_for(cfg, camp)
    provider = deal.get("payment_provider") or s["provider"]
    link_id = deal.get("payment_link_id")
    if not link_id:
        return None
    get = http_get or net.get
    if provider == "razorpay" and s.get("key_id"):
        r = get(f"{RAZORPAY_API}/payment_links/{link_id}", auth=(s["key_id"], s["key_secret"]), timeout=30)
        r.raise_for_status()
        return r.json().get("status") == "paid"
    if provider == "stripe" and s.get("secret"):
        r = get(f"{STRIPE_API}/checkout/sessions", params={"payment_link": link_id, "status": "complete", "limit": 1},
                auth=(s["secret"], ""), timeout=30)
        r.raise_for_status()
        return bool(r.json().get("data"))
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
