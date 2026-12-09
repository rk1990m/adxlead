"""Newsletter sign-ups for AdxLead Bulk: the website subscribe link (double opt-in) and the email tick on ad / website forms.

Subscribe link (one per account, settings `news_subscribe` {token, wording, thanks_url}): `POST /s/<token>` on the
customer's own link domain, from a form on their site or from Zapier / Make / n8n (JSON). Fields: email, name,
honeypot `website_url`, `_t` (seconds on the page), `_page`. The person goes into `news_contacts` as `pending`; the
next `send` pass emails them a confirmation link from the customer's verified domain (`send_confirmations`); only a
click on that link (GET shows a button, POST confirms, so mail scanners can't confirm anyone) makes them `active`
and part of the "list" audience. Each contact keeps the proof: page, wording shown, a hash of the IP, when they
confirmed. Confirmation emails are not counted against the monthly bulk emails. Limits: 20 sign-ups per IP an
hour, 300 per link a day; bots (honeypot, under 2 seconds) get the normal answer but nothing is stored.

Ad / website forms (inbound.py): a form answer whose question is about emails / updates / offers / newsletter
and whose answer is yes (`consent_question`) puts that person on the list (`from_inbound`), source `ad` or `form`.
Only sources the platform itself verified join at once: Google Ads lead forms (key-checked webhook), HubSpot forms
and Google Sheet rows (`VERIFIED_CHANNELS`). A tick on the public `/in/<token>` link (website form snippet, Zapier,
Make, n8n) can be posted by anyone with any address, so it goes through the same double opt-in as the sign-up link:
`pending`, then a confirmation email, active only after the click. People who contacted the customer without that
tick stay in the "inbound" audience, which the app leaves unticked and warns about.
"""
import hashlib
import json
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from urllib.parse import urlparse

from . import db, ses
from .config import env

SETTING = "news_subscribe"
PER_IP_HOUR = 20
PER_LINK_DAY = 300
MIN_SECONDS = 2
CONFIRM_DAYS = 7          # a confirmation link works this long
RESEND_AFTER = timedelta(hours=24)
DROP_PENDING_DAYS = 30
PER_PASS = 50
DEFAULT_WORDING = "Get our updates and offers by email. You can unsubscribe at any time."
EMAIL_RE = re.compile(r"^[a-z0-9._%+'-]{1,64}@[a-z0-9.-]{1,253}\.[a-z]{2,24}$")
CONSENT_Q = re.compile(r"(newsletter|e-?mail (?:me|updates?|offers?)|updates|offers|promotions?|marketing|subscribe|"
                       r"opt[ -]?in|keep me (?:posted|informed)|news\b|consent)", re.I)
YES = {"yes", "y", "true", "1", "on", "checked", "agree", "i agree", "agreed", "accept", "accepted", "ok", "subscribe",
       "subscribed", "haan", "ha", "ji haan", "sure"}
_ip_hits = {}
PRUNE_AT = 1000          # past this many tracked keys, entries older than an hour are dropped (memory stays bounded)


class SubscribeError(Exception):
    """A clear, user-facing reason."""


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse(s):
    try:
        d = datetime.fromisoformat(s)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _account(conn):
    return db.account_id_of(conn)


def _host(u):
    u = u or ""
    return (urlparse(u if "://" in u else "https://" + u).hostname or "").lower().removeprefix("www.")


def ip_hash(ip):
    return hashlib.sha256(f"adxlead-subscribe|{ip}".encode()).hexdigest()[:24] if ip else None


# ---------------------------------------------------------------- the link
def settings(conn):
    try:
        s = json.loads(db.get_setting(conn, SETTING) or "{}")
    except ValueError:
        s = {}
    return s if isinstance(s, dict) else {}


def _save(conn, s):
    db.set_setting(conn, SETTING, json.dumps(s))


def link(conn, create=True):
    s = settings(conn)
    if s.get("token") or not create:
        return s
    s.update(token=secrets.token_urlsafe(18), created_at=_iso(_now()))
    s.setdefault("wording", DEFAULT_WORDING)
    _save(conn, s)
    db.register_token(conn, s["token"], "subscribe")
    conn.commit()
    return s


def renew(conn):
    """A new link; the old one (and confirmation links sent through it) stops working."""
    s = settings(conn)
    old = s.get("token")
    s.update(token=secrets.token_urlsafe(18), created_at=_iso(_now()))
    s.setdefault("wording", DEFAULT_WORDING)
    _save(conn, s)
    if old and db.is_tenant(conn):
        conn.execute("DELETE FROM platform.public_tokens WHERE token=? AND kind='subscribe'", (old,))
    db.register_token(conn, s["token"], "subscribe")
    conn.commit()
    return s


def save_options(conn, cfg, wording=None, thanks_url=None):
    s = link(conn)
    if wording is not None:
        w = " ".join(str(wording).split())[:300]
        if len(w) < 10:
            raise SubscribeError("Write what people sign up for, e.g. 'Get our monthly tips by email'.")
        s["wording"] = w
    if thanks_url is not None:
        t = str(thanks_url).strip()[:300]
        if t:
            site = (cfg.get("offer") or {}).get("website") or ""
            if not t.startswith("https://"):
                raise SubscribeError("The thank-you page must start with https://.")
            if not site or _host(t) != _host(site):
                raise SubscribeError("The thank-you page must be on your own website (Settings, Your business).")
        s["thanks_url"] = t
    _save(conn, s)
    conn.commit()
    return s


def url(conn):
    s = settings(conn)
    base = (env("PUBLIC_BASE_URL") or "").rstrip("/")
    return f"{base}/s/{s['token']}" if base and s.get("token") else None


def token_ok(conn, token):
    t = settings(conn).get("token")
    return bool(t) and secrets.compare_digest(str(token), t)


def allowed(conn, ip, now=None):
    t = now or time.time()
    key = (_account(conn), ip)
    hits = [h for h in _ip_hits.get(key, []) if t - h < 3600]
    if len(hits) >= PER_IP_HOUR:
        return False
    _ip_hits[key] = hits + [t]
    if len(_ip_hits) > PRUNE_AT:
        for k in [k for k, hs in _ip_hits.items() if not hs or t - hs[-1] >= 3600]:
            _ip_hits.pop(k, None)
    day = _now().date().isoformat()
    n = conn.execute("SELECT COUNT(*) FROM news_contacts WHERE account_id=? AND source='website' AND created_at>=?",
                     (_account(conn), day)).fetchone()[0]
    return n < PER_LINK_DAY


# ---------------------------------------------------------------- a sign-up
def _s(v, n):
    return " ".join(str(v if v is not None else "").split())[:n]


def receive(conn, data, ip=None, now=None):
    """One sign-up. Returns dropped | invalid | blocked | already | pending. Only 'invalid' is told to the visitor:
    everything else gets the same 'check your inbox' answer, so the form never reveals who is on the list."""
    n = now or _now()
    d = data if isinstance(data, dict) else {}
    if _s(d.get("website_url"), 10):
        return "dropped"
    try:
        secs = float(d.get("_t")) if d.get("_t") not in (None, "") else None
    except (TypeError, ValueError):
        secs = None
    if secs is not None and secs < MIN_SECONDS:
        return "dropped"
    email = _s(d.get("email"), 200).lower()
    if not EMAIL_RE.match(email):
        return "invalid"
    from .accounts import DISPOSABLE_DOMAINS
    dom = email.rpartition("@")[2]
    if dom in DISPOSABLE_DOMAINS or any(dom.endswith("." + x) for x in DISPOSABLE_DOMAINS):
        return "invalid"
    acct = _account(conn)
    if conn.execute("SELECT 1 FROM master_emails WHERE email=? AND status='invalid'", (email,)).fetchone():
        return "blocked"
    s = link(conn)
    page = _s(d.get("_page"), 300)
    name = _s(d.get("name") or " ".join(x for x in (d.get("first_name"), d.get("last_name")) if x), 80)
    consent = f'Signed up with the form on {page or "your website"}: "{s.get("wording") or DEFAULT_WORDING}"'
    row = conn.execute("SELECT * FROM news_contacts WHERE account_id=? AND email=?", (acct, email)).fetchone()
    if row and row["status"] == "active":
        return "already"
    if row and row["status"] == "bounced":
        return "blocked"
    if row:                                        # pending again, or unsubscribed and signing up again: confirm first
        sent = _parse(row["confirm_sent_at"])
        resend = row["status"] != "pending" or not sent or n - sent >= RESEND_AFTER
        conn.execute("UPDATE news_contacts SET status='pending', name=COALESCE(NULLIF(?,''), name), consent=?, page=?, ip_hash=?, "
                     "source=CASE WHEN status='pending' THEN source ELSE 'website' END, "
                     "confirm_sent_at=CASE WHEN ? THEN NULL ELSE confirm_sent_at END WHERE id=?",
                     (name, consent[:300], page or None, ip_hash(ip), 1 if resend else 0, row["id"]))
    else:
        conn.execute("INSERT INTO news_contacts (account_id, email, name, consent, source, page, ip_hash, status, created_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", (acct, email, name, consent[:300], "website", page or None, ip_hash(ip),
                                                     "pending", _iso(n)))
    conn.commit()
    return "pending"


def _confirm_link(conn, code):
    base = (env("PUBLIC_BASE_URL") or "").rstrip("/")
    tok = settings(conn).get("token")
    return f"{base}/s/{tok}/confirm/{code}" if base and tok else None


def confirmation_email(cfg, domain, to, name, link_url):
    offer = cfg.get("offer") or {}
    company = " ".join(str(offer.get("company") or domain).split())     # one line: it goes into From and Subject
    from .optout import plain_first
    first = plain_first(name)           # anyone can type a name here: never "Hi evil.example/x," to a stranger
    body = (f"Hi{' ' + first if first else ''},\n\nPlease confirm that you want emails from {company}:\n{link_url}\n\n"
            "If you didn't sign up, ignore this email. You won't hear from us.")
    if (offer.get("postal_address") or "").strip():
        body += f"\n\n--\n{offer['postal_address'].strip()}"
    from_addr = f"news@{domain}"
    msg = EmailMessage()
    msg["From"] = formataddr((company, from_addr))
    msg["To"] = to
    msg["Subject"] = f"Please confirm your subscription to {company}"
    msg["Message-ID"] = make_msgid(domain=domain)
    msg.set_content(body)
    from .mailer import brand_link
    from .newsletter import _html
    msg.add_alternative(_html(body, brand_link(offer)), subtype="html")
    return from_addr, msg.as_bytes()


def send_confirmations(conn, cfg, client=None, now=None):
    """One `send` pass: confirmation emails for new sign-ups. Not counted against the monthly bulk emails."""
    from . import newsletter
    n = now or _now()
    acct = _account(conn)
    conn.execute("DELETE FROM news_contacts WHERE account_id=? AND status='pending' AND created_at<?",
                 (acct, _iso(n - timedelta(days=DROP_PENDING_DAYS))))
    conn.commit()
    if not ses.configured() or not env("PUBLIC_BASE_URL") or newsletter.state(conn)["stage"] == "paused":
        return 0
    row = newsletter.domain(conn)
    if not row or row["status"] != "verified":
        return 0
    todo = conn.execute("SELECT * FROM news_contacts WHERE account_id=? AND status='pending' AND confirm_sent_at IS NULL "
                        "ORDER BY id LIMIT ?", (acct, PER_PASS)).fetchall()
    c_ses = client or ses.Client()
    sent = 0
    for ct in todo:
        code = secrets.token_urlsafe(24)
        link_url = _confirm_link(conn, code)
        if not link_url:
            return sent
        from_addr, raw = confirmation_email(cfg, row["domain"], ct["email"], ct["name"] or "", link_url)
        try:
            c_ses.send_raw(raw, from_addr, ct["email"], tenant=row["tenant"], tags={"adxl_account": acct, "adxl_confirm": ct["id"]})
        except ses.SesError:
            return sent
        conn.execute("UPDATE news_contacts SET confirm_hash=?, confirm_sent_at=? WHERE id=?",
                     (hashlib.sha256(code.encode()).hexdigest(), _iso(n), ct["id"]))
        conn.commit()
        sent += 1
    return sent


def pending_by_code(conn, code, now=None):
    if not code or len(code) > 100:
        return None
    h = hashlib.sha256(str(code).encode()).hexdigest()
    ct = conn.execute("SELECT * FROM news_contacts WHERE account_id=? AND confirm_hash=?", (_account(conn), h)).fetchone()
    if not ct:
        return None
    sent = _parse(ct["confirm_sent_at"])
    if ct["status"] == "pending" and (not sent or (now or _now()) - sent > timedelta(days=CONFIRM_DAYS)):
        return None
    return ct


def confirm(conn, contact, now=None):
    """The person clicked the link in their own inbox: they're on the list. An earlier newsletter opt-out of this
    account is lifted for them (their own, newer choice); a bounced address stays blocked."""
    if contact["status"] == "active":
        return True
    if contact["status"] != "pending":
        return False
    n = now or _now()
    acct = _account(conn)
    if conn.execute("SELECT 1 FROM master_emails WHERE email=? AND status='invalid'", (contact["email"],)).fetchone():
        return False
    conn.execute("UPDATE news_contacts SET status='active', confirmed_at=?, consent=? WHERE id=?",
                 (_iso(n), (contact["consent"] + f" Confirmed by email {n.date().isoformat()}.")[:300], contact["id"]))
    if db.is_suppressed(conn, contact["email"], acct):
        db.allow(conn, contact["email"], acct, reason="confirmed newsletter sign-up")
    conn.commit()
    return True


def record_event(conn, contact_id, kind, permanent=True):
    """SES event on a confirmation email (webhooks_ses)."""
    ct = conn.execute("SELECT * FROM news_contacts WHERE id=? AND account_id=?", (int(contact_id), _account(conn))).fetchone()
    if not ct:
        return False
    if kind == "bounced" and permanent:
        conn.execute("UPDATE news_contacts SET status='bounced' WHERE id=?", (ct["id"],))
        db.suppress(conn, ct["email"], "bulk bounce", ct["account_id"])
        try:
            from . import master
            master.email_event(conn, ct["email"], "bounced")
        except Exception:
            pass
    elif kind == "complained":
        conn.execute("UPDATE news_contacts SET status='unsubscribed' WHERE id=?", (ct["id"],))
        db.suppress(conn, ct["email"], "bulk spam complaint", ct["account_id"])
    conn.commit()
    return True


# ---------------------------------------------------------------- the email tick on ad / website forms
def consent_question(answers):
    """The question that says 'email me' when the answer was yes, else None."""
    for q, a in (answers or {}).items():
        if CONSENT_Q.search(str(q)) and " ".join(str(a).split()).lower().strip(".!") in YES:
            return str(q)[:160]
    return None


VERIFIED_CHANNELS = ("google", "hubspot", "sheet")   # inbound.receive channels whose data the platform checked itself


def from_inbound(conn, lead, f, label, verified=False):
    """A lead from an ad / website form that ticked 'email me': on the newsletter list (unless they opted out).

    verified=True (Google Ads key-checked webhook, HubSpot, Google Sheet): active at once. Otherwise (the public
    /in/<token> link, where anyone can post any address with a 'yes'): pending, so `send_confirmations` emails a
    confirm link and only the person's own click makes them active - strangers can't be put on the list."""
    q = consent_question(f.get("answers"))
    # the address of the person who ticked - not the lead's (a colleague's form can attach to the same company lead)
    email = (f.get("email") or lead["email"] or "").strip().lower()
    if not q or not EMAIL_RE.match(email):
        return False
    acct = _account(conn)
    if db.is_suppressed(conn, email, acct):
        return False
    source = "ad" if str(f.get("source") or "").endswith("_ads") else "form"
    where = label + (f" ({f['ad_name']})" if f.get("ad_name") else "")
    consent = f'Answered yes to "{q}" on {where}, {_now().date().isoformat()}'
    row = conn.execute("SELECT * FROM news_contacts WHERE account_id=? AND email=?", (acct, email)).fetchone()
    if row and row["status"] in ("active", "bounced", "unsubscribed"):
        return row["status"] == "active"
    if not verified:
        if row:                       # already waiting for a confirmation click: leave it (no second email)
            return False
        link(conn)                    # the confirm link lives under the account's sign-up token: make sure it exists
        conn.execute("INSERT INTO news_contacts (account_id, email, name, company, consent, source, lead_id, status, created_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", (acct, email, (f.get("name") or lead["contact_name"] or "")[:80],
                                                   (f.get("company") or "")[:120], consent[:300], source, lead["id"], "pending",
                                                   _iso(_now())))
        conn.commit()
        return False
    if row:
        conn.execute("UPDATE news_contacts SET status='active', consent=?, source=?, lead_id=?, confirmed_at=? WHERE id=?",
                     (consent[:300], source, lead["id"], _iso(_now()), row["id"]))
    else:
        conn.execute("INSERT INTO news_contacts (account_id, email, name, company, consent, source, lead_id, status, created_at, confirmed_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?)", (acct, email, (f.get("name") or lead["contact_name"] or "")[:80],
                                                     (f.get("company") or "")[:120], consent[:300], source, lead["id"], "active",
                                                     _iso(_now()), _iso(_now())))
    conn.commit()
    return True


# ---------------------------------------------------------------- what the page shows
def overview(conn):
    s = settings(conn)
    acct = _account(conn)
    by = dict(conn.execute("SELECT COALESCE(source,'csv'), COUNT(*) FROM news_contacts WHERE account_id=? AND status='active' "
                           "GROUP BY COALESCE(source,'csv')", (acct,)).fetchall())
    pending = conn.execute("SELECT COUNT(*) FROM news_contacts WHERE account_id=? AND status='pending'", (acct,)).fetchone()[0]
    return {"url": url(conn), "has_link": bool(s.get("token")), "wording": s.get("wording") or DEFAULT_WORDING,
            "thanks_url": s.get("thanks_url") or "", "pending": pending,
            "by_source": {k: by.get(k, 0) for k in ("website", "ad", "form", "csv")}}
