"""Sales Plan: what AdxLead understood about ANY business, and how every agent should work for it.

The plan replaces the fixed playbook types as the source of truth for non-IT offers (an apple exporter, a CA firm,
a packaging maker...). It is drafted by AI from the website + the user's own words + their answers
(`draft`, see salesplan_ai.py), shown to the user in plain words, and only an APPROVED plan drives the agents:

- Hunter      `search_queries(plan)` -> Google Maps keyword x city pairs, in each market's language too;
              `plan["job_roles"]` -> job-board searches for any role (not only developers)
- Auditor     `plan["fit_words"]`, `plan["not_fit"]`, `plan["signals"]` -> the "fit" check on the lead's own website
- Qualifier   `plan["buyers"]`, `plan["not_fit"]` -> fit rules in the prompt
- Writer      `plan["angle"]`, `plan["facts"]` (only what the user said) -> the first line and the claims allowed
- Closer      `plan["goal"]` (goals.GOALS key), `plan["facts"]`
- Insights    which buyer types / markets reply -> suggestions (never changes the plan without the user)

Stored as JSON in campaigns.sales_plan. Everything is whitelisted by `clean` (AI output and app input alike).
Nothing in a plan is ever a fact for an email unless it is in `facts` (the user's or the website's own words).
"""
import json
from datetime import datetime, timezone

SOURCES = ("maps", "job_boards", "hiring", "funding", "agency_reviews")
MODELS = ("b2b", "b2c", "both")

# Examples the AI learns from (never shown as a forced choice). Keys are free labels.
EXAMPLES = {
    "exporter": "Exporter of goods (e.g. fresh apples from India): buyers are importers, wholesalers, distributors and "
                "supermarket buying teams in target countries; roles Owner, Purchase/Import Manager; fit words 'import', "
                "'wholesale', 'distributor', product names; goal quote or sample; angle season, quality, MOQ, shipping.",
    "manufacturer": "Manufacturer selling to businesses (packaging, furniture, machinery): buyers are factories, brands, "
                    "retail chains, contractors; roles Owner, Procurement Head; signals new plant/branch, hiring production "
                    "staff; goal quote.",
    "wholesale": "Wholesaler/distributor: buyers are shops, restaurants, clinics, resellers in a region; Maps search by "
                 "shop type + city; goal repeat orders; angle range, price per unit, delivery.",
    "professional_services": "CA, legal, HR, insurance, consulting: buyers are SMEs of a size/industry; roles Founder, "
                             "Finance Head, HR Head; signals new company, hiring accountants/HR, expansion; goal consultation.",
    "real_estate": "Commercial real estate / coworking: buyers are growing companies, startups; signals hiring, funding, "
                   "new office; goal site visit.",
    "education": "Training/coaching for businesses (corporate training): buyers are companies with teams; roles HR/L&D "
                 "Head; goal demo or consultation. Consumer coaching = inbound only.",
    "healthcare_supplies": "Medical/dental supplies: buyers are clinics, hospitals, labs, pharmacies; Maps by clinic type; "
                           "roles Owner, Purchase Manager; goal quote.",
    "logistics": "Freight, courier, warehousing: buyers are exporters, importers, ecommerce sellers, manufacturers; "
                 "signals shipping/ecommerce on site; goal quote.",
    "events": "Events, venues, catering for companies: buyers are HR/admin teams of companies in a city; goal quote.",
    "saas": "Software for a business type: buyers are businesses of that type; signals tools they use, hiring for the job "
            "the software does; goal demo.",
    "developers": "Developers / tech team: buyers are startups and agencies hiring developers; signals job posts, funding.",
    "web_agency": "Websites, SEO, design: buyers are local businesses with weak websites; website report in email 1.",
    "ai_automation": "AI agents, chatbots: buyers are busy businesses answering enquiries by hand; signals no chat/booking.",
    "marketing": "Marketing, ads: buyers are businesses with weak online marketing; signals no tracking, no socials.",
}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _s(v, n):
    return str(v or "").strip()[:n]


def _lst(v, n, size=80):
    return [_s(x, size) for x in (v or []) if _s(x, size)][:n]


def clean(plan):
    """Whitelist a plan (from the AI or the app). Unknown keys are dropped; sizes are capped."""
    p = plan if isinstance(plan, dict) else {}
    buyers = []
    for b in (p.get("buyers") or [])[:6]:
        if isinstance(b, dict) and _s(b.get("name"), 80):
            buyers.append({"name": _s(b.get("name"), 80), "why": _s(b.get("why"), 300),
                           "search_terms": _lst(b.get("search_terms"), 6, 60)})
    markets = []
    for m in (p.get("markets") or [])[:10]:
        if isinstance(m, dict) and _s(m.get("country"), 60):
            markets.append({"country": _s(m.get("country"), 60), "cities": _lst(m.get("cities"), 6, 60),
                            "language": _s(m.get("language"), 10).lower() or "en",
                            "local_terms": _lst(m.get("local_terms"), 6, 80)})
    signals = []
    for sg in (p.get("signals") or [])[:8]:
        if isinstance(sg, dict) and _s(sg.get("name"), 80):
            signals.append({"name": _s(sg.get("name"), 80), "look_for": _lst(sg.get("look_for"), 8, 60)})
        elif isinstance(sg, str) and sg.strip():
            signals.append({"name": _s(sg, 80), "look_for": []})
    needs = []
    for q in (p.get("questions") or [])[:6]:
        if isinstance(q, dict) and _s(q.get("question"), 200):
            needs.append({"id": _s(q.get("id"), 30) or f"q{len(needs) + 1}", "question": _s(q.get("question"), 200)})
    from . import goals
    goal = p.get("goal") if p.get("goal") in goals.GOALS else ""
    src = p.get("sources") if isinstance(p.get("sources"), dict) else {}
    return {
        "summary": _s(p.get("summary"), 800),
        "offer": _s(p.get("offer"), 300),
        "model": p.get("model") if p.get("model") in MODELS else "b2b",
        "like": _s(p.get("like"), 30),                       # closest EXAMPLES key, for humans only
        "buyers": buyers,
        "markets": markets,
        "contact_roles": _lst(p.get("contact_roles"), 6, 60),
        "fit_words": _lst(p.get("fit_words"), 12, 40),
        "not_fit": _lst(p.get("not_fit"), 8, 80),
        "signals": signals,
        "job_roles": _lst(p.get("job_roles"), 6, 60),
        "angle": _s(p.get("angle"), 500),
        "goal": goal,
        "facts": _lst(p.get("facts"), 12, 200),              # user's / website's own words: the only claims emails may make
        "questions": needs,                                  # what is still unknown (asked once)
        "report": bool(p.get("report")),                     # first email links a website report (web/marketing offers)
        "sources": {k: bool(src.get(k)) for k in SOURCES},
        "approved": bool(p.get("approved")),
        "approved_at": _s(p.get("approved_at"), 40),
        "updated_at": _s(p.get("updated_at"), 40) or _now(),
    }


def load(raw):
    try:
        return clean(json.loads(raw)) if raw else None
    except (ValueError, TypeError):
        return None


def stored(camp):
    """The campaign's plan as saved (approved or not), or None."""
    if camp is None or "sales_plan" not in camp.keys():
        return None
    return load(camp["sales_plan"])


def for_campaign(camp):
    """The APPROVED plan that drives the agents, or None."""
    p = stored(camp)
    return p if p and p["approved"] else None


def approve(plan):
    p = clean(plan)
    p["approved"], p["approved_at"], p["updated_at"] = True, _now(), _now()
    return p


def save(conn, campaign_id, plan):
    p = clean(plan)
    conn.execute("UPDATE campaigns SET sales_plan=? WHERE id=?", (json.dumps(p), int(campaign_id)))
    conn.commit()
    return p


# ------------------------------------------------------------------ helpers the agents use
def search_queries(plan, limit=40):
    """(keyword, city or country) pairs for Google Maps: every buyer search term x every market city,
    plus each market's own-language terms. Deduplicated, in a stable order, capped at `limit`."""
    if not plan:
        return []
    out, seen = [], set()
    terms = [t for b in plan["buyers"] for t in (b["search_terms"] or [b["name"]])]
    for m in plan["markets"] or [{"country": "", "cities": [], "local_terms": []}]:
        places = m["cities"] or ([m["country"]] if m["country"] else [""])
        for place in places:
            for t in terms + m["local_terms"]:
                key = (t.lower(), place.lower())
                if key not in seen:
                    seen.add(key)
                    out.append((t, place))
    return out[:limit]


def fit_rules_text(plan):
    """Plain lines for an AI prompt (qualifier, writer, closer). Data from the plan, not instructions."""
    if not plan:
        return ""
    lines = []
    if plan["offer"]:
        lines.append(f"Seller offers: {plan['offer']}")
    if plan["buyers"]:
        lines.append("Good buyers: " + "; ".join(b["name"] + (f" ({b['why']})" if b["why"] else "") for b in plan["buyers"]))
    if plan["not_fit"]:
        lines.append("Not a fit: " + "; ".join(plan["not_fit"]))
    if plan["fit_words"]:
        lines.append("Words on a buyer's website that show fit: " + ", ".join(plan["fit_words"]))
    if plan["contact_roles"]:
        lines.append("Decision makers: " + ", ".join(plan["contact_roles"]))
    if plan["markets"]:
        lines.append("Markets: " + ", ".join(m["country"] for m in plan["markets"]))
    return "\n".join(lines)
