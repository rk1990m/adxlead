"""Mailboxes: every address that sends emails. #1 is the main mailbox from Settings; more can be added.

A campaign uses one or more mailboxes. Cold emails rotate across them within each mailbox's own daily limit
and warm-up; once a mailbox has written to a lead, every later email to that lead (follow-ups, replies,
proposal) comes from the same mailbox so the conversation stays in one thread.
"""
import json
import logging
from datetime import datetime, timezone

from . import crypto, db
from .config import env
from .schedule import parse

log = logging.getLogger(__name__)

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


def for_campaign(conn, camp):
    """Active mailboxes this campaign sends from (the main mailbox when none are picked)."""
    ids = json.loads(camp["mailbox_ids"] or "[]") if camp is not None else []
    rows = [r for r in (get(conn, i) for i in ids) if r and r["status"] == "active"]
    if not rows and not ids:
        m = get(conn, main_id(conn))
        rows = [m] if m else []
    return rows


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
    """The mailbox's limit (or the Settings limit), grown slowly during warm-up."""
    scfg = cfg.get("sending", {})
    limit = int(row["daily_limit"] or scfg.get("daily_limit", 40)) if not row["is_main"] else int(scfg.get("daily_limit", 40))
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
