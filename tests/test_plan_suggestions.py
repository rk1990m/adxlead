"""insights.plan_suggestions: learning from a campaign's own results which buyer types and markets of its Sales Plan
answer, and the apply route that patches the stored plan (and asks for approval again)."""
from salesagent import campaigns, db, insights, salesplan
from salesagent.web import app as webapp
from test_api import Api, client  # noqa: F401  (fixture)
from test_isolation import sign_in_as, world  # noqa: F401  (fixture)

PLAN = {
    "summary": "Fresh apples from India", "offer": "Apples",
    "buyers": [{"name": "Fruit wholesalers", "search_terms": ["fruit wholesaler"]},
               {"name": "Fruit importers", "search_terms": ["fruit importer"]}],
    "markets": [{"country": "Bangladesh", "cities": ["Dhaka", "Chittagong"]},
                {"country": "UAE", "cities": ["Dubai"]}],
    "approved": True,
}


def camp_with_plan(conn, cfg, plan=PLAN):
    campaigns.ensure_default(conn, cfg)
    camp = campaigns.all_campaigns(conn)[0]
    salesplan.save(conn, camp["id"], salesplan.approve(plan))
    return camp["id"]


def lead(conn, cid, n, niche, city, country, replied=False, category="interested"):
    lid = db.add_lead(conn, company=f"Co {niche} {city} {n}", website=f"https://c{n}{city.lower()}{niche.replace(' ', '')}.example",
                      source="maps", niche=niche, city=city, country=country, campaign_id=cid)
    db.add_message(conn, lid, "first", "Hi", "Body", status="sent")
    if replied:
        mid = db.add_message(conn, lid, "inbound", "Re: Hi", "Yes", status="received")
        conn.execute("UPDATE messages SET category=? WHERE id=?", (category, mid))
    conn.commit()
    return lid


def seed_two_markets(conn, cid, n=20):
    for i in range(n):                                       # Bangladesh: 6 of 20 reply
        lead(conn, cid, i, "fruit wholesaler", "Dhaka", "Bangladesh", replied=i < 6)
    for i in range(n):                                       # UAE: 1 of 20 replies
        lead(conn, cid, i, "fruit wholesaler", "Dubai", "UAE", replied=i < 1)


def test_two_markets_with_different_reply_rates_give_a_suggestion(conn, cfg):
    cid = camp_with_plan(conn, cfg)
    seed_two_markets(conn, cid)
    items = insights.plan_suggestions(conn, cid, salesplan.stored(campaigns.get(conn, cid)))
    market = [s for s in items if "focus_market" in s["change"]]
    assert market and market[0]["change"] == {"focus_market": "Bangladesh"}
    assert "Bangladesh" in market[0]["text"] and "UAE" in market[0]["text"] and "6x" in market[0]["text"]
    assert "30%" in market[0]["text"] and "5%" in market[0]["text"]
    assert all(s["id"] and s["text"] for s in items)


def test_market_with_no_replies_is_suggested_for_dropping(conn, cfg):
    cid = camp_with_plan(conn, cfg)
    for i in range(20):
        lead(conn, cid, i, "fruit importer", "Dhaka", "Bangladesh", replied=i < 4)
        lead(conn, cid, i, "fruit importer", "Dubai", "UAE")
    items = insights.plan_suggestions(conn, cid, salesplan.stored(campaigns.get(conn, cid)))
    assert {"drop_market": "UAE"} in [s["change"] for s in items]


def test_small_samples_give_no_comparisons(conn, cfg):
    cid = camp_with_plan(conn, cfg)
    seed_two_markets(conn, cid, n=8)
    items = insights.plan_suggestions(conn, cid, salesplan.stored(campaigns.get(conn, cid)))
    assert not [s for s in items if set(s["change"]) & {"focus_market", "drop_market", "focus_buyer", "focus_city"}]
    assert insights.plan_suggestions(conn, cid, None) == []


def test_found_by_column_maps_leads_to_buyer_and_city(conn, cfg):
    cid = camp_with_plan(conn, cfg)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(leads)")}
    if "found_by" not in cols:
        conn.execute("ALTER TABLE leads ADD COLUMN found_by TEXT")
    for i in range(20):
        a = lead(conn, cid, i, "", "Dhaka", "", replied=i < 8)
        b = lead(conn, cid, i + 100, "", "Dhaka", "", replied=i < 1)
        conn.execute("UPDATE leads SET niche=NULL, found_by='fruit wholesaler | Dhaka' WHERE id=?", (a,))
        conn.execute("UPDATE leads SET niche=NULL, found_by=? WHERE id=?",        # hunter._found_by's JSON
                     ('{"plan": true, "source": "maps", "term": "fruit importer", "place": "Dhaka", "buyer": "Fruit importers"}', b))
    conn.commit()
    items = insights.plan_suggestions(conn, cid, salesplan.stored(campaigns.get(conn, cid)))
    assert {"focus_buyer": "Fruit wholesalers"} in [s["change"] for s in items]


def test_new_city_among_interested_replies(conn, cfg):
    cid = camp_with_plan(conn, cfg)
    lead(conn, cid, 1, "fruit wholesaler", "Sharjah", "UAE", replied=True)
    lead(conn, cid, 2, "fruit wholesaler", "Sharjah, UAE", "AE", replied=True)      # the Hunter stores ISO codes
    lead(conn, cid, 3, "fruit wholesaler", "Kathmandu", "Nepal", replied=True)
    lead(conn, cid, 4, "fruit wholesaler", "Kathmandu", "Nepal", replied=True, category="not_interested")
    items = insights.plan_suggestions(conn, cid, salesplan.stored(campaigns.get(conn, cid)))
    changes = [s["change"] for s in items]
    assert {"add_cities": {"country": "UAE", "cities": ["Sharjah"]}} in changes
    assert not any("add_market" in c for c in changes)           # one interested lead in Nepal is not enough


def test_apply_change_patches_and_unapproves():
    plan = salesplan.clean(salesplan.approve(PLAN))
    p = insights.apply_change(plan, {"focus_market": "UAE"})
    assert [m["country"] for m in p["markets"]] == ["UAE", "Bangladesh"] and p["approved"] is False
    p = insights.apply_change(plan, {"add_cities": {"country": "UAE", "cities": ["Sharjah"]}})
    assert p["markets"][1]["cities"] == ["Dubai", "Sharjah"]
    assert plan["approved"] is True                                  # the original is never changed
    try:
        insights.apply_change(plan, {"drop_market": "Nowhere"})
        assert False
    except insights.ChangeError:
        pass


def test_apply_route_patches_the_stored_plan_and_asks_for_approval_again(client, cfg):  # noqa: F811
    a = Api(client)
    c = webapp.conn()
    cid = camp_with_plan(c, webapp.app.config.get("CFG") or cfg)
    seed_two_markets(c, cid)
    items = a.get(f"/campaigns/{cid}/sales-plan/suggestions").get_json()["items"]
    s = next(x for x in items if x["change"] == {"focus_market": "Bangladesh"})
    assert a.post(f"/campaigns/{cid}/sales-plan/suggestions/{s['id']}/apply", {}).status_code == 400   # no confirm
    r = a.post(f"/campaigns/{cid}/sales-plan/suggestions/{s['id']}/apply", {"confirm": True})
    assert r.status_code == 200, r.get_json()
    plan = r.get_json()["plan"]
    assert plan["approved"] is False and plan["markets"][0]["country"] == "Bangladesh"
    stored = salesplan.stored(campaigns.get(webapp.conn(), cid))
    assert stored["approved"] is False
    assert a.post(f"/campaigns/{cid}/sales-plan/suggestions/nope/apply", {"confirm": True}).status_code == 404


def test_another_account_cannot_read_or_apply(client, world):  # noqa: F811
    owner = webapp.conn()
    cid = camp_with_plan(owner, webapp.app.config.get("CFG") or {})
    seed_two_markets(owner, cid)
    sid = insights.plan_suggestions(owner, cid, salesplan.stored(campaigns.get(owner, cid)))[0]["id"]
    tenant_ids = {r[0] for r in world["tc"].execute("SELECT id FROM campaigns")}
    h = sign_in_as(client, 2)
    if cid not in tenant_ids:
        assert client.get(f"/api/v1/campaigns/{cid}/sales-plan/suggestions").status_code == 404
        assert client.post(f"/api/v1/campaigns/{cid}/sales-plan/suggestions/{sid}/apply", json={"confirm": True},
                           headers=h).status_code == 404
    else:                                                     # same id in the customer's own database: its own plan
        assert client.get(f"/api/v1/campaigns/{cid}/sales-plan/suggestions").get_json()["items"] == []
        assert client.post(f"/api/v1/campaigns/{cid}/sales-plan/suggestions/{sid}/apply", json={"confirm": True},
                           headers=h).status_code == 404
    assert salesplan.stored(campaigns.get(webapp.conn(), cid)) is not None
    owner_plan = salesplan.stored(campaigns.get(owner, cid))
    assert owner_plan["approved"] is True
