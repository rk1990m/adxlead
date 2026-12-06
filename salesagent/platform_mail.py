"""AdxLead's own emails to its customers: verify email, password reset, account approved / paused / closed.

They go from the platform mailbox set in Admin (group "AdxLead email", PLATFORM_SMTP_*), e.g. no-reply@adxlead.com,
never from a customer's mailbox and, once it is set, never from the owner's Cloudesk Work sales mailbox. Until it is
set they fall back to the owner's main mailbox, and Admin shows a warning.
"""
import os

from .config import env

FALLBACK_NAME = "AdxLead"


def configured():
    return bool(env("PLATFORM_SMTP_HOST") and env("PLATFORM_SMTP_USER") and env("PLATFORM_SMTP_PASSWORD"))


def mailbox():
    """mailer.send mailbox details for AdxLead's own emails."""
    if configured():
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


def send(to, subject, body):
    from . import mailer
    return mailer.send(to, subject, body, mailbox=mailbox())
