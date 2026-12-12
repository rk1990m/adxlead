"""Settings saved from the dashboard (stored in the database).

- Keys/passwords ("secrets") override the matching .env value when filled in.
- Business settings override config.yaml.
Every process (dashboard and cron runs) applies these on start, so changes take
effect on the next run without editing any file.
"""
import json
import os
import secrets

from werkzeug.security import check_password_hash, generate_password_hash

import logging

from . import crypto, db
from .config import ROOT

log = logging.getLogger(__name__)

LEAD_KEYS = "Lead data keys"      # a customer account may save its own (config.ACCOUNT_OWN_KEYS)

# (env name, label, help, is_secret, group)
ENV_FIELDS = [
    ("ANTHROPIC_API_KEY", "Claude API key", "console.anthropic.com -> API Keys. Used by every agent to write and read emails.", True, "AI"),
    ("OPENAI_API_KEY", "OpenAI API key (optional)", "platform.openai.com -> API keys", True, "AI"),
    ("OPENAI_MODEL", "OpenAI model", "Empty = gpt-6.1-terra", False, "AI"),
    ("GEMINI_API_KEY", "Google Gemini API key (optional)", "aistudio.google.com -> Get API key", True, "AI"),
    ("GEMINI_MODEL", "Gemini model", "Empty = gemini-3.5-flash", False, "AI"),
    ("OPENROUTER_API_KEY", "OpenRouter API key (optional)", "openrouter.ai -> Keys. One key for many models.", True, "AI"),
    ("OPENROUTER_MODEL", "OpenRouter model", "Empty = openai/gpt-5.4-mini", False, "AI"),
    ("AI_COLD_EMAIL_MODEL", "Cold emails written by", "haiku (cheap, default), gemini (cheap) or sonnet (best, about 20x the cost). Cold emails are most of the volume.", False, "AI"),
    ("AI_REPLY_MODEL", "Replies, proposals and support written by", "sonnet (best, default), haiku or gemini. Few emails, but they decide the deal.", False, "AI"),
    ("AI_PROVIDERS", "Which AI first", "Order to try, e.g. claude,openai,gemini,openrouter. If one fails the next is used.", False, "AI"),
    ("SMTP_HOST", "SMTP server", "Google Workspace / Gmail: smtp.gmail.com", False, "Email"),
    ("SMTP_PORT", "SMTP port", "Usually 587", False, "Email"),
    ("SMTP_USER", "Email login", "The mailbox address that sends emails", False, "Email"),
    ("SMTP_PASSWORD", "Email app password", "Google: Account -> Security -> 2-Step Verification -> App passwords", True, "Email"),
    ("IMAP_HOST", "IMAP server (for reading replies)", "Gmail: imap.gmail.com", False, "Email"),
    ("IMAP_PORT", "IMAP port", "Usually 993", False, "Email"),
    ("FROM_EMAIL", "From address", "Usually the same as Email login", False, "Email"),
    ("FROM_NAME", "From name", "e.g. Rohit from Cloudesk Work", False, "Email"),
    ("OWNER_EMAIL", "Your email for alerts", "Alerts and the daily report go here", False, "Alerts"),
    ("SLACK_WEBHOOK_URL", "Slack webhook (optional)", "Alerts also go to Slack", True, "Alerts"),
    ("RAZORPAY_KEY_ID", "Razorpay Key ID", "The same key Cloudesk Work uses (rzp_live_...)", False, "Payments"),
    ("RAZORPAY_KEY_SECRET", "Razorpay Key Secret", "Never regenerate it in Razorpay - that breaks the Cloudesk Work checkout", True, "Payments"),
    ("PUBLIC_BASE_URL", "Public address", "Your own link address, e.g. https://link.yourbusiness.com. Unsubscribe, report, proposal and payment links in your emails use it. Point it to this app in your DNS first, or the links break.", False, "Website"),
    ("DASHBOARD_URL", "Dashboard address (optional)", "Optional. Where you open this dashboard. Links in alert emails to you use it. Empty: the public address.", False, "Website"),
    ("BULK_PROVIDER", "Bulk email service", "mailchimp or brevo", False, "Bulk email"),
    ("MAILCHIMP_API_KEY", "Mailchimp API key", "Mailchimp: Profile, Extras, API keys, Create A Key. Ends with -us21 or similar.", True, "Bulk email"),
    ("MAILCHIMP_LIST_ID", "Mailchimp audience", "Picked from your audiences after the key is saved", False, "Bulk email"),
    ("BREVO_API_KEY", "Brevo API key", "Brevo: your name (top right), SMTP & API, API keys, Generate a new API key", True, "Bulk email"),
    ("BREVO_LIST_ID", "Brevo list", "Picked from your lists after the key is saved", False, "Bulk email"),
    ("BULK_SYNC_CLIENTS", "Add new clients automatically", "on = every won client is added to the list", False, "Bulk email"),
    ("SAAS_STRIPE_SECRET_KEY", "Stripe secret key (AdxLead plans)", "For customers paying AdxLead in US dollars. Stripe, Developers, API keys (sk_live_...). Not the Cloudesk Work keys.", True, "SaaS billing"),
    ("SAAS_STRIPE_WEBHOOK_SECRET", "Stripe webhook secret (AdxLead plans)", "Stripe, Developers, Webhooks: endpoint https://adxlead.com/webhooks/saas/stripe (whsec_...)", True, "SaaS billing"),
    ("SAAS_RAZORPAY_KEY_ID", "Razorpay Key ID (AdxLead plans)", "For customers paying AdxLead in rupees. Use a separate Razorpay account or key, not the Cloudesk Work one.", False, "SaaS billing"),
    ("SAAS_RAZORPAY_KEY_SECRET", "Razorpay Key Secret (AdxLead plans)", "", True, "SaaS billing"),
    ("SAAS_RAZORPAY_WEBHOOK_SECRET", "Razorpay webhook secret (AdxLead plans)", "Razorpay, Settings, Webhooks: https://adxlead.com/webhooks/saas/razorpay with subscription events", True, "SaaS billing"),
    ("PLATFORM_RESEND_API_KEY", "Resend API key (AdxLead emails)", "Optional. With a Resend key, AdxLead's own emails go through Resend instead of SMTP. resend.com, API Keys, Create (Sending access). Verify adxlead.com in Resend, Domains first.", True, "AdxLead email"),
    ("PLATFORM_SMTP_HOST", "SMTP server (AdxLead emails)", "Or a mailbox for AdxLead's own emails (verify email, password reset, account approved, invites). Hostinger: smtp.hostinger.com", False, "AdxLead email"),
    ("PLATFORM_SMTP_PORT", "SMTP port (AdxLead emails)", "Hostinger: 465 (or 587)", False, "AdxLead email"),
    ("PLATFORM_SMTP_USER", "Login (AdxLead emails)", "e.g. no-reply@adxlead.com. Not your Cloudesk Work sales mailbox.", False, "AdxLead email"),
    ("PLATFORM_SMTP_PASSWORD", "Password or app password (AdxLead emails)", "", True, "AdxLead email"),
    ("PLATFORM_FROM_EMAIL", "From address (AdxLead emails)", "e.g. no-reply@adxlead.com. Needed for Resend; for SMTP empty = the login", False, "AdxLead email"),
    ("PLATFORM_FROM_NAME", "From name (AdxLead emails)", "Empty = AdxLead", False, "AdxLead email"),
    ("PLATFORM_REPLY_TO", "Reply-to address (AdxLead emails)", "Where customers' replies go, e.g. support@adxlead.com", False, "AdxLead email"),
    ("PLATFORM_IMAP_HOST", "IMAP server (support inbox)", "To let AdxLead read and answer customers' emails to support@. Hostinger: imap.hostinger.com", False, "AdxLead email"),
    ("PLATFORM_IMAP_PORT", "IMAP port (support inbox)", "Usually 993", False, "AdxLead email"),
    ("PLATFORM_IMAP_USER", "Support inbox login", "e.g. support@adxlead.com", False, "AdxLead email"),
    ("PLATFORM_IMAP_PASSWORD", "Support inbox password", "", True, "AdxLead email"),
    ("BACKUP_S3_BUCKET", "Bucket", "A private bucket for nightly backups (Amazon S3, Cloudflare R2, Backblaze B2 or any S3-compatible storage).", False, "Offsite backup"),
    ("BACKUP_S3_REGION", "Region", "e.g. ap-south-1 (Amazon), auto (Cloudflare R2), us-west-004 (Backblaze)", False, "Offsite backup"),
    ("BACKUP_S3_ENDPOINT", "Endpoint (not needed for Amazon S3)", "R2: https://<account id>.r2.cloudflarestorage.com  B2: https://s3.us-west-004.backblazeb2.com", False, "Offsite backup"),
    ("BACKUP_S3_ACCESS_KEY", "Access key ID", "A key that can only write to this bucket", False, "Offsite backup"),
    ("BACKUP_S3_SECRET_KEY", "Secret access key", "", True, "Offsite backup"),
    ("BACKUP_LOCAL_DIR", "Second copy on this server (folder)", "e.g. /var/backups/adxlead - encrypted copies in a folder outside the app. Protects against a bad update, not a lost server.", False, "Offsite backup"),
    ("SES_REGION", "Amazon SES region", "Where your SES account is set up, e.g. ap-south-1 (Mumbai)", False, "Bulk email (Amazon SES)"),
    ("SES_ACCESS_KEY_ID", "Access key ID", "An IAM user that may only use SES (AmazonSESFullAccess or a smaller policy). Never your root keys.", False, "Bulk email (Amazon SES)"),
    ("SES_SECRET_ACCESS_KEY", "Secret access key", "", True, "Bulk email (Amazon SES)"),
    ("SES_AWS_ACCOUNT_ID", "AWS account number", "12 digits, top right of the AWS console. Needed only for tenants.", False, "Bulk email (Amazon SES)"),
    ("SES_CONFIGURATION_SET", "Configuration set", "SES, Configuration sets: one with an event destination to SNS for Bounce, Complaint and Delivery", False, "Bulk email (Amazon SES)"),
    ("SES_SNS_TOPIC_ARN", "SNS topic ARN", "The topic that set sends to, subscribed (HTTPS) to https://adxlead.com/webhooks/ses. Only this topic is accepted.", False, "Bulk email (Amazon SES)"),
    ("SES_TENANTS", "One SES tenant per customer", "on = each customer's reputation is kept apart in SES (needs tenant pricing on your SES account)", False, "Bulk email (Amazon SES)"),
    ("TELEGRAM_BOT_TOKEN", "Bot token", "From @BotFather in Telegram: /newbot, then copy the token. Users connect their own Telegram in Settings, Integrations and get only their booking notifications.", True, "Telegram bot"),
    ("PAGESPEED_API_KEY", "PageSpeed API key (optional)", "Adds Google speed scores to audits", True, "Optional"),
    ("GOOGLE_PLACES_API_KEY", "Google Places API key (optional)", "Google Cloud console: a project with Places API (New) on, APIs and Services, Credentials, Create API key. Searches Google Maps for businesses.", True, LEAD_KEYS),
    ("FIRECRAWL_API_KEY", "Firecrawl API key (optional)", "firecrawl.dev, sign in, API Keys (starts with fc-). Business websites are then read through Firecrawl instead of this server.", True, LEAD_KEYS),
    ("REOON_API_KEY", "Reoon email checker key (optional)", "reoon.com, API. Checks each address before the first cold email; free plan 600 checks a month", True, LEAD_KEYS),
    ("ZEROBOUNCE_API_KEY", "ZeroBounce key (optional)", "zerobounce.net, API. Used only when no Reoon key is set", True, LEAD_KEYS),
    ("GOOGLE_SERVICE_ACCOUNT_JSON", "Service account key (JSON)", "Google Cloud console: a project with the Google Sheets API on, "
     "IAM > Service accounts > Keys > Add key > JSON. Paste the whole file. Users share their lead sheet with its email "
     "(Viewer) - no Google sign-in for them.", True, "Google Sheets"),
]
ENV_NAMES = {f[0] for f in ENV_FIELDS}

# (path in config, label, help, kind)  kind: text | lines | csv | int | bool
CONFIG_FIELDS = [
    ("offer.sender_name", "Your name in emails", "", "text"),
    ("offer.sender_title", "Your title", "e.g. Founder, Cloudesk Work", "text"),
    ("offer.booking_link", "Calendly link", "Interested leads get this link to book a call", "text"),
    ("offer.postal_address", "Postal address", "Required at the bottom of every cold email", "text"),
    ("offer.brand_link", "Link your business name to", "Your business name becomes a link in every email. Empty: your main website. "
     "Fill it only for another page, e.g. https://www.yourbusiness.com (starts with https://)", "text"),
    ("offer.call_to_action", "Call to action", "Last line of the first email", "text"),
    ("offer.banned_phrases", "Banned phrases (private)", "One per line. The agents never write these. Stored only here, never on GitHub.", "lines"),
    ("autopilot", "Autopilot", "On = emails go out automatically. Off = every email waits for your approval.", "bool"),
    ("sending.daily_limit", "Daily email limit", "Hard cap once the mailbox is warmed up", "int"),
    ("hunter.maps.scraper.concurrency", "Google Maps scraper speed", "1 on a shared server, 2 on a dedicated one", "int"),
    ("deals.max_extra_discount", "Max extra discount %", "Most you allow on top of official discounts (0 = none)", "int"),
]

FLASK_SECRET_KEY = "flask_secret"
PASSWORD_KEY = "dashboard_password_hash"
FIRST_PASSWORD_FILE = ROOT / "data" / "FIRST_LOGIN_PASSWORD.txt"


# ---------------------------------------------------------------- env secrets
def get_env_value(conn, name):
    """Decrypted saved value, '' if not set or unreadable (master key changed/lost)."""
    try:
        return crypto.decrypt(db.get_setting(conn, f"env:{name}") or "")
    except crypto.SecretUnreadable:
        log.warning("saved %s cannot be decrypted - re-enter it on the Settings page", name)
        return ""


def unreadable(conn, name):
    raw = db.get_setting(conn, f"env:{name}") or ""
    try:
        crypto.decrypt(raw)
        return False
    except crypto.SecretUnreadable:
        return True


def set_env_value(conn, name, value):
    if name not in ENV_NAMES:
        raise ValueError(name)
    db.set_setting(conn, f"env:{name}", crypto.encrypt((value or "").strip()))
    apply_env(conn)


def migrate_plaintext(conn):
    """Encrypt values saved before encryption existed. Safe to run on every start."""
    n = 0
    rows = conn.execute("SELECT key, value FROM settings WHERE key LIKE 'env:%' OR key=?", (FLASK_SECRET_KEY,)).fetchall()
    for row in rows:
        if row["value"] and not crypto.is_encrypted(row["value"]):
            db.set_setting(conn, row["key"], crypto.encrypt(row["value"]))
            n += 1
    return n


def apply_env(conn):
    """Copy saved values into the process environment (they win over .env). Owner/platform database only:
    a customer account's values are never put in the process environment (see config.account_env)."""
    if db.is_tenant(conn):
        return False
    for name in ENV_NAMES:
        v = get_env_value(conn, name)
        if v:
            os.environ[name] = v
    return True


PLATFORM_KEYS_SETTING = "customers_use_platform_keys"


def customers_use_platform_keys(conn):
    """Platform switch (Admin): customers without their own lead data key use the platform's. Default on.
    Works from the platform database or a customer database (which has the platform ATTACHed)."""
    table = "platform.settings" if db.is_tenant(conn) else "settings"
    try:
        row = conn.execute(f"SELECT value FROM {table} WHERE key=?", (PLATFORM_KEYS_SETTING,)).fetchone()
    except Exception:
        return True
    return (row[0] if row else "1") != "0"


def account_values(conn):
    """A customer account's own settings for config.account_env(); None for the owner (process environment)."""
    from .config import ACCOUNT_ENV, ACCOUNT_OWN_KEYS
    if not db.is_tenant(conn):
        return None
    out = {name: get_env_value(conn, name) for name in ACCOUNT_ENV | ACCOUNT_OWN_KEYS if name in ENV_NAMES}
    out["__account__"] = str(db.account_id_of(conn))
    out["__platform_keys__"] = "1" if customers_use_platform_keys(conn) else "0"
    return out


def config_for(conn, owner_cfg_loader):
    """The config a database's campaigns run with: the owner's config.yaml, or clean defaults for a customer."""
    from .config import tenant_config
    return apply_config(conn, tenant_config() if db.is_tenant(conn) else owner_cfg_loader())


def masked(value):
    if not value:
        return ""
    return f"saved (ends with ...{value[-4:]})" if len(value) > 8 else "saved"


# ---------------------------------------------------------------- config overrides
def _get_path(cfg, path):
    cur = cfg
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _set_path(cfg, path, value):
    parts = path.split(".")
    cur = cfg
    for part in parts[:-1]:
        cur = cur.setdefault(part, {})
    cur[parts[-1]] = value


def apply_config(conn, cfg):
    """Return cfg with dashboard overrides applied."""
    for path, *_ in CONFIG_FIELDS:
        raw = db.get_setting(conn, f"cfg:{path}")
        if raw is not None:
            _set_path(cfg, path, json.loads(raw))
    return cfg


def config_value(cfg, path):
    return _get_path(cfg, path)


def parse_field(kind, raw):
    raw = raw or ""
    if kind == "bool":
        return raw in ("on", "true", "1", "yes")
    if kind == "int":
        return int(float(raw.strip() or 0))
    if kind == "csv":
        return [x.strip() for x in raw.split(",") if x.strip()]
    if kind == "lines":
        return [x.strip() for x in raw.splitlines() if x.strip()]
    return raw.strip()


def save_config_value(conn, path, value):
    db.set_setting(conn, f"cfg:{path}", json.dumps(value))


def display(kind, value):
    if value is None:
        return ""
    if kind == "csv":
        return ", ".join(value)
    if kind == "lines":
        return "\n".join(value)
    return value


# ---------------------------------------------------------------- dashboard login
def flask_secret(conn, env_value=""):
    if env_value and env_value != "put-a-long-random-string-here":
        return env_value
    try:
        s = crypto.decrypt(db.get_setting(conn, FLASK_SECRET_KEY) or "")
    except crypto.SecretUnreadable:
        s = ""
    if not s:
        s = secrets.token_hex(32)
        db.set_setting(conn, FLASK_SECRET_KEY, crypto.encrypt(s))
    return s


def ensure_password(conn, env_password=""):
    """Make sure a login password exists. If none was ever set, create one and write it
    to data/FIRST_LOGIN_PASSWORD.txt (readable only on the server)."""
    if db.get_setting(conn, PASSWORD_KEY):
        return
    if env_password and env_password != "change-me":
        db.set_setting(conn, PASSWORD_KEY, generate_password_hash(env_password))
        return
    pw = secrets.token_urlsafe(12)
    db.set_setting(conn, PASSWORD_KEY, generate_password_hash(pw))
    FIRST_PASSWORD_FILE.parent.mkdir(parents=True, exist_ok=True)
    FIRST_PASSWORD_FILE.write_text(f"First login password for the Sales Agent dashboard: {pw}\n"
                                   "Log in, then change it on the Settings page. This file is deleted after that.\n")
    try:
        os.chmod(FIRST_PASSWORD_FILE, 0o600)
    except OSError:
        pass


def check_password(conn, password):
    h = db.get_setting(conn, PASSWORD_KEY)
    return bool(h) and check_password_hash(h, password or "")


def change_password(conn, new_password):
    if len(new_password or "") < 10:
        raise ValueError("Password must be at least 10 characters.")
    db.set_setting(conn, PASSWORD_KEY, generate_password_hash(new_password))
    FIRST_PASSWORD_FILE.unlink(missing_ok=True)
