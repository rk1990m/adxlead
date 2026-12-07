"""Inbound leads: people who contact the user first - a website form, Zapier / n8n, or an email to contact@.

Ways in (per campaign):
- capture link  POST /in/<token> (form fields or JSON: name, email, company, website, phone, message). One token per
                campaign (`inbound_sources`), registered in platform.public_tokens kind 'inbound' for customer accounts.
                A hidden `website_url` field is a honeypot. Limits: 20 per IP per hour, 200 per link per day.
- mailbox       a mailbox with `inbound_campaign_id` set (Mailboxes page): a NEW sender writing to it becomes a lead of
                that campaign. Automatic mail (no-reply, notifications, newsletters, our own addresses) is skipped.

What happens: vendor pitches (someone selling to the user) are logged and ignored; a known person or company is
attached to their existing lead; anyone else becomes a lead (source 'inbound'). Then the normal reply flow answers
(closer.handle_reply: category, AI reply with the campaign's booking way, guard.problems, quality check, escalation).
The first FIRST_APPROVALS inbound replies of each campaign always wait for the owner. FITS is scored from what they
wrote when AI is on (informational: they came to us, so a low score never drops them).
"""
import json
import logging
import re
import secrets
import time
from datetime import datetime, timezone

from . import campaigns, closer, db, guard, llm, master
from .deliverability import FREE

log = logging.getLogger(__name__)

FIRST_APPROVALS = 10
PER_IP_HOUR = 20
PER_LINK_DAY = 200
EMAIL_RE = re.compile(r"^[^@\s<>\"']+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
VENDOR = re.compile(r"\b(rank (?:your|you) (?:site|website)|seo (?:services|package|audit for you)|guest post|backlinks?|"
                    r"lead generation services|we (?:can|will) (?:help|build|grow) (?:you|your)|(?:offshore|dedicated) "
                    r"(?:team|developers) for you|partnership opportunity|increase your (?:sales|traffic|revenue)|"
                    r"white[- ]label (?:seo|services) for you|book (?:a|your) free (?:demo|audit) with us)\b", re.I)
AUTO_FROM = re.compile(r"(no-?reply|do-?not-?reply|mailer-daemon|postmaster|notifications?@|newsletter|bounce|alerts?@|"
                       r"calendar-notification|@.*\.(?:mailchimp|sendgrid|hubspot|intercom)\.)", re.I)
AUTO_SUBJECT = re.compile(r"^(auto(?:matic)? reply|out of office|undeliverable|delivery status|your (?:order|receipt|invoice))",
                          re.I)
_ip_hits: dict = {}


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
    """A new link; the old one stops working (e.g. it leaked to spammers)."""
    old = source_for(conn, campaign_id, create=False)
    if old:
        conn.execute("DELETE FROM inbound_sources WHERE id=?", (old["id"],))
        if db.is_tenant(conn):
            conn.execute("DELETE FROM platform.public_tokens WHERE token=? AND kind='inbound'", (old["token"],))
        conn.commit()
    return source_for(conn, campaign_id)


def allowed(conn, src, ip, now=None):
    """Rate limits for the public link. False = refuse."""
    t = now or time.time()
    hits = [h for h in _ip_hits.get((src["token"], ip), []) if t - h < 3600]
    if len(hits) >= PER_IP_HOUR:
        return False
    _ip_hits[(src["token"], ip)] = hits + [t]
    day = datetime.now(timezone.utc).date().isoformat()
    n = conn.execute("SELECT COUNT(*) FROM inbound_log WHERE campaign_id=? AND channel!='email' AND created_at>=?",
                     (src["campaign_id"], day)).fetchone()[0]
    return n < PER_LINK_DAY


def clean_fields(data):
    """Only the fields we use, trimmed. Everything here is outsiders' text."""
    g = lambda k, n: " ".join(str((data or {}).get(k) or "").split())[:n]
    msg = str((data or {}).get("message") or (data or {}).get("text") or "").strip()[:4000]
    return {"name": g("name", 120), "email": g("email", 200).lower(), "company": g("company", 160),
            "website": g("website", 300), "phone": g("phone", 40), "message": msg, "honeypot": g("website_url", 300)}


# ---------------------------------------------------------------- the decision
def _log(conn, campaign_id, channel, email, result, lead_id=None):
    conn.execute("INSERT INTO inbound_log (campaign_id, channel, email, result, lead_id, created_at) VALUES (?,?,?,?,?,?)",
                 (campaign_id, channel, email, result, lead_id, db.now()))
    conn.commit()


def is_automatic(msg, own_addresses=()):
    sender = (msg.get("from") or "").lower()
    return (not sender or sender in own_addresses or bool(AUTO_FROM.search(sender))
            or bool(AUTO_SUBJECT.search(msg.get("subject") or "")))


def _existing(conn, email):
    row = conn.execute("SELECT * FROM leads WHERE lower(email)=? ORDER BY updated_at DESC LIMIT 1", (email,)).fetchone()
    if row:
        return row
    domain = email.rpartition("@")[2]
    if domain and domain not in FREE:
        return conn.execute("SELECT * FROM leads WHERE domain=? ORDER BY updated_at DESC LIMIT 1", (domain,)).fetchone()
    return None


def receive(conn, cfg, campaign_id, data, channel="form", message_id=None, subject=None, now=None):
    """Handle one inbound contact. Returns {result, lead_id?}. result: dropped | invalid | ignored | attached | new."""
    now = now or datetime.now(timezone.utc)
    f = clean_fields(data)
    if f["honeypot"]:
        _log(conn, campaign_id, channel, f["email"], "dropped")
        return {"result": "dropped"}
    if not EMAIL_RE.match(f["email"]) or not (f["message"] or channel == "email"):
        return {"result": "invalid"}
    if VENDOR.search(f["message"]) or VENDOR.search(subject or ""):
        _log(conn, campaign_id, channel, f["email"], "ignored")
        return {"result": "ignored"}
    msg = {"from": f["email"], "subject": subject or f"New enquiry from {f['name'] or f['email']}", "body": f["message"],
           "message_id": message_id, "in_reply_to": None, "attachments": (data or {}).get("attachments") or [],
           "risky_links": (data or {}).get("risky_links") or []}
    lead = _existing(conn, f["email"])
    result = "attached"
    if lead is None:
        domain = f["email"].rpartition("@")[2]
        website = f["website"] if f["website"].startswith(("http://", "https://")) else ""
        if domain in FREE:
            from urllib.parse import urlparse
            domain = (urlparse(website).hostname or "").removeprefix("www.") if website else ""
        lid = db.add_lead(conn, source="inbound", company=f["company"] or f["name"] or f["email"], email=f["email"],
                          domain=domain or None, website=website or (f"https://{domain}" if domain else None),
                          contact_name=f["name"] or None, phone=f["phone"] or None, campaign_id=campaign_id,
                          signal=f"Contacted you ({'email' if channel == 'email' else 'website form'}): {f['message'][:500]}")
        lead = db.get_lead(conn, lid) if lid else _existing(conn, f["email"])
        result = "new" if lid else "attached"
        if lead is None:
            _log(conn, campaign_id, channel, f["email"], "invalid")
            return {"result": "invalid"}
        if lid:
            db.set_status(conn, lid, "replied", f"contacted you ({channel})")
            from . import crm
            crm.note(conn, lid, f"AdxLead: they contacted you ({'email' if channel == 'email' else 'website form'})\n\n{f['message'][:3000]}")
            _score(conn, lead, cfg, f["message"])
    lcfg = campaigns.for_lead(conn, cfg, lead)
    closer.handle_reply(conn, db.get_lead(conn, lead["id"]), msg, cfg, now)
    _first_waits(conn, lead["id"], campaign_id)
    _log(conn, campaign_id, channel, f["email"], result, lead["id"])
    master.email_event(conn, f["email"], "replied")      # a person wrote: the address works
    return {"result": result, "lead_id": lead["id"], "campaign": lcfg.get("_campaign", {}).get("id")}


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
