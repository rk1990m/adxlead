"""Keeps customer accounts from misusing AdxLead (the owner's account is never limited here).

- Prohibited content (acceptable use policy): emails offering gambling, get-rich schemes, adult services,
  unlicensed drugs, weapons and the like are never sent from a customer account, even after approval. The
  message is held and the owner is told.
- Spammy text (tools.spam_check) never goes out automatically: it waits for the customer's approval.
- Account health over HEALTH_DAYS: too many bounces or unsubscribes pause the whole account automatically
  (status 'suspended', everyone signed out) and the owner is told. The owner resumes it from Admin.
- Platform switch: the owner can pause every customer account at once (setting platform_paused).
"""
import logging
import re
from datetime import datetime, timedelta, timezone

from . import db

log = logging.getLogger(__name__)

HEALTH_DAYS = 7
MIN_SENT = 30                 # judge an account only after this many cold emails in the window
MAX_BOUNCE_RATE = 0.08        # above 8% bounces -> pause the account
MAX_UNSUB_RATE = 0.10         # above 10% unsubscribes -> pause
MAX_NEGATIVE_RATE = 0.25      # above 25% "not interested" replies among replies (at least 10) -> warn the owner

PROHIBITED = [(name, re.compile(pat, re.I)) for name, pat in [
    ("gambling", r"\b(online casino|sports betting|betting tips|place your bets?|jackpot|slot machines?)\b"),
    ("get-rich schemes", r"\b(guaranteed (returns|profits?|income)|double your (money|bitcoin|crypto)|passive income system|"
                         r"forex signals|crypto (signals|investment opportunity)|make \$?\d[\d,]* (a|per) (day|week) from home|mlm)\b"),
    ("adult content", r"\b(escort services?|adult (content|dating)|xxx|webcam models?|onlyfans promotion)\b"),
    ("unlicensed drugs", r"\b(viagra|cialis|no prescription needed|buy (oxycodone|xanax|tramadol)|cannabis delivery|weed delivery)\b"),
    ("weapons", r"\b(buy (guns|firearms|ammunition)|ghost guns?|untraceable (guns?|weapons?))\b"),
    ("debt and loan scams", r"\b(payday loans?|instant loan approval|debt (relief|settlement) program|credit repair guaranteed)\b"),
    ("phishing", r"\b(verify your (account|password)|your account (will be|has been) (suspended|locked)|confirm your (bank|card) details)\b"),
]]


def prohibited(subject, body):
    """The prohibited category this email falls in, else None."""
    text = f"{subject or ''}\n{body or ''}"
    return next((name for name, rx in PROHIBITED if rx.search(text)), None)


def spammy(subject, body):
    """Short reasons if the text looks like spam (held for approval), else None."""
    from .tools import spam_check, ToolError
    try:
        r = spam_check(subject or "", body or "")
    except ToolError:
        return None
    bad = [f["title"] for f in r["findings"] if f["level"] == "bad"]
    return ", ".join(bad[:3]) if bad else None


def platform_paused(platform_conn):
    return db.get_setting(platform_conn, "platform_paused") == "1"


def health(conn, now=None, days=HEALTH_DAYS):
    """Cold emails sent, bounces, unsubscribes and replies for one account database over the last `days`."""
    since = ((now or datetime.now(timezone.utc)) - timedelta(days=days)).isoformat(timespec="seconds")
    one = lambda sql, p=(): conn.execute(sql, p).fetchone()[0]
    sent = one("SELECT COUNT(*) FROM messages WHERE status='sent' AND kind IN ('first','followup','nurture') AND sent_at >= ?", (since,))
    bounced = one("SELECT COUNT(DISTINCT lead_id) FROM events WHERE type='status:bounced' AND created_at >= ?", (since,))
    unsub = one("SELECT COUNT(DISTINCT lead_id) FROM events WHERE type='status:unsubscribed' AND created_at >= ?", (since,))
    replies = one("SELECT COUNT(*) FROM messages WHERE kind='inbound' AND created_at >= ?", (since,))
    negative = one("SELECT COUNT(*) FROM messages WHERE kind='inbound' AND category='not_interested' AND created_at >= ?", (since,))
    rate = lambda a, b: round(a / b, 3) if b else 0.0
    return {"days": days, "sent": sent, "bounced": bounced, "unsubscribed": unsub, "replies": replies, "negative": negative,
            "bounce_rate": rate(bounced, sent), "unsub_rate": rate(unsub, sent), "negative_rate": rate(negative, replies)}


def problem(h):
    """Why an account must be paused, else None."""
    if h["sent"] < MIN_SENT:
        return None
    if h["bounce_rate"] > MAX_BOUNCE_RATE:
        return f"{h['bounced']} of {h['sent']} cold emails bounced in {h['days']} days ({h['bounce_rate']:.0%})"
    if h["unsub_rate"] > MAX_UNSUB_RATE:
        return f"{h['unsubscribed']} of {h['sent']} people unsubscribed in {h['days']} days ({h['unsub_rate']:.0%})"
    return None


def check_account(platform_conn, account_id, account_conn, notify_owner=None):
    """Pause a customer account whose sending is hurting deliverability. Returns the reason, or None."""
    if int(account_id) == 1:
        return None
    h = health(account_conn)
    reason = problem(h)
    if reason:
        from . import accounts
        accounts.set_status(platform_conn, account_id, "suspended", f"Paused automatically: {reason}")
        db.log_event(platform_conn, None, "account_auto_paused", f"#{account_id}: {reason}")
        (notify_owner or _notify)(f"Account #{account_id} paused automatically",
                                  f"{reason}. Sending stopped and its users were signed out. Review it in Admin, then resume or ban it.")
    elif h["replies"] >= 10 and h["negative_rate"] > MAX_NEGATIVE_RATE:
        (notify_owner or _notify)(f"Account #{account_id}: many negative replies",
                                  f"{h['negative']} of {h['replies']} replies in {h['days']} days were 'not interested'. Worth a look.")
    return reason


def _notify(subject, body):
    from . import notify
    notify.owner(subject, body)
