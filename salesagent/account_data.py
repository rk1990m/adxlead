"""A customer account's own data: download all of it, or close the account and delete it.

Export (`export_zip`): one ZIP with a CSV per table of the account's database plus the account and its team, so the
customer can take their data elsewhere (GDPR art. 20). Secrets never leave: mailbox passwords, payment and webhook keys,
saved settings and anything encrypted are left out, and images are skipped.

Close (`close`): the owner of the account confirms with their password. The paid plan is cancelled at the provider,
every login, invite and public link of the account is removed, its database file and local backups are deleted, and
the domain can sign up again. Encrypted offsite copies age out within 30 days (offsite.KEEP_DAYS). The account row
stays as "closed" (no name, no domain) so ids are never reused.
"""
import csv
import io
import json
import logging
import shutil
import zipfile
from datetime import datetime, timezone

from . import crypto, db

log = logging.getLogger(__name__)

SKIP_TABLES = {"settings", "sqlite_sequence", "brand_logos", "webhook_events"}
SECRET_WORDS = ("password", "secret", "token", "api_key", "key_id", "webhook")
EXPORT_LIMIT_ROWS = 200_000


def _safe_value(col, value):
    if isinstance(value, (bytes, memoryview)):
        return None
    if isinstance(value, str):
        if crypto.is_encrypted(value):
            return "[removed]"
        if value[:1] in "{[" and any(w in value.lower() for w in SECRET_WORDS):
            try:                                   # JSON settings: drop secret-looking keys, keep the rest
                return json.dumps(_scrub(json.loads(value)))
            except ValueError:
                return value
    return value


def _scrub(obj):
    if isinstance(obj, dict):
        return {k: ("[removed]" if any(w in k.lower() for w in SECRET_WORDS) else _scrub(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub(v) for v in obj]
    if isinstance(obj, str) and crypto.is_encrypted(obj):
        return "[removed]"
    return obj


def _csv(rows, cols):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        w.writerow(["" if v is None else _cell(v) for v in r])
    return buf.getvalue()


def _cell(v):
    s = str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s       # spreadsheet apps must not run formulas


def export_zip(conn, pc, account_id):
    """Bytes of a ZIP with the account's data (no secrets)."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        tables = [r[0] for r in conn.execute("SELECT name FROM main.sqlite_master WHERE type='table' ORDER BY name")]
        for t in tables:
            if t in SKIP_TABLES or t.startswith("sqlite_"):
                continue
            cols = [c[1] for c in conn.execute(f"PRAGMA main.table_info({t})")]
            keep = [c for c in cols if not any(w in c.lower() for w in SECRET_WORDS)]
            if not keep:
                continue
            rows = conn.execute(f"SELECT {', '.join(keep)} FROM main.{t} LIMIT {EXPORT_LIMIT_ROWS}").fetchall()
            z.writestr(f"{t}.csv", _csv([[_safe_value(c, r[c]) for c in keep] for r in rows], keep))
        acct = pc.execute("SELECT id, name, plan, status, created_at, approved_at, trial_ends_at FROM accounts WHERE id=?",
                          (int(account_id),)).fetchone()
        team = pc.execute("SELECT email, name, role, created_at, last_login_at FROM users WHERE account_id=?", (int(account_id),)).fetchall()
        z.writestr("account.json", json.dumps({"account": dict(acct) if acct else None, "team": [dict(t) for t in team],
                                               "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=2))
        z.writestr("README.txt", "Your AdxLead data: one CSV file per table (leads, messages, campaigns, deals and more), "
                                 "and account.json with your account and team.\nPasswords, API keys, payment keys and other "
                                 "secrets are not included.\n")
    return out.getvalue()


def close(pc, account_id, closed_by, billing_cancel=None):
    """Close a customer account and delete its data. Returns a short summary. The owner account can't be closed."""
    account_id = int(account_id)
    if account_id == 1:
        raise ValueError("The platform owner's account can't be closed.")
    acct = pc.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    if not acct or acct["status"] == "closed":
        raise ValueError("No such account.")
    cancelled = False
    if acct["billing_subscription"] and acct["billing_status"] in ("active", "trialing", "past_due", "payment_failed", "renewed"):
        try:
            from . import billing
            (billing_cancel or billing.cancel)(pc, account_id)
            cancelled = True
        except Exception as exc:                   # still close; the owner is told to check the provider
            log.warning("closing account %s: subscription not cancelled: %s", account_id, exc)
    users = [r["id"] for r in pc.execute("SELECT id FROM users WHERE account_id=?", (account_id,))]
    for uid in users:
        pc.execute("DELETE FROM auth_tokens WHERE user_id=?", (uid,))
    pc.execute("DELETE FROM users WHERE account_id=?", (account_id,))
    pc.execute("DELETE FROM invites WHERE account_id=?", (account_id,))
    pc.execute("DELETE FROM sheet_owners WHERE account_id=?", (account_id,))    # its Google Sheets can be connected again
    pc.execute("DELETE FROM news_domain_owners WHERE account_id=?", (account_id,))   # and its sending domain verified again
    cols = {c[1] for c in pc.execute("PRAGMA main.table_info(public_tokens)")}
    if "account_id" in cols:
        pc.execute("DELETE FROM public_tokens WHERE account_id=?", (account_id,))
    pc.execute("UPDATE accounts SET status='closed', name='Closed account', domain=NULL, status_reason=?, "
               "billing_status=CASE WHEN billing_subscription IS NULL THEN billing_status ELSE 'cancelled' END WHERE id=?",
               (f"Closed by {closed_by} on {datetime.now(timezone.utc).date().isoformat()}"[:300], account_id))
    pc.commit()
    plat = db.platform_file(pc) or str(db.db_path())
    path = db.tenant_path(account_id, plat)
    for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        try:
            p.unlink()
        except FileNotFoundError:
            pass
    backups = path.parent.parent / "backups" / "accounts" / str(account_id)
    shutil.rmtree(backups, ignore_errors=True)
    return {"users_removed": len(users), "subscription_cancelled": cancelled, "had_subscription": bool(acct["billing_subscription"])}
