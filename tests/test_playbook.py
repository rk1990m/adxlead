"""Playbook: drafted once from the business, drives sources, checks, score and the email angle."""
import json

import responses

from salesagent import auditor, campaigns, db, llm, playbook, writer
from salesagent.web import app as webapp


def test_guess_type_without_ai():
    assert playbook.guess_type("Dedicated developers on subscription") == "developers"
    assert playbook.guess_type("SEO and website design for clinics") == "web_agency"
    assert playbook.guess_type("AI receptionist and chatbot") == "ai_automation"


def test_only_missing_questions_are_asked():
    q = playbook.missing_questions({"regions": "US, UK", "deal_size": "$2k/month"}, known={"buyers": "CTO"})
    ids = [x["id"] for x in q]
    assert "regions" not in ids and "deal_size" not in ids and "buyers" not in ids and "customers" in ids


def test_draft_with_ai(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: {
        "type": "developers", "buyer": "Startups hiring React devs. Not: enterprises.", "signals": ["hiring React"],
        "contact_roles": ["CTO"], "angle": "Their open React role", "report": False,
        "sources": {"job_boards": True, "maps": False}, "job_terms": ["React Developer"], "cities": ["Austin, TX"],
        "known": {"regions": "US and UK"}})
    d = playbook.draft({"what_you_sell": "developers"}, {}, "We help startups ship faster")
    assert d["playbook"]["type"] == "developers" and d["playbook"]["report"] is False
    assert d["sources"]["job_boards"] and not d["sources"]["maps"] and d["targets"]["job_terms"] == ["React Developer"]
    assert "regions" not in [q["id"] for q in d["questions"]]


def test_developers_audit_is_a_hiring_brief_not_website_flaws(conn, cfg):
    c = campaigns.ensure_default(conn, cfg)          # Cloudesk Work = developers
    lid = db.add_lead(conn, source="job_boards", company="Acme", website="https://acme.example", domain="acme.example",
                      signal="Hiring: Senior React Developer (remote)", campaign_id=c)
    with responses.RequestsMock() as rs:
        rs.get("https://acme.example/", body="<html><script src='/_next/static/x.js'></script><p>hello@acme.example</p></html>")
        auditor.audit_lead(conn, db.get_lead(conn, lid), cfg)
    a = db.latest_audit(conn, lid)
    assert a["issues"] == [] and "React" in a["facts"]["hiring"]["roles"] and "Next.js" in a["facts"]["tech"]
    lead = db.get_lead(conn, lid)
    subject, body = writer.write(conn, lead, 1, cfg)
    assert "React" in body and "audit" not in body.lower()            # no website report for a developer offer


def test_campaign_saves_playbook_and_profile_once(tmp_path):
    webapp._conn = None
    webapp.app.config.update(TESTING=True, DB_PATH=str(tmp_path / "p.db"))
    client = webapp.app.test_client()
    from salesagent import settings_store as ss
    ss.change_password(webapp.conn(), "correct-horse-battery")
    tok = client.get("/api/v1/auth/me").get_json()["csrf"]
    client.post("/api/v1/auth/login", json={"user": "admin", "password": "correct-horse-battery"})
    tok = client.get("/api/v1/auth/me").get_json()["csrf"]
    h = {"X-CSRF-Token": tok}
    body = {"name": "AI agents", "pricing": "none", "mode": "manual", "settings": {"offer": {"one_liner": "AI receptionist"}},
            "playbook": {"type": "ai_automation", "contact_roles": ["Owner"], "angle": "after-hours enquiries", "report": True},
            "profile": {"what_you_sell": "AI receptionist", "regions": "UK"}}
    r = client.post("/api/v1/campaigns", json=body, headers=h)
    assert r.status_code == 201, r.get_json()
    camp = r.get_json()["campaign"]
    assert camp["playbook"]["type"] == "ai_automation" and camp["profile"]["regions"] == "UK"
    body2 = {**body, "name": "AI agents US", "profile": {"deal_size": "$300/month"}}
    camp2 = client.post("/api/v1/campaigns", json=body2, headers=h).get_json()["campaign"]
    assert camp2["profile"]["id"] == camp["profile"]["id"] and camp2["profile"]["regions"] == "UK"   # filled once, reused
    assert webapp.conn().execute("SELECT COUNT(*) FROM business_profiles").fetchone()[0] == 1
    webapp._conn = None


def test_cloudesk_work_does_not_search_maps(conn, cfg):
    cfg["hunter"]["maps"].update(enabled=True, niches=["dentist"], cities=["Leeds"])
    c = campaigns.ensure_default(conn, cfg)
    merged = campaigns.merged(cfg, campaigns.get(conn, c))
    assert merged["playbook"]["type"] == "developers"
    assert merged["hunter"]["maps"]["enabled"] is False and merged["hunter"]["job_boards"].get("enabled", True)
