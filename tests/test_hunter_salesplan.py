"""Hunter + approved Sales Plan: Maps keyword x place pairs (incl. local-language terms), job roles, found_by."""
import json

from salesagent import campaigns, db, hunter, master, salesplan
from salesagent.sources import gmaps_scraper, jobboards, maps

PLAN = {
    "offer": "Fresh apples from India",
    "buyers": [{"name": "Fruit importers", "search_terms": ["fruit importer", "fruit wholesaler"]},
               {"name": "Supermarket chains", "search_terms": []}],
    "markets": [{"country": "UAE", "cities": ["Dubai"], "language": "ar", "local_terms": ["مستورد فواكه"]},
                {"country": "Bangladesh", "cities": [], "language": "bn", "local_terms": []}],
    "job_roles": ["Purchase Manager"],
    "sources": {"maps": True, "job_boards": True},
}


def plan(approved=True, **kw):
    p = salesplan.clean({**PLAN, **kw})
    return salesplan.approve(p) if approved else p


def maps_cfg(cfg, sales_plan, niches=(), cities=()):
    cfg["hunter"]["maps"].update(enabled=True, niches=list(niches), cities=list(cities))
    for k in hunter.SOURCES:
        if k != "maps":
            cfg["hunter"].setdefault(k, {})["enabled"] = False
    cfg["sales_plan"] = sales_plan
    return cfg


def recording_maps(calls):
    def fake(c):
        searches = c["hunter"]["maps"]["searches"]
        calls.append([tuple(s) for s in searches])
        for i, (kw, place) in enumerate(searches):
            yield {"source": "maps", "company": f"Co {i}", "website": f"https://co{i}-{len(calls)}.example",
                   "niche": kw, "city": place}
    return fake


def test_approved_plan_adds_maps_queries_after_own_searches_incl_local_terms(conn, cfg, monkeypatch):
    calls = []
    monkeypatch.setattr(hunter, "SOURCES", {"maps": recording_maps(calls)})
    c = campaigns.ensure_default(conn, cfg)
    maps_cfg(cfg, plan(), niches=["dentist"], cities=["Leeds"])
    added = hunter._run_one(conn, cfg, None, c)
    searches = calls[0]
    assert searches[0] == ("dentist", "Leeds")                       # the campaign's own first
    assert ("fruit importer", "Dubai") in searches and ("fruit wholesaler", "Dubai") in searches
    assert ("مستورد فواكه", "Dubai") in searches                       # the market's own language
    assert ("Supermarket chains", "Dubai") in searches                # a buyer without search terms: its name
    assert ("fruit importer", "Bangladesh") in searches               # no city: the country is the place
    assert not any(place == "" for _, place in searches)
    assert added == len(searches)


def test_found_by_recorded_for_plan_leads_only(conn, cfg, monkeypatch):
    calls = []
    monkeypatch.setattr(hunter, "SOURCES", {"maps": recording_maps(calls)})
    c = campaigns.ensure_default(conn, cfg)
    maps_cfg(cfg, plan(), niches=["dentist"], cities=["Leeds"])
    hunter._run_one(conn, cfg, None, c)
    rows = {(r["niche"], r["city"]): r for r in conn.execute("SELECT niche, city, country, found_by FROM leads")}
    assert rows[("dentist", "Leeds")]["found_by"] is None
    fb = json.loads(rows[("fruit importer", "Dubai")]["found_by"])
    assert fb == {"plan": True, "source": "maps", "term": "fruit importer", "place": "Dubai", "buyer": "Fruit importers"}
    local = json.loads(rows[("مستورد فواكه", "Dubai")]["found_by"])
    assert local["local"] and local["market"] == "UAE" and local["language"] == "ar"
    assert rows[("fruit importer", "Bangladesh")]["country"] == "BD"


def test_plan_searches_reuse_the_master_and_are_recorded(conn, cfg, monkeypatch):
    calls = []
    monkeypatch.setattr(hunter, "SOURCES", {"maps": recording_maps(calls)})
    c1 = campaigns.ensure_default(conn, cfg)
    maps_cfg(cfg, plan(markets=[{"country": "UAE", "cities": ["Dubai"]}]))
    hunter._run_one(conn, cfg, None, c1)
    assert master.recently_searched(conn, "maps", "fruit importer", "Dubai")
    c2 = conn.execute("INSERT INTO campaigns (name, status, is_default, pricing, settings, mailbox, created_at, updated_at) "
                      "VALUES ('Apples 2', 'active', 0, 'none', '{}', '{}', ?, ?)", (db.now(), db.now())).lastrowid
    conn.commit()
    n = hunter._run_one(conn, cfg, None, c2)
    assert len(calls) == 1 and n > 0                                   # second campaign: answered from the master
    fb = conn.execute("SELECT found_by FROM leads WHERE campaign_id=? LIMIT 1", (c2,)).fetchone()[0]
    assert json.loads(fb)["plan"]


def test_no_plan_or_unapproved_plan_changes_nothing(conn, cfg, monkeypatch):
    for sp in (None, plan(approved=False)):
        calls = []
        monkeypatch.setattr(hunter, "SOURCES", {"maps": recording_maps(calls)})
        maps_cfg(cfg, sp, niches=["dentist"], cities=["Leeds"])
        assert hunter.with_plan(cfg) is cfg
        hunter._run_one(conn, cfg, None, None)
        assert calls in ([[("dentist", "Leeds")]], [])     # second loop: Leeds is already answered from the master
        conn.execute("DELETE FROM leads")
    assert conn.execute("SELECT COUNT(*) FROM leads WHERE found_by IS NOT NULL").fetchone()[0] == 0


def test_plan_without_maps_source_adds_no_maps_queries(cfg):
    cfg["hunter"]["job_boards"]["search_terms"] = []
    out = hunter.with_plan(maps_cfg(cfg, plan(sources={"maps": False, "job_boards": True})))
    assert "plan_searches" not in out["hunter"]["maps"]
    assert out["hunter"]["job_boards"]["plan_terms"] == ["Purchase Manager"]


def test_target_budget_respected_with_plan(conn, cfg, monkeypatch):
    calls = []
    monkeypatch.setattr(hunter, "SOURCES", {"maps": recording_maps(calls)})
    c = campaigns.ensure_default(conn, cfg)
    maps_cfg(cfg, plan())
    budget = {"left": 3}
    assert hunter._run_one(conn, cfg, None, c, budget) == 3
    assert budget["left"] == 0
    assert master.recently_searched(conn, "maps", "fruit importer", "Bangladesh")   # searches still recorded
    big = hunter.scaled(hunter.with_plan(cfg), 300)
    assert big["hunter"]["maps"]["per_search"] >= 20


def test_scraper_query_text_for_city_or_country():
    assert gmaps_scraper._query("fruit importer", "Dubai") == "fruit importer in Dubai"
    assert gmaps_scraper._query("fruit importer", "Bangladesh") == "fruit importer in Bangladesh"
    assert gmaps_scraper._query("fruit importer\nx", "") == "fruit importer x"
    assert maps.all_searches({"niches": ["a"], "cities": ["B"], "plan_searches": [["a", "b"], ["c", "D"], ["e", ""]]}) \
        == [("a", "B"), ("c", "D")]


def test_maps_hunt_uses_plan_searches_without_hunter(cfg, monkeypatch):
    seen = []
    monkeypatch.setattr(maps, "pick_engine", lambda m: "osm")
    monkeypatch.setattr(maps, "search_osm", lambda n, c, l: seen.append((n, c)) or [])
    cfg = hunter.with_plan(maps_cfg(cfg, plan(), niches=["dentist"], cities=["Leeds"]))
    list(maps.hunt(cfg))
    assert seen[0] == ("dentist", "Leeds") and ("fruit importer", "Bangladesh") in seen


def test_job_roles_searched_in_plan_markets(cfg):
    calls = []
    cfg["hunter"]["job_boards"].update(search_terms=[], pause_seconds=0)
    cfg = hunter.with_plan(maps_cfg(cfg, plan()))
    rows = list(jobboards.hunt(cfg, scrape=lambda **kw: calls.append(kw) or [
        {"site": "linkedin", "company": f"Buyer {len(calls)}", "title": "Purchase Manager", "location": "Dubai"}]))
    assert {c["search_term"] for c in calls} == {"Purchase Manager"}
    uae, bd = calls
    assert uae["country_indeed"] == "United Arab Emirates" and set(uae["site_name"]) <= {"indeed", "linkedin"}
    assert bd["site_name"] == ["linkedin"] and bd["location"] == "Bangladesh"
    assert rows[0]["niche"] == "hiring Purchase Manager" and rows[0]["country"] == "AE"
    assert rows[0]["_plan_role"] == "Purchase Manager"


def test_campaign_search_terms_win_over_plan_roles(cfg):
    calls = []
    cfg["hunter"]["job_boards"].update(search_terms=["react developer"], countries=["US"], pause_seconds=0)
    cfg = hunter.with_plan(maps_cfg(cfg, plan()))
    assert "plan_terms" not in cfg["hunter"]["job_boards"]
    rows = list(jobboards.hunt(cfg, scrape=lambda **kw: calls.append(kw) or [{"company": "Acme", "title": "Dev"}]))
    assert calls[0]["search_term"] == "react developer" and calls[0]["country_indeed"] == "USA"
    assert rows[0]["niche"] == "hiring developers" and "_plan_role" not in rows[0]


def test_job_board_lead_records_found_by(conn, cfg, monkeypatch):
    c = campaigns.ensure_default(conn, cfg)
    cfg["hunter"]["job_boards"].update(search_terms=[], pause_seconds=0, enabled=True)
    for k in hunter.SOURCES:
        if k != "job_boards":
            cfg["hunter"].setdefault(k, {})["enabled"] = False
    cfg["sales_plan"] = plan(markets=[{"country": "UAE", "cities": ["Dubai"]}])
    monkeypatch.setattr(hunter, "SOURCES", {"job_boards": lambda c: jobboards.hunt(c, scrape=lambda **kw: [
        {"site": "indeed", "company": "Gulf Fresh", "title": "Purchase Manager", "location": "Dubai",
         "company_url_direct": "https://gulffresh.example"}])})
    assert hunter._run_one(conn, cfg, None, c) == 1
    fb = json.loads(conn.execute("SELECT found_by FROM leads").fetchone()[0])
    assert fb == {"plan": True, "source": "job_boards", "role": "Purchase Manager", "place": "UAE"}


def test_trial_still_never_searches_live_with_a_plan(conn, cfg, monkeypatch):
    called = []
    monkeypatch.setattr(hunter, "SOURCES", {"maps": lambda c: called.append(1) or iter(())})
    monkeypatch.setattr(hunter.plans, "rules", lambda conn, acct: {"search": False, "leads": 100})
    c = campaigns.ensure_default(conn, cfg)
    conn.execute("UPDATE campaigns SET status='active', sales_plan=? WHERE id=?", (json.dumps(plan()), c))
    conn.commit()
    hunter.run(conn, maps_cfg(cfg, None, niches=["dentist"], cities=["Leeds"]))
    assert called == []


def test_trial_gets_master_companies_for_the_plan_searches(conn, cfg, monkeypatch):
    monkeypatch.setattr(hunter, "SOURCES", {"maps": lambda c: iter(())})
    monkeypatch.setattr(hunter.plans, "rules", lambda conn, acct: {"search": False, "leads": 100})
    master.upsert_company(conn, {"company": "Dubai Fresh Imports", "website": "https://dubaifresh.example", "city": "Dubai"},
                          source="maps", keyword="fruit importer", location="Dubai")
    conn.commit()
    c = campaigns.ensure_default(conn, cfg)
    conn.execute("UPDATE campaigns SET status='active', sales_plan=?, account_id=2 WHERE id=?", (json.dumps(plan()), c))
    conn.execute("INSERT OR IGNORE INTO accounts (id, name, plan, created_at, status) VALUES (2, 'T', 'trial', ?, 'active')", (db.now(),))
    conn.commit()
    camp = campaigns.get(conn, c)
    m = maps_cfg(campaigns.merged(cfg, camp), plan())
    assert hunter._trial_from_master(conn, m, camp, {"leads": 100}) == 1
    assert conn.execute("SELECT company FROM leads WHERE campaign_id=?", (c,)).fetchone()[0] == "Dubai Fresh Imports"
