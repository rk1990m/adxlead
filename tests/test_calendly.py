"""Calendly as a campaign's calendar: meetings become bookings so the brief, the 1-hour reminder and the no-show
follow-up work. A stand-in Calendly API in memory."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from salesagent import booking, calendly, campaigns, db
from test_api import Api, client, seed  # noqa: F401  (fixture)
from test_campaigns import add_campaign

NOW = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)
TOKEN = "eyJraWQiOiJ0ZXN0LWNhbGVuZGx5LXRva2VuIn0.test"


class Resp:
    def __init__(self, code, data):
        self.status_code, self._d = code, data

    def json(self):
        return self._d


class FakeCalendly:
    def __init__(self):
        start = NOW + timedelta(days=1)
        self.events = {"active": [{"uri": "https://api.calendly.com/scheduled_events/EV1", "name": "Intro call",
                                   "start_time": start.strftime("%Y-%m-%dT%H:%M:%S.000000Z"),
                                   "end_time": (start + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%S.000000Z")},
                                  {"uri": "https://api.calendly.com/scheduled_events/EV2", "name": "Intro call",
                                   "start_time": start.strftime("%Y-%m-%dT%H:%M:%S.000000Z"),
                                   "end_time": (start + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%S.000000Z")}],
                       "canceled": []}
        self.invitees = {"EV1": [{"email": "Sara@PixelAgency.example", "timezone": "Europe/London"}],
                         "EV2": [{"email": "stranger@nowhere.example"}]}
        self.calls = []

    def request(self, method, url, params=None, headers=None, timeout=None):
        self.calls.append(url)
        if headers.get("Authorization") != f"Bearer {TOKEN}":
            return Resp(401, {"title": "Unauthenticated"})
        path = url.replace(calendly.API, "")
        if path == "/users/me":
            return Resp(200, {"resource": {"uri": "https://api.calendly.com/users/U1", "name": "Zara", "email": "zara@pixelhelp.example",
                                           "scheduling_url": "https://calendly.com/zara"}})
        if path == "/scheduled_events":
            assert params["user"] == "https://api.calendly.com/users/U1" and params["min_start_time"].endswith("Z")
            return Resp(200, {"collection": self.events[params["status"]], "pagination": {"next_page_token": None}})
        if path.startswith("/scheduled_events/") and path.endswith("/invitees"):
            return Resp(200, {"collection": self.invitees[path.split("/")[2]]})
        return Resp(404, {})


@pytest.fixture
def cal(monkeypatch):
    monkeypatch.setenv("ADXLEAD_MASTER_KEY", __import__("cryptography.fernet", fromlist=["Fernet"]).Fernet.generate_key().decode())
    fake = FakeCalendly()
    monkeypatch.setattr(calendly.net, "session", fake)
    return fake


def test_calendly_meetings_become_bookings_only_for_calendly_campaigns(conn, cfg, cal):
    campaigns.ensure_default(conn, cfg)
    adx = add_campaign(conn, name="Own calendar", settings={})
    cid = add_campaign(conn, name="Pixel Help", settings={"interest": {"calendar": "calendly"}})
    sara = seed(conn, company="Pixel Agency", email="sara@pixelagency.example", domain="pixelagency.example",
                status="interested", campaign_id=cid)
    seed(conn, company="Other", email="stranger@nowhere.example", domain="nowhere.example", campaign_id=adx, status="interested")
    with pytest.raises(calendly.CalendlyError):
        calendly.connect(conn, "short")
    st = calendly.connect(conn, TOKEN)
    assert st["connected"] and st["name"] == "Zara" and st["campaigns"] == ["Pixel Help"]
    assert TOKEN not in (db.get_setting(conn, "env:CALENDLY_TOKEN") or "")
    assert calendly.sync(conn, cfg, now=NOW) == {"new": 1, "moved": 0, "cancelled": 0}
    row = conn.execute("SELECT * FROM bookings WHERE source='calendly'").fetchone()
    assert row["lead_id"] == sara and row["status"] == "booked" and row["lead_tz"] == "Europe/London"
    assert row["reminded_lead_at"] and not row["reminded_owner_at"]          # Calendly reminds the invitee itself
    assert db.get_lead(conn, sara)["status"] == "meeting_booked"
    assert conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1   # the other campaign uses AdxLead's calendar
    assert calendly.sync(conn, cfg, now=NOW) == {"new": 0, "moved": 0, "cancelled": 0}   # never twice
    later = NOW + timedelta(days=2)
    cal.events["active"][0].update(start_time=later.strftime("%Y-%m-%dT%H:%M:%S.000000Z"),
                                   end_time=(later + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%S.000000Z"))
    assert calendly.sync(conn, cfg, now=NOW)["moved"] == 1
    with pytest.raises(booking.BookingError, match="Calendly"):
        booking.cancel(conn, conn.execute("SELECT * FROM bookings").fetchone(), "owner", cfg)
    cal.events["canceled"] = [cal.events["active"].pop(0)]
    assert calendly.sync(conn, cfg, now=NOW)["cancelled"] == 1
    assert db.get_lead(conn, sara)["status"] == "interested"


def test_owner_reminder_and_no_show_question_work_for_calendly_calls(conn, cfg, cal, monkeypatch):
    told = []
    monkeypatch.setattr(booking, "_tell_user", lambda c, lcfg, subject, text, cal=None, email=True: told.append(subject))
    campaigns.ensure_default(conn, cfg)
    cid = add_campaign(conn, name="Pixel Help", settings={"interest": {"calendar": "calendly"}})
    seed(conn, company="Pixel Agency", email="sara@pixelagency.example", domain="pixelagency.example", status="interested",
         campaign_id=cid)
    calendly.connect(conn, TOKEN)
    calendly.sync(conn, cfg, now=NOW)
    start = NOW + timedelta(days=1)
    booking.tick(conn, cfg, now=start - timedelta(minutes=50))
    assert any("Pixel Agency" in s or "call" in s.lower() for s in told)
    booking.after_calls(conn, cfg, now=start + timedelta(minutes=50))
    assert any(s.startswith("Did the call happen?") for s in told)


def test_bad_token_is_reported_not_crashing(conn, cfg, cal):
    campaigns.ensure_default(conn, cfg)
    add_campaign(conn, name="Pixel Help", settings={"interest": {"calendar": "calendly"}})
    calendly.connect(conn, TOKEN)
    from salesagent import settings_store as ss
    db.set_setting(conn, "env:CALENDLY_TOKEN", ss.crypto.encrypt("revoked-token-123456789"))
    assert calendly.sync(conn, cfg, now=NOW) == {"new": 0, "moved": 0, "cancelled": 0}
    assert "revoked" in calendly.status(conn)["error"]


def test_calendly_routes_and_campaign_choice(client, cal):  # noqa: F811
    a = Api(client)
    assert a.get("/calendly").get_json()["connected"] is False
    assert a.post("/calendly/connect", {"token": "x"}).status_code == 400
    assert a.post("/calendly/connect", {"token": TOKEN}).get_json()["connected"] is True
    r = a.post("/campaigns", {"name": "Pixel Help", "settings": {"interest": {"mode": "link", "calendar": "calendly"}}})
    assert r.get_json()["campaign"]["settings"]["interest"]["calendar"] == "calendly"
    assert a.post("/calendly/sync").status_code == 200
    assert a.post("/calendly/disconnect", {}).status_code == 400
    assert a.post("/calendly/disconnect", {"confirm": True}).get_json()["connected"] is False
