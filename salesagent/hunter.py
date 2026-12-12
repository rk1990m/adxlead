"""Agent 1 - Hunter: collects prospects from every enabled source."""
import json
import logging

import copy

from . import campaigns, db, master, net, plans, salesplan
from .sources import SOURCES
from .sources import maps as maps_source

log = logging.getLogger(__name__)


def run(conn, cfg, only=None, campaign_id=None, target=None, progress=None):
    """Hunt for every active campaign (or one), each with its own targets. New leads are tagged
    with the campaign whose search found them. With `target` (the campaign's Find leads button) one campaign that
    isn't stopped is searched until that many new leads were added or its searches run out."""
    ok = ("draft", "active", "paused") if campaign_id is not None and target else ("active",)
    camps = [c for c in campaigns.all_campaigns(conn) if c["status"] in ok and (campaign_id is None or c["id"] == campaign_id)]
    if not camps:
        return _run_one(conn, cfg, only, None) if campaign_id is None and not campaigns.all_campaigns(conn) else 0
    total = 0
    for c in camps:
        r = plans.rules(conn, c["account_id"] or 1)
        if r.get("expired"):
            continue                      # trial over: nothing new is found
        m = with_plan(campaigns.merged(cfg, c))
        want = int(target or 0)
        hc = m.get("hunter") or {}
        if not want and (hc.get("daily_auto") or hc.get("daily_leads")):  # the daily run: the campaign's own goal
            goal = auto_goal(conn, cfg, c) if hc.get("daily_auto") else int(hc["daily_leads"])
            want = min(goal, plans.find_cap(conn, c["account_id"] or 1, cfg))
            if want <= 0:
                log.info("Hunter: campaign %s has enough leads waiting for its mailboxes; no search today", c["id"])
                continue
        budget = {"left": want} if want else {"left": None}
        if want:
            m = scaled(m, want)
        total += _warm(conn, m, c, r, budget)
        if budget["left"] is not None and budget["left"] <= 0:
            continue
        if progress:
            progress(f"Found {total} so far, searching more...")
        total += (_trial_from_master(conn, m, c, r, budget) if r.get("search") is False
                  else _run_one(conn, m, only, c["id"], budget))
    from . import keyusage
    keyusage.flush(conn)
    return total


PLAN_QUERIES = 40           # Google Maps searches an approved Sales Plan adds per run (salesplan.search_queries)


def with_plan(cfg):
    """An approved Sales Plan (cfg["sales_plan"], set by campaigns.merged) adds targets AFTER the campaign's own:
    Google Maps keyword x place pairs (buyer search terms and each market's own-language terms; a place is a city,
    or the country when the plan names no city) as `maps.plan_searches`, and its job roles for the job boards as
    `job_boards.plan_terms` / `plan_countries` (only when the campaign set no search terms of its own).
    Without an approved plan the cfg is returned unchanged."""
    plan = cfg.get("sales_plan")
    h = cfg.get("hunter") or {}
    if not plan or not plan.get("approved") or h.get("_plan_applied"):
        return cfg
    cfg = copy.deepcopy(cfg)
    h = cfg.setdefault("hunter", {})
    h["_plan_applied"] = True
    src = plan.get("sources") or {}
    if src.get("maps"):
        pairs = [[kw, place] for kw, place in salesplan.search_queries(plan, PLAN_QUERIES) if kw and place]
        if pairs:
            h.setdefault("maps", {})["plan_searches"] = pairs
    jb = h.setdefault("job_boards", {})
    if src.get("job_boards") and plan.get("job_roles") and not jb.get("search_terms"):
        jb["plan_terms"] = list(plan["job_roles"])
        countries = [m["country"] for m in plan.get("markets") or [] if m.get("country")]
        if countries:
            jb["plan_countries"] = countries
    return cfg


def _plan_index(cfg):
    """(plan pairs, term -> who it is for) so each lead found by a plan search records what found it."""
    plan = cfg.get("sales_plan") or {}
    pairs = {(kw.lower(), place.lower()) for kw, place in cfg.get("hunter", {}).get("maps", {}).get("plan_searches") or []}
    terms = {}
    for b in plan.get("buyers") or []:
        for t in b.get("search_terms") or [b.get("name")]:
            if t:
                terms.setdefault(t.lower(), {"buyer": b.get("name")})
    for m in plan.get("markets") or []:
        for t in m.get("local_terms") or []:
            terms.setdefault(t.lower(), {"market": m.get("country"), "language": m.get("language"), "local": True})
    return pairs, terms


def _found_by(index, source, row):
    """JSON for leads.found_by when a Sales Plan search found this row, else None. Fills a missing country from the
    plan's place. Removes the source's private "_plan_*" keys from the row."""
    role, country = row.pop("_plan_role", None), row.pop("_plan_country", None)
    for k in [k for k in row if k.startswith("_")]:
        row.pop(k)
    if index is None:
        return None
    if role:
        return json.dumps({"plan": True, "source": source, "role": role, "place": country or ""})
    niche, city = row.get("niche") or "", row.get("city") or ""
    pairs, terms = index
    if source != "maps" or (niche.lower(), city.lower()) not in pairs:
        return None
    if not row.get("country"):
        row["country"] = maps_source.country_code(city)
    return json.dumps({"plan": True, "source": "maps", "term": niche, "place": city, **terms.get(niche.lower(), {})})


BACKLOG_DAYS = 2            # keep about this many days of first emails waiting, no more
DEFAULT_FIT = 0.3           # share of found leads that pass the checks, until a campaign has its own history


def fit_rate(conn, campaign_id):
    """Share of this campaign's checked leads that turned out a fit (0.1-1)."""
    r = conn.execute("SELECT SUM(status='disqualified'), SUM(status NOT IN ('new','audited','disqualified','skipped')) "
                     "FROM leads WHERE campaign_id=?", (campaign_id,)).fetchone()
    bad, good = int(r[0] or 0), int(r[1] or 0)
    if bad + good < 20:
        return DEFAULT_FIT
    return max(0.1, min(1.0, good / (bad + good)))


def auto_goal(conn, cfg, camp, now=None):
    """How many new leads to find today so the campaign's mailboxes always have about BACKLOG_DAYS of first emails
    to send, and never pile up leads they can't reach: (days x daily limit - leads already waiting) / fit rate."""
    from . import mailboxes, mailer
    boxes = [b for b in mailboxes.for_campaign(conn, camp) if b is not None and b["status"] == "active"]
    per_day = sum(mailboxes.daily_cap(conn, b, cfg, now) for b in boxes) if boxes else mailer.daily_cap(conn, cfg, now)
    waiting = conn.execute(
        "SELECT (SELECT COUNT(*) FROM leads WHERE campaign_id=? AND status IN ('new','audited','ready')) + "
        "(SELECT COUNT(*) FROM messages m JOIN leads l ON l.id=m.lead_id WHERE l.campaign_id=? AND m.kind='first' "
        "AND m.status IN ('draft','escalated','approved'))", (camp["id"], camp["id"])).fetchone()[0]
    need = BACKLOG_DAYS * per_day - int(waiting or 0)
    if need <= 0:
        return 0
    return int(-(-need // fit_rate(conn, camp["id"])))


def _room(budget):
    return budget is None or budget["left"] is None or budget["left"] > 0


def _took(budget):
    if budget is not None and budget["left"] is not None:
        budget["left"] -= 1


def scaled(cfg, target):
    """Bigger searches for the Find leads button: enough per business type x city (and per job title) to reach
    `target`, with room for the ones the quality check drops. Google Places gives at most 20 per search."""
    cfg = copy.deepcopy(cfg)
    h = cfg.setdefault("hunter", {})
    want = int(target * 1.5)
    maps = h.setdefault("maps", {})
    pairs = max(1, len(maps_source.all_searches(maps)))
    per = max(20, min(120, -(-want // pairs)))
    maps["per_search"] = max(int(maps.get("per_search", 20)), per)
    sc = maps.setdefault("scraper", {})
    sc["depth"] = max(int(sc.get("depth", 2)), min(10, -(-per // 20) + 1))
    jb = h.setdefault("job_boards", {})
    terms = max(1, len(jb.get("search_terms") or jb.get("plan_terms") or []))
    jb["results_per_search"] = max(int(jb.get("results_per_search", 15)), min(100, -(-want // terms)))
    jb["max_results"] = max(int(jb.get("max_results", 60)), want)
    for name in ("hiring", "funding"):
        h.setdefault(name, {})["max_results"] = max(int(h[name].get("max_results", 40)), want)
    return cfg


def _warm(conn, cfg, camp, r, budget=None):
    """First, businesses that showed interest in this kind of offer before (through anyone, long enough ago and ended,
    see master.warm_companies), matching this campaign's keywords. Added like any directory lead."""
    h = cfg.get("hunter", {})
    keywords = list(h.get("maps", {}).get("niches") or []) + list(h.get("job_boards", {}).get("search_terms") or [])
    places = list(h.get("maps", {}).get("cities") or [])
    limit = master.WARM_PER_RUN
    if r.get("search") is False:          # trial: inside its lead limit
        limit = min(limit, max(0, int(r.get("leads", 100)) - plans.leads_total(conn, camp["account_id"])))
    if budget is not None and budget["left"] is not None:
        limit = min(limit, budget["left"])
    if not limit or not keywords:
        return 0
    n = 0
    for co in master.warm_companies(conn, master.offer_category(cfg), keywords, camp["account_id"] or 1, places, limit=limit):
        kw = conn.execute("SELECT keyword, location FROM master_keywords WHERE company_id=? ORDER BY first_seen LIMIT 1",
                          (co["id"],)).fetchone()
        row = master.lead_row(conn, co, niche=kw["keyword"] if kw else None, city=None)
        row["campaign_id"] = camp["id"]
        if db.add_lead(conn, keyword=kw["keyword"] if kw else None, location=kw["location"] if kw else "", **row):
            n += 1
            _took(budget)
    if n:
        log.info("Hunter: campaign %s got %d leads that liked this kind of offer before", camp["id"], n)
    return n


def _trial_from_master(conn, cfg, camp, r, budget=None):
    """Trial accounts don't search: they get companies the master database already has for their targets, up to the
    trial's lead limit. Never the owner's leads, and never a company any account is talking to right now."""
    from .sequencer import ACTIVE
    room = max(0, int(r.get("leads", 100)) - plans.leads_total(conn, camp["account_id"]))
    if not room:
        return 0
    cfg = with_plan(cfg)          # an approved Sales Plan's searches too (answered from the master, never live)
    h = cfg.get("hunter", {})
    pairs = [tuple(p) for p in maps_source.all_searches(h.get("maps", {}))]
    pairs += [(t, "") for t in (h.get("job_boards", {}).get("search_terms") or h.get("job_boards", {}).get("plan_terms") or [])]
    marks = ",".join("?" * len(ACTIVE))
    if db.is_tenant(conn):     # a customer database: the owner's leads live in the attached platform database
        blocked = {row[0] for row in conn.execute("SELECT company_id FROM platform.leads WHERE company_id IS NOT NULL")}
        blocked |= {row[0] for row in conn.execute(
            f"SELECT company_id FROM leads WHERE company_id IS NOT NULL AND status IN ({marks})", ACTIVE)}
    else:
        blocked = {row[0] for row in conn.execute(
            f"SELECT l.company_id FROM leads l JOIN campaigns c ON c.id=l.campaign_id WHERE l.company_id IS NOT NULL "
            f"AND (c.account_id=1 OR l.status IN ({marks}))", ACTIVE)}
    n = 0
    for keyword, place in pairs:
        for co in master.companies_for(conn, keyword, place):
            if n >= room or not _room(budget):
                return n
            if co["id"] in blocked:
                continue
            row = master.lead_row(conn, co, niche=keyword, city=place or None)
            row["campaign_id"] = camp["id"]
            if db.add_lead(conn, keyword=keyword, location=place, **row):
                n += 1
                _took(budget)
                blocked.add(co["id"])
    log.info("Hunter: trial campaign %s got %d leads from the master database", camp["id"], n)
    return n


def _from_master(conn, cfg, campaign_id, budget=None):
    """Maps searches the master database already has (scraped in the last master.SEARCH_DAYS days) are
    answered from it; only the rest are scraped. Returns (leads added, cfg limited to the searches left)."""
    mcfg = cfg.get("hunter", {}).get("maps", {})
    pairs = maps_source.all_searches(mcfg)          # the campaign's own searches, then an approved plan's
    known = [p for p in pairs if master.recently_searched(conn, "maps", *p)]
    index = _plan_index(cfg) if mcfg.get("plan_searches") else None
    n = 0
    for niche, city in known:
        for co in master.companies_for(conn, niche, city):
            if not _room(budget):
                break
            row = master.lead_row(conn, co, niche=niche, city=city)
            if campaign_id:
                row["campaign_id"] = campaign_id
            fb = _found_by(index, "maps", row)
            if fb:
                row["found_by"] = fb
            if db.add_lead(conn, keyword=niche, location=city, **row):
                n += 1
                _took(budget)
    left = [list(p) for p in pairs if p not in known]
    cfg = copy.deepcopy(cfg)
    cfg.setdefault("hunter", {}).setdefault("maps", {})["searches"] = left
    if known:
        log.info("Hunter: %d searches answered from the master database (%d leads), %d to scrape", len(known), n, len(left))
    return n, cfg, left


def _run_one(conn, cfg, only, campaign_id, budget=None):
    added = 0
    cfg = with_plan(cfg)
    hcfg = cfg.get("hunter", {})
    index = _plan_index(cfg) if hcfg.get("_plan_applied") else None
    for name, fn in SOURCES.items():
        if only and name not in only:
            continue
        if not _room(budget):
            break
        if not hcfg.get(name, {}).get("enabled", True):
            continue
        n, scfg, left, found = 0, cfg, None, {}
        if name == "maps":
            n, scfg, left = _from_master(conn, cfg, campaign_id, budget)
            if not left:
                log.info("Hunter: maps added %d leads from the master database (campaign %s)", n, campaign_id or "-")
                added += n
                continue
        for row in fn(scfg):
            if row.get("niche") or row.get("city"):
                key = (row.get("niche") or "", row.get("city") or "")
                found[key] = found.get(key, 0) + 1
            website = net.normalize_url(row.get("website"))
            domain = net.domain_of(website)
            if net.is_platform(domain):
                website, domain = None, None
            row.update(website=website, domain=domain)
            if row.get("email"):
                row["email"] = row["email"].lower()
            if campaign_id:
                row["campaign_id"] = campaign_id
            fb = _found_by(index, name, row)
            if fb:
                row["found_by"] = fb
            if not _room(budget):
                continue          # enough: let the source finish so its searches are still recorded
            if db.add_lead(conn, **row):
                n += 1
                _took(budget)
        for niche, city in left or []:
            master.record_search(conn, "maps", niche, city, found.get((niche, city), 0))
        log.info("Hunter: %s added %d new leads (campaign %s)", name, n, campaign_id or "-")
        added += n
    return added
