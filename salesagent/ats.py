"""Open roles from the job board a company's own website links to (Greenhouse, Lever, Ashby, Workable).

These ATS publish each company's open roles as free, public, unauthenticated JSON (the same data their hosted job
boards show), with posting dates. Which board a company uses comes only from links/embeds on its OWN site, so we
never guess at other companies' boards. One request per company; fetched through net.fetch_page (SSRF guard).
Used by the auditor's hiring brief: real developer roles + how fresh the newest one is (FITS timing, score, brief).
"""
import logging
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

from . import net

log = logging.getLogger(__name__)

BOARDS = [
    ("greenhouse", re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?([A-Za-z0-9_-]+)")),
    ("lever", re.compile(r"jobs\.(?:eu\.)?lever\.co/([A-Za-z0-9_.-]+)")),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)")),
    ("workable", re.compile(r"apply\.workable\.com/([A-Za-z0-9_-]+)")),
]
FEEDS = {"greenhouse": "https://boards-api.greenhouse.io/v1/boards/{t}/jobs",
         "lever": "https://api.lever.co/v0/postings/{t}?mode=json",
         "ashby": "https://api.ashbyhq.com/posting-api/job-board/{t}",
         "workable": "https://apply.workable.com/api/v1/widget/accounts/{t}"}
NOT_TOKEN = {"embed", "jobs", "api", "v1", "postings", "js"}
DEV_ROLE = re.compile(r"\b(developer|engineer|engineering|programmer|devops|sre|full[ -]?stack|front[ -]?end|back[ -]?end|"
                      r"react|angular|vue|python|node|java|php|laravel|django|ruby|golang|mobile|ios|android|flutter|qa|"
                      r"tester|data engineer|software|web designer|ui/ux|ux designer|shopify|wordpress)\b", re.I)
CAREERS_LINK = re.compile(r"/(careers?|jobs|join(?:-us)?|work-with-us|hiring|open-positions)\b", re.I)


def find_board(html):
    """(ats, token) from links and embeds in this HTML, or None."""
    for ats, rx in BOARDS:
        for m in rx.finditer(html or ""):
            token = m.group(1).strip(".")
            if token.lower() not in NOT_TOKEN and len(token) <= 80:
                return ats, token
    return None


def careers_url(soup, base_url):
    """The company's own careers page (same site), if the homepage links one."""
    if soup is None:
        return None
    host = urlparse(base_url).hostname
    for a in soup.find_all("a", href=True):
        href = urljoin(base_url, a["href"])
        if urlparse(href).hostname == host and CAREERS_LINK.search(urlparse(href).path or ""):
            return href
    return None


def _ts(v):
    if v in (None, ""):
        return None
    try:
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v / 1000, timezone.utc)          # Lever: epoch milliseconds
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def parse(ats, data):
    """[{title, location, posted}] from one ATS's JSON."""
    try:
        if ats == "greenhouse":
            rows = [(j.get("title"), (j.get("location") or {}).get("name"), j.get("first_published") or j.get("updated_at"))
                    for j in data.get("jobs", [])]
        elif ats == "lever":
            rows = [(j.get("text"), (j.get("categories") or {}).get("location"), j.get("createdAt")) for j in data]
        elif ats == "ashby":
            rows = [(j.get("title"), j.get("location"), j.get("publishedAt")) for j in data.get("jobs", [])
                    if j.get("isListed", True)]
        else:
            rows = [(j.get("title"), j.get("city") or j.get("country"), j.get("published_on") or j.get("created_at"))
                    for j in data.get("jobs", [])]
    except (AttributeError, TypeError):
        return []
    return [{"title": " ".join(str(t).split())[:120], "location": str(loc or "")[:80], "posted": _ts(p)}
            for t, loc, p in rows[:500] if t]


def jobs(ats, token, fetch=None):
    """Open roles from the board, or [] if it can't be read."""
    fetch = fetch or net.fetch_page
    try:
        r = fetch(FEEDS[ats].format(t=token), timeout=12)
        if r.status_code >= 400:
            return []
        return parse(ats, r.json())
    except Exception as exc:
        log.info("ats: %s/%s not readable: %s", ats, token, exc)
        return []


def signal(found, now=None):
    """Developer roles, how fresh the newest is, and a 0-25 timing score (feeds FITS timing and the need score)."""
    now = now or datetime.now(timezone.utc)
    dev = [j for j in found if DEV_ROLE.search(j["title"])]
    dated = [(now - j["posted"]).days for j in dev if j["posted"]]
    newest = min(dated) if dated else None
    timing = 0 if not dev else 8 if newest is None else 25 if newest <= 14 else 18 if newest <= 30 else 10 if newest <= 60 else 4
    return {"dev_roles": list(dict.fromkeys(j["title"] for j in dev))[:8], "open_roles": len(found),
            "newest_days": newest, "timing": timing}
