"""CRM choice: AdxLead's own (default) or HubSpot. A stand-in HubSpot in memory, following the public API shapes."""
import itertools
import json

import pytest

from salesagent import crm, db
from test_api import Api, client, seed  # noqa: F401  (fixture)

TOKEN = "pat-na1-test"


class Resp:
    def __init__(self, code, data=None):
        self.status_code, self._d = code, data
        self.content = b"x" if data is not None else b""
        self.text = json.dumps(data) if data is not None else ""
        self.headers = {}

    def json(self):
        return self._d


class FakeHub:
    """Just enough of HubSpot: objects, search, default associations, properties, pipelines, GDPR delete."""

    def __init__(self):
        self.store = {"contacts": {}, "companies": {}, "deals": {}, "notes": {}}
        self.assoc, self.props, self.calls, self.gdpr = set(), set(), [], []
        self.ids = itertools.count(501)
        self.fail = None

    def request(self, method, url, json=None, headers=None, timeout=None):
        path = url.replace(crm.HUBSPOT, "")
        self.calls.append(f"{method} {path}")
        if headers.get("Authorization") != f"Bearer {TOKEN}":
            return Resp(401, {"category": "INVALID_AUTHENTICATION"})
        if self.fail:
            code, self.fail = self.fail, None
            return Resp(code, {"category": "RATE_LIMITS"})
        parts = path.split("?")[0].strip("/").split("/")
        if parts[:3] == ["crm", "v3", "properties"]:
            if json["name"] in self.props:
                return Resp(409, {"message": "exists"})
            self.props.add(json["name"])
            return Resp(201, json)
        if parts[:3] == ["crm", "v3", "pipelines"]:
            return Resp(200, {"results": [{"id": "default", "label": "Sales Pipeline", "stages": [
                {"id": s, "label": s.title()} for s in crm.DEFAULT_STAGES.values()]}]})
        if parts[:2] == ["crm", "v4"]:
            self.assoc.add(tuple(parts[3:]))
            return Resp(200, {"status": "COMPLETE"})
        obj = parts[3]
        if len(parts) == 5 and parts[4] == "gdpr-delete":
            self.gdpr.append(json["objectId"])
            return Resp(204)
        if method == "GET":
            return Resp(200, {"results": list(self.store[obj].values())[:1]})
        if len(parts) == 5 and parts[4] == "search":
            out = list(self.store[obj].values())
            for f in json["filterGroups"][0]["filters"]:
                if f["operator"] == "EQ":
                    out = [r for r in out if str(r["properties"].get(f["propertyName"], "")).lower() == str(f["value"]).lower()]
                elif f["operator"] == "GT":
                    out = [r for r in out if r["properties"].get(f["propertyName"], "") > f["value"]]
            return Resp(200, {"total": len(out), "results": out[: json.get("limit", 10)]})
        if method == "POST":
            oid = str(next(self.ids))
            self.store[obj][oid] = {"id": oid, "properties": dict(json["properties"])}
            return Resp(201, self.store[obj][oid])
        if method == "PATCH":
            self.store[obj][parts[4]]["properties"].update(json["properties"])
            return Resp(200, self.store[obj][parts[4]])
        return Resp(404, {})


@pytest.fixture
def hub(monkeypatch):
    h = FakeHub()
    monkeypatch.setattr(crm.net, "session", h)
    monkeypatch.setenv("ADXLEAD_MASTER_KEY", __import__("cryptography.fernet", fromlist=["Fernet"]).Fernet.generate_key().decode())
    return h


def test_own_crm_by_default_queues_nothing(conn, hub):
    lid = seed(conn, company="Pixel Agency", email="sara@pixelagency.example", domain="pixelagency.example")
    db.set_status(conn, lid, "interested")
    assert crm.provider(conn) == "adxlead" and not crm.connected(conn)
    assert conn.execute("SELECT COUNT(*) FROM crm_queue").fetchone()[0] == 0 and hub.calls == []


def test_connect_checks_the_token_and_creates_fields(conn, hub):
    with pytest.raises(crm.CRMError):
        crm.connect(conn, "not-a-token")
    with pytest.raises(crm.CRMError, match="wrong or expired"):
        crm.connect(conn, "pat-wrong")
    out = crm.connect(conn, TOKEN)
    assert out["connected"] and out["provider"] == "hubspot"
    assert hub.props == {"adxlead_fits", "adxlead_tier", "adxlead_source", "adxlead_opted_out"}
    crm.connect(conn, TOKEN)                                             # again: the fields already exist (409) - fine
    assert "pat-na1" not in (db.get_setting(conn, "env:HUBSPOT_TOKEN") or "")   # saved encrypted


def test_sara_journey_lands_in_hubspot_once(conn, hub):
    crm.connect(conn, TOKEN)
    lid = seed(conn, company="Pixel Agency", email="sara@pixelagency.example", domain="pixelagency.example",
               contact_name="Sara Lee", source="inbound")
    db.update_lead(conn, lid, fits=84, fits_detail=json.dumps({"tier": "hot"}))
    db.set_status(conn, lid, "replied")
    crm.note(conn, lid, "AdxLead: they contacted you (website form)")
    db.set_status(conn, lid, "interested")
    db.set_status(conn, lid, "meeting_booked")
    crm.note(conn, lid, "AdxLead call brief ...")
    crm.enqueue(conn, lid, "stage", "meeting_done")
    conn.execute("INSERT INTO deals (lead_id, status, quote, token, created_at) VALUES (?, 'sent', ?, 'tok', ?)",
                 (lid, json.dumps({"first_payment": 4200}), db.now()))
    db.set_status(conn, lid, "proposal_sent")
    assert crm.drain(conn, sleep=lambda s: None) == 7
    c = list(hub.store["contacts"].values())
    d = list(hub.store["deals"].values())
    assert len(c) == 1 and c[0]["properties"]["firstname"] == "Sara" and c[0]["properties"]["adxlead_fits"] == "84"
    assert c[0]["properties"]["adxlead_tier"] == "hot" and c[0]["properties"]["adxlead_source"] == "inbound"
    assert len(hub.store["companies"]) == 1 and len(d) == 1
    assert d[0]["properties"]["dealstage"] == "contractsent" and d[0]["properties"]["amount"] == "4200"
    assert len(hub.store["notes"]) == 2
    db.set_status(conn, lid, "proposal_sent")
    crm.drain(conn)
    assert len(hub.store["contacts"]) == 1 and len(hub.store["deals"]) == 1   # never duplicated


def test_closed_in_hubspot_stops_adxlead(conn, hub):
    crm.connect(conn, TOKEN)
    meera = seed(conn, company="Bright Clinic", email="meera@brightclinic.example", domain="brightclinic.example")
    sara = seed(conn, company="Pixel Agency", email="sara@pixelagency.example", domain="pixelagency.example")
    for lid in (meera, sara):
        db.set_status(conn, lid, "interested")
    crm.drain(conn)
    db.add_message(conn, meera, "followup", "s", "b", status="approved")
    deal = conn.execute("SELECT deal_id FROM crm_links WHERE lead_id=?", (meera,)).fetchone()[0]
    db.set_setting(conn, "crm_last_poll", "2000-01-01T00:00:00.000Z")
    hub.store["deals"][deal]["properties"].update(dealstage="closedlost", hs_lastmodifieddate="2099-01-01T00:00:00.000Z")
    stopped = crm.poll_closed(conn)
    assert stopped == [(meera, "lost")]
    assert db.get_lead(conn, meera)["status"] == "lost" and db.get_lead(conn, sara)["status"] == "interested"
    assert conn.execute("SELECT status FROM messages WHERE lead_id=?", (meera,)).fetchone()[0] == "skipped"
    db.set_setting(conn, "crm_last_poll", "2000-01-01T00:00:00.000Z")
    assert crm.poll_closed(conn) == []                                   # never stopped twice


def test_custom_stage_mapping_and_stage_list(conn, hub):
    crm.connect(conn, TOKEN)
    assert crm.save_stages(conn, {"interested": "appointmentscheduled", "bogus": "x"})["interested"] == "appointmentscheduled"
    assert "bogus" not in crm.stage_map(conn)
    assert any(s["id"] == "closedwon" for s in crm.client(conn).stages())


def test_errors_optout_erase_and_disconnect(conn, hub):
    crm.connect(conn, TOKEN)
    lid = seed(conn, company="Quickfox", email="felix@quickfox.example", domain="quickfox.example")
    db.set_status(conn, lid, "replied")
    hub.fail = 429
    assert crm.drain(conn, sleep=lambda s: None) == 1                     # rate limit: waited and retried
    db.set_status(conn, lid, "unsubscribed")
    crm.drain(conn)
    assert list(hub.store["contacts"].values())[0]["properties"]["adxlead_opted_out"] == "true"
    assert crm.erase(conn, "felix@quickfox.example") and hub.gdpr == ["felix@quickfox.example"]
    crm.disconnect(conn)
    db.set_status(conn, lid, "replied")
    assert not crm.connected(conn) and conn.execute("SELECT COUNT(*) FROM crm_queue WHERE done_at IS NULL").fetchone()[0] == 0


def test_bad_token_later_is_reported_not_retried_forever(conn, hub, monkeypatch):
    crm.connect(conn, TOKEN)
    lid = seed(conn, company="Pixel Agency", email="sara@pixelagency.example", domain="pixelagency.example")
    db.set_status(conn, lid, "replied")
    db.set_status(conn, lid, "interested")
    from salesagent import settings_store as ss
    db.set_setting(conn, "env:HUBSPOT_TOKEN", ss.crypto.encrypt("pat-revoked"))
    assert crm.drain(conn) == 0
    row = conn.execute("SELECT tries, error FROM crm_queue ORDER BY id LIMIT 1").fetchone()
    assert row["tries"] == 1 and "reconnect" in row["error"]
    assert conn.execute("SELECT tries FROM crm_queue ORDER BY id DESC LIMIT 1").fetchone()[0] == 0   # stopped at the first


def test_crm_routes(client, hub):  # noqa: F811
    a = Api(client)
    assert a.get("/crm").get_json()["provider"] == "adxlead"
    assert a.post("/crm/connect", json={"token": "nope"}).status_code == 400
    r = a.post("/crm/connect", json={"token": TOKEN}).get_json()
    assert r["connected"] is True
    assert any(s["id"] == "contractsent" for s in a.get("/crm/stages").get_json()["stages"])
    assert a.put("/crm/stages", json={"mapping": {"won": "closedwon"}}).get_json()["mapping"]["won"] == "closedwon"
    assert a.post("/crm/disconnect", json={}).status_code == 400
    assert a.post("/crm/disconnect", json={"confirm": True}).get_json()["connected"] is False
