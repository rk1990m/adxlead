"""Sales Plan fit check (auditor) and plan-driven qualifying (qualifier)."""
import json

import responses

from salesagent import auditor, db, llm, qualifier, salesplan

PLAN = {
    "offer": "Fresh apples exported from India",
    "buyers": [{"name": "Fruit importers", "why": "they buy containers"}, {"name": "Wholesalers"}],
    "contact_roles": ["Purchase Manager", "Import Manager"],
    "fit_words": ["import", "wholesale", "fruit", "Großhandel"],
    "not_fit": ["juice shops / cafes", "consumers"],
    "signals": [{"name": "Imports from Asia", "look_for": ["imported from", "sourcing from India"]}],
    "report": False,
}

IMPORTER = """<html><head><title>FreshCo Imports</title><meta name="viewport" content="x"></head><body>
<h1>FreshCo</h1><p>We import fruit for supermarkets. Wholesale only. Apples imported from New Zealand and Chile.</p>
<a href="/products">Our products</a><a href="/contact">Contact</a></body></html>"""

JUICE_BAR = """<html><head><title>Juicy</title></head><body><h1>Juicy</h1>
<p>The best juice shop in town. Smoothies and cafes for everyone.</p><a href="mailto:hi@juicy.example">mail</a></body></html>"""


def camp(conn, plan=None, approved=True):
    cur = conn.execute("INSERT INTO campaigns (name, status, is_default, pricing, settings, mailbox, created_at, updated_at) "
                       "VALUES ('Apples', 'active', 0, 'none', '{}', '{}', ?, ?)", (db.now(), db.now()))
    conn.commit()
    if plan is not None:
        salesplan.save(conn, cur.lastrowid, salesplan.approve(plan) if approved else plan)
    return cur.lastrowid


def lead_row(conn, lid):
    return conn.execute("SELECT * FROM leads WHERE id=?", (lid,)).fetchone()


def claude(payload):
    return {"content": [{"type": "text", "text": json.dumps(payload)}]}


# ---------------------------------------------------------------- fit_check (pure)
def test_fit_check_words_signals_and_unicode():
    plan = salesplan.approve(PLAN)
    fit = auditor.fit_check(plan, "Wir sind ein Obst-Großhandel. We import apples; fruit imported from India daily.")
    assert set(fit["matched"]) == {"import", "fruit", "Großhandel"}
    assert fit["not_fit"] == []
    assert fit["signals"][0]["name"] == "Imports from Asia" and "imported from" in fit["signals"][0]["evidence"]
    assert len(fit["signals"][0]["evidence"]) <= 160
    assert fit["score"] > 80
    # whole words, any case: "important" is not "import", "WHOLESALERS" is "wholesale"
    fit2 = auditor.fit_check(plan, "This is IMPORTANT. WHOLESALERS welcome.")
    assert fit2["matched"] == ["wholesale"]


def test_fit_check_not_fit_hints_and_no_space_script():
    plan = salesplan.approve(dict(PLAN, fit_words=["果物"]))
    bad = auditor.fit_check(plan, "Best juice shops in Leeds, open for consumers.")
    assert bad["matched"] == [] and set(bad["not_fit"]) == {"juice shops", "consumers"} and bad["score"] <= 15
    assert auditor.fit_check(plan, "当社は果物の輸入業者です")["matched"] == ["果物"]
    assert auditor.fit_check(plan, "nothing relevant here")["score"] == 50          # unknown = neutral
    assert auditor.fit_points({"fit": {"score": 50}}) == 0 and auditor.fit_points({}) == 0
    assert auditor.fit_points({"fit": {"score": 100}}) == 30 and auditor.fit_points({"fit": {"score": 0}}) == -30


# ---------------------------------------------------------------- auditor
@responses.activate
def test_audit_with_plan_stores_fit_and_ranks_by_it(conn, cfg):
    responses.get("https://freshco.example/", body=IMPORTER)
    responses.get("https://freshco.example/contact", body="<p>Sourcing from India soon. buy@freshco.example</p>")
    responses.get("https://freshco.example/products", body="<p>Citrus, apples, pears</p>")
    responses.get("https://juicy.example/", body=JUICE_BAR)
    c = camp(conn, PLAN)
    good = db.add_lead(conn, source="maps", company="FreshCo", website="https://freshco.example/",
                       domain="freshco.example", campaign_id=c)
    bad = db.add_lead(conn, source="maps", company="Juicy", website="https://juicy.example/",
                      domain="juicy.example", campaign_id=c)
    s_good = auditor.audit_lead(conn, lead_row(conn, good), cfg)
    s_bad = auditor.audit_lead(conn, lead_row(conn, bad), cfg)
    fit = db.latest_audit(conn, good)["facts"]["fit"]
    assert {"import", "wholesale", "fruit"} <= set(fit["matched"]) and fit["signals"]
    assert set(fit) == {"matched", "not_fit", "signals", "score"}
    assert db.latest_audit(conn, bad)["facts"]["fit"]["not_fit"]
    assert s_good > s_bad
    assert "site_text" not in db.latest_audit(conn, good)["facts"]       # page text only in the shared audit
    # report=false: website defects are not kept or scored
    assert not {i["code"] for i in db.latest_audit(conn, bad)["issues"]} & auditor.WEBSITE_CODES


@responses.activate
def test_fit_reuses_the_shared_audit_without_new_fetch(conn, cfg):
    responses.get("https://freshco.example/", body=IMPORTER)
    responses.get("https://freshco.example/contact", body="<p>buy@freshco.example</p>")
    responses.get("https://freshco.example/products", body="<p>apples</p>")
    c1, c2 = camp(conn, PLAN), camp(conn, dict(PLAN, fit_words=["supermarkets"]))
    a = db.add_lead(conn, source="maps", company="FreshCo", website="https://freshco.example/", domain="freshco.example",
                    campaign_id=c1)
    auditor.audit_lead(conn, lead_row(conn, a), cfg)
    calls = len(responses.calls)
    b = db.add_lead(conn, source="maps", company="FreshCo", website="https://freshco.example/", domain="freshco.example",
                    campaign_id=c2)
    auditor.audit_lead(conn, lead_row(conn, b), cfg)
    assert len(responses.calls) == calls
    assert db.latest_audit(conn, b)["facts"]["fit"]["matched"] == ["supermarkets"]


@responses.activate
def test_report_true_keeps_website_scoring(conn, cfg):
    responses.get("http://oldsite.example/", body="<html><body><p>fruit wholesale</p></body></html>")
    c = camp(conn, dict(PLAN, report=True))
    conn.execute("UPDATE campaigns SET settings=? WHERE id=?", (json.dumps({"auditor": {"checks": ["no_https", "not_mobile"]}}), c))
    lid = db.add_lead(conn, source="maps", company="Old", website="http://oldsite.example/", domain="oldsite.example",
                      campaign_id=c)
    auditor.audit_lead(conn, lead_row(conn, lid), cfg)
    audit = db.latest_audit(conn, lid)
    assert {"no_https", "not_mobile"} <= {i["code"] for i in audit["issues"]}
    base = auditor.score_lead("maps", audit["issues"])
    assert audit["score"] == min(100, base + auditor.fit_points(audit["facts"]))


@responses.activate
def test_no_plan_is_unchanged(conn, cfg):
    responses.get("http://oldsite.example/", body="<html><body><p>fruit wholesale</p></body></html>")
    c = camp(conn, PLAN, approved=False)                    # saved but not approved = no plan
    lid = db.add_lead(conn, source="maps", company="Old", website="http://oldsite.example/", domain="oldsite.example",
                      campaign_id=c)
    score = auditor.audit_lead(conn, lead_row(conn, lid), cfg)
    audit = db.latest_audit(conn, lid)
    assert "fit" not in audit["facts"]
    assert score == auditor.score_lead("maps", audit["issues"])
    assert "fit" not in auditor.campaign_checks({})


# ---------------------------------------------------------------- qualifier
def ready_lead(conn, c, fit, **kw):
    fields = dict(source="maps", company="FreshCo", email="anna@freshco.example", domain="freshco.example",
                  website="https://freshco.example", campaign_id=c)
    fields.update(kw)
    lid = db.add_lead(conn, **fields)
    db.update_lead(conn, lid, status="audited", score=70)
    db.save_audit(conn, lid, 70, [], {"fit": fit})
    return lid


def _site(url):
    responses.get(url, body="<h1>Site</h1>")
    for p in ("/about", "/about-us", "/team"):
        responses.get(url + p, status=404)


@responses.activate
def test_qualifier_prompt_has_plan_rules_and_fit_facts(conn, cfg, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    _site("https://freshco.example")
    responses.post(llm.API_URL, json=claude({"fit": True, "competitor": False, "reason": "fruit importer",
                                             "contact_name": None, "contact_role": None,
                                             "fits": {"firmographics": 20, "intent": 20, "timing": 15, "solution": 20}}))
    c = camp(conn, PLAN)
    lid = ready_lead(conn, c, {"matched": ["import"], "not_fit": [], "score": 72,
                               "signals": [{"name": "Imports from Asia", "evidence": "apples imported from Chile"}]})
    assert qualifier.qualify_lead(conn, lead_row(conn, lid), cfg) is True
    prompt = json.loads(responses.calls[-1].request.body)["messages"][0]["content"]
    if isinstance(prompt, list):
        prompt = " ".join(p.get("text", "") for p in prompt)
    assert "Not a fit: juice shops / cafes; consumers" in prompt and "Good buyers: Fruit importers" in prompt
    assert "Fit words found on their pages: import" in prompt and "apples imported from Chile" in prompt
    assert "Purchase Manager, Import Manager" in prompt and "<plan>" in prompt and "<fit_check>" in prompt
    assert db.get_lead(conn, lid)["fits"] == 75


@responses.activate
def test_qualifier_plan_competitor_still_detected(conn, cfg, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    _site("https://freshco.example")
    responses.post(llm.API_URL, json=claude({"fit": False, "competitor": True, "reason": "they export apples too"}))
    lid = ready_lead(conn, camp(conn, PLAN), {"matched": [], "not_fit": [], "signals": [], "score": 50})
    assert qualifier.qualify_lead(conn, lead_row(conn, lid), cfg) is False
    assert db.get_lead(conn, lid)["fit_reason"].startswith("competitor:")


@responses.activate
def test_qualifier_rules_only_uses_fit(conn, cfg):
    _site("https://freshco.example")
    _site("https://juicy.example")
    _site("https://plain.example")
    cfg["qualifier"]["use_claude"] = False
    c = camp(conn, PLAN)
    bad = ready_lead(conn, c, {"matched": [], "not_fit": ["juice shops"], "signals": [], "score": 15},
                     company="Juicy", email="hi@juicy.example", domain="juicy.example", website="https://juicy.example")
    good = ready_lead(conn, c, {"matched": ["import", "fruit"], "not_fit": [], "signals": [], "score": 74})
    plain = ready_lead(conn, c, {"matched": [], "not_fit": [], "signals": [], "score": 50},
                       company="Plain", email="bob@plain.example", domain="plain.example", website="https://plain.example")
    assert qualifier.qualify_lead(conn, lead_row(conn, bad), cfg) is False
    assert db.get_lead(conn, bad)["fit_reason"] == "not a fit: juice shops"
    assert qualifier.qualify_lead(conn, lead_row(conn, good), cfg) is True
    assert db.get_lead(conn, good)["fit_reason"] == "fit words found: import, fruit"
    assert qualifier.qualify_lead(conn, lead_row(conn, plain), cfg) is True


@responses.activate
def test_qualifier_without_plan_ignores_fit_facts(conn, cfg):
    _site("https://juicy.example")
    cfg["qualifier"]["use_claude"] = False
    lid = ready_lead(conn, camp(conn), {"matched": [], "not_fit": ["juice shops"], "signals": [], "score": 15},
                     company="Juicy", email="hi@juicy.example", domain="juicy.example", website="https://juicy.example")
    assert qualifier.qualify_lead(conn, lead_row(conn, lid), cfg) is True
    assert db.get_lead(conn, lid)["fit_reason"] == "matched rules"
