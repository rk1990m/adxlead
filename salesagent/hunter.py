"""Agent 1 - Hunter: collects prospects from every enabled source."""
import logging

import copy

from . import campaigns, db, master, net, plans
from .sources import SOURCES

log = logging.getLogger(__name__)


def run(conn, cfg, only=None, campaign_id=None):
    """Hunt for every active campaign (or one), each with its own targets. New leads are tagged
    with the campaign whose search found them."""
    camps = [c for c in campaigns.all_campaigns(conn) if c["status"] == "active" and (campaign_id is None or c["id"] == campaign_id)]
    if not camps:
        return _run_one(conn, cfg, only, None) if campaign_id is None and not campaigns.all_campaigns(conn) else 0
    total = 0
    for c in camps:
        r = plans.rules(conn, c["account_id"] or 1)
        if r.get("expired"):
            continue                      # trial over: nothing new is found
        m = campaigns.merged(cfg, c)
        total += _warm(conn, m, c, r)
        total += _trial_from_master(conn, m, c, r) if r.get("search") is False else _run_one(conn, m, only, c["id"])
    return total


def _warm(conn, cfg, camp, r):
    """First, businesses that showed interest in this kind of offer before (through anyone, long enough ago and ended,
    see master.warm_companies), matching this campaign's keywords. Added like any directory lead."""
    h = cfg.get("hunter", {})
    keywords = list(h.get("maps", {}).get("niches") or []) + list(h.get("job_boards", {}).get("search_terms") or [])
    places = list(h.get("maps", {}).get("cities") or [])
    limit = master.WARM_PER_RUN
    if r.get("search") is False:          # trial: inside its lead limit
        limit = min(limit, max(0, int(r.get("leads", 100)) - plans.leads_total(conn, camp["account_id"])))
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
    if n:
        log.info("Hunter: campaign %s got %d leads that liked this kind of offer before", camp["id"], n)
    return n


def _trial_from_master(conn, cfg, camp, r):
    """Trial accounts don't search: they get companies the master database already has for their targets, up to the
    trial's lead limit. Never the owner's leads, and never a company any account is talking to right now."""
    from .sequencer import ACTIVE
    room = max(0, int(r.get("leads", 100)) - plans.leads_total(conn, camp["account_id"]))
    if not room:
        return 0
    h = cfg.get("hunter", {})
    pairs = [(n, c) for c in (h.get("maps", {}).get("cities") or []) for n in (h.get("maps", {}).get("niches") or [])]
    pairs += [(t, "") for t in (h.get("job_boards", {}).get("search_terms") or [])]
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
            if n >= room:
                return n
            if co["id"] in blocked:
                continue
            row = master.lead_row(conn, co, niche=keyword, city=place or None)
            row["campaign_id"] = camp["id"]
            if db.add_lead(conn, keyword=keyword, location=place, **row):
                n += 1
                blocked.add(co["id"])
    log.info("Hunter: trial campaign %s got %d leads from the master database", camp["id"], n)
    return n


def _from_master(conn, cfg, campaign_id):
    """Maps searches the master database already has (scraped in the last master.SEARCH_DAYS days) are
    answered from it; only the rest are scraped. Returns (leads added, cfg limited to the searches left)."""
    mcfg = cfg.get("hunter", {}).get("maps", {})
    pairs = [(n, c) for c in mcfg.get("cities", []) for n in mcfg.get("niches", [])]
    known = [p for p in pairs if master.recently_searched(conn, "maps", *p)]
    n = 0
    for niche, city in known:
        for co in master.companies_for(conn, niche, city):
            row = master.lead_row(conn, co, niche=niche, city=city)
            if campaign_id:
                row["campaign_id"] = campaign_id
            if db.add_lead(conn, keyword=niche, location=city, **row):
                n += 1
    left = [list(p) for p in pairs if p not in known]
    cfg = copy.deepcopy(cfg)
    cfg.setdefault("hunter", {}).setdefault("maps", {})["searches"] = left
    if known:
        log.info("Hunter: %d searches answered from the master database (%d leads), %d to scrape", len(known), n, len(left))
    return n, cfg, left


def _run_one(conn, cfg, only, campaign_id):
    added = 0
    hcfg = cfg.get("hunter", {})
    for name, fn in SOURCES.items():
        if only and name not in only:
            continue
        if not hcfg.get(name, {}).get("enabled", True):
            continue
        n, scfg, left, found = 0, cfg, None, {}
        if name == "maps":
            n, scfg, left = _from_master(conn, cfg, campaign_id)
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
            if db.add_lead(conn, **row):
                n += 1
        for niche, city in left or []:
            master.record_search(conn, "maps", niche, city, found.get((niche, city), 0))
        log.info("Hunter: %s added %d new leads (campaign %s)", name, n, campaign_id or "-")
        added += n
    return added
