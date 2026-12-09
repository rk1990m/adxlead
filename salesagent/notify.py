"""Alerts to the owner (email + optional Slack)."""
import logging

from . import net
from .config import env

log = logging.getLogger(__name__)


def owner(subject, body, cfg=None, mail_sender=None, attachments=None):
    """Best-effort: never raises."""
    sent = False
    to = env("OWNER_EMAIL")
    if to:
        try:
            from . import mailer
            extra = {"attachments": attachments} if attachments else {}
            (mail_sender or mailer.send)(to, f"[Sales Agent] {subject}", body, **extra)
            sent = True
        except Exception as exc:
            log.warning("owner email failed: %s", exc)
    hook = env("SLACK_WEBHOOK_URL")
    if hook and not hook.startswith("https://hooks.slack.com/"):
        log.warning("Slack webhook ignored: it must start with https://hooks.slack.com/")
        hook = ""
    if hook:
        try:
            net.post(hook, json={"text": f"*{slack_escape(subject)}*\n{slack_escape(body[:2500])}"}, timeout=10)
            sent = True
        except Exception as exc:
            log.warning("slack failed: %s", exc)
    return sent


def slack_escape(text):
    """Slack reads <url|label> as a link and <!channel> as a ping. Alerts quote lead names and emails (outsiders'
    words): "<https://evil.example|Open dashboard>" as a company name must arrive as text, not a disguised link."""
    return str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def dashboard_link(path=""):
    # the owner's dashboard; PUBLIC_BASE_URL may be the user's link domain, which serves only public pages
    base = (env("DASHBOARD_URL") or env("PUBLIC_BASE_URL")).rstrip("/")
    return f"{base}{path}" if base else path
