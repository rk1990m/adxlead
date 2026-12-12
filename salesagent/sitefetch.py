"""Reading business websites for the audit and enrichment (auditor.fetch_site, the business-database scan).

Two ways (owner 2026-12-12: keep this server from being blocked by websites):
- Firecrawl, when the running account has a Firecrawl key (its own, or the platform's while customers may use it,
  config.key_source): the page is read by Firecrawl (only https://api.firecrawl.dev is called) and this server never
  connects to the website. If Firecrawl refuses the key (bad key, no credits) that key is left alone for an hour; any
  Firecrawl failure falls back to the polite direct read below, so audits keep working.
- Direct, politely: the site's robots.txt is read first (cached ROBOTS_HOURS) and followed for our user-agent token
  AdxLeadAuditor (RFC 9309: 4xx = no rules, 5xx = stay away); requests to one host are spaced GAP_SECONDS apart (or the
  site's Crawl-delay, at most MAX_DELAY); every request still goes through net.fetch_page (SSRF guard, size cap).
The Auditor reads only a few pages per site: home, up to auditor.MAX_CONTACT_PAGES team/contact pages, a careers page
and a products page. Counts go to keyusage (firecrawl own/platform, direct server).
"""
import hashlib
import logging
import threading
import time
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests

from . import keyusage, net
from .config import env, key_source

log = logging.getLogger(__name__)

FIRECRAWL = "https://api.firecrawl.dev/v2/scrape"
AGENT = "AdxLeadAuditor"            # the token in net.UA that robots.txt rules are matched against
GAP_SECONDS = 1.5
MAX_DELAY = 10.0
ROBOTS_HOURS = 6
KEY_REST_SECONDS = 3600
MAX_HOSTS = 5000

_lock = threading.Lock()
_robots = {}           # "scheme://host" -> (expires, RobotFileParser | "allow" | "deny")
_last = {}             # host -> monotonic time its next request may start
_bad_keys = {}         # sha256(key)[:16] -> monotonic time Firecrawl may be tried again


class RobotsDisallowed(requests.RequestException):
    """The site's robots.txt asks automated tools like ours not to read this page."""


class _FirecrawlDown(Exception):
    pass


class Page:
    """The few parts of a requests.Response the Auditor reads."""

    def __init__(self, text, status_code, url, via, seconds=0.0):
        self.text, self.status_code, self.url, self.via, self.fetch_seconds = text, status_code, url, via, seconds

    @property
    def ok(self):
        return self.status_code < 400


def reset():
    """Forget cached robots rules, pacing and resting keys (tests)."""
    with _lock:
        _robots.clear()
        _last.clear()
        _bad_keys.clear()


def fetch(url, timeout=15):
    """One website page: Firecrawl when a key is available, else a polite direct read. Raises net.BlockedURL for an
    internal address (never sent anywhere), RobotsDisallowed when robots.txt says no, or the request's own error."""
    url = net.normalize_url(url)
    net.check_url(url)
    if env("FIRECRAWL_API_KEY"):
        try:
            return _firecrawl(url, timeout)
        except _FirecrawlDown:
            pass
    return polite(url, timeout)


def _key_id(key):
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def _firecrawl(url, timeout):
    key, source = env("FIRECRAWL_API_KEY"), key_source("FIRECRAWL_API_KEY")
    kid = _key_id(key)
    with _lock:
        if _bad_keys.get(kid, 0) > time.monotonic():
            raise _FirecrawlDown()
    t0 = time.monotonic()
    try:
        r = net.post(FIRECRAWL, headers={"Authorization": f"Bearer {key}"},
                     json={"url": url, "formats": [{"type": "rawHtml"}], "onlyMainContent": False,
                           "timeout": int(min(60, max(5, timeout * 2)) * 1000)},
                     timeout=min(70, timeout * 2 + 10))
    except requests.RequestException as exc:
        log.info("firecrawl: request failed (%s); reading the site directly", type(exc).__name__)
        keyusage.record("firecrawl", source, failed=True)
        raise _FirecrawlDown() from None
    if r.status_code in (401, 402, 403):
        log.warning("firecrawl: key refused (HTTP %s); not used for an hour", r.status_code)
        with _lock:
            _bad_keys[kid] = time.monotonic() + KEY_REST_SECONDS
        keyusage.record("firecrawl", source, failed=True)
        raise _FirecrawlDown()
    try:
        body = r.json() if r.status_code == 200 else {}
    except ValueError:
        body = {}
    data = body.get("data") if isinstance(body, dict) and body.get("success") else None
    if not isinstance(data, dict):
        log.info("firecrawl: no page (HTTP %s); reading the site directly", r.status_code)
        keyusage.record("firecrawl", source, failed=True)
        raise _FirecrawlDown()
    meta = data.get("metadata") or {}
    html = str(data.get("rawHtml") or data.get("html") or "")[:net.MAX_BYTES]
    try:
        status = int(meta.get("statusCode") or 200)
    except (TypeError, ValueError):
        status = 200
    final = str(meta.get("url") or meta.get("sourceURL") or url)
    if urlparse(final).scheme not in ("http", "https"):
        final = url
    keyusage.record("firecrawl", source)
    return Page(html, status, final, "firecrawl", time.monotonic() - t0)


# ---------------------------------------------------------------- polite direct reads
def _wait_turn(host, delay):
    """Reserve this host's next slot and sleep until it comes."""
    with _lock:
        now = time.monotonic()
        start = max(now, _last.get(host, 0.0))
        if len(_last) > MAX_HOSTS:
            _last.clear()
        _last[host] = start + delay
    if start > now:
        time.sleep(start - now)


def _rules(scheme, host, timeout):
    base = f"{scheme}://{host}"
    with _lock:
        hit = _robots.get(base)
        if hit and hit[0] > time.monotonic():
            return hit[1]
    _wait_turn(host, GAP_SECONDS)
    try:
        r = net.fetch_page(base + "/robots.txt", timeout=min(timeout, 8), max_bytes=500_000)
        if r.status_code >= 500:
            rules = "deny"
        elif r.status_code >= 400:
            rules = "allow"
        else:
            rules = RobotFileParser()
            rules.parse((r.text or "").splitlines())
    except net.BlockedURL:
        raise
    except Exception:
        rules = "allow"            # no answer at all: the page request will show whether the site is up
    with _lock:
        if len(_robots) > MAX_HOSTS:
            _robots.clear()
        _robots[base] = (time.monotonic() + ROBOTS_HOURS * 3600, rules)
    return rules


def allowed(url, timeout=8):
    """(allowed, delay seconds) for a direct read of url under its site's robots.txt."""
    p = urlparse(url)
    rules = _rules(p.scheme, p.hostname or "", timeout)
    if rules == "deny":
        return False, GAP_SECONDS
    if rules == "allow":
        return True, GAP_SECONDS
    ok = rules.can_fetch(AGENT, url)
    try:
        cd = float(rules.crawl_delay(AGENT) or 0)
    except (TypeError, ValueError):
        cd = 0.0
    return ok, max(GAP_SECONDS, min(cd, MAX_DELAY))


def polite(url, timeout=15):
    """A direct read by this server that follows robots.txt and keeps a gap between requests to one host."""
    ok, delay = allowed(url, timeout)
    if not ok:
        raise RobotsDisallowed("the site's robots.txt asks automated tools not to read this page")
    _wait_turn(urlparse(url).hostname or "", delay)
    t0 = time.monotonic()
    r = net.fetch_page(url, timeout=timeout)
    r.via, r.fetch_seconds = "direct", time.monotonic() - t0
    keyusage.record("direct", "server")
    return r
