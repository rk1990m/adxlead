"""`python -m salesagent launch-check`: is the platform ready to take paying customers?

Prints only "ok" / "missing" per item - never a key, address or any other value.
Run after `settings_store.apply_env`, so keys saved in Admin count the same as .env.
"""
from datetime import datetime, timezone

from . import billing, db, offsite, platform_mail, worker
from .config import env


def _set(*names):
    return all(env(n) for n in names)


def checks(conn, now=None):
    now = now or datetime.now(timezone.utc)
    pay = billing.configured()
    app_url = env("APP_URL") or env("DASHBOARD_URL")
    off = db.get_setting(conn, "last_run:offsite") or ""
    items = [
        ("Customer billing: Stripe (USD)", pay["stripe"] and _set("SAAS_STRIPE_WEBHOOK_SECRET"),
         "Admin > SaaS billing: SAAS_STRIPE_SECRET_KEY + SAAS_STRIPE_WEBHOOK_SECRET; webhook /webhooks/saas/stripe"),
        ("Customer billing: Razorpay (INR)", pay["razorpay"] and _set("SAAS_RAZORPAY_WEBHOOK_SECRET"),
         "Admin > SaaS billing: SAAS_RAZORPAY_* + webhook /webhooks/saas/razorpay"),
        ("Platform email (verify, reset, invites)", platform_mail.resend_ready() or platform_mail.smtp_ready(),
         "Admin: PLATFORM_RESEND_* or PLATFORM_SMTP_*; then Send test email"),
        ("Support inbox reading", _set("PLATFORM_IMAP_HOST", "PLATFORM_IMAP_USER", "PLATFORM_IMAP_PASSWORD"),
         "Admin: PLATFORM_IMAP_*"),
        ("App address (https app. host)", app_url.startswith("https://app."), "APP_URL or DASHBOARD_URL"),
        ("AI key", _set("ANTHROPIC_API_KEY") or _set("OPENAI_API_KEY") or _set("GEMINI_API_KEY")
         or _set("OPENROUTER_API_KEY"), "Admin > AI"),
        ("Address check (Reoon/ZeroBounce)", _set("REOON_API_KEY") or _set("ZEROBOUNCE_API_KEY"), "Admin, optional"),
        ("Offsite backup set up", offsite.configured(offsite.settings(db.db_path())), "Admin > Offsite backup"),
        ("Offsite backup last run ok", off.startswith("ok") or " ok " in f" {off} ", "nightly backup cron"),
        ("Worker running", worker.alive(conn, now), "systemctl status salesagent-worker"),
        ("Open sign-up (auto-approve)", (db.get_setting(conn, "signup_auto_approve") or "on") != "off",
         "Admin switch"),
    ]
    return [(name, bool(ok), hint) for name, ok, hint in items]


def report(conn):
    rows = checks(conn)
    for name, ok, hint in rows:
        print(f"{'ok     ' if ok else 'MISSING'}  {name}" + ("" if ok else f"  ({hint})"))
    return 0 if all(ok for name, ok, _ in rows[:5]) else 1
