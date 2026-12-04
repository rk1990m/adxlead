"""Send windows in the prospect's local time zone."""
import random
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

DEFAULT_TZ = "America/Chicago"


def lead_tz(cfg, lead):
    zones = cfg.get("sending", {}).get("timezones", {})
    country = (lead["country"] if lead and "country" in lead.keys() else None) or "US"
    return ZoneInfo(zones.get(country, DEFAULT_TZ))


def _t(s):
    h, m = s.split(":")
    return time(int(h), int(m))


def in_window(cfg, tz, now_utc):
    scfg = cfg.get("sending", {})
    local = now_utc.astimezone(tz)
    if scfg.get("weekdays_only", True) and local.weekday() >= 5:
        return False
    return _t(scfg.get("window_start", "09:00")) <= local.time() <= _t(scfg.get("window_end", "11:30"))


def next_send_time(cfg, tz, now_utc, rng=random):
    """Now if inside the window, else a random time in the next window."""
    if in_window(cfg, tz, now_utc):
        return now_utc
    scfg = cfg.get("sending", {})
    start, end = _t(scfg.get("window_start", "09:00")), _t(scfg.get("window_end", "11:30"))
    local = now_utc.astimezone(tz)
    day = local.date()
    for _ in range(8):
        candidate = datetime.combine(day, start, tzinfo=tz)
        weekday_ok = not scfg.get("weekdays_only", True) or candidate.weekday() < 5
        if weekday_ok and candidate > local:
            span = (datetime.combine(day, end) - datetime.combine(day, start)).seconds // 60
            offset = rng.randint(0, max(0, span - 20))
            return (candidate + timedelta(minutes=offset)).astimezone(timezone.utc)
        day += timedelta(days=1)
    return now_utc


def parse(ts):
    if not ts:
        return None
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
