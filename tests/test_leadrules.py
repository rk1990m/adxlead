"""A campaign's "Never email these": presets (government, education, junior roles, recruiters) and the user's own words."""
import json

from salesagent import leadrules

ALL = {"presets": list(leadrules.PRESETS), "words": []}


def L(**kw):
    base = {"company": "Acme Ltd", "email": "ceo@acme.com", "website": "https://acme.com", "signal": "", "niche": ""}
    return {**base, **kw}


def test_government_preset():
    for kw in [dict(company="State of Wisconsin - Transportation", email="vicki.kaul@dot.wi.gov"),
               dict(company="Dept of Emergency Management", email="recruitment@vdem.virginia.gov"),
               dict(company="Canada's Drug Agency", email="careers@cda-amc.ca"),
               dict(company="HMRC", email="x@hmrc.gov.uk"),
               dict(company="NHS Trust", email="jobs@nhs.net")]:
        assert leadrules.reject_reason(L(**kw), rules=ALL), kw


def test_education_and_junior_presets():
    assert leadrules.reject_reason(L(company="University of Nevada, Reno", email="jobs@unr.edu"), rules=ALL)
    assert leadrules.reject_reason(L(company="Some Org", email="it@cam.ac.uk"), rules=ALL)
    for s in ["Hiring on indeed: Junior Full Stack Developer", "Hiring: Graduate Software Engineer",
              "student worker - junior web developer", "Software Engineering Intern", "Entry-level React developer"]:
        assert leadrules.reject_reason(L(signal=s), rules=ALL), s


def test_recruiters_preset():
    assert leadrules.reject_reason(L(company="Coventek Staffing Inc"), rules=ALL)
    assert leadrules.reject_reason(L(company="Bright Recruitment Ltd"), rules=ALL)


def test_only_ticked_presets_apply():
    gov = L(company="State of Wisconsin", email="a@dot.wi.gov")
    assert leadrules.reject_reason(gov, rules={"presets": ["junior"], "words": []}) is None
    assert leadrules.reject_reason(gov, rules={"presets": ["government"], "words": []})


def test_own_words():
    r = {"presets": [], "words": ["careers@", ".gov", "maximus", "internship"]}
    assert leadrules.reject_reason(L(email="careers@stay22.com"), rules=r)
    assert leadrules.reject_reason(L(email="hr@stay22.com"), rules=r) is None
    assert leadrules.reject_reason(L(website="https://www.dot.wi.gov"), rules=r)
    assert leadrules.reject_reason(L(company="Maximus"), rules=r)
    assert leadrules.reject_reason(L(company="Maximusly Cool Co"), rules=r) is None       # whole words only
    assert leadrules.reject_reason(L(signal="Summer internship - web"), rules=r)


def test_real_buyers_pass():
    for kw in [dict(company="Seventy9 Creative", email="david@seventy9.co.uk", signal="Hiring: AI Solutions Developer"),
               dict(company="Plott Labs", email="info@plottlabs.com", signal="Hiring: Senior Vue developer"),
               dict(company="Bright Marketing Agency", signal="Hiring: Full stack developer")]:
        assert leadrules.reject_reason(L(**kw), rules=ALL) is None, kw


def test_clean_and_applies():
    assert leadrules.clean({"presets": ["government", "bogus"], "words": [" Careers@ ", "x", "careers@"]}) == \
        {"presets": ["government"], "words": ["careers@"]}
    assert not leadrules.applies({})
    assert leadrules.applies({"exclude": {"presets": ["junior"]}})


def test_sweep_and_send_pass_stop_waiting_emails(conn, cfg):
    from salesagent import campaigns, db
    cid = campaigns.ensure_default(conn, cfg)
    conn.execute("UPDATE campaigns SET settings=? WHERE id=?",
                 (json.dumps({"exclude": {"presets": ["government"], "words": []}}), cid))
    conn.commit()
    gov = db.add_lead(conn, company="State of Wisconsin", email="vicki@dot.wi.gov", website="https://dot.wi.gov",
                      source="hiring", campaign_id=cid)
    ok = db.add_lead(conn, company="Hometree", email="simon@hometree.co.uk", website="https://hometree.co.uk",
                     source="hiring", campaign_id=cid, signal="Hiring: Full Stack Developer")
    for lid in (gov, ok):
        db.set_status(conn, lid, "in_sequence", "test")
        conn.execute("INSERT INTO messages (lead_id, kind, step, subject, body, status, created_at) "
                     "VALUES (?, 'first', 1, 's', 'b', 'approved', ?)", (lid, db.now()))
    conn.commit()
    assert leadrules.sweep(conn, cfg) == 1
    assert db.get_lead(conn, gov)["status"] == "disqualified"
    assert conn.execute("SELECT status FROM messages WHERE lead_id=?", (gov,)).fetchone()[0] == "skipped"
    assert conn.execute("SELECT status FROM messages WHERE lead_id=?", (ok,)).fetchone()[0] == "approved"


def test_nothing_excluded_without_settings(conn, cfg):
    from salesagent import campaigns, db
    cid = campaigns.ensure_default(conn, cfg)
    gov = db.add_lead(conn, company="State of Wisconsin", email="vicki@dot.wi.gov", source="hiring", campaign_id=cid)
    db.set_status(conn, gov, "in_sequence", "test")
    assert leadrules.sweep(conn, cfg) == 0
