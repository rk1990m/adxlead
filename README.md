# Cloudesk Work Sales Agent

An AI sales team that runs by itself, from finding a lead to collecting the first payment.

```
 Find ──► Audit ──► Qualify ──► Email 1 ──► Follow-ups ──► Reply ──► Meeting ──► Proposal ──► Paid ✅
Hunter   Auditor  Qualifier   (day 0)    (day 3, 7, 14)  Closer   (Calendly)  Deal agent  (Razorpay)
```

## The 8 agents

| # | Agent | What it does by itself |
|---|---|---|
| 1 | **Hunter** | Finds companies every morning: local businesses on Google Maps, companies hiring developers on LinkedIn / Indeed / Glassdoor / ZipRecruiter, HN "Who is hiring", Remotive, RemoteOK, newly funded startups, unhappy agency clients (Clutch/G2 CSV). |
| 2 | **Auditor** | Checks each website (mobile, speed, HTTPS, SEO basics, outdated design…), finds a contact email, drops emails whose domain can't receive mail, scores the lead and makes a **free audit report page** for it. |
| 3 | **Qualifier** | Skips bad fits (recruiters, no email, low score; Claude checks the rest against your ideal customer) and finds the owner/founder's name. |
| 4 | **Writer** | Writes every email with Claude, personal to that company: email 1 links their free audit report; then two follow-ups, a polite breakup, and a check-in 90 days later. |
| 5 | **Sender** | Sends on autopilot at 9:00–11:30 AM in the **prospect's time zone**, weekdays only, with a warm-up that starts at 10/day and grows to your daily limit. |
| 6 | **Closer** | Reads your inbox every 15 minutes. Interested → replies with your Calendly link. Questions → answers from known facts. "Not now" → checks back in 90 days. Unsubscribe → never emailed again. Bounces → removed. Calendly booking → meeting booked + alert to you. **Anything sensitive (contracts, NDAs, refunds, custom prices, complaints) or unclear waits for you.** |
| 7 | **Deal agent** | After your call, you add notes. It writes the proposal with the real Cloudesk Work prices and **every discount spelled out** (previous price, ~30% OFF, 20% OFF New Year Discount on monthly plans, team discount, partner code, any extra discount you allow), creates a **Razorpay payment link**, follows up on day 2 and 5, and marks the deal **won** when paid. |
| 8 | **Reporter** | Emails you a daily summary: leads found, emails sent, replies, meetings, proposals, revenue. |

**Your job:** take the sales calls, answer the few replies the agent escalates, and click **Send** on proposals.

### Security
- Prospect websites are fetched through an SSRF guard: internal/private addresses (including AWS metadata) can never be reached.
- Keys saved on the Settings page are encrypted with `ADXLEAD_MASTER_KEY` (created in `.env` by the install/update script). **Back up `.env`**; without it saved keys must be re-entered.
- Login locks for 15 minutes after 5 wrong passwords; sessions expire after 12 hours; changing the password logs out other browsers.

### Safety switches
- **Pause autopilot** button in the dashboard (or `python -m salesagent pause`). Nothing is sent while paused.
- `autopilot: false` in `config.yaml` makes every email wait for your approval.
- Daily sending cap + warm-up, unsubscribe list, MX check, banned phrases you set in config.yaml (e.g. US price comparisons).
- Proposals are never sent without your click. Extra discounts are capped (`deals.max_extra_discount`).

### Pricing
`salesagent/pricing.py` mirrors Cloudesk Work's live pricing from the Cloudesk Work codebase (Nov 2026): $25–$75/hour by role,
Starter / Growth / Dedicated packages (10/20/40 h per week or 40/80/160 h per month), 20% OFF New Year Discount
(monthly plans, first 12 months), 10% off for 3+ seats, 20% for 5+, 10% partner code on the first payment.
If prices change on the website, update `PREVIOUS_HOURLY` there and run `pytest tests/test_pricing.py`.

## Free tools inside
| Tool | Used for | Licence |
|---|---|---|
| [gosom/google-maps-scraper](https://github.com/gosom/google-maps-scraper) | Google Maps businesses + emails, no API key | MIT |
| [JobSpy](https://github.com/speedyapply/JobSpy) | LinkedIn, Indeed, Glassdoor, ZipRecruiter jobs, no login | MIT |
| OpenStreetMap | Backup source for local businesses | ODbL |

Paid only by usage: your Claude API key (a few dollars a month on Haiku). Razorpay charges its normal fee per payment.

## Install on the VPS (Ubuntu 22.04+)
```bash
git clone https://github.com/rk1990m/adxlead.git && cd adxlead
sudo bash deploy/install.sh      # prints the first dashboard password at the end
```
Then open the dashboard -> **Settings** and fill in everything there (Claude key, mailbox, Razorpay, alerts,
Calendly link, postal address, niches, cities...). Each key has a **Test** button. No file editing needed.

**Update later:** `cd ~/adxlead && git pull && sudo bash deploy/update.sh`
HTTPS for the dashboard and the public audit/proposal pages (point `adxlead.com` at the VPS first):
```bash
sudo cp deploy/nginx.conf /etc/nginx/sites-available/adxlead
sudo ln -sf /etc/nginx/sites-available/adxlead /etc/nginx/sites-enabled/adxlead
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d adxlead.com -d www.adxlead.com
```
**Start the agent** (only after .env and config are filled in):
```bash
sudo -u salesagent crontab /opt/cloudesk-sales-agent/deploy/crontab.txt
```

### What the Settings page asks for (can also be set in `.env`)
- `ANTHROPIC_API_KEY`: Claude, used by every agent. Without it simple templates are used.
- `SMTP_*`, `IMAP_*`, `FROM_EMAIL`: the mailbox that sends and receives. **Use a separate domain** (e.g. `trycloudeskwork.com`)
  with SPF, DKIM and DMARC, so cold email can never hurt `cloudesk.work`. Google Workspace needs an App Password.
- `OWNER_EMAIL` (+ optional `SLACK_WEBHOOK_URL`): where alerts and the daily report go.
- `PUBLIC_BASE_URL`: e.g. `https://adxlead.com`. Audit reports and proposals are shared from here.
- `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET`: the **same keys Cloudesk Work already uses** (copy them from Cloudesk Work
  admin settings; never regenerate them, that would break the website checkout). Without keys,
  proposals link to `deals.checkout_url` (cloudesk.work/pricing) instead.
- `DASHBOARD_PASSWORD`: login stays blocked until you change it from `change-me`.

### Calendly
Put your Calendly link in `offer.booking_link`. Calendly's "New Event" emails must arrive in the same mailbox
(or forward them there); the Closer reads them and marks the lead **meeting booked**.

## Use it from Claude Code
Open the folder in Claude Code. `CLAUDE.md` explains the system, and these commands are ready:

| Command | Does |
|---|---|
| `/hunt [source]` | Find + audit + qualify leads now |
| `/audit acme.com` | Audit one site, explain it, give the report link |
| `/pipeline` | Where every lead stands, what needs you |
| `/replies` | Go through escalated replies with suggested answers |
| `/close-deal Acme notes…` | Proposal + payment link from your call notes (asks before sending) |
| `/report` | Daily report + 3 recommendations |
| `/pause` / `/pause resume` | Stop / restart all sending |

Subagents in `.claude/agents/`: lead-hunter, website-auditor, sales-closer, deal-closer, pipeline-analyst.

## Command line
```bash
python -m salesagent find      # agents 1-3
python -m salesagent work      # agents 5-7 (inbox, payments, sequence, sending)
python -m salesagent audit acme.com
python -m salesagent propose 42 --role full-stack-developer:2 --package growth --billing monthly --notes "..." --send
python -m salesagent stats | report | pause | resume | export leads.csv
```

## Good to know
- LinkedIn blocks one IP after ~10 pages, so job searches stay small and run once a day. "429" in `data/cron.log` = wait a few hours.
- The Google Maps scraper uses a headless browser. On a server shared with other apps (like the Cloudesk Work server) set `concurrency: 1`.
- The dashboard listens on 127.0.0.1:43140 (nginx in front), so it does not clash with other apps on the server.
- UK (PECR): cold email to company addresses is fine; skip sole traders' personal emails. US (CAN-SPAM): the
  address + unsubscribe line are added to every cold email automatically.
- When a client pays, you get a "WON" alert. Activate them in Cloudesk Work admin and assign a PM within 24 hours.

## The app
The dashboard at `https://adxlead.com` is a Next.js app in `frontend/` (Overview, Today, Lead Hunter, Website
Auditor, Leads, Email Campaigns, Inbox, Sales Pipeline, Proposals, Reports, Settings). `deploy/update.sh` builds it
on the server with a throwaway `node:22` Docker container, so Node does not need to be installed. The old dashboard
is still at `/classic/`.

```bash
cd frontend && npm ci && npm run dev        # local dev (proxy the API yourself) or:
npm run build                               # static export to frontend/out, served by Flask
python frontend/e2e/server.py & python frontend/e2e/smoke.py   # browser smoke test on fake data
```

## Tests
```bash
venv/bin/python -m pytest -q     # 49 tests, no network needed
```
