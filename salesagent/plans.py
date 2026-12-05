"""SaaS plans: what each plan includes, and the checks that keep an account inside it.

How the limits were set (Dec 2026, see docs/PLANS.md):
- AI is cheap per lead: one contacted lead uses ~13k input + ~2.3k output tokens (qualify, 4 emails, a second-AI
  check of each, the odd reply). That is about $0.003 on Claude Haiku 5.5, $0.02 on GPT-5.4 mini and $0.04 on
  Gemini 3.5 Flash.
- The real limit is safe sending: about 30 new cold emails per mailbox per working day, so ~500 new leads per
  mailbox per month. Leads per month follow the number of mailboxes.

"Contacted lead" = a lead that got its first email this month. Finding, checking and skipping leads is not
counted. The owner account (id 1) has no limits. Prices can be changed in config `saas.plans`.
"""
from datetime import datetime, timezone

UNLIMITED = None

PLANS = [
    {"id": "starter", "name": "Starter", "price_usd": 49, "for": "One person finding their first clients",
     "limits": {"business_profiles": 1, "campaigns": 1, "mailboxes": 1, "contacted_per_month": 500},
     "features": ["500 new leads contacted a month", "1 campaign, 1 sending mailbox",
                  "AI builds your playbook from your website", "Leads checked, emails written and checked by AI",
                  "Replies sorted, booking link sent", "Proposals with your prices"]},
    {"id": "growth", "name": "Growth", "price_usd": 149, "for": "A small team that wants a steady pipeline", "featured": True,
     "limits": {"business_profiles": 1, "campaigns": 3, "mailboxes": 3, "contacted_per_month": 1500},
     "features": ["1,500 new leads contacted a month", "3 campaigns, 3 sending mailboxes",
                  "Learns from your customer list", "Gets better from your replies (A/B tests)",
                  "Payment links and subscriptions (Stripe, Razorpay)", "Everything in Starter"]},
    {"id": "agency", "name": "Agency", "price_usd": 399, "for": "Agencies finding clients for several businesses",
     "limits": {"business_profiles": 10, "campaigns": 20, "mailboxes": 10, "contacted_per_month": 5000},
     "features": ["5,000 new leads contacted a month", "Up to 10 businesses (one per client), 20 campaigns",
                  "10 sending mailboxes", "Team members", "Reports under your own name", "Everything in Growth"]},
]
OWNER = {"id": "owner", "name": "Owner", "price_usd": 0, "for": "", "features": [],
         "limits": {"business_profiles": UNLIMITED, "campaigns": UNLIMITED, "mailboxes": UNLIMITED, "contacted_per_month": UNLIMITED}}
LABELS = {"business_profiles": "businesses", "campaigns": "campaigns", "mailboxes": "mailboxes",
          "contacted_per_month": "new leads contacted this month"}


class LimitReached(Exception):
    def __init__(self, what, limit, plan):
        self.what, self.limit, self.plan = what, limit, plan
        super().__init__(f"Your {plan['name']} plan includes {limit:,} {LABELS[what]}. Upgrade to add more.")


def all_plans(cfg=None):
    custom = ((cfg or {}).get("saas") or {}).get("plans")
    if not custom:
        return PLANS
    by_id = {p["id"]: p for p in PLANS}
    return [{**by_id.get(str(p.get("id")), {}), **p} for p in custom]


def for_account(conn, account_id=1, cfg=None):
    row = conn.execute("SELECT plan FROM accounts WHERE id=?", (account_id,)).fetchone()
    plan_id = row["plan"] if row else ("owner" if account_id == 1 else "starter")
    if plan_id == "owner":
        return OWNER
    return next((p for p in all_plans(cfg) if p["id"] == plan_id), PLANS[0])


def _month_start():
    n = datetime.now(timezone.utc)
    return n.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()


def usage(conn, account_id=1):
    camps = [r["id"] for r in conn.execute("SELECT id FROM campaigns WHERE account_id=?", (account_id,))]
    q = ",".join("?" * len(camps)) or "NULL"
    contacted = conn.execute(f"SELECT COUNT(DISTINCT m.lead_id) FROM messages m JOIN leads l ON l.id=m.lead_id "
                             f"WHERE l.campaign_id IN ({q}) AND m.kind='first' AND m.status IN ('approved','sent') "
                             f"AND m.created_at>=?", (*camps, _month_start())).fetchone()[0]
    profiles = conn.execute("SELECT COUNT(*) FROM business_profiles WHERE account_id=?", (account_id,)).fetchone()[0]
    return {"campaigns": len(camps), "mailboxes": conn.execute("SELECT COUNT(*) FROM mailboxes").fetchone()[0],
            "contacted_per_month": contacted, "business_profiles": profiles}


def check(conn, what, account_id=1, adding=1, cfg=None):
    """Raise LimitReached if adding `adding` more of `what` goes over the plan."""
    plan = for_account(conn, account_id, cfg)
    limit = plan["limits"].get(what)
    if limit is UNLIMITED:
        return
    if usage(conn, account_id)[what] + adding > limit:
        raise LimitReached(what, limit, plan)


def room(conn, what, account_id=1, cfg=None):
    """How many more are allowed (None = no limit)."""
    plan = for_account(conn, account_id, cfg)
    limit = plan["limits"].get(what)
    return None if limit is UNLIMITED else max(0, limit - usage(conn, account_id)[what])
