"""Inbound leads: people who contact the user first - a website form, an ad lead form, Zapier / Make / n8n, a Google
Sheet, a HubSpot form, or an email to contact@.

Ways in (per campaign, all on the campaign's capture token):
- website form   POST /in/<token> (form fields; the snippet adds utm_*, _page, _ref, _t seconds on page). A hidden
                 `website_url` field is a honeypot.
- Zapier / Make  POST /in/<token> with JSON: name, email, phone, company, message, platform (facebook, instagram,
                 linkedin...), ad_name, lead_id; every other field is kept as a form answer.
- Google Ads     POST /in/<token>/google - the lead form webhook (user_column_data + google_key, checked against the
                 key saved for the campaign). Test leads are answered "ok" and dropped.
- Google Sheet   sheets.py reads new rows of a sheet the user shared with the platform's service account.
- HubSpot form   hubspot form submissions pulled when HubSpot is the connected CRM (crm.py).
- mailbox        a mailbox with `inbound_campaign_id` set: a NEW sender writing to it becomes a lead.
Limits on the public link: 20 per IP per hour, 200 per link per day.

Origin badge (`leads.origin`) - how sure we are the person really asked:
- verified    Google Ads with the right key, HubSpot, a website form posted from the campaign's own site
- received    Zapier / Make, Google Sheet rows, email, a form posted from elsewhere (we can't prove where it came from)
- uploaded    CSV import / added by hand: never treated as inbound (no inbound reply; normal cold flow)
- suspicious  throwaway email, a domain that takes no mail, a fake-looking phone, a form filled in under 3 seconds,
              gibberish, 5+ forms from one address in an hour. Held: no reply until the owner says it's real.
The same person again within 10 minutes (or the same platform lead id) is a duplicate: logged, nothing sent.

Then: vendor pitches are ignored; a known person is attached to their lead; anyone else becomes a lead (source
'inbound'). The normal reply flow answers (closer.handle_reply) with the form answers and the ad name in the text it
reads, the campaign goal's next step (goals.py) and the campaign's reply mode:
- first10 (default) the first FIRST_APPROVALS replies of the campaign wait for the owner, then automatic
- instant           sent at once (mailer.send_now) when every check passed
- always            every inbound reply waits for the owner
Direct proposal (campaign switch, default off; inbound only, verified/received only, campaign price list only): when
their words point to one price-list item clearly, a proposal at list price (no extra discount) is sent with the
payment link. Off = the proposal is drafted for the owner and the reply says it's coming. Discount / contract / NDA /
refund / custom price questions always go to the owner.
"""
import hashlib
import json
import logging
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from . import campaigns, closer, db, goals, guard, llm, master, plans, subscribe
from .deliverability import FREE

log = logging.getLogger(__name__)

FIRST_APPROVALS = 10
PER_IP_HOUR = 20
PER_LINK_DAY = 200
SAME_IP_HOUR = 5
DUPLICATE_MINUTES = 10
MIN_SECONDS = 3
REPLY_MODES = ("first10", "instant", "always")
ORIGINS = ("verified", "received", "uploaded", "suspicious")
SOURCES = {"website": "Website form", "google_ads": "Google Ads", "facebook_ads": "Facebook / Instagram ads",
           "linkedin_ads": "LinkedIn ads", "zapier": "Zapier / Make", "google_sheet": "Google Sheet",
           "hubspot": "HubSpot form", "email": "Email", "upload": "Uploaded"}
KNOWN = {"name", "email", "phone", "company", "website", "message", "text", "platform", "ad_name", "campaign_name",
         "form_name", "lead_id", "website_url", "redirect", "first_name", "last_name", "full_name"}
SENSITIVE = re.compile(r"\b(discount|cheaper|negotiat\w*|contract|nda|non[- ]disclosure|refund|custom (?:price|quote)|"
                       r"lawyer|legal|invoice terms)\b", re.I)
EMAIL_RE = re.compile(r"^[^@\s<>\"']+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
VENDOR = re.compile(r"\b(rank (?:your|you) (?:site|website)|seo (?:services|package|audit for you)|guest post|backlinks?|"
                    r"lead generation services|we (?:can|will) (?:help|build|grow) (?:you|your)|(?:offshore|dedicated) "
                    r"(?:team|developers) for you|partnership opportunity|increase your (?:sales|traffic|revenue)|"
                    r"white[- ]label (?:seo|services) for you|book (?:a|your) free (?:demo|audit) with us)\b", re.I)
AUTO_FROM = re.compile(r"(no-?reply|do-?not-?reply|mailer-daemon|postmaster|notifications?@|newsletter|bounce|alerts?@|"
                       r"calendar-notification|@.*\.(?:mailchimp|sendgrid|hubspot|intercom)\.)", re.I)
AUTO_SUBJECT = re.compile(r"^(auto(?:matic)? reply|out of office|undeliverable|delivery status|your (?:order|receipt|invoice))",
                          re.I)
GOOGLE_COLS = {"FULL_NAME": "name", "FIRST_NAME": "first_name", "LAST_NAME": "last_name", "EMAIL": "email",
               "WORK_EMAIL": "email", "PHONE_NUMBER": "phone", "WORK_PHONE": "phone", "COMPANY_NAME": "company"}
PAID = ("cpc", "ppc", "paid", "paidsocial", "paid_social", "ads", "ad", "display")
STOP = {"the", "and", "for", "with", "our", "your", "you", "need", "want", "looking", "please", "plan", "package", "service",
        "services", "monthly", "per", "from", "get", "this", "that", "have", "are", "can", "one", "all"}
_ip_hits: dict = {}
_mx_cache: dict = {}
PRUNE_AT = 1000          # past this many tracked keys, entries older than an hour are dropped (memory stays bounded)
MX_CACHE_MAX = 5000      # domains come from public form posts: the cache is emptied when it gets this big


def _prune(hits, t):
    if len(hits) > PRUNE_AT:
        for k in [k for k, hs in hits.items() if not hs or t - hs[-1] >= 3600]:
            hits.pop(k, None)


# ---------------------------------------------------------------- capture links
def source_for(conn, campaign_id, create=True):
    """The campaign's capture link token (made once)."""
    row = conn.execute("SELECT * FROM inbound_sources WHERE campaign_id=?", (campaign_id,)).fetchone()
    if row or not create:
        return row
    token = secrets.token_urlsafe(18)
    conn.execute("INSERT INTO inbound_sources (campaign_id, token, created_at) VALUES (?,?,?)", (campaign_id, token, db.now()))
    db.register_token(conn, token, "inbound")
    conn.commit()
    return conn.execute("SELECT * FROM inbound_sources WHERE token=?", (token,)).fetchone()


def renew(conn, campaign_id):
    """A new link; the old one stops working (e.g. it leaked to spammers). Sheet/HubSpot/Google key settings stay."""
    old = source_for(conn, campaign_id, create=False)
    if not old:
        return source_for(conn, campaign_id)
    token = secrets.token_urlsafe(18)
    conn.execute("UPDATE inbound_sources SET token=? WHERE id=?", (token, old["id"]))
    if db.is_tenant(conn):
        conn.execute("DELETE FROM platform.public_tokens WHERE token=? AND kind='inbound'", (old["token"],))
    db.register_token(conn, token, "inbound")
    conn.commit()
    return source_for(conn, campaign_id, create=False)


def set_google_key(conn, campaign_id, key):
    from . import crypto
    src = source_for(conn, campaign_id)
    key = (key or "").strip()[:200]
    conn.execute("UPDATE inbound_sources SET google_key=? WHERE id=?", (crypto.encrypt(key) if key else None, src["id"]))
    conn.commit()


def google_key(src):
    from . import crypto
    try:
        return crypto.decrypt(src["google_key"]) if src["google_key"] else ""
    except crypto.SecretUnreadable:
        return ""


def allowed(conn, src, ip, now=None):
    """Rate limits for the public link. False = refuse."""
    t = now or time.time()
    hits = [h for h in _ip_hits.get((src["token"], ip), []) if t - h < 3600]
    if len(hits) >= PER_IP_HOUR:
        return False
    _ip_hits[(src["token"], ip)] = hits + [t]
    _prune(_ip_hits, t)
    day = datetime.now(timezone.utc).date().isoformat()
    n = conn.execute("SELECT COUNT(*) FROM inbound_log WHERE campaign_id=? AND channel!='email' AND created_at>=?",
                     (src["campaign_id"], day)).fetchone()[0]
    return n < PER_LINK_DAY


# ---------------------------------------------------------------- source adapters -> one shape
def _s(v, n):
    if isinstance(v, (list, tuple)):
        v = ", ".join(str(x) for x in v)
    elif isinstance(v, dict):
        v = json.dumps(v)[:n]
    return " ".join(str(v if v is not None else "").split())[:n]


def _answers(d, skip=()):
    out = {}
    for k, v in (d or {}).items():
        k = str(k)
        if k in KNOWN or k in skip or k.startswith(("_", "utm_")) or v in (None, "", [], {}):
            continue
        out[_s(k, 80)] = _s(v, 500)
        if len(out) >= 30:
            break
    return out


def _person(d):
    name = d.get("name") or d.get("full_name") or " ".join(x for x in (d.get("first_name"), d.get("last_name")) if x)
    return {"name": _s(name, 120), "email": _s(d.get("email"), 200).lower(), "phone": _s(d.get("phone"), 40),
            "company": _s(d.get("company"), 160), "website": _s(d.get("website"), 300),
            "message": str(d.get("message") or d.get("text") or "").strip()[:4000]}


def _host(u):
    u = u or ""
    return (urlparse(u if "://" in u else "https://" + u).hostname or "").lower().removeprefix("www.")


def from_form(form, headers=None, site=""):
    """A website form (the snippet) - or any plain form post. Verified only when posted from the campaign's own site."""
    form = form or {}
    headers = headers or {}
    utm = {k: _s(v, 200) for k, v in form.items() if str(k).startswith("utm_") and v}
    for k, name in (("_page", "page"), ("_ref", "referrer")):
        if form.get(k):
            utm[name] = _s(form[k], 300)
    came_from = _host(headers.get("Origin") or headers.get("Referer") or "")
    own = bool(site) and came_from and (came_from == _host(site) or came_from.endswith("." + _host(site)))
    medium, src = (utm.get("utm_medium") or "").lower(), (utm.get("utm_source") or "").lower()
    source = "website"
    if medium in PAID:
        source = {"google": "google_ads", "adwords": "google_ads", "facebook": "facebook_ads", "fb": "facebook_ads",
                  "instagram": "facebook_ads", "ig": "facebook_ads", "linkedin": "linkedin_ads"}.get(src, "website")
    try:
        seconds = float(form.get("_t")) if form.get("_t") not in (None, "") else None
    except (TypeError, ValueError):
        seconds = None
    return {**_person(form), "answers": _answers(form), "utm": utm, "ad_name": _s(utm.get("utm_campaign"), 160),
            "source": source, "origin": "verified" if own else "received", "platform_id": None,
            "honeypot": _s(form.get("website_url"), 300), "seconds": seconds}


def from_json(payload):
    """Zapier / Make / n8n: whatever fields the user mapped. The platform and ad name are theirs; we can't prove them."""
    p = payload if isinstance(payload, dict) else {}
    plat = _s(p.get("platform"), 40).lower()
    source = {"facebook": "facebook_ads", "instagram": "facebook_ads", "meta": "facebook_ads", "fb": "facebook_ads",
              "google": "google_ads", "linkedin": "linkedin_ads"}.get(plat, "zapier")
    return {**_person(p), "answers": _answers(p), "utm": {"platform": plat} if plat else {},
            "ad_name": _s(p.get("ad_name") or p.get("campaign_name") or p.get("form_name"), 160), "source": source,
            "origin": "received", "platform_id": _s(p.get("lead_id"), 120) or None, "honeypot": _s(p.get("website_url"), 300),
            "seconds": None}


def from_google(payload, expected_key):
    """Google Ads lead form webhook. Returns (lead, error). Unknown fields are ignored (Google adds new ones)."""
    p = payload if isinstance(payload, dict) else {}
    # bytes: compare_digest raises TypeError (a 500) on a non-ASCII str sent by a stranger
    if not expected_key or not secrets.compare_digest(str(p.get("google_key") or "").encode(), expected_key.encode()):
        return None, "key"
    d, answers = {}, {}
    for col in p.get("user_column_data") or []:
        if not isinstance(col, dict):
            continue
        key = GOOGLE_COLS.get(str(col.get("column_id") or ""))
        val = col.get("string_value")
        if key:
            d[key] = val
        elif val:
            answers[_s(col.get("column_name") or col.get("column_id"), 80)] = _s(val, 500)
    ad = {"campaign_id": p.get("campaign_id"), "form_id": p.get("form_id"), "adgroup_id": p.get("adgroup_id")}
    return {**_person(d), "answers": answers, "utm": {k: str(v) for k, v in ad.items() if v},
            "ad_name": _s(p.get("campaign_name") or (f"Google Ads campaign {p['campaign_id']}" if p.get("campaign_id") else ""), 160),
            "source": "google_ads", "origin": "verified", "platform_id": _s(p.get("lead_id"), 200) or None,
            "honeypot": "", "seconds": None, "test": bool(p.get("is_test"))}, None


def from_row(row, mapping, label="sheet"):
    """One Google Sheet row (dict header -> value) with the user's column mapping {header: field}."""
    d, answers = {}, {}
    for h, v in (row or {}).items():
        f = (mapping or {}).get(h)
        if f in ("name", "email", "phone", "company", "website", "message"):
            d[f] = v
        elif v not in (None, ""):
            answers[_s(h, 80)] = _s(v, 500)
    answers.pop("_row", None)
    return {**_person(d), "answers": answers, "utm": {}, "ad_name": "", "source": "google_sheet", "origin": "received",
            "platform_id": f"{label}:{(row or {}).get('_row')}", "honeypot": "", "seconds": None}


def from_hubspot(sub):
    """One HubSpot form submission: {submittedAt, values: [{name, value}], pageUrl}."""
    vals = {str(v.get("name")): v.get("value") for v in (sub or {}).get("values") or [] if isinstance(v, dict)}
    d = {"name": " ".join(x for x in (vals.pop("firstname", ""), vals.pop("lastname", "")) if x),
         "email": vals.pop("email", ""), "phone": vals.pop("phone", "") or vals.pop("mobilephone", ""),
         "company": vals.pop("company", ""), "website": vals.pop("website", ""), "message": vals.pop("message", "")}
    return {**_person(d), "answers": _answers(vals), "utm": {"page": _s(sub.get("pageUrl"), 300)} if sub.get("pageUrl") else {},
            "ad_name": "", "source": "hubspot", "origin": "verified",
            "platform_id": f"hubspot:{sub.get('submittedAt')}:{d['email']}", "honeypot": "", "seconds": None}


def from_email(msg):
    return {"name": "", "email": _s(msg.get("from"), 200).lower(), "phone": "", "company": "", "website": "",
            "message": str(msg.get("body") or "").strip()[:4000], "answers": {}, "utm": {}, "ad_name": "", "source": "email",
            "origin": "received", "platform_id": None, "honeypot": "", "seconds": None}


def clean_fields(data):
    """Back-compatible: a plain dict (old callers) -> the website/JSON shape."""
    return from_json(data)


# ---------------------------------------------------------------- checks
def _takes_mail(domain):
    """False only when DNS clearly says the domain has no mail server (or doesn't exist). None = can't tell."""
    if domain in _mx_cache:
        return _mx_cache[domain]
    try:
        import dns.resolver
    except ImportError:
        return None
    ok = None
    try:
        dns.resolver.resolve(domain, "MX", lifetime=6)
        ok = True
    except dns.resolver.NXDOMAIN:
        ok = False
    except dns.resolver.NoAnswer:
        try:
            dns.resolver.resolve(domain, "A", lifetime=6)       # mail can go to the A record
            ok = True
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            ok = False
        except Exception:
            ok = None
    except Exception:
        ok = None                                              # outage / timeout: never call a lead fake for that
    if ok is not None:
        if len(_mx_cache) >= MX_CACHE_MAX:
            _mx_cache.clear()
        _mx_cache[domain] = ok
    return ok


mail_check = _takes_mail          # tests replace this


def ip_hash(ip):
    return hashlib.sha256(f"adxlead-inbound|{ip}".encode()).hexdigest()[:24] if ip else None


def suspicious(conn, campaign_id, f, iphash=None, now=None):
    """Reasons this lead looks fake. Empty = fine. (`now` is unused: the log is stamped with the real time.)"""
    from .accounts import DISPOSABLE_DOMAINS
    now = datetime.now(timezone.utc)
    why = []
    dom = f["email"].rpartition("@")[2]
    if dom in DISPOSABLE_DOMAINS or any(dom.endswith("." + d) for d in DISPOSABLE_DOMAINS):
        why.append("throwaway email address")
    elif dom not in FREE and mail_check(dom) is False:
        why.append("the email's domain takes no mail")
    phone = re.sub(r"[^\d]", "", f.get("phone") or "")
    if f.get("phone") and (not 8 <= len(phone) <= 15 or re.fullmatch(r"(\d)\1{6,}", phone) or phone in ("1234567890", "0123456789")):
        why.append("phone number doesn't look real")
    if f.get("seconds") is not None and f["seconds"] < MIN_SECONDS:
        why.append(f"form filled in under {MIN_SECONDS} seconds")
    text = f"{f.get('name', '')} {f.get('message', '')}".lower()
    letters = re.sub(r"[^a-z]", "", text)
    words = re.findall(r"[a-z]+", text)
    if len(letters) >= 12 and (sum(c in "aeiouy" for c in letters) / len(letters) < 0.18
                               or (words and max(len(w) for w in words) > 25)):
        why.append("text looks like gibberish")
    if iphash:
        since = (now - timedelta(hours=1)).isoformat()
        n = conn.execute("SELECT COUNT(*) FROM inbound_log WHERE ip_hash=? AND created_at>=?", (iphash, since)).fetchone()[0]
        if n >= SAME_IP_HOUR:
            why.append(f"{n + 1} forms from one address in an hour")
    return why


def fingerprint(f):
    if not f.get("platform_id"):
        return None
    return hashlib.sha256(f"{f['source']}|{f['platform_id']}".encode()).hexdigest()[:24]


def duplicate(conn, campaign_id, f, now=None):
    now = datetime.now(timezone.utc)                # the log is stamped with the real time
    fp = fingerprint(f)
    if fp and conn.execute("SELECT 1 FROM inbound_log WHERE fingerprint=? AND result IN ('new','attached','held','ignored')",
                           (fp,)).fetchone():
        return True
    since = (now - timedelta(minutes=DUPLICATE_MINUTES)).isoformat()
    return bool(conn.execute("SELECT 1 FROM inbound_log WHERE campaign_id=? AND lower(email)=? AND created_at>=? "
                             "AND result IN ('new','attached','held')", (campaign_id, f["email"], since)).fetchone())


def is_automatic(msg, own_addresses=()):
    sender = (msg.get("from") or "").lower()
    return (not sender or sender in own_addresses or bool(AUTO_FROM.search(sender))
            or bool(AUTO_SUBJECT.search(msg.get("subject") or "")))


# ---------------------------------------------------------------- what they want
def need_text(f):
    return " ".join([f.get("message") or "", " ".join(f"{k}: {v}" for k, v in (f.get("answers") or {}).items()),
                     f.get("ad_name") or ""])


def need_line(f):
    """One line for the Inbound tab: what they asked for (their words, trimmed)."""
    txt = " ".join((f.get("message") or "").split())
    if not txt and f.get("answers"):
        txt = "; ".join(f"{k}: {v}" for k, v in list(f["answers"].items())[:3])
    if not txt:
        txt = f"via {f.get('ad_name')}" if f.get("ad_name") else ""
    return txt[:140]


def _words(text):
    return {w for w in re.findall(r"[a-z0-9][a-z0-9.+#-]*", (text or "").lower()) if len(w) >= 3 and w not in STOP}


def match_items(text, price_list):
    """Price-list items their words point to: [(item, score)], best first. Name words count double."""
    words = _words(text)
    out = []
    for item in price_list or []:
        score = 2 * len(words & _words(item.get("name"))) + len(words & _words(item.get("description")))
        if score:
            out.append((item, score))
    return sorted(out, key=lambda x: -x[1])


def clear_match(text, price_list):
    m = match_items(text, price_list)
    if m and m[0][1] >= 2 and (len(m) == 1 or m[0][1] > m[1][1]):
        return m[0][0]
    return None


def plan(conn, cfg, f, origin):
    """What happens after the reply is written: {action, item?, note?}. note = our own line for the reply AI."""
    ib = goals.inbound_settings(cfg)
    text = need_text(f)
    if SENSITIVE.search(text):
        return {"action": "owner", "why": "asks about a discount, contract, NDA or refund"}
    if campaigns.pricing_kind(cfg) != "list" or (goals.goal_of(cfg) not in (None, "sale")):
        return {"action": "reply"}
    camp = campaigns.get(conn, cfg["_campaign"]["id"]) if cfg.get("_campaign") else None
    plist = campaigns.price_list(camp) if camp is not None else []
    item = clear_match(text, plist)
    if not item:
        return {"action": "reply"}
    if ib.get("direct_proposal") and origin in ("verified", "received"):
        return {"action": "send_proposal", "item": item,
                "note": f"A proposal for {item['name']} with a payment link is going to them in a separate email right "
                        "now. Say it's on its way and offer to answer questions. Don't quote any price."}
    return {"action": "draft_proposal", "item": item,
            "note": f"A proposal for {item['name']} is being prepared. Say it will follow shortly. Don't quote any price."}


# ---------------------------------------------------------------- the decision
def _log(conn, campaign_id, channel, f, result, lead_id=None, iphash=None):
    conn.execute("INSERT INTO inbound_log (campaign_id, channel, email, result, lead_id, origin, source, fingerprint, ip_hash, "
                 "ad_name, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                 (campaign_id, channel, f.get("email"), result, lead_id, f.get("origin"), f.get("source"), fingerprint(f),
                  iphash, f.get("ad_name") or None, db.now()))
    conn.commit()


def _existing(conn, email):
    row = conn.execute("SELECT * FROM leads WHERE lower(email)=? ORDER BY updated_at DESC LIMIT 1", (email,)).fetchone()
    if row:
        return row
    domain = email.rpartition("@")[2]
    if domain and domain not in FREE:
        return conn.execute("SELECT * FROM leads WHERE domain=? ORDER BY updated_at DESC LIMIT 1", (domain,)).fetchone()
    return None


def _body(f):
    parts = [f["message"]] if f["message"] else []
    if f.get("answers"):
        parts.append("Form answers:\n" + "\n".join(f"- {k}: {v}" for k, v in f["answers"].items()))
    if f.get("phone"):
        parts.append(f"Phone: {f['phone']}")
    if f.get("ad_name"):
        parts.append(f"Came from: {f['ad_name']}")
    return "\n\n".join(parts) or "(no message - filled in the form)"


def receive(conn, cfg, campaign_id, data, channel="form", message_id=None, subject=None, now=None, lead_shape=None,
            ip=None, sender=None):
    """Handle one inbound contact. `lead_shape` comes from an adapter above; `data` is the old plain-dict way.
    Returns {result, lead_id?}. result: dropped | invalid | ignored | duplicate | test | held | attached | new."""
    now = now or datetime.now(timezone.utc)
    f = dict(lead_shape) if lead_shape else (from_email({"from": (data or {}).get("email"), "body": (data or {}).get("message")})
                                               if channel == "email" else from_json(data))
    if channel == "email":
        f.update(source="email", origin="received")
    iphash = ip_hash(ip)
    if f.get("honeypot"):
        _log(conn, campaign_id, channel, f, "dropped", iphash=iphash)
        return {"result": "dropped"}
    if f.get("test"):
        _log(conn, campaign_id, channel, f, "test")
        return {"result": "test"}
    if not EMAIL_RE.match(f["email"]) or not (f["message"] or f.get("answers") or f.get("ad_name") or channel == "email"
                                               or f.get("source") in ("google_ads", "google_sheet", "hubspot")):
        return {"result": "invalid"}
    if VENDOR.search(f["message"]) or VENDOR.search(subject or ""):
        _log(conn, campaign_id, channel, f, "ignored", iphash=iphash)
        return {"result": "ignored"}
    if duplicate(conn, campaign_id, f, now):
        _log(conn, campaign_id, channel, f, "duplicate", iphash=iphash)
        return {"result": "duplicate"}
    why = suspicious(conn, campaign_id, f, iphash, now)
    body = _body(f)
    label = SOURCES.get(f["source"], "website form")
    msg = {"from": f["email"], "subject": subject or f"New enquiry from {f['name'] or f['email']}", "body": body,
           "message_id": message_id, "in_reply_to": None, "attachments": (data or {}).get("attachments") or [],
           "risky_links": (data or {}).get("risky_links") or []}
    lead = _existing(conn, f["email"])
    result = "attached"
    over = lead is None and not why and plans.inbound_left(conn, cfg=cfg) == 0
    if lead is None:
        domain = f["email"].rpartition("@")[2]
        website = f["website"] if f["website"].startswith(("http://", "https://")) else ""
        if domain in FREE:
            domain = _host(website) if website else ""
        lid = db.add_lead(conn, source="inbound", company=f["company"] or f["name"] or f["email"], email=f["email"],
                          domain=domain or None, website=website or (f"https://{domain}" if domain else None),
                          contact_name=f["name"] or None, phone=f["phone"] or None, campaign_id=campaign_id,
                          signal=f"Contacted you ({label}): {need_line(f)[:500]}")
        lead = db.get_lead(conn, lid) if lid else _existing(conn, f["email"])
        result = "new" if lid else "attached"
        if lead is None:
            _log(conn, campaign_id, channel, f, "invalid", iphash=iphash)
            return {"result": "invalid"}
    elif lead["origin"] == "uploaded" or (lead["status"] in ("new", "audited", "ready", "in_sequence", "nurture")
                                          and lead["source"] != "inbound"):
        result = "attached"                       # someone we found / uploaded wrote to us: from now on they're inbound
    origin = "suspicious" if why else f["origin"]
    db.update_lead(conn, lead["id"], origin=origin, inbound_source=f["source"],
                   form_answers=json.dumps(f["answers"]) if f.get("answers") else lead["form_answers"],
                   utm=json.dumps(f["utm"]) if f.get("utm") else lead["utm"], ad_name=f.get("ad_name") or lead["ad_name"],
                   phone=lead["phone"] or f["phone"] or None, contact_name=lead["contact_name"] or f["name"] or None)
    if why:
        db.add_message(conn, lead["id"], "inbound", msg["subject"], body, status="received", category="other",
                       message_id=message_id, note="held: looks fake - " + "; ".join(why))
        db.update_lead(conn, lead["id"], suspect=json.dumps({"why": why, "origin": f["origin"], "subject": msg["subject"]}))
        if result == "new":
            db.set_status(conn, lead["id"], "disqualified", "inbound held: " + "; ".join(why)[:200])
        _log(conn, campaign_id, channel, f, "held", lead["id"], iphash)
        return {"result": "held", "lead_id": lead["id"], "why": why}
    if over and result == "new":                  # plan's inbound leads used up: keep the lead, no automatic reply
        db.add_message(conn, lead["id"], "inbound", msg["subject"], body, status="received", category="other",
                       message_id=message_id, note="Your plan's inbound leads for this month are used up: no automatic "
                                                   "reply was sent. Answer this person yourself, or upgrade.")
        db.set_status(conn, lead["id"], "replied", f"contacted you ({label}); plan limit reached")
        _limit_note(conn, cfg)
        _log(conn, campaign_id, channel, f, "over_limit", lead["id"], iphash)
        return {"result": "over_limit", "lead_id": lead["id"]}
    if result == "new":
        db.set_status(conn, lead["id"], "replied", f"contacted you ({label})")
        from . import crm
        crm.note(conn, lead["id"], f"AdxLead: they contacted you ({label})\n\n{body[:3000]}")
        _score(conn, lead, cfg, body)
    elif lead["status"] in ("new", "audited", "ready", "disqualified"):
        db.set_status(conn, lead["id"], "replied", f"contacted you ({label})")
    _newsletter_tick(conn, lead, f, label, verified=channel in subscribe.VERIFIED_CHANNELS)
    _answer(conn, cfg, lead["id"], campaign_id, msg, f, origin, now, sender)
    _log(conn, campaign_id, channel, f, result, lead["id"], iphash)
    master.email_event(conn, f["email"], "replied")      # a person wrote: the address works
    return {"result": result, "lead_id": lead["id"]}


def _newsletter_tick(conn, lead, f, label, verified=False):
    """Ticked 'email me' on the form: on the customer's newsletter list too (subscribe.py). Never breaks the lead.
    verified=False (public /in/ link) = double opt-in: pending until the person clicks the confirmation email."""
    try:
        subscribe.from_inbound(conn, db.get_lead(conn, lead["id"]), f, label, verified=verified)
    except Exception as exc:
        log.warning("newsletter tick not saved: %s", exc)


def _answer(conn, cfg, lead_id, campaign_id, msg, f, origin, now, sender=None):
    """The reply flow + goal extras + Direct proposal + reply mode."""
    from . import booking, notify
    lead = db.get_lead(conn, lead_id)
    lcfg = dict(campaigns.for_lead(conn, cfg, lead))
    p = plan(conn, lcfg, f, origin)
    if p.get("note"):
        lcfg["_inbound_note"] = p["note"]
    before = conn.execute("SELECT COALESCE(MAX(id), 0) FROM messages").fetchone()[0]
    closer.handle_reply(conn, db.get_lead(conn, lead_id), msg, lcfg, now)
    reply = conn.execute("SELECT id, status FROM messages WHERE lead_id=? AND kind='reply' AND id>? ORDER BY id DESC LIMIT 1",
                         (lead_id, before)).fetchone()
    lead = db.get_lead(conn, lead_id)
    g = goals.goal_of(lcfg)
    if g == "callback" and lead["status"] not in ("unsubscribed", "lost"):
        promise, _ = goals.callback_promise(lcfg, now)
        booking._tell_user(conn, lcfg, f"Call back: {lead['contact_name'] or lead['email']}",
                           f"{lead['contact_name'] or ''} {lead['phone'] or '(no phone given - the reply asks for it)'}\n"
                           f"{lead['company']} - {need_line(f)}\nThey were told: someone will call {promise}.\n"
                           f"{notify.dashboard_link('/lead/' + str(lead_id))}")
    note = goals.owner_note(lcfg)
    if note:
        _tell_once(conn, lcfg, campaign_id, note)
    if p["action"] == "owner" and reply and reply["status"] == "approved":
        _hold(conn, reply["id"], "asks about a discount, contract, NDA or refund: you answer")
    if p["action"] in ("send_proposal", "draft_proposal"):
        _proposal(conn, lcfg, lead, p, f)
    mode = goals.inbound_settings(lcfg).get("reply_mode") or "first10"
    reply = conn.execute("SELECT id, status FROM messages WHERE id=?", (reply["id"],)).fetchone() if reply else None
    if not reply or reply["status"] != "approved":
        return
    if mode == "always":
        _hold(conn, reply["id"], "Always ask is on for this campaign: you approve every inbound reply")
    elif mode == "first10":
        _first_waits(conn, lead_id, campaign_id)
    elif mode == "instant":
        from . import mailer
        try:
            mailer.send_now(conn, lcfg, reply["id"], sender=sender or mailer.send)
        except Exception as exc:                  # stays queued: the next `send` run takes it
            log.warning("inbound: instant send failed for lead %s: %s", lead_id, exc)


def _hold(conn, message_id, note):
    conn.execute("UPDATE messages SET status='escalated', note=? WHERE id=? AND status='approved'", (note, message_id))
    conn.commit()


def _limit_note(conn, cfg):
    """Tell the user once a day that inbound leads are waiting without an automatic reply."""
    from . import notify
    day = datetime.now(timezone.utc).date().isoformat()
    if conn.execute("SELECT 1 FROM events WHERE type='inbound_limit' AND created_at>=?", (day,)).fetchone():
        return
    db.log_event(conn, None, "inbound_limit", "plan limit reached")
    notify.owner("Inbound leads are waiting for you",
                 "Your plan's inbound leads for this month are used up. New enquiries are still saved, but AdxLead "
                 "doesn't answer them automatically until next month. Answer them from Inbound, or upgrade your plan.\n"
                 + notify.dashboard_link('/inbound'), cfg)


def _tell_once(conn, cfg, campaign_id, note):
    """The goal-setup note: at most once a day per campaign."""
    from . import notify
    day = datetime.now(timezone.utc).date().isoformat()
    key = f"campaign {campaign_id}"
    if conn.execute("SELECT 1 FROM events WHERE type='goal_setup' AND detail=? AND created_at>=?", (key, day)).fetchone():
        return
    db.log_event(conn, None, "goal_setup", key)
    notify.owner("A campaign needs setting up", note + f"\n{notify.dashboard_link('/campaigns')}", cfg)


def _proposal(conn, cfg, lead, p, f):
    """Direct proposal on: list price, no extra discount, sent now. Off (or anything fails): a draft for the owner."""
    from . import deals, notify
    try:
        deal_id = deals.create_proposal(conn, lead["id"], [], cfg, notes=f"They asked: {need_line(f)}",
                                        extra_discount_percent=0, items=[{"id": p["item"]["id"], "qty": 1}],
                                        scope_notes="")   # their words never steer the AI / the public scope
    except Exception as exc:
        log.warning("inbound: proposal for lead %s not made: %s", lead["id"], exc)
        return
    if p["action"] == "send_proposal":
        try:
            deals.send_proposal(conn, deal_id, cfg)
            db.log_event(conn, lead["id"], "direct_proposal", p["item"]["name"])
            notify.owner(f"Proposal sent: {lead['company']}",
                         f"Direct proposal is on: {p['item']['name']} at list price went to {lead['email']} with the "
                         f"payment link.\n{notify.dashboard_link('/lead/' + str(lead['id']))}", cfg)
            return
        except Exception as exc:
            log.warning("inbound: direct proposal for lead %s stayed a draft: %s", lead["id"], exc)
    notify.owner(f"Proposal ready to send: {lead['company']}",
                 f"They asked for {p['item']['name']}. A proposal at list price is drafted - check it and press Send.\n"
                 f"{notify.dashboard_link('/lead/' + str(lead['id']))}", cfg)


def release(conn, cfg, lead_id, now=None, sender=None):
    """The owner says a held (suspicious) lead is real: answer it now."""
    lead = db.get_lead(conn, lead_id)
    if lead is None or lead["origin"] != "suspicious":
        return False
    try:
        info = json.loads(lead["suspect"] or "{}")
    except ValueError:
        info = {}
    last = conn.execute("SELECT * FROM messages WHERE lead_id=? AND kind='inbound' ORDER BY id DESC LIMIT 1", (lead_id,)).fetchone()
    origin = info.get("origin") if info.get("origin") in ("verified", "received") else "received"
    db.update_lead(conn, lead_id, origin=origin, suspect=None)
    db.set_status(conn, lead_id, "replied", "you said this inbound lead is real")
    if last is None:
        return True
    conn.execute("UPDATE messages SET note=NULL WHERE id=?", (last["id"],))
    conn.execute("DELETE FROM messages WHERE id=?", (last["id"],))        # handle_reply stores it again
    conn.commit()
    try:
        answers = json.loads(lead["form_answers"] or "{}")
    except ValueError:
        answers = {}
    f = {"email": lead["email"], "name": lead["contact_name"] or "", "message": last["body"] or "", "phone": lead["phone"] or "",
         "answers": answers if isinstance(answers, dict) else {}, "ad_name": lead["ad_name"] or "",
         "source": lead["inbound_source"] or "website", "origin": origin}
    # Only HubSpot / Google Sheet sources can't be claimed through the public link (a form can say utm_source=google)
    _newsletter_tick(conn, lead, f, SOURCES.get(f["source"], "website form"),
                     verified=f["source"] in ("hubspot", "google_sheet"))
    msg = {"from": lead["email"], "subject": last["subject"] or "Your enquiry", "body": last["body"] or "",
           "message_id": last["message_id"], "in_reply_to": None, "attachments": [], "risky_links": []}
    _answer(conn, cfg, lead_id, lead["campaign_id"], msg, f, origin, now or datetime.now(timezone.utc), sender)
    return True


def _first_waits(conn, lead_id, campaign_id):
    """The first FIRST_APPROVALS automatic inbound replies of a campaign wait for the owner."""
    row = conn.execute("SELECT id, status FROM messages WHERE lead_id=? AND kind='reply' ORDER BY id DESC LIMIT 1",
                       (lead_id,)).fetchone()
    if not row or row["status"] != "approved":
        return
    n = conn.execute("SELECT COUNT(*) FROM inbound_log WHERE campaign_id=? AND result IN ('new','attached')",
                     (campaign_id,)).fetchone()[0]
    if n < FIRST_APPROVALS:
        conn.execute("UPDATE messages SET status='escalated', note=? WHERE id=?",
                     (f"one of the first {FIRST_APPROVALS} inbound replies: check it before it goes", row["id"]))
        conn.commit()


def _score(conn, lead, cfg, text):
    """FITS from what they wrote (and their site), when AI is on. Never drops them."""
    from . import qualifier
    lcfg = campaigns.for_lead(conn, cfg, lead)
    if not llm.available() or lcfg.get("_no_ai_replies"):
        return
    try:
        site = qualifier.website_text(lead["website"]) if lead["website"] else ""
        out = qualifier.ask_claude({**dict(lead), "signal": guard.fence(text, "listing")[:600]}, site, lcfg)
        fits, detail = qualifier.fits_score(out)
        if fits is not None:
            db.update_lead(conn, lead["id"], fits=fits, fits_detail=json.dumps(detail))
        if out.get("contact_role") and not lead["contact_role"]:
            db.update_lead(conn, lead["id"], contact_role=str(out["contact_role"])[:80])
    except Exception as exc:
        log.warning("inbound: scoring failed for lead %s: %s", lead["id"], exc)


def stats(conn, campaign_id, days=30):
    since = datetime.fromtimestamp(time.time() - days * 86400, timezone.utc).isoformat()
    rows = conn.execute("SELECT result, COUNT(*) n FROM inbound_log WHERE campaign_id=? AND created_at>=? GROUP BY result",
                        (campaign_id, since)).fetchall()
    return {r["result"]: r["n"] for r in rows}


# ---------------------------------------------------------------- the Inbound tab
def response_minutes(conn, lead_id, since):
    row = conn.execute("SELECT MIN(sent_at) FROM messages WHERE lead_id=? AND kind IN ('reply','proposal') AND status='sent' "
                       "AND sent_at>=?", (lead_id, since)).fetchone()
    if not row or not row[0]:
        return None
    try:
        a, b = datetime.fromisoformat(since), datetime.fromisoformat(row[0])
        return max(0, int((b - a).total_seconds() // 60))
    except ValueError:
        return None


def _message_part(body):
    """What they wrote themselves, without the form answers / phone / source lines _body() adds."""
    first = re.split(r"\n\n(?=Form answers:|Phone: |Came from: )", body or "", maxsplit=1)[0]
    return "" if first.startswith(("Form answers:", "Phone: ", "Came from: ", "(no message")) else first


def listing(conn, campaign_id=None, origin=None, source=None, status=None, q=None, limit=200):
    where, args = ["l.inbound_source IS NOT NULL"], []
    if campaign_id:
        where.append("l.campaign_id=?")
        args.append(campaign_id)
    if origin in ORIGINS:
        where.append("l.origin=?")
        args.append(origin)
    if source in SOURCES:
        where.append("l.inbound_source=?")
        args.append(source)
    if status == "open":
        where.append("l.status IN ('replied','interested','meeting_booked','proposal_sent')")
    elif status == "won":
        where.append("l.status='won'")
    elif status == "held":
        where.append("l.origin='suspicious'")
    if q:
        where.append("(lower(l.email) LIKE ? OR lower(l.company) LIKE ? OR lower(COALESCE(l.contact_name,'')) LIKE ?)")
        args += [f"%{q.lower()[:80]}%"] * 3
    rows = conn.execute(f"SELECT l.*, c.name campaign_name FROM leads l LEFT JOIN campaigns c ON c.id=l.campaign_id "
                        f"WHERE {' AND '.join(where)} ORDER BY l.updated_at DESC LIMIT ?", (*args, min(int(limit), 500))).fetchall()
    out = []
    for r in rows:
        first = conn.execute("SELECT created_at, body FROM messages WHERE lead_id=? AND kind='inbound' ORDER BY id LIMIT 1",
                             (r["id"],)).fetchone()
        try:
            answers = json.loads(r["form_answers"] or "{}")
            utm = json.loads(r["utm"] or "{}")
            susp = json.loads(r["suspect"] or "{}")
        except ValueError:
            answers, utm, susp = {}, {}, {}
        need = need_line({"message": _message_part(first["body"] if first else ""), "answers": answers, "ad_name": r["ad_name"]})
        out.append({"id": r["id"], "name": r["contact_name"] or "", "company": r["company"], "email": r["email"],
                    "phone": r["phone"] or "", "origin": r["origin"] or "received", "source": r["inbound_source"],
                    "source_label": SOURCES.get(r["inbound_source"], r["inbound_source"]), "ad_name": r["ad_name"] or "",
                    "need": need, "answers": answers, "utm": utm, "fits": r["fits"], "status": r["status"],
                    "campaign_id": r["campaign_id"], "campaign_name": r["campaign_name"] or "",
                    "received_at": first["created_at"] if first else r["created_at"],
                    "response_minutes": response_minutes(conn, r["id"], first["created_at"]) if first else None,
                    "why_held": susp.get("why") or []})
    return out


def report(conn, days=90, campaign_id=None):
    """Which sources and ads bring leads, replies and won deals."""
    since = datetime.fromtimestamp(time.time() - days * 86400, timezone.utc).isoformat()
    args = [since] + ([campaign_id] if campaign_id else [])
    rows = conn.execute("SELECT inbound_source src, COALESCE(ad_name,'') ad, COUNT(*) leads, "
                        "SUM(status IN ('interested','meeting_booked','proposal_sent','won')) engaged, SUM(status='won') won, "
                        "SUM(origin='suspicious') held FROM leads WHERE inbound_source IS NOT NULL AND created_at>=?"
                        + (" AND campaign_id=?" if campaign_id else "") + " GROUP BY src, ad ORDER BY won DESC, leads DESC LIMIT 100",
                        args).fetchall()
    return [{"source": r["src"], "source_label": SOURCES.get(r["src"], r["src"]), "ad_name": r["ad"], "leads": r["leads"],
             "engaged": r["engaged"] or 0, "won": r["won"] or 0, "held": r["held"] or 0} for r in rows]
