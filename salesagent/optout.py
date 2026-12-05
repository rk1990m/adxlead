"""Unsubscribe: an address that opts out stops getting emails from that sender (one account), in every campaign
of that account. Other AdxLead accounts are not affected (the master database never stores who unsubscribed).

Whose emails stop:
- a shared inbox (info@, contact@, sales@...) opted out -> all of that company's shared inboxes
- a person (ceo@, rohit@, j.smith@...) opted out -> only that person
Named people at a company are never blocked because someone else there said no. In the account's other
campaigns a lead that was using a blocked address moves to a named person if the master knows one.

Ways to opt out, all with the same effect:
- the link in every cold email (`/u/<token>`, confirm page, then POST)
- Gmail / Yahoo one-click button (List-Unsubscribe + List-Unsubscribe-Post headers, POST to the same URL)
- replying "unsubscribe" (closer) or the owner marking the lead unsubscribed
"""
import hashlib
import hmac

from . import db
from .config import env

PURPOSE = b"adxlead-unsubscribe:"

# Shared inboxes: whoever reads info@ usually reads contact@ too. Job titles (ceo@, founder@) count as people.
ROLE = {"info", "contact", "contacts", "hello", "hi", "hey", "sales", "admin", "office", "support", "help", "enquiries",
        "enquiry", "inquiries", "inquiry", "mail", "email", "team", "general", "reception", "frontdesk", "booking",
        "bookings", "appointments", "service", "services", "customerservice", "care", "marketing", "accounts", "billing",
        "hr", "jobs", "careers", "noreply", "no-reply", "webmaster", "web", "studio", "clinic", "shop", "store", "orders"}


def is_role(email):
    local = (email or "").lower().split("@")[0].split("+")[0]
    return local.replace(".", "").replace("_", "").replace("-", "") in {r.replace("-", "") for r in ROLE}


def _key():
    k = env("ADXLEAD_MASTER_KEY")
    return k.encode() if k else None


def token(lead_id):
    key = _key()
    if not key or not lead_id:
        return None
    sig = hmac.new(key, PURPOSE + str(lead_id).encode(), hashlib.sha256).hexdigest()[:20]
    return f"{lead_id}.{sig}"


def lead_id_from(tok):
    """The lead id inside a valid token, else None."""
    try:
        lid = int(str(tok).split(".", 1)[0])
    except (ValueError, TypeError):
        return None
    good = token(lid)
    return lid if good and hmac.compare_digest(good, str(tok)) else None


def url(lead):
    base = env("PUBLIC_BASE_URL").rstrip("/")
    t = token(lead["id"]) if lead else None
    return f"{base}/u/{t}" if base and t else None


def other_email(conn, company_id, account):
    """A named person at the company this account may still write to (shared inboxes only as a last resort)."""
    rows = conn.execute("SELECT email FROM master_emails WHERE company_id=? AND status!='invalid' "
                        "ORDER BY status='valid' DESC, id", (company_id,)).fetchall() if company_id else []
    ok = [r["email"] for r in rows if not db.is_suppressed(conn, r["email"], account)]
    return next((e for e in ok if not is_role(e)), None) or (ok[0] if ok else None)


def unsubscribe(conn, lead, how):
    """Stop this account's emails to the address (and, for a shared inbox, the company's other shared inboxes).
    The lead it came from stops; the account's other campaigns move to a named person or stop. Returns leads stopped."""
    account = db.account_of(conn, lead)
    db.suppress(conn, lead["email"], f"unsubscribed ({how})", account_id=account,
                company_id=lead["company_id"] if is_role(lead["email"]) else None, campaign_id=lead["campaign_id"])
    camps = [r["id"] for r in conn.execute("SELECT id FROM campaigns WHERE account_id=?", (account,))]
    rows = conn.execute(
        f"SELECT * FROM leads WHERE (id=? OR (company_id IS NOT NULL AND company_id=?) OR (email IS NOT NULL AND lower(email)=?)) "
        f"AND (campaign_id IS NULL OR campaign_id IN ({','.join('?' * len(camps)) or 'NULL'}))",
        (lead["id"], lead["company_id"], (lead["email"] or "").lower(), *camps)).fetchall()
    n = 0
    for row in rows:
        if row["status"] in ("won", "unsubscribed"):
            continue
        if row["id"] != lead["id"]:
            if not db.is_suppressed(conn, row["email"], account):
                continue                                   # already writing to someone who didn't opt out
            other = other_email(conn, row["company_id"], account)
            if other:
                db.cancel_pending(conn, row["id"])
                change = {"email": other}
                if row["status"] == "in_sequence":
                    change.update(status="ready", seq_step=0)
                db.update_lead(conn, row["id"], **change)
                db.log_event(conn, row["id"], "contact_changed", f"{row['email']} opted out; writing to {other}")
                continue
        db.cancel_pending(conn, row["id"])
        db.set_status(conn, row["id"], "unsubscribed", f"opted out ({how}) from campaign #{lead['campaign_id']}")
        n += 1
    return n
