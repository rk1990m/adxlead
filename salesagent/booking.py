"""How a campaign answers interested people, and AdxLead's own booking page.

Each campaign picks one way (settings `interest.mode`):
- booking    AdxLead's booking page: the lead gets their own link (/book/<token> on the user's link domain), picks
             a free slot in their own time zone, and gets a confirmation email with a calendar invite (.ics) and the
             call link. The lead moves to "meeting booked"; the user gets an email and a Telegram message.
             Reminders: the lead 24 hours before (email), the user 1 hour before (Telegram, else email).
- link       the user's own booking link (Calendly, Cal.com...).
- ask_time   no link: the reply asks which day and time suit them; the user arranges it.
- email_only no call: the reply answers by email from the campaign's facts and moves toward a proposal.
Plus `interest.instructions`: the user's own words on how to answer interested people (the AI follows them,
and every reply still passes guard.problems and the quality check).

After a booked call (`interest.after_call`, each on by default):
- prep     the user's 1-hour reminder carries a Call Prep Brief (callprep.py), kept on the booking
- no_show  15 minutes after the call the user is asked whether it happened (lead page buttons, `set_outcome`);
           "didn't show" queues a friendly email with a link to pick a new time, one short follow-up 3 days later
           if they don't answer, then the lead goes to nurture 4 days after that
- revive   stalled proposals get two more emails after the day-2/5 follow-ups (deals.py)

Rules: slots come from the user's weekly hours in their own time zone, minus booked calls of the whole account
(with the gap between calls), the minimum notice, how many days ahead, and a daily maximum. A slot is booked inside
one write transaction after checking it is still free, so two people can't take it. A link can change its booking
at most MAX_CHANGES times. The trial has no booking page (it asks for a time instead).
"""
import logging
import re
import secrets
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import db, links, mailboxes, notify, optout
from .config import env
from .schedule import iso, parse

log = logging.getLogger(__name__)

MODES = ("booking", "link", "ask_time", "email_only")
MODE_LABELS = {"booking": "AdxLead booking page", "link": "My own booking link", "ask_time": "Ask for a time by email",
               "email_only": "Email only, no call"}
DURATIONS = (15, 30, 45, 60)
DEFAULT_BOOKING = {"duration": 30, "weekdays": [0, 1, 2, 3, 4], "start": "10:00", "end": "18:00", "tz": "Asia/Kolkata",
                   "buffer": 10, "notice_hours": 4, "ahead_days": 14, "daily_max": 6, "meeting_link": ""}
CALENDARS = ("adxlead", "calendly")          # where this campaign's calls are booked: brief, reminder and no-show follow it
MAX_CHANGES = 10
MAX_SLOTS = 400
LEAD_REMINDER = timedelta(hours=24)
OWNER_REMINDER = timedelta(hours=1)
ASK_AFTER = timedelta(minutes=15)            # after the call ends: ask the user whether it happened
ASK_WINDOW = timedelta(days=3)               # older calls are not asked about (e.g. right after an update)
NOSHOW_FOLLOWUP = timedelta(days=3)
NOSHOW_NURTURE = timedelta(days=4)           # after the follow-up
AFTER_CALL = {"prep": True, "no_show": True, "revive": True}
OUTCOMES = ("held", "no_show")
HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


class BookingError(ValueError):
    """Shown to the person on the booking page."""


# ---------------------------------------------------------------- settings
def _zone(name, fallback=None):
    try:
        return ZoneInfo(str(name or ""))
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return ZoneInfo(fallback) if fallback else None


def _int(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def clean(data):
    """Validate what the app saves in a campaign's `interest` settings."""
    d = data or {}
    mode = str(d.get("mode") or "")
    if mode and mode not in MODES:
        raise ValueError("Choose how to answer interested people.")
    b = d.get("booking") or {}
    start, end = str(b.get("start") or DEFAULT_BOOKING["start"]), str(b.get("end") or DEFAULT_BOOKING["end"])
    if not HHMM.match(start) or not HHMM.match(end) or end <= start:
        raise ValueError("Booking hours: the end time must be after the start time (HH:MM).")
    tz = str(b.get("tz") or DEFAULT_BOOKING["tz"])
    if not _zone(tz):
        raise ValueError("Booking hours: unknown time zone.")
    days = sorted({int(x) for x in (b.get("weekdays") if b.get("weekdays") is not None else DEFAULT_BOOKING["weekdays"])
                   if str(x).isdigit() and 0 <= int(x) <= 6})
    link = str(b.get("meeting_link") or "").strip()[:500]
    if link and not link.startswith("https://"):
        raise ValueError("The call link must start with https:// (your Zoom, Google Meet or Teams room).")
    duration = _int(b.get("duration"), 15, 60, 30)
    ac = d.get("after_call") if isinstance(d.get("after_call"), dict) else {}
    out = {"mode": mode, "instructions": str(d.get("instructions") or "").strip()[:1000],
           "after_call": {k: bool(ac.get(k, v)) for k, v in AFTER_CALL.items()},
           "calendar": d.get("calendar") if d.get("calendar") in CALENDARS else "adxlead",
           "booking": {"duration": duration if duration in DURATIONS else 30, "weekdays": days, "start": start, "end": end,
                       "tz": tz, "buffer": _int(b.get("buffer"), 0, 60, 10), "notice_hours": _int(b.get("notice_hours"), 0, 72, 4),
                       "ahead_days": _int(b.get("ahead_days"), 1, 60, 14), "daily_max": _int(b.get("daily_max"), 1, 20, 6),
                       "meeting_link": link}}
    if mode == "booking" and not days:
        raise ValueError("Pick at least one day when people can book a call.")
    return out


def own_link(offer):
    """The user's own booking link, or "" when none is set or it is still the example."""
    link = (offer.get("booking_link") or "").strip()
    return "" if not link.startswith("https://") or "your-link" in link else link


def settings_for(cfg):
    """The effective way this campaign answers interested people: {mode, instructions, booking}."""
    s = cfg.get("interest") or {}
    b = {**DEFAULT_BOOKING, **(s.get("booking") or {})}
    mode = s.get("mode") or ("link" if own_link(cfg.get("offer", {})) else "ask_time")
    if mode == "booking" and ((cfg.get("_plan") or {}).get("booking") is False or not b.get("weekdays")):
        mode = "ask_time"                      # the trial (or a page with no open days) asks for a time instead
    needs_domain = mode == "booking" and not links.base(cfg)
    if needs_domain:
        mode = "ask_time"                      # no link domain of their own: never send leads to the app's domain
    if mode == "link" and not own_link(cfg.get("offer", {})):
        mode = "ask_time"
    after = {k: bool((s.get("after_call") or {}).get(k, v)) for k, v in AFTER_CALL.items()}
    return {"mode": mode, "instructions": s.get("instructions") or "", "booking": b, "needs_domain": needs_domain,
            "after_call": after, "calendar": s.get("calendar") if s.get("calendar") in CALENDARS else "adxlead"}


def prompt_lines(conn, lead, cfg):
    """What the reply-writing AI is told about calls for this campaign (and the link it may use)."""
    s = settings_for(cfg)
    lines = []
    if s["mode"] == "booking":
        lines.append(f"Booking link (their own page to pick a time for a {s['booking']['duration']}-minute call): "
                     f"{invite_url(conn, lead, cfg)}")
    elif s["mode"] == "link":
        lines.append(f"Booking link: {own_link(cfg['offer'])}")
    elif s["mode"] == "ask_time":
        lines.append("No booking link: to set up a call, ask which day and time suit them this week.")
    else:
        lines.append("Don't suggest a call or meeting. Answer by email from the facts above and offer to send the details "
                     "or a proposal. If they ask for a call themselves, set needs_human to true.")
    if s["instructions"]:
        lines.append("How the owner wants interested people answered (follow it unless it breaks a rule here):\n"
                     + s["instructions"])
    return "\n".join(lines)


def rule_reply(conn, lead, cfg):
    """The answer to an interested lead when no AI is used."""
    s = settings_for(cfg)
    if s["mode"] == "booking":
        return ("Thanks for getting back to me. Happy to walk you through it on a quick call - "
                f"you can pick a time that suits you here: {invite_url(conn, lead, cfg)}")
    if s["mode"] == "link":
        return ("Thanks for getting back to me. Happy to walk you through it on a quick 15-minute call - "
                f"you can pick a time that suits you here: {own_link(cfg['offer'])}")
    if s["mode"] == "ask_time":
        return "Thanks for getting back to me. Happy to walk you through it on a quick call - which day and time would suit you this week?"
    return "Thanks for getting back to me. I'll put the details together - is there anything specific you'd like me to cover?"


# ---------------------------------------------------------------- links
def _base(cfg=None):
    return links.base(cfg)     # the campaign's / user's own link domain only (settings_for checks it)


def invite(conn, lead, cfg):
    """The lead's booking row (created once per lead and campaign)."""
    cid = (cfg.get("_campaign") or {}).get("id")
    row = conn.execute("SELECT * FROM bookings WHERE lead_id=? AND COALESCE(campaign_id,0)=COALESCE(?,0) ORDER BY id DESC LIMIT 1",
                       (lead["id"], cid)).fetchone()
    if row:
        return row
    token = secrets.token_urlsafe(18)
    conn.execute("INSERT INTO bookings (lead_id, campaign_id, token, status, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                 (lead["id"], cid, token, "invited", db.now(), db.now()))
    db.register_token(conn, token, "booking")
    conn.commit()
    return conn.execute("SELECT * FROM bookings WHERE token=?", (token,)).fetchone()


def invite_url(conn, lead, cfg):
    return f"{_base(cfg)}/book/{invite(conn, lead, cfg)['token']}"


def by_token(conn, token):
    return conn.execute("SELECT * FROM bookings WHERE token=?", (token,)).fetchone()


# ---------------------------------------------------------------- slots
def _hm(s):
    h, m = s.split(":")
    return time(int(h), int(m))


def taken(conn, ignore_id=None, now=None):
    """(start, end) of every booked call of this account that hasn't ended (as of `now`, default the clock)."""
    from . import bookcal
    since = (now or datetime.now(timezone.utc)) - timedelta(days=1)
    rows = conn.execute("SELECT id, start_at, end_at FROM bookings WHERE status='booked' AND end_at >= ?",
                        (iso(since),)).fetchall()
    return [(parse(r["start_at"]), parse(r["end_at"])) for r in rows if r["id"] != ignore_id] + bookcal.busy(conn, since)


def slots(conn, cfg, now=None, ignore_id=None):
    """Free slot start times (UTC, ascending) for this campaign's booking page."""
    b = settings_for(cfg)["booking"]
    now = now or datetime.now(timezone.utc)
    tz = _zone(b["tz"], "UTC")
    dur, gap = timedelta(minutes=int(b["duration"])), timedelta(minutes=int(b["buffer"]))
    earliest = now + timedelta(hours=int(b["notice_hours"]))
    from . import bookcal
    busy = taken(conn, ignore_id, now)
    calls = [parse(r["start_at"]) for r in conn.execute(
        "SELECT id, start_at FROM bookings WHERE status='booked' AND end_at >= ?", (iso(now - timedelta(days=1)),))
        if r["id"] != ignore_id] + bookcal.manual_calls_per_day(conn, now - timedelta(days=1))
    per_day = {}
    for s in calls:                       # the daily limit counts calls, not time off or other busy times
        d = s.astimezone(tz).date()
        per_day[d] = per_day.get(d, 0) + 1
    out = []
    day = now.astimezone(tz).date()
    for _ in range(int(b["ahead_days"]) + 1):
        if day.weekday() in b["weekdays"] and per_day.get(day, 0) < int(b["daily_max"]):
            t = datetime.combine(day, _hm(b["start"]), tzinfo=tz)
            end = datetime.combine(day, _hm(b["end"]), tzinfo=tz)
            while t + dur <= end:
                u = t.astimezone(timezone.utc)
                if u >= earliest and not any(u < e + gap and s < u + dur + gap for s, e in busy):
                    out.append(u)
                t += dur + gap
        day += timedelta(days=1)
        if len(out) >= MAX_SLOTS:
            break
    return out[:MAX_SLOTS]


# ---------------------------------------------------------------- texts
def when(dt, tz):
    local = dt.astimezone(tz)
    return f"{local:%A %d %B %Y}, {local:%H:%M} ({tz.key if hasattr(tz, 'key') else tz})"


def _ics_text(s):
    return str(s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line):
    out, raw = [], line.encode()
    while len(raw) > 74:
        cut = 74
        while cut and (raw[cut] & 0xC0) == 0x80:      # don't split a UTF-8 character
            cut -= 1
        out.append(raw[:cut].decode())
        raw = b" " + raw[cut:]
    out.append(raw.decode())
    return "\r\n".join(out)


def ics(row, lead, cfg, cancelled=False):
    """A calendar file for the call (PUBLISH: any calendar app adds it; the same UID updates or cancels it)."""
    b = settings_for(cfg)["booking"]
    offer = cfg.get("offer", {})
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    fmt = lambda v: parse(v).strftime("%Y%m%dT%H%M%SZ")
    host = re.sub(r"^https?://", "", _base(cfg)).split("/")[0] or "adxlead"
    who = " and ".join(x for x in (offer.get("company"), lead["company"]) if x)
    desc = (f"Call link: {b['meeting_link']}\n" if b.get("meeting_link") else "") + f"Change or cancel: {_base(cfg)}/book/{row['token']}"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//AdxLead//Booking//EN", "CALSCALE:GREGORIAN",
             f"METHOD:{'CANCEL' if cancelled else 'PUBLISH'}", "BEGIN:VEVENT", f"UID:booking-{row['id']}-{row['token'][:10]}@{host}",
             f"SEQUENCE:{int(row['sequence'] or 0)}", f"DTSTAMP:{stamp}", f"DTSTART:{fmt(row['start_at'])}",
             f"DTEND:{fmt(row['end_at'])}", f"SUMMARY:{_ics_text(f'Call: {who}')}", f"DESCRIPTION:{_ics_text(desc)}",
             f"STATUS:{'CANCELLED' if cancelled else 'CONFIRMED'}"]
    if b.get("meeting_link"):
        lines.append(f"LOCATION:{_ics_text(b['meeting_link'])}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return ("\r\n".join(_fold(x) for x in lines) + "\r\n").encode()


# ---------------------------------------------------------------- telling people
def _mailbox(conn, lead, cfg):
    box = None
    if mailboxes.all_mailboxes(conn):
        box = mailboxes.pick_reply(conn, lead, (cfg.get("sending") or {}).get("reply_mailbox_ids") or [])
        if box is None and lead["mailbox_id"]:
            box = mailboxes.get(conn, lead["mailbox_id"])
    return mailboxes.creds(box, (cfg.get("sending") or {}).get("from_name")) if box is not None else None


def _mail_lead(conn, lead, cfg, subject, body, cal, sender=None):
    """Email the lead (from the mailbox their conversation uses, in the same thread) with the calendar file."""
    from . import mailer
    from .writer import short_signature
    last = conn.execute("SELECT message_id FROM messages WHERE lead_id=? AND kind='inbound' AND message_id IS NOT NULL "
                        "ORDER BY id DESC LIMIT 1", (lead["id"],)).fetchone()
    body = body + short_signature(cfg.get("offer", {}))
    extra = {"attachments": [(cal, "text", "calendar", "invite.ics")]}
    box = _mailbox(conn, lead, cfg)
    if box:
        extra["mailbox"] = box
    try:
        mid = (sender or mailer.send)(lead["email"], subject, body, last["message_id"] if last else None, **extra)
    except Exception as exc:
        log.warning("booking email to lead %s failed: %s", lead["id"], exc)
        db.add_message(conn, lead["id"], "booking", subject, body, status="escalated",
                       note=f"couldn't send the booking email: {str(exc)[:150]}")
        return False
    db.add_message(conn, lead["id"], "booking", subject, body, status="sent", sent_at=db.now(), message_id=mid)
    return True


def _tell_user(conn, cfg, subject, text, cal=None, email=True):
    """The user (account owner): Telegram if connected, and email (with the calendar file) when asked."""
    from . import telegram
    sent = telegram.notify(conn, db.account_id_of(conn), f"{subject}\n{text}")
    if email or not sent:
        notify.owner(subject, text, cfg, attachments=[(cal, "text", "calendar", "call.ics")] if cal else None)


def _lead_line(lead):
    return f"{lead['contact_name'] or lead['email']} ({lead['company']})"


# ---------------------------------------------------------------- booking, changing, cancelling
def book(conn, token, start, tz_name, note, cfg, now=None, sender=None):
    """Book (or move) the call for this link. Returns the booking row. Raises BookingError for the page."""
    now = now or datetime.now(timezone.utc)
    row = by_token(conn, token)
    if row is None:
        raise BookingError("This booking link doesn't work.")
    lead = db.get_lead(conn, row["lead_id"])
    s = settings_for(cfg)
    if s["mode"] != "booking":
        raise BookingError("Online booking is closed for now. Reply to the email and we'll find a time together.")
    if row["changes"] >= MAX_CHANGES:
        raise BookingError("This booking was changed too many times. Reply to the email to arrange the call.")
    try:
        chosen = parse(start)
    except (TypeError, ValueError):
        raise BookingError("Pick one of the times shown.") from None
    lead_tz = _zone(tz_name, s["booking"]["tz"])
    owner_tz = _zone(s["booking"]["tz"], "UTC")
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")                 # one booking at a time for this account: no double booking
    try:
        if chosen not in slots(conn, cfg, now, ignore_id=row["id"]):
            raise BookingError("That time was just taken. Please pick another one.")
        moved = row["status"] == "booked"
        end = chosen + timedelta(minutes=int(s["booking"]["duration"]))
        conn.execute("UPDATE bookings SET status='booked', start_at=?, end_at=?, lead_tz=?, note=?, changes=changes+1, "
                     "sequence=sequence+?, reminded_lead_at=NULL, reminded_owner_at=NULL, cancelled_by=NULL, prep=NULL, outcome=NULL, "
                     "outcome_asked_at=NULL, noshow_sent_at=NULL, noshow_followup_at=NULL, updated_at=? WHERE id=?",
                     (iso(chosen), iso(end), lead_tz.key, str(note or "").strip()[:500], 1 if moved else 0, iso(now), row["id"]))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    row = by_token(conn, token)
    if lead["status"] in ("new", "audited", "ready", "in_sequence", "replied", "interested", "nurture"):
        db.set_status(conn, lead["id"], "meeting_booked", "booked on the booking page")
    db.log_event(conn, lead["id"], "call_moved" if moved else "call_booked", iso(chosen))
    cal = ics(row, lead, cfg)
    link = s["booking"]["meeting_link"]
    offer = cfg.get("offer", {})
    _mail_lead(conn, lead, cfg, f"{'Moved' if moved else 'Confirmed'}: call with {offer.get('sender_name') or offer.get('company') or 'us'}",
               f"Hi {lead['contact_name'] or 'there'},\n\nYour {s['booking']['duration']}-minute call is "
               f"{'now ' if moved else ''}booked for {when(chosen, lead_tz)}.\n"
               + (f"Join here: {link}\n" if link else "We'll email you the call link before the call.\n")
               + f"\nThe calendar invite is attached. To change or cancel: {_base(cfg)}/book/{token}", cal, sender)
    _tell_user(conn, cfg, f"{'Call moved' if moved else 'New call booked'}: {lead['company']}",
               f"{_lead_line(lead)}\n{when(chosen, owner_tz)}" + (f"\nTheir note: {row['note']}" if row["note"] else "")
               + ("" if link else "\nNo call link is set in the campaign: send them one."), cal)
    return row


def cancel(conn, row, by, cfg, sender=None, reason=""):
    """Cancel a booked call (by 'lead' on the page or 'owner' in the dashboard) and tell the other side."""
    if row["status"] != "booked":
        raise BookingError("There's no booked call to cancel.")
    if "source" in row.keys() and row["source"] == "calendly" and by == "owner":
        raise BookingError("This call was booked on Calendly - cancel it in Calendly (AdxLead picks that up).")
    if by == "lead" and row["changes"] >= MAX_CHANGES:
        raise BookingError("This booking was changed too many times. Reply to the email instead.")
    cur = conn.execute("UPDATE bookings SET status='cancelled', cancelled_by=?, changes=changes+1, sequence=sequence+1, updated_at=? "
                       "WHERE id=? AND status='booked'", (by, db.now(), row["id"]))
    conn.commit()
    if cur.rowcount == 0:       # cancelled meanwhile (double click / two tabs): emails and status change happen once
        raise BookingError("There's no booked call to cancel.")
    row = conn.execute("SELECT * FROM bookings WHERE id=?", (row["id"],)).fetchone()
    lead = db.get_lead(conn, row["lead_id"])
    if lead["status"] == "meeting_booked":
        db.set_status(conn, lead["id"], "interested", f"call cancelled by the {'lead' if by == 'lead' else 'owner'}")
    db.log_event(conn, lead["id"], "call_cancelled", by)
    s = settings_for(cfg)
    lead_tz = _zone(row["lead_tz"], s["booking"]["tz"])
    cal = ics(row, lead, cfg, cancelled=True)
    start = parse(row["start_at"])
    if by == "owner":
        _mail_lead(conn, lead, cfg, "Call cancelled",
                   f"Hi {lead['contact_name'] or 'there'},\n\nI'm sorry, I have to cancel our call on {when(start, lead_tz)}."
                   + (f"\n{reason.strip()[:500]}" if reason.strip() else "")
                   + (f"\n\nYou can pick another time here: {_base(cfg)}/book/{row['token']}" if s["mode"] == "booking" else
                      "\n\nReply to this email and we'll find another time."), cal, sender)
    else:
        _mail_lead(conn, lead, cfg, "Call cancelled",
                   f"Hi {lead['contact_name'] or 'there'},\n\nYour call on {when(start, lead_tz)} is cancelled. "
                   f"If you'd like another time, pick one here: {_base(cfg)}/book/{row['token']}", cal, sender)
        _tell_user(conn, cfg, f"Call cancelled: {lead['company']}",
                   f"{_lead_line(lead)} cancelled the call on {when(start, _zone(s['booking']['tz'], 'UTC'))}.", cal)
    return row


# ---------------------------------------------------------------- reminders (every `work` run)
def tick(conn, cfg, now=None, sender=None):
    """Reminders: the lead 24 hours before (email, only if booked earlier than that), the user 1 hour before
    (Telegram, else email). Returns how many reminders went out."""
    from . import campaigns
    now = now or datetime.now(timezone.utc)
    n = 0
    rows = conn.execute("SELECT * FROM bookings WHERE status='booked' AND start_at > ? AND start_at <= ? "
                        "AND (reminded_lead_at IS NULL OR reminded_owner_at IS NULL)",
                        (iso(now), iso(now + LEAD_REMINDER))).fetchall()
    for row in rows:
        lead = db.get_lead(conn, row["lead_id"])
        if lead is None:
            continue
        lcfg = campaigns.for_lead(conn, cfg, lead)
        s = settings_for(lcfg)
        start = parse(row["start_at"])
        if row["reminded_lead_at"] is None:
            if start - parse(row["updated_at"]) > LEAD_REMINDER + timedelta(hours=1):
                link = s["booking"]["meeting_link"]
                _mail_lead(conn, lead, lcfg, "Reminder: our call tomorrow",
                           f"Hi {lead['contact_name'] or 'there'},\n\nA quick reminder of our call on "
                           f"{when(start, _zone(row['lead_tz'], s['booking']['tz']))}."
                           + (f"\nJoin here: {link}" if link else "")
                           + f"\n\nNeed another time? {_base(lcfg)}/book/{row['token']}", ics(row, lead, lcfg), sender)
                n += 1
            conn.execute("UPDATE bookings SET reminded_lead_at=? WHERE id=?", (iso(now), row["id"]))
        if row["reminded_owner_at"] is None and start - now <= OWNER_REMINDER:
            brief = ""
            if s["after_call"]["prep"]:
                try:
                    from . import callprep
                    brief = "\n\n" + callprep.build(conn, lead, cfg, row)["text"]
                except Exception as exc:
                    log.warning("Call brief failed for lead %s: %s", lead["id"], exc)
            _tell_user(conn, lcfg, f"Call in 1 hour: {lead['company']}",
                       f"{_lead_line(lead)} at {when(start, _zone(s['booking']['tz'], 'UTC'))}"
                       + (f"\nCall link: {s['booking']['meeting_link']}" if s["booking"]["meeting_link"] else "") + brief,
                       email=False)
            conn.execute("UPDATE bookings SET reminded_owner_at=? WHERE id=?", (iso(now), row["id"]))
            n += 1
        conn.commit()
    return n + after_calls(conn, cfg, now)


# ---------------------------------------------------------------- after the call (every `work` run)
def after_calls(conn, cfg, now=None):
    """Ask the user whether finished calls happened; follow up no-shows. Returns how many things were done."""
    from . import campaigns, nudge
    now = now or datetime.now(timezone.utc)
    n = 0
    for row in conn.execute("SELECT * FROM bookings WHERE status='booked' AND outcome IS NULL AND outcome_asked_at IS NULL "
                            "AND end_at <= ? AND end_at >= ?", (iso(now - ASK_AFTER), iso(now - ASK_WINDOW))).fetchall():
        lead = db.get_lead(conn, row["lead_id"])
        conn.execute("UPDATE bookings SET outcome_asked_at=? WHERE id=?", (iso(now), row["id"]))
        conn.commit()
        if lead is None:
            continue
        lcfg = campaigns.for_lead(conn, cfg, lead)
        if not settings_for(lcfg)["after_call"]["no_show"]:
            continue
        _tell_user(conn, lcfg, f"Did the call happen? {lead['company']}",
                   f"{_lead_line(lead)} - mark it on the lead page (Call happened / They didn't show): "
                   f"{notify.dashboard_link('/lead/' + str(lead['id']))}", email=False)
        n += 1
    for row in conn.execute("SELECT * FROM bookings WHERE status='booked' AND outcome='no_show' AND noshow_sent_at IS NOT NULL "
                            "AND noshow_sent_at <= ?", (iso(now - NOSHOW_FOLLOWUP),)).fetchall():
        lead = db.get_lead(conn, row["lead_id"])
        if lead is None or lead["status"] in ("meeting_booked", "proposal_sent", "won", "lost", "unsubscribed", "bounced", "nurture"):
            continue
        if nudge.replied_since(conn, lead["id"], row["noshow_sent_at"]):
            continue                                       # they answered: the reply flow takes over
        lcfg = campaigns.for_lead(conn, cfg, lead)
        if row["noshow_followup_at"] is None:
            link = rebook_link(conn, lead, lcfg, row)
            fallback = (f"{_hi(lead)}\n\nJust floating this up in case my last note got buried. "
                        + (f"If a call still makes sense, any time here works: {link}" if link else
                           "If a call still makes sense, reply with a day and time that suit you.")
                        + "\nIf now isn't the right time, no problem at all.")
            body, problems = nudge.write(conn, lead, lcfg, "A second, very short nudge after they missed a booked call and "
                                         "didn't answer the first note. One or two sentences, easy to say no.", fallback,
                                         link=link)
            nudge.queue(conn, lead, lcfg, "reply", "Re: finding another time", body, problems,
                        "No-show follow-up for " + lead["company"])
            conn.execute("UPDATE bookings SET noshow_followup_at=? WHERE id=?", (iso(now), row["id"]))
            conn.commit()
            n += 1
        elif parse(row["noshow_followup_at"]) <= now - NOSHOW_NURTURE and not nudge.replied_since(conn, lead["id"], row["noshow_followup_at"]):
            days = int(lcfg.get("sequence", {}).get("nurture_after_days", 90))
            db.update_lead(conn, lead["id"], next_action_at=iso(now + timedelta(days=days)), seq_step=4)
            db.set_status(conn, lead["id"], "nurture", "missed the call and didn't answer the follow-ups")
            n += 1
    return n


def _hi(lead):
    first = [w for w in [optout.plain_first(lead["contact_name"])] if w]
    return f"Hi {first[0]}," if first else "Hi,"


def rebook_link(conn, lead, cfg, row=None):
    """Where a lead picks a new time: their booking page, the user's own link, or "" (ask by email)."""
    s = settings_for(cfg)
    if s["mode"] == "booking" and row is not None:
        return f"{_base(cfg)}/book/{row['token']}"
    if s["mode"] == "link":
        return own_link(cfg.get("offer", {}))
    return ""


DATE_PROMISE = re.compile(r"\b(by|on|before|until|next)\s+(mon|tue|wed|thu|fri|sat|sun|\d{1,2}(st|nd|rd|th)?\b|jan|feb|mar|"
                          r"apr|may|jun|jul|aug|sep|oct|nov|dec|tomorrow|week|month)", re.I)


def recap(conn, lead, cfg, notes, next_step=""):
    """Call Recap: the user's notes become a short recap email (queued; a promised date always waits for approval)."""
    from . import nudge
    lines = [x.strip(" -*\t") for x in re.split(r"[\n;]+", notes or "") if x.strip(" -*\t")][:8]
    if not lines:
        return None
    text = "Call notes: " + "; ".join(lines) + (f". Next: {next_step}" if next_step else "")
    conn.execute("INSERT INTO notes (lead_id, body, created_at) VALUES (?,?,?)", (lead["id"], text, db.now()))
    conn.commit()
    from . import crm
    crm.note(conn, lead["id"], text)
    fallback = (f"{_hi(lead)}\n\nThanks for the call today. Quick recap:\n" + "\n".join(f"- {x}" for x in lines)
                + (f"\n\nNext step: {next_step.strip()}" if next_step.strip() else ""))
    body, problems = nudge.write(conn, lead, cfg, "A short thank-you and recap after today's call, from the owner's notes. "
                                 "Restate only what the notes say, then the next step exactly as given. No new promises.",
                                 fallback, context="Notes: " + "; ".join(lines) + f"\nNext step: {next_step}")
    if DATE_PROMISE.search(body) or DATE_PROMISE.search(next_step or ""):
        problems = list(problems) + ["promises a date: check it first"]
    return nudge.queue(conn, lead, cfg, "reply", "Thanks for today - quick recap", body, problems,
                       "Call recap for " + lead["company"])


def set_outcome(conn, row, outcome, cfg, now=None, notes="", next_step=""):
    """The user says whether a finished call happened. A no-show queues the recovery email; a held call with notes
    queues the Call Recap. Returns the row."""
    from . import campaigns, nudge
    now = now or datetime.now(timezone.utc)
    if outcome not in OUTCOMES:
        raise BookingError("Choose: the call happened, or they didn't show.")
    if row["status"] != "booked" or not row["start_at"] or parse(row["start_at"]) > now:
        raise BookingError("Only a booked call that has started can be marked.")
    if row["outcome"]:
        raise BookingError("This call is already marked.")
    conn.execute("UPDATE bookings SET outcome=?, outcome_asked_at=COALESCE(outcome_asked_at, ?) WHERE id=?",
                 (outcome, iso(now), row["id"]))
    conn.commit()
    lead = db.get_lead(conn, row["lead_id"])
    db.log_event(conn, lead["id"], "call_held" if outcome == "held" else "call_no_show", row["start_at"])
    if outcome == "held":
        from . import crm
        crm.enqueue(conn, lead["id"], "stage", "meeting_done")
    if outcome == "held" and (notes or "").strip():
        from . import campaigns as _c
        recap(conn, lead, _c.for_lead(conn, cfg, lead), str(notes)[:2000], str(next_step or "")[:300])
    if outcome == "no_show":
        lcfg = campaigns.for_lead(conn, cfg, lead)
        if lead["status"] == "meeting_booked":
            db.set_status(conn, lead["id"], "interested", "didn't show up for the call")
        if settings_for(lcfg)["after_call"]["no_show"]:
            link = rebook_link(conn, lead, lcfg, row)
            fallback = (f"{_hi(lead)}\n\nLooks like today's call didn't work out - no problem, things come up.\n"
                        + (f"If it's still useful, you can pick a new time here: {link}" if link else
                           "If it's still useful, reply with a day and time that suit you and I'll set it up.")
                        + "\nOr just reply with what you need and I'll answer by email.")
            body, problems = nudge.write(conn, lead, lcfg, "They booked a call and didn't show up today. Friendly, no "
                                         "blame, assume something came up; offer a new time and the option to just "
                                         "answer by email.", fallback, link=link)
            nudge.queue(conn, lead, lcfg, "reply", "Missed you today", body, problems, "No-show email for " + lead["company"])
            conn.execute("UPDATE bookings SET noshow_sent_at=? WHERE id=?", (iso(now), row["id"]))
            conn.commit()
    return conn.execute("SELECT * FROM bookings WHERE id=?", (row["id"],)).fetchone()


def upcoming(conn, days=30, now=None):
    """Booked calls from now on (for the dashboard)."""
    now = now or datetime.now(timezone.utc)
    rows = conn.execute(
        "SELECT b.id, b.lead_id, b.start_at, b.end_at, b.lead_tz, b.note, l.company, l.contact_name, l.email, c.name AS campaign "
        "FROM bookings b JOIN leads l ON l.id=b.lead_id LEFT JOIN campaigns c ON c.id=b.campaign_id "
        "WHERE b.status='booked' AND b.end_at >= ? AND b.start_at <= ? ORDER BY b.start_at",
        (iso(now), iso(now + timedelta(days=days)))).fetchall()
    return [dict(r) for r in rows]
