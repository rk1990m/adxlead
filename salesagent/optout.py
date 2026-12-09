"""Unsubscribe: an address that opts out stops getting emails from that sender (one account), in every campaign
of that account. Other AdxLead accounts are not affected (the master database never stores who unsubscribed).

Whose emails stop:
- a shared inbox (info@, contact@, sales@, smiledental@...) opted out -> all of that company's shared inboxes
- a person (ceo@, director@, rohit@, j.smith@...) opted out -> only that person
Senior or named people are mailed until they opt out themselves. When a shared inbox says no, the leads of
that account (this campaign too) move to a senior/named person the master knows; otherwise they stop.
Emails are never made up: only addresses found on the company's website, Google Maps, job boards etc.

Ways to opt out, all with the same effect:
- the link in every cold email (`/u/<token>`, confirm page, then POST)
- Gmail / Yahoo one-click button (List-Unsubscribe + List-Unsubscribe-Post headers, POST to the same URL)
- replying "unsubscribe" (closer) or the owner marking the lead unsubscribed
"""
import hashlib
import hmac
import logging
import re

from . import db

log = logging.getLogger(__name__)
from .config import env

PURPOSE = b"adxlead-unsubscribe:"

# Shared inboxes: whoever reads info@ usually reads contact@ too. Job titles (ceo@, founder@) count as people.
ROLE = {"info", "contact", "contacts", "hello", "hi", "hey", "sales", "admin", "office", "support", "help", "enquiries",
        "enquiry", "inquiries", "inquiry", "mail", "email", "team", "general", "reception", "frontdesk", "booking",
        "bookings", "appointments", "service", "services", "customerservice", "care", "marketing", "accounts", "billing",
        "hr", "jobs", "careers", "noreply", "no-reply", "webmaster", "web", "studio", "clinic", "shop", "store", "orders",
        "privacy", "legal", "abuse", "press", "media", "news", "newsletter", "feedback", "security", "compliance", "gdpr",
        "dpo", "partners", "partnerships", "events", "editor", "editorial", "hiring", "recruitment", "finance", "invoices",
        "recruiting", "recruiter", "recruiters", "talent", "people", "job", "career", "customercare", "apply"}
# Parts of a local part that mean a shared or hiring inbox, not a person (recruiting@, talentteam@, dliapps@,
# applicantaccom@, hrteam@): a greeting never uses them as a first name.
ROLE_PARTS = ("recruit", "talent", "career", "applicant", "apps", "hiring", "hrteam", "jobs", "customercare")


SENIOR = {"ceo", "founder", "cofounder", "owner", "director", "md", "president", "cto", "coo", "cfo", "cmo", "cio",
          "vp", "head", "partner", "principal", "chairman", "chair", "gm", "managingdirector", "proprietor", "boss"}
BUSINESS = ("clinic", "dental", "studio", "office", "shop", "store", "group", "agency", "media", "law", "legal", "salon",
            "spa", "cafe", "restaurant", "hotel", "academy", "school", "care", "health", "realty", "homes", "design",
            "digital", "solutions", "services", "consult", "tech", "labs", "global", "india", "uk", "usa", "official")
_ROLE = {r.replace("-", "") for r in ROLE}


def kind(email):
    """'person' (senior post or a person's name: ceo@, director@, rohit@, j.smith@) or 'shared' (info@, sales@,
    smiledental@). Unknown words count as shared - safer for opt-outs."""
    local, _, host = (email or "").lower().partition("@")
    local = local.split("+")[0]
    tokens = [t for t in re.split(r"[._\-]+", local) if t]
    flat = "".join(tokens)
    label = host.split(".")[0] if host else ""
    if any(t in SENIOR for t in tokens) or flat in SENIOR:
        return "person"
    if flat in _ROLE or not flat.isalpha() or (len(label) >= 4 and (label in flat or flat in label)):
        return "shared"
    if any(w in flat for w in BUSINESS) or any(w in flat for w in ROLE_PARTS):
        return "shared"
    if len(tokens) == 2 and all(t.isalpha() for t in tokens):
        return "person"                       # john.smith, j.smith, john_s
    return "person" if 3 <= len(flat) <= 12 else "shared"   # rohit, priya, jsmith


TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "sir", "madam", "shri", "smt"}
_SUFFIXES = re.compile(r"[,.]?\s+(pvt\.?\s*ltd\.?|private\s+limited|llc|l\.l\.c\.|inc\.?|ltd\.?|limited|llp|corp\.?|"
                       r"corporation|co\.?|gmbh|plc|pty\.?\s*ltd\.?)$", re.I)


def plain_first(name):
    """The first word of a typed name, only when it is a plain word ("Priya", "O'Neil", "Anne-Marie"); else "".
    Names come from public forms and scraped pages: "Hi evil-pay.ca/claim," in an email from the user's own domain
    to whatever address was typed must not happen. Returned as a one-item list's worth: use `[x] if x else []`."""
    parts = str(name or "").split()
    w = parts[0].strip(".,") if parts else ""
    return w if 2 <= len(w) <= 40 and w.replace("-", "").replace("'", "").isalpha() else ""


def first_name(lead):
    """A real person's first name to greet, or None. Not when the saved "name" is really an inbox or the business:
    info@ saved as "Info", "Sales Team", the company's own name, or something that isn't a word."""
    def get(k):
        try:
            return lead[k] or ""
        except (KeyError, IndexError):
            return ""
    raw = " ".join(get("contact_name").split())
    parts = [p.strip(".,") for p in raw.split()]
    while parts and parts[0].lower().rstrip(".") in TITLES:
        parts.pop(0)
    if not parts:
        return None
    first, low = parts[0], parts[0].lower()
    email = get("email").lower()
    local = email.split("@")[0].split("+")[0]
    company = " ".join(get("company").split()).lower()
    if (low in _ROLE or low in SENIOR or len(first) < 2 or not first.replace("-", "").replace("'", "").isalpha()
            or raw.lower() == company or (low == local and kind(email) == "shared")
            or any(w in low for w in ("team", "office", "admin", "support", "sales"))):
        return None
    return first[0].upper() + first[1:]


def greeting_name(lead):
    """Who an email opens with: the person's first name; for a shared inbox with no name, "<Company> team";
    else None (the writer then says "Hi there")."""
    name = first_name(lead)
    if name:
        return name
    try:
        email, company = lead["email"] or "", " ".join((lead["company"] or "").split())
    except (KeyError, IndexError):
        return None
    company = _SUFFIXES.sub("", company).strip(" ,.")
    if email and kind(email) == "shared" and company and len(company.split()) <= 4 and len(company) <= 40:
        return f"{company} team"
    return None


def is_role(email):
    return kind(email) == "shared"


def _key():
    k = env("ADXLEAD_MASTER_KEY")
    return k.encode() if k else None


def token(lead_id, account_id=None):
    """Unsubscribe token. The owner's look like "<lead>.<sig>" (unchanged); a customer account's carry the
    account too ("a<acct>-<lead>.<sig>") because each account has its own lead ids."""
    from .config import current_account_id
    key = _key()
    acct = int(account_id or current_account_id())
    if not key or not lead_id:
        return None
    ident = str(lead_id) if acct == 1 else f"a{acct}-{lead_id}"
    sig = hmac.new(key, PURPOSE + ident.encode(), hashlib.sha256).hexdigest()[:20]
    return f"{ident}.{sig}"


def parse(tok):
    """(account_id, lead_id) inside a valid token, else (None, None)."""
    ident = str(tok).split(".", 1)[0]
    try:
        if ident.startswith("a") and "-" in ident:
            acct, lid = (int(x) for x in ident[1:].split("-", 1))
        else:
            acct, lid = 1, int(ident)
    except (ValueError, TypeError):
        return None, None
    good = token(lid, acct)
    return (acct, lid) if good and hmac.compare_digest(good, str(tok)) else (None, None)


def contact_token(contact_id, account_id):
    """Unsubscribe token for someone on a customer's uploaded newsletter list: "c<acct>-<contact>.<sig>"."""
    key = _key()
    if not key or not contact_id:
        return None
    ident = f"c{int(account_id)}-{int(contact_id)}"
    return f"{ident}.{hmac.new(key, PURPOSE + ident.encode(), hashlib.sha256).hexdigest()[:20]}"


def parse_contact(tok):
    """(account_id, contact_id) inside a valid list-contact token, else (None, None)."""
    ident = str(tok).split(".", 1)[0]
    if not ident.startswith("c") or "-" not in ident:
        return None, None
    try:
        acct, cid = (int(x) for x in ident[1:].split("-", 1))
    except (ValueError, TypeError):
        return None, None
    good = contact_token(cid, acct)
    return (acct, cid) if good and hmac.compare_digest(good, str(tok)) else (None, None)


def contact_url(contact, account_id):
    base = env("PUBLIC_BASE_URL").rstrip("/")     # newsletters are account-wide: the account's Public address
    t = contact_token(contact["id"], account_id)
    return f"{base}/u/{t}" if base and t else None


def lead_id_from(tok):
    """The lead id inside a valid owner token, else None (kept for older callers)."""
    acct, lid = parse(tok)
    return lid if acct == 1 else None


def url(lead, cfg=None):
    from . import links
    base = links.base(cfg)
    t = token(lead["id"]) if lead else None
    return f"{base}/u/{t}" if base and t else None


def other_email(conn, company_id, account):
    """A named person at the company this account may still write to (shared inboxes only as a last resort)."""
    rows = conn.execute("SELECT email FROM master_emails WHERE company_id=? AND status!='invalid' "
                        "ORDER BY status='valid' DESC, id", (company_id,)).fetchall() if company_id else []
    ok = [r["email"] for r in rows if not db.is_suppressed(conn, r["email"], account)]
    return next((e for e in ok if not is_role(e)), None) or (ok[0] if ok else None)


def person_email(conn, company_id, account, exclude=()):
    """A senior/named person at the company this account may still write to."""
    rows = conn.execute("SELECT email FROM master_emails WHERE company_id=? AND status!='invalid' "
                        "ORDER BY status='valid' DESC, id", (company_id,)).fetchall() if company_id else []
    return next((r["email"] for r in rows if r["email"] not in exclude and not is_role(r["email"])
                 and not db.is_suppressed(conn, r["email"], account)), None)


def unsubscribe(conn, lead, how):
    """Stop this account's emails to the address (and, for a shared inbox, the company's other shared inboxes).
    Leads move to a senior/named person if one is known (the account's other campaigns also to any address that
    is still allowed), otherwise they stop. Returns leads stopped."""
    account = db.account_of(conn, lead)
    try:      # newsletters too: unsubscribe them in the user's Mailchimp / Brevo list
        from . import bulk
        bulk.remove(conn, lead["email"])
    except Exception as exc:
        log.warning("bulk unsubscribe failed: %s", exc)
    try:      # remembered for every account (kind of offer + date only), so others can respect it too
        from . import campaigns as _c, master as _m
        camp = _c.get(conn, lead["campaign_id"] or _c.default_id(conn))
        _m.signal(conn, lead["email"], "unsubscribed", _m.offer_category(_c.merged({}, camp) if camp else {}), lead["company_id"])
    except Exception as exc:
        log.warning("opt-out signal not recorded: %s", exc)
    db.suppress(conn, lead["email"], f"unsubscribed ({how})", account_id=account,
                company_id=lead["company_id"] if is_role(lead["email"]) else None, campaign_id=lead["campaign_id"])
    camps = [r["id"] for r in conn.execute("SELECT id FROM campaigns WHERE account_id=?", (account,))]
    rows = conn.execute(
        f"SELECT * FROM leads WHERE (id=? OR (company_id IS NOT NULL AND company_id=?) OR (email IS NOT NULL AND lower(email)=?)) "
        f"AND (campaign_id IS NULL OR campaign_id IN ({','.join('?' * len(camps)) or 'NULL'}))",
        (lead["id"], lead["company_id"], (lead["email"] or "").lower(), *camps)).fetchall()
    n = 0
    for row in rows:
        if row["status"] in ("won", "unsubscribed"):
            continue
        if row["id"] == lead["id"]:
            # this campaign: a shared inbox said no -> a senior/named person may still be written to
            other = person_email(conn, row["company_id"], account, exclude=((lead["email"] or "").lower(),)) \
                if is_role(lead["email"]) else None
        else:
            if not db.is_suppressed(conn, row["email"], account):
                continue                                   # already writing to someone who didn't opt out
            other = other_email(conn, row["company_id"], account)
        if other:
            db.cancel_pending(conn, row["id"])
            change = {"email": other}
            if row["status"] in ("in_sequence", "nurture"):
                change.update(status="ready", seq_step=0)
            db.update_lead(conn, row["id"], **change)
            db.log_event(conn, row["id"], "contact_changed", f"{row['email']} opted out; writing to {other}")
            continue
        db.cancel_pending(conn, row["id"])
        db.set_status(conn, row["id"], "unsubscribed", f"opted out ({how}) from campaign #{lead['campaign_id']}")
        n += 1
    return n
