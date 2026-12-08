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


WATCH = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "SAAS_STRIPE_SECRET_KEY",
         "SAAS_RAZORPAY_KEY_ID", "SAAS_RAZORPAY_KEY_SECRET", "BACKUP_S3_BUCKET", "REOON_API_KEY", "PLATFORM_RESEND_API_KEY")


def keys_report(conn):
    """Where did saved keys go? Names and yes/no only - never a value."""
    import os
    import sqlite3
    from pathlib import Path
    from . import crypto, settings_store
    print("Saved in this database (env:NAME): readable / UNREADABLE (master key changed)")
    rows = conn.execute("SELECT key, value FROM settings WHERE key LIKE 'env:%' ORDER BY key").fetchall()
    for key, raw in rows:
        name = key[4:]
        if not raw:
            continue
        state = ("UNREADABLE" if settings_store.unreadable(conn, name)
                 else "readable  " if settings_store.get_env_value(conn, name) else "EMPTY     ")
        print(f"  {state}  {name}")
    print(f"  ({len([r for r in rows if r[1]])} saved)")
    print("In the .env file / process (name only):", ", ".join(n for n in WATCH if (os.environ.get(n) or "").strip()) or "none of the watched keys")
    print("Older copies of the database that hold watched keys:")
    folder = Path(db.db_path()).parent
    found = False
    for f in sorted(folder.rglob("*.db*"))[-60:]:
        if f.suffix not in (".db",) and not f.name.endswith(".db"):
            continue
        try:
            c = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
            names = [k[4:] for (k,) in c.execute("SELECT key FROM settings WHERE key LIKE 'env:%' AND value != ''")
                     if k[4:] in WATCH]
            c.close()
        except sqlite3.Error:
            continue
        if names:
            found = True
            print(f"  {f.relative_to(folder)}: {', '.join(names)}")
    if not found:
        print("  none")
    return 0
