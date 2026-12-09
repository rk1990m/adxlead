"""Agent 7 - Deal agent: proposal -> payment link -> follow-ups -> won.

After your call you add notes + choose roles/package in the dashboard (or `/close-deal`
in Claude Code). The agent:
1. prices it with the real Cloudesk Work pricing (all discounts shown with amounts),
2. writes the scope from your notes (Claude),
3. creates a proposal page + Razorpay payment link,
4. emails it (after you click Send), follows up on day 2 and 5,
5. marks the lead 'won' when Razorpay reports the payment and sends a welcome email.
6. Stalled Deal Revival (campaign `interest.after_call.revive`, on by default): no reply and no payment ->
   day 14 a new-angle email from your notes and the conversation, day 30 a polite "I'll close this on <date>",
   then the deal is lost and the lead goes to nurture 5 days later. Any reply from them stops it.
"""
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone

from . import campaigns, db, llm, net, notify, optout, payments, pricing
from .config import env
from .schedule import iso, parse
from .writer import short_signature

log = logging.getLogger(__name__)

RAZORPAY_API = "https://api.razorpay.com/v1"
REVIVE_DAYS = (14, 30)          # after the proposal was sent (config `deals.revive_days`)
CLOSE_AFTER_DAYS = 5            # after the last revival email
MIN_GAP_DAYS = 7                # between revival emails, even for older proposals
START_WITHIN_DAYS = 60          # proposals older than this are left alone


def proposal_url(deal, cfg=None):
    from . import links
    base = links.base(cfg)
    return f"{base}/proposal/{deal['token']}"


def write_scope(lead, notes, q, cfg):
    if q.get("kind") == "list":
        return _write_list_scope(lead, notes, q, cfg)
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
                max_tokens=500, **llm.task("replies"))
            if out.get("scope") and not llm.contains_banned(out["scope"], cfg["offer"].get("banned_phrases", [])):
                return out["scope"].strip()
        except Exception as exc:
            log.warning("Deal agent: scope writing failed: %s", exc)
    lines = [f"- {l}" for l in (notes or "").splitlines() if l.strip()]
    lines.append(f"- {roles} on the {q['package_name']} package")
    lines.append("- Weekly staging QC and full GitHub handover")
    return "\n".join(lines)


def _write_list_scope(lead, notes, q, cfg):
    items = ", ".join(f"{l['qty']:g} x {l['name']}" for l in q["lines"])
    banned = cfg["offer"].get("banned_phrases", [])
    if llm.available() and notes:
        try:
            out = llm.ask_json(
                f"""Write the scope section of a proposal from {cfg['offer'].get('company')} to {lead['company']}.
Our call notes: {notes}
Items in this proposal: {items}
What we do: {cfg['offer'].get('one_liner', '')}
Write 3-6 bullet points of what we will deliver (from the notes and items only, no invented features or promises).
Never use: {', '.join(banned)}.
Return {{"scope": "bullet points as plain text lines starting with - "}}""",
                max_tokens=500, **llm.task("replies"))
            if out.get("scope") and not llm.contains_banned(out["scope"], banned):
                return out["scope"].strip()
        except Exception as exc:
            log.warning("Deal agent: scope writing failed: %s", exc)
    lines = [f"- {l}" for l in (notes or "").splitlines() if l.strip()]
    lines += [f"- {l['qty']:g} x {l['name']}" + (f": {l['description']}" if l.get("description") else "") for l in q["lines"]]
    return "\n".join(lines)


class NoPriceList(ValueError):
    """The lead's campaign has no built-in price list, so the proposal builder can't price it."""


def build_quote(conn, lead, cfg, roles=None, package=None, billing=None, partner_code=False, extra_discount_percent=0, items=None):
    """Price a proposal with the lead's campaign price list (Cloudesk Work's, or the campaign's own)."""
    cfg = campaigns.for_lead(conn, cfg, lead)
    kind = campaigns.pricing_kind(cfg)
    dcfg = cfg.get("deals", {})
    if kind == "list":
        camp = campaigns.get(conn, cfg["_campaign"]["id"])
        plist = campaigns.price_list(camp)
        if not plist:
            raise NoPriceList(f"Add a price list to the campaign {camp['name']!r} first.")
        return pricing.list_quote(plist, items or [], camp["currency"] or "USD", extra_discount_percent, dcfg.get("max_extra_discount", 0))
    if kind != "cloudesk":
        raise NoPriceList(f"The campaign {cfg['_campaign']['name']!r} has no price list. Add one in the campaign, or send your quote by email.")
    return pricing.quote(roles or [], package or dcfg.get("default_package", "growth"), billing or dcfg.get("default_billing", "monthly"),
                         new_client=True, partner_code=partner_code, extra_discount_percent=extra_discount_percent,
                         max_extra_discount=dcfg.get("max_extra_discount", 0))


def create_proposal(conn, lead_id, roles, cfg, package=None, billing=None, notes="", partner_code=False,
                    extra_discount_percent=0, items=None, scope_notes=None):
    """scope_notes: what the scope is written from (default: notes). Direct proposals pass "" so the prospect's own
    words (kept in notes for the owner) never reach the AI or the public proposal page unread."""
    lead = db.get_lead(conn, lead_id)
    q = build_quote(conn, lead, cfg, roles, package, billing, partner_code, extra_discount_percent, items)
    cfg = campaigns.for_lead(conn, cfg, lead)
    dcfg = cfg.get("deals", {})
    q["valid_until"] = (datetime.now(timezone.utc) + timedelta(days=int(dcfg.get("proposal_valid_days", 14)))).date().isoformat()
    scope = write_scope(lead, notes if scope_notes is None else scope_notes, q, cfg)
    tok = secrets.token_urlsafe(16)
    cur = conn.execute("INSERT INTO deals (lead_id, status, quote, scope, notes, token, created_at) VALUES (?,?,?,?,?,?,?)",
                       (lead_id, "draft", json.dumps(q), scope, notes, tok, db.now()))
    db.register_token(conn, tok, "proposal")
    conn.commit()
    db.log_event(conn, lead_id, "proposal_created", f"${q['first_payment']} first payment")
    return cur.lastrowid


def get_deal(conn, deal_id):
    row = conn.execute("SELECT * FROM deals WHERE id=?", (deal_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["quote"] = json.loads(d["quote"])
    try:
        d["payment_meta"] = json.loads(d.get("payment_meta") or "{}")
    except ValueError:
        d["payment_meta"] = {}
    return d


def save_meta(conn, deal_id, meta):
    conn.execute("UPDATE deals SET payment_meta=? WHERE id=?", (json.dumps(meta), deal_id))
    conn.commit()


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


def _money_c(amount, currency="USD"):
    sym = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "AUD": "A$", "CAD": "C$", "SGD": "S$", "AED": "AED "}.get(currency, currency + " ")
    return f"{sym}{amount:,.2f}"


def _list_proposal_email(deal, lead, cfg, url, how_to_pay, auto=False):
    q = deal["quote"]
    cur = q.get("currency", "USD")
    first = [w for w in [optout.plain_first(lead["contact_name"])] if w]
    items = "\n".join(f"- {l['qty']:g} x {l['name']} ({l['billing_label']}): {_money_c(l['total'], cur)}" for l in q["lines"])
    disc = "\n".join(f"- {d['label']}: -{d['percent']:g}% ({_money_c(d['amount'], cur)})" for d in q["discounts"])
    rec = "\n".join(f"Then {_money_c(r['amount'], cur)} {r['label']}" + (", charged automatically." if auto else ". We'll send a reminder before each payment.")
                    for r in q.get("recurring", []))
    body = f"""{'Hi ' + first[0] + ',' if first else 'Hi,'}

Thanks for your time. Here is your proposal:
{proposal_url(deal, cfg)}

Summary
{items}
{disc}
- First payment: {_money_c(q['first_payment'], cur)}
{rec}

{how_to_pay}

This offer is valid until {q['valid_until']}. Happy to answer any questions."""
    return f"Your {cfg['offer'].get('company', '')} proposal", body + short_signature(cfg["offer"])


def proposal_email(deal, lead, cfg, url, how_to_pay=None, auto=False):
    if deal["quote"].get("kind") == "list":
        sub = deal["quote"].get("subscription")
        pay = (f"Start here: {url}" if sub and auto else f"You can pay here: {url}") if url else "Payment details are on the proposal page."
        return _list_proposal_email(deal, lead, cfg, url, how_to_pay or pay, auto)
    q = deal["quote"]
    first = [w for w in [optout.plain_first(lead["contact_name"])] if w]
    hi = f"Hi {first[0]}," if first else "Hi,"
    disc = "\n".join(f"- {d['label']}: -{d['percent']:g}% (${d['amount']:,.2f}, {d['applies']})" for d in q["discounts"])
    body = f"""{hi}

Thanks for the call. As promised, here is your proposal:
{proposal_url(deal, cfg)}

Summary
- {q['package_name']} plan, {q['billing']}: {q['seats']} seat(s), {q['hours_per_period']} hours per {q['period']} each
- Previous price: ${q['previous_total']:,.2f} per {q['period']}
- Today's price (around 30% off): ${q['list_total']:,.2f} per {q['period']}
{disc}
- Your first payment: ${q['first_payment']:,.2f} (you save ${q['total_saving_first_payment']:,.2f})

You can start here: {url}
Once paid, your Technical Project Manager is assigned within 24 hours and work starts within 48 hours.
The first 7 days are a trial: if it isn't a fit, you get your money back.

This offer is valid until {q['valid_until']}. Happy to answer any questions."""
    return f"Your {cfg['offer']['company']} proposal", body + short_signature(cfg["offer"])


def send_proposal(conn, deal_id, cfg, http_post=None):
    deal = get_deal(conn, deal_id)
    lead = db.get_lead(conn, deal["lead_id"])
    cfg = campaigns.for_lead(conn, cfg, lead)
    camp = campaigns.get(conn, lead["campaign_id"] or campaigns.default_id(conn))
    meta = {}
    if deal["quote"].get("kind") == "list" or (camp is not None and campaigns.payment(camp).get("provider")):
        provider, link_id, url, meta = payments.create_link(deal, lead, cfg, camp, http_post)
    else:   # Cloudesk Work with the keys in Settings: unchanged
        link_id, url = create_payment_link(deal, lead, cfg, http_post)
        provider = "razorpay" if link_id else "link"
    how = None
    if provider == "manual":
        how = "How to pay:\n" + (payments.settings_for(cfg, camp).get("instructions") or "We'll send payment details separately.")
    auto = provider in ("stripe", "razorpay")
    subject, body = proposal_email(deal, lead, cfg, url, how, auto)
    db.add_message(conn, lead["id"], "proposal", subject, body, status="approved")
    conn.execute("UPDATE deals SET status='sent', payment_link_id=?, payment_url=?, payment_provider=?, payment_meta=?, sent_at=? WHERE id=?",
                 (link_id, url, provider, json.dumps({**deal.get("payment_meta", {}), **meta}), db.now(), deal_id))
    conn.commit()
    db.cancel_pending(conn, lead["id"])
    db.set_status(conn, lead["id"], "proposal_sent", f"${deal['quote']['first_payment']}")
    return url


def payment_status(link_id, http_get=None):
    r = (http_get or net.get)(f"{RAZORPAY_API}/payment_links/{link_id}",
                              auth=(env("RAZORPAY_KEY_ID"), env("RAZORPAY_KEY_SECRET")), timeout=30)
    r.raise_for_status()
    return r.json().get("status")


RENEW_DAYS = {"weekly": 7, "monthly": 30, "yearly": 365}


def _next_renewal(start, billing):
    """Same day next week / month / year (end of month when the day doesn't exist)."""
    if billing == "weekly":
        return start + timedelta(days=7)
    months = 12 if billing == "yearly" else 1
    y, m = divmod(start.month - 1 + months, 12)
    y, m = start.year + y, m + 1
    import calendar
    return start.replace(year=y, month=m, day=min(start.day, calendar.monthrange(y, m)[1]))


def mark_won(conn, deal, cfg, how="Razorpay payment", subscription_id=None, now=None):
    lead = db.get_lead(conn, deal["lead_id"])
    cfg = campaigns.for_lead(conn, cfg, lead)
    now = now or datetime.now(timezone.utc)
    meta = dict(deal.get("payment_meta") or {})
    q0 = deal["quote"]
    if subscription_id:
        meta["subscription_id"] = subscription_id
    elif payments.is_subscription(q0) and deal.get("payment_provider") not in ("stripe", "razorpay"):
        # paid by link or bank transfer: remind the client before each next period
        meta["renewals"] = {r["billing"]: _next_renewal(now, r["billing"]).isoformat(timespec="seconds") for r in q0["recurring"]}
    conn.execute("UPDATE deals SET status='paid', paid_at=?, payment_meta=? WHERE id=?", (db.now(), json.dumps(meta), deal["id"]))
    conn.commit()
    db.set_status(conn, lead["id"], "won", how)
    first = [w for w in [optout.plain_first(lead["contact_name"])] if w]
    if campaigns.uses_cloudesk_pricing(cfg):
        body = (f"{'Hi ' + first[0] + ',' if first else 'Hi,'}\n\nThank you - your payment is confirmed and you're all set. "
                "Your Technical Project Manager will be assigned within 24 hours and will reach out to plan the first "
                "sprint. Work starts within 48 hours.\n\nWelcome to " + cfg["offer"]["company"] + ".")
    else:
        body = (f"{'Hi ' + first[0] + ',' if first else 'Hi,'}\n\nThank you - your payment is confirmed. "
                "I'll be in touch shortly about next steps.\n\nWelcome to " + cfg["offer"]["company"] + ".")
    db.add_message(conn, lead["id"], "welcome", f"Welcome to {cfg['offer']['company']}", body + short_signature(cfg["offer"]),
                   status="approved")
    q = deal["quote"]
    notify.owner(f"WON: {lead['company']} paid ${q['first_payment']:,.2f}",
                 f"{lead['company']} ({lead['email']}) paid the first {q['period']} of the {q['package_name']} "
                 f"{q['billing']} plan.\n" + ("Activate the client in Cloudesk Work admin and assign a PM within 24 hours.\n" if campaigns.uses_cloudesk_pricing(cfg) else "") +
                 f"{notify.dashboard_link('/lead/' + str(lead['id']))}", cfg)


def tick(conn, cfg, now=None, http_get=None):
    """Check payments and send proposal follow-ups. Returns (paid, followups)."""
    now = now or datetime.now(timezone.utc)
    days = cfg.get("deals", {}).get("proposal_followup_days", [2, 5])
    paid = followups = 0
    renewals(conn, cfg, now)
    for row in conn.execute("SELECT * FROM deals WHERE status='sent'").fetchall():
        deal = get_deal(conn, row["id"])
        if deal["payment_link_id"] or (deal.get("payment_meta") or {}).get("checkout"):
            lead_ = db.get_lead(conn, deal["lead_id"])
            camp = campaigns.get(conn, lead_["campaign_id"] or campaigns.default_id(conn)) if lead_ else None
            try:
                legacy = deal.get("payment_provider") in (None, "razorpay") and (camp is None or not campaigns.payment(camp).get("provider"))
                done = (payment_status(deal["payment_link_id"], http_get) == "paid") if legacy and env("RAZORPAY_KEY_ID") \
                    else payments.is_paid(deal, campaigns.for_lead(conn, cfg, lead_), camp, http_get)
                if done:
                    mark_won(conn, deal, cfg, f"{(deal.get('payment_provider') or 'razorpay').title()} payment",
                             subscription_id=(done.get("subscription_id") if isinstance(done, dict) else None) or None)
                    paid += 1
                    continue
            except Exception as exc:
                log.warning("Payment check failed for deal %s: %s", deal["id"], exc)
        n = deal["followups_sent"]
        if n < len(days) and now >= parse(deal["sent_at"]) + timedelta(days=days[n]) and not db.autopilot_paused(conn):
            lead = db.get_lead(conn, deal["lead_id"])
            lcfg = campaigns.for_lead(conn, cfg, lead)
            first = [w for w in [optout.plain_first(lead["contact_name"])] if w]
            text = ("Just checking you saw the proposal - happy to adjust anything." if n == 0 else
                    f"Quick reminder that the proposal is valid until {deal['quote']['valid_until']}. "
                    "If the timing isn't right, just let me know.")
            body = f"{'Hi ' + first[0] + ',' if first else 'Hi,'}\n\n{text}\n\n{proposal_url(deal, lcfg)}" + short_signature(lcfg["offer"])
            db.add_message(conn, lead["id"], "proposal", f"Re: Your {lcfg['offer']['company']} proposal", body,
                           status="approved", step=n + 1)
            conn.execute("UPDATE deals SET followups_sent=? WHERE id=?", (n + 1, deal["id"]))
            conn.commit()
            followups += 1
        elif n >= len(days) and not db.autopilot_paused(conn):
            followups += revive(conn, deal, cfg, now)
    return paid, followups


def revive(conn, deal, cfg, now):
    """Stalled Deal Revival for one sent, unpaid proposal whose day-2/5 follow-ups are done. Returns emails queued."""
    from . import booking, nudge
    lead = db.get_lead(conn, deal["lead_id"])
    if lead is None or lead["status"] in ("won", "lost", "unsubscribed", "bounced"):
        return 0
    lcfg = campaigns.for_lead(conn, cfg, lead)
    if not booking.settings_for(lcfg)["after_call"]["revive"]:
        return 0
    if nudge.replied_since(conn, lead["id"], deal["sent_at"]):
        return 0                                    # they answered after the proposal: you handle it
    days = list((cfg.get("deals") or {}).get("revive_days") or REVIVE_DAYS)[:2]
    r = deal.get("revivals_sent") or 0
    sent = parse(deal["sent_at"])
    subject = f"Re: Your {lcfg['offer'].get('company', '')} proposal"
    if r == 0 and now > sent + timedelta(days=START_WITHIN_DAYS):
        return 0                                    # too old to bring back (e.g. right after an update)
    if 0 < r < len(days) and deal.get("revived_at") and now < parse(deal["revived_at"]) + timedelta(days=MIN_GAP_DAYS):
        return 0
    if r < len(days) and now >= sent + timedelta(days=int(days[r])):
        url = proposal_url(deal, lcfg)
        hi = f"Hi {optout.plain_first(lead['contact_name'])}," if optout.plain_first(lead["contact_name"]) else "Hi,"
        if r == 0:
            fallback = (f"{hi}\n\nCircling back on the proposal. If the timing, scope or start date isn't right, tell me "
                        f"which part and I'll adjust it.\n\n{url}")
            body, problems = nudge.write(conn, lead, lcfg, "The proposal got no reply for two weeks. Bring a NEW angle from "
                                         "their notes or the conversation (for example a later start date, a smaller first "
                                         "step, or the problem they mentioned). Ask which part didn't fit. No discount.",
                                         fallback, link=url, context=nudge.notes_text(conn, lead["id"], deal.get("notes")))
        else:
            close_on = (now + timedelta(days=CLOSE_AFTER_DAYS)).strftime("%A %d %B")
            body, problems = (f"{hi}\n\nI'll close this proposal on {close_on} so it doesn't sit in your inbox. "
                              f"If you'd like to pick it up later, just reply - happy to.\n\n{url}"), []
        nudge.queue(conn, lead, lcfg, "proposal", subject, body, problems,
                    f"{'Stalled proposal email' if r == 0 else 'Closing note for the proposal'} to {lead['company']}")
        conn.execute("UPDATE deals SET revivals_sent=?, revived_at=? WHERE id=?", (r + 1, iso(now), deal["id"]))
        conn.commit()
        return 1
    if r >= len(days) and deal.get("revived_at") and now >= parse(deal["revived_at"]) + timedelta(days=CLOSE_AFTER_DAYS):
        conn.execute("UPDATE deals SET status='lost', lost_reason='no_reply' WHERE id=?", (deal["id"],))
        conn.commit()
        nurture = int(lcfg.get("sequence", {}).get("nurture_after_days", 90))
        db.update_lead(conn, lead["id"], next_action_at=iso(now + timedelta(days=nurture)), seq_step=4)
        db.set_status(conn, lead["id"], "nurture", "proposal closed after no reply")
        db.log_event(conn, lead["id"], "deal_closed_no_reply", f"deal {deal['id']}")
    return 0


def renewals(conn, cfg, now=None):
    """For subscriptions paid by link or bank transfer: email the client when the next period is due,
    with the amount and how to pay, and tell the owner. Stripe and Razorpay charge by themselves."""
    now = now or datetime.now(timezone.utc)
    sent = 0
    for row in conn.execute("SELECT * FROM deals WHERE status='paid' AND payment_meta LIKE '%renewals%'").fetchall():
        deal = get_deal(conn, row["id"])
        meta = deal["payment_meta"]
        lead = db.get_lead(conn, deal["lead_id"])
        if lead is None or lead["status"] in ("lost", "unsubscribed") or db.is_suppressed(conn, lead["email"], db.account_of(conn, lead)):
            continue
        lcfg = campaigns.for_lead(conn, cfg, lead)
        camp = campaigns.get(conn, lead["campaign_id"] or campaigns.default_id(conn))
        q = deal["quote"]
        cur = q.get("currency", "USD")
        changed = False
        for r in q.get("recurring", []):
            due = meta.get("renewals", {}).get(r["billing"])
            if not due or parse(due) > now:
                continue
            p = payments.settings_for(lcfg, camp)
            how = (f"You can pay here: {deal['payment_url'] or p.get('link_url')}" if deal.get("payment_provider") == "link"
                   else "How to pay:\n" + (p.get("instructions") or "Reply and we'll send the details."))
            first = [w for w in [optout.plain_first(lead["contact_name"])] if w]
            items = ", ".join(l["name"] for l in q["lines"] if l["billing"] == r["billing"])
            body = (f"{'Hi ' + first[0] + ',' if first else 'Hi,'}\n\nA quick note that your {r['label'].replace('per ', '')}ly payment "
                    f"of {_money_c(r['amount'], cur)} for {items} is due.\n\n{how}\n\nThank you!") + short_signature(lcfg["offer"])
            db.add_message(conn, lead["id"], "renewal", f"Payment due: {lcfg['offer'].get('company', '')}", body,
                           status="approved" if lcfg.get("autopilot", True) else "draft")
            notify.owner(f"Payment due: {lead['company']} {_money_c(r['amount'], cur)}",
                         f"A reminder was {'queued' if lcfg.get('autopilot', True) else 'drafted for your approval'} for {lead['company']} "
                         f"({items}). Mark it paid when the money arrives.", cfg)
            meta.setdefault("renewals", {})[r["billing"]] = _next_renewal(parse(due), r["billing"]).isoformat(timespec="seconds")
            changed = True
            sent += 1
        if changed:
            save_meta(conn, deal["id"], meta)
    return sent
