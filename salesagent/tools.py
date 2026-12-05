"""Free public tools on the website (no sign-in): SPF/DKIM/DMARC checker, blacklist checker, website audit.

They reuse the checks the app already runs on mailboxes and leads. Nothing is stored. Every request is limited
per IP (LIMIT_PER_HOUR across all tools) and answers are cached for CACHE_SECONDS, so the tools can't be used
to hammer DNS lists or other people's websites. Websites are fetched only through net.fetch_page (SSRF guard).
"""
import ipaddress
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

from . import auditor, deliverability, net

LIMIT_PER_HOUR = 30
GLOBAL_PER_HOUR = 1500
CACHE_SECONDS = 600

# Public DNS blocklists that allow free lookups. Spamhaus is not queried (its free use excludes commercial
# services); the page links to Spamhaus's own checker instead.
IP_LISTS = [
    ("SpamCop", "bl.spamcop.net", "https://www.spamcop.net/bl.shtml"),
    ("PSBL", "psbl.surriel.com", "https://psbl.org/"),
    ("Mailspike", "bl.mailspike.net", "https://mailspike.org/"),
    ("UCEPROTECT level 1", "dnsbl-1.uceprotect.net", "https://www.uceprotect.net/en/rblcheck.php"),
    ("DroneBL", "dnsbl.dronebl.org", "https://dronebl.org/lookup"),
    ("s5h", "all.s5h.net", "https://www.usenix.org.uk/content/rbl.html"),
]
DOMAIN_LISTS = [
    ("SURBL", "multi.surbl.org", "https://www.surbl.org/surbl-analysis"),
]
MAX_IPS = 4
DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
SELECTOR_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")

_lock = threading.Lock()
_hits: dict = {}
_cache: dict = {}


class ToolError(Exception):
    """A problem to show the person (bad input, site unreachable)."""


class Limited(Exception):
    pass


def allow(ip):
    """Count one tool use for this IP. Raises Limited when the IP or the whole site is over its hourly limit."""
    t = time.time()
    with _lock:
        mine = [h for h in _hits.get(ip, []) if t - h < 3600]
        total = sum(1 for hs in _hits.values() for h in hs if t - h < 3600)
        if len(mine) >= LIMIT_PER_HOUR or total >= GLOBAL_PER_HOUR:
            raise Limited()
        _hits[ip] = mine + [t]
        if len(_hits) > 5000:               # forget idle IPs
            for k in [k for k, hs in _hits.items() if not hs or t - hs[-1] > 3600]:
                _hits.pop(k, None)


def cached(key, fn):
    t = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and t - hit[0] < CACHE_SECONDS:
            return hit[1]
    out = fn()
    with _lock:
        if len(_cache) > 2000:
            _cache.clear()
        _cache[key] = (t, out)
    return out


def clean_domain(text):
    """'https://www.Acme.com/about', 'you@acme.com' or 'acme.com' -> 'acme.com'. Raises ToolError if it isn't a domain."""
    s = (text or "").strip().lower()[:300]
    if "@" in s and "/" not in s:
        s = s.rpartition("@")[2]
    if "://" not in s:
        s = "http://" + s
    host = (urlparse(s).hostname or "").rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    if not DOMAIN_RE.match(host):
        raise ToolError("Enter a domain like yourbusiness.com.")
    return host


def _exists(domain):
    """True = the name exists, False = it doesn't (NXDOMAIN), None = DNS didn't answer."""
    import dns.exception
    import dns.resolver
    try:
        dns.resolver.resolve(domain, "SOA", lifetime=5)
        return True
    except dns.resolver.NXDOMAIN:
        return False
    except dns.resolver.NoAnswer:
        return True
    except (dns.resolver.NoNameservers, dns.exception.DNSException):
        return None


def require_domain(domain):
    """Stops before any check when the domain doesn't exist or DNS is down, so a DNS outage is never shown
    as 'record missing' or 'not listed'."""
    found = _exists(domain)
    if found is False:
        raise ToolError(f"{domain} doesn't seem to exist. Check the spelling.")
    if found is None:
        raise ToolError("We couldn't reach DNS for that domain just now. Try again in a minute.")


# ------------------------------------------------------------------ SPF / DKIM / DMARC
def dns_check(text, selector=""):
    domain = clean_domain(text)
    require_domain(domain)
    sel = (selector or "").strip().lower()
    if sel and not SELECTOR_RE.match(sel):
        raise ToolError("A DKIM selector has only letters, numbers, dots, dashes and underscores.")
    r = deliverability.check_domain(domain, selectors=[sel] if sel else ())
    if r["level"] == "unknown":
        raise ToolError("We couldn't read that domain's DNS just now. Try again in a minute.")
    if r.get("free"):
        r["summary"] = (f"{domain} is a free email service. Its records are managed by the provider, and free addresses "
                        "aren't suited to cold email. Check your own domain instead.")
    elif r["level"] == "bad":
        problems = [p for p in (not r["spf"]["ok"] and "SPF", not r["dmarc"]["ok"] and "DMARC", not r["mx"] and "MX") if p]
        r["summary"] = f"Needs fixing before you send email at volume: {', '.join(problems)}. The records to add are below."
    r.pop("limited", None)
    r["selector_tried"] = sel
    return r


# ------------------------------------------------------------------ blacklists
def _a_records(name, kind="A"):
    import dns.exception
    import dns.resolver
    try:
        return [r.to_text().rstrip(".") for r in dns.resolver.resolve(name, kind, lifetime=4)]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
        return []
    except dns.exception.DNSException:
        return None


def _listed(query, a=None):
    """True = listed, False = not listed, None = couldn't check (timeout, or the list refused our resolver)."""
    answers = (a or _a_records)(query)
    if answers is None:
        return None
    if not answers:
        return False
    codes = [ipaddress.ip_address(x) for x in answers if _is_ip(x)]
    if any(ipaddress.ip_address("127.0.0.2") <= c <= ipaddress.ip_address("127.0.0.254") for c in codes):
        return True
    return None                           # 127.0.0.1 / 127.255.255.x mean "query refused"


def _is_ip(x):
    try:
        ipaddress.ip_address(x)
        return True
    except ValueError:
        return False


def _public_v4(x):
    try:
        ip = ipaddress.ip_address(x)
    except ValueError:
        return False
    return ip.version == 4 and net.ip_allowed(str(ip))


def blacklist_check(text, a=None):
    """Checks a domain (its website and mail server IPs, plus the domain itself) or one IPv4 address."""
    look = a or _a_records
    s = (text or "").strip()
    targets = []                                  # (ip, what it is)
    domain = ""
    if _is_ip(s):
        if not _public_v4(s):
            raise ToolError("Enter a public IPv4 address, or a domain.")
        targets = [(s, "the address you entered")]
    else:
        domain = clean_domain(s)
        require_domain(domain)
        for ip in (look(domain) or [])[:2]:
            targets.append((ip, f"website ({domain})"))
        for mx in sorted(m.split()[-1].rstrip(".") for m in (look(domain, "MX") or []))[:2]:
            for ip in (look(mx) or [])[:1]:
                targets.append((ip, f"mail server ({mx})"))
        seen, uniq = set(), []
        for ip, what in targets:
            if _public_v4(ip) and ip not in seen:
                seen.add(ip)
                uniq.append((ip, what))
        targets = uniq[:MAX_IPS]

    jobs = []
    for ip, what in targets:
        rev = ".".join(reversed(ip.split(".")))
        jobs += [("ip", ip, what, name, zone, link, f"{rev}.{zone}") for name, zone, link in IP_LISTS]
    if domain:
        jobs += [("domain", domain, "domain", name, zone, link, f"{domain}.{zone}") for name, zone, link in DOMAIN_LISTS]
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda j: _listed(j[6], look if a else None), jobs))

    checks = [{"target": j[1], "what": j[2], "list": j[3], "link": j[5],
               "status": "listed" if res else ("clean" if res is False else "unknown")} for j, res in zip(jobs, results)]
    listed = [c for c in checks if c["status"] == "listed"]
    unknown = sum(1 for c in checks if c["status"] == "unknown")
    if not checks:
        summary = "We couldn't find a public IPv4 address for this domain to check."
    elif listed:
        names = ", ".join(sorted({f"{c['list']} ({c['target']})" for c in listed}))
        summary = f"Listed on {len(listed)} of {len(checks)} checks: {names}. Each list's page explains how to ask for removal."
    else:
        summary = f"Not listed on any of the {len(checks) - unknown} lists we could check."
    return {"query": domain or s, "level": "bad" if listed else ("ok" if checks and unknown < len(checks) else "unknown"),
            "summary": summary, "checks": checks, "ips": [{"ip": ip, "what": what} for ip, what in targets],
            "unknown": unknown}


# ------------------------------------------------------------------ website audit
GROUPS = [("Basics and trust", ["no_https", "mixed_content", "outdated_copyright", "flash", "old_jquery", "site_builder"]),
          ("Speed and mobile", ["slow", "not_mobile"]),
          ("Google search", ["no_title", "no_meta_description", "no_h1", "images_no_alt"]),
          ("Getting enquiries", ["no_contact_form", "no_chat", "no_online_booking", "no_whatsapp"]),
          ("Marketing", ["no_analytics", "no_social_links"])]
PASSED = {"no_https": "Uses HTTPS", "mixed_content": "No insecure files on the page", "outdated_copyright": "Footer year looks current",
          "flash": "No Flash", "old_jquery": "No old jQuery found", "site_builder": "Not on a limited site builder",
          "slow": "Homepage loads in under 3 seconds", "not_mobile": "Set up for mobile phones", "no_title": "Has a page title",
          "no_meta_description": "Has a meta description", "no_h1": "Has a main heading (H1)", "images_no_alt": "Images have alt text",
          "no_contact_form": "Has a form on the homepage", "no_chat": "Has live chat or a chatbot", "no_online_booking": "Visitors can book online",
          "no_whatsapp": "Has a WhatsApp link", "no_analytics": "Visitor tracking found", "no_social_links": "Links to social media"}


def website_audit(text, fetch=None):
    raw = (text or "").strip()[:500]
    if not raw:
        raise ToolError("Enter a website address.")
    clean_domain(raw)                              # rejects things that aren't a web address
    url = net.normalize_url(raw)
    t0 = time.monotonic()
    try:
        r = (fetch or net.fetch_page)(url, timeout=12)
    except net.BlockedURL:
        raise ToolError("That address can't be checked.")
    except Exception:
        raise ToolError("We couldn't open that website. Check the address, or try again in a minute.")
    elapsed = time.monotonic() - t0
    if r.status_code >= 400:
        raise ToolError(f"The website answered with an error (HTTP {r.status_code}), so there was nothing to check.")
    html = r.text or ""
    issues, facts, _ = auditor.analyse_html(html, r.url, elapsed, 3.0)
    found = {i["code"]: i["text"] for i in issues}
    groups = []
    for title, codes in GROUPS:
        groups.append({"title": title, "items": [
            {"code": c, "ok": c not in found, "text": found.get(c) or PASSED[c]} for c in codes]})
    total = sum(len(g["items"]) for g in groups)
    passed = sum(1 for g in groups for i in g["items"] if i["ok"])
    return {"url": r.url, "title": facts.get("title", "")[:200], "load_seconds": facts.get("load_seconds"),
            "platform": facts.get("platform", ""), "tech": auditor.detect_tech(html), "passed": passed, "total": total,
            "groups": groups}
