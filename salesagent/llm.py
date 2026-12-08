"""AI client for Claude, OpenAI, Google Gemini and OpenRouter (no SDKs needed).

Every agent calls `ask` / `ask_json`. The providers are tried in the order set in Settings (AI_PROVIDERS,
e.g. "claude,openai,gemini,openrouter"); a provider without a key is skipped, and if one fails (error, no
credits) the next one is used. Only the four fixed API hosts below are ever called.

`review_provider()` picks a different provider than the writer when one is available, so a second AI checks
the first one's emails (quality.py).
"""
import json
import logging
import re
import threading

from . import net
from .config import env

log = logging.getLogger(__name__)

API_URL = "https://api.anthropic.com/v1/messages"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

PROVIDERS = ("claude", "openai", "gemini", "openrouter")
LABELS = {"claude": "Claude", "openai": "OpenAI", "gemini": "Gemini", "openrouter": "OpenRouter"}
KEY_ENV = {"claude": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY",
           "openrouter": "OPENROUTER_API_KEY"}
# Defaults can be changed in Settings (models are renamed and retired often).
DEFAULT_MODEL = {"openai": "gpt-6.1-terra", "gemini": "gemini-3.5-flash", "openrouter": "openai/gpt-5.4-mini"}
MODEL_ENV = {"openai": "OPENAI_MODEL", "gemini": "GEMINI_MODEL", "openrouter": "OPENROUTER_MODEL"}


class LLMError(RuntimeError):
    pass


# Which model writes what (owner's choice, Dec 2026): cold emails are many and short, so a cheap model; replies,
# proposals and support answers are few and decide the deal, so the stronger model. Admin, AI: AI_COLD_EMAIL_MODEL,
# AI_REPLY_MODEL (haiku | sonnet | gemini | openai). If the chosen provider has no key or fails, the next one is used.
CHOICES = {"haiku": ("claude", "claude-haiku-5-5"), "sonnet": ("claude", "claude-sonnet-5-5"),
           "gemini": ("gemini", None), "openai": ("openai", None)}
TASKS = {"cold": ("AI_COLD_EMAIL_MODEL", "haiku"), "replies": ("AI_REPLY_MODEL", "sonnet")}
_last = threading.local()


def task(name):
    """ask()/ask_json() keyword arguments for a kind of writing: {"model": claude model, "prefer": provider}."""
    setting, default = TASKS[name]
    choice = (env(setting) or default).strip().lower()
    provider, model = CHOICES.get(choice, CHOICES[default])
    return {"model": model or "claude-haiku-5-5", "prefer": provider}


def last_provider():
    """The provider that answered the last ask() in this thread (so a different one can check it)."""
    return getattr(_last, "provider", None)


def order():
    """Providers that have a key, in the order chosen in Settings."""
    chosen = [p.strip().lower() for p in (env("AI_PROVIDERS") or ",".join(PROVIDERS)).split(",")]
    chosen = [p for p in chosen if p in PROVIDERS] + [p for p in PROVIDERS if p not in chosen]
    return [p for p in chosen if env(KEY_ENV[p])]


def available():
    return bool(order())


def review_provider(writer=None):
    """A provider for checking emails: a different one than the one that wrote it, if there is one."""
    o = order()
    writer = writer or last_provider() or (o[0] if o else None)
    others = [p for p in o if p != writer]
    return others[0] if others else (o[0] if o else None)


def _model(provider, claude_model):
    if provider == "claude":
        return claude_model or "claude-haiku-5-5"
    return env(MODEL_ENV[provider]) or DEFAULT_MODEL[provider]


def _b64(image):
    import base64
    return base64.b64encode(image).decode("ascii")


def _mime(image):
    return "image/jpeg" if image[:3] == b"\xff\xd8\xff" else "image/png"


def _claude(prompt, system, model, max_tokens, image=None, timeout=60):
    content = prompt if not image else [
        {"type": "image", "source": {"type": "base64", "media_type": _mime(image), "data": _b64(image)}},
        {"type": "text", "text": prompt}]
    r = net.post(API_URL, headers={"x-api-key": env("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01",
                                   "content-type": "application/json"},
                 json={"model": model, "max_tokens": max_tokens, "system": system,
                       "messages": [{"role": "user", "content": content}]}, timeout=timeout)
    if r.status_code != 200:
        raise LLMError(f"Claude API error {r.status_code}: {r.text[:300]}")
    return "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")


def _openai_style(url, key, prompt, system, model, max_tokens, extra_headers=None, image=None, timeout=60):
    content = prompt if not image else [
        {"type": "image_url", "image_url": {"url": f"data:{_mime(image)};base64," + _b64(image)}},
        {"type": "text", "text": prompt}]
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
    r = net.post(url, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", **(extra_headers or {})},
                 json={"model": model, "messages": msgs, "max_completion_tokens": max_tokens}, timeout=timeout)
    if r.status_code != 200:
        raise LLMError(f"API error {r.status_code}: {r.text[:300]}")
    choices = r.json().get("choices") or []
    return (choices[0].get("message") or {}).get("content") or "" if choices else ""


def _gemini(prompt, system, model, max_tokens, image=None, timeout=60):
    parts = ([{"inline_data": {"mime_type": _mime(image), "data": _b64(image)}}] if image else []) + [{"text": prompt}]
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"maxOutputTokens": max_tokens}}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    r = net.post(GEMINI_URL.format(model=re.sub(r"[^a-zA-Z0-9.\-]", "", model)),
                 headers={"x-goog-api-key": env("GEMINI_API_KEY"), "Content-Type": "application/json"}, json=body, timeout=timeout)
    if r.status_code != 200:
        raise LLMError(f"Gemini API error {r.status_code}: {r.text[:300]}")
    cands = r.json().get("candidates") or []
    parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
    return "".join(p.get("text", "") for p in parts)


def call(provider, prompt, system="", model=None, max_tokens=800, image=None, timeout=None):
    """`image`: PNG/JPEG bytes shown to the model with the prompt (help screenshots); text-only when None."""
    m = _model(provider, model)
    kw = {"image": image} if image else {}
    if timeout:
        kw["timeout"] = timeout
    if provider == "claude":
        return _claude(prompt, system, m, max_tokens, **kw)
    if provider == "openai":
        return _openai_style(OPENAI_URL, env("OPENAI_API_KEY"), prompt, system, m, max_tokens, **kw)
    if provider == "openrouter":
        return _openai_style(OPENROUTER_URL, env("OPENROUTER_API_KEY"), prompt, system, m, max_tokens,
                             {"X-Title": "AdxLead"}, **kw)
    if provider == "gemini":
        return _gemini(prompt, system, m, max_tokens, **kw)
    raise LLMError(f"unknown AI provider {provider}")


def ask(prompt, system="", model="claude-haiku-5-5", max_tokens=800, provider=None, prefer=None, image=None,
        timeout=None, max_providers=None):
    """Ask the first working provider (or exactly `provider`; `prefer` = try this one first, then the rest).
    `model` is the Claude model; the others use the model set for them in Settings."""
    tried = [provider] if provider else order()
    if prefer and not provider and prefer in tried:
        tried = [prefer] + [p for p in tried if p != prefer]
    if not tried:
        raise LLMError("No AI key is set (Claude, OpenAI, Gemini or OpenRouter)")
    if max_providers:
        tried = tried[:max_providers]
    errors = []
    for p in tried:
        try:
            extra = {**({"image": image} if image else {}), **({"timeout": timeout} if timeout else {})}
            text = call(p, prompt, system, model, max_tokens, **extra)
            if text.strip():
                _last.provider = p
                return text
            errors.append(f"{LABELS[p]}: empty answer")
        except Exception as exc:          # next provider
            errors.append(f"{LABELS.get(p, p)}: {str(exc)[:200]}")
            log.warning("AI provider %s failed: %s", p, str(exc)[:200])
    raise LLMError("; ".join(errors))


def ask_json(prompt, **kw):
    text = ask(prompt + "\n\nAnswer with JSON only.", **kw)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise LLMError(f"No JSON in reply: {text[:200]}")
    # strict=False: models often put real line breaks inside JSON strings (multi-line email text)
    return json.loads(m.group(0), strict=False)


def contains_banned(text, banned):
    low = (text or "").lower()
    return [b for b in banned if b.lower() in low]
