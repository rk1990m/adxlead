"""Each campaign (business) can have its own link domain for the links in its emails."""
import json

import pytest

from salesagent import campaigns, db, deals, guard, links, optout, writer
from salesagent.config import account_env
from salesagent.web import api as webapi
from test_api import Api, client, seed  # noqa: F401  (fixture)


def second_business(conn, cfg, link="https://link.second.example"):
    campaigns.ensure_default(conn, cfg)
    settings = {"offer": {"website": "https://second.example"}, "sending": {"link_domain": link}}
    cid = conn.execute("INSERT INTO campaigns (name, status, is_default, pricing, settings, created_at, updated_at) "
                       "VALUES ('Second', 'active', 0, 'none', ?, ?, ?)", (json.dumps(settings), db.now(), db.now())).lastrowid
    conn.commit()
    return cid


def test_clean_accepts_own_domains_only():
    assert links.clean("link.shop.example") == "https://link.shop.example"
    assert links.clean("https://Link.Shop.example/") == "https://link.shop.example"
    assert links.clean("") == ""
    for bad in ("http://link.shop.example", "https://link.shop.example/x", "https://adxlead.com", "https://go.adxlead.com",
                "https://link.shop.example:8443", "javascript:alert(1)", "https://user@link.shop.example", "not a domain"):
        with pytest.raises(ValueError):
            links.clean(bad)


def test_campaign_links_use_its_own_domain_and_others_the_account_address(conn, cfg, monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://link.first.example")
    cid = second_business(conn, cfg)
    other = seed(conn, company="Second Lead", domain="lead2.example", email="a@lead2.example", campaign_id=cid)
    first = seed(conn, company="First Lead", domain="lead1.example", email="a@lead1.example")
    lead2, lead1 = db.get_lead(conn, other), db.get_lead(conn, first)

    c2 = campaigns.for_lead(conn, cfg, lead2)
    assert c2["link_base"] == "https://link.second.example"
    assert writer.audit_url(lead2).startswith("https://link.second.example/audit/")      # deep code: the current campaign
    assert optout.url(lead2, c2).startswith("https://link.second.example/u/")
    assert deals.proposal_url({"token": "t"}, c2) == "https://link.second.example/proposal/t"
    assert not guard.problems("See https://link.second.example/audit/x", c2["offer"])     # its own link is allowed

    c1 = campaigns.for_lead(conn, cfg, lead1)
    assert writer.audit_url(lead1).startswith("https://link.first.example/audit/")
    assert optout.url(lead1, c1).startswith("https://link.first.example/u/")
    assert optout.url(lead2, {}).startswith("https://link.first.example/u/")            # newsletters: the account's
    assert links.all_bases(conn) == ["https://link.first.example", "https://link.second.example"]


def test_current_campaign_never_leaks_into_another_account(conn, cfg, monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://link.owner.example")
    cid = second_business(conn, cfg)
    lead = db.get_lead(conn, seed(conn, campaign_id=cid))
    campaigns.for_lead(conn, cfg, lead)
    assert links.base() == "https://link.second.example"
    with account_env({"PUBLIC_BASE_URL": "https://link.customer.example"}):
        assert links.base() == "https://link.customer.example"     # the owner's campaign domain is never used here


def test_saving_a_campaign_link_domain_and_checking_its_dns(client, monkeypatch):  # noqa: F811
    a = Api(client)
    from salesagent.web import app as webapp
    cid = campaigns.ensure_default(webapp.conn(), webapp.cfg())
    r = a.patch(f"/campaigns/{cid}", {"settings": {"sending": {"link_domain": "https://adxlead.com"}}})
    assert r.status_code == 400
    r = a.patch(f"/campaigns/{cid}", {"settings": {"offer": {"website": "https://shop.example"},
                                                    "sending": {"link_domain": "link.shop.example"}}})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["campaign"]["settings"]["sending"]["link_domain"] == "https://link.shop.example"

    monkeypatch.setenv("SERVER_PUBLIC_IP", "93.184.216.34")
    monkeypatch.setattr(webapi, "_ips", lambda host: ["93.184.216.34"] if host == "link.shop.example" else [])
    monkeypatch.setattr(webapi, "_link_https_ok", lambda host: False)
    told = []
    monkeypatch.setattr(webapi.notify, "owner", lambda subject, body, *a_, **k: told.append((subject, body)))
    d = a.get(f"/settings/link-dns?campaign={cid}").get_json()
    assert d["host"] == "link.shop.example" and d["points"] is True and d["https"] is False
    assert len(told) == 1 and "deploy/add-link-domain.sh link.shop.example" in told[0][1]
    a.get(f"/settings/link-dns?campaign={cid}")
    assert len(told) == 1                                     # once a day per domain
    assert a.get("/settings/link-dns?host=https://adxlead.com").status_code == 400
