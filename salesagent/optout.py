"""Unsubscribe: a person who opts out stops getting emails from that sender (one account), for every campaign
of that account and every address of their company. Other AdxLead accounts are not affected - each account's
campaigns are its own (the master database never stores who unsubscribed).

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


def unsubscribe(conn, lead, how):
    """Stop this account's emails to the lead's address and company, in every campaign. Returns leads stopped."""
    account = db.account_of(conn, lead)
    db.suppress(conn, lead["email"], f"unsubscribed ({how})", account_id=account,
                company_id=lead["company_id"], campaign_id=lead["campaign_id"])
    camps = [r["id"] for r in conn.execute("SELECT id FROM campaigns WHERE account_id=?", (account,))]
    rows = conn.execute(
        f"SELECT * FROM leads WHERE (id=? OR (company_id IS NOT NULL AND company_id=?) OR (email IS NOT NULL AND lower(email)=?)) "
        f"AND (campaign_id IS NULL OR campaign_id IN ({','.join('?' * len(camps)) or 'NULL'}))",
        (lead["id"], lead["company_id"], (lead["email"] or "").lower(), *camps)).fetchall()
    n = 0
    for row in rows:
        db.cancel_pending(conn, row["id"])
        if row["status"] not in ("won", "unsubscribed"):
            db.set_status(conn, row["id"], "unsubscribed", f"opted out ({how}) from campaign #{lead['campaign_id']}")
            n += 1
    return n
