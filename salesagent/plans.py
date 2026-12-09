"""SaaS plans: what each plan includes, and the checks that keep an account inside it.

How the limits were set (Dec 2026, see docs/PLANS.md):
- AI is cheap per lead: one contacted lead uses ~13k input + ~2.3k output tokens (qualify, 4 emails, a second-AI
  check of each, the odd reply). That is about $0.003 on Claude Haiku 5.5, $0.02 on GPT-5.4 mini and $0.04 on
  Gemini 3.5 Flash.
- The real limit is safe sending: about 30 new cold emails per mailbox per working day, so ~500 new leads per
  mailbox per month. Leads per month follow the number of mailboxes.

"Contacted lead" = a lead that got its first email this month. Finding, checking and skipping leads is not
counted. The owner account (id 1) has no limits. Prices can be changed in config `saas.plans`.
Prices: USD for the world (Stripe), INR for India (Razorpay) - Dec 2026, owner.
"""
from datetime import datetime, timedelta, timezone

from . import db

UNLIMITED = None

PLANS = [
    {"id": "starter", "name": "Starter", "price_usd": 49, "price_inr": 1999, "for": "One person finding their first clients",
     "limits": {"business_profiles": 1, "campaigns": 1, "mailboxes": 3, "contacted_per_month": 500, "inbound_per_month": 500},
     "seats": 1, "bulk_per_month": 1000,
     "features": ["500 qualified leads emailed a month", "2 follow-ups each, free (up to 1,500 cold emails)", "500 genuine inbound leads a month", "Unlimited replies and proposals to your leads", "1 campaign, 3 sending mailboxes (emails rotate)",
                  "AI builds your playbook from your website", "Leads checked, emails written and checked by AI",
                  "Replies sorted, booking link sent", "Proposals with your prices and payment links", "1,000 newsletter emails a month"]},
    {"id": "growth", "name": "Growth", "price_usd": 149, "price_inr": 5999, "for": "A small team that wants a steady pipeline", "featured": True,
     "limits": {"business_profiles": 1, "campaigns": 3, "mailboxes": 6, "contacted_per_month": 1500, "inbound_per_month": 2000},
     "seats": 3, "bulk_per_month": 3000,
     "features": ["1,500 qualified leads emailed a month", "2 follow-ups each, free (up to 4,500 cold emails)", "2,000 genuine inbound leads a month", "Unlimited replies and proposals to your leads", "3 campaigns, 6 sending mailboxes (emails rotate)", "3 team members",
                  "Learns from your customer list", "Gets better from your replies (A/B tests)",
                  "Payment links and subscriptions (Stripe, Razorpay)", "3,000 newsletter emails a month", "Everything in Starter"]},
    {"id": "agency", "name": "Agency", "price_usd": 399, "price_inr": 16999, "for": "Agencies finding clients for several businesses",
     "limits": {"business_profiles": 10, "campaigns": 20, "mailboxes": 50, "contacted_per_month": 5000, "inbound_per_month": 10000},
     "seats": 10, "bulk_per_month": 10000,
     "features": ["5,000 qualified leads emailed a month", "2 follow-ups each, free (up to 15,000 cold emails)", "10,000 genuine inbound leads a month", "Unlimited replies and proposals to your leads", "Up to 10 businesses (one per client), 20 campaigns",
                  "5 sending mailboxes per business (up to 50)", "10 team members", "Reports under your own name", "10,000 newsletter emails a month", "Everything in Growth"]},
]
# Free trial: shows the product without AI costs or abuse risk. Only leads the master database already has (no
# new searches), never the owner's leads or companies another account is talking to. The first 30 cold emails are
# written by AI and go out automatically; after that emails use the plain template and each one waits for approval.
# Replies are never answered automatically. One AI campaign draft. Bulk email off. Not shown on the pricing page.
TRIAL = {"id": "trial", "name": "Trial", "price_usd": 0, "price_inr": 0, "public": False, "seats": 1, "for": "14 days to try AdxLead, free",
         "limits": {"business_profiles": 1, "campaigns": 1, "mailboxes": 1, "contacted_per_month": 100, "inbound_per_month": 100},
         "rules": {"days": 14, "leads": 100, "emails": 100, "ai_emails": 30, "auto_send": 30, "ai_drafts": 1, "proposals": 2,
                   "search": False, "ai_qualify": False, "ai_replies": False, "bulk": False, "booking": False, "keep_days": 30},
         "features": ["14 days, free", "Up to 100 leads from AdxLead's database", "Up to 100 cold emails in total", "First 30 emails written by AI and sent automatically",
                      "After that, you approve every email", "1 campaign, 1 sending mailbox", "You answer replies yourself",
                      "Up to 2 proposals"]}
OWNER = {"id": "owner", "name": "Owner", "price_usd": 0, "for": "", "features": [],
         "limits": {"business_profiles": UNLIMITED, "campaigns": UNLIMITED, "mailboxes": UNLIMITED, "contacted_per_month": UNLIMITED,
                    "inbound_per_month": UNLIMITED}}
LABELS = {"business_profiles": "businesses", "campaigns": "campaigns", "mailboxes": "mailboxes",
          "contacted_per_month": "new leads contacted this month", "inbound_per_month": "new inbound leads this month"}


BULK_PACKS = [   # extra AdxLead Bulk emails, only for accounts on a paid plan; valid 12 months (owner, Dec 2026)
    {"id": "bulk5k", "emails": 5000, "price_inr": 500},
    {"id": "bulk10k", "emails": 10000, "price_inr": 900},
    {"id": "bulk100k", "emails": 100000, "price_inr": 7000},
]


def bulk_per_month(plan):
    """Newsletter emails included each month (AdxLead Bulk). None = no limit (owner); trial 0."""
    if plan.get("id") == "owner":
        return None
    if plan.get("id") == "trial":
        return 0
    return int(plan.get("bulk_per_month") or 0)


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


def public_list(cfg=None):
    """Plans as shown on the public website (/public/plans and the build-time copy the pricing page renders)."""
    return [{"id": str(p.get("id", "")), "name": str(p.get("name", "")), "price_usd": float(p.get("price_usd", 0)),
             "price_inr": float(p.get("price_inr") or 0) or None, "limits": p.get("limits") or {},
             "for": str(p.get("for", "")), "features": [str(f) for f in p.get("features", [])][:12],
             "featured": bool(p.get("featured"))} for p in all_plans(cfg)][:6]


def for_account(conn, account_id=None, cfg=None):
    account_id = account_id or db.account_id_of(conn)
    row = conn.execute("SELECT plan FROM accounts WHERE id=?", (account_id,)).fetchone()
    plan_id = row["plan"] if row else ("owner" if account_id == 1 else "starter")
    if plan_id == "owner":
        return OWNER
    if plan_id == "trial":
        return TRIAL
    return next((p for p in all_plans(cfg) if p["id"] == plan_id), PLANS[0])


def _month_start():
    n = datetime.now(timezone.utc)
    return n.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()


def usage(conn, account_id=None):
    account_id = account_id or db.account_id_of(conn)
    camps = [r["id"] for r in conn.execute("SELECT id FROM campaigns WHERE account_id=?", (account_id,))]
    q = ",".join("?" * len(camps)) or "NULL"
    contacted = conn.execute(f"SELECT COUNT(DISTINCT m.lead_id) FROM messages m JOIN leads l ON l.id=m.lead_id "
                             f"WHERE l.campaign_id IN ({q}) AND m.kind='first' AND m.status IN ('approved','sent') "
                             f"AND m.created_at>=?", (*camps, _month_start())).fetchone()[0]
    # businesses in use: profiles a campaign points to (copies an older bug left behind, used by none, don't count)
    profiles = conn.execute("SELECT COUNT(*) FROM business_profiles p WHERE p.account_id=? AND EXISTS "
                            "(SELECT 1 FROM campaigns c WHERE c.profile_id=p.id)", (account_id,)).fetchone()[0]
    inbound = conn.execute(f"SELECT COUNT(*) FROM inbound_log WHERE result='new' AND campaign_id IN ({q}) AND created_at>=?",
                           (*camps, _month_start())).fetchone()[0]
    return {"campaigns": len(camps), "mailboxes": conn.execute("SELECT COUNT(*) FROM mailboxes").fetchone()[0],
            "contacted_per_month": contacted, "business_profiles": profiles, "inbound_per_month": inbound}


def first_emails_left(conn, account_id=None, cfg=None):
    """How many more NEW leads may get their first cold email this month (None = no limit). Counted on what was
    really SENT, so the send pass enforces the plan even when many drafts were queued and then approved at once
    (usage() counts approved emails too, which is right for queueing but not as the last gate)."""
    account_id = account_id or db.account_id_of(conn)
    limit = for_account(conn, account_id, cfg)["limits"].get("contacted_per_month")
    if limit is UNLIMITED:
        return None
    sent = conn.execute("SELECT COUNT(DISTINCT m.lead_id) FROM messages m JOIN leads l ON l.id=m.lead_id "
                        "JOIN campaigns c ON c.id=l.campaign_id WHERE c.account_id=? AND m.kind='first' AND m.status='sent' "
                        "AND m.sent_at>=?", (account_id, _month_start())).fetchone()[0]
    return max(0, limit - sent)


def trial_emails_left(conn, account_id=None, cfg=None):
    """Trial only: cold emails (first, follow-ups, nurture) the trial may still send in total, however many leads it
    adds or imports (owner, Dec 2026: 100). None = no such cap (paid plans and the owner). Replies never count."""
    account_id = account_id or db.account_id_of(conn)
    cap = (for_account(conn, account_id, cfg).get("rules") or {}).get("emails")
    if not cap:
        return None
    sent = conn.execute("SELECT COUNT(*) FROM messages m JOIN leads l ON l.id=m.lead_id JOIN campaigns c ON c.id=l.campaign_id "
                        "WHERE c.account_id=? AND m.kind IN ('first','followup','nurture') AND m.status='sent'",
                        (account_id,)).fetchone()[0]
    return max(0, cap - sent)


def inbound_left(conn, account_id=None, cfg=None):
    """New inbound leads still included this month (None = no limit). Over it, inbound people are still SAVED as
    leads (a customer's enquiry is never lost) but get no automatic reply or scoring: the user answers them."""
    account_id = account_id or db.account_id_of(conn)
    limit = for_account(conn, account_id, cfg)["limits"].get("inbound_per_month")
    if limit is UNLIMITED:
        return None
    return max(0, int(limit) - usage(conn, account_id)["inbound_per_month"])


def mailbox_ids_in_plan(conn, account_id=None, cfg=None):
    """Which mailboxes may send: the plan's number of them, main first then oldest. None = all (no limit).
    Mailboxes over the plan (added before a downgrade, or past the limit some other way) never send."""
    account_id = account_id or db.account_id_of(conn)
    limit = for_account(conn, account_id, cfg)["limits"].get("mailboxes")
    if limit is UNLIMITED:
        return None
    rows = conn.execute("SELECT id FROM mailboxes ORDER BY is_main DESC, id LIMIT ?", (int(limit),)).fetchall()
    return {r["id"] for r in rows}


def check(conn, what, account_id=None, adding=1, cfg=None):
    """Raise LimitReached if adding `adding` more of `what` goes over the plan."""
    account_id = account_id or db.account_id_of(conn)
    plan = for_account(conn, account_id, cfg)
    limit = plan["limits"].get(what)
    if limit is UNLIMITED:
        return
    if usage(conn, account_id)[what] + adding > limit:
        raise LimitReached(what, limit, plan)


def room(conn, what, account_id=None, cfg=None):
    """How many more are allowed (None = no limit)."""
    account_id = account_id or db.account_id_of(conn)
    plan = for_account(conn, account_id, cfg)
    limit = plan["limits"].get(what)
    return None if limit is UNLIMITED else max(0, limit - usage(conn, account_id)[what])


def trial_ends(conn, account_id):
    """When this account's trial ends (None when it isn't on a trial)."""
    row = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    if not row or row["plan"] != "trial":
        return None
    if "trial_ends_at" in row.keys() and row["trial_ends_at"]:
        return datetime.fromisoformat(row["trial_ends_at"])
    return datetime.fromisoformat(row["created_at"]) + timedelta(days=TRIAL["rules"]["days"])


def rules(conn, account_id=None, cfg=None):
    """What this account's plan allows beyond the counted limits. Empty for paid plans and the owner.
    'expired' = the trial is over: nothing new is found or sent (replies still come in)."""
    account_id = account_id or db.account_id_of(conn)
    plan = for_account(conn, account_id, cfg)
    r = dict(plan.get("rules") or {})
    if plan["id"] == "trial":
        end = trial_ends(conn, account_id)
        r["ends_at"] = end.isoformat() if end else None
        r["expired"] = bool(end and datetime.now(timezone.utc) >= end.astimezone(timezone.utc))
    elif plan["id"] != "owner":
        acct = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
        if acct is not None:
            from .billing import expired
            if expired(acct):                  # unpaid past the grace days, or cancelled and past the paid period
                r["expired"] = True
                r["billing"] = acct["billing_status"]
    return r


def cold_sent(conn, account_id):
    """Cold emails this account has queued or sent (skipped ones don't count)."""
    return conn.execute("SELECT COUNT(*) FROM messages m JOIN leads l ON l.id=m.lead_id JOIN campaigns c ON c.id=l.campaign_id "
                        "WHERE c.account_id=? AND m.kind IN ('first','followup','nurture') AND m.status != 'skipped'",
                        (account_id,)).fetchone()[0]


def leads_total(conn, account_id):
    return conn.execute("SELECT COUNT(*) FROM leads l JOIN campaigns c ON c.id=l.campaign_id WHERE c.account_id=?",
                        (account_id,)).fetchone()[0]


FIND_PER_CLICK = 1000        # most new leads one press of a campaign's Find leads button may add (paid plans)
FIND_PER_CLICK_OWNER = 2000


def find_cap(conn, account_id, cfg=None):
    """How many new leads one Find leads press may add for this account: the trial's leads left, else the plan's
    per-press limit. 0 = nothing (trial used up or plan expired)."""
    plan = for_account(conn, account_id, cfg)
    r = rules(conn, account_id, cfg)
    if r.get("expired"):
        return 0
    if plan["id"] == "trial":
        return max(0, int(r.get("leads", 100)) - leads_total(conn, account_id))
    return FIND_PER_CLICK_OWNER if plan["id"] == "owner" else FIND_PER_CLICK


class NotInPlan(Exception):
    """A clear, user-facing reason this plan doesn't include the action."""


def use_ai_draft(conn, account_id, cfg=None):
    """Count one AI campaign draft; raise NotInPlan when the plan's drafts are used up."""
    limit = rules(conn, account_id, cfg).get("ai_drafts")
    if limit is None:
        return
    key = f"ai_drafts:{account_id}"
    used = int(conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()[0]
               if conn.execute("SELECT 1 FROM settings WHERE key=?", (key,)).fetchone() else 0)
    if used >= limit:
        raise NotInPlan(f"Your trial includes {limit} AI draft. Fill the fields yourself, or upgrade to use AI again.")
    conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(used + 1)))
    conn.commit()
