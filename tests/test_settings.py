import os
import re

import pytest

from salesagent import db, notify
from salesagent import settings_store as ss
from salesagent.config import load_config
from salesagent.web import app as webapp


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "change-me")
    monkeypatch.setattr(ss, "FIRST_PASSWORD_FILE", tmp_path / "FIRST_LOGIN_PASSWORD.txt")
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)
    for k in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "OWNER_EMAIL"):
        monkeypatch.delenv(k, raising=False)
    webapp._conn = None
    webapp.app.config.update(TESTING=True, DB_PATH=str(tmp_path / "s.db"))
    c = webapp.app.test_client()
    yield c
    webapp._conn = None
    for k in ss.ENV_NAMES:  # don't leak saved values into other tests
        if os.environ.get(k, "").startswith("test-"):
            os.environ.pop(k)


def first_password(client):
    client.get("/classic/login")  # creates the database + first password
    text = ss.FIRST_PASSWORD_FILE.read_text()
    return re.search(r"password[^:]*: (\S+)", text).group(1)


def csrf(client, path="/classic/settings"):
    return re.search(r'name="csrf" value="([^"]+)"', client.get(path).get_data(as_text=True)).group(1)


def test_first_login_password_then_change(client):
    assert "FIRST_LOGIN_PASSWORD" in client.get("/classic/login").get_data(as_text=True)
    pw = first_password(client)
    assert client.post("/classic/login", data={"user": "admin", "password": "change-me"}).status_code == 200  # rejected
    assert client.post("/classic/login", data={"user": "admin", "password": pw}).status_code == 302
    t = csrf(client)
    client.post("/classic/settings/password", data={"csrf": t, "current": pw, "new": "short", "confirm": "short"})
    assert ss.FIRST_PASSWORD_FILE.exists()
    client.post("/classic/settings/password", data={"csrf": t, "current": pw, "new": "a-much-longer-pass", "confirm": "a-much-longer-pass"})
    assert not ss.FIRST_PASSWORD_FILE.exists()
    client.get("/classic/logout")
    assert client.post("/classic/login", data={"user": "admin", "password": "a-much-longer-pass"}).status_code == 302


def test_keys_saved_masked_and_applied(client):
    client.post("/classic/login", data={"user": "admin", "password": first_password(client)})
    t = csrf(client)
    client.post("/classic/settings/keys", data={"csrf": t, "RAZORPAY_KEY_ID": "test-rzp_live_abc",
                                        "RAZORPAY_KEY_SECRET": "test-supersecret9876", "OWNER_EMAIL": "test-me@x.com"})
    assert os.environ["RAZORPAY_KEY_SECRET"] == "test-supersecret9876"
    page = client.get("/classic/settings").get_data(as_text=True)
    assert "test-supersecret9876" not in page and "...9876" in page   # secret never shown
    assert 'value="test-rzp_live_abc"' in page
    # empty secret field keeps the saved value
    client.post("/classic/settings/keys", data={"csrf": t, "RAZORPAY_KEY_SECRET": ""})
    assert ss.get_env_value(webapp.conn(), "RAZORPAY_KEY_SECRET") == "test-supersecret9876"
    # a new process (cron run) picks it up from the database
    os.environ.pop("RAZORPAY_KEY_SECRET")
    ss.apply_env(db.connect(webapp.app.config["DB_PATH"]))
    assert os.environ["RAZORPAY_KEY_SECRET"] == "test-supersecret9876"
    client.post("/classic/settings/keys", data={"csrf": t, "clear_RAZORPAY_KEY_SECRET": "on"})
    assert ss.get_env_value(webapp.conn(), "RAZORPAY_KEY_SECRET") == ""


def test_business_settings_override_config(client):
    client.post("/classic/login", data={"user": "admin", "password": first_password(client)})
    t = csrf(client)
    client.post("/classic/settings/business", data={
        "csrf": t, "offer.booking_link": "https://calendly.com/rohit/15", "offer.banned_phrases": "secret one\nsecret two",
        "hunter.maps.niches": "dentist, gym", "sending.daily_limit": "25", "hunter.maps.scraper.concurrency": "1"})
    cfg = ss.apply_config(webapp.conn(), load_config())
    assert cfg["offer"]["booking_link"] == "https://calendly.com/rohit/15"
    assert cfg["offer"]["banned_phrases"] == ["secret one", "secret two"]
    assert cfg["hunter"]["maps"]["niches"] == ["dentist", "gym"] and cfg["sending"]["daily_limit"] == 25
    assert cfg["hunter"]["maps"]["scraper"]["concurrency"] == 1
    assert cfg["autopilot"] is False  # unchecked box = off
    client.post("/classic/settings/business", data={"csrf": t, "autopilot": "on", "sending.daily_limit": "abc"})
    cfg = ss.apply_config(webapp.conn(), load_config())
    assert cfg["autopilot"] is True and cfg["sending"]["daily_limit"] == 25  # bad number ignored


def test_settings_requires_login_and_csrf(client):
    assert client.get("/classic/settings").status_code == 302
    client.post("/classic/login", data={"user": "admin", "password": first_password(client)})
    assert client.post("/classic/settings/keys", data={"OWNER_EMAIL": "x@y.com"}).status_code == 400


def test_razorpay_test_button(client):
    import responses
    client.post("/classic/login", data={"user": "admin", "password": first_password(client)})
    t = csrf(client)
    client.post("/classic/settings/keys", data={"csrf": t, "RAZORPAY_KEY_ID": "test-rzp_live_k", "RAZORPAY_KEY_SECRET": "test-s3cr3tvalue"})
    with responses.RequestsMock() as rsps:
        rsps.get("https://api.razorpay.com/v1/payment_links", json={"items": []})
        page = client.post("/classic/settings/test/razorpay", data={"csrf": t}, follow_redirects=True).get_data(as_text=True)
    assert "Razorpay keys work" in page
