"""Per-campaign "Never email these" (campaign settings `exclude` {presets, words}), set by the user in the campaign
form. Any account; nothing is excluded unless the campaign ticks a preset or adds words.

Presets: government (gov/mil domains and their country forms, "State of", "Dept of", ministries, public agencies, NHS,
police...), education (universities, colleges, school districts, edu/ac domains), junior (junior / intern / student /
graduate / entry-level / trainee roles in the job they're hiring for), recruiters (staffing and recruitment agencies).
Words: the user's own, matched against company name, email, website and job title ("careers@" = that inbox,
".gov" = that domain ending, anything else = a whole-word match).

Used in three places so nothing slips through: the Qualifier (new leads), `sweep` from `work` (leads already waiting:
disqualified, their unsent cold emails skipped) and the send pass (last check right before an email goes out).
"""
import json
import re
from urllib.parse import urlparse

GOV_HOSTS = re.compile(
    r"(^|\.)("
    r"(gov|mil)(\.[a-z]{2})?|gc\.ca|gouv\.[a-z]{2}|govt\.nz|gob\.[a-z]{2}|go\.(jp|kr|id|th|ke|tz|ug)|"
    r"state\.[a-z]{2}\.us|nhs\.uk|nhs\.net|police\.uk|mod\.uk|europa\.eu|int"
    r")$")
EDU_HOSTS = re.compile(r"(^|\.)(edu(\.[a-z]{2})?|ac\.[a-z]{2}|k12\.[a-z]{2}\.us|sch\.uk)$")

GOV_NAMES = re.compile(
    r"\b(state of|dep(artmen)?t\.? of|dept\b|county of|county\b|city of|town of|village of|ministry|government|"
    r"municipal(ity)?|city council|county council|borough council|district council|parliament|"
    r"public schools?|school district|nhs\b|police department|sheriff|fire department|"
    r"(canada|canada's|canadian|national|federal|state|government|public health|drug|"
    r"environment(al)? protection)\b.{0,25}\bagency)", re.I)
EDU_NAMES = re.compile(r"\b(university|universit[äéà]t|universidad|universit[ée]|college|polytechnic|"
                       r"institute of technology|community college|school district)\b", re.I)
JUNIOR_ROLE = re.compile(
    r"\b(junior|jr\.?|graduate|grad|new grad|intern|interns|internship|student|working student|"
    r"entry[- ]level|apprentice|apprenticeship|trainee|co-?op|placement|fresher)\b", re.I)


PRESETS = {
    "government": "Government bodies and public agencies",
    "education": "Universities, colleges and schools",
    "junior": "Junior, intern, student or graduate roles",
    "recruiters": "Recruitment and staffing agencies",
}
RECRUITER_NAMES = re.compile(r"\b(recruit\w*|staffing|talent (acquisition|solutions|partners)|headhunt\w*|"
                             r"employment agency|placement agency|personnel)\b", re.I)


def clean(d):
    """Whitelist the campaign's exclude settings."""
    d = d if isinstance(d, dict) else {}
    presets = [p for p in (d.get("presets") or []) if p in PRESETS]
    words = []
    for w in d.get("words") or []:
        w = str(w or "").strip().lower()[:60]
        if len(w) >= 2 and w not in words:
            words.append(w)
    return {"presets": presets, "words": words[:50]}


def rules_of(cfg):
    return clean((cfg or {}).get("exclude"))


def applies(cfg, conn=None):
    """True when the campaign excludes anything."""
    r = rules_of(cfg)
    return bool(r["presets"] or r["words"])


def _host(value):
    v = str(value or "").strip().lower()
    if not v:
        return ""
    if "@" in v and "/" not in v:
        return v.rsplit("@", 1)[1]
    host = urlparse(v if "//" in v else "//" + v).hostname or ""
    return host[4:] if host.startswith("www.") else host


def _get(lead, key):
    try:
        return lead[key] if key in lead.keys() else None
    except AttributeError:
        return (lead or {}).get(key)


def _job_text(lead, facts=None):
    parts = [_get(lead, "signal") or "", _get(lead, "niche") or ""]
    hiring = (facts or {}).get("hiring") if isinstance(facts, dict) else None
    if isinstance(hiring, dict):
        for k in ("roles", "titles", "dev_roles"):
            v = hiring.get(k)
            if isinstance(v, list):
                parts += [json.dumps(x) if isinstance(x, dict) else str(x) for x in v]
        ats = hiring.get("ats")
        if isinstance(ats, dict):
            parts += [str(x) for x in ats.get("dev_roles") or []]
    return " ".join(parts)


def reject_reason(lead, facts=None, rules=None):
    """Why this lead must not be emailed under the campaign's exclude rules, or None."""
    r = clean(rules) if rules is not None else {"presets": list(PRESETS), "words": []}
    company = _get(lead, "company") or ""
    email = str(_get(lead, "email") or "").lower()
    hosts = {_host(email), _host(_get(lead, "website"))} - {""}
    job = _job_text(lead, facts)
    p = r["presets"]
    if "government" in p and (any(GOV_HOSTS.search(h) for h in hosts) or GOV_NAMES.search(company)):
        return "excluded: government body"
    if "education" in p and (any(EDU_HOSTS.search(h) for h in hosts) or EDU_NAMES.search(company)):
        return "excluded: university or school"
    if "junior" in p and (m := JUNIOR_ROLE.search(job)):
        return f"excluded: {m.group(0).lower()} role"
    if "recruiters" in p and RECRUITER_NAMES.search(company):
        return "excluded: recruitment or staffing agency"
    text = " ".join([company, email, " ".join(hosts), job]).lower()
    for w in r["words"]:
        if w.endswith("@"):
            hit = email.startswith(w)
        elif w.startswith("."):
            hit = any(h.endswith(w) for h in hosts)
        else:
            hit = re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", text) is not None
        if hit:
            return f"excluded: matches \"{w}\""
    return None


def sweep(conn, cfg, limit=2000):
    """Leads already found or waiting: disqualify the ones these rules reject and skip their unsent cold emails.
    Returns how many leads were stopped."""
    from . import campaigns, db
    rows = conn.execute("SELECT * FROM leads WHERE status IN ('new','audited','ready','in_sequence') "
                        "ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
    n = 0
    for lead in rows:
        lcfg = campaigns.for_lead(conn, cfg, lead)
        if not applies(lcfg):
            continue
        facts = (db.latest_audit(conn, lead["id"]) or {}).get("facts") or {}
        why = reject_reason(lead, facts, rules_of(lcfg))
        if not why:
            continue
        stop(conn, lead["id"], why)
        n += 1
    return n


def stop(conn, lead_id, why):
    from . import db
    conn.execute("UPDATE messages SET status='skipped', note=? WHERE lead_id=? AND kind IN ('first','followup','nurture') "
                 "AND status IN ('draft','approved','escalated','queued')", (why[:200], int(lead_id)))
    conn.commit()
    db.update_lead(conn, lead_id, fit_reason=why)
    db.set_status(conn, lead_id, "disqualified", why)
