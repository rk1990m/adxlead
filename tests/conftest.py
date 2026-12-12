import copy
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

for k in ("ANTHROPIC_API_KEY", "GOOGLE_PLACES_API_KEY", "PAGESPEED_API_KEY"):
    os.environ[k] = ""
from cryptography.fernet import Fernet  # noqa: E402
os.environ["ADXLEAD_MASTER_KEY"] = Fernet.generate_key().decode()

from salesagent import db  # noqa: E402
from salesagent.config import load_config  # noqa: E402

BASE_CFG = load_config(Path(__file__).resolve().parent.parent / "config.example.yaml")
# The shipped config has no sample targets (each campaign sets its own); tests use these.
BASE_CFG["hunter"]["maps"].update(niches=["dentist", "law firm"], cities=["Austin, TX"])
BASE_CFG["hunter"]["job_boards"]["search_terms"] = ["react developer", "shopify developer"]


@pytest.fixture
def cfg():
    c = copy.deepcopy(BASE_CFG)
    c.setdefault("sending", {})["gap_minutes"] = 0     # most tests send several emails in one pass; pacing has its own tests
    return c


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    yield c
    c.close()


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda *_: None)


@pytest.fixture(autouse=True)
def fake_mx(monkeypatch):
    """No real DNS in tests: every domain has MX unless a test says otherwise."""
    from salesagent import auditor
    auditor._mx_cache.clear()
    monkeypatch.setattr(auditor, "has_mx", lambda domain: True)
    from salesagent import inbound
    monkeypatch.setattr(inbound, "mail_check", lambda domain: True)


@pytest.fixture(autouse=True)
def fake_txt(monkeypatch):
    """No real DNS: every domain has SPF, DMARC and a Google DKIM record unless a test says otherwise."""
    from salesagent import deliverability

    def txt(name):
        if name.startswith("_dmarc."):
            return ["v=DMARC1; p=none"]
        if "._domainkey." in name:
            return ["v=DKIM1; k=rsa; p=MIGf"] if name.startswith("google.") else []
        return ["v=spf1 include:_spf.google.com ~all"]
    monkeypatch.setattr(deliverability, "_txt", txt)


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    """Tests never do real DNS: every hostname resolves to a public test address."""
    from salesagent import net
    monkeypatch.setattr(net, "resolve", lambda host: {"93.184.216.34"})


@pytest.fixture(autouse=True)
def polite_fetch_fast(monkeypatch):
    """Website reads: no pacing gap in tests, fresh robots cache and resting keys, no left-over usage counts."""
    from salesagent import keyusage, sitefetch
    monkeypatch.setattr(sitefetch, "GAP_SECONDS", 0)
    monkeypatch.setattr(sitefetch, "MAX_DELAY", 0)
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    monkeypatch.delenv("REOON_API_KEY", raising=False)
    monkeypatch.delenv("ZEROBOUNCE_API_KEY", raising=False)
    sitefetch.reset()
    keyusage._pending.clear()
    yield
    sitefetch.reset()
    keyusage._pending.clear()


@pytest.fixture(autouse=True)
def reset_login_throttle():
    from salesagent.web import app as webapp
    webapp._fails.clear()
    yield
    webapp._fails.clear()


@pytest.fixture(autouse=True)
def platform_outbox(monkeypatch):
    """AdxLead's own emails (verify, reset, account status) are collected here, never sent."""
    from salesagent import platform_mail
    box = []
    monkeypatch.setattr(platform_mail, "send", lambda to, subject, body, **kw: box.append((to, subject, body)) or "<test>")
    return box
