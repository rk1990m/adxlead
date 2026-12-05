"""Start Flask on a throwaway database filled with test fixtures, for Playwright.

Usage:  python frontend/e2e/server.py [port]
No API keys, no mailbox: nothing here can send an email or charge anyone.
The companies below are test fixtures on .example domains, never shown to real users.
"""
import json
import os
import secrets
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp(prefix="adxlead-e2e-"))
os.environ.update(DASHBOARD_USER="admin", DASHBOARD_PASSWORD="e2e-test-password", PUBLIC_BASE_URL="http://127.0.0.1",
                  ANTHROPIC_API_KEY="", SMTP_HOST="", RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="")
os.environ.setdefault("ADXLEAD_MASTER_KEY", "x" * 43 + "=")

from cryptography.fernet import Fernet  # noqa: E402

os.environ["ADXLEAD_MASTER_KEY"] = Fernet.generate_key().decode()

from salesagent import campaigns, db, net, notify, pricing  # noqa: E402

# Throwaway test servers use made-up *.example mail hosts: resolve them to a public documentation address
# so the "mail server must be public" check passes without real DNS.
_real_resolve = net.resolve
net.resolve = lambda h: {"93.184.216.34"} if h.endswith(".example") else _real_resolve(h)
from salesagent.web import app as webapp  # noqa: E402

notify.owner = lambda *a, **k: True
webapp.app.config.update(DB_PATH=str(tmp / "e2e.db"))
c = webapp.conn()
now = datetime.now(timezone.utc)
iso = lambda d: d.isoformat(timespec="seconds")

FIXTURES = [
    ("Test Dental Austin", "maps", "ready", 82, "Dr. Lee", "Owner"),
    ("Test Law Group", "maps", "in_sequence", 74, "Sara Kim", "Managing Partner"),
    ("Test Shopify Store", "job_boards", "replied", 69, "Tom Ruiz", "CTO"),
    ("Test SaaS Startup", "funding", "interested", 88, "Priya Nair", "Founder"),
    ("Test Agency Partners", "agency_reviews", "meeting_booked", 77, "Ben Cole", "CEO"),
    ("Test Clinic Group", "maps", "proposal_sent", 80, "Ana Diaz", "Director"),
    ("Test Logistics Co", "hiring", "won", 91, "Raj Patel", "VP Engineering"),
    ("Test Bakery", "maps", "audited", 41, None, None),
    ("Test Gym Chain", "maps", "new", 0, None, None),
    ("Test Realty", "job_boards", "lost", 55, "Kim Ho", "Broker"),
]
ids = {}
for i, (company, source, status, score, name, role) in enumerate(FIXTURES):
    slug = company.lower().replace(" ", "-")
    lid = db.add_lead(c, source=source, company=company, website=f"https://{slug}.example", domain=f"{slug}.example",
                      email=f"hello@{slug}.example" if status != "new" else None, contact_name=name, contact_role=role,
                      country="US", city="Austin, TX")
    db.update_lead(c, lid, status=status, score=score, audit_token=secrets.token_urlsafe(8) if score else None,
                   fit_reason="Small team, old website, hiring developers." if score > 60 else None)
    if score:
        db.save_audit(c, lid, score, [{"code": "no_ssl", "text": "Site has no HTTPS"}, {"code": "slow", "text": "Home page takes 6 s to load"},
                                      {"code": "no_meta", "text": "Missing meta description"}], {"emails_found": [f"hello@{slug}.example"]})
    for d in range(3):
        c.execute("INSERT INTO events (lead_id, type, detail, created_at) VALUES (?,?,?,?)",
                  (lid, ["found", "audited", f"status:{status}"][d], None, iso(now - timedelta(days=9 - i // 2 - d))))
    ids[status] = lid

for st in ("in_sequence", "replied", "interested", "meeting_booked", "proposal_sent", "won", "lost"):
    db.add_message(c, ids[st], "first", "Quick note about your website", "Hi,\n\nI ran a short check of your website...\n\nRohit",
                   status="sent", step=1, sent_at=iso(now - timedelta(days=6)))
db.add_message(c, ids["ready"], "first", "Your booking page on mobile", "Hi Dr. Lee,\n\nI looked at your site on a phone...", status="draft", step=1,
               scheduled_at=iso(now + timedelta(hours=3)))
db.add_message(c, ids["replied"], "inbound", "Re: Quick note", "Can you send me pricing? Also do you sign NDAs?", status="received",
               category="question")
db.add_message(c, ids["replied"], "reply", "Re: Quick note", "Happy to. We can sign your NDA - I'll confirm details.", status="escalated",
               note="Mentions an NDA")
db.add_message(c, ids["interested"], "inbound", "Re: Quick note", "Interested - let's talk next week.", status="received", category="interested")

for st, status in (("proposal_sent", "sent"), ("won", "paid"), ("meeting_booked", "draft")):
    q = pricing.quote([{"role": "full-stack-developer", "seats": 2}], "growth", "monthly", new_client=True)
    c.execute("INSERT INTO deals (lead_id, status, quote, scope, notes, token, created_at, sent_at, paid_at, views) VALUES (?,?,?,?,?,?,?,?,?,?)",
              (ids[st], status, json.dumps(q), "- Rebuild the booking page\n- Weekly staging QC and GitHub handover", "", secrets.token_urlsafe(10),
               iso(now - timedelta(days=5)), iso(now - timedelta(days=4)) if status != "draft" else None,
               iso(now - timedelta(days=1)) if status == "paid" else None, 3 if status != "draft" else 0))
c.commit()

# a second business with its own campaign
campaigns.ensure_default(c, webapp.cfg())
from salesagent import crypto, deliverability, mailboxes  # noqa: E402
mailboxes.ensure_main(c)
bad = deliverability.check_domain("seo-studio.example", "smtp.gmail.com", lookup=lambda n: [], has_mx=lambda d: True)
for user, health, status, reason in (("asha@seo-studio.example", bad, "active", None),
                                     ("sales@seo-studio.example", None, "paused", "3 of 25 cold emails bounced in 7 days (12%)")):
    c.execute("INSERT INTO mailboxes (is_main, label, from_name, smtp_host, smtp_user, smtp_password, daily_limit, status, pause_reason, health, "
              "created_at, updated_at) VALUES (0, ?, 'Asha', 'smtp.gmail.com', ?, ?, 40, ?, ?, ?, ?, ?)",
              (user, user, crypto.encrypt("x"), status, reason, json.dumps(health) if health else None, iso(now), iso(now)))
seo = c.execute("INSERT INTO campaigns (name, status, is_default, pricing, mode, currency, settings, price_list, payment, mailbox, created_at, updated_at) "
                "VALUES (?,?,0,'list','manual','GBP',?,?,?,'{}',?,?)",
                ("Test SEO Studio", "active", json.dumps({"offer": {"one_liner": "Local SEO for clinics, paid monthly.", "sender_name": "Asha"},
                 "hunter": {"maps": {"niches": ["physiotherapist"], "cities": ["Leeds, UK"]}}}),
                 json.dumps([{"id": "setup", "name": "SEO setup", "price": 500, "billing": "one_time", "description": "Audit and fixes"},
                             {"id": "monthly", "name": "Monthly SEO", "price": 300, "billing": "monthly", "description": "Reports and content"}]),
                 json.dumps({"provider": "manual", "instructions": "Bank transfer to Test Bank, account 0000"}), iso(now), iso(now))).lastrowid
for n, (company, status) in enumerate([("Test Physio Leeds", "ready"), ("Test Chiro Clinic", "interested"), ("Test Sports Rehab", "audited")]):
    slug = company.lower().replace(" ", "-")
    lid = db.add_lead(c, source="maps", company=company, website=f"https://{slug}.example", domain=f"{slug}.example",
                      email=f"hi@{slug}.example", country="GB", city="Leeds, UK", campaign_id=seo)
    db.update_lead(c, lid, status=status, score=60 + n)
c.commit()

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 43199
    print(f"e2e server on http://127.0.0.1:{port}  db={tmp}", flush=True)
    webapp.app.run("127.0.0.1", port, debug=False, use_reloader=False)
