"""Several AI providers with fallback, and the quality checks on what they write."""
import json

import responses

from salesagent import campaigns, db, llm, quality, sequencer
from salesagent.schedule import parse


def keys(monkeypatch, **k):
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "AI_PROVIDERS"):
        monkeypatch.delenv(name, raising=False)
    for name, v in k.items():
        monkeypatch.setenv(name, v)


def test_order_and_fallback(monkeypatch):
    keys(monkeypatch, ANTHROPIC_API_KEY="a", OPENAI_API_KEY="o", GEMINI_API_KEY="g", AI_PROVIDERS="openai,claude")
    assert llm.order() == ["openai", "claude", "gemini"] and llm.review_provider() == "claude"
    with responses.RequestsMock() as rs:
        rs.post(llm.OPENAI_URL, status=429, json={"error": "no credits"})
        rs.post(llm.API_URL, json={"content": [{"type": "text", "text": "from claude"}]})
        assert llm.ask("hi") == "from claude"                      # OpenAI failed -> Claude answered


def test_each_provider_format(monkeypatch):
    keys(monkeypatch, GEMINI_API_KEY="g", OPENROUTER_API_KEY="r", OPENAI_API_KEY="o")
    with responses.RequestsMock() as rs:
        rs.post(llm.GEMINI_URL.format(model="gemini-3.5-flash"), json={"candidates": [{"content": {"parts": [{"text": "gem"}]}}]})
        rs.post(llm.OPENROUTER_URL, json={"choices": [{"message": {"content": "router"}}]})
        rs.post(llm.OPENAI_URL, json={"choices": [{"message": {"content": "oai"}}]})
        assert llm.ask("x", provider="gemini") == "gem"
        assert llm.ask("x", provider="openrouter") == "router"
        assert llm.ask("x", provider="openai") == "oai"
        assert rs.calls[0].request.headers["x-goog-api-key"] == "g"
        assert json.loads(rs.calls[2].request.body)["model"] == "gpt-6.1-terra"


def test_no_keys_means_rules_and_templates(monkeypatch):
    keys(monkeypatch)
    assert not llm.available() and llm.review_provider() is None


def test_rule_checks():
    lead = {"company": "Smile Dental", "domain": "smile.example"}
    good = "Hi Priya, I looked at the Smile Dental website and the booking page loads slowly on phones. " \
           "That can cost patients who search at night. Would a short call next week help? I can show what I'd fix first."
    s, notes = quality.rule_check("Smile Dental's booking page", good, lead)
    assert s >= 90, notes
    s, notes = quality.rule_check("FREE offer!!!", "Dear Sir, [Name] act now, guaranteed results!!! click here", lead)
    assert s < 40 and any("placeholder" in n for n in notes)


def test_first_emails_of_a_campaign_wait_for_approval(conn, cfg, monkeypatch):
    keys(monkeypatch)
    cfg = dict(cfg, autopilot=True, quality={"approve_first": 2})
    c = campaigns.ensure_default(conn, cfg)
    ids = [db.add_lead(conn, source="maps", company=f"Shop{i} Ltd", domain=f"shop{i}.example", email=f"a@shop{i}.example",
                       campaign_id=c, status="ready", city="Leeds") for i in range(3)]
    now = parse("2026-12-08T15:00:00+00:00")
    statuses = []
    for lid in ids:
        sequencer.queue_step(conn, db.get_lead(conn, lid), 1, cfg, now)
        m = conn.execute("SELECT status, note, quality FROM messages WHERE lead_id=?", (lid,)).fetchone()
        statuses.append(m["status"])
        if m["status"] == "draft":
            conn.execute("UPDATE messages SET status='sent' WHERE lead_id=?", (lid,))   # owner approved, it went out
            conn.commit()
        assert m["quality"] is not None
    assert statuses == ["draft", "draft", "approved"]


def test_weak_ai_reply_waits_for_owner(conn, cfg, monkeypatch):
    keys(monkeypatch, ANTHROPIC_API_KEY="a")
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: {"score": 3, "notes": ["doesn't answer the question"]})
    r = quality.review("", "Thanks for your note, we will get back to you about everything soon.", cfg, None, "reply")
    assert not r["ok"] and "doesn't answer" in quality.note(r)
