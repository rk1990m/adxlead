"""Agent 7 - Deal agent: proposal -> payment link -> follow-ups -> won.

After your call you add notes + choose roles/package in the dashboard (or `/close-deal`
in Claude Code). The agent:
1. prices it with the real Cloudesk Work pricing (all discounts shown with amounts),
2. writes the scope from your notes (Claude),
3. creates a proposal page + Razorpay payment link,
4. emails it (after you click Send), follows up on day 2 and 5,
5. marks the lead 'won' when Razorpay reports the payment and sends a welcome email.
"""
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone

from . import campaigns, db, llm, net, notify, pricing
from .config import env
from .schedule import iso, parse
from .writer import short_signature

log = logging.getLogger(__name__)

RAZORPAY_API = "https://api.razorpay.com/v1"


def proposal_url(deal):
    base = env("PUBLIC_BASE_URL").rstrip("/")
    return f"{base}/proposal/{deal['token']}"


def write_scope(lead, notes, q, cfg):
    roles = ", ".join(f"{l['seats']} x {l['name']}" for l in q["lines"])
    if llm.available() and notes:
        try:
            out = llm.ask_json(
                f"""Write the scope section of a proposal from {cfg['offer']['company']} to {lead['company']}.
Our call notes: {notes}
Team: {roles}, {q['package_name']} package ({q['hours_per_period']} hours per {q['period']} per seat).
How we work: {cfg['offer']['one_liner']}
Write 3-6 bullet points of what we will deliver first (from the notes only, no invented features),
and one sentence on how work is reviewed (weekly staging QC, GitHub handover).
Never use: {', '.join(cfg['offer'].get('banned_phrases', []))}.
Return {{"scope": "bullet points as plain text lines starting with - "}}""",
                model=cfg.get("model", "claude-haiku-5-5"), max_tokens=500)
            if out.get("scope") and not llm.contains_banned(out["scope"], cfg["offer"].get("banned_phrases", [])):
                return out["scope"].strip()
        except Exception as exc:
            log.warning("Deal agent: scope writing failed: %s", exc)
    lines = [f"- {l}" for l in (notes or "").splitlines() if l.strip()]
    lines.append(f"- {roles} on the {q['package_name']} package")
    lines.append("- Weekly staging QC and full GitHub handover")
    return "\n".join(lines)


class NoPriceList(ValueError):
    """The lead's campaign has no built-in price list, so the proposal builder can't price it."""


def create_proposal(conn, lead_id, roles, cfg, package=None, billing=None, notes="", partner_code=False,
                    extra_discount_percent=0):
    lead = db.get_lead(conn, lead_id)
    cfg = campaigns.for_lead(conn, cfg, lead)
    if not campaigns.uses_cloudesk_pricing(cfg):
        raise NoPriceList(f"The campaign {cfg['_campaign']['name']!r} has no price list. Send your own quote by email.")
    dcfg = cfg.get("deals", {})
    q = pricing.quote(roles, package or dcfg.get("default_package", "growth"),
                      billing or dcfg.get("default_billing", "monthly"), new_client=True,
                      partner_code=partner_code, extra_discount_percent=extra_discount_percent,
                      max_extra_discount=dcfg.get("max_extra_discount", 0))
    q["valid_until"] = (datetime.now(timezone.utc) + timedelta(days=int(dcfg.get("proposal_valid_days", 14)))).date().isoformat()
    scope = write_scope(lead, notes, q, cfg)
    cur = conn.execute("INSERT INTO deals (lead_id, status, quote, scope, notes, token, created_at) VALUES (?,?,?,?,?,?,?)",
                       (lead_id, "draft", json.dumps(q), scope, notes, secrets.token_urlsafe(10), db.now()))
    conn.commit()
    db.log_event(conn, lead_id, "proposal_created", f"${q['first_payment']} first payment")
    return cur.lastrowid


def get_deal(conn, deal_id):
    row = conn.execute("SELECT * FROM deals WHERE id=?", (deal_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["quote"] = json.loads(d["quote"])
    return d


def create_payment_link(deal, lead, cfg, http_post=None):
    """Razorpay Payment Link for the first payment. Returns (id, url)."""
    dcfg = cfg.get("deals", {})
    q = deal["quote"]
    if dcfg.get("payment", "razorpay") != "razorpay" or not env("RAZORPAY_KEY_ID"):
        return None, dcfg.get("checkout_url", "https://cloudesk.work/pricing")
    body = {
        "amount": int(round(q["first_payment"] * 100)),
        "currency": dcfg.get("currency", "USD"),
        "description": f"{cfg['offer']['company']} - {q['package_name']} {q['billing']} plan, first {q['period']}"[:255],
        "customer": {"name": lead["contact_name"] or lead["company"], "email": lead["email"]},
        "notify": {"email": False, "sms": False},
        "reminder_enable": False,
        "reference_id": f"deal-{deal['id']}",
        "expire_by": int((datetime.now(timezone.utc) + timedelta(days=int(dcfg.get("proposal_valid_days", 14)) + 2)).timestamp()),
        "notes": {"lead_id": str(lead["id"]), "company": lead["company"][:250]},
    }
    r = (http_post or net.post)(f"{RAZORPAY_API}/payment_links", json=body,
                                auth=(env("RAZORPAY_KEY_ID"), env("RAZORPAY_KEY_SECRET")), timeout=30)
    if r.status_code >= 300:
        raise RuntimeError(f"Razorpay error {r.status_code}: {r.text[:300]}")
    data = r.json()
    return data["id"], data["short_url"]


def proposal_email(deal, lead, cfg, url):
    q = deal["quote"]
    first = (lead["contact_name"] or "").split()
    hi = f"Hi {first[0]}," if first else "Hi,"
    disc = "\n".join(f"- {d['label']}: -{d['percent']:g}% (${d['amount']:,.2f}, {d['applies']})" for d in q["discounts"])
    body = f"""{hi}

Thanks for the call. As promised, here is your proposal:
{proposal_url(deal)}

Summary
- {q['package_name']} plan, {q['billing']}: {q['seats']} seat(s), {q['hours_per_period']} hours per {q['period']} each
- Previous price: ${q['previous_total']:,.2f} per {q['period']}
- Today's price (around 30% off): ${q['list_total']:,.2f} per {q['period']}
{disc}
- Your first payment: ${q['first_payment']:,.2f} (you save ${q['total_saving_first_payment']:,.2f})

You can start here: {url}
Once paid, your Technical Project Manager is assigned within 24 hours and work starts within 48 hours.
You're also covered by our 7-day risk-free trial.

This offer is valid until {q['valid_until']}. Happy to answer any questions."""
    return f"Your {cfg['offer']['company']} proposal", body + short_signature(cfg["offer"])


def send_proposal(conn, deal_id, cfg, http_post=None):
    deal = get_deal(conn, deal_id)
    lead = db.get_lead(conn, deal["lead_id"])
    cfg = campaigns.for_lead(conn, cfg, lead)
    link_id, url = create_payment_link(deal, lead, cfg, http_post)
    subject, body = proposal_email(deal, lead, cfg, url)
    db.add_message(conn, lead["id"], "proposal", subject, body, status="approved")
    conn.execute("UPDATE deals SET status='sent', payment_link_id=?, payment_url=?, sent_at=? WHERE id=?",
                 (link_id, url, db.now(), deal_id))
    conn.commit()
    db.cancel_pending(conn, lead["id"])
    db.set_status(conn, lead["id"], "proposal_sent", f"${deal['quote']['first_payment']}")
    return url


def payment_status(link_id, http_get=None):
    r = (http_get or net.get)(f"{RAZORPAY_API}/payment_links/{link_id}",
                              auth=(env("RAZORPAY_KEY_ID"), env("RAZORPAY_KEY_SECRET")), timeout=30)
    r.raise_for_status()
    return r.json().get("status")


def mark_won(conn, deal, cfg, how="Razorpay payment"):
    lead = db.get_lead(conn, deal["lead_id"])
    cfg = campaigns.for_lead(conn, cfg, lead)
    conn.execute("UPDATE deals SET status='paid', paid_at=? WHERE id=?", (db.now(), deal["id"]))
    conn.commit()
    db.set_status(conn, lead["id"], "won", how)
    first = (lead["contact_name"] or "").split()
    body = (f"{'Hi ' + first[0] + ',' if first else 'Hi,'}\n\nThank you - your payment is confirmed and you're all set. "
            "Your Technical Project Manager will be assigned within 24 hours and will reach out to plan the first "
            "sprint. Work starts within 48 hours.\n\nWelcome to " + cfg["offer"]["company"] + ".")
    db.add_message(conn, lead["id"], "welcome", f"Welcome to {cfg['offer']['company']}", body + short_signature(cfg["offer"]),
                   status="approved")
    q = deal["quote"]
    notify.owner(f"WON: {lead['company']} paid ${q['first_payment']:,.2f}",
                 f"{lead['company']} ({lead['email']}) paid the first {q['period']} of the {q['package_name']} "
                 f"{q['billing']} plan.\nActivate the client in Cloudesk Work admin and assign a PM within 24 hours.\n"
                 f"{notify.dashboard_link('/lead/' + str(lead['id']))}", cfg)


def tick(conn, cfg, now=None, http_get=None):
    """Check payments and send proposal follow-ups. Returns (paid, followups)."""
    now = now or datetime.now(timezone.utc)
    days = cfg.get("deals", {}).get("proposal_followup_days", [2, 5])
    paid = followups = 0
    for row in conn.execute("SELECT * FROM deals WHERE status='sent'").fetchall():
        deal = get_deal(conn, row["id"])
        if deal["payment_link_id"] and env("RAZORPAY_KEY_ID"):
            try:
                if payment_status(deal["payment_link_id"], http_get) == "paid":
                    mark_won(conn, deal, cfg)
                    paid += 1
                    continue
            except Exception as exc:
                log.warning("Razorpay check failed for deal %s: %s", deal["id"], exc)
        n = deal["followups_sent"]
        if n < len(days) and now >= parse(deal["sent_at"]) + timedelta(days=days[n]) and not db.autopilot_paused(conn):
            lead = db.get_lead(conn, deal["lead_id"])
            lcfg = campaigns.for_lead(conn, cfg, lead)
            first = (lead["contact_name"] or "").split()
            text = ("Just checking you saw the proposal - happy to adjust anything." if n == 0 else
                    f"Quick reminder that the proposal is valid until {deal['quote']['valid_until']}. "
                    "If the timing isn't right, just let me know.")
            body = f"{'Hi ' + first[0] + ',' if first else 'Hi,'}\n\n{text}\n\n{proposal_url(deal)}" + short_signature(lcfg["offer"])
            db.add_message(conn, lead["id"], "proposal", f"Re: Your {lcfg['offer']['company']} proposal", body,
                           status="approved", step=n + 1)
            conn.execute("UPDATE deals SET followups_sent=? WHERE id=?", (n + 1, deal["id"]))
            conn.commit()
            followups += 1
    return paid, followups
