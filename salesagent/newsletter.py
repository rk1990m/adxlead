"""AdxLead Bulk: newsletters to people who already know the customer, sent through the platform's Amazon SES.

Who may get one (`AUDIENCES`), never anyone else:
- clients: leads whose deal was won or paid
- replied: leads who wrote back (an inbound message)
- inbound: people who contacted the customer first (origin verified / received; never suspicious or uploaded)
- booked: people who booked a call
- list: the customer's subscribers - website sign-ups confirmed by email, people who ticked "email me" on an ad or
  website form, and uploaded lists (news_contacts, subscribe.py). Ad / form leads WITHOUT that tick are only in
  "inbound", which the app leaves unticked and warns about (a form is consent to be contacted, not to a newsletter).
Leads we only found and cold-emailed never qualify. Unsubscribed, bounced (master invalid), erased and suspicious
addresses are always left out (`db.is_suppressed`).

How much (`allowance`): the plan's monthly emails (plans.bulk_per_month: Starter 1,000, Growth 3,000, Agency
10,000; trial 0; owner no limit), then unexpired credits from packs (`news_credits`, oldest first). Nothing carries
over to the next month.

Safety (`state`, kept in settings `news_state`): a new account sends 100 emails (test 1), then 200 (test 2), each
judged 24 hours after its last email: bounce under 3% and no complaint. Then full sending. At any time, the last 7
days at bounce >= 3% or complaint >= 0.1% pause sending until the platform owner resumes it (Admin). SES bounce and
complaint events arrive at /webhooks/ses (webhooks_ses.py) and suppress the address for the whole account.

Mail goes From the customer's verified domain (news_domains), with their postal address, an unsubscribe link on
their own link domain (RFC 8058 one-click headers) and a Reply-To on their mailbox. `send` cron calls `tick`.
"""
import json
import logging
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from . import crm_list, db, optout, plans, ses, subscribe
from .config import env

log = logging.getLogger(__name__)

AUDIENCES = {"clients": "Clients (deal won or paid)", "replied": "People who replied to you",
             "inbound": "Everyone who contacted you first, also without ticking 'email me' (more spam reports)",
             "booked": "People who booked a call",
             "list": "Your subscribers (website sign-ups, 'email me' ticks on ad and website forms, uploaded lists)"}
_AUD_SQL = {
    "clients": "(l.status='won' OR EXISTS (SELECT 1 FROM deals d WHERE d.lead_id=l.id AND d.status IN ('paid','won')))",
    "replied": "EXISTS (SELECT 1 FROM messages m WHERE m.lead_id=l.id AND m.kind='inbound')",
    "inbound": "COALESCE(l.origin,'') IN ('verified','received')",
    "booked": "EXISTS (SELECT 1 FROM bookings b WHERE b.lead_id=l.id)",
}
TEST_SIZES = (100, 200)          # test 1, test 2
JUDGE_AFTER = timedelta(hours=24)
BOUNCE_LIMIT = 0.03
COMPLAINT_LIMIT = 0.001
WINDOW = timedelta(days=7)
PER_PASS = 200                   # most emails one `send` pass sends for one account (SES rate is per second)
CREDIT_MONTHS = 12
LOCAL_RE = r"^[a-z0-9][a-z0-9._-]{0,40}$"
SENT_STATES = ("sent", "delivered", "bounced", "complained")
TESTS_PER_DAY = 10               # test copies per account a day (they skip the allowance and carry no unsubscribe link)


class NewsError(Exception):
    """A clear, user-facing reason."""


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat(timespec="seconds")


def _account(conn):
    return db.account_id_of(conn)


# ---------------------------------------------------------------- quota
def _month_start(now=None):
    n = now or _now()
    return n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def sent_this_month(conn, now=None):
    q = ",".join("?" * len(SENT_STATES))
    return conn.execute(f"SELECT COUNT(*) FROM news_sends WHERE status IN ({q}) AND sent_at>=?",
                        (*SENT_STATES, _iso(_month_start(now)))).fetchone()[0]


def credits_left(conn, now=None):
    return conn.execute("SELECT COALESCE(SUM(amount-used),0) FROM news_credits WHERE expires_at>? AND used<amount",
                        (_iso(now or _now()),)).fetchone()[0]


def allowance(conn, cfg=None, now=None):
    """{'monthly', 'used', 'monthly_left', 'credits', 'left'} - left None = no limit (owner)."""
    acct = _account(conn)
    plan = plans.for_account(conn, acct, cfg)
    if plans.rules(conn, acct, cfg).get("bulk") is False or plans.rules(conn, acct, cfg).get("expired"):
        monthly = 0
    else:
        monthly = plans.bulk_per_month(plan)
    used = sent_this_month(conn, now)
    credits = credits_left(conn, now)
    if monthly is None:
        return {"monthly": None, "used": used, "monthly_left": None, "credits": credits, "left": None}
    mleft = max(0, monthly - used)
    return {"monthly": monthly, "used": used, "monthly_left": mleft, "credits": credits, "left": mleft + credits}


def _use_credits(conn, n, now=None):
    """Count n emails sent beyond the monthly allowance against the oldest unexpired credits."""
    for row in conn.execute("SELECT id, amount, used FROM news_credits WHERE expires_at>? AND used<amount ORDER BY expires_at, id",
                            (_iso(now or _now()),)).fetchall():
        if n <= 0:
            break
        take = min(n, row["amount"] - row["used"])
        conn.execute("UPDATE news_credits SET used=used+? WHERE id=?", (take, row["id"]))
        n -= take


def add_credits(conn, amount, source="admin", months=CREDIT_MONTHS, now=None):
    amount = int(amount)
    if not 1 <= amount <= 10_000_000:
        raise NewsError("Credits must be between 1 and 10,000,000.")
    n = now or _now()
    conn.execute("INSERT INTO news_credits (account_id, amount, source, expires_at, created_at) VALUES (?,?,?,?,?)",
                 (_account(conn), amount, source, _iso(n + timedelta(days=30 * int(months))), _iso(n)))
    conn.commit()


# ---------------------------------------------------------------- safety state
def state(conn):
    try:
        s = json.loads(db.get_setting(conn, "news_state") or "{}")
    except ValueError:
        s = {}
    s.setdefault("stage", "test1")
    return s


def _save_state(conn, s):
    db.set_setting(conn, "news_state", json.dumps(s))


def _stage_cap(conn, s):
    """How many more emails the current stage allows (None = no stage limit)."""
    if s["stage"] in ("test1", "test2"):
        size = TEST_SIZES[0] if s["stage"] == "test1" else TEST_SIZES[1]
        return max(0, size - int(s.get("stage_sent", 0)))
    return None


def rates(conn, since):
    q = ",".join("?" * len(SENT_STATES))
    sent = conn.execute(f"SELECT COUNT(*) FROM news_sends WHERE status IN ({q}) AND sent_at>=?", (*SENT_STATES, _iso(since))).fetchone()[0]
    bounced = conn.execute("SELECT COUNT(*) FROM news_sends WHERE status='bounced' AND sent_at>=?", (_iso(since),)).fetchone()[0]
    complained = conn.execute("SELECT COUNT(*) FROM news_sends WHERE status='complained' AND sent_at>=?", (_iso(since),)).fetchone()[0]
    return {"sent": sent, "bounced": bounced, "complained": complained,
            "bounce_rate": bounced / sent if sent else 0.0, "complaint_rate": complained / sent if sent else 0.0}


def check_health(conn, notify_owner=None, now=None):
    """Move test stages forward and pause on bad numbers. Returns the state."""
    n = now or _now()
    s = state(conn)
    if s["stage"] == "paused":
        return s
    if s["stage"] in ("test1", "test2") and _stage_cap(conn, s) == 0 and s.get("stage_last"):
        if n - datetime.fromisoformat(s["stage_last"]) >= JUDGE_AFTER:
            r = rates(conn, datetime.fromisoformat(s["stage_started"]))
            if r["bounce_rate"] < BOUNCE_LIMIT and r["complained"] == 0:
                s.update(stage="test2" if s["stage"] == "test1" else "full", stage_sent=0, stage_last=None,
                         stage_started=_iso(n))
                _save_state(conn, s)
            else:
                return _pause(conn, s, f"Test send failed: {r['bounced']} bounced and {r['complained']} spam complaints "
                                       f"out of {r['sent']}.", notify_owner)
    r = rates(conn, n - WINDOW)
    if r["sent"] and (r["bounce_rate"] >= BOUNCE_LIMIT or r["complaint_rate"] >= COMPLAINT_LIMIT):
        if r["sent"] >= 20 or r["complained"]:
            return _pause(conn, s, f"Last 7 days: {r['bounce_rate']:.1%} bounced, {r['complaint_rate']:.2%} spam complaints "
                                   f"({r['sent']} emails).", notify_owner)
    return s


def _pause(conn, s, reason, notify_owner=None):
    s.update(stage="paused", paused_reason=reason, paused_at=_iso(_now()))
    _save_state(conn, s)
    conn.execute("UPDATE news_campaigns SET status='waiting', note=? WHERE status='sending'",
                 ("Paused: " + reason + " AdxLead will review it.",))
    conn.commit()
    try:
        if notify_owner:
            notify_owner(f"Bulk email paused for account #{_account(conn)}", reason)
        else:
            from . import notify
            notify.owner("Bulk email paused", reason + "\n\nYour newsletters are on hold while AdxLead reviews it.")
    except Exception as exc:          # alerts never break sending logic
        log.warning("bulk pause alert failed: %s", exc)
    return s


def resume(conn, stage="full"):
    """Platform owner only (Admin): allow sending again."""
    if stage not in ("test1", "test2", "full"):
        raise NewsError("Unknown stage.")
    s = state(conn)
    s.update(stage=stage, stage_sent=0, stage_last=None, stage_started=_iso(_now()), resumed_at=_iso(_now()))
    s.pop("paused_reason", None)
    _save_state(conn, s)
    conn.execute("UPDATE news_campaigns SET status='sending', note=NULL WHERE status='waiting'")
    conn.commit()
    return s


# ---------------------------------------------------------------- domains
def _owners_table(conn):
    """Which account uses which sending domain lives in the platform database (one domain, one account)."""
    return "platform.news_domain_owners" if db.is_tenant(conn) else "news_domain_owners"


def domain(conn):
    return conn.execute("SELECT * FROM news_domains WHERE account_id=? ORDER BY id DESC LIMIT 1", (_account(conn),)).fetchone()


def _domain_out(row):
    if not row:
        return None
    info = {"tokens": json.loads(row["dkim_tokens"] or "[]"), "mail_from": row["mail_from"]}
    return {"domain": row["domain"], "status": row["status"], "mail_from": row["mail_from"],
            "mail_from_status": row["mail_from_status"], "error": row["error"], "checked_at": row["checked_at"],
            "records": ses.dns_records(row["domain"], info)}


def add_domain(conn, value, client=None):
    d = ses.clean_domain(value)
    acct = _account(conn)
    owners = _owners_table(conn)
    other = conn.execute(f"SELECT account_id FROM {owners} WHERE domain=?", (d,)).fetchone()
    if other and other[0] != acct:
        raise NewsError("This domain is already used by another AdxLead account.")
    c = client or ses.Client()
    info = c.create_domain(d)
    tenant = c.ensure_tenant(acct, d)
    conn.execute(f"DELETE FROM {owners} WHERE account_id=? AND domain!=?", (acct, d))
    conn.execute(f"INSERT OR IGNORE INTO {owners} (domain, account_id, created_at) VALUES (?,?,?)", (d, acct, _iso(_now())))
    conn.execute("DELETE FROM news_domains WHERE account_id=? AND domain!=?", (acct, d))
    conn.execute("INSERT INTO news_domains (account_id, domain, status, dkim_tokens, mail_from, mail_from_status, tenant, created_at, checked_at) "
                 "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(domain) DO UPDATE SET dkim_tokens=excluded.dkim_tokens, "
                 "mail_from=excluded.mail_from, mail_from_status=excluded.mail_from_status, tenant=excluded.tenant, "
                 "checked_at=excluded.checked_at, status=excluded.status",
                 (acct, d, "verified" if info.get("verified") else "pending", json.dumps(info.get("tokens", [])),
                  info.get("mail_from"), info.get("mail_from_status"), tenant, _iso(_now()), _iso(_now())))
    conn.commit()
    return _domain_out(domain(conn))


def check_domain(conn, client=None):
    row = domain(conn)
    if not row:
        raise NewsError("Add your sending domain first.")
    info = (client or ses.Client()).get_domain(row["domain"])
    if not info.get("exists"):
        status, err = "failed", "Amazon SES doesn't know this domain any more. Add it again."
    else:
        status = "verified" if info.get("verified") else ("failed" if info.get("dkim_status") == "FAILED" else "pending")
        err = None if status != "failed" else "Amazon couldn't find the DKIM records. Check them and add the domain again."
    conn.execute("UPDATE news_domains SET status=?, mail_from_status=?, dkim_tokens=COALESCE(?, dkim_tokens), error=?, checked_at=? WHERE id=?",
                 (status, info.get("mail_from_status"), json.dumps(info["tokens"]) if info.get("tokens") else None,
                  err, _iso(_now()), row["id"]))
    conn.commit()
    return _domain_out(domain(conn))


# ---------------------------------------------------------------- audience
def _audience_sql(groups):
    groups = [g for g in groups if g in _AUD_SQL]
    if not groups:
        return None
    return ("SELECT l.* FROM leads l JOIN campaigns c ON c.id=l.campaign_id WHERE c.account_id=? "
            "AND l.email IS NOT NULL AND l.email LIKE '%_@_%' AND COALESCE(l.origin,'')!='suspicious' "
            "AND l.status NOT IN ('unsubscribed','bounced') AND (" + " OR ".join(_AUD_SQL[g] for g in groups) + ") ORDER BY l.id")


def audience(conn, groups):
    """Who may get this newsletter, one entry per address: {email, lead_id, contact_id, name, company}."""
    acct = _account(conn)
    groups = [g for g in groups if g in AUDIENCES]
    if not groups:
        raise NewsError("Pick who gets it.")
    seen, out = set(), []
    sql = _audience_sql(groups)
    for lead in (conn.execute(sql, (acct,)).fetchall() if sql else []):
        e = lead["email"].strip().lower()
        if e in seen or db.is_suppressed(conn, e, acct):
            continue
        seen.add(e)
        out.append({"email": e, "lead_id": lead["id"], "contact_id": None, "name": lead["contact_name"] or "", "company": lead["company"] or ""})
    if "list" in groups:
        for ct in conn.execute("SELECT * FROM news_contacts WHERE account_id=? AND status='active' ORDER BY id", (acct,)).fetchall():
            e = ct["email"]
            if e in seen or db.is_suppressed(conn, e, acct):
                continue
            seen.add(e)
            out.append({"email": e, "lead_id": None, "contact_id": ct["id"], "name": ct["name"] or "", "company": ct["company"] or ""})
    return out


def audience_counts(conn):
    return {g: len(audience(conn, [g])) for g in AUDIENCES}


# ---------------------------------------------------------------- the customer's own list (CSV)
EMAIL_RE = r"^[a-z0-9._%+'-]{1,64}@[a-z0-9.-]{1,253}\.[a-z]{2,24}$"
MAX_LIST_ROWS = 20000


def import_contacts(conn, text, consent, source_file=""):
    """Add people from the customer's CSV (email, name, company). consent = how they agreed, required."""
    import csv
    import io
    import re
    consent = (consent or "").strip()
    if len(consent) < 10:
        raise NewsError("Write how these people agreed to get your emails, e.g. 'signed up on our website form'.")
    acct = _account(conn)
    reader = csv.DictReader(io.StringIO(text))
    added = dup = bad = blocked = 0
    for i, raw in enumerate(reader):
        if i >= MAX_LIST_ROWS:
            break
        low = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items() if k}
        email = next((low[k] for k in ("email", "e-mail", "email address", "mail") if low.get(k)), "").lower()
        if not re.match(EMAIL_RE, email):
            bad += 1
            continue
        if db.is_suppressed(conn, email, acct):
            blocked += 1
            continue
        name = next((low[k] for k in ("name", "full name", "first name", "contact") if low.get(k)), "")[:80]
        company = next((low[k] for k in ("company", "business", "organisation", "organization") if low.get(k)), "")[:120]
        cur = conn.execute("INSERT OR IGNORE INTO news_contacts (account_id, email, name, company, consent, source_file, source, created_at) "
                           "VALUES (?,?,?,?,?,?,'csv',?)", (acct, email, name, company, consent[:300], (source_file or "")[:120], _iso(_now())))
        if cur.rowcount:
            added += 1
        else:
            dup += 1
    conn.commit()
    return {"added": added, "duplicates": dup, "skipped": bad, "unsubscribed_or_bounced": blocked}


def list_summary(conn):
    acct = _account(conn)
    rows = dict(conn.execute("SELECT status, COUNT(*) FROM news_contacts WHERE account_id=? GROUP BY status", (acct,)).fetchall())
    return {k: rows.get(k, 0) for k in ("active", "pending", "unsubscribed", "bounced")}


def clear_list(conn):
    """Delete the uploaded (CSV) list; website sign-ups and form ticks stay. Unsubscribed people stay blocked."""
    conn.execute("DELETE FROM news_contacts WHERE account_id=? AND status='active' AND COALESCE(source,'csv')='csv'", (_account(conn),))
    conn.commit()


def unsubscribe_contact(conn, contact):
    conn.execute("UPDATE news_contacts SET status='unsubscribed' WHERE id=?", (contact["id"],))
    db.suppress(conn, contact["email"], "newsletter unsubscribe", contact["account_id"])
    conn.commit()
    crm_list.push_optout(conn, contact["email"])       # opted out in their CRM too, when CRM contacts are on


# ---------------------------------------------------------------- campaigns
def _clean_text(v, limit):
    v = (v or "").replace("\r\n", "\n").strip()
    if not v:
        raise NewsError("Fill in the subject and the email.")
    return v[:limit]


REPEAT_DAYS = (60, 90, 180)


def create(conn, cfg, subject, body, groups, from_name="", from_local="news", reply_to="", repeat_days=0):
    import re
    row = domain(conn)
    if not row or row["status"] != "verified":
        raise NewsError("Verify your sending domain first.")
    local = (from_local or "news").strip().lower()
    if not re.match(LOCAL_RE, local):
        raise NewsError("The part before @ may use letters, numbers, dots and dashes only.")
    reply_to = (reply_to or "").strip()
    if reply_to and not re.match(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$", reply_to):
        raise NewsError("The reply-to address doesn't look right.")
    subject, body = _clean_text(subject, 200), _clean_text(body, 20000)
    if "\n" in subject or "\r" in subject:
        raise NewsError("The subject must be one line.")
    groups = [g for g in groups if g in AUDIENCES]
    repeat_days = int(repeat_days or 0)
    if repeat_days and repeat_days not in REPEAT_DAYS:
        raise NewsError("Repeat every 60, 90 or 180 days, or send once.")
    people = audience(conn, groups)
    if not people:
        raise NewsError("Nobody in this audience yet.")
    cur = conn.execute("INSERT INTO news_campaigns (account_id, subject, body, from_name, from_local, domain, reply_to, audience, total, "
                       "created_at, repeat_days) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (_account(conn), subject, body, " ".join((from_name or "").split())[:80], local, row["domain"], reply_to,
                        json.dumps(groups), len(people), _iso(_now()), repeat_days or None))
    cid = cur.lastrowid
    conn.executemany("INSERT OR IGNORE INTO news_sends (campaign_id, lead_id, contact_id, email) VALUES (?,?,?,?)",
                     [(cid, p["lead_id"], p["contact_id"], p["email"]) for p in people])
    conn.commit()
    return cid


def start(conn, cfg, campaign_id):
    """The user's explicit send (confirmed in the app)."""
    c = conn.execute("SELECT * FROM news_campaigns WHERE id=? AND account_id=?", (campaign_id, _account(conn))).fetchone()
    if not c:
        raise NewsError("Newsletter not found.")
    if c["status"] not in ("draft", "waiting"):
        raise NewsError("This newsletter is already sending or sent.")
    if not env("PUBLIC_BASE_URL"):
        raise NewsError("Set your link domain first (Settings, Integrations, Website): every newsletter needs an unsubscribe link on your own domain.")
    if not (cfg.get("offer") or {}).get("postal_address"):
        raise NewsError("Add your postal address first (Settings, Your business). Every newsletter must show it.")
    if state(conn)["stage"] == "paused":
        raise NewsError("Bulk email is paused for your account while AdxLead reviews it.")
    conn.execute("UPDATE news_campaigns SET status='sending', note=NULL, started_at=COALESCE(started_at, ?) WHERE id=?",
                 (_iso(_now()), campaign_id))
    conn.commit()


def stop_repeat(conn, campaign_id):
    """No more copies of this newsletter (the whole chain of repeats)."""
    row = conn.execute("SELECT id, parent_id FROM news_campaigns WHERE id=? AND account_id=?", (campaign_id, _account(conn))).fetchone()
    if row:
        root = row["parent_id"] or row["id"]
        conn.execute("UPDATE news_campaigns SET repeat_days=NULL, next_run_at=NULL WHERE account_id=? AND (id=? OR parent_id=?)",
                     (_account(conn), root, root))
        conn.commit()


def repeat_due(conn, cfg, now=None):
    """Repeating newsletters (the user chose 'again every N days' when sending): a fresh copy goes to the audience as it
    is today, minus anyone who got any newsletter from this account in the last N days. The copy carries the repeat on."""
    n = now or _now()
    made = 0
    for c in conn.execute("SELECT * FROM news_campaigns WHERE account_id=? AND status='sent' AND repeat_days IS NOT NULL "
                          "AND next_run_at IS NOT NULL AND next_run_at<=?", (_account(conn), _iso(n))).fetchall():
        conn.execute("UPDATE news_campaigns SET next_run_at=NULL WHERE id=?", (c["id"],))
        since = _iso(n - timedelta(days=int(c["repeat_days"])))
        recent = {r[0] for r in conn.execute(
            "SELECT s.email FROM news_sends s JOIN news_campaigns k ON k.id=s.campaign_id WHERE k.account_id=? AND s.sent_at>=? "
            "AND s.status IN ('sent','delivered','bounced','complained')", (_account(conn), since))}
        try:
            people = [p for p in audience(conn, json.loads(c["audience"] or "[]")) if p["email"] not in recent]
        except NewsError:
            people = []
        if not people:
            conn.execute("UPDATE news_campaigns SET next_run_at=? WHERE id=?",
                         (_iso(n + timedelta(days=int(c["repeat_days"]))), c["id"]))
            continue
        cur = conn.execute("INSERT INTO news_campaigns (account_id, subject, body, from_name, from_local, domain, reply_to, audience, "
                           "total, created_at, started_at, repeat_days, parent_id, status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'sending')",
                           (c["account_id"], c["subject"], c["body"], c["from_name"], c["from_local"], c["domain"], c["reply_to"],
                            c["audience"], len(people), _iso(n), _iso(n), c["repeat_days"], c["parent_id"] or c["id"]))
        conn.executemany("INSERT OR IGNORE INTO news_sends (campaign_id, lead_id, contact_id, email) VALUES (?,?,?,?)",
                         [(cur.lastrowid, p["lead_id"], p["contact_id"], p["email"]) for p in people])
        made += 1
    conn.commit()
    return made


def stop(conn, campaign_id):
    stop_repeat(conn, campaign_id)
    conn.execute("UPDATE news_campaigns SET status='stopped', finished_at=? WHERE id=? AND account_id=? AND status IN ('draft','sending','waiting')",
                 (_iso(_now()), campaign_id, _account(conn)))
    conn.execute("UPDATE news_sends SET status='skipped' WHERE campaign_id=? AND status='queued'", (campaign_id,))
    conn.commit()


def _footer(cfg, unsubscribe_url):
    addr = (cfg.get("offer") or {}).get("postal_address", "").strip()
    return f"\n\n--\n{addr}\nDon't want these emails? Unsubscribe: {unsubscribe_url}"


def build(cfg, c, person, to):
    """The MIME message for one recipient (plain text + the same text as simple HTML).
    person = {name, company, unsubscribe}."""
    unsub = person.get("unsubscribe")
    if not unsub:
        raise NewsError("No unsubscribe link (link domain or master key missing).")
    from_addr = f"{c['from_local']}@{c['domain']}"
    first = ((person.get("name") or "").split() or [""])[0][:40]
    body = c["body"].replace("{first_name}", first or "there").replace("{company}", person.get("company") or "") + _footer(cfg, unsub)
    msg = EmailMessage()
    msg["From"] = formataddr((_one_line(c["from_name"]), from_addr)) if c["from_name"] else from_addr   # no CR/LF
    msg["To"] = to
    msg["Subject"] = _one_line(c["subject"])          # a lone CR would make EmailMessage refuse every send
    msg["Message-ID"] = make_msgid(domain=c["domain"])
    if c["reply_to"]:
        msg["Reply-To"] = c["reply_to"]
    msg["List-Unsubscribe"] = f"<{unsub}>"
    msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content(body)
    from .mailer import brand_link
    msg.add_alternative(_html(body, brand_link(cfg.get("offer"))), subtype="html")
    return from_addr, msg.as_bytes()


def _one_line(v):
    from .mailer import one_line
    return one_line(v)


def _html(text, brand=None):
    """The same text as simple HTML (escaped, links clickable, the business name linked to its site when Settings has
    a brand link). No tracking pixel, no remote images."""
    from .mailer import linked_html
    body = linked_html(text, brand)
    return ('<!doctype html><html><body style="margin:0;padding:16px">'
            '<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#222;max-width:620px">'
            f'{body}</div></body></html>')


def send_test(conn, cfg, campaign_id, to, client=None):
    """One copy to the user's own address, marked [Test]. Not counted against the allowance or the test stages."""
    c = conn.execute("SELECT * FROM news_campaigns WHERE id=? AND account_id=?", (campaign_id, _account(conn))).fetchone()
    if not c:
        raise NewsError("Newsletter not found.")
    row = domain(conn)
    if not row or row["status"] != "verified":
        raise NewsError("Verify your sending domain first.")
    # A test copy skips the allowance, the test stages and the unsubscribe link, so it must not become a way to mail
    # strangers: one plain address, never a suppressed one, not while bulk email is paused, a few a day.
    import re
    to = str(to or "").strip().lower()
    if not re.match(EMAIL_RE, to):
        raise NewsError("Type one email address (your own) for the test.")
    if state(conn)["stage"] == "paused":
        raise NewsError("Bulk email is paused for your account while AdxLead reviews it.")
    if db.is_suppressed(conn, to, _account(conn)):
        raise NewsError("That address unsubscribed or bounced. Send the test to your own address.")
    day = _now().date().isoformat()
    try:
        used = json.loads(db.get_setting(conn, "news_tests") or "{}")
    except ValueError:
        used = {}
    n = int(used.get("n", 0)) if used.get("day") == day else 0
    if n >= TESTS_PER_DAY:
        raise NewsError(f"That's {TESTS_PER_DAY} test emails today. Try again tomorrow.")
    from_addr = f"{c['from_local']}@{c['domain']}"
    msg = EmailMessage()
    msg["From"] = formataddr((_one_line(c["from_name"]), from_addr)) if c["from_name"] else from_addr   # no CR/LF
    msg["To"] = to
    msg["Subject"] = "[Test] " + _one_line(c["subject"])
    text = c["body"].replace("{first_name}", "there").replace("{company}", "") + _footer(cfg, "(the unsubscribe link goes here)")
    msg.set_content(text)
    from .mailer import brand_link
    msg.add_alternative(_html(text, brand_link(cfg.get("offer"))), subtype="html")
    (client or ses.Client()).send_raw(msg.as_bytes(), from_addr, to, tags={"adxl_account": _account(conn), "adxl_test": 1},
                                      tenant=row["tenant"])
    db.set_setting(conn, "news_tests", json.dumps({"day": day, "n": n + 1}))
    conn.commit()


def _person(conn, q, acct):
    if q["lead_id"]:
        lead = conn.execute("SELECT * FROM leads WHERE id=?", (q["lead_id"],)).fetchone()
        return lead and {"name": lead["contact_name"] or "", "company": lead["company"] or "", "unsubscribe": optout.url(lead, {})}
    ct = conn.execute("SELECT * FROM news_contacts WHERE id=? AND status='active'", (q["contact_id"],)).fetchone() if q["contact_id"] else None
    return ct and {"name": ct["name"] or "", "company": ct["company"] or "", "unsubscribe": optout.contact_url(ct, acct)}


def tick(conn, cfg, client=None, now=None, notify_owner=None):
    """One `send` pass: send queued newsletter emails within the stage, the allowance and PER_PASS."""
    n = now or _now()
    s = check_health(conn, notify_owner, n)
    if s["stage"] != "paused" and env("PUBLIC_BASE_URL") and (cfg.get("offer") or {}).get("postal_address"):
        repeat_due(conn, cfg, n)
    camps = conn.execute("SELECT * FROM news_campaigns WHERE status='sending' AND account_id=? ORDER BY id", (_account(conn),)).fetchall()
    if not camps:
        return 0
    if s["stage"] == "paused":
        return 0
    if not ses.configured():
        return 0
    row = domain(conn)
    if not row or row["status"] != "verified":
        conn.execute("UPDATE news_campaigns SET status='waiting', note=? WHERE status='sending'",
                     ("Your sending domain isn't verified any more. Check it on the Bulk email page.",))
        conn.commit()
        return 0
    budget = PER_PASS
    a = allowance(conn, cfg, n)
    if a["left"] is not None:
        budget = min(budget, a["left"])
    cap = _stage_cap(conn, s)
    if cap is not None:
        budget = min(budget, cap)
    if budget <= 0:
        why = ("Test send done. AdxLead checks the results for 24 hours before sending more." if cap == 0 else
               "Your bulk emails for this month are used up. Buy a pack or wait for next month.")
        conn.execute("UPDATE news_campaigns SET note=? WHERE status='sending'", (why,))
        conn.commit()
        return 0
    c_ses = client or ses.Client()
    sent = 0
    acct = _account(conn)
    for c in camps:
        queued = conn.execute("SELECT * FROM news_sends WHERE campaign_id=? AND status='queued' ORDER BY id LIMIT ?",
                              (c["id"], budget - sent)).fetchall()
        for q in queued:
            person = _person(conn, q, acct)
            if not person or db.is_suppressed(conn, q["email"], acct):
                conn.execute("UPDATE news_sends SET status='skipped', error='unsubscribed or bounced' WHERE id=?", (q["id"],))
                continue
            try:
                from_addr, raw = build(cfg, c, person, q["email"])
                mid = c_ses.send_raw(raw, from_addr, q["email"], tenant=row["tenant"],
                                     tags={"adxl_account": acct, "adxl_send": q["id"]})
            except (ses.SesError, NewsError) as exc:
                conn.execute("UPDATE news_sends SET status='failed', error=? WHERE id=?", (str(exc)[:200], q["id"]))
                if "429" in str(exc) or "Throttl" in str(exc) or "could not be reached" in str(exc):
                    conn.execute("UPDATE news_sends SET status='queued' WHERE id=?", (q["id"],))
                    conn.commit()
                    return sent
                continue
            conn.execute("UPDATE news_sends SET status='sent', ses_id=?, sent_at=? WHERE id=?", (mid, _iso(n), q["id"]))
            sent += 1
        if not conn.execute("SELECT 1 FROM news_sends WHERE campaign_id=? AND status='queued'", (c["id"],)).fetchone():
            conn.execute("UPDATE news_campaigns SET status='sent', note=NULL, finished_at=?, next_run_at=CASE WHEN repeat_days "
                         "THEN ? ELSE NULL END WHERE id=?", (_iso(n), _iso(n + timedelta(days=int(c["repeat_days"] or 0))), c["id"]))
        if sent >= budget:
            break
    if a["monthly_left"] is not None and sent > a["monthly_left"]:
        _use_credits(conn, sent - a["monthly_left"], n)
    if cap is not None and sent:
        s["stage_sent"] = int(s.get("stage_sent", 0)) + sent
        s["stage_last"] = _iso(n)
        s.setdefault("stage_started", _iso(n))
        _save_state(conn, s)
    conn.commit()
    return sent


# ---------------------------------------------------------------- SES events (from webhooks_ses)
def record_event(conn, send_id, kind, permanent=True, now=None):
    """kind: delivered | bounced | complained. Bounces (permanent only) and complaints suppress the address."""
    row = conn.execute("SELECT s.*, c.account_id FROM news_sends s JOIN news_campaigns c ON c.id=s.campaign_id WHERE s.id=?",
                       (int(send_id),)).fetchone()
    if not row:
        return False
    n = _iso(now or _now())
    if kind == "delivered":
        conn.execute("UPDATE news_sends SET status='delivered', event_at=? WHERE id=? AND status='sent'", (n, row["id"]))
    elif kind == "bounced":
        if not permanent:
            return True
        conn.execute("UPDATE news_sends SET status='bounced', event_at=? WHERE id=?", (n, row["id"]))
        conn.execute("UPDATE news_contacts SET status='bounced' WHERE email=? AND status='active'", (row["email"],))
        db.suppress(conn, row["email"], "bulk bounce", row["account_id"])
        try:
            from . import master
            master.email_event(conn, row["email"], "bounced")
        except Exception as exc:
            log.warning("master bounce not recorded: %s", exc)
    elif kind == "complained":
        conn.execute("UPDATE news_sends SET status='complained', event_at=? WHERE id=?", (n, row["id"]))
        conn.execute("UPDATE news_contacts SET status='unsubscribed' WHERE email=?", (row["email"],))
        db.suppress(conn, row["email"], "bulk spam complaint", row["account_id"])
        crm_list.push_optout(conn, row["email"])
        try:
            from . import master
            master.signal(conn, row["email"], "spam", account_id=row["account_id"])
        except Exception as exc:
            log.warning("master spam signal not recorded: %s", exc)
    conn.commit()
    if kind in ("bounced", "complained"):
        check_health(conn)
    return True


# ---------------------------------------------------------------- what the page shows
def overview(conn, cfg):
    s = state(conn)
    camps = conn.execute("SELECT * FROM news_campaigns WHERE account_id=? ORDER BY id DESC LIMIT 50", (_account(conn),)).fetchall()
    out = []
    for c in camps:
        counts = dict(conn.execute("SELECT status, COUNT(*) FROM news_sends WHERE campaign_id=? GROUP BY status", (c["id"],)).fetchall())
        out.append({"id": c["id"], "subject": c["subject"], "status": c["status"], "note": c["note"], "total": c["total"],
                    "audience": json.loads(c["audience"] or "[]"), "created_at": c["created_at"], "finished_at": c["finished_at"],
                    "repeat_days": c["repeat_days"], "next_run_at": c["next_run_at"],
                    "counts": {k: counts.get(k, 0) for k in ("queued", "sent", "delivered", "bounced", "complained", "skipped", "failed")}})
    stage_text = {"test1": f"Test 1: your first {TEST_SIZES[0]} emails", "test2": f"Test 2: the next {TEST_SIZES[1]} emails",
                  "full": "Full sending", "paused": "Paused"}[s["stage"]]
    return {"ready": ses.configured(), "domain": _domain_out(domain(conn)), "allowance": allowance(conn, cfg),
            "stage": s["stage"], "stage_text": stage_text, "paused_reason": s.get("paused_reason"),
            "stage_left": _stage_cap(conn, s), "audiences": [{"id": k, "label": v} for k, v in AUDIENCES.items()],
            "audience_counts": audience_counts(conn), "campaigns": out, "list": list_summary(conn),
            "link_domain": bool(env("PUBLIC_BASE_URL")), "postal_address": bool((cfg.get("offer") or {}).get("postal_address")),
            "subscribe": subscribe.overview(conn), "crm": crm_list.overview(conn)}
