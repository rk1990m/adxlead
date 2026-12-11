"""Master database: every company any search has found, once.

Backend only - users never browse it. A user's own leads are built from it: when a campaign searches a
keyword + place, companies already in the master come straight in, and only what's missing is scraped.

- A company is the same company if it has the same website domain, or (without a website) the same
  name in the same city. Finding it again adds only the new keyword and source.
- Emails carry a status learned from every user's sending: valid (delivered and replied), invalid (bounced),
  or unknown. Invalid emails are never used again by anyone.
- Who replied, who unsubscribed, prices, notes: that's each user's private data and never stored here.
- A website audit is reused for AUDIT_DAYS so the same site isn't fetched again for every user.
"""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

AUDIT_DAYS = 30
SEARCH_DAYS = 30
VALID_AFTER = ("replied",)
_STRIP = re.compile(r"\b(the|ltd|limited|llc|inc|co|company|pvt|private|plc|gmbh|llp|corp|corporation)\b|[^a-z0-9]+")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def name_key(name, city=""):
    """'The Smile Dental Ltd.' in 'Leeds, UK' -> 'smiledental|leeds'."""
    n = _STRIP.sub("", (name or "").lower())
    c = re.sub(r"[^a-z0-9]+", "", (city or "").lower().split(",")[0])
    return f"{n}|{c}" if n else ""


def norm(s):
    return " ".join((s or "").lower().split())


def find_company(conn, domain=None, name=None, city=None):
    if domain:
        row = conn.execute("SELECT * FROM master_companies WHERE domain=?", (domain.lower(),)).fetchone()
        if row:
            return row
    key = name_key(name, city)
    if key:
        return conn.execute("SELECT * FROM master_companies WHERE name_key=? ORDER BY domain IS NULL, id LIMIT 1", (key,)).fetchone()
    return None


def upsert_company(conn, row, source=None, keyword=None, location=None, ref=None):
    """Find or create the company for a scraped/imported row; add keyword + source. Returns its id."""
    domain = (row.get("domain") or "").lower() or None
    found = find_company(conn, domain, row.get("company") or row.get("name"), row.get("city"))
    ts = _now()
    if found:
        cid = found["id"]
        fill = {k: row.get(src) for k, src in (("website", "website"), ("phone", "phone"), ("address", "address"),
                                                ("city", "city"), ("country", "country"), ("category", "category"))
                if row.get(src) and not found[k]}
        if domain and not found["domain"] and not conn.execute("SELECT 1 FROM master_companies WHERE domain=?", (domain,)).fetchone():
            fill["domain"] = domain
        sets = ", ".join(f"{k}=?" for k in fill)
        conn.execute(f"UPDATE master_companies SET {sets + ', ' if sets else ''}last_seen=? WHERE id=?", (*fill.values(), ts, cid))
    else:
        cid = conn.execute(
            "INSERT INTO master_companies (domain, name_key, name, website, phone, address, city, country, category, first_seen, last_seen) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (domain, name_key(row.get("company") or row.get("name"), row.get("city")), (row.get("company") or row.get("name"))[:200],
             row.get("website"), row.get("phone"), row.get("address"), row.get("city"), row.get("country"), row.get("category"), ts, ts)).lastrowid
    if keyword:
        conn.execute("INSERT OR IGNORE INTO master_keywords (company_id, keyword, location, source, first_seen) VALUES (?,?,?,?,?)",
                     (cid, norm(keyword), norm(location), source, ts))
    if source:
        conn.execute("INSERT INTO master_sources (company_id, source, ref, first_seen, last_seen) VALUES (?,?,?,?,?) "
                     "ON CONFLICT(company_id, source) DO UPDATE SET last_seen=excluded.last_seen, ref=COALESCE(excluded.ref, ref)",
                     (cid, source, ref, ts, ts))
    if row.get("email"):
        add_email(conn, cid, row["email"], source)
    return cid


def _hash(email):
    return hashlib.sha256((email or "").strip().lower().encode()).hexdigest()


def is_erased(conn, email):
    return bool(email) and conn.execute("SELECT 1 FROM erased WHERE email_hash=?", (_hash(email),)).fetchone() is not None


def _erase_in(conn, email):
    """Delete this person from one account database (its leads, messages, bulk list, opt-out list)."""
    try:      # also delete them from that account's Mailchimp / Brevo list
        from . import bulk
        bulk.remove(conn, email, erase=True)
    except Exception:
        pass
    try:      # and from that account's own CRM (HubSpot GDPR delete)
        from . import crm
        crm.erase(conn, email)
    except Exception:
        pass
    conn.execute("DELETE FROM bulk_contacts WHERE email=?", (email,))
    n = 0
    for lead in conn.execute("SELECT * FROM leads WHERE lower(email)=?", (email,)).fetchall():
        paid = conn.execute("SELECT 1 FROM deals WHERE lead_id=? AND status='paid'", (lead["id"],)).fetchone()
        if paid:
            conn.execute("UPDATE leads SET email=NULL, contact_name=NULL, contact_role=NULL, phone=NULL WHERE id=?", (lead["id"],))
            conn.execute("DELETE FROM messages WHERE lead_id=? AND kind IN ('inbound','reply','first','followup','nurture')", (lead["id"],))
        else:
            for t in ("messages", "audits", "deals", "events", "notes"):
                conn.execute(f"DELETE FROM {t} WHERE lead_id=?", (lead["id"],))
            conn.execute("DELETE FROM leads WHERE id=?", (lead["id"],))
        n += 1
    conn.execute("DELETE FROM suppression WHERE email=?", (email,))
    conn.commit()
    return n


def erase_in_account(conn, email):
    """A customer deletes a person from their OWN account only, and that account never mails them again.
    Other accounts and the master are untouched: only the platform owner can erase someone everywhere
    (`erase`), so one account can't wipe data that belongs to other accounts."""
    from . import db
    email = (email or "").strip().lower()
    if "@" not in email:
        return 0
    n = _erase_in(conn, email)
    db.suppress(conn, email, "erased on request")
    return n


def erase(conn, email):
    """Right to erasure: delete everything about this person, in the master and in EVERY account's database.
    Only a hash stays, so no search or import can add the address again. A lead with a paid deal keeps the
    company and the invoice record but loses the person's details. Returns the number of leads changed."""
    from .config import account_env
    from . import db, settings_store
    email = (email or "").strip().lower()
    if "@" not in email:
        return 0
    n = _erase_in(conn, email)
    here = db.account_id_of(conn)
    plat = db.platform_file(conn)
    if plat:                                  # the other databases: the owner's and every customer account's
        ids = [r["id"] for r in conn.execute("SELECT id FROM accounts")]
        for acct in ids:
            if acct == here:
                continue
            if acct != 1 and not db.tenant_path(acct, plat).exists():
                continue
            other = db.connect(plat) if acct == 1 else db.connect_tenant(acct, plat)
            try:
                with account_env(settings_store.account_values(other)):
                    n += _erase_in(other, email)
            finally:
                other.close()
    for r in conn.execute("SELECT company_id FROM master_emails WHERE email=? AND company_id IS NOT NULL", (email,)).fetchall():
        # the named contact of that business may be this person: forget the name too
        conn.execute("UPDATE master_companies SET contact_name=NULL, contact_role=NULL WHERE id=?", (r["company_id"],))
    conn.execute("DELETE FROM master_emails WHERE email=?", (email,))
    conn.execute("DELETE FROM master_signals WHERE email=?", (email,))
    conn.execute("INSERT OR IGNORE INTO erased (email_hash, created_at) VALUES (?,?)", (_hash(email), _now()))
    conn.commit()
    return n


def add_email(conn, company_id, email, origin=None):
    email = (email or "").strip().lower()
    if "@" not in email or is_erased(conn, email):
        return
    conn.execute("INSERT OR IGNORE INTO master_emails (company_id, email, status, origin, first_seen) VALUES (?,?, 'unknown', ?, ?)",
                 (company_id, email, origin, _now()))
    conn.execute("UPDATE master_emails SET company_id=? WHERE email=? AND company_id IS NULL", (company_id, email))


def email_status(conn, email):
    row = conn.execute("SELECT status FROM master_emails WHERE email=?", ((email or "").lower(),)).fetchone()
    return row["status"] if row else "unknown"


def email_event(conn, email, event):
    """delivered | replied | bounced, learned from any user's sending."""
    email = (email or "").strip().lower()
    if "@" not in email or is_erased(conn, email):
        return
    col = {"delivered": "delivered", "replied": "replied", "bounced": "bounced"}[event]
    status = {"bounced": "invalid", "replied": "valid"}.get(event)
    conn.execute("INSERT OR IGNORE INTO master_emails (company_id, email, status, first_seen) VALUES (NULL, ?, 'unknown', ?)", (email, _now()))
    conn.execute(f"UPDATE master_emails SET {col}={col}+1, last_event_at=?{', status=?' if status else ''} WHERE email=?",
                 (_now(), *((status,) if status else ()), email))
    conn.commit()


SIGNALS = ("unsubscribed", "spam", "declined", "pitched", "engaged", "closed", "won")
COOLDOWN_DAYS = 90          # a business that unsubscribed or declined a kind of offer: no one pitches it that kind again
CONVERSATION_DAYS = 60      # another user's open conversation (interested, call, proposal) keeps the business theirs
PITCH_DAYS = 30             # another user's recent first email about the same kind of offer
SPAM_DAYS = 365             # reported as spam: no one emails the address
WON_DAYS = 365              # became another user's client for this kind of offer: no one else pitches it that kind
WARM_AFTER_DAYS = 60        # a business that showed interest can be suggested to others only this long after, if it ended
WARM_PER_RUN = 25


SERVICES = (("seo", "seo"), ("search engine", "seo"), ("google ads", "ads"), ("ppc", "ads"), ("paid ads", "ads"),
            ("facebook ads", "ads"), ("social media", "social"), ("web design", "web_design"), ("website", "web_design"),
            ("app develop", "development"), ("software", "development"), ("developer", "development"),
            ("automation", "automation"), ("chatbot", "automation"), ("recruit", "recruitment"), ("staffing", "recruitment"),
            ("bookkeep", "accounting"), ("accounting", "accounting"), ("tax ", "accounting"), ("video", "video"),
            ("copywrit", "content"), ("content", "content"), ("email marketing", "email_marketing"),
            ("lead gen", "lead_generation"), ("consult", "consulting"), ("insurance", "insurance"), ("cleaning", "cleaning"),
            ("logistic", "logistics"), ("printing", "printing"), ("branding", "branding"), ("logo", "branding"))


_STOP = {"the", "and", "for", "our", "with", "from", "you", "your", "that", "this", "are", "all", "any", "best", "top",
         "quality", "premium", "high", "fresh", "new", "service", "services", "solutions", "products", "provide", "offer",
         "we", "who", "into", "per"}


def offer_category(cfg):
    """The kind of offer a campaign makes, used to remember what a business declined: its playbook type, and for
    custom offers also the service its offer words name (custom:seo, custom:accounting...)."""
    cfg = cfg or {}
    plan = cfg.get("sales_plan")
    if isinstance(plan, dict) and plan.get("approved"):
        # Sales Plan campaigns (any business): group by the plan's kind of offer, so similar offers from different
        # accounts count as one (an apple exporter and a rice exporter pitch importers the same way).
        like = re.sub(r"[^a-z0-9_]+", "_", str(plan.get("like") or "").lower()).strip("_")
        if like in ("developers", "web_agency", "ai_automation", "marketing"):
            return like                                   # same as the playbook types
        if not like:
            words = [w for w in re.findall(r"[a-z0-9]+", str(plan.get("offer") or "").lower())
                     if len(w) > 2 and w not in _STOP][:3]
            like = "_".join(words)
        if like:
            return f"custom:{like}"[:40]
    kind = str((cfg.get("playbook") or {}).get("type") or "other")[:20]
    if kind in ("custom", "other"):
        o = cfg.get("offer") or {}
        words = " " + " ".join(str(o.get(k) or "") for k in ("one_liner", "pitch")).lower() + " "
        for needle, service in SERVICES:
            if needle in words:
                return f"{kind}:{service}"[:40]
    return kind


def signal(conn, email, kind, category="", company_id=None, account_id=None):
    """Remember what happened with a recipient for every account: unsubscribed, reported spam, declined a kind of
    offer, was pitched it, started or ended a conversation. Only the kind, the offer category and the date, never
    any text. Erased addresses are never kept."""
    from . import db
    email = (email or "").strip().lower()
    if kind not in SIGNALS or "@" not in email or is_erased(conn, email):
        return
    conn.execute("INSERT INTO master_signals (email, company_id, kind, category, at, account_id) VALUES (?,?,?,?,?,?)",
                 (email, company_id, kind, str(category or "")[:40], _now(),
                  account_id if account_id is not None else db.account_id_of(conn)))
    conn.commit()


def lead_category(conn, lead):
    from . import campaigns
    camp = campaigns.get(conn, lead["campaign_id"] or campaigns.default_id(conn))
    return offer_category(campaigns.merged({}, camp) if camp else {})


def lead_signal(conn, lead_id, status):
    """A lead's conversation started (interested, call booked, proposal sent) or ended (won, lost, later)."""
    from . import db
    lead = db.get_lead(conn, lead_id)
    if lead is None or not lead["email"]:
        return
    kind = "engaged" if status in ("interested", "meeting_booked", "proposal_sent") else "won" if status == "won" else "closed"
    signal(conn, lead["email"], kind, lead_category(conn, lead), lead["company_id"])


def blocked(conn, email, company_id, category, account_id, now=None):
    """Why no one (this account included) should send this business a new cold email about this kind of offer now,
    or None. Uses what any account learned: spam reports, opt-outs and declines (cooldown), another account's open
    conversation, and another account's recent first email about the same kind of offer."""
    now = now or datetime.now(timezone.utc)
    email = (email or "").strip().lower()
    days = lambda n: (now - timedelta(days=n)).isoformat(timespec="seconds")
    who, args = ("(email=? OR company_id=?)", [email, company_id]) if company_id else ("email=?", [email])
    q = lambda extra, a: conn.execute(f"SELECT kind, category, at, account_id FROM master_signals WHERE {who} AND {extra} "
                                      "ORDER BY at DESC LIMIT 1", [*args, *a]).fetchone()
    if email and conn.execute("SELECT 1 FROM master_signals WHERE email=? AND kind='spam' AND at>=?",
                              (email, days(SPAM_DAYS))).fetchone():
        return "reported an email as spam"
    if q("kind IN ('unsubscribed','declined') AND category=? AND at>=?", [category, days(COOLDOWN_DAYS)]):
        return f"said no to this kind of offer in the last {COOLDOWN_DAYS} days"
    open_ = q("kind='engaged' AND category=? AND at>=? AND COALESCE(account_id,1)!=?", [category, days(CONVERSATION_DAYS), account_id])
    if open_:
        ended = conn.execute(f"SELECT 1 FROM master_signals WHERE {who} AND kind IN ('closed','won','declined','unsubscribed') "
                             "AND category=? AND COALESCE(account_id,1)=COALESCE(?,1) AND at>=?",
                             [*args, category, open_["account_id"], open_["at"]]).fetchone()
        if not ended:
            return "is in a conversation with another user about this kind of offer"
    if q("kind='won' AND category=? AND at>=? AND COALESCE(account_id,1)!=?", [category, days(WON_DAYS), account_id]):
        return "already works with someone on this kind of offer"
    if q("kind='pitched' AND category=? AND at>=? AND COALESCE(account_id,1)!=?", [category, days(PITCH_DAYS), account_id]):
        return f"got a similar offer in the last {PITCH_DAYS} days"
    return None


def signals_for(conn, email=None, company_id=None, since=None):
    """Signals recorded for an address or a business (newest first)."""
    where, args = [], []
    if email:
        where.append("email=?"); args.append(email.strip().lower())
    if company_id:
        where.append("company_id=?"); args.append(company_id)
    if not where:
        return []
    sql = f"SELECT kind, category, at FROM master_signals WHERE ({' OR '.join(where)})"
    if since:
        sql += " AND at >= ?"; args.append(since)
    return [dict(r) for r in conn.execute(sql + " ORDER BY at DESC", args)]


def best_email(conn, company_id, exclude=()):
    """The company's best email: valid first, then unknown; never invalid."""
    rows = conn.execute("SELECT email, status FROM master_emails WHERE company_id=? AND status!='invalid' "
                        "ORDER BY status='valid' DESC, replied DESC, delivered DESC, id", (company_id,)).fetchall()
    return next((r["email"] for r in rows if r["email"] not in exclude), None)


DETAIL_FIELDS = (("city", "city", 80), ("country", "country", 60), ("category", "type", 80), ("phone", "phone", 40),
                 ("contact_name", "contact_name", 80), ("contact_role", "contact_role", 80))


def fill_details(conn, company_id, details):
    """Fill the company's EMPTY fields (city, country, type, phone, contact person) from what its own website
    publishes (auditor.business_details) or an admin list. Never overwrites a value already there."""
    if not company_id or not details:
        return
    row = conn.execute("SELECT * FROM master_companies WHERE id=?", (company_id,)).fetchone()
    if not row:
        return
    keys = row.keys()
    fill = {}
    for col, key, size in DETAIL_FIELDS:
        val = " ".join(str(details.get(key) or "").split())[:size]
        if val and col in keys and not row[col]:
            fill[col] = val
    if fill.get("contact_role") and not (row["contact_name"] or fill.get("contact_name")):
        fill.pop("contact_role")                        # a role without a name says nothing
    if fill:
        conn.execute(f"UPDATE master_companies SET {', '.join(f'{k}=?' for k in fill)} WHERE id=?", (*fill.values(), company_id))
        conn.commit()


def save_contacts(conn, company_id, socials=None, phone=None):
    """The business's public social pages and phone, published on its own website."""
    row = conn.execute("SELECT socials, phone FROM master_companies WHERE id=?", (company_id,)).fetchone()
    if not row:
        return
    merged = {**json.loads(row["socials"] or "{}"), **(socials or {})}
    conn.execute("UPDATE master_companies SET socials=?, phone=COALESCE(phone, ?) WHERE id=?",
                 (json.dumps(merged) if merged else row["socials"], phone, company_id))
    conn.commit()


def cached_audit(conn, company_id):
    row = conn.execute("SELECT * FROM master_audits WHERE company_id=?", (company_id,)).fetchone()
    if not row:
        return None
    try:
        when = datetime.fromisoformat(row["audited_at"])
    except ValueError:
        return None
    if datetime.now(timezone.utc) - when > timedelta(days=AUDIT_DAYS):
        return None
    return {"issues": json.loads(row["issues"]), "facts": json.loads(row["facts"]), "audited_at": row["audited_at"]}


def save_audit(conn, company_id, issues, facts):
    conn.execute("INSERT INTO master_audits (company_id, issues, facts, audited_at) VALUES (?,?,?,?) "
                 "ON CONFLICT(company_id) DO UPDATE SET issues=excluded.issues, facts=excluded.facts, audited_at=excluded.audited_at",
                 (company_id, json.dumps(issues), json.dumps({k: v for k, v in facts.items() if k != "emails_found"}), _now()))


def companies_for(conn, keyword, location=""):
    """Companies the master already knows for a keyword (+ place)."""
    return conn.execute("SELECT c.* FROM master_companies c JOIN master_keywords k ON k.company_id=c.id "
                        "WHERE k.keyword=? AND k.location=?", (norm(keyword), norm(location))).fetchall()


def recently_searched(conn, source, keyword, location="", days=SEARCH_DAYS):
    row = conn.execute("SELECT searched_at FROM master_searches WHERE source=? AND keyword=? AND location=?",
                       (source, norm(keyword), norm(location))).fetchone()
    return bool(row) and datetime.now(timezone.utc) - datetime.fromisoformat(row["searched_at"]) < timedelta(days=days)


def record_search(conn, source, keyword, location, found):
    conn.execute("INSERT INTO master_searches (source, keyword, location, searched_at, found) VALUES (?,?,?,?,?) "
                 "ON CONFLICT(source, keyword, location) DO UPDATE SET searched_at=excluded.searched_at, found=excluded.found",
                 (source, norm(keyword), norm(location), _now(), found))
    conn.commit()


def lead_row(conn, company, source="maps", niche=None, city=None):
    """A lead row for db.add_lead from a master company."""
    src = conn.execute("SELECT source FROM master_sources WHERE company_id=? ORDER BY first_seen LIMIT 1", (company["id"],)).fetchone()
    return {"company_id": company["id"], "source": src["source"] if src else source, "company": company["name"], "website": company["website"],
            "domain": company["domain"], "phone": company["phone"], "city": city or company["city"], "country": company["country"],
            "niche": niche, "email": best_email(conn, company["id"]), "signal": f"{niche or company['category'] or 'Business'}"
            f"{' in ' + (city or company['city']) if (city or company['city']) else ''} (already in database)"}


def backfill(conn):
    """Put leads saved before the master existed into it (company, source, keyword, email status, audit)."""
    rows = conn.execute("SELECT * FROM leads WHERE company_id IS NULL AND NOT EXISTS "
                        "(SELECT 1 FROM events e WHERE e.lead_id=leads.id AND e.type='master_duplicate')").fetchall()
    for lead in rows:
        d = dict(lead)
        cid = upsert_company(conn, d, source=d["source"], keyword=d.get("niche"), location=d.get("city"))
        if d.get("email"):
            status = "invalid" if d["status"] == "bounced" else \
                "valid" if d["status"] in ("replied", "interested", "meeting_booked", "proposal_sent", "won") else None
            if status:
                conn.execute("UPDATE master_emails SET status=? WHERE email=?", (status, d["email"].lower()))
        a = conn.execute("SELECT issues, facts, created_at FROM audits WHERE lead_id=? ORDER BY id DESC LIMIT 1", (d["id"],)).fetchone()
        if a and not conn.execute("SELECT 1 FROM master_audits WHERE company_id=?", (cid,)).fetchone():
            conn.execute("INSERT INTO master_audits (company_id, issues, facts, audited_at) VALUES (?,?,?,?)",
                         (cid, a["issues"], a["facts"], a["created_at"]))
        if conn.execute("SELECT 1 FROM leads WHERE campaign_id IS ? AND company_id=? AND id!=?", (d["campaign_id"], cid, d["id"])).fetchone():
            # an old duplicate (same company saved twice before the master existed): keep it, but unlinked
            conn.execute("INSERT INTO events (lead_id, type, detail, created_at) VALUES (?, 'master_duplicate', ?, ?)",
                         (d["id"], f"same company as another lead (master #{cid})", _now()))
            continue
        conn.execute("UPDATE leads SET company_id=? WHERE id=?", (cid, d["id"]))
    conn.commit()
    return len(rows)


DEMAND_MIN_REACHED = 20     # a group shows only when at least this many businesses were emailed
DEMAND_MIN_ACCOUNTS = 3     # ... by at least this many different users, so no single user's results can be read back
DEMAND_DAYS = 180


def _bucket(n, total):
    """A rate rounded to the nearest 5%, so small groups can't be reverse-engineered from exact figures."""
    return int(round(100.0 * n / total / 5.0)) * 5 if total else 0


def demand(conn, category=None, now=None, days=DEMAND_DAYS, min_reached=DEMAND_MIN_REACHED,
           min_accounts=DEMAND_MIN_ACCOUNTS, limit=50):
    """Which kinds of business answer which kind of offer, combined across every user. Only counts by offer category
    and business type (the map category); never a company, an address, an account or any text. Groups below the
    minimum size or with too few users are left out."""
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=days)).isoformat(timespec="seconds")
    where, args = "", [since]
    if category:
        where, args = " AND s.category=?", [since, str(category)[:40]]
    rows = conn.execute(f"""
        SELECT s.category AS offer, LOWER(TRIM(COALESCE(c.category,''))) AS business,
               COUNT(DISTINCT CASE WHEN s.kind='pitched' THEN s.company_id END) AS reached,
               COUNT(DISTINCT CASE WHEN s.kind='engaged' THEN s.company_id END) AS replied,
               COUNT(DISTINCT CASE WHEN s.kind IN ('declined','unsubscribed','spam') THEN s.company_id END) AS said_no,
               COUNT(DISTINCT CASE WHEN s.kind='pitched' THEN s.account_id END) AS accounts
          FROM master_signals s JOIN master_companies c ON c.id = s.company_id
         WHERE s.at >= ?{where} AND s.company_id IS NOT NULL
         GROUP BY offer, business""", args).fetchall()
    out = []
    for r in rows:
        if not r["business"] or r["reached"] < min_reached or r["accounts"] < min_accounts:
            continue
        out.append({"offer": r["offer"] or "other", "business_type": r["business"],
                    "reached": int(r["reached"] // 10 * 10),            # rounded down to tens
                    "reply_rate": _bucket(min(r["replied"], r["reached"]), r["reached"]),
                    "no_rate": _bucket(min(r["said_no"], r["reached"]), r["reached"])})
    out.sort(key=lambda d: (-d["reply_rate"], d["no_rate"], -d["reached"]))
    return out[:limit]


def warm_companies(conn, category, keywords, account_id, places=(), now=None, limit=WARM_PER_RUN):
    """Businesses that showed interest in this kind of offer through another customer, in a conversation that ended
    at least WARM_AFTER_DAYS ago without becoming that customer's client, and that match these keywords (and places).
    Never the owner's prospects, never one any rule in `blocked` holds, never a company this account already has.
    The caller adds them like any other directory lead: nothing says who they talked to or what was said."""
    now = now or datetime.now(timezone.utc)
    kws = sorted({norm(k) for k in keywords if norm(k)})
    if not kws or not category:
        return []
    cut = (now - timedelta(days=WARM_AFTER_DAYS)).isoformat(timespec="seconds")
    won = (now - timedelta(days=WON_DAYS)).isoformat(timespec="seconds")
    marks = ",".join("?" * len(kws))
    rows = conn.execute(f"""
        SELECT c.*, MAX(s.at) AS last_interest, COUNT(*) AS times FROM master_signals s
          JOIN master_companies c ON c.id = s.company_id
          JOIN master_keywords k ON k.company_id = c.id AND k.keyword IN ({marks})
         WHERE s.kind='engaged' AND s.category=? AND COALESCE(s.account_id,1) NOT IN (1, ?)
         GROUP BY c.id HAVING MAX(s.at) <= ?
         ORDER BY times DESC, last_interest DESC LIMIT ?""",
        [*kws, category, account_id, cut, limit * 4]).fetchall()
    pl = {norm(p) for p in places if norm(p)}
    have = {r[0] for r in conn.execute("SELECT company_id FROM leads WHERE company_id IS NOT NULL")}
    out = []
    for co in rows:
        if co["id"] in have or (pl and norm(co["city"] or "") not in pl and not conn.execute(
                f"SELECT 1 FROM master_keywords WHERE company_id=? AND location IN ({','.join('?' * len(pl))})",
                [co["id"], *pl]).fetchone()):
            continue
        if conn.execute("SELECT 1 FROM master_signals WHERE company_id=? AND kind='won' AND category=? AND at>=?",
                        (co["id"], category, won)).fetchone():
            continue
        email = best_email(conn, co["id"])
        if not email or blocked(conn, email, co["id"], category, account_id, now):
            continue
        out.append(co)
        if len(out) >= limit:
            break
    return out
