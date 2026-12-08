# Plans and what a lead costs (December 2026)

## What one contacted lead uses

A "contacted lead" got its first email. Per lead, roughly:

| Step | AI calls | Input tokens | Output tokens |
|---|---|---|---|
| Qualify (fit, decision maker) | 1 | 1,500 | 200 |
| Write 4 emails (+ ~20% rewrites) | ~4.8 | 7,200 | 1,450 |
| Second-AI quality check of each | ~4.8 | 4,300 | 580 |
| Replies (about 1 lead in 20) | ~0.1 | 200 | 30 |
| **Total** | **~11** | **~13,000** | **~2,300** |

Leads that are found and checked but not contacted only cost the qualify call.

## AI cost per contacted lead (list prices, December 2026)

| Model | Input / output per 1M tokens | Per lead | 500 leads | 1,500 leads | 5,000 leads |
|---|---|---|---|---|---|
| Claude Haiku 5.5 | $0.10 / $0.50 | ~$0.0024 | ~$1.20 | ~$3.60 | ~$12 |
| GPT-5.4 mini | $0.75 / $4.50 | ~$0.020 | ~$10 | ~$30 | ~$100 |
| Gemini 3.5 Flash | $1.50 / $9.00 | ~$0.040 | ~$20 | ~$60 | ~$200 |
| Claude writes + GPT-5.4 mini checks | mixed | ~$0.008 | ~$4 | ~$12 | ~$40 |

Prices change often; check the providers' pricing pages before changing plan prices.

Other costs: website checks and Google PageSpeed are free; the Google Maps scraper and job boards run on our
server (CPU, no per-lead fee); emails go through the customer's own mailbox. The server is a fixed monthly cost.

## Why the limits are what they are

AI is not the limit. Safe sending is: about 30 new cold emails per mailbox per working day, so about 500 new
leads per mailbox per month. More than that from one mailbox lands in spam. So leads per month follow mailboxes:

| | Starter $49 / ₹1,999 | Growth $149 / ₹5,999 | Agency $399 / ₹16,999 |
|---|---|---|---|
| New leads contacted a month | 500 | 1,500 | 5,000 |
| Inbound leads a month | 500 | 2,000 | 10,000 |
| Sending mailboxes | 3 | 6 | 50 (5 per business) |
| Campaigns | 1 | 3 | 20 |
| Businesses (profiles) | 1 | 1 | 10 |
| AI cost, outbound, at Claude prices | ~$1 | ~$4 | ~$12 |
| AI cost, inbound at the full limit (~$0.02 a lead: score + Sonnet reply) | ~$10 | ~$40 | ~$200 |

Owner's pick 2026-12-08: more mailboxes than the 500-a-month rule needs, so cold emails take turns across mailboxes
(fewer per mailbox a day, less spam risk), and an inbound allowance per plan. Over the inbound allowance a lead is
still saved but not answered automatically (`inbound.receive` -> over_limit), so the AI cost stays capped.

Limits live in `salesagent/plans.py` (`PLANS`); prices and texts can be changed in config `saas.plans`. The owner
account (id 1) has no limits. Checks: creating a campaign or a mailbox, and queuing a first email (monthly count).

Sources: Anthropic, OpenAI and Google pricing pages and price trackers, checked 5 December 2026.


## Trial (free, 14 days, not on the pricing page)

Shows the product without AI cost or abuse risk (`plans.TRIAL`, rules in `plans.rules`):

- Leads: up to 100, only from the master database (no new searches). Never the owner's leads, never a company any
  account is talking to right now (`hunter._trial_from_master`).
- Emails: the first 30 cold emails are written by AI and go out automatically; after that the plain template is used
  and every email waits for approval (`sequencer.queue_step`).
- Replies: sorted by rules, never answered automatically, no AI (`campaigns.with_plan`, `closer.analyse`).
- AI setup help: one "Draft with AI" in Who buys from you; website import and target suggestions are off.
- 1 campaign, 1 mailbox, up to 2 proposals, no bulk email.
- When it ends: nothing new is found or sent; replies still come in. Data is kept 30 days (`keep_days`) so an upgrade
  continues where they stopped. (Deleting expired trial data comes with SaaS accounts.)
- One trial per company / domain and a verified email: enforced at sign-up (SaaS accounts, next step).
