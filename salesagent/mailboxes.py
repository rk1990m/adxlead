"""Mailboxes: every address that sends emails. #1 is the main mailbox from Settings; more can be added.

A campaign uses one or more mailboxes. Cold emails rotate across them within each mailbox's own daily limit
and warm-up; once a mailbox has written to a lead, every later email to that lead (follow-ups, replies,
proposal) comes from the same mailbox so the conversation stays in one thread.
"""
import json
import logging
from datetime import datetime, timezone

from . import crypto, db, deliverability, notify
from .config import env
from .schedule import parse

log = logging.getLogger(__name__)

ROLES = ("cold", "replies")   # cold: sends cold emails. replies: answers hot leads (replies, proposals, payments), never cold

FIELDS = ("label", "from_name", "from_email", "smtp_host", "smtp_port", "smtp_user", "smtp_password", "imap_host", "imap_port")


def ensure_main(conn):
    """Create mailbox #1 (the main one) and move mailboxes saved inside campaigns into the shared list."""
    row = conn.execute("SELECT id FROM mailboxes WHERE is_main=1").fetchone()
    main_id = row["id"] if row else conn.execute(
        "INSERT INTO mailboxes (is_main, label, status, created_at, updated_at) VALUES (1, 'Main mailbox', 'active', ?, ?)",
        (db.now(), db.now())).lastrowid
    for camp in conn.execute("SELECT id, name, mailbox, mailbox_ids FROM campaigns").fetchall():
        old = json.loads(camp["mailbox"] or "{}")
        if not old.get("smtp_host"):
            continue
        mid = conn.execute(
            "INSERT INTO mailboxes (is_main, label, from_name, from_email, smtp_host, smtp_port, smtp_user, smtp_password, imap_host, imap_port, "
            "status, created_at, updated_at) VALUES (0,?,?,?,?,?,?,?,?,?, 'active', ?, ?)",
            (f"{camp['name']} mailbox", old.get("from_name"), old.get("from_email"), old.get("smtp_host"), old.get("smtp_port"),
             old.get("smtp_user"), old.get("smtp_password"), old.get("imap_host"), old.get("imap_port"), db.now(), db.now())).lastrowid
        ids = json.loads(camp["mailbox_ids"] or "[]") + [mid]
        conn.execute("UPDATE campaigns SET mailbox_ids=?, mailbox='{}' WHERE id=?", (json.dumps(ids), camp["id"]))
    conn.commit()
    return main_id


def main_id(conn):
    row = conn.execute("SELECT id FROM mailboxes WHERE is_main=1").fetchone()
    return row["id"] if row else None


def get(conn, mid):
    return conn.execute("SELECT * FROM mailboxes WHERE id=?", (mid,)).fetchone() if mid else None


def all_mailboxes(conn):
    return conn.execute("SELECT * FROM mailboxes ORDER BY is_main DESC, id").fetchall()


def address(row):
    if row is None or row["is_main"]:
        return env("FROM_EMAIL") or env("SMTP_USER")
    return row["from_email"] or row["smtp_user"]


def creds(row, from_name=None):
    """Details for mailer.send / fetch_inbox. The main mailbox returns only a From-name override (or None)."""
    if row is None or row["is_main"]:
        return {"id": row["id"] if row else None, "own_server": False, "from_name": from_name} if from_name else None
    try:
        password = crypto.decrypt(row["smtp_password"] or "")
    except crypto.SecretUnreadable:
        log.warning("Mailbox %s: saved password can't be decrypted - re-enter it", row["id"])
        password = ""
    return {"id": row["id"], "own_server": True, "from_name": from_name or row["from_name"] or "",
            "from_email": row["from_email"] or row["smtp_user"], "smtp_host": row["smtp_host"], "smtp_port": row["smtp_port"] or "587",
            "smtp_user": row["smtp_user"], "smtp_password": password, "imap_host": row["imap_host"] or "", "imap_port": row["imap_port"] or "993"}


def role(row):
    try:
        r = row["role"]
    except (IndexError, KeyError):
        r = None
    return r if r in ROLES else "cold"


def is_cold(row):
    return row is not None and role(row) == "cold"


def reply_mailbox(conn):
    """The hot-leads mailbox set in Settings, Mailboxes (first active one with role 'replies'), or None."""
    for row in conn.execute("SELECT * FROM mailboxes WHERE role='replies' AND status='active' ORDER BY is_main DESC, id").fetchall():
        return row
    return None


def in_plan(conn, row):
    """False when this mailbox is over the account's plan limit: it then sends nothing (replies still get read)."""
    from . import plans
    if row is None:
        return True
    allowed = plans.mailbox_ids_in_plan(conn)
    return allowed is None or row["id"] in allowed


def reply_pool(conn, ids=None):
    """Hot leads mailboxes a campaign answers from: the ones it picked, else every active 'replies' mailbox.
    Mailboxes over the plan are left out."""
    if ids:
        rows = [r for r in (get(conn, int(i)) for i in ids) if r is not None and r["status"] == "active"]
    else:
        rows = conn.execute("SELECT * FROM mailboxes WHERE role='replies' AND status='active' ORDER BY is_main DESC, id").fetchall()
    return [r for r in rows if in_plan(conn, r)]


def pick_reply(conn, lead, ids=None):
    """The hot leads mailbox for this lead. A lead keeps the one that first answered it (same person, same thread);
    a new hot lead goes to the mailbox with the fewest hot leads, so several people share the work. None = no
    hot leads mailbox, the cold mailbox answers."""
    pool = reply_pool(conn, ids)
    if not pool:
        return None
    current = lead["reply_mailbox_id"] if "reply_mailbox_id" in lead.keys() else None
    for r in pool:
        if r["id"] == current:
            return r
    counts = dict(conn.execute("SELECT reply_mailbox_id, COUNT(*) FROM leads WHERE reply_mailbox_id IS NOT NULL GROUP BY reply_mailbox_id").fetchall())
    box = min(pool, key=lambda r: (counts.get(r["id"], 0), r["id"]))
    conn.execute("UPDATE leads SET reply_mailbox_id=? WHERE id=?", (box["id"], lead["id"]))
    conn.commit()
    return box


def for_campaign(conn, camp):
    """Active cold-email mailboxes this campaign sends from (the main mailbox, or every cold mailbox, when none
    are picked). Hot-leads mailboxes (role 'replies') never send cold emails."""
    ids = json.loads(camp["mailbox_ids"] or "[]") if camp is not None else []
    rows = [r for r in (get(conn, i) for i in ids) if r and r["status"] == "active" and is_cold(r)]
    if not rows and not ids:
        m = get(conn, main_id(conn))
        if is_cold(m):
            rows = [m]
        else:
            rows = [r for r in all_mailboxes(conn) if r["status"] == "active" and is_cold(r)]
    return [r for r in rows if in_plan(conn, r)]      # mailboxes over the plan never send


def _match(row):
    if row["is_main"]:
        return "(mailbox_id=? OR mailbox_id IS NULL)", (row["id"],)
    return "mailbox_id=?", (row["id"],)


def sent_today(conn, row, now=None):
    now = now or datetime.now(timezone.utc)
    cond, p = _match(row)
    return conn.execute(f"SELECT COUNT(*) FROM messages WHERE status='sent' AND kind IN ('first','followup','nurture') "
                        f"AND sent_at LIKE ? AND {cond}", (now.date().isoformat() + "%", *p)).fetchone()[0]


def daily_cap(conn, row, cfg, now=None):
    """The mailbox's limit (or the Settings limit), grown slowly during warm-up, and held to
    deliverability.LIMITED_CAP while its domain fails SPF or DMARC."""
    scfg = cfg.get("sending", {})
    limit = int(row["daily_limit"] or scfg.get("daily_limit", 40)) if not row["is_main"] else int(scfg.get("daily_limit", 40))
    if (health(row) or {}).get("limited"):
        limit = min(limit, deliverability.LIMITED_CAP)
    w = scfg.get("warmup") or {}
    if not w:
        return limit
    cond, p = _match(row)
    first = conn.execute(f"SELECT MIN(sent_at) FROM messages WHERE status='sent' AND {cond}", p).fetchone()[0]
    if not first:
        return min(limit, int(w.get("start", 10)))
    days = ((now or datetime.now(timezone.utc)) - parse(first)).days
    return min(limit, int(w.get("start", 10)) + int(w.get("step", 5)) * (days // max(1, int(w.get("every_days", 3)))))


def used_by(conn, mid):
    out = []
    for c in conn.execute("SELECT id, name, mailbox_ids, is_default FROM campaigns").fetchall():
        ids = json.loads(c["mailbox_ids"] or "[]")
        if mid in ids or (not ids and get(conn, mid) and get(conn, mid)["is_main"]):
            out.append({"id": c["id"], "name": c["name"]})
    return out


# ---------------------------------------------------------------- deliverability: DNS health and bounces
BOUNCE_MIN_SENT = 20       # judge a mailbox only after this many cold emails in the window
BOUNCE_MAX_RATE = 0.05     # pause above 5% bounces
BOUNCE_DAYS = 7


def health(row):
    try:
        h = json.loads(row["health"]) if row is not None and "health" in row.keys() and row["health"] else None
    except (TypeError, ValueError):
        return None
    if h and not is_cold(row) and h.get("summary"):
        # a hot-leads mailbox sends no cold emails, so the cold cap doesn't apply - only the spam risk does
        cap = f" Cold emails from this mailbox are held to {deliverability.LIMITED_CAP} a day until it's fixed."
        if cap in h["summary"]:
            h["summary"] = h["summary"].replace(cap, " Your replies may land in spam until it's fixed.")
        h["limited"] = False
    return h


def smtp_host(row):
    return env("SMTP_HOST") if row["is_main"] else (row["smtp_host"] or "")


def check(conn, row, lookup=None):
    """Check the mailbox's domain now and save the result."""
    addr = address(row) or ""
    result = deliverability.check_domain(addr.split("@")[-1] if "@" in addr else "", smtp_host(row), lookup=lookup)
    conn.execute("UPDATE mailboxes SET health=? WHERE id=?", (json.dumps(result), row["id"]))
    conn.commit()
    return result


def check_stale(conn, hours=24, lookup=None):
    """Re-check mailboxes not checked in the last `hours` (run from `work`)."""
    n = 0
    for row in all_mailboxes(conn):
        h = health(row)
        if h and h.get("checked_at") and h.get("level") != "unknown" and \
                (datetime.now(timezone.utc) - parse(h["checked_at"])).total_seconds() < hours * 3600:
            continue
        check(conn, row, lookup)
        n += 1
    return n


def bounce_stats(conn, row, now=None, days=BOUNCE_DAYS):
    """(cold emails sent, bounces) for this mailbox over the last `days`."""
    from datetime import timedelta
    since = ((now or datetime.now(timezone.utc)) - timedelta(days=days)).isoformat(timespec="seconds")
    cond, p = _match(row)
    sent = conn.execute(f"SELECT COUNT(*) FROM messages WHERE status='sent' AND kind IN ('first','followup','nurture') "
                        f"AND sent_at >= ? AND {cond}", (since, *p)).fetchone()[0]
    lead_cond = "(l.mailbox_id=? OR l.mailbox_id IS NULL)" if row["is_main"] else "l.mailbox_id=?"
    bounced = conn.execute(f"SELECT COUNT(DISTINCT e.lead_id) FROM events e JOIN leads l ON l.id=e.lead_id "
                           f"WHERE e.type='status:bounced' AND e.created_at >= ? AND {lead_cond}", (since, row["id"])).fetchone()[0]
    return sent, bounced


def auto_pause(conn, cfg, now=None):
    """Pause any mailbox bouncing more than BOUNCE_MAX_RATE of its recent cold emails, and tell the owner."""
    paused = []
    for row in all_mailboxes(conn):
        if row["status"] != "active" or not is_cold(row):
            continue   # a hot-leads mailbox sends no cold emails, so cold bounce rates don't apply
        sent, bounced = bounce_stats(conn, row, now)
        if sent >= BOUNCE_MIN_SENT and bounced / sent > BOUNCE_MAX_RATE:
            reason = f"{bounced} of {sent} cold emails bounced in {BOUNCE_DAYS} days ({bounced / sent:.0%})"
            conn.execute("UPDATE mailboxes SET status='paused', pause_reason=?, updated_at=? WHERE id=?", (reason, db.now(), row["id"]))
            conn.commit()
            db.log_event(conn, None, "mailbox_auto_paused", f"{address(row)}: {reason}")
            notify.owner(f"Mailbox paused: {address(row)}",
                         f"Cold emails from {address(row)} stopped because {reason}. High bounces hurt your domain.\n"
                         "Clean the lead list (or check the audit's email finder), then resume the mailbox in Settings, Mailboxes. "
                         "Replies and proposals still go out.", cfg)
            paused.append(row["id"])
    return paused
