"""Agent 2 - Auditor: checks each lead's website, finds a contact email and scores the lead."""
import logging
import json
import re
import secrets
import time
from datetime import date
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from . import db, net, master
from .config import env

log = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
OBFUSCATED_RE = re.compile(
    r"([A-Za-z0-9._%+-]+)\s*[\[(]\s*at\s*[\])]\s*([A-Za-z0-9.-]+)\s*[\[(]\s*dot\s*[\])]\s*([A-Za-z]{2,})", re.I)
COPYRIGHT_RE = re.compile(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?(\d{4})", re.I)
JUNK_EMAIL = ("example.", "sentry", "wixpress", "domain.com", "email.com", "yourdomain", "@2x",
              ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", "godaddy", "noreply", "no-reply")
GOOD_PREFIXES = ("hello", "info", "contact", "hi", "team", "founder", "ceo", "sales", "office",
                 "enquiries", "inquiries", "admin")
CONTACT_WORDS = ("contact", "about", "team", "get-in-touch", "reach")
PEOPLE_WORDS = ("team", "people", "leadership", "management", "founder", "staff", "who-we-are", "meet", "our-story", "about")
MAX_CONTACT_PAGES = 3      # few pages per site: home, team/about, contact (owner 2026-12-12)

# Base score from why they are a lead (before website problems are added)
SOURCE_BASE = {"maps": 10, "hiring": 50, "funding": 50, "agency_reviews": 55}

# Weight for each website problem
WEIGHTS = {
    "unreachable": 30, "no_https": 15, "not_mobile": 20, "slow": 12, "outdated_copyright": 10,
    "no_title": 6, "no_meta_description": 6, "no_h1": 4, "old_jquery": 8, "flash": 15,
    "no_contact_form": 6, "images_no_alt": 4, "mixed_content": 6, "low_pagespeed": 12,
    "site_builder": 6, "no_website": 20,
    "no_chat": 10, "no_online_booking": 10, "no_whatsapp": 5, "no_analytics": 6, "no_social_links": 4,
}

# What each campaign can look for on a prospect's website. A campaign picks the ones that fit its offer
# (settings.auditor.checks); none picked = the website checks (the original behaviour).
CHECKS = {
    "website": ["no_https", "not_mobile", "slow", "low_pagespeed", "outdated_copyright", "no_title", "no_meta_description",
                "no_h1", "old_jquery", "flash", "site_builder", "images_no_alt", "mixed_content", "no_contact_form"],
    "automation": ["no_chat", "no_online_booking", "no_whatsapp", "no_contact_form"],
    "marketing": ["no_analytics", "no_social_links", "no_meta_description", "no_title", "slow", "not_mobile"],
    "hiring": ["hiring_brief"],        # not a website problem: roles they hire for + their tech (developer offers)
    "fit": ["fit"],                    # Sales Plan buyer fit: plan fit words / not-fit hints / signals on their own site
}
CHECK_LABELS = {
    "no_https": "No HTTPS", "not_mobile": "Not mobile friendly", "slow": "Slow homepage", "low_pagespeed": "Low PageSpeed score",
    "outdated_copyright": "Old copyright year", "no_title": "No page title", "no_meta_description": "No meta description",
    "no_h1": "No main heading", "old_jquery": "Old jQuery", "flash": "Uses Flash", "site_builder": "Basic site builder",
    "images_no_alt": "Images without alt text", "mixed_content": "Insecure files on HTTPS", "no_contact_form": "No contact form",
    "no_chat": "No live chat or chatbot", "no_online_booking": "No online booking", "no_whatsapp": "No WhatsApp link",
    "no_analytics": "No visitor tracking", "no_social_links": "No social media links",
    "hiring_brief": "Roles they are hiring for and their tech stack",
    "fit": "Fits your Sales Plan (buyer words, not-fit hints, buying signals)",
}
WEBSITE_CODES = set(CHECKS["website"]) | set(CHECKS["automation"]) | set(CHECKS["marketing"])
TECH = [("React", r"react|__next|_next/static|data-reactroot"), ("Next.js", r"__next|_next/static"), ("Vue", r"vue(\.min)?\.js|data-v-"),
        ("Angular", r"ng-version|angular"), ("WordPress", r"wp-content|wordpress"), ("Shopify", r"cdn\.shopify|shopify"),
        ("Wix", r"wix\.com|wixstatic"), ("Webflow", r"webflow"), ("Squarespace", r"squarespace"), ("Laravel", r"laravel"),
        ("Django", r"csrfmiddlewaretoken|django"), ("Ruby on Rails", r"rails|csrf-param"), ("HubSpot", r"hs-scripts|hubspot"),
        ("Stripe", r"js\.stripe\.com")]
ROLE_WORDS = [("React", r"\breact\b"), ("Node.js", r"\bnode(\.js)?\b"), ("Python", r"\bpython|django|flask|fastapi\b"),
              ("Full stack", r"full[- ]?stack"), ("Frontend", r"front[- ]?end"), ("Backend", r"back[- ]?end"),
              ("Mobile", r"\b(ios|android|flutter|react native|mobile)\b"), ("AI / LLM", r"\b(ai|llm|machine learning|ml engineer|gen ?ai)\b"),
              ("DevOps", r"devops|sre|kubernetes|aws"), ("Shopify", r"shopify"), ("WordPress", r"wordpress"),
              ("QA", r"\bqa\b|test engineer|quality assurance"), ("Data", r"data (engineer|analyst|scientist)"), ("UI/UX", r"ui/ux|ux|product design")]


def detect_tech(html_text):
    t = (html_text or "")[:400000]
    return [name for name, pat in TECH if re.search(pat, t, re.I)][:8]


def hiring_brief(lead, facts, fetch=None):
    """What a developer-supply offer needs to know: which roles, which tech, how fresh the signal is.
    When the company's site links a Greenhouse / Lever / Ashby / Workable board, its real open roles and dates."""
    text = f"{lead['signal'] or ''} {lead['niche'] or ''}"
    roles = [name for name, pat in ROLE_WORDS if re.search(pat, text, re.I)]
    out = {"roles": roles[:6], "tech": facts.get("tech", []), "signal": (lead["signal"] or "")[:300],
           "source": lead["source"], "found": lead["created_at"]}
    board = facts.get("ats") or {}
    if board.get("board") and board.get("token"):
        from . import ats
        sig = ats.signal(ats.jobs(board["board"], board["token"], fetch))
        out["ats"] = {"board": board["board"], **sig}
        for title in sig["dev_roles"]:
            roles += [name for name, pat in ROLE_WORDS if re.search(pat, title, re.I) and name not in roles]
        out["roles"] = roles[:6]
    return out


# ------------------------------------------------------------------ Sales Plan fit check
SITE_TEXT_MAX = 12000          # visible text kept with the shared base audit, so any campaign's fit check reuses it
PRODUCT_WORDS = ("product", "service", "catalog", "catalogue", "range", "what-we-do", "solutions", "shop", "store")
NO_SPACE_SCRIPT = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0e00-\u0e7f]")   # CJK, kana, hangul, Thai
FIT_SUFFIX = r"(?:s|es|r|rs|er|ers|d|ed|ing)?"


def visible_text(soup):
    """Readable page text (no scripts/styles), whitespace collapsed."""
    parts = (t for t in soup.find_all(string=True)
             if t.parent is not None and t.parent.name not in ("script", "style", "noscript", "template"))
    return " ".join(" ".join(parts).split())


def product_link(soup, base_url):
    """One products / services page on the company's own site, if the homepage links it."""
    host = urlparse(base_url).netloc
    for a in soup.find_all("a", href=True)[:400]:
        href, text = a["href"], (a.get_text() or "").lower()
        if any(w in href.lower() or w in text for w in PRODUCT_WORDS):
            full = urljoin(base_url, href).split("#")[0]
            if urlparse(full).netloc == host and full.rstrip("/") != base_url.rstrip("/"):
                return full
    return None


def _term_re(term):
    """Case-insensitive pattern for a plan word/phrase: whole words (any language), simple endings allowed
    (import -> imports/importer/importing). Scripts written without spaces (Chinese, Japanese, Thai) match as text."""
    words = term.split()
    if not words:
        return None
    if NO_SPACE_SCRIPT.search(term):
        return re.compile(r"\s*".join(re.escape(w) for w in words), re.I)
    body = r"\s+".join(re.escape(w) for w in words)
    return re.compile(r"(?<!\w)" + body + FIT_SUFFIX + r"(?!\w)", re.I)


def _find(term, text):
    rx = _term_re(term)
    return rx.search(text) if rx else None


def _snippet(text, m, size=160):
    start = max(0, m.start() - 60)
    out = " ".join(text[start:start + size].split())
    return out[:size]


def _not_fit_parts(hint):
    """'juice shops / cafes (consumers)' -> ['juice shops', 'cafes', 'consumers']: each part matched on its own."""
    parts = re.split(r"[,/;()\[\]]|\s+or\s+|\s+and\s+", hint or "", flags=re.I)
    return [p.strip(" .-") for p in parts if len(p.strip(" .-")) >= 3]


def fit_check(plan, text):
    """What the lead's own pages say against the campaign's approved Sales Plan.
    {"matched": [fit words found], "not_fit": [not-fit hints found], "signals": [{"name", "evidence"}], "score": 0-100}
    50 = nothing either way (unknown); fit words and signals raise it, not-fit hints lower it."""
    text = text or ""
    matched = [w for w in plan.get("fit_words") or [] if _find(w, text)]
    not_fit = []
    for hint in plan.get("not_fit") or []:
        hit = next((p for p in _not_fit_parts(hint) if _find(p, text)), None)
        if hit and hit not in not_fit:
            not_fit.append(hit)
    signals = []
    for sg in plan.get("signals") or []:
        for term in sg.get("look_for") or []:
            m = _find(term, text)
            if m:
                signals.append({"name": sg["name"], "evidence": _snippet(text, m)})
                break
    m, s, n = len(matched), len(signals), len(not_fit)
    score = 50 + min(36, 12 * m) + min(20, 10 * s) - min(50, 25 * n)
    if n and not m:
        score = min(score, 15)
    return {"matched": matched[:12], "not_fit": not_fit[:8], "signals": signals[:8], "score": max(0, min(100, score))}


def fit_points(facts):
    """-30..+30 added to a lead's score from the Sales Plan fit check (none without a plan = 0)."""
    fit = facts.get("fit") if isinstance(facts, dict) else None
    if not isinstance(fit, dict) or not isinstance(fit.get("score"), (int, float)):
        return 0
    return round((fit["score"] - 50) * 0.6)


NEED_BASE = {"job_boards": 60, "hiring": 60, "funding": 55, "agency_reviews": 45, "import": 40, "manual": 50, "maps": 30}


def score_need(lead, facts, emails):
    """Score for offers that aren't about the website: how strong and fresh the buying signal is, and whether
    we can reach a person. Website problems don't count here."""
    s = NEED_BASE.get(lead["source"], 35)
    brief = facts.get("hiring") or {}
    s += 10 if brief.get("roles") else 0
    fresh = (brief.get("ats") or {}).get("newest_days")
    if (brief.get("ats") or {}).get("dev_roles"):     # real open developer roles on their own job board
        s += 10 if fresh is not None and fresh <= 30 else 5
    s += 10 if emails else -20
    if emails:
        from .optout import kind
        s += 10 if kind(emails[0]) == "person" else 0
    s += 5 if lead["contact_name"] else 0
    s += fit_points(facts)                            # Sales Plan campaigns only (facts["fit"])
    return max(0, min(100, s))
ALWAYS = ("unreachable", "no_website")
ALL_CHECKS = sorted({c for group in CHECKS.values() for c in group})
CHAT_RE = re.compile(r"tawk\.to|intercom|drift\.com|crisp\.chat|tidio|livechatinc|zopim|zendesk.*(?:widget|chat)|"
                     r"hs-scripts|js\.hs-|freshchat|olark|chatbase|botpress|manychat|landbot|smartsupp|chatra", re.I)
BOOKING_RE = re.compile(r"calendly\.com|acuityscheduling|setmore|simplybook|booksy|zocdoc|opentable|resy\.com|fresha|"
                        r"squareup\.com/appointments|vagaro|mindbodyonline|youcanbook|cal\.com/|appointy|"
                        r"book (?:an |your )?(?:appointment|online|now)", re.I)
ANALYTICS_RE = re.compile(r"googletagmanager|google-analytics|gtag\(|fbq\(|connect\.facebook\.net|plausible\.io|"
                          r"clarity\.ms|hotjar|segment\.com|matomo", re.I)
SOCIAL_RE = re.compile(r"(?:facebook|instagram|linkedin|twitter|x|youtube|tiktok)\.com/[A-Za-z0-9_.-]+", re.I)


def campaign_checks(cfg):
    """The check codes this campaign wants (see CHECKS). An approved Sales Plan always adds the fit check."""
    picked = [c for c in (cfg.get("auditor", {}).get("checks") or []) if c in ALL_CHECKS]
    out = set(picked or CHECKS["website"])
    if plan_of(cfg):
        out.add("fit")
    return out


def plan_of(cfg):
    """The campaign's APPROVED Sales Plan (campaigns.for_lead puts it in cfg), or None."""
    plan = cfg.get("sales_plan") if isinstance(cfg, dict) else None
    return plan if isinstance(plan, dict) and plan.get("approved") else None


def clean_emails(found, domain=None):
    """Emails that belong to the company: its own domain, or a free mailbox (small shops use gmail). Another
    company's address on the page (e.g. the web designer in the footer) is dropped. Nothing is ever made up."""
    from .deliverability import FREE
    out = []
    for e in found:
        e = e.lower().strip(".")
        if any(j in e for j in JUNK_EMAIL) or len(e) > 80:
            continue
        host = e.partition("@")[2]
        if domain and not (host == domain or host.endswith("." + domain) or host in FREE):
            continue
        if e not in out:
            out.append(e)

    from .optout import SENIOR, kind

    def rank(e):
        """Own domain first; then a senior person (ceo@, founder@), then a named person (rohit@, j.smith@), then a
        shared inbox (info@, hello@ before odd ones). Only addresses the site shows - nothing is guessed."""
        local, _, host = e.partition("@")
        own = 0 if domain and host.endswith(domain) else 1
        tokens = set(re.split(r"[._\-+]+", local))
        who = 0 if tokens & SENIOR else 1 if kind(e) == "person" else 2
        good = 0 if local.startswith(GOOD_PREFIXES) else 1
        return (own, who, good)

    return sorted(out, key=rank)


def decode_cfemail(hex_str):
    """Cloudflare 'email protection' hides addresses as XOR-encoded hex."""
    try:
        data = bytes.fromhex(hex_str)
        return "".join(chr(b ^ data[0]) for b in data[1:])
    except (ValueError, IndexError):
        return ""


_mx_cache = {}


def has_mx(domain):
    """True if the domain can receive email. None if we cannot check (dnspython missing)."""
    if domain in _mx_cache:
        return _mx_cache[domain]
    try:
        import dns.resolver
    except ImportError:
        return None
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=8)
        ok = len(answers) > 0
    except Exception:
        ok = False
    _mx_cache[domain] = ok
    return ok


def extract_emails(html_text, soup=None):
    soup = soup or BeautifulSoup(html_text, "html.parser")
    found = []
    for el in soup.select("[data-cfemail]"):
        found.append(decode_cfemail(el["data-cfemail"]))
    for a in soup.select('a[href*="/cdn-cgi/l/email-protection#"]'):
        found.append(decode_cfemail(a["href"].split("#", 1)[1]))
    for a in soup.select('a[href^="mailto:"]'):
        found.append(a["href"][7:].split("?")[0])
    found += EMAIL_RE.findall(soup.get_text(" "))
    found += ["{}@{}.{}".format(*m) for m in OBFUSCATED_RE.findall(soup.get_text(" "))]
    return found


def contact_links(soup, base_url):
    host = urlparse(base_url).netloc
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        text = (a.get_text() or "").lower()
        if any(w in href.lower() or w in text for w in CONTACT_WORDS + PEOPLE_WORDS):
            full = urljoin(base_url, href).split("#")[0]
            if urlparse(full).netloc == host and full not in links and full.rstrip("/") != base_url.rstrip("/"):
                links.append(full)
    # team / about pages first: that is where people's own addresses are (rohit@, ceo@), then the contact page
    people = lambda u: 0 if any(w in u.lower() for w in PEOPLE_WORDS) else 1
    return sorted(links, key=people)[:MAX_CONTACT_PAGES]


SOCIAL_HOSTS = {"linkedin.com": "linkedin", "facebook.com": "facebook", "instagram.com": "instagram", "x.com": "x",
                "twitter.com": "x", "youtube.com": "youtube", "tiktok.com": "tiktok"}
SHARE_PATH = re.compile(r"/(sharer|share|intent|shareArticle|dialog|plugins|tr|hashtag|search|watch|embed|p/|reel/|status/)", re.I)


def social_links(soup):
    """The business's own social media pages linked from its site (one per network, no share buttons or posts)."""
    out = {}
    for a in soup.find_all("a", href=True)[:800]:
        href = a["href"].strip()
        m = re.match(r"https?://(?:[a-z]+\.)?([a-z]+\.com)(/[^\s\"'<>#?]*)", href, re.I)
        if not m:
            continue
        net_name = SOCIAL_HOSTS.get(m.group(1).lower())
        path = m.group(2)
        if not net_name or net_name in out or len(path.strip("/")) < 2 or SHARE_PATH.search(path):
            continue
        out[net_name] = f"https://{'www.' if net_name in ('linkedin', 'facebook', 'instagram', 'youtube') else ''}{m.group(1).lower()}{path.rstrip('/')}"[:200]
    return out


def phone_numbers(soup):
    """Phone numbers the site links with tel: (as published, digits and + only)."""
    out = []
    for a in soup.select("a[href^='tel:']")[:20]:
        num = re.sub(r"[^\d+]", "", a["href"][4:])
        if 7 <= len(num.lstrip("+")) <= 15 and num not in out:
            out.append(num)
    return out[:3]


GENERIC_TYPES = {"thing", "organization", "localbusiness", "corporation", "website", "webpage", "place", "brand",
                 "onlinebusiness", "onlinestore", "store", "professionalservice", "person", "postaladdress", "imageobject",
                 "breadcrumblist", "searchaction", "sitenavigationelement", "wpheader", "wpfooter", "collectionpage",
                 "aboutpage", "contactpage", "faqpage", "article", "blogposting", "product", "offer", "review", "event"}
PEOPLE_KEYS = ("founder", "founders", "employee", "employees", "member", "members", "ceo", "owner", "contactPoint")


def _ld_nodes(soup):
    """Every schema.org object in the page's JSON-LD blocks (an @graph is flattened)."""
    out = []

    def walk(v, depth=0):
        if depth > 6 or len(out) > 200:
            return
        if isinstance(v, list):
            for x in v[:50]:
                walk(x, depth + 1)
        elif isinstance(v, dict):
            out.append(v)
            if "@graph" in v:
                walk(v["@graph"], depth + 1)
    for tag in soup.find_all("script", attrs={"type": re.compile(r"^application/ld\+json$", re.I)})[:10]:
        try:
            walk(json.loads((tag.string or tag.get_text() or "")[:200000]))
        except (ValueError, TypeError):
            continue
    return out


def _ld_text(v, size=80):
    if isinstance(v, dict):
        v = v.get("name") or v.get("@value") or ""
    if isinstance(v, list):
        v = next((x for x in v if isinstance(x, str)), "")
    return " ".join(str(v or "").split())[:size] if isinstance(v, (str, int, float)) else ""


def _ld_types(node):
    t = node.get("@type")
    return [x for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)]


def _readable_type(t):
    t = t.rsplit("/", 1)[-1]
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", t).strip()[:60]


def business_details(soup):
    """What the business publishes about itself in schema.org JSON-LD (free, on its own pages):
    {type, city, country, phone, email, contact_name, contact_role}. Only filled keys are returned."""
    out = {}
    nodes = _ld_nodes(soup)
    orgs = [n for n in nodes if any(t.lower() not in ("person", "postaladdress", "website", "webpage", "breadcrumblist",
                                                      "imageobject", "searchaction")
                                    for t in _ld_types(n)) and (n.get("address") or n.get("telephone") or n.get("name"))]
    for n in orgs:
        types = [t for t in _ld_types(n) if t.lower() not in GENERIC_TYPES]
        if types and "type" not in out:
            out["type"] = _readable_type(types[0])
        addr = n.get("address")
        for a in (addr if isinstance(addr, list) else [addr]):
            if isinstance(a, dict):
                if a.get("addressLocality") and "city" not in out:
                    out["city"] = _ld_text(a["addressLocality"])
                if a.get("addressCountry") and "country" not in out:
                    out["country"] = _ld_text(a["addressCountry"], 60)
        if n.get("telephone") and "phone" not in out:
            num = re.sub(r"[^\d+()\-. ]", "", _ld_text(n["telephone"], 40)).strip()
            if 7 <= sum(ch.isdigit() for ch in num) <= 15:
                out["phone"] = num
        if n.get("email") and "email" not in out:
            e = _ld_text(n["email"], 120).lower().removeprefix("mailto:")
            if EMAIL_RE.fullmatch(e):
                out["email"] = e
        if "contact_name" not in out:
            for key in PEOPLE_KEYS:
                people = n.get(key)
                for p in (people if isinstance(people, list) else [people])[:5]:
                    if isinstance(p, dict) and "Person" in _ld_types(p) and _ld_text(p.get("name")):
                        name = _ld_text(p.get("name"), 80)
                        if 2 <= len(name.split()) <= 5 and not EMAIL_RE.search(name):
                            out["contact_name"] = name
                            role = _ld_text(p.get("jobTitle"), 80) or ("Founder" if key.startswith("founder") else "")
                            if role:
                                out["contact_role"] = role
                            break
                if "contact_name" in out:
                    break
    return {k: v for k, v in out.items() if v}


def analyse_html(html_text, final_url, elapsed, slow_after):
    """Pure function: returns (issues, facts) for a fetched homepage."""
    soup = BeautifulSoup(html_text, "html.parser")
    issues, facts = [], {"final_url": final_url, "load_seconds": round(elapsed, 2)}

    def add(code, text):
        issues.append({"code": code, "text": text})

    if not final_url.startswith("https://"):
        add("no_https", "The site does not use HTTPS, so browsers show it as 'Not secure'.")
    if not soup.find("meta", attrs={"name": re.compile("^viewport$", re.I)}):
        add("not_mobile", "The site is not set up for mobile phones (no responsive viewport).")
    if elapsed > slow_after:
        add("slow", f"The homepage took {elapsed:.1f}s to load (visitors leave after about 3s).")

    title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    facts["title"] = title
    if not title:
        add("no_title", "The homepage has no page title, which hurts Google rankings.")
    desc = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    if not desc or not (desc.get("content") or "").strip():
        add("no_meta_description", "There is no meta description, so Google picks random text for the search result.")
    if not soup.find("h1"):
        add("no_h1", "The homepage has no main heading (H1).")

    years = [int(y) for y in COPYRIGHT_RE.findall(html_text) if 1995 < int(y) <= date.today().year]
    if years:
        facts["copyright_year"] = max(years)
        if max(years) < date.today().year - 1:
            add("outdated_copyright", f"The footer still says © {max(years)}, so the site looks unmaintained.")

    m = re.search(r"jquery[.-]?(1\.\d+|2\.\d+)(?:\.\d+)?(?:\.min)?\.js", html_text, re.I)
    if m:
        add("old_jquery", f"The site loads an old jQuery version ({m.group(1)}) with known security issues.")
    if re.search(r"\.swf\b|application/x-shockwave-flash", html_text, re.I):
        add("flash", "The site still uses Flash, which no modern browser can show.")

    gen = soup.find("meta", attrs={"name": re.compile("^generator$", re.I)})
    generator = (gen.get("content") if gen else "") or ""
    for builder in ("Wix", "Squarespace", "Weebly", "GoDaddy", "Webflow", "WordPress", "Shopify", "Joomla"):
        if builder.lower() in generator.lower() or builder.lower() + ".com" in html_text.lower()[:20000]:
            facts["platform"] = builder
            break
    if facts.get("platform") in ("Wix", "Weebly", "GoDaddy"):
        add("site_builder", f"The site runs on {facts['platform']}, which limits speed, SEO and custom features.")

    if not soup.find("form"):
        add("no_contact_form", "There is no contact or enquiry form on the homepage.")
    imgs = soup.find_all("img")
    no_alt = [i for i in imgs if not (i.get("alt") or "").strip()]
    if imgs and len(no_alt) / len(imgs) > 0.5 and len(no_alt) >= 3:
        add("images_no_alt", f"{len(no_alt)} of {len(imgs)} images have no alt text (SEO and accessibility).")
    if final_url.startswith("https://") and re.search(r'(?:src|href)="http://[^"]+\.(?:js|css|png|jpg)', html_text):
        add("mixed_content", "Some files load over insecure HTTP on the HTTPS page (mixed content).")

    facts["has_chat"] = bool(CHAT_RE.search(html_text))
    if not facts["has_chat"]:
        add("no_chat", "There is no live chat or chatbot, so visitors after hours can't get answers.")
    facts["has_booking"] = bool(BOOKING_RE.search(html_text))
    if not facts["has_booking"]:
        add("no_online_booking", "Visitors can't book online; they have to call or email.")
    facts["has_whatsapp"] = bool(re.search(r"wa\.me/|api\.whatsapp\.com|whatsapp://", html_text, re.I))
    if not facts["has_whatsapp"]:
        add("no_whatsapp", "There is no WhatsApp link for quick questions.")
    facts["has_analytics"] = bool(ANALYTICS_RE.search(html_text))
    if not facts["has_analytics"]:
        add("no_analytics", "We found no visitor tracking (like Google Analytics), so the site's traffic isn't measured.")
    facts["socials"] = social_links(soup)
    facts["phones"] = phone_numbers(soup)
    facts["business"] = business_details(soup)
    facts["has_social"] = bool(facts["socials"]) or bool(SOCIAL_RE.search(html_text))
    if not facts["has_social"]:
        add("no_social_links", "The homepage doesn't link to any social media pages.")
    facts["checks_run"] = ALL_CHECKS
    return issues, facts, soup


def pagespeed(url):
    key = env("PAGESPEED_API_KEY")
    if not key:
        return None
    # The platform key travels in the query string, so a requests error text holds it ("...?key=AIza...").
    # Never let that text reach the audit facts (shared through the master, shown to customers) or the logs.
    try:
        r = net.get("https://www.googleapis.com/pagespeedonline/v5/runPagespeed",
                    params={"url": url, "strategy": "mobile", "key": key}, timeout=90)
        score = r.json().get("lighthouseResult", {}).get("categories", {}).get("performance", {}).get("score")
        return int(score * 100) if score is not None else None
    except Exception as exc:
        log.info("pagespeed not available (%s)", type(exc).__name__)
        return None


def guess_website(company, country=None, timeout=8):
    """For leads without a website (job posts, funding news) try company-name domains."""
    slug = re.sub(r"[^a-z0-9]", "", re.sub(r"\b(inc|ltd|llc|limited|corp|co|gmbh)\b\.?", "", company.lower()))
    if len(slug) < 3:
        return None
    tlds = [".com", ".io", ".co", ".ai", ".app"]
    if country == "GB":
        tlds.insert(1, ".co.uk")
    if country == "AU":
        tlds.insert(1, ".com.au")
    first = company.lower().split()[0]
    for tld in tlds:
        url = f"https://{slug}{tld}"
        try:
            r = net.fetch_page(url, timeout=timeout)
        except Exception:
            continue
        if r.ok and first in r.text[:30000].lower():
            return r.url
    return None


def score_lead(source, issues):
    score = SOURCE_BASE.get(source, 10) + sum(WEIGHTS.get(i["code"], 3) for i in issues)
    return max(0, min(100, score))


def fetch_site(website, timeout=15, slow_after=3.0, wanted=None, use_pagespeed=False):
    """Look at one business website: (issues, facts, emails found). The shared base audit: audit_lead and the
    laptop data worker (dataworker.py) both use it. Raises net.BlockedURL for an internal address.
    Pages are read through sitefetch: Firecrawl when the account has a key, else directly, following robots.txt."""
    from . import sitefetch
    wanted = set(wanted if wanted is not None else ALL_CHECKS)
    issues, facts, emails = [], {}, []
    try:
        r = sitefetch.fetch(website, timeout=timeout)
        # how long the site took; through Firecrawl that isn't the site's own speed, so no slow-site finding
        elapsed = getattr(r, "fetch_seconds", 0.0) if getattr(r, "via", "direct") == "direct" else 0.0
        if r.status_code >= 400:
            issues.append({"code": "unreachable", "text": f"The website returns an error (HTTP {r.status_code})."})
        else:
            found, facts_html, soup = analyse_html(r.text, r.url, elapsed, slow_after)
            facts_html["tech"] = detect_tech(r.text)
            if "hiring_brief" in wanted:          # their own job board, linked from their own site
                from . import ats
                board = ats.find_board(r.text)
                page = None if board else ats.careers_url(soup, r.url)
                if page:
                    try:
                        board = ats.find_board(sitefetch.fetch(page, timeout=timeout).text)
                    except Exception:
                        board = None
                if board:
                    facts_html["ats"] = {"board": board[0], "token": board[1]}
            issues += found
            facts.update(facts_html)
            emails += extract_emails(r.text, soup)
            texts = [visible_text(soup)]
            for link in contact_links(soup, r.url):
                try:
                    page = sitefetch.fetch(link, timeout=timeout)
                    psoup = BeautifulSoup(page.text, "html.parser")
                    emails += extract_emails(page.text, psoup)
                    texts.append(visible_text(psoup))
                    more = business_details(psoup)            # about / team pages often name the founder
                    facts["business"] = {**more, **(facts.get("business") or {})}
                except Exception:
                    pass
            if "fit" in wanted:               # a products / services page says what they buy and sell
                plink = product_link(soup, r.url)
                if plink:
                    try:
                        texts.append(visible_text(BeautifulSoup(sitefetch.fetch(plink, timeout=timeout).text,
                                                                "html.parser")))
                    except Exception:
                        pass
            # kept with the shared base audit so other campaigns' fit checks need no new fetch
            facts["site_text"] = "\n".join(t[:4000] for t in texts if t)[:SITE_TEXT_MAX]
            if use_pagespeed:
                ps = pagespeed(r.url)
                if ps is not None:
                    facts["pagespeed_mobile"] = ps
                    if ps < 50:
                        issues.append({"code": "low_pagespeed",
                                       "text": f"Google PageSpeed gives the mobile site {ps}/100."})
    except net.BlockedURL:
        raise
    except sitefetch.RobotsDisallowed:
        # the site asks tools like ours not to read it: no website findings (it may load fine for people)
        facts["robots_disallowed"] = True
        facts["error"] = "The site's robots.txt asks automated tools not to read it."
    except Exception as exc:
        issues.append({"code": "unreachable", "text": "The website did not load when we checked it."})
        facts["error"] = str(exc)[:200]
    return issues, facts, emails


def audit_lead(conn, lead, cfg):
    from . import campaigns
    cfg = campaigns.for_lead(conn, cfg, lead)
    acfg = cfg.get("auditor", {})
    timeout = acfg.get("timeout_seconds", 15)
    slow_after = acfg.get("slow_page_seconds", 3.0)
    issues, facts = [], {}
    website = lead["website"]

    if not website and lead["source"] != "maps":
        website = guess_website(lead["company"], lead["country"])
        if website:
            facts["website_guessed"] = True
            domain = net.domain_of(website)
            if conn.execute("SELECT 1 FROM leads WHERE domain=? AND id<>? AND campaign_id IS ?",
                            (domain, lead["id"], lead["campaign_id"])).fetchone():
                db.update_lead(conn, lead["id"], status="skipped")  # duplicate of another lead
                return None
            db.update_lead(conn, lead["id"], website=website, domain=domain)

    emails = []
    wanted = campaign_checks(cfg)
    cached = master.cached_audit(conn, lead["company_id"]) if lead["company_id"] and website else None
    if cached and not wanted <= set(cached["facts"].get("checks_run") or CHECKS["website"]):
        cached = None      # saved before this kind of check existed: look at the site again
    if cached:
        # another search (maybe another user's) checked this website recently: reuse it, don't fetch again
        issues, facts = cached["issues"], dict(cached["facts"], from_cache=cached["audited_at"])
        emails += [r["email"] for r in conn.execute(
            "SELECT email FROM master_emails WHERE company_id=? AND status!='invalid' ORDER BY status='valid' DESC, id",
            (lead["company_id"],))]
    elif not website:
        issues.append({"code": "no_website", "text": "We could not find a website for this company."})
    else:
        try:
            got_issues, got_facts, got_emails = fetch_site(website, timeout, slow_after, wanted, acfg.get("use_pagespeed"))
            issues += got_issues
            facts.update(got_facts)
            emails += got_emails
        except net.BlockedURL as exc:
            # internal/private address: never audit, never email
            db.update_lead(conn, lead["id"], fit_reason=f"blocked website address ({exc})")
            db.set_status(conn, lead["id"], "disqualified", "website address not allowed")
            return None

    business = facts.get("business") or {}               # what the site says about itself (schema.org JSON-LD)
    if business.get("email"):
        emails.append(business["email"])
    if lead["email"]:
        emails.insert(0, lead["email"])  # e.g. found by the Google Maps scraper
    emails = clean_emails(emails, lead["domain"] or net.domain_of(website))
    if cfg.get("auditor", {}).get("verify_mx", True):
        checked = [(e, has_mx(e.split("@")[1])) for e in emails]
        bad = [e for e, ok in checked if ok is False]
        if bad:
            facts["emails_rejected_no_mx"] = bad[:5]
        emails = [e for e, ok in checked if ok is not False]
    emails = [e for e in emails if master.email_status(conn, e) != "invalid"]   # bounced for someone before
    if lead["company_id"]:
        for e in emails:
            master.add_email(conn, lead["company_id"], e, "website")
        if website and not cached and not facts.get("error"):
            master.save_audit(conn, lead["company_id"], issues, facts)
    facts["emails_found"] = emails[:5]
    issues = [i for i in issues if i["code"] in wanted or i["code"] in ALWAYS]   # only what this campaign sells
    if "hiring_brief" in wanted:
        facts["hiring"] = hiring_brief(lead, facts)
    plan = plan_of(cfg)
    if plan:
        # the plan's buyer words / not-fit hints / signals on their own pages (+ the listing: Maps category, job title)
        listing = " ".join(str(lead[k] or "") for k in ("niche", "signal") if k in lead.keys())
        facts["fit"] = fit_check(plan, f"{facts.get('title') or ''}\n{listing}\n{facts.get('site_text') or ''}")
        if not plan.get("report"):
            # not a website offer: website defects are neither scored nor kept for the emails
            issues = [i for i in issues if i["code"] not in WEBSITE_CODES]
    if plan and not plan.get("report"):
        score = score_need(lead, facts, emails)      # buyer fit + signals + reachability
    elif wanted & WEBSITE_CODES:
        score = max(0, min(100, score_lead(lead["source"], issues) + fit_points(facts)))
    else:
        score = score_need(lead, facts, emails)      # offers like developers: signal strength, not website flaws
    facts.pop("site_text", None)                     # page text stays in the shared audit only
    db.save_audit(conn, lead["id"], score, issues, facts)
    update = {"status": "audited", "score": score, "email": emails[0] if emails else None}
    socials = facts.get("socials") or {}
    if socials:
        update["socials"] = json.dumps(socials)
    if not lead["phone"] and facts.get("phones"):
        update["phone"] = facts["phones"][0]
    if lead["company_id"] and (socials or facts.get("phones")):
        master.save_contacts(conn, lead["company_id"], socials, (facts.get("phones") or [None])[0])
    for col, key in (("city", "city"), ("country", "country"), ("phone", "phone"), ("contact_name", "contact_name")):
        if business.get(key) and not lead[col] and col not in update:
            update[col] = business[key]
    if update.get("contact_name") and business.get("contact_role") and not lead["contact_role"]:
        update["contact_role"] = business["contact_role"]
    if lead["company_id"] and business:
        master.fill_details(conn, lead["company_id"], business)
    if not lead["audit_token"]:
        update["audit_token"] = secrets.token_urlsafe(16)
        db.register_token(conn, update["audit_token"], "audit")
    db.update_lead(conn, lead["id"], **update)
    db.log_event(conn, lead["id"], "audited", f"score {score}, {len(issues)} issues, email: {update['email'] or 'none'}")
    return score


def run(conn, cfg, limit=50):
    rows = conn.execute("SELECT * FROM leads WHERE status='new' ORDER BY id LIMIT ?", (limit,)).fetchall()
    done = 0
    for lead in rows:
        try:
            audit_lead(conn, lead, cfg)
            done += 1
        except Exception as exc:
            log.warning("audit failed for %s: %s", lead["company"], exc)
    log.info("Auditor: audited %d leads", done)
    from . import keyusage
    keyusage.flush(conn)
    return done
