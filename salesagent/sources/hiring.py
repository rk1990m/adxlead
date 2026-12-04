"""Companies hiring developers: Remotive, RemoteOK and Hacker News 'Who is hiring'."""
import html
import logging
import re

from .. import net

log = logging.getLogger(__name__)

REMOTIVE_URL = "https://remotive.com/api/remote-jobs"
REMOTEOK_URL = "https://remoteok.com/api"
HN_SEARCH = "https://hn.algolia.com/api/v1/search_by_date"
HN_COMMENTS = "https://hn.algolia.com/api/v1/search"

URL_RE = re.compile(r"https?://[^\s\"'<>)]+")


def _matches(text, keywords):
    t = (text or "").lower()
    return any(k.lower() in t for k in keywords)


def from_remotive(keywords, limit):
    data = net.get(REMOTIVE_URL, params={"category": "software-dev", "limit": limit * 2}).json()
    for job in data.get("jobs", []):
        if not _matches(job.get("title"), keywords):
            continue
        yield {
            "company": job.get("company_name"),
            "signal": f"Hiring: {job.get('title')} ({job.get('candidate_required_location', 'remote')})",
            "signal_url": job.get("url"),
        }


def from_remoteok(keywords, limit):
    data = net.get(REMOTEOK_URL).json()
    for job in data[1:] if isinstance(data, list) else []:
        if not isinstance(job, dict) or not _matches(job.get("position"), keywords):
            continue
        yield {
            "company": job.get("company"),
            "signal": f"Hiring: {job.get('position')} ({job.get('location') or 'remote'})",
            "signal_url": job.get("url"),
        }


def parse_hn_comment(text):
    """HN posts usually start 'Company | Role | Location | ...'."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or "")).strip()
    first = text.split("\n")[0]
    parts = [p.strip() for p in first.split("|")]
    if len(parts) < 2 or not parts[0] or len(parts[0]) > 60:
        return None
    urls = URL_RE.findall(html.unescape(text))
    return {"company": parts[0], "role": " | ".join(parts[1:3]), "website": urls[0] if urls else None,
            "text": text}


def from_hackernews(keywords, limit):
    stories = net.get(HN_SEARCH, params={"tags": "story,author_whoishiring",
                                          "query": "who is hiring", "hitsPerPage": 1}).json()
    hits = stories.get("hits", [])
    if not hits:
        return
    story_id = hits[0]["objectID"]
    comments = net.get(HN_COMMENTS, params={"tags": f"comment,story_{story_id}",
                                            "hitsPerPage": 200}).json()
    for c in comments.get("hits", []):
        if c.get("parent_id") and str(c.get("parent_id")) != str(story_id):
            continue  # top-level posts only
        parsed = parse_hn_comment(c.get("comment_text"))
        if not parsed or not _matches(parsed["text"], keywords):
            continue
        yield {
            "company": parsed["company"],
            "website": parsed["website"],
            "signal": f"Hiring (HN Who is hiring): {parsed['role']}",
            "signal_url": f"https://news.ycombinator.com/item?id={c.get('objectID')}",
        }


def hunt(cfg):
    hcfg = cfg.get("hunter", {}).get("hiring", {})
    keywords = hcfg.get("keywords", ["developer", "engineer"])
    limit = int(hcfg.get("max_results", 40))
    seen = set()
    count = 0
    for fn in (from_hackernews, from_remotive, from_remoteok):
        try:
            for row in fn(keywords, limit):
                name = (row.get("company") or "").strip()
                if not name or name.lower() in seen:
                    continue
                seen.add(name.lower())
                row.update(source="hiring", niche="hiring developers")
                yield row
                count += 1
                if count >= limit:
                    return
        except Exception as exc:
            log.warning("hiring source %s failed: %s", fn.__name__, exc)
