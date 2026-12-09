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
              "booking_link", "postal_address", "call_to_action", "brand_link")
INHERITED_OFFER_KEYS = ("sender_name", "postal_address")
MAILBOX_KEYS = ("from_name", "from_email", "smtp_host", "smtp_port", "smtp_user", "smtp_password", "imap_host", "imap_port")
PRICING = ("cloudesk", "list", "none")
STATUSES = ("draft", "active", "paused", "stopped")
WINDOWS = {"morning": "11:30", "workday": "17:30"}     # lead's 09:00 until this time
GAP_MINUTES = 3                                         # default minutes between two cold emails from one mailbox
MODES = ("settings", "auto", "manual")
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
    _own_sources(conn, cfg, cid)
    return cid


def _own_sources(conn, cfg, cid):
    """Once: copy the lead sources the default campaign used from the main Settings into the campaign itself.
    From then on every campaign, the default one too, runs only the sources it set up (Settings has no
    Lead sources tab any more)."""
    camp = get(conn, cid)
    s = _json(camp["settings"])
    if s.get("sources_own"):
        return
    h = merged(cfg, camp).get("hunter", {})
    own = s.setdefault("hunter", {})
    m = h.get("maps") or {}
    if m.get("enabled") and m.get("niches") and m.get("cities") and not (own.get("maps") or {}).get("niches"):
        own["maps"] = {"niches": list(m["niches"]), "cities": list(m["cities"])}
    j = h.get("job_boards") or {}
    if j.get("enabled", True) and j.get("search_terms") and not (own.get("job_boards") or {}).get("search_terms"):
        own["job_boards"] = {"search_terms": list(j["search_terms"]), "countries": list(j.get("countries") or [])}
    hi = h.get("hiring") or {}
    if hi.get("enabled", True) and hi.get("keywords") and not (own.get("hiring") or {}).get("keywords"):
        own["hiring"] = {"keywords": list(hi["keywords"])}
    for src in ("funding", "agency_reviews"):
        if (own.get(src) or {}).get("enabled") is None:
            own[src] = {"enabled": bool((h.get(src) or {}).get("enabled"))}
    s["sources_own"] = True
    conn.execute("UPDATE campaigns SET settings=? WHERE id=?", (json.dumps(s), cid))
    conn.commit()


def default_id(conn):
    row = conn.execute("SELECT id FROM campaigns WHERE is_default=1").fetchone()
    return row["id"] if row else None


def get(conn, cid):
    return conn.execute("SELECT * FROM campaigns WHERE id=?", (cid,)).fetchone() if cid else None


def all_campaigns(conn):
    return conn.execute("SELECT * FROM campaigns ORDER BY is_default DESC, id").fetchall()


def info(camp):
    keys = camp.keys()
    return {"id": camp["id"], "name": camp["name"], "status": camp["status"], "is_default": bool(camp["is_default"]),
            "pricing": camp["pricing"], "mode": camp["mode"] if "mode" in keys else "settings",
            "currency": camp["currency"] if "currency" in keys else "USD"}


def price_list(camp):
    try:
        return json.loads(camp["price_list"] or "[]") if camp is not None else []
    except (TypeError, ValueError):
        return []


def payment(camp):
    return _json(camp["payment"]) if camp is not None and "payment" in camp.keys() else {}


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
    if snd.get("from_name"):
        out.setdefault("sending", {})["from_name"] = snd["from_name"]
    if snd.get("gap_minutes") not in (None, ""):
        out.setdefault("sending", {})["gap_minutes"] = max(1, min(30, int(snd["gap_minutes"])))
    if snd.get("verify_strict"):              # only addresses the checker confirmed get a cold email (verify.py)
        out.setdefault("sending", {})["verify_strict"] = True
    if snd.get("window") in WINDOWS:          # when cold emails go, in the lead's own time
        out.setdefault("sending", {}).update(window=snd["window"], window_start="09:00", window_end=WINDOWS[snd["window"]])
    from . import links as _links
    out["link_base"] = _links.of_campaign_settings(s)     # this business's own link domain ("" = the account's)
    reply_ids = [int(i) for i in (snd.get("reply_mailbox_ids") or []) if str(i).isdigit()]
    if not reply_ids and snd.get("reply_mailbox_id"):
        reply_ids = [int(snd["reply_mailbox_id"])]      # older campaigns saved one hot leads mailbox
    if reply_ids:
        out.setdefault("sending", {})["reply_mailbox_ids"] = reply_ids
    checks = (s.get("auditor") or {}).get("checks") or []
    from . import playbook as _pb
    pb = _pb.for_campaign(camp)
    if pb is None and camp["is_default"] and (camp["pricing"] if "pricing" in camp.keys() else "") == "cloudesk":
        pb = _pb.clean({**_pb.preset("developers"), "type": "developers"})    # Cloudesk Work sells developers
    out["playbook"] = pb
    from . import salesplan as _sp
    out["sales_plan"] = _sp.for_campaign(camp)          # approved Sales Plan or None (salesplan.py)
    if not checks and pb:
        from .auditor import CHECKS
        checks = [c for g in _pb.preset(pb["type"])["checks"] for c in CHECKS.get(g, [])]
    if checks:
        out.setdefault("auditor", {})["checks"] = list(checks)
    if s.get("interest"):
        out["interest"] = s["interest"]      # how interested people are answered (booking.py)
    if s.get("formats"):
        out["formats"] = s["formats"]        # approved email formats (formats.py)
    if s.get("goal"):
        out["goal"] = s["goal"]              # what a win is and what replies offer next (goals.py)
    if s.get("inbound"):
        out["inbound"] = s["inbound"]
    if s.get("exclude"):
        out["exclude"] = s["exclude"]        # "Never email these" (leadrules.py)        # inbound reply mode, Direct proposal, goal links (inbound.py)
    pay = payment(camp)
    out["_payment"] = {"provider": pay.get("provider") or "", "link_url": pay.get("link_url") or ""}   # no secrets
    mode = camp["mode"] if "mode" in camp.keys() else "settings"
    if mode in ("auto", "manual"):
        out["autopilot"] = mode == "auto"

    hunter = out.setdefault("hunter", {})
    h = s.get("hunter") or {}
    own_only = not camp["is_default"] or s.get("sources_own")
    if own_only:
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
    if h.get("daily_leads"):                  # the daily search keeps going until this many new leads (hunter.run)
        hunter["daily_leads"] = int(h["daily_leads"])
    if h.get("daily_auto"):                   # ...or as many as its mailboxes can email (hunter.auto_goal)
        hunter["daily_auto"] = True
    for src in ("funding", "agency_reviews"):
        if (h.get(src) or {}).get("enabled") is not None and own_only:
            hunter.setdefault(src, {})["enabled"] = bool(h[src]["enabled"])

    if pb:
        # Sources the playbook says don't fit this offer are off unless the campaign set them up itself
        # (e.g. Cloudesk Work sells developers: no Google Maps search for dentists from the main Settings).
        from . import playbook as _pbm
        for src, on in _pbm.preset(pb["type"]).get("sources", {}).items():
            own = bool((h.get(src) or {}).get("niches") or (h.get(src) or {}).get("search_terms")
                       or (h.get(src) or {}).get("keywords") or (h.get(src) or {}).get("enabled"))
            if not on and not own:
                hunter.setdefault(src, {})["enabled"] = False

    plan = out["sales_plan"]
    if plan:
        # An approved Sales Plan decides which lead sources fit this offer, unless the campaign set a source up
        # itself. Maps keywords x cities come from salesplan.search_queries (the hunter reads the plan directly);
        # job searches get the plan's job roles only when the campaign has no search terms of its own.
        for src in SOURCES:
            mine = h.get(src) or {}
            own = bool(mine.get("niches") or mine.get("search_terms") or mine.get("keywords") or mine.get("enabled"))
            if own:
                continue
            on = bool(plan["sources"].get(src))
            hs = hunter.setdefault(src, {})
            hs["enabled"] = on
            if on and own_only:
                # targets inherited from the main Settings belong to another offer: never search them here
                for k in ("niches", "cities", "search_terms", "keywords"):
                    hs.pop(k, None)
            if on and src == "job_boards" and plan["job_roles"] and not hs.get("search_terms"):
                hs["search_terms"] = list(plan["job_roles"])
            if on and src == "hiring" and plan["job_roles"] and not hs.get("keywords"):
                hs["keywords"] = list(plan["job_roles"])
        if out.get("playbook"):
            out["playbook"] = {**out["playbook"], "report": bool(plan["report"])}

    out["_campaign"] = info(camp)
    return out


def for_lead(conn, cfg, lead):
    """Settings for working on this lead. Safe to call twice: returns cfg unchanged if it already matches."""
    cid = (lead["campaign_id"] if lead is not None and "campaign_id" in lead.keys() else None) or default_id(conn)
    from . import links as _links
    if cfg.get("_campaign", {}).get("id") == cid and cid is not None:
        _links.remember(cfg)
        return cfg
    camp = get(conn, cid)
    if camp is None:
        _links.remember(None)
        return cfg
    base = cfg.get("_base", cfg)
    out = merged(base, camp)
    out["_base"] = base
    out = with_plan(conn, out, camp)
    _links.remember(out)
    return out


def with_plan(conn, out, camp):
    """Apply the account's plan rules to a campaign's settings (the trial runs without AI on leads and replies)."""
    from . import plans
    r = plans.rules(conn, camp["account_id"] if "account_id" in camp.keys() and camp["account_id"] else 1)
    out["_plan"] = r
    if r.get("ai_qualify") is False:
        out.setdefault("qualifier", {})["use_claude"] = False
    if "auto_send" in r:
        out.setdefault("quality", {})["approve_first"] = 0     # trial: its first emails go out by themselves
    if r.get("ai_replies") is False:
        out.setdefault("closer", {})["auto_reply"] = False
        out["_no_ai_replies"] = True
    return out


def uses_cloudesk_pricing(cfg):
    c = cfg.get("_campaign")
    return True if c is None else c.get("pricing") == "cloudesk"


def pricing_kind(cfg):
    c = cfg.get("_campaign")
    return "cloudesk" if c is None else c.get("pricing", "none")


def set_status(conn, camp, status):
    """Start, pause or stop a campaign. Stopping cancels its queued cold emails (replies and proposals still go);
    leads that never got email 1 go back to Qualified so a restart picks them up."""
    if status not in STATUSES[1:]:
        raise ValueError("Status must be active, paused or stopped.")
    conn.execute("UPDATE campaigns SET status=?, updated_at=? WHERE id=?", (status, db.now(), camp["id"]))
    cancelled = 0
    if status == "stopped":
        cancelled = conn.execute(
            "UPDATE messages SET status='skipped', note='campaign stopped' WHERE status IN ('approved','draft') "
            "AND kind IN ('first','followup','nurture') AND lead_id IN (SELECT id FROM leads WHERE campaign_id=?)",
            (camp["id"],)).rowcount
        conn.execute("UPDATE leads SET status='ready', seq_step=0 WHERE campaign_id=? AND status='in_sequence' AND id NOT IN "
                     "(SELECT lead_id FROM messages WHERE status='sent' AND kind IN ('first','followup','nurture'))", (camp["id"],))
    conn.commit()
    db.log_event(conn, None, f"campaign_{status}", camp["name"] + (f" ({cancelled} queued emails cancelled)" if cancelled else ""))
    return cancelled
