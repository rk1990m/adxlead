"""AdxLead Bulk: consented contacts from HubSpot, Pipedrive or Zoho CRM, opt-outs both ways, daily sync."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from salesagent import crm, crm_list, db, newsletter
from test_api import Api, client  # noqa: F401  (fixture)
from test_crm import Resp


class FakeClient:
    def __init__(self, rows):
        self.rows, self.unsubscribed = rows, []

    def subscribers(self, limit):
        yield from self.rows

    def unsubscribe(self, email):
        self.unsubscribed.append(email)


@pytest.fixture
def on(conn, monkeypatch):
    monkeypatch.setattr(crm, "provider", lambda c: "hubspot")
    monkeypatch.setattr(crm, "connected", lambda c: True)
    crm_list.turn_on(conn, True)
    return conn


def test_only_consented_contacts_come_in_and_opt_outs_win(on):
    conn = on
    db.suppress(conn, "gone@old.example", "newsletter unsubscribe")
    rows = [("Asha@Dental.example", "Asha Rao", "Smile Dental", "yes"), ("noconsent@x.example", "No One", "", None),
            ("gone@old.example", "Gone", "", "yes"), ("bad-address", "", "", "yes"), ("ravi@auto.example", "Ravi", "", "ask")]
    out = crm_list.sync(conn, client=FakeClient(rows))
    assert out["added"] == 1 and out["pending"] == 1 and out["skipped"] == 2
    got = {r["email"]: r for r in conn.execute("SELECT * FROM news_contacts")}
    assert set(got) == {"asha@dental.example", "ravi@auto.example"}
    assert got["asha@dental.example"]["status"] == "active" and got["asha@dental.example"]["source"] == "crm"
    assert "HubSpot" in got["asha@dental.example"]["consent"]
    assert got["ravi@auto.example"]["status"] == "pending"                  # double opt-in for Zoho-style contacts
    assert {p["email"] for p in newsletter.audience(conn, ["list"])} == {"asha@dental.example"}
    # opted out in the CRM later: removed and suppressed here
    out = crm_list.sync(conn, client=FakeClient([("asha@dental.example", "", "", "no")]))
    assert out["unsubscribed"] == 1 and db.is_suppressed(conn, "asha@dental.example")
    # and she doesn't come back when the CRM says yes again: the opt-out wins
    crm_list.sync(conn, client=FakeClient([("asha@dental.example", "", "", "yes")]))
    assert conn.execute("SELECT status FROM news_contacts WHERE email='asha@dental.example'").fetchone()[0] == "unsubscribed"


def test_needs_crm_and_confirmation_and_runs_daily(conn, monkeypatch):
    with pytest.raises(crm_list.CrmListError):
        crm_list.turn_on(conn, True)                                      # no CRM connected
    monkeypatch.setattr(crm, "provider", lambda c: "pipedrive")
    monkeypatch.setattr(crm, "connected", lambda c: True)
    with pytest.raises(crm_list.CrmListError):
        crm_list.turn_on(conn, False)                                     # needs the customer's confirmation
    crm_list.turn_on(conn, True)
    calls = []
    monkeypatch.setattr(crm, "client", lambda c, *a, **k: calls.append(1) or FakeClient([]))
    t0 = datetime(2026, 12, 8, 6, tzinfo=timezone.utc)
    assert crm_list.daily(conn, now=t0) is not None
    assert crm_list.daily(conn, now=t0 + timedelta(hours=3)) is None       # once a day
    assert crm_list.daily(conn, now=t0 + timedelta(hours=25)) is not None
    crm_list.turn_off(conn)
    assert crm_list.daily(conn, now=t0 + timedelta(days=3)) is None


def test_newsletter_unsubscribe_marks_the_crm(on, monkeypatch):
    conn = on
    fake = FakeClient([("lee@shop.example", "Lee", "", "yes")])
    monkeypatch.setattr(crm, "client", lambda c, *a, **k: fake)
    crm_list.sync(conn)
    ct = conn.execute("SELECT * FROM news_contacts WHERE email='lee@shop.example'").fetchone()
    newsletter.unsubscribe_contact(conn, ct)
    assert fake.unsubscribed == ["lee@shop.example"]


def test_crm_errors_are_shown_not_raised_daily(on, monkeypatch):
    conn = on

    class Broken:
        def subscribers(self, limit):
            raise crm.CRMError("HubSpot token is wrong or expired")
            yield
    monkeypatch.setattr(crm, "client", lambda c, *a, **k: Broken())
    assert crm_list.daily(conn) is None
    assert "expired" in crm_list.overview(conn)["error"]


class Http:
    def __init__(self, pages):
        self.pages, self.seen = list(pages), []

    def request(self, method, url, json=None, params=None, headers=None, timeout=None):
        self.seen.append((method, url, json, params))
        return Resp(200, self.pages.pop(0))


def test_each_crm_reads_consent_its_own_way():
    hub = crm.HubSpot("pat", http=Http([
        {"results": [{"properties": {"email": "a@x.example", "firstname": "A", "hs_marketable_status": "true", "hs_email_optout": "false"}},
                     {"properties": {"email": "b@x.example", "hs_marketable_status": "false"}}], "paging": {"next": {"after": "2"}}},
        {"results": [{"properties": {"email": "c@x.example", "hs_email_optout": "true"}}]}]))
    assert [(e, v) for e, _n, _c, v in hub.subscribers()] == [("a@x.example", "yes"), ("b@x.example", None), ("c@x.example", "no")]
    pd = crm.Pipedrive("tok", http=Http([
        {"data": [{"name": "P", "email": [{"value": "p@x.example", "primary": True}], "marketing_status": "subscribed"},
                  {"name": "Q", "email": [{"value": "q@x.example"}], "marketing_status": "no_consent"}],
         "additional_data": {"pagination": {"more_items_in_collection": False}}}]))
    assert [(e, v) for e, _n, _c, v in pd.subscribers()] == [("p@x.example", "yes"), ("q@x.example", None)]
    zo = crm.Zoho("id", "secret", "refresh", http=Http([
        {"access_token": "t", "expires_in": 3600},
        {"data": [{"Email": "z@x.example", "Email_Opt_Out": False}, {"Email": "y@x.example", "Email_Opt_Out": True}],
         "info": {"more_records": False}}]))
    crm.Zoho._tokens.clear()
    assert [(e, v) for e, _n, _c, v in zo.subscribers()] == [("z@x.example", "ask"), ("y@x.example", "no")]


def test_routes_need_owner_and_switch(client, monkeypatch):  # noqa: F811
    a = Api(client)
    r = a.post("/newsletter/crm", {"on": True, "confirm": True})
    assert r.status_code == 400 and "Connect" in r.get_json()["message"]
    assert a.post("/newsletter/crm/sync", {}).status_code == 400
    monkeypatch.setattr(crm, "provider", lambda c: "hubspot")
    monkeypatch.setattr(crm, "connected", lambda c: True)
    assert a.post("/newsletter/crm", {"on": True}).status_code == 400       # confirmation needed
    assert a.post("/newsletter/crm", {"on": True, "confirm": True}).get_json()["crm"]["on"] is True
    assert a.get("/newsletter").get_json()["crm"]["label"] == "HubSpot"
    monkeypatch.setattr(crm, "client", lambda c, *a_, **k: FakeClient([("w@x.example", "W", "", "yes")]))
    assert a.post("/newsletter/crm/sync", {}).status_code == 202
    assert json.dumps(a.get("/newsletter").get_json()["crm"])
