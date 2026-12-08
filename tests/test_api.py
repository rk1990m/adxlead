"""JSON API used by the Next.js app."""
import io
import json
import time

import pytest
import responses

from salesagent import db, notify
from salesagent.web import api
from salesagent.web import app as webapp


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHBOARD_USER", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "api-test-password")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://adxlead.test")
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)
    webapp._conn = None
    api._jobs.clear()
    webapp.app.config.update(TESTING=True, DB_PATH=str(tmp_path / "api.db"))
    yield webapp.app.test_client()
    webapp._conn = None


class Api:
    def __init__(self, client):
        self.c = client
        me = client.get("/api/v1/auth/me").get_json()
        r = client.post("/api/v1/auth/login", json={"user": "admin", "password": "api-test-password"})
        assert r.status_code == 200, r.get_json()
        self.csrf = r.get_json()["csrf"]

    def h(self):
        return {"X-CSRF-Token": self.csrf}

    def get(self, url, **kw):
        return self.c.get("/api/v1" + url, **kw)

    def post(self, url, json=None, **kw):
        return self.c.post("/api/v1" + url, json=json if json is not None else {}, headers=self.h(), **kw)

    def patch(self, url, json):
        return self.c.patch("/api/v1" + url, json=json, headers=self.h())

    def put(self, url, json):
        return self.c.put("/api/v1" + url, json=json, headers=self.h())

    def delete(self, url):
        return self.c.delete("/api/v1" + url, headers=self.h())


@pytest.fixture
def a(client):
    return Api(client)


def seed(conn, **kw):
    f = dict(source="maps", company="Acme Dental", website="https://acme.example", domain="acme.example",
             email="mike@acme.example", contact_name="Mike Ross", country="US", city="Austin, TX")
    f.update(kw)
    status = f.pop("status", "audited")
    lid = db.add_lead(conn, **f)
    db.update_lead(conn, lid, status=status, score=kw.get("score", 70), audit_token=f"tok{lid}")
    db.save_audit(conn, lid, 70, [{"code": "slow", "text": "Slow"}], {"emails_found": [f["email"]]})
    return lid


def wait_job(a, jid):
    for _ in range(100):
        j = a.get(f"/jobs/{jid}").get_json()
        if j["status"] != "running":
            return j
        time.sleep(0.05)
    raise AssertionError("job did not finish")


# ---------------------------------------------------------------- auth + security
def test_auth_required_and_csrf(client):
    assert client.get("/api/v1/overview").status_code == 401
    assert client.get("/api/v1/auth/me").get_json()["authenticated"] is False
    assert client.post("/api/v1/auth/login", data={"user": "admin", "password": "x"}).status_code == 415  # JSON only
    assert client.post("/api/v1/auth/login", json={"user": "admin", "password": "nope"}).status_code == 401
    a = Api(client)
    assert client.post("/api/v1/autopilot", json={"paused": True}).status_code == 403          # no CSRF header
    assert a.post("/autopilot", {"paused": True}).get_json()["paused"] is True
    me = a.get("/auth/me").get_json()
    assert me["authenticated"] and me["autopilot_paused"] is True and me["workspace"]["kind"] == "owner"
    a.post("/auth/logout")
    assert client.get("/api/v1/overview").status_code == 401


def test_api_login_lockout(client):
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"user": "admin", "password": "bad"})
    r = client.post("/api/v1/auth/login", json={"user": "admin", "password": "api-test-password"})
    assert r.status_code == 429


# ---------------------------------------------------------------- overview / today / meta / search
def test_overview_numbers_come_from_database(a):
    c = webapp.conn()
    lid = seed(c, status="in_sequence")
    db.add_message(c, lid, "first", "hello", "body", status="sent", step=1, sent_at=db.now())
    db.add_message(c, lid, "inbound", "Re: hello", "interested", status="received", category="interested")
    db.add_message(c, lid, "reply", "Re: hello", "draft", status="escalated", note="NDA")
    o = a.get("/overview?days=7").get_json()
    m = o["metrics"]
    assert (m["total_leads"], m["emails_sent"], m["replies"], m["pending_approvals"]) == (1, 1, 1, 1)
    assert len(o["series"]) == 7 and o["series"][-1]["sent"] == 1 and o["series"][-1]["leads"] == 1
    assert [f["stage"] for f in o["funnel"]][0] == "Found"
    t = a.get("/today").get_json()
    assert len(t["approvals"]) == 1 and t["approvals"][0]["note"] == "NDA"
    assert a.get("/search?q=acme").get_json()["items"][0]["company"] == "Acme Dental"
    meta = a.get("/meta").get_json()
    assert any(r["slug"] == "full-stack-developer" and r["hourly"] == 60 for r in meta["roles"])


# ---------------------------------------------------------------- leads
def test_leads_list_filter_page_sort_export(a):
    c = webapp.conn()
    for i in range(30):
        seed(c, company=f"Co {i:02d}", domain=f"co{i}.example", website=f"https://co{i}.example",
             email=f"a@co{i}.example", score=i, source="maps" if i % 2 else "hiring")
    r = a.get("/leads?page=2&page_size=10&sort=score").get_json()
    assert r["total"] == 30 and len(r["items"]) == 10 and r["items"][0]["score"] == 19
    assert a.get("/leads?source=hiring").get_json()["total"] == 15
    assert a.get("/leads?min_score=25").get_json()["total"] == 5
    assert a.get("/leads?q=co%2007").get_json()["items"][0]["company"] == "Co 07"
    csv_text = a.get("/leads/export.csv?source=hiring").get_data(as_text=True)
    assert csv_text.startswith("id,source,company") and csv_text.count("\n") == 16


def test_lead_crud_notes_duplicate_and_formula_safe_export(a):
    r = a.post("/leads", {"company": "=HYPERLINK(evil)", "website": "new.example", "email": "x@new.example"})
    assert r.status_code == 201
    lid = r.get_json()["lead"]["id"]
    dup = a.post("/leads", {"company": "Again", "website": "https://www.new.example/"})
    assert dup.status_code == 409 and dup.get_json()["lead_id"] == lid
    assert "'=HYPERLINK" in a.get("/leads/export.csv").get_data(as_text=True)
    assert a.patch(f"/leads/{lid}", {"contact_name": "Ann", "status": "interested"}).get_json()["lead"]["status"] == "interested"
    assert a.patch(f"/leads/{lid}", {"status": "bogus"}).status_code == 400
    notes = a.post(f"/leads/{lid}/notes", {"body": "Call on Monday"}).get_json()["notes"]
    assert notes[0]["body"] == "Call on Monday"
    d = a.get(f"/leads/{lid}").get_json()
    assert d["lead"]["contact_name"] == "Ann" and d["notes"] and any(e["type"] == "status:interested" for e in d["events"])
    assert a.delete(f"/notes/{notes[0]['id']}").status_code == 200
    assert a.delete(f"/leads/{lid}").status_code == 200
    assert a.get(f"/leads/{lid}").status_code == 404


@responses.activate
def test_audit_and_qualify_lead(a):
    responses.get("https://acme.example/", body="<html><title>Acme</title><a href='mailto:mike@acme.example'>m</a></html>")
    responses.get("https://acme.example", body="<p>Mike Ross, Owner</p>")
    for p in ("/about", "/about-us", "/team"):
        responses.get("https://acme.example" + p, status=404)
    lid = seed(webapp.conn(), status="new")
    r = a.post(f"/leads/{lid}/audit").get_json()
    # Cloudesk Work sells developers: the audit is a hiring brief, not a list of website problems
    assert r["audit"]["issues"] == [] and "hiring" in r["audit"]["facts"]
    assert r["report_url"].startswith("https://adxlead.test/audit/")
    q = a.post(f"/leads/{lid}/qualify").get_json()
    assert q["lead"]["status"] in ("ready", "disqualified")


@responses.activate
def test_bulk_audit_job(a):
    c = webapp.conn()
    ids = [seed(c, company=f"B{i}", domain=f"b{i}.example", website=f"https://b{i}.example", email=f"x@b{i}.example",
                status="new") for i in range(3)]
    for i in range(3):
        responses.get(f"https://b{i}.example/", body="<html><title>B</title></html>")
    r = a.post("/leads/bulk", {"ids": ids, "action": "audit"})
    assert r.status_code == 202
    job = wait_job(a, r.get_json()["job"]["id"])
    assert job["status"] == "done" and job["result"]["processed"] == 3
    assert a.post("/leads/bulk", {"ids": ids, "action": "status", "status": "lost"}).get_json()["done"] == 3


# ---------------------------------------------------------------- hunter + auditor
def test_csv_import_with_duplicates(a):
    data = "Company,Website,Email,City\nNew Co,newco.example,hi@newco.example,Austin\nNew Co 2,www.newco.example,,\n,,,\n"
    r = a.c.post("/api/v1/hunter/import", data={"file": (io.BytesIO(data.encode()), "list.csv")},
                 headers=a.h(), content_type="multipart/form-data")
    assert r.get_json() == {"added": 1, "duplicates": 1, "skipped": 1}


def test_hunter_run_job(a, monkeypatch):
    from salesagent import hunter as h
    seen = {}
    monkeypatch.setattr(h, "_run_one", lambda c, conf, only, cid, budget=None: seen.update(only=only, niches=conf["hunter"]["maps"]["niches"], cid=cid) or 0)
    r = a.post("/hunter/run", {"sources": ["maps"], "niches": ["gym"], "cities": ["Leeds, UK"]})
    assert r.status_code == 202
    job = wait_job(a, r.get_json()["job"]["id"])
    default = webapp.conn().execute("SELECT id FROM campaigns WHERE is_default=1").fetchone()[0]
    assert job["status"] == "done" and seen == {"only": ["maps"], "niches": ["gym"], "cid": default}
    assert a.post("/hunter/run", {"sources": []}).status_code == 400


def test_auditor_blocks_internal_urls(a):
    r = a.post("/auditor/run", {"urls": ["http://169.254.169.254/latest/meta-data", "example.com"]})
    assert r.status_code == 400 and "not allowed" in r.get_json()["message"]


@responses.activate
def test_auditor_run_and_list(a):
    responses.get("http://shop.example/", body="<html><title>Shop</title></html>")
    r = a.post("/auditor/run", {"urls": ["shop.example"]})
    job = wait_job(a, r.get_json()["job"]["id"])
    assert job["status"] == "done"
    items = a.get("/audits").get_json()["items"]
    assert items[0]["domain"] == "shop.example" and items[0]["report_url"]


# ---------------------------------------------------------------- inbox / messages / campaign
def test_inbox_boxes_and_actions(a):
    c = webapp.conn()
    lid = seed(c, status="replied")
    db.add_message(c, lid, "first", "hello", "b", status="sent", message_id="<m1@x>", sent_at=db.now())
    db.add_message(c, lid, "inbound", "Re: hello", "Can you sign an NDA?", status="received", category="question",
                   message_id="<r1@x>")
    rid = db.add_message(c, lid, "reply", "Re: hello", "Sure", status="escalated", note="mentions NDA")
    assert len(a.get("/inbox?box=approval").get_json()["items"]) == 1
    assert len(a.get("/inbox?box=interested").get_json()["items"]) == 0
    assert a.get("/inbox/counts").get_json()["question"] == 1
    r = a.post(f"/messages/{rid}", {"action": "approve", "subject": "Re: hello", "body": "Happy to discuss on a call."})
    assert r.get_json()["message"]["status"] == "approved"
    assert a.post(f"/messages/{rid}", {"action": "skip"}).status_code in (200, 409)
    own = a.post(f"/leads/{lid}/reply", {"body": "My own answer"})
    assert own.status_code == 201 and own.get_json()["message"]["in_reply_to"] == "<r1@x>"


def test_banned_phrase_blocks_approval(a):
    c = webapp.conn()
    lid = seed(c, status="replied")
    mid = db.add_message(c, lid, "reply", "Re", "x", status="escalated")
    r = a.post(f"/messages/{mid}", {"action": "approve", "body": "We are cheaper than US agencies"})
    assert r.status_code == 400 and r.get_json()["error"] == "banned_phrase"


def test_campaign_stats(a):
    c = webapp.conn()
    lid = seed(c, status="in_sequence")
    db.add_message(c, lid, "first", "s", "b", status="sent", step=1, sent_at=db.now())
    db.add_message(c, lid, "followup", "Re: s", "b", status="approved", step=2, scheduled_at=db.now())
    r = a.get("/campaign").get_json()
    assert r["stats"]["sent"] == 1 and r["steps"][0]["sent"] == 1 and r["steps"][1]["queued"] == 1 and len(r["queue"]) == 1


# ---------------------------------------------------------------- pipeline
def test_pipeline_columns_and_moves(a):
    c = webapp.conn()
    lid = seed(c, status="interested")
    cols = {col["id"]: col for col in a.get("/pipeline").get_json()["columns"]}
    assert cols["interested"]["items"][0]["id"] == lid and cols["won"]["droppable"] and not cols["contacted"]["droppable"]
    assert a.post("/pipeline/move", {"lead_id": lid, "stage": "contacted"}).status_code == 400
    assert a.post("/pipeline/move", {"lead_id": lid, "stage": "meeting_booked"}).get_json()["lead"]["status"] == "meeting_booked"
    a.post("/deals", {"lead_id": lid, "roles": [{"role": "backend-developer", "seats": 1}]})
    cols = {col["id"]: col for col in a.get("/pipeline").get_json()["columns"]}
    assert cols["proposal_pending"]["items"][0]["deal_value"] == 3520.0


# ---------------------------------------------------------------- deals
def test_quote_create_edit_send_paid(a):
    lid = seed(webapp.conn(), status="meeting_booked")
    q = a.post("/deals/quote", {"roles": [{"role": "full-stack-developer", "seats": 1}], "package": "growth",
                                "billing": "monthly", "extra_discount": 50}).get_json()["quote"]
    assert q["first_payment"] == 3648.0  # 4800 -20% -5% (extra capped at 5)
    d = a.post("/deals", {"lead_id": lid, "roles": [{"role": "full-stack-developer", "seats": 1}], "scope": "- Build X"}).get_json()["deal"]
    assert d["status"] == "draft" and d["scope"] == "- Build X"
    d = a.patch(f"/deals/{d['id']}", {"roles": [{"role": "full-stack-developer", "seats": 3}], "package": "growth",
                                      "billing": "monthly"}).get_json()["deal"]
    assert d["quote"]["seats"] == 3 and d["quote"]["discounts"][0]["label"].startswith("Team discount")
    assert a.post(f"/deals/{d['id']}/send", {}).status_code == 400            # needs explicit confirm
    s = a.post(f"/deals/{d['id']}/send", {"confirm": True}).get_json()
    assert s["deal"]["status"] == "sent" and s["payment_url"]
    assert a.patch(f"/deals/{d['id']}", {"scope": "x"}).status_code == 409    # no edits after sending
    assert a.post(f"/deals/{d['id']}/paid").get_json()["deal"]["status"] == "paid"
    assert a.get("/deals?status=paid").get_json()["items"][0]["first_payment"] > 0
    assert a.get("/overview").get_json()["metrics"]["deals_won"] == 1


# ---------------------------------------------------------------- reports / settings / notifications
def test_reports(a):
    seed(webapp.conn(), source="hiring")
    r = a.get("/reports?days=30").get_json()
    assert r["by_source"][0]["source"] == "hiring" and r["by_source"][0]["found"] == 1 and "Pipeline now" in r["daily_summary"]
    assert r["attribution"]["rows"][0]["source"] == "Hiring signal (job posts)" and r["icp"]["basis"] in (None, "interested", "won")
    assert r["weekly_report"] is True
    assert a.put("/reports/weekly", {"on": False}).get_json()["weekly_report"] is False
    assert a.get("/reports").get_json()["weekly_report"] is False
    assert "Your week in AdxLead" in a.get("/reports/weekly/preview").get_json()["text"]


def test_settings_api(a):
    s = a.get("/settings").get_json()
    assert any(k["name"] == "RAZORPAY_KEY_SECRET" and k["secret"] for k in s["keys"])
    a.put("/settings/keys", {"RAZORPAY_KEY_SECRET": "test-abcd12345678", "OWNER_EMAIL": "me@x.example"})
    s = a.get("/settings").get_json()
    k = next(k for k in s["keys"] if k["name"] == "RAZORPAY_KEY_SECRET")
    assert k["is_set"] and k["value"] is None and "5678" in k["masked"]
    assert "test-abcd12345678" not in json.dumps(s)
    assert a.put("/settings/business", {"sending.daily_limit": "abc"}).status_code == 400
    assert a.put("/settings/business", {"sending.daily_limit": 30, "offer.banned_phrases": "one\ntwo"}).get_json()["ok"]
    b = {f["path"]: f["value"] for f in a.get("/settings").get_json()["business"]}
    assert b["sending.daily_limit"] == 30 and b["offer.banned_phrases"] == ["one", "two"]
    assert "hunter.maps.niches" not in b          # lead targets live in campaigns only
    assert a.post("/settings/password", {"current": "wrong", "new": "x" * 12}).status_code == 400
    assert a.post("/settings/password", {"current": "api-test-password", "new": "a-new-long-pass"}).get_json()["ok"]
    a.put("/settings/keys", {"clear": ["RAZORPAY_KEY_SECRET"]})
    assert not next(k for k in a.get("/settings").get_json()["keys"] if k["name"] == "RAZORPAY_KEY_SECRET")["is_set"]


def test_notifications(a):
    c = webapp.conn()
    lid = seed(c, status="interested")
    db.log_event(c, lid, "reply:interested", "yes")
    n = a.get("/notifications").get_json()
    assert n["unread"] == 1 and n["items"][0]["company"] == "Acme Dental"
    a.post("/notifications/read")
    assert a.get("/notifications").get_json()["unread"] == 0


def test_each_thread_gets_its_own_db_connection(a):
    """gunicorn runs several threads; a shared sqlite3 connection broke parallel requests."""
    import threading
    seen, errors = set(), []

    def worker():
        try:
            c = webapp.conn()
            seen.add(id(c))
            for _ in range(200):
                c.execute("SELECT COUNT(*) FROM leads").fetchone()
        except Exception as exc:  # pragma: no cover - this is the failure we guard against
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors and len(seen) == 8


def test_public_plans_default_and_no_login_needed(client):
    r = client.get("/api/v1/public/plans")
    assert r.status_code == 200
    assert [p["price_usd"] for p in r.get_json()["plans"]] == [49, 149, 399]


def test_waitlist_csrf_validation_dedupe_honeypot_and_rate_limit(client, monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "owner", lambda subj, body, *a, **k: sent.append(body) or True)
    api._waitlist_hits.clear()
    csrf = client.get("/api/v1/auth/me").get_json()["csrf"]
    post = lambda j, tok=csrf: client.post("/api/v1/public/waitlist", json=j, headers={"X-CSRF-Token": tok})
    assert post({"email": "a@b.co"}, tok="wrong").status_code == 403
    assert post({"email": "not-an-email"}).status_code == 400
    assert post({"email": "Owner@Agency.example", "name": "Sam", "website": "http://127.0.0.1/admin"}).status_code == 200
    assert post({"email": "owner@agency.example"}).status_code == 200          # duplicate: ok, stored once
    assert post({"email": "bot@spam.example", "company_url": "x"}).status_code == 200  # honeypot: silently dropped
    rows_ = webapp.conn().execute("SELECT email FROM waitlist").fetchall()
    assert [r[0] for r in rows_] == ["owner@agency.example"] and len(sent) == 1
    assert post({"email": "c@d.example"}).status_code == 200
    assert post({"email": "e@f.example"}).status_code == 200                  # 5th counted request
    assert post({"email": "g@h.example"}).status_code == 429                  # 5 per IP per hour


def test_waitlist_list_needs_login(client):
    assert client.get("/api/v1/waitlist").status_code == 401


def test_campaigns_api_secrets_filters_moves_and_delete(a):
    c = webapp.conn()
    default = c.execute("SELECT id FROM campaigns WHERE is_default=1").fetchone()[0]
    assert a.post("/campaigns", {"name": "Rank Studio", "settings": {"offer": {"booking_link": "javascript:alert(1)"}}}).status_code == 400
    assert a.post("/campaigns", {"name": "X", "pricing": "cloudesk"}).status_code == 400        # Cloudesk Work list is not for others
    assert a.post("/campaigns", {"name": "X", "pricing": "list", "price_list": []}).status_code == 400
    # a shared mailbox, password encrypted and never returned
    r = a.post("/mailboxes", {"label": "Rank 1", "smtp_host": "smtp.rank.example", "smtp_user": "a@rank.example", "smtp_password": "pw-secret", "daily_limit": 30})
    assert r.status_code == 201 and "pw-secret" not in json.dumps(r.get_json())
    box = r.get_json()["mailbox"]
    assert "pw-secret" not in c.execute("SELECT smtp_password FROM mailboxes WHERE id=?", (box["id"],)).fetchone()[0]
    assert a.post("/mailboxes", {"smtp_host": "smtp.rank.example", "smtp_user": "A@rank.example", "smtp_password": "x"}).status_code == 409
    r = a.post("/campaigns", {"name": "Rank Studio", "mode": "auto", "pricing": "list", "currency": "GBP",
                              "price_list": [{"name": "SEO setup", "price": "500", "billing": "one-time"}],
                              "payment": {"provider": "stripe", "stripe_secret": "sk_test_secret"}, "mailbox_ids": [box["id"]],
                              "settings": {"offer": {"one_liner": "Local SEO"}, "hunter": {"maps": {"niches": "physio, chiropractor", "cities": ["Leeds, UK"]}}}})
    assert r.status_code == 201, r.get_json()
    camp = r.get_json()["campaign"]
    assert camp["status"] == "draft" and camp["mode"] == "auto" and camp["mailbox_ids"] == [box["id"]]
    assert camp["payment"]["stripe_secret_set"] and "sk_test_secret" not in json.dumps(r.get_json())
    assert camp["settings"]["hunter"]["maps"]["niches"] == ["physio", "chiropractor"] and camp["price_list"][0]["billing"] == "one_time"
    assert a.post("/campaigns", {"name": "rank studio"}).status_code == 400   # names are unique
    assert a.post(f"/campaigns/{camp['id']}/status", {"status": "active"}).get_json()["campaign"]["status"] == "active"
    assert any(x["id"] == camp["id"] for x in a.get(f"/mailboxes").get_json()["items"][1]["campaigns"])

    l1 = a.post("/leads", {"company": "Physio One", "website": "physio1.example", "campaign_id": camp["id"]}).get_json()["lead"]
    a.post("/leads", {"company": "Dev Shop", "website": "devshop.example"})
    assert a.post("/leads", {"company": "X", "website": "x.example", "campaign_id": 999}).status_code == 400
    assert [l["company"] for l in a.get(f"/leads?campaign={camp['id']}").get_json()["items"]] == ["Physio One"]
    assert a.get(f"/campaign?campaign={camp['id']}").status_code == 200

    db.update_lead(c, l1["id"], status="interested")
    assert a.patch(f"/leads/{l1['id']}", {"campaign_id": default}).status_code == 409
    q = a.post("/deals/quote", {"lead_id": l1["id"], "items": [{"id": "i1", "qty": 2}]}).get_json()["quote"]
    assert q["kind"] == "list" and q["first_payment"] == 1000 and q["currency"] == "GBP"
    r = a.post("/deals", {"lead_id": l1["id"], "items": [{"id": "i1"}]})
    assert r.status_code == 201
    # mailbox delete removes it from campaigns; main can't be deleted
    assert a.delete(f"/mailboxes/{box['id']}").status_code == 200
    assert a.get(f"/campaigns/{camp['id']}").get_json()["campaign"]["mailbox_ids"] == []
    main = a.get("/mailboxes").get_json()["items"][0]
    assert main["is_main"] and a.delete(f"/mailboxes/{main['id']}").status_code == 409
    # delete: refused while a lead is in conversation, then leads move to the default campaign
    assert a.delete(f"/campaigns/{camp['id']}").status_code == 409
    db.update_lead(c, l1["id"], status="lost")
    r = a.delete(f"/campaigns/{camp['id']}")
    assert r.status_code == 200 and r.get_json()["moved"] == 1
    assert a.delete(f"/campaigns/{default}").status_code == 409


def test_website_import_and_suggestions_need_claude_or_fall_back(a, monkeypatch):
    from salesagent import site_import
    monkeypatch.setattr(site_import, "read_site", lambda url: [{"url": "https://rank.example/", "title": "Rank Studio | Local SEO",
                        "description": "Local SEO for clinics.", "site_name": "", "text": "We help clinics", "links": []}])
    r = a.post("/campaigns/import-website", {"url": "rank.example"}).get_json()
    assert r["company"] == "Rank Studio" and r["one_liner"] == "Local SEO for clinics." and r["used_ai"] is False
    assert a.post("/campaigns/suggest-targets", {"one_liner": "SEO"}).status_code == 400     # no Claude key in tests
    r = a.c.post("/api/v1/campaigns/parse-price-list", headers=a.h(),
                 data={"file": (io.BytesIO(b"name,price,billing\nAudit,99,monthly\n"), "p.csv")}, content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["items"][0]["billing"] == "monthly"


@responses.activate
def test_pay_page_opens_a_fresh_stripe_checkout(a):
    c = webapp.conn()
    camp = a.post("/campaigns", {"name": "Shop", "pricing": "list", "price_list": [{"name": "Plan", "price": 20, "billing": "monthly"}],
                                 "payment": {"provider": "stripe", "stripe_secret": "sk_test_x"}}).get_json()["campaign"]
    lead = a.post("/leads", {"company": "Buyer", "website": "buyer.example", "email": "b@buyer.example", "campaign_id": camp["id"]}).get_json()["lead"]
    db.update_lead(c, lead["id"], status="interested")
    did = a.post("/deals", {"lead_id": lead["id"], "items": [{"id": "i1"}]}).get_json()["deal"]["id"]
    assert a.post(f"/deals/{did}/send", {"confirm": True}).status_code == 200
    token = c.execute("SELECT token FROM deals WHERE id=?", (did,)).fetchone()[0]
    responses.post("https://api.stripe.com/v1/checkout/sessions", json={"id": "cs_7", "url": "https://checkout.stripe.com/c/cs_7"})
    r = a.c.get(f"/pay/{token}")
    assert r.status_code == 303 and r.headers["Location"] == "https://checkout.stripe.com/c/cs_7"
    assert "cs_7" in c.execute("SELECT payment_meta FROM deals WHERE id=?", (did,)).fetchone()[0]
    page = a.c.get(f"/proposal/{token}").get_data(as_text=True)
    assert "charged automatically" in page and "Start: pay" in page
    assert a.c.get("/pay/nope").status_code == 404


def test_mailbox_health_check_and_resume(a, monkeypatch):
    from salesagent import deliverability
    monkeypatch.setattr(deliverability, "_txt", lambda name: [])          # domain with no SPF / DMARC
    box = a.post("/mailboxes", {"smtp_host": "smtp.gmail.com", "smtp_user": "me@bare.example", "smtp_password": "pw"}).get_json()["mailbox"]
    assert box["health"]["limited"] and box["cap_today"] <= 10 and box["bounces"] == {"sent": 0, "bounced": 0}
    monkeypatch.setattr(deliverability, "_txt", lambda name: ["v=DMARC1; p=none"] if name.startswith("_dmarc") else
                        (["v=DKIM1; p=x"] if name.startswith("google._domainkey") else ["v=spf1 include:_spf.google.com ~all"]))
    box = a.post(f"/mailboxes/{box['id']}/check").get_json()["mailbox"]
    assert box["health"]["level"] == "ok" and not box["health"]["limited"]
    c = webapp.conn()
    c.execute("UPDATE mailboxes SET status='paused', pause_reason='3 of 20 bounced' WHERE id=?", (box["id"],))
    c.commit()
    box = a.patch(f"/mailboxes/{box['id']}", {"status": "active"}).get_json()["mailbox"]
    assert box["status"] == "active" and box["pause_reason"] == ""


def test_add_email_to_bounced_lead_and_erase(a):
    from salesagent import master
    c = webapp.conn()
    lid = seed(c, status="bounced")
    master.email_event(c, "mike@acme.example", "bounced")
    assert a.patch(f"/leads/{lid}", {"email": "mike@acme.example"}).status_code == 200      # unchanged: fine
    r = a.patch(f"/leads/{lid}", {"email": "old@acme.example"})
    assert r.status_code == 200
    master.email_event(c, "old@acme.example", "bounced")
    assert a.patch(f"/leads/{lid}", {"email": "mike@acme.example"}).get_json()["error"] == "bounced"
    r = a.patch(f"/leads/{lid}", {"email": "Owner@Acme.example"})
    lead = r.get_json()["lead"]
    assert lead["email"] == "owner@acme.example" and lead["status"] == "ready"
    assert c.execute("SELECT origin FROM master_emails WHERE email='owner@acme.example'").fetchone()["origin"] == "manual"
    assert a.post(f"/leads/{lid}/erase", {}).status_code == 400                         # needs confirm
    assert a.post(f"/leads/{lid}/erase", {"confirm": True}).get_json()["erased"] == 1
    assert a.get(f"/leads/{lid}").status_code == 404


def test_mailbox_role_cold_or_hot_leads(a, monkeypatch):
    from salesagent import deliverability
    monkeypatch.setattr(deliverability, "_txt", lambda name: [])
    box = a.post("/mailboxes", {"smtp_host": "smtp.gmail.com", "smtp_user": "rohit@hot.example", "smtp_password": "pw",
                                "role": "replies"}).get_json()["mailbox"]
    assert box["role"] == "replies"
    assert a.post("/mailboxes", {"smtp_host": "smtp.gmail.com", "smtp_user": "x@hot.example", "smtp_password": "pw",
                                 "role": "both"}).status_code == 400
    assert a.patch(f"/mailboxes/{box['id']}", {"role": "cold"}).get_json()["mailbox"]["role"] == "cold"
    main = next(m for m in a.get("/mailboxes").get_json()["items"] if m["is_main"])
    assert main["role"] == "cold"
    assert a.patch(f"/mailboxes/{main['id']}", {"role": "replies"}).get_json()["mailbox"]["role"] == "replies"
    # editing other fields keeps the role
    box = a.patch(f"/mailboxes/{box['id']}", {"role": "replies"}).get_json()["mailbox"]
    box = a.patch(f"/mailboxes/{box['id']}", {"smtp_host": "smtp.gmail.com", "smtp_user": "rohit@hot.example", "label": "Hot"}).get_json()["mailbox"]
    assert box["role"] == "replies" and box["label"] == "Hot"


def test_link_dns_record_and_check(a, monkeypatch):
    from salesagent import net
    monkeypatch.setenv("SERVER_PUBLIC_IP", "184.196.232.97")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://link.trycloudeskwork.example")
    monkeypatch.setattr(net, "resolve", lambda host: set())
    r = a.get("/settings/link-dns").get_json()
    assert r["record"] == {"type": "A", "name": "link", "domain": "trycloudeskwork.example", "value": "184.196.232.97"}
    assert r["points"] is False
    monkeypatch.setattr(net, "resolve", lambda host: {"184.196.232.97"})
    assert a.get("/settings/link-dns").get_json()["points"] is True


def test_admin_overview_for_the_owner(a):
    me = a.get("/auth/me").get_json()
    assert me["is_admin"] is True
    r = a.get("/admin/overview").get_json()
    assert r["accounts"][0]["is_you"] and r["accounts"][0]["plan_id"] == "owner"
    assert {p["id"] for p in r["plans"]} >= {"starter", "growth", "agency"}
    assert "order" in r["ai"] and "last_work" in r["platform"]


def test_admin_overview_needs_login(client):
    assert client.get("/api/v1/admin/overview").status_code == 401


def test_saving_the_default_campaign_keeps_its_own_sources(a):
    c = webapp.conn()
    cid = c.execute("SELECT id FROM campaigns WHERE is_default=1").fetchone()["id"]
    camp = a.get(f"/campaigns/{cid}").get_json()["campaign"]
    r = a.patch(f"/campaigns/{cid}", {"settings": {**camp["settings"], "hunter": {"job_boards": {"search_terms": ["python developer"]}}}})
    assert r.status_code == 200, r.get_json()
    s = json.loads(c.execute("SELECT settings FROM campaigns WHERE id=?", (cid,)).fetchone()["settings"])
    assert s["sources_own"] is True and s["hunter"]["job_boards"]["search_terms"] == ["python developer"]
