"""Small Claude API client (no SDK needed)."""
import json
import logging
import re

from . import net
from .config import env

log = logging.getLogger(__name__)

API_URL = "https://api.anthropic.com/v1/messages"


class LLMError(RuntimeError):
    pass


def available():
    return bool(env("ANTHROPIC_API_KEY"))


def ask(prompt, system="", model="claude-haiku-5-5", max_tokens=800):
    if not available():
        raise LLMError("ANTHROPIC_API_KEY is not set")
    r = net.post(
        API_URL,
        headers={"x-api-key": env("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": model, "max_tokens": max_tokens, "system": system,
              "messages": [{"role": "user", "content": prompt}]},
        timeout=60,
    )
    if r.status_code != 200:
        raise LLMError(f"Claude API error {r.status_code}: {r.text[:300]}")
    return "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")


def ask_json(prompt, **kw):
    text = ask(prompt + "\n\nAnswer with JSON only.", **kw)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise LLMError(f"No JSON in reply: {text[:200]}")
    return json.loads(m.group(0))


def contains_banned(text, banned):
    low = (text or "").lower()
    return [b for b in banned if b.lower() in low]
