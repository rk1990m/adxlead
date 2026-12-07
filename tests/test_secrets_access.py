"""Secrets, access control, information disclosure and resource abuse (security pass 5)."""
import time

import requests
import responses

from salesagent import auditor, db, inbound, subscribe, verify
from salesagent.web import api
from salesagent.web import app as webapp
from test_api import Api, a, client  # noqa: F401  (fixtures)


def test_calendar_feed_link_never_uses_the_host_header(a, monkeypatch):  # noqa: F811
    monkeypatch.setenv("APP_URL", "https://dash.adxlead.test")
    with webapp.app.test_request_context("/api/v1/calendar/feed", base_url="http://evil.example"):
        assert api._cal_base() == "https://dash.adxlead.test"
    monkeypatch.delenv("APP_URL")
    monkeypatch.delenv("DASHBOARD_URL", raising=False)
    with webapp.app.test_request_context("/api/v1/calendar/feed", base_url="http://evil.example"):
        assert "evil" not in api._cal_base()


@responses.activate
def test_pay_link_reuses_a_recent_checkout_instead_of_burning_the_cap(a):  # noqa: F811
    c = webapp.conn()
    camp = a.post("/campaigns", {"name": "Shop", "pricing": "list", "price_list": [{"name": "Plan", "price": 20, "billing": "monthly"}],
                                 "payment": {"provider": "stripe", "stripe_secret": "sk_test_x"}}).get_json()["campaign"]
    lead = a.post("/leads", {"company": "Buyer", "website": "buyer.example", "email": "b@buyer.example", "campaign_id": camp["id"]}).get_json()["lead"]
    db.update_lead(c, lead["id"], status="interested")
    did = a.post("/deals", {"lead_id": lead["id"], "items": [{"id": "i1"}]}).get_json()["deal"]["id"]
    assert a.post(f"/deals/{did}/send", {"confirm": True}).status_code == 200
    token = c.execute("SELECT token FROM deals WHERE id=?", (did,)).fetchone()[0]
    responses.post("https://api.stripe.com/v1/checkout/sessions", json={"id": "cs_1", "url": "https://checkout.stripe.com/c/cs_1"})
    for _ in range(5):                                  # a mail scanner opening the link again and again
        r = a.c.get(f"/pay/{token}")
        assert r.status_code == 303 and r.headers["Location"] == "https://checkout.stripe.com/c/cs_1"
    assert len([x for x in responses.calls if x.request.url.endswith("/checkout/sessions")]) == 1
    from salesagent import deals
    meta = deals.get_deal(c, did)["payment_meta"]
    meta["stripe_open"]["at"] = time.time() - webapp.PAY_REUSE_SECONDS - 1     # older than 30 minutes: a fresh one
    deals.save_meta(c, did, meta)
    a.c.get(f"/pay/{token}")
    assert len([x for x in responses.calls if x.request.url.endswith("/checkout/sessions")]) == 2


def test_rate_limit_memory_is_pruned(monkeypatch):
    now = time.time()
    monkeypatch.setattr(inbound, "PRUNE_AT", 0)
    inbound._ip_hits.clear()
    inbound._ip_hits[("tok", "1.1.1.1")] = [now - 7200]
    conn = db.connect(":memory:")
    from salesagent import campaigns
    from test_api import seed  # noqa: F401
    campaigns.ensure_default(conn, {"offer": {}, "hunter": {"maps": {}}})
    src = inbound.source_for(conn, campaigns.default_id(conn))
    assert inbound.allowed(conn, src, "2.2.2.2", now)
    assert ("tok", "1.1.1.1") not in inbound._ip_hits and (src["token"], "2.2.2.2") in inbound._ip_hits
    monkeypatch.setattr(subscribe, "PRUNE_AT", 0)
    subscribe._ip_hits.clear()
    subscribe._ip_hits[(9, "1.1.1.1")] = [now - 7200]
    subscribe.allowed(conn, "2.2.2.2", now)
    assert (9, "1.1.1.1") not in subscribe._ip_hits and len(subscribe._ip_hits) == 1
    monkeypatch.setattr(inbound, "MX_CACHE_MAX", 2)
    inbound._mx_cache.clear()
    inbound._mx_cache.update({"a.example": True, "b.example": True})
    import dns.resolver
    monkeypatch.setattr(dns.resolver, "resolve", lambda *a, **k: ["mx"])
    inbound._takes_mail("c.example")
    assert len(inbound._mx_cache) == 1


def test_platform_api_keys_in_urls_never_reach_audit_facts_or_logs(monkeypatch, caplog):
    secret = "AIzaSECRETKEY1234567890abcdefghijklmn"
    monkeypatch.setenv("PAGESPEED_API_KEY", secret)
    monkeypatch.setenv("REOON_API_KEY", secret)

    def boom(url, params=None, **k):
        raise requests.ConnectionError(f"Max retries exceeded with url: /x?key={(params or {}).get('key')}")
    monkeypatch.setattr(auditor.net, "get", boom)
    assert auditor.pagespeed("https://acme.example/") is None          # no exception carrying the key upward
    assert verify.ask("a@acme.example", http_get=boom) == "unknown"
    assert secret not in caplog.text


def test_finished_jobs_are_forgotten_after_a_day(a):  # noqa: F811
    api._jobs["old"] = {"id": "old", "kind": "x", "status": "done", "account": 1, "started_at": "2020-01-01T00:00:00+00:00",
                        "finished_at": "2020-01-01T00:00:01+00:00"}
    with webapp.app.test_request_context():
        api.start_job("y", "new", lambda p: None)
    assert "old" not in api._jobs
