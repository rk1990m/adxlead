"""Bulk email: hand people who said yes to the user's own Mailchimp or Brevo list.

Cold emails go from the user's mailboxes, one by one (mailer.py). Newsletters to people who agreed go from a
bulk email service built for that. AdxLead never sends bulk email itself: it only adds contacts to the list the
user picked, and the user sends the newsletter in Mailchimp or Brevo.

Who is added - only leads who replied (an inbound message) or paid, never leads we only found:
- clients (deal won), when the user turns that on (BULK_SYNC_CLIENTS), and
- a lead the user adds by hand after confirming the person agreed to get emails.
Never: unsubscribed, bounced or erased addresses. When someone unsubscribes or is erased here, they are
unsubscribed / deleted in the bulk list too.

Only the fixed API hosts are called: <dc>.api.mailchimp.com (dc checked against a strict pattern) and
api.brevo.com. Keys are saved encrypted through settings_store.
"""
import hashlib
import logging
import re

from . import db, net
from .config import env

log = logging.getLogger(__name__)

PROVIDERS = ("mailchimp", "brevo")
LABEL = {"mailchimp": "Mailchimp", "brevo": "Brevo"}
BREVO = "https://api.brevo.com/v3"
TAG = "AdxLead"
_DC = re.compile(r"^[a-z]{2}[0-9]{1,3}$")


class BulkError(Exception):
    """A clear, user-facing reason the bulk email service refused or isn't set up."""


def provider():
    p = (env("BULK_PROVIDER") or "").strip().lower()
    return p if p in PROVIDERS else ""


def key(p=None):
    p = p or provider()
    return (env("MAILCHIMP_API_KEY") if p == "mailchimp" else env("BREVO_API_KEY") if p == "brevo" else "") or ""


_LIST = {"mailchimp": re.compile(r"^[A-Za-z0-9]{4,32}$"), "brevo": re.compile(r"^[0-9]{1,10}$")}


def list_id(p=None):
    """The chosen list id ('' unless it has the provider's id shape, so it is always safe in an API path)."""
    p = p or provider()
    v = ((env("MAILCHIMP_LIST_ID") if p == "mailchimp" else env("BREVO_LIST_ID") if p == "brevo" else "") or "").strip()
    return v if p in _LIST and _LIST[p].match(v) else ""


def sync_clients_on():
    return (env("BULK_SYNC_CLIENTS") or "").strip().lower() in ("1", "on", "yes", "true")


def ready():
    p = provider()
    return bool(p and key(p) and list_id(p))


def _mc_base(k):
    dc = k.rsplit("-", 1)[-1] if "-" in k else ""
    if not _DC.match(dc):
        raise BulkError("That doesn't look like a Mailchimp API key. It ends with the data center, e.g. ...-us21.")
    return f"https://{dc}.api.mailchimp.com/3.0"


def _mc(method, path, k, **kw):
    r = net.session.request(method, _mc_base(k) + path, auth=("adxlead", k), timeout=20, **kw)
    if r.status_code == 401:
        raise BulkError("Mailchimp refused the API key. Create a new one in Mailchimp: Profile, Extras, API keys.")
    return r


def _brevo(method, path, k, **kw):
    r = net.session.request(method, BREVO + path, headers={"api-key": k, "accept": "application/json"}, timeout=20, **kw)
    if r.status_code == 401:
        raise BulkError("Brevo refused the API key. Create a new one in Brevo: SMTP & API, API keys.")
    return r


def _fail(r, what):
    try:
        detail = r.json().get("detail") or r.json().get("message") or ""
    except ValueError:
        detail = ""
    raise BulkError(f"{what} failed ({r.status_code}). {detail}".strip())


def lists(p=None, k=None):
    """The user's lists (Mailchimp audiences / Brevo lists): [{id, name, count}]."""
    p = p or provider()
    k = k or key(p)
    if not p or not k:
        raise BulkError("Pick Mailchimp or Brevo and save its API key first.")
    if p == "mailchimp":
        r = _mc("GET", "/lists?count=100&fields=lists.id,lists.name,lists.stats.member_count", k)
        if not r.ok:
            _fail(r, "Reading your Mailchimp audiences")
        return [{"id": x["id"], "name": x["name"], "count": (x.get("stats") or {}).get("member_count", 0)} for x in r.json().get("lists", [])]
    r = _brevo("GET", "/contacts/lists?limit=50&offset=0", k)
    if not r.ok:
        _fail(r, "Reading your Brevo lists")
    return [{"id": str(x["id"]), "name": x["name"], "count": x.get("uniqueSubscribers", x.get("totalSubscribers", 0))} for x in r.json().get("lists", [])]


def _hash(email):
    return hashlib.md5(email.lower().encode()).hexdigest()


def _push(p, k, lid, email, first_name=""):
    if p == "mailchimp":
        h = _hash(email)
        body = {"email_address": email, "status_if_new": "subscribed"}   # never re-subscribes someone who left
        if first_name:
            body["merge_fields"] = {"FNAME": first_name}
        r = _mc("PUT", f"/lists/{lid}/members/{h}", k, json=body)
        if r.status_code == 400 and first_name:      # the audience has no FNAME field: add without it
            r = _mc("PUT", f"/lists/{lid}/members/{h}", k, json={"email_address": email, "status_if_new": "subscribed"})
        if not r.ok:
            _fail(r, "Adding to Mailchimp")
        _mc("POST", f"/lists/{lid}/members/{h}/tags", k, json={"tags": [{"name": TAG, "status": "active"}]})
        return
    body = {"email": email, "listIds": [int(lid)], "updateEnabled": True}
    if first_name:
        body["attributes"] = {"FIRSTNAME": first_name}
    r = _brevo("POST", "/contacts", k, json=body)
    if not r.ok:
        _fail(r, "Adding to Brevo")


def _first_name(lead):
    name = (lead["contact_name"] or "").strip() if "contact_name" in lead.keys() else ""
    return name.split()[0][:40] if name else ""


REPLIED = ("EXISTS (SELECT 1 FROM messages m WHERE m.lead_id=l.id AND m.kind='inbound') OR "
           "EXISTS (SELECT 1 FROM deals d WHERE d.lead_id=l.id AND d.status='paid')")


def replied(conn, lead):
    """Only people who wrote back (or paid) may join a bulk list - never leads we only found and cold-emailed."""
    return bool(conn.execute(f"SELECT 1 FROM leads l WHERE l.id=? AND ({REPLIED})", (lead["id"],)).fetchone())


def add_lead(conn, lead, reason):
    """Add one lead to the bulk list. reason: 'client' (deal won) or 'agreed' (the user confirmed consent)."""
    if not ready():
        raise BulkError("Set up Bulk email first: Settings, Bulk email.")
    email = (lead["email"] or "").strip().lower()
    if "@" not in email:
        raise BulkError("This lead has no email address.")
    from . import plans
    if plans.rules(conn, db.account_of(conn, lead)).get("bulk") is False:
        raise BulkError("Bulk email isn't part of the trial. Upgrade to add people to your Mailchimp or Brevo list.")
    if not replied(conn, lead):
        raise BulkError("Only leads who replied to you can join your bulk email list. Leads you found and haven't heard from can't.")
    account = db.account_of(conn, lead)
    if db.is_suppressed(conn, email, account):
        raise BulkError("This person unsubscribed or the address bounced, so they are never added.")
    p, k, lid = provider(), key(), list_id()
    try:
        _push(p, k, lid, email, _first_name(lead))
    except BulkError as exc:
        _record(conn, account, email, lead["id"], p, lid, reason, "failed", str(exc))
        raise
    except Exception as exc:     # network trouble
        _record(conn, account, email, lead["id"], p, lid, reason, "failed", "Couldn't reach the service")
        raise BulkError(f"Couldn't reach {LABEL[p]}. Try again in a minute.") from exc
    _record(conn, account, email, lead["id"], p, lid, reason, "added", None)
    db.log_event(conn, lead["id"], "bulk_added", f"{LABEL[p]} ({'client' if reason == 'client' else 'agreed'})")
    return True


def _record(conn, account, email, lead_id, p, lid, reason, status, error):
    conn.execute(
        "INSERT INTO bulk_contacts (account_id, email, lead_id, provider, list_id, reason, status, error, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(account_id, email, provider, list_id) DO UPDATE SET "
        "lead_id=excluded.lead_id, reason=excluded.reason, status=excluded.status, error=excluded.error, updated_at=excluded.updated_at",
        (account, email, lead_id, p, lid, reason, status, error, db.now(), db.now()))
    conn.commit()


def sync_clients(conn, force=False):
    """Add every won client who isn't on the list yet (automatically only when the user turned it on). Returns how many."""
    if not (ready() and (force or sync_clients_on())):
        return 0
    p, lid = provider(), list_id()
    rows = conn.execute(
        f"SELECT l.* FROM leads l WHERE l.status='won' AND ({REPLIED}) AND l.email IS NOT NULL AND l.email != '' AND NOT EXISTS ("
        "SELECT 1 FROM bulk_contacts b WHERE b.email=lower(l.email) AND b.provider=? AND b.list_id=? AND b.status IN ('added','removed'))",
        (p, lid)).fetchall()
    n = 0
    for lead in rows[:200]:
        try:
            add_lead(conn, lead, "client")
            n += 1
        except BulkError as exc:
            log.info("bulk: %s not added: %s", lead["email"], exc)
    return n


def remove(conn, email, erase=False):
    """Someone unsubscribed (or asked to be erased) here: unsubscribe them in the bulk list too, or delete them."""
    email = (email or "").strip().lower()
    rows = conn.execute("SELECT * FROM bulk_contacts WHERE email=? AND status='added'", (email,)).fetchall()
    for row in rows:
        p, lid, k = row["provider"], row["list_id"], key(row["provider"])
        try:
            if k and p == "mailchimp":
                h = _hash(email)
                if erase:
                    _mc("POST", f"/lists/{lid}/members/{h}/actions/delete-permanent", k)
                else:
                    _mc("PATCH", f"/lists/{lid}/members/{h}", k, json={"status": "unsubscribed"})
            elif k and p == "brevo":
                from urllib.parse import quote
                if erase:
                    _brevo("DELETE", f"/contacts/{quote(email, safe='')}", k)
                else:
                    _brevo("PUT", f"/contacts/{quote(email, safe='')}", k, json={"unlinkListIds": [int(lid)]})
        except Exception as exc:
            log.warning("bulk: couldn't remove %s from %s: %s", email, p, exc)
            continue
        if erase:
            conn.execute("DELETE FROM bulk_contacts WHERE id=?", (row["id"],))
        else:
            conn.execute("UPDATE bulk_contacts SET status='removed', updated_at=? WHERE id=?", (db.now(), row["id"]))
    conn.commit()
    return len(rows)


def status(conn):
    p, lid = provider(), list_id()
    one = lambda sql, *a: conn.execute(sql, a).fetchone()[0]
    return {
        "provider": p, "ready": ready(), "sync_clients": sync_clients_on(), "list_id": lid,
        "added": one("SELECT COUNT(*) FROM bulk_contacts WHERE status='added' AND provider=? AND list_id=?", p, lid),
        "removed": one("SELECT COUNT(*) FROM bulk_contacts WHERE status='removed' AND provider=? AND list_id=?", p, lid),
        "failed": one("SELECT COUNT(*) FROM bulk_contacts WHERE status='failed' AND provider=? AND list_id=?", p, lid),
        "waiting_clients": one(f"SELECT COUNT(*) FROM leads l WHERE l.status='won' AND ({REPLIED}) AND l.email IS NOT NULL AND l.email != '' AND NOT EXISTS ("
                               "SELECT 1 FROM bulk_contacts b WHERE b.email=lower(l.email) AND b.provider=? AND b.list_id=? AND b.status IN ('added','removed'))", p, lid),
        "recent": [dict(r) for r in conn.execute(
            "SELECT email, reason, status, error, updated_at FROM bulk_contacts ORDER BY updated_at DESC LIMIT 10").fetchall()],
    }
