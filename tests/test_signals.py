"""ATS job feeds, the address check, Radar, pipeline words and loss reasons. Cast: Sara, Meera, Hope, Ethan, Felix."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from salesagent import ats, auditor, campaigns, db, master, radar, sequencer, verify, words
from salesagent.schedule import iso
from test_api import Api, client, seed  # noqa: F401  (fixture)

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


class R:
    def __init__(self, data, code=200, text=""):
        self._d, self.status_code, self.text = data, code, text

    def json(self):
        return self._d


# ---------------------------------------------------------------- ATS
def test_board_found_only_on_their_own_site():
    assert ats.find_board('<a href="https://jobs.lever.co/pixelagency">Careers</a>') == ("lever", "pixelagency")
    assert ats.find_board('<iframe src="https://boards.greenhouse.io/embed/job_board?for=brightclinic">') == ("greenhouse", "brightclinic")
    assert ats.find_board('<a href="https://jobs.ashbyhq.com/steadyleaf">') == ("ashby", "steadyleaf")
    assert ats.find_board('<a href="https://apply.workable.com/quickfox/">') == ("workable", "quickfox")
    assert ats.find_board("<p>No careers page</p>") is None


def test_feeds_parse_and_timing():
    ms = lambda d: int((NOW - timedelta(days=d)).timestamp() * 1000)
    lever = [{"text": "Senior React Developer", "categories": {"location": "Remote"}, "createdAt": ms(6)},
             {"text": "Account Manager", "createdAt": ms(2)}, {"text": "Node.js Engineer", "createdAt": ms(40)}]
    sara = ats.signal(ats.parse("lever", lever), NOW)
    assert sara["dev_roles"] == ["Senior React Developer", "Node.js Engineer"] and sara["newest_days"] == 6 and sara["timing"] == 25
    meera = ats.signal(ats.parse("greenhouse", {"jobs": [{"title": "Front Desk Coordinator",
                                                          "first_published": (NOW - timedelta(days=3)).isoformat()}]}), NOW)
    assert meera["dev_roles"] == [] and meera["timing"] == 0 and meera["open_roles"] == 1
    ethan = ats.signal(ats.parse("ashby", {"jobs": [
        {"title": "Backend Engineer (Python)", "publishedAt": (NOW - timedelta(days=75)).isoformat()},
        {"title": "Hidden Role", "publishedAt": NOW.isoformat(), "isListed": False}]}), NOW)
    assert ethan["dev_roles"] == ["Backend Engineer (Python)"] and ethan["timing"] == 4
    assert ats.parse("lever", "garbage") == [] and ats.jobs("lever", "x", fetch=lambda *a, **k: R(None, 404)) == []


def test_auditor_reads_the_board_into_the_hiring_brief(conn, cfg, monkeypatch):
    home = '<html><body><a href="https://jobs.lever.co/pixelagency">Careers</a><a href="mailto:sara@pixelagency.example">x</a></body></html>'
    created = int((datetime.now(timezone.utc) - timedelta(days=5)).timestamp() * 1000)
    feed = [{"text": "Senior React Developer", "createdAt": created}]

    def fetch(url, timeout=15):
        if "api.lever.co" in url:
            return R(feed)
        return type("P", (), {"status_code": 200, "text": home, "url": url})()
    monkeypatch.setattr(auditor.net, "fetch_page", fetch)
    monkeypatch.setattr(auditor, "has_mx", lambda d: True)
    monkeypatch.setattr(ats.net, "fetch_page", fetch)
    cfg = {**cfg, "auditor": {**cfg.get("auditor", {}), "checks": ["hiring_brief"]}}
    monkeypatch.setattr(campaigns, "for_lead", lambda c, base, lead: cfg)
    lid = seed(conn, company="Pixel Agency", website="https://pixelagency.example", domain="pixelagency.example",
               email="sara@pixelagency.example", source="hiring", status="new")
    auditor.audit_lead(conn, db.get_lead(conn, lid), cfg)
    brief = db.latest_audit(conn, lid)["facts"]["hiring"]
    assert brief["ats"]["board"] == "lever" and brief["ats"]["dev_roles"] == ["Senior React Developer"]
    assert brief["ats"]["newest_days"] == 5 and "React" in brief["roles"]


# ---------------------------------------------------------------- address check
def test_address_check_switches_or_stops(conn, cfg, monkeypatch):
    monkeypatch.setenv("REOON_API_KEY", "k")
    monkeypatch.setenv("ZEROBOUNCE_API_KEY", "")   # another test may leave a saved key in the process env
    answers = {"sara@pixelagency.example": "safe", "info@brightclinic.example": "invalid", "meera@brightclinic.example": "catch_all",
               "felix@quickfox.example": "disposable"}
    calls = []

    def get(url, params=None, timeout=None):
        calls.append(params["email"])
        return R({"status": answers.get(params["email"], "unknown")})
    sara = seed(conn, company="Pixel Agency", email="sara@pixelagency.example", domain="pixelagency.example", status="ready")
    assert verify.gate(conn, cfg, db.get_lead(conn, sara), NOW, get) is True
    assert verify.gate(conn, cfg, db.get_lead(conn, sara), NOW + timedelta(days=10), get) is True
    assert calls.count("sara@pixelagency.example") == 1                      # cached for 90 days
    meera = seed(conn, company="Bright Clinic", email="info@brightclinic.example", domain="brightclinic.example", status="ready")
    lead = db.get_lead(conn, meera)
    master.add_email(conn, lead["company_id"], "meera@brightclinic.example", "website")
    conn.commit()
    assert verify.gate(conn, cfg, lead, NOW, get) is True
    assert db.get_lead(conn, meera)["email"] == "meera@brightclinic.example"   # info@ invalid -> next address (risky: OK)
    assert master.email_status(conn, "info@brightclinic.example") == "invalid"
    strict = {**cfg, "sending": {**cfg.get("sending", {}), "verify_strict": True}}
    db.update_lead(conn, meera, email="meera@brightclinic.example")
    assert verify.gate(conn, strict, db.get_lead(conn, meera), NOW, get) is False
    assert db.get_lead(conn, meera)["status"] == "disqualified"
    felix = seed(conn, company="Quickfox", email="felix@quickfox.example", domain="quickfox.example", status="ready")
    assert verify.gate(conn, cfg, db.get_lead(conn, felix), NOW, get) is False
    assert "no deliverable email" in db.get_lead(conn, felix)["fit_reason"]
    monkeypatch.delenv("REOON_API_KEY")
    hope = seed(conn, company="Hope Carter", email="hope.carter@gmail.com", status="ready")
    assert verify.gate(conn, cfg, db.get_lead(conn, hope), NOW, get) is True       # no key: no check
    assert verify.ask("x@y.example", lambda *a, **k: (_ for _ in ()).throw(OSError("down"))) is None


def test_sequencer_runs_the_check_before_email_one(conn, cfg, monkeypatch):
    monkeypatch.setenv("REOON_API_KEY", "k")
    monkeypatch.setattr(verify.net, "get", lambda url, params=None, timeout=None: R({"status": "invalid"}))
    lid = seed(conn, company="Quickfox", email="felix@quickfox.example", domain="quickfox.example", status="ready")
    assert sequencer.tick(conn, cfg, NOW) == 0 and db.get_lead(conn, lid)["status"] == "disqualified"


# ---------------------------------------------------------------- Radar
def test_radar_orders_whats_going_cold(conn):
    h = lambda x: iso(NOW - timedelta(hours=x))
    sara = seed(conn, company="Pixel Agency", email="sara@pixelagency.example", domain="pixelagency.example", status="interested")
    meera = seed(conn, company="Bright Clinic", email="meera@brightclinic.example", domain="brightclinic.example", status="interested")
    ethan = seed(conn, company="Steadyleaf Goods", email="ethan@steadyleaf.example", domain="steadyleaf.example", status="proposal_sent")
    felix = seed(conn, company="Quickfox", email="felix@quickfox.example", domain="quickfox.example", status="replied")
    hope = seed(conn, company="Hope Carter", email="hope.carter@gmail.com", status="lost")

    def msg(lid, kind, at, status):
        mid = db.add_message(conn, lid, kind, "s", "b", status=status)
        conn.execute("UPDATE messages SET created_at=?, sent_at=? WHERE id=?", (at, at if status == "sent" else None, mid))
    msg(sara, "first", h(40), "sent"); msg(sara, "inbound", h(30), "received"); msg(sara, "reply", h(29), "escalated")
    msg(meera, "first", h(24 * 9), "sent"); msg(meera, "inbound", h(24 * 8), "received"); msg(meera, "reply", h(24 * 7), "sent")
    msg(ethan, "first", h(24 * 10), "sent"); msg(ethan, "inbound", h(24 * 9), "received"); msg(ethan, "reply", h(24 * 8), "sent")
    conn.execute("INSERT INTO deals (lead_id, status, quote, token, views, created_at, sent_at) VALUES (?, 'sent', '{}', 'd1', 2, ?, ?)",
                 (ethan, h(72), h(72)))
    msg(felix, "first", h(10), "sent"); msg(felix, "inbound", h(5), "received")
    msg(hope, "inbound", h(200), "received")
    conn.commit()
    items = radar.items(conn, NOW)
    assert [i["lead_id"] for i in items] == [sara, ethan, meera]
    assert "waiting for approval" in items[0]["why"] and items[0]["hours"] == 30
    assert items[1]["why"] == "Opened the proposal 2 times, no reply" and items[2]["why"] == "Interested, but quiet for 7 days"


# ---------------------------------------------------------------- words + loss reasons
def test_words_and_win_loss(conn):
    assert words.clean({"lead": "Patient", "won": "Booked", "interested": "Interested", "x": "y"}) == {"lead": "Patient", "won": "Booked"}
    assert words.stage_labels({"meeting_booked": "Appointment"})["meeting_booked"] == "Appointment"
    assert words.reason("TIMING") == "timing" and words.reason("bribe") is None
    for i, (status, why) in enumerate([("won", None), ("lost", "timing"), ("lost", "price"), ("lost", "timing")]):
        lid = seed(conn, company=f"C{i}", email=f"a@c{i}.example", domain=f"c{i}.example", status=status)
        db.update_lead(conn, lid, lost_reason=why)
    wl = words.win_loss(conn, now=datetime.now(timezone.utc))
    assert (wl["won"], wl["lost"], wl["win_rate"]) == (1, 3, 25) and wl["reasons"][0] == {"id": "timing", "label": "Timing", "count": 2}


def test_routes_words_lost_reason_radar(client):  # noqa: F811
    from salesagent.web import app as webapp
    a = Api(client)
    c = webapp.conn()
    cid = campaigns.default_id(c)
    camp = campaigns.get(c, cid)
    s = json.loads(camp["settings"] or "{}")
    s["words"] = {"interested": "Enquiry", "meeting_booked": "Appointment", "won": "Booked"}
    c.execute("UPDATE campaigns SET settings=? WHERE id=?", (json.dumps(s), cid))
    c.commit()
    cols = {col["id"]: col["label"] for col in a.get(f"/pipeline?campaign={cid}").get_json()["columns"]}
    assert (cols["interested"], cols["meeting_booked"], cols["won"]) == ("Enquiry", "Appointment", "Booked")
    assert a.get("/pipeline").get_json()["columns"][-2]["label"] == "Won"    # all campaigns: standard words
    meera = seed(c, company="Bright Clinic", email="meera@brightclinic.example", domain="brightclinic.example", status="interested")
    assert a.post("/pipeline/move", json={"lead_id": meera, "stage": "lost", "lost_reason": "timing"}).status_code == 200
    assert db.get_lead(c, meera)["lost_reason"] == "timing"
    ethan = seed(c, company="Steadyleaf Goods", email="ethan@steadyleaf.example", domain="steadyleaf.example", status="interested")
    a.patch(f"/leads/{ethan}", {"status": "lost"})
    assert db.get_lead(c, ethan)["lost_reason"] == "other"
    wl = a.get("/reports/win-loss?days=30").get_json()
    assert wl["lost"] == 2 and {r["id"] for r in wl["reasons"]} == {"timing", "other"}
    assert a.get("/radar").get_json()["items"] == []
