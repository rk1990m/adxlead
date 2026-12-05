"""Free website tools: DNS checker, blacklist checker, website audit. No real network in tests."""
import pytest

from salesagent import tools
from test_api import client  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    tools._hits.clear()
    tools._cache.clear()
    monkeypatch.setattr(tools, "_exists", lambda domain: True)


def test_clean_domain_accepts_urls_and_emails():
    assert tools.clean_domain("https://www.Acme.com/about?x=1") == "acme.com"
    assert tools.clean_domain("rohit@acme.co.in") == "acme.co.in"
    for bad in ["", "localhost", "not a domain", "http://10.0.0.1/"]:
        with pytest.raises(tools.ToolError):
            tools.clean_domain(bad)


def test_dns_check_public_summary_never_mentions_holding_a_mailbox(monkeypatch):
    from salesagent import deliverability
    monkeypatch.setattr(deliverability, "_txt", lambda name: [])
    r = tools.dns_check("acme.com")
    assert r["level"] == "bad" and "SPF" in r["summary"] and "DMARC" in r["summary"]
    assert "held" not in r["summary"] and "limited" not in r
    assert any(f["what"] == "DMARC" for f in r["fixes"])


def test_dns_check_uses_the_selector_the_person_gives(monkeypatch):
    from salesagent import deliverability
    seen = []

    def txt(name):
        seen.append(name)
        if name == "brevo._domainkey.acme.com":
            return ["v=DKIM1; p=abc"]
        return ["v=DMARC1; p=none"] if name.startswith("_dmarc") else (["v=spf1 ~all"] if "_domainkey" not in name else [])
    monkeypatch.setattr(deliverability, "_txt", txt)
    r = tools.dns_check("acme.com", "brevo")
    assert r["dkim"]["selector"] == "brevo" and r["level"] == "ok"
    with pytest.raises(tools.ToolError):
        tools.dns_check("acme.com", "bad selector!")


def fake_dns(records):
    def look(name, kind="A"):
        return records.get((name, kind), [])
    return look


def test_blacklist_finds_a_listing_and_skips_refused_lists():
    look = fake_dns({
        ("acme.com", "A"): ["93.184.216.34"],
        ("acme.com", "MX"): ["10 mx.acme.com."],
        ("mx.acme.com", "A"): ["93.184.216.35"],
        ("35.216.184.93.bl.spamcop.net", "A"): ["127.0.0.2"],
        ("34.216.184.93.dnsbl-1.uceprotect.net", "A"): ["127.255.255.254"],   # refused -> unknown, not listed
    })
    r = tools.blacklist_check("acme.com", a=look)
    assert r["level"] == "bad"
    listed = [c for c in r["checks"] if c["status"] == "listed"]
    assert len(listed) == 1 and listed[0]["list"] == "SpamCop" and listed[0]["target"] == "93.184.216.35"
    assert r["unknown"] == 1
    assert any(c["target"] == "acme.com" and c["list"] == "SURBL" for c in r["checks"])


def test_blacklist_clean_ip_and_private_ip_rejected():
    r = tools.blacklist_check("93.184.216.34", a=fake_dns({}))
    assert r["level"] == "ok" and all(c["status"] == "clean" for c in r["checks"])
    for bad in ["192.168.1.1", "127.0.0.1"]:
        with pytest.raises(tools.ToolError):
            tools.blacklist_check(bad, a=fake_dns({}))


class Page:
    def __init__(self, html, url="https://acme.com/", status=200):
        self.text, self.url, self.status_code = html, url, status


def test_website_audit_reports_passed_and_failed_checks():
    html = ('<html><head><title>Acme</title><meta name="viewport" content="width=device-width"></head>'
            '<body><h1>Hi</h1><form></form><a href="https://wa.me/1">wa</a></body></html>')
    r = tools.website_audit("acme.com", fetch=lambda url, timeout: Page(html))
    items = {i["code"]: i for g in r["groups"] for i in g["items"]}
    assert items["no_https"]["ok"] and items["no_title"]["ok"] and items["no_whatsapp"]["ok"]
    assert not items["no_meta_description"]["ok"] and not items["no_analytics"]["ok"]
    assert r["total"] == len(items) and 0 < r["passed"] < r["total"]


def test_website_audit_errors_are_plain():
    with pytest.raises(tools.ToolError, match="HTTP 500"):
        tools.website_audit("acme.com", fetch=lambda url, timeout: Page("", status=500))

    def boom(url, timeout):
        raise ConnectionError("x")
    with pytest.raises(tools.ToolError, match="couldn't open"):
        tools.website_audit("acme.com", fetch=boom)


def test_tool_endpoints_need_no_login_and_are_rate_limited(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tools, "website_audit", lambda q: {"url": q, "passed": 1, "total": 2, "groups": []})
    r = client.get("/api/v1/public/tools/audit?url=acme.com")
    assert r.status_code == 200 and r.get_json()["passed"] == 1
    r = client.get("/api/v1/public/tools/dns?domain=not%20a%20domain")
    assert r.status_code == 400 and "domain" in r.get_json()["message"]
    monkeypatch.setattr(tools, "LIMIT_PER_HOUR", 3)
    codes = [client.get(f"/api/v1/public/tools/audit?url=a{i}.com").status_code for i in range(3)]
    assert codes[-1] == 429


def test_tools_are_public_site_pages():
    from salesagent.web import app as webapp
    assert webapp._is_site_page("/tools") and webapp._is_site_page("/tools/dmarc-checker")
    assert webapp._is_site_page("/blog") and webapp._is_site_page("/blog/what-is-dmarc")


def test_missing_domain_or_dns_outage_is_never_reported_as_missing_records(monkeypatch):
    monkeypatch.setattr(tools, "_exists", lambda domain: False)
    with pytest.raises(tools.ToolError, match="doesn't seem to exist"):
        tools.dns_check("nope-acme.com")
    with pytest.raises(tools.ToolError, match="doesn't seem to exist"):
        tools.blacklist_check("nope-acme.com", a=fake_dns({}))
    monkeypatch.setattr(tools, "_exists", lambda domain: None)
    with pytest.raises(tools.ToolError, match="couldn't reach DNS"):
        tools.dns_check("acme.com")
    with pytest.raises(tools.ToolError, match="couldn't reach DNS"):
        tools.blacklist_check("acme.com", a=fake_dns({}))


def test_spam_check_flags_common_problems():
    r = tools.spam_check("RE: ACT NOW - 50% OFF!!!", "Dear sir, click here https://bit.ly/x for a guaranteed risk-free deal [First name]. Hurry!")
    titles = " | ".join(f["title"] for f in r["findings"])
    for t in ["capital", "Fake Re", "Link shortener", "Unfilled placeholder", "Generic greeting", "No way to opt out", "Price or percentage"]:
        assert t.lower() in titles.lower(), t
    assert r["level"] == "bad" and r["score"] < 55


def test_spam_check_clean_email_passes():
    body = ("Hi Priya, I saw Acme Dental is hiring a front-desk coordinator in Austin. We help clinics answer calls after hours "
            "so fewer patients are missed. Would a short call next week be useful? If not, reply 'no' and I won't write again.")
    r = tools.spam_check("Calls after hours at Acme Dental", body)
    assert r["findings"] == [] and r["level"] == "ok"
    with pytest.raises(tools.ToolError):
        tools.spam_check("hi", "short")


def test_spam_endpoint_needs_csrf_but_no_login(client):  # noqa: F811
    assert client.post("/api/v1/public/tools/spam", json={"subject": "x", "body": "y" * 40}).status_code in (400, 403)
    csrf = client.get("/api/v1/auth/me").get_json()["csrf"]
    r = client.post("/api/v1/public/tools/spam", json={"subject": "Hello", "body": "Hi Sam, quick question about your clinic website today."},
                    headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and "score" in r.get_json()


def test_pricing_page_copy_of_plans_matches_plans_py():
    """frontend/components/site/plans.generated.json is what the static pricing page renders before the API answers.
    Regenerate it when plans change: python -m salesagent.site_markdown --plans"""
    import json
    from pathlib import Path
    from salesagent import plans
    path = Path(__file__).resolve().parents[1] / "frontend" / "components" / "site" / "plans.generated.json"
    assert json.loads(path.read_text()) == json.loads(json.dumps({"plans": plans.public_list()}))
