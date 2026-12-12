"""How many calls each account makes with lead data keys (Settings, Integrations, Lead data keys).

record() is called deep inside searches, website reads and address checks, where no database connection is at hand,
so counts wait in memory per account and flush(conn) writes the account's own counts into its own database
(table key_usage, one row per day x service x source). Hunter, Auditor, the address check and the business-database
scan flush when they finish; summary() flushes before it reads. Only counts are kept, never URLs or keys.

service: places (Google Places searches), firecrawl (pages read through Firecrawl), reoon / zerobounce (address
checks), direct (pages this server read itself). source: own (the account's key), platform (the platform's key),
server (no key: this server).
"""
import threading
from datetime import datetime, timedelta, timezone

from . import db
from .config import current_account_id

SERVICES = ("places", "firecrawl", "reoon", "zerobounce", "direct")
MAX_PENDING = 5000            # a process that never flushes can't grow without end

_pending = {}
_lock = threading.Lock()


def _today():
    return datetime.now(timezone.utc).date().isoformat()


def record(service, source, failed=False):
    if service not in SERVICES:
        return
    key = (current_account_id(), _today(), service, source or "platform")
    with _lock:
        if key not in _pending and len(_pending) >= MAX_PENDING:
            return
        calls, bad = _pending.get(key, (0, 0))
        _pending[key] = (calls + 1, bad + (1 if failed else 0))


def flush(conn):
    """Write this database's account's waiting counts. Never raises (counting must not break the work)."""
    try:
        acct = db.account_id_of(conn)
    except Exception:
        return 0
    with _lock:
        mine = {k: v for k, v in _pending.items() if k[0] == acct}
        for k in mine:
            _pending.pop(k, None)
    if not mine:
        return 0
    try:
        for (_a, day, service, source), (calls, bad) in mine.items():
            conn.execute("INSERT INTO key_usage (day, service, source, calls, failed) VALUES (?,?,?,?,?) "
                         "ON CONFLICT(day, service, source) DO UPDATE SET calls=calls+excluded.calls, "
                         "failed=failed+excluded.failed", (day, service, source, calls, bad))
        conn.commit()
    except Exception:
        with _lock:                       # keep them for the next flush
            for k, (calls, bad) in mine.items():
                c0, b0 = _pending.get(k, (0, 0))
                _pending[k] = (c0 + calls, b0 + bad)
        return 0
    return sum(c for c, _ in mine.values())


def summary(conn, days=30):
    """{service: {own, platform, server, failed}} for the last `days` days, plus today's numbers."""
    flush(conn)
    since = (datetime.now(timezone.utc).date() - timedelta(days=days - 1)).isoformat()
    out = {s: {"own": 0, "platform": 0, "server": 0, "failed": 0, "today": 0} for s in SERVICES}
    today = _today()
    for r in conn.execute("SELECT day, service, source, calls, failed FROM key_usage WHERE day>=?", (since,)):
        if r["service"] not in out:
            continue
        row = out[r["service"]]
        if r["source"] in row:
            row[r["source"]] += r["calls"]
        row["failed"] += r["failed"]
        if r["day"] == today:
            row["today"] += r["calls"]
    return {"days": days, "services": out}
