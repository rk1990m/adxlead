import json

import responses

from salesagent import hunter
from salesagent.sources import agency_reviews, funding, hiring, maps


@responses.activate
def test_osm_search_returns_businesses_with_websites(cfg, no_sleep):
    responses.get(maps.NOMINATIM_URL, json=[{"boundingbox": ["30.1", "30.5", "-97.9", "-97.5"]}])
    responses.post(maps.OVERPASS_URL, json={"elements": [
        {"tags": {"name": "Smile Dental", "website": "smiledental.com", "phone": "+1 512"}},
        {"tags": {"website": "noname.com"}},
    ]})
    rows = maps.search_osm("dentist", "Austin, TX", 20)
    assert rows == [{"company": "Smile Dental", "website": "smiledental.com", "phone": "+1 512",
                     "email": None, "signal": "dentist in Austin, TX (OpenStreetMap)"}]
    from urllib.parse import unquote_plus
    assert '["amenity"="dentist"]' in unquote_plus(responses.calls[1].request.body)


@responses.activate
def test_google_places_used_when_key_set(cfg, monkeypatch):
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "k")
    responses.post(maps.PLACES_URL, json={"places": [
        {"displayName": {"text": "Brisbane Law"}, "websiteUri": "https://brislaw.com.au", "rating": 4.1}]})
    cfg["hunter"]["maps"].update(niches=["law firm"], cities=["Brisbane, Australia"], engine="google_places")
    rows = list(maps.hunt(cfg))
    assert rows[0]["company"] == "Brisbane Law"
    assert rows[0]["country"] == "AU"
    assert responses.calls[0].request.headers["X-Goog-Api-Key"] == "k"


def test_guess_country():
    assert maps.guess_country("Austin, TX") == "US"
    assert maps.guess_country("Manchester, UK") == "GB"
    assert maps.guess_country("Brisbane, Australia") == "AU"


def test_parse_hn_comment():
    p = hiring.parse_hn_comment("Acme Robotics | Senior Backend Engineer | Remote (US) | "
                                "<a href=\"https://acme.io/jobs\">https://acme.io/jobs</a>")
    assert p["company"] == "Acme Robotics"
    assert p["website"] == "https://acme.io/jobs"
    assert hiring.parse_hn_comment("just a random comment") is None


@responses.activate
def test_hiring_filters_keywords_and_dedupes(cfg):
    responses.get(hiring.HN_SEARCH, json={"hits": []})
    responses.get(hiring.REMOTIVE_URL, json={"jobs": [
        {"company_name": "Shopco", "title": "Shopify Developer", "url": "u1"},
        {"company_name": "Shopco", "title": "Frontend Developer", "url": "u2"},
        {"company_name": "Salesy", "title": "Account Executive", "url": "u3"},
    ]})
    responses.get(hiring.REMOTEOK_URL, json=[{"legal": "x"}, {"company": "Okco", "position": "Backend Engineer"}])
    rows = list(hiring.hunt(cfg))
    assert [r["company"] for r in rows] == ["Shopco", "Okco"]
    assert all(r["source"] == "hiring" for r in rows)


def test_funding_title_parsing():
    assert funding.parse_title("Acme raises $12M Series A to fix invoices") == ("Acme", "$12M")
    assert funding.parse_title("Fintech startup Paylo lands £3 million seed round") == ("Paylo", "£3 million")
    assert funding.parse_title("Why seed rounds are getting bigger") is None
    assert funding.parse_title("Acme raises the bar for robots") is None  # no amount


@responses.activate
def test_funding_feed(cfg):
    feed = """<rss><channel>
      <item><title>Nimbus raises $8M to build cloud tools</title><link>https://tc.com/a</link></item>
      <item><title>Opinion: the state of VC</title><link>https://tc.com/b</link></item>
    </channel></rss>"""
    cfg["hunter"]["funding"]["feeds"] = ["https://feed.test/rss"]
    responses.get("https://feed.test/rss", body=feed)
    rows = list(funding.hunt(cfg))
    assert len(rows) == 1 and rows[0]["company"] == "Nimbus"
    assert rows[0]["signal_url"] == "https://tc.com/a"


def test_agency_csv_imports_only_low_ratings(tmp_path, cfg):
    (tmp_path / "clutch.csv").write_text(
        "Client,Website,Rating,Review,Agency\n"
        "Bad Exp Ltd,badexp.co.uk,2,Missed every deadline,WebAgencyX\n"
        "Happy Co,happy.com,5,Great,WebAgencyX\n", encoding="utf-8")
    cfg["hunter"]["agency_reviews"]["csv_folder"] = str(tmp_path)
    rows = list(agency_reviews.hunt(cfg))
    assert [r["company"] for r in rows] == ["Bad Exp Ltd"]
    assert "Missed every deadline" in rows[0]["signal"]
    assert (tmp_path / "imported" / "clutch.csv").exists()


def test_hunter_dedupes_and_drops_platform_sites(conn, cfg, monkeypatch):
    fake = lambda _cfg: iter([
        {"source": "maps", "company": "A", "website": "www.a.com"},
        {"source": "maps", "company": "A again", "website": "https://a.com/home"},
        {"source": "maps", "company": "FB Only", "website": "https://facebook.com/fbonly"},
    ])
    monkeypatch.setattr(hunter, "SOURCES", {"maps": fake})
    assert hunter.run(conn, cfg) == 2
    rows = {r["company"]: dict(r) for r in conn.execute("SELECT * FROM leads")}
    assert rows["A"]["domain"] == "a.com"
    assert rows["FB Only"]["website"] is None
