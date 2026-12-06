"""AdxLead's own emails to its customers: verify email, password reset, account approved / paused / closed, invites.

How they go out (Admin, group "AdxLead email"):
1. Resend API, when PLATFORM_RESEND_API_KEY and PLATFORM_FROM_EMAIL are set (from address on a domain verified in Resend).
2. Else the platform SMTP mailbox (PLATFORM_SMTP_*), e.g. support@adxlead.com on Hostinger (smtp.hostinger.com, 465).
3. Else the owner's main mailbox from the process environment, and Admin shows a warning.
Never a customer's mailbox. PLATFORM_REPLY_TO (e.g. support@adxlead.com) is where customers' replies go.
Only api.resend.com is called (fixed host, net.post).
"""
import os
import uuid

from . import net
from .config import env

FALLBACK_NAME = "AdxLead"
RESEND_URL = "https://api.resend.com/emails"


class PlatformMailError(Exception):
    pass


def resend_ready():
    return bool(env("PLATFORM_RESEND_API_KEY") and env("PLATFORM_FROM_EMAIL"))


def smtp_ready():
    return bool(env("PLATFORM_SMTP_HOST") and env("PLATFORM_SMTP_USER") and env("PLATFORM_SMTP_PASSWORD"))


def configured():
    return resend_ready() or smtp_ready()


def provider():
    return "resend" if resend_ready() else "smtp" if smtp_ready() else "fallback"


def mailbox():
    """mailer.send mailbox details for the SMTP routes."""
    if smtp_ready():
        user = env("PLATFORM_SMTP_USER")
        return {"own_server": True, "smtp_host": env("PLATFORM_SMTP_HOST"), "smtp_port": env("PLATFORM_SMTP_PORT") or "587",
                "smtp_user": user, "smtp_password": env("PLATFORM_SMTP_PASSWORD"),
                "from_email": env("PLATFORM_FROM_EMAIL") or user, "from_name": env("PLATFORM_FROM_NAME") or FALLBACK_NAME}
    # Fallback: the owner's main mailbox from the process environment. Read directly so a customer's own mailbox
    # (config.account_env) is never used for AdxLead's emails.
    user = os.environ.get("SMTP_USER", "")
    return {"own_server": True, "smtp_host": os.environ.get("SMTP_HOST", ""), "smtp_port": os.environ.get("SMTP_PORT") or "587",
            "smtp_user": user, "smtp_password": os.environ.get("SMTP_PASSWORD", ""),
            "from_email": os.environ.get("FROM_EMAIL") or user, "from_name": FALLBACK_NAME}


def send_resend(to, subject, body, http_post=None, in_reply_to=None):
    name = env("PLATFORM_FROM_NAME") or FALLBACK_NAME
    payload = {"from": f"{name} <{env('PLATFORM_FROM_EMAIL')}>", "to": [to], "subject": subject, "text": body}
    if env("PLATFORM_REPLY_TO"):
        payload["reply_to"] = env("PLATFORM_REPLY_TO")
    if in_reply_to:                        # keep a support answer in the customer's thread
        payload["headers"] = {"In-Reply-To": in_reply_to, "References": in_reply_to}
    r = (http_post or net.post)(RESEND_URL, json=payload, timeout=20,
                                headers={"Authorization": f"Bearer {env('PLATFORM_RESEND_API_KEY')}",
                                         "Idempotency-Key": str(uuid.uuid4())})
    if r.status_code >= 300:
        try:
            msg = (r.json() or {}).get("message") or r.text
        except ValueError:
            msg = r.text
        raise PlatformMailError(f"Resend answered {r.status_code}: {str(msg)[:200]}")
    return (r.json() or {}).get("id")


def send(to, subject, body, in_reply_to=None):
    if resend_ready():
        return send_resend(to, subject, body, in_reply_to=in_reply_to)
    from . import mailer
    return mailer.send(to, subject, body, in_reply_to=in_reply_to, mailbox=mailbox(), reply_to=env("PLATFORM_REPLY_TO") or None)
