"""Sends due emails (SMTP, with warm-up limits and send windows) and reads the inbox (IMAP)."""
import email
import imaplib
import logging
import random
import smtplib
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr

from . import db
from .config import env
from .schedule import in_window, iso, lead_tz, next_send_time, parse

log = logging.getLogger(__name__)

# Higher number = sent first
PRIORITY = {"reply": 5, "welcome": 4, "proposal": 4, "followup": 2, "first": 1, "nurture": 1}
WINDOWED = ("first", "followup", "nurture")  # only these wait for the prospect's morning


def send(to, subject, body, in_reply_to=None):
    msg = EmailMessage()
    from_addr = env("FROM_EMAIL") or env("SMTP_USER")
    msg["From"] = formataddr((env("FROM_NAME"), from_addr)) if env("FROM_NAME") else from_addr
    msg["To"] = to
    msg["Subject"] = subject
    msg_id = make_msgid(domain=from_addr.split("@")[-1] or "localhost")
    msg["Message-ID"] = msg_id
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg["List-Unsubscribe"] = f"<mailto:{from_addr}?subject=unsubscribe>"
    msg.set_content(body)
    with smtplib.SMTP(env("SMTP_HOST"), int(env("SMTP_PORT", "587")), timeout=30) as s:
        s.starttls()
        s.login(env("SMTP_USER"), env("SMTP_PASSWORD"))
        s.send_message(msg)
    return msg_id


def sent_today(conn, now=None):
    now = now or datetime.now(timezone.utc)
    return conn.execute("SELECT COUNT(*) FROM messages WHERE status='sent' AND sent_at LIKE ?",
                        (now.date().isoformat() + "%",)).fetchone()[0]


def daily_cap(conn, cfg, now=None):
    """Warm-up: start low and grow every few days until daily_limit."""
    scfg = cfg.get("sending", {})
    limit = int(scfg.get("daily_limit", 40))
    w = scfg.get("warmup") or {}
    if not w:
        return limit
    first = conn.execute("SELECT MIN(sent_at) FROM messages WHERE status='sent'").fetchone()[0]
    if not first:
        return min(limit, int(w.get("start", 10)))
    days = ((now or datetime.now(timezone.utc)) - parse(first)).days
    return min(limit, int(w.get("start", 10)) + int(w.get("step", 5)) * (days // max(1, int(w.get("every_days", 3)))))


def send_due(conn, cfg, now=None, sender=send, sleep=time.sleep):
    """Send approved emails whose time has come. Returns how many were sent."""
    now = now or datetime.now(timezone.utc)
    if db.autopilot_paused(conn):
        log.info("Sender: autopilot paused")
        return 0
    room = daily_cap(conn, cfg, now) - sent_today(conn, now)
    rows = conn.execute(
        "SELECT m.*, l.email AS to_email FROM messages m JOIN leads l ON l.id=m.lead_id "
        "WHERE m.status='approved' AND (m.scheduled_at IS NULL OR m.scheduled_at <= ?)", (iso(now),)).fetchall()
    rows = sorted(rows, key=lambda m: (-PRIORITY.get(m["kind"], 0), m["id"]))
    n = 0
    for m in rows:
        lead = db.get_lead(conn, m["lead_id"])
        if not m["to_email"] or db.is_suppressed(conn, m["to_email"]):
            conn.execute("UPDATE messages SET status='skipped', note='suppressed or no email' WHERE id=?", (m["id"],))
            conn.commit()
            continue
        if m["kind"] in WINDOWED:
            tz = lead_tz(cfg, lead)
            if not in_window(cfg, tz, now):
                conn.execute("UPDATE messages SET scheduled_at=? WHERE id=?",
                             (iso(next_send_time(cfg, tz, now)), m["id"]))
                conn.commit()
                continue
            if n >= room:
                continue  # replies/proposals still go out; cold emails wait for tomorrow
        try:
            msg_id = sender(m["to_email"], m["subject"], m["body"], m["in_reply_to"])
        except Exception as exc:
            log.error("send failed to %s: %s", m["to_email"], exc)
            continue
        conn.execute("UPDATE messages SET status='sent', sent_at=?, message_id=? WHERE id=?",
                     (iso(now), msg_id, m["id"]))
        conn.commit()
        db.log_event(conn, m["lead_id"], f"sent:{m['kind']}", m["subject"])
        n += 1
        sleep(int(cfg.get("sending", {}).get("min_seconds_between", 60)) + random.randint(0, 30))
    log.info("Sender: sent %d emails", n)
    return n


def _text_of(msg):
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(part.get("Content-Disposition")):
                payload = part.get_payload(decode=True) or b""
                return payload.decode(part.get_content_charset() or "utf-8", "replace")
        for part in msg.walk():
            if part.get_content_type() in ("message/delivery-status", "text/html"):
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode("utf-8", "replace")
                return str(part.get_payload())
        return ""
    payload = msg.get_payload(decode=True) or b""
    return payload.decode(msg.get_content_charset() or "utf-8", "replace")


def strip_quoted(text):
    lines = []
    for line in text.splitlines():
        if line.startswith(">") or (line.startswith("On ") and line.rstrip().endswith("wrote:")):
            break
        lines.append(line)
    return "\n".join(lines).strip()


def fetch_inbox(days=14):
    """Yields dicts {from, subject, message_id, in_reply_to, body, raw_body} from the inbox."""
    since = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
    with imaplib.IMAP4_SSL(env("IMAP_HOST"), int(env("IMAP_PORT", "993"))) as im:
        im.login(env("SMTP_USER"), env("SMTP_PASSWORD"))
        im.select("INBOX", readonly=True)
        _, data = im.search(None, f'(SINCE "{since}")')
        for num in data[0].split():
            _, parts = im.fetch(num, "(BODY.PEEK[])")
            msg = email.message_from_bytes(parts[0][1])
            text = _text_of(msg)
            yield {
                "from": parseaddr(msg.get("From", ""))[1].lower(),
                "subject": msg.get("Subject", ""),
                "message_id": msg.get("Message-ID", ""),
                "in_reply_to": msg.get("In-Reply-To", ""),
                "body": strip_quoted(text)[:4000],
                "raw_body": text[:8000],
            }
