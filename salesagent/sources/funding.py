"""Newly funded startups from news RSS feeds."""
import logging
import re
import xml.etree.ElementTree as ET

from .. import net

log = logging.getLogger(__name__)

VERBS = r"(raises|lands|secures|closes|bags|nabs|snags|gets|scores|picks up|announces|banks)"
TITLE_RE = re.compile(rf"^(?P<company>.+?)\s+{VERBS}\b", re.I)
AMOUNT_RE = re.compile(r"[$£€]\s?\d+(?:\.\d+)?\s?(?:million|billion|[MBK]\b)?", re.I)
DESCRIPTORS = {"startup", "start-up", "company", "platform", "firm", "maker", "provider", "app",
               "developer", "unicorn", "scaleup", "scale-up", "specialist", "giant"}


def parse_title(title):
    """'Acme raises $5M to ...' -> ('Acme', '$5M'). Returns None if not a funding headline."""
    m = TITLE_RE.match(title.strip())
    if not m:
        return None
    company = m.group("company")
    company = re.sub(r"^(exclusive|breaking)\s*[:\-]\s*", "", company, flags=re.I)
    # 'Fintech startup Acme' -> 'Acme'
    words = company.split()
    idx = [i for i, w in enumerate(words) if w.lower().strip(",") in DESCRIPTORS]
    if idx and idx[-1] < len(words) - 1:
        company = " ".join(words[idx[-1] + 1:])
    amount = AMOUNT_RE.search(title)
    if not amount:
        return None
    return company.strip(" ,'\""), amount.group(0)


def parse_feed(xml_text):
    root = ET.fromstring(xml_text)
    for item in root.iter("item"):
        yield {
            "title": (item.findtext("title") or "").strip(),
            "link": (item.findtext("link") or "").strip(),
        }


def hunt(cfg):
    fcfg = cfg.get("hunter", {}).get("funding", {})
    limit = int(fcfg.get("max_results", 30))
    count = 0
    for feed in fcfg.get("feeds", []):
        try:
            items = list(parse_feed(net.fetch_page(feed).text))
        except Exception as exc:
            log.warning("feed %s failed: %s", feed, exc)
            continue
        for it in items:
            parsed = parse_title(it["title"])
            if not parsed:
                continue
            company, amount = parsed
            yield {
                "source": "funding",
                "company": company,
                "niche": "recently funded startup",
                "signal": f"Raised {amount}: {it['title']}",
                "signal_url": it["link"],
            }
            count += 1
            if count >= limit:
                return
