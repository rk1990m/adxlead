"""Campaign email formats: drafted once, approved once by the user, filled for every lead without AI."""
import json

import pytest
import responses

from salesagent import campaigns, db, formats, llm, sequencer
from test_api import Api, client  # noqa: F401  (fixture)
from test_pipeline import TUE_9AM_CHICAGO, claude, make_lead  # noqa: F401

FMT = {"id": "f1", "name": "Direct", "steps": {
    "1": {"subject": "idea for {company}", "body": "Hi {first_name},\n\nSaw {company} in {city}.\nReport: {audit_link}\n\nOpen to a call?"},
    "2": {"body": "Hi {first_name},\n\nBumping this."}, "3": {"body": "Hi {first_name},\n\nAnother angle."},
    "4": {"body": "Hi {first_name},\n\nLast one."}, "5": {"subject": "checking in", "body": "Hi {first_name},\n\nStill relevant?"}}}


def test_clean_and_approval_follow_the_text():
    out = formats.clean({"items": [FMT], "approved": True})
    assert out["approved"] and formats.approved({"formats": out}) == out["items"]
    edited = json.loads(json.dumps(out))
    edited["items"][0]["steps"]["2"]["body"] = "changed"
    assert formats.approved({"formats": edited}) == []                    # changed after approval: not used
    with pytest.raises(formats.FormatError):
        formats.clean({"items": [{**FMT, "steps": {**FMT["steps"], "2": {"body": "Hi {name}"}}}]})   # unknown placeholder
    with pytest.raises(formats.FormatError):
        formats.clean({"items": [{**FMT, "steps": {**FMT["steps"], "1": {"subject": "", "body": "x"}}}]})


def test_fill_handles_missing_values_and_drops_the_report_line():
    vals = {"first_name": "there", "company": "Acme", "city": "Austin", "audit_link": ""}
    text = formats.fill(FMT["steps"]["1"]["body"], vals)
    assert text.startswith("Hi there,") and "Report" not in text and "Austin" in text
    assert "https://r.example" in formats.fill(FMT["steps"]["1"]["body"], {**vals, "audit_link": "https://r.example"})


def _approve(conn, items):
    cid = campaigns.default_id(conn)
    s = json.loads(campaigns.get(conn, cid)["settings"] or "{}")
    s["formats"] = formats.clean({"items": items, "approved": True})
    conn.execute("UPDATE campaigns SET settings=? WHERE id=?", (json.dumps(s), cid))
    conn.commit()


def test_sequencer_uses_approved_formats_without_ai_and_rotates(conn, cfg, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    campaigns.ensure_default(conn, cfg)
    second = {**FMT, "id": "f2", "name": "Question", "steps": {**FMT["steps"], "1": {"subject": "question for {company}", "body": "Hi {first_name},\n\nQuick question."}}}
    _approve(conn, [FMT, second])
    a = make_lead(conn, status="ready", contact_name="Jane Doe")
    b = make_lead(conn, status="ready", company="Beta", email="b@beta.com", domain="beta.com")
    with responses.RequestsMock() as rsps:        # no AI call may happen
        assert sequencer.tick(conn, cfg, TUE_9AM_CHICAGO) == 2
    rows = {r["lead_id"]: r for r in conn.execute("SELECT * FROM messages WHERE kind='first'")}
    assert {rows[a]["format_id"], rows[b]["format_id"]} == {"f1", "f2"}                   # rotated
    ra = rows[a]
    assert ra["status"] == "approved" and ra["body"].startswith("Hi Jane,") and "unsubscribe" in ra["body"].lower()
    assert "Old Plumbing" in (ra["subject"] or "") or "Old Plumbing" in ra["body"]
    # the same format follows the lead through its sequence
    conn.execute("UPDATE messages SET status='sent', sent_at=? WHERE kind='first'", ("2026-01-01T15:00:00+00:00",))
    conn.commit()
    sequencer.tick(conn, cfg, TUE_9AM_CHICAGO)
    fu = conn.execute("SELECT * FROM messages WHERE lead_id=? AND kind='followup'", (a,)).fetchone()
    assert fu["format_id"] == ra["format_id"] and fu["subject"].startswith("Re:")


def test_unapproved_formats_fall_back_to_the_writer(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    cid = campaigns.default_id(conn)
    s = json.loads(campaigns.get(conn, cid)["settings"] or "{}")
    s["formats"] = formats.clean({"items": [FMT]})                       # saved but not approved
    conn.execute("UPDATE campaigns SET settings=? WHERE id=?", (json.dumps(s), cid))
    make_lead(conn, status="ready")
    sequencer.tick(conn, cfg, TUE_9AM_CHICAGO)
    assert conn.execute("SELECT format_id FROM messages WHERE kind='first'").fetchone()[0] is None


def test_draft_checks_ai_output(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    cfg = {"offer": {"company": "Zara Web", "one_liner": "Websites for dentists", "proof_points": []}, "playbook": {"report": True}}
    good = {"name": "A", "steps": FMT["steps"]}
    bad = {"name": "B", "steps": {**FMT["steps"], "2": {"body": "Hi {first_name}, visit https://evil.example now"}}}
    with responses.RequestsMock() as rsps:
        rsps.post(llm.API_URL, json=claude({"formats": [good, bad]}))
        items = formats.draft(cfg, 2)
    assert [i["name"] for i in items] == ["A"]                                   # the one with a foreign link is dropped


def test_api_draft_save_approve_and_stats(client, monkeypatch):  # noqa: F811
    a = Api(client)
    camp = a.get("/campaigns").get_json()["items"][0]
    r = a.post("/campaigns/formats/draft", {"campaign_id": camp["id"], "starter": True})
    assert r.status_code == 200 and len(r.get_json()["items"]) == 2
    s = camp["settings"]
    s["formats"] = {"items": r.get_json()["items"], "approved": True}
    r2 = a.patch(f"/campaigns/{camp['id']}", {"settings": s})
    assert r2.status_code == 200, r2.get_json()
    out = r2.get_json()["campaign"]
    assert out["formats_approved"] and out["settings"]["formats"]["approved_hash"]
    s["formats"]["items"][0]["steps"]["2"]["body"] = "Hi {nickname}"
    assert a.patch(f"/campaigns/{camp['id']}", {"settings": s}).status_code == 400
    assert a.post("/campaigns/formats/draft", {"campaign_id": camp["id"]}).status_code in (400, 502)   # no AI key in tests


def test_signal_placeholder():
    from salesagent import formats
    lead = lambda sig: {"signal": sig}
    assert formats.signal_phrase(lead("Hiring on indeed: Senior React Developer (Remote) ")) == "you're hiring a Senior React Developer"
    assert formats.signal_phrase(lead("Hiring (HN Who is hiring): Android engineer")) == "you're hiring an Android engineer"
    assert formats.signal_phrase(lead("Hiring: Dev <script> see http://x.example me@x.example (US)")) == "you're hiring a Dev script see"
    assert formats.signal_phrase(lead("Raised $5M: Acme gets seed")) == "your recent funding news"
    assert formats.signal_phrase(lead("Dentist in Leeds; rating 4.5")) == ""
    body = "Hi {first_name},\n\nI saw {signal}.\nWe help.\n"
    assert formats.fill(body, {"first_name": "Ana", "signal": ""}) == "Hi Ana,\n\nWe help."
    assert "I saw you're hiring" in formats.fill(body, {"first_name": "Ana", "signal": "you're hiring a QA"})
