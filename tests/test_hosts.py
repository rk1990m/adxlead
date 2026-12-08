"""adxlead.com = the website, app.adxlead.com = the app, once the owner's app address points at an app. host."""
from test_api import client  # noqa: F401  (fixture)


def go(client, url, **kw):  # noqa: F811
    host, _, path = url.partition("/")
    return client.get("/" + path, base_url=f"https://{host}", **kw)


def test_one_host_until_set(client, monkeypatch):  # noqa: F811
    monkeypatch.delenv("APP_URL", raising=False)
    monkeypatch.delenv("DASHBOARD_URL", raising=False)
    assert go(client, "adxlead.com/login").status_code != 301


def test_site_and_app_split(client, monkeypatch):  # noqa: F811
    monkeypatch.delenv("APP_URL", raising=False)
    monkeypatch.setenv("DASHBOARD_URL", "https://app.adxlead.com")
    r = go(client, "adxlead.com/today?x=1")
    assert r.status_code == 301 and r.headers["Location"] == "https://app.adxlead.com/today?x=1"
    assert go(client, "www.adxlead.com/login").headers["Location"] == "https://adxlead.com/login"  # www -> bare domain first
    for shared in ("adxlead.com/api/v1/public/plans", "adxlead.com/privacy", "adxlead.com/api/v1/auth/me"):
        assert go(client, shared).status_code != 301, shared
    assert go(client, "adxlead.com/pricing").status_code != 301                       # website pages stay
    r = client.post("/api/v1/leads", base_url="https://adxlead.com", json={})
    assert r.status_code == 308                                                         # writes keep their method
    assert go(client, "app.adxlead.com/pricing").headers["Location"] == "https://adxlead.com/pricing"
    assert go(client, "app.adxlead.com/").headers["Location"].endswith("/today")
    assert go(client, "app.adxlead.com/today").status_code != 301
    assert go(client, "app.adxlead.com/api/v1/public/plans").status_code == 200
    assert go(client, "link.zara.example/privacy").status_code != 301                  # link domains untouched


def test_only_an_app_host_turns_it_on(client, monkeypatch):  # noqa: F811
    monkeypatch.delenv("APP_URL", raising=False)
    monkeypatch.setenv("DASHBOARD_URL", "https://adxlead.com")
    assert go(client, "adxlead.com/today").status_code != 301


def test_www_moves_to_the_bare_domain(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DASHBOARD_URL", "https://app.adxlead.com")
    r = go(client, "www.adxlead.com/pricing?a=1")
    assert r.status_code == 301 and r.headers["Location"] == "https://adxlead.com/pricing?a=1"
    r = client.post("/webhooks/stripe/1", base_url="https://www.adxlead.com")
    assert r.status_code == 308 and r.headers["Location"] == "https://adxlead.com/webhooks/stripe/1"


def test_new_marketing_pages_are_website_pages():
    from salesagent.web.app import _is_site_page
    for p in ("/outbound-sales-agent", "/inbound-sales-agent", "/proposal-and-payments", "/compare", "/compare/adxlead-vs-11x",
              "/tools/sales-roi-calculator", "/outbound-sales-agent.html"):
        assert _is_site_page(p), p
    assert not _is_site_page("/compare-campaigns") and not _is_site_page("/today")
