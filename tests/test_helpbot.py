"""In-app help assistant: setup guide from real state, AI chat with plan limits, screenshots through the vault (never
stored), escalation to the platform support inbox, and isolation between accounts."""
import io

import pytest
from PIL import Image

from salesagent import db, helpbot, llm, vault
from salesagent.web import app as webapp
from test_api import Api, client, seed  # noqa: F401  (fixture)
from test_isolation import sign_in_as, world  # noqa: F401  (fixture)


def png(w=900, h=600):
    out = io.BytesIO()
    Image.new("RGB", (w, h), (240, 240, 250)).save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def ai(monkeypatch):
    seen = []

    def fake_call(provider, prompt, system="", model=None, max_tokens=800, image=None):
        seen.append({"prompt": prompt, "system": system, "image": image})
        return "1. Open Mailboxes in the left menu.\n2. Press Add mailbox."
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(llm, "call", fake_call)
    return seen


def test_guide_reflects_real_state(conn, cfg, monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    helpbot.ensure(conn)
    g = helpbot.guide(conn, {"offer": {}})
    ids = {s["id"]: s for s in g["steps"]}
    assert not ids["mailbox"]["done"] and g["next"] == "mailbox"
    assert ids["inbound"]["optional"] and ids["bulk"]["optional"]
    assert g["total"] == len([s for s in g["steps"] if not s.get("optional")])
    seed(conn)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("FROM_EMAIL", "me@example.com")
    g = helpbot.guide(conn, {"offer": {"postal_address": "1 Road, City", "sender_name": "Asha"}})
    ids = {s["id"]: s for s in g["steps"]}
    assert ids["mailbox"]["done"] and ids["business"]["done"] and ids["leads"]["done"]


def test_vault_redraws_screenshot_and_refuses_fakes(conn):
    class F(io.BytesIO):
        def __init__(self, data, name):
            super().__init__(data)
            self.filename = name
    (img, w, h), _ = vault.receive(conn, F(png(3000, 1500), "screen.png"), "help_screenshot")
    assert w <= 1600 and h <= 1600 and img.startswith(b"\x89PNG")
    with pytest.raises(vault.Rejected):
        vault.receive(conn, F(b"<svg onload=alert(1)>", "screen.png"), "help_screenshot")
    with pytest.raises(vault.Rejected):
        vault.receive(conn, F(png(), "screen.svg"), "help_screenshot")


def test_ask_with_screenshot_through_the_route(client, ai):  # noqa: F811
    a = Api(client)
    r = client.post("/api/v1/help/ask", headers=a.h(), content_type="multipart/form-data",
                    data={"question": "What do I do on this page?", "page": "/mailboxes?x=<b>",
                          "screenshot": (io.BytesIO(png()), "shot.png")})
    assert r.status_code == 200, r.get_json()
    assert "Mailboxes" in r.get_json()["answer"]
    assert ai[0]["image"] and ai[0]["image"].startswith(b"\x89PNG")
    assert "<question>" in ai[0]["prompt"] and "Page the user is on: /mailboxes" in ai[0]["prompt"]
    assert "never say you did" in ai[0]["system"]
    msgs = a.get("/help/chat").get_json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"] and msgs[0]["had_image"] == 1
    # the screenshot itself is never stored anywhere
    c = webapp.conn()
    blobs = c.execute("SELECT COUNT(*) FROM help_messages WHERE text LIKE '%PNG%'").fetchone()[0]
    assert blobs == 0
    g = a.get("/help/guide").get_json()
    assert g["total"] >= 5 and "usage" in g and g["usage"]["questions_left"] is None      # owner: no limit
    assert a.post("/help/clear").status_code == 200 and a.get("/help/chat").get_json()["messages"] == []


def test_plan_limits(world, client, ai):  # noqa: F811
    world["tc"].execute("UPDATE platform.accounts SET plan='trial' WHERE id=2")
    world["tc"].commit()
    h = sign_in_as(client, 2)
    q, shots = helpbot.LIMITS["trial"]
    for i in range(shots):
        r = client.post("/api/v1/help/ask", headers=h, content_type="multipart/form-data",
                        data={"question": f"q{i}", "screenshot": (io.BytesIO(png()), "s.png")})
        assert r.status_code == 200, r.get_json()
    r = client.post("/api/v1/help/ask", headers=h, content_type="multipart/form-data",
                    data={"question": "one more", "screenshot": (io.BytesIO(png()), "s.png")})
    assert r.status_code == 429
    for i in range(q - shots):
        assert client.post("/api/v1/help/ask", headers=h, json={"question": f"t{i}"}).status_code == 200
    assert client.post("/api/v1/help/ask", headers=h, json={"question": "over"}).status_code == 429
    assert client.post("/api/v1/help/ask", headers=h, json={"question": ""}).status_code in (400, 429)


def test_escalate_goes_to_platform_inbox_and_chats_are_per_account(world, client, ai, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr("salesagent.notify.owner", lambda s, b, *a, **k: told.append(s))
    h = sign_in_as(client, 2)
    assert client.post("/api/v1/help/ask", headers=h, json={"question": "How do I add a mailbox?"}).status_code == 200
    r = client.post("/api/v1/help/escalate", headers=h, json={"note": "Still stuck"})
    assert r.status_code == 200, r.get_json()
    pc = webapp.platform_conn()
    row = pc.execute("SELECT * FROM support_messages WHERE category='help_chat'").fetchone()
    assert row["account_id"] == 2 and row["status"] == "escalated" and row["verified"] == 1
    assert "How do I add a mailbox?" in row["body"] and "Still stuck" in row["body"]
    assert told == ["Help chat sent to support"]
    # the customer's chat lives only in the customer's own database
    assert world["tc"].execute("SELECT COUNT(*) FROM help_messages").fetchone()[0] == 2
    owner = db.connect(world["path"])
    helpbot.ensure(owner)
    assert owner.execute("SELECT COUNT(*) FROM help_messages").fetchone()[0] == 0
    for _ in range(helpbot.ESCALATIONS_PER_DAY - 1):
        assert client.post("/api/v1/help/escalate", headers=h, json={}).status_code == 200
    assert client.post("/api/v1/help/escalate", headers=h, json={}).status_code == 429


def test_help_routes_need_sign_in(client):  # noqa: F811
    assert client.get("/api/v1/help/guide").status_code == 401
    assert client.post("/api/v1/help/ask", json={"question": "x"}).status_code in (401, 403)


def test_owner_has_no_limit(conn):
    helpbot.ensure(conn)
    assert helpbot.limits_for(conn, 1) is None
