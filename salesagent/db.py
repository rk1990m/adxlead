"""SQLite storage for the whole sales pipeline."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .config import ROOT, env

# Lead status flow:
# new -> audited -> ready -> in_sequence -> replied/interested -> meeting_booked
#     -> proposal_sent -> won
# side exits: disqualified, nurture, lost, bounced, unsubscribed, skipped
STATUSES = ["new", "audited", "ready", "in_sequence", "replied", "interested", "meeting_booked",
            "proposal_sent", "won", "nurture", "lost", "disqualified", "bounced", "unsubscribed", "skipped"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    company TEXT NOT NULL,
    website TEXT,
    domain TEXT,
    email TEXT,
    contact_name TEXT,
    contact_role TEXT,
    phone TEXT,
    city TEXT,
    country TEXT,
    niche TEXT,
    signal TEXT,
    signal_url TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    score INTEGER,
    fit_reason TEXT,
    seq_step INTEGER NOT NULL DEFAULT 0,
    next_action_at TEXT,
    audit_token TEXT UNIQUE,
    audit_views INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    campaign_id INTEGER REFERENCES campaigns(id),
    mailbox_id INTEGER,                  -- the mailbox that wrote to this lead first
    company_id INTEGER REFERENCES master_companies(id)   -- the company in the master database
);
CREATE TABLE IF NOT EXISTS audits (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id),
    score INTEGER NOT NULL,
    issues TEXT NOT NULL,
    facts TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id),
    kind TEXT NOT NULL,              -- first | followup | nurture | reply | proposal | welcome | inbound
    step INTEGER NOT NULL DEFAULT 0,
    subject TEXT,
    body TEXT,
    status TEXT NOT NULL,            -- draft | escalated | approved | sent | skipped | received
    category TEXT,
    note TEXT,                       -- why it was escalated, etc.
    message_id TEXT,
    in_reply_to TEXT,
    scheduled_at TEXT,
    created_at TEXT NOT NULL,
    sent_at TEXT,
    quality INTEGER,
    attachments TEXT,                -- inbound: JSON list from mailsafety.attachments (never the files)
    format_id TEXT                   -- cold emails: the approved campaign format used (formats.py)
);
CREATE TABLE IF NOT EXISTS deals (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id),
    status TEXT NOT NULL,            -- draft | sent | paid | lost
    quote TEXT NOT NULL,             -- JSON from pricing.quote()
    scope TEXT,
    notes TEXT,
    token TEXT UNIQUE NOT NULL,
    payment_link_id TEXT,
    payment_url TEXT,
    followups_sent INTEGER NOT NULL DEFAULT 0,
    views INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    sent_at TEXT,
    paid_at TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER,
    type TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS suppression (   -- per account: who must not get this account's emails
    account_id INTEGER NOT NULL DEFAULT 1,   -- the AdxLead account (1 = owner until SaaS accounts exist)
    email TEXT NOT NULL,
    company_id INTEGER,                      -- set when a shared inbox opted out: the company's shared inboxes stop
    campaign_id INTEGER,                     -- the campaign they opted out from (for stats)
    reason TEXT,
    allowed INTEGER NOT NULL DEFAULT 0,      -- 1 = this person wrote back on their own after a company-wide opt-out
    created_at TEXT NOT NULL,
    PRIMARY KEY (account_id, email)
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id),
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);

-- calls made with lead data keys (keyusage.py): service places|firecrawl|reoon|zerobounce|direct, source own|platform|server
CREATE TABLE IF NOT EXISTS key_usage (
    day TEXT NOT NULL,
    service TEXT NOT NULL,
    source TEXT NOT NULL,
    calls INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, service, source)
);
CREATE TABLE IF NOT EXISTS waitlist (   -- early-access requests from the public home page
    id INTEGER PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    name TEXT,
    company TEXT,
    website TEXT,                  -- stored only, never fetched
    sells TEXT,
    plan TEXT,
    ip TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS campaigns (   -- one per website/offer the owner sells; leads belong to one
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',   -- draft | active | paused | stopped
    is_default INTEGER NOT NULL DEFAULT 0,   -- the first campaign: empty fields use the main Settings
    pricing TEXT NOT NULL DEFAULT 'none',    -- cloudesk (built-in) | list (own price list) | none
    settings TEXT NOT NULL DEFAULT '{}',     -- JSON overrides: offer, qualifier, hunter targets, sequence, sending
    mailbox TEXT NOT NULL DEFAULT '{}',      -- JSON; empty = main mailbox. Password stored with crypto.encrypt
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS brand_logos (     -- a campaign's logo for its emails (brand.py); cleaned PNG from the vault
    campaign_id INTEGER PRIMARY KEY,
    png BLOB NOT NULL,
    width INTEGER, height INTEGER,           -- stored size (shown at half size, sharp on retina screens)
    sha256 TEXT,
    show_in TEXT NOT NULL DEFAULT 'replies', -- replies (replies, proposals, payment emails) | all (cold emails too) | off
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vault_files (     -- every uploaded file, checked in the quarantine vault (vault.py)
    id INTEGER PRIMARY KEY,
    purpose TEXT NOT NULL,                   -- leads_csv | price_list
    name TEXT,                               -- the file name the user's computer gave (cleaned)
    size INTEGER,
    sha256 TEXT NOT NULL,
    status TEXT NOT NULL,                    -- clean | rejected
    reason TEXT,                             -- why it was refused (shown to the user)
    scanner TEXT,                            -- built-in | built-in+clamav
    user_name TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vault_sha ON vault_files(sha256);
CREATE TABLE IF NOT EXISTS bulk_contacts (   -- people handed to the user's Mailchimp / Brevo list (bulk.py)
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL DEFAULT 1,
    email TEXT NOT NULL,
    lead_id INTEGER,
    provider TEXT NOT NULL,                  -- mailchimp | brevo
    list_id TEXT NOT NULL,
    reason TEXT,                             -- client (deal won) | agreed (the user confirmed consent)
    status TEXT NOT NULL,                    -- added | removed | failed
    error TEXT,
    created_at TEXT, updated_at TEXT,
    UNIQUE(account_id, email, provider, list_id)
);

CREATE TABLE IF NOT EXISTS news_domains (    -- AdxLead Bulk: a customer's own sending domain in our Amazon SES (newsletter.py)
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL DEFAULT 1,
    domain TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'pending',  -- pending | verified | failed
    dkim_tokens TEXT,                        -- JSON list from SES
    mail_from TEXT,
    mail_from_status TEXT,
    tenant TEXT,
    error TEXT,
    created_at TEXT NOT NULL, checked_at TEXT
);
CREATE TABLE IF NOT EXISTS news_domain_owners (  -- platform: one sending domain belongs to one account
    domain TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS job_queue (     -- platform: long jobs (Find leads) run by the worker process (worker.py)
    id TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL,
    kind TEXT NOT NULL, job_type TEXT NOT NULL, label TEXT,
    payload TEXT,
    status TEXT NOT NULL DEFAULT 'queued',   -- queued | running | done | failed
    progress TEXT, result TEXT, error TEXT,
    created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_job_queue_status ON job_queue(status, created_at);
CREATE TABLE IF NOT EXISTS sheet_owners (  -- platform: one Google Sheet belongs to one account (sheets.py)
    sheet_id TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS news_events (    -- platform: each SNS message handled once (webhooks_ses.py)
    message_id TEXT PRIMARY KEY,
    account_id INTEGER, kind TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS news_campaigns (  -- one newsletter: subject + text, an audience, sent through SES
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL DEFAULT 1,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    from_name TEXT, from_local TEXT, domain TEXT, reply_to TEXT,
    audience TEXT,                           -- JSON list: clients | replied | inbound | booked
    status TEXT NOT NULL DEFAULT 'draft',    -- draft | sending | waiting | sent | stopped
    note TEXT,                               -- why it is waiting (test send, quota, paused)
    total INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
    repeat_days INTEGER,                     -- send a copy again this many days after it finishes (newsletter.repeat_due)
    next_run_at TEXT, parent_id INTEGER
);
CREATE TABLE IF NOT EXISTS news_sends (      -- one recipient of one newsletter
    id INTEGER PRIMARY KEY,
    campaign_id INTEGER NOT NULL REFERENCES news_campaigns(id),
    lead_id INTEGER,
    email TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',   -- queued | sent | delivered | bounced | complained | skipped | failed
    ses_id TEXT, error TEXT,
    sent_at TEXT, event_at TEXT,
    UNIQUE(campaign_id, email)
);
CREATE INDEX IF NOT EXISTS ix_news_sends_status ON news_sends(status, sent_at);
CREATE TABLE IF NOT EXISTS news_contacts (   -- the customer's own opt-in list, uploaded as CSV with how they agreed (newsletter.py)
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL DEFAULT 1,
    email TEXT NOT NULL,
    name TEXT, company TEXT,
    consent TEXT NOT NULL,                   -- where/how these people agreed, as the customer wrote it
    source_file TEXT,
    status TEXT NOT NULL DEFAULT 'active',   -- active | pending (website sign-up not confirmed yet) | unsubscribed | bounced
    created_at TEXT NOT NULL,
    source TEXT,                             -- csv | website (subscribe link) | ad / form (ticked 'email me', subscribe.py)
    lead_id INTEGER, page TEXT, ip_hash TEXT,
    confirm_hash TEXT, confirm_sent_at TEXT, confirmed_at TEXT,
    UNIQUE(account_id, email)
);
CREATE TABLE IF NOT EXISTS news_credits (    -- extra bulk emails bought as packs (or given by the owner), used after the plan's monthly emails
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL DEFAULT 1,
    amount INTEGER NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    source TEXT,                             -- pack | admin
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mailboxes (   -- every sending address; #1 is the main mailbox from Settings
    id INTEGER PRIMARY KEY,
    is_main INTEGER NOT NULL DEFAULT 0,      -- main = credentials come from Settings / .env
    label TEXT,
    from_name TEXT,
    from_email TEXT,
    smtp_host TEXT,
    smtp_port TEXT,
    smtp_user TEXT,
    smtp_password TEXT,                      -- crypto.encrypt
    imap_host TEXT,
    imap_port TEXT,
    daily_limit INTEGER,                     -- empty = the limit in Settings
    status TEXT NOT NULL DEFAULT 'active',   -- active | paused
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
-- Master database (backend only): every company any search found, once. Users never see these tables;
-- their leads (company x campaign) are built from them. See master.py.
CREATE TABLE IF NOT EXISTS master_companies (
    id INTEGER PRIMARY KEY,
    domain TEXT UNIQUE,                  -- website domain; NULL when the company has no website
    name_key TEXT,                       -- normalised name|city, matches companies without a website
    name TEXT NOT NULL,
    website TEXT,
    phone TEXT,
    address TEXT,
    city TEXT,
    country TEXT,
    category TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS master_keywords (   -- every search keyword (+ place) the company was found for
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES master_companies(id),
    keyword TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    source TEXT,
    first_seen TEXT NOT NULL,
    UNIQUE(company_id, keyword, location)
);
CREATE TABLE IF NOT EXISTS master_sources (    -- where it was found: maps, linkedin, indeed, manual, import...
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES master_companies(id),
    source TEXT NOT NULL,
    ref TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    UNIQUE(company_id, source)
);
CREATE TABLE IF NOT EXISTS master_emails (     -- status learned from every user's sending
    id INTEGER PRIMARY KEY,
    company_id INTEGER REFERENCES master_companies(id),
    email TEXT UNIQUE NOT NULL,
    status TEXT NOT NULL DEFAULT 'unknown',    -- unknown | valid (replied) | invalid (bounced)
    origin TEXT,
    delivered INTEGER NOT NULL DEFAULT 0,
    replied INTEGER NOT NULL DEFAULT 0,
    bounced INTEGER NOT NULL DEFAULT 0,
    first_seen TEXT NOT NULL,
    last_event_at TEXT
);
CREATE TABLE IF NOT EXISTS master_audits (     -- website audit reused for 30 days
    company_id INTEGER PRIMARY KEY REFERENCES master_companies(id),
    issues TEXT NOT NULL,
    facts TEXT NOT NULL,
    audited_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS master_signals (    -- what recipients told any user: unsubscribed | spam | declined (master.signal)
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL,                       -- lower-case
    company_id INTEGER REFERENCES master_companies(id),
    kind TEXT NOT NULL,                        -- unsubscribed | spam | declined | pitched | engaged | closed
    category TEXT NOT NULL DEFAULT '',         -- kind of offer (campaign playbook type), never the reply text
    at TEXT NOT NULL,
    account_id INTEGER                         -- whose campaign it came from (never shown to anyone)
);
CREATE INDEX IF NOT EXISTS master_signals_email ON master_signals(email, kind, at);
CREATE INDEX IF NOT EXISTS master_signals_company ON master_signals(company_id, kind, at);
CREATE TABLE IF NOT EXISTS master_imports (    -- Admin > Business database: lists the owner uploaded (master_import.py)
  id INTEGER PRIMARY KEY, fname TEXT, keyword TEXT, location TEXT, rows INTEGER, added INTEGER, known INTEGER,
  skipped INTEGER, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS master_scan_tries ( -- when a website scan last tried a company (failed sites wait RETRY_DAYS)
  company_id INTEGER PRIMARY KEY, tried_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS master_searches (   -- when a source last scraped a keyword + place
    source TEXT NOT NULL,
    keyword TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    searched_at TEXT NOT NULL,
    found INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (source, keyword, location)
);
CREATE TABLE IF NOT EXISTS accounts (         -- SaaS accounts; 1 = the owner (no limits)
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    plan TEXT NOT NULL DEFAULT 'starter',      -- owner | trial | starter | growth | agency (plans.py)
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS business_profiles ( -- what a business sells and who buys it, filled once, used by its campaigns
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL DEFAULT 1,
    name TEXT NOT NULL,
    website TEXT,
    data TEXT NOT NULL DEFAULT '{}',           -- JSON: offer, customers, deal size, regions, buyers, not a fit (playbook.py)
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS webhook_events (   -- each Stripe/Razorpay event handled once
    provider TEXT NOT NULL,
    event_id TEXT NOT NULL,
    campaign_id INTEGER,
    deal_id INTEGER,
    type TEXT,
    result TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (provider, event_id)
);
CREATE TABLE IF NOT EXISTS erased (           -- people who asked for their data to be deleted (GDPR):
    email_hash TEXT PRIMARY KEY,               -- sha256 of the address only, so it is never stored or found again
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (            -- people who sign in (platform DB only); account 1 = the owner
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL,
    email TEXT NOT NULL UNIQUE,                -- lower-case
    name TEXT,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'owner',        -- owner (of the account) | member
    email_verified_at TEXT,
    terms_version TEXT,                        -- legal.json version accepted at sign-up
    terms_accepted_at TEXT,
    signup_ip TEXT,
    last_login_at TEXT,
    token_version INTEGER NOT NULL DEFAULT 0,  -- bumped on password change / sign out everywhere
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS support_messages ( -- AdxLead's own support inbox (support.py): customers' emails and our answers
    id INTEGER PRIMARY KEY,
    direction TEXT NOT NULL,                   -- in | out
    message_id TEXT UNIQUE,                    -- Message-ID of an incoming email (dedupe) or of our sent answer
    thread TEXT,                               -- Message-ID of the first email of the conversation
    in_reply_to INTEGER,                       -- out: the incoming support_messages.id it answers
    from_email TEXT, to_email TEXT,
    account_id INTEGER, user_id INTEGER,       -- matched only when the sender's email passed SPF/DKIM
    verified INTEGER NOT NULL DEFAULT 0,       -- 1 = sender authenticated (SPF/DKIM pass)
    subject TEXT, body TEXT,
    category TEXT,                             -- how_to | plans | trial | technical | billing | refund | legal | account | complaint | other
    status TEXT NOT NULL,                      -- in: new | answered | escalated | ignored ; out: draft | approved | sent | skipped
    note TEXT,                                 -- why it waits for the owner / was ignored
    attachments TEXT,                          -- JSON list from mailsafety.attachments (never the files)
    created_at TEXT NOT NULL, sent_at TEXT
);
CREATE TABLE IF NOT EXISTS bookings (         -- calls booked on AdxLead's own booking page (booking.py)
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id),
    campaign_id INTEGER,
    token TEXT NOT NULL UNIQUE,                -- the lead's own /book/<token> link (one per lead and campaign)
    status TEXT NOT NULL,                      -- invited | booked | cancelled
    start_at TEXT, end_at TEXT,                -- UTC, while booked
    lead_tz TEXT,                              -- the time zone the lead picked the slot in
    note TEXT,                                 -- what the lead wrote when booking (plain text)
    changes INTEGER NOT NULL DEFAULT 0,        -- books + reschedules + cancels (capped against abuse)
    sequence INTEGER NOT NULL DEFAULT 0,       -- calendar invite revision (.ics SEQUENCE)
    reminded_lead_at TEXT, reminded_owner_at TEXT,
    cancelled_by TEXT,                         -- lead | owner
    created_at TEXT NOT NULL, updated_at TEXT
);
CREATE INDEX IF NOT EXISTS bookings_start ON bookings(status, start_at);
CREATE TABLE IF NOT EXISTS calendar_blocks (  -- calls added by hand and time off on the calendar (bookcal.py)
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,                        -- call | off
    start_at TEXT NOT NULL, end_at TEXT NOT NULL,   -- UTC
    title TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calendar_busy (    -- busy times read from the user's own calendar (no titles)
    start_at TEXT NOT NULL, end_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calendar_settings (  -- one row: the user's secret calendar address + our private feed
    id INTEGER PRIMARY KEY CHECK (id = 1),
    busy_url TEXT,                             -- crypto.encrypt'ed secret iCal address of the user's calendar
    busy_checked_at TEXT, busy_error TEXT, busy_count INTEGER NOT NULL DEFAULT 0,
    feed_token TEXT,                           -- crypto.encrypt'ed token of /cal/<token>.ics
    feed_hash TEXT                             -- SHA-256 of that token (how the feed is found)
);
CREATE TABLE IF NOT EXISTS inbound_sources (   -- a campaign's capture link POST /in/<token> (inbound.py)
    id INTEGER PRIMARY KEY,
    campaign_id INTEGER NOT NULL UNIQUE,
    token TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inbound_log (       -- every inbound contact and what was done with it (no message text)
    id INTEGER PRIMARY KEY,
    campaign_id INTEGER,
    channel TEXT NOT NULL,                     -- form | email
    email TEXT,
    result TEXT NOT NULL,                      -- new | attached | ignored | dropped | invalid
    lead_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS crm_links (         -- a lead's records in the user's own CRM (crm.py)
    lead_id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,
    contact_id TEXT, company_id TEXT, deal_id TEXT,
    closed TEXT,                               -- won | lost, when the CRM closed the deal
    synced_at TEXT
);
CREATE TABLE IF NOT EXISTS crm_queue (         -- changes waiting to go to the user's CRM, sent by `work`
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL,
    event TEXT NOT NULL,                       -- contact | stage | note | optout
    detail TEXT,
    tries INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at TEXT NOT NULL,
    done_at TEXT
);
CREATE INDEX IF NOT EXISTS crm_queue_open ON crm_queue(done_at, id);
CREATE TABLE IF NOT EXISTS telegram_links (    -- one-time codes that connect an account to the Telegram bot (telegram.py)
    code_hash TEXT PRIMARY KEY,                -- only a SHA-256 of the code in the t.me/<bot>?start=<code> link
    account_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS telegram_chats (    -- where an account's booking notifications go on Telegram
    account_id INTEGER PRIMARY KEY,
    chat_id TEXT NOT NULL,
    name TEXT,
    linked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS invites (          -- a customer account's owner invites a team member (team.py)
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL,
    email TEXT NOT NULL,                       -- lower-case
    token_hash TEXT NOT NULL UNIQUE,           -- only a SHA-256 of the link's token
    invited_by INTEGER,                        -- users.id
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    accepted_at TEXT,
    cancelled_at TEXT
);
CREATE TABLE IF NOT EXISTS auth_tokens (      -- email verification and password reset links (only a hash is stored)
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    purpose TEXT NOT NULL,                     -- verify | reset | invite
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS public_tokens (    -- which account a public link token belongs to (tenant databases)
    token TEXT PRIMARY KEY,
    kind TEXT NOT NULL,                        -- audit | proposal | booking
    account_id INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS signup_log (       -- sign-up attempts, for rate limits and repeat-trial checks
    id INTEGER PRIMARY KEY,
    ip TEXT,
    email TEXT,
    domain TEXT,
    outcome TEXT,                              -- created | blocked:<reason>
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS saas_events (      -- AdxLead subscription webhooks, each handled once
    provider TEXT NOT NULL,
    event_id TEXT NOT NULL,
    account_id INTEGER,
    type TEXT,
    result TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (provider, event_id)
);
CREATE INDEX IF NOT EXISTS ix_master_name ON master_companies(name_key);
CREATE INDEX IF NOT EXISTS ix_master_kw ON master_keywords(keyword, location);
CREATE INDEX IF NOT EXISTS ix_master_email_co ON master_emails(company_id);
CREATE INDEX IF NOT EXISTS ix_messages_due ON messages(status, scheduled_at);
CREATE INDEX IF NOT EXISTS ix_leads_status ON leads(status);
CREATE TABLE IF NOT EXISTS help_messages (    -- the in-app help chat (helpbot.py, which keeps the same DDL); never a screenshot
    id INTEGER PRIMARY KEY, user_key TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, page TEXT,
    had_image INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_help_messages_user ON help_messages(user_key, created_at);
CREATE TABLE IF NOT EXISTS help_usage (user_key TEXT NOT NULL, day TEXT NOT NULL, questions INTEGER NOT NULL DEFAULT 0,
    screenshots INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (user_key, day));
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path=None):
    path = path or env("SALESAGENT_DB") or "data/sales.db"
    if path != ":memory:":
        p = Path(path)
        if not p.is_absolute():
            p = ROOT / p
        p.parent.mkdir(parents=True, exist_ok=True)
        path = str(p)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


# Tables that exist only in the platform database (the owner's sales.db). Customer accounts each get their own
# database file (data/accounts/<id>.db) with every other table; the platform database is ATTACHed to it, so
# unqualified names like master_companies resolve there while leads, messages, settings... stay the account's own.
PLATFORM_TABLES = {"master_companies", "master_keywords", "master_sources", "master_emails", "master_audits",
                   "master_searches", "master_signals", "master_imports", "master_scan_tries", "accounts", "erased", "waitlist", "users", "auth_tokens", "public_tokens", "signup_log",
                   "saas_events", "invites", "support_messages", "telegram_links", "telegram_chats",
                   "news_domain_owners", "news_events", "sheet_owners", "job_queue",
                   "saas_coupons", "saas_coupon_redemptions", "saas_coupon_tries"}


def tenant_schema():
    import re
    out = []
    for stmt in [x.strip() for x in re.split(r";\s*\n", SCHEMA) if x.strip()]:
        m = re.search(r"CREATE (?:TABLE|INDEX|UNIQUE INDEX) IF NOT EXISTS (\w+)(?: ON (\w+))?", stmt)
        table = m and (m.group(2) or m.group(1))
        if table in PLATFORM_TABLES:
            continue
        out.append(re.sub(r"\s+REFERENCES master_companies\(id\)", "", stmt))
    return ";\n".join(out) + ";\n"


def tenant_path(account_id, platform_path=None):
    return db_path(platform_path).parent / "accounts" / f"{int(account_id)}.db"


class AccountClosed(LookupError):
    """The account was closed and its data deleted (or never existed)."""


def connect_tenant(account_id, platform_path=None):
    """The database of a customer account (never account 1: the owner uses the platform database)."""
    account_id = int(account_id)
    if account_id == 1:
        return connect(platform_path)
    plat = db_path(platform_path)
    path = tenant_path(account_id, platform_path)
    if not path.exists():           # never bring back the database of a closed (deleted) account
        with sqlite3.connect(str(plat), timeout=30) as check:
            row = check.execute("SELECT status FROM accounts WHERE id=?", (account_id,)).fetchone()
        if not row or row[0] == "closed":
            raise AccountClosed(account_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("ATTACH DATABASE ? AS platform", (str(plat),))
    conn.executescript(tenant_schema())
    for table, col, decl in TENANT_COLUMNS:
        _add_column(conn, table, col, decl)
    conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('_account_id', ?)", (str(account_id),))
    # every row that carries an account id is this account's, whatever the inserting code passed
    for table in ("campaigns", "business_profiles"):
        conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_own_account AFTER INSERT ON {table} BEGIN "
                     f"UPDATE {table} SET account_id = {account_id} WHERE rowid = NEW.rowid; END")
    conn.execute(f"UPDATE campaigns SET account_id = {account_id} WHERE account_id != {account_id}")
    conn.execute(f"UPDATE business_profiles SET account_id = {account_id} WHERE account_id != {account_id}")
    conn.commit()
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return conn


def platform_file(conn):
    """Path of the platform database file seen from this connection (None for an in-memory database)."""
    rows = {r["name"]: r["file"] for r in conn.execute("PRAGMA database_list")}
    path = rows.get("platform") or rows.get("main")
    return path or None


def account_id_of(conn):
    """1 for the platform (owner) database, else the customer account the database belongs to."""
    try:
        row = conn.execute("SELECT value FROM main.settings WHERE key='_account_id'").fetchone()
    except sqlite3.OperationalError:
        return 1
    return int(row["value"]) if row else 1


def is_tenant(conn):
    return account_id_of(conn) != 1


def register_token(conn, token, kind):
    """Remember which account a public link token belongs to, so /audit, /proposal and /pay can find it."""
    if token and is_tenant(conn):
        # never take over a token another account already holds (its public link would open this account's data)
        conn.execute("INSERT INTO platform.public_tokens (token, kind, account_id, created_at) VALUES (?,?,?,?) "
                     "ON CONFLICT(token) DO UPDATE SET kind=excluded.kind, created_at=excluded.created_at "
                     "WHERE public_tokens.account_id=excluded.account_id",
                     (token, kind, account_id_of(conn), now()))


def accounts_to_run(platform_conn):
    """Account ids whose campaigns may run (owner first, then active customer accounts)."""
    if get_setting(platform_conn, "platform_paused") == "1":
        return [1]                       # the owner paused every customer account
    ids = [r["id"] for r in platform_conn.execute(
        "SELECT id FROM accounts WHERE id != 1 AND COALESCE(status,'active')='active' ORDER BY id")]
    return [1] + ids


def db_path(path=None):
    path = path or env("SALESAGENT_DB") or "data/sales.db"
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def backup(path=None, keep=14, tag="daily", copies=None):
    """Copy the database safely while it's in use (SQLite online backup) to data/backups/. Keeps the newest
    `keep` copies per tag. Does not open the app's migrations, so it's safe to run right before an update."""
    src = db_path(path)
    if not src.exists():
        return None
    folder = src.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"sales-{tag}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}.db"
    with sqlite3.connect(str(src)) as a, sqlite3.connect(str(dest)) as b:
        a.backup(b)
    dest.chmod(0o600)
    for old in sorted(folder.glob(f"sales-{tag}-*.db"))[:-keep]:
        old.unlink()
    accounts = src.parent / "accounts"           # every customer account's own database, same schedule
    if accounts.is_dir():
        stamp = dest.stem.split(f"sales-{tag}-", 1)[1]
        for acct_db in sorted(accounts.glob("*.db")):
            sub = folder / "accounts" / acct_db.stem
            sub.mkdir(parents=True, exist_ok=True)
            copy = sub / f"{tag}-{stamp}.db"
            with sqlite3.connect(str(acct_db)) as a, sqlite3.connect(str(copy)) as b:
                a.backup(b)
            copy.chmod(0o600)
            if copies is not None and acct_db.stem.isdigit():
                copies.append((int(acct_db.stem), copy))
            for old in sorted(sub.glob(f"{tag}-*.db"))[:-keep]:
                old.unlink()
    return dest


def _add_column(conn, table, col, decl):
    if not conn.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
        return
    if col not in {r[1] for r in conn.execute(f"PRAGMA main.table_info({table})")}:
        conn.execute(f"ALTER TABLE main.{table} ADD COLUMN {col} {decl}")


def _rebuild_leads(conn):
    """Old databases had UNIQUE(domain) and UNIQUE(company, source) on leads: one lead per company for the
    whole system. Now a lead is company x campaign, so rebuild the table without those (SQLite can't drop a
    constraint). Standard SQLite procedure: foreign keys off, copy, drop, rename, foreign keys back on."""
    sql = (conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='leads'").fetchone() or [""])[0] or ""
    if "UNIQUE(domain)" not in sql.replace(" ", ""):
        return
    create = SCHEMA.split("CREATE TABLE IF NOT EXISTS leads (", 1)[1].split(");", 1)[0]
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN")
        conn.execute(f"CREATE TABLE leads_new ({create})")
        new_cols = {r[1] for r in conn.execute("PRAGMA table_info(leads_new)")}
        cols = ", ".join(r[1] for r in conn.execute("PRAGMA table_info(leads)") if r[1] in new_cols)
        conn.execute(f"INSERT INTO leads_new ({cols}) SELECT {cols} FROM leads")
        conn.execute("DROP TABLE leads")
        conn.execute("ALTER TABLE leads_new RENAME TO leads")
        conn.execute("CREATE INDEX IF NOT EXISTS ix_leads_status ON leads(status)")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _rebuild_suppression(conn):
    """Old suppression was one global list (email primary key). Now it's per account."""
    if "account_id" in {r[1] for r in conn.execute("PRAGMA table_info(suppression)")}:
        return
    conn.commit()
    conn.execute("ALTER TABLE suppression RENAME TO suppression_old")
    create = SCHEMA.split("CREATE TABLE IF NOT EXISTS suppression (", 1)[1].split(");", 1)[0]
    conn.execute(f"CREATE TABLE suppression ({create})")
    conn.execute("INSERT OR IGNORE INTO suppression (account_id, email, reason, created_at) "
                 "SELECT 1, email, reason, created_at FROM suppression_old")
    conn.execute("DROP TABLE suppression_old")
    conn.commit()


TENANT_COLUMNS = [
    ("news_sends", "contact_id", "INTEGER"),
    ("news_campaigns", "repeat_days", "INTEGER"),
    ("news_campaigns", "next_run_at", "TEXT"),
    ("news_campaigns", "parent_id", "INTEGER"),
    ("news_contacts", "source", "TEXT"),
    ("news_contacts", "lead_id", "INTEGER"),
    ("news_contacts", "page", "TEXT"),
    ("news_contacts", "ip_hash", "TEXT"),
    ("news_contacts", "confirm_hash", "TEXT"),
    ("news_contacts", "confirm_sent_at", "TEXT"),
    ("news_contacts", "confirmed_at", "TEXT"),
    ("campaigns", "account_id", "INTEGER NOT NULL DEFAULT 1"), ("suppression", "allowed", "INTEGER NOT NULL DEFAULT 0"),
    ("messages", "quality", "INTEGER"), ("campaigns", "profile_id", "INTEGER"), ("campaigns", "playbook", "TEXT"),
    ("campaigns", "sales_plan", "TEXT"),
    ("leads", "campaign_id", "INTEGER REFERENCES campaigns(id)"), ("leads", "mailbox_id", "INTEGER"),
    ("leads", "company_id", "INTEGER"), ("messages", "mailbox_id", "INTEGER"),
    ("campaigns", "mode", "TEXT NOT NULL DEFAULT 'settings'"), ("campaigns", "mailbox_ids", "TEXT NOT NULL DEFAULT '[]'"),
    ("campaigns", "price_list", "TEXT NOT NULL DEFAULT '[]'"), ("campaigns", "currency", "TEXT NOT NULL DEFAULT 'USD'"),
    ("campaigns", "payment", "TEXT NOT NULL DEFAULT '{}'"), ("deals", "payment_provider", "TEXT"),
    ("deals", "payment_meta", "TEXT NOT NULL DEFAULT '{}'"), ("mailboxes", "health", "TEXT"), ("mailboxes", "pause_reason", "TEXT"),
    ("mailboxes", "role", "TEXT DEFAULT 'cold'"), ("leads", "reply_mailbox_id", "INTEGER"),
    ("leads", "fits", "INTEGER"), ("leads", "fits_detail", "TEXT"),
    ("bookings", "prep", "TEXT"), ("bookings", "outcome", "TEXT"), ("bookings", "outcome_asked_at", "TEXT"),
    ("bookings", "noshow_sent_at", "TEXT"), ("bookings", "noshow_followup_at", "TEXT"),
    ("deals", "revivals_sent", "INTEGER NOT NULL DEFAULT 0"), ("deals", "revived_at", "TEXT"),
    ("mailboxes", "inbound_campaign_id", "INTEGER"), ("leads", "lost_reason", "TEXT"), ("deals", "lost_reason", "TEXT"),
    ("leads", "origin", "TEXT"),
    ("leads", "inbound_source", "TEXT"),
    ("leads", "form_answers", "TEXT"),
    ("leads", "utm", "TEXT"),
    ("leads", "ad_name", "TEXT"),
    ("leads", "suspect", "TEXT"),
    ("leads", "found_by", "TEXT"),
    ("inbound_log", "origin", "TEXT"),
    ("inbound_log", "source", "TEXT"),
    ("inbound_log", "fingerprint", "TEXT"),
    ("inbound_log", "ip_hash", "TEXT"),
    ("inbound_log", "ad_name", "TEXT"),
    ("inbound_sources", "google_key", "TEXT"),
    ("inbound_sources", "sheet_id", "TEXT"),
    ("inbound_sources", "sheet_tab", "TEXT"),
    ("inbound_sources", "sheet_map", "TEXT"),
    ("inbound_sources", "sheet_row", "INTEGER"),
    ("inbound_sources", "hubspot_form", "TEXT"),
    ("inbound_sources", "hubspot_after", "TEXT"),
    ("bookings", "source", "TEXT"),
    ("bookings", "external_id", "TEXT"),
]


def _migrate(conn):
    _rebuild_leads(conn)
    _rebuild_suppression(conn)
    _add_column(conn, "campaigns", "account_id", "INTEGER NOT NULL DEFAULT 1")
    _add_column(conn, "suppression", "allowed", "INTEGER NOT NULL DEFAULT 0")
    _add_column(conn, "messages", "quality", "INTEGER")          # 0-100 from quality.review
    _add_column(conn, "messages", "attachments", "TEXT")         # JSON list from mailsafety.attachments (inbound)
    _add_column(conn, "messages", "format_id", "TEXT")           # the approved email format used (formats.py)
    _add_column(conn, "master_signals", "account_id", "INTEGER")
    _add_column(conn, "news_sends", "contact_id", "INTEGER")     # a recipient from the uploaded list (news_contacts)
    _add_column(conn, "news_campaigns", "repeat_days", "INTEGER")
    _add_column(conn, "news_campaigns", "next_run_at", "TEXT")
    _add_column(conn, "news_campaigns", "parent_id", "INTEGER")
    _add_column(conn, "news_contacts", "source", "TEXT")
    _add_column(conn, "news_contacts", "lead_id", "INTEGER")
    _add_column(conn, "news_contacts", "page", "TEXT")
    _add_column(conn, "news_contacts", "ip_hash", "TEXT")
    _add_column(conn, "news_contacts", "confirm_hash", "TEXT")
    _add_column(conn, "news_contacts", "confirm_sent_at", "TEXT")
    _add_column(conn, "news_contacts", "confirmed_at", "TEXT")
    _add_column(conn, "leads", "socials", "TEXT")                # JSON {network: url} from the business's own site
    _add_column(conn, "leads", "fits", "INTEGER")                # 0-100 FITS score from qualifier.py
    _add_column(conn, "leads", "fits_detail", "TEXT")            # JSON {firmographics, intent, timing, solution, tier}
    _add_column(conn, "bookings", "prep", "TEXT")                # JSON call brief (callprep.py)
    _add_column(conn, "bookings", "outcome", "TEXT")             # held | no_show, set by the user after the call
    _add_column(conn, "bookings", "outcome_asked_at", "TEXT")    # when the user was asked whether the call happened
    _add_column(conn, "bookings", "noshow_sent_at", "TEXT")      # no-show email queued
    _add_column(conn, "bookings", "noshow_followup_at", "TEXT")  # second no-show email queued
    _add_column(conn, "deals", "revivals_sent", "INTEGER NOT NULL DEFAULT 0")   # stalled-proposal emails (deals.revive)
    _add_column(conn, "deals", "revived_at", "TEXT")
    _add_column(conn, "mailboxes", "inbound_campaign_id", "INTEGER")   # new senders to this mailbox become leads (inbound.py)
    _add_column(conn, "leads", "lost_reason", "TEXT")            # price | timing | competitor | no_budget | no_reply | not_fit | other
    _add_column(conn, "deals", "lost_reason", "TEXT")
    _add_column(conn, "leads", "origin", "TEXT")   # verified | received | uploaded | suspicious (inbound.py)
    _add_column(conn, "leads", "inbound_source", "TEXT")   # website | google_ads | facebook_ads | zapier | google_sheet | hubspot | email
    _add_column(conn, "leads", "form_answers", "TEXT")   # JSON {question: answer} from the form they filled
    _add_column(conn, "leads", "utm", "TEXT")   # JSON utm_* / page / referrer from the website form
    _add_column(conn, "leads", "ad_name", "TEXT")   # ad / campaign name the lead came from
    _add_column(conn, "leads", "suspect", "TEXT")   # why an inbound lead looks fake (held until the owner decides)
    _add_column(conn, "leads", "found_by", "TEXT")   # JSON: Sales Plan buyer / search term + place that found it (hunter.py)
    _add_column(conn, "inbound_log", "origin", "TEXT")
    _add_column(conn, "inbound_log", "source", "TEXT")
    _add_column(conn, "inbound_log", "fingerprint", "TEXT")   # source + platform lead id + email (duplicates)
    _add_column(conn, "inbound_log", "ip_hash", "TEXT")   # SHA-256 of the sender IP (5 forms an hour check), never the IP
    _add_column(conn, "inbound_log", "ad_name", "TEXT")
    _add_column(conn, "inbound_sources", "google_key", "TEXT")   # crypto.encrypt'ed key set in the Google Ads lead form
    _add_column(conn, "inbound_sources", "sheet_id", "TEXT")   # Google Sheet shared with the platform service account
    _add_column(conn, "inbound_sources", "sheet_tab", "TEXT")
    _add_column(conn, "inbound_sources", "sheet_map", "TEXT")   # JSON {column header: field}
    _add_column(conn, "inbound_sources", "sheet_row", "INTEGER")   # last sheet row read
    _add_column(conn, "inbound_sources", "hubspot_form", "TEXT")   # HubSpot form id pulled (needs HubSpot connected)
    _add_column(conn, "inbound_sources", "hubspot_after", "TEXT")   # newest submission time read (ms)
    _add_column(conn, "bookings", "source", "TEXT")   # adxlead | calendly
    _add_column(conn, "bookings", "external_id", "TEXT")   # Calendly event URI
    _add_column(conn, "master_emails", "verified", "TEXT")       # valid | risky | invalid | unknown from the address checker
    _add_column(conn, "master_emails", "verified_at", "TEXT")
    _add_column(conn, "master_companies", "socials", "TEXT")
    _add_column(conn, "master_companies", "contact_name", "TEXT")   # contact person: admin lists or the business's own site
    _add_column(conn, "master_companies", "contact_role", "TEXT")
    _add_column(conn, "master_imports", "company_ids", "TEXT")   # JSON ids with a website, for "Fetch website data"
    _add_column(conn, "support_messages", "attachments", "TEXT")
    _add_column(conn, "campaigns", "profile_id", "INTEGER")      # business profile the campaign sells for
    _add_column(conn, "campaigns", "playbook", "TEXT")           # JSON playbook (playbook.py)
    _add_column(conn, "campaigns", "sales_plan", "TEXT")         # JSON Sales Plan (salesplan.py), drives agents once approved
    conn.execute("INSERT OR IGNORE INTO accounts (id, name, plan, created_at) VALUES (1, 'Owner', 'owner', ?)", (now(),))   # SaaS: the account that owns it
    _add_column(conn, "leads", "campaign_id", "INTEGER REFERENCES campaigns(id)")
    _add_column(conn, "leads", "mailbox_id", "INTEGER")          # the mailbox that wrote to this lead first
    _add_column(conn, "leads", "company_id", "INTEGER REFERENCES master_companies(id)")
    _add_column(conn, "messages", "mailbox_id", "INTEGER")       # the mailbox that sent this message
    _add_column(conn, "campaigns", "mode", "TEXT NOT NULL DEFAULT 'settings'")   # settings | auto | manual
    _add_column(conn, "campaigns", "mailbox_ids", "TEXT NOT NULL DEFAULT '[]'")  # [] = main mailbox
    _add_column(conn, "campaigns", "price_list", "TEXT NOT NULL DEFAULT '[]'")
    _add_column(conn, "campaigns", "currency", "TEXT NOT NULL DEFAULT 'USD'")
    _add_column(conn, "campaigns", "payment", "TEXT NOT NULL DEFAULT '{}'")      # provider + keys (encrypted)
    _add_column(conn, "deals", "payment_provider", "TEXT")
    _add_column(conn, "deals", "payment_meta", "TEXT NOT NULL DEFAULT '{}'")   # checkout sessions, subscription id, renewals
    _add_column(conn, "mailboxes", "health", "TEXT")            # deliverability.check_domain() result (JSON)
    _add_column(conn, "mailboxes", "pause_reason", "TEXT")      # set when paused automatically (bounces)
    _add_column(conn, "mailboxes", "role", "TEXT DEFAULT 'cold'")  # cold = sends cold emails; replies = hot leads only
    _add_column(conn, "leads", "reply_mailbox_id", "INTEGER")
    _add_column(conn, "accounts", "trial_ends_at", "TEXT")
    _add_column(conn, "accounts", "status", "TEXT NOT NULL DEFAULT 'active'")   # pending | active | suspended | banned
    _add_column(conn, "accounts", "domain", "TEXT")             # business email domain (one trial per domain)
    _add_column(conn, "accounts", "status_reason", "TEXT")
    _add_column(conn, "accounts", "approved_at", "TEXT")
    for col in ("billing_provider", "billing_customer", "billing_subscription", "billing_status", "billing_period_end", "billing_currency"):
        _add_column(conn, "accounts", col, "TEXT")      # AdxLead's own subscription (billing.py)      # plan 'trial': when it ends (plans.trial_ends)   # the hot leads mailbox that answers this lead (sticky)
    conn.execute("CREATE INDEX IF NOT EXISTS ix_messages_mailbox ON messages(mailbox_id, sent_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_leads_campaign ON leads(campaign_id, status)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_leads_domain ON leads(domain)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_leads_email ON leads(email)")
    from . import master
    master.backfill(conn)
    # One lead per company per campaign. A company can be in several campaigns of the same user.
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_leads_campaign_company ON leads(campaign_id, company_id) "
                 "WHERE company_id IS NOT NULL")
    conn.commit()


def get_lead(conn, lead_id):
    return conn.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()


def _http_url(v):
    v = str(v or "").strip().lower()
    return v.startswith(("http://", "https://")) or (bool(v) and ":" not in v.split("/")[0] and "." in v and " " not in v)


def existing_lead(conn, campaign_id, company_id=None, email=None):
    """The lead this campaign already has for a company (or an email), if any."""
    if company_id:
        row = conn.execute("SELECT * FROM leads WHERE campaign_id IS ? AND company_id=?", (campaign_id, company_id)).fetchone()
        if row:
            return row
    if email:
        return conn.execute("SELECT * FROM leads WHERE campaign_id IS ? AND lower(email)=?", (campaign_id, email.lower())).fetchone()
    return None


def add_lead(conn, keyword=None, location=None, **fields):
    """Add a lead to a campaign; returns id, or None if that campaign already has this company.

    The company goes into the master database first (or is found there - then only the new keyword and
    source are added). The same company can be a lead in several campaigns, never twice in one.
    """
    from . import master
    fields = {k: v for k, v in fields.items() if v not in (None, "")}
    if not fields.get("company"):
        return None
    for k in ("website", "signal_url"):
        if k in fields and not _http_url(fields[k]):
            fields.pop(k)         # javascript:, data: or junk from a scraped page / CSV never gets stored
    if fields.get("domain"):
        fields["domain"] = fields["domain"].lower()
    if not fields.get("campaign_id"):
        row = conn.execute("SELECT id FROM campaigns WHERE is_default=1").fetchone()
        if row:
            fields["campaign_id"] = row["id"]
    if not fields.get("company_id"):
        fields["company_id"] = master.upsert_company(conn, fields, source=fields.get("source"),
                                                     keyword=keyword or fields.get("niche"),
                                                     location=location if location is not None else fields.get("city"))
    if fields.get("email") and (master.email_status(conn, fields["email"]) == "invalid" or master.is_erased(conn, fields["email"])):
        fields.pop("email")          # bounced for someone before, or asked to be forgotten
    if not fields.get("email") and fields.get("company_id"):
        best = master.best_email(conn, fields["company_id"])
        if best:
            fields["email"] = best
    if existing_lead(conn, fields.get("campaign_id"), fields.get("company_id"), fields.get("email")):
        conn.commit()                # keep the new keyword / source in the master
        return None
    ts = now()
    fields.update(created_at=ts, updated_at=ts)
    cols = ", ".join(fields)
    qs = ", ".join("?" for _ in fields)
    try:
        cur = conn.execute(f"INSERT INTO leads ({cols}) VALUES ({qs})", tuple(fields.values()))
    except sqlite3.IntegrityError:
        return None
    conn.commit()
    log_event(conn, cur.lastrowid, "found", fields.get("signal"))
    return cur.lastrowid


def update_lead(conn, lead_id, **fields):
    fields["updated_at"] = now()
    sets = ", ".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE leads SET {sets} WHERE id=?", (*fields.values(), lead_id))
    conn.commit()


def set_status(conn, lead_id, status, detail=None):
    update_lead(conn, lead_id, status=status)
    log_event(conn, lead_id, f"status:{status}", detail)
    try:              # the user's own CRM, when connected (crm.py): queued, sent by `work`
        from . import crm
        crm.on_status(conn, lead_id, status)
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("crm queue failed: %s", exc)
    if status in ("interested", "meeting_booked", "proposal_sent", "won", "lost", "nurture"):
        try:          # conversation started / ended: remembered for every account (master.lead_signal)
            from . import master
            master.lead_signal(conn, lead_id, status)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("conversation signal not recorded: %s", exc)


def log_event(conn, lead_id, type_, detail=None):
    conn.execute("INSERT INTO events (lead_id, type, detail, created_at) VALUES (?,?,?,?)",
                 (lead_id, type_, (detail or "")[:500], now()))
    conn.commit()


def save_audit(conn, lead_id, score, issues, facts):
    conn.execute(
        "INSERT INTO audits (lead_id, score, issues, facts, created_at) VALUES (?,?,?,?,?)",
        (lead_id, score, json.dumps(issues), json.dumps(facts), now()),
    )
    conn.commit()


def latest_audit(conn, lead_id):
    row = conn.execute("SELECT * FROM audits WHERE lead_id=? ORDER BY id DESC LIMIT 1", (lead_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["issues"] = json.loads(d["issues"])
    d["facts"] = json.loads(d["facts"])
    return d


def add_message(conn, lead_id, kind, subject, body, status="draft", step=0, **extra):
    cols = ["lead_id", "kind", "step", "subject", "body", "status", "created_at", *extra]
    vals = [lead_id, kind, step, subject, body, status, now(), *extra.values()]
    cur = conn.execute(
        f"INSERT INTO messages ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})", vals)
    conn.commit()
    return cur.lastrowid


def cancel_pending(conn, lead_id, kinds=("first", "followup", "nurture")):
    """Stop scheduled sequence emails (e.g. when the lead replies)."""
    qs = ",".join("?" for _ in kinds)
    conn.execute(f"UPDATE messages SET status='skipped' WHERE lead_id=? AND kind IN ({qs}) "
                 f"AND status IN ('draft','approved','escalated')", (lead_id, *kinds))
    conn.commit()


def account_of(conn, lead):
    """The AdxLead account a lead belongs to. A customer database belongs to one account, always."""
    if is_tenant(conn):
        return account_id_of(conn)
    if lead is not None and lead["campaign_id"]:
        row = conn.execute("SELECT account_id FROM campaigns WHERE id=?", (lead["campaign_id"],)).fetchone()
        if row:
            return row["account_id"]
    return 1


def is_suppressed(conn, email, account_id=None):
    """True if this account must not email the address: it unsubscribed from this account (or, for a shared
    inbox like info@, another shared inbox of the company did), or it bounced for anyone (master: invalid)."""
    account_id = account_id or account_id_of(conn)
    if not email:
        return False
    email = email.lower()
    if conn.execute("SELECT 1 FROM master_emails WHERE email=? AND status='invalid'", (email,)).fetchone():
        return True
    if conn.execute("SELECT 1 FROM suppression WHERE account_id=? AND email=? AND allowed=1", (account_id, email)).fetchone():
        return False     # wrote back themselves after their company opted out
    if conn.execute("SELECT 1 FROM suppression WHERE account_id=? AND allowed=0 AND email=?", (account_id, email)).fetchone():
        return True
    from .optout import is_role
    if not is_role(email):
        return False     # a named person is only blocked by their own opt-out
    # a shared inbox of a company whose shared inbox opted out (suppression.company_id is set only then)
    return conn.execute("SELECT 1 FROM suppression WHERE account_id=? AND allowed=0 AND company_id IN "
                        "(SELECT company_id FROM master_emails WHERE email=? AND company_id IS NOT NULL)",
                        (account_id, email)).fetchone() is not None


def suppress(conn, email, reason, account_id=None, company_id=None, campaign_id=None):
    account_id = account_id or account_id_of(conn)
    if not email:
        return
    conn.execute("INSERT INTO suppression (account_id, email, company_id, campaign_id, reason, created_at) VALUES (?,?,?,?,?,?) "
                 "ON CONFLICT(account_id, email) DO UPDATE SET company_id=COALESCE(excluded.company_id, company_id), "
                 "reason=excluded.reason, allowed=0", (account_id, email.lower(), company_id, campaign_id, reason, now()))
    conn.commit()


def allow(conn, email, account_id=None, reason="wrote back after opt-out"):
    """One person at an opted-out company may be answered again (their own reply, newer than the opt-out)."""
    account_id = account_id or account_id_of(conn)
    conn.execute("INSERT INTO suppression (account_id, email, reason, allowed, created_at) VALUES (?,?,?,1,?) "
                 "ON CONFLICT(account_id, email) DO UPDATE SET allowed=1, reason=excluded.reason",
                 (account_id, email.lower(), reason, now()))
    conn.commit()


def get_setting(conn, key, default=None):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn, key, value):
    conn.execute("INSERT INTO settings (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, str(value)))
    conn.commit()


def autopilot_paused(conn):
    return get_setting(conn, "autopilot_paused", "0") == "1"
