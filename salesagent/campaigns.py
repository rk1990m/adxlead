"""Campaigns: one per website/offer the owner sells.

Every lead belongs to one campaign. Agents look up the lead's campaign and work with that campaign's
settings layered over the main settings (`for_lead`). The first campaign is the default: its empty fields
use the main Settings, so an install with one campaign behaves exactly as before.

A business is in one campaign at a time (leads are unique by domain/email), so a prospect never gets
emails about two offers at once.
"""
import copy
import json
import logging

from . import crypto, db

log = logging.getLogger(__name__)

OFFER_KEYS = ("company", "website", "one_liner", "pitch", "proof_points", "sender_name", "sender_title",
              "booking_link", "postal_address", "call_to_action")
INHERITED_OFFER_KEYS = ("sender_name", "postal_address")
MAILBOX_KEYS = ("from_name", "from_email", "smtp_host", "smtp_port", "smtp_user", "smtp_password", "imap_host", "imap_port")
PRICING = ("cloudesk", "none")
SOURCES = ("maps", "job_boards", "hiring", "funding", "agency_reviews")


def _json(raw):
    try:
        return json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}


def ensure_default(conn, cfg):
    """Create the first campaign from the current settings (once) and give it every lead without one."""
    row = conn.execute("SELECT id FROM campaigns WHERE is_default=1").fetchone()
    if not row:
        offer = cfg.get("offer", {})
        name = offer.get("company") or "My business"
        cur = conn.execute("INSERT INTO campaigns (name, status, is_default, pricing, settings, mailbox, created_at, updated_at) "
                           "VALUES (?, 'active', 1, ?, '{}', '{}', ?, ?)",
                           (name, "cloudesk" if "cloudesk" in name.lower() else "none", db.now(), db.now()))
        cid = cur.lastrowid
        log.info("Created the default campaign %r", name)
    else:
        cid = row["id"]
    conn.execute("UPDATE leads SET campaign_id=? WHERE campaign_id IS NULL", (cid,))
    conn.commit()
    return cid


def default_id(conn):
    row = conn.execute("SELECT id FROM campaigns WHERE is_default=1").fetchone()
    return row["id"] if row else None


def get(conn, cid):
    return conn.execute("SELECT * FROM campaigns WHERE id=?", (cid,)).fetchone() if cid else None


def all_campaigns(conn):
    return conn.execute("SELECT * FROM campaigns ORDER BY is_default DESC, id").fetchall()


def info(camp):
    return {"id": camp["id"], "name": camp["name"], "status": camp["status"], "is_default": bool(camp["is_default"]),
            "pricing": camp["pricing"]}


def merged(base, camp):
    """Main settings with this campaign's overrides on top. Empty override fields mean "use the main value".
    Lead sources are the exception for non-default campaigns: a source runs only if the campaign sets it
    up, so a new campaign never repeats the default campaign's searches."""
    out = copy.deepcopy(base)
    if camp is None:
        return out
    s = _json(camp["settings"])
    offer = out.setdefault("offer", {})
    if not camp["is_default"]:
        # A new business must not inherit the main offer's words (company, title, facts, booking link):
        # only the person and the postal address carry over.
        main = base.get("offer", {})
        offer.clear()
        offer.update({k: main.get(k) for k in INHERITED_OFFER_KEYS if main.get(k)})
        offer["company"] = camp["name"]
        out.setdefault("qualifier", {})["ideal_customer"] = ""
    for k, v in (s.get("offer") or {}).items():
        if k in OFFER_KEYS and v not in (None, "", []):
            offer[k] = v
    extra_banned = (s.get("offer") or {}).get("banned_phrases") or []
    offer["banned_phrases"] = list(base.get("offer", {}).get("banned_phrases", [])) + [b for b in extra_banned if b]

    q = s.get("qualifier") or {}
    if q.get("ideal_customer"):
        out.setdefault("qualifier", {})["ideal_customer"] = q["ideal_customer"]
    if q.get("min_score") not in (None, ""):
        out.setdefault("qualifier", {})["min_score"] = int(q["min_score"])
    seq = s.get("sequence") or {}
    if seq.get("followup_days"):
        out.setdefault("sequence", {})["followup_days"] = [int(d) for d in seq["followup_days"]][:3]
    snd = s.get("sending") or {}
    if snd.get("daily_limit") not in (None, ""):
        out.setdefault("sending", {})["daily_limit"] = int(snd["daily_limit"])

    hunter = out.setdefault("hunter", {})
    h = s.get("hunter") or {}
    if not camp["is_default"]:
        for src in SOURCES:
            hunter.setdefault(src, {})["enabled"] = False
    maps = h.get("maps") or {}
    if maps.get("niches") and maps.get("cities"):
        hunter.setdefault("maps", {}).update(enabled=True, niches=list(maps["niches"]), cities=list(maps["cities"]))
    jobs = h.get("job_boards") or {}
    if jobs.get("search_terms"):
        jb = hunter.setdefault("job_boards", {})
        jb.update(enabled=True, search_terms=list(jobs["search_terms"]))
        if jobs.get("countries"):
            jb["countries"] = list(jobs["countries"])
    hiring = h.get("hiring") or {}
    if hiring.get("keywords"):
        hunter.setdefault("hiring", {}).update(enabled=True, keywords=list(hiring["keywords"]))
    for src in ("funding", "agency_reviews"):
        if (h.get(src) or {}).get("enabled") is not None and not camp["is_default"]:
            hunter.setdefault(src, {})["enabled"] = bool(h[src]["enabled"])

    out["_campaign"] = info(camp)
    return out


def for_lead(conn, cfg, lead):
    """Settings for working on this lead. Safe to call twice: returns cfg unchanged if it already matches."""
    cid = (lead["campaign_id"] if lead is not None and "campaign_id" in lead.keys() else None) or default_id(conn)
    if cfg.get("_campaign", {}).get("id") == cid and cid is not None:
        return cfg
    camp = get(conn, cid)
    if camp is None:
        return cfg
    base = cfg.get("_base", cfg)
    out = merged(base, camp)
    out["_base"] = base
    return out


def uses_cloudesk_pricing(cfg):
    c = cfg.get("_campaign")
    return True if c is None else c.get("pricing") == "cloudesk"


def mailbox(camp):
    """Sending/reading details for this campaign, or None to use the main mailbox.
    `own_server` is True when it has its own SMTP login; otherwise only the From name/address change."""
    if camp is None:
        return None
    m = _json(camp["mailbox"])
    if not any(m.get(k) for k in MAILBOX_KEYS):
        return None
    out = {k: m.get(k) or "" for k in MAILBOX_KEYS}
    if out["smtp_password"]:
        try:
            out["smtp_password"] = crypto.decrypt(out["smtp_password"])
        except crypto.SecretUnreadable:
            log.warning("Campaign %s: saved mailbox password can't be decrypted - re-enter it", camp["id"])
            out["smtp_password"] = ""
    out["own_server"] = bool(out["smtp_host"] and out["smtp_user"])
    out["key"] = f"campaign:{camp['id']}" if out["own_server"] else "main"
    return out


def mailbox_key(conn, campaign_id):
    mb = mailbox(get(conn, campaign_id or default_id(conn)))
    return mb["key"] if mb else "main"
