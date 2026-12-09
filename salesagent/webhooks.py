"""Payment webhooks: Stripe and Razorpay tell us at once when a client pays, renews, fails a payment or cancels.

One URL per campaign (each campaign can have its own payment account):
    {PUBLIC_BASE_URL}/webhooks/stripe/<campaign_id>     secret: campaign payment.stripe_webhook_secret (whsec_...)
    {PUBLIC_BASE_URL}/webhooks/razorpay/<campaign_id>   secret: campaign payment.razorpay_webhook_secret
Every request is checked against the secret (HMAC-SHA256) before anything is read, each event is handled once
(table webhook_events), and the deal must belong to that campaign. The result shows on the deal in the sales
pipeline (payment_meta.billing_state) and the owner gets an email for failures and cancellations.
The 15-minute payment check (deals.tick) still runs, so nothing is lost if a webhook never arrives.
"""
import hashlib
import hmac
import json
import logging
import time
from datetime import datetime, timezone

from . import campaigns, crypto, db, deals, notify
from .config import env

log = logging.getLogger(__name__)
TOLERANCE = 300          # Stripe: reject signatures older than 5 minutes (replays)
STATES = {"active": "Paid", "renewed": "Renewed", "payment_failed": "Payment failed", "cancelling": "Cancels at period end",
          "cancelled": "Cancelled"}


class BadSignature(Exception):
    pass


def secret(camp, provider):
    p = campaigns.payment(camp) if camp is not None else {}
    try:
        s = crypto.decrypt(p.get(f"{provider}_webhook_secret", ""))
    except crypto.SecretUnreadable:
        s = ""
    if not s and camp is not None and camp["is_default"]:
        s = env("RAZORPAY_WEBHOOK_SECRET") if provider == "razorpay" else env("STRIPE_WEBHOOK_SECRET")
    return s or ""


def verify_stripe(body, header, key, now=None):
    parts = {}
    for item in (header or "").split(","):
        k, _, v = item.strip().partition("=")
        parts.setdefault(k, []).append(v)
    try:
        ts = int(parts.get("t", ["0"])[0])
    except ValueError:
        raise BadSignature("bad timestamp")
    if abs((now or time.time()) - ts) > TOLERANCE:
        raise BadSignature("too old")
    expected = hmac.new(key.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest().encode()
    # bytes, not str: compare_digest raises TypeError on a non-ASCII str (a junk header must be a 400, not a 500)
    if not any(hmac.compare_digest(expected, v.encode("utf-8", "replace")) for v in parts.get("v1", [])):
        raise BadSignature("signature mismatch")


def verify_razorpay(body, header, key):
    expected = hmac.new(key.encode(), body, hashlib.sha256).hexdigest().encode()
    if not header or not hmac.compare_digest(expected, str(header).encode("utf-8", "replace")):
        raise BadSignature("signature mismatch")


def _claim(conn, provider, event_id, camp_id, typ):
    """True the first time an event is seen; False for retries."""
    try:
        conn.execute("INSERT INTO webhook_events (provider, event_id, campaign_id, type, created_at) VALUES (?,?,?,?,?)",
                     (provider, event_id, camp_id, typ, db.now()))
        conn.commit()
        return True
    except Exception:
        return False


def _result(conn, provider, event_id, deal_id, result):
    conn.execute("UPDATE webhook_events SET deal_id=?, result=? WHERE provider=? AND event_id=?", (deal_id, result, provider, event_id))
    conn.commit()


def _deal_for(conn, camp, deal_id=None, subscription_id=None):
    deal = deals.get_deal(conn, int(deal_id)) if str(deal_id or "").isdigit() else None
    if deal is None and subscription_id:
        for row in conn.execute("SELECT id FROM deals WHERE payment_meta LIKE ?", (f'%"{subscription_id}"%',)):
            d = deals.get_deal(conn, row["id"])
            if d["payment_meta"].get("subscription_id") == subscription_id:
                deal = d
                break
    if deal is None:
        return None
    lead = db.get_lead(conn, deal["lead_id"])
    if lead is None or (lead["campaign_id"] or campaigns.default_id(conn)) != camp["id"]:
        return None          # a deal of another campaign: never touched through this campaign's URL
    return deal


def _set_state(conn, cfg, deal, state, detail="", notify_owner=False):
    meta = dict(deal["payment_meta"])
    meta["billing_state"] = state
    meta["billing_state_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if state == "renewed":
        meta["renewals_paid"] = int(meta.get("renewals_paid", 0)) + 1
    deals.save_meta(conn, deal["id"], meta)
    lead = db.get_lead(conn, deal["lead_id"])
    db.log_event(conn, lead["id"], f"billing:{state}", detail[:200])
    if notify_owner:
        lcfg = campaigns.for_lead(conn, cfg, lead)
        notify.owner(f"{STATES[state]}: {lead['company']}",
                     f"{lead['company']} ({lead['email'] or 'no email'}): {STATES[state].lower()}. {detail}\n\n"
                     f"{notify.dashboard_link('/lead/' + str(lead['id']))}", lcfg)


def _won(conn, cfg, deal, provider, subscription_id=None):
    if deal["status"] == "paid":
        return "already paid"
    deals.mark_won(conn, deal, cfg, f"{provider.title()} payment", subscription_id=subscription_id)
    _set_state(conn, cfg, deals.get_deal(conn, deal["id"]), "active", "first payment received")
    return "won"


def handle_stripe(conn, cfg, camp, event):
    typ, obj = event.get("type", ""), (event.get("data") or {}).get("object") or {}
    sub_id = obj.get("subscription") if isinstance(obj.get("subscription"), str) else None
    if typ == "checkout.session.completed":
        deal = _deal_for(conn, camp, (obj.get("metadata") or {}).get("deal_id"), sub_id)
        if not deal:
            return None, "no deal"
        if obj.get("payment_status") not in ("paid", "no_payment_required"):
            return deal["id"], "not paid yet"
        return deal["id"], _won(conn, cfg, deal, "stripe", sub_id)
    if typ in ("invoice.paid", "invoice.payment_succeeded", "invoice.payment_failed"):
        meta_deal = ((obj.get("subscription_details") or {}).get("metadata") or {}).get("deal_id") or \
            (((obj.get("parent") or {}).get("subscription_details") or {}).get("metadata") or {}).get("deal_id")
        sub_id = sub_id or ((obj.get("parent") or {}).get("subscription_details") or {}).get("subscription")
        deal = _deal_for(conn, camp, meta_deal, sub_id)
        if not deal:
            return None, "no deal"
        if typ == "invoice.payment_failed":
            _set_state(conn, cfg, deal, "payment_failed", "Stripe could not charge the card for the next period.", True)
            return deal["id"], "payment_failed"
        if obj.get("billing_reason") == "subscription_create" or deal["status"] != "paid":
            return deal["id"], _won(conn, cfg, deal, "stripe", sub_id)
        _set_state(conn, cfg, deal, "renewed", f"Stripe invoice {obj.get('number') or ''} paid.")
        return deal["id"], "renewed"
    if typ in ("customer.subscription.deleted", "customer.subscription.updated"):
        deal = _deal_for(conn, camp, (obj.get("metadata") or {}).get("deal_id"), obj.get("id"))
        if not deal:
            return None, "no deal"
        if typ == "customer.subscription.deleted" or obj.get("status") == "canceled":
            _set_state(conn, cfg, deal, "cancelled", "The client's Stripe subscription was cancelled.", True)
            return deal["id"], "cancelled"
        if obj.get("cancel_at_period_end"):
            _set_state(conn, cfg, deal, "cancelling", "The client cancelled; the subscription ends at the end of this period.", True)
            return deal["id"], "cancelling"
        return deal["id"], "ignored"
    return None, "ignored"


def handle_razorpay(conn, cfg, camp, event):
    typ, payload = event.get("event", ""), event.get("payload") or {}
    if typ == "payment_link.paid":
        link = (payload.get("payment_link") or {}).get("entity") or {}
        ref = str(link.get("reference_id") or "").removeprefix("deal-")
        deal = _deal_for(conn, camp, ref or (link.get("notes") or {}).get("deal_id"))
        return (deal["id"], _won(conn, cfg, deal, "razorpay")) if deal else (None, "no deal")
    sub = (payload.get("subscription") or {}).get("entity") or {}
    if typ.startswith("subscription.") and sub:
        deal = _deal_for(conn, camp, (sub.get("notes") or {}).get("deal_id"), sub.get("id"))
        if not deal:
            return None, "no deal"
        if typ in ("subscription.activated", "subscription.charged"):
            if deal["status"] != "paid":
                return deal["id"], _won(conn, cfg, deal, "razorpay", sub.get("id"))
            if typ == "subscription.charged" and int(sub.get("paid_count") or 0) > 1:
                _set_state(conn, cfg, deal, "renewed", f"Razorpay charge {sub.get('paid_count')} received.")
                return deal["id"], "renewed"
            return deal["id"], "ok"
        if typ in ("subscription.pending", "subscription.halted"):
            _set_state(conn, cfg, deal, "payment_failed", "Razorpay could not charge the next period"
                       + (" and stopped retrying." if typ == "subscription.halted" else "; it will retry."), True)
            return deal["id"], "payment_failed"
        if typ in ("subscription.cancelled", "subscription.completed"):
            _set_state(conn, cfg, deal, "cancelled", "The Razorpay subscription " + ("was cancelled." if typ.endswith("cancelled") else "ended."), True)
            return deal["id"], "cancelled"
        return deal["id"], "ignored"
    return None, "ignored"


def receive(conn, cfg, provider, camp_id, body, headers):
    """Returns (http_status, message)."""
    camp = campaigns.get(conn, camp_id)
    if camp is None or provider not in ("stripe", "razorpay"):
        return 404, "unknown"
    key = secret(camp, provider)
    if not key:
        return 400, "webhook secret not set for this campaign"
    try:
        if provider == "stripe":
            verify_stripe(body, headers.get("Stripe-Signature"), key)
        else:
            verify_razorpay(body, headers.get("X-Razorpay-Signature"), key)
    except BadSignature as exc:
        log.warning("Webhook %s campaign %s rejected: %s", provider, camp_id, exc)
        return 400, "bad signature"
    try:
        event = json.loads(body)
    except ValueError:
        return 400, "bad json"
    if not isinstance(event, dict):
        return 400, "bad json"
    event_id = (event.get("id") if provider == "stripe" else headers.get("X-Razorpay-Event-Id")) or \
        hashlib.sha256(body).hexdigest()
    typ = event.get("type") if provider == "stripe" else event.get("event")
    # Razorpay's X-Razorpay-Event-Id header is NOT covered by the signature: a replayed signed body with a fresh
    # header id would be handled again. The signed bytes themselves are claimed too (a real retry repeats both).
    if provider == "razorpay" and not _claim(conn, provider, "body:" + hashlib.sha256(body).hexdigest(), camp_id, typ):
        return 200, "duplicate"
    if not _claim(conn, provider, event_id, camp_id, typ):
        return 200, "duplicate"
    try:
        deal_id, result = (handle_stripe if provider == "stripe" else handle_razorpay)(conn, cfg, camp, event)
    except Exception:
        log.exception("Webhook %s %s failed", provider, typ)
        conn.execute("DELETE FROM webhook_events WHERE provider=? AND event_id IN (?, ?)",            # let it retry
                     (provider, event_id, "body:" + hashlib.sha256(body).hexdigest()))
        conn.commit()
        return 500, "error"
    _result(conn, provider, event_id, deal_id, result)
    return 200, result
