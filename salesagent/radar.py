"""Radar: conversations going cold, most urgent first (Today page).

1. they wrote and we haven't answered for 24+ hours (a draft waiting for approval counts as not answered)
2. they opened the proposal twice or more and haven't written since it was sent
3. interested / call booked, but nothing either way for 5+ days
Closed leads (won, lost, unsubscribed, bounced, disqualified) never show.
"""
from datetime import datetime, timedelta, timezone

from .schedule import parse

CLOSED = ("won", "lost", "unsubscribed", "bounced", "disqualified", "skipped")
ORDER = {"unanswered": 0, "proposal_viewed": 1, "quiet": 2}
WHY = {"unanswered": "They wrote and haven't had an answer", "proposal_viewed": "Opened the proposal {views} times, no reply",
       "quiet": "Interested, but quiet for {days} days"}


def items(conn, now=None, limit=30):
    now = now or datetime.now(timezone.utc)
    rows = conn.execute(f"""
        SELECT l.id, l.company, l.contact_name, l.status, l.campaign_id,
               (SELECT MAX(created_at) FROM messages WHERE lead_id=l.id AND kind='inbound') AS last_in,
               (SELECT MAX(COALESCE(sent_at, created_at)) FROM messages WHERE lead_id=l.id AND kind!='inbound' AND status='sent') AS last_out,
               (SELECT COUNT(*) FROM messages WHERE lead_id=l.id AND kind!='inbound' AND status IN ('escalated','draft')) AS waiting,
               (SELECT MAX(views) FROM deals WHERE lead_id=l.id AND status='sent') AS views,
               (SELECT MAX(sent_at) FROM deals WHERE lead_id=l.id AND status='sent') AS proposal_at
        FROM leads l WHERE l.status NOT IN ({','.join('?' * len(CLOSED))})
          AND EXISTS (SELECT 1 FROM messages WHERE lead_id=l.id AND kind='inbound')""", CLOSED).fetchall()
    out = []
    for r in rows:
        last_in = parse(r["last_in"]) if r["last_in"] else None
        last_out = parse(r["last_out"]) if r["last_out"] else None
        item = None
        if last_in and (not last_out or last_in > last_out) and now - last_in >= timedelta(hours=24):
            hours = int((now - last_in).total_seconds() // 3600)
            item = ("unanswered", hours, {"waiting": bool(r["waiting"])})
        elif r["status"] == "proposal_sent" and (r["views"] or 0) >= 2 and r["proposal_at"] and \
                (not last_in or last_in < parse(r["proposal_at"])):
            item = ("proposal_viewed", int((now - parse(r["proposal_at"])).total_seconds() // 3600), {"views": r["views"]})
        elif r["status"] in ("interested", "meeting_booked", "replied"):
            last = max(t for t in (last_in, last_out) if t)
            if now - last >= timedelta(days=5):
                item = ("quiet", int((now - last).total_seconds() // 3600), {})
        if item:
            kind, hours, extra = item
            why = WHY[kind].format(views=extra.get("views"), days=hours // 24)
            if extra.get("waiting"):
                why += " (your reply is waiting for approval)"
            out.append({"lead_id": r["id"], "company": r["company"], "contact": r["contact_name"], "status": r["status"],
                        "kind": kind, "why": why, "hours": hours, "campaign_id": r["campaign_id"]})
    out.sort(key=lambda x: (ORDER[x["kind"]], -x["hours"]))
    return out[:limit]
