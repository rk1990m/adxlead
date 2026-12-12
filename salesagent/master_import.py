"""Admin: put a list of businesses straight into the master database, without a campaign.

The owner collects a list themselves (for example a Google Maps export from a browser extension) and uploads the CSV
in Admin > Business database. Each row becomes a master company (found once, like any search result); no lead is made
and nobody is emailed. With a keyword and place given, the import counts as that Maps search, so for
master.SEARCH_DAYS a user's search for the same keyword + place is answered from the master (hunter._from_master).

`scan` then looks at the websites of master companies that have no recent audit (auditor.fetch_site: the same base
audit as the Hunter's, SSRF-guarded, one site at a time with a pause) and saves emails, phone, socials, the audit and
what the site publishes about itself in schema.org JSON-LD (city, country, type, contact person; empty fields only),
so leads made from these companies later start with their contact details.
"""
import csv
import io
import json
import re
import time
from datetime import datetime, timedelta, timezone

from . import auditor, master, net

MAX_ROWS = 20000               # rows read from one file
SCAN_MAX = 1000                # websites per "Scan websites" press (the job must end well inside worker.STUCK_AFTER)
SCAN_PAUSE = 1.0               # seconds between two websites
RETRY_DAYS = 7                 # a website that failed is tried again after this

ALIASES = {                    # our own CSV names, then the column names common Maps export tools use
    "company": ["company", "company name", "business", "business name", "name", "title", "place name", "client"],
    "website": ["website", "url", "domain", "site", "web", "website url"],
    "email": ["email", "e-mail", "contact email", "emails"],
    "phone": ["phone", "telephone", "phone number", "phones", "mobile"],
    "address": ["address", "full address", "street", "street address"],
    "city": ["city", "town", "location"],
    "country": ["country", "country code"],
    "category": ["category", "categories", "type", "main category", "business type"],
    "contact_name": ["contact", "contact name", "contact person", "full name", "owner", "owner name"],
    "contact_role": ["role", "job title", "title of contact", "designation"],
}
EMAIL_RE = re.compile(r"^[a-z0-9._%+-]{1,64}@[a-z0-9.-]{1,190}\.[a-z]{2,24}$")


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _line(text, size):
    return " ".join(str(text or "").split())[:size]


def parse(text):
    """CSV text -> rows {company, website, email, phone, address, city, country, category} (at most MAX_ROWS)."""
    reader = csv.DictReader(io.StringIO(text))
    for i, raw in enumerate(reader):
        if i >= MAX_ROWS:
            break
        low = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items() if isinstance(v, str) or v is None}
        yield {f: next((low[a] for a in names if low.get(a)), None) for f, names in ALIASES.items()}


def _phone(v):
    s = re.sub(r"[^0-9+()\-. ]", "", str(v or ""))[:40].strip()
    return s if sum(ch.isdigit() for ch in s) >= 6 else None


def _website(v):
    """A company's own http(s) website, or None (social pages, maps links and odd values are dropped)."""
    v = (v or "").strip()[:300]
    if not v or " " in v or v.lower().startswith(("javascript:", "data:", "mailto:", "file:")):
        return None, None
    url = net.normalize_url(v)
    domain = net.domain_of(url)
    if not domain or "." not in domain or net.is_platform(domain):
        return None, None
    return url, domain


def import_rows(pc, rows, keyword="", location="", fname=""):
    """Rows -> master companies. Returns {rows, added, known, skipped, with_website, import_id}."""
    keyword, location = _line(keyword, 80), _line(location, 80)
    out = {"rows": 0, "added": 0, "known": 0, "skipped": 0, "with_website": 0}
    site_ids = []                   # businesses of this list that have a website: "Fetch website data" scans them
    country = None
    if location:
        from .sources import maps
        country = maps.guess_country(location)
    for row in rows:
        out["rows"] += 1
        website, domain = _website(row.get("website"))
        name = _line(row.get("company"), 200) or domain
        if not name:
            out["skipped"] += 1
            continue
        email = (row.get("email") or "").split(",")[0].strip().lower()
        city = _line(row.get("city"), 80) or location or None
        clean = {"company": name, "website": website, "domain": domain, "phone": _phone(row.get("phone")),
                 "address": _line(row.get("address"), 200) or None, "city": city,
                 "country": _line(row.get("country"), 60) or country, "category": _line(row.get("category"), 80) or keyword or None,
                 "email": email if EMAIL_RE.match(email) and master.email_status(pc, email) != "invalid" else None}
        before = master.find_company(pc, domain, name, city)
        cid = master.upsert_company(pc, clean, source="import", keyword=keyword or None, location=location)
        master.fill_details(pc, cid, {"contact_name": row.get("contact_name"), "contact_role": row.get("contact_role")})
        out["known" if before else "added"] += 1
        if website and cid not in site_ids:
            site_ids.append(cid)
    if keyword and location and out["added"] + out["known"]:
        master.record_search(pc, "maps", keyword, location, out["added"] + out["known"])
    out["with_website"] = len(site_ids)
    cur = pc.execute("INSERT INTO master_imports (fname, keyword, location, rows, added, known, skipped, created_at, company_ids) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", (_line(fname, 120), keyword, location, out["rows"], out["added"], out["known"],
                                                    out["skipped"], _iso(_now()), json.dumps(site_ids)))
    pc.commit()
    out["import_id"] = cur.lastrowid
    return out


def import_ids(pc, import_id):
    """The businesses with a website that one uploaded list added or matched."""
    row = pc.execute("SELECT company_ids FROM master_imports WHERE id=?", (import_id,)).fetchone()
    try:
        return [int(i) for i in json.loads(row["company_ids"] or "[]")] if row else []
    except (TypeError, ValueError):
        return []


def _import_row(r):
    d = dict(r)
    d["with_website"] = len(json.loads(d.pop("company_ids", None) or "[]"))
    return d


def _waiting_sql():
    return ("FROM master_companies c LEFT JOIN master_audits a ON a.company_id=c.id "
            "LEFT JOIN master_scan_tries t ON t.company_id=c.id "
            "WHERE COALESCE(c.website,'')<>'' AND (a.company_id IS NULL OR a.audited_at<?) AND (t.company_id IS NULL OR t.tried_at<?)")


def _cuts():
    now = _now()
    return _iso(now - timedelta(days=master.AUDIT_DAYS)), _iso(now - timedelta(days=RETRY_DAYS))


def stats(pc):
    fresh, _retry = _cuts()
    one = lambda sql, *a: pc.execute(sql, a).fetchone()[0]  # noqa: E731
    return {"companies": one("SELECT COUNT(*) FROM master_companies"),
            "with_website": one("SELECT COUNT(*) FROM master_companies WHERE COALESCE(website,'')<>''"),
            "scanned": one("SELECT COUNT(*) FROM master_audits WHERE audited_at>=?", fresh),
            "waiting": one("SELECT COUNT(*) " + _waiting_sql(), *_cuts()),
            "with_email": one("SELECT COUNT(DISTINCT company_id) FROM master_emails WHERE status<>'invalid' AND company_id IS NOT NULL"),
            "imports": [_import_row(r) for r in pc.execute("SELECT * FROM master_imports ORDER BY id DESC LIMIT 20")],
            "scan_max": SCAN_MAX, "max_rows": MAX_ROWS}


def to_scan(pc, ids, force=False):
    """Of these businesses, the ones with a website to fetch: all of them with force (the admin picked them one by
    one), else only those without a scan in the last 30 days (an uploaded list: already-fresh data is kept)."""
    ids = [int(i) for i in ids][:SCAN_MAX]
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    sql = ("SELECT c.id, c.website, c.domain FROM master_companies c LEFT JOIN master_audits a ON a.company_id=c.id "
           f"WHERE c.id IN ({marks}) AND COALESCE(c.website,'')<>''")
    params = list(ids)
    if not force:
        sql += " AND (a.company_id IS NULL OR a.audited_at<?)"
        params.append(_cuts()[0])
    return pc.execute(sql + " ORDER BY c.id", params).fetchall()


def scan(pc, limit=SCAN_MAX, progress=None, sleep=time.sleep, ids=None, force=False):
    """Look at up to `limit` websites that have no recent audit, or the businesses in `ids` (see to_scan).
    Returns {scanned, emails, failed, details, waiting}."""
    limit = max(1, min(int(limit or SCAN_MAX), SCAN_MAX))
    if ids is not None:
        rows = to_scan(pc, ids, force)[:limit]
    else:
        rows = pc.execute("SELECT c.id, c.website, c.domain " + _waiting_sql() + " ORDER BY c.last_seen DESC LIMIT ?",
                          (*_cuts(), limit)).fetchall()
    out = {"scanned": 0, "emails": 0, "failed": 0, "details": 0}
    for i, r in enumerate(rows):
        pc.execute("INSERT INTO master_scan_tries (company_id, tried_at) VALUES (?,?) "
                   "ON CONFLICT(company_id) DO UPDATE SET tried_at=excluded.tried_at", (r["id"], _iso(_now())))
        pc.commit()
        try:
            issues, facts, emails = auditor.fetch_site(r["website"])
        except net.BlockedURL:
            out["failed"] += 1
            continue
        except Exception:
            out["failed"] += 1
            continue
        if facts.get("error"):
            out["failed"] += 1
        else:
            domain = r["domain"] or net.domain_of(r["website"])
            business_email = (facts.get("business") or {}).get("email")
            for e in auditor.clean_emails(emails + ([business_email] if business_email else []), domain)[:10]:
                if auditor.has_mx(e.split("@")[1]) is False or master.email_status(pc, e) == "invalid":
                    continue
                known = pc.execute("SELECT 1 FROM master_emails WHERE email=?", (e,)).fetchone()
                master.add_email(pc, r["id"], e, "website")
                out["emails"] += 0 if known else 1
            master.save_audit(pc, r["id"], issues, facts)
            if facts.get("socials") or facts.get("phones"):
                master.save_contacts(pc, r["id"], facts.get("socials"), (facts.get("phones") or [None])[0])
            details = facts.get("business") or {}
            master.fill_details(pc, r["id"], details)      # city, country, type, contact person the site publishes
            if details.get("phone") or details.get("city") or details.get("country") or details.get("contact_name"):
                out["details"] += 1
            out["scanned"] += 1
        pc.commit()
        if progress and ((i + 1) % 10 == 0 or len(rows) < 10):
            progress(f"Scanned {i + 1} of {len(rows)} websites")
        if i + 1 < len(rows):
            sleep(SCAN_PAUSE)
    out["waiting"] = pc.execute("SELECT COUNT(*) " + _waiting_sql(), _cuts()).fetchone()[0]
    from . import keyusage
    keyusage.flush(pc)
    return out


LIST_FILTERS = {                # Admin > Business database list: which businesses to show
    "all": "1=1",
    "no_email": "NOT EXISTS (SELECT 1 FROM master_emails e WHERE e.company_id=c.id AND e.status<>'invalid')",
    "with_email": "EXISTS (SELECT 1 FROM master_emails e WHERE e.company_id=c.id AND e.status<>'invalid')",
    "website_only": "COALESCE(c.website,'')<>'' AND COALESCE(c.phone,'')='' AND NOT EXISTS "
                    "(SELECT 1 FROM master_emails e WHERE e.company_id=c.id AND e.status<>'invalid')",
    "not_scanned": "COALESCE(c.website,'')<>'' AND NOT EXISTS (SELECT 1 FROM master_audits a WHERE a.company_id=c.id)",
    "no_website": "COALESCE(c.website,'')=''",
    "imported": "EXISTS (SELECT 1 FROM master_sources s WHERE s.company_id=c.id AND s.source='import')",
}
LIST_COLUMNS = ["company", "type", "city", "country", "keywords", "emails", "phone", "website", "contact_person",
                "contact_role", "sources", "scanned_at", "first_seen"]
PAGE_MAX = 100
EXPORT_MAX = 50000


def _list_where(q="", filt="all"):
    where, params = [LIST_FILTERS.get(filt) or LIST_FILTERS["all"]], []
    q = " ".join(str(q or "").split())[:100]
    if q:
        like = f"%{q}%"
        where.append("(c.name LIKE ? OR c.domain LIKE ? OR c.city LIKE ? OR c.country LIKE ? OR c.category LIKE ? "
                     "OR c.contact_name LIKE ? OR EXISTS (SELECT 1 FROM master_keywords k WHERE k.company_id=c.id AND k.keyword LIKE ?) "
                     "OR EXISTS (SELECT 1 FROM master_emails e WHERE e.company_id=c.id AND e.email LIKE ?))")
        params += [like] * 8
    return " AND ".join(where), params


def _owner_contact_sql(pc):
    """The owner's own leads (platform database) may know the contact person; customer accounts' leads are never read."""
    has_leads = pc.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='leads'").fetchone()
    if not has_leads:
        return "NULL", "NULL"
    pick = "FROM leads l WHERE l.company_id=c.id AND COALESCE(l.contact_name,'')<>'' ORDER BY l.id DESC LIMIT 1"
    return f"(SELECT l.contact_name {pick})", f"(SELECT l.contact_role {pick})"


def _list_sql(pc, where):
    lname, lrole = _owner_contact_sql(pc)
    return (f"SELECT c.id, c.name AS company, c.category AS type, c.city, c.country, c.website, c.phone, c.socials, "
            f"COALESCE(c.contact_name, {lname}) AS contact_person, "
            f"CASE WHEN c.contact_name IS NOT NULL THEN c.contact_role ELSE {lrole} END AS contact_role, "
            "(SELECT group_concat(e.email, ' ') FROM (SELECT email FROM master_emails WHERE company_id=c.id AND status<>'invalid' "
            " ORDER BY status='valid' DESC, id LIMIT 5) e) AS emails, "
            "(SELECT group_concat(k.kw, ', ') FROM (SELECT DISTINCT keyword AS kw FROM master_keywords WHERE company_id=c.id LIMIT 10) k) AS keywords, "
            "(SELECT group_concat(s.source, ', ') FROM master_sources s WHERE s.company_id=c.id) AS sources, "
            "(SELECT a.audited_at FROM master_audits a WHERE a.company_id=c.id) AS scanned_at, c.first_seen "
            f"FROM master_companies c WHERE {where}")


def list_companies(pc, q="", filt="all", page=1, per_page=50):
    """Businesses in the master, newest first: {items, total, page, per_page, filters}. Admin only."""
    where, params = _list_where(q, filt)
    per_page = max(1, min(int(per_page or 50), PAGE_MAX))
    page = max(1, int(page or 1))
    total = pc.execute(f"SELECT COUNT(*) FROM master_companies c WHERE {where}", params).fetchone()[0]
    rows = pc.execute(_list_sql(pc, where) + " ORDER BY c.id DESC LIMIT ? OFFSET ?",
                      (*params, per_page, (page - 1) * per_page)).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["emails"] = (d["emails"] or "").split() if d["emails"] else []
        d["keywords"] = [k for k in (d["keywords"] or "").split(", ") if k]
        try:
            d["socials"] = json.loads(d["socials"] or "{}")
        except ValueError:
            d["socials"] = {}
        items.append(d)
    return {"items": items, "total": total, "page": page, "per_page": per_page, "filters": list(LIST_FILTERS)}


def export_rows(pc, q="", filt="all"):
    """The same list as CSV rows (header first), at most EXPORT_MAX businesses."""
    where, params = _list_where(q, filt)
    yield LIST_COLUMNS
    for r in pc.execute(_list_sql(pc, where) + " ORDER BY c.id DESC LIMIT ?", (*params, EXPORT_MAX)):
        yield [r[k] for k in LIST_COLUMNS]
