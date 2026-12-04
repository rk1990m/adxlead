"""Agent 1 - Hunter: collects prospects from every enabled source."""
import logging

from . import db, net
from .sources import SOURCES

log = logging.getLogger(__name__)


def run(conn, cfg, only=None):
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
            if db.add_lead(conn, **row):
                n += 1
        log.info("Hunter: %s added %d new leads", name, n)
        added += n
    return added
