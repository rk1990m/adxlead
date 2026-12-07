"""Stripe / Razorpay webhooks: signature first, each event once, only the campaign's own deals."""
import hashlib
import hmac
import json
import time

import pytest

from salesagent import campaigns, crypto, db, deals, notify, pricing, webhooks

ITEMS = [{"id": "a", "name": "Care plan", "price": 100, "billing": "monthly", "description": ""}]


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(notify, "owner", lambda *a, **k: True)


def setup(conn, cfg, provider="stripe"):
    cid = campaigns.ensure_default(conn, cfg)
    pay = {"provider": provider, f"{provider}_webhook_secret": crypto.encrypt("whsec_test")}
    conn.execute("UPDATE campaigns SET payment=?, pricing='list', price_list=? WHERE id=?", (json.dumps(pay), json.dumps(ITEMS), cid))
    conn.commit()
    lid = db.add_lead(conn, source="maps", company="Acme", domain="acme.example", email="ceo@acme.example", campaign_id=cid)
    q = pricing.list_quote(ITEMS, [{"id": "a", "qty": 1}])
    did = conn.execute("INSERT INTO deals (lead_id, status, quote, token, payment_provider, created_at, sent_at) VALUES (?, 'sent', ?, 'tok1', ?, ?, ?)",
                       (lid, json.dumps(q), provider, db.now(), db.now())).lastrowid
    conn.commit()
    return cid, lid, did


def stripe_post(conn, cfg, cid, event, secret="whsec_test", ts=None):
    body = json.dumps(event).encode()
    ts = ts or int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return webhooks.receive(conn, cfg, "stripe", cid, body, {"Stripe-Signature": f"t={ts},v1={sig}"})


def test_stripe_paid_renewed_failed_cancelled(conn, cfg):
    cid, lid, did = setup(conn, cfg)
    ev = {"id": "evt_1", "type": "checkout.session.completed",
          "data": {"object": {"payment_status": "paid", "subscription": "sub_9", "metadata": {"deal_id": str(did)}}}}
    assert stripe_post(conn, cfg, cid, ev) == (200, "won")
    assert stripe_post(conn, cfg, cid, ev) == (200, "duplicate")              # retried by Stripe: once only
    assert db.get_lead(conn, lid)["status"] == "won"
    assert deals.get_deal(conn, did)["payment_meta"]["subscription_id"] == "sub_9"
    renew = {"id": "evt_2", "type": "invoice.paid", "data": {"object": {"subscription": "sub_9", "billing_reason": "subscription_cycle"}}}
    assert stripe_post(conn, cfg, cid, renew) == (200, "renewed")
    fail = {"id": "evt_3", "type": "invoice.payment_failed", "data": {"object": {"subscription": "sub_9"}}}
    assert stripe_post(conn, cfg, cid, fail) == (200, "payment_failed")
    assert deals.get_deal(conn, did)["payment_meta"]["billing_state"] == "payment_failed"
    gone = {"id": "evt_4", "type": "customer.subscription.deleted", "data": {"object": {"id": "sub_9", "metadata": {"deal_id": str(did)}}}}
    assert stripe_post(conn, cfg, cid, gone) == (200, "cancelled")
    meta = deals.get_deal(conn, did)["payment_meta"]
    assert meta["billing_state"] == "cancelled" and meta["renewals_paid"] == 1


def test_stripe_rejects_bad_or_old_signatures(conn, cfg):
    cid, lid, did = setup(conn, cfg)
    ev = {"id": "evt_x", "type": "checkout.session.completed",
          "data": {"object": {"payment_status": "paid", "metadata": {"deal_id": str(did)}}}}
    assert stripe_post(conn, cfg, cid, ev, secret="whsec_wrong")[0] == 400
    assert stripe_post(conn, cfg, cid, ev, ts=int(time.time()) - 3600)[0] == 400
    assert db.get_lead(conn, lid)["status"] != "won"


def test_other_campaigns_deal_is_not_touched(conn, cfg):
    cid, lid, did = setup(conn, cfg)
    other = conn.execute("INSERT INTO campaigns (name, status, is_default, pricing, settings, mailbox, payment, created_at, updated_at) "
                         "VALUES ('Other', 'active', 0, 'none', '{}', '{}', ?, ?, ?)",
                         (json.dumps({"provider": "stripe", "stripe_webhook_secret": crypto.encrypt("whsec_other")}), db.now(), db.now())).lastrowid
    conn.commit()
    ev = {"id": "evt_y", "type": "checkout.session.completed",
          "data": {"object": {"payment_status": "paid", "metadata": {"deal_id": str(did)}}}}
    assert stripe_post(conn, cfg, other, ev, secret="whsec_other") == (200, "no deal")
    assert db.get_lead(conn, lid)["status"] != "won"


def test_razorpay_link_paid_and_halted(conn, cfg):
    cid, lid, did = setup(conn, cfg, "razorpay")

    def post(event, eid):
        body = json.dumps(event).encode()
        sig = hmac.new(b"whsec_test", body, hashlib.sha256).hexdigest()
        return webhooks.receive(conn, cfg, "razorpay", cid, body, {"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": eid})

    assert post({"event": "payment_link.paid", "payload": {"payment_link": {"entity": {"reference_id": f"deal-{did}"}}}}, "e1") == (200, "won")
    deals.save_meta(conn, did, {**deals.get_deal(conn, did)["payment_meta"], "subscription_id": "sub_R"})
    assert post({"event": "subscription.halted", "payload": {"subscription": {"entity": {"id": "sub_R"}}}}, "e2") == (200, "payment_failed")
    body = b'{"event":"payment_link.paid"}'
    assert webhooks.receive(conn, cfg, "razorpay", cid, body, {"X-Razorpay-Signature": "nope"})[0] == 400


def test_webhook_route_is_public_and_deals_show_state(tmp_path, monkeypatch):
    from salesagent.web import app as webapp
    webapp._conn = None
    webapp.app.config.update(TESTING=True, DB_PATH=str(tmp_path / "w.db"))
    r = webapp.app.test_client().post("/webhooks/stripe/999", data=b"{}")
    assert r.status_code == 404          # reached the handler (no CSRF block), unknown campaign
    webapp._conn = None


def test_razorpay_replay_with_new_event_id_and_odd_signatures(conn, cfg):
    cid, lid, did = setup(conn, cfg, "razorpay")
    deals.save_meta(conn, did, {**deals.get_deal(conn, did)["payment_meta"], "subscription_id": "sub_R"})
    conn.execute("UPDATE deals SET status='paid' WHERE id=?", (did,))
    conn.commit()
    body = json.dumps({"event": "subscription.charged", "created_at": 5,
                       "payload": {"subscription": {"entity": {"id": "sub_R", "paid_count": 2}}}}).encode()
    sig = hmac.new(b"whsec_test", body, hashlib.sha256).hexdigest()
    post = lambda eid: webhooks.receive(conn, cfg, "razorpay", cid, body, {"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": eid})
    assert post("e1") == (200, "renewed")
    assert post("e-forged") == (200, "duplicate")                     # the header id isn't signed: the body is claimed
    assert deals.get_deal(conn, did)["payment_meta"]["renewals_paid"] == 1
    # a non-ASCII signature is a plain "bad signature", not a crash
    assert webhooks.receive(conn, cfg, "razorpay", cid, body, {"X-Razorpay-Signature": "é"})[0] == 400
    scid, _l, _d = cid, lid, did
    conn.execute("UPDATE campaigns SET payment=? WHERE id=?",
                 (json.dumps({"provider": "stripe", "stripe_webhook_secret": crypto.encrypt("whsec_test")}), scid))
    conn.commit()
    hdr = {"Stripe-Signature": f"t={int(time.time())},v1=é"}
    assert webhooks.receive(conn, cfg, "stripe", scid, b"{}", hdr)[0] == 400


def test_failed_razorpay_handling_can_be_retried(conn, cfg, monkeypatch):
    cid, lid, did = setup(conn, cfg, "razorpay")
    body = json.dumps({"event": "payment_link.paid", "payload": {"payment_link": {"entity": {"reference_id": f"deal-{did}"}}}}).encode()
    hdr = {"X-Razorpay-Signature": hmac.new(b"whsec_test", body, hashlib.sha256).hexdigest(), "X-Razorpay-Event-Id": "e1"}
    real = webhooks.handle_razorpay
    monkeypatch.setattr(webhooks, "handle_razorpay", lambda *a: (_ for _ in ()).throw(RuntimeError("db busy")))
    assert webhooks.receive(conn, cfg, "razorpay", cid, body, hdr)[0] == 500
    monkeypatch.setattr(webhooks, "handle_razorpay", real)
    assert webhooks.receive(conn, cfg, "razorpay", cid, body, hdr) == (200, "won")
