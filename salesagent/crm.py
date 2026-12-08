"""CRM choice: work in AdxLead's own CRM (default: Leads, Pipeline, Inbox, Proposals) or connect your own.

Connected (HubSpot, Pipedrive or Zoho CRM; Settings, CRM), AdxLead keeps finding and emailing, and the CRM gets the record:
- contact (+ company for business domains) when a lead enters the conversation, with FITS / tier / source fields
- deal stage from the user's own mapping (AdxLead status -> CRM stage), amount from the proposal
- notes: inbound message, call brief, call recap
- opt-out: the contact's adxlead_opted_out field + a note; erase: HubSpot's GDPR delete
Changes wait in `crm_queue` and `work` sends them (retries with backoff, 429 honoured). The rule both ways: a deal
the user closes in the CRM (won / lost) stops AdxLead's emails to that lead at once (`poll_closed`).

Hosts called: api.hubapi.com (HubSpot private app token `pat-...`), api.pipedrive.com (personal API token),
accounts.zoho.<dc> + www.zohoapis.<dc> (Zoho Self Client: client id, secret, refresh token). Credentials are saved
encrypted per account and never shown or logged. HubSpot can also be an inbound source: a form's submissions are
pulled into a campaign (`pull_forms`, from `send`).
"""
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone

from . import db, net
from .config import env

log = logging.getLogger(__name__)

HUBSPOT = "https://api.hubapi.com"
PIPEDRIVE = "https://api.pipedrive.com/v1"
ZOHO_DCS = {"com": "United States", "eu": "Europe", "in": "India", "com.au": "Australia", "jp": "Japan", "ca": "Canada",
            "sa": "Saudi Arabia", "uk": "United Kingdom"}
PROVIDERS = ("adxlead", "hubspot", "pipedrive", "zoho")
CREDS = {"hubspot": ("HUBSPOT_TOKEN",), "pipedrive": ("PIPEDRIVE_TOKEN",),
         "zoho": ("ZOHO_CLIENT_ID", "ZOHO_CLIENT_SECRET", "ZOHO_REFRESH_TOKEN", "ZOHO_DC")}
STATUSES = ("interested", "meeting_booked", "meeting_done", "proposal_sent", "won", "lost")
DEFAULT_STAGES = {"interested": "qualifiedtobuy", "meeting_booked": "appointmentscheduled",
                  "meeting_done": "presentationscheduled", "proposal_sent": "contractsent", "won": "closedwon",
                  "lost": "closedlost"}
ZOHO_STAGES = {"interested": "Qualification", "meeting_booked": "Needs Analysis", "meeting_done": "Value Proposition",
               "proposal_sent": "Proposal/Price Quote", "won": "Closed Won", "lost": "Closed Lost"}
PIPEDRIVE_STAGES = {"won": "won", "lost": "lost"}     # won/lost are a deal's status; other stages are the user's ids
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
    p = provider(conn)
    return p != "adxlead" and all(_val(conn, n) for n in CREDS[p])


def default_stages(p):
    return {"hubspot": DEFAULT_STAGES, "zoho": ZOHO_STAGES, "pipedrive": PIPEDRIVE_STAGES}.get(p, DEFAULT_STAGES)


def stage_map(conn):
    try:
        saved = json.loads(db.get_setting(conn, "crm_stage_map") or "{}")
    except ValueError:
        saved = {}
    return {**default_stages(provider(conn)), **{k: str(v) for k, v in saved.items() if k in STATUSES and isinstance(v, (str, int))}}


def status(conn):
    open_n = conn.execute("SELECT COUNT(*) FROM crm_queue WHERE done_at IS NULL").fetchone()[0]
    failed = conn.execute("SELECT error FROM crm_queue WHERE done_at IS NULL AND tries>=? ORDER BY id DESC LIMIT 1",
                          (MAX_TRIES,)).fetchone()
    return {"provider": provider(conn), "connected": connected(conn), "stages": stage_map(conn), "waiting": open_n,
            "error": failed["error"] if failed else None, "last_poll": db.get_setting(conn, "crm_last_poll")}


# ---------------------------------------------------------------- HubSpot client
def _amount(conn, lead):
    deal = conn.execute("SELECT quote FROM deals WHERE lead_id=? ORDER BY id DESC LIMIT 1", (lead["id"],)).fetchone()
    if not deal:
        return None
    try:
        q = json.loads(deal["quote"])
        return q.get("first_payment") or q.get("total")
    except (ValueError, AttributeError):
        return None


def _split(name):
    first, _, last = (name or "").strip().partition(" ")
    return first, last


class HubSpot:
    name = "hubspot"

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
                raise CRMError("The HubSpot private app is missing a permission (contacts, companies, deals: read + write; forms for form leads).")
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

    def setup(self):
        self.check()
        self.ensure_properties()

    def stages(self):
        res = self.call("GET", "/crm/v3/pipelines/deals")
        out = []
        for p in res.get("results", []):
            for s in p.get("stages", []):
                out.append({"pipeline": p.get("id"), "pipeline_label": p.get("label"), "id": s.get("id"), "label": s.get("label")})
        return out

    # the adapter AdxLead's queue uses
    def upsert(self, conn, lead):
        from .deliverability import FREE as free
        first, last = _split(lead["contact_name"])
        props = {"email": lead["email"], "firstname": first, "lastname": last, "company": lead["company"],
                 "phone": lead["phone"] or "", "adxlead_source": lead["source"] or "",
                 "adxlead_tier": json.loads(lead["fits_detail"] or "{}").get("tier", ""),
                 "adxlead_fits": str(lead["fits"]) if lead["fits"] is not None else ""}
        props = {k: v for k, v in props.items() if v != ""}
        cid = self.find("contacts", "email", lead["email"])
        if cid:
            self.call("PATCH", f"/crm/v3/objects/contacts/{cid}", {"properties": props})
        else:
            cid = self.call("POST", "/crm/v3/objects/contacts", {"properties": props})["id"]
        comp = None
        if lead["domain"] and lead["domain"] not in free:
            comp = self.find("companies", "domain", lead["domain"]) or \
                self.call("POST", "/crm/v3/objects/companies", {"properties": {"domain": lead["domain"], "name": lead["company"]}})["id"]
            self.associate("contact", cid, "company", comp)
        return cid, comp

    def deal(self, link, lead, stage, amount, lost_reason=None):
        props = {"dealstage": stage}
        if amount:
            props["amount"] = str(amount)
        if link["deal_id"]:
            self.call("PATCH", f"/crm/v3/objects/deals/{link['deal_id']}", {"properties": props})
            return link["deal_id"]
        props.update(dealname=f"{lead['company']} - AdxLead", pipeline="default")
        did = self.call("POST", "/crm/v3/objects/deals", {"properties": props})["id"]
        self.associate("deal", did, "contact", link["contact_id"])
        if link["company_id"]:
            self.associate("deal", did, "company", link["company_id"])
        return did

    def note(self, link, text):
        nid = self.call("POST", "/crm/v3/objects/notes", {"properties": {"hs_note_body": text[:5000], "hs_timestamp": _now()}})["id"]
        self.associate("note", nid, "contact", link["contact_id"])
        if link["deal_id"]:
            self.associate("note", nid, "deal", link["deal_id"])

    def optout(self, link):
        self.call("PATCH", f"/crm/v3/objects/contacts/{link['contact_id']}", {"properties": {"adxlead_opted_out": "true"}})

    def erase(self, email, link=None):
        self.call("POST", "/crm/v3/objects/contacts/gdpr-delete", {"objectId": email, "idProperty": "email"}, ok=(200, 204, 404))

    def subscribers(self, limit=20000):
        """(email, name, company, verdict) for contacts with an email. verdict: 'yes' = marketing contact and not
        opted out of email; 'no' = opted out; None = no marketing consent recorded (left out)."""
        after, seen = None, 0
        props = ["email", "firstname", "lastname", "company", "hs_email_optout", "hs_marketable_status"]
        while seen < limit:
            body = {"filterGroups": [{"filters": [{"propertyName": "email", "operator": "HAS_PROPERTY"}]}],
                    "properties": props, "limit": 100, "sorts": [{"propertyName": "hs_object_id", "direction": "ASCENDING"}]}
            if after:
                body["after"] = after
            res = self.call("POST", "/crm/v3/objects/contacts/search", body)
            for r in res.get("results") or []:
                p = r.get("properties") or {}
                seen += 1
                verdict = ("no" if str(p.get("hs_email_optout")).lower() == "true"
                           else "yes" if str(p.get("hs_marketable_status")).lower() == "true" else None)
                yield p.get("email") or "", " ".join(x for x in (p.get("firstname"), p.get("lastname")) if x), p.get("company") or "", verdict
            after = ((res.get("paging") or {}).get("next") or {}).get("after")
            if not after:
                return

    def unsubscribe(self, email):
        cid = self.find("contacts", "email", email)
        if cid:
            self.call("PATCH", f"/crm/v3/objects/contacts/{cid}", {"properties": {"adxlead_opted_out": "true"}})

    def closed(self, since, m):
        closed = {m["won"]: "won", m["lost"]: "lost"}
        out, after = [], None
        for _ in range(20):                                    # at most 2,000 changed deals per check
            body = {"filterGroups": [{"filters": [{"propertyName": "hs_lastmodifieddate", "operator": "GT", "value": since}]}],
                    "properties": ["dealstage"], "limit": 100}
            if after:
                body["after"] = after
            res = self.call("POST", "/crm/v3/objects/deals/search", body)
            for r in res.get("results", []):
                outcome = closed.get((r.get("properties") or {}).get("dealstage"))
                if outcome:
                    out.append((str(r["id"]), outcome))
            after = ((res.get("paging") or {}).get("next") or {}).get("after")
            if not after:
                break
        return out

    def forms(self):
        res = self.call("GET", "/marketing/v3/forms?limit=100")
        return [{"id": f.get("id"), "name": f.get("name") or f.get("id")} for f in res.get("results", [])]

    def submissions(self, form_id, after_ms):
        """Form submissions newer than after_ms (ms), oldest first."""
        out, after = [], None
        for _ in range(5):
            path = f"/form-integrations/v1/submissions/forms/{form_id}?limit=50" + (f"&after={after}" if after else "")
            res = self.call("GET", path)
            for r in res.get("results", []):
                if int(r.get("submittedAt") or 0) > int(after_ms or 0):
                    out.append(r)
            after = ((res.get("paging") or {}).get("next") or {}).get("after")
            if not after:
                break
        return sorted(out, key=lambda r: int(r.get("submittedAt") or 0))


# ---------------------------------------------------------------- Pipedrive client
class Pipedrive:
    name = "pipedrive"

    def __init__(self, token, http=None, sleep=time.sleep):
        self.token, self.http, self.sleep = token, http or net.session, sleep

    def call(self, method, path, body=None, params=None, tries=3, ok=(200, 201)):
        q = {**(params or {}), "api_token": self.token}
        for i in range(tries):
            r = self.http.request(method, PIPEDRIVE + path, json=body, params=q, headers={"Accept": "application/json"}, timeout=20)
            if r.status_code == 429 and i < tries - 1:
                self.sleep(min(10, float(r.headers.get("Retry-After") or 1 + i)))
                continue
            if r.status_code == 401:
                raise CRMError("Pipedrive API token is wrong or was reset - reconnect in Settings, CRM.")
            if r.status_code == 403:
                raise CRMError("This Pipedrive user can't do that - use an admin's API token.")
            if r.status_code == 404 and 404 in ok:
                return {}
            if r.status_code not in ok:
                raise CRMError(f"Pipedrive answered {r.status_code}.")      # never echo the URL: it carries the token
            return r.json() if r.content else {}

    def setup(self):
        self.call("GET", "/users/me")

    def stages(self):
        res = self.call("GET", "/stages")
        return [{"pipeline": s.get("pipeline_id"), "pipeline_label": s.get("pipeline_name"), "id": str(s.get("id")),
                 "label": s.get("name")} for s in res.get("data") or []] + \
               [{"pipeline": None, "pipeline_label": "Deal status", "id": "won", "label": "Won"},
                {"pipeline": None, "pipeline_label": "Deal status", "id": "lost", "label": "Lost"}]

    def _search(self, kind, term, field):
        res = self.call("GET", f"/{kind}/search", params={"term": term, "fields": field, "exact_match": "true", "limit": 1})
        items = ((res.get("data") or {}).get("items") or [])
        return str(items[0]["item"]["id"]) if items else None

    def upsert(self, conn, lead):
        from .deliverability import FREE as free
        org = None
        if lead["company"] and (lead["domain"] or "") not in free:
            org = self._search("organizations", lead["company"], "name") or \
                str(self.call("POST", "/organizations", {"name": lead["company"]})["data"]["id"])
        pid = self._search("persons", lead["email"], "email")
        body = {"name": lead["contact_name"] or lead["email"], "email": [{"value": lead["email"], "primary": True}]}
        if lead["phone"]:
            body["phone"] = [{"value": lead["phone"], "primary": True}]
        if org:
            body["org_id"] = int(org)
        if pid:
            self.call("PUT", f"/persons/{pid}", body)
        else:
            pid = str(self.call("POST", "/persons", body)["data"]["id"])
        return pid, org

    def deal(self, link, lead, stage, amount, lost_reason=None):
        body = {}
        if stage in ("won", "lost"):
            body["status"] = stage
            if stage == "lost" and lost_reason:
                body["lost_reason"] = lost_reason
        elif str(stage).isdigit():
            body["stage_id"] = int(stage)
        if amount:
            body["value"] = amount
        if link["deal_id"]:
            if body:
                self.call("PUT", f"/deals/{link['deal_id']}", body)
            return link["deal_id"]
        body.update(title=f"{lead['company']} - AdxLead", person_id=int(link["contact_id"]))
        if link["company_id"]:
            body["org_id"] = int(link["company_id"])
        return str(self.call("POST", "/deals", body)["data"]["id"])

    def note(self, link, text):
        body = {"content": text[:5000], "person_id": int(link["contact_id"])}
        if link["deal_id"]:
            body["deal_id"] = int(link["deal_id"])
        self.call("POST", "/notes", body)

    def optout(self, link):
        self.note(link, "AdxLead: this person opted out of emails. Don't email them again.")

    def erase(self, email, link=None):
        pid = (link["contact_id"] if link else None) or self._search("persons", email, "email")
        if pid:
            self.call("DELETE", f"/persons/{pid}", ok=(200, 404))

    def subscribers(self, limit=20000):
        """verdict from the person's marketing status (Pipedrive Campaigns): subscribed = 'yes', unsubscribed = 'no'."""
        start, seen = 0, 0
        while seen < limit:
            res = self.call("GET", "/persons", params={"start": start, "limit": 500})
            for p in res.get("data") or []:
                seen += 1
                mails = p.get("email") or []
                email = next((m.get("value") for m in mails if isinstance(m, dict) and m.get("primary")), None) or \
                    next((m.get("value") for m in mails if isinstance(m, dict) and m.get("value")), "")
                status = str(p.get("marketing_status") or "").lower()
                verdict = {"subscribed": "yes", "unsubscribed": "no"}.get(status)
                org = p.get("org_name") or ((p.get("org_id") or {}).get("name") if isinstance(p.get("org_id"), dict) else "")
                yield email or "", p.get("name") or "", org or "", verdict
            more = ((res.get("additional_data") or {}).get("pagination") or {})
            if not more.get("more_items_in_collection"):
                return
            start = more.get("next_start") or start + 500

    def unsubscribe(self, email):
        pid = self._search("persons", email, "email")
        if pid:
            try:
                self.call("PUT", f"/persons/{pid}", {"marketing_status": "unsubscribed"})
            except CRMError:                       # Campaigns not on this Pipedrive plan: leave a note instead
                self.note({"contact_id": pid, "deal_id": None}, "AdxLead: this person unsubscribed from your newsletter.")

    def closed(self, since, m):
        """Deals marked won/lost since `since` (ISO). Pipedrive keeps won/lost as the deal status."""
        cutoff = since.replace("T", " ")[:19]
        out = []
        for status in ("won", "lost"):
            res = self.call("GET", "/deals", params={"status": status, "sort": "update_time DESC", "limit": 100})
            for d in res.get("data") or []:
                if str(d.get("update_time") or "") > cutoff:
                    out.append((str(d["id"]), status))
        return out


# ---------------------------------------------------------------- Zoho CRM client
class Zoho:
    name = "zoho"
    _tokens: dict = {}

    def __init__(self, client_id, secret, refresh, dc="com", http=None, sleep=time.sleep):
        dc = dc if dc in ZOHO_DCS else "com"
        self.client_id, self.secret, self.refresh = client_id, secret, refresh
        self.accounts, self.api = f"https://accounts.zoho.{dc}", f"https://www.zohoapis.{dc}/crm/v8"
        self.http, self.sleep = http or net.session, sleep

    def token(self, force=False):
        key = (self.client_id, self.refresh[-8:])
        t = Zoho._tokens.get(key)
        if t and not force and t[1] - 60 > time.time():
            return t[0]
        r = self.http.request("POST", f"{self.accounts}/oauth/v2/token", json=None, timeout=20,
                              params={"refresh_token": self.refresh, "client_id": self.client_id,
                                      "client_secret": self.secret, "grant_type": "refresh_token"}, headers={})
        data = r.json() if r.content else {}
        if r.status_code != 200 or not data.get("access_token"):
            raise CRMError("Zoho refused the Self Client details (client id, secret, refresh token or data centre) - "
                           "make a new refresh token and reconnect in Settings, CRM.")
        Zoho._tokens[key] = (data["access_token"], time.time() + int(data.get("expires_in", 3600)))
        return data["access_token"]

    def call(self, method, path, body=None, params=None, tries=3, ok=(200, 201, 202, 204)):
        for i in range(tries):
            r = self.http.request(method, self.api + path, json=body, params=params, timeout=20,
                                  headers={"Authorization": f"Zoho-oauthtoken {self.token(force=i > 0 and last == 401)}"})
            last = r.status_code
            if r.status_code == 401 and i < tries - 1:
                continue                                      # expired access token: refresh once
            if r.status_code == 429 and i < tries - 1:
                self.sleep(min(10, 1 + i))
                continue
            if r.status_code in (401, 403):
                raise CRMError("Zoho CRM refused - the Self Client needs the scopes ZohoCRM.modules.ALL and "
                               "ZohoCRM.settings.fields.READ; reconnect in Settings, CRM.")
            if r.status_code not in ok:
                raise CRMError(f"Zoho CRM answered {r.status_code}: {r.text[:200]}")
            return r.json() if r.content else {}

    def setup(self):
        self.call("GET", "/users", params={"type": "CurrentUser"})

    def stages(self):
        res = self.call("GET", "/settings/fields", params={"module": "Deals"})
        for f in res.get("fields") or []:
            if f.get("api_name") == "Stage":
                return [{"pipeline": None, "pipeline_label": "Deals", "id": v.get("actual_value"), "label": v.get("display_value")}
                        for v in f.get("pick_list_values") or []]
        return []

    def _id(self, res):
        return str(((res.get("data") or [{}])[0].get("details") or {}).get("id") or "")

    def _find(self, module, params):
        res = self.call("GET", f"/{module}/search", params=params)
        rows = res.get("data") or []
        return str(rows[0]["id"]) if rows else None

    def upsert(self, conn, lead):
        from .deliverability import FREE as free
        acc = None
        if lead["company"] and (lead["domain"] or "") not in free:
            safe = re.sub(r"[()\\,]", " ", lead["company"])[:100]
            acc = self._find("Accounts", {"criteria": f"(Account_Name:equals:{safe})"}) or \
                self._id(self.call("POST", "/Accounts", {"data": [{"Account_Name": lead["company"][:120]}]}))
        first, last = _split(lead["contact_name"])
        rec = {"Last_Name": last or first or lead["email"].partition("@")[0], "Email": lead["email"],
               "Lead_Source": "AdxLead"}
        if first and last:
            rec["First_Name"] = first
        if lead["phone"]:
            rec["Phone"] = lead["phone"]
        if acc:
            rec["Account_Name"] = {"id": acc}
        cid = self._find("Contacts", {"email": lead["email"]})
        if cid:
            self.call("PUT", f"/Contacts/{cid}", {"data": [rec]})
        else:
            cid = self._id(self.call("POST", "/Contacts", {"data": [rec]}))
        return cid, acc

    def deal(self, link, lead, stage, amount, lost_reason=None):
        rec = {"Stage": stage}
        if amount:
            rec["Amount"] = amount
        if link["deal_id"]:
            self.call("PUT", f"/Deals/{link['deal_id']}", {"data": [rec]})
            return link["deal_id"]
        rec.update(Deal_Name=f"{lead['company']} - AdxLead"[:120], Contact_Name={"id": link["contact_id"]})
        if link["company_id"]:
            rec["Account_Name"] = {"id": link["company_id"]}
        return self._id(self.call("POST", "/Deals", {"data": [rec]}))

    def note(self, link, text):
        module, rid = ("Deals", link["deal_id"]) if link["deal_id"] else ("Contacts", link["contact_id"])
        self.call("POST", f"/{module}/{rid}/Notes", {"data": [{"Note_Title": "AdxLead", "Note_Content": text[:5000]}]})

    def optout(self, link):
        self.call("PUT", f"/Contacts/{link['contact_id']}", {"data": [{"Email_Opt_Out": True}]})

    def erase(self, email, link=None):
        cid = (link["contact_id"] if link else None) or self._find("Contacts", {"email": email})
        if cid:
            self.call("DELETE", f"/Contacts/{cid}")

    def subscribers(self, limit=20000):
        """Zoho has no marketing-consent field everyone uses: Email Opt Out = 'no'; everyone else is 'ask' (they get
        the confirmation email first, double opt-in)."""
        page, seen = 1, 0
        while seen < limit:
            res = self.call("GET", "/Contacts", params={"fields": "Email,First_Name,Last_Name,Account_Name,Email_Opt_Out",
                                                        "per_page": 200, "page": page}, ok=(200, 204))
            for c in res.get("data") or []:
                seen += 1
                acc = c.get("Account_Name")
                yield (c.get("Email") or "", " ".join(x for x in (c.get("First_Name"), c.get("Last_Name")) if x),
                       (acc.get("name") if isinstance(acc, dict) else acc) or "", "no" if c.get("Email_Opt_Out") else "ask")
            if not (res.get("info") or {}).get("more_records"):
                return
            page += 1

    def unsubscribe(self, email):
        cid = self._find("Contacts", {"email": email})
        if cid:
            self.call("PUT", f"/Contacts/{cid}", {"data": [{"Email_Opt_Out": True}]})

    def closed(self, since, m):
        closed = {m["won"]: "won", m["lost"]: "lost"}
        when = since[:19] + "+00:00"
        res = self.call("GET", "/Deals/search", params={"criteria": f"(Modified_Time:greater_than:{when})", "fields": "Stage",
                                                        "per_page": 200})
        return [(str(d["id"]), closed[d.get("Stage")]) for d in res.get("data") or [] if d.get("Stage") in closed]


def client(conn, http=None, sleep=time.sleep):
    if not connected(conn):
        return None
    p = provider(conn)
    if p == "hubspot":
        return HubSpot(_val(conn, "HUBSPOT_TOKEN"), http, sleep)
    if p == "pipedrive":
        return Pipedrive(_val(conn, "PIPEDRIVE_TOKEN"), http, sleep)
    return Zoho(_val(conn, "ZOHO_CLIENT_ID"), _val(conn, "ZOHO_CLIENT_SECRET"), _val(conn, "ZOHO_REFRESH_TOKEN"),
                _val(conn, "ZOHO_DC") or "com", http, sleep)


def connect(conn, token=None, http=None, provider_="hubspot", **creds):
    """Check the credentials, prepare the CRM, save them (encrypted) and switch the account to that CRM."""
    from . import settings_store as ss
    provider_ = provider_ if provider_ in PROVIDERS[1:] else "hubspot"
    if provider_ == "hubspot":
        token = (token or "").strip()
        if not token.startswith("pat-"):
            raise CRMError("Paste a HubSpot private app access token (it starts with pat-).")
        HubSpot(token, http).setup()
        values = {"HUBSPOT_TOKEN": token}
    elif provider_ == "pipedrive":
        token = (token or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9]{20,80}", token):
            raise CRMError("Paste your Pipedrive personal API token (Settings > Personal preferences > API).")
        Pipedrive(token, http).setup()
        values = {"PIPEDRIVE_TOKEN": token}
    else:
        cid, sec, ref = (str(creds.get(k) or "").strip() for k in ("client_id", "client_secret", "refresh_token"))
        dc = str(creds.get("dc") or "com").strip().lower()
        if not (cid and sec and ref):
            raise CRMError("Paste the Zoho Self Client's client id, client secret and a refresh token.")
        if dc not in ZOHO_DCS:
            raise CRMError("Pick your Zoho data centre (the domain you sign in on: .com, .eu, .in ...).")
        z = Zoho(cid, sec, ref, dc, http)
        z.token(force=True)
        z.setup()
        values = {"ZOHO_CLIENT_ID": cid, "ZOHO_CLIENT_SECRET": sec, "ZOHO_REFRESH_TOKEN": ref, "ZOHO_DC": dc}
    if provider(conn) != provider_:
        db.set_setting(conn, "crm_stage_map", "{}")          # stage ids belong to one CRM
        conn.execute("DELETE FROM crm_links")                 # records live in the old CRM
    for name, v in values.items():
        _save(conn, ss, name, v)
    _save(conn, ss, "CRM_PROVIDER", provider_)
    db.set_setting(conn, "crm_last_poll", _now())
    conn.commit()
    return status(conn)


def disconnect(conn):
    from . import settings_store as ss
    _save(conn, ss, "CRM_PROVIDER", "adxlead")
    for names in CREDS.values():
        for name in names:
            _save(conn, ss, name, "")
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
            if any(w in str(exc) for w in ("token", "permission", "refused", "reconnect")):
                conn.commit()
                break                                      # every call would fail the same way
        except Exception as exc:                           # network: try again next run
            conn.execute("UPDATE crm_queue SET tries=tries+1, error=? WHERE id=?", (str(exc)[:300], row["id"]))
        conn.commit()
    return n


def _link(conn, lead_id):
    return conn.execute("SELECT * FROM crm_links WHERE lead_id=?", (lead_id,)).fetchone()


def _contact(conn, hs, lead):
    link = _link(conn, lead["id"])
    if link and link["contact_id"]:
        return link
    if not lead["email"]:
        raise CRMError("this lead has no email")
    cid, comp = hs.upsert(conn, lead)
    conn.execute("INSERT INTO crm_links (lead_id, provider, contact_id, company_id, synced_at) VALUES (?,?,?,?,?) "
                 "ON CONFLICT(lead_id) DO UPDATE SET contact_id=excluded.contact_id, company_id=excluded.company_id, "
                 "provider=excluded.provider, synced_at=excluded.synced_at", (lead["id"], hs.name, cid, comp, db.now()))
    conn.commit()
    return _link(conn, lead["id"])


def _apply(conn, hs, lead, event, detail):
    link = _contact(conn, hs, lead)
    if event == "stage" and detail in STATUSES:
        stage = stage_map(conn).get(detail)
        if not stage and not link["deal_id"] and detail not in ("interested",):
            return                                         # Pipedrive: this status isn't mapped to a stage
        did = hs.deal(link, lead, stage, _amount(conn, lead), lead["lost_reason"] if "lost_reason" in lead.keys() else None)
        if did and did != link["deal_id"]:
            conn.execute("UPDATE crm_links SET deal_id=?, synced_at=? WHERE lead_id=?", (did, db.now(), lead["id"]))
            conn.commit()
    elif event == "note" and detail:
        hs.note(link, detail)
    elif event == "optout":
        hs.optout(link)


def erase(conn, email, http=None):
    """Someone asked to be forgotten: delete them in the CRM too (HubSpot: GDPR delete). Best effort, right away."""
    hs = client(conn, http)
    if hs is None or not email:
        return False
    try:
        link = conn.execute("SELECT c.* FROM crm_links c JOIN leads l ON l.id=c.lead_id WHERE lower(l.email)=?",
                            (email.lower(),)).fetchone()
        hs.erase(email, link)
        return True
    except Exception as exc:
        log.warning("crm: delete for an erase request failed: %s", exc)
        return False


def hubspot_forms(conn, http=None):
    hs = client(conn, http)
    if not isinstance(hs, HubSpot):
        raise CRMError("Connect HubSpot first (Settings, CRM).")
    return hs.forms()


def pull_forms(conn, cfg, http=None):
    """HubSpot form submissions -> inbound leads of the campaigns that picked a form. From `send`."""
    from . import inbound
    rows = conn.execute("SELECT * FROM inbound_sources WHERE hubspot_form IS NOT NULL").fetchall()
    if not rows:
        return 0
    hs = client(conn, http)
    if not isinstance(hs, HubSpot):
        return 0
    n = 0
    for src in rows:
        try:
            subs = hs.submissions(src["hubspot_form"], src["hubspot_after"] or 0)
        except CRMError as exc:
            log.warning("crm: HubSpot form pull failed for campaign %s: %s", src["campaign_id"], exc)
            continue
        for sub in subs[:100]:
            try:
                inbound.receive(conn, cfg, src["campaign_id"], None, channel="hubspot", lead_shape=inbound.from_hubspot(sub))
                n += 1
            except Exception as exc:
                log.warning("crm: HubSpot submission failed: %s", exc)
            conn.execute("UPDATE inbound_sources SET hubspot_after=? WHERE id=?", (str(sub.get("submittedAt")), src["id"]))
            conn.commit()
    return n


# ---------------------------------------------------------------- closed in the CRM -> stop
def poll_closed(conn, http=None, now=None):
    """Deals changed in the CRM since the last check; won/lost ones stop AdxLead. Returns leads stopped."""
    hs = client(conn, http)
    if hs is None:
        return []
    since = db.get_setting(conn, "crm_last_poll") or _now(datetime.now(timezone.utc) - timedelta(days=1))
    started = _now(now)
    stopped = []
    for deal_id, outcome in hs.closed(since, stage_map(conn)):
        link = conn.execute("SELECT * FROM crm_links WHERE deal_id=?", (deal_id,)).fetchone()
        if not link or link["closed"] == outcome:
            continue
        conn.execute("UPDATE crm_links SET closed=? WHERE lead_id=?", (outcome, link["lead_id"]))
        lead = db.get_lead(conn, link["lead_id"])
        if lead and lead["status"] not in ("won", "lost", "unsubscribed"):
            db.cancel_pending(conn, lead["id"], kinds=("first", "followup", "nurture", "reply", "proposal"))
            db.update_lead(conn, lead["id"], status=outcome, **({"lost_reason": "crm"} if outcome == "lost" else {}))
            db.log_event(conn, lead["id"], f"status:{outcome}", f"closed in {hs.name.title()}")
            stopped.append((lead["id"], outcome))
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
