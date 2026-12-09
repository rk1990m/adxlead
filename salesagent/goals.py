"""Campaign goal: what a "win" is for this campaign and what the reply AI offers next.

Leads (inbound and outbound) are not always a sale: a clinic wants appointments, a restaurant reservations, a school
admissions, a recruiter interviews. The campaign's `goal` (settings key `goal`, empty = the old behaviour) sets:
- the next step the reply AI offers (proposal, a booking link, a quote's details, a reservation, a registration link...)
- the pipeline words (words.py presets, unless the campaign set its own)
- what counts as won (shown to the user; the owner still marks a deal won)
If the campaign is missing what its goal needs (no booking link for appointments, no payment link for reservations),
the AI only asks the lead for details and the owner gets a note to set it up - it never invents a link.
Safety comes first everywhere: uploaded / suspicious / sensitive leads are handled in inbound.py before this.
"""
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

GOALS = {
    "sale":         {"label": "Sell (proposal + payment)", "step": "proposal", "needs": ["price_list"], "won": "proposal paid",
                     "words": {"lead": "Lead", "interested": "Interested", "meeting_booked": "Call booked", "won": "Won"}},
    "quote":        {"label": "Send a quote", "step": "quote", "needs": [], "won": "quote accepted",
                     "words": {"lead": "Enquiry", "interested": "Details asked", "meeting_booked": "Survey booked", "won": "Accepted"}},
    "appointment":  {"label": "Book appointments", "step": "book_slot", "needs": ["booking"], "won": "came to the appointment",
                     "words": {"lead": "Patient", "interested": "Enquiry", "meeting_booked": "Appointment", "won": "Visited"}},
    "consultation": {"label": "Book consultations", "step": "book_slot", "needs": ["booking"], "won": "consultation held",
                     "words": {"lead": "Client", "interested": "Enquiry", "meeting_booked": "Consultation", "won": "Signed"}},
    "demo":         {"label": "Book demos", "step": "book_slot", "needs": ["booking"], "won": "demo held / trial started",
                     "words": {"lead": "Lead", "interested": "Interested", "meeting_booked": "Demo booked", "won": "Customer"}},
    "site_visit":   {"label": "Book site visits", "step": "book_visit", "needs": ["booking", "address"], "won": "visit done",
                     "words": {"lead": "Buyer", "interested": "Enquiry", "meeting_booked": "Site visit", "won": "Booked"}},
    "reservation":  {"label": "Take reservations", "step": "reserve", "needs": ["payment"], "won": "booking confirmed (advance paid)",
                     "words": {"lead": "Guest", "interested": "Enquiry", "meeting_booked": "Held", "won": "Confirmed"}},
    "admission":    {"label": "Admissions / sign-ups", "step": "register", "needs": ["form_link"], "won": "fees paid",
                     "words": {"lead": "Student", "interested": "Enquiry", "meeting_booked": "Counselling", "won": "Enrolled"}},
    "event":        {"label": "Event registrations", "step": "register", "needs": ["form_link"], "won": "registered and attended",
                     "words": {"lead": "Attendee", "interested": "Interested", "meeting_booked": "Registered", "won": "Attended"}},
    "callback":     {"label": "Call them back", "step": "call_back", "needs": [], "won": "call done",
                     "words": {"lead": "Caller", "interested": "Wants a call", "meeting_booked": "Call done", "won": "Converted"}},
    "partnership":  {"label": "Partnerships", "step": "book_slot", "needs": ["booking"], "won": "agreement signed",
                     "words": {"lead": "Partner", "interested": "Interested", "meeting_booked": "Meeting", "won": "Signed"}},
    "hiring":       {"label": "Hiring (candidates)", "step": "book_slot", "needs": ["booking"], "won": "hired",
                     "words": {"lead": "Candidate", "interested": "Applied", "meeting_booked": "Interview", "won": "Hired"}},
    "donation":     {"label": "Donations", "step": "register", "needs": ["form_link"], "won": "donated",
                     "words": {"lead": "Supporter", "interested": "Interested", "meeting_booked": "Pledged", "won": "Donated"}},
    "repeat":       {"label": "Repeat orders / renewals", "step": "renew", "needs": ["payment"], "won": "renewed / ordered again",
                     "words": {"lead": "Customer", "interested": "Interested", "meeting_booked": "Call booked", "won": "Renewed"}},
}
NEED_LABELS = {"price_list": "a price list", "booking": "a booking page or booking link", "address": "the visit address",
               "payment": "a payment link", "form_link": "a registration / form link"}
OPEN_HOURS = (9, 19)          # callback promise: "within 10 minutes" Mon-Sat 9:00-19:00 in the user's time zone


def sales_plan(cfg):
    """The campaign's APPROVED Sales Plan (salesplan.py, set by campaigns.merged), or None."""
    p = (cfg or {}).get("sales_plan")
    return p if isinstance(p, dict) and p.get("approved") else None


def plan_facts(cfg):
    """The seller's own facts from the approved Sales Plan (the user's / website's words): list of strings."""
    p = sales_plan(cfg)
    return [str(f) for f in (p.get("facts") or []) if str(f).strip()] if p else []


def goal_of(cfg):
    """The campaign's own goal; when it has none, the approved Sales Plan's goal; else None (old behaviour)."""
    g = (cfg or {}).get("goal")
    if g in GOALS:
        return g
    p = sales_plan(cfg)
    g = (p or {}).get("goal")
    return g if g in GOALS else None


def clean(value):
    return value if value in GOALS else None


def inbound_settings(cfg):
    return (cfg or {}).get("inbound") or {}


def words_for(settings):
    """Pipeline words: the campaign's own, else its goal's preset, else nothing (the defaults)."""
    own = (settings or {}).get("words") or {}
    if any(own.get(k) for k in ("lead", "interested", "meeting_booked", "won")):
        return own
    g = (settings or {}).get("goal")
    return dict(GOALS[g]["words"]) if g in GOALS else own


def payment_link(cfg):
    """Only a fixed payment link the user gave (provider link). Razorpay/Stripe links come with a proposal."""
    p = ((cfg or {}).get("_payment") or {})
    return p.get("link_url") if p.get("provider") == "link" and str(p.get("link_url", "")).startswith("https://") else ""


def missing(cfg):
    """What the campaign's goal needs but isn't set up (keys of NEED_LABELS)."""
    from . import booking, campaigns
    g = goal_of(cfg)
    if not g:
        return []
    ib = inbound_settings(cfg)
    have = {"price_list": campaigns.pricing_kind(cfg) in ("cloudesk", "list"),
            "booking": booking.settings_for(cfg)["mode"] in ("booking", "link"),
            "address": bool((ib.get("address") or "").strip()),
            "payment": bool(payment_link(cfg)) or ((cfg.get("_payment") or {}).get("provider") in ("razorpay", "stripe", "manual")),
            "form_link": str(ib.get("form_link") or "").startswith("https://")}
    return [n for n in GOALS[g]["needs"] if not have[n]]


def party_and_date(text):
    """From a reservation message: how many people and which day - only what they wrote."""
    text = text or ""
    m = re.search(r"\b(?:for|table for|party of|we are|we're)\s+(\d{1,3})\b", text, re.I) or \
        re.search(r"\b(\d{1,3})\s+(?:people|persons|guests|pax|adults)\b", text, re.I)
    d = re.search(r"\b(today|tonight|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day|mon|tue|wed|thu|fri|sat|sun)\b"
                  r"|\b(\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*)\b"
                  r"|\b(\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)\b", text, re.I)
    return (int(m.group(1)) if m else None), (d.group(0) if d else None)


def callback_promise(cfg, now=None):
    """An honest time: within 10 minutes in open hours, otherwise first thing the next working morning."""
    now = now or datetime.now(timezone.utc)
    tz = ((cfg or {}).get("interest") or {}).get("booking", {}).get("tz") or (cfg or {}).get("timezone") or "Asia/Kolkata"
    try:
        local = now.astimezone(ZoneInfo(tz))
    except Exception:
        local = now
    if local.weekday() < 6 and OPEN_HOURS[0] <= local.hour < OPEN_HOURS[1]:
        return "within 10 minutes", True
    return f"first thing tomorrow (from {OPEN_HOURS[0]}:00)", False


def prompt_lines(conn, lead, cfg, their_text="", now=None):
    """What the reply AI is told about the goal. Empty when the campaign has no goal (old behaviour)."""
    g = goal_of(cfg)
    extra = (cfg or {}).get("_inbound_note") or ""       # our own line from inbound.plan (never their text)
    if not g:
        return extra
    goal = GOALS[g]
    lines = [f"This campaign's goal: {goal['label'].lower()} (a win = {goal['won']})."]
    gaps = missing(cfg)
    if gaps:
        lines.append("The owner hasn't set up " + ", ".join(NEED_LABELS[x] for x in gaps)
                     + ". Don't promise or invent any link: thank them, ask for the details you'd need, and say the "
                       "owner will get back to them shortly.")
        return "\n".join(lines + ([extra] if extra else []))
    step, ib = goal["step"], inbound_settings(cfg)
    if step == "proposal":
        lines.append("Next step: understand exactly what they need (ask 1-2 short questions if it isn't clear) so a "
                     "proposal can follow. Never quote a price yourself.")
    elif step == "quote":
        lines.append("Next step: a quote. Ask only for the job details still missing (size, location, timing, photos). "
                     "Never give a price yourself: say the quote follows once you have the details.")
    elif step in ("book_slot", "book_visit"):
        lines.append("Next step: get them booked. Share the booking link above and keep it to one easy action.")
        if step == "book_visit":
            lines.append(f"The visit address: {ib.get('address')}")
    elif step == "reserve":
        people, day = party_and_date(their_text)
        link = payment_link(cfg)
        if people and day:
            lines.append(f"They asked for {people} people on {day}. Confirm those details back to them"
                         + (f" and share this link to pay the advance and confirm the booking: {link}" if link
                            else " and say the advance payment link follows shortly."))
        else:
            ask = [x for x, v in (("which day and time", day), ("how many people", people)) if not v]
            lines.append("Next step: a reservation. Ask only for what's missing: " + " and ".join(ask) + ".")
    elif step == "register":
        lines.append(f"Next step: registration. Share this link to register: {ib.get('form_link')}")
    elif step == "call_back":
        promise, _ = callback_promise(cfg, now)
        lines.append(f"They want a call back. Say someone will call them {promise}. If no phone number is in the "
                     "conversation, ask for the best number to reach them. Don't suggest a booking link.")
    elif step == "renew":
        link = payment_link(cfg)
        lines.append("Next step: renewal / repeat order." + (f" Share this payment link: {link}" if link else
                                                               " Say the payment link follows shortly."))
    if extra:
        lines.append(extra)
    return "\n".join(lines)


def owner_note(cfg):
    """The one-line note the owner gets when the goal is missing its setup (or "")."""
    gaps = missing(cfg)
    g = goal_of(cfg)
    if not gaps or not g:
        return ""
    return f"Set up {', '.join(NEED_LABELS[x] for x in gaps)} for this campaign (goal: {GOALS[g]['label'].lower()}) - " \
           "until then replies only ask the lead for details."


def options():
    return [{"id": k, "label": v["label"], "won": v["won"], "needs": [NEED_LABELS[n] for n in v["needs"]],
             "words": v["words"]} for k, v in GOALS.items()]
