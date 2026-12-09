"""What is working, from an account's own results:

- `attribution`: replies, meetings and won deals per lead source (Google Maps, hiring signal, funding news, people who
  contacted you first...), so the user puts more effort where meetings come from.
- `icp`: the business types and cities of the clients the account won (or, until it has a few wins, the leads who said
  they were interested), with the ones its active campaigns don't target yet.
- `weekly`: a short weekly summary for the account owner (sent from `work` once a week, `weekly_due`).

Only the account's own data is read; nothing here crosses accounts. Small numbers are labelled as small rather than
turned into confident advice.
"""
import json
import logging
from datetime import datetime, timedelta, timezone

from . import campaigns
from .schedule import iso

log = logging.getLogger(__name__)

SOURCE_LABELS = {
    "maps": "Google Maps and directories",
    "hiring": "Hiring signal (job posts)",
    "funding": "Funding news",
    "agency_reviews": "Agency review sites",
    "inbound": "Contacted you first",
    "email": "Contacted you first",
    "import": "Your own list",
    "manual": "Your own list",
}
MIN_TO_COMPARE = 20          # emailed leads a source needs before it can be called the best
MIN_WINS = 3                 # below this many won clients, the ICP uses interested replies instead
WEEKLY_EVERY = timedelta(days=7)


def label(source):
    return SOURCE_LABELS.get((source or "").lower(), (source or "Other").replace("_", " ").capitalize())


def _pct(a, b):
    return round(100 * a / b) if b else None


def attribution(conn, days=90, now=None):
    """Per source label: found, emailed, replied, interested, meetings, won, with rates. `best` = the source with the
    most meetings (then replies) per emailed lead among sources with enough emails to compare."""
    now = now or datetime.now(timezone.utc)
    since = iso(now - timedelta(days=days))
    q = lambda sql: {r[0]: r[1] for r in conn.execute(sql, (since,))}
    found = q("SELECT source, COUNT(*) FROM leads WHERE created_at >= ? GROUP BY source")
    emailed = q("SELECT l.source, COUNT(DISTINCT m.lead_id) FROM messages m JOIN leads l ON l.id=m.lead_id "
                "WHERE m.kind='first' AND m.status='sent' AND m.sent_at >= ? GROUP BY l.source")
    replied = q("SELECT l.source, COUNT(DISTINCT m.lead_id) FROM messages m JOIN leads l ON l.id=m.lead_id "
                "WHERE m.kind='inbound' AND m.created_at >= ? GROUP BY l.source")
    interested = q("SELECT l.source, COUNT(DISTINCT m.lead_id) FROM messages m JOIN leads l ON l.id=m.lead_id "
                   "WHERE m.kind='inbound' AND m.category='interested' AND m.created_at >= ? GROUP BY l.source")
    meetings = q("SELECT l.source, COUNT(DISTINCT e.lead_id) FROM events e JOIN leads l ON l.id=e.lead_id "
                 "WHERE e.type='status:meeting_booked' AND e.created_at >= ? GROUP BY l.source")
    won = q("SELECT l.source, COUNT(DISTINCT e.lead_id) FROM events e JOIN leads l ON l.id=e.lead_id "
            "WHERE e.type='status:won' AND e.created_at >= ? GROUP BY l.source")
    groups = {}
    for src in set(found) | set(emailed) | set(replied) | set(meetings) | set(won):
        g = groups.setdefault(label(src), {"source": label(src), "found": 0, "emailed": 0, "replied": 0,
                                           "interested": 0, "meetings": 0, "won": 0})
        for key, d in (("found", found), ("emailed", emailed), ("replied", replied), ("interested", interested),
                       ("meetings", meetings), ("won", won)):
            g[key] += d.get(src, 0)
    rows = []
    for g in groups.values():
        base = g["emailed"] or g["found"]          # "contacted you first" leads are never emailed first
        g["reply_rate"] = _pct(g["replied"], base)
        g["meeting_rate"] = _pct(g["meetings"], base)
        g["enough"] = base >= MIN_TO_COMPARE
        rows.append(g)
    rows.sort(key=lambda g: (-g["won"], -g["meetings"], -g["replied"], -g["found"]))
    ranked = [g for g in rows if g["enough"]]
    best = None
    if len(ranked) >= 2 and ranked[0]:
        top = max(ranked, key=lambda g: ((g["meeting_rate"] or 0), (g["reply_rate"] or 0)))
        if (top["meeting_rate"] or 0) > 0 or (top["reply_rate"] or 0) > 0:
            best = top["source"]
    note = None
    if not ranked:
        note = f"Too early to compare: a source needs at least {MIN_TO_COMPARE} emailed leads."
    elif len(ranked) < 2:
        note = "Only one source has enough emails so far, so there is nothing to compare it with yet."
    return {"days": days, "rows": rows, "best": best, "note": note}


def _won_leads(conn):
    return conn.execute("SELECT DISTINCT l.id, l.niche, l.city, l.source FROM leads l JOIN events e ON e.lead_id=l.id "
                        "WHERE e.type='status:won'").fetchall()


def _interested_leads(conn):
    return conn.execute("SELECT DISTINCT l.id, l.niche, l.city, l.source FROM leads l JOIN messages m ON m.lead_id=l.id "
                        "WHERE m.kind='inbound' AND m.category='interested'").fetchall()


def _norm(v):
    return " ".join(str(v or "").strip().lower().split())


def _targets(conn, cfg):
    """Business types and cities the account's active campaigns already search for."""
    niches, cities = set(), set()
    for camp in campaigns.all_campaigns(conn):
        if camp["status"] != "active":
            continue
        try:
            c = campaigns.merged(cfg or {}, camp)
        except Exception:
            continue
        h = c.get("hunter", {})
        niches |= {_norm(x) for x in (h.get("maps", {}).get("niches") or [])}
        niches |= {_norm(x) for x in (h.get("job_boards", {}).get("search_terms") or [])}
        cities |= {_norm(x) for x in (h.get("maps", {}).get("cities") or [])}
    return niches, cities


def icp(conn, cfg=None, top=6):
    """The kinds of business that buy (or, with fewer than MIN_WINS clients, that say they are interested)."""
    winners = _won_leads(conn)
    basis = "won"
    if len(winners) < MIN_WINS:
        basis = "interested"
        winners = _interested_leads(conn)
    if not winners:
        return {"basis": None, "count": 0, "niches": [], "cities": [], "sources": [],
                "note": "No interested replies or won clients yet. This fills in as people answer."}
    niches_t, cities_t = _targets(conn, cfg)

    def tally(field, targeted):
        counts, names = {}, {}
        for w in winners:
            key = _norm(w[field])
            if not key:
                continue
            counts[key] = counts.get(key, 0) + 1
            names.setdefault(key, str(w[field]).strip())
        total = {}
        for key in counts:
            total[key] = conn.execute(f"SELECT COUNT(*) FROM leads WHERE lower(trim({field}))=?", (key,)).fetchone()[0]
        out = [{"name": names[k], "count": n, "of": total.get(k) or n, "rate": _pct(n, total.get(k) or n),
                "targeted": any(k == t or k in t or t in k for t in targeted) if targeted else False}
               for k, n in counts.items()]
        out.sort(key=lambda x: (-x["count"], -(x["rate"] or 0)))
        return out[:top]

    src = {}
    for w in winners:
        src[label(w["source"])] = src.get(label(w["source"]), 0) + 1
    note = None
    if basis == "interested":
        note = (f"Based on {len(winners)} lead{'s' if len(winners) != 1 else ''} who said they were interested. "
                f"After {MIN_WINS} won clients this switches to the clients who paid.")
    return {"basis": basis, "count": len(winners), "niches": tally("niche", niches_t), "cities": tally("city", cities_t),
            "sources": sorted(({"source": k, "count": v} for k, v in src.items()), key=lambda x: -x["count"]),
            "note": note}


# ---------------------------------------------------------------- weekly email

def weekly(conn, cfg=None, now=None):
    """Plain-text summary of the last 7 days for the account owner."""
    now = now or datetime.now(timezone.utc)
    since = iso(now - timedelta(days=7))
    one = lambda sql, *a: conn.execute(sql, (since, *a)).fetchone()[0] or 0
    found = one("SELECT COUNT(*) FROM leads WHERE created_at >= ?")
    emailed = one("SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='first' AND status='sent' AND sent_at >= ?")
    replied = one("SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='inbound' AND created_at >= ?")
    interested = one("SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='inbound' AND category='interested' AND created_at >= ?")
    meetings = one("SELECT COUNT(DISTINCT lead_id) FROM events WHERE type='status:meeting_booked' AND created_at >= ?")
    won = one("SELECT COUNT(DISTINCT lead_id) FROM events WHERE type='status:won' AND created_at >= ?")
    waiting = conn.execute("SELECT COUNT(*) FROM messages WHERE status IN ('draft','escalated')").fetchone()[0]
    a = attribution(conn, days=30, now=now)
    i = icp(conn, cfg)
    lines = ["Your week in AdxLead (last 7 days)", "",
             f"- New leads found: {found}",
             f"- Leads emailed for the first time: {emailed}",
             f"- Replies: {replied} (interested: {interested})",
             f"- Meetings booked: {meetings}",
             f"- Won: {won}", ""]
    if waiting:
        lines += [f"Waiting for you: {waiting} email{'s' if waiting != 1 else ''} to approve or answer.", ""]
    if a["best"]:
        b = next(r for r in a["rows"] if r["source"] == a["best"])
        lines += [f"Working best (last 30 days): {b['source']}, {b['reply_rate'] or 0}% replied, "
                  f"{b['meetings']} meeting{'s' if b['meetings'] != 1 else ''}.", ""]
    elif a["note"]:
        lines += [a["note"], ""]
    if i["niches"]:
        what = "clients who paid" if i["basis"] == "won" else "leads who said they were interested"
        top = ", ".join(n["name"] for n in i["niches"][:3])
        lines.append(f"Your {what} are mostly: {top}.")
        new = [n["name"] for n in i["niches"] if not n["targeted"]][:2]
        if new:
            lines.append("Not in any active campaign yet: " + ", ".join(new) + ". Consider adding them.")
        lines.append("")
    if not any((found, emailed, replied, meetings, won)):
        lines += ["Nothing happened this week. Check that a campaign is active and its mailboxes can send.", ""]
    lines.append("Full numbers: Reports in your AdxLead dashboard.")
    return "\n".join(lines)


def weekly_due(conn, now=None):
    from . import db
    now = now or datetime.now(timezone.utc)
    last = db.get_setting(conn, "weekly_report_at")
    if last:
        try:
            if now - datetime.fromisoformat(last) < WEEKLY_EVERY:
                return False
        except ValueError:
            pass
    return True


def send_weekly(conn, cfg=None, now=None, sender=None):
    """Send the weekly summary once a week (to the account's alert address and Slack, like other owner alerts).
    Returns True when sent. The setting `weekly_report` = 'off' turns it off."""
    from . import db, notify
    if (db.get_setting(conn, "weekly_report") or "on") == "off" or not weekly_due(conn, now):
        return False
    now = now or datetime.now(timezone.utc)
    db.set_setting(conn, "weekly_report_at", now.replace(microsecond=0).isoformat())
    if not conn.execute("SELECT 1 FROM leads LIMIT 1").fetchone():
        return False                      # nothing to report yet; the first week starts counting now
    body = weekly(conn, cfg, now)
    sent = (sender or notify.owner)("Your week in AdxLead", body, cfg)
    if sent:
        db.set_setting(conn, "weekly_report_sent_at", now.replace(microsecond=0).isoformat())
    return bool(sent)


# ---------------------------------------------------------------- Sales Plan suggestions (learning from results)
# Which buyer types and markets of a campaign's Sales Plan answer, compared only when each group has enough emailed
# leads. A suggestion carries a small patch (`change`) that `apply_change` turns into a new plan; nothing here saves
# or changes a plan - the user applies it, and the changed plan must be approved again.

NEGATIVE_REPLIES = ("not_interested", "unsubscribe", "bounce", "auto_reply", "out_of_office", "spam")
MIN_RATIO = 2.0              # a group must reply at least this many times as often as the other to be called out
MIN_REPLIES = 3              # ...and have at least this many replies itself
MIN_NEW_PLACE = 2            # positive replies from a place not in the plan before suggesting it


def _round5(pct):
    return int(5 * round(pct / 5.0))


def _place(v):
    """'Dubai, UAE' -> 'dubai' (the city part, normalised)."""
    return _norm(str(v or "").split(",")[0])


def _found_by(raw):
    """leads.found_by as written by the Hunter: JSON {term, place, buyer?, market?} (hunter._found_by) or the plain
    'search term | place'. -> dict with term, place, buyer, market (empty strings when unknown)."""
    out = {"term": "", "place": "", "buyer": "", "market": ""}
    if not raw:
        return out
    s = str(raw).strip()
    if s.startswith("{"):
        try:
            d = json.loads(s)
        except ValueError:
            d = None
        if isinstance(d, dict):
            out["term"] = str(d.get("term") or d.get("search_term") or d.get("keyword") or "")
            out["place"] = str(d.get("place") or d.get("city") or d.get("location") or "")
            out["buyer"] = str(d.get("buyer") or "")
            out["market"] = str(d.get("market") or d.get("country") or "")
            return out
    term, _, place = s.partition("|")
    out["term"], out["place"] = term.strip(), place.strip()
    return out


def _match_buyer(plan, term):
    t = _norm(term)
    if not t:
        return None
    for b in plan["buyers"]:
        if t in {_norm(x) for x in b["search_terms"]} | {_norm(b["name"])}:
            return b["name"]
    for b in plan["buyers"]:
        for x in b["search_terms"] + [b["name"]]:
            x = _norm(x)
            if x and (x in t or t in x):
                return b["name"]
    return None


def _code(v):
    v = str(v or "").strip()
    if len(v) == 2 and v.isalpha():
        return v.upper()
    try:
        from .sources import maps as maps_source
        return maps_source.country_code(v) if v else None
    except Exception:
        return None


def _same_country(a, b):
    """'UAE' == 'United Arab Emirates' == 'AE' (the Hunter stores ISO codes for plan searches)."""
    if not _norm(a) or not _norm(b):
        return False
    if _norm(a) == _norm(b):
        return True
    ca, cb = _code(a), _code(b)
    return bool(ca and cb and ca == cb)


def _match_market(plan, place, country=""):
    """-> (market country, plan city or None), or (None, None)."""
    p, c = _place(place), _norm(country)
    if p:
        for m in plan["markets"]:
            for city in m["cities"]:
                if _place(city) == p:
                    return m["country"], city
        for m in plan["markets"]:
            if _norm(m["country"]) == p:
                return m["country"], None
    if c:
        for m in plan["markets"]:
            if _same_country(m["country"], country):
                return m["country"], None
    return None, None


def _campaign_leads(conn, campaign_id):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(leads)")}
    fb = "found_by" if "found_by" in cols else "NULL AS found_by"
    rows = conn.execute(f"SELECT id, niche, city, country, {fb} FROM leads WHERE campaign_id=?", (int(campaign_id),)).fetchall()
    ids = lambda sql: {r[0] for r in conn.execute(sql, (int(campaign_id),))}
    emailed = ids("SELECT DISTINCT m.lead_id FROM messages m JOIN leads l ON l.id=m.lead_id "
                  "WHERE l.campaign_id=? AND m.kind='first' AND m.status='sent'")
    neg = ",".join("'%s'" % x for x in NEGATIVE_REPLIES)
    replied = ids("SELECT DISTINCT m.lead_id FROM messages m JOIN leads l ON l.id=m.lead_id "
                  "WHERE l.campaign_id=? AND m.kind='inbound'")
    positive = ids("SELECT DISTINCT m.lead_id FROM messages m JOIN leads l ON l.id=m.lead_id WHERE l.campaign_id=? "
                   f"AND m.kind='inbound' AND (m.category IS NULL OR m.category NOT IN ({neg}))")
    interested = ids("SELECT DISTINCT m.lead_id FROM messages m JOIN leads l ON l.id=m.lead_id "
                     "WHERE l.campaign_id=? AND m.kind='inbound' AND m.category='interested'")
    interested |= ids("SELECT DISTINCT e.lead_id FROM events e JOIN leads l ON l.id=e.lead_id WHERE l.campaign_id=? "
                      "AND e.type IN ('status:interested','status:meeting_booked','status:proposal_sent','status:won')")
    won = ids("SELECT DISTINCT e.lead_id FROM events e JOIN leads l ON l.id=e.lead_id "
              "WHERE l.campaign_id=? AND e.type='status:won'")
    return rows, emailed, replied, positive, interested, won


def _sid(change):
    import hashlib
    return hashlib.sha1(json.dumps(change, sort_keys=True).encode()).hexdigest()[:12]


def _times(a, b):
    """'3x as often' wording; None when the gap is too small to mention."""
    if b <= 0:
        return "far more often than"
    r = a / b
    if r < MIN_RATIO:
        return None
    return f"about {int(round(r))}x as often as"


def _compare(groups, min_emailed):
    """groups: {name: {"emailed", "replied", ...}} -> (best, worst, best_rate, worst_rate, wording) or None."""
    ready = {k: g for k, g in groups.items() if g["emailed"] >= min_emailed}
    if len(ready) < 2:
        return None
    rate = lambda g: g["replied"] / g["emailed"]
    best = max(ready, key=lambda k: (rate(ready[k]), ready[k]["interested"]))
    worst = min(ready, key=lambda k: (rate(ready[k]), ready[k]["interested"]))
    if best == worst or ready[best]["replied"] < MIN_REPLIES:
        return None
    words = _times(rate(ready[best]), rate(ready[worst]))
    if not words:
        return None
    return best, worst, ready[best], ready[worst], words


def _rates(b, w):
    wr = 100 * w["replied"] / w["emailed"]
    br = _round5(100 * b["replied"] / b["emailed"])
    wtxt = "none so far" if w["replied"] == 0 else f"{_round5(wr) or 'under 5'}%"
    return f"{br}% of emailed leads replied, against {wtxt}"


def plan_suggestions(conn, campaign_id, plan, min_emailed=MIN_TO_COMPARE):
    """Plain-English ideas for changing a campaign's Sales Plan from its own results. -> [{id, text, change}].
    Only the campaign's own leads are read; groups are compared only with >= min_emailed emailed leads each."""
    if not plan or (not plan.get("buyers") and not plan.get("markets")):
        return []
    rows, emailed, replied, positive, interested, won = _campaign_leads(conn, campaign_id)
    if not rows:
        return []
    by_buyer, by_country, by_city, new_places = {}, {}, {}, {}
    new = lambda: {"emailed": 0, "replied": 0, "interested": 0, "won": 0}
    for r in rows:
        fb = _found_by(r["found_by"])
        buyer = _match_buyer(plan, fb["buyer"]) or _match_buyer(plan, fb["term"]) or _match_buyer(plan, r["niche"])
        country, city = _match_market(plan, fb["place"], fb["market"] or r["country"])
        if not country:
            country, city = _match_market(plan, r["city"], r["country"])
        lid = r["id"]
        if lid in emailed:
            for groups, key in ((by_buyer, buyer), (by_country, country), (by_city, (country, city) if city else None)):
                if key:
                    g = groups.setdefault(key, new())
                    g["emailed"] += 1
                    g["replied"] += lid in replied
                    g["interested"] += lid in interested
                    g["won"] += lid in won
        # a place that answered well but is not in the plan
        if (lid in positive or lid in interested) and not city:
            lcity = str(r["city"] or "").split(",")[0].strip()
            lcountry = str(r["country"] or "").strip() or (country or "")
            if lcity and lcountry and _place(lcity) != _norm(lcountry):
                k = (_norm(country or lcountry), _place(lcity))
                d = new_places.setdefault(k, {"country": country or lcountry, "city": lcity, "n": 0})
                d["n"] += 1
    out = []

    def add(text, change):
        out.append({"id": _sid(change), "text": text, "change": change})

    # buyer types
    c = _compare(by_buyer, min_emailed)
    if c:
        best, worst, b, w, words = c
        add(f"{best} reply {words} {worst} ({_rates(b, w)}). Put {best} first in your searches?",
            {"focus_buyer": best})
    # countries
    who = plan["buyers"][0]["name"] if len(plan["buyers"]) == 1 else "Leads"
    c = _compare(by_country, min_emailed)
    if c:
        best, worst, b, w, words = c
        if w["replied"] == 0 and w["interested"] == 0:
            add(f"{who} in {best} reply {words} in {worst}, where no one has replied yet ({_rates(b, w)}). "
                f"Stop searching in {worst} and spend those emails on {best}?", {"drop_market": worst})
        else:
            add(f"{who} in {best} reply {words} in {worst} ({_rates(b, w)}). Find more in {best} first?",
                {"focus_market": best})
    # cities inside one country
    for m in plan["markets"]:
        cities = {k[1]: g for k, g in by_city.items() if k[0] == m["country"]}
        c = _compare(cities, min_emailed)
        if c:
            best, worst, b, w, words = c
            add(f"In {m['country']}, leads in {best} reply {words} in {worst} ({_rates(b, w)}). "
                f"Search {best} first?", {"focus_city": {"country": m["country"], "city": best}})
    # new places seen among good replies
    for d in sorted(new_places.values(), key=lambda d: -d["n"]):
        if d["n"] < MIN_NEW_PLACE:
            continue
        m = next((m for m in plan["markets"] if _same_country(m["country"], d["country"])), None)
        said = f"{d['n']} leads in {d['city']} answered with interest"
        if m:
            if len(m["cities"]) >= 6:
                continue                      # the plan holds at most 6 cities a market
            add(f"{said}, but {d['city']} is not one of your {m['country']} cities. Add it?",
                {"add_cities": {"country": m["country"], "cities": [d["city"]]}})
        elif len(plan["markets"]) < 10:
            add(f"{said} ({d['country']}), a country that is not in your plan. Add {d['country']} with {d['city']}?",
                {"add_market": {"country": d["country"], "cities": [d["city"]]}})
    seen, uniq = set(), []
    for s in out:
        if s["id"] not in seen:
            seen.add(s["id"])
            uniq.append(s)
    return uniq[:8]


class ChangeError(ValueError):
    pass


def apply_change(plan, change):
    """A new plan dict with one suggestion's patch applied (not saved, not cleaned). Raises ChangeError."""
    import copy
    p = copy.deepcopy(plan)
    ch = change if isinstance(change, dict) else {}
    same = lambda a, b: _norm(a) == _norm(b)
    if "focus_buyer" in ch:
        hit = [b for b in p["buyers"] if same(b["name"], ch["focus_buyer"])]
        if not hit:
            raise ChangeError("That buyer type is no longer in the plan.")
        p["buyers"] = hit + [b for b in p["buyers"] if b not in hit]
    elif "focus_market" in ch:
        hit = [m for m in p["markets"] if same(m["country"], ch["focus_market"])]
        if not hit:
            raise ChangeError("That market is no longer in the plan.")
        p["markets"] = hit + [m for m in p["markets"] if m not in hit]
    elif "drop_market" in ch:
        keep = [m for m in p["markets"] if not same(m["country"], ch["drop_market"])]
        if len(keep) == len(p["markets"]):
            raise ChangeError("That market is no longer in the plan.")
        if not keep:
            raise ChangeError("This would leave the plan with no market.")
        p["markets"] = keep
    elif "focus_city" in ch:
        fc = ch["focus_city"] or {}
        m = next((m for m in p["markets"] if same(m["country"], fc.get("country"))), None)
        if not m or not any(same(c, fc.get("city")) for c in m["cities"]):
            raise ChangeError("That city is no longer in the plan.")
        m["cities"] = [c for c in m["cities"] if same(c, fc["city"])] + [c for c in m["cities"] if not same(c, fc["city"])]
    elif "add_cities" in ch:
        ac = ch["add_cities"] or {}
        m = next((m for m in p["markets"] if same(m["country"], ac.get("country"))), None)
        if not m:
            raise ChangeError("That market is no longer in the plan.")
        add = [c for c in (ac.get("cities") or []) if c and not any(same(c, x) for x in m["cities"])]
        if len(m["cities"]) + len(add) > 6:
            raise ChangeError("This market already has 6 cities. Remove one first.")
        m["cities"] = m["cities"] + add
    elif "add_market" in ch:
        am = ch["add_market"] or {}
        if not am.get("country") or any(same(m["country"], am["country"]) for m in p["markets"]):
            raise ChangeError("That country is already in the plan.")
        if len(p["markets"]) >= 10:
            raise ChangeError("The plan already has 10 markets. Remove one first.")
        p["markets"] = p["markets"] + [{"country": am["country"], "cities": list(am.get("cities") or [])[:6],
                                        "language": "en", "local_terms": []}]
    else:
        raise ChangeError("Unknown change.")
    p["approved"], p["approved_at"] = False, ""
    p["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return p
