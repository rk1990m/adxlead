import json
import subprocess

import pytest

from salesagent import auditor, db
from salesagent.sources import gmaps_scraper, jobboards, maps

GOSOM_LINES = [
    {"input_id": "0", "title": "Smile Dental", "web_site": "https://smiledental.com", "phone": "+1 512",
     "emails": ["hello@smiledental.com"], "category": "Dentist", "review_rating": 4.2, "review_count": 31,
     "address": "1 Main St, Austin", "link": "https://maps.google.com/?cid=1"},
    {"input_id": "1", "title": "No Site Plumbing", "web_site": "", "emails": [], "category": "Plumber"},
    {"input_id": "1", "title": ""},
]


def fake_runner(lines):
    def run(cmd, **kw):
        if cmd[:3] == ["docker", "network", "inspect"]:      # the isolated scraper network exists
            return subprocess.CompletedProcess(cmd, 0)
        out = cmd[cmd.index("-results") + 1]
        if out.startswith("/work/"):  # docker path -> host path
            host = [a for a in cmd if a.endswith(":/work")][0].rsplit(":", 1)[0]
            out = host + "/" + out.split("/work/")[1]
        with open(out, "w") as f:
            f.write("\n".join(json.dumps(x) for x in lines) + "\nnot json\n")
        return subprocess.CompletedProcess(cmd, 0)
    return run


def test_gmaps_scraper_maps_results_to_searches():
    searches = [("dentist", "Austin, TX"), ("plumber", "Austin, TX")]
    rows = list(gmaps_scraper.scrape(searches, {"emails": True}, runner=fake_runner(GOSOM_LINES)))
    assert [r["company"] for r in rows] == ["Smile Dental", "No Site Plumbing"]
    assert rows[0]["email"] == "hello@smiledental.com" and rows[0]["niche"] == "dentist"
    assert rows[1]["niche"] == "plumber" and rows[1]["website"] is None
    assert "4.2" in rows[0]["signal"]


def test_gmaps_command_docker_and_binary(tmp_path):
    q, r = tmp_path / "q.txt", tmp_path / "r.jsonl"
    cmd = gmaps_scraper.build_command({"emails": True}, q, r)
    assert cmd[:3] == ["docker", "run", "--rm"] and "-email" in cmd and "-json" in cmd
    assert f"{tmp_path}:/work" in cmd
    cmd = gmaps_scraper.build_command({"binary": "/opt/gm", "emails": False}, q, r)
    assert cmd[0] == "/opt/gm" and "-email" not in cmd


def test_engine_choice(monkeypatch):
    monkeypatch.setattr(gmaps_scraper, "available", lambda c: True)
    assert maps.pick_engine({"engine": "auto"}) == "scraper"
    monkeypatch.setattr(gmaps_scraper, "available", lambda c: False)
    assert maps.pick_engine({"engine": "auto"}) == "osm"
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "k")
    assert maps.pick_engine({"engine": "auto"}) == "google_places"
    assert maps.pick_engine({"engine": "osm"}) == "osm"


def test_maps_hunt_with_scraper(cfg, monkeypatch):
    monkeypatch.setattr(gmaps_scraper, "available", lambda c: True)
    monkeypatch.setattr(gmaps_scraper.subprocess, "run", fake_runner(GOSOM_LINES))
    cfg["hunter"]["maps"].update(niches=["dentist", "plumber"], cities=["Austin, TX"])
    rows = list(maps.hunt(cfg))
    assert {r["source"] for r in rows} == {"maps"} and rows[0]["country"] == "US"


def fake_jobs(**kw):
    nan = float("nan")
    return [
        {"site": "linkedin", "company": "Acme Health", "title": "React Developer", "location": "Austin, TX",
         "company_url": "https://www.linkedin.com/company/acme", "company_url_direct": nan,
         "job_url": "https://linkedin.com/jobs/view/1", "emails": nan},
        {"site": "indeed", "company": "Shoply", "title": "Shopify Developer", "location": "Remote",
         "company_url": "https://www.indeed.com/cmp/shoply", "company_url_direct": "https://shoply.com",
         "job_url": "https://indeed.com/viewjob?jk=2", "emails": "jobs@shoply.com, hr@shoply.com"},
        {"site": "indeed", "company": "Robert Half", "title": "Developer"},
        {"site": "glassdoor", "company": "Acme Health", "title": "Duplicate"},
    ]


def test_jobboards_source(cfg):
    calls = []
    cfg["hunter"]["job_boards"].update(search_terms=["react developer"], countries=["US", "GB"], pause_seconds=0)
    rows = list(jobboards.hunt(cfg, scrape=lambda **kw: calls.append(kw) or fake_jobs()))
    assert [r["company"] for r in rows] == ["Acme Health", "Shoply"]
    acme, shoply = rows
    assert acme["website"] is None and "React Developer" in acme["signal"] and acme["source"] == "hiring"
    assert shoply["website"] == "https://shoply.com" and shoply["email"] == "jobs@shoply.com"
    assert "zip_recruiter" in calls[0]["site_name"] and "zip_recruiter" not in calls[1]["site_name"]
    assert calls[1]["country_indeed"] == "UK"


def test_recruiter_filter():
    assert jobboards.is_recruiter("TEKsystems")
    assert jobboards.is_recruiter("Bright Staffing LLC")
    assert jobboards.is_recruiter("Foo Inc", extra=["foo"])
    assert not jobboards.is_recruiter("Acme Health")


def test_cloudflare_email_decoding():
    # "info@acme.com" encoded with key 0x42
    key = 0x42
    enc = f"{key:02x}" + "".join(f"{ord(c) ^ key:02x}" for c in "info@acme.com")
    html = f'<a href="/cdn-cgi/l/email-protection#{enc}">x</a><span data-cfemail="{enc}"></span>'
    assert auditor.decode_cfemail(enc) == "info@acme.com"
    assert auditor.extract_emails(html).count("info@acme.com") == 2


def test_mx_check_drops_dead_domains(conn, cfg, monkeypatch):
    import responses
    monkeypatch.setattr(auditor, "has_mx", lambda d: d != "old.shop.com")
    with responses.RequestsMock() as rsps:
        rsps.get("https://shop.com/", body='<html><title>x</title><a href="mailto:a@old.shop.com">a</a>'
                                            '<a href="mailto:b@shop.com">b</a></html>')
        lid = db.add_lead(conn, source="maps", company="Shop", website="https://shop.com/", domain="shop.com")
        auditor.audit_lead(conn, conn.execute("SELECT * FROM leads WHERE id=?", (lid,)).fetchone(), cfg)
    row = conn.execute("SELECT email FROM leads WHERE id=?", (lid,)).fetchone()
    assert row["email"] == "b@shop.com"
    assert db.latest_audit(conn, lid)["facts"]["emails_rejected_no_mx"] == ["a@old.shop.com"]


def test_gmaps_scraper_runs_on_its_own_network_and_keywords_stay_one_line(tmp_path, monkeypatch):
    q, r = tmp_path / "q.txt", tmp_path / "r.jsonl"
    cmd = gmaps_scraper.build_command({"emails": True}, q, r)
    assert cmd[cmd.index("--network") + 1] == "adx-scraper"
    with pytest.raises(RuntimeError):                       # network missing: fails closed, the Hunter falls back
        gmaps_scraper.build_command({"emails": True, "_network_ready": False}, q, r)
    assert "--network" not in gmaps_scraper.build_command({"emails": True, "network": ""}, q, r)   # explicit opt-out
    assert gmaps_scraper._one_line("dentist\nevil query #!#7") == "dentist evil query 7"
    gmaps_scraper._net_ok.clear()
    seen = []

    def runner(cmd, **kw):
        seen.append(cmd)
        if cmd[:3] == ["docker", "network", "inspect"]:
            return subprocess.CompletedProcess(cmd, 1)             # network missing on this machine
        return subprocess.CompletedProcess(cmd, 0)
    with pytest.raises(RuntimeError):
        list(gmaps_scraper.scrape([("dentist\nplumber", "Austin")], {"emails": True}, runner=runner))
    assert not any(c[:2] == ["docker", "run"] for c in seen)         # never started without its isolated network
    gmaps_scraper._net_ok.clear()
