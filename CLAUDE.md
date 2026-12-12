# Cloudesk Work Sales Agent — guide for Claude Code

An autonomous B2B sales pipeline for **Cloudesk Work** (always the full brand name), from finding a
lead to closing the deal. Python 3.10+, SQLite, Flask dashboard, runs on the owner's VPS via cron.

## The pipeline (one lead's journey)
```
Hunter -> Auditor -> Qualifier -> Sequencer/Sender -> Closer -> Deal agent
 new   ->  audited ->  ready    ->  in_sequence    -> replied/interested -> meeting_booked -> proposal_sent -> won
                                     (4 emails + nurture)                 side exits: disqualified, nurture, lost, bounced, unsubscribed
```

| Agent | Module | What it does |
|---|---|---|
| Hunter | `salesagent/hunter.py`, `sources/*` | Google Maps (gosom scraper in Docker on its own network `adx-scraper`, internal/private addresses dropped by `deploy/scraper-network.sh` + boot unit `adxlead-scraper-net.service`; keywords forced to one line / Places / OSM), LinkedIn+Indeed+Glassdoor+ZipRecruiter (JobSpy), HN/Remotive/RemoteOK, funding RSS, Clutch/G2 CSV |
| Auditor | `auditor.py` | Website checks, email discovery (incl. Cloudflare-protected), MX check, score, audit report token |
| Qualifier | `qualifier.py` | Rules + Claude: fit yes/no, decision-maker name/role, competitor -> disqualified ("competitor: ..."), FITS score (Firmographics/Intent/Timing/Solution 0-25 each, `leads.fits`/`fits_detail`, tier hot 80+ / follow_up 60+ / nurture 40+ / recycle); below `qualifier.min_fits` (40, 0 = off) -> disqualified; sequencer starts higher FITS first |
| Writer | `writer.py` | Writes each sequence step (1 first w/ audit link in SPARK order: specific opener, problem, one relevant value, one CTA; 2 follow-up, 4 last follow-up/breakup, 5 nurture; step 3 no longer queued since 2026-12-08) |
| Sequencer | `sequencer.py` | Decides when each step is due: 1 -> 2 after gaps[0], 2 -> 4 after gaps[1] (`gaps_of`, default [3, 7]; old 3-gap settings use first and last); nurture after step 4 |
| Sender | `mailer.py` | Sends in the prospect's local window (morning 9:00-11:30 or working day to 17:30), weekdays, warm-up caps, one cold email per mailbox every `gap_minutes` (default 3) |
| Closer | `closer.py` | Inbox: replies (auto-answer or escalate), bounces, Calendly bookings |
| Deal agent | `deals.py` | Proposal (real pricing + discounts), Razorpay payment link, follow-ups, won + welcome; Stalled Deal Revival (`deals.revive`: after day 2/5 follow-ups, day 14 new-angle email + day 30 closing note via `nudge.py`, lost + nurture 5 days later; any reply stops it; only proposals sent in the last 60 days, >= 7 days between) |
| After call | `callprep.py`, `booking.after_calls/set_outcome`, `nudge.py` | Campaign `interest.after_call` {prep, no_show, revive} (default on, any offer). Call Prep Brief in the user's 1-hour reminder + `bookings.prep` (facts from data only, AI adds questions/angle/careful/unknown). No-show: 15 min after a booking-page call the user is asked; lead page `POST /bookings/<id>/outcome` held/no_show; no_show = rebook email, follow-up day 3, nurture day 7. Routes `GET /leads/<id>/call`, `POST /leads/<id>/call/prep`. Emails pass `guard.problems` + quality, off autopilot = escalated. Tests: `tests/test_after_call.py` |
| Inbound | `inbound.py` | People who contact the user first. Capture link `POST /in/<token>` per campaign (table `inbound_sources`, `public_tokens` kind inbound, Flask public, form or JSON: name/email/company/website/phone/message, honeypot `website_url`, optional `redirect` to the user's own site, 20/IP/hour + 200/link/day, CORS *), on link domains (`/in/` in nginx-links + Caddy). Inbox: `mailboxes.inbound_campaign_id` -> new senders become leads (`closer.process(inbound_campaign=)`, automatic mail skipped). Vendor pitches ignored, known people attached, else lead source `inbound` -> `closer.handle_reply`; first 10 inbound replies per campaign escalated; FITS scored, never dropped. Log `inbound_log`. Routes `GET /campaigns/<id>/inbound`, `POST .../inbound/renew {confirm}`, `POST /mailboxes/<id>/inbound`. Tests `tests/test_inbound.py` |
| Goals | `goals.py` | Campaign `goal` (sale, quote, appointment, consultation, demo, site_visit, reservation, admission, event, callback, partnership, hiring, donation, repeat; empty = old behaviour): next step in the reply prompt (`goals.prompt_lines`, called by `closer.analyse`), pipeline words (`goals.words_for` unless own words), what won means. Missing setup (`goals.missing`: price list / booking / address / payment link / form link) -> replies only ask + owner note once a day. Callback: honest promise (`callback_promise`, Mon-Sat 9-19 user tz) + alert via `booking._tell_user`. Reservation: `party_and_date` + the campaign's own payment link. Settings `inbound` {reply_mode first10/instant/always, direct_proposal, form_link, address}. Route `GET /goals` |
| Inbound sources | `inbound.py`, `sheets.py`, `crm.pull_forms` | Adapters to one shape: `from_form` (website snippet: utm_*, _page, _ref, _t; verified only if Origin/Referer = campaign website), `from_json` (Zapier/Make/n8n: platform, ad_name, lead_id, other fields = answers; received), `from_google` (`POST /in/<token>/google`, `google_key` checked against `inbound_sources.google_key` encrypted, is_test dropped, unknown fields ignored; verified), `from_row` (Google Sheet shared with the platform service account GOOGLE_SERVICE_ACCOUNT_JSON, JWT RS256 by hand, only oauth2/sheets.googleapis.com; received; one sheet = one account via platform `sheet_owners` (`sheets.claim/check_owner/release`): another account's sheet id is refused on preview, save and read, freed on disconnect or account close), `from_hubspot` (form submissions; verified). Origin `leads.origin` verified/received/uploaded/suspicious (manual add + CSV = uploaded, never inbound). Suspicious (`inbound.suspicious`: disposable, no MX via `mail_check`, fake phone, <3 s, gibberish, 5+/IP-hash/hour) = held (disqualified, no reply) until `POST /inbound/<id>/release` or `/fake`. Duplicates: same platform id ever, same email 10 min. Form answers/UTM/ad name stored (`leads.form_answers/utm/ad_name`) and in the text the reply AI reads. Direct proposal (`inbound.plan`): sensitive words -> owner; campaign price list + one clear match -> sent (switch on) or drafted. `send` cron runs `cli.fast_inbound` (inbound mailboxes, sheets, HubSpot forms) every 3 min. Inbound tab `GET /inbound`, `GET /inbound/report`. Tests `tests/test_inbound_sources.py` |
| Calendly | `calendly.py` | Account connects a personal access token (encrypted); campaign `interest.calendar` adxlead/calendly. `work` -> `calendly.sync`: scheduled events (-1/+30 days) whose invitee email is a lead of a Calendly campaign -> `bookings` (source calendly, external_id, reminded_lead_at set: Calendly reminds the invitee) so the brief, owner reminder and no-show flow work; moved/cancelled followed; owner cancel refused (cancel in Calendly). Only api.calendly.com. Routes `/calendly`, `/calendly/connect`, `/calendly/disconnect {confirm}`, `/calendly/sync`. Tests `tests/test_calendly.py` |
| Call Recap | `booking.recap` | Lead page "Call happened" with notes + next step -> `POST /bookings/<id>/outcome {outcome:held, notes, next_step}`: note saved, recap email via `nudge.py`; a promised date (`booking.DATE_PROMISE`) always waits for approval |
| CRM | `crm.py` | AdxLead's own CRM by default, or HubSpot / Pipedrive / Zoho CRM (adapters with upsert/deal/note/optout/erase/closed; Pipedrive personal API token, api.pipedrive.com, won/lost = deal status; Zoho Self Client client id + secret + refresh token + data centre, accounts.zoho.<dc> + www.zohoapis.<dc>/crm/v8). HubSpot: Settings > CRM, private app token `pat-...`, encrypted per account, `crm.connect` creates contact fields adxlead_fits/tier/source/opted_out. `db.set_status` -> `crm_queue` (contact from replied on, mapped deal stages `crm_stage_map`, notes from inbound/call brief/recap, opt-out); `work` -> `crm.tick` (drain with 429 backoff, `poll_closed`: deal won/lost in the CRM stops AdxLead, lost_reason crm). Erase -> HubSpot GDPR delete / Pipedrive + Zoho contact delete. Only those CRM hosts. Routes `/crm`, `/crm/connect {provider, token | client_id, client_secret, refresh_token, dc}`, `/crm/hubspot/forms`, `/crm/disconnect {confirm}`, `/crm/stages` GET/PUT. Tests `tests/test_crm.py` |
| ATS | `ats.py` | Auditor (hiring_brief checks): Greenhouse/Lever/Ashby/Workable board linked from the company's OWN site (homepage or its careers page) -> public JSON feed via `net.fetch_page` -> `facts.hiring.ats` {board, dev_roles, newest_days, timing}; need score +10 fresh (<=30 days) / +5; FITS prompt + call brief show it |
| Address check | `verify.py` | Before email 1 (`sequencer` -> `verify.gate`): Reoon (`REOON_API_KEY`) or ZeroBounce: the account's own key first (`config.key_source` "own"), else the platform's (Admin, Lead data keys). invalid -> master invalid + next company address or disqualified; risky/unknown sent unless campaign `sending.verify_strict`; cached 90 days in `master_emails.verified/verified_at` |
| Radar | `radar.py` | `GET /radar`, Today "Going cold": unanswered 24h+ (draft waiting counts), proposal viewed 2+ times no reply, interested/booked quiet 5+ days |
| Insights | `insights.py` | Own account data only. `attribution` (replies, meetings = event status:meeting_booked, won per source label, `best` only with >= 20 emailed per source and 2+ such sources), `icp` (niches/cities of won leads, or interested replies until 3 wins; flags ones no active campaign targets), `weekly` + `send_weekly` from `work` (once per 7 days via `notify.owner`, skipped while the account has no leads, setting `weekly_report` on/off, `weekly_report_sent_at`). `/reports` returns `attribution`, `icp`, `weekly_report`; `PUT /reports/weekly {on}`, `GET /reports/weekly/preview`. Tests `tests/test_insights.py` |
| Words + loss | `words.py` | Campaign `words` {lead, interested, meeting_booked, won} (presets) label the pipeline when a campaign is picked. Moving to Lost asks a reason (`leads/deals.lost_reason`); automatic: no_reply, not_interested, crm. `GET /reports/win-loss?days=` + Reports "Won and lost" |
| Pricing | `pricing.py` | Mirrors Cloudesk Work prices from rk1990m/cloudesk |
| Settings | `settings_store.py`, `crypto.py` | Keys (encrypted) + business settings saved from the dashboard (DB overrides .env / config.yaml) |
| Network | `net.py` | `fetch_page` = SSRF-guarded fetch for untrusted URLs |
| Website reads | `sitefetch.py` | `sitefetch.fetch` for audit / business-database scan pages: Firecrawl (`FIRECRAWL_API_KEY`, only api.firecrawl.dev v2/scrape, rawHtml; 401/402/403 rests the key 1 h; any failure falls back) else `polite`: robots.txt for token AdxLeadAuditor (cached 6 h; 4xx = allowed, 5xx = stay away, `RobotsDisallowed` -> audit fact `robots_disallowed`, no findings), `GAP_SECONDS` between requests to one host (or Crawl-delay, max `MAX_DELAY`), still through `net.fetch_page`. Auditor reads home + `MAX_CONTACT_PAGES` (3) + careers + products. Tests set the gap to 0 (conftest) |
| Lead data keys | `config.ACCOUNT_OWN_KEYS`, `keyusage.py` | Owner 2026-12-12: a customer may save its own GOOGLE_PLACES / FIRECRAWL / REOON / ZEROBOUNCE keys (Settings > Integrations "Lead data keys", encrypted, masked). `config.env` gives the own key first, else the platform's while platform setting `customers_use_platform_keys` is on (default; Admin `POST /admin/customer-platform-keys {on}`), else nothing; `key_source` = own/platform/None. Own Places key -> `maps.pick_engine` uses Places before the scraper. `keyusage.record/flush/summary`: per-account table `key_usage` (day x service x source, counts only), flushed by hunter/auditor/verify/scan; `GET /settings/key-usage`. Tests `tests/test_lead_keys.py` |

## Campaigns (one per website/offer)
- Table `campaigns`; every lead has `campaign_id`. The default campaign is created from Settings on first start
  (`campaigns.ensure_default`) and its empty fields use the main Settings. Other campaigns inherit only the
  sender name and postal address - never the main offer's company, title, facts, booking link or ideal customer.
- Status: draft (new) -> active -> paused / stopped (`campaigns.set_status`; stop cancels queued cold emails).
  Only active campaigns search and send cold emails; replies and proposals always go. Mode: auto | manual |
  settings (manual = every email and reply waits for approval).
- Agents call `campaigns.for_lead(conn, cfg, lead)` before working on a lead; Hunter runs each active campaign
  with its own targets: a source runs only if the campaign sets it up. The default campaign copied its old
  Settings sources once (`campaigns._own_sources`, flag `settings.sources_own`, kept on every save) - Settings has
  no Lead sources tab, and config.example.yaml ships no sample targets (AI suggests from the website, user confirms).
- Settings = account things only: "Your business" (sender, title, postal address, booking link, CTA, banned
  phrases, max discount), Integrations (alerts, payments, link domain), Bulk email, Security. Mailboxes page has
  the default daily limit. Admin (`/admin`, `GET /admin/overview`, `api.admin_required`, `me.is_admin` = account 1,
  sidebar item only for admins): AI keys + data keys for every account (SaaS users never add AI keys; cost is in
  the plan), platform status (server IP, last `find`/`work` run from settings `last_run:*`, autopilot), scraper
  speed, accounts with plan and usage, plans.
- Prices: `pricing='cloudesk'` (Cloudesk Work engine, the owner's default campaign only - never a customer account's), `list` (campaign's own price list,
  `pricing.list_quote`, import from Excel/CSV or the website), `none` (no proposals, `deals.NoPriceList`).
  Campaigns other than Cloudesk Work never get Cloudesk Work wording (`writer.GENERIC_*`).
- Payments per campaign (`payments.py`): razorpay | stripe (auto paid-check) | link | manual (owner marks paid) |
  none. Keys via `crypto.encrypt`; only api.razorpay.com / api.stripe.com are called.
  Subscriptions (price-list items billed weekly/monthly/yearly): Stripe = `/pay/<token>` opens a fresh Checkout
  (reused for 30 minutes, `payment_meta.stripe_open`, so link scanners don't burn the 50-session cap; each item a line, recurring items = subscription, discount = coupon once); Razorpay = plan + subscription with
  one-time items as an add-on; link/manual = `deals.renewals` emails the client before each period. One billing
  interval per subscription (`quote.warning`). Deal extras live in `deals.payment_meta`.
- Mailboxes (`mailboxes.py`): #1 main = Settings; more are shared by all campaigns. A campaign uses one or more;
  cold emails rotate within each mailbox's daily limit and warm-up; a lead keeps the mailbox that first wrote
  to it (`leads.mailbox_id`). Closer reads every active mailbox. Mailboxes are set up only on the `/mailboxes` page (left menu;
  `components/mailboxes-manager.tsx`, main mailbox server below it) - campaigns only pick from them. Each mailbox has a
  role (`mailboxes.role`): `cold` (sends cold emails) or `replies` (a hot leads email, e.g. a person's main-domain
  address). A campaign picks one or more cold mailboxes (`campaigns.mailbox_ids`) and one or more hot leads mailboxes
  (`settings.sending.reply_mailbox_ids`; empty = every active `replies` mailbox). Replies, proposals and payment
  emails go from `mailboxes.pick_reply`: the lead keeps the one that first answered it (`leads.reply_mailbox_id`),
  a new hot lead goes to the one with the fewest hot leads; none = the lead's cold mailbox. A campaign's hot leads
  mailboxes never send its cold emails, `replies` mailboxes are never in a cold pool and skip bounce auto-pause.
  Plan limit: only the plan's number of mailboxes send (`plans.mailbox_ids_in_plan`: main first, then oldest;
  `mailboxes.in_plan` filters `for_campaign`, `reply_pool` and a lead's own mailbox in `_send_pass`). Mailboxes over the
  plan (e.g. after a downgrade) send nothing, still have their replies read, and show "Not in your plan" (`in_plan` in the API).
- Deliverability (`deliverability.py`, `mailboxes.check/auto_pause`, run from `work`): DNS (SPF, DKIM by common
  selectors, DMARC, MX) checked daily per mailbox domain; failing SPF or DMARC (or a free gmail.com-type address)
  holds that mailbox to 10 cold emails/day. Bounces > 5% of >= 20 cold emails in 7 days auto-pause the mailbox
  and alert the owner. Tests stub DNS in conftest (`fake_txt`).
- Master database (`master.py`, tables `master_*`, no customer screen shows it; the owner sees it in Admin > Business database): every company any search
  found, once (same domain, or same name + city without a website). Finding it again adds only the keyword and
  source. A lead = company x campaign (`leads.company_id`, unique per campaign; `db.add_lead` puts the company in
  the master first). Email status is learned from all sending: delivered on send, valid on reply, invalid on
  bounce (never used again; the lead moves to the company's next email). Website audits reused 30 days; a maps
  keyword + city scraped in the last 30 days is answered from the master (`hunter._from_master`). One company gets
  one cold sequence at a time (`sequencer.busy_elsewhere`). `master_signals` (`master.signal`) records what recipients told any
  user - unsubscribed | spam | declined | pitched (first cold email, `mailer`) | engaged / closed / won (`db.set_status` -> `master.lead_signal`),
  with the offer category (`master.offer_category`: playbook type; custom offers add the service from their words, e.g. custom:seo), account and date, never the text; erase deletes them. `master.blocked`
  (checked by `sequencer.held_for_everyone` before a first email and before nurture, event `held_shared` once a day): spam
  report 365 days for every offer; unsubscribed/declined the same offer category 90 days; another account's open conversation
  60 days (until it closes); another account's client (won) for that category 365 days; another account's first email about the
  same category 30 days. An account never blocks itself
  with its own pitch. Spam complaints in replies (`closer.SPAM_COMPLAINT`) record spam + unsubscribe.
  Warm leads (`master.warm_companies`, `hunter._warm`, runs first for every active campaign, trial inside its lead limit):
  businesses that were `engaged` for the same category through ANOTHER account (never the owner's), latest interest >= 60
  days ago, not won, not held by `blocked`, matching the campaign's keywords (+ cities), added like any directory lead
  (nothing says with whom). Terms s.9, privacy s.2-3, DPA and the sign-up checkbox say this (legal version 2026-12-06c; signup links refunds since 2026-12-08d).
  Demand insights (`master.demand`): reply / said-no rate per offer category x business type (map category), last 180
  days, only groups with >= 20 businesses emailed by >= 3 accounts, rates rounded to 5%, emailed rounded down to tens; never a
  company, address, account or text. Admin "What businesses answer" (`GET /admin/demand`); campaign Who buys step shows
  one-click business types (`GET /campaigns/<id>/demand`, `components/demand.tsx`). Terms s.9, privacy s.2-3 and the DPA
  allow this and promise a user's emails, replies, leads, keywords and results are never shown to another user.
- Unsubscribe (`optout.py`): per account (`campaigns.account_id`, 1 = owner until SaaS accounts). Link `/u/<token>`
  (HMAC token, GET = confirm page, POST = unsubscribe, also RFC 8058 one-click from Gmail/Yahoo), reply
  "unsubscribe", or owner marking it - all stop every campaign of that account for that address. A shared inbox
  (info@, contact@, smiledental@... `optout.kind` = shared) also stops the company's other shared inboxes; senior
  or named people (ceo@, director@, rohit@, j.smith@) are mailed until they opt out themselves, and the leads of
  that account (same campaign too) move to them. Other accounts keep going. Emails are never made up: only
  addresses found on the company's site / Maps / job boards, own domain or a free mailbox (`auditor.clean_emails`). `db.is_suppressed(conn, email, account_id)` also blocks master-invalid addresses.
  If someone at that company writes back themselves (e.g. CEO after info@ opted out), only that address is
  allowed again (`db.allow`) and the reply always waits for the owner; the rest of the company stays blocked.
- Data requests: `master.erase(email)` (owner: API `POST /leads/<id>/erase {confirm:true}`, CLI `forget`) deletes the
  person everywhere; only a sha256 stays in `erased` so nothing re-adds it. A customer account's erase only reaches its
  own data and suppresses the address there (`master.erase_in_account`) - one account never wipes another's. Public `/privacy` page.
- Audit checks per campaign (`settings.auditor.checks`, catalog `auditor.CHECKS`: website / automation /
  marketing). The base audit is shared through the master; each campaign keeps only its checks in its report.
- Payment webhooks (`webhooks.py`): `/webhooks/stripe|razorpay/<campaign_id>`, HMAC-verified with the campaign's
  webhook secret (encrypted), each event once (`webhook_events`), only that campaign's deals. Sets
  `payment_meta.billing_state` (active / renewed / payment_failed / cancelling / cancelled) shown on proposals and
  pipeline cards; failures and cancellations email the owner. `deals.tick` polling stays as a fallback.
- Logo in emails (`brand.py`, table `brand_logos`, campaign form step "Sending", `components/campaign-logo.tsx`): one
  logo per campaign, uploaded through the vault, sent INSIDE the email (multipart/related `cid:`, never a remote URL, so
  no open tracking) in an HTML part beside the unchanged plain text (`mailer.html_body`, text escaped). `show_in`:
  replies (default: replies, proposals, payment emails) | all (cold too, the app warns about spam filters) | off.
  Routes `GET|POST|DELETE /campaigns/<id>/logo`, `GET /campaigns/<id>/logo.png`, `POST /campaigns/<id>/logo/show-in`.
- Interested leads + booking (`booking.py`, campaign settings `interest`, `components/interest-panel.tsx`): mode booking (AdxLead
  page `/book/<token>`, Flask `book.html`, public POST in PUBLIC_ENDPOINTS, token in `platform.public_tokens` kind booking) | link
  (own booking link) | ask_time | email_only, plus the user's own `instructions` for the reply AI (`booking.prompt_lines`).
  Default = link if a real booking link is set, else ask_time; the trial has no booking page (`plans.TRIAL.rules.booking`).
  Slots: weekly hours in the user's tz minus booked calls of the whole account (+gap), notice, days ahead, daily max; booked
  inside BEGIN IMMEDIATE; max 10 changes per link. Lead gets confirmation + .ics (PUBLISH/CANCEL) from its reply mailbox;
  reminders in `work`: lead 24h before (email), user 1h before (Telegram, else email). Routes `/bookings`, `/bookings/<id>/cancel
  {confirm}`, `/interest/options`. Link domains allow `/book/` (Caddy + nginx-links). Tests: `tests/test_booking.py`.
- Calendar (`bookcal.py`, page `/calendar`, tables `calendar_blocks` / `calendar_busy` / `calendar_settings`): week + month view
  of booked calls, calls added by hand (kind call, count toward the daily max) and time off (kind off); all of them plus busy
  times close slots (`booking.taken`). Busy times: the user pastes their calendar's secret iCal address (Google / Outlook /
  Apple), stored `crypto.encrypt`ed, fetched with `net.fetch_page` (https only, 3 MB), parsed with icalendar +
  recurring-ical-events (free/cancelled skipped, 90 days ahead, only times kept, never titles), refreshed by `work` every 15
  min (`bookcal.refresh_busy`, keeps old times on failure). Feed for Google Calendar: `GET /cal/<token>.ics` (Flask, no
  sign-in; token encrypted in settings, found by SHA-256, `public_tokens` kind calendar for customers; a new address kills the
  old one). Routes `/calendar`, `/calendar/blocks`, `/calendar/feed`, `/calendar/busy[/check]`. No Google login (no OAuth).
  Tests: `tests/test_bookcal.py`.
- Telegram (`telegram.py`, platform tables `telegram_links`/`telegram_chats`, Admin group "Telegram bot" TELEGRAM_BOT_TOKEN): one
  platform bot; Settings > Integrations "Connect Telegram" makes a one-time t.me/<bot>?start=<code> (SHA-256 only, 30 min), the
  owner's `work` run and the Check button read getUpdates and link the chat to that account. Sends only that account's booking
  news; blocked chats are disconnected; the token never appears in errors. Only api.telegram.org.
- Campaign results: `GET /campaigns/<id>/results` (sent, replied, following up, no reply, unsubscribed, bounced,
  recovered, waiting) and the page `/campaigns/results?id=`.
- Website vs app host (`web/app.py::split_hosts/site_or_app`): when the owner's APP_URL (else Settings > Website
  "Dashboard address", read from the process env, never a customer's) is an https `app.` host, adxlead.com serves only
  website pages + `BOTH_HOSTS` (public API, auth/me, audit/proposal/pay/u/book/cal, webhooks, privacy, static, .md) and
  301/308-redirects the rest to the app host; the app host sends website pages back and `/` to `/today`. www.<site> 301/308s every path to the bare domain. Link domains are
  untouched. Caddy block lists app.adxlead.com. Set the address only after app.adxlead.com resolves and has HTTPS
  (else adxlead.com/login points at a host that doesn't open). Tests: `tests/test_hosts.py`.
- Per-campaign link domain (`links.py`, owner 2026-12-09: one account, several businesses): campaign settings
  `sending.link_domain` (https host on the business's own domain, never adxlead.com; `links.clean`) -> `campaigns.merged` sets
  `cfg["link_base"]`; every lead/campaign link (audit, unsubscribe, proposal, pay, book, inbound form, webhooks) uses
  `links.base(cfg)` (no cfg = the campaign `campaigns.for_lead` last set via `links.remember`, only inside the same
  account scope); empty = `PUBLIC_BASE_URL`. Newsletters stay on `PUBLIC_BASE_URL`. `GET /settings/link-dns?campaign=<id>|host=`
  also says `https` (serves /privacy); DNS right but not served -> platform owner told once a day with the command.
  On this server link domains are the host list of the Caddy site `/srv/bzaro/shared/caddy-sites/adxlead-link.caddy`
  (container `bzaro-caddy`, shared with bzaro: never change its global on_demand_tls); `deploy/add-link-domain.sh <domain>`
  adds one (validates, restores on failure, reloads). Campaign form warns when a picked mailbox or the link address
  isn't on the campaign website's domain (warning only). Tests `tests/test_links.py`.
- Link domain: `PUBLIC_BASE_URL` is the user's own link domain (e.g. link.trycloudeskwork.com, A record to the
  server; Settings, Integrations, Website shows the record and checks it via `GET /settings/link-dns`).
  `deploy/add-link-domain.sh <domain>` installs `deploy/nginx-links.conf` (only /audit, /proposal, /pay, /u,
  /webhooks, /privacy - never the dashboard) + certbot. Owner alert links use `DASHBOARD_URL`.
- Bulk email (`bulk.py`, Settings tab "Bulk email", `components/bulk-email.tsx`): connects the user's own Mailchimp
  or Brevo (keys encrypted via settings_store, group "Bulk email"; only <dc>.api.mailchimp.com and api.brevo.com).
  AdxLead never sends bulk email - it adds people to the chosen list: won clients (auto when `BULK_SYNC_CLIENTS`
  is on, run from `work`, or "Add clients now") and leads the user confirms agreed (`POST /leads/<id>/bulk
  {confirm:true}`). Only leads who replied (inbound message) or paid (`bulk.replied`) - never leads we only found;
  unsubscribed, bounced and erased addresses are never added; unsubscribing here
  unsubscribes there, erase deletes there. Table `bulk_contacts`.
- AdxLead Bulk (`newsletter.py`, `ses.py`, `webhooks_ses.py`, page `/bulk` under Inbound, `components/newsletter.tsx`):
  newsletters sent by AdxLead through the platform's own Amazon SES (Admin group "Bulk email (Amazon SES)": SES_REGION,
  SES_ACCESS_KEY_ID/SECRET (IAM user, SES only), SES_AWS_ACCOUNT_ID, SES_CONFIGURATION_SET, SES_SNS_TOPIC_ARN, SES_TENANTS).
  Only https://email.<region>.amazonaws.com (SigV4 by hand) and sns.<region>.amazonaws.com (certs, subscribe) are called.
  Audience (`newsletter.AUDIENCES`): clients (won/paid), replied (inbound message), inbound (origin verified/received),
  booked; never cold-only leads, suspicious, unsubscribed, bounced (`db.is_suppressed`). The customer verifies their own
  domain in our SES (`news_domains`; one domain = one account via platform `news_domain_owners`; never adxlead.com):
  Easy DKIM + MAIL FROM `bounce.<domain>`, records from `ses.dns_records`. Allowance: `plans.bulk_per_month` (Starter
  1,000 / Growth 3,000 / Agency 10,000 a month, trial 0, owner none) then `news_credits` (packs `plans.BULK_PACKS`
  5k ₹500 / 10k ₹900 / 100k ₹7,000, 12 months; bought on /billing via `POST /billing/bulk-pack` -> `billing.pack_checkout`
  (Razorpay payment link, paid plans only, notes kind bulk_pack) -> SaaS webhook `payment_link.paid` (amount must match) ->
  `billing.credit_pack`; or granted by `POST /admin/accounts/<id>/bulk-credits`). /billing ("Account and plan", also the business name at the top right) shows the account profile (`api._account_profile`), plan and packs.
  Safety (`news_state` setting): test1 100 emails, test2 200, each judged 24 h after its last email (bounce < 3%, no
  complaint), then full; last 7 days bounce >= 3% or complaint >= 0.1% -> paused until `POST /admin/accounts/<id>/bulk-resume`.
  `send` cron -> `cli.newsletter_pass` -> `newsletter.tick` (PER_PASS 200/account). Each email: From the customer's
  domain, plain text + escaped HTML (no tracking, no remote images), postal address, `/u/<token>` unsubscribe on the
  customer's link domain with RFC 8058 headers, SES tags adxl_account/adxl_send. `/webhooks/ses` (public POST): SNS topic
  must equal SES_SNS_TOPIC_ARN, signature verified with the cert from https://sns.<region>.amazonaws.com/*.pem, each
  MessageId once (platform `news_events`); permanent bounce / complaint -> suppressed for the account + master invalid /
  spam. Routes `/newsletter`, `/newsletter/domain[/check]`, `/newsletter/campaigns`, `.../<id>/test|send {confirm}|stop`,
  admin `/admin/ses`. Subscribers (`subscribe.py`): website sign-up link per account `POST /s/<token>` (settings
  `news_subscribe` {token, wording, thanks_url}; public_tokens kind subscribe; form or JSON, honeypot `website_url`, `_t` >= 2 s,
  20/IP/hour, 300/day; on link domains `/s/` in nginx-links + Caddy) -> `news_contacts` status pending -> `send` cron
  `subscribe.send_confirmations` emails a confirm link from the verified domain (tag adxl_confirm, not counted in the allowance,
  none while paused) -> `GET|POST /s/<token>/confirm/<code>` (GET = button, POST confirms, 7 days) -> active; a newsletter
  opt-out is lifted only by that click. Ad / website form answers saying yes to an "email me / updates / newsletter" question
  (`subscribe.consent_question`) put the person who ticked (the form's address, not the lead's) on the list (source ad/form,
  `inbound._newsletter_tick`): at once only for platform-verified channels (`subscribe.VERIFIED_CHANNELS`: google key-checked
  webhook, hubspot, sheet); a tick through the public `/in/<token>` link (form, Zapier/Make JSON) goes in as pending and gets
  the same confirmation email (double opt-in), since anyone can post any address there; leads without
  it stay only in audience "inbound", unticked in the app with a warning. Routes `/newsletter/subscribe-link[/renew {confirm}]`.
  Tests `tests/test_subscribe.py`. CRM contacts (`crm_list.py`, setting `news_crm`, owner-only switch `POST /newsletter/crm
  {on, confirm}`, `POST /newsletter/crm/sync` = background job): from the connected CRM only HubSpot marketing contacts not opted
  out / Pipedrive marketing status Subscribed (active) / Zoho contacts not on Email Opt Out (pending + confirmation email);
  `crm.<Client>.subscribers/unsubscribe`; CRM opt-outs unsubscribe + suppress here, newsletter unsubscribes and complaints
  `push_optout` to the CRM; earlier AdxLead opt-outs/bounces never come back; `work` -> `crm_list.daily` once a day; source `crm`.
  Tests `tests/test_crm_list.py`. Repeats: `news_campaigns.repeat_days` (60/90/180, chosen at create) -> on finish
  `next_run_at`; `tick` -> `newsletter.repeat_due` makes a copy (parent_id, status sending) for today's audience minus anyone
  who got any newsletter in the last N days; `/newsletter/campaigns/<id>/repeat-stop` (and Stop) end the whole chain. Own list: `news_contacts` (CSV via vault purpose `newsletter_csv`, `POST /newsletter/contacts`
  multipart file + `consent` text (>= 10 chars) + `confirm=yes`, 20,000 rows; `/newsletter/contacts/clear {confirm}`),
  audience group `list`, sends carry `news_sends.contact_id`; unsubscribe token `c<acct>-<contact>.<sig>`
  (`optout.contact_token/parse_contact`) on the same `/u/` route -> `newsletter.unsubscribe_contact` (suppressed).
  Admin Accounts table column "Bulk email" (`admin_overview` -> `bulk`): stage, month's sends, credits, buttons
  Allow again (resume at test2) and Add emails. Tests: `tests/test_newsletter.py`.
- Backups: `python -m salesagent backup` (no migrations; also copies every `data/accounts/<id>.db`; then `offsite.upload`
  sends each copy gzipped + Fernet-encrypted with the master key to the owner's S3-compatible bucket - Admin group "Offsite
  backup" BACKUP_S3_*, SigV4 signed by hand, https public endpoint only, 30 days kept, status in settings `last_run:offsite`;
  restore with `python -m salesagent restore-offsite --date YYYY-MM-DD --to <empty dir>`); BACKUP_LOCAL_DIR (owner 2026-12-08:
  /var/backups/adxlead, 0700, made by deploy/update.sh) gets the same encrypted copies on this server (`offsite.LocalFolder`), nightly in cron, and `deploy/update.sh` copies the DB
  before new code is installed.
- AI providers (`llm.py`): Claude, OpenAI, Gemini, OpenRouter. Order from Settings `AI_PROVIDERS`; a provider
  without a key is skipped, a failing one falls through to the next. Models per provider in Settings.
  Which model writes what (`llm.task`, Admin > AI): `AI_COLD_EMAIL_MODEL` (default haiku; or gemini/sonnet/openai) writes
  cold emails, `AI_REPLY_MODEL` (default sonnet) writes replies, proposals and support answers. The chosen provider goes
  first, the rest are fallbacks; the quality check uses a different provider than the one that wrote (`llm.review_provider`).
- Manual way (`components/campaign-run.tsx`, buttons on each campaign card): "Find leads" = `POST /campaigns/<id>/find {count}`
  (background job: `hunter.run(target=count)` for that campaign even as a draft - warm leads, directory, then its sources with
  bigger searches `hunter.scaled`, stops at the count - then auditor + qualifier); per press `plans.find_cap` (trial: leads
  left of 100, paid 1000, owner 2000). Campaign `hunter.daily_leads` (form "New leads per day", 0-2000): the daily `find` run
  searches that campaign until that many new leads (capped by `find_cap`), auditor/qualifier limit grows to match.
  Or `hunter.daily_auto` ("As many as my mailboxes can email"): `hunter.auto_goal` = (2 days x the campaign mailboxes' daily
  caps - leads already waiting) / the campaign's fit rate (`hunter.fit_rate`, 0.3 until 20 checked); 0 = no search that day. "Start sending" = `POST /campaigns/<id>/start-sending {confirm}` (the dialog first offers a preview:
  `POST /campaigns/<id>/sending-preview` -> `sequencer.preview` writes up to 3 first emails as drafts, never sends, and returns them): campaign active,
  sequencer writes first emails, every draft/escalated cold email of the campaign approved (the user's explicit approval;
  `abuse` still holds prohibited ones). State `GET /campaigns/<id>/sending`. Pacing (`mailer._send_pass`): one cold email per
  mailbox per `sending.gap_minutes` (campaign, 1-30, default 3; tests set 0); `sending.window` morning|workday
  (`campaigns.WINDOWS`). Cron `send` every 3 min (single pass per account). Replies are never paced: writing or approving a
  reply sends it at once (`mailer.send_now`, stays queued on failure). Leads show `email_kind` (person | shared,
  `optout.kind`); the auditor reads team/about pages first and ranks senior and named addresses above shared inboxes.
  Booking page needs the user's own link domain (`booking.settings_for` -> ask_time + `needs_domain` without
  PUBLIC_BASE_URL; never APP_URL). Tests: `tests/test_manual_flow.py`.
- Email formats (`formats.py`, campaign Sending step "Email formats", `components/formats-panel.tsx`): up to 5 formats per step
  (1-5) with placeholders {first_name} {company} {city} {business_type} {role} {signal} {audit_link} {my_name} {my_company}
  ({signal} = `formats.signal_phrase`: hiring title or funding news, cleaned; a line with an empty {signal}/{audit_link} is dropped); the
  customer approves them (`approved_hash`, any edit needs approval again). Approved formats are used instead of AI writing:
  a lead keeps its first format, new leads get the least-used one, an optional guarded AI personal line; `messages.format_id`,
  stats in `_campaign_out.format_stats`. Approved formats skip `approve_first` and the quality hold. `POST
  /campaigns/formats/draft` (AI, not on trial; `starter` = 2 templates without AI). Signature + unsubscribe always added.
- Brand link (`mailer.brand_link/linked_html`): Settings > Your business "Link your business name to" (`offer.brand_link`,
  https only; a campaign can set its own; empty = the offer's main website, upgraded to https). Every email naming the business gets an HTML part (beside the unchanged plain
  text) where the name links there: cold emails, replies, proposals (`_send_pass` -> `send(brand=)`), newsletters and
  sign-up confirmations (`newsletter._html`). No other links or tracking are added.
- Contacts (`auditor.social_links/phone_numbers`): social profile links (LinkedIn, Facebook, Instagram, X, YouTube, TikTok;
  never share links) and phone numbers from the website, saved to `leads.socials` / `leads.phone` and `master.save_contacts`.
- Quality (`quality.py`): rules on every email + a second AI (`llm.review_provider`, a different provider when
  possible) score 0-100, saved in `messages.quality`. Weak cold drafts are rewritten once then templated, weak
  replies wait for the owner, and the first `quality.approve_first` cold emails of each campaign wait for approval.
- Playbook (`playbook.py`): per campaign `type` (developers | web_agency | ai_automation | marketing | custom),
  contact roles, email angle, whether the first email links a website report. It fills the campaign's own fields
  (sources, checks, ideal customer) - not a second form. AI drafts it (`POST /campaigns/playbook-draft`) from the
  website + the business profile; only unanswered questions are asked. Business profile (`business_profiles`,
  `GET /profile`) is filled once per business and reused by its campaigns. Cloudesk Work (default campaign,
  pricing cloudesk) = developers: the audit is a hiring brief (roles + tech stack), score is signal strength +
  reachability (`auditor.score_need`), no website report or website criticism in emails.
- Plans (`plans.py`, docs/PLANS.md): Starter/Growth/Agency limits on campaigns, mailboxes (owner 2026-12-08: 3 / 6 / 50 = 5 per
  business), business profiles, inbound leads a month (`inbound_per_month` 500 / 2,000 / 10,000, trial 100: over it `inbound.receive`
  saves the lead with result over_limit, no reply/score, `_limit_note` once a day) and
  new leads contacted per month (queued by the sequencer, and enforced again at send time on emails really sent,
  `plans.first_emails_left`, so bulk-approved drafts can't go over); owner account (id 1, table `accounts`) unlimited. Trial (`plans.TRIAL`, docs/PLANS.md):
  14 days, master-database leads only (max 100, never the owner's or busy companies; the Hunter page `POST /hunter/run` obeys
  the same rules: trial refused, expired refused, `find_cap` per press), first 30 cold emails AI +
  automatic then template + approval, at most 100 cold emails in total however many leads it adds or imports (`TRIAL.rules.emails`,
  `plans.trial_emails_left`, enforced in the send pass; replies not counted), no AI on replies or qualifying, 1 AI draft, 2 proposals, no bulk email,
  nothing new after it ends. Applied through `plans.rules` -> `campaigns.with_plan` (`cfg["_plan"]`).
- Sales Plan (`salesplan.py` contract, `salesplan_ai.py` draft/revise/fallback, `campaigns.sales_plan` JSON, owner 2026-12-09: AdxLead
  must work for ANY business, e.g. an apple exporter -> fruit importers in UAE/Bangladesh): AI reads the website + the user's own words +
  answers and drafts buyers (search terms), markets (countries, cities, language, own-language terms), contact roles, fit words, not-fit,
  signals, job roles, angle, goal (goals.GOALS), facts (ONLY the user's/website's words), questions, report, sources. Shown in plain words
  in the campaign form (`components/sales-plan-panel.tsx`), corrected/edited/approved by the user; only an APPROVED plan
  (`salesplan.for_campaign`, cfg["sales_plan"]) drives agents: campaigns.merged (sources on/off), Hunter (`hunter.with_plan`,
  `salesplan.search_queries` -> `maps.plan_searches`, job roles -> `job_boards.plan_terms/plan_countries`, trial reads the same pairs
  from the master only, `leads.found_by` JSON), Auditor (check group `fit`, facts["fit"] {matched, not_fit, signals[{name, evidence}],
  score}, `fit_points`; report=false -> no website-defect scoring), Qualifier (plan rules + fit evidence fenced; rules-only disqualify on
  not-fit without fit words), Writer (`build_plan_prompt`, `plan_template`, plan facts added to guard/quality facts), formats {signal}
  fallback, goals.goal_of falls back to plan.goal, closer `plan_lines` (never guesses beyond facts -> needs_human), master.offer_category
  `custom:<like>`. Insights `plan_suggestions` (>= 20 emailed per group, 2+ groups) -> `GET /campaigns/<id>/sales-plan/suggestions`,
  `POST .../suggestions/<sid>/apply {confirm}` (un-approves). Routes `GET|PUT /campaigns/<id>/sales-plan` (PUT ignores
  questions/approved/approved_at/updated_at from the client), `POST /campaigns/<id>/sales-plan/draft {notes, answers, feedback}` (20 AI
  drafts/account/day, trial draft limit). Prohibited offers (abuse.PROHIBITED) get a plan with every source off. Site: /solutions pages
  for exporters, manufacturers, wholesalers-distributors, professional-services, real-estate, education-training, healthcare-suppliers,
  logistics; /help/sales-plan. Tests: test_salesplan, test_hunter_salesplan, test_fit_check, test_writer_salesplan, test_plan_suggestions.
- Never email these (`leadrules.py`, campaign settings `exclude` {presets, words}, campaign form "Never email these" under Ideal
  customer, owner 2026-12-09): presets government | education | junior (junior/intern/student/graduate/entry-level/trainee roles)
  | recruiters, plus the user's own words (`careers@` = that inbox, `.gov` = domain ending, else whole word in company, email,
  website, job title). Nothing excluded unless the campaign sets it. Checked in the Qualifier, `leadrules.sweep` from `work`
  (waiting leads disqualified, unsent first/followup/nurture skipped) and the send pass. Tests `tests/test_leadrules.py`.
- `site_import.py`: website -> offer, facts, prices, ideal customer (Claude copies only what the site says,
  pages fetched with `net.fetch_page`); AI target suggestions; price file parsing. Nothing is saved there.

## Customer accounts (tenancy)
- Owner = account 1 = the platform database (`data/sales.db`): owner's data plus platform-only tables
  (`db.PLATFORM_TABLES`: master_*, accounts, users, auth_tokens, public_tokens, signup_log, erased, waitlist, sheet_owners...).
  `POST /public/waitlist` always writes the platform database and alerts the platform owner, even from a signed-in customer.
- Every other account has its OWN database file `data/accounts/<id>.db` (`db.connect_tenant`), with the platform
  database ATTACHed as `platform`: unqualified master_* names resolve there, everything else is the account's own.
  `db.account_id_of(conn)` / `db.is_tenant(conn)`. Triggers force campaigns/business_profiles.account_id to the account.
- Web: `web/app.py::conn()` returns the database of `current_account()` (session `account_id`, or the account a
  background job / public link runs as via `run_as`). `platform_conn()` = owner/platform database.
- Settings: `config.env()` answers `config.ACCOUNT_ENV` names (mailbox, link domain, payments, alerts, bulk email) from the
  running account's own saved settings while `config.account_env(...)` is active; NEVER from the process environment for a
  customer. Platform keys (AI, data) stay shared. `ss.apply_env` is owner-only. Customer base config = `config.tenant_config()`.
- Public links: audit/proposal tokens are registered in `platform.public_tokens` (`db.register_token`); unsubscribe tokens
  for customers are `a<acct>-<lead>.<sig>` (`optout.parse`); webhooks for customers `/webhooks/<p>/<acct>/<campaign>`.
- Cron `find`/`work` run every active account (`cli.run_accounts`); suspended/banned/pending accounts don't run.
  `master.erase` reaches every account database. Isolation tests: `tests/test_isolation.py` (add one for every new route).
- Sign-up / sign-in (`accounts.py`, routes `/auth/signup|verify|resend-verify|forgot|reset`, pages `/signup /verify /forgot
  /reset`): business email only (free + disposable domains refused, MX required), one account per domain, banned domains
  can't return, 3 sign-ups/hour and 6/day per IP, honeypot `website_url` + 3-second minimum (bots get a fake "ok"), password
  >= 10 chars, terms version + IP recorded. Open sign-up (owner's pick 2026-12-08): new accounts are `pending`; confirming the
  business email (`/auth/verify` -> `accounts.auto_approve`) makes them active and starts the trial while platform setting
  `signup_auto_approve` is on (default; Admin switch `POST /admin/signup-auto-approve {on}`); never re-opens suspended/banned.
  With it off they wait for the owner in
  Admin (`POST /admin/accounts/<id>/status` active|suspended|banned; approving starts the trial; suspend/ban sign everyone
  out via `users.token_version`). Owner still signs in with DASHBOARD_USER; customers with their email (`session.uid`).
  Links in auth emails use APP_URL, never the Host header. Tokens: single use, expiring, only SHA-256 stored.
  AdxLead's own emails (verify, reset, account approved/paused/closed via `accounts.tell_account` on every status change)
  go through `platform_mail.send`: Resend API when PLATFORM_RESEND_API_KEY + PLATFORM_FROM_EMAIL are set (only
  api.resend.com), else the platform SMTP mailbox (PLATFORM_SMTP_*, e.g. support@adxlead.com on smtp.hostinger.com:465),
  else the owner's main SMTP from the process environment - never a customer's mailbox. PLATFORM_REPLY_TO sets Reply-To.
  Admin "Send test email" = `POST /admin/platform-mail/test`. Tests collect them (`conftest.platform_outbox`).
  Tests: `tests/test_signup.py`.
- Support inbox (`support.py`, platform table `support_messages`, page `/support-inbox` admin only, routes `/admin/support*`):
  each owner `work` run reads support@ over IMAP (PLATFORM_IMAP_*, read-only), stores each email once, ignores automatic mail
  and our own addresses, max 3 answers per sender a day. Sender matched to an account only if SPF/DKIM passed
  (Authentication-Results). `support.SENSITIVE` (refund, legal, data, ban/suspend, payment, complaint...) never gets an AI
  draft - escalated + owner alerted. Others: AI draft from plans.py + the deploy-time Markdown pages (`support.knowledge`),
  customer text fenced, `guard.problems` checked. The AI reads the support guide first (`salesagent/support_guide.md`,
  owner edits it in Support inbox > AI guide, saved in setting `support_guide`, Reset = file) and returns `covered`.
  Answers get one shape (`support.format_answer`: greeting, answer, standard closing). Drafts wait for approval; with the
  switch `support_autopilot` on, covered answers from verified senders that pass every check go out alone. Answers go
  via platform_mail in the thread (In-Reply-To). No email ever changes an account. When the product changes, update
  `support_guide.md` too (it must stay true to the code). Tests: `tests/test_support.py`.
- Team (`team.py`, platform table `invites`, Settings tab "Team" `components/team-tab.tsx`, page `/invite`): the sign-up user
  is the account's `owner` (users.role), invited people are `member`s. Seats per plan (`plans.*["seats"]`: trial 1, Starter 1,
  Growth 3, Agency 10; waiting invites count). Invite = 7-day one-time link (SHA-256 stored) from the platform mailbox; 10 a
  day per account, no disposable or already-registered addresses, account must be active. `/auth/invite` (info),
  `/auth/accept-invite` (name, password, terms). `api.account_owner_required` (team, billing checkout/cancel, export,
  close, `PUT /settings/keys`); a member's campaign save that changes `payment` (keys, link, bank text: `api._payment_changed`)
  is 403; `/auth/me` returns `role`. Removing a member deletes the login.
- Customer data (`account_data.py`, Settings tab "Your data"): `GET /account/export` = ZIP of every table as CSV + account.json,
  never secrets (encrypted values, password/secret/token/key columns, settings table, images), once per 10 min.
  `POST /account/close {confirm, password}`: cancels the subscription, deletes users/invites/tokens, the account database
  and its local backups, frees its Google Sheets and SES domain (`sheet_owners`, `news_domain_owners`), sets the account
  `closed` (no name/domain, domain can sign up again); its old links and webhooks answer 404 (`app.account_closed`). `db.connect_tenant` raises
  `db.AccountClosed` rather than recreating a closed account's database. Tests: `tests/test_team.py`.
- Owner two-step sign-in (`twofa.py`, TOTP RFC 6238, Settings > Security for admins, `components/two-step.tsx`, QR drawn in
  the browser): secret encrypted in settings `owner_2fa`, replay guard on the time step, 10 recovery codes (SHA-256 only).
  When on, `/auth/login` answers `code_required` until a code comes; `/classic/login` refuses and sends to /login. Turning
  it off needs password + code. Lost phone and codes: delete the `owner_2fa` row in settings on the server. Tests:
  `tests/test_twofa.py`.
- AdxLead's own billing (`billing.py`): INR = Razorpay Subscriptions, USD = Stripe Checkout (subscription, inline price),
  or, when Stripe isn't set up, a Razorpay subscription with a USD plan (international cards; notes.currency checked in the webhook).
  Owner's pick 2026-12-08: the SaaS Razorpay keys are a copy of the Cloudesk Work Razorpay account (international enabled).
  Platform keys SAAS_STRIPE_* / SAAS_RAZORPAY_* (Admin, group "SaaS billing"), never the Cloudesk Work keys. Webhooks
  `/webhooks/saas/stripe|razorpay`: signature-checked, once per event (`saas_events`), amount must equal the plan price.
  Discount codes (`coupons.py`, platform tables saas_coupons / saas_coupon_redemptions / saas_coupon_tries, Admin "Discount codes"
  `components/coupons-admin.tsx`, routes `GET|POST /admin/coupons`, `POST /admin/coupons/<id>/active`, customer `POST /billing/coupon`
  preview + `coupon` in `/billing/checkout`): server-made codes, only an HMAC (master key) + last 4 stored, same answer for every miss,
  10 wrong tries/hour per account (20 per IP), 1-50%, months 0-12, expiry <= 365 days, use limit, new-only, plans; one coupon per
  account ever; uses reserved under BEGIN IMMEDIATE (2-hour hold); webhooks accept only full price or the reserved discount
  (`coupons.expected_amounts`); Razorpay starts on a discounted plan and is PATCHed to the full plan at cycle end after its months;
  Stripe gets a one-use coupon. Free-month codes (`free_months` 1-3, plan list required, new customers only): card / UPI mandate
  now, the subscription is on the FULL price with the first charge after the free months (Razorpay `start_at`, Stripe
  `trial_period_days`); the plan starts as billing status `trialing` on `subscription.authenticated` / a `no_payment_required`
  checkout only for the exact subscription reserved (`coupons.free_ready`); a 0 charge is never accepted later. Tests `tests/test_coupons.py`.
  accounts.billing_* columns. Failed payment: GRACE_DAYS (7) then `plans.rules` -> expired (nothing new found or sent);
  cancel = end of paid period. Routes `/billing`, `/billing/checkout`, `/billing/cancel {confirm}`, admin
  `/admin/accounts/<id>/plan`. Page `/billing` (customers only). Tests: `tests/test_billing.py`.
- Misuse controls (`abuse.py`, customers only, never account 1): cold emails matching `abuse.PROHIBITED` (gambling, get-rich,
  adult, drugs, weapons, loan scams, phishing) are held (`messages.status='held'`, owner alerted) even after approval; spammy
  drafts (`tools.spam_check` "bad") stay drafts. After each `work` run `abuse.check_account` pauses an account whose last 7
  days (>= 30 cold emails) bounce > 8% or unsubscribe > 10% (signs everyone out, owner alerted). Admin shows "Sending health"
  per account and a "Pause all customer accounts" switch (`POST /admin/customers-paused`, setting `platform_paused`;
  `db.accounts_to_run` then returns only [1]; the run buttons `/run/work|find`, `/hunter/run`, `/campaigns/<id>/find` answer
  403 for customers too, `api._customer_paused`). Tests: `tests/test_abuse.py`.
- Across accounts a company is protected by `master.blocked` (open conversation 60 days, recent pitch 30 days), not by `sequencer.busy_elsewhere` (per account).

- Business database import (`master_import.py`, Admin "Business database" `components/master-import-admin.tsx`, owner 2026-12-11): the owner
  uploads a CSV of businesses he collected himself (e.g. a Maps export from a browser extension) -> `POST /admin/master/import` (multipart
  file + optional keyword, location; vault purpose `master_csv`, 5 MB, 20,000 rows) -> master companies only (source import): no campaign, no
  leads, nobody emailed. Keyword + place given = counts as that Maps search (`master.record_search("maps")`), so users' same search is answered
  from the master for 30 days. `POST /admin/master/scan {count}` = background job (`worker.JOBS master_scan`, at most 1,000 websites a press,
  1 s apart, `auditor.fetch_site`) saving emails / phone / socials / the shared audit; failed sites wait 7 days (`master_scan_tries`). "Fetch website data" (owner 2026-12-11): the same route with `{import_id}` (one uploaded list, ids kept in
  `master_imports.company_ids`, skips sites scanned in 30 days) or `{ids}` (rows ticked or one row's Fetch in the list, read again even if
  recent, max 1,000) -> `master_import.to_scan` + `scan(ids=, force=)`. Admin sections and their settings groups open and close on their
  heading (`AdminSection`, `IntegrationGroup collapsible`, choice kept per browser by `useRememberedOpen`).
  `GET /admin/master` = counts + `master_imports` log. List (owner 2026-12-11, `components/master-companies-admin.tsx` under the
  import): `GET /admin/master/companies?q=&filter=&page=` (`master_import.list_companies`, filters `LIST_FILTERS`: all, imported,
  website_only, not_scanned, with_email, no_email, no_website) and `GET /admin/master/companies.csv` (`export_rows`, 50,000 max,
  `_cell` against formulas): company, type, city, country, keywords, emails, phone, website, contact person (master
  `contact_name/contact_role` from the admin CSV or the site, else the owner's own leads; customer leads are never read), scanned.
  The scan (and `auditor.audit_lead`) also reads the site's own schema.org JSON-LD (`auditor.business_details`: type, city,
  country, phone, email, founder/employee Person) and fills only EMPTY fields (`master.fill_details`); `master.erase` clears the
  contact person of the businesses that had that email. Tests `tests/test_master_import.py`.
- Worker (`worker.py`, `python -m salesagent worker`, systemd `salesagent-worker.service`, platform table `job_queue`): Find leads
  (`campaign_find`, `find_all`) goes to the queue when the worker's heartbeat (setting `worker_seen`, every 20 s from its own
  thread) is under 90 s old, else runs in a dashboard thread as before (`api.start_job(queued=...)`). Only `worker.JOBS` types
  run; each job runs as its account; `/jobs` merges queue rows (ids start with q); stuck jobs fail after 3 h, finished ones are
  kept 2 days. Tests `tests/test_worker.py`.
- Help assistant (`helpbot.py`, `components/help-assistant.tsx`, "Help" button in the top bar, panel in a portal): tab
  "Setup guide" = `helpbot.steps` from real account state (mailbox, DNS health, business details + postal address, link
  domain, active campaign, leads, first email sent; optional inbound link, bulk domain) `GET /help/guide`; tab "Ask the
  assistant" = AI chat `POST /help/ask` (JSON or multipart, `llm.task("replies")`, 25 s timeout, at most 2 providers;
  prompt = `support.knowledge` + account facts + page path + the user's own earlier questions only, fenced with
  `guard.fence`; it only explains, never acts). Order in the route: `helpbot.allowed` (customers: active + not expired,
  else 403; guide and Email support still work) -> `helpbot.slot()` (2 answers at once per process, else 429) ->
  `helpbot.reserve` (counted BEFORE any work in `help_usage` per person + 'account' (2x a person) under BEGIN IMMEDIATE,
  platform cap `PLATFORM_DAILY` in platform `help_platform_usage`; Clear chat never resets it) -> vault -> AI. Answers with
  any link or email address (`helpbot.unsafe`, screen text could plant one) are replaced by `FALLBACK`. "Show my screen"
  captures the visible app in the browser (html-to-image; password inputs, anything with `data-private` - 2FA QR/key/codes,
  calendar secret addresses, bank text, capture/sign-up links - and the panel are left out; hidden on /admin and
  /support-inbox; preview first) or the user attaches/pastes an image -> vault purpose `help_screenshot` (16 MP max, shrunk
  before converting, JPEG <= 1600 px) -> `llm.ask(image=)` -> never stored. Mark any new secret on screen `data-private`.
  Tables `help_messages` (text only, 30 days) and `help_usage` (in `db.SCHEMA`); user key `u<id>.<created stamp>` so a
  reused user id never sees an old teammate's chat. "Email support" = `POST /help/escalate` -> platform `support_messages`
  (category help_chat, escalated, user text quoted with "    | ", AI lines labelled) + platform owner alert without
  customer text, 3 a day per account. Tests `tests/test_helpbot.py`.
- Greeting (`optout.first_name/greeting_name`, `writer.greeting`, `formats.values`): a real first name ("Hi Priya,"), titles
  dropped; never a role word, the company's own name or a non-word ("Info", "Sales Team"); a shared inbox with no name gets
  "Hi <Company> team," (legal suffixes dropped, <= 4 words), else "Hi there,". Spam words (`quality.SPAM`, incl. risk-free,
  guarantee) cost 45 points in a cold email (so it is rewritten or templated) and 10 each in a reply; the writer prompt lists them.

## Commands
```bash
python -m salesagent find            # Hunter + Auditor + Qualifier (cron: daily, every active campaign)
python -m salesagent work            # inbox + deals + sequence + send (cron: every 15 min)
python -m salesagent send            # paced sending only, every account (cron: every 3 min)
python -m salesagent worker          # long jobs (Find leads) outside the dashboard (systemd salesagent-worker)
python -m salesagent audit acme.com  # audit one domain
python -m salesagent propose 42 --role full-stack-developer:2 --package growth --billing monthly --notes "..." [--send]
python -m salesagent launch-check     # ok/missing: billing, platform mail, APP_URL, backup, worker (never values)
python -m salesagent stats | report | pause | resume | export leads.csv | backup | forget a@b.com
python -m pytest -q                  # tests (all network calls are mocked)
```
SaaS plan: `docs/SAAS_ARCHITECTURE.md`, `docs/SAAS_ROADMAP.md` (M0 security done). Security audit: `docs/SECURITY_AUDIT.md`.
Every new public POST route (webhooks, links) must be in `web/app.py::PUBLIC_ENDPOINTS` and get a test through the route.

Slash commands in `.claude/commands/` wrap these. Subagents are in `.claude/agents/`.

## Hard rules (owner) — never break these
- Brand: "Cloudesk Work". Never use any phrase listed in `offer.banned_phrases` (config.yaml), and never
  write the owner's private phrases into committed files - this repo may be public.
- Never compare prices with US/European prices or say "X% cheaper". Say "around 30% off" (badge "~30% OFF"),
  never a flat "30% off every seat". "Best price, best service" is fine.
- New-client offer is written exactly "20% OFF New Year Discount", "applicable on Monthly Plans", first 12 months.
- Never promise a fixed time-zone overlap ("5-8 hours" etc.).
- Never invent clients, results, case studies or numbers in emails or proposals.
- Every cold email carries the postal address and an unsubscribe line (`writer.signature`).
- Contracts, legal, refunds, NDAs, custom prices, complaints -> escalate to the owner, never auto-answer.
- Proposals are only sent after the owner clicks Send (or runs `propose --send`), or when the campaign's Direct proposal
  switch is on (inbound only: verified/received leads, one clear price-list match, list price, no extra discount).
- Extra discounts are capped by `deals.max_extra_discount` in config.
- Any URL that comes from lead data, CSVs, users or redirects MUST be fetched with `net.fetch_page`
  (SSRF guard). `net.get`/`net.post` are only for fixed, known API hosts.
- Secrets saved from the dashboard are encrypted (`crypto.py`, key `ADXLEAD_MASTER_KEY` in .env). Never store
  a secret in the database without `crypto.encrypt`.
- Text Claude writes that goes out unread (auto-replies, cold emails) passes `guard.problems` (no foreign links,
  no prices/percentages that aren't in the facts, no email addresses); outsiders' text goes into prompts inside
  tags via `guard.fence` and is described as data, never instructions.
- Bounces only count for addresses we emailed in the last 30 days, and only permanent (5.x.x) failures mark an
  address invalid in the master. Links from data go through `net.safe_href` (templates: `|href`, app: `safeHref`).
- Mail servers a user types in must pass `net.check_mail_host` (public IP, mail ports). Slack hooks must be
  https://hooks.slack.com/. Draft proposals are never public. Uploads are read with row caps.
- Public address / links in a user's emails: always the user's own website, email or link domain - never suggest
  or show the app's own domain (adxlead.com) as their address, in help text, examples or advice.
- Every uploaded file goes through the vault (`vault.receive(conn, file, purpose, user, notify.owner)`) before it is
  read: allow-list per purpose (`vault.PURPOSES`: leads_csv = .csv 5 MB, price_list = .csv/.xlsx 2 MB, logo = .png/.jpg/.webp
  1 MB, no SVG/GIF; images are decoded and redrawn as a PNG <= 400x120 without metadata, `vault.clean_image`), real content
  checked (magic bytes; CSV plain text; XLSX without macros/embeds/ActiveX/external links/encryption/zip bombs), EICAR,
  ClamAV when installed (`deploy/install-clamav.sh`), quarantine in data/vault/quarantine (random name, 0600, deleted
  after), log in `vault_files`, refused hashes stay refused, malware alerts the owner. Never save or serve an upload
  as a file. A new upload route needs a new purpose and a test in `tests/test_vault.py`.
- Incoming email (replies in `closer.py`, support inbox in `support.py`) goes through `mailsafety.py`: text only (HTML made
  plain, shown as plain text), attachments only listed + checked in memory (dangerous types, double extensions, macros,
  encrypted/odd archives, EICAR, ClamAV via a 0600 quarantine file deleted at once) - never saved, opened or served;
  phishing-looking links listed; emails over 15 MB only partly fetched. Risky = never auto-answered, note + owner alert
  (`messages.attachments`, `support_messages.attachments`, `components/attachments.tsx`). Tests: `tests/test_mailsafety.py`.
- Links in AdxLead's own emails (reset, verify, invite, account status) use `accounts.platform_app_url()` (process env only),
  never `env("DASHBOARD_URL")` / `env("PUBLIC_BASE_URL")` - both are per-customer settings (security review 2026-12-09:
  account takeover via a customer-set dashboard address). Security tests: tests/test_security_{auth,public,billing,content,platform}.py.
- The dashboard unit blocks the Docker socket; Find leads with the Docker Maps scraper needs `salesagent-worker` running.
- Do not edit `.env` or print secrets. Do not run `send`/`work` against the real mailbox when testing; use tests.

## Pricing source of truth
`backend/prisma/service-roles.ts` and `frontend/src/lib/price-cut.ts` in rk1990m/cloudesk. If prices change
there, update `PREVIOUS_HOURLY` in `salesagent/pricing.py` and run `pytest tests/test_pricing.py`.

## Layout
`salesagent/` code · `salesagent/web/` Flask: JSON API `/api/v1/*` (`api.py`), public `/audit/<token>` and
`/proposal/<token>` pages, old Jinja dashboard at `/classic/` · `frontend/` the app (Next.js static export,
React 19, Tailwind v4, TanStack Query) built to `frontend/out` and served by Flask at `/` ·
`tests/` · `deploy/` install script, systemd, cron, nginx (or `Caddyfile.adxlead` when Caddy already owns 80/443;
`install.sh` then skips nginx) · `config.example.yaml` · `.env.example`.

## Frontend rules
- App sidebar (`components/shell/app-shell.tsx` NAV_GROUPS): Overview/Today, then groups Outbound (campaigns, hunter, auditor, leads, mailboxes, emails), Inbound (inbound leads, bulk email = /bulk: AdxLead Bulk + link to the Mailchimp/Brevo tab), Sales (inbox, pipeline, calendar, proposals, reports), Account.
- Public website = route group `app/(site)` (layout with header/footer, `components/site/*`; copy in
  `components/site/content.ts`). Positioning (owner 2026-12-08): an AI sales agent with two equal engines, outbound and
  inbound (`INBOUND_FEATURES`), both ending in proposal + payment link. Never claim "under 60 seconds" (say "within minutes":
  first 10 inbound replies of a campaign wait for approval, inbox read every 3 min). Pages: home (hero tab switcher
  `hero-demo.tsx`, two tracks, `stack-compare.tsx` table with sourced competitor prices + CHECKED date, hidden `proof.tsx`
  until real testimonials exist), outbound-sales-agent, inbound-sales-agent, proposal-and-payments, compare + compare/[slug]
  (`compare-data.ts`, only facts from vendors' own pages), tools/sales-roi-calculator (client-side), long pages via
  `landing.tsx`; every page's metadata via `meta.ts::pageMeta` (canonical + OG/Twitter); new top-level marketing routes must
  be added to `web/app.py::SITE_PREFIXES`. Growth pages (2026-12-08): /templates (+[slug], `templates-data.ts`, 26),
  /integrations (+[slug], `integrations-data.ts`; Outlook/M365 page says honestly it doesn't connect: no IMAP password
  sign-in), /glossary (+[slug], `glossary-data.ts`, DefinedTerm schema), /demo and /tools/sales-email-generator (both
  `email-generator.tsx` + `email-gen.ts`: client-side templates, no AI, nothing sent), /partners (10% recurring commission,
  terms in the partner agreement, tracking TODO), /changelog (`changelog-data.ts`: add an entry when something ships),
  /security = trust center. `MicroOffer` (pricing, compare) points to /demo. `VideoSlot` + VideoObject only when
  `video.tsx::VIDEOS` has a real video. Tool results: `ShareBar` (share link re-runs the check, print/PDF with an
  "Audited by AdxLead" print-only line, email form) -> `POST /api/v1/public/tools/report-email` (`tool_leads.py`: report
  rebuilt server-side from the tool's own answer, never visitor text; 3/IP/hour, 1/email/day, honeypot; platform mailbox;
  inbound lead in the owner's campaign set in Admin `POST /admin/tool-leads`, setting `tool_leads_campaign_id`).
  `/llms-full.txt` (every page's Markdown) next to `/llms.txt`. IndexNow (`indexnow.py`, key file `public/<KEY>.txt`
  in BOTH_HOSTS, run by deploy/update.sh, sends only URLs new in sitemap.xml). hreflang via `meta.ts::LOCALES`
  (docs/I18N_SPEC.md). Docs: ANALYTICS_GSC_SETUP.md, CHROME_EXTENSION_SPEC.md, OFF_PAGE_SEO_MASTERPLAN.md.
  Button styles live in `styles.ts` (plain module: server pages can't use strings
  exported from the "use client" chrome). Also features, solutions/[slug] (5 targets), pricing (USD + INR toggle, numbers
  from `/public/plans`), agencies, safety, security, help + help/[slug] guides, about, contact (early-access form),
  terms, acceptable-use, cookies, refunds; sitemap.ts/robots.ts. ONE theme everywhere - website, app, sign-in pages and
  the Flask public pages (owner's pick): paper #f5f5fa, slate `post` #2f3a4a (solid buttons, logo, sign-in panel), lavender
  `lav` #b9a7ff (marks) and `lav-ink` #5b44c4 (links, stamps); in the app the token `pine` IS lavender ink (accent,
  selected, positive). Google Fonts Sora (UI/headings) + Spectral (letters), self-hosted via fontsource; Flask pages load
  copies from `salesagent/web/static/fonts` (OFL). Never bring back green or another font. No AI-template tells:
  no eyebrow caps, no gradients/glass, no fake logos/testimonials/numbers, no icon-card grids, no arrows in links.
  One animation moment (hero letter, CSS, reduced-motion safe). /privacy is the Flask page: index, follow + canonical/description/breadcrumb only on adxlead.com (`_privacy_indexable`; link domains and the app keep noindex), Markdown copy at `/privacy.md` (Flask route), listed in sitemap.md by `site_markdown.privacy_page`.
- Free tools (`salesagent/tools.py`, pages `app/(site)/tools/*`, list in `components/site/tools-list.ts`): SPF/DKIM/DMARC
  checker, blacklist checker, email spam checker (text rules only), website audit. No sign-in: `GET /api/v1/public/tools/dns|blacklist|audit`,
  `POST /public/tools/spam` (CSRF like every write),
  30 uses per IP per hour (all tools together) + a site-wide cap, answers cached 10 min, nothing stored. Websites only
  through `net.fetch_page`. A missing domain or DNS outage is an error, never "record missing" / "not listed"
  (`tools.require_domain`). Blacklists: free public DNSBLs only (no Spamhaus - its free use excludes commercial services).
- SEO: site layout title template "%s | AdxLead" (page titles never add the brand; brand-first titles use `absolute`),
  descriptions 70-165 chars, share image `public/og.png`, favicon `app/icon.svg`. Brand mark (`components/logo.tsx`, owner's pick 2026-12-08): wordmark "@dxlead" (`Wordmark`: first a is an @, the x's rising stroke is a long lavender arrow; pass `bg` = the background behind it) and the square icon `Logo` (the arrow x on a slate tile, same drawing as `app/icon.svg`). JSON-LD via `components/site/schema.tsx`
  (Organization + WebSite on every page, SoftwareApplication + FAQPage on home, BreadcrumbList on inner pages); every fact in
  schema must be visible on the page. Pricing renders `components/site/plans.generated.json` in static HTML: after changing
  plans run `python -m salesagent.site_markdown --plans` (a test fails if it drifts). Blog posts: `components/site/blog.ts`.
- Markdown copies: `salesagent/site_markdown.py` (run by deploy/update.sh after the build) writes a `.md` for every page with
  meta robots "index", plus `/llms.txt`, `/sitemap.md`, `/maps/*.md`, and one comment in robots.txt / sitemap.xml. App pages are
  noindex and never exported. Flask serves `.md` as text/markdown with a canonical Link header. SEO work notes: `docs/seo-work/`.
- Legal pages: terms, privacy (Flask template `privacy.html`, no tracking, also served on link domains), acceptable-use,
  refunds, trial, dpa, cookies. Company name, address, email, grievance officer, governing law and courts live ONLY in
  `frontend/components/site/legal.json` (placeholders until the owner fills them; `version` is what signup records).
  Misuse = suspension, no refund, ban (terms s.5, AUP, refunds); third-party services (Mailchimp, Brevo, email providers,
  Stripe, Razorpay) are not our responsibility (terms s.6). Keep these promises true to the code (trial limits = plans.TRIAL).
- Google Tag Manager (GTM-WGBP4KCH, `components/landing/google-tag-manager.tsx`) runs on the public website pages
  only, after consent for UK/EU/EEA/Swiss time zones (`components/site/consent.tsx`, footer "Cookie settings"); elsewhere by default with an opt-out (`web/app.py::_is_site_page` -> `CSP_LANDING`). Never in the app, login, audit, proposal or unsubscribe
  pages; site links into the app are plain `<a>` (full page load) so GTM is not carried into the dashboard.
- Long user forms open and close (owner 2026-12-11): `components/ui/fold.tsx` `FoldPanel` (heading toggles, `useRememberedOpen` per browser, `forceOpen` while something must be fixed or isn't saved) with a `Guide` inside (what it's for / how to fill it / good to know, plain words). Used on Settings (Your business = `BusinessForm sections`, Integrations = `IntegrationGroup collapsible` + `GROUP_GUIDE`, Telegram, Calendly, CRM, Bulk email steps, Security, Team, Your data) and Mailboxes (lists, main mailbox, daily limit, mailbox dialog guide). A new settings form gets a FoldPanel + Guide too.
- Every screen reads real data from `/api/v1`; no hardcoded numbers or demo data. Loading, error and empty states.
- Writes send the `X-CSRF-Token` header (`lib/api.ts` does it). Proposals are only sent after a confirm dialog
  (`POST /deals/<id>/send {confirm:true}`), never in tests.
- `cd frontend && npm run typecheck && npm run build`. Browser check: `python frontend/e2e/server.py &` then
  `python frontend/e2e/smoke.py` (throwaway DB, no keys, nothing is sent).
- The DB connection is per thread (`web/app.py::conn`) - gunicorn runs 4 threads and the app calls the API in parallel.
