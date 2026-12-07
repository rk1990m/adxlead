"""Pipeline words per campaign (a dentist says Patient / Appointment / Booked) and why deals are lost.

Campaign setting `words` = {lead, interested, meeting_booked, won} (presets or the user's own, max 30 characters).
Only labels change; statuses in the database stay the same, so reports and agents work for every business.
Loss reasons are kept on the lead (`leads.lost_reason`) and its open deal (`deals.lost_reason`); the Win/Loss report
counts them. Reasons set by AdxLead itself: no_reply (sequence or proposal ran out), not_interested (their reply),
crm (closed in the user's CRM).
"""
from datetime import datetime, timedelta, timezone

KEYS = ("lead", "interested", "meeting_booked", "won")
DEFAULT = {"lead": "Lead", "interested": "Interested", "meeting_booked": "Meeting booked", "won": "Won"}
PRESETS = {
    "default": DEFAULT,
    "clinic": {"lead": "Patient", "interested": "Enquiry", "meeting_booked": "Appointment", "won": "Booked"},
    "agency": {"lead": "Prospect", "interested": "Interested", "meeting_booked": "Discovery call", "won": "Client"},
    "real_estate": {"lead": "Buyer", "interested": "Enquiry", "meeting_booked": "Viewing", "won": "Closed"},
    "ecommerce": {"lead": "Customer", "interested": "Interested", "meeting_booked": "Demo", "won": "Paid"},
}
REASONS = {"price": "Price", "timing": "Timing", "competitor": "Chose a competitor", "no_budget": "No budget",
           "no_reply": "Stopped replying", "not_fit": "Not a fit", "not_interested": "Not interested",
           "crm": "Closed in your CRM", "other": "Other"}


def clean(data):
    """What the app saves in a campaign's `words`."""
    d = data if isinstance(data, dict) else {}
    out = {}
    for k in KEYS:
        v = " ".join(str(d.get(k) or "").split())[:30]
        if v and v != DEFAULT[k]:
            out[k] = v
    return out


def labels(saved):
    return {**DEFAULT, **(saved or {})}


def stage_labels(saved):
    """Pipeline column labels for one campaign (stage id -> label)."""
    w = labels(saved)
    return {"interested": w["interested"], "meeting_booked": w["meeting_booked"], "won": w["won"]}


def reason(value):
    v = str(value or "").strip().lower()
    return v if v in REASONS else None


def win_loss(conn, days=90, campaign_id=0, now=None):
    """Won vs lost in the last `days`, with the reasons, overall and per source."""
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=days)).isoformat()
    rows = conn.execute("SELECT l.status, l.lost_reason, l.source FROM leads l WHERE l.status IN ('won','lost') "
                        "AND l.updated_at >= ? AND (? = 0 OR l.campaign_id = ?)", (since, campaign_id, campaign_id)).fetchall()
    won = sum(r["status"] == "won" for r in rows)
    lost = [r for r in rows if r["status"] == "lost"]
    reasons, sources = {}, {}
    for r in lost:
        key = r["lost_reason"] or "unknown"
        reasons[key] = reasons.get(key, 0) + 1
    for r in rows:
        s = sources.setdefault(r["source"] or "other", {"won": 0, "lost": 0})
        s[r["status"]] += 1
    return {"days": days, "won": won, "lost": len(lost), "win_rate": round(100 * won / (won + len(lost))) if rows else None,
            "reasons": [{"id": k, "label": REASONS.get(k, "Not given"), "count": n}
                        for k, n in sorted(reasons.items(), key=lambda x: -x[1])],
            "sources": sources}
