"""Agent 2 - Auditor: checks each lead's website, finds a contact email and scores the lead."""
import logging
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

# Base score from why they are a lead (before website problems are added)
SOURCE_BASE = {"maps": 10, "hiring": 50, "funding": 50, "agency_reviews": 55}

# Weight for each website problem
WEIGHTS = {
    "unreachable": 30, "no_https": 15, "not_mobile": 20, "slow": 12, "outdated_copyright": 10,
    "no_title": 6, "no_meta_description": 6, "no_h1": 4, "old_jquery": 8, "flash": 15,
    "no_contact_form": 6, "images_no_alt": 4, "mixed_content": 6, "low_pagespeed": 12,
    "site_builder": 6, "no_website": 20,
}


def clean_emails(found, domain=None):
    out = []
    for e in found:
        e = e.lower().strip(".")
        if any(j in e for j in JUNK_EMAIL) or len(e) > 80:
            continue
        if e not in out:
            out.append(e)

    def rank(e):
        local, _, host = e.partition("@")
        own = 0 if domain and host.endswith(domain) else 1
        good = 0 if local.startswith(GOOD_PREFIXES) else 1
        return (own, good)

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
        if any(w in href.lower() or w in text for w in CONTACT_WORDS):
            full = urljoin(base_url, href)
            if urlparse(full).netloc == host and full not in links:
                links.append(full)
    return links[:3]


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
    return issues, facts, soup


def pagespeed(url):
    key = env("PAGESPEED_API_KEY")
    if not key:
        return None
    r = net.get("https://www.googleapis.com/pagespeedonline/v5/runPagespeed",
                params={"url": url, "strategy": "mobile", "key": key}, timeout=90)
    score = r.json().get("lighthouseResult", {}).get("categories", {}).get("performance", {}).get("score")
    return int(score * 100) if score is not None else None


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


def audit_lead(conn, lead, cfg):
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
    cached = master.cached_audit(conn, lead["company_id"]) if lead["company_id"] and website else None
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
            t0 = time.monotonic()
            r = net.fetch_page(website, timeout=timeout)
            elapsed = time.monotonic() - t0
            if r.status_code >= 400:
                issues.append({"code": "unreachable", "text": f"The website returns an error (HTTP {r.status_code})."})
            else:
                found, facts_html, soup = analyse_html(r.text, r.url, elapsed, slow_after)
                issues += found
                facts.update(facts_html)
                emails += extract_emails(r.text, soup)
                for link in contact_links(soup, r.url):
                    try:
                        emails += extract_emails(net.fetch_page(link, timeout=timeout).text)
                    except Exception:
                        pass
                if acfg.get("use_pagespeed"):
                    ps = pagespeed(r.url)
                    if ps is not None:
                        facts["pagespeed_mobile"] = ps
                        if ps < 50:
                            issues.append({"code": "low_pagespeed",
                                           "text": f"Google PageSpeed gives the mobile site {ps}/100."})
        except net.BlockedURL as exc:
            # internal/private address: never audit, never email
            db.update_lead(conn, lead["id"], fit_reason=f"blocked website address ({exc})")
            db.set_status(conn, lead["id"], "disqualified", "website address not allowed")
            return None
        except Exception as exc:
            issues.append({"code": "unreachable", "text": "The website did not load when we checked it."})
            facts["error"] = str(exc)[:200]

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
    score = score_lead(lead["source"], issues)
    db.save_audit(conn, lead["id"], score, issues, facts)
    update = {"status": "audited", "score": score, "email": emails[0] if emails else None}
    if not lead["audit_token"]:
        update["audit_token"] = secrets.token_urlsafe(9)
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
    return done
