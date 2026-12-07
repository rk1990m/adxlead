"""Calendly as a campaign's calendar: the Call Prep Brief, the 1-hour reminder and the no-show follow-up work for
Calendly meetings the same way they work for AdxLead's own booking page.

Per campaign (Interested leads panel, "Calls are booked on"): AdxLead calendar (default) or Calendly. The account
connects Calendly once with a personal access token (Calendly: Integrations > API & Webhooks > Personal access token),
saved encrypted. Every `work` run (15 min) reads the user's scheduled events for the next 30 days (and the last day),
matches each invitee's email to a lead of a campaign set to Calendly, and keeps a `bookings` row (source 'calendly',
external_id = the event URI). Cancelled in Calendly = cancelled here. Calendly reminds the invitee itself, so AdxLead
only sends the user's 1-hour reminder (with the brief) and asks after the call whether it happened.

Only https://api.calendly.com is called. Free Calendly plans allow 50 API calls a minute: a run makes 2-4 list calls
plus one invitee call per new meeting (at most MAX_NEW).
"""
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone

from . import campaigns, db, net
from .config import env
from .schedule import iso

log = logging.getLogger(__name__)

API = "https://api.calendly.com"
AHEAD = timedelta(days=30)
BEHIND = timedelta(days=1)
MAX_NEW = 30


class CalendlyError(Exception):
    """A clear, user-facing reason."""


def _val(conn, name):
    from . import settings_store as ss
    return ss.get_env_value(conn, name) or (env(name) if not db.is_tenant(conn) else "")


def _save(conn, name, value):
    from . import crypto
    db.set_setting(conn, f"env:{name}", crypto.encrypt(value))


def connected(conn):
    return bool(_val(conn, "CALENDLY_TOKEN") and db.get_setting(conn, "calendly_user"))


def _call(token, path, params=None, http=None):
    r = (http or net.session).request("GET", API + path, params=params, headers={"Authorization": f"Bearer {token}"}, timeout=20)
    if r.status_code == 401:
        raise CalendlyError("The Calendly token is wrong or was revoked - reconnect in Settings, Integrations.")
    if r.status_code == 403:
        raise CalendlyError("Calendly refused - the token needs to read scheduled events.")
    if r.status_code == 429:
        raise CalendlyError("Calendly asked us to slow down - trying again on the next run.")
    if r.status_code != 200:
        raise CalendlyError(f"Calendly answered {r.status_code}.")
    return r.json()


def connect(conn, token, http=None):
    token = (token or "").strip()
    if len(token) < 20 or " " in token:
        raise CalendlyError("Paste a Calendly personal access token (Integrations > API & Webhooks).")
    me = (_call(token, "/users/me", http=http).get("resource") or {})
    if not me.get("uri"):
        raise CalendlyError("Calendly didn't return your user - try a new token.")
    _save(conn, "CALENDLY_TOKEN", token)
    db.set_setting(conn, "calendly_user", json.dumps({"uri": me["uri"], "name": me.get("name") or "",
                                                       "email": me.get("email") or "", "url": me.get("scheduling_url") or ""}))
    db.set_setting(conn, "calendly_error", "")
    return status(conn)


def disconnect(conn):
    _save(conn, "CALENDLY_TOKEN", "")
    db.set_setting(conn, "calendly_user", "")
    return status(conn)


def status(conn):
    try:
        user = json.loads(db.get_setting(conn, "calendly_user") or "{}")
    except ValueError:
        user = {}
    used = [c["name"] for c in campaigns.all_campaigns(conn) if _uses(c)]
    return {"connected": connected(conn), "name": user.get("name", ""), "email": user.get("email", ""),
            "scheduling_url": user.get("url", ""), "last_sync": db.get_setting(conn, "last_run:calendly"),
            "error": db.get_setting(conn, "calendly_error") or None, "campaigns": used}


def _uses(camp):
    try:
        return (json.loads(camp["settings"] or "{}").get("interest") or {}).get("calendar") == "calendly"
    except ValueError:
        return False


def _ts(v):
    return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(timezone.utc)


def _z(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000Z")


def _events(token, user, status_, now, http=None):
    out, params = [], {"user": user, "status": status_, "count": 100, "sort": "start_time:asc",
                       "min_start_time": _z(now - BEHIND), "max_start_time": _z(now + AHEAD)}
    for _ in range(5):
        res = _call(token, "/scheduled_events", params, http)
        out += res.get("collection") or []
        nxt = (res.get("pagination") or {}).get("next_page_token")
        if not nxt:
            break
        params = {**params, "page_token": nxt}
    return out


def _lead_for(conn, email, camp_ids):
    if not email or not camp_ids:
        return None
    qs = ",".join("?" * len(camp_ids))
    return conn.execute(f"SELECT * FROM leads WHERE lower(email)=? AND campaign_id IN ({qs}) ORDER BY updated_at DESC LIMIT 1",
                        (email.lower(), *camp_ids)).fetchone()


def sync(conn, cfg, http=None, now=None):
    """Calendly meetings -> bookings for campaigns that use Calendly. Returns {new, moved, cancelled}."""
    now = now or datetime.now(timezone.utc)
    camp_ids = [c["id"] for c in campaigns.all_campaigns(conn) if _uses(c)]
    if not camp_ids or not connected(conn):
        return {}
    token = _val(conn, "CALENDLY_TOKEN")
    user = json.loads(db.get_setting(conn, "calendly_user") or "{}").get("uri")
    out = {"new": 0, "moved": 0, "cancelled": 0}
    try:
        active = _events(token, user, "active", now, http)
        for ev in active:
            row = conn.execute("SELECT * FROM bookings WHERE source='calendly' AND external_id=?", (ev.get("uri"),)).fetchone()
            start, end = iso(_ts(ev["start_time"])), iso(_ts(ev["end_time"]))
            if row:
                if row["status"] == "booked" and (row["start_at"] != start or row["end_at"] != end):
                    conn.execute("UPDATE bookings SET start_at=?, end_at=?, reminded_owner_at=NULL, outcome_asked_at=NULL, "
                                 "updated_at=? WHERE id=?", (start, end, db.now(), row["id"]))
                    out["moved"] += 1
                continue
            if out["new"] >= MAX_NEW:
                continue
            uuid = str(ev.get("uri", "")).rstrip("/").rpartition("/")[2]
            invitees = (_call(token, f"/scheduled_events/{uuid}/invitees", {"count": 10}, http).get("collection") or [])
            for inv in invitees:
                lead = _lead_for(conn, inv.get("email"), camp_ids)
                if lead is None:
                    continue
                note = f"Booked on Calendly: {str(ev.get('name') or 'meeting')[:120]}"
                conn.execute("INSERT INTO bookings (lead_id, campaign_id, token, status, start_at, end_at, lead_tz, note, "
                             "reminded_lead_at, source, external_id, created_at, updated_at) "
                             "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (lead["id"], lead["campaign_id"], secrets.token_urlsafe(18), "booked", start, end,
                              str(inv.get("timezone") or "")[:64] or None, note, iso(now), "calendly", ev.get("uri"),
                              db.now(), db.now()))
                conn.commit()
                db.log_event(conn, lead["id"], "call_booked", "Calendly")
                if lead["status"] in ("new", "audited", "ready", "in_sequence", "replied", "interested", "nurture"):
                    db.set_status(conn, lead["id"], "meeting_booked", "booked on Calendly")
                out["new"] += 1
                break
        for ev in _events(token, user, "canceled", now, http):
            row = conn.execute("SELECT * FROM bookings WHERE source='calendly' AND external_id=? AND status='booked'",
                               (ev.get("uri"),)).fetchone()
            if row:
                conn.execute("UPDATE bookings SET status='cancelled', cancelled_by='lead', updated_at=? WHERE id=?",
                             (db.now(), row["id"]))
                lead = db.get_lead(conn, row["lead_id"])
                if lead and lead["status"] == "meeting_booked":
                    db.set_status(conn, lead["id"], "interested", "call cancelled on Calendly")
                db.log_event(conn, row["lead_id"], "call_cancelled", "Calendly")
                out["cancelled"] += 1
        conn.commit()
        db.set_setting(conn, "calendly_error", "")
    except CalendlyError as exc:
        db.set_setting(conn, "calendly_error", str(exc)[:300])
        log.warning("calendly: %s", exc)
    db.set_setting(conn, "last_run:calendly", db.now())
    return out
