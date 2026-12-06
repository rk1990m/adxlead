"""The calendar: calls added by hand, time off, busy times from the user's own calendar, and the private feed."""
from datetime import datetime, timedelta, timezone

import pytest

from salesagent import bookcal, booking, campaigns, db
from test_api import Api, client  # noqa: F401  (fixture)
from test_isolation import sign_in_as

NOW = datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc)      # Monday 08:30 in India

ICS = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:test
BEGIN:VEVENT
UID:a
DTSTART:20261207T053000Z
DTEND:20261207T063000Z
SUMMARY:Secret dentist
END:VEVENT
BEGIN:VEVENT
UID:b
DTSTART;TZID=Asia/Kolkata:20261208T150000
DTEND;TZID=Asia/Kolkata:20261208T160000
RRULE:FREQ=WEEKLY;COUNT=3
SUMMARY:Weekly
END:VEVENT
BEGIN:VEVENT
UID:c
DTSTART;VALUE=DATE:20261210
DTEND;VALUE=DATE:20261211
SUMMARY:Holiday
END:VEVENT
BEGIN:VEVENT
UID:d
DTSTART:20261209T050000Z
DTEND:20261209T060000Z
TRANSP:TRANSPARENT
SUMMARY:Free
END:VEVENT
BEGIN:VEVENT
UID:e
DTSTART:20261209T070000Z
DTEND:20261209T080000Z
STATUS:CANCELLED
END:VEVENT
END:VCALENDAR
"""


class R:
    status_code = 200
    content = ICS.encode()


def test_parse_busy_expands_and_skips_free():
    got = bookcal.parse_busy(ICS, NOW)
    assert (datetime(2026, 12, 7, 5, 30, tzinfo=timezone.utc), datetime(2026, 12, 7, 6, 30, tzinfo=timezone.utc)) in got
    weekly = [s for s, _ in got if s.hour == 9 and s.minute == 30]     # 15:00 India = 09:30 UTC
    assert len(weekly) == 3
    assert (datetime(2026, 12, 10, tzinfo=timezone.utc), datetime(2026, 12, 11, tzinfo=timezone.utc)) in got
    assert len(got) == 5                                                # free + cancelled left out
    with pytest.raises(bookcal.CalendarError):
        bookcal.parse_busy("not a calendar", NOW)


def test_busy_blocks_and_time_off_close_slots(conn, cfg, monkeypatch):
    campaigns.ensure_default(conn, cfg)
    monkeypatch.setattr(bookcal.net, "fetch_page", lambda url, **k: R())
    lcfg = {"interest": {"mode": "booking", "booking": {"tz": "Asia/Kolkata", "start": "10:00", "end": "18:00", "duration": 30,
            "buffer": 0, "notice_hours": 0, "ahead_days": 5, "daily_max": 3, "weekdays": [0, 1, 2, 3, 4]}}}
    before = booking.slots(conn, lcfg, NOW)
    eleven = datetime(2026, 12, 7, 5, 30, tzinfo=timezone.utc)          # 11:00 India, busy in their calendar
    assert eleven in before
    with pytest.raises(bookcal.CalendarError):
        bookcal.connect_busy(conn, "http://calendar.example/x.ics")
    assert bookcal.connect_busy(conn, "webcal://calendar.example/private.ics", NOW) == 5
    assert "secret" not in str(conn.execute("SELECT * FROM calendar_busy").fetchall()).lower()   # no titles kept
    raw = conn.execute("SELECT busy_url FROM calendar_settings").fetchone()[0]
    assert "calendar.example" not in raw                                # stored encrypted
    bookcal.add_block(conn, "off", "2026-12-08T04:30:00Z", "2026-12-08T12:30:00Z", "Day off")
    after = booking.slots(conn, lcfg, NOW)
    assert eleven not in after
    assert not [s for s in after if s.date() == datetime(2026, 12, 8).date()]          # whole day off
    assert not [s for s in after if s.date() == datetime(2026, 12, 10).date()]         # all-day event
    # three hand-added calls fill the daily limit; time off doesn't count toward it
    for h in (4, 5, 6):
        bookcal.add_block(conn, "call", f"2026-12-11T0{h}:30:00Z", f"2026-12-11T0{h}:45:00Z", "Call")
    assert not [s for s in booking.slots(conn, lcfg, NOW) if s.date() == datetime(2026, 12, 11).date()]
    with pytest.raises(bookcal.CalendarError):
        bookcal.add_block(conn, "off", "2026-12-08T10:00:00Z", "2026-12-08T09:00:00Z")
    bookcal.disconnect_busy(conn)
    assert conn.execute("SELECT COUNT(*) FROM calendar_busy").fetchone()[0] == 0


def test_refresh_keeps_old_times_on_failure(conn, monkeypatch):
    monkeypatch.setattr(bookcal.net, "fetch_page", lambda url, **k: R())
    bookcal.connect_busy(conn, "https://calendar.example/p.ics", NOW)

    def boom(url, **k):
        raise OSError("down")
    monkeypatch.setattr(bookcal.net, "fetch_page", boom)
    assert bookcal.refresh_busy(conn, NOW + timedelta(minutes=5)) is None        # too soon: not even tried
    bookcal.refresh_busy(conn, NOW + timedelta(minutes=20), force=True)
    assert conn.execute("SELECT COUNT(*) FROM calendar_busy").fetchone()[0] == 5
    assert "reach your calendar" in conn.execute("SELECT busy_error FROM calendar_settings").fetchone()[0]


def test_calendar_routes_and_feed(client):  # noqa: F811
    a = Api(client)
    r = client.post("/api/v1/calendar/blocks", json={"kind": "off", "start": "2026-12-20T04:30:00Z",
                    "end": "2026-12-20T06:30:00Z", "title": "Dentist"}, headers=a.h())
    assert r.status_code == 200, r.get_json()
    got = client.get("/api/v1/calendar?from=2026-12-14T00:00:00Z&to=2026-12-28T00:00:00Z").get_json()
    assert [e["title"] for e in got["events"]] == ["Dentist"] and got["feed_url"] is None
    feed = client.post("/api/v1/calendar/feed", headers=a.h()).get_json()["feed_url"]
    path = feed[feed.index("/cal/"):]
    body = client.get(path)
    assert body.status_code == 200 and body.mimetype == "text/calendar" and "SUMMARY:Dentist" in body.get_data(as_text=True)
    assert client.get("/cal/wrong-token.ics").status_code == 404
    new = client.post("/api/v1/calendar/feed", headers=a.h()).get_json()["feed_url"]
    assert client.get(path).status_code == 404 and client.get(new[new.index("/cal/"):]).status_code == 200   # old link stops
    assert client.get("/api/v1/calendar?from=2026-01-01T00:00:00Z&to=2026-06-01T00:00:00Z").status_code == 400


def test_calendar_is_per_account(client):  # noqa: F811
    from salesagent.config import tenant_config
    from salesagent.web import app as webapp
    a = Api(client)
    owner = webapp.conn()
    bookcal.add_block(owner, "off", "2026-12-20T04:30:00Z", "2026-12-20T06:30:00Z", "Owner private")
    owner_feed = bookcal.new_feed(owner)
    pc = webapp.platform_conn()
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'Customer', 'starter', ?, 'active')", (db.now(),))
    pc.commit()
    tc = db.connect_tenant(2, webapp.app.config["DB_PATH"])
    campaigns.ensure_default(tc, tenant_config())
    tc.commit()
    h = sign_in_as(client, 2)
    got = client.get("/api/v1/calendar?from=2026-12-14T00:00:00Z&to=2026-12-28T00:00:00Z").get_json()
    assert got["events"] == []
    feed = client.post("/api/v1/calendar/feed", headers=h).get_json()["feed_url"]
    text = client.get(feed[feed.index("/cal/"):]).get_data(as_text=True)
    assert "Owner private" not in text
    assert "Owner private" in client.get(f"/cal/{owner_feed}.ics").get_data(as_text=True)    # the owner's own link
    assert a
