import re

import pytest

from salesagent import db, notify
from salesagent.web import app as webapp


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHBOARD_USER", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "s3cret-pass")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://leads.example.com")
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)
    webapp._conn = None
    webapp.app.config.update(TESTING=True, DB_PATH=str(tmp_path / "t.db"))
    c = webapp.app.test_client()
    yield c
    webapp._conn = None


def login(client, pw="s3cret-pass"):
    return client.post("/classic/login", data={"user": "admin", "password": pw})


def csrf(client, path="/classic/"):
    return re.search(r'name="csrf" value="([^"]+)"', client.get(path).get_data(as_text=True)).group(1)


def seed(conn, **kw):
    fields = dict(source="maps", company="Acme <b>Dental</b>", email="jane@acme.com", domain="acme.com",
                  contact_name="Jane Doe")
    fields.update(kw)
    lid = db.add_lead(conn, **fields)
    db.update_lead(conn, lid, status=kw.get("status", "meeting_booked"), audit_token="pubtok", score=60)
    db.save_audit(conn, lid, 60, [{"code": "slow", "text": "The homepage took 5.0s to load."}],
                  {"emails_found": ["jane@acme.com"], "load_seconds": 5.0})
    return lid


def test_requires_login_and_rejects_default_password(client, monkeypatch):
    assert client.get("/classic/").status_code == 302
    assert client.get("/classic/pipeline").status_code == 302
    monkeypatch.setenv("DASHBOARD_PASSWORD", "change-me")
    login(client, "change-me")
    assert client.get("/classic/").status_code == 302


def test_open_redirect_blocked(client):
    r = client.post("/classic/login?next=//evil.com", data={"user": "admin", "password": "s3cret-pass"})
    assert r.headers["Location"] == "/classic/"


def test_public_audit_page_counts_views_and_is_noindex(client):
    lid = seed(webapp.conn())
    r = client.get("/audit/pubtok")
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "noindex" in html and "5.0s" in html and "Acme &lt;b&gt;Dental&lt;/b&gt;" in html
    client.get("/audit/pubtok")  # same visitor, same day -> counted once
    assert db.get_lead(webapp.conn(), lid)["audit_views"] == 1
    assert client.get("/audit/wrong").status_code == 404
    assert r.headers["X-Frame-Options"] == "DENY"


def test_proposal_flow_from_dashboard(client):
    login(client)
    conn = webapp.conn()
    lid = seed(conn)
    page = client.get(f"/classic/lead/{lid}").get_data(as_text=True)
    assert "New proposal" in page
    token = csrf(client, f"/classic/lead/{lid}")
    assert client.post(f"/classic/lead/{lid}/proposal", data={"role": "full-stack-developer"}).status_code == 400  # no csrf
    r = client.post(f"/classic/lead/{lid}/proposal", data={"csrf": token, "role": ["full-stack-developer", "", ""],
                                                   "seats": ["2", "1", "1"], "package": "growth", "billing": "monthly",
                                                   "notes": "New booking flow", "extra_discount": "99"})
    assert r.status_code == 302
    deal = conn.execute("SELECT * FROM deals").fetchone()
    assert deal["status"] == "draft"
    pub = client.get(f"/proposal/{deal['token']}").get_data(as_text=True)
    assert "20% OFF New Year Discount" in pub and "Applicable on Monthly Plans" in pub and "~30% OFF" in pub
    assert "Special discount" in pub and "-5%" in pub  # extra discount capped at max_extra_discount
    assert client.post(f"/classic/deal/{deal['id']}/send", data={"csrf": token}).status_code == 302
    assert db.get_lead(conn, lid)["status"] == "proposal_sent"
    assert client.post(f"/classic/deal/{deal['id']}/paid", data={"csrf": token}).status_code == 302
    assert db.get_lead(conn, lid)["status"] == "won"


def test_escalated_reply_approve(client):
    login(client)
    conn = webapp.conn()
    lid = seed(conn, status="replied")
    mid = db.add_message(conn, lid, "reply", "Re: x", "draft answer", status="escalated", note="mentions NDA")
    assert "mentions NDA" in client.get("/classic/").get_data(as_text=True)
    token = csrf(client)
    client.post(f"/classic/message/{mid}", data={"csrf": token, "action": "approve", "subject": "Re: x", "body": "edited"})
    m = conn.execute("SELECT * FROM messages WHERE id=?", (mid,)).fetchone()
    assert (m["status"], m["body"]) == ("approved", "edited")
    conn.execute("UPDATE messages SET status='sent' WHERE id=?", (mid,))
    conn.commit()
    assert client.post(f"/classic/message/{mid}", data={"csrf": token, "action": "save"}).status_code == 400


def test_pause_toggle_and_pages(client):
    login(client)
    conn = webapp.conn()
    seed(conn, status="interested")
    token = csrf(client)
    client.post("/classic/autopilot", data={"csrf": token})
    assert db.autopilot_paused(conn)
    assert "Autopilot is paused" in client.get("/classic/").get_data(as_text=True)
    assert "Acme" in client.get("/classic/pipeline").get_data(as_text=True)
    assert "Acme" in client.get("/classic/leads?status=interested").get_data(as_text=True)
