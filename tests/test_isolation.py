"""Customer accounts can never see or change another account's data, or the owner's.

Each customer account has its own database file (data/accounts/<id>.db) with the platform database attached
for the shared business directory. These tests sign in as a customer and try every way to reach other data:
lists, ids, settings, the process environment, jobs, public links, unsubscribe links and cron runs.
"""
import os

import pytest

import json
from salesagent import campaigns, cli, db, master, optout, settings_store as ss
from salesagent.config import account_env, env, tenant_config
from salesagent.web import app as webapp
from test_api import Api, client, seed  # noqa: F401  (fixture)


@pytest.fixture
def world(client, monkeypatch):  # noqa: F811
    """The owner with one lead and saved settings, and customer account 2 with its own lead."""
    monkeypatch.setenv("SMTP_USER", "owner@cloudesk.example")
    monkeypatch.setenv("ADXLEAD_MASTER_KEY", __import__("cryptography.fernet", fromlist=["Fernet"]).Fernet.generate_key().decode())
    a = Api(client)                                     # owner signs in (creates the platform database)
    owner = webapp.conn()
    owner_lead = seed(owner, company="Owner Secret Co", domain="ownersecret.example", email="ceo@ownersecret.example")
    for _ in range(4):                                   # push owner lead ids above the customer's
        seed(owner, company=f"Pad{_}", domain=f"pad{_}.example", email=f"x@pad{_}.example")
    owner.execute("INSERT INTO waitlist (email, created_at) VALUES ('someone@else.example', ?)", (db.now(),))
    owner.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'Customer', 'starter', ?, 'active')", (db.now(),))
    owner.commit()
    path = webapp.app.config["DB_PATH"]
    tc = db.connect_tenant(2, path)
    campaigns.ensure_default(tc, tenant_config())
    tenant_lead = seed(tc, company="Customer Lead Co", domain="custlead.example", email="buyer@custlead.example")
    ss.set_env_value(tc, "SMTP_USER", "sales@customer.example")
    tc.commit()
    return {"owner_api": a, "owner_lead": owner_lead, "tenant_lead": tenant_lead, "tc": tc, "path": path}


def sign_in_as(client, account_id):  # noqa: F811
    """Sign in as a real customer user of that account (created verified)."""
    from werkzeug.security import generate_password_hash
    pc = webapp.platform_conn()
    email = f"user{account_id}@customer{account_id}.example"
    if not pc.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        pc.execute("INSERT INTO users (account_id, email, name, password_hash, email_verified_at, created_at) VALUES (?,?,?,?,?,?)",
                   (account_id, email, "Cust", generate_password_hash("a long customer password"), db.now(), db.now()))
        pc.commit()
    client.post("/api/v1/auth/logout")
    r = client.post("/api/v1/auth/login", json={"user": email, "password": "a long customer password"})
    assert r.status_code == 200, r.get_json()
    return {"X-CSRF-Token": r.get_json()["csrf"]}


def test_customer_database_is_separate_and_cannot_hold_platform_tables(world):
    tc = world["tc"]
    assert db.account_id_of(tc) == 2 and db.is_tenant(tc)
    own = {r[0] for r in tc.execute("SELECT name FROM main.sqlite_master WHERE type='table'")}
    assert not own & db.PLATFORM_TABLES
    assert tc.execute("SELECT account_id FROM campaigns").fetchone()[0] == 2     # never the owner's unlimited plan


def test_customer_lists_and_ids_show_only_its_own_leads(client, world):  # noqa: F811
    h = sign_in_as(client, 2)
    leads = client.get("/api/v1/leads").get_json()["items"]
    assert [l["company"] for l in leads] == ["Customer Lead Co"]
    assert client.get(f"/api/v1/leads/{world['owner_lead'] + 4}").status_code == 404     # an owner-only id
    found = client.get("/api/v1/search?q=Secret").get_json()["items"]
    assert found == []
    assert "Owner Secret" not in client.get("/api/v1/leads/export.csv").get_data(as_text=True)
    assert client.get("/api/v1/overview").get_json()["metrics"]["total_leads"] == 1
    r = client.patch(f"/api/v1/leads/{world['owner_lead'] + 4}", json={"company": "x"}, headers=h)
    assert r.status_code == 404


def test_customer_settings_never_show_owner_or_platform_values(client, world, monkeypatch):  # noqa: F811
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "platform-places-key-1234")
    sign_in_as(client, 2)
    s = client.get("/api/v1/settings").get_json()
    names = {k["name"]: k for k in s["keys"]}
    assert "ANTHROPIC_API_KEY" not in names
    # the customer may save its OWN Places key; the platform's is never shown or reported as set
    assert names["GOOGLE_PLACES_API_KEY"]["is_set"] is False and not names["GOOGLE_PLACES_API_KEY"]["masked"]
    assert "platform-places-key" not in str(s) and "1234" not in str(s)
    assert names["SMTP_USER"]["value"] == "sales@customer.example"
    assert "owner@cloudesk.example" not in str(s)
    assert "hunter.maps.scraper.concurrency" not in {b["path"] for b in s["business"]}


def test_customer_cannot_read_platform_lists_or_admin(client, world):  # noqa: F811
    sign_in_as(client, 2)
    assert client.get("/api/v1/waitlist").status_code == 403
    assert client.get("/api/v1/admin/overview").status_code == 403


def test_customer_clearing_a_setting_never_touches_the_process_environment(client, world):  # noqa: F811
    h = sign_in_as(client, 2)
    client.put("/api/v1/settings/keys", json={"clear": ["SMTP_USER", "ANTHROPIC_API_KEY"]}, headers=h)
    assert os.environ.get("SMTP_USER") == "owner@cloudesk.example"


def test_env_inside_a_customer_context_never_falls_back_to_the_owner(world):
    assert env("SMTP_USER") == "owner@cloudesk.example"
    with account_env(ss.account_values(world["tc"])):
        assert env("SMTP_USER") == "sales@customer.example"
        assert env("PUBLIC_BASE_URL") == ""          # not set for the customer: empty, not the owner's


def test_jobs_are_per_account(client, world):  # noqa: F811
    from salesagent.web import api
    api._jobs["ownerjob"] = {"id": "ownerjob", "kind": "x", "label": "owner", "status": "done", "account": 1,
                             "started_at": db.now(), "finished_at": None, "result": None, "error": None, "progress": ""}
    sign_in_as(client, 2)
    assert client.get("/api/v1/jobs").get_json()["items"] == []
    assert client.get("/api/v1/jobs/ownerjob").status_code == 404


def test_public_links_open_the_right_accounts_data(client, world):  # noqa: F811
    tc = world["tc"]
    tok = "tenant-report-token"
    tc.execute("UPDATE leads SET audit_token=? WHERE id=?", (tok, world["tenant_lead"]))
    db.register_token(tc, tok, "audit")
    tc.commit()
    page = client.get(f"/audit/{tok}").get_data(as_text=True)
    assert "Customer Lead Co" in page and "Owner Secret" not in page
    owner_tok = webapp.platform_conn().execute("SELECT audit_token FROM leads WHERE company='Owner Secret Co'").fetchone()[0]
    assert "Owner Secret Co" in client.get(f"/audit/{owner_tok}").get_data(as_text=True)
    assert client.get("/audit/not-a-token").status_code == 404


def test_unsubscribe_links_carry_the_account_and_only_touch_it(client, world):  # noqa: F811
    with account_env(ss.account_values(world["tc"])):
        tok = optout.token(world["tenant_lead"])
    assert tok.startswith("a2-")
    assert optout.parse(tok) == (2, world["tenant_lead"])
    assert optout.parse(tok.replace("a2-", "a3-"))[0] is None          # can't be moved to another account
    client.post(f"/u/{tok}")
    tc = db.connect_tenant(2, world["path"])
    assert tc.execute("SELECT status FROM leads WHERE id=?", (world["tenant_lead"],)).fetchone()[0] == "unsubscribed"
    owner_same_id = webapp.platform_conn().execute("SELECT status FROM leads WHERE id=?", (world["tenant_lead"],)).fetchone()[0]
    assert owner_same_id != "unsubscribed"


def test_cron_runs_each_account_with_its_own_database_and_settings(world):
    seen = []

    def fn(conn, cfg):
        seen.append((db.account_id_of(conn), env("SMTP_USER"), conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0],
                     cfg["offer"].get("company") or ""))
        return "ok"
    platform = webapp.platform_conn()
    out = cli.run_accounts(platform, ss.config_for(platform, lambda: {"offer": {"company": "Cloudesk Work"}}), fn,
                           load_config=lambda: {"offer": {"company": "Cloudesk Work"}})
    assert out == {"owner": "ok", "account 2": "ok"}
    assert seen[0][0] == 1 and seen[0][1] == "owner@cloudesk.example"
    assert seen[1] == (2, "sales@customer.example", 1, "")       # own leads, own mailbox, never the owner's offer


def test_suspended_accounts_do_not_run(world):
    platform = webapp.platform_conn()
    platform.execute("UPDATE accounts SET status='suspended' WHERE id=2")
    platform.commit()
    assert db.accounts_to_run(platform) == [1]


def test_erase_reaches_every_account(world):
    platform = webapp.platform_conn()
    master.erase(platform, "buyer@custlead.example")
    tc = db.connect_tenant(2, world["path"])
    assert tc.execute("SELECT COUNT(*) FROM leads WHERE email='buyer@custlead.example'").fetchone()[0] == 0
    assert master.is_erased(platform, "buyer@custlead.example")


def test_customer_erase_stays_inside_its_own_account(client, world):  # noqa: F811
    """A customer can't wipe a person from other accounts or block the address for everyone."""
    owner = webapp.conn()
    seed(owner, company="Shared Person Co", domain="sharedp.example", email="buyer@custlead.example")
    h = sign_in_as(client, 2)
    r = client.post(f"/api/v1/leads/{world['tenant_lead']}/erase", json={"confirm": True}, headers=h)
    assert r.status_code == 200 and r.get_json()["scope"] == "account"
    tc = db.connect_tenant(2, world["path"])
    assert tc.execute("SELECT COUNT(*) FROM leads WHERE email='buyer@custlead.example'").fetchone()[0] == 0
    assert db.is_suppressed(tc, "buyer@custlead.example", 2)
    pc = webapp.platform_conn()
    assert pc.execute("SELECT COUNT(*) FROM leads WHERE email='buyer@custlead.example'").fetchone()[0] == 1
    assert not master.is_erased(pc, "buyer@custlead.example")


def test_campaign_logos_belong_to_one_account(client, world):  # noqa: F811
    from salesagent import brand
    owner = webapp.conn()
    oid = campaigns.default_id(owner)
    brand.save(owner, oid, b"\x89PNG owner logo", 10, 10)
    sign_in_as(client, 2)
    tcid = campaigns.default_id(world["tc"])
    assert client.get(f"/api/v1/campaigns/{tcid}/logo").get_json()["has_logo"] is False
    r = client.get(f"/api/v1/campaigns/{oid}/logo.png")
    assert r.status_code == 404 or b"owner logo" not in r.get_data()


def test_booking_links_and_calls_stay_in_their_account(world, client, monkeypatch):  # noqa: F811
    from salesagent import booking, mailer, notify
    monkeypatch.setattr(mailer, "send", lambda *a, **k: "<m@x>")
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)
    tc = world["tc"]
    lead = db.get_lead(tc, world["tenant_lead"])
    tcfg = {**campaigns.for_lead(tc, tenant_config(), lead),
            "interest": {"mode": "booking", "booking": {**booking.DEFAULT_BOOKING, "weekdays": list(range(7)), "start": "00:00",
                                                         "end": "23:30", "notice_hours": 0}}}
    row = booking.invite(tc, lead, tcfg)
    pc = webapp.platform_conn()
    assert pc.execute("SELECT account_id FROM public_tokens WHERE token=? AND kind='booking'", (row["token"],)).fetchone()[0] == 2
    assert not pc.execute("SELECT 1 FROM bookings WHERE token=?", (row["token"],)).fetchone()   # not in the owner's database
    t = booking.slots(tc, tcfg)[0]
    tc.execute("UPDATE bookings SET status='booked', start_at=?, end_at=? WHERE id=?",
               (booking.iso(t), booking.iso(t + __import__("datetime").timedelta(minutes=30)), row["id"]))
    tc.commit()
    assert client.get(f"/book/{row['token']}").status_code == 200                  # served from account 2's database
    assert world["owner_api"].get("/bookings").get_json()["items"] == []            # the owner never sees it
    h = sign_in_as(client, 2)
    assert [i["company"] for i in client.get("/api/v1/bookings").get_json()["items"]] == ["Customer Lead Co"]
    assert client.post(f"/api/v1/bookings/{row['id'] + 100}/cancel", json={"confirm": True}, headers=h).status_code == 404


def test_call_brief_and_outcome_stay_in_their_account(world, client, monkeypatch):  # noqa: F811
    from datetime import datetime, timedelta, timezone
    from salesagent import booking, notify
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)
    owner = webapp.conn()
    olead = seed(owner, company="Owner Call Co", domain="ownercall.example", email="ceo@ownercall.example")  # id the customer lacks
    row = booking.invite(owner, db.get_lead(owner, olead), {"_campaign": {"id": campaigns.default_id(owner)}})
    start = datetime.now(timezone.utc) - timedelta(hours=1)
    owner.execute("UPDATE bookings SET status='booked', start_at=?, end_at=? WHERE id=?",
                  (booking.iso(start), booking.iso(start + timedelta(minutes=30)), row["id"]))
    owner.commit()
    h = sign_in_as(client, 2)
    assert client.get(f"/api/v1/leads/{olead}/call").status_code == 404
    assert client.post(f"/api/v1/leads/{olead}/call/prep", headers=h).status_code == 404
    assert client.post(f"/api/v1/bookings/{row['id']}/outcome", json={"outcome": "no_show"}, headers=h).status_code == 404
    assert owner.execute("SELECT outcome FROM bookings WHERE id=?", (row["id"],)).fetchone()[0] is None


def test_inbound_crm_radar_and_win_loss_stay_in_their_account(world, client, monkeypatch):  # noqa: F811
    from salesagent import inbound, mailer, notify
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)
    monkeypatch.setattr(mailer, "send", lambda *a, **k: "<m@x>")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://link.owner.example")
    inbound._ip_hits.clear()
    owner = webapp.conn()
    ocid = campaigns.default_id(owner)
    otoken = inbound.source_for(owner, ocid)["token"]
    tc = world["tc"]
    tcid = campaigns.default_id(tc)
    ttoken = inbound.source_for(tc, tcid)["token"]
    pc = webapp.platform_conn()
    assert pc.execute("SELECT account_id FROM public_tokens WHERE token=? AND kind='inbound'", (ttoken,)).fetchone()[0] == 2
    client.post("/api/v1/auth/logout")
    assert client.post(f"/in/{ttoken}", json={"name": "Sara Lee", "email": "sara@pixelagency.example", "message": "Need a dev"}).status_code == 200
    assert tc.execute("SELECT 1 FROM leads WHERE email='sara@pixelagency.example'").fetchone()        # landed in account 2
    assert not owner.execute("SELECT 1 FROM leads WHERE email='sara@pixelagency.example'").fetchone()
    h = sign_in_as(client, 2)
    other = max(ocid, tcid) + 50
    assert client.get(f"/api/v1/campaigns/{other}/inbound").status_code == 404
    assert client.post(f"/api/v1/campaigns/{other}/inbound/renew", json={"confirm": True}, headers=h).status_code == 404
    assert client.post("/api/v1/mailboxes/999/inbound", json={"campaign_id": tcid}, headers=h).status_code == 404
    assert client.get(f"/api/v1/campaigns/{tcid}/inbound").get_json()["needs_domain"] is True   # never the owner's domain
    ss.set_env_value(tc, "PUBLIC_BASE_URL", "https://link.customer.example")
    tc.commit()
    assert client.get(f"/api/v1/campaigns/{tcid}/inbound").get_json()["url"] == f"https://link.customer.example/in/{ttoken}"
    assert otoken not in str(client.get(f"/api/v1/campaigns/{tcid}/inbound").get_json())
    assert client.get("/api/v1/crm").get_json()["connected"] is False                  # owner's CRM never shows
    assert all(i["company"] != "Owner Secret Co" for i in client.get("/api/v1/radar").get_json()["items"])
    db.set_status(owner, world["owner_lead"], "lost")
    assert client.get("/api/v1/reports/win-loss").get_json()["lost"] == 0
    owner.execute("UPDATE leads SET niche='Owner Secret Niche' WHERE id=?", (world["owner_lead"],))
    db.set_status(owner, world["owner_lead"], "won")
    r = client.get("/api/v1/reports").get_json()
    assert "Owner Secret" not in str(r["icp"]) and "Owner Secret" not in str(r["attribution"])
    assert client.put("/api/v1/reports/weekly", json={"on": False}, headers=h).get_json()["weekly_report"] is False
    assert db.get_setting(tc, "weekly_report") == "off" and db.get_setting(owner, "weekly_report") is None


def test_inbound_tab_sources_calendly_and_crm_choice_stay_in_their_account(world, client, monkeypatch):  # noqa: F811
    from salesagent import calendly, inbound, mailer, notify
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)
    monkeypatch.setattr(mailer, "send", lambda *a, **k: "<m@x>")
    inbound._ip_hits.clear()
    owner = webapp.conn()
    ocid = campaigns.default_id(owner)
    inbound.set_google_key(owner, ocid, "owner-google-key-1")
    otoken = inbound.source_for(owner, ocid)["token"]
    held = inbound.receive(owner, webapp.cfg(), ocid, None, lead_shape=inbound.from_form(
        {"email": "echo@ownerfake.example", "message": "hi", "_t": "0.5"}))
    inbound.receive(owner, webapp.cfg(), ocid, None, lead_shape=inbound.from_json(
        {"email": "meera@brightclinic.example", "message": "Owner's enquiry", "lead_id": "own-1", "platform": "facebook"}))
    db.set_setting(owner, "calendly_user", json.dumps({"uri": "https://api.calendly.com/users/OWNER", "name": "Owner"}))
    tc = world["tc"]
    tcid = campaigns.default_id(tc)
    ttoken = inbound.source_for(tc, tcid)["token"]
    client.post("/api/v1/auth/logout")
    lead = {"lead_id": "g-9", "google_key": "owner-google-key-1",
            "user_column_data": [{"column_id": "EMAIL", "string_value": "spy@spy.example"}]}
    assert client.post(f"/in/{ttoken}/google", json=lead).status_code == 403        # the owner's key opens nothing here
    assert client.post("/in/not-a-token/google", json=lead).status_code == 404
    h = sign_in_as(client, 2)
    items = client.get("/api/v1/inbound").get_json()["items"]
    assert all(i["email"] not in ("meera@brightclinic.example", "echo@ownerfake.example") for i in items)
    assert all(r["source"] != "facebook_ads" for r in client.get("/api/v1/inbound/report").get_json()["rows"])
    assert client.post(f"/api/v1/inbound/{held['lead_id'] + 500}/release", json={"confirm": True}, headers=h).status_code == 404
    other = max(ocid, tcid) + 50
    for path, payload in ((f"/campaigns/{other}/inbound/google", {"key": "x" * 10}),
                          (f"/campaigns/{other}/inbound/sheet/preview", {"sheet": "x"})):
        assert client.post("/api/v1" + path, json=payload, headers=h).status_code == 404
    assert client.put(f"/api/v1/campaigns/{other}/inbound/hubspot", json={"form_id": ""}, headers=h).status_code == 404
    assert client.get("/api/v1/calendly").get_json()["connected"] is False            # owner's Calendly never shows
    assert client.get("/api/v1/crm/hubspot/forms").status_code == 400
    info = client.get(f"/api/v1/campaigns/{tcid}/inbound").get_json()
    assert otoken not in str(info) and info["google_key_set"] is False
    assert not calendly.connected(tc)


def test_newsletters_domains_and_bulk_admin_stay_in_their_account(world, client, monkeypatch):  # noqa: F811
    from salesagent import newsletter, ses
    from test_newsletter import FakeSes
    fake = FakeSes()
    monkeypatch.setattr(ses, "Client", lambda *x, **k: fake)
    monkeypatch.setenv("SES_ACCESS_KEY_ID", "AKID")
    monkeypatch.setenv("SES_SECRET_ACCESS_KEY", "secret")
    owner = webapp.conn()
    newsletter.add_domain(owner, "news.ownersecret.example", client=fake)
    h = sign_in_as(client, 2)
    ov = client.get("/api/v1/newsletter").get_json()
    assert ov["domain"] is None and ov["campaigns"] == []                     # the owner's domain is not shown
    r = client.post("/api/v1/newsletter/domain", json={"domain": "news.ownersecret.example"}, headers=h)
    assert r.status_code == 400 and "another AdxLead account" in r.get_json()["message"]
    assert client.post("/api/v1/newsletter/domain", json={"domain": "news.customer.example"}, headers=h).status_code == 200
    assert newsletter.domain(owner)["domain"] == "news.ownersecret.example"
    assert client.post("/api/v1/admin/accounts/2/bulk-credits", json={"amount": 999}, headers=h).status_code in (401, 403)
    assert client.post("/api/v1/admin/accounts/2/bulk-resume", json={}, headers=h).status_code in (401, 403)
    assert client.post("/api/v1/newsletter/campaigns/1/send", json={"confirm": True}, headers=h).status_code == 400


def test_account_page_shows_only_its_own_account_and_packs(world, client, monkeypatch):  # noqa: F811
    h = sign_in_as(client, 2)
    b = client.get("/api/v1/billing").get_json()
    assert b["account"]["business"] == "Customer" and b["account"]["you"]["email"] == "user2@customer2.example"
    assert b["bulk"]["monthly"] == 1000 and [p["emails"] for p in b["bulk_packs"]] == [5000, 10000, 100000]
    r = client.post("/api/v1/billing/bulk-pack", json={"pack": "bulk5k"}, headers=h)
    assert r.status_code == 400 and "aren't open yet" in r.get_json()["message"]          # no Razorpay keys in tests


def test_newsletter_lists_stay_in_their_account(world, client):  # noqa: F811
    import io
    from salesagent import newsletter
    owner = webapp.conn()
    newsletter.import_contacts(owner, "email\nsecret@ownerlist.example\n", "Owner's own website sign-ups")
    h = sign_in_as(client, 2)
    assert client.get("/api/v1/newsletter").get_json()["list"]["active"] == 0
    r = client.post("/api/v1/newsletter/contacts", data={"file": (io.BytesIO(b"email\nbuyer@custlist.example\n"), "l.csv"),
                    "consent": "Customer's checkout opt-in", "confirm": "yes"}, headers=h, content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["added"] == 1
    assert client.post("/api/v1/newsletter/contacts/clear", json={"confirm": True}, headers=h).status_code == 200
    assert owner.execute("SELECT COUNT(*) FROM news_contacts").fetchone()[0] == 1          # the owner's list untouched


def test_newsletter_signup_link_stays_in_its_account(world, client, monkeypatch):  # noqa: F811
    from salesagent import subscribe
    subscribe._ip_hits.clear()
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://link.owner.example")
    owner, tc = webapp.conn(), world["tc"]
    otoken = subscribe.link(owner)["token"]
    ttoken = subscribe.link(tc)["token"]
    pc = webapp.platform_conn()
    assert pc.execute("SELECT account_id FROM public_tokens WHERE token=? AND kind='subscribe'", (ttoken,)).fetchone()[0] == 2
    client.post("/api/v1/auth/logout")
    assert client.post(f"/s/{ttoken}", json={"email": "fan@reader.example"}).status_code == 200
    assert tc.execute("SELECT status FROM news_contacts WHERE email='fan@reader.example'").fetchone()[0] == "pending"
    assert not owner.execute("SELECT 1 FROM news_contacts WHERE email='fan@reader.example'").fetchone()
    h = sign_in_as(client, 2)
    r = client.get("/api/v1/newsletter").get_json()["subscribe"]
    assert r["url"] is None and r["pending"] == 1                       # never the owner's link domain
    assert otoken not in json.dumps(client.get("/api/v1/newsletter").get_json())
    ss.set_env_value(tc, "PUBLIC_BASE_URL", "https://link.customer.example")
    tc.commit()
    url = client.post("/api/v1/newsletter/subscribe-link", json={}, headers=h).get_json()["subscribe"]["url"]
    assert url == f"https://link.customer.example/s/{ttoken}"
    new = client.post("/api/v1/newsletter/subscribe-link/renew", json={"confirm": True}, headers=h).get_json()["subscribe"]["url"]
    assert subscribe.link(owner)["token"] == otoken and ttoken not in new  # the owner's link is untouched


SHEET = "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"


def test_a_google_sheet_belongs_to_the_one_account_that_connected_it(client, world, monkeypatch):  # noqa: F811
    """Every account reads through the same platform service account: another account's sheet id must open nothing."""
    from salesagent import inbound, sheets
    read = []
    monkeypatch.setattr(sheets, "headers", lambda sid, tab="", http=None: (["Email"], 0))
    monkeypatch.setattr(sheets, "values", lambda sid, tab="", http=None: read.append(sid) or [["Email"], ["x@lead.example"]])
    a = world["owner_api"]
    ocid = campaigns.default_id(webapp.conn())
    r = a.put(f"/campaigns/{ocid}/inbound/sheet", {"sheet": SHEET, "mapping": {"Email": "email"}})
    assert r.status_code == 200, r.get_json()
    assert sheets.owner_of(webapp.platform_conn(), SHEET) == 1
    h = sign_in_as(client, 2)
    tcid = campaigns.default_id(world["tc"])
    r = client.post(f"/api/v1/campaigns/{tcid}/inbound/sheet/preview", json={"sheet": SHEET}, headers=h)
    assert r.status_code == 400 and "another AdxLead account" in r.get_json()["message"]
    r = client.put(f"/api/v1/campaigns/{tcid}/inbound/sheet", json={"sheet": SHEET, "mapping": {"Email": "email"}}, headers=h)
    assert r.status_code == 400 and sheets.owner_of(webapp.platform_conn(), SHEET) == 1
    # a sheet id written straight into the customer's database (e.g. before owners were kept) is never read either
    tc = world["tc"]
    src = inbound.source_for(tc, tcid)
    tc.execute("UPDATE inbound_sources SET sheet_id=?, sheet_map=?, sheet_row=1 WHERE id=?", (SHEET, '{"Email": "email"}', src["id"]))
    tc.commit()
    assert sheets.read_new(tc, tenant_config(), inbound.source_for(tc, tcid)) == 0 and read == []
    # the owner disconnects: the sheet is free and the customer may connect its own copy of it
    client.post("/api/v1/auth/logout")
    a = Api(client)
    assert a.put(f"/campaigns/{ocid}/inbound/sheet", {"sheet": ""}).status_code == 200
    assert sheets.owner_of(webapp.platform_conn(), SHEET) is None
    h = sign_in_as(client, 2)
    r = client.put(f"/api/v1/campaigns/{tcid}/inbound/sheet", json={"sheet": SHEET, "mapping": {"Email": "email"}}, headers=h)
    assert r.status_code == 200 and sheets.owner_of(webapp.platform_conn(), SHEET) == 2


def test_closed_account_links_answer_404_not_500(client, world):  # noqa: F811
    from salesagent import account_data
    token = optout.token(world["tenant_lead"], 2)
    world["tc"].close()
    account_data.close(webapp.platform_conn(), 2, "test")
    webapp._local.__dict__.get("tenants", {}).pop(2, None)
    assert client.post("/webhooks/stripe/2/1", data=b"{}").status_code == 404
    assert client.get(f"/u/{token}").status_code == 404


def test_waitlist_from_a_signed_in_customer_goes_to_the_platform_and_its_owner(client, world, monkeypatch):  # noqa: F811
    from salesagent import notify
    from salesagent.web import api
    api._waitlist_hits.clear()                      # other tests used up this IP's hourly allowance
    told = []
    monkeypatch.setattr(notify, "owner", lambda *a, **k: told.append(env("OWNER_EMAIL")) or True)
    monkeypatch.setenv("OWNER_EMAIL", "owner@platform.example")
    ss.set_env_value(world["tc"], "OWNER_EMAIL", "alerts@customer.example")
    world["tc"].commit()
    h = sign_in_as(client, 2)
    assert client.post("/api/v1/public/waitlist", json={"email": "new@prospect.example"}, headers=h).status_code == 200
    assert webapp.platform_conn().execute("SELECT 1 FROM waitlist WHERE email='new@prospect.example'").fetchone()
    assert "waitlist" not in {r[0] for r in world["tc"].execute("SELECT name FROM main.sqlite_master")}
    assert told == ["owner@platform.example"]


def test_a_team_member_cannot_change_keys_or_how_clients_pay(client, world):  # noqa: F811
    """Mailbox passwords, payment keys and the payment link/bank text are the account owner's: a member could
    otherwise send the account's clients' money to their own account."""
    from werkzeug.security import generate_password_hash
    pc = webapp.platform_conn()
    pc.execute("INSERT INTO users (account_id, email, name, password_hash, email_verified_at, created_at, role) "
               "VALUES (2, 'member@customer2.example', 'M', ?, ?, ?, 'member')",
               (generate_password_hash("a long member password"), db.now(), db.now()))
    pc.commit()
    client.post("/api/v1/auth/logout")
    r = client.post("/api/v1/auth/login", json={"user": "member@customer2.example", "password": "a long member password"})
    h = {"X-CSRF-Token": r.get_json()["csrf"]}
    r = client.put("/api/v1/settings/keys", json={"RAZORPAY_KEY_SECRET": "member-own-secret"}, headers=h)
    assert r.status_code == 403 and ss.get_env_value(world["tc"], "RAZORPAY_KEY_SECRET") == ""
    cid = campaigns.default_id(world["tc"])
    r = client.patch(f"/api/v1/campaigns/{cid}", json={"payment": {"provider": "manual", "instructions": "Pay to my own bank"}}, headers=h)
    assert r.status_code == 403
    # saving other campaign fields with the payment block unchanged still works for a member
    r = client.patch(f"/api/v1/campaigns/{cid}", json={"name": "Renamed", "payment": {"provider": ""}}, headers=h)
    assert r.status_code == 200, r.get_json()
    h = sign_in_as(client, 2)                       # the account owner may
    assert client.put("/api/v1/settings/keys", json={"RAZORPAY_KEY_SECRET": "owner-secret"}, headers=h).status_code == 200


def test_customer_campaign_never_gets_the_cloudesk_work_price_engine(client, world):  # noqa: F811
    h = sign_in_as(client, 2)
    cid = campaigns.default_id(world["tc"])
    r = client.patch(f"/api/v1/campaigns/{cid}", json={"pricing": "cloudesk"}, headers=h)
    assert r.status_code == 400 and world["tc"].execute("SELECT pricing FROM campaigns WHERE id=?", (cid,)).fetchone()[0] != "cloudesk"


def test_platform_pause_also_stops_the_run_buttons(client, world):  # noqa: F811
    pc = webapp.platform_conn()
    db.set_setting(pc, "platform_paused", "1")
    h = sign_in_as(client, 2)
    cid = campaigns.default_id(world["tc"])
    assert client.post("/api/v1/run/work", headers=h).status_code == 403
    assert client.post("/api/v1/run/find", headers=h).status_code == 403
    assert client.post(f"/api/v1/campaigns/{cid}/find", json={"count": 5}, headers=h).status_code == 403
    assert client.post("/api/v1/hunter/run", json={"sources": ["maps"]}, headers=h).status_code == 403


def test_trial_and_expired_plans_cannot_search_through_the_hunter_page(client, world, monkeypatch):  # noqa: F811
    from salesagent import hunter as h_
    ran = []
    monkeypatch.setattr(h_, "_run_one", lambda *a, **k: ran.append(k.get("budget")) or 0)
    pc = webapp.platform_conn()
    pc.execute("UPDATE accounts SET plan='trial' WHERE id=2")
    pc.commit()
    h = sign_in_as(client, 2)
    assert client.post("/api/v1/hunter/run", json={"sources": ["maps"]}, headers=h).status_code == 402
    pc.execute("UPDATE accounts SET plan='starter' WHERE id=2")
    pc.commit()
    r = client.post("/api/v1/hunter/run", json={"sources": ["maps"]}, headers=h)
    assert r.status_code == 202
    from test_api import wait_job
    wait_job(type("A", (), {"get": lambda self, u: client.get("/api/v1" + u)})(), r.get_json()["job"]["id"])
    assert ran == [{"left": 1000}]                  # one press adds at most the plan's per-press cap


def test_a_customer_job_failure_is_noted_in_its_own_account_not_the_owners(client, world, monkeypatch):  # noqa: F811
    from salesagent import auditor
    from test_api import wait_job
    monkeypatch.setattr(auditor, "audit_lead", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("customer-only detail")))
    h = sign_in_as(client, 2)
    r = client.post("/api/v1/auditor/run", json={"urls": ["https://custsite.example"]}, headers=h)
    job = wait_job(type("A", (), {"get": lambda self, u: client.get("/api/v1" + u)})(), r.get_json()["job"]["id"])
    assert job["status"] == "failed"
    owner = webapp.platform_conn().execute("SELECT detail FROM events WHERE type='job_failed'").fetchall()
    assert not any("customer-only" in (e[0] or "") for e in owner)
    assert world["tc"].execute("SELECT 1 FROM events WHERE type='job_failed' AND detail LIKE '%customer-only%'").fetchone()


def test_customers_cannot_run_the_platform_ai_key_test(client, world, monkeypatch):  # noqa: F811
    called = []
    monkeypatch.setattr(webapp, "run_integration_test", lambda what: called.append(what) or (False, "Claude: 401 key sk-ant-xyz"))
    h = sign_in_as(client, 2)
    for what in ("claude", "ai"):
        r = client.post(f"/api/v1/settings/test/{what}", headers=h)
        assert r.status_code == 403 and "sk-ant" not in r.get_data(as_text=True)
    assert called == []


def test_worker_jobs_stay_in_their_account(world, client):  # noqa: F811
    from salesagent import worker
    pc = webapp.platform_conn()
    job = worker.enqueue(pc, 1, "hunt", "find_all", "Owner search", {})
    h = sign_in_as(client, 2)
    assert client.get(f"/api/v1/jobs/{job['id']}").status_code == 404
    assert all(j["id"] != job["id"] for j in client.get("/api/v1/jobs").get_json()["items"])
    assert h


def test_crm_contacts_switch_stays_in_its_account(world, client, monkeypatch):  # noqa: F811
    from salesagent import crm, crm_list
    owner = webapp.conn()
    monkeypatch.setattr(crm, "provider", lambda c: "hubspot")
    monkeypatch.setattr(crm, "connected", lambda c: True)
    crm_list.turn_on(owner, True)
    sign_in_as(client, 2)
    assert client.get("/api/v1/newsletter").get_json()["crm"]["on"] is False      # the owner's switch never shows
    assert crm_list.settings(world["tc"]) == {}


def test_sales_plans_stay_in_their_account(client, world, monkeypatch):  # noqa: F811
    from salesagent import llm, salesplan
    owner = webapp.conn()
    oid = campaigns.default_id(owner)
    salesplan.save(owner, oid, {"offer": "Owner secret offer", "approved": True})
    monkeypatch.setattr(llm, "available", lambda: False)
    h = sign_in_as(client, 2)
    tcid = campaigns.default_id(world["tc"])
    r = client.get(f"/api/v1/campaigns/{tcid}/sales-plan")
    assert r.status_code == 200 and r.get_json()["plan"] is None
    r = client.put(f"/api/v1/campaigns/{tcid}/sales-plan", json={"plan": {"offer": "Fresh apples", "sources": {"maps": True}},
                                                                 "approve": True}, headers=h)
    assert r.status_code == 200 and r.get_json()["plan"]["approved"]
    assert salesplan.stored(campaigns.get(owner, oid))["offer"] == "Owner secret offer"
    if tcid != oid:
        assert client.get(f"/api/v1/campaigns/{oid}/sales-plan").status_code == 404
    else:   # same id in both databases: the customer only ever sees its own plan
        assert client.get(f"/api/v1/campaigns/{oid}/sales-plan").get_json()["plan"]["offer"] == "Fresh apples"
    assert "Owner secret" not in client.post(f"/api/v1/campaigns/{tcid}/sales-plan/draft", json={}, headers=h).get_data(as_text=True)


def test_customer_business_profile_is_its_own_and_not_copied_on_every_save(client, world):  # noqa: F811
    """A customer's campaigns reuse the customer's own business profile (the lookup used account 1, so every save
    made a new profile and the limit was checked against the owner's unlimited plan)."""
    h = sign_in_as(client, 2)
    tc = world["tc"]
    pc = webapp.platform_conn()
    pc.execute("UPDATE accounts SET plan='growth' WHERE id=2")       # room for 3 campaigns
    pc.commit()
    body = {"name": "Dental leads", "pricing": "none", "mode": "manual", "settings": {"offer": {"one_liner": "Websites"}},
            "profile": {"what_you_sell": "Websites", "regions": "UK"}}
    r = client.post("/api/v1/campaigns", json=body, headers=h)
    assert r.status_code == 201, r.get_json()
    camp = r.get_json()["campaign"]
    for _ in range(3):
        r = client.patch(f"/api/v1/campaigns/{camp['id']}", json={**body, "profile": {"deal_size": "$500"}}, headers=h)
        assert r.status_code == 200, r.get_json()
    camp2 = client.post("/api/v1/campaigns", json={**body, "name": "Dental leads US"}, headers=h)
    assert camp2.status_code == 201, camp2.get_json()
    ids = {row[0] for row in tc.execute("SELECT DISTINCT profile_id FROM campaigns WHERE profile_id IS NOT NULL")}
    assert len(ids) == 1
    assert tc.execute("SELECT COUNT(*) FROM business_profiles").fetchone()[0] == 1
    prof = client.get(f"/api/v1/campaigns/{camp['id']}").get_json()["campaign"]["profile"]
    assert prof["regions"] == "UK" and prof["deal_size"] == "$500"
    from salesagent import plans
    assert plans.usage(tc, 2)["business_profiles"] == 1
    owner = webapp.platform_conn()
    assert owner.execute("SELECT COUNT(*) FROM business_profiles WHERE account_id=2").fetchone()[0] == 0


def test_customer_own_lead_keys_stay_in_its_own_account(client, world, monkeypatch):  # noqa: F811
    from salesagent import keyusage
    from salesagent.config import key_source
    monkeypatch.setenv("REOON_API_KEY", "platform-reoon")
    h = sign_in_as(client, 2)
    r = client.put("/api/v1/settings/keys", json={"REOON_API_KEY": "customer-reoon-key"}, headers=h)
    assert r.status_code == 200
    k = {x["name"]: x for x in client.get("/api/v1/settings").get_json()["keys"]}["REOON_API_KEY"]
    assert k["is_set"] and "customer-reoon-key" not in str(k)
    assert os.environ["REOON_API_KEY"] == "platform-reoon"          # never written into the process environment
    assert ss.get_env_value(webapp.platform_conn(), "REOON_API_KEY") in ("", None)   # nor the owner's settings
    with account_env(ss.account_values(world["tc"])):
        assert env("REOON_API_KEY") == "customer-reoon-key" and key_source("REOON_API_KEY") == "own"
        keyusage.record("reoon", "own")
    keyusage.flush(world["tc"])
    u = client.get("/api/v1/settings/key-usage").get_json()
    assert u["services"]["reoon"]["own"] == 1 and u["own_keys"]["REOON_API_KEY"] is True
    client.post("/api/v1/auth/logout")
    owner = Api(client)                                               # the owner's counts don't include it
    assert owner.get("/settings/key-usage").get_json()["services"]["reoon"]["own"] == 0


def test_customer_cannot_flip_the_platform_keys_switch(client, world):  # noqa: F811
    h = sign_in_as(client, 2)
    assert client.post("/api/v1/admin/customer-platform-keys", json={"on": False}, headers=h).status_code == 403
    assert ss.customers_use_platform_keys(webapp.platform_conn()) is True
