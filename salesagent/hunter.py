"""Agent 1 - Hunter: collects prospects from every enabled source."""
import logging

from . import campaigns, db, net
from .sources import SOURCES

log = logging.getLogger(__name__)


def run(conn, cfg, only=None, campaign_id=None):
    """Hunt for every active campaign (or one), each with its own targets. New leads are tagged
    with the campaign whose search found them."""
    camps = [c for c in campaigns.all_campaigns(conn) if c["status"] == "active" and (campaign_id is None or c["id"] == campaign_id)]
    if not camps:
        return _run_one(conn, cfg, only, None) if campaign_id is None and not campaigns.all_campaigns(conn) else 0
    return sum(_run_one(conn, campaigns.merged(cfg, c), only, c["id"]) for c in camps)


def _run_one(conn, cfg, only, campaign_id):
    added = 0
    hcfg = cfg.get("hunter", {})
    for name, fn in SOURCES.items():
        if only and name not in only:
            continue
        if not hcfg.get(name, {}).get("enabled", True):
            continue
        n = 0
        for row in fn(cfg):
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
        log.info("Hunter: %s added %d new leads (campaign %s)", name, n, campaign_id or "-")
        added += n
    return added
