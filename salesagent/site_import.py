"""Fill a new campaign from the business's own website, and suggest who to find.

Pages are fetched with the SSRF guard (net.fetch_page). Claude only copies what the site says: no invented
facts, prices or results. Everything returned goes into the form for the owner to check and edit; nothing
is saved here.
"""
import logging
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from . import llm, net, pricing

log = logging.getLogger(__name__)
USEFUL = re.compile(r"pric|plan|package|rate|service|product|about|what-we-do|solutions|offer", re.I)


class ImportError_(Exception):
    pass


def _page(url):
    r = net.fetch_page(url, timeout=12, max_bytes=1_500_000)
    if not r.ok or "html" not in r.headers.get("content-type", "html"):
        raise ImportError_(f"{url} answered {r.status_code}")
    soup = BeautifulSoup(r.text, "html.parser")
    title = (soup.title.string or "").strip() if soup.title else ""
    meta = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
    site = soup.find("meta", attrs={"property": "og:site_name"})
    links = [(urljoin(r.url, a.get("href", "")), a.get_text(" ", strip=True)) for a in soup.find_all("a", href=True)]
    for t in soup(["script", "style", "noscript", "svg"]):
        t.decompose()
    return {"url": r.url, "title": title, "description": (meta.get("content") or "").strip() if meta else "",
            "site_name": (site.get("content") or "").strip() if site else "", "text": " ".join(soup.get_text(" ").split()),
            "links": links}


def read_site(url, max_pages=4):
    """Home page plus up to three pricing/services/about pages on the same site."""
    home = _page(net.normalize_url(url))
    host = urlparse(home["url"]).netloc
    pages, seen = [home], {home["url"].rstrip("/")}
    for href, text in home["links"]:
        u = href.split("#")[0].rstrip("/")
        if len(pages) >= max_pages:
            break
        if urlparse(u).netloc != host or u in seen or not USEFUL.search(u + " " + text):
            continue
        seen.add(u)
        try:
            pages.append(_page(u))
        except Exception as exc:
            log.info("site import: skipped %s (%s)", u, exc)
    return pages


def extract(url, cfg):
    """Returns a dict for the campaign form: company, website, one_liner, proof_points, call_to_action,
    ideal_customer, currency, price_list, targets, and `source` = which pages were read."""
    try:
        pages = read_site(url)
    except net.BlockedURL:
        raise ImportError_("That address can't be opened from here.")
    except Exception as exc:
        raise ImportError_(f"Couldn't open the website: {str(exc)[:160]}")
    home = pages[0]
    base = {"company": home["site_name"] or re.split(r"\s[|\-–—]\s", home["title"])[0][:80], "website": home["url"],
            "one_liner": home["description"][:300], "proof_points": [], "call_to_action": "", "ideal_customer": "",
            "currency": "USD", "price_list": [], "targets": {}, "source": [p["url"] for p in pages], "used_ai": False}
    if not llm.available():
        return base
    corpus = "\n\n".join(f"PAGE {p['url']}\nTITLE {p['title']}\n{p['text'][:5000]}" for p in pages)[:16000]
    prompt = f"""Below is the text of a business's website. Fill in a sales campaign for THIS business.
Copy only what the pages actually say. Never invent facts, numbers, clients, results or prices.
If the pages show no prices, return an empty price_list.

{corpus}

Return JSON:
{{"company": "business name",
 "one_liner": "what they sell and to whom, 1-2 plain sentences",
 "proof_points": ["up to 6 short facts stated on the site, e.g. guarantees, process, coverage"],
 "call_to_action": "a natural closing question for a cold email, e.g. Open to a quick call this week?",
 "ideal_customer": "who would buy this, 1-2 sentences, from what the site says",
 "currency": "ISO code of the prices shown, e.g. USD, INR",
 "price_list": [{{"name": "item or plan", "price": 0, "billing": "one_time|hourly|weekly|monthly|yearly", "description": "short"}}],
 "targets": {{"niches": ["business types that would buy, for a Google Maps search"], "job_terms": ["job titles a buying company might post"]}}}}"""
    try:
        out = llm.ask_json(prompt, model=cfg.get("model", "claude-haiku-5-5"), max_tokens=1500)
    except Exception as exc:
        log.warning("site import: Claude failed: %s", exc)
        return {**base, "warning": "Claude couldn't read the site, so only the basics were filled in."}
    try:
        plist = pricing.clean_price_list(out.get("price_list") or [])
    except ValueError:
        plist = []
    cur = str(out.get("currency") or "USD").upper()[:3]
    t = out.get("targets") or {}
    return {**base, "used_ai": True,
            "company": str(out.get("company") or base["company"])[:80],
            "one_liner": str(out.get("one_liner") or base["one_liner"])[:500],
            "proof_points": [str(x)[:200] for x in (out.get("proof_points") or [])][:6],
            "call_to_action": str(out.get("call_to_action") or "")[:200],
            "ideal_customer": str(out.get("ideal_customer") or "")[:600],
            "currency": cur if cur in pricing.CURRENCIES else "USD", "price_list": plist,
            "targets": {"niches": [str(x)[:60] for x in (t.get("niches") or [])][:8],
                        "job_terms": [str(x)[:60] for x in (t.get("job_terms") or [])][:6]}}


def suggest_targets(offer, ideal, markets, cfg):
    """Claude suggests who to find for this offer. markets: free text like 'UK and US cities'."""
    if not llm.available():
        raise ImportError_("AI suggestions are not available right now. Fill in who to find yourself, or try again later.")
    if not (offer or "").strip():
        raise ImportError_("Write what you sell first.")
    prompt = f"""We sell: {offer}
Ideal customer: {ideal or 'not given'}
Markets: {markets or 'not given; pick major English-speaking cities'}

Suggest who a cold-email agent should look for. Be specific and realistic; no explanations.
Return JSON: {{"niches": ["6-8 business types for a Google Maps search"],
 "cities": ["6-8 cities in the markets, written like 'Austin, TX' or 'Leeds, UK'"],
 "job_terms": ["3-5 job titles a company that needs this might be hiring for"],
 "hiring_keywords": ["3-5 short keywords for remote-job boards"],
 "ideal_customer": "1-2 sentences; include who is NOT a fit"}}"""
    try:
        out = llm.ask_json(prompt, model=cfg.get("model", "claude-haiku-5-5"), max_tokens=700)
    except Exception as exc:
        raise ImportError_(f"Claude couldn't make suggestions: {str(exc)[:120]}")
    clean = lambda k, n: [str(x).strip()[:60] for x in (out.get(k) or []) if str(x).strip()][:n]
    return {"niches": clean("niches", 8), "cities": clean("cities", 8), "job_terms": clean("job_terms", 5),
            "hiring_keywords": clean("hiring_keywords", 5), "ideal_customer": str(out.get("ideal_customer") or "")[:600]}


def parse_price_file(filename, data):
    """Excel (.xlsx) or CSV price list -> cleaned items. Columns are matched by name."""
    rows = []
    name = (filename or "").lower()
    if name.endswith(".xlsx"):          # .xlsm (macros) is refused by the upload vault
        import io
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise ImportError_("That Excel file can't be read. Save it as .xlsx and try again.")
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        header = [str(c or "").strip().lower() for c in next(it, [])][:50]
        rows = []
        for i, r in enumerate(it):                 # stop early: a tiny .xlsx can claim millions of rows
            if i >= 5000 or len(rows) >= 500:
                break
            r = r[:50]
            if any(v not in (None, "") for v in r):
                rows.append(dict(zip(header, r)))
        wb.close()
    elif name.endswith(".csv"):
        import csv
        import io
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig", "replace")))
        import itertools
        rows = [{(k or "").strip().lower(): v for k, v in list(r.items())[:50]} for r in itertools.islice(reader, 500)]
    else:
        raise ImportError_("Upload an Excel (.xlsx) or CSV file.")
    alias = {"name": ("name", "item", "service", "product", "plan", "package", "title"),
             "price": ("price", "amount", "rate", "cost", "fee", "usd", "inr"),
             "billing": ("billing", "period", "frequency", "per", "unit", "type", "recurring"),
             "description": ("description", "details", "detail", "notes", "includes", "what's included")}
    items = []
    for r in rows:
        pick = lambda f: next((r[k] for k in r if k and any(k == a or k.startswith(a) for a in alias[f]) and r[k] not in (None, "")), "")
        items.append({"name": pick("name"), "price": pick("price"), "billing": pick("billing") or "one_time", "description": pick("description")})
    if not any(i["name"] for i in items):
        raise ImportError_("No rows with a name column found. Use columns like: name, price, billing, description.")
    try:
        return pricing.clean_price_list(items)
    except ValueError as exc:
        raise ImportError_(str(exc))
