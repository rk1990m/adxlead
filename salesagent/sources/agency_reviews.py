"""Clients unhappy with their agency, imported from CSV files.

Clutch and G2 block automated scraping, so export reviews yourself (or with an
Apify actor) and drop the CSV into data/imports/. Column names are flexible:
company/client, website/url, email, review/text, rating, agency.
Only reviews rated 3 or lower (or with no rating) are imported.
"""
import csv
import logging
from pathlib import Path

from ..config import ROOT

log = logging.getLogger(__name__)

ALIASES = {
    "company": ["company", "client", "client_company", "reviewer_company", "name"],
    "website": ["website", "client_website", "company_website", "domain"],
    "email": ["email", "contact_email"],
    "review": ["review", "text", "review_text", "comment", "cons"],
    "rating": ["rating", "score", "stars"],
    "agency": ["agency", "vendor", "provider", "reviewed_company"],
    "url": ["url", "review_url", "link"],
}


def _pick(row, field):
    lower = {k.strip().lower(): v for k, v in row.items() if k}
    for alias in ALIASES[field]:
        if lower.get(alias):
            return lower[alias].strip()
    return None


def parse_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            company = _pick(row, "company")
            if not company:
                continue
            rating = _pick(row, "rating")
            try:
                if rating and float(rating) > 3:
                    continue
            except ValueError:
                pass
            review = _pick(row, "review") or ""
            agency = _pick(row, "agency") or "their agency"
            yield {
                "source": "agency_reviews",
                "company": company,
                "website": _pick(row, "website"),
                "email": _pick(row, "email"),
                "niche": "unhappy agency client",
                "signal": f"Left a {rating or 'low'}-star review of {agency}: {review[:300]}",
                "signal_url": _pick(row, "url"),
            }


def hunt(cfg):
    acfg = cfg.get("hunter", {}).get("agency_reviews", {})
    folder = Path(acfg.get("csv_folder", "data/imports"))
    if not folder.is_absolute():
        folder = ROOT / folder
    folder.mkdir(parents=True, exist_ok=True)
    done = folder / "imported"
    for path in sorted(folder.glob("*.csv")):
        try:
            yield from parse_csv(path)
        except Exception as exc:
            log.warning("could not read %s: %s", path, exc)
            continue
        done.mkdir(exist_ok=True)
        path.rename(done / path.name)
