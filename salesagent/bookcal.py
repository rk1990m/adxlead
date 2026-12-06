"""The account's calendar: booked calls, calls added by hand, time off, and busy times read from the user's own
calendar (Google, Outlook, Apple) through its private iCal address. Also a private feed (/cal/<token>.ics) the user can
subscribe to in Google Calendar so booked calls show there.

Nothing here logs in to Google: the user pastes the calendar's secret iCal address (we only read busy times, never
titles), and adds our feed address to their calendar app. Both secrets are stored encrypted; the feed is found by a
SHA-256 of its token.
"""
import hashlib
import logging
import secrets
from datetime import date, datetime, timedelta, timezone

from . import crypto, db, net
from .schedule import iso, parse

log = logging.getLogger(__name__)

KINDS = ("call", "off")                  # a call added by hand | time off (holiday, lunch...)
BUSY_REFRESH = timedelta(minutes=15)
BUSY_DAYS = 90                           # how far ahead busy times are read
MAX_BUSY = 3000
MAX_ICS_BYTES = 3_000_000
MAX_SPAN = timedelta(days=31)            # one block of time off at most a month
FEED_DAYS_BACK = 30


class CalendarError(ValueError):
    pass


def _sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def _settings(conn):
    row = conn.execute("SELECT * FROM calendar_settings WHERE id=1").fetchone()
    if not row:
        conn.execute("INSERT OR IGNORE INTO calendar_settings (id) VALUES (1)")
        conn.commit()                    # never leave a write open: the web app shares the database between threads
        row = conn.execute("SELECT * FROM calendar_settings WHERE id=1").fetchone()
    return row


def _when(v, what):
    try:
        d = parse(str(v))
    except Exception:  # noqa: BLE001
        d = None
    if d is None:
        raise CalendarError(f"Give a valid {what}.")
    return d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- blocks (calls added by hand, time off)
def add_block(conn, kind, start, end, title=""):
    if kind not in KINDS:
        raise CalendarError("Choose a call or time off.")
    s, e = _when(start, "start time"), _when(end, "end time")
    if e <= s:
        raise CalendarError("The end must be after the start.")
    if e - s > MAX_SPAN:
        raise CalendarError("Block at most 31 days at a time.")
    title = " ".join(str(title or "").split())[:120] or ("Call" if kind == "call" else "Time off")
    cur = conn.execute("INSERT INTO calendar_blocks (kind, start_at, end_at, title, created_at) VALUES (?,?,?,?,?)",
                       (kind, iso(s), iso(e), title, db.now()))
    conn.commit()
    return cur.lastrowid


def delete_block(conn, bid):
    n = conn.execute("DELETE FROM calendar_blocks WHERE id=?", (bid,)).rowcount
    conn.commit()
    return n > 0


def busy(conn, since):
    """(start, end) UTC of everything that makes the user busy apart from booked calls: calls added by hand, time off
    and busy times from their own calendar."""
    out = [(parse(r["start_at"]), parse(r["end_at"])) for r in conn.execute(
        "SELECT start_at, end_at FROM calendar_blocks WHERE end_at >= ?", (iso(since),))]
    out += [(parse(r["start_at"]), parse(r["end_at"])) for r in conn.execute(
        "SELECT start_at, end_at FROM calendar_busy WHERE end_at >= ?", (iso(since),))]
    return out


def manual_calls_per_day(conn, since):
    return [parse(r["start_at"]) for r in conn.execute(
        "SELECT start_at FROM calendar_blocks WHERE kind='call' AND end_at >= ?", (iso(since),))]


# ---------------------------------------------------------------- reading the user's own calendar
def parse_busy(text, now=None, days=BUSY_DAYS):
    """Busy (start, end) UTC pairs from an iCal file, recurring events expanded. Free (transparent) and cancelled
    events don't count; all-day events block the whole day in UTC-neutral form (their own date)."""
    import icalendar
    import recurring_ical_events
    now = now or datetime.now(timezone.utc)
    try:
        cal = icalendar.Calendar.from_ical(text)
    except Exception as exc:  # noqa: BLE001
        raise CalendarError("That address didn't return a calendar file.") from exc
    out = []
    for ev in recurring_ical_events.of(cal).between(now - timedelta(days=1), now + timedelta(days=days)):
        if str(ev.get("TRANSP", "")).upper() == "TRANSPARENT" or str(ev.get("STATUS", "")).upper() == "CANCELLED":
            continue
        s, e = ev.get("DTSTART"), ev.get("DTEND")
        if s is None:
            continue
        s = s.dt
        e = e.dt if e is not None else (s + ev["DURATION"].dt if ev.get("DURATION") else s)
        if isinstance(s, date) and not isinstance(s, datetime):          # all day
            s = datetime.combine(s, datetime.min.time(), tzinfo=timezone.utc)
            e = datetime.combine(e if isinstance(e, date) else s.date() + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
        s = s if s.tzinfo else s.replace(tzinfo=timezone.utc)
        e = e if e.tzinfo else e.replace(tzinfo=timezone.utc)
        if e > s:
            out.append((s.astimezone(timezone.utc), e.astimezone(timezone.utc)))
        if len(out) >= MAX_BUSY:
            break
    return sorted(out)


def _fetch(url):
    try:
        r = net.fetch_page(url, timeout=20, max_bytes=MAX_ICS_BYTES)
    except net.BlockedURL as exc:
        raise CalendarError("That address can't be read from here. Use the calendar's public secret address.") from exc
    except Exception as exc:  # noqa: BLE001
        raise CalendarError("Couldn't reach your calendar. Check the address and try again.") from exc
    if r.status_code != 200:
        raise CalendarError(f"Your calendar answered with an error ({r.status_code}). Check the address.")
    return r.content if hasattr(r, "content") else r.text


def check_url(url):
    url = (url or "").strip()
    if url.startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    if not url.startswith("https://"):
        raise CalendarError("Paste the calendar's secret address. It starts with https:// and usually ends in .ics.")
    if len(url) > 600:
        raise CalendarError("That address is too long.")
    return url


def connect_busy(conn, url, now=None):
    """Save the user's secret calendar address after reading it once. Returns how many busy times were found."""
    url = check_url(url)
    found = parse_busy(_fetch(url), now)
    _settings(conn)
    conn.execute("UPDATE calendar_settings SET busy_url=?, busy_checked_at=?, busy_error=NULL, busy_count=? WHERE id=1",
                 (crypto.encrypt(url), db.now(), len(found)))
    _store_busy(conn, found)
    return len(found)


def _store_busy(conn, found):
    conn.execute("DELETE FROM calendar_busy")
    conn.executemany("INSERT INTO calendar_busy (start_at, end_at) VALUES (?,?)", [(iso(s), iso(e)) for s, e in found])
    conn.commit()


def disconnect_busy(conn):
    _settings(conn)
    conn.execute("UPDATE calendar_settings SET busy_url=NULL, busy_checked_at=NULL, busy_error=NULL, busy_count=0 WHERE id=1")
    conn.execute("DELETE FROM calendar_busy")
    conn.commit()


def refresh_busy(conn, now=None, force=False):
    """Read the user's calendar again (from `work`, at most every 15 minutes). Keeps the old busy times on failure."""
    now = now or datetime.now(timezone.utc)
    s = _settings(conn)
    if not s["busy_url"]:
        return None
    if not force and s["busy_checked_at"] and parse(s["busy_checked_at"]) > now - BUSY_REFRESH:
        return None
    try:
        found = parse_busy(_fetch(crypto.decrypt(s["busy_url"])), now)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc) if isinstance(exc, CalendarError) else "Couldn't read your calendar. It will be tried again."
        conn.execute("UPDATE calendar_settings SET busy_checked_at=?, busy_error=? WHERE id=1", (db.now(), msg[:200]))
        conn.commit()
        log.info("calendar busy refresh failed: %s", type(exc).__name__)
        return None
    conn.execute("UPDATE calendar_settings SET busy_checked_at=?, busy_error=NULL, busy_count=? WHERE id=1",
                 (db.now(), len(found)))
    _store_busy(conn, found)
    return len(found)


# ---------------------------------------------------------------- the feed for Google Calendar
def new_feed(conn):
    """Make (or replace) the private feed address. The old address stops working."""
    token = secrets.token_urlsafe(24)
    _settings(conn)
    conn.execute("UPDATE calendar_settings SET feed_token=?, feed_hash=? WHERE id=1", (crypto.encrypt(token), _sha(token)))
    db.register_token(conn, _sha(token), "calendar")
    conn.commit()
    return token


def stop_feed(conn):
    _settings(conn)
    conn.execute("UPDATE calendar_settings SET feed_token=NULL, feed_hash=NULL WHERE id=1")
    conn.commit()


def feed_token(conn):
    s = _settings(conn)
    try:
        return crypto.decrypt(s["feed_token"]) if s["feed_token"] else None
    except Exception:  # noqa: BLE001
        return None


def token_ok(conn, token):
    s = _settings(conn)
    return bool(token and s["feed_hash"] and secrets.compare_digest(s["feed_hash"], _sha(token)))


def _txt(s):
    return str(s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line):
    out, b = [], line.encode()
    while len(b) > 74:
        cut = 74
        while cut and (b[cut] & 0xC0) == 0x80:
            cut -= 1
        out.append(b[:cut].decode())
        b = b" " + b[cut:]
    out.append(b.decode())
    return "\r\n".join(out)


def feed(conn, host="adxlead", now=None):
    """The iCal text of booked calls, calls added by hand and time off (busy times from the user's own calendar are
    left out: they are already in it)."""
    now = now or datetime.now(timezone.utc)
    since = iso(now - timedelta(days=FEED_DAYS_BACK))
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    fmt = lambda v: parse(v).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//AdxLead//Calls//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:Calls", "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
    rows = conn.execute(
        "SELECT b.id, b.start_at, b.end_at, b.note, b.sequence, l.company, l.contact_name, l.email "
        "FROM bookings b JOIN leads l ON l.id=b.lead_id WHERE b.status='booked' AND b.end_at >= ?", (since,)).fetchall()
    for r in rows:
        who = r["contact_name"] or r["email"] or ""
        desc = f"{who} ({r['email']})" if r["email"] and r["contact_name"] else who
        if r["note"]:
            desc += f"\n\nNote: {r['note']}"
        lines += ["BEGIN:VEVENT", f"UID:booking-{r['id']}@{host}", f"DTSTAMP:{stamp}", f"SEQUENCE:{int(r['sequence'] or 0)}",
                  f"DTSTART:{fmt(r['start_at'])}", f"DTEND:{fmt(r['end_at'])}",
                  _fold(f"SUMMARY:{_txt('Call: ' + (r['company'] or who or 'lead'))}"), _fold(f"DESCRIPTION:{_txt(desc)}"),
                  "END:VEVENT"]
    for r in conn.execute("SELECT id, kind, start_at, end_at, title FROM calendar_blocks WHERE end_at >= ?", (since,)):
        lines += ["BEGIN:VEVENT", f"UID:block-{r['id']}@{host}", f"DTSTAMP:{stamp}", f"DTSTART:{fmt(r['start_at'])}",
                  f"DTEND:{fmt(r['end_at'])}", _fold(f"SUMMARY:{_txt(r['title'])}"),
                  *(["TRANSP:OPAQUE"] if r["kind"] == "call" else []), "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ---------------------------------------------------------------- the calendar screen
def events(conn, start, end):
    """Everything between start and end (UTC) for the calendar screen."""
    a, b = iso(start), iso(end)
    out = []
    for r in conn.execute(
            "SELECT b.id, b.lead_id, b.start_at, b.end_at, b.note, l.company, l.contact_name, l.email, c.name AS campaign "
            "FROM bookings b JOIN leads l ON l.id=b.lead_id LEFT JOIN campaigns c ON c.id=b.campaign_id "
            "WHERE b.status='booked' AND b.end_at > ? AND b.start_at < ? ORDER BY b.start_at", (a, b)):
        out.append({"id": r["id"], "kind": "booking", "start": r["start_at"], "end": r["end_at"],
                    "title": r["company"] or r["contact_name"] or r["email"] or "Call", "lead_id": r["lead_id"],
                    "who": r["contact_name"] or r["email"], "campaign": r["campaign"], "note": r["note"]})
    for r in conn.execute("SELECT id, kind, start_at, end_at, title FROM calendar_blocks WHERE end_at > ? AND start_at < ? "
                          "ORDER BY start_at", (a, b)):
        out.append({"id": r["id"], "kind": r["kind"], "start": r["start_at"], "end": r["end_at"], "title": r["title"]})
    for i, r in enumerate(conn.execute("SELECT start_at, end_at FROM calendar_busy WHERE end_at > ? AND start_at < ? "
                                       "ORDER BY start_at LIMIT 500", (a, b))):
        out.append({"id": i, "kind": "busy", "start": r["start_at"], "end": r["end_at"], "title": "Busy"})
    return sorted(out, key=lambda e: e["start"])


def status(conn, base=""):
    s = _settings(conn)
    tok = feed_token(conn)
    return {"feed_url": f"{base.rstrip('/')}/cal/{tok}.ics" if tok and base else None,
            "busy": {"connected": bool(s["busy_url"]), "checked_at": s["busy_checked_at"], "error": s["busy_error"],
                     "count": int(s["busy_count"] or 0)}}
