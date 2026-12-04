# AdxLead SaaS — Implementation Roadmap

Each milestone ends with: all existing tests green, new tests for the milestone, the personal (owner)
setup still working end to end. Sizes are rough (S ≈ days, M ≈ 1–2 weeks, L ≈ 2–4 weeks of focused work).

| # | Milestone | Size | Done when |
|---|---|---|---|
| **M0** ✅ | **Security hardening of the current app** (works for personal mode too) — done Dec 2026 | S | SSRF guard on all fetches (S1); secrets encrypted at rest (S2); login throttling + secure cookies (S5, S6); tests for each. |
| **M1** | **Context refactor** — engines take a `Context` (credentials, offer, price book, limits) instead of `os.environ` / `config.yaml` | M | No tenant data read from env; CLI + dashboard build the owner Context; behaviour unchanged (all 54+ tests pass). |
| **M2** | **Data layer: SQLAlchemy + Alembic + PostgreSQL**, SQLite still supported | M | Same app runs on SQLite and Postgres; migrations versioned; `migrate-sqlite` dry-run report matches row counts. |
| **M3** | **Tenancy**: users, workspaces, memberships, `workspace_id` everywhere, RLS policies | L | Isolation test suite: user A cannot read/write any of B's leads, messages, audits, proposals, deals, integrations, settings via UI, API, public pages or jobs (direct-id and RLS bypass attempts included). |
| **M4** | **Owner plan**: `bootstrap-owner`, `kind=owner`, entitlements bypass, super-admin console (workspaces, suspend, plan change, grant usage, impersonate with audit log, system analytics) | M | Owner works with billing tables empty/broken and Razorpay unreachable (tests simulate both). |
| **M5** | **Auth flows**: signup, email verification, login/logout, forgot/reset password, invites, roles, 2FA for admins | M | Full flow tests; tokens single-use + expiring; rate limited. |
| **M6** | **Per-workspace configuration UI**: offer profile, price book editor (Cloudesk Work book seeded for owner), ICP/targeting, integrations with Test buttons | M | A new workspace can be configured end to end without touching files; owner's data unchanged. |
| **M7** | **Jobs**: Redis + RQ workers, scheduler, per-workspace queues and limits; scraper worker on isolated host | M | 50 simulated workspaces run ticks without cross-talk; one failing tenant does not block others. |
| **M8** | **Billing**: plans (start at $49 / $149 / $399 a month), **admin price panel** where the owner edits plan prices, limits and features without a deploy, Razorpay Subscriptions, idempotent webhooks, usage counters, soft/hard limits, trial | M | Webhook replay/amount-mismatch tests; limits enforced; owner exempt. |
| **M9** | **Public pages v2**: `/audit/{slug}`, `/proposal/{slug}` per tenant branding, view analytics (first/last/visits/unique hash) | S | No private data in public HTML (snapshot tests); views recorded privacy-safely. |
| **M10** | **Abuse & compliance**: per-tenant send caps, bounce/complaint auto-pause, AUP/Terms/Privacy/DPA pages, export/delete workspace, sources-by-plan (LinkedIn off by default) | M | Automated pause on bad metrics; deletion removes all tenant rows. |
| **M11** | **Marketing site + onboarding**: landing page, pricing, signup → guided setup → first leads | M | A new user reaches "first audit report" in under 10 minutes. |
| **M12** | **New infrastructure + owner cut-over**: SaaS server(s), Postgres backups, monitoring/alerts, migrate owner data, 2-week fallback | M | Owner workspace verified on new stack; old install read-only; restore drill passed. |
| **M13** | **Invite-only beta → public launch** | – | 5–10 beta workspaces running a full month with no isolation or deliverability incidents. |

**Done:** M0 security. Frontend slice A: the new app (all owner screens) on real APIs, served at `/`.

## Order and dependencies
M0 → M1 → M2 → M3 → M4 are strictly sequential (each is the foundation for the next).
M5, M6 can run after M3. M7 after M2. M8 after M4. M9–M11 after M6. M12 before M13.

## What the owner gets at each step
- After **M0**: the personal agent is safer even before any customer exists.
- After **M4**: the personal setup is a protected owner workspace that can never be billed or locked.
- After **M12**: the personal setup runs on dedicated infrastructure, off the Cloudesk Work server.

## Recommendation
Start the personal agent now and run it for 3–4 weeks while M0–M2 are built. Real reply rates, costs
per lead and deliverability numbers will decide plan limits and pricing for the SaaS (M8) far better
than guesses.
