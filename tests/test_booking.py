"""How campaigns answer interested people, AdxLead's booking page, reminders and Telegram notifications."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from salesagent import booking, campaigns, db, mailer, notify, telegram
from salesagent.schedule import iso, parse
from salesagent.web import app as webapp
from test_api import Api, client, seed  # noqa: F401  (fixture)

MON_0930_IST = datetime(2026, 12, 7, 4, 0, tzinfo=timezone.utc)      # Monday 09:30 in India
HOURS = {"duration": 30, "weekdays": [0, 1, 2, 3, 4], "start": "10:00", "end": "12:00", "tz": "Asia/Kolkata",
         "buffer": 0, "notice_hours": 2, "ahead_days": 7, "daily_max": 3, "meeting_link": "https://meet.example/zara"}


def cfg_with(mode="booking", plan=None, **b):
    c = {"offer": {"company": "Cloudesk Work", "sender_name": "Zara", "booking_link": ""},
         "interest": {"mode": mode, "booking": {**HOURS, **b}}, "_campaign": {"id": 1}}
    if plan:
        c["_plan"] = plan
    return c


def test_clean_validates():
    out = booking.clean({"mode": "booking", "instructions": "x" * 2000, "booking": HOURS})
    assert out["mode"] == "booking" and len(out["instructions"]) == 1000 and out["booking"]["tz"] == "Asia/Kolkata"
    for bad in ({"mode": "fax"}, {"booking": {**HOURS, "end": "09:00"}}, {"booking": {**HOURS, "tz": "Mars/Base"}},
                {"booking": {**HOURS, "meeting_link": "http://zoom.example"}}, {"mode": "booking", "booking": {**HOURS, "weekdays": []}}):
        with pytest.raises(ValueError):
            booking.clean(bad)
    assert booking.clean({})["booking"]["duration"] == 30            # empty = defaults


def test_effective_mode(monkeypatch):
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    assert booking.settings_for(cfg_with()) | {"booking": None} == {"mode": "ask_time", "instructions": "", "booking": None,
                                                                   "needs_domain": True,   # no link domain: no booking page
                                                                   "after_call": booking.AFTER_CALL, "calendar": "adxlead"}
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://link.zara.example")
    base = {"offer": {"booking_link": "https://cal.com/zara"}}
    assert booking.settings_for(base)["mode"] == "link"
    assert booking.settings_for({"offer": {"booking_link": "https://calendly.com/your-link/15min"}})["mode"] == "ask_time"
    assert booking.settings_for(cfg_with())["mode"] == "booking"
    assert booking.settings_for(cfg_with(plan={"booking": False}))["mode"] == "ask_time"     # the trial
    assert booking.settings_for(cfg_with("link"))["mode"] == "ask_time"                       # no own link set


def test_slots_follow_hours_notice_and_bookings(conn):
    lid = seed(conn)
    cfg = cfg_with()
    s = booking.slots(conn, cfg, MON_0930_IST)
    first = s[0].astimezone(booking._zone("Asia/Kolkata"))
    assert (first.hour, first.minute) == (11, 30)          # 2 hours notice from 09:30; 11:30 is the last slot today
    assert all(t.astimezone(booking._zone("Asia/Kolkata")).weekday() < 5 for t in s)
    tue = lambda lst: [t for t in lst if t.astimezone(booking._zone("Asia/Kolkata")).date().isoformat() == "2026-12-08"]
    assert len(tue(s)) == 4                                 # 10:00-12:00 in 30-minute calls
    # a booked call takes its slot (and nothing overlaps it)
    row = booking.invite(conn, db.get_lead(conn, lid), cfg)
    taken = [t for t in s if t.astimezone(booking._zone("Asia/Kolkata")).date().isoformat() == "2026-12-08"][0]
    conn.execute("UPDATE bookings SET status='booked', start_at=?, end_at=? WHERE id=?",
                 (iso(taken), iso(taken + timedelta(minutes=30)), row["id"]))
    assert taken not in booking.slots(conn, cfg, MON_0930_IST)
    # the daily maximum (3) closes the day once reached
    for i, t in enumerate(tue(s)[1:3]):
        other = booking.invite(conn, db.get_lead(conn, seed(conn, company=f"C{i}", domain=f"c{i}.example", email=f"x@c{i}.example")), {**cfg, "_campaign": {"id": 9 + i}})
        conn.execute("UPDATE bookings SET status='booked', start_at=?, end_at=? WHERE id=?", (iso(t), iso(t + timedelta(minutes=30)), other["id"]))
    assert tue(booking.slots(conn, cfg, MON_0930_IST)) == []


def test_prompt_and_rule_reply_per_mode(conn, monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://link.zara.example")
    lead = db.get_lead(conn, seed(conn))
    assert "https://link.zara.example/book/" in booking.prompt_lines(conn, lead, cfg_with())
    assert "ask which day" in booking.prompt_lines(conn, lead, cfg_with("ask_time"))
    assert "Don't suggest a call" in booking.prompt_lines(conn, lead, cfg_with("email_only"))
    c = cfg_with("email_only")
    c["interest"]["instructions"] = "Ask about their team size first."
    assert "team size" in booking.prompt_lines(conn, lead, c)
    assert "/book/" in booking.rule_reply(conn, lead, cfg_with()) and "?" in booking.rule_reply(conn, lead, cfg_with("ask_time"))
    assert booking.invite(conn, lead, cfg_with())["id"] == booking.invite(conn, lead, cfg_with())["id"]   # one link per lead


def test_ics_is_a_calendar_file(conn):
    lead = db.get_lead(conn, seed(conn))
    row = booking.invite(conn, lead, cfg_with())
    conn.execute("UPDATE bookings SET status='booked', start_at='2026-12-08T05:00:00+00:00', end_at='2026-12-08T05:30:00+00:00' WHERE id=?", (row["id"],))
    text = booking.ics(conn.execute("SELECT * FROM bookings WHERE id=?", (row["id"],)).fetchone(), lead, cfg_with()).decode()
    assert text.startswith("BEGIN:VCALENDAR") and "DTSTART:20261208T050000Z" in text and "\r\n" in text
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))


# ---------------------------------------------------------------- the public page, end to end
@pytest.fixture
def page(client, monkeypatch):  # noqa: F811
    sent, told = [], []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body, irt=None, **kw: sent.append((to, subject, body, kw)) or "<m@x>")
    monkeypatch.setattr(notify, "owner", lambda subject, body, cfg=None, **kw: told.append((subject, body, kw)) or True)
    a = Api(client)
    c = webapp.conn()
    cid = campaigns.default_id(c)
    s = json.loads(campaigns.get(c, cid)["settings"] or "{}")
    s["interest"] = {"mode": "booking", "booking": {**HOURS, "notice_hours": 0, "ahead_days": 14, "daily_max": 8,
                                                    "weekdays": [0, 1, 2, 3, 4, 5, 6], "start": "00:00", "end": "23:30"}}
    c.execute("UPDATE campaigns SET settings=? WHERE id=?", (json.dumps(s), cid))
    c.commit()
    lid = seed(c, contact_name="Jane", email="jane@acme.example")
    lcfg = campaigns.for_lead(c, webapp.cfg(), db.get_lead(c, lid))
    row = booking.invite(c, db.get_lead(c, lid), lcfg)
    return {"a": a, "c": c, "lid": lid, "cfg": lcfg, "token": row["token"], "sent": sent, "told": told, "client": client}


def test_lead_books_moves_and_cancels(page):
    cl, c, tok = page["client"], page["c"], page["token"]
    r = cl.get(f"/book/{tok}")
    assert r.status_code == 200 and b"Book a call" in r.data and b'name="start"' in r.data
    free = booking.slots(c, page["cfg"])
    r = cl.post(f"/book/{tok}", data={"start": iso(free[1]), "tz": "Europe/London", "note": "pricing <b>please</b>"})
    assert r.status_code == 303
    row = booking.by_token(c, tok)
    assert row["status"] == "booked" and parse(row["start_at"]) == free[1] and row["lead_tz"] == "Europe/London"
    assert db.get_lead(c, page["lid"])["status"] == "meeting_booked"
    to, subject, body, kw = page["sent"][-1]
    assert to == "jane@acme.example" and subject.startswith("Confirmed") and "https://meet.example/zara" in body
    assert kw["attachments"][0][2] == "calendar"
    assert page["told"] and "New call booked" in page["told"][-1][0] and page["told"][-1][2]["attachments"]
    r = cl.get(f"/book/{tok}?done=booked")
    assert b"Your call" in r.data and b"&lt;b&gt;please" in r.data                   # the note is escaped
    cl.post(f"/book/{tok}", data={"start": iso(free[3]), "tz": "Europe/London"})       # move it
    row = booking.by_token(c, tok)
    assert parse(row["start_at"]) == free[3] and row["sequence"] == 1 and page["sent"][-1][1].startswith("Moved")
    cl.post(f"/book/{tok}", data={"action": "cancel"})
    assert booking.by_token(c, tok)["status"] == "cancelled" and db.get_lead(c, page["lid"])["status"] == "interested"


def test_no_double_booking_and_bad_input(page):
    cl, c = page["client"], page["c"]
    free = booking.slots(c, page["cfg"])
    cl.post(f"/book/{page['token']}", data={"start": iso(free[0]), "tz": "Asia/Kolkata"})
    other = seed(c, company="Beta", domain="beta.example", email="b@beta.example")
    tok2 = booking.invite(c, db.get_lead(c, other), page["cfg"])["token"]
    r = cl.post(f"/book/{tok2}", data={"start": iso(free[0]), "tz": "Asia/Kolkata"})
    assert r.status_code == 409 and b"just taken" in r.data
    assert cl.post(f"/book/{tok2}", data={"start": "not-a-time"}).status_code == 409
    assert cl.get("/book/nonexistent-token-123").status_code == 404


def test_changes_are_capped(page):
    c = page["c"]
    c.execute("UPDATE bookings SET changes=? WHERE token=?", (booking.MAX_CHANGES, page["token"]))
    c.commit()
    r = page["client"].post(f"/book/{page['token']}", data={"start": iso(booking.slots(c, page["cfg"])[0])})
    assert r.status_code == 409 and b"changed too many times" in r.data and b"Book this time" not in r.data


def test_owner_cancel_needs_confirm_and_emails_lead(page):
    c, a = page["c"], page["a"]
    page["client"].post(f"/book/{page['token']}", data={"start": iso(booking.slots(c, page["cfg"])[0])})
    items = a.get("/bookings").get_json()["items"]
    assert len(items) == 1 and items[0]["company"] == "Acme Dental"
    assert a.post(f"/bookings/{items[0]['id']}/cancel", {}).status_code == 400
    assert a.post(f"/bookings/{items[0]['id']}/cancel", {"confirm": True, "reason": "Travelling"}).status_code == 200
    assert "Travelling" in page["sent"][-1][2] and a.get("/bookings").get_json()["items"] == []


def test_reminders(conn, monkeypatch):
    sent, told = [], []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body, irt=None, **kw: sent.append(subject) or "<m@x>")
    monkeypatch.setattr(notify, "owner", lambda subject, body, cfg=None, **kw: told.append(subject) or True)
    cfg = cfg_with()
    lid = seed(conn, contact_name="Jane", email="jane@acme.example")
    monkeypatch.setattr(campaigns, "for_lead", lambda c, base, lead: cfg)
    row = booking.invite(conn, db.get_lead(conn, lid), cfg)
    start = MON_0930_IST + timedelta(hours=20)
    conn.execute("UPDATE bookings SET status='booked', start_at=?, end_at=?, updated_at=? WHERE id=?",
                 (iso(start), iso(start + timedelta(minutes=30)), iso(MON_0930_IST - timedelta(days=2)), row["id"]))
    conn.commit()
    assert booking.tick(conn, cfg, MON_0930_IST) == 1 and sent == ["Reminder: our call tomorrow"] and not told
    assert booking.tick(conn, cfg, MON_0930_IST + timedelta(minutes=30)) == 0               # only once
    assert booking.tick(conn, cfg, start - timedelta(minutes=50)) == 1 and told == ["Call in 1 hour: Acme Dental"]
    assert booking.tick(conn, cfg, start - timedelta(minutes=20)) == 0


# ---------------------------------------------------------------- Telegram
class FakeTelegram:
    def __init__(self):
        self.calls, self.updates, self.fail_send = [], [], None

    def __call__(self, url, json=None, timeout=None):
        method = url.rsplit("/", 1)[-1]
        self.calls.append((method, json))
        result = {"getMe": {"username": "AdxLeadBot"}, "getUpdates": self.updates, "sendMessage": {"message_id": 1}}[method]
        ok = not (method == "sendMessage" and self.fail_send)
        return type("R", (), {"json": lambda s: {"ok": ok, "result": result, "description": self.fail_send}})()


def test_telegram_connects_with_one_time_code_and_sends_only_to_that_account(conn, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:secret")
    fake = FakeTelegram()
    url = telegram.start_link(conn, 2, http_post=fake)
    assert url.startswith("https://t.me/AdxLeadBot?start=")
    code = url.split("start=")[1]
    assert conn.execute("SELECT code_hash FROM telegram_links").fetchone()[0] != code          # only the hash is kept
    fake.updates = [{"update_id": 5, "message": {"text": "/start wrongcodewrongcode1", "chat": {"id": 99, "type": "private"}}},
                    {"update_id": 6, "message": {"text": f"/start {code}", "chat": {"id": 42, "type": "private", "first_name": "Rohit"}}},
                    {"update_id": 7, "message": {"text": f"/start {code}", "chat": {"id": 77, "type": "group"}}}]
    assert telegram.poll(conn, http_post=fake) == [2]
    assert telegram.chat_of(conn, 2)["chat_id"] == "42" and telegram.chat_of(conn, 1) is None
    assert db.get_setting(conn, "telegram_offset") == "7"
    assert telegram.notify(conn, 2, "New call", http_post=fake) and fake.calls[-1][1]["chat_id"] == "42"
    assert not telegram.notify(conn, 1, "not connected", http_post=fake)
    fake.fail_send = "Forbidden: bot was blocked by the user"
    assert not telegram.notify(conn, 2, "x", http_post=fake) and telegram.chat_of(conn, 2) is None   # blocked: disconnected


def test_telegram_api_and_token_never_leaks(client, monkeypatch):  # noqa: F811
    a = Api(client)
    assert a.get("/telegram").get_json() == {"available": False, "connected": False, "name": "", "since": None}
    assert a.post("/telegram/link").status_code == 400
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:topsecret")
    monkeypatch.setattr(telegram.net, "post", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("https://api.telegram.org/bot123:topsecret/getMe")))
    r = a.post("/telegram/link")
    assert r.status_code == 502 and "topsecret" not in r.get_data(as_text=True)


def test_campaign_saves_interest_settings(client):  # noqa: F811
    a = Api(client)
    camp = a.get("/campaigns").get_json()["items"][0]
    s = camp["settings"]
    s["interest"] = {"mode": "booking", "instructions": "Ask about team size", "booking": HOURS}
    r = a.patch(f"/campaigns/{camp['id']}", {"settings": s})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["campaign"]["settings"]["interest"]["mode"] == "booking"
    assert r.get_json()["campaign"]["interest_effective"] == "booking"
    s["interest"]["booking"] = {**HOURS, "meeting_link": "javascript:alert(1)"}
    assert a.patch(f"/campaigns/{camp['id']}", {"settings": s}).status_code == 400
    opts = a.get("/interest/options").get_json()
    assert opts["booking_allowed"] and [m["id"] for m in opts["modes"]] == list(booking.MODES)


def test_cancel_twice_with_a_stale_row_happens_once(page):
    """Two cancel posts at the same time both read the row as booked: only the first cancels and emails."""
    cl, c, tok = page["client"], page["c"], page["token"]
    free = booking.slots(c, page["cfg"])
    cl.post(f"/book/{tok}", data={"start": iso(free[1]), "tz": "Europe/London"})
    stale = booking.by_token(c, tok)
    booking.cancel(c, stale, "lead", page["cfg"])
    sent = len(page["sent"])
    with pytest.raises(booking.BookingError):
        booking.cancel(c, stale, "lead", page["cfg"])
    assert len(page["sent"]) == sent and booking.by_token(c, tok)["changes"] == 2
