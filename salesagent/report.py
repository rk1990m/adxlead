"""Daily summary for the owner."""
from datetime import datetime, timedelta, timezone

from . import mailer, notify
from .schedule import iso


def pipeline_counts(conn):
    return {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) n FROM leads GROUP BY status")}


def build(conn, now=None):
    now = now or datetime.now(timezone.utc)
    since = iso(now - timedelta(days=1))

    def ev(prefix):
        return conn.execute("SELECT COUNT(*) FROM events WHERE type LIKE ? AND created_at >= ?",
                            (prefix + "%", since)).fetchone()[0]

    counts = pipeline_counts(conn)
    escalated = conn.execute("SELECT COUNT(*) FROM messages WHERE status='escalated'").fetchone()[0]
    sent = conn.execute("SELECT kind, COUNT(*) n FROM messages WHERE status='sent' AND sent_at >= ? GROUP BY kind",
                        (since,)).fetchall()
    won = conn.execute("SELECT COALESCE(SUM(json_extract(quote,'$.first_payment')),0) FROM deals "
                       "WHERE status='paid' AND paid_at >= ?", (since,)).fetchone()[0]
    lines = [
        f"Last 24 hours",
        f"- New leads found: {ev('found')}",
        f"- Audited: {ev('audited')}",
        f"- Qualified (ready to email): {ev('status:ready')}",
        f"- Emails sent: " + (", ".join(f"{r['kind']} {r['n']}" for r in sent) or "0"),
        f"- Replies: {ev('reply:')}  (interested {ev('reply:interested')})",
        f"- Meetings booked: {ev('status:meeting_booked')}",
        f"- Proposals sent: {ev('status:proposal_sent')}",
        f"- Won: {ev('status:won')}  (${won:,.2f})",
        f"- Bounces: {ev('status:bounced')}, unsubscribes: {ev('status:unsubscribed')}",
        "",
        f"Waiting for you: {escalated} escalated repl{'y' if escalated == 1 else 'ies'}",
        "",
        "Pipeline now: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())),
        "",
        f"Sent today: {mailer.sent_today(conn, now)}",
        notify.dashboard_link("/"),
    ]
    return "\n".join(lines)


def send(conn, cfg):
    return notify.owner("Daily report", build(conn), cfg)
