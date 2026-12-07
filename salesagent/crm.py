"""CRM choice: work in AdxLead's own CRM (default: Leads, Pipeline, Inbox, Proposals) or connect your own.

Connected (HubSpot first; Settings, Integrations, CRM), AdxLead keeps finding and emailing, and the CRM gets the record:
- contact (+ company for business domains) when a lead enters the conversation, with FITS / tier / source fields
- deal stage from the user's own mapping (AdxLead status -> CRM stage), amount from the proposal
- notes: inbound message, call brief, call recap
- opt-out: the contact's adxlead_opted_out field + a note; erase: HubSpot's GDPR delete
Changes wait in `crm_queue` and `work` sends them (retries with backoff, 429 honoured). The rule both ways: a deal
the user closes in the CRM (won / lost) stops AdxLead's emails to that lead at once (`poll_closed`).

Only https://api.hubapi.com is called. The token is a HubSpot private app token, saved encrypted per account.
"""
import json
import logging
import time
from datetime import datetime, timedelta, timezone

from . import db, net
from .config import env

log = logging.getLogger(__name__)

HUBSPOT = "https://api.hubapi.com"
PROVIDERS = ("adxlead", "hubspot")
STATUSES = ("interested", "meeting_booked", "meeting_done", "proposal_sent", "won", "lost")
DEFAULT_STAGES = {"interested": "qualifiedtobuy", "meeting_booked": "appointmentscheduled",
                  "meeting_done": "presentationscheduled", "proposal_sent": "contractsent", "won": "closedwon",
                  "lost": "closedlost"}
CONTACT_FROM = ("replied", "interested", "meeting_booked", "proposal_sent", "won")   # statuses that create the contact
PROPERTIES = [("adxlead_fits", "AdxLead FITS score", "number", "number"),
              ("adxlead_tier", "AdxLead tier", "string", "text"),
              ("adxlead_source", "AdxLead source", "string", "text"),
              ("adxlead_opted_out", "AdxLead: opted out", "enumeration", "booleancheckbox")]
MAX_TRIES = 6


class CRMError(Exception):
    """A clear, user-facing reason."""


# ---------------------------------------------------------------- settings
def _val(conn, name):
    from . import settings_store as ss
    return ss.get_env_value(conn, name) or (env(name) if not db.is_tenant(conn) else "")


def provider(conn):
    p = (_val(conn, "CRM_PROVIDER") or "adxlead").strip().lower()
    return p if p in PROVIDERS else "adxlead"


def connected(conn):
    return provider(conn) == "hubspot" and bool(_val(conn, "HUBSPOT_TOKEN"))


def stage_map(conn):
    try:
        saved = json.loads(db.get_setting(conn, "crm_stage_map") or "{}")
    except ValueError:
        saved = {}
    return {**DEFAULT_STAGES, **{k: v for k, v in saved.items() if k in STATUSES and isinstance(v, str)}}


def status(conn):
    open_n = conn.execute("SELECT COUNT(*) FROM crm_queue WHERE done_at IS NULL").fetchone()[0]
    failed = conn.execute("SELECT error FROM crm_queue WHERE done_at IS NULL AND tries>=? ORDER BY id DESC LIMIT 1",
                          (MAX_TRIES,)).fetchone()
    return {"provider": provider(conn), "connected": connected(conn), "stages": stage_map(conn), "waiting": open_n,
            "error": failed["error"] if failed else None, "last_poll": db.get_setting(conn, "crm_last_poll")}


# ---------------------------------------------------------------- HubSpot client
class HubSpot:
    def __init__(self, token, http=None, sleep=time.sleep):
        self.h = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        self.http, self.sleep = http or net.session, sleep

    def call(self, method, path, body=None, tries=3, ok=(200, 201, 204)):
        for i in range(tries):
            r = self.http.request(method, HUBSPOT + path, json=body, headers=self.h, timeout=20)
            if r.status_code == 429 and i < tries - 1:
                self.sleep(min(10, float(r.headers.get("Retry-After") or 1 + i)))
                continue
            if r.status_code == 401:
                raise CRMError("HubSpot token is wrong or expired - reconnect in Settings, Integrations, CRM.")
            if r.status_code == 403:
                raise CRMError("The HubSpot private app is missing a permission (contacts, companies, deals: read + write).")
            if r.status_code == 409 and 409 in ok:
                return {}
            if r.status_code not in ok:
                raise CRMError(f"HubSpot answered {r.status_code}: {r.text[:200]}")
            return r.json() if r.content else {}

    def find(self, obj, prop, value):
        res = self.call("POST", f"/crm/v3/objects/{obj}/search",
                        {"filterGroups": [{"filters": [{"propertyName": prop, "operator": "EQ", "value": value}]}], "limit": 1})
        return res["results"][0]["id"] if res.get("results") else None

    def associate(self, a, aid, b, bid):
        self.call("PUT", f"/crm/v4/objects/{a}/{aid}/associations/default/{b}/{bid}")

    def check(self):
        self.call("GET", "/crm/v3/objects/contacts?limit=1")

    def ensure_properties(self):
        for name, label, typ, field in PROPERTIES:
            body = {"name": name, "label": label, "type": typ, "fieldType": field, "groupName": "contactinformation"}
            if typ == "enumeration":
                body["options"] = [{"label": "Yes", "value": "true"}, {"label": "No", "value": "false"}]
            self.call("POST", "/crm/v3/properties/contacts", body, ok=(200, 201, 409))

    def stages(self):
        res = self.call("GET", "/crm/v3/pipelines/deals")
        out = []
        for p in res.get("results", []):
            for s in p.get("stages", []):
                out.append({"pipeline": p.get("id"), "pipeline_label": p.get("label"), "id": s.get("id"), "label": s.get("label")})
        return out


def client(conn, http=None, sleep=time.sleep):
    if not connected(conn):
        return None
    return HubSpot(_val(conn, "HUBSPOT_TOKEN"), http, sleep)


def connect(conn, token, http=None):
    """Check the token, create AdxLead's contact fields, save it (encrypted) and switch the account to HubSpot."""
    from . import settings_store as ss
    token = (token or "").strip()
    if not token.startswith("pat-"):
        raise CRMError("Paste a HubSpot private app access token (it starts with pat-).")
    hs = HubSpot(token, http)
    hs.check()
    hs.ensure_properties()
    _save(conn, ss, "HUBSPOT_TOKEN", token)
    _save(conn, ss, "CRM_PROVIDER", "hubspot")
    db.set_setting(conn, "crm_last_poll", _now())
    return status(conn)


def disconnect(conn):
    from . import settings_store as ss
    _save(conn, ss, "CRM_PROVIDER", "adxlead")
    _save(conn, ss, "HUBSPOT_TOKEN", "")
    conn.execute("UPDATE crm_queue SET done_at=?, error='disconnected' WHERE done_at IS NULL", (db.now(),))
    conn.commit()
    return status(conn)


def _save(conn, ss, name, value):
    db.set_setting(conn, f"env:{name}", ss.crypto.encrypt(value))


def save_stages(conn, mapping):
    clean = {k: str(v)[:80] for k, v in (mapping or {}).items() if k in STATUSES and v}
    db.set_setting(conn, "crm_stage_map", json.dumps(clean))
    return stage_map(conn)


# ---------------------------------------------------------------- the queue
def enqueue(conn, lead_id, event, detail=""):
    if not lead_id or not connected(conn):
        return
    conn.execute("INSERT INTO crm_queue (lead_id, event, detail, created_at) VALUES (?,?,?,?)",
                 (lead_id, event, (detail or "")[:5000], db.now()))
    conn.commit()


def on_status(conn, lead_id, status_):
    """db.set_status calls this: the contact appears with the conversation; mapped statuses move the deal."""
    if not connected(conn):
        return
    if status_ in CONTACT_FROM or status_ in STATUSES:
        enqueue(conn, lead_id, "stage", status_)
    if status_ == "unsubscribed":
        enqueue(conn, lead_id, "optout", "")


def note(conn, lead_id, text):
    enqueue(conn, lead_id, "note", text)


def drain(conn, http=None, sleep=time.sleep, limit=100):
    """Send waiting changes, oldest first. Returns how many went."""
    hs = client(conn, http, sleep)
    if hs is None:
        return 0
    n = 0
    for row in conn.execute("SELECT * FROM crm_queue WHERE done_at IS NULL AND tries<? ORDER BY id LIMIT ?",
                            (MAX_TRIES, limit)).fetchall():
        lead = db.get_lead(conn, row["lead_id"])
        try:
            if lead is not None:
                _apply(conn, hs, lead, row["event"], row["detail"] or "")
            conn.execute("UPDATE crm_queue SET done_at=?, error=NULL WHERE id=?", (db.now(), row["id"]))
            n += 1
        except CRMError as exc:
            conn.execute("UPDATE crm_queue SET tries=tries+1, error=? WHERE id=?", (str(exc)[:300], row["id"]))
            if "token" in str(exc) or "permission" in str(exc):
                conn.commit()
                break                                      # every call would fail the same way
        except Exception as exc:                           # network: try again next run
            conn.execute("UPDATE crm_queue SET tries=tries+1, error=? WHERE id=?", (str(exc)[:300], row["id"]))
        conn.commit()
    return n


def _link(conn, lead_id):
    return conn.execute("SELECT * FROM crm_links WHERE lead_id=?", (lead_id,)).fetchone()


def _contact(conn, hs, lead):
    from .deliverability import FREE as free
    link = _link(conn, lead["id"])
    if link and link["contact_id"]:
        return link
    if not lead["email"]:
        raise CRMError("this lead has no email")
    first, _, last = (lead["contact_name"] or "").partition(" ")
    props = {"email": lead["email"], "firstname": first, "lastname": last, "company": lead["company"],
             "adxlead_source": lead["source"] or "", "adxlead_tier": json.loads(lead["fits_detail"] or "{}").get("tier", ""),
             "adxlead_fits": str(lead["fits"]) if lead["fits"] is not None else ""}
    props = {k: v for k, v in props.items() if v != ""}
    cid = hs.find("contacts", "email", lead["email"])
    if cid:
        hs.call("PATCH", f"/crm/v3/objects/contacts/{cid}", {"properties": props})
    else:
        cid = hs.call("POST", "/crm/v3/objects/contacts", {"properties": props})["id"]
    comp = None
    if lead["domain"] and lead["domain"] not in free:
        comp = hs.find("companies", "domain", lead["domain"]) or \
            hs.call("POST", "/crm/v3/objects/companies", {"properties": {"domain": lead["domain"], "name": lead["company"]}})["id"]
        hs.associate("contact", cid, "company", comp)
    conn.execute("INSERT INTO crm_links (lead_id, provider, contact_id, company_id, synced_at) VALUES (?,?,?,?,?) "
                 "ON CONFLICT(lead_id) DO UPDATE SET contact_id=excluded.contact_id, company_id=excluded.company_id, "
                 "synced_at=excluded.synced_at", (lead["id"], "hubspot", cid, comp, db.now()))
    conn.commit()
    return _link(conn, lead["id"])


def _apply(conn, hs, lead, event, detail):
    link = _contact(conn, hs, lead)
    if event == "stage" and detail in STATUSES:
        stage = stage_map(conn)[detail]
        props = {"dealstage": stage}
        deal = conn.execute("SELECT quote FROM deals WHERE lead_id=? ORDER BY id DESC LIMIT 1", (lead["id"],)).fetchone()
        if deal:
            try:
                amount = json.loads(deal["quote"]).get("first_payment") or json.loads(deal["quote"]).get("total")
                if amount:
                    props["amount"] = str(amount)
            except (ValueError, AttributeError):
                pass
        if link["deal_id"]:
            hs.call("PATCH", f"/crm/v3/objects/deals/{link['deal_id']}", {"properties": props})
        else:
            props.update(dealname=f"{lead['company']} - AdxLead", pipeline="default")
            did = hs.call("POST", "/crm/v3/objects/deals", {"properties": props})["id"]
            hs.associate("deal", did, "contact", link["contact_id"])
            if link["company_id"]:
                hs.associate("deal", did, "company", link["company_id"])
            conn.execute("UPDATE crm_links SET deal_id=?, synced_at=? WHERE lead_id=?", (did, db.now(), lead["id"]))
            conn.commit()
    elif event == "note" and detail:
        nid = hs.call("POST", "/crm/v3/objects/notes",
                      {"properties": {"hs_note_body": detail[:5000], "hs_timestamp": _now()}})["id"]
        hs.associate("note", nid, "contact", link["contact_id"])
        if link["deal_id"]:
            hs.associate("note", nid, "deal", link["deal_id"])
    elif event == "optout":
        hs.call("PATCH", f"/crm/v3/objects/contacts/{link['contact_id']}", {"properties": {"adxlead_opted_out": "true"}})


def erase(conn, email, http=None):
    """Someone asked to be forgotten: HubSpot's GDPR delete for that address (best effort, right away)."""
    hs = client(conn, http)
    if hs is None or not email:
        return False
    try:
        hs.call("POST", "/crm/v3/objects/contacts/gdpr-delete", {"objectId": email, "idProperty": "email"}, ok=(200, 204, 404))
        return True
    except Exception as exc:
        log.warning("crm: GDPR delete failed: %s", exc)
        return False


# ---------------------------------------------------------------- closed in the CRM -> stop
def poll_closed(conn, http=None, now=None):
    """Deals changed in HubSpot since the last check; won/lost ones stop AdxLead. Returns leads stopped."""
    hs = client(conn, http)
    if hs is None:
        return []
    since = db.get_setting(conn, "crm_last_poll") or _now(datetime.now(timezone.utc) - timedelta(days=1))
    started = _now(now)
    m = stage_map(conn)
    closed = {m["won"]: "won", m["lost"]: "lost"}
    stopped, after = [], None
    for _ in range(20):                                    # at most 2,000 changed deals per check
        body = {"filterGroups": [{"filters": [{"propertyName": "hs_lastmodifieddate", "operator": "GT", "value": since}]}],
                "properties": ["dealstage"], "limit": 100}
        if after:
            body["after"] = after
        res = hs.call("POST", "/crm/v3/objects/deals/search", body)
        for r in res.get("results", []):
            outcome = closed.get((r.get("properties") or {}).get("dealstage"))
            link = conn.execute("SELECT * FROM crm_links WHERE deal_id=?", (str(r["id"]),)).fetchone()
            if not outcome or not link or link["closed"] == outcome:
                continue
            conn.execute("UPDATE crm_links SET closed=? WHERE lead_id=?", (outcome, link["lead_id"]))
            lead = db.get_lead(conn, link["lead_id"])
            if lead and lead["status"] not in ("won", "lost", "unsubscribed"):
                db.cancel_pending(conn, lead["id"], kinds=("first", "followup", "nurture", "reply", "proposal"))
                db.update_lead(conn, lead["id"], status=outcome, **({"lost_reason": "crm"} if outcome == "lost" else {}))
                db.log_event(conn, lead["id"], f"status:{outcome}", "closed in HubSpot")
                stopped.append((lead["id"], outcome))
        after = ((res.get("paging") or {}).get("next") or {}).get("after")
        if not after:
            break
    db.set_setting(conn, "crm_last_poll", started)
    conn.commit()
    return stopped


def tick(conn, http=None):
    """From `work`: send waiting changes, then check what the user closed in the CRM."""
    if not connected(conn):
        return {}
    out = {"sent": drain(conn, http)}
    try:
        out["stopped"] = len(poll_closed(conn, http))
    except CRMError as exc:
        log.warning("crm: closed-deal check failed: %s", exc)
    return out


def _now(t=None):
    return (t or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%S.") + f"{(t or datetime.now(timezone.utc)).microsecond // 1000:03d}Z"
