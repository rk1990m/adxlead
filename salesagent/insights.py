"""What is working, from an account's own results:

- `attribution`: replies, meetings and won deals per lead source (Google Maps, hiring signal, funding news, people who
  contacted you first...), so the user puts more effort where meetings come from.
- `icp`: the business types and cities of the clients the account won (or, until it has a few wins, the leads who said
  they were interested), with the ones its active campaigns don't target yet.
- `weekly`: a short weekly summary for the account owner (sent from `work` once a week, `weekly_due`).

Only the account's own data is read; nothing here crosses accounts. Small numbers are labelled as small rather than
turned into confident advice.
"""
import json
import logging
from datetime import datetime, timedelta, timezone

from . import campaigns
from .schedule import iso

log = logging.getLogger(__name__)

SOURCE_LABELS = {
    "maps": "Google Maps and directories",
    "hiring": "Hiring signal (job posts)",
    "funding": "Funding news",
    "agency_reviews": "Agency review sites",
    "inbound": "Contacted you first",
    "email": "Contacted you first",
    "import": "Your own list",
    "manual": "Your own list",
}
MIN_TO_COMPARE = 20          # emailed leads a source needs before it can be called the best
MIN_WINS = 3                 # below this many won clients, the ICP uses interested replies instead
WEEKLY_EVERY = timedelta(days=7)


def label(source):
    return SOURCE_LABELS.get((source or "").lower(), (source or "Other").replace("_", " ").capitalize())


def _pct(a, b):
    return round(100 * a / b) if b else None


def attribution(conn, days=90, now=None):
    """Per source label: found, emailed, replied, interested, meetings, won, with rates. `best` = the source with the
    most meetings (then replies) per emailed lead among sources with enough emails to compare."""
    now = now or datetime.now(timezone.utc)
    since = iso(now - timedelta(days=days))
    q = lambda sql: {r[0]: r[1] for r in conn.execute(sql, (since,))}
    found = q("SELECT source, COUNT(*) FROM leads WHERE created_at >= ? GROUP BY source")
    emailed = q("SELECT l.source, COUNT(DISTINCT m.lead_id) FROM messages m JOIN leads l ON l.id=m.lead_id "
                "WHERE m.kind='first' AND m.status='sent' AND m.sent_at >= ? GROUP BY l.source")
    replied = q("SELECT l.source, COUNT(DISTINCT m.lead_id) FROM messages m JOIN leads l ON l.id=m.lead_id "
                "WHERE m.kind='inbound' AND m.created_at >= ? GROUP BY l.source")
    interested = q("SELECT l.source, COUNT(DISTINCT m.lead_id) FROM messages m JOIN leads l ON l.id=m.lead_id "
                   "WHERE m.kind='inbound' AND m.category='interested' AND m.created_at >= ? GROUP BY l.source")
    meetings = q("SELECT l.source, COUNT(DISTINCT e.lead_id) FROM events e JOIN leads l ON l.id=e.lead_id "
                 "WHERE e.type='status:meeting_booked' AND e.created_at >= ? GROUP BY l.source")
    won = q("SELECT l.source, COUNT(DISTINCT e.lead_id) FROM events e JOIN leads l ON l.id=e.lead_id "
            "WHERE e.type='status:won' AND e.created_at >= ? GROUP BY l.source")
    groups = {}
    for src in set(found) | set(emailed) | set(replied) | set(meetings) | set(won):
        g = groups.setdefault(label(src), {"source": label(src), "found": 0, "emailed": 0, "replied": 0,
                                           "interested": 0, "meetings": 0, "won": 0})
        for key, d in (("found", found), ("emailed", emailed), ("replied", replied), ("interested", interested),
                       ("meetings", meetings), ("won", won)):
            g[key] += d.get(src, 0)
    rows = []
    for g in groups.values():
        base = g["emailed"] or g["found"]          # "contacted you first" leads are never emailed first
        g["reply_rate"] = _pct(g["replied"], base)
        g["meeting_rate"] = _pct(g["meetings"], base)
        g["enough"] = base >= MIN_TO_COMPARE
        rows.append(g)
    rows.sort(key=lambda g: (-g["won"], -g["meetings"], -g["replied"], -g["found"]))
    ranked = [g for g in rows if g["enough"]]
    best = None
    if len(ranked) >= 2 and ranked[0]:
        top = max(ranked, key=lambda g: ((g["meeting_rate"] or 0), (g["reply_rate"] or 0)))
        if (top["meeting_rate"] or 0) > 0 or (top["reply_rate"] or 0) > 0:
            best = top["source"]
    note = None
    if not ranked:
        note = f"Too early to compare: a source needs at least {MIN_TO_COMPARE} emailed leads."
    elif len(ranked) < 2:
        note = "Only one source has enough emails so far, so there is nothing to compare it with yet."
    return {"days": days, "rows": rows, "best": best, "note": note}


def _won_leads(conn):
    return conn.execute("SELECT DISTINCT l.id, l.niche, l.city, l.source FROM leads l JOIN events e ON e.lead_id=l.id "
                        "WHERE e.type='status:won'").fetchall()


def _interested_leads(conn):
    return conn.execute("SELECT DISTINCT l.id, l.niche, l.city, l.source FROM leads l JOIN messages m ON m.lead_id=l.id "
                        "WHERE m.kind='inbound' AND m.category='interested'").fetchall()


def _norm(v):
    return " ".join(str(v or "").strip().lower().split())


def _targets(conn, cfg):
    """Business types and cities the account's active campaigns already search for."""
    niches, cities = set(), set()
    for camp in campaigns.all_campaigns(conn):
        if camp["status"] != "active":
            continue
        try:
            c = campaigns.merged(cfg or {}, camp)
        except Exception:
            continue
        h = c.get("hunter", {})
        niches |= {_norm(x) for x in (h.get("maps", {}).get("niches") or [])}
        niches |= {_norm(x) for x in (h.get("job_boards", {}).get("search_terms") or [])}
        cities |= {_norm(x) for x in (h.get("maps", {}).get("cities") or [])}
    return niches, cities


def icp(conn, cfg=None, top=6):
    """The kinds of business that buy (or, with fewer than MIN_WINS clients, that say they are interested)."""
    winners = _won_leads(conn)
    basis = "won"
    if len(winners) < MIN_WINS:
        basis = "interested"
        winners = _interested_leads(conn)
    if not winners:
        return {"basis": None, "count": 0, "niches": [], "cities": [], "sources": [],
                "note": "No interested replies or won clients yet. This fills in as people answer."}
    niches_t, cities_t = _targets(conn, cfg)

    def tally(field, targeted):
        counts, names = {}, {}
        for w in winners:
            key = _norm(w[field])
            if not key:
                continue
            counts[key] = counts.get(key, 0) + 1
            names.setdefault(key, str(w[field]).strip())
        total = {}
        for key in counts:
            total[key] = conn.execute(f"SELECT COUNT(*) FROM leads WHERE lower(trim({field}))=?", (key,)).fetchone()[0]
        out = [{"name": names[k], "count": n, "of": total.get(k) or n, "rate": _pct(n, total.get(k) or n),
                "targeted": any(k == t or k in t or t in k for t in targeted) if targeted else False}
               for k, n in counts.items()]
        out.sort(key=lambda x: (-x["count"], -(x["rate"] or 0)))
        return out[:top]

    src = {}
    for w in winners:
        src[label(w["source"])] = src.get(label(w["source"]), 0) + 1
    note = None
    if basis == "interested":
        note = (f"Based on {len(winners)} lead{'s' if len(winners) != 1 else ''} who said they were interested. "
                f"After {MIN_WINS} won clients this switches to the clients who paid.")
    return {"basis": basis, "count": len(winners), "niches": tally("niche", niches_t), "cities": tally("city", cities_t),
            "sources": sorted(({"source": k, "count": v} for k, v in src.items()), key=lambda x: -x["count"]),
            "note": note}


# ---------------------------------------------------------------- weekly email

def weekly(conn, cfg=None, now=None):
    """Plain-text summary of the last 7 days for the account owner."""
    now = now or datetime.now(timezone.utc)
    since = iso(now - timedelta(days=7))
    one = lambda sql, *a: conn.execute(sql, (since, *a)).fetchone()[0] or 0
    found = one("SELECT COUNT(*) FROM leads WHERE created_at >= ?")
    emailed = one("SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='first' AND status='sent' AND sent_at >= ?")
    replied = one("SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='inbound' AND created_at >= ?")
    interested = one("SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='inbound' AND category='interested' AND created_at >= ?")
    meetings = one("SELECT COUNT(DISTINCT lead_id) FROM events WHERE type='status:meeting_booked' AND created_at >= ?")
    won = one("SELECT COUNT(DISTINCT lead_id) FROM events WHERE type='status:won' AND created_at >= ?")
    waiting = conn.execute("SELECT COUNT(*) FROM messages WHERE status IN ('draft','escalated')").fetchone()[0]
    a = attribution(conn, days=30, now=now)
    i = icp(conn, cfg)
    lines = ["Your week in AdxLead (last 7 days)", "",
             f"- New leads found: {found}",
             f"- Leads emailed for the first time: {emailed}",
             f"- Replies: {replied} (interested: {interested})",
             f"- Meetings booked: {meetings}",
             f"- Won: {won}", ""]
    if waiting:
        lines += [f"Waiting for you: {waiting} email{'s' if waiting != 1 else ''} to approve or answer.", ""]
    if a["best"]:
        b = next(r for r in a["rows"] if r["source"] == a["best"])
        lines += [f"Working best (last 30 days): {b['source']}, {b['reply_rate'] or 0}% replied, "
                  f"{b['meetings']} meeting{'s' if b['meetings'] != 1 else ''}.", ""]
    elif a["note"]:
        lines += [a["note"], ""]
    if i["niches"]:
        what = "clients who paid" if i["basis"] == "won" else "leads who said they were interested"
        top = ", ".join(n["name"] for n in i["niches"][:3])
        lines.append(f"Your {what} are mostly: {top}.")
        new = [n["name"] for n in i["niches"] if not n["targeted"]][:2]
        if new:
            lines.append("Not in any active campaign yet: " + ", ".join(new) + ". Consider adding them.")
        lines.append("")
    if not any((found, emailed, replied, meetings, won)):
        lines += ["Nothing happened this week. Check that a campaign is active and its mailboxes can send.", ""]
    lines.append("Full numbers: Reports in your AdxLead dashboard.")
    return "\n".join(lines)


def weekly_due(conn, now=None):
    from . import db
    now = now or datetime.now(timezone.utc)
    last = db.get_setting(conn, "weekly_report_at")
    if last:
        try:
            if now - datetime.fromisoformat(last) < WEEKLY_EVERY:
                return False
        except ValueError:
            pass
    return True


def send_weekly(conn, cfg=None, now=None, sender=None):
    """Send the weekly summary once a week (to the account's alert address and Slack, like other owner alerts).
    Returns True when sent. The setting `weekly_report` = 'off' turns it off."""
    from . import db, notify
    if (db.get_setting(conn, "weekly_report") or "on") == "off" or not weekly_due(conn, now):
        return False
    now = now or datetime.now(timezone.utc)
    db.set_setting(conn, "weekly_report_at", now.replace(microsecond=0).isoformat())
    if not conn.execute("SELECT 1 FROM leads LIMIT 1").fetchone():
        return False                      # nothing to report yet; the first week starts counting now
    body = weekly(conn, cfg, now)
    sent = (sender or notify.owner)("Your week in AdxLead", body, cfg)
    if sent:
        db.set_setting(conn, "weekly_report_sent_at", now.replace(microsecond=0).isoformat())
    return bool(sent)
