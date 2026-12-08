import pytest

from salesagent import db, tool_leads, tools
from salesagent.web import api
from salesagent.web import app as webapp
from tests.test_api import Api, client  # noqa: F401


@pytest.fixture(autouse=True)
def fresh():
    tool_leads._hits.clear()


def fake_audit(monkeypatch):
    monkeypatch.setattr(tools, "website_audit", lambda u, fetch=None: {
        "url": "https://acme.example/", "passed": 16, "total": 18,
        "groups": [{"title": "Google search", "items": [{"code": "no_title", "ok": False, "text": "No page title"},
                                                        {"code": "no_h1", "ok": True, "text": "Has a main heading"}]}]})
    tools._cache.clear() if hasattr(tools, "_cache") else None


def test_report_is_rebuilt_on_the_server_and_lead_added(conn, monkeypatch):
    fake_audit(monkeypatch)
    sent, leads = [], []
    db.set_setting(conn, "tool_leads_campaign_id", "7")
    out = tool_leads.request(conn, "website-audit", "acme.example", "Sam@Studio.example", "1.2.3.4",
                             sender=lambda to, s, b: sent.append((to, s, b)), lead_sink=lambda *a: leads.append(a))
    assert out == {"ok": True}
    to, subject, body = sent[0]
    assert to == "sam@studio.example" and "website audit" in subject and "Passed 16 of 18" in body and "No page title" in body
    assert "10-point deliverability checklist" in body and "reply STOP" in body
    assert leads[0][1] == 7 and leads[0][2]["email"] == "sam@studio.example" and leads[0][2]["checked"] == "acme.example"


def test_no_lead_without_campaign_and_spam_tool_has_no_visitor_text(conn):
    sent, leads = [], []
    tool_leads.request(conn, "email-spam-checker", "", "a@b.example", "1.1.1.1",
                       sender=lambda *a: sent.append(a), lead_sink=lambda *a: leads.append(a))
    assert len(sent) == 1 and not leads and "spam checker" in sent[0][2]


def test_refusals_limits_and_honeypot(conn, monkeypatch):
    fake_audit(monkeypatch)
    sent = []
    s = lambda *a: sent.append(a)
    with pytest.raises(tool_leads.Refused):
        tool_leads.request(conn, "nope", "x", "a@b.example", "9.9.9.9", sender=s)
    with pytest.raises(tool_leads.Refused):
        tool_leads.request(conn, "website-audit", "acme.example", "not-an-email", "9.9.9.9", sender=s)
    with pytest.raises(tool_leads.Refused):
        tool_leads.request(conn, "website-audit", "", "a@b.example", "9.9.9.9", sender=s)
    assert tool_leads.request(conn, "website-audit", "acme.example", "bot@x.example", "9.9.9.9", honeypot="x", sender=s) == {"ok": True}
    assert not sent
    tool_leads.request(conn, "website-audit", "acme.example", "one@x.example", "8.8.8.8", sender=s)
    with pytest.raises(tool_leads.Refused) as e:                      # same address again within a day
        tool_leads.request(conn, "website-audit", "acme.example", "one@x.example", "7.7.7.7", sender=s)
    assert e.value.status == 429
    for i in range(2):
        tool_leads.request(conn, "website-audit", "acme.example", f"p{i}@x.example", "8.8.8.8", sender=s)
    with pytest.raises(tool_leads.Refused):                           # 3 per IP per hour
        tool_leads.request(conn, "website-audit", "acme.example", "p9@x.example", "8.8.8.8", sender=s)


def test_route_needs_csrf_and_sends(client, monkeypatch):  # noqa: F811
    fake_audit(monkeypatch)
    sent = []
    from salesagent import platform_mail
    monkeypatch.setattr(platform_mail, "send", lambda to, s, b, **k: sent.append(to))
    csrf = client.get("/api/v1/auth/me").get_json()["csrf"]
    url = "/api/v1/public/tools/report-email"
    body = {"tool": "website-audit", "target": "acme.example", "email": "sam@studio.example"}
    assert client.post(url, json=body, headers={"X-CSRF-Token": "bad"}).status_code == 403
    r = client.post(url, json=body, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and sent == ["sam@studio.example"]
    owner = Api(webapp.app.test_client())
    camp = webapp.conn().execute("SELECT id FROM campaigns LIMIT 1").fetchone()
    if camp:
        assert owner.post("/admin/tool-leads", {"campaign_id": camp[0]}).get_json()["campaign_id"] == camp[0]
    assert owner.post("/admin/tool-leads", {"campaign_id": 99999}).status_code == 404
    assert owner.post("/admin/tool-leads", {"campaign_id": ""}).get_json()["campaign_id"] is None
