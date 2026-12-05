"""Bulk email: contacts handed to the user's Mailchimp / Brevo list."""
import json

import pytest
import responses

from salesagent import bulk, db, master, optout
from tests.test_api import Api, client, seed  # noqa: F401  (fixtures)

MC = "https://us21.api.mailchimp.com/3.0"


@pytest.fixture
def mc(monkeypatch):
    monkeypatch.setenv("BULK_PROVIDER", "mailchimp")
    monkeypatch.setenv("MAILCHIMP_API_KEY", "abc123-us21")
    monkeypatch.setenv("MAILCHIMP_LIST_ID", "aud42")


@pytest.fixture
def a(client):  # noqa: F811
    return Api(client)


def test_bad_keys_and_list_ids_are_refused(monkeypatch):
    with pytest.raises(bulk.BulkError):
        bulk._mc_base("no-data-center!")
    with pytest.raises(bulk.BulkError):
        bulk._mc_base("abc123-evil.example/x")
    monkeypatch.setenv("BULK_PROVIDER", "brevo")
    monkeypatch.setenv("BREVO_LIST_ID", "../contacts")
    assert bulk.list_id() == "" and not bulk.ready()


@responses.activate
def test_lists_and_add_lead_with_consent(a, mc):
    from salesagent.web import app as webapp
    responses.get(f"{MC}/lists", json={"lists": [{"id": "aud42", "name": "Clients", "stats": {"member_count": 7}}]})
    assert a.post("/bulk/lists", {}).get_json()["items"] == [{"id": "aud42", "name": "Clients", "count": 7}]
    c = webapp.conn()
    lid = seed(c, status="replied")
    assert a.post(f"/leads/{lid}/bulk", {}).status_code == 400                      # needs the consent confirm
    r = a.post(f"/leads/{lid}/bulk", {"confirm": True})
    assert r.status_code == 400 and "replied" in r.get_json()["message"]            # found, never wrote back: no
    db.add_message(c, lid, "inbound", "Re: hi", "Sounds good", status="received")
    put = responses.put(f"{MC}/lists/aud42/members/" + bulk._hash("mike@acme.example"), json={"id": "x"})
    responses.post(f"{MC}/lists/aud42/members/" + bulk._hash("mike@acme.example") + "/tags", status=204)
    r = a.post(f"/leads/{lid}/bulk", {"confirm": True})
    assert r.status_code == 200, r.get_json()
    sent = json.loads(put.calls[0].request.body)
    assert sent["status_if_new"] == "subscribed" and sent["email_address"] == "mike@acme.example"
    assert a.get("/bulk").get_json()["added"] == 1


@responses.activate
def test_unsubscribed_never_added_and_unsubscribe_reaches_the_list(a, mc):
    from salesagent.web import app as webapp
    c = webapp.conn()
    lid = seed(c, status="won")
    assert a.post("/bulk/sync", {}).get_json()["added"] == 0                       # marked won but never replied
    db.add_message(c, lid, "inbound", "Re: hi", "Yes", status="received")
    h = bulk._hash("mike@acme.example")
    responses.put(f"{MC}/lists/aud42/members/{h}", json={"id": "x"})
    responses.post(f"{MC}/lists/aud42/members/{h}/tags", status=204)
    assert a.post("/bulk/sync", {}).get_json()["added"] == 1                       # won client, added on demand
    assert bulk.sync_clients(c) == 0                                                # auto-sync is off and nothing new
    patch = responses.patch(f"{MC}/lists/aud42/members/{h}", json={"status": "unsubscribed"})
    optout.unsubscribe(c, db.get_lead(c, lid), "link")
    assert json.loads(patch.calls[0].request.body) == {"status": "unsubscribed"}
    assert c.execute("SELECT status FROM bulk_contacts WHERE email='mike@acme.example'").fetchone()["status"] == "removed"
    r = a.post(f"/leads/{lid}/bulk", {"confirm": True})
    assert r.status_code == 400 and "unsubscribed" in r.get_json()["message"]
    erase = responses.post(f"{MC}/lists/aud42/members/{h}/actions/delete-permanent", status=204)
    c.execute("UPDATE bulk_contacts SET status='added'")
    master.erase(c, "mike@acme.example")
    assert erase.calls and not c.execute("SELECT 1 FROM bulk_contacts").fetchone()


@responses.activate
def test_brevo_add(a, monkeypatch):
    from salesagent.web import app as webapp
    monkeypatch.setenv("BULK_PROVIDER", "brevo")
    monkeypatch.setenv("BREVO_API_KEY", "xkeysib-1")
    monkeypatch.setenv("BREVO_LIST_ID", "3")
    monkeypatch.setenv("BULK_SYNC_CLIENTS", "on")
    c = webapp.conn()
    db.add_message(c, seed(c, status="won"), "inbound", "Re: hi", "Yes", status="received")
    add = responses.post("https://api.brevo.com/v3/contacts", status=201, json={"id": 1})
    assert bulk.sync_clients(c) == 1
    body = json.loads(add.calls[0].request.body)
    assert body["listIds"] == [3] and body["email"] == "mike@acme.example" and add.calls[0].request.headers["api-key"] == "xkeysib-1"
