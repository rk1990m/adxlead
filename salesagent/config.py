"""Loads config.yaml and .env."""
import contextvars
import os
from contextlib import contextmanager
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:  # optional
    pass


# Settings that belong to one account (its mailbox, link domain, payments, alerts, bulk email). While a customer
# account's work runs, env() answers these from that account's own saved settings and NEVER from the process
# environment, which holds the owner's values. Platform settings (AI and data keys, server) stay shared.
ACCOUNT_ENV = {
    "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "IMAP_HOST", "IMAP_PORT", "FROM_EMAIL", "FROM_NAME",
    "OWNER_EMAIL", "SLACK_WEBHOOK_URL", "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET",
    "STRIPE_WEBHOOK_SECRET", "PUBLIC_BASE_URL", "DASHBOARD_URL", "BULK_PROVIDER", "MAILCHIMP_API_KEY",
    "MAILCHIMP_LIST_ID", "BREVO_API_KEY", "BREVO_LIST_ID", "BULK_SYNC_CLIENTS", "PRIVACY_EMAIL",
}
# Lead data keys a customer account may bring itself (owner 2026-12-12): its own Google Places, Firecrawl and email
# checker keys. While its work runs, env() answers these with the account's own key; without one, with the platform's
# key only while the platform owner allows it (Admin switch, platform setting `customers_use_platform_keys`, default on).
ACCOUNT_OWN_KEYS = {"GOOGLE_PLACES_API_KEY", "FIRECRAWL_API_KEY", "REOON_API_KEY", "ZEROBOUNCE_API_KEY"}
_account_env = contextvars.ContextVar("account_env", default=None)


def env(name, default=""):
    scoped = _account_env.get()
    if scoped is not None and name in ACCOUNT_ENV:
        return str(scoped.get(name) or default).strip()
    if scoped is not None and name in ACCOUNT_OWN_KEYS:
        own = str(scoped.get(name) or "").strip()
        if own:
            return own
        if str(scoped.get("__platform_keys__", "1")) == "0":
            return str(default).strip()
    return os.environ.get(name, default).strip()


def key_source(name):
    """Whose key env(name) uses right now: "own" (the running customer account's), "platform", or None (no key)."""
    scoped = _account_env.get()
    if scoped is not None and name in ACCOUNT_OWN_KEYS and str(scoped.get(name) or "").strip():
        return "own"
    return "platform" if env(name) else None


@contextmanager
def account_env(values):
    """Run a block as a customer account: values = that account's settings (None = the owner/platform)."""
    token = _account_env.set(dict(values) if values is not None else None)
    try:
        yield
    finally:
        _account_env.reset(token)


def set_account_env(values):
    """Same as account_env() for code that can't use a with-block (Flask before/after request). Returns a token."""
    return _account_env.set(dict(values) if values is not None else None)


def reset_account_env(token):
    _account_env.reset(token)


def customer_scope():
    """True while running as a customer account (its settings came from its own database, typed in by the customer -
    e.g. its main mailbox's SMTP/IMAP server, which must then pass the same checks as any user-typed server)."""
    return _account_env.get() is not None


def current_account_id():
    """The customer account whose work is running (1 = the owner/platform)."""
    scoped = _account_env.get()
    try:
        return int((scoped or {}).get("__account__") or 1)
    except (TypeError, ValueError):
        return 1


def tenant_config():
    """Base config for a customer account: the shipped defaults with the owner's offer removed."""
    with open(ROOT / "config.example.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    offer = cfg.setdefault("offer", {})
    for k in list(offer):
        offer[k] = [] if isinstance(offer[k], list) else ""
    cfg["autopilot"] = False
    return cfg


def load_config(path=None):
    path = Path(path or env("SALESAGENT_CONFIG") or ROOT / "config.yaml")
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        path = ROOT / "config.example.yaml"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}
