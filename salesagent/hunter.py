"""Agent 1 - Hunter: collects prospects from every enabled source."""
import logging

import copy

from . import campaigns, db, master, net
from .sources import SOURCES

log = logging.getLogger(__name__)


def run(conn, cfg, only=None, campaign_id=None):
    """Hunt for every active campaign (or one), each with its own targets. New leads are tagged
    with the campaign whose search found them."""
    camps = [c for c in campaigns.all_campaigns(conn) if c["status"] == "active" and (campaign_id is None or c["id"] == campaign_id)]
    if not camps:
        return _run_one(conn, cfg, only, None) if campaign_id is None and not campaigns.all_campaigns(conn) else 0
    return sum(_run_one(conn, campaigns.merged(cfg, c), only, c["id"]) for c in camps)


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
