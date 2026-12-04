# AdxLead — Commercial SaaS Architecture (Phase 1 assessment)

Status: proposal, December 2026. No code has been changed for this document.
Scope: turn the working personal AdxLead Sales Agent (Cloudesk Work) into a multi-tenant SaaS at
https://adxlead.com while keeping the owner's personal setup running, free and independent of billing.

---

## 1. What exists today (inventory)

### 1.1 Runtime
| Part | Today |
|---|---|
| Language / framework | Python 3.10+, Flask (Jinja templates), no JS framework |
| Database | One SQLite file (`data/sales.db`, WAL mode), tables created on connect, no migrations |
| Background work | cron: `find` daily, `work` every 15 min, `report` nightly; file locks prevent overlap |
| Web | gunicorn, 1 worker / 4 threads, `127.0.0.1:43140`, nginx + Let's Encrypt on adxlead.com |
| Host | Shared AWS EC2 `aargon-server` (also runs Cloudesk Work production, Rapid UI API, aargon) |
| Scraping | gosom Google Maps scraper in Docker; JobSpy (LinkedIn/Indeed/Glassdoor/ZipRecruiter) in-process |
| AI | Claude API over HTTPS (`llm.py`), model `claude-haiku-5-5` |
| Email | SMTP send / IMAP read with one mailbox (app password) |
| Payments | Razorpay Payment Links using the Cloudesk Work Razorpay account (polling, no webhook) |
| Tests | 54 pytest tests, all network mocked |

### 1.2 Modules and state (all functional, live-untested against real providers)
| Module | File(s) | Works | Notes |
|---|---|---|---|
| Lead Hunter | `hunter.py`, `sources/*` | yes | 6 source families; recruiter filter; dedupe on domain/email/company+source |
| Website Auditor | `auditor.py` | yes | 15 checks, email discovery incl. Cloudflare `data-cfemail`, MX check, score 0–100, audit token |
| Lead Qualifier | `qualifier.py` | yes | rules + Claude fit/contact; returns fit + reason, **no confidence score yet** |
| Writer | `writer.py` | yes | 5-step sequence via Claude, template fallback, banned-phrase guard |
| Sequencer + Sender | `sequencer.py`, `mailer.py`, `schedule.py` | yes | prospect-timezone window, weekdays, warm-up, daily cap |
| Closer | `closer.py` | yes | replies (auto/escalate), bounces, Calendly emails |
| Deal agent | `deals.py`, `pricing.py` | yes | quote engine, proposal page, Razorpay link, follow-ups, won |
| Reporter | `report.py`, `notify.py` | yes | daily summary email + Slack |
| Dashboard | `web/app.py` + templates | yes | Today, Pipeline, Leads, Lead detail, Settings, public audit/proposal pages |
| Settings | `settings_store.py` | yes | keys + business settings in DB, override `.env` / `config.yaml` |
| Claude Code layer | `CLAUDE.md`, `.claude/*` | yes | 5 subagents, 7 slash commands |

**Not built yet (asked for by the master prompt):** users/registration, workspaces, roles, billing
subscriptions, usage metering, admin console, per-tenant integrations, audit-view analytics beyond a
counter, qualifier confidence, report first/last visit.

### 1.3 Data model today
`leads, audits, messages, deals, events, suppression, settings` — **none has a tenant column.**
Uniqueness is global (`UNIQUE(domain)`, `UNIQUE(company, source)`), which is wrong for multi-tenancy:
two customers must be able to work the same company.

Live data on the server today: settings (keys, password hash) only; the agent has not been started.
Migration risk is therefore low right now and grows every week the personal agent runs.

### 1.4 Hard-coded single-tenant assumptions
- `pricing.py` is the Cloudesk Work price book (roles, packages, discounts, wording rules).
- `config.example.yaml` `offer:` block, `writer.py` angles, proposal/audit templates and `deals.py`
  copy assume Cloudesk Work.
- One mailbox, one Claude key, one Razorpay account, one owner email, one dashboard password.
- `os.environ` is used as the live settings store (`settings_store.apply_env`) — process-global, so two
  tenants in one process would overwrite each other's keys. **This must not survive into SaaS.**

---

## 2. Security findings (fix before any outside user)

**Status (M0, Dec 2026):** S1 fixed (`net.fetch_page`: DNS + socket-level IP checks, ports 80/443, checked
redirects, 3 MB cap). S2 fixed (`crypto.py`, Fernet/MultiFernet, auto-migration of plain values). S5/S6 fixed
(lockout after 5 failures/15 min, 12 h sessions, Secure cookie on https, HSTS, password change ends other
sessions). S3, S4, S7–S9 are scheduled in later milestones.

| # | Severity | Finding | Fix |
|---|---|---|---|
| S1 | **Critical (SaaS)** | **SSRF**: auditor/qualifier fetch any URL from leads, CSV imports and `audit <domain>`. A customer could point it at `169.254.169.254` (AWS metadata) or `127.0.0.1:43121` (Cloudesk Work API) on the shared EC2 host. | Resolve DNS, block private/loopback/link-local/metadata ranges on every hop, disallow non-80/443 ports, cap redirects and body size. Run fetchers on a host without IAM role / internal services. |
| S2 | **Critical (SaaS)** | Secrets (Claude, SMTP, Razorpay) stored **plain text** in SQLite `settings`. | Per-tenant secrets encrypted at rest (Fernet/MultiFernet, master key from env, rotation). Never returned to the browser (already masked). |
| S3 | High | Secrets applied via `os.environ` (process-global). | Pass a per-tenant `Context` object (credentials, config) into every agent call; no env lookups for tenant data. |
| S4 | High | Same EC2 instance as Cloudesk Work production. A noisy or compromised tenant workload (headless Chrome, scraping) can take down the main business. | Separate SaaS infrastructure (section 4.8). |
| S5 | Medium | No login rate limiting / lockout; single shared admin account. | Per-IP + per-account throttling, lockout, 2FA (TOTP) for owner/admins. |
| S6 | Medium | Session cookie lacks `Secure`; no idle timeout. | `SESSION_COOKIE_SECURE`, server-side sessions or signed + short expiry, logout everywhere. |
| S7 | Medium | Public token length 9–10 bytes; fine, but `/audit/{slug}` in the brief must not become guessable. | `slug = company-slug + '-' + 10-byte random`; lookup by the random part only. |
| S8 | Medium | Abuse: a SaaS tenant can spam through the platform and get `adxlead.com` (used in every audit link) blacklisted. | Per-tenant send caps, bounce/complaint auto-pause, AUP, tenant custom link domains (later). |
| S9 | Low | Backups unencrypted on same disk. | Encrypted off-host backups (S3 + lifecycle). |

---

## 3. Product decision that shapes everything

Today the agent sells **Cloudesk Work**. In the SaaS, every customer sells **their own** service.
So the following become per-workspace data, edited in the UI:

- **Offer profile**: company, one-liner, proof points, call to action, booking link, postal address,
  banned phrases, tone.
- **Price book**: roles/products, packages, billing periods, discount rules (team, intro offer,
  partner code, max extra discount) and wording rules. The current `pricing.py` becomes the **seed price
  book of the owner workspace** — Cloudesk Work numbers and rules stay exactly as they are.
- **ICP / targeting**: niches, cities, job search terms, countries, qualifier description.

The engines (hunter, auditor, writer, closer, deals) stay; they read from the workspace instead of
`config.yaml`.

---

## 4. Target architecture

### 4.1 Overview
```
            adxlead.com (nginx, TLS)
                    |
        +-----------+------------+
        |  Web app (Flask, gunicorn, N workers)   public: /, /pricing, /audit/{slug}, /proposal/{slug}
        |  - auth, workspaces, RBAC, settings     app:    /app/...   admin: /admin/... (super admin)
        +-----------+------------+
                    |  SQLAlchemy (tenant-scoped session, RLS)
             PostgreSQL 16  <---- Alembic migrations
                    |
        Redis  <--  job queue (RQ) + scheduler
                    |
      +-------------+--------------+------------------+
      | workers: mail (send/inbox) | ai (writer/closer/qualifier) | hunt+audit (scrapers, sandboxed host) |
      +----------------------------+------------------------------+---------------------------------------+
```
Keep Python + Flask (the existing code and templates are reused). Add SQLAlchemy 2 + Alembic, Redis + RQ.
FastAPI/Next.js rewrites are **not** needed for the first commercial version.

### 4.2 Tenancy model
- `users` (email, password hash, email_verified_at, totp, is_superadmin, status)
- `workspaces` (name, slug, **kind: owner | customer | internal**, status, plan_id, created_by)
- `memberships` (user_id, workspace_id, role: owner | admin | member | viewer)
- Every business table gets `workspace_id NOT NULL` + index; uniqueness becomes per workspace
  (`UNIQUE(workspace_id, domain)`).
- **PostgreSQL Row-Level Security** on every tenant table:
  `USING (workspace_id = current_setting('app.workspace_id')::bigint)`.
  The app sets `SET LOCAL app.workspace_id` per request/job **after** verifying membership server-side.
  The app DB role is not the table owner, so RLS cannot be bypassed by a coding mistake.
- The workspace in the URL/session is never trusted on its own: `require_membership(user, workspace, role)`
  runs on every request and every job carries the workspace id it was created for.
- Super-admin access to another workspace goes through an explicit "view as" action that is logged.

### 4.3 Owner / personal plan (Phase 3 of the brief)
- `workspaces.kind = 'owner'` for the personal workspace; `users.is_superadmin = true` for the owner.
- Created by a protected bootstrap command, not by signup:
  `python -m salesagent bootstrap-owner` reads `ADXLEAD_OWNER_EMAIL` (env, one place only), creates the
  user + owner workspace if missing, and imports the current SQLite data into it. Idempotent.
- **Entitlements are checked in one function** `entitlements(workspace)`; its first line returns
  "unlimited, all modules" for `kind == 'owner'`. Billing tables, Razorpay, trials and subscription status
  are never consulted for the owner workspace, so a payment outage or a broken subscription row cannot
  lock it.
- The owner workspace keeps the Cloudesk Work price book, offer, banned phrases and Razorpay keys.
- Super admin console: list/search workspaces, activate/suspend, change plan, grant extra usage, view
  usage, impersonate (logged), system analytics.

### 4.4 Per-tenant integrations and secrets
`integrations(workspace_id, kind, config_json, secret_ciphertext, status, last_tested_at)` for:
mailbox (SMTP/IMAP), Claude (BYOK or platform key), Razorpay, Calendly, Slack, Google Places, PageSpeed.
Encrypted with MultiFernet (`ADXLEAD_MASTER_KEYS`). The existing Test buttons become per-integration.

Mailboxes: SMTP/IMAP with app passwords first (works today for Google Workspace and most hosts).
Google/Microsoft OAuth later — note that Gmail send/read scopes are *restricted* and require Google's
security assessment before public launch.

### 4.5 Jobs and scheduling
- Scheduler (every minute) enqueues per-workspace ticks: `inbox`, `deals`, `sequence`, `send`;
  daily `find` per workspace at a staggered time.
- Each job opens a tenant-scoped session (RLS) and a `Context` (credentials, offer, price book, limits).
- Concurrency limits per workspace and per queue; scraper queue on a separate host with no internal
  network access (also fixes S1/S4).
- Idempotency keys on sends (message id) — replaces the file lock.

### 4.6 Billing, plans, usage
- `plans` (limits JSON: leads/month, emails/day, mailboxes, seats, AI calls, sources allowed),
  `subscriptions` (Razorpay subscription id, status, period), `usage_counters (workspace, metric, period)`.
- Razorpay Subscriptions + idempotent webhooks (same pattern as Cloudesk Work `WebhookDelivery`).
- Soft limit warnings at 80%, hard stop at 100% (sends pause, data stays). Owner workspace exempt.

### 4.7 Public pages
- `/audit/{slug}` and `/proposal/{slug}`: look up by random part, render only that lead's audit /
  that deal plus the workspace's public branding. No ids, emails, other leads or settings in the page.
- `report_views(token, first_seen, last_seen, visits, unique_visitor_hash)`; visitor hash =
  HMAC(daily salt, IP + UA) so no raw IPs are stored. Owner/team views are not counted.

### 4.8 Hosting
Move the SaaS off the Cloudesk Work production server: one new instance (app + workers + Postgres +
Redis via docker compose) and, when load grows, a second small instance only for scrapers. The current
personal install keeps running on `aargon-server` until the owner workspace is migrated and verified.

### 4.9 Compliance (commercial risk is higher than personal use)
Terms + Acceptable Use Policy (no purchased lists, no spam), CAN-SPAM/PECR/GDPR footer and unsubscribe
enforced platform-wide, data-processing agreement, deletion/export per workspace. Scraped sources
(LinkedIn in particular) prohibit scraping in their terms; ship them **off by default for customers**,
behind a plan flag, and never bypass logins or anti-bot measures.

---

## 5. Safe migration strategy (nothing working is removed)
1. **Tag** the current code `v1-personal`; it keeps running unchanged on `aargon-server`.
2. Build multi-tenancy in the same repo behind the existing tests. Engines get a `Context` argument;
   the CLI builds a Context for the owner workspace, so personal mode keeps working at every step.
3. Database layer moves to SQLAlchemy supporting SQLite (tests, personal) and PostgreSQL (SaaS).
4. `migrate-sqlite` script copies `data/sales.db` into Postgres under the owner workspace, with a
   row-count + checksum report and a dry-run mode. Re-runnable.
5. Cut over the owner to the new stack; old install stays as a fallback for 2 weeks (read-only).
6. Invite-only beta for customers, then public signup.

## 6. Open decisions (owner)
1. Who are the customers — agencies/dev shops like Cloudesk Work, or any B2B service business?
2. AI cost model — customers bring their own Claude key, or platform key with metered credits?
3. SaaS prices and limits per plan; currencies (INR + USD).
4. Billing gateway for SaaS customers — the same Razorpay merchant account (New Tech Solution) with
   separate plans, or a separate account.
5. New server for the SaaS (recommended) — budget and provider.
6. The rest of the master prompt (the file received stops at "3. LEAD QUALIFIER").
