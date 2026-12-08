"""AdxLead Bulk: the customer's subscribers from their connected CRM (HubSpot, Pipedrive or Zoho CRM).

Only people the CRM records as agreeing to marketing email come in (`crm.<Client>.subscribers`):
- HubSpot: marketing contacts (hs_marketable_status) who have not opted out of email -> active at once
- Pipedrive: marketing status "subscribed" (Pipedrive Campaigns) -> active at once
- Zoho CRM: no common consent field, so everyone not on Email Opt Out goes in as pending and gets the confirmation
  email first (double opt-in, subscribe.send_confirmations)
Anyone marked opted out in the CRM is unsubscribed here too (and suppressed); anyone who unsubscribes from an AdxLead
newsletter is marked opted out in the CRM (`push_optout`). An earlier AdxLead opt-out or bounce always wins: such
addresses never come back from a sync. The sync runs once a day from `work` (`daily`), or now from the Bulk page.
Turning it on needs the customer's confirmation, stored with the consent text of each contact. Setting `news_crm`.
"""
import json
import logging
import re
from datetime import datetime, timedelta, timezone

from . import crm, db

log = logging.getLogger(__name__)

SETTING = "news_crm"
EVERY = timedelta(hours=24)
MAX_CONTACTS = 20000
EMAIL_RE = re.compile(r"^[a-z0-9._%+'-]{1,64}@[a-z0-9.-]{1,253}\.[a-z]{2,24}$")
LABELS = {"hubspot": "HubSpot", "pipedrive": "Pipedrive", "zoho": "Zoho CRM"}
WHO = {"hubspot": "marketing contacts who have not opted out of email",
       "pipedrive": "people whose marketing status is Subscribed",
       "zoho": "contacts not on Email Opt Out; each gets a confirmation email first"}


class CrmListError(Exception):
    """A clear, user-facing reason."""


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def settings(conn):
    try:
        s = json.loads(db.get_setting(conn, SETTING) or "{}")
    except ValueError:
        s = {}
    return s if isinstance(s, dict) else {}


def _save(conn, s):
    db.set_setting(conn, SETTING, json.dumps(s))


def _provider(conn):
    p = crm.provider(conn)
    return p if p in LABELS and crm.connected(conn) else None


def overview(conn):
    s, p = settings(conn), _provider(conn)
    return {"provider": p, "label": LABELS.get(p), "who": WHO.get(p), "on": bool(s.get("on")) and bool(p),
            "last_run": s.get("last_run"), "last": s.get("last") or None, "error": s.get("error")}


def turn_on(conn, confirm):
    p = _provider(conn)
    if not p:
        raise CrmListError("Connect HubSpot, Pipedrive or Zoho CRM first (Settings, CRM).")
    if confirm is not True:
        raise CrmListError("Confirm that these people agreed to get your emails.")
    s = settings(conn)
    s.update(on=True, provider=p, confirmed_at=_iso(_now()), error=None)
    _save(conn, s)


def turn_off(conn):
    s = settings(conn)
    s["on"] = False
    _save(conn, s)


def sync(conn, client=None, now=None):
    """One sync. Returns counts {added, pending, unsubscribed, skipped, seen}."""
    from . import subscribe
    n = now or _now()
    p = _provider(conn)
    s = settings(conn)
    if not s.get("on") or not p:
        raise CrmListError("CRM contacts are switched off.")
    cl = client or crm.client(conn)
    acct = db.account_id_of(conn)
    label = LABELS[p]
    out = {"added": 0, "pending": 0, "unsubscribed": 0, "skipped": 0, "seen": 0}
    try:
        for email, name, company, verdict in cl.subscribers(MAX_CONTACTS):
            out["seen"] += 1
            email = (email or "").strip().lower()
            if not EMAIL_RE.match(email):
                out["skipped"] += 1
                continue
            row = conn.execute("SELECT * FROM news_contacts WHERE account_id=? AND email=?", (acct, email)).fetchone()
            if verdict == "no":
                if row and row["status"] in ("active", "pending"):
                    conn.execute("UPDATE news_contacts SET status='unsubscribed' WHERE id=?", (row["id"],))
                    db.suppress(conn, email, f"opted out in {label}", acct)
                    out["unsubscribed"] += 1
                continue
            if verdict not in ("yes", "ask"):
                continue
            if row is not None or db.is_suppressed(conn, email, acct):
                out["skipped"] += row is None              # already on the list, or opted out / bounced before
                continue
            status = "active" if verdict == "yes" else "pending"
            consent = (f"{label}: marketing contact, not opted out of email (synced {n.date().isoformat()})" if p == "hubspot" else
                       f"{label}: marketing status Subscribed (synced {n.date().isoformat()})" if p == "pipedrive" else
                       f"{label}: not on Email Opt Out; asked to confirm by email (synced {n.date().isoformat()})")
            conn.execute("INSERT INTO news_contacts (account_id, email, name, company, consent, source, status, created_at, confirmed_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?)", (acct, email, (name or "")[:80], (company or "")[:120], consent[:300], "crm",
                                                       status, _iso(n), _iso(n) if status == "active" else None))
            out["added" if status == "active" else "pending"] += 1
        conn.commit()
        if out["pending"]:
            subscribe.link(conn)                 # confirmation links need the account's sign-up link token
        s.update(last_run=_iso(n), last=out, error=None)
    except crm.CRMError as exc:
        conn.commit()
        s.update(last_run=_iso(n), error=str(exc)[:300])
        _save(conn, s)
        raise CrmListError(str(exc)) from exc
    _save(conn, s)
    return out


def daily(conn, now=None):
    """From `work`: sync once a day when switched on. Never raises."""
    s = settings(conn)
    if not s.get("on") or not _provider(conn):
        return None
    try:
        last = datetime.fromisoformat(s["last_run"]) if s.get("last_run") else None
    except ValueError:
        last = None
    if last and (now or _now()) - last < EVERY:
        return None
    try:
        return sync(conn, now=now)
    except Exception as exc:
        log.warning("CRM contacts sync failed: %s", exc)
        return None


def push_optout(conn, email):
    """Someone left an AdxLead newsletter: mark them opted out in the connected CRM. Best effort."""
    if not email or not _provider(conn) or not settings(conn).get("on"):
        return False
    try:
        cl = crm.client(conn)
        if cl is not None and hasattr(cl, "unsubscribe"):
            cl.unsubscribe(email)
            return True
    except Exception as exc:
        log.warning("CRM opt-out not written: %s", exc)
    return False
