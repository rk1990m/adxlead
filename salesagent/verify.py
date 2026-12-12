"""Check an address before the first cold email (Reoon or ZeroBounce). A customer account's own key (Settings,
Integrations, Lead data keys) comes first; else the platform's (Admin), while the platform owner allows that.

valid -> send. invalid (no mailbox, disabled, disposable, spam trap, do-not-mail) -> never sent: marked invalid in the
master for everyone and the lead moves to the company's next known address (or stops). risky (catch-all, inbox full,
role account) and unknown -> sent, unless the campaign chose strict (`sending.verify_strict`).
Each address is checked once per CACHE_DAYS (master_emails.verified / verified_at) to save credits. No key = no check
(the auditor's MX check and bounce learning still apply). Only the two fixed API hosts are called.
"""
import logging
from datetime import datetime, timedelta, timezone

from . import db, keyusage, master, net
from .config import env, key_source

log = logging.getLogger(__name__)

CACHE_DAYS = 90
REOON = "https://emailverifier.reoon.com/api/v1/verify"
ZEROBOUNCE = "https://api.zerobounce.net/v2/validate"
REOON_MAP = {"safe": "valid", "valid": "valid", "invalid": "invalid", "disabled": "invalid", "disposable": "invalid",
             "spamtrap": "invalid", "inbox_full": "risky", "catch_all": "risky", "role_account": "risky", "unknown": "unknown"}
ZB_MAP = {"valid": "valid", "invalid": "invalid", "spamtrap": "invalid", "abuse": "invalid", "do_not_mail": "invalid",
          "catch-all": "risky", "unknown": "unknown"}


KEYS = (("reoon", "REOON_API_KEY"), ("zerobounce", "ZEROBOUNCE_API_KEY"))


def provider():
    """The account's own checker first (Reoon, then ZeroBounce), then the platform's."""
    for name, key in KEYS:
        if key_source(key) == "own":
            return name
    for name, key in KEYS:
        if env(key):
            return name
    return None


def ask(email, http_get=None):
    """valid | risky | invalid | unknown from the provider (unknown on any error: never blocks on our failure)."""
    p, http_get = provider(), http_get or net.get
    if not p:
        return None
    key = dict(KEYS)[p]
    source = key_source(key)
    try:
        if p == "reoon":
            r = http_get(REOON, params={"email": email, "key": env(key), "mode": "power"}, timeout=60)
            raw = (r.json() or {}).get("status")
            out = REOON_MAP.get(str(raw or "").lower(), "unknown")
        else:
            r = http_get(ZEROBOUNCE, params={"api_key": env(key), "email": email}, timeout=30)
            out = ZB_MAP.get(str((r.json() or {}).get("status") or "").lower(), "unknown")
        keyusage.record(p, source)
        return out
    except Exception as exc:
        log.warning("verify: %s check failed (%s)", p, type(exc).__name__)   # error text can hold the key from the URL
        keyusage.record(p, source, failed=True)
        return "unknown"


def check(conn, email, now=None, http_get=None):
    """The address's verdict, from the 90-day cache or the provider. None = no provider set."""
    email = (email or "").strip().lower()
    if not email or not provider():
        return None
    now = now or datetime.now(timezone.utc)
    row = conn.execute("SELECT verified, verified_at FROM master_emails WHERE email=?", (email,)).fetchone()
    if row and row["verified"] and row["verified_at"]:
        try:
            if now - datetime.fromisoformat(row["verified_at"]) < timedelta(days=CACHE_DAYS):
                return row["verified"]
        except ValueError:
            pass
    res = ask(email, http_get)
    keyusage.flush(conn)
    if res and res != "unknown":
        conn.execute("INSERT OR IGNORE INTO master_emails (company_id, email, status, first_seen) VALUES (NULL, ?, 'unknown', ?)",
                     (email, now.isoformat()))
        conn.execute("UPDATE master_emails SET verified=?, verified_at=?" + (", status='invalid'" if res == "invalid" else "")
                     + " WHERE email=?", (res, now.isoformat(), email))
        conn.commit()
    return res


def gate(conn, cfg, lead, now=None, http_get=None):
    """Before a lead's first cold email. True = go ahead (the lead's email may have been switched to a better one)."""
    if not provider():
        return True
    strict = bool((cfg.get("sending") or {}).get("verify_strict"))
    tried = []
    email = lead["email"]
    for _ in range(3):
        res = check(conn, email, now, http_get)
        if res in ("valid", None) or (res in ("risky", "unknown") and not strict):
            if email != lead["email"]:
                db.update_lead(conn, lead["id"], email=email)
                db.log_event(conn, lead["id"], "email_switched", f"{lead['email']} failed the address check; using {email}")
            return True
        tried.append(email)
        nxt = master.best_email(conn, lead["company_id"], exclude=tried) if lead["company_id"] else None
        if not nxt or db.is_suppressed(conn, nxt, db.account_of(conn, lead)):
            break
        email = nxt
    why = "no deliverable email (address check)" if not strict else "email not confirmed by the address check (strict)"
    db.update_lead(conn, lead["id"], fit_reason=why)
    db.set_status(conn, lead["id"], "disqualified", why)
    return False
