"""Which model writes what: cold emails cheap, replies strong, and the check always by a different AI."""
from salesagent import llm


def keys(monkeypatch, *names):
    for n in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "AI_PROVIDERS",
              "AI_COLD_EMAIL_MODEL", "AI_REPLY_MODEL"):
        monkeypatch.delenv(n, raising=False)
    for n in names:
        monkeypatch.setenv(n, "k")


def test_defaults_cold_haiku_replies_sonnet(monkeypatch):
    keys(monkeypatch, "ANTHROPIC_API_KEY")
    assert llm.task("cold") == {"model": "claude-haiku-5-5", "prefer": "claude"}
    assert llm.task("replies") == {"model": "claude-sonnet-5-5", "prefer": "claude"}
    monkeypatch.setenv("AI_COLD_EMAIL_MODEL", "Gemini")
    assert llm.task("cold")["prefer"] == "gemini"
    monkeypatch.setenv("AI_REPLY_MODEL", "nonsense")
    assert llm.task("replies")["model"] == "claude-sonnet-5-5"          # unknown value -> the default


def test_preferred_provider_goes_first_and_falls_back(monkeypatch):
    keys(monkeypatch, "ANTHROPIC_API_KEY", "GEMINI_API_KEY")
    calls = []

    def fake_call(p, prompt, system, model, max_tokens):
        calls.append((p, model))
        if p == "gemini":
            raise RuntimeError("quota")
        return "ok"
    monkeypatch.setattr(llm, "call", fake_call)
    assert llm.ask("x", prefer="gemini", model="claude-haiku-5-5") == "ok"
    assert [c[0] for c in calls] == ["gemini", "claude"] and llm.last_provider() == "claude"


def test_reviewer_is_never_the_writer(monkeypatch):
    keys(monkeypatch, "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY")
    monkeypatch.setattr(llm, "call", lambda p, *a, **k: "ok")
    llm.ask("x", prefer="gemini")
    assert llm.review_provider() == "claude"
    llm.ask("x", prefer="claude")
    assert llm.review_provider() != "claude"


def test_writer_and_closer_use_their_task_models(monkeypatch):
    keys(monkeypatch, "ANTHROPIC_API_KEY")
    seen = []
    monkeypatch.setattr(llm, "call", lambda p, prompt, system, model, max_tokens: seen.append(model) or '{"subject": "s", "body": "b"}')
    llm.ask_json("write", **llm.task("cold"))
    llm.ask_json("reply", **llm.task("replies"))
    assert seen == ["claude-haiku-5-5", "claude-sonnet-5-5"]
