"""Pipedrive and Zoho CRM as the user's own CRM: stand-ins in memory following the public API shapes."""
import itertools
import json

import pytest

from salesagent import crm, db
from test_api import Api, client, seed  # noqa: F401  (fixture)

PD_TOKEN = "a1b2c3d4e5f6a7b8c9d0a1b2c3d4e5f6a7b8c9d0"


class Resp:
    def __init__(self, code, data=None):
        self.status_code, self._d = code, data
        self.content = b"x" if data is not None else b""
        self.text = json.dumps(data) if data is not None else ""
        self.headers = {}

    def json(self):
        return self._d


class FakePipedrive:
    def __init__(self):
        self.persons, self.orgs, self.deals, self.notes = {}, {}, {}, []
        self.ids = itertools.count(10)
        self.calls = []

    def request(self, method, url, json=None, params=None, headers=None, timeout=None):
        path = url.replace(crm.PIPEDRIVE, "")
        self.calls.append(f"{method} {path}")
        if (params or {}).get("api_token") != PD_TOKEN:
            return Resp(401, {"success": False})
        if path == "/users/me":
            return Resp(200, {"data": {"id": 1}})
        if path == "/stages":
            return Resp(200, {"data": [{"id": 1, "name": "Lead In", "pipeline_id": 1, "pipeline_name": "Sales"},
                                       {"id": 2, "name": "Proposal Made", "pipeline_id": 1, "pipeline_name": "Sales"}]})
        if path.endswith("/search"):
            store = self.persons if path.startswith("/persons") else self.orgs
            key = "email" if path.startswith("/persons") else "name"
            hits = [{"item": {"id": i}} for i, v in store.items() if params["term"] in (v.get(key) or "")]
            return Resp(200, {"data": {"items": hits[:1]}})
        if method == "POST" and path in ("/persons", "/organizations", "/deals"):
            i = next(self.ids)
            rec = dict(json)
            if path == "/persons":
                rec["email"] = json["email"][0]["value"]
            {"/persons": self.persons, "/organizations": self.orgs, "/deals": self.deals}[path][i] = rec
            return Resp(201, {"data": {"id": i}})
        if method == "PUT" and path.startswith("/deals/"):
            self.deals[int(path.split("/")[2])].update(json, update_time="2099-01-01 00:00:00")
            return Resp(200, {"data": {}})
        if method == "PUT" and path.startswith("/persons/"):
            return Resp(200, {"data": {}})
        if method == "POST" and path == "/notes":
            self.notes.append(json)
            return Resp(201, {"data": {"id": 1}})
        if method == "GET" and path == "/deals":
            return Resp(200, {"data": [{"id": i, **d} for i, d in self.deals.items() if d.get("status") == params["status"]]})
        if method == "DELETE" and path.startswith("/persons/"):
            self.persons.pop(int(path.split("/")[2]), None)
            return Resp(200, {"data": {}})
        return Resp(404, {})


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setenv("ADXLEAD_MASTER_KEY", __import__("cryptography.fernet", fromlist=["Fernet"]).Fernet.generate_key().decode())


def test_pipedrive_journey(conn, keyed, monkeypatch):
    pd = FakePipedrive()
    monkeypatch.setattr(crm.net, "session", pd)
    with pytest.raises(crm.CRMError):
        crm.connect(conn, "short", provider_="pipedrive")
    with pytest.raises(crm.CRMError, match="wrong or was reset"):
        crm.connect(conn, "x" * 40, provider_="pipedrive")
    out = crm.connect(conn, PD_TOKEN, provider_="pipedrive")
    assert out["provider"] == "pipedrive" and out["connected"]
    assert PD_TOKEN not in (db.get_setting(conn, "env:PIPEDRIVE_TOKEN") or "")
    assert any(s["id"] == "2" for s in crm.client(conn).stages())
    crm.save_stages(conn, {"proposal_sent": "2"})
    lid = seed(conn, company="Pixel Agency", email="sara@pixelagency.example", domain="pixelagency.example", contact_name="Sara Lee")
    db.set_status(conn, lid, "replied")
    db.set_status(conn, lid, "interested")
    crm.note(conn, lid, "AdxLead call brief")
    db.set_status(conn, lid, "proposal_sent")
    assert crm.drain(conn, sleep=lambda s: None) == 4
    assert len(pd.persons) == 1 and len(pd.orgs) == 1 and len(pd.deals) == 1
    deal = list(pd.deals.values())[0]
    assert deal["stage_id"] == 2 and deal["title"] == "Pixel Agency - AdxLead" and pd.notes[0]["content"] == "AdxLead call brief"
    assert all("api_token" not in c for c in pd.calls)                  # the token is never part of what we log
    db.set_setting(conn, "crm_last_poll", "2000-01-01T00:00:00.000Z")
    list(pd.deals.values())[0].update(status="won", update_time="2099-01-01 00:00:00")
    assert crm.poll_closed(conn) == [(lid, "won")]
    assert crm.erase(conn, "sara@pixelagency.example") and pd.persons == {}


class FakeZoho:
    def __init__(self):
        self.contacts, self.accounts, self.deals, self.notes = {}, {}, {}, []
        self.ids = itertools.count(9000)
        self.token_calls = 0

    def request(self, method, url, json=None, params=None, headers=None, timeout=None):
        if url == "https://accounts.zoho.in/oauth/v2/token":
            self.token_calls += 1
            ok = params["refresh_token"] == "1000.refresh"
            return Resp(200, {"access_token": "1000.access", "expires_in": 3600}) if ok else Resp(400, {"error": "invalid_code"})
        assert url.startswith("https://www.zohoapis.in/crm/v8/")
        if headers["Authorization"] != "Zoho-oauthtoken 1000.access":
            return Resp(401, {"code": "INVALID_TOKEN"})
        path = url.replace("https://www.zohoapis.in/crm/v8", "")
        if path == "/users":
            return Resp(200, {"users": [{"id": "1"}]})
        if path == "/settings/fields":
            return Resp(200, {"fields": [{"api_name": "Stage", "pick_list_values": [
                {"display_value": "Qualification", "actual_value": "Qualification"},
                {"display_value": "Closed Won", "actual_value": "Closed Won"}]}]})
        if path == "/Contacts/search":
            rows = [{"id": i} for i, c in self.contacts.items() if c["Email"] == params["email"]]
            return Resp(200, {"data": rows}) if rows else Resp(204)
        if path == "/Accounts/search":
            return Resp(204)
        if path == "/Deals/search":
            return Resp(200, {"data": [{"id": i, "Stage": d["Stage"]} for i, d in self.deals.items()]})
        if method == "POST" and path in ("/Contacts", "/Accounts", "/Deals"):
            i = str(next(self.ids))
            {"/Contacts": self.contacts, "/Accounts": self.accounts, "/Deals": self.deals}[path][i] = dict(json["data"][0])
            return Resp(201, {"data": [{"code": "SUCCESS", "details": {"id": i}}]})
        if method == "PUT" and path.startswith("/Deals/"):
            self.deals[path.split("/")[2]].update(json["data"][0])
            return Resp(200, {"data": [{"code": "SUCCESS"}]})
        if method == "PUT" and path.startswith("/Contacts/"):
            self.contacts[path.split("/")[2]].update(json["data"][0])
            return Resp(200, {"data": [{"code": "SUCCESS"}]})
        if method == "POST" and path.endswith("/Notes"):
            self.notes.append((path, json["data"][0]))
            return Resp(201, {"data": [{"code": "SUCCESS"}]})
        return Resp(404, {})


def test_zoho_journey(conn, keyed, monkeypatch):
    z = FakeZoho()
    monkeypatch.setattr(crm.net, "session", z)
    crm.Zoho._tokens.clear()
    with pytest.raises(crm.CRMError, match="Self Client"):
        crm.connect(conn, provider_="zoho", client_id="1000.ID", client_secret="sec", refresh_token="bad", dc="in")
    with pytest.raises(crm.CRMError, match="data centre"):
        crm.connect(conn, provider_="zoho", client_id="1000.ID", client_secret="sec", refresh_token="1000.refresh", dc="mars")
    out = crm.connect(conn, provider_="zoho", client_id="1000.ID", client_secret="sec", refresh_token="1000.refresh", dc="in")
    assert out["provider"] == "zoho" and out["stages"]["won"] == "Closed Won"
    lid = seed(conn, company="Bright Clinic", email="meera@brightclinic.example", domain="brightclinic.example", contact_name="Meera Shah")
    db.set_status(conn, lid, "interested")
    crm.note(conn, lid, "They contacted you")
    db.set_status(conn, lid, "unsubscribed")
    assert crm.drain(conn, sleep=lambda s: None) == 3
    c = list(z.contacts.values())[0]
    assert c["Last_Name"] == "Shah" and c["First_Name"] == "Meera" and c["Email_Opt_Out"] is True
    assert list(z.deals.values())[0]["Stage"] == "Qualification" and z.notes[0][0].startswith("/Deals/")
    list(z.deals.values())[0]["Stage"] = "Closed Won"
    db.update_lead(conn, lid, status="interested")
    db.set_setting(conn, "crm_last_poll", "2000-01-01T00:00:00.000Z")
    assert crm.poll_closed(conn) == [(lid, "won")]
    crm.disconnect(conn)
    assert not crm.connected(conn) and crm.provider(conn) == "adxlead"


def test_crm_connect_route_takes_the_provider(client, keyed, monkeypatch):  # noqa: F811
    monkeypatch.setattr(crm.net, "session", FakePipedrive())
    a = Api(client)
    info = a.get("/crm").get_json()
    assert "pipedrive" in info["providers"] and any(d["id"] == "in" for d in info["zoho_dcs"])
    r = a.post("/crm/connect", {"provider": "pipedrive", "token": PD_TOKEN}).get_json()
    assert r["provider"] == "pipedrive" and r["connected"] is True
    assert any(s["label"] == "Proposal Made" for s in a.get("/crm/stages").get_json()["stages"])
