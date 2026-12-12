"""Customer-owned lead data keys (Places, Firecrawl, Reoon, ZeroBounce), Firecrawl website reads, polite direct reads
(robots.txt + pacing) and per-account usage counts. All network calls are mocked."""
import time

import pytest
import requests

from salesagent import db, keyusage, net, sitefetch, verify
from salesagent import settings_store as ss
from salesagent.config import account_env, env, key_source
from salesagent.sources import maps


class Resp:
    def __init__(self, status=200, text="", data=None, url=""):
        self.status_code, self.text, self._data, self.url = status, text, data, url

    @property
    def ok(self):
        return self.status_code < 400

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


def scope(**keys):
    """A customer account's settings as config.account_env() gets them."""
    vals = {"__account__": "2", "__platform_keys__": keys.pop("platform", "1")}
    vals.update(keys)
    return vals


# ---------------------------------------------------------------- whose key
def test_own_key_first_then_platform_then_none(monkeypatch):
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "platform-key")
    assert env("GOOGLE_PLACES_API_KEY") == "platform-key" and key_source("GOOGLE_PLACES_API_KEY") == "platform"
    with account_env(scope(GOOGLE_PLACES_API_KEY="own-key")):
        assert env("GOOGLE_PLACES_API_KEY") == "own-key" and key_source("GOOGLE_PLACES_API_KEY") == "own"
    with account_env(scope()):
        assert env("GOOGLE_PLACES_API_KEY") == "platform-key" and key_source("GOOGLE_PLACES_API_KEY") == "platform"
    with account_env(scope(platform="0")):                 # Admin switch off: no platform key for customers
        assert env("GOOGLE_PLACES_API_KEY") == "" and key_source("GOOGLE_PLACES_API_KEY") is None


def test_platform_switch_is_read_from_the_platform_database(conn):
    assert ss.customers_use_platform_keys(conn) is True              # default on (today's behaviour)
    db.set_setting(conn, ss.PLATFORM_KEYS_SETTING, "0")
    assert ss.customers_use_platform_keys(conn) is False


def test_customers_can_save_lead_keys_but_never_ai_keys():
    from salesagent.config import ACCOUNT_ENV, ACCOUNT_OWN_KEYS
    assert {"GOOGLE_PLACES_API_KEY", "FIRECRAWL_API_KEY", "REOON_API_KEY", "ZEROBOUNCE_API_KEY"} <= ACCOUNT_OWN_KEYS
    assert "ANTHROPIC_API_KEY" not in ACCOUNT_OWN_KEYS | ACCOUNT_ENV
    groups = {f[0]: (f[3], f[4]) for f in ss.ENV_FIELDS}
    for name in ACCOUNT_OWN_KEYS:
        assert groups[name] == (True, ss.LEAD_KEYS)                 # secret (encrypted, masked) and in its own group


# ---------------------------------------------------------------- searches and address checks
def test_customer_with_own_places_key_searches_google_first(monkeypatch):
    monkeypatch.setattr(maps.gmaps_scraper, "available", lambda c: True)
    assert maps.pick_engine({"engine": "auto"}) == "scraper"
    with account_env(scope(GOOGLE_PLACES_API_KEY="own-key")):
        assert maps.pick_engine({"engine": "auto"}) == "google_places"
        assert maps.pick_engine({"engine": "osm"}) == "osm"          # a campaign that chose OSM keeps it


def test_places_search_uses_the_own_key_and_counts_it(monkeypatch, conn):
    seen = {}

    def fake(key, niche, city, limit):
        seen["key"] = key
        return Resp(200, data={"places": [{"displayName": {"text": "Acme"}, "websiteUri": "https://acme.example"}]})
    monkeypatch.setattr(maps, "_places_post", fake)
    monkeypatch.setattr(db, "account_id_of", lambda c: 2)
    with account_env(scope(GOOGLE_PLACES_API_KEY="own-key")):
        out = maps.search_google("dentists", "Pune", 5)
    assert seen["key"] == "own-key" and out[0]["company"] == "Acme"
    keyusage.flush(conn)
    assert keyusage.summary(conn)["services"]["places"]["own"] == 1


def test_address_check_prefers_the_customers_own_checker(monkeypatch):
    monkeypatch.setenv("REOON_API_KEY", "platform-reoon")
    calls = []

    def get(url, params=None, timeout=None):
        calls.append((url, dict(params)))
        return Resp(200, data={"status": "valid"})
    with account_env(scope(ZEROBOUNCE_API_KEY="own-zb")):
        assert verify.provider() == "zerobounce"                     # own key beats the platform's Reoon
        assert verify.ask("a@b.example", http_get=get) == "valid"
    assert calls[0][0] == verify.ZEROBOUNCE and calls[0][1]["api_key"] == "own-zb"
    with account_env(scope(platform="0")):
        assert verify.provider() is None                             # switch off and no own key: no check


# ---------------------------------------------------------------- Firecrawl
def test_firecrawl_reads_the_page_and_the_site_is_never_contacted(monkeypatch):
    posted = []

    def post(url, headers=None, json=None, timeout=None):
        posted.append((url, headers, json))
        return Resp(200, data={"success": True, "data": {"rawHtml": "<html>hello</html>",
                                                          "metadata": {"statusCode": 200, "url": "https://acme.example/"}}})
    monkeypatch.setattr(net, "post", post)
    monkeypatch.setattr(net, "fetch_page", lambda *a, **k: pytest.fail("the website must not be read directly"))
    with account_env(scope(FIRECRAWL_API_KEY="fc-own")):
        page = sitefetch.fetch("acme.example")
    assert page.via == "firecrawl" and page.text == "<html>hello</html>" and page.status_code == 200
    url, headers, body = posted[0]
    assert url == sitefetch.FIRECRAWL and headers["Authorization"] == "Bearer fc-own"
    assert body["url"] in ("http://acme.example", "https://acme.example")
    assert ("firecrawl" in {k[2] for k in keyusage._pending}) and ("own" in {k[3] for k in keyusage._pending})


def test_refused_firecrawl_key_rests_and_falls_back_to_a_polite_read(monkeypatch):
    posts, direct = [], []
    monkeypatch.setattr(net, "post", lambda *a, **k: posts.append(1) or Resp(402, data={"success": False}))

    def fetch_page(url, **kw):
        direct.append(url)
        return Resp(404 if url.endswith("/robots.txt") else 200, text="<html>direct</html>", url=url)
    monkeypatch.setattr(net, "fetch_page", fetch_page)
    with account_env(scope(FIRECRAWL_API_KEY="fc-empty")):
        a = sitefetch.fetch("https://acme.example/")
        b = sitefetch.fetch("https://acme.example/contact")
    assert a.via == b.via == "direct" and a.text == "<html>direct</html>"
    assert len(posts) == 1                                           # the refused key isn't tried again for an hour
    assert direct[0] == "https://acme.example/robots.txt"


def test_internal_addresses_are_never_sent_to_firecrawl(monkeypatch):
    monkeypatch.setattr(net, "resolve", lambda host: {"10.0.0.5"})
    monkeypatch.setattr(net, "post", lambda *a, **k: pytest.fail("never sent"))
    with account_env(scope(FIRECRAWL_API_KEY="fc-own")), pytest.raises(net.BlockedURL):
        sitefetch.fetch("http://intranet.example/")


# ---------------------------------------------------------------- polite direct reads
def _site(monkeypatch, robots_status=200, robots="", log=None):
    log = log if log is not None else []

    def fetch_page(url, **kw):
        log.append(url)
        if url.endswith("/robots.txt"):
            return Resp(robots_status, text=robots, url=url)
        return Resp(200, text="<html>ok</html>", url=url)
    monkeypatch.setattr(net, "fetch_page", fetch_page)
    return log


def test_robots_disallow_is_followed(monkeypatch):
    log = _site(monkeypatch, robots="User-agent: AdxLeadAuditor\nDisallow: /private\n")
    assert sitefetch.fetch("https://shop.example/").text == "<html>ok</html>"
    with pytest.raises(sitefetch.RobotsDisallowed):
        sitefetch.fetch("https://shop.example/private/team")
    assert "https://shop.example/private/team" not in log
    assert log.count("https://shop.example/robots.txt") == 1        # cached


def test_robots_for_everyone_applies_to_us_too(monkeypatch):
    _site(monkeypatch, robots="User-agent: *\nDisallow: /\n")
    with pytest.raises(sitefetch.RobotsDisallowed):
        sitefetch.fetch("https://closed.example/")


def test_robots_4xx_means_allowed_and_5xx_means_stay_away(monkeypatch):
    _site(monkeypatch, robots_status=404)
    assert sitefetch.fetch("https://open.example/").ok
    sitefetch.reset()
    _site(monkeypatch, robots_status=503)
    with pytest.raises(sitefetch.RobotsDisallowed):
        sitefetch.fetch("https://down.example/")


def test_requests_to_one_site_are_spaced(monkeypatch):
    monkeypatch.setattr(sitefetch, "GAP_SECONDS", 0.2)
    monkeypatch.setattr(sitefetch, "MAX_DELAY", 1)
    _site(monkeypatch, robots_status=404)
    t0 = time.monotonic()
    sitefetch.fetch("https://slow.example/")
    sitefetch.fetch("https://slow.example/about")
    assert time.monotonic() - t0 >= 0.39                             # robots, home, about: two gaps


def test_auditor_records_a_robots_refusal_without_blaming_the_site(monkeypatch):
    from salesagent import auditor
    _site(monkeypatch, robots="User-agent: *\nDisallow: /\n")
    issues, facts, emails = auditor.fetch_site("https://private.example")
    assert facts.get("robots_disallowed") is True and emails == []
    assert not any("down" in str(i).lower() or "slow" in str(i).lower() for i in issues)


# ---------------------------------------------------------------- usage counts
def test_usage_counts_are_per_account_and_flush_only_their_own(conn, monkeypatch):
    with account_env(scope()):                                        # account 2
        keyusage.record("places", "platform")
        keyusage.record("places", "platform", failed=True)
    keyusage.record("direct", "server")                              # owner (account 1)
    keyusage.flush(conn)                                             # conn is the owner's database
    s = keyusage.summary(conn)["services"]
    assert s["direct"]["server"] == 1 and s["places"]["platform"] == 0
    assert any(k[0] == 2 for k in keyusage._pending)                 # account 2's counts wait for its own database
