"""What any user learns protects recipients for everyone: spam, a recent no, another user's open conversation."""
import json
from datetime import datetime, timedelta, timezone

from salesagent import campaigns, closer, db, master, sequencer
from test_api import Api, client  # noqa: F401  (fixture)
from test_isolation import sign_in_as
from test_pipeline import TUE_9AM_CHICAGO, contacted, make_lead, reply  # noqa: F401

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def put(conn, kind, category="web_agency", days_ago=1, account=2, email="ceo@acme.example", company=7):
    conn.execute("INSERT INTO master_signals (email, company_id, kind, category, at, account_id) VALUES (?,?,?,?,?,?)",
                 (email, company, kind, category, (NOW - timedelta(days=days_ago)).isoformat(timespec="seconds"), account))


def test_blocked_rules(conn):
    conn.execute("PRAGMA foreign_keys=OFF")                                       # a bare company id is enough here
    b = lambda acct=1, cat="web_agency", email="ceo@acme.example", company=7: master.blocked(conn, email, company, cat, acct, NOW)
    assert b() is None
    put(conn, "declined", days_ago=30)
    assert "said no" in b() and b(cat="developers") is None                       # only that kind of offer
    conn.execute("DELETE FROM master_signals")
    put(conn, "declined", days_ago=120)
    assert b() is None                                                            # cooldown over
    put(conn, "engaged", days_ago=5)                                              # account 2 is talking to them
    assert "conversation" in b() and b(acct=2) is None                            # not blocking its own account
    put(conn, "closed", days_ago=2)
    assert b() is None                                                            # that conversation ended
    put(conn, "pitched", days_ago=10, account=3)
    assert "similar offer" in b() and b(acct=3) is None
    put(conn, "spam", category="developers", days_ago=200, email="ceo@acme.example")
    assert "spam" in b(cat="marketing")                                           # spam: every offer, every user
    assert b(email="other@acme.example", company=None) is None                    # a different address, no company link


def test_sequencer_waits_for_held_leads(conn, cfg):
    campaigns.ensure_default(conn, cfg)
    lid = make_lead(conn, status="ready")
    lead = db.get_lead(conn, lid)
    cat = master.lead_category(conn, lead)
    master.signal(conn, lead["email"], "declined", cat, lead["company_id"], account_id=5)
    assert sequencer.tick(conn, cfg, TUE_9AM_CHICAGO) == 0
    assert db.get_lead(conn, lid)["status"] == "ready"
    ev = conn.execute("SELECT detail FROM events WHERE lead_id=? AND type='held_shared'", (lid,)).fetchall()
    assert len(ev) == 1 and "said no" in ev[0][0]
    sequencer.tick(conn, cfg, TUE_9AM_CHICAGO)
    assert conn.execute("SELECT COUNT(*) FROM events WHERE lead_id=? AND type='held_shared'", (lid,)).fetchone()[0] == 1   # once a day


def test_conversation_signals_and_spam_complaints(conn, cfg):
    a = contacted(conn, cfg)
    email = db.get_lead(conn, a)["email"]
    db.set_status(conn, a, "interested")
    db.set_status(conn, a, "won")
    kinds = [s["kind"] for s in master.signals_for(conn, email=email)]
    assert {"pitched", "engaged", "won"} <= set(kinds)
    b = make_lead(conn, status="in_sequence", company="Angry Co", email="x@angry.com", domain="angry.com")
    closer.process(conn, reply("Stop spamming me, I reported this as spam", mid="<sp@x>", frm="x@angry.com", irt=""), cfg)
    assert db.get_lead(conn, b)["status"] == "unsubscribed"
    assert "spam" in {s["kind"] for s in master.signals_for(conn, email="x@angry.com")}


def _fill(conn, business, n, accounts, replied=0, offer="web_agency"):
    for i in range(n):
        cid = conn.execute("INSERT INTO master_companies (name, category, first_seen, last_seen) VALUES (?,?,?,?)",
                           (f"{business} {i}", business, NOW.isoformat(), NOW.isoformat())).lastrowid
        put(conn, "pitched", category=offer, account=accounts[i % len(accounts)], email=f"a{cid}@x.example", company=cid)
        if i < replied:
            put(conn, "engaged", category=offer, account=accounts[i % len(accounts)], email=f"a{cid}@x.example", company=cid)


def test_demand_is_combined_and_hides_small_groups(conn):
    _fill(conn, "Dentist", 40, [1, 2, 3], replied=8)            # 20% reply, 3 users
    _fill(conn, "Plumber", 40, [1, 2], replied=20)              # only 2 users: hidden
    _fill(conn, "Bakery", 10, [1, 2, 3], replied=5)             # too few businesses: hidden
    rows = master.demand(conn, now=NOW)
    assert rows == [{"offer": "web_agency", "business_type": "dentist", "reached": 40, "reply_rate": 20, "no_rate": 0}]
    assert master.demand(conn, "developers", now=NOW) == []
    assert "@" not in str(rows) and "account" not in str(rows)


def test_demand_routes(client, monkeypatch):
    from salesagent.web import app as webapp
    Api(client)
    pc = webapp.platform_conn()
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'Customer', 'starter', ?, 'active')", (db.now(),))
    pc.commit()
    _fill(pc, "Dentist", 30, [1, 2, 3], replied=6, offer="developers")
    pc.commit()
    assert client.get("/api/v1/admin/demand").get_json()["groups"][0]["business_type"] == "dentist"
    tc = db.connect_tenant(2, webapp.app.config["DB_PATH"])
    from salesagent.config import tenant_config
    cid = campaigns.ensure_default(tc, tenant_config())
    tc.commit()
    sign_in_as(client, 2)
    assert client.get("/api/v1/admin/demand").status_code == 403
    r = client.get(f"/api/v1/campaigns/{cid}/demand").get_json()
    assert r["offer"] and all("@" not in str(g) for g in r["groups"])


def test_custom_offers_get_a_service_category():
    assert master.offer_category({"playbook": {"type": "developers"}, "offer": {"one_liner": "SEO"}}) == "developers"
    assert master.offer_category({"playbook": {"type": "custom"}, "offer": {"one_liner": "We do bookkeeping for clinics"}}) == "custom:accounting"
    assert master.offer_category({"playbook": {"type": "custom"}, "offer": {"pitch": "Local SEO that brings calls"}}) == "custom:seo"
    assert master.offer_category({"playbook": {"type": "custom"}, "offer": {"one_liner": "Fresh flowers"}}) == "custom"


def test_another_users_client_is_left_alone(conn):
    conn.execute("PRAGMA foreign_keys=OFF")
    put(conn, "won", days_ago=100, account=2)
    assert "already works" in master.blocked(conn, "ceo@acme.example", 7, "web_agency", 1, NOW)
    assert master.blocked(conn, "ceo@acme.example", 7, "seo", 1, NOW) is None


def _warm_co(conn, name, kw="dentist", city="leeds", email=None):
    cid = conn.execute("INSERT INTO master_companies (name, city, category, first_seen, last_seen) VALUES (?,?,?,?,?)",
                       (name, city, "Dentist", NOW.isoformat(), NOW.isoformat())).lastrowid
    conn.execute("INSERT INTO master_keywords (company_id, keyword, location, first_seen) VALUES (?,?,?,?)", (cid, kw, city, NOW.isoformat()))
    master.add_email(conn, cid, email or f"hi@{name.lower()}.example")
    return cid


def test_warm_companies(conn):
    old, recent, won_, owner, declined = (_warm_co(conn, n) for n in ("Old", "Recent", "Won", "Owner", "Declined"))
    put(conn, "engaged", days_ago=90, account=2, email="hi@old.example", company=old)
    put(conn, "closed", days_ago=80, account=2, email="hi@old.example", company=old)
    put(conn, "engaged", days_ago=20, account=2, email="hi@recent.example", company=recent)       # too recent
    put(conn, "engaged", days_ago=200, account=2, email="hi@won.example", company=won_)
    put(conn, "won", days_ago=150, account=2, email="hi@won.example", company=won_)               # their client
    put(conn, "engaged", days_ago=90, account=1, email="hi@owner.example", company=owner)         # owner's prospects never
    put(conn, "engaged", days_ago=120, account=2, email="hi@declined.example", company=declined)
    put(conn, "declined", days_ago=30, account=2, email="hi@declined.example", company=declined)
    got = master.warm_companies(conn, "web_agency", ["Dentist"], 3, ["Leeds"], now=NOW)
    assert [c["name"] for c in got] == ["Old"]
    assert master.warm_companies(conn, "web_agency", ["Dentist"], 2, now=NOW) == []                # not back to the same user
    assert master.warm_companies(conn, "seo", ["Dentist"], 3, now=NOW) == []                       # other kind of offer
    assert master.warm_companies(conn, "web_agency", ["Dentist"], 3, ["Paris"], now=NOW) == []
    assert master.warm_companies(conn, "web_agency", ["plumber"], 3, now=NOW) == []


def test_hunter_adds_warm_leads_first(conn, cfg):
    from salesagent import hunter
    cid = campaigns.ensure_default(conn, cfg)
    camp = campaigns.get(conn, cid)
    campaigns.set_status(conn, camp, "active")
    s = json.loads(camp["settings"] or "{}") if "settings" in camp.keys() else {}
    conn.execute("UPDATE campaigns SET settings=? WHERE id=?", (json.dumps({**s, "hunter": {"maps": {"niches": ["dentist"], "cities": ["leeds"]}}}), cid))
    conn.commit()
    co = _warm_co(conn, "Smile")
    m = campaigns.merged(cfg, campaigns.get(conn, cid))
    put(conn, "engaged", category=master.offer_category(m), days_ago=90, account=2, email="hi@smile.example", company=co)
    assert hunter.run(conn, cfg, only={"nothing"}) == 1
    lead = conn.execute("SELECT * FROM leads WHERE company_id=?", (co,)).fetchone()
    assert lead["email"] == "hi@smile.example" and "already in database" in lead["signal"]
