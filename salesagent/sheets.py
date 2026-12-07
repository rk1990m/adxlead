"""Google Sheets as an inbound source - no Google sign-in for the user.

The platform owner creates ONE Google Cloud service account (Admin, group "Google Sheets", key
GOOGLE_SERVICE_ACCOUNT_JSON = the downloaded JSON key). A user shares their lead sheet with that service account's
email (Viewer is enough), pastes the sheet link in the campaign's Inbound panel, confirms which column is the name,
email, phone, company and message, and every new row becomes an inbound lead (origin "received": a sheet can be typed
into by anyone with access, so we can't prove where a row came from).

Rows are read by `send` (every 3 minutes): only rows after the last one read, at most MAX_ROWS a pass. Rows already
in the sheet when it's connected are skipped unless the user asks to import them. Only oauth2.googleapis.com and
sheets.googleapis.com are called; the service account's private key never leaves the server and is never logged.
"""
import base64
import json
import logging
import re
import time

from . import db, net
from .config import env

log = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://sheets.googleapis.com/v4/spreadsheets"
SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
FIELDS = ("name", "email", "phone", "company", "website", "message")
HINTS = {"name": ("full name", "name", "naam", "contact"), "email": ("email", "e-mail", "mail"),
         "phone": ("phone", "mobile", "whatsapp", "contact number", "number"), "company": ("company", "business", "organisation", "organization"),
         "website": ("website", "site", "url"), "message": ("message", "requirement", "comments", "details", "query", "enquiry", "inquiry")}
MAX_ROWS = 100
_token = {"value": None, "exp": 0}


class SheetError(Exception):
    """A clear, user-facing reason."""


def _key():
    raw = env("GOOGLE_SERVICE_ACCOUNT_JSON")
    if not raw:
        return None
    try:
        k = json.loads(raw)
        return k if k.get("client_email") and k.get("private_key") else None
    except ValueError:
        return None


def account_email():
    k = _key()
    return k["client_email"] if k else ""


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _assertion(k, now):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = _b64(json.dumps({"iss": k["client_email"], "scope": SCOPE, "aud": TOKEN_URL, "iat": now, "exp": now + 3600}).encode())
    key = serialization.load_pem_private_key(k["private_key"].encode(), password=None)
    sig = key.sign(f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{head}.{claims}.{_b64(sig)}"


def access_token(http=None, now=None):
    now = int(now or time.time())
    if _token["value"] and _token["exp"] - 60 > now:
        return _token["value"]
    k = _key()
    if not k:
        raise SheetError("Google Sheets isn't switched on for this server yet (the owner adds a service account in Admin).")
    try:
        r = (http or net).post(TOKEN_URL, data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                                "assertion": _assertion(k, now)}, timeout=20)
    except ValueError as exc:                        # a broken private key: never echo it
        raise SheetError("The Google service account key in Admin can't be read - paste the JSON key again.") from exc
    if r.status_code != 200:
        raise SheetError("Google refused the service account key - check it in Admin.")
    data = r.json()
    _token.update(value=data["access_token"], exp=now + int(data.get("expires_in", 3600)))
    return _token["value"]


def sheet_id(value):
    v = str(value or "").strip()
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]{20,})", v) or re.fullmatch(r"([A-Za-z0-9_-]{20,})", v)
    if not m:
        raise SheetError("Paste the sheet's link (it has /spreadsheets/d/ in it).")
    return m.group(1)


def _range(tab):
    tab = str(tab or "").strip()[:100]
    return f"'{tab.replace(chr(39), chr(39) * 2)}'!A1:Z" if tab else "A1:Z"


def values(sid, tab="", http=None):
    from urllib.parse import quote
    r = (http or net).get(f"{API}/{sid}/values/{quote(_range(tab), safe='')}",
                          headers={"Authorization": f"Bearer {access_token(http)}"}, params={"majorDimension": "ROWS"}, timeout=20)
    if r.status_code in (403, 401):
        raise SheetError(f"Share the sheet with {account_email()} (Viewer is enough), then try again.")
    if r.status_code == 404:
        raise SheetError("That sheet wasn't found - check the link.")
    if r.status_code == 400:
        raise SheetError("That tab wasn't found - check the tab name (empty = the first tab).")
    if r.status_code != 200:
        raise SheetError(f"Google Sheets answered {r.status_code} - try again in a minute.")
    return r.json().get("values") or []


def headers(sid, tab="", http=None):
    """(column headers, number of data rows)."""
    vals = values(sid, tab, http)
    if not vals:
        raise SheetError("The sheet is empty - it needs a header row (Name, Email, ...).")
    return [str(h).strip()[:80] for h in vals[0]], max(0, len(vals) - 1)


def suggest(heads):
    """Suggested mapping {header: field}; the user confirms it once."""
    out, used = {}, set()
    for field in ("email", "phone", "company", "website", "message", "name"):
        for h in heads:
            low = h.strip().lower()
            if h in out or field in used:
                continue
            if any(w == low or w in low for w in HINTS[field]):
                out[h] = field
                used.add(field)
    return out


def clean_mapping(mapping):
    clean = {str(h)[:80]: f for h, f in (mapping or {}).items() if f in FIELDS}
    if "email" not in clean.values():
        raise SheetError("Pick which column has the email address.")
    if len(set(clean.values())) != len(clean):
        raise SheetError("Each field can come from one column only.")
    return clean


# ---------------------------------------------------------------- one sheet, one account
# Every account reads through the same platform service account, so Google would let any account read any sheet
# shared with it. The first account that connects a sheet owns it (platform table sheet_owners, like
# news_domain_owners for SES domains); no other account can preview, connect or read it.
TAKEN = "This sheet is already connected to another AdxLead account. Use a copy of the sheet, or ask us for help."


def _owners(conn):
    return "platform.sheet_owners" if db.is_tenant(conn) else "sheet_owners"


def owner_of(conn, sid):
    row = conn.execute(f"SELECT account_id FROM {_owners(conn)} WHERE sheet_id=?", (sid,)).fetchone()
    return int(row[0]) if row else None


def check_owner(conn, sid):
    """Raise SheetError when another account owns this sheet."""
    owner = owner_of(conn, sid)
    if owner is not None and owner != db.account_id_of(conn):
        raise SheetError(TAKEN)


def claim(conn, sid):
    """This account owns the sheet from now on (refused if another account got it first)."""
    me = db.account_id_of(conn)
    conn.execute(f"INSERT OR IGNORE INTO {_owners(conn)} (sheet_id, account_id, created_at) VALUES (?,?,?)", (sid, me, db.now()))
    conn.commit()
    check_owner(conn, sid)


def release(conn, sid):
    """Free the sheet when none of this account's campaigns reads it any more."""
    if sid and not conn.execute("SELECT 1 FROM inbound_sources WHERE sheet_id=?", (sid,)).fetchone():
        conn.execute(f"DELETE FROM {_owners(conn)} WHERE sheet_id=? AND account_id=?", (sid, db.account_id_of(conn)))
        conn.commit()


def read_new(conn, cfg, src, http=None):
    """New rows of one campaign's sheet -> inbound leads. Returns how many rows were handled."""
    from . import inbound
    try:
        claim(conn, src["sheet_id"])        # sheets connected before owners were kept are claimed on first read
    except SheetError as exc:
        db.set_setting(conn, f"sheet_error:{src['campaign_id']}", str(exc)[:300])
        return 0
    try:
        vals = values(src["sheet_id"], src["sheet_tab"] or "", http)
    except SheetError as exc:
        db.set_setting(conn, f"sheet_error:{src['campaign_id']}", str(exc)[:300])
        return 0
    if not vals:
        return 0
    heads = [str(h).strip()[:80] for h in vals[0]]
    mapping = json.loads(src["sheet_map"] or "{}")
    start = max(1, int(src["sheet_row"] or 1))
    n = 0
    for i in range(start, min(len(vals), start + MAX_ROWS)):
        row = {heads[j]: vals[i][j] for j in range(min(len(heads), len(vals[i]))) if heads[j]}
        row["_row"] = i + 1
        if any(str(v).strip() for k, v in row.items() if k != "_row"):
            try:
                inbound.receive(conn, cfg, src["campaign_id"], None, channel="sheet",
                                lead_shape=inbound.from_row(row, mapping, src["sheet_id"][:12]))
            except Exception as exc:
                log.warning("sheets: row %s of campaign %s failed: %s", i + 1, src["campaign_id"], exc)
        n += 1
        conn.execute("UPDATE inbound_sources SET sheet_row=? WHERE id=?", (i + 1, src["id"]))
        conn.commit()
    db.set_setting(conn, f"sheet_error:{src['campaign_id']}", "")
    return n


def poll(conn, cfg, http=None):
    if not _key():
        return 0
    n = 0
    for src in conn.execute("SELECT * FROM inbound_sources WHERE sheet_id IS NOT NULL").fetchall():
        n += read_new(conn, cfg, src, http)
    return n
