import responses

from salesagent import auditor, db

OLD_SITE = """<html><head><title></title>
<script src="/js/jquery-1.8.3.min.js"></script></head>
<body><p>Call us. Email: office@oldplumbing.com or info [at] oldplumbing [dot] com</p>
<a href="/contact-us">Contact</a>
<img src="a.png"><img src="b.png"><img src="c.png">
<footer>© 2016 Old Plumbing</footer></body></html>"""

GOOD_SITE = """<html><head><title>Modern Co</title>
<meta name="viewport" content="width=device-width"><meta name="description" content="We do things">
</head><body><h1>Modern</h1><form></form><footer>© 2026</footer>
<a href="mailto:hello@modern.co">mail</a></body></html>"""


def codes(issues):
    return {i["code"] for i in issues}


def test_analyse_old_site_finds_problems():
    issues, facts, _ = auditor.analyse_html(OLD_SITE, "http://oldplumbing.com/", 4.2, 3.0)
    assert {"no_https", "not_mobile", "slow", "no_title", "no_meta_description", "no_h1",
            "outdated_copyright", "old_jquery", "no_contact_form", "images_no_alt"} <= codes(issues)
    assert facts["copyright_year"] == 2016


def test_analyse_good_site_is_clean():
    issues, _, _ = auditor.analyse_html(GOOD_SITE, "https://modern.co/", 0.8, 3.0)
    assert [i for i in issues if i["code"] in auditor.CHECKS["website"]] == []


def test_automation_checks_and_campaign_filter():
    html = '<html><head><meta name="viewport" content="x"><title>T</title></head><body><h1>x</h1>' \
           '<script src="https://embed.tawk.to/abc"></script><a href="https://wa.me/123">wa</a></body></html>'
    issues, facts, _ = auditor.analyse_html(html, "https://a.co/", 0.5, 3.0)
    codes = {i["code"] for i in issues}
    assert facts["has_chat"] and facts["has_whatsapp"] and "no_chat" not in codes and "no_online_booking" in codes
    assert auditor.campaign_checks({"auditor": {"checks": ["no_chat", "bogus"]}}) == {"no_chat"}
    assert auditor.campaign_checks({}) == set(auditor.CHECKS["website"])


def test_email_extraction_and_ranking():
    found = auditor.extract_emails(OLD_SITE)
    cleaned = auditor.clean_emails(found + ["logo@2x.png", "someone@gmail.com"], "oldplumbing.com")
    assert cleaned[0] in ("office@oldplumbing.com", "info@oldplumbing.com")
    assert "info@oldplumbing.com" in cleaned
    assert cleaned[-1] == "someone@gmail.com"
    assert not any("png" in e for e in cleaned)


@responses.activate
def test_audit_lead_saves_score_and_email(conn, cfg):
    responses.get("http://oldplumbing.com/", body=OLD_SITE)
    responses.get("http://oldplumbing.com/contact-us", body="<p>sales@oldplumbing.com</p>")
    lid = db.add_lead(conn, source="maps", company="Old Plumbing", website="http://oldplumbing.com/",
                      domain="oldplumbing.com")
    lead = conn.execute("SELECT * FROM leads WHERE id=?", (lid,)).fetchone()
    score = auditor.audit_lead(conn, lead, cfg)
    row = conn.execute("SELECT * FROM leads WHERE id=?", (lid,)).fetchone()
    assert row["status"] == "audited" and row["score"] == score and score >= 60
    assert row["email"].endswith("@oldplumbing.com")
    assert "sales@oldplumbing.com" in db.latest_audit(conn, lid)["facts"]["emails_found"]


@responses.activate
def test_audit_handles_broken_site(conn, cfg):
    responses.get("http://down.com/", status=500)
    lid = db.add_lead(conn, source="maps", company="Down", website="http://down.com/", domain="down.com")
    auditor.audit_lead(conn, conn.execute("SELECT * FROM leads WHERE id=?", (lid,)).fetchone(), cfg)
    assert codes(db.latest_audit(conn, lid)["issues"]) == {"unreachable"}


@responses.activate
def test_guess_website_for_job_leads(conn, cfg):
    responses.get("https://nimbuslabs.com", body="<title>Nimbus Labs - cloud</title>")
    lid = db.add_lead(conn, source="funding", company="Nimbus Labs")
    auditor.audit_lead(conn, conn.execute("SELECT * FROM leads WHERE id=?", (lid,)).fetchone(), cfg)
    row = conn.execute("SELECT * FROM leads WHERE id=?", (lid,)).fetchone()
    assert row["domain"] == "nimbuslabs.com"
    assert db.latest_audit(conn, lid)["facts"]["website_guessed"] is True


def test_funding_lead_scores_higher_than_clean_local_business():
    assert auditor.score_lead("funding", []) > auditor.score_lead("maps", [])
