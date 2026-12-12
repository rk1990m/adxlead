"""JSON API for the Next.js app: /api/v1/...

Auth: the same session cookie as the dashboard. Every request except login/me needs a signed-in user.
CSRF: every non-GET request must send the session's token in the X-CSRF-Token header and use JSON (or
multipart for uploads). Data always comes from the database - nothing here is mocked.
"""
import csv
import re
import io
import json
import logging
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Blueprint, Response, abort, g, jsonify, request, session

from .. import leadrules, links
from .. import abuse, insights, sequencer, newsletter, ses, goals, inbound, account_data, accounts, bookcal, mailer, formats, platform_mail, support, team, telegram, twofa, auditor, billing, booking, brand, bulk, campaigns, closer, crypto, db, deals, hunter, llm, mailboxes, master, net, notify, optout, payments, plans, playbook, pricing, qualifier, report, site_import, tools, vault
from .. import settings_store as ss
from .. import words as _words
from ..config import account_env, env
from ..schedule import iso, parse as parse_iso

log = logging.getLogger(__name__)
bp = Blueprint("api", __name__, url_prefix="/api/v1")

# Pipeline columns in the app (stage -> lead statuses shown there)
STAGES = [
    ("new", "New", ["new"]),
    ("audited", "Audited", ["audited"]),
    ("qualified", "Qualified", ["ready"]),
    ("contacted", "Contacted", ["in_sequence"]),
    ("replied", "Replied", ["replied"]),
    ("interested", "Interested", ["interested"]),
    ("meeting_booked", "Meeting booked", ["meeting_booked"]),
    ("proposal_pending", "Proposal pending", []),   # meeting_booked/interested with a draft proposal
    ("proposal_sent", "Proposal sent", ["proposal_sent"]),
    ("won", "Won", ["won"]),
    ("lost", "Lost", ["lost"]),
]
# Where a card may be dropped by hand, and the status it gets
DROP_TARGETS = {"qualified": "ready", "interested": "interested", "meeting_booked": "meeting_booked",
                "won": "won", "lost": "lost", "replied": "replied"}
INBOX_BOXES = {
    "all": None, "approval": "approval", "interested": ["interested"], "question": ["question", "other"],
    "not_interested": ["not_interested"], "later": ["not_now", "out_of_office"], "unsubscribed": ["unsubscribe"],
}
NOTIFY_TYPES = ("reply:interested", "status:meeting_booked", "status:won", "status:proposal_sent",
                "viewed_proposal", "job_failed", "status:bounced")


def _app():
    from . import app as webapp
    return webapp


def conn():
    return _app().conn()


def cfg():
    return _app().cfg()


def signed_in():
    """Owner: user name + owner password version. Customer: user id + token version, account not banned."""
    if not session.get("user"):
        return False
    if session.get("uid"):
        return accounts.session_valid(_app().platform_conn(), session["uid"], session.get("account_id") or 0, session.get("tv"),
                                      session.get("us"))
    return int(session.get("account_id") or 1) == 1 and session.get("pv") == _app()._password_version()


def _account_status():
    if not session.get("uid"):
        return "active"
    row = _app().platform_conn().execute("SELECT status FROM accounts WHERE id=?", (int(session.get("account_id") or 0),)).fetchone()
    return row["status"] if row else "banned"


def _customer_paused():
    """A refusal (response) when the owner paused every customer account ("Pause all customer accounts"), else None.
    Cron already skips them (db.accounts_to_run); the run buttons must not start the same work by hand."""
    if int(session.get("account_id") or 1) == 1:
        return None
    if _account_status() != "active":
        # pending (waiting for approval) or suspended: cron never runs them (db.accounts_to_run), and the buttons
        # must not start the same searching or sending by hand before the owner approves the account
        return jsonify(error="not_active", message="Nothing is searched or sent until your account is approved."), 403
    if not abuse.platform_paused(_app().platform_conn()):
        return None
    return jsonify(error="paused", message="Searching and sending are paused for a short while. Replies still come in."), 403


ALWAYS_OPEN = {"api.me", "api.api_logout", "api.settings_password", "api.settings_get"}


def api_login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not signed_in():
            session.clear()
            return jsonify(error="not_authenticated"), 401
        if _account_status() == "suspended" and request.endpoint not in ALWAYS_OPEN:
            return jsonify(error="account_suspended", message="This account is paused while we review it. "
                           "Write to us if you have questions."), 403
        return fn(*a, **kw)
    return wrapper


def _plan_info():
    acct = int(session.get("account_id") or 1)
    p, r = plans.for_account(conn(), acct, cfg()), plans.rules(conn(), acct, cfg())
    days = None
    if r.get("ends_at"):
        days = max(0, (datetime.fromisoformat(r["ends_at"]) - datetime.now(timezone.utc)).days)
    return {"id": p["id"], "name": p["name"], "trial_days_left": days, "expired": bool(r.get("expired"))}


def is_admin():
    """The platform owner: the owner login (account 1). Customer users are never admins."""
    return bool(session.get("user")) and not session.get("uid") and int(session.get("account_id") or 1) == 1


def admin_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not signed_in():
            return jsonify(error="not_authenticated"), 401
        if not is_admin():
            return jsonify(error="forbidden", message="Only the platform owner can open the admin panel."), 403
        return fn(*a, **kw)
    return wrapper


def user_role():
    """owner for the platform owner and for the person who signed the account up; member for invited people."""
    uid = session.get("uid")
    if not uid:
        return "owner"
    row = _app().platform_conn().execute("SELECT role FROM users WHERE id=?", (int(uid),)).fetchone()
    return row["role"] if row else "member"


def account_owner_required(fn):
    """Team, billing, data export and closing the account: only the account's owner, never invited members."""
    @wraps(fn)
    def wrapper(*a, **kw):
        if not signed_in():
            return jsonify(error="not_authenticated"), 401
        if user_role() != "owner":
            return jsonify(error="forbidden", message="Only the account owner can do this. Ask them to do it for you."), 403
        if _account_status() == "suspended" and request.endpoint not in SUSPENDED_OWNER_OPEN:
            return jsonify(error="account_suspended", message="This account is paused while we review it. "
                           "Write to us if you have questions."), 403
        return fn(*a, **kw)
    return wrapper


# a suspended account's owner may still pay, cancel, take their data out or close the account - nothing else
SUSPENDED_OWNER_OPEN = {"api.billing_bulk_pack", "api.billing_checkout", "api.billing_coupon", "api.billing_cancel",
                        "api.account_export", "api.account_close"}


def rows(cur):
    return [dict(r) for r in cur]


def body():
    return request.get_json(silent=True) or {}


def now():
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ jobs (background work with status)
_jobs = {}
_jobs_lock = threading.Lock()


def start_job(kind, label, fn, queued=None):
    """Run fn(progress) in a thread. One job of each kind at a time. queued=(job_type, payload): when the worker
    process is alive the job goes to its queue instead (worker.py), so long searches don't slow the dashboard."""
    from .. import worker
    pc, acct = _app().platform_conn(), _app().current_account()
    if worker.busy(pc, acct, kind):
        return None
    if queued and worker.alive(pc):
        with _jobs_lock:
            if any(j["kind"] == kind and j["status"] == "running" and j.get("account") == acct for j in _jobs.values()):
                return None
        return worker.enqueue(pc, acct, kind, queued[0], label, queued[1])
    with _jobs_lock:
        for j in _jobs.values():
            if j["kind"] == kind and j["status"] == "running" and j.get("account") == _app().current_account():
                return None
        cutoff = iso(now() - timedelta(days=1))      # finished jobs are kept a day, so the dict can't grow forever
        for k in [k for k, j in _jobs.items() if j["finished_at"] and j["finished_at"] < cutoff]:
            _jobs.pop(k, None)
        jid = uuid.uuid4().hex[:10]
        job = {"id": jid, "kind": kind, "label": label, "status": "running", "progress": "", "account": _app().current_account(),
               "started_at": iso(now()), "finished_at": None, "result": None, "error": None}
        _jobs[jid] = job

    def progress(text):
        job["progress"] = str(text)[:200]

    account = _app().current_account()

    def run():
        try:
            job["result"] = _app().run_as(account, fn, progress)
            job["status"] = "done"
        except Exception as exc:  # shown in the app; also logged as an event
            job["status"] = "failed"
            job["error"] = str(exc)[:300]
            try:   # into the account's own database (it was always the platform's, so a customer's failure showed the owner)
                _app().run_as(account, lambda: db.log_event(_app().conn(), None, "job_failed", f"{label}: {exc}"[:500]))
            except Exception:
                pass
        finally:
            job["finished_at"] = iso(now())

    threading.Thread(target=run, daemon=True).start()
    return job


@bp.get("/jobs")
@api_login_required
def jobs_list():
    from .. import worker
    mine = [j for j in _jobs.values() if j.get("account") == _app().current_account()]
    mine += worker.jobs_for(_app().platform_conn(), _app().current_account())
    items = sorted(mine, key=lambda j: j["started_at"], reverse=True)[:30]
    return jsonify(items=items)


@bp.get("/jobs/<jid>")
@api_login_required
def job_get(jid):
    from .. import worker
    job = _jobs.get(jid) or (worker.get(_app().platform_conn(), jid, _app().current_account()) if jid.startswith("q") else None)
    if not job or job.get("account") != _app().current_account():
        abort(404)
    return jsonify(job)


# ------------------------------------------------------------------ auth
@bp.get("/auth/me")
def me():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    ok = signed_in()
    status = _account_status() if ok else None
    name = None
    if ok and session.get("uid"):
        row = _app().platform_conn().execute("SELECT name FROM accounts WHERE id=?", (int(session["account_id"]),)).fetchone()
        name = row["name"] if row else None
    return jsonify(authenticated=ok, user=session.get("user") if ok else None,
                   csrf=session["csrf"], first_login=ok and ss.FIRST_PASSWORD_FILE.exists() and not session.get("uid"),
                   autopilot_paused=db.autopilot_paused(conn()) if ok else None,
                   workspace={"name": name or cfg()["offer"].get("company") or "My workspace",
                              "kind": "customer" if session.get("uid") else "owner"} if ok else None,
                   account_status=status, is_admin=is_admin() if ok else False, plan=_plan_info() if ok else None,
                   role=user_role() if ok else None)


@bp.post("/auth/login")
def api_login():
    w = _app()
    data = body()
    name = str(data.get("user", ""))[:100]
    keys = w.login_keys(request.remote_addr, name)
    if w._locked(*keys):
        return jsonify(error="locked", message="Too many failed attempts. Try again in 15 minutes."), 429
    import hmac
    pc = _app().platform_conn()
    if "@" in name:                                   # a customer signs in with their email
        try:
            user = accounts.authenticate(pc, name, data.get("password", ""))
        except accounts.AuthFailed as exc:
            if exc.reason == "invalid":
                w._record_fail(*keys)
            db.log_event(pc, None, "login_failed", f"{request.remote_addr} {name[:60]} {exc.reason}")
            return jsonify(error=exc.reason, message=exc.message), 401 if exc.reason == "invalid" else 403
        for k in keys:
            w._fails.pop(k, None)
        session.clear()
        session.permanent = True
        session.update(user=user["email"], uid=user["id"], account_id=user["account_id"], tv=user["token_version"],
                       us=accounts.session_stamp(user), csrf=secrets.token_hex(16))
        return jsonify(ok=True, csrf=session["csrf"], first_login=False)
    user_ok = hmac.compare_digest(name.encode(), env("DASHBOARD_USER", "admin").encode())
    pw_ok = ss.check_password(pc, str(data.get("password", "")))
    if not (user_ok and pw_ok):
        w._record_fail(*keys)
        db.log_event(pc, None, "login_failed", f"{request.remote_addr} {name}")
        return jsonify(error="invalid", message="Wrong user name or password."), 401
    if twofa.enabled(pc):                              # the owner's second step: a code from the authenticator app
        code = str(data.get("code") or "").strip()[:20]
        if not code:
            return jsonify(error="code_required", message="Enter the 6-digit code from your authenticator app."), 401
        if not twofa.check(pc, code):
            w._record_fail(*keys)
            db.log_event(pc, None, "login_failed", f"{request.remote_addr} {name} wrong code")
            return jsonify(error="bad_code", message="That code isn't right. Use the newest code from your app, or a recovery code."), 401
    for k in keys:
        w._fails.pop(k, None)
    session.clear()
    session.permanent = True
    session["user"] = name
    session["account_id"] = 1
    session["pv"] = w._password_version()
    session["csrf"] = secrets.token_hex(16)
    return jsonify(ok=True, csrf=session["csrf"], first_login=ss.FIRST_PASSWORD_FILE.exists())


# ------------------------------------------------------------------ customer sign-up, verify, reset
def _app_url(path):
    """Links in sign-up emails always use our configured address, never the request's Host header. Read from the
    process environment only: DASHBOARD_URL is also a customer account setting, and a signed-in customer asking for
    another person's password reset must never put their own host in that person's reset link."""
    return accounts.platform_app_url(path)


def _client_ip():
    return request.remote_addr or "?"


@bp.post("/auth/signup")
def auth_signup():
    if session.get("user"):
        return jsonify(error="signed_in", message="You're already signed in."), 400
    pc = _app().platform_conn()
    try:
        acct, uid, token = accounts.signup(pc, body(), _client_ip(), auditor.has_mx)
    except accounts.SignupBlocked as exc:
        if exc.reason in ("honeypot", "too_fast"):      # bots: look like it worked, create nothing
            return jsonify(ok=True)
        return jsonify(error=exc.reason, message=exc.message), 429 if exc.reason == "rate_limited" else 400
    user = pc.execute("SELECT email, name FROM users WHERE id=?", (uid,)).fetchone()
    try:
        accounts.send_verify(user["email"], user["name"], _app_url(f"/verify?token={token}"))
    except Exception as exc:
        log.warning("verification email failed: %s", exc)
    notify.owner("New sign-up waiting for approval", f"{user['name']} <{user['email']}>, account #{acct}. "
                 f"Approve it in the admin panel.")
    return jsonify(ok=True)


@bp.post("/auth/verify")
def auth_verify():
    pc = _app().platform_conn()
    uid = accounts.verify_email(pc, body().get("token"))
    if not uid:
        return jsonify(error="bad_token", message="This link has expired or was already used. Log in to get a new one."), 400
    try:
        accounts.auto_approve(pc, uid)          # open sign-up: a confirmed business email starts the trial
    except Exception as exc:
        log.warning("Auto-approve failed: %s", exc)
    return jsonify(ok=True)


@bp.post("/auth/resend-verify")
def auth_resend_verify():
    """Same answer whether or not the email exists (no account discovery)."""
    pc = _app().platform_conn()
    email = str(body().get("email") or "").strip().lower()[:254]
    found = accounts.request_reset(pc, email, _client_ip())          # shares the reset rate limit
    if found:
        uid, _reset = found
        user = pc.execute("SELECT email, name, email_verified_at FROM users WHERE id=?", (uid,)).fetchone()
        if user and not user["email_verified_at"]:
            try:
                accounts.send_verify(user["email"], user["name"],
                                     _app_url(f"/verify?token={accounts.make_token(pc, uid, 'verify', accounts.VERIFY_HOURS)}"))
            except Exception as exc:
                log.warning("verification email failed: %s", exc)
    return jsonify(ok=True)


@bp.post("/auth/forgot")
def auth_forgot():
    """Same answer whether or not the email exists (no account discovery)."""
    pc = _app().platform_conn()
    found = accounts.request_reset(pc, body().get("email"), _client_ip())
    if found:
        uid, token = found
        email = pc.execute("SELECT email FROM users WHERE id=?", (uid,)).fetchone()["email"]
        try:
            accounts.send_reset(email, _app_url(f"/reset?token={token}"))
        except Exception as exc:
            log.warning("reset email failed: %s", exc)
    return jsonify(ok=True)


@bp.post("/auth/reset")
def auth_reset():
    data = body()
    try:
        accounts.reset_password(_app().platform_conn(), data.get("token"), str(data.get("password") or ""))
    except accounts.AuthFailed as exc:
        return jsonify(error=exc.reason, message=exc.message), 400
    session.clear()
    return jsonify(ok=True)


# ------------------------------------------------------------------ AdxLead plans (billing)
@bp.get("/billing")
@api_login_required
def billing_get():
    acct = int(session.get("account_id") or 1)
    if acct == 1:
        return jsonify(owner=True, plan={"id": "owner", "name": "Owner"})
    out = billing.summary(_app().platform_conn(), acct, cfg())
    out["bulk"] = newsletter.allowance(conn(), cfg())
    out["account"] = _account_profile(acct)
    return jsonify(out)


def _account_profile(acct):
    pc = _app().platform_conn()
    row = pc.execute("SELECT * FROM accounts WHERE id=?", (acct,)).fetchone()
    user = pc.execute("SELECT name, email, role, created_at FROM users WHERE id=?", (session.get("uid"),)).fetchone() \
        if session.get("uid") else None
    members = pc.execute("SELECT COUNT(*) FROM users WHERE account_id=?", (acct,)).fetchone()[0]
    keys = row.keys() if row else []
    return {"business": row["name"] if row else None, "domain": row["domain"] if row and "domain" in keys else None,
            "status": row["status"] if row else None, "since": row["created_at"] if row else None,
            "you": {"name": user["name"], "email": user["email"], "role": user["role"]} if user else None,
            "members": members}


@bp.post("/billing/bulk-pack")
@account_owner_required
def billing_bulk_pack():
    acct = int(session.get("account_id") or 1)
    try:
        url = billing.pack_checkout(_app().platform_conn(), acct, str(body().get("pack") or ""), session.get("user"),
                                    _app_url(""), cfg())
    except billing.BillingError as exc:
        return jsonify(error="billing", message=str(exc)), 400
    except Exception as exc:
        log.warning("pack checkout failed for account %s: %s", acct, exc)
        return jsonify(error="provider", message="The payment page couldn't be opened. Try again in a minute."), 502
    return jsonify(url=url)


@bp.post("/billing/checkout")
@account_owner_required
def billing_checkout():
    acct = int(session.get("account_id") or 1)
    d = body()
    try:
        url = billing.checkout(_app().platform_conn(), acct, str(d.get("plan") or ""), str(d.get("currency") or "USD"),
                               session.get("user"), _app_url(""), cfg(), coupon=str(d.get("coupon") or "")[:40] or None,
                               ip=request.remote_addr)
    except billing.BillingError as exc:
        return jsonify(error="billing", message=str(exc)), 400
    except Exception as exc:
        log.warning("checkout failed for account %s: %s", acct, exc)
        return jsonify(error="provider", message="The payment page couldn't be opened. Try again in a minute."), 502
    return jsonify(url=url)


@bp.post("/billing/coupon")
@account_owner_required
def billing_coupon():
    """Preview a discount code for a plan (nothing is reserved). Every miss answers the same; tries are capped."""
    acct = int(session.get("account_id") or 1)
    d = body()
    try:
        out = billing.coupon_preview(_app().platform_conn(), acct, str(d.get("code") or "")[:40], str(d.get("plan") or ""),
                                     str(d.get("currency") or "USD"), cfg(), ip=request.remote_addr)
    except billing.BillingError as exc:
        return jsonify(error="coupon", message=str(exc)), 400
    return jsonify(out)


@bp.get("/admin/master")
@admin_required
def admin_master():
    from .. import master_import
    return jsonify(master_import.stats(_app().platform_conn()))


@bp.get("/admin/master/companies")
@admin_required
def admin_master_companies():
    """Admin > Business database: the businesses themselves, with search and filters."""
    from .. import master_import
    a = request.args
    return jsonify(master_import.list_companies(_app().platform_conn(), a.get("q", ""), a.get("filter", "all"),
                                                _int(a.get("page"), 1), _int(a.get("per_page"), 50)))


@bp.get("/admin/master/companies.csv")
@admin_required
def admin_master_companies_csv():
    from .. import master_import
    buf = io.StringIO()
    w = csv.writer(buf)
    for row in master_import.export_rows(_app().platform_conn(), request.args.get("q", ""), request.args.get("filter", "all")):
        w.writerow([_cell(v) if isinstance(v, str) else v for v in row])   # names and emails come from the web
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=adxlead-business-database.csv"})


@bp.post("/admin/master/import")
@admin_required
def admin_master_import():
    """A list of businesses straight into the master database: no campaign, no leads, nobody emailed."""
    from .. import master_import
    f = request.files.get("file")
    if not f:
        return jsonify(error="no_file", message="Choose a CSV file."), 400
    pc = _app().platform_conn()
    try:                                    # quarantine + scan first; nothing reaches the database before that
        data, fname = vault.receive(pc, f, "master_csv", session.get("user"), notify.owner)
    except vault.Rejected as exc:
        return jsonify(error="file_refused", message=exc.message), 400
    rows = list(master_import.parse(data.decode("utf-8-sig", "replace")))
    if not rows:
        return jsonify(error="empty", message="No rows were found. The first line must name the columns (name, website, phone...)."), 400
    out = master_import.import_rows(pc, rows, request.form.get("keyword") or "", request.form.get("location") or "", fname)
    return jsonify(out)


@bp.post("/admin/master/scan")
@admin_required
def admin_master_scan():
    """Fetch website data: the next websites waiting, one uploaded list ({import_id}: skips businesses scanned in the
    last 30 days) or businesses the admin picked in the list ({ids}: fetched again even if scanned recently)."""
    from .. import master_import
    b, pc = body(), _app().platform_conn()
    count = b.get("count") or master_import.SCAN_MAX
    try:
        count = max(1, min(int(count), master_import.SCAN_MAX))
        ids = [int(i) for i in b["ids"]] if isinstance(b.get("ids"), list) else None
        import_id = int(b["import_id"]) if b.get("import_id") not in (None, "") else None
    except (TypeError, ValueError):
        return jsonify(error="count", message="Enter how many websites to scan."), 400
    force = ids is not None
    if import_id is not None:
        ids = master_import.import_ids(pc, import_id)
    if ids is not None:
        if len(ids) > master_import.SCAN_MAX and force:
            return jsonify(error="too_many", message=f"Pick at most {master_import.SCAN_MAX} businesses at a time."), 400
        rows = master_import.to_scan(pc, ids, force)
        if not rows:
            msg = ("None of these businesses has a website." if force
                   else "Every website in this list was scanned in the last 30 days, so its data is already saved.")
            return jsonify(error="nothing", message=msg), 400
        ids, count = [r["id"] for r in rows][:count], min(count, len(rows))
    elif not master_import.stats(pc)["waiting"]:
        return jsonify(error="nothing", message="Every website in the database has been scanned recently."), 400
    job = start_job("master_scan", f"Business database: fetch {count} website{'' if count == 1 else 's'}",
                    lambda progress: master_import.scan(_app().platform_conn(), count, progress, ids=ids, force=force),
                    queued=("master_scan", {"count": count, "ids": ids, "force": force}))
    if not job:
        return jsonify(error="busy", message="A scan is already running."), 409
    return jsonify(job=job), 202


@bp.get("/admin/coupons")
@admin_required
def admin_coupons():
    from .. import coupons
    pc = _app().platform_conn()
    return jsonify(items=coupons.all_coupons(pc), max_percent=coupons.MAX_PERCENT, max_uses=coupons.MAX_USES,
                   max_free_months=coupons.MAX_FREE_MONTHS,
                   max_days=coupons.MAX_DAYS, plans=[{"id": p["id"], "name": p["name"]} for p in plans.all_plans(cfg())])


@bp.post("/admin/coupons")
@admin_required
def admin_coupon_create():
    from .. import coupons
    d = body()
    pc = _app().platform_conn()
    try:
        row, code = coupons.create(pc, d.get("percent"), d.get("months", 0), d.get("max_uses"), d.get("days"),
                                   label=d.get("label") or "", new_only=bool(d.get("new_only", True)),
                                   plan_ids=d.get("plans") or [], valid_plans={p["id"] for p in plans.all_plans(cfg())},
                                   free_months=d.get("free_months") or 0)
    except coupons.CouponError as exc:
        return jsonify(error="coupon", message=str(exc)), 400
    return jsonify(coupon=row, code=code), 201          # the code is shown this once; only its hash is kept


@bp.post("/admin/coupons/<int:cid>/active")
@admin_required
def admin_coupon_active(cid):
    from .. import coupons
    pc = _app().platform_conn()
    if not coupons.get(pc, cid):
        abort(404)
    coupons.set_active(pc, cid, bool(body().get("on")))
    return jsonify(coupon=coupons.get(pc, cid))


@bp.post("/billing/cancel")
@account_owner_required
def billing_cancel():
    if not body().get("confirm"):
        return jsonify(error="confirm", message="Confirm to cancel."), 400
    try:
        billing.cancel(_app().platform_conn(), int(session.get("account_id") or 1))
    except billing.BillingError as exc:
        return jsonify(error="billing", message=str(exc)), 400
    except Exception as exc:
        log.warning("cancel failed: %s", exc)
        return jsonify(error="provider", message="Couldn't reach the payment provider. Try again in a minute."), 502
    return jsonify(ok=True)


@bp.post("/admin/accounts/<int:account_id>/plan")
@admin_required
def admin_account_plan(account_id):
    """Owner sets a plan by hand (for example after a bank transfer). Doesn't touch a running subscription."""
    plan_id = str(body().get("plan") or "")
    valid = {p["id"] for p in plans.all_plans(cfg())} | {"trial"}
    if account_id == 1 or plan_id not in valid:
        return jsonify(error="bad_request", message="Pick a plan for a customer account."), 400
    pc = _app().platform_conn()
    pc.execute("UPDATE accounts SET plan=?, billing_status=CASE WHEN ?='trial' THEN billing_status ELSE 'active' END WHERE id=?",
               (plan_id, plan_id, account_id))
    pc.commit()
    db.log_event(pc, None, "account_plan", f"#{account_id} -> {plan_id}")
    return jsonify(ok=True, plan=plan_id)


@bp.post("/admin/accounts/<int:account_id>/status")
@admin_required
def admin_account_status(account_id):
    data = body()
    try:
        status = accounts.set_status(_app().platform_conn(), account_id, str(data.get("status") or ""), str(data.get("reason") or ""))
    except ValueError as exc:
        return jsonify(error="bad_request", message=str(exc)), 400
    db.log_event(_app().platform_conn(), None, f"account_{status}", f"#{account_id} {str(data.get('reason') or '')[:200]}")
    return jsonify(ok=True, status=status)


@bp.post("/auth/logout")
def api_logout():
    session.clear()
    return jsonify(ok=True)


# ------------------------------------------------------------------ meta + search
@bp.get("/meta")
@api_login_required
def meta():
    c = cfg()
    return jsonify(
        statuses=db.STATUSES,
        sources=["maps", "job_boards", "hiring", "funding", "agency_reviews"],
        lead_sources=["maps", "hiring", "funding", "agency_reviews", "manual", "import"],
        stages=[{"id": s, "label": l} for s, l, _ in STAGES],
        drop_targets=DROP_TARGETS,
        roles=[{"slug": k, "name": v, "hourly": pricing.hourly_rate(k), "previous_hourly": pricing.PREVIOUS_HOURLY[k]}
               for k, v in pricing.ROLE_NAMES.items()],
        packages=[{"id": k, **v} for k, v in pricing.PACKAGES.items()],
        max_extra_discount=c.get("deals", {}).get("max_extra_discount", 0),
        defaults={"niches": c["hunter"]["maps"].get("niches", []), "cities": c["hunter"]["maps"].get("cities", []),
                  "search_terms": c["hunter"].get("job_boards", {}).get("search_terms", [])},
        public_base_url=env("PUBLIC_BASE_URL"),
        campaigns=[campaigns.info(x) for x in campaigns.all_campaigns(conn())],
    )


@bp.get("/search")
@api_login_required
def search():
    q = f"%{request.args.get('q', '').strip()}%"
    if q == "%%":
        return jsonify(items=[])
    items = rows(conn().execute(
        "SELECT id, company, domain, email, status, score FROM leads WHERE company LIKE ? OR domain LIKE ? "
        "OR email LIKE ? OR contact_name LIKE ? ORDER BY score DESC NULLS LAST LIMIT 8", (q, q, q, q)))
    return jsonify(items=items)


# ------------------------------------------------------------------ overview + today
def _daily(sql, days, params=()):
    since = (now() - timedelta(days=days - 1)).date().isoformat()
    got = {r[0]: r[1] for r in conn().execute(sql, (since, *params))}
    out = []
    for i in range(days):
        d = (now() - timedelta(days=days - 1 - i)).date().isoformat()
        out.append({"date": d, "value": got.get(d, 0)})
    return out


def _series(days):
    leads = _daily("SELECT substr(created_at,1,10) d, COUNT(*) FROM leads WHERE created_at >= ? GROUP BY d", days)
    sent = _daily("SELECT substr(sent_at,1,10) d, COUNT(*) FROM messages WHERE status='sent' AND kind!='inbound' "
                  "AND sent_at >= ? GROUP BY d", days)
    replies = _daily("SELECT substr(created_at,1,10) d, COUNT(*) FROM messages WHERE kind='inbound' AND created_at >= ? "
                     "GROUP BY d", days)
    audited = _daily("SELECT substr(created_at,1,10) d, COUNT(*) FROM events WHERE type='audited' AND created_at >= ? "
                     "GROUP BY d", days)
    return [{"date": a["date"], "leads": a["value"], "audited": d["value"], "sent": b["value"], "replies": c["value"]}
            for a, b, c, d in zip(leads, sent, replies, audited)]


def _funnel():
    c = conn()
    reached = lambda statuses: c.execute(
        f"SELECT COUNT(DISTINCT lead_id) FROM events WHERE type IN ({','.join('?' * len(statuses))})",
        tuple(f"status:{s}" for s in statuses)).fetchone()[0]
    total = c.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
    return [
        {"stage": "Found", "value": total},
        {"stage": "Qualified", "value": reached(["ready"])},
        {"stage": "Contacted", "value": c.execute("SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='first' AND status='sent'").fetchone()[0]},
        {"stage": "Replied", "value": c.execute("SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='inbound'").fetchone()[0]},
        {"stage": "Meeting", "value": reached(["meeting_booked"])},
        {"stage": "Proposal", "value": reached(["proposal_sent"])},
        {"stage": "Won", "value": reached(["won"])},
    ]


def _metrics():
    c = conn()
    one = lambda sql, p=(): c.execute(sql, p).fetchone()[0]
    today = now().date().isoformat()
    return {
        "total_leads": one("SELECT COUNT(*) FROM leads"),
        "new_today": one("SELECT COUNT(*) FROM leads WHERE created_at LIKE ?", (today + "%",)),
        "qualified": one("SELECT COUNT(*) FROM leads WHERE status NOT IN ('new','audited','disqualified','skipped')"),
        "audited": one("SELECT COUNT(DISTINCT lead_id) FROM audits"),
        "emails_sent": one("SELECT COUNT(*) FROM messages WHERE status='sent' AND kind!='inbound'"),
        "replies": one("SELECT COUNT(*) FROM messages WHERE kind='inbound'"),
        "meetings": one("SELECT COUNT(DISTINCT lead_id) FROM events WHERE type='status:meeting_booked'"),
        "proposals_sent": one("SELECT COUNT(*) FROM deals WHERE status IN ('sent','paid')"),
        "deals_won": one("SELECT COUNT(*) FROM deals WHERE status='paid'"),
        "revenue": one("SELECT COALESCE(SUM(json_extract(quote,'$.first_payment')),0) FROM deals WHERE status='paid'"),
        "pending_approvals": one("SELECT COUNT(*) FROM messages WHERE status IN ('escalated','draft')")
                             + one("SELECT COUNT(*) FROM deals WHERE status='draft'"),
    }


def _activity(limit=20):
    return rows(conn().execute(
        "SELECT e.id, e.lead_id, e.type, e.detail, e.created_at, l.company FROM events e LEFT JOIN leads l ON l.id=e.lead_id "
        "WHERE e.type NOT IN ('inbox_seen','login_failed') ORDER BY e.id DESC LIMIT ?", (limit,)))


def _upcoming(limit=10):
    return rows(conn().execute(
        "SELECT m.id, m.lead_id, m.kind, m.step, m.subject, m.scheduled_at, l.company FROM messages m JOIN leads l ON l.id=m.lead_id "
        "WHERE m.status='approved' ORDER BY COALESCE(m.scheduled_at,'') LIMIT ?", (limit,)))


def _deal_rows(where="1=1", params=(), limit=50):
    out = []
    for r in conn().execute(f"SELECT d.*, l.company, l.email, l.contact_name FROM deals d JOIN leads l ON l.id=d.lead_id "
                            f"WHERE {where} ORDER BY d.id DESC LIMIT ?", (*params, limit)):
        d = dict(r)
        q = json.loads(d.pop("quote"))
        meta = json.loads(d.pop("payment_meta", None) or "{}")
        d.update(billing_state=meta.get("billing_state"), billing_state_at=meta.get("billing_state_at"),
                 renewals_paid=meta.get("renewals_paid", 0))
        d.update(first_payment=q["first_payment"], package=q["package_name"], billing=q["billing"], seats=q["seats"],
                 kind=q.get("kind", "cloudesk"), currency=q.get("currency", "USD"),
                 previous_total=q["previous_total"], url=f"{env('PUBLIC_BASE_URL').rstrip('/')}/proposal/{d['token']}")
        out.append(d)
    return out


@bp.get("/overview")
@api_login_required
def overview():
    days = min(max(int(request.args.get("days", 30)), 7), 180)
    return jsonify(metrics=_metrics(), series=_series(days), funnel=_funnel(), activity=_activity(),
                   upcoming=_upcoming(), recent_deals=_deal_rows(limit=5),
                   autopilot_paused=db.autopilot_paused(conn()))


def _message_rows(where, params=(), limit=100):
    return rows(conn().execute(
        f"SELECT m.*, l.company, l.email, l.contact_name, l.status AS lead_status FROM messages m JOIN leads l ON l.id=m.lead_id "
        f"WHERE {where} ORDER BY m.id DESC LIMIT ?", (*params, limit)))


@bp.get("/reports/win-loss")
@api_login_required
def report_win_loss():
    try:
        days = max(7, min(365, int(request.args.get("days") or 90)))
    except ValueError:
        days = 90
    return jsonify(**_words.win_loss(conn(), days=days, campaign_id=_camp_param()))


@bp.get("/radar")
@api_login_required
def radar_list():
    """Conversations going cold, most urgent first."""
    from .. import radar
    return jsonify(items=radar.items(conn()))


def _help_user():
    """(user_key, user id, email) of the signed-in person, for the help chat. A customer's key includes when the login
    was made, so a new teammate who gets a reused user id never sees an old teammate's chat."""
    uid = session.get("uid")
    if uid:
        row = _app().platform_conn().execute("SELECT email, created_at FROM users WHERE id=?", (uid,)).fetchone()
        stamp = re.sub(r"\D", "", row["created_at"] or "")[:14] if row else "0"
        return f"u{uid}.{stamp}", uid, (row["email"] if row else "")
    with account_env(None):
        return "owner", None, env("OWNER_EMAIL")


@bp.get("/help/guide")
@api_login_required
def help_guide():
    """The setup checklist from this account's real state, plus today's help-chat allowance."""
    from .. import helpbot
    helpbot.ensure(conn())
    key = _help_user()[0]
    return jsonify({**helpbot.guide(conn(), cfg()), "usage": helpbot.usage(conn(), key, cfg())})


@bp.get("/help/chat")
@api_login_required
def help_chat():
    from .. import helpbot
    helpbot.ensure(conn())
    key = _help_user()[0]
    return jsonify(messages=helpbot.history(conn(), key), usage=helpbot.usage(conn(), key, cfg()))


@bp.post("/help/ask")
@api_login_required
def help_ask():
    """One help question (JSON or multipart). The question is counted first (limits can't be beaten by parallel
    requests or by clearing the chat), then a screenshot (field `screenshot`) goes through the vault, is redrawn,
    shown to the AI once and never stored."""
    from .. import helpbot
    data = request.form if request.files or request.form else (request.get_json(silent=True) or {})
    f = request.files.get("screenshot")
    key = _help_user()[0]
    c, pc = conn(), _app().platform_conn()
    try:
        helpbot.allowed(c, _account_status(), cfg=cfg())
        if not (data.get("question") or "").strip() and not f:
            raise ValueError("Type a question or add a screenshot.")
        with helpbot.slot():
            token = helpbot.reserve(c, pc, key, bool(f), cfg=cfg())
            image = None
            if f:
                try:
                    (image, _w, _h), _name = vault.receive(c, f, "help_screenshot", session.get("user"), notify.owner)
                except vault.Rejected as exc:
                    helpbot.release(c, pc, token)
                    return jsonify(error="file_refused", message=exc.message), 400
            out = helpbot.ask(c, pc, cfg(), key, data.get("question", ""), data.get("page", ""), image, reserved=token)
    except helpbot.NotAllowed as exc:
        return jsonify(error="not_allowed", message=str(exc)), 403
    except helpbot.Busy as exc:
        return jsonify(error="busy", message=str(exc)), 429
    except helpbot.LimitReached as exc:
        return jsonify(error="limit", message=str(exc)), 429
    except ValueError as exc:
        return jsonify(error="empty", message=str(exc)), 400
    except llm.LLMError:
        log.warning("help chat AI failed", exc_info=True)
        return jsonify(error="ai_unavailable", message="The assistant can't answer right now. Try again in a minute, "
                                                       "or press Email support."), 503
    return jsonify(out)


@bp.post("/help/clear")
@api_login_required
def help_clear():
    from .. import helpbot
    helpbot.clear(conn(), _help_user()[0])
    return jsonify(ok=True)


@bp.post("/help/escalate")
@api_login_required
def help_escalate():
    """Send the recent help chat to AdxLead's support inbox; the team answers by email."""
    from .. import helpbot
    body = request.get_json(silent=True) or {}
    key, uid, email = _help_user()

    def alert(subject, text):
        with account_env(None):          # the platform owner is told, never the customer's own alert address
            notify.owner(subject, text)
    try:
        helpbot.escalate(conn(), _app().platform_conn(), key, db.account_id_of(conn()), uid, email,
                         body.get("note", ""), alert)
    except helpbot.LimitReached as exc:
        return jsonify(error="limit", message=str(exc)), 429
    except ValueError as exc:
        return jsonify(error="empty", message=str(exc)), 400
    return jsonify(ok=True, email=email)


@bp.get("/today")
@api_login_required
def today():
    end = iso(now().replace(hour=23, minute=59, second=59))
    return jsonify(
        approvals=_message_rows("m.status IN ('escalated','draft')"),
        proposal_drafts=_deal_rows("d.status='draft'"),
        scheduled=_message_rows("m.status='approved' AND (m.scheduled_at IS NULL OR m.scheduled_at <= ?)", (end,)),
        metrics=_metrics(),
    )


# ------------------------------------------------------------------ leads
SORTS = {"score": "score DESC NULLS LAST", "newest": "id DESC", "company": "company COLLATE NOCASE",
         "updated": "updated_at DESC"}


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _cell(v):
    """CSV cell that a spreadsheet won't run as a formula (company names come from the web)."""
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def _lead_filters(args):
    where, params = ["1=1"], []
    if args.get("q"):
        q = f"%{args['q'].strip()}%"
        where.append("(company LIKE ? OR domain LIKE ? OR email LIKE ? OR contact_name LIKE ? OR city LIKE ?)")
        params += [q] * 5
    for key in ("status", "source"):
        vals = [v for v in args.get(key, "").split(",") if v]
        if vals:
            where.append(f"{key} IN ({','.join('?' * len(vals))})")
            params += vals
    if args.get("campaign"):
        where.append("campaign_id = ?")
        params.append(_int(args["campaign"]))
    if args.get("min_score"):
        where.append("COALESCE(score,0) >= ?")
        params.append(_int(args["min_score"]))
    if args.get("has_email") == "1":
        where.append("email IS NOT NULL")
    if args.get("audited") == "1":
        where.append("id IN (SELECT lead_id FROM audits)")
    return " AND ".join(where), params


@bp.get("/leads")
@api_login_required
def leads_list():
    where, params = _lead_filters(request.args)
    page = max(_int(request.args.get("page"), 1), 1)
    size = min(max(_int(request.args.get("page_size"), 25), 1), 200)
    order = SORTS.get(request.args.get("sort", "score"), SORTS["score"])
    total = conn().execute(f"SELECT COUNT(*) FROM leads WHERE {where}", params).fetchone()[0]
    items = rows(conn().execute(
        f"SELECT id, source, company, website, domain, email, contact_name, contact_role, phone, city, country, niche, "
        f"signal, status, score, seq_step, audit_views, campaign_id, created_at, updated_at FROM leads WHERE {where} ORDER BY {order} "
        f"LIMIT ? OFFSET ?", (*params, size, (page - 1) * size)))
    return jsonify(items=items, total=total, page=page, page_size=size)


@bp.get("/leads/export.csv")
@api_login_required
def leads_export():
    where, params = _lead_filters(request.args)
    cur = conn().execute(f"SELECT id, source, company, contact_name, contact_role, email, phone, website, city, country, "
                         f"niche, signal, status, score, created_at FROM leads WHERE {where} ORDER BY score DESC", params)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([d[0] for d in cur.description])
    for r in cur:
        w.writerow([_cell(v) if isinstance(v, str) else v for v in tuple(r)])  # no CSV formula injection
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=adxlead-leads.csv"})


def _report_url(lead):
    """The report link on the lead's campaign link domain (else the account's Public address)."""
    if not lead["audit_token"]:
        return None
    cid = lead["campaign_id"] if "campaign_id" in lead.keys() else None
    memo = g.setdefault("link_bases", {})          # one lookup per campaign per request (the audits list has 300)
    if cid not in memo:
        camp = campaigns.get(conn(), cid) if cid else None
        memo[cid] = links.base(campaigns.merged(cfg(), camp) if camp is not None else {})
    base = memo[cid]
    return f"{base}/audit/{lead['audit_token']}" if base else None


@bp.get("/leads/<int:lead_id>")
@api_login_required
def lead_get(lead_id):
    c = conn()
    lead = db.get_lead(c, lead_id) or abort(404)
    return jsonify(
        lead={**dict(lead), "email_kind": optout.kind(lead["email"]) if lead["email"] else None},
        report_url=_report_url(lead), audit=db.latest_audit(c, lead_id),
        messages=rows(c.execute("SELECT * FROM messages WHERE lead_id=? ORDER BY id", (lead_id,))),
        events=rows(c.execute("SELECT * FROM events WHERE lead_id=? ORDER BY id DESC LIMIT 100", (lead_id,))),
        deals=_deal_rows("d.lead_id=?", (lead_id,)),
        notes=rows(c.execute("SELECT * FROM notes WHERE lead_id=? ORDER BY id DESC", (lead_id,))),
    )


EDITABLE = {"email", "contact_name", "contact_role", "phone", "website", "company", "city", "country"}


@bp.patch("/leads/<int:lead_id>")
@api_login_required
def lead_update(lead_id):
    c = conn()
    lead = db.get_lead(c, lead_id) or abort(404)
    data = body()
    fields = {k: (str(v).strip() or None) for k, v in data.items() if k in EDITABLE}
    if fields.get("website") and not db._http_url(fields["website"]):
        return jsonify(error="bad_url", message="The website must be a normal web address (https://...)."), 400
    new_email = None
    if "email" in fields and fields["email"]:
        fields["email"] = fields["email"].lower()
        if fields["email"] != (lead["email"] or "").lower():
            e = fields["email"]
            if "@" not in e or len(e) > 120:
                return jsonify(error="bad_email", message="That doesn't look like an email address."), 400
            if master.is_erased(c, e):
                return jsonify(error="erased", message="This person asked for their data to be deleted. It can't be added."), 400
            if master.email_status(c, e) == "invalid":
                return jsonify(error="bounced", message="This address bounced before. Try another one."), 400
            if db.is_suppressed(c, e, db.account_of(c, lead)):
                return jsonify(error="unsubscribed", message="This address unsubscribed from your emails."), 400
            new_email = e
    if "website" in fields:
        fields["domain"] = net.domain_of(fields["website"])
    if fields:
        db.update_lead(c, lead_id, **fields)
    if new_email:
        # a found address the owner typed in: it goes to the master too, and a bounced lead starts again
        if lead["company_id"]:
            master.add_email(c, lead["company_id"], new_email, "manual")
            c.commit()
        if lead["status"] == "bounced":
            db.update_lead(c, lead_id, seq_step=0)
            db.set_status(c, lead_id, "ready", f"new email added: {new_email}")
    if data.get("campaign_id") and int(data["campaign_id"]) != lead["campaign_id"]:
        target = campaigns.get(c, int(data["campaign_id"]))
        if not target:
            return jsonify(error="bad_campaign", message="That campaign doesn't exist."), 400
        if lead["status"] not in MOVABLE:
            return jsonify(error="in_conversation", message="This lead is in a conversation. Finish it before moving it to another campaign."), 409
        db.update_lead(c, lead_id, campaign_id=target["id"])
        db.log_event(c, lead_id, "campaign_moved", target["name"])
    status = data.get("status")
    if status:
        if status not in db.STATUSES:
            return jsonify(error="bad_status"), 400
        _set_status(c, lead, status, "changed in app", data.get("lost_reason"))
    return jsonify(lead=dict(db.get_lead(c, lead_id)))


@bp.post("/leads/<int:lead_id>/erase")
@api_login_required
def lead_erase(lead_id):
    """Someone asked for their data to be deleted (needs confirm:true). The owner erases them everywhere;
    a customer account erases them from its own data only and never emails them again."""
    c = conn()
    lead = db.get_lead(c, lead_id) or abort(404)
    if body().get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm to delete this person's data everywhere."), 400
    if not lead["email"]:
        _delete_lead(c, lead_id)
        return jsonify(erased=1)
    if db.is_tenant(c):
        n = master.erase_in_account(c, lead["email"])
        log.info("Account %s erased a person's data from its own account (%d leads)", db.account_id_of(c), n)
        return jsonify(erased=n, scope="account")
    n = master.erase(c, lead["email"])
    log.info("Erased a person's data on request (%d leads)", n)
    return jsonify(erased=n, scope="everywhere")


def _set_status(c, lead, status, why, lost_reason=None):
    if status == lead["status"]:
        return
    if status == "lost":
        r = _words.reason(lost_reason) or "other"
        db.update_lead(c, lead["id"], lost_reason=r)
        c.execute("UPDATE deals SET lost_reason=? WHERE lead_id=? AND status IN ('draft','sent')", (r, lead["id"]))
    if status in ("meeting_booked", "won", "lost", "unsubscribed", "disqualified"):
        db.cancel_pending(c, lead["id"])
    if status == "unsubscribed":
        optout.unsubscribe(c, lead, "owner")
    db.set_status(c, lead["id"], status, why)


def _delete_lead(c, lead_id):
    for t in ("messages", "audits", "deals", "events", "notes"):
        c.execute(f"DELETE FROM {t} WHERE lead_id=?", (lead_id,))
    c.execute("DELETE FROM leads WHERE id=?", (lead_id,))
    c.commit()


@bp.delete("/leads/<int:lead_id>")
@api_login_required
def lead_delete(lead_id):
    db.get_lead(conn(), lead_id) or abort(404)
    _delete_lead(conn(), lead_id)
    return jsonify(ok=True)


def _campaign_arg(v):
    """None = default campaign, False = unknown id, else the id."""
    if v in (None, "", 0, "0"):
        return None
    try:
        return int(v) if campaigns.get(conn(), int(v)) else False
    except (TypeError, ValueError):
        return False


@bp.post("/leads")
@api_login_required
def lead_create():
    data = body()
    company = str(data.get("company", "")).strip()
    website = net.normalize_url(data.get("website")) if data.get("website") else None
    if not company and not website:
        return jsonify(error="missing", message="Company or website is required."), 400
    domain = net.domain_of(website) if website else None
    email = (data.get("email") or "").strip().lower() or None
    cid = _campaign_arg(data.get("campaign_id"))
    if cid is False:
        return jsonify(error="bad_campaign", message="That campaign doesn't exist."), 400
    camp = cid or campaigns.default_id(conn())
    co = master.find_company(conn(), domain, company, data.get("city"))
    dup = db.existing_lead(conn(), camp, co["id"] if co else None, email)
    if dup:
        return jsonify(error="duplicate", message=f"Already in this campaign as {dup['company']}.", lead_id=dup["id"]), 409
    lid = db.add_lead(conn(), source="manual", origin="uploaded", company=company or domain, website=website, domain=domain, email=email,
                      contact_name=data.get("contact_name"), city=data.get("city"), country=data.get("country"),
                      signal="Added by hand", campaign_id=cid)
    if not lid:
        return jsonify(error="duplicate", message="This lead already exists."), 409
    return jsonify(lead=dict(db.get_lead(conn(), lid))), 201


@bp.post("/leads/<int:lead_id>/audit")
@api_login_required
def lead_audit(lead_id):
    c = conn()
    lead = db.get_lead(c, lead_id) or abort(404)
    if lead["status"] in ("audited", "ready", "disqualified"):
        db.update_lead(c, lead_id, status="new")
        lead = db.get_lead(c, lead_id)
    auditor.audit_lead(c, lead, cfg())
    lead = db.get_lead(c, lead_id)
    return jsonify(lead=dict(lead), audit=db.latest_audit(c, lead_id), report_url=_report_url(lead))


@bp.post("/leads/<int:lead_id>/qualify")
@api_login_required
def lead_qualify(lead_id):
    c = conn()
    lead = db.get_lead(c, lead_id) or abort(404)
    if lead["status"] != "audited":
        return jsonify(error="not_audited", message="Run the audit first (only audited leads can be qualified)."), 400
    ok = qualifier.qualify_lead(c, lead, cfg())
    return jsonify(ok=ok, lead=dict(db.get_lead(c, lead_id)))


@bp.post("/leads/<int:lead_id>/notes")
@api_login_required
def note_add(lead_id):
    db.get_lead(conn(), lead_id) or abort(404)
    text = str(body().get("body", "")).strip()[:5000]
    if not text:
        return jsonify(error="empty"), 400
    conn().execute("INSERT INTO notes (lead_id, body, created_at) VALUES (?,?,?)", (lead_id, text, db.now()))
    conn().commit()
    return jsonify(notes=rows(conn().execute("SELECT * FROM notes WHERE lead_id=? ORDER BY id DESC", (lead_id,)))), 201


@bp.delete("/notes/<int:note_id>")
@api_login_required
def note_delete(note_id):
    conn().execute("DELETE FROM notes WHERE id=?", (note_id,))
    conn().commit()
    return jsonify(ok=True)


@bp.post("/leads/bulk")
@api_login_required
def leads_bulk():
    data = body()
    ids = [int(i) for i in data.get("ids", [])][:500]
    action = data.get("action")
    if not ids or action not in ("audit", "qualify", "delete", "status"):
        return jsonify(error="bad_request"), 400
    if action == "delete":
        for i in ids:
            _delete_lead(conn(), i)
        return jsonify(ok=True, done=len(ids))
    if action == "status":
        status = data.get("status")
        if status not in db.STATUSES:
            return jsonify(error="bad_status"), 400
        for i in ids:
            lead = db.get_lead(conn(), i)
            if lead:
                _set_status(conn(), lead, status, "bulk change in app")
        return jsonify(ok=True, done=len(ids))
    path = _app().app.config.get("DB_PATH")

    def work(progress):
        c, conf, done = conn(), cfg(), 0
        for n, i in enumerate(ids, 1):
            lead = db.get_lead(c, i)
            if not lead:
                continue
            progress(f"{n}/{len(ids)} {lead['company']}")
            if action == "audit":
                if lead["status"] in ("audited", "ready", "disqualified"):
                    db.update_lead(c, i, status="new")
                    lead = db.get_lead(c, i)
                auditor.audit_lead(c, lead, conf)
            elif lead["status"] == "audited":
                qualifier.qualify_lead(c, lead, conf)
            done += 1
        return {"processed": done}

    job = start_job(f"bulk_{action}", f"Bulk {action} ({len(ids)} leads)", work)
    if not job:
        return jsonify(error="busy", message=f"A bulk {action} is already running."), 409
    return jsonify(job=job), 202


# ------------------------------------------------------------------ hunter + auditor jobs
@bp.post("/hunter/run")
@api_login_required
def hunter_run():
    data = body()
    stop = _customer_paused()
    if stop:
        return stop
    sources = [s for s in data.get("sources", []) if s in ("maps", "job_boards", "hiring", "funding", "agency_reviews")]
    if not sources:
        return jsonify(error="no_sources", message="Pick at least one source."), 400
    cid = _campaign_arg(data.get("campaign_id"))
    if cid is False:
        return jsonify(error="bad_campaign", message="That campaign doesn't exist."), 400
    camp = campaigns.get(conn(), cid or campaigns.default_id(conn()))
    # the plan applies here exactly as on the campaign's Find leads button: the trial never searches (it gets
    # directory leads there), an expired plan finds nothing, and one press adds at most find_cap leads
    acct = (camp["account_id"] if camp else None) or db.account_id_of(conn())
    rules_ = plans.rules(conn(), acct, cfg())
    if rules_.get("search") is False:
        return jsonify(error="not_in_plan", message="On the trial, use Find leads on your campaign: it brings leads from "
                       "AdxLead's database."), 402
    cap = plans.find_cap(conn(), acct, cfg())
    if cap <= 0:
        return jsonify(error="plan", message="Your plan has no new leads left right now."), 402
    conf = campaigns.merged(cfg(), camp) if camp else cfg()
    for key in ("maps", "job_boards"):
        conf["hunter"].setdefault(key, {})
    if data.get("niches"):
        conf["hunter"]["maps"]["niches"] = [str(x).strip() for x in data["niches"] if str(x).strip()][:20]
    if data.get("cities"):
        conf["hunter"]["maps"]["cities"] = [str(x).strip() for x in data["cities"] if str(x).strip()][:20]
    if data.get("search_terms"):
        conf["hunter"]["job_boards"]["search_terms"] = [str(x).strip() for x in data["search_terms"] if str(x).strip()][:20]
    for s in sources:
        conf["hunter"].setdefault(s, {})["enabled"] = True
    auto = bool(data.get("audit", True))
    path = _app().app.config.get("DB_PATH")

    def work(progress):
        c = conn()
        progress("Searching " + ", ".join(sources))
        added = hunter._run_one(c, conf, sources, camp["id"] if camp else None, budget={"left": cap})
        out = {"new_leads": added}
        if auto and added:
            progress(f"Auditing {added} new leads")
            out["audited"] = auditor.run(c, conf, limit=300)
            progress("Qualifying")
            out["ready"] = qualifier.run(c, conf, limit=300)
        return out

    job = start_job("hunt", (f"{camp['name']}: " if camp and len(campaigns.all_campaigns(conn())) > 1 else "") + "Find leads: " + ", ".join(sources), work)
    if not job:
        return jsonify(error="busy", message="A lead search is already running."), 409
    return jsonify(job=job), 202


def _import_rows(text):
    reader = csv.DictReader(io.StringIO(text))
    alias = {
        "company": ["company", "company name", "business", "name", "client"],
        "website": ["website", "url", "domain", "site"],
        "email": ["email", "e-mail", "contact email"],
        "phone": ["phone", "telephone", "phone number"],
        "contact_name": ["contact", "contact name", "full name", "owner"],
        "city": ["city", "location"],
        "country": ["country"],
    }
    for raw in reader:
        low = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        row = {f: next((low[a] for a in names if low.get(a)), None) for f, names in alias.items()}
        yield row


@bp.post("/hunter/import")
@api_login_required
def hunter_import():
    f = request.files.get("file")
    if not f:
        return jsonify(error="no_file", message="Choose a CSV file."), 400
    cid = _campaign_arg(request.form.get("campaign_id"))
    if cid is False:
        return jsonify(error="bad_campaign", message="That campaign doesn't exist."), 400
    try:                                    # quarantine + scan first; nothing reaches the database before that
        data, fname = vault.receive(conn(), f, "leads_csv", session.get("user"), notify.owner)
    except vault.Rejected as exc:
        return jsonify(error="file_refused", message=exc.message), 400
    added = dup = bad = 0
    for row in _import_rows(data.decode("utf-8-sig", "replace")):
        website = net.normalize_url(row["website"]) if row["website"] else None
        domain = net.domain_of(website)
        if domain and net.is_platform(domain):
            website = domain = None
        company = row["company"] or domain
        if not company:
            bad += 1
            continue
        lid = db.add_lead(conn(), source="import", origin="uploaded", company=company, website=website, domain=domain,
                          email=(row["email"] or "").lower() or None, phone=row["phone"],
                          contact_name=row["contact_name"], city=row["city"], country=row["country"],
                          signal=f"Imported from {fname}"[:200], campaign_id=cid)
        if lid:
            added += 1
        else:
            dup += 1
    return jsonify(added=added, duplicates=dup, skipped=bad)


@bp.post("/auditor/run")
@api_login_required
def auditor_run():
    urls = [u.strip() for u in body().get("urls", []) if str(u).strip()][:200]
    if not urls:
        return jsonify(error="no_urls", message="Enter at least one website."), 400
    bad = []
    for u in urls:
        try:
            net.check_url(net.normalize_url(u))
        except net.BlockedURL:
            bad.append(u)
    if bad:
        return jsonify(error="blocked", message="These addresses are not allowed: " + ", ".join(bad[:5])), 400
    path = _app().app.config.get("DB_PATH")

    def work(progress):
        c, conf, ids = conn(), cfg(), []
        for n, u in enumerate(urls, 1):
            url = net.normalize_url(u)
            dom = net.domain_of(url)
            progress(f"{n}/{len(urls)} {dom}")
            lead = c.execute("SELECT * FROM leads WHERE domain=?", (dom,)).fetchone()
            if not lead:
                lid = db.add_lead(c, source="manual", company=dom, website=url, domain=dom, signal="Audited from the app")
                lead = db.get_lead(c, lid)
            elif lead["status"] in ("audited", "ready", "disqualified"):
                db.update_lead(c, lead["id"], status="new")
                lead = db.get_lead(c, lead["id"])
            auditor.audit_lead(c, lead, conf)
            ids.append(lead["id"])
        return {"audited": len(ids), "lead_ids": ids}

    job = start_job("audit", f"Audit {len(urls)} website(s)", work)
    if not job:
        return jsonify(error="busy", message="An audit run is already in progress."), 409
    return jsonify(job=job), 202


@bp.get("/audits")
@api_login_required
def audits_list():
    items = []
    for r in conn().execute(
            "SELECT l.id, l.campaign_id, l.company, l.domain, l.website, l.email, l.status, l.score, l.audit_token, l.audit_views, "
            "a.issues, a.facts, a.created_at AS audited_at FROM leads l JOIN audits a ON a.id = "
            "(SELECT MAX(id) FROM audits WHERE lead_id=l.id) ORDER BY a.id DESC LIMIT 300"):
        d = dict(r)
        d["issues"] = json.loads(d["issues"])
        d["facts"] = json.loads(d["facts"])
        d["report_url"] = _report_url(r)
        items.append(d)
    return jsonify(items=items)


# ------------------------------------------------------------------ inbox + messages
def _camp_param():
    try:
        return int(request.args.get("campaign") or 0)
    except ValueError:
        return 0


@bp.get("/inbox")
@api_login_required
def inbox():
    box = request.args.get("box", "all")
    if box not in INBOX_BOXES:
        abort(400)
    c = conn()
    convs = []
    for r in c.execute("SELECT l.id AS lead_id, l.company, l.email, l.contact_name, l.status, MAX(m.id) AS last_id "
                       "FROM messages m JOIN leads l ON l.id=m.lead_id WHERE m.kind='inbound' AND (? = 0 OR l.campaign_id = ?) "
                       "GROUP BY l.id ORDER BY last_id DESC LIMIT 300", (_camp_param(), _camp_param())):
        last = c.execute("SELECT * FROM messages WHERE id=?", (r["last_id"],)).fetchone()
        pending = c.execute("SELECT id, status, note FROM messages WHERE lead_id=? AND kind='reply' AND "
                            "status IN ('escalated','draft','approved') ORDER BY id DESC LIMIT 1", (r["lead_id"],)).fetchone()
        item = {**dict(r), "category": last["category"], "subject": last["subject"], "snippet": (last["body"] or "")[:160],
                "received_at": last["created_at"], "pending_reply": dict(pending) if pending else None}
        cats = INBOX_BOXES[box]
        if cats == "approval":
            if not pending or pending["status"] not in ("escalated", "draft"):
                continue
        elif cats and item["category"] not in cats:
            continue
        convs.append(item)
    return jsonify(items=convs)


@bp.get("/inbox/counts")
@api_login_required
def inbox_counts():
    c = conn()
    cp = _camp_param()
    inc = "(? = 0 OR lead_id IN (SELECT id FROM leads WHERE campaign_id = ?))"
    out = {"approval": c.execute(f"SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='reply' AND status IN ('escalated','draft') AND {inc}", (cp, cp)).fetchone()[0]}
    latest = c.execute(f"SELECT m.category FROM messages m WHERE m.id IN (SELECT MAX(id) FROM messages WHERE kind='inbound' AND {inc} GROUP BY lead_id)", (cp, cp)).fetchall()
    cats = [r[0] for r in latest]
    out["all"] = len(cats)
    for k, v in INBOX_BOXES.items():
        if isinstance(v, list):
            out[k] = sum(1 for x in cats if x in v)
    return jsonify(out)


@bp.post("/messages/<int:msg_id>")
@api_login_required
def message_action(msg_id):
    c = conn()
    m = c.execute("SELECT * FROM messages WHERE id=?", (msg_id,)).fetchone() or abort(404)
    if m["status"] not in ("draft", "approved", "escalated"):
        return jsonify(error="already_sent", message="This email was already sent or skipped."), 409
    data = body()
    action = data.get("action")
    status = {"approve": "approved", "save": m["status"], "skip": "skipped"}.get(action)
    if not status:
        return jsonify(error="bad_action"), 400
    subject = str(data.get("subject", m["subject"]) or "")[:300]
    text = str(data.get("body", m["body"]) or "")[:20000]
    banned = [p for p in cfg()["offer"].get("banned_phrases", []) if p.lower() in f"{subject} {text}".lower()]
    if action == "approve" and banned:
        return jsonify(error="banned_phrase", message=f"Contains a banned phrase: {banned[0]}"), 400
    c.execute("UPDATE messages SET subject=?, body=?, status=?, scheduled_at=CASE WHEN ?='approved' AND kind='reply' "
              "THEN NULL ELSE scheduled_at END WHERE id=?", (subject, text, status, status, msg_id))
    c.commit()
    db.log_event(c, m["lead_id"], f"message_{action}", subject)
    sent = _send_reply_now(c, msg_id) if action == "approve" and m["kind"] == "reply" else False
    return jsonify(sent=sent, message=dict(c.execute("SELECT * FROM messages WHERE id=?", (msg_id,)).fetchone()))


@bp.post("/leads/<int:lead_id>/reply")
@api_login_required
def reply_create(lead_id):
    """Write your own reply to the latest inbound message (queued like an approved reply)."""
    c = conn()
    lead = db.get_lead(c, lead_id) or abort(404)
    last = c.execute("SELECT * FROM messages WHERE lead_id=? AND kind='inbound' ORDER BY id DESC LIMIT 1", (lead_id,)).fetchone()
    if not last:
        return jsonify(error="no_inbound", message="There is no reply to answer yet."), 400
    text = str(body().get("body", "")).strip()
    if not text:
        return jsonify(error="empty"), 400
    from ..writer import short_signature
    subject = last["subject"] if (last["subject"] or "").lower().startswith("re:") else f"Re: {last['subject']}"
    c.execute("UPDATE messages SET status='skipped' WHERE lead_id=? AND kind='reply' AND status IN ('escalated','draft')", (lead_id,))
    mid = db.add_message(c, lead_id, "reply", subject, text + short_signature(cfg()["offer"]), status="approved",
                         in_reply_to=last["message_id"])
    db.log_event(c, lead_id, "message_written", subject)
    sent = _send_reply_now(c, mid) if body().get("now", True) else False
    return jsonify(sent=sent, message=dict(c.execute("SELECT * FROM messages WHERE id=?", (mid,)).fetchone())), 201


def _send_reply_now(c, mid):
    """The user pressed Send: the reply goes at once. On any failure it stays queued for the next run."""
    from .. import mailer
    try:
        return mailer.send_now(c, cfg(), mid)
    except Exception as exc:  # noqa: BLE001
        log.warning("send now failed for message %s: %s", mid, type(exc).__name__)
        return False


# ------------------------------------------------------------------ campaign (the email sequence)
@bp.get("/campaign")
@api_login_required
def campaign():
    """Email numbers for one campaign (?campaign=id) or all of them."""
    c = conn()
    cp = _camp_param()
    camp = campaigns.get(c, cp) if cp else None
    if cp and not camp:
        abort(404)
    ins = " AND lead_id IN (SELECT id FROM leads WHERE campaign_id=?)" if cp else ""
    lw = " AND campaign_id=?" if cp else ""
    p = (cp,) if cp else ()
    one = lambda sql, params=(): c.execute(sql, (*params, *p)).fetchone()[0]
    steps = []
    for step, label in ((1, "Email 1 (audit)"), (2, "Follow-up"), (4, "Last follow-up"), (5, "Check-in")):
        sent = one(f"SELECT COUNT(*) FROM messages WHERE step=? AND kind IN ('first','followup','nurture') AND status='sent'{ins}", (step,))
        steps.append({"step": step, "label": label, "sent": sent,
                      "queued": one(f"SELECT COUNT(*) FROM messages WHERE step=? AND kind IN ('first','followup','nurture') "
                                    f"AND status IN ('approved','draft'){ins}", (step,))})
    stats = {
        "recipients": one(f"SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='first'{ins}"),
        "sent": one(f"SELECT COUNT(*) FROM messages WHERE status='sent' AND kind IN ('first','followup','nurture'){ins}"),
        "bounced": one(f"SELECT COUNT(*) FROM leads WHERE status='bounced'{lw}"),
        "replies": one(f"SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='inbound'{ins}"),
        "unsubscribed": one(f"SELECT COUNT(*) FROM leads WHERE status='unsubscribed'{lw}"),
        "interested": one(f"SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='inbound' AND category='interested'{ins}"),
        "in_sequence": one(f"SELECT COUNT(*) FROM leads WHERE status='in_sequence'{lw}"),
    }
    stats["delivered"] = max(stats["sent"] - stats["bounced"], 0)
    conf = campaigns.merged(cfg(), camp) if camp else cfg()
    boxes = mailboxes.for_campaign(c, camp) if camp else mailboxes.all_mailboxes(c)
    sc = conf.get("sending", {})
    qw = "m.status IN ('approved','draft','escalated') AND m.kind IN ('first','followup','nurture')" + (" AND l.campaign_id=?" if cp else "")
    return jsonify(
        stats=stats, steps=steps, autopilot=cfg().get("autopilot", True), paused=db.autopilot_paused(c),
        campaign=campaigns.info(camp) if camp else None,
        sending={"daily_limit": cfg().get("sending", {}).get("daily_limit"), "cap_today": sum(mailboxes.daily_cap(c, b, cfg()) for b in boxes),
                 "sent_today": sum(mailboxes.sent_today(c, b) for b in boxes),
                 "mailboxes": [{"id": b["id"], "label": b["label"] or mailboxes.address(b), "sent_today": mailboxes.sent_today(c, b),
                                "cap_today": mailboxes.daily_cap(c, b, cfg()), "status": b["status"]} for b in boxes],
                 "window": f"{sc.get('window_start', '09:00')}-{sc.get('window_end', '11:30')}", "weekdays_only": sc.get("weekdays_only", True),
                 "followup_days": sequencer.gaps_of(conf.get("sequence", {}).get("followup_days"))},
        queue=_message_rows(qw, p, limit=200),
    )


@bp.post("/autopilot")
@api_login_required
def autopilot():
    paused = bool(body().get("paused"))
    db.set_setting(conn(), "autopilot_paused", "1" if paused else "0")
    db.log_event(conn(), None, "autopilot_paused" if paused else "autopilot_resumed", session.get("user"))
    return jsonify(paused=paused)


@bp.post("/run/<what>")
@api_login_required
def run_now(what):
    from .. import cli
    stop = _customer_paused()
    if stop:
        return stop
    path = _app().app.config.get("DB_PATH")
    if what == "work":
        job = start_job("work", "Check inbox + send due emails", lambda p: cli.work(conn(), cfg()))
    elif what == "find":
        job = start_job("hunt", "Find + audit + qualify (all sources)", lambda p: cli.find_and_prepare(conn(), cfg()),
                        queued=("find_all", {}))
    else:
        abort(404)
    if not job:
        return jsonify(error="busy", message="Already running."), 409
    return jsonify(job=job), 202


# ------------------------------------------------------------------ pipeline
@bp.get("/pipeline")
@api_login_required
def pipeline():
    c = conn()
    draft_leads = {r[0] for r in c.execute("SELECT lead_id FROM deals WHERE status='draft'")}
    values, billing = {}, {}
    for r in c.execute("SELECT lead_id, quote, payment_meta FROM deals WHERE id IN (SELECT MAX(id) FROM deals GROUP BY lead_id)"):
        values[r["lead_id"]] = json.loads(r["quote"])["first_payment"]
        billing[r["lead_id"]] = json.loads(r["payment_meta"] or "{}").get("billing_state")
    nxt = {r[0]: r[1] for r in c.execute("SELECT lead_id, MIN(scheduled_at) FROM messages WHERE status='approved' GROUP BY lead_id")}
    cols = {s: [] for s, _, _ in STAGES}
    status_to_stage = {st: s for s, _, sts in STAGES for st in sts}
    q = request.args.get("q", "").strip().lower()
    cp = _camp_param()
    for r in c.execute("SELECT id, company, contact_name, email, status, score, source, campaign_id, updated_at, audit_views FROM leads "
                       "WHERE status NOT IN ('disqualified','skipped','bounced','unsubscribed','nurture') AND (? = 0 OR campaign_id = ?) "
                       "ORDER BY updated_at DESC LIMIT 2000", (cp, cp)):
        d = dict(r)
        if q and q not in (d["company"] or "").lower() and q not in (d["email"] or "").lower():
            continue
        stage = "proposal_pending" if d["id"] in draft_leads and d["status"] in ("interested", "meeting_booked", "replied") \
            else status_to_stage.get(d["status"])
        if not stage:
            continue
        d.update(stage=stage, deal_value=values.get(d["id"]), next_followup=nxt.get(d["id"]), billing_state=billing.get(d["id"]))
        if len(cols[stage]) < 200:
            cols[stage].append(d)
    names = {}
    if cp:
        camp = campaigns.get(c, cp)
        names = _words.stage_labels(goals.words_for(json.loads(camp["settings"] or "{}"))) if camp else {}
    return jsonify(columns=[{"id": s, "label": names.get(s, l), "droppable": s in DROP_TARGETS, "items": cols[s]} for s, l, _ in STAGES],
                   lost_reasons=[{"id": k, "label": v} for k, v in _words.REASONS.items() if k not in ("crm", "no_reply")])


@bp.post("/pipeline/move")
@api_login_required
def pipeline_move():
    data = body()
    lead = db.get_lead(conn(), int(data.get("lead_id", 0))) or abort(404)
    stage = data.get("stage")
    if stage not in DROP_TARGETS:
        return jsonify(error="not_allowed", message="Leads can't be moved to this stage by hand."), 400
    _set_status(conn(), lead, DROP_TARGETS[stage], "moved on pipeline", data.get("lost_reason"))
    return jsonify(lead=dict(db.get_lead(conn(), lead["id"])))


# ------------------------------------------------------------------ deals / proposals
def _quote_args(data):
    items = [{"id": str(i.get("id")), "qty": float(i.get("qty") or 1)} for i in data.get("items", []) if i.get("id")]
    roles = [{"role": r.get("role"), "seats": int(r.get("seats", 1))} for r in data.get("roles", [])
             if r.get("role") in pricing.PREVIOUS_HOURLY and int(r.get("seats", 1)) > 0]
    if items:
        return dict(items=items, roles=[], package=None, billing=None, partner_code=False, extra=float(data.get("extra_discount") or 0))
    if not roles:
        raise ValueError("Pick at least one role.")
    return dict(roles=roles, package=data.get("package") or cfg()["deals"].get("default_package", "growth"),
                billing=data.get("billing") or cfg()["deals"].get("default_billing", "monthly"),
                partner_code=bool(data.get("partner_code")), extra=float(data.get("extra_discount") or 0), items=None)


@bp.post("/deals/quote")
@api_login_required
def deal_quote():
    data = body()
    lead = db.get_lead(conn(), int(data["lead_id"])) if data.get("lead_id") else None
    try:
        a = _quote_args(data)
        if lead is not None:
            q = deals.build_quote(conn(), lead, cfg(), a["roles"], a["package"], a["billing"], a["partner_code"], a["extra"], a["items"])
        else:
            q = pricing.quote(a["roles"], a["package"], a["billing"], new_client=True, partner_code=a["partner_code"],
                              extra_discount_percent=a["extra"], max_extra_discount=cfg()["deals"].get("max_extra_discount", 0))
    except deals.NoPriceList as exc:
        return jsonify(error="no_price_list", message=str(exc)), 409
    except (ValueError, KeyError) as exc:
        return jsonify(error="bad_request", message=str(exc)), 400
    return jsonify(quote=q)


@bp.get("/deals")
@api_login_required
def deals_list():
    status = request.args.get("status")
    return jsonify(items=_deal_rows("d.status=?", (status,), 300) if status else _deal_rows(limit=300))


@bp.post("/deals")
@api_login_required
def deal_create():
    data = body()
    lead = db.get_lead(conn(), int(data.get("lead_id", 0))) or abort(404)
    acct = db.account_of(conn(), lead)
    limit = plans.rules(conn(), acct, cfg()).get("proposals")
    if limit is not None and conn().execute("SELECT COUNT(*) FROM deals d JOIN leads l ON l.id=d.lead_id JOIN campaigns c ON c.id=l.campaign_id "
                                            "WHERE c.account_id=?", (acct,)).fetchone()[0] >= limit:
        return jsonify(error="not_in_plan", message=f"Your trial includes {limit} proposals. Upgrade to send more."), 402
    try:
        a = _quote_args(data)
    except ValueError as exc:
        return jsonify(error="bad_request", message=str(exc)), 400
    try:
        did = deals.create_proposal(conn(), lead["id"], a["roles"], cfg(), a["package"], a["billing"],
                                    str(data.get("notes", ""))[:5000], a["partner_code"], a["extra"], a["items"])
    except deals.NoPriceList as exc:
        return jsonify(error="no_price_list", message=str(exc)), 409
    except ValueError as exc:
        return jsonify(error="bad_request", message=str(exc)), 400
    if data.get("scope"):
        conn().execute("UPDATE deals SET scope=? WHERE id=?", (str(data["scope"])[:8000], did))
        conn().commit()
    return jsonify(deal=_deal_detail(did)), 201


def _deal_detail(did):
    d = deals.get_deal(conn(), did) or abort(404)
    lead = db.get_lead(conn(), d["lead_id"])
    d["url"] = deals.proposal_url(d, campaigns.for_lead(conn(), cfg(), lead))
    d["lead"] = dict(lead)
    return d


@bp.get("/deals/<int:did>")
@api_login_required
def deal_get(did):
    return jsonify(deal=_deal_detail(did))


@bp.patch("/deals/<int:did>")
@api_login_required
def deal_update(did):
    d = deals.get_deal(conn(), did) or abort(404)
    if d["status"] != "draft":
        return jsonify(error="not_draft", message="Only draft proposals can be edited."), 409
    data = body()
    if "scope" in data:
        conn().execute("UPDATE deals SET scope=? WHERE id=?", (str(data["scope"])[:8000], did))
    if data.get("roles") or data.get("items"):
        try:
            a = _quote_args(data)
            q = deals.build_quote(conn(), db.get_lead(conn(), d["lead_id"]), cfg(), a["roles"], a["package"], a["billing"],
                                  a["partner_code"], a["extra"], a["items"])
        except ValueError as exc:
            return jsonify(error="bad_request", message=str(exc)), 400
        q["valid_until"] = d["quote"].get("valid_until")
        conn().execute("UPDATE deals SET quote=? WHERE id=?", (json.dumps(q), did))
    if "notes" in data:
        conn().execute("UPDATE deals SET notes=? WHERE id=?", (str(data["notes"])[:5000], did))
    conn().commit()
    return jsonify(deal=_deal_detail(did))


@bp.post("/deals/<int:did>/send")
@api_login_required
def deal_send(did):
    d = deals.get_deal(conn(), did) or abort(404)
    if d["status"] != "draft":
        return jsonify(error="not_draft", message="This proposal was already sent."), 409
    if body().get("confirm") is not True:
        return jsonify(error="confirm_required", message="Confirm before sending."), 400
    try:
        url = deals.send_proposal(conn(), did, cfg())
    except Exception as exc:
        return jsonify(error="payment_link_failed", message=f"Could not create the payment link: {exc}. Check the payment settings of this campaign."), 502
    return jsonify(deal=_deal_detail(did), payment_url=url)


@bp.post("/deals/<int:did>/paid")
@api_login_required
def deal_paid(did):
    d = deals.get_deal(conn(), did) or abort(404)
    if d["status"] != "sent":
        return jsonify(error="not_sent"), 409
    deals.mark_won(conn(), d, cfg(), "marked paid in app")
    return jsonify(deal=_deal_detail(did))


# ------------------------------------------------------------------ reports
@bp.get("/reports")
@api_login_required
def reports():
    days = min(max(int(request.args.get("days", 30)), 1), 365)
    since = iso(now() - timedelta(days=days))
    c = conn()
    by_source = []
    for src in [r[0] for r in c.execute("SELECT DISTINCT source FROM leads")]:
        one = lambda sql: c.execute(sql, (src, since)).fetchone()[0]
        by_source.append({
            "source": src,
            "found": one("SELECT COUNT(*) FROM leads WHERE source=? AND created_at>=?"),
            "contacted": one("SELECT COUNT(DISTINCT m.lead_id) FROM messages m JOIN leads l ON l.id=m.lead_id WHERE l.source=? AND m.kind='first' AND m.status='sent' AND m.sent_at>=?"),
            "replied": one("SELECT COUNT(DISTINCT m.lead_id) FROM messages m JOIN leads l ON l.id=m.lead_id WHERE l.source=? AND m.kind='inbound' AND m.created_at>=?"),
            "interested": one("SELECT COUNT(DISTINCT m.lead_id) FROM messages m JOIN leads l ON l.id=m.lead_id WHERE l.source=? AND m.kind='inbound' AND m.category='interested' AND m.created_at>=?"),
            "won": one("SELECT COUNT(*) FROM deals d JOIN leads l ON l.id=d.lead_id WHERE l.source=? AND d.status='paid' AND d.paid_at>=?"),
        })
    revenue = _daily("SELECT substr(paid_at,1,10) d, SUM(json_extract(quote,'$.first_payment')) FROM deals WHERE status='paid' AND paid_at >= ? GROUP BY d",
                     min(days, 180))
    cats = rows(c.execute("SELECT category, COUNT(*) n FROM messages WHERE kind='inbound' AND created_at>=? GROUP BY category", (since,)))
    by_campaign = []
    for camp in campaigns.all_campaigns(c):
        one = lambda sql: c.execute(sql, (camp["id"], since)).fetchone()[0]
        lq = "SELECT id FROM leads WHERE campaign_id=?"
        by_campaign.append({"id": camp["id"], "name": camp["name"],
            "found": one("SELECT COUNT(*) FROM leads WHERE campaign_id=? AND created_at>=?"),
            "contacted": one(f"SELECT COUNT(DISTINCT lead_id) FROM messages WHERE lead_id IN ({lq}) AND kind='first' AND status='sent' AND sent_at>=?"),
            "replied": one(f"SELECT COUNT(DISTINCT lead_id) FROM messages WHERE lead_id IN ({lq}) AND kind='inbound' AND created_at>=?"),
            "interested": one(f"SELECT COUNT(DISTINCT lead_id) FROM messages WHERE lead_id IN ({lq}) AND kind='inbound' AND category='interested' AND created_at>=?"),
            "won": one(f"SELECT COUNT(*) FROM deals WHERE lead_id IN ({lq}) AND status='paid' AND paid_at>=?")})
    return jsonify(days=days, series=_series(min(days, 180)), by_source=by_source, by_campaign=by_campaign, revenue=revenue,
                   reply_categories=cats, funnel=_funnel(), daily_summary=report.build(c),
                   attribution=insights.attribution(c, days=max(days, 30), now=now()), icp=insights.icp(c, cfg()),
                   weekly_report=(db.get_setting(c, "weekly_report") or "on") != "off",
                   weekly_report_at=db.get_setting(c, "weekly_report_sent_at"))


@bp.put("/reports/weekly")
@api_login_required
def reports_weekly():
    """Turn the weekly summary email on or off for this account."""
    on = bool((request.get_json(silent=True) or {}).get("on"))
    db.set_setting(conn(), "weekly_report", "on" if on else "off")
    return jsonify(weekly_report=on)


@bp.get("/reports/weekly/preview")
@api_login_required
def reports_weekly_preview():
    return jsonify(text=insights.weekly(conn(), cfg(), now()))


# ------------------------------------------------------------------ campaigns (one per website/offer)
MOVABLE = ("new", "audited", "ready", "disqualified", "lost", "nurture", "skipped")


def _list(v, n=30, size=120):
    if isinstance(v, str):
        v = v.replace(",", "\n").splitlines()
    return [str(x).strip()[:size] for x in (v or []) if str(x).strip()][:n]


def _url_ok(v):
    return not v or v.startswith(("https://", "http://"))


def _num(v, lo, hi):
    if v in (None, ""):
        return None
    n = int(float(v))
    if not lo <= n <= hi:
        raise ValueError(f"{n} is outside {lo}-{hi}")
    return n


def _reply_boxes(ids, single=None):
    """The campaign's hot leads mailboxes. Empty = every hot leads mailbox from Mailboxes."""
    if not isinstance(ids, list):
        ids = [] if ids in (None, "") else [ids]
    if not ids and single not in (None, "", 0, "0"):
        ids = [single]
    out = []
    for v in ids[:20]:
        try:
            mid = int(v)
        except (TypeError, ValueError):
            raise ValueError("Pick hot leads mailboxes from the list.")
        if not mailboxes.get(conn(), mid):
            raise ValueError("That hot leads mailbox doesn't exist.")
        if mid not in out:
            out.append(mid)
    return out


def _clean_settings(data):
    """Whitelist + type-check the campaign settings the app sends."""
    o = data.get("offer") or {}
    offer = {k: str(o.get(k) or "").strip()[:1500] for k in campaigns.OFFER_KEYS if k != "proof_points"}
    offer["proof_points"] = [str(x).strip()[:300] for x in (o.get("proof_points") or []) if str(x).strip()][:12]
    offer["banned_phrases"] = [str(x).strip()[:120] for x in (o.get("banned_phrases") or []) if str(x).strip()][:50]
    for k in ("website", "booking_link"):
        if not _url_ok(offer[k]):
            raise ValueError(f"{k.replace('_', ' ').capitalize()} must start with https://")
    h = data.get("hunter") or {}
    hunter = {"maps": {"niches": _list((h.get("maps") or {}).get("niches")), "cities": [str(x).strip()[:120] for x in ((h.get("maps") or {}).get("cities") or []) if str(x).strip()][:30]},
              "job_boards": {"search_terms": _list((h.get("job_boards") or {}).get("search_terms")),
                             "countries": [c.upper()[:2] for c in _list((h.get("job_boards") or {}).get("countries"), 10)]},
              "hiring": {"keywords": _list((h.get("hiring") or {}).get("keywords"))},
              "funding": {"enabled": bool((h.get("funding") or {}).get("enabled"))},
              "agency_reviews": {"enabled": bool((h.get("agency_reviews") or {}).get("enabled"))},
              "daily_leads": _num(h.get("daily_leads"), 0, 2000), "daily_auto": bool(h.get("daily_auto"))}
    q, seq, snd = data.get("qualifier") or {}, data.get("sequence") or {}, data.get("sending") or {}
    days = [_num(d, 1, 60) for d in (seq.get("followup_days") or []) if d not in (None, "")][:3]
    return {"offer": offer, "hunter": hunter,
            "qualifier": {"ideal_customer": str(q.get("ideal_customer") or "").strip()[:1500], "min_score": _num(q.get("min_score"), 0, 100)},
            "sequence": {"followup_days": days if len(days) == 2 else []},
            "sending": {"daily_limit": _num(snd.get("daily_limit"), 1, 500), "from_name": str(snd.get("from_name") or "").strip()[:100],
                        "gap_minutes": _num(snd.get("gap_minutes"), 1, 30),
                        "verify_strict": bool(snd.get("verify_strict")),
                        "window": snd.get("window") if snd.get("window") in campaigns.WINDOWS else None,
                        "reply_mailbox_ids": _reply_boxes(snd.get("reply_mailbox_ids"), snd.get("reply_mailbox_id")),
                        "link_domain": links.clean(snd.get("link_domain"))},
            "auditor": {"checks": [x for x in ((data.get("auditor") or {}).get("checks") or []) if x in auditor.ALL_CHECKS]},
            "interest": booking.clean(data.get("interest")),
            "words": _words.clean(data.get("words")),
            "formats": formats.clean(data.get("formats")),
            "goal": goals.clean(data.get("goal")),
            "inbound": _clean_inbound(data.get("inbound")),
            "exclude": leadrules.clean(data.get("exclude"))}


def _clean_inbound(d):
    """Inbound reply mode, Direct proposal switch and the links a goal needs (all the user's own)."""
    d = d if isinstance(d, dict) else {}
    form_link = str(d.get("form_link") or "").strip()[:500]
    if form_link and not form_link.startswith("https://"):
        raise ValueError("The registration / form link must start with https://")
    return {"reply_mode": d.get("reply_mode") if d.get("reply_mode") in inbound.REPLY_MODES else "first10",
            "direct_proposal": bool(d.get("direct_proposal")), "form_link": form_link,
            "address": " ".join(str(d.get("address") or "").split())[:300]}


def _clean_payment(data, old):
    provider = data.get("provider") or ""
    if provider and provider not in payments.PROVIDERS:
        raise ValueError("Unknown payment option.")
    out = {"provider": provider, "link_url": str(data.get("link_url") or "").strip()[:500],
           "instructions": str(data.get("instructions") or "").strip()[:2000],
           "razorpay_key_id": str(data.get("razorpay_key_id") or "").strip()[:100]}
    if provider == "link" and not out["link_url"].startswith("https://"):
        raise ValueError("The payment link must start with https://")
    if provider == "manual" and not out["instructions"]:
        raise ValueError("Write how the client should pay (bank details or other instructions).")
    for k in ("razorpay_key_secret", "stripe_secret", "razorpay_webhook_secret", "stripe_webhook_secret"):
        new = str(data.get(k) or "").strip()
        out[k] = crypto.encrypt(new) if new else ("" if data.get(f"clear_{k}") else old.get(k, ""))
    if provider == "stripe" and not out["stripe_secret"]:
        raise ValueError("Add the Stripe secret key (starts with sk_).")
    return out


def _payment_changed(data, old):
    """True when this payment body would change anything saved (a new or cleared secret, provider, link, bank text)."""
    data = data if isinstance(data, dict) else {}
    secrets_ = ("razorpay_key_secret", "stripe_secret", "razorpay_webhook_secret", "stripe_webhook_secret")
    if any(str(data.get(k) or "").strip() or data.get(f"clear_{k}") for k in secrets_):
        return True
    return any(str(data.get(k) or "").strip() != str(old.get(k) or "").strip()
               for k in ("provider", "link_url", "instructions", "razorpay_key_id"))


def _unreadable(v):
    try:
        crypto.decrypt(v)
        return False
    except crypto.SecretUnreadable:
        return True


def _mailbox_out(row):
    c = conn()
    main = bool(row["is_main"])
    return {"id": row["id"], "is_main": main, "label": row["label"] or ("Main mailbox" if main else mailboxes.address(row)),
            "address": mailboxes.address(row) or "", "from_name": (env("FROM_NAME") if main else row["from_name"]) or "",
            "from_email": row["from_email"] or "", "smtp_host": (env("SMTP_HOST") if main else row["smtp_host"]) or "",
            "smtp_port": row["smtp_port"] or "", "smtp_user": (env("SMTP_USER") if main else row["smtp_user"]) or "",
            "imap_host": row["imap_host"] or "", "imap_port": row["imap_port"] or "", "daily_limit": row["daily_limit"],
            "status": row["status"], "role": mailboxes.role(row), "configured": bool(env("SMTP_HOST") and env("SMTP_USER")) if main else bool(row["smtp_host"] and row["smtp_password"]),
            "password_set": bool(row["smtp_password"]), "password_unreadable": bool(row["smtp_password"]) and _unreadable(row["smtp_password"]),
            "sent_today": mailboxes.sent_today(c, row), "cap_today": mailboxes.daily_cap(c, row, cfg()),
            "campaigns": mailboxes.used_by(c, row["id"]), "health": mailboxes.health(row),
            "pause_reason": row["pause_reason"] or "", "bounces": dict(zip(("sent", "bounced"), mailboxes.bounce_stats(c, row))),
            "bounce_limit": {"rate": mailboxes.BOUNCE_MAX_RATE, "min_sent": mailboxes.BOUNCE_MIN_SENT, "days": mailboxes.BOUNCE_DAYS},
            "inbound_campaign_id": row["inbound_campaign_id"] if "inbound_campaign_id" in row.keys() else None,
            "in_plan": mailboxes.in_plan(c, row)}


def _campaign_out(camp, with_stats=False):
    c = conn()
    pay = campaigns.payment(camp)
    out = {**campaigns.info(camp), "settings": campaigns._json(camp["settings"]), "created_at": camp["created_at"],
           "playbook": campaigns.merged(cfg(), camp).get("playbook"), "profile": _profile(c, camp["profile_id"]),
           "mailbox_ids": json.loads(camp["mailbox_ids"] or "[]"), "price_list": campaigns.price_list(camp),
           "payment": {"provider": pay.get("provider", ""), "link_url": pay.get("link_url", ""), "instructions": pay.get("instructions", ""),
                       "razorpay_key_id": pay.get("razorpay_key_id", ""), "razorpay_secret_set": bool(pay.get("razorpay_key_secret")),
                       "stripe_secret_set": bool(pay.get("stripe_secret")),
                       "stripe_webhook_set": bool(pay.get("stripe_webhook_secret")), "razorpay_webhook_set": bool(pay.get("razorpay_webhook_secret")),
                       "webhook_urls": {p_: f"{links.base(campaigns.merged(cfg(), camp))}/webhooks/{p_}/"
                                        f"{'' if not db.is_tenant(conn()) else str(db.account_id_of(conn())) + '/'}{camp['id']}" for p_ in ("stripe", "razorpay")},
                       "effective": payments.settings_for(cfg(), camp)["provider"]}}
    out["format_stats"] = formats.stats(c, camp["id"])
    out["formats_approved"] = bool(formats.approved(campaigns.merged(cfg(), camp)))
    out["interest_effective"] = booking.settings_for(campaigns.with_plan(c, campaigns.merged(cfg(), camp), camp))["mode"]
    if with_stats:
        one = lambda sql: c.execute(sql, (camp["id"],)).fetchone()[0]
        lq = "SELECT id FROM leads WHERE campaign_id=?"
        boxes = mailboxes.for_campaign(c, camp)
        lcfg = campaigns.merged(cfg(), camp)
        out["stats"] = {
            "leads": one("SELECT COUNT(*) FROM leads WHERE campaign_id=?"),
            "in_sequence": one("SELECT COUNT(*) FROM leads WHERE campaign_id=? AND status='in_sequence'"),
            "sent": one(f"SELECT COUNT(*) FROM messages WHERE status='sent' AND kind IN ('first','followup','nurture') AND lead_id IN ({lq})"),
            "replies": one(f"SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='inbound' AND lead_id IN ({lq})"),
            "interested": one(f"SELECT COUNT(DISTINCT lead_id) FROM messages WHERE kind='inbound' AND category='interested' AND lead_id IN ({lq})"),
            "won": one(f"SELECT COUNT(*) FROM deals WHERE status='paid' AND lead_id IN ({lq})"),
            "revenue": one(f"SELECT COALESCE(SUM(json_extract(quote,'$.first_payment')),0) FROM deals WHERE status='paid' AND lead_id IN ({lq})"),
            "sent_today": sum(mailboxes.sent_today(c, b) for b in boxes), "cap_today": sum(mailboxes.daily_cap(c, b, cfg()) for b in boxes),
        }
        out["mailboxes"] = [{"id": b["id"], "label": b["label"] or mailboxes.address(b), "is_main": bool(b["is_main"])} for b in boxes]
        hs = lcfg.get("hunter", {})
        out["sources_on"] = [src for src in campaigns.SOURCES if hs.get(src, {}).get("enabled", True)]
        out["autopilot"] = lcfg.get("autopilot", True)
    return out


@bp.get("/campaigns")
@api_login_required
def campaigns_list():
    c = conn()
    return jsonify(items=[_campaign_out(x, True) for x in campaigns.all_campaigns(c)],
                   main={k: (cfg().get("offer", {}).get(k) or "") for k in campaigns.OFFER_KEYS if k != "proof_points"},
                   mailboxes=[_mailbox_out(m) for m in mailboxes.all_mailboxes(c)],
                   autopilot=cfg().get("autopilot", True), max_extra_discount=cfg().get("deals", {}).get("max_extra_discount", 0),
                   ai=llm.available(), currencies=list(pricing.CURRENCIES), billing=pricing.BILLING,
                   checks={"groups": auditor.CHECKS, "labels": auditor.CHECK_LABELS})


@bp.get("/campaigns/<int:cid>")
@api_login_required
def campaign_get(cid):
    camp = campaigns.get(conn(), cid) or abort(404)
    return jsonify(campaign=_campaign_out(camp, True))


def _profile(c, pid=None, account_id=None):
    account_id = account_id or db.account_id_of(c)     # a customer's own profiles (was always account 1)
    row = c.execute("SELECT * FROM business_profiles WHERE id=? AND account_id=?", (pid, account_id)).fetchone() if pid else None
    row = row or c.execute("SELECT * FROM business_profiles WHERE account_id=? ORDER BY id LIMIT 1", (account_id,)).fetchone()
    if not row:
        return None
    return {"id": row["id"], "name": row["name"], "website": row["website"] or "", **playbook.clean_profile(json.loads(row["data"] or "{}"))}


def _save_profile(c, data, pid=None, name="", account_id=None):
    """One business profile per business; every campaign of it reuses the answers."""
    account_id = account_id or db.account_id_of(c)
    data = data or {}
    clean = playbook.clean_profile(data)
    website = str(data.get("website") or "").strip()[:300]
    existing = _profile(c, pid or data.get("id"), account_id)
    if existing:
        merged = {**{k: existing.get(k, "") for k in playbook.PROFILE_KEYS}, **{k: v for k, v in clean.items() if v}}
        c.execute("UPDATE business_profiles SET website=COALESCE(NULLIF(?, ''), website), data=?, updated_at=? WHERE id=?",
                  (website, json.dumps(merged), db.now(), existing["id"]))
        return existing["id"]
    plans.check(c, "business_profiles", account_id)
    return c.execute("INSERT INTO business_profiles (account_id, name, website, data, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                     (account_id, str(data.get("name") or name or "My business")[:120], website, json.dumps(clean), db.now(), db.now())).lastrowid


def _save_campaign(camp, data):
    c = conn()
    name = str(data.get("name", camp["name"] if camp else "")).strip()[:80]
    if not name:
        raise ValueError("Give the campaign a name.")
    if c.execute("SELECT 1 FROM campaigns WHERE lower(name)=lower(?) AND id!=?", (name, camp["id"] if camp else 0)).fetchone():
        raise ValueError("Another campaign already has this name.")
    pricing_ = data.get("pricing", camp["pricing"] if camp else "none")
    mode = data.get("mode", camp["mode"] if camp else "manual")
    if pricing_ not in campaigns.PRICING or mode not in campaigns.MODES:
        raise ValueError("Unknown pricing or mode.")
    if pricing_ == "cloudesk" and db.is_tenant(c):
        # the Cloudesk Work price engine and wording are the platform owner's offer, never a customer's
        raise ValueError("The Cloudesk Work price list is only for the Cloudesk Work campaign.")
    if pricing_ == "cloudesk" and not (camp and (camp["is_default"] or camp["pricing"] == "cloudesk")):
        raise ValueError("The Cloudesk Work price list is only for the Cloudesk Work campaign.")
    currency = str(data.get("currency", camp["currency"] if camp else "USD")).upper()
    if currency not in pricing.CURRENCIES:
        raise ValueError("Unknown currency.")
    settings = json.dumps({**_clean_settings(data["settings"]), "sources_own": True}) if "settings" in data else (camp["settings"] if camp else "{}")
    plist = json.dumps(pricing.clean_price_list(data["price_list"])) if "price_list" in data else (camp["price_list"] if camp else "[]")
    if pricing_ == "list" and not json.loads(plist):
        raise ValueError("Add at least one item to the price list, or choose no price list.")
    if "payment" in data and user_role() != "owner" and _payment_changed(data["payment"], campaigns.payment(camp) if camp else {}):
        # how clients pay (keys, payment link, bank details) is the account owner's call: a member must not
        # be able to send clients' money to their own account
        raise PermissionError("Only the account owner can change how clients pay.")
    pay = json.dumps(_clean_payment(data["payment"], campaigns.payment(camp) if camp else {})) if "payment" in data else (camp["payment"] if camp else "{}")
    if "mailbox_ids" in data:
        ids = [int(i) for i in data["mailbox_ids"] or []]
        if any(not mailboxes.get(c, i) for i in ids):
            raise ValueError("One of those mailboxes doesn't exist.")
        box_ids = json.dumps(sorted(set(ids)))
    else:
        box_ids = camp["mailbox_ids"] if camp else "[]"
    pb = json.dumps(playbook.clean(data["playbook"])) if data.get("playbook") else (camp["playbook"] if camp else None)
    profile_id = _save_profile(c, data["profile"], camp["profile_id"] if camp else None, name) if "profile" in data \
        else (camp["profile_id"] if camp else None)
    if camp:
        c.execute("UPDATE campaigns SET name=?, pricing=?, mode=?, currency=?, settings=?, price_list=?, payment=?, mailbox_ids=?, "
                  "playbook=?, profile_id=?, updated_at=? WHERE id=?",
                  (name, pricing_, mode, currency, settings, plist, pay, box_ids, pb, profile_id, db.now(), camp["id"]))
        cid = camp["id"]
    else:
        cid = c.execute("INSERT INTO campaigns (name, status, is_default, pricing, mode, currency, settings, price_list, payment, mailbox_ids, mailbox, "
                        "playbook, profile_id, created_at, updated_at) VALUES (?, 'draft', 0, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?, ?, ?)",
                        (name, pricing_, mode, currency, settings, plist, pay, box_ids, pb, profile_id, db.now(), db.now())).lastrowid
    c.commit()
    db.log_event(c, None, "campaign_saved", name)
    camp = campaigns.get(c, cid)
    status = data.get("status")
    if status and status != camp["status"] and status != "draft":
        campaigns.set_status(c, camp, status)
        camp = campaigns.get(c, cid)
    return camp


@bp.post("/campaigns")
@api_login_required
def campaign_create():
    try:
        plans.check(conn(), "campaigns")
    except plans.LimitReached as exc:
        return jsonify(error="plan_limit", message=str(exc)), 402
    try:
        camp = _save_campaign(None, body())
    except (ValueError, TypeError) as exc:
        return jsonify(error="bad_request", message=str(exc)), 400
    except PermissionError as exc:
        return jsonify(error="forbidden", message=str(exc)), 403
    except plans.LimitReached as exc:            # a new business profile over the plan (was a 500)
        return jsonify(error="plan_limit", message=str(exc)), 402
    return jsonify(campaign=_campaign_out(camp, True)), 201


@bp.patch("/campaigns/<int:cid>")
@api_login_required
def campaign_update(cid):
    camp = campaigns.get(conn(), cid) or abort(404)
    try:
        camp = _save_campaign(camp, body())
    except (ValueError, TypeError) as exc:
        return jsonify(error="bad_request", message=str(exc)), 400
    except PermissionError as exc:
        return jsonify(error="forbidden", message=str(exc)), 403
    except plans.LimitReached as exc:
        return jsonify(error="plan_limit", message=str(exc)), 402
    return jsonify(campaign=_campaign_out(camp, True))


RESULT_BUCKETS = {
    "sent": "First email sent",
    "replied": "Replied",
    "following_up": "No reply yet, follow-ups running",
    "no_reply": "No reply after all emails",
    "unsubscribed": "Unsubscribed",
    "bounced": "Bounced, no other email",
    "recovered": "Bounced, moved to another email",
    "waiting": "Found, not emailed yet",
}


def campaign_results(c, cid):
    """Where every lead of a campaign stands after its first email. Returns {bucket: [lead rows]}."""
    sent = {r[0] for r in c.execute("SELECT DISTINCT m.lead_id FROM messages m JOIN leads l ON l.id=m.lead_id "
                                     "WHERE l.campaign_id=? AND m.kind='first' AND m.status='sent'", (cid,))}
    replied = {r[0] for r in c.execute("SELECT DISTINCT m.lead_id FROM messages m JOIN leads l ON l.id=m.lead_id "
                                        "WHERE l.campaign_id=? AND m.kind='inbound'", (cid,))}
    recovered = {r[0] for r in c.execute("SELECT DISTINCT e.lead_id FROM events e JOIN leads l ON l.id=e.lead_id "
                                          "WHERE l.campaign_id=? AND e.type IN ('bounce_recovered','contact_changed')", (cid,))}
    last = {r[0]: r[1] for r in c.execute("SELECT m.lead_id, MAX(m.sent_at) FROM messages m JOIN leads l ON l.id=m.lead_id "
                                           "WHERE l.campaign_id=? AND m.status='sent' GROUP BY m.lead_id", (cid,))}
    out = {k: [] for k in RESULT_BUCKETS}
    for r in c.execute("SELECT id, company, email, contact_name, status, seq_step, updated_at FROM leads WHERE campaign_id=? "
                       "ORDER BY updated_at DESC", (cid,)):
        d = dict(r, last_email_at=last.get(r["id"]))
        lid, st = r["id"], r["status"]
        if lid in recovered:
            out["recovered"].append(d)
        if st == "unsubscribed":
            out["unsubscribed"].append(d)
        elif st == "bounced":
            out["bounced"].append(d)
        elif lid in replied:
            out["replied"].append(d)
        elif lid in sent and st in ("in_sequence", "ready"):     # ready again = restarted on a new email
            out["following_up"].append(d)
        elif lid in sent:
            out["no_reply"].append(d)
        elif st in ("new", "audited", "ready"):
            out["waiting"].append(d)
        if lid in sent:
            out["sent"].append(d)
    return out


@bp.get("/campaigns/<int:cid>/results")
@api_login_required
def campaign_results_get(cid):
    camp = campaigns.get(conn(), cid) or abort(404)
    res = campaign_results(conn(), cid)
    return jsonify(campaign={"id": camp["id"], "name": camp["name"], "status": camp["status"]},
                   counts={k: len(v) for k, v in res.items()}, labels=RESULT_BUCKETS,
                   lists={k: v[:300] for k, v in res.items()})


@bp.post("/campaigns/<int:cid>/find")
@api_login_required
def campaign_find(cid):
    """The campaign's Find leads button: search (directory first, then the campaign's sources) until `count` new
    leads were added, then check their websites and qualify them. Runs in the background."""
    c = conn()
    camp = campaigns.get(c, cid) or abort(404)
    stop = _customer_paused()
    if stop:
        return stop
    if camp["status"] == "stopped":
        return jsonify(error="stopped", message="This campaign is stopped. Start it again to find leads."), 409
    acct = camp["account_id"] or 1
    cap = plans.find_cap(c, acct, cfg())
    if cap <= 0:
        return jsonify(error="plan", message="Your plan has no new leads left right now."), 402
    try:
        count = max(1, min(cap, int(body().get("count") or min(cap, 200))))
    except (TypeError, ValueError):
        return jsonify(error="count", message="Enter how many leads you want."), 400

    def work(progress):
        from .. import auditor, qualifier
        progress("Searching for leads...")
        found = hunter.run(conn(), cfg(), campaign_id=cid, target=count, progress=progress)
        progress(f"Found {found} new leads. Checking their websites and emails...")
        audited = auditor.run(conn(), cfg(), limit=found + 50)
        progress("Picking the ones that fit...")
        ready = qualifier.run(conn(), cfg(), limit=found + 50)
        db.set_setting(conn(), "last_run:find", db.now())
        return {"new_leads": found, "audited": audited, "ready": ready, "asked": count}

    job = start_job("hunt", f"Find {count} leads for {camp['name']}", work,
                    queued=("campaign_find", {"campaign_id": cid, "count": count}))
    if not job:
        return jsonify(error="busy", message="A search is already running. Wait for it to finish."), 409
    return jsonify(job=job, count=count, cap=cap), 202


@bp.get("/campaigns/<int:cid>/find")
@api_login_required
def campaign_find_info(cid):
    c = conn()
    camp = campaigns.get(c, cid) or abort(404)
    return jsonify(cap=plans.find_cap(c, camp["account_id"] or 1, cfg()))


COLD = ("first", "followup", "nurture")


def _sending_state(c, camp):
    lc = campaigns.merged(cfg(), camp)
    snd = lc.get("sending") or {}
    boxes = [b for b in mailboxes.for_campaign(c, camp) if b is not None and b["status"] == "active"]
    marks = ",".join("?" * len(COLD))
    one = lambda sql, *a: c.execute(sql, a).fetchone()[0]
    in_camp = "lead_id IN (SELECT id FROM leads WHERE campaign_id=?)"
    return {"status": camp["status"], "autopilot_paused": bool(db.autopilot_paused(c)),
            "ready_leads": one("SELECT COUNT(*) FROM leads WHERE campaign_id=? AND status='ready'", camp["id"]),
            "waiting_approval": one(f"SELECT COUNT(*) FROM messages WHERE status IN ('draft','escalated') AND kind IN ({marks}) AND {in_camp}", *COLD, camp["id"]),
            "queued": one(f"SELECT COUNT(*) FROM messages WHERE status='approved' AND kind IN ({marks}) AND {in_camp}", *COLD, camp["id"]),
            "sent_today": one(f"SELECT COUNT(*) FROM messages WHERE status='sent' AND kind IN ({marks}) AND sent_at LIKE ? AND {in_camp}",
                              *COLD, datetime.now(timezone.utc).date().isoformat() + "%", camp["id"]),
            "per_day": sum(mailboxes.daily_cap(c, b, cfg()) for b in boxes) if boxes else mailer.daily_cap(c, cfg()),
            "mailboxes": len(boxes),
            "gap_minutes": int(snd.get("gap_minutes", (cfg().get("sending") or {}).get("gap_minutes", campaigns.GAP_MINUTES))),
            "window": snd.get("window") or "morning",
            "find_today": hunter.auto_goal(c, cfg(), camp) if (lc.get("hunter") or {}).get("daily_auto") else None}


@bp.get("/campaigns/<int:cid>/sending")
@api_login_required
def campaign_sending(cid):
    c = conn()
    return jsonify(**_sending_state(c, campaigns.get(c, cid) or abort(404)))


@bp.post("/campaigns/<int:cid>/sending-preview")
@api_login_required
def campaign_sending_preview(cid):
    """What Start sending would send: a few first emails written as drafts (nothing goes out) plus the counts."""
    from .. import sequencer
    c = conn()
    campaigns.get(c, cid) or abort(404)
    return jsonify(sequencer.preview(c, cfg(), cid))


@bp.post("/campaigns/<int:cid>/start-sending")
@api_login_required
def campaign_start_sending(cid):
    """The campaign's Start sending button: start the campaign, write the first email for every ready lead, and
    approve every cold email waiting for approval. They then go out paced, one per mailbox every few minutes."""
    data = body()
    stop = _customer_paused()
    if stop:
        return stop
    if data.get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm to approve the emails and start sending."), 400
    c = conn()
    camp = campaigns.get(c, cid) or abort(404)
    if camp["status"] != "active":
        campaigns.set_status(c, camp, "active")

    def work(progress):
        from .. import sequencer
        cc = conn()
        progress("Writing the first emails...")
        sequencer.tick(cc, cfg(), write_when_paused=True)
        marks = ",".join("?" * len(COLD))
        n = cc.execute(f"UPDATE messages SET status='approved', note=NULL WHERE status IN ('draft','escalated') AND kind IN ({marks}) "
                       "AND lead_id IN (SELECT id FROM leads WHERE campaign_id=?)", (*COLD, cid)).rowcount
        cc.commit()
        db.log_event(cc, None, "sending_started", f"campaign {cid}: {n} emails approved")
        return {"approved": n, "autopilot_paused": db.autopilot_paused(cc), **_sending_state(cc, campaigns.get(cc, cid))}

    job = start_job("send", "Start sending", work)
    if not job:
        return jsonify(error="busy", message="Already starting. Wait a moment."), 409
    return jsonify(job=job), 202


@bp.get("/campaigns/<int:cid>/demand")
@api_login_required
def campaign_demand(cid):
    """Which business types answered this kind of offer, combined across all users (never one user's results)."""
    camp = campaigns.get(conn(), cid) or abort(404)
    cat = master.offer_category(campaigns.merged({}, camp))
    return jsonify(offer=cat, groups=master.demand(conn(), cat, limit=8),
                   min_reached=master.DEMAND_MIN_REACHED, min_accounts=master.DEMAND_MIN_ACCOUNTS)


@bp.get("/admin/demand")
@admin_required
def admin_demand():
    return jsonify(groups=master.demand(conn()), days=master.DEMAND_DAYS,
                   min_reached=master.DEMAND_MIN_REACHED, min_accounts=master.DEMAND_MIN_ACCOUNTS)


@bp.post("/campaigns/<int:cid>/status")
@api_login_required
def campaign_status(cid):
    c = conn()
    camp = campaigns.get(c, cid) or abort(404)
    status = body().get("status")
    try:
        cancelled = campaigns.set_status(c, camp, status)
    except ValueError as exc:
        return jsonify(error="bad_request", message=str(exc)), 400
    return jsonify(campaign=_campaign_out(campaigns.get(c, cid), True), cancelled=cancelled)


@bp.delete("/campaigns/<int:cid>")
@api_login_required
def campaign_delete(cid):
    """Delete a campaign. Its leads move to the default campaign; nothing else is lost."""
    c = conn()
    camp = campaigns.get(c, cid) or abort(404)
    if camp["is_default"]:
        return jsonify(error="default", message="The default campaign can't be deleted."), 409
    active = c.execute("SELECT COUNT(*) FROM leads WHERE campaign_id=? AND status IN ('in_sequence','replied','interested',"
                       "'meeting_booked','proposal_sent')", (cid,)).fetchone()[0]
    if active:
        return jsonify(error="active_leads", message=f"{active} leads in this campaign are in conversation. Stop it instead."), 409
    moved = c.execute("UPDATE leads SET campaign_id=? WHERE campaign_id=?", (campaigns.default_id(c), cid)).rowcount
    c.execute("DELETE FROM campaigns WHERE id=?", (cid,))
    c.commit()
    db.log_event(c, None, "campaign_deleted", f"{camp['name']} ({moved} leads moved to the default campaign)")
    return jsonify(ok=True, moved=moved)


def _account():
    return int(session.get("account_id") or 1)


def _trial_ai_only_draft():
    """On the trial, AI setup help is the one campaign draft (Who buys from you); other AI helpers are off."""
    if plans.rules(conn(), _account(), cfg()).get("ai_drafts") is not None:
        return jsonify(error="not_in_plan", message="On the trial, use Draft with AI in Who buys from you, or fill this in yourself."), 402
    return None


@bp.post("/campaigns/import-website")
@api_login_required
def campaign_import_website():
    url = str(body().get("url") or "").strip()
    if not url:
        return jsonify(error="bad_request", message="Enter the website address."), 400
    if (blocked := _trial_ai_only_draft()):
        return blocked
    try:
        return jsonify(site_import.extract(url, cfg()))
    except site_import.ImportError_ as exc:
        return jsonify(error="import_failed", message=str(exc)), 400


@bp.get("/profile")
@api_login_required
def profile_get():
    return jsonify(profile=_profile(conn()), questions=[{"id": k, "question": q} for k, q in playbook.QUESTIONS],
                   order=list(playbook.TYPES),
                   types={k: {"label": v["label"], **{x: v[x] for x in ("buyer", "signals", "contact_roles", "angle", "report", "sources", "checks")}}
                          for k, v in playbook.TYPES.items()})


@bp.post("/campaigns/playbook-draft")
@api_login_required
def campaign_playbook_draft():
    """Who buys from you: AI drafts the playbook from the business profile + website. Only unanswered
    questions come back. Nothing is saved here."""
    try:
        plans.use_ai_draft(conn(), _account(), cfg())
    except plans.NotInPlan as exc:
        return jsonify(error="not_in_plan", message=str(exc)), 402
    d = body()
    prof = playbook.clean_profile({**(_profile(conn()) or {}), **{k: v for k, v in (d.get("profile") or {}).items() if v}})
    site_text = ""
    url = str(d.get("website") or "").strip()
    if url:
        try:
            site_text = "\n".join(f"{pg['title']}. {pg['description']} {pg['text']}" for pg in site_import.read_site(url, max_pages=3))[:8000]
        except Exception as exc:
            log.info("Playbook draft: could not read %s: %s", url[:80], exc)
    offer = {"one_liner": str(d.get("one_liner") or "")[:1500]}
    return jsonify(playbook.draft(prof, offer, site_text, cfg()))


@bp.post("/campaigns/suggest-targets")
@api_login_required
def campaign_suggest_targets():
    if (blocked := _trial_ai_only_draft()):
        return blocked
    d = body()
    try:
        return jsonify(site_import.suggest_targets(str(d.get("one_liner") or "")[:1500], str(d.get("ideal_customer") or "")[:1500],
                                                   str(d.get("markets") or "")[:300], cfg()))
    except site_import.ImportError_ as exc:
        return jsonify(error="suggest_failed", message=str(exc)), 400


@bp.get("/campaigns/<int:cid>/logo")
@api_login_required
def campaign_logo_info(cid):
    campaigns.get(conn(), cid) or abort(404)
    return jsonify(brand.info(conn(), cid))


@bp.get("/campaigns/<int:cid>/logo.png")
@api_login_required
def campaign_logo_image(cid):
    row = brand.get(conn(), cid) or abort(404)
    resp = Response(row["png"], mimetype="image/png")
    resp.headers["Cache-Control"] = "private, max-age=300"
    resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return resp


@bp.post("/campaigns/<int:cid>/logo")
@api_login_required
def campaign_logo_upload(cid):
    """A logo for this campaign's emails. It goes through the upload vault and is redrawn as a small PNG."""
    campaigns.get(conn(), cid) or abort(404)
    f = request.files.get("file")
    if not f:
        return jsonify(error="no_file", message="Choose an image."), 400
    try:
        (png, w, h), _name = vault.receive(conn(), f, "logo", session.get("user"), notify.owner)
    except vault.Rejected as exc:
        return jsonify(error="file_refused", message=exc.message), 400
    brand.save(conn(), cid, png, w, h)
    return jsonify(brand.info(conn(), cid))


@bp.post("/campaigns/<int:cid>/logo/show-in")
@api_login_required
def campaign_logo_show_in(cid):
    campaigns.get(conn(), cid) or abort(404)
    show = str(body().get("show_in") or "")
    if show not in brand.SHOW_IN:
        return jsonify(error="bad_value", message="Choose where the logo shows."), 400
    if not brand.get(conn(), cid):
        return jsonify(error="no_logo", message="Upload a logo first."), 400
    brand.set_show_in(conn(), cid, show)
    return jsonify(brand.info(conn(), cid))


@bp.delete("/campaigns/<int:cid>/logo")
@api_login_required
def campaign_logo_delete(cid):
    campaigns.get(conn(), cid) or abort(404)
    brand.delete(conn(), cid)
    return jsonify(brand.info(conn(), cid))


@bp.post("/campaigns/parse-price-list")
@api_login_required
def campaign_parse_price_list():
    f = request.files.get("file")
    if not f:
        return jsonify(error="no_file", message="Choose a file."), 400
    try:                                    # quarantine + scan first; nothing is read before that
        data, fname = vault.receive(conn(), f, "price_list", session.get("user"), notify.owner)
    except vault.Rejected as exc:
        return jsonify(error="file_refused", message=exc.message), 400
    try:
        return jsonify(items=site_import.parse_price_file(fname, data))
    except site_import.ImportError_ as exc:
        return jsonify(error="bad_file", message=str(exc)), 400


@bp.post("/campaigns/<int:cid>/test-payment")
@api_login_required
def campaign_test_payment(cid):
    camp = campaigns.get(conn(), cid) or abort(404)
    try:
        return jsonify(ok=True, message=payments.test(campaigns.merged(cfg(), camp), camp))
    except Exception as exc:
        return jsonify(ok=False, message=str(exc)[:300]), 400


# ------------------------------------------------------------------ mailboxes (shared by campaigns)
def _clean_mailbox(data, old=None):
    m = {k: str(data.get(k) or "").strip()[:200] for k in ("label", "from_name", "from_email", "smtp_host", "smtp_port", "smtp_user", "imap_host", "imap_port")}
    for k in ("smtp_port", "imap_port"):
        if m[k] and not m[k].isdigit():
            raise ValueError("Ports must be numbers.")
    if m["from_email"] and "@" not in m["from_email"]:
        raise ValueError("From address must be an email address.")
    if not m["smtp_host"] or not m["smtp_user"]:
        raise ValueError("SMTP server and login are required.")
    try:
        net.check_mail_host(m["smtp_host"], int(m["smtp_port"] or 587), "smtp")
        if m["imap_host"]:
            net.check_mail_host(m["imap_host"], int(m["imap_port"] or 993), "imap")
    except net.BlockedURL as exc:
        raise ValueError(str(exc))
    pw = str(data.get("smtp_password") or "")
    m["smtp_password"] = crypto.encrypt(pw) if pw else (old["smtp_password"] if old else "")
    if not m["smtp_password"]:
        raise ValueError("Enter the app password for this mailbox.")
    m["daily_limit"] = _num(data.get("daily_limit"), 1, 500)
    m["role"] = _role(data.get("role"), old)
    return m


def _role(v, old=None):
    if v in (None, ""):
        return mailboxes.role(old) if old is not None else "cold"
    if v not in mailboxes.ROLES:
        raise ValueError("Pick what this mailbox is for: cold emails or hot leads.")
    return v


@bp.get("/mailboxes")
@api_login_required
def mailboxes_list():
    return jsonify(items=[_mailbox_out(m) for m in mailboxes.all_mailboxes(conn())])


@bp.post("/mailboxes")
@api_login_required
def mailbox_create():
    c = conn()
    try:
        plans.check(c, "mailboxes")
    except plans.LimitReached as exc:
        return jsonify(error="plan_limit", message=str(exc)), 402
    try:
        m = _clean_mailbox(body())
    except (ValueError, TypeError) as exc:
        return jsonify(error="bad_request", message=str(exc)), 400
    if c.execute("SELECT 1 FROM mailboxes WHERE lower(smtp_user)=lower(?)", (m["smtp_user"],)).fetchone():
        return jsonify(error="duplicate", message="This mailbox is already added."), 409
    mid = c.execute(f"INSERT INTO mailboxes (is_main, {', '.join(m)}, status, created_at, updated_at) VALUES (0, {', '.join('?' * len(m))}, 'active', ?, ?)",
                    (*m.values(), db.now(), db.now())).lastrowid
    c.commit()
    db.log_event(c, None, "mailbox_added", m["smtp_user"])
    _safe_check(c, mid)
    return jsonify(mailbox=_mailbox_out(mailboxes.get(c, mid))), 201


def _safe_check(c, mid):
    try:
        mailboxes.check(c, mailboxes.get(c, mid))
    except Exception as exc:   # DNS trouble must never block saving a mailbox
        log.warning("Deliverability check failed for mailbox %s: %s", mid, exc)


@bp.post("/mailboxes/<int:mid>/check")
@api_login_required
def mailbox_check(mid):
    c = conn()
    row = mailboxes.get(c, mid) or abort(404)
    mailboxes.check(c, row)
    return jsonify(mailbox=_mailbox_out(mailboxes.get(c, mid)))


@bp.patch("/mailboxes/<int:mid>")
@api_login_required
def mailbox_update(mid):
    c = conn()
    row = mailboxes.get(c, mid) or abort(404)
    d = body()
    if row["is_main"] and "status" in d and len(d) == 1:
        if d["status"] not in ("active", "paused"):
            return jsonify(error="bad_request"), 400
        c.execute("UPDATE mailboxes SET status=?, pause_reason=NULL, updated_at=? WHERE id=?", (d["status"], db.now(), mid))
        c.commit()
        return jsonify(mailbox=_mailbox_out(mailboxes.get(c, mid)))
    if row["is_main"]:
        if "label" in d:
            c.execute("UPDATE mailboxes SET label=?, updated_at=? WHERE id=?", (str(d["label"]).strip()[:80] or "Main mailbox", db.now(), mid))
        if "role" in d:
            try:
                c.execute("UPDATE mailboxes SET role=?, updated_at=? WHERE id=?", (_role(d["role"], row), db.now(), mid))
            except ValueError as exc:
                return jsonify(error="bad_request", message=str(exc)), 400
        c.commit()
        return jsonify(mailbox=_mailbox_out(mailboxes.get(c, mid)))
    if "status" in d and len(d) == 1:
        if d["status"] not in ("active", "paused"):
            return jsonify(error="bad_request"), 400
        c.execute("UPDATE mailboxes SET status=?, pause_reason=NULL, updated_at=? WHERE id=?", (d["status"], db.now(), mid))
    elif "role" in d and len(d) == 1:
        try:
            c.execute("UPDATE mailboxes SET role=?, updated_at=? WHERE id=?", (_role(d["role"], row), db.now(), mid))
        except ValueError as exc:
            return jsonify(error="bad_request", message=str(exc)), 400
    else:
        try:
            m = _clean_mailbox(d, row)
        except (ValueError, TypeError) as exc:
            return jsonify(error="bad_request", message=str(exc)), 400
        c.execute(f"UPDATE mailboxes SET {', '.join(k + '=?' for k in m)}, updated_at=? WHERE id=?", (*m.values(), db.now(), mid))
        c.commit()
        _safe_check(c, mid)
    c.commit()
    return jsonify(mailbox=_mailbox_out(mailboxes.get(c, mid)))


@bp.post("/mailboxes/<int:mid>/inbound")
@api_login_required
def mailbox_inbound(mid):
    """New senders writing to this mailbox become leads of this campaign (null = off)."""
    c = conn()
    mailboxes.get(c, mid) or abort(404)
    cid = body().get("campaign_id")
    if cid not in (None, ""):
        campaigns.get(c, int(cid)) or abort(404)
    c.execute("UPDATE mailboxes SET inbound_campaign_id=?, updated_at=? WHERE id=?", (int(cid) if cid not in (None, "") else None,
                                                                                     db.now(), mid))
    c.commit()
    return jsonify(mailbox=_mailbox_out(mailboxes.get(c, mid)))


@bp.get("/crm")
@api_login_required
def crm_status():
    from .. import crm
    return jsonify(**crm.status(conn()), statuses=list(crm.STATUSES), providers=list(crm.PROVIDERS),
                   zoho_dcs=[{"id": k, "label": v} for k, v in crm.ZOHO_DCS.items()])


@bp.post("/crm/connect")
@account_owner_required
def crm_connect():
    from .. import crm
    try:
        d = body()
        p = d.get("provider") if d.get("provider") in crm.PROVIDERS[1:] else "hubspot"
        return jsonify(**crm.connect(conn(), str(d.get("token") or ""), provider_=p,
                                     **{k: str(d.get(k) or "") for k in ("client_id", "client_secret", "refresh_token", "dc")}))
    except crm.CRMError as exc:
        return jsonify(error="bad_request", message=str(exc)), 400
    except Exception as exc:
        log.warning("crm connect failed: %s", type(exc).__name__)       # never the request: it may carry a token
        return jsonify(error="bad_request", message="Couldn't reach the CRM. Try again in a minute."), 400


@bp.post("/crm/disconnect")
@account_owner_required
def crm_disconnect():
    from .. import crm
    if body().get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm: AdxLead stops sending changes to your CRM."), 400
    return jsonify(**crm.disconnect(conn()))


@bp.get("/crm/stages")
@api_login_required
def crm_stages():
    """The CRM's own deal stages, to map AdxLead's statuses onto."""
    from .. import crm
    hs = crm.client(conn())
    if hs is None:
        return jsonify(stages=[], mapping=crm.stage_map(conn()))
    try:
        return jsonify(stages=hs.stages(), mapping=crm.stage_map(conn()))
    except crm.CRMError as exc:
        return jsonify(error="bad_request", message=str(exc)), 400


@bp.put("/crm/stages")
@account_owner_required
def crm_stages_save():
    from .. import crm
    return jsonify(mapping=crm.save_stages(conn(), body().get("mapping") or {}))


@bp.get("/campaigns/<int:cid>/inbound")
@api_login_required
def campaign_inbound(cid):
    """The campaign's capture link (on the user's own link domain), a form snippet and the last 30 days."""
    from .. import inbound
    c = conn()
    camp = campaigns.get(c, cid) or abort(404)
    base = links.base(campaigns.merged(cfg(), camp))
    src = inbound.source_for(c, cid) if base else inbound.source_for(c, cid, create=False)
    url = f"{base}/in/{src['token']}" if base and src else None
    boxes = [{"id": m["id"], "address": mailboxes.address(m) or "", "on": m["inbound_campaign_id"] == cid}
             for m in mailboxes.all_mailboxes(c)]
    from .. import crm, sheets
    return jsonify(url=url, needs_domain=not base, stats=inbound.stats(c, cid), mailboxes=boxes,
                   first_approvals=inbound.FIRST_APPROVALS, reply_modes=list(inbound.REPLY_MODES),
                   google_url=f"{url}/google" if url else None, google_key_set=bool(src and src["google_key"]),
                   sheet={"id": src["sheet_id"] if src else None, "tab": src["sheet_tab"] if src else None,
                          "mapping": json.loads(src["sheet_map"] or "{}") if src else {},
                          "rows_read": src["sheet_row"] if src else None},
                   sheets_ready=bool(sheets.account_email()), share_with=sheets.account_email(),
                   hubspot={"connected": crm.provider(c) == "hubspot" and crm.connected(c),
                            "form_id": src["hubspot_form"] if src else None})


def _inbound_src(cid):
    c = conn()
    campaigns.get(c, cid) or abort(404)
    return c, inbound.source_for(c, cid)


@bp.post("/campaigns/<int:cid>/inbound/google")
@api_login_required
def campaign_inbound_google(cid):
    """The key typed into the Google Ads lead form (Webhook integration). Saved encrypted; blank removes it."""
    c, _src = _inbound_src(cid)
    key = str(body().get("key") or "").strip()
    if key and len(key) < 8:
        return jsonify(error="short", message="Use a key of at least 8 characters (the same one you type in Google Ads)."), 400
    inbound.set_google_key(c, cid, key)
    return jsonify(ok=True, google_key_set=bool(key))


@bp.post("/campaigns/<int:cid>/inbound/sheet/preview")
@api_login_required
def campaign_inbound_sheet_preview(cid):
    """Column headers of the shared sheet and the suggested mapping (the user confirms it)."""
    from .. import sheets
    _inbound_src(cid)
    data = body()
    try:
        sid = sheets.sheet_id(data.get("sheet"))
        sheets.check_owner(conn(), sid)      # another account's sheet is never read for this one
        heads, rows = sheets.headers(sid, data.get("tab") or "")
    except sheets.SheetError as exc:
        return jsonify(error="sheet", message=str(exc)), 400
    return jsonify(sheet_id=sid, headers=heads, rows=rows, mapping=sheets.suggest(heads), fields=list(sheets.FIELDS))


@bp.put("/campaigns/<int:cid>/inbound/sheet")
@api_login_required
def campaign_inbound_sheet_save(cid):
    """Start reading new rows of the sheet (rows already there are skipped unless import_existing)."""
    from .. import sheets
    c, src = _inbound_src(cid)
    data = body()
    if not data.get("sheet"):
        c.execute("UPDATE inbound_sources SET sheet_id=NULL, sheet_tab=NULL, sheet_map=NULL, sheet_row=NULL WHERE id=?", (src["id"],))
        c.commit()
        sheets.release(c, src["sheet_id"])
        return jsonify(ok=True, sheet=None)
    try:
        sid = sheets.sheet_id(data.get("sheet"))
        mapping = sheets.clean_mapping(data.get("mapping"))
        sheets.check_owner(c, sid)
        heads, rows = sheets.headers(sid, data.get("tab") or "")
        sheets.claim(c, sid)                 # one sheet, one account (platform sheet_owners)
    except sheets.SheetError as exc:
        return jsonify(error="sheet", message=str(exc)), 400
    old_sid = src["sheet_id"]
    start = 1 if data.get("import_existing") else 1 + rows
    c.execute("UPDATE inbound_sources SET sheet_id=?, sheet_tab=?, sheet_map=?, sheet_row=? WHERE id=?",
              (sid, str(data.get("tab") or "")[:100], json.dumps(mapping), start, src["id"]))
    c.commit()
    if old_sid and old_sid != sid:
        sheets.release(c, old_sid)
    return jsonify(ok=True, sheet={"id": sid, "headers": heads, "mapping": mapping, "rows_read": start})


@bp.get("/crm/hubspot/forms")
@api_login_required
def crm_hubspot_forms():
    from .. import crm
    try:
        return jsonify(forms=crm.hubspot_forms(conn()))
    except crm.CRMError as exc:
        return jsonify(error="crm", message=str(exc)), 400


@bp.put("/campaigns/<int:cid>/inbound/hubspot")
@api_login_required
def campaign_inbound_hubspot(cid):
    """Pull this HubSpot form's submissions into the campaign (HubSpot must be the connected CRM)."""
    from .. import crm
    c, src = _inbound_src(cid)
    form_id = str(body().get("form_id") or "").strip()[:80]
    if form_id and not crm.connected(c):
        return jsonify(error="crm", message="Connect HubSpot first (Settings, CRM)."), 400
    if form_id and not re.fullmatch(r"[A-Za-z0-9-]{8,80}", form_id):
        return jsonify(error="form", message="Pick a form from the list."), 400
    c.execute("UPDATE inbound_sources SET hubspot_form=?, hubspot_after=? WHERE id=?",
              (form_id or None, str(int(time.time() * 1000)) if form_id else None, src["id"]))
    c.commit()
    return jsonify(ok=True, form_id=form_id or None)


@bp.get("/calendly")
@api_login_required
def calendly_status():
    from .. import calendly
    return jsonify(**calendly.status(conn()))


@bp.post("/calendly/connect")
@account_owner_required
def calendly_connect():
    from .. import calendly
    try:
        return jsonify(**calendly.connect(conn(), str(body().get("token") or "")))
    except calendly.CalendlyError as exc:
        return jsonify(error="bad_request", message=str(exc)), 400
    except Exception as exc:
        log.warning("calendly connect failed: %s", type(exc).__name__)
        return jsonify(error="bad_request", message="Couldn't reach Calendly. Try again in a minute."), 400


@bp.post("/calendly/disconnect")
@account_owner_required
def calendly_disconnect():
    from .. import calendly
    if body().get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm: Calendly meetings stop coming in."), 400
    return jsonify(**calendly.disconnect(conn()))


@bp.post("/calendly/sync")
@api_login_required
def calendly_sync():
    from .. import calendly
    out = calendly.sync(conn(), cfg())
    return jsonify(result=out, **calendly.status(conn()))


@bp.get("/goals")
@api_login_required
def goal_options():
    return jsonify(goals=goals.options())


@bp.get("/inbound")
@api_login_required
def inbound_list():
    """The Inbound tab: everyone who contacted the user first, newest first."""
    a = request.args
    items = inbound.listing(conn(), campaign_id=_camp_param() or None, origin=a.get("origin"), source=a.get("source"),
                            status=a.get("status"), q=(a.get("q") or "").strip())
    return jsonify(items=items, sources=[{"id": k, "label": v} for k, v in inbound.SOURCES.items() if k != "upload"],
                   origins=list(inbound.ORIGINS))


@bp.get("/inbound/report")
@api_login_required
def inbound_report():
    try:
        days = max(1, min(365, int(request.args.get("days") or 90)))
    except ValueError:
        days = 90
    return jsonify(rows=inbound.report(conn(), days=days, campaign_id=_camp_param() or None), days=days)


@bp.post("/inbound/<int:lead_id>/release")
@api_login_required
def inbound_release(lead_id):
    """A held (suspicious) lead is real: answer it now."""
    if body().get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm that this person is real."), 400
    c = conn()
    db.get_lead(c, lead_id) or abort(404)
    if not inbound.release(c, cfg(), lead_id):
        return jsonify(error="not_held", message="This lead isn't held."), 400
    return jsonify(ok=True, lead=dict(db.get_lead(c, lead_id)))


@bp.post("/inbound/<int:lead_id>/fake")
@api_login_required
def inbound_fake(lead_id):
    """The owner agrees a held lead is fake: it stays out and the address is never answered."""
    if body().get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm that this lead is fake."), 400
    c = conn()
    lead = db.get_lead(c, lead_id) or abort(404)
    if lead["origin"] != "suspicious":
        return jsonify(error="not_held", message="Only held leads can be marked fake."), 400
    if lead["email"]:
        db.suppress(c, lead["email"], "fake inbound lead", db.account_of(c, lead))
    db.set_status(c, lead_id, "disqualified", "fake inbound lead (you checked)")
    return jsonify(ok=True)


@bp.post("/campaigns/<int:cid>/inbound/renew")
@api_login_required
def campaign_inbound_renew(cid):
    from .. import inbound
    if body().get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm: the old link stops working at once."), 400
    c = conn()
    camp = campaigns.get(c, cid) or abort(404)
    base = links.base(campaigns.merged(cfg(), camp))
    if not base:
        return jsonify(error="needs_domain", message="Set your own link domain first (Settings, Integrations)."), 400
    src = inbound.renew(c, cid)
    return jsonify(url=f"{base}/in/{src['token']}")


@bp.delete("/mailboxes/<int:mid>")
@api_login_required
def mailbox_delete(mid):
    c = conn()
    row = mailboxes.get(c, mid) or abort(404)
    if row["is_main"]:
        return jsonify(error="main", message="The main mailbox comes from Settings and can't be deleted."), 409
    for camp in campaigns.all_campaigns(c):
        ids = [i for i in json.loads(camp["mailbox_ids"] or "[]") if i != mid]
        c.execute("UPDATE campaigns SET mailbox_ids=? WHERE id=?", (json.dumps(ids), camp["id"]))
    c.execute("UPDATE leads SET mailbox_id=NULL WHERE mailbox_id=?", (mid,))
    c.execute("DELETE FROM mailboxes WHERE id=?", (mid,))
    c.commit()
    db.log_event(c, None, "mailbox_deleted", row["smtp_user"])
    return jsonify(ok=True)


@bp.post("/mailboxes/<int:mid>/test")
@api_login_required
def mailbox_test(mid):
    row = mailboxes.get(conn(), mid) or abort(404)
    if row["is_main"]:
        ok, msg = _app().run_integration_test("email")
        return jsonify(ok=ok, message=msg), (200 if ok else 400)
    mb = mailboxes.creds(row)
    import smtplib
    try:
        port = int(mb["smtp_port"] or 587)
        net.check_mail_host(mb["smtp_host"], port, "smtp")
        if port == 465:           # guarded: the address connected to is checked again (DNS rebinding)
            with net.guarded_mail(smtplib.SMTP_SSL)(mb["smtp_host"], port, timeout=20, context=net.mail_tls()) as s:
                s.login(mb["smtp_user"], mb["smtp_password"])
        else:
            with net.guarded_mail(smtplib.SMTP)(mb["smtp_host"], port, timeout=20) as s:
                s.starttls(context=net.mail_tls())     # certificate verified
                s.login(mb["smtp_user"], mb["smtp_password"])
    except Exception as exc:
        return jsonify(ok=False, message=f"Sign-in failed: {str(exc)[:200]}"), 400
    return jsonify(ok=True, message=f"Signed in to {mb['smtp_host']} as {mb['smtp_user']}.")


# ------------------------------------------------------------------ public (home page)
# Plan prices for the SaaS. Owner can override them in config.yaml under saas.plans; the admin price
# panel (roadmap M8) will edit the same data. Limits are not listed until they are decided.
DEFAULT_PLANS = plans.PLANS
_waitlist_hits: dict = {}
EMAIL_RE = __import__("re").compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-zA-Z]{2,24}$")


@bp.get("/public/plans")
def public_plans():
    return jsonify(plans=plans.public_list(cfg()), status=(cfg().get("saas") or {}).get("status", "early_access"))


@bp.post("/public/waitlist")
def public_waitlist():
    """Early-access request. CSRF-protected like every API write; 5 per IP per hour; honeypot field."""
    d = body()
    if d.get("company_url"):          # honeypot: hidden field, people never fill it
        return jsonify(ok=True)
    ip = request.remote_addr or "?"
    t = time.time()
    hits = [h for h in _waitlist_hits.get(ip, []) if t - h < 3600]
    if len(hits) >= 5:
        return jsonify(error="rate_limited", message="Too many requests. Try again in an hour."), 429
    _waitlist_hits[ip] = hits + [t]
    if len(_waitlist_hits) > 1000:          # forget idle IPs so the dict can't grow without limit
        for k in [k for k, hs in _waitlist_hits.items() if not hs or t - hs[-1] >= 3600]:
            _waitlist_hits.pop(k, None)
    clip = lambda k, n: str(d.get(k) or "").strip()[:n]
    email = clip("email", 254).lower()
    if not EMAIL_RE.match(email):
        return jsonify(error="bad_email", message="Enter a valid work email."), 400
    plan = clip("plan", 20)
    c = _app().platform_conn()          # platform table: never the signed-in customer's own database
    cur = c.execute("INSERT OR IGNORE INTO waitlist (email, name, company, website, sells, plan, ip, created_at) VALUES (?,?,?,?,?,?,?,?)",
                    (email, clip("name", 100), clip("company", 120), clip("website", 200), clip("sells", 500), plan, ip, iso(now())))
    c.commit()
    if cur.rowcount:
        with account_env(None):         # the platform owner is told, never the signed-in customer's own alert address
            notify.owner("New early-access request", f"{clip('name', 100)} <{email}>\nCompany: {clip('company', 120)}\n"
                         f"Website: {clip('website', 200)}\nPlan: {plan or '-'}\nSells: {clip('sells', 500)}")
    return jsonify(ok=True)


def _tool(name, key, fn):
    """Free website tools: no sign-in, read-only, limited per IP, answers cached for a few minutes."""
    try:
        tools.allow(request.remote_addr or "?")
    except tools.Limited:
        return jsonify(error="rate_limited", message="You've used the free tools a lot this hour. Try again later."), 429
    try:
        return jsonify(tools.cached((name, key), fn))
    except tools.ToolError as exc:
        return jsonify(error="bad_input", message=str(exc)), 400
    except Exception:
        log.exception("tool %s failed", name)
        return jsonify(error="failed", message="Something went wrong on our side. Try again in a minute."), 500


@bp.get("/public/tools/dns")
def tool_dns():
    q, sel = (request.args.get("domain") or "")[:300], (request.args.get("selector") or "")[:63]
    return _tool("dns", f"{q.lower()}|{sel.lower()}", lambda: tools.dns_check(q, sel))


@bp.get("/public/tools/blacklist")
def tool_blacklist():
    q = (request.args.get("q") or "")[:300]
    return _tool("blacklist", q.lower(), lambda: tools.blacklist_check(q))


@bp.get("/public/tools/audit")
def tool_audit():
    q = (request.args.get("url") or "")[:500]
    return _tool("audit", q.lower(), lambda: tools.website_audit(q))


@bp.post("/public/tools/spam")
def tool_spam():
    d = body()
    subj, text = str(d.get("subject") or "")[:300], str(d.get("body") or "")[:tools.MAX_SPAM_TEXT]
    import hashlib
    key = hashlib.sha256(f"{subj}\n{text}".encode()).hexdigest()
    return _tool("spam", key, lambda: tools.spam_check(subj, text))


@bp.post("/public/tools/report-email")
def tool_report_email():
    """Free tools: email the visitor their report + checklist (platform mailbox) and, if the owner picked a campaign,
    add them as an inbound lead. CSRF-protected like every API write; limited per IP and per address."""
    from .. import tool_leads
    d = body()
    pc = _app().platform_conn()
    ip = request.remote_addr or "?"

    def lead(c, camp, data, ip_, conf):        # the inbound reply may call AI and send: keep it off the request
        threading.Thread(target=lambda: _owner_lead(camp, data, ip_), daemon=True).start()
    try:
        with account_env(None):                # the platform's own mailbox, never the signed-in customer's
            out = tool_leads.request(pc, str(d.get("tool") or ""), d.get("target"), d.get("email"), ip,
                                     honeypot=str(d.get("website_url") or ""), lead_sink=lead, cfg=cfg())
    except tool_leads.Refused as exc:
        return jsonify(error=exc.code, message=exc.message), exc.status
    except Exception:
        log.exception("tool report email failed")
        return jsonify(error="failed", message="We couldn't send it just now. Try again in a minute."), 500
    return jsonify(out)


def _owner_lead(camp, data, ip):
    from .. import tool_leads
    from ..config import load_config
    try:
        with account_env(None):
            tool_leads._to_inbound(_app().platform_conn(), camp, data, ip, load_config())
    except Exception as exc:
        log.warning("tool lead failed: %s", exc)


@bp.post("/admin/tool-leads")
@admin_required
def admin_tool_leads():
    """Which of the owner's campaigns receives free-tool report requests as inbound leads (empty = none)."""
    cid = body().get("campaign_id")
    pc = _app().platform_conn()
    if cid in (None, "", 0):
        db.set_setting(pc, "tool_leads_campaign_id", "")
        return jsonify(campaign_id=None)
    if not campaigns.get(pc, int(cid)):
        return jsonify(error="not_found"), 404
    db.set_setting(pc, "tool_leads_campaign_id", str(int(cid)))
    return jsonify(campaign_id=int(cid))


@bp.get("/waitlist")
@admin_required
def waitlist_list():
    return jsonify(items=rows(conn().execute(
        "SELECT id, email, name, company, website, sells, plan, created_at FROM waitlist ORDER BY id DESC LIMIT 500")))


# ------------------------------------------------------------------ settings
def _ips(host):
    try:
        return sorted(ip for ip in net.resolve(host) if net.ip_allowed(ip))
    except (OSError, UnicodeError, ValueError):
        return []


@bp.get("/bulk")
@api_login_required
def bulk_status():
    return jsonify(bulk.status(conn()))


# ---------------------------------------------------------------- AdxLead Bulk (newsletters through Amazon SES)
def _news_error(exc):
    return jsonify(error="newsletter", message=str(exc)), 400


@bp.get("/newsletter")
@api_login_required
def newsletter_overview():
    return jsonify(newsletter.overview(conn(), cfg()))


@bp.post("/newsletter/domain")
@account_owner_required
def newsletter_domain_add():
    if plans.rules(conn(), db.account_id_of(conn()), cfg()).get("bulk") is False:
        return _news_error(newsletter.NewsError("Bulk email isn't part of the trial."))
    try:
        return jsonify(domain=newsletter.add_domain(conn(), str(body().get("domain") or "")))
    except (newsletter.NewsError, ses.SesError) as exc:
        return _news_error(exc)


@bp.post("/newsletter/domain/check")
@api_login_required
def newsletter_domain_check():
    try:
        return jsonify(domain=newsletter.check_domain(conn()))
    except (newsletter.NewsError, ses.SesError) as exc:
        return _news_error(exc)


@bp.post("/newsletter/contacts")
@api_login_required
def newsletter_contacts_upload():
    """The customer's own opt-in list (CSV: email, name, company) with how these people agreed."""
    if plans.rules(conn(), db.account_id_of(conn()), cfg()).get("bulk") is False:
        return _news_error(newsletter.NewsError("Bulk email isn't part of the trial."))
    if request.form.get("confirm") != "yes":
        return _news_error(newsletter.NewsError("Confirm that everyone on the list agreed to get your emails."))
    f = request.files.get("file")
    if not f:
        return _news_error(newsletter.NewsError("Choose a CSV file."))
    try:                                    # quarantine + scan first; nothing is read before that
        data, fname = vault.receive(conn(), f, "newsletter_csv", session.get("user"), notify.owner)
    except vault.Rejected as exc:
        return jsonify(error="file_refused", message=exc.message), 400
    try:
        out = newsletter.import_contacts(conn(), data.decode("utf-8-sig", "replace"), request.form.get("consent", ""), fname)
    except newsletter.NewsError as exc:
        return _news_error(exc)
    db.log_event(conn(), None, "newsletter_list", f"{out['added']} added from {fname}")
    return jsonify(**out, list=newsletter.list_summary(conn()))


@bp.post("/newsletter/subscribe-link")
@api_login_required
def newsletter_subscribe_link():
    """Make the website sign-up link (first call) and save what the form says and where people go afterwards."""
    from .. import subscribe
    if plans.rules(conn(), db.account_id_of(conn()), cfg()).get("bulk") is False:
        return _news_error(newsletter.NewsError("Bulk email isn't part of the trial."))
    b = body()
    try:
        subscribe.save_options(conn(), cfg(), wording=b.get("wording"), thanks_url=b.get("thanks_url"))
    except subscribe.SubscribeError as exc:
        return _news_error(exc)
    return jsonify(subscribe=subscribe.overview(conn()))


@bp.post("/newsletter/crm")
@account_owner_required
def newsletter_crm_switch():
    """Switch CRM contacts for newsletters on (needs the customer's confirmation that these people agreed) or off."""
    from .. import crm_list
    if plans.rules(conn(), db.account_id_of(conn()), cfg()).get("bulk") is False:
        return _news_error(newsletter.NewsError("Bulk email isn't part of the trial."))
    b = body()
    try:
        if b.get("on"):
            crm_list.turn_on(conn(), b.get("confirm"))
        else:
            crm_list.turn_off(conn())
    except crm_list.CrmListError as exc:
        return _news_error(exc)
    return jsonify(crm=crm_list.overview(conn()))


@bp.post("/newsletter/crm/sync")
@api_login_required
def newsletter_crm_sync():
    """Sync now, in the background (a big CRM takes a while)."""
    from .. import crm_list
    if not crm_list.overview(conn())["on"]:
        return _news_error(newsletter.NewsError("Switch CRM contacts on first."))
    job = start_job("crm_contacts", "Bring in contacts from your CRM", lambda p: crm_list.sync(conn()))
    if not job:
        return jsonify(error="busy", message="Already bringing in contacts. Wait a moment."), 409
    return jsonify(job=job), 202


@bp.post("/newsletter/subscribe-link/renew")
@api_login_required
def newsletter_subscribe_renew():
    from .. import subscribe
    if body().get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm to make a new link."), 400
    if not subscribe.settings(conn()).get("token"):
        return _news_error(newsletter.NewsError("Make the link first."))
    subscribe.renew(conn())
    return jsonify(subscribe=subscribe.overview(conn()))


@bp.post("/newsletter/contacts/clear")
@api_login_required
def newsletter_contacts_clear():
    if body().get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm to delete the list."), 400
    newsletter.clear_list(conn())
    return jsonify(ok=True, list=newsletter.list_summary(conn()))


@bp.post("/newsletter/campaigns")
@api_login_required
def newsletter_create():
    d = body()
    groups = d.get("audience") if isinstance(d.get("audience"), list) else []
    try:
        cid = newsletter.create(conn(), cfg(), str(d.get("subject") or ""), str(d.get("body") or ""),
                                [str(g) for g in groups][:5], str(d.get("from_name") or ""),
                                str(d.get("from_local") or "news"), str(d.get("reply_to") or ""),
                                repeat_days=d.get("repeat_days") if isinstance(d.get("repeat_days"), int) else 0)
    except newsletter.NewsError as exc:
        return _news_error(exc)
    return jsonify(id=cid, overview=newsletter.overview(conn(), cfg()))


@bp.post("/newsletter/campaigns/<int:cid>/test")
@api_login_required
def newsletter_test(cid):
    to = str(body().get("to") or "").strip()
    if not to or "@" not in to or len(to) > 200:
        return _news_error(newsletter.NewsError("Type your own email address for the test."))
    try:
        newsletter.send_test(conn(), cfg(), cid, to)
    except (newsletter.NewsError, ses.SesError) as exc:
        return _news_error(exc)
    return jsonify(ok=True, message=f"Test sent to {to}.")


@bp.post("/newsletter/campaigns/<int:cid>/send")
@api_login_required
def newsletter_send(cid):
    if body().get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm to send."), 400
    try:
        newsletter.start(conn(), cfg(), cid)
    except newsletter.NewsError as exc:
        return _news_error(exc)
    return jsonify(ok=True, overview=newsletter.overview(conn(), cfg()))


@bp.post("/newsletter/campaigns/<int:cid>/stop")
@api_login_required
def newsletter_stop(cid):
    newsletter.stop(conn(), cid)
    return jsonify(ok=True, overview=newsletter.overview(conn(), cfg()))


@bp.post("/newsletter/campaigns/<int:cid>/repeat-stop")
@api_login_required
def newsletter_repeat_stop(cid):
    newsletter.stop_repeat(conn(), cid)
    return jsonify(ok=True, overview=newsletter.overview(conn(), cfg()))


def _as_account(account_id, fn):
    if account_id != 1:
        row = _app().platform_conn().execute("SELECT status FROM accounts WHERE id=?", (account_id,)).fetchone()
        if not row or row["status"] == "closed":
            raise newsletter.NewsError("No such account.")
    return _app().run_as(account_id, lambda: fn(conn()))


@bp.post("/admin/accounts/<int:account_id>/bulk-credits")
@admin_required
def admin_bulk_credits(account_id):
    d = body()
    try:
        amount, months = int(d.get("amount") or 0), int(d.get("months") or newsletter.CREDIT_MONTHS)
    except (TypeError, ValueError):
        return jsonify(error="bad_request", message="Amount must be a number."), 400
    try:
        _as_account(account_id, lambda c: newsletter.add_credits(c, amount, "admin", months))
    except newsletter.NewsError as exc:
        return _news_error(exc)
    db.log_event(_app().platform_conn(), None, "bulk_credits", f"#{account_id} +{amount}")
    return jsonify(ok=True)


@bp.post("/admin/accounts/<int:account_id>/bulk-resume")
@admin_required
def admin_bulk_resume(account_id):
    stage = str(body().get("stage") or "full")
    try:
        s = _as_account(account_id, lambda c: newsletter.resume(c, stage))
    except newsletter.NewsError as exc:
        return _news_error(exc)
    db.log_event(_app().platform_conn(), None, "bulk_resume", f"#{account_id} -> {stage}")
    return jsonify(ok=True, state=s)


@bp.get("/admin/ses")
@admin_required
def admin_ses():
    if not ses.configured():
        return jsonify(configured=False)
    try:
        return jsonify(configured=True, **ses.Client().quota())
    except ses.SesError as exc:
        return jsonify(configured=True, error=str(exc))


@bp.post("/bulk/lists")
@api_login_required
def bulk_lists():
    p = (body().get("provider") or bulk.provider() or "").lower()
    if p not in bulk.PROVIDERS:
        return jsonify(error="bad_request", message="Pick Mailchimp or Brevo first."), 400
    try:
        return jsonify(items=bulk.lists(p))
    except bulk.BulkError as exc:
        return jsonify(error="bulk", message=str(exc)), 400
    except Exception:
        return jsonify(error="bulk", message=f"Couldn't reach {bulk.LABEL[p]}. Try again in a minute."), 502


@bp.post("/bulk/sync")
@api_login_required
def bulk_sync():
    if not bulk.ready():
        return jsonify(error="bulk", message="Finish the setup first: service, API key and list."), 400
    n = bulk.sync_clients(conn(), force=True)
    return jsonify(added=n, status=bulk.status(conn()))


@bp.post("/leads/<int:lead_id>/bulk")
@api_login_required
def lead_to_bulk(lead_id):
    c = conn()
    lead = db.get_lead(c, lead_id) or abort(404)
    if body().get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm that this person agreed to get your emails."), 400
    try:
        bulk.add_lead(c, lead, "client" if lead["status"] == "won" else "agreed")
    except bulk.BulkError as exc:
        return jsonify(error="bulk", message=str(exc)), 400
    return jsonify(ok=True, message=f"{lead['email']} added to your {bulk.LABEL[bulk.provider()]} list.")


@bp.get("/admin/overview")
@admin_required
def admin_overview():
    """Platform owner's view: AI, every account with its plan and usage, plans, and whether the jobs run."""
    c, conf = conn(), cfg()
    accounts = []
    path = _app().app.config.get("DB_PATH")
    for a in c.execute("SELECT * FROM accounts ORDER BY id").fetchall():
        plan = plans.for_account(c, a["id"], conf)
        if a["id"] == 1:
            ac = c
        elif db.tenant_path(a["id"], path).exists():
            ac = db.connect_tenant(a["id"], path)
        else:
            ac = None                       # signed up, nothing created yet
        try:
            use = plans.usage(ac, a["id"]) if ac else {"campaigns": 0, "mailboxes": 0, "contacted_per_month": 0, "business_profiles": 0}
            leads = ac.execute("SELECT COUNT(*) FROM leads").fetchone()[0] if ac else 0
            health = abuse.health(ac) if ac and a["id"] != 1 else None
            boxes = ac.execute("SELECT COUNT(*) FROM mailboxes").fetchone()[0] if ac else 0
            if ac:
                st = newsletter.state(ac)
                news = {"stage": st["stage"], "paused_reason": st.get("paused_reason"),
                        "sent_month": newsletter.sent_this_month(ac), "credits": newsletter.credits_left(ac),
                        "monthly": plans.bulk_per_month(plan)}
            else:
                news = None
        finally:
            if ac is not None and ac is not c:
                ac.close()
        keys = a.keys()
        accounts.append({"id": a["id"], "name": a["name"], "plan": plan["name"], "plan_id": plan["id"], "created_at": a["created_at"],
                         "usage": use, "limits": plan["limits"], "is_you": a["id"] == 1, "leads": leads, "mailboxes": boxes, "health": health,
                         "bulk": news,
                         "status": a["status"] if "status" in keys else "active",
                         "status_reason": a["status_reason"] if "status_reason" in keys else None,
                         "domain": a["domain"] if "domain" in keys else None})
    order = llm.order()
    server = [env("SERVER_PUBLIC_IP")] if net.ip_allowed(env("SERVER_PUBLIC_IP") or "") else _ips(request.host.split(":")[0])
    return jsonify(
        accounts=accounts, plans=[plans.TRIAL] + list(plans.all_plans(conf)),
        ai={"order": order, "ready": bool(order), "writer": order[0] if order else None, "reviewer": llm.review_provider() if order else None},
        platform={"server_ips": server, "scraper_concurrency": ((conf.get("hunter") or {}).get("maps") or {}).get("scraper", {}).get("concurrency"),
                  "last_find": db.get_setting(c, "last_run:find"), "last_work": db.get_setting(c, "last_run:work"),
                  "autopilot_paused": db.autopilot_paused(c), "public_address": env("PUBLIC_BASE_URL") or "",
                  "customers_paused": abuse.platform_paused(c), "signup_auto_approve": (db.get_setting(_app().platform_conn(), "signup_auto_approve") or "1") != "0", "customer_platform_keys": ss.customers_use_platform_keys(_app().platform_conn()), "tool_leads_campaign_id": db.get_setting(_app().platform_conn(), "tool_leads_campaign_id") or None, "platform_mail": platform_mail.configured(), "platform_mail_via": platform_mail.provider(),
                  "offsite": _offsite_status(c)},
        limits={"bounce": abuse.MAX_BOUNCE_RATE, "unsubscribe": abuse.MAX_UNSUB_RATE, "min_sent": abuse.MIN_SENT, "days": abuse.HEALTH_DAYS})


def _offsite_status(c):
    from .. import offsite
    raw = db.get_setting(c, "last_run:offsite") or ""
    at, _, result = raw.partition("|")
    return {"configured": offsite.configured({n: env(n) for n in offsite.NAMES}), "last_at": at or None,
            "ok": result.startswith("ok"), "result": result or None}


@bp.get("/settings/2fa")
@admin_required
def twofa_status():
    return jsonify(twofa.status(_app().platform_conn()))


@bp.post("/settings/2fa/start")
@admin_required
def twofa_start():
    pc = _app().platform_conn()
    if twofa.enabled(pc):
        return jsonify(error="already_on", message="Two-step sign-in is already on."), 400
    return jsonify(twofa.start(pc, env("DASHBOARD_USER", "admin")))


@bp.post("/settings/2fa/confirm")
@admin_required
def twofa_confirm():
    codes = twofa.confirm(_app().platform_conn(), body().get("code"))
    if not codes:
        return jsonify(error="bad_code", message="That code isn't right, or setup took longer than 15 minutes. Try the newest code, or start again."), 400
    db.log_event(_app().platform_conn(), None, "twofa_on", session.get("user"))
    return jsonify(recovery_codes=codes, **twofa.status(_app().platform_conn()))


@bp.post("/settings/2fa/disable")
@admin_required
def twofa_disable():
    pc = _app().platform_conn()
    data = body()
    if not ss.check_password(pc, str(data.get("password") or "")):
        return jsonify(error="bad_password", message="Wrong password."), 400
    if not twofa.disable(pc, str(data.get("code") or "")):
        return jsonify(error="bad_code", message="That code isn't right."), 400
    db.log_event(pc, None, "twofa_off", session.get("user"))
    return jsonify(twofa.status(pc))


# ------------------------------------------------------------------ team members (customer accounts)
def _customer_account():
    acct = db.account_id_of(conn())
    if acct == 1:
        abort(404)                 # the platform owner signs in with DASHBOARD_USER; no team page there
    return acct


@bp.get("/team")
@api_login_required
def team_get():
    acct = _customer_account()
    out = team.summary(_app().platform_conn(), acct, cfg())
    out["can_manage"] = user_role() == "owner"
    out["you"] = session.get("uid")
    return jsonify(out)


@bp.post("/team/invite")
@account_owner_required
def team_invite():
    acct = _customer_account()
    pc = _app().platform_conn()
    email = str(body().get("email") or "")
    try:
        raw = team.invite(pc, acct, email, session.get("uid"), cfg())
    except team.TeamError as exc:
        return jsonify(error=exc.reason, message=exc.message), 429 if exc.reason == "rate_limited" else 400
    me = pc.execute("SELECT name FROM users WHERE id=?", (session.get("uid"),)).fetchone()
    name = pc.execute("SELECT name FROM accounts WHERE id=?", (acct,)).fetchone()["name"]
    try:
        team.send_invite(email.strip().lower(), name, me["name"] if me else None, _app_url(f"/invite?token={raw}"))
    except Exception as exc:
        log.warning("invite email failed: %s", exc)
    return jsonify(team.summary(pc, acct, cfg()))


@bp.post("/team/invites/<int:iid>/resend")
@account_owner_required
def team_resend(iid):
    acct = _customer_account()
    pc = _app().platform_conn()
    try:
        email, raw = team.resend(pc, acct, iid)
    except team.TeamError as exc:
        return jsonify(error=exc.reason, message=exc.message), 400
    me = pc.execute("SELECT name FROM users WHERE id=?", (session.get("uid"),)).fetchone()
    name = pc.execute("SELECT name FROM accounts WHERE id=?", (acct,)).fetchone()["name"]
    try:
        team.send_invite(email, name, me["name"] if me else None, _app_url(f"/invite?token={raw}"))
    except Exception as exc:
        log.warning("invite email failed: %s", exc)
    return jsonify(team.summary(pc, acct, cfg()))


@bp.delete("/team/invites/<int:iid>")
@account_owner_required
def team_cancel(iid):
    acct = _customer_account()
    team.cancel(_app().platform_conn(), acct, iid)
    return jsonify(team.summary(_app().platform_conn(), acct, cfg()))


@bp.delete("/team/members/<int:uid>")
@account_owner_required
def team_remove(uid):
    acct = _customer_account()
    try:
        team.remove(_app().platform_conn(), acct, uid)
    except team.TeamError as exc:
        return jsonify(error=exc.reason, message=exc.message), 400
    return jsonify(team.summary(_app().platform_conn(), acct, cfg()))


@bp.get("/auth/invite")
def auth_invite_info():
    """What an invite link is for (account name and email), so the page can show it. Nothing when it's not valid."""
    row = team.lookup(_app().platform_conn(), str(request.args.get("token") or "")[:200])
    if not row:
        return jsonify(error="bad_token", message="This invite has expired, was cancelled or was already used. Ask the person who invited you to send a new one."), 400
    return jsonify(email=row["email"], account=row["account_name"])


@bp.post("/auth/accept-invite")
def auth_accept_invite():
    if session.get("user"):
        return jsonify(error="signed_in", message="Log out first, then open the invite link again."), 400
    data = body()
    pc = _app().platform_conn()
    try:
        team.accept(pc, str(data.get("token") or "")[:200], data.get("name"), data.get("password"), data.get("accept_terms") is True, _client_ip())
    except team.TeamError as exc:
        return jsonify(error=exc.reason, message=exc.message), 400
    return jsonify(ok=True)


# ------------------------------------------------------------------ the customer's own data: export, close
@bp.get("/account/export")
@account_owner_required
def account_export():
    acct = _customer_account()
    c = conn()
    last = db.get_setting(c, "last_export_at")
    if last and (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds() < 600:
        return jsonify(error="rate_limited", message="You exported a few minutes ago. Try again in 10 minutes."), 429
    data = account_data.export_zip(c, _app().platform_conn(), acct)
    db.set_setting(c, "last_export_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    resp = Response(data, mimetype="application/zip")
    resp.headers["Content-Disposition"] = f'attachment; filename="adxlead-data-{datetime.now(timezone.utc).date()}.zip"'
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.post("/account/close")
@account_owner_required
def account_close():
    acct = _customer_account()
    data = body()
    if data.get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm that you want to close the account and delete its data."), 400
    pc = _app().platform_conn()
    user = pc.execute("SELECT email, password_hash FROM users WHERE id=?", (session.get("uid"),)).fetchone()
    from werkzeug.security import check_password_hash
    if not user or not check_password_hash(user["password_hash"], str(data.get("password") or "")):
        return jsonify(error="bad_password", message="Wrong password."), 400
    w = _app()
    tenants = getattr(w._local, "tenants", {})
    old = tenants.pop(acct, None)
    if old is not None:
        old.close()
    result = account_data.close(pc, acct, user["email"])
    notify.owner(f"Account #{acct} closed by its owner", f"{user['email']} closed the account and its data was deleted. "
                 + ("Their subscription was cancelled." if result["subscription_cancelled"] else
                    "Check the payment provider: the subscription could not be cancelled automatically." if result["had_subscription"] else ""))
    session.clear()
    return jsonify(ok=True, **result)


@bp.post("/admin/platform-mail/test")
@admin_required
def admin_platform_mail_test():
    """Send a test of AdxLead's own email (Resend, SMTP or the fallback) to an address the owner types."""
    to = str(body().get("to") or "").strip().lower()[:254]
    if not accounts.EMAIL_RE.match(to):
        return jsonify(error="bad_email", message="Enter the email address to send the test to."), 400
    try:
        platform_mail.send(to, "AdxLead test email", "This is a test of AdxLead's own emails (sign-up, password reset, "
                           "invites). If you can read it, they work.\n\nAdxLead")
    except Exception as exc:
        return jsonify(error="send_failed", message=f"Couldn't send: {str(exc)[:200]}"), 400
    return jsonify(ok=True, via=platform_mail.provider())


# ------------------------------------------------------------------ AdxLead's own support inbox (support@)
@bp.get("/admin/support")
@admin_required
def admin_support():
    pc = _app().platform_conn()
    show = request.args.get("show", "open")
    where = "direction='in' AND status IN ('new','escalated')" if show == "open" else "direction='in' AND status != 'ignored'" \
        if show == "all" else "direction='in' AND status='ignored'"
    items = []
    for q in pc.execute(f"SELECT * FROM support_messages WHERE {where} ORDER BY id DESC LIMIT 100").fetchall():
        d = dict(q)
        d["answers"] = rows(pc.execute("SELECT id, subject, body, status, note, category, created_at, sent_at FROM support_messages "
                                       "WHERE direction='out' AND in_reply_to=? ORDER BY id", (q["id"],)))
        if q["account_id"]:
            a = pc.execute("SELECT name, plan, status FROM accounts WHERE id=?", (q["account_id"],)).fetchone()
            d["account"] = dict(a) if a else None
        items.append(d)
    counts = {r["status"]: r["n"] for r in pc.execute("SELECT status, COUNT(*) n FROM support_messages WHERE direction='in' GROUP BY status")}
    drafts = pc.execute("SELECT COUNT(*) FROM support_messages WHERE direction='out' AND status='draft'").fetchone()[0]
    return jsonify(items=items, counts=counts, drafts=drafts, autopilot=support.autopilot(pc), configured=support.configured(),
                   last_run=db.get_setting(pc, "last_run:support"))


@bp.post("/admin/support/answers/<int:aid>")
@admin_required
def admin_support_answer(aid):
    """approve (send on the next run, or now), save, or skip a drafted answer."""
    pc = _app().platform_conn()
    row = pc.execute("SELECT * FROM support_messages WHERE id=? AND direction='out'", (aid,)).fetchone() or abort(404)
    if row["status"] not in ("draft", "approved"):
        return jsonify(error="done", message="This answer was already sent or skipped."), 400
    data = body()
    action = data.get("action")
    if action not in ("approve", "save", "skip"):
        return jsonify(error="bad_action"), 400
    text = str(data.get("body", row["body"]) or "").strip()[:8000]
    subject = str(data.get("subject", row["subject"]) or "").strip()[:300]
    if action != "skip" and not text:
        return jsonify(error="empty", message="Write the answer first."), 400
    status = {"approve": "approved", "save": row["status"], "skip": "skipped"}[action]
    pc.execute("UPDATE support_messages SET body=?, subject=?, status=? WHERE id=?", (text, subject, status, aid))
    if action == "skip":
        pc.execute("UPDATE support_messages SET status='answered', note='handled by the owner' WHERE id=? AND status IN ('new','escalated')",
                   (row["in_reply_to"],))
    pc.commit()
    sent = support.send_approved(pc) if action == "approve" else 0
    return jsonify(ok=True, sent=sent)


@bp.post("/admin/support/<int:qid>/reply")
@admin_required
def admin_support_reply(qid):
    """The owner writes the answer to an email AI didn't draft (sensitive topics)."""
    pc = _app().platform_conn()
    q = pc.execute("SELECT * FROM support_messages WHERE id=? AND direction='in'", (qid,)).fetchone() or abort(404)
    text = str(body().get("body") or "").strip()[:8000]
    if not text:
        return jsonify(error="empty", message="Write the answer first."), 400
    subject = q["subject"] if (q["subject"] or "").lower().startswith("re:") else f"Re: {q['subject'] or 'your email'}"
    pc.execute("INSERT INTO support_messages (direction, thread, in_reply_to, to_email, account_id, user_id, subject, body, "
               "category, status, created_at) VALUES ('out',?,?,?,?,?,?,?,?, 'approved', ?)",
               (q["thread"], q["id"], q["from_email"], q["account_id"], q["user_id"], subject[:300], text, q["category"],
                db.now()))
    pc.commit()
    return jsonify(ok=True, sent=support.send_approved(pc))


@bp.post("/admin/support/<int:qid>/redraft")
@admin_required
def admin_support_redraft(qid):
    try:
        support.redraft(_app().platform_conn(), qid)
    except Exception as exc:
        return jsonify(error="no_draft", message=str(exc)[:240]), 400
    return jsonify(ok=True)


@bp.post("/admin/support/<int:qid>/close")
@admin_required
def admin_support_close(qid):
    pc = _app().platform_conn()
    pc.execute("UPDATE support_messages SET status='answered', note='closed by the owner without an answer' WHERE id=? AND direction='in'", (qid,))
    pc.execute("UPDATE support_messages SET status='skipped' WHERE in_reply_to=? AND direction='out' AND status='draft'", (qid,))
    pc.commit()
    return jsonify(ok=True)


@bp.get("/admin/support/guide")
@admin_required
def admin_support_guide():
    pc = _app().platform_conn()
    return jsonify(text=support.guide(pc), custom=bool(db.get_setting(pc, "support_guide")), max=support.GUIDE_MAX)


@bp.post("/admin/support/guide")
@admin_required
def admin_support_guide_save():
    pc = _app().platform_conn()
    data = body()
    if data.get("reset") is True:
        support.reset_guide(pc)
    else:
        try:
            support.save_guide(pc, str(data.get("text") or ""))
        except ValueError as exc:
            return jsonify(error="bad_guide", message=str(exc)), 400
    return jsonify(text=support.guide(pc), custom=bool(db.get_setting(pc, "support_guide")), max=support.GUIDE_MAX)


@bp.post("/admin/support/autopilot")
@admin_required
def admin_support_autopilot():
    on = bool(body().get("on"))
    db.set_setting(_app().platform_conn(), "support_autopilot", "1" if on else "0")
    return jsonify(autopilot=on)


@bp.post("/admin/support/check")
@admin_required
def admin_support_check():
    """Read the support inbox now instead of waiting for the next run."""
    if not support.configured():
        return jsonify(error="not_configured", message="Add the support inbox (IMAP) details in Admin, AdxLead email, first."), 400
    try:
        return jsonify(support.run(_app().platform_conn()))
    except Exception as exc:
        return jsonify(error="failed", message=f"Couldn't read the inbox: {str(exc)[:200]}"), 400


@bp.post("/admin/signup-auto-approve")
@admin_required
def admin_signup_auto_approve():
    """Owner's switch: on = a confirmed business email starts the trial at once; off = new accounts wait for approval."""
    on = bool(body().get("on"))
    db.set_setting(_app().platform_conn(), "signup_auto_approve", "1" if on else "0")
    return jsonify(on=on)


@bp.post("/admin/customer-platform-keys")
@admin_required
def admin_customer_platform_keys():
    """Owner's switch: on = a customer without its own Places / Firecrawl / Reoon / ZeroBounce key uses the platform's
    key (and the platform pays); off = such a customer gets the free search and this server's own website reads only."""
    on = bool(body().get("on"))
    db.set_setting(_app().platform_conn(), ss.PLATFORM_KEYS_SETTING, "1" if on else "0")
    return jsonify(on=on)


@bp.get("/settings/key-usage")
@api_login_required
def settings_key_usage():
    """This account's calls with lead data keys, last 30 days: whose key paid (own / platform) or this server read it."""
    from .. import keyusage
    from ..config import ACCOUNT_OWN_KEYS
    c = conn()
    out = keyusage.summary(c, days=30)
    out["own_keys"] = {n: bool(ss.get_env_value(c, n)) for n in sorted(ACCOUNT_OWN_KEYS)}
    out["platform_keys"] = (not db.is_tenant(c)) or ss.customers_use_platform_keys(c)
    return jsonify(out)


@bp.post("/admin/customers-paused")
@admin_required
def admin_customers_paused():
    """Owner's switch: stop every customer account from finding and sending (the owner's own work goes on)."""
    paused = bool(body().get("paused"))
    pc = _app().platform_conn()
    db.set_setting(pc, "platform_paused", "1" if paused else "0")
    db.log_event(pc, None, "customers_paused" if paused else "customers_resumed", session.get("user"))
    return jsonify(paused=paused)


@bp.get("/settings/link-dns")
@api_login_required
def link_dns():
    """The DNS record the user adds so links in their emails use their own domain, and whether it already works.
    ?campaign=<id> checks that campaign's own link domain (a second business on its own domain); ?host= checks an
    address typed in the form before it is saved."""
    from urllib.parse import urlparse
    server = [env("SERVER_PUBLIC_IP")] if net.ip_allowed(env("SERVER_PUBLIC_IP") or "") else _ips(request.host.split(":")[0])
    url = env("PUBLIC_BASE_URL") or ""
    if request.args.get("host"):
        try:
            url = links.clean(request.args["host"])
        except ValueError as exc:
            return jsonify(error="bad_request", message=str(exc)), 400
    elif request.args.get("campaign", "").isdigit():
        camp = campaigns.get(conn(), int(request.args["campaign"])) or abort(404)
        url = links.of_campaign_settings(campaigns._json(camp["settings"])) or url
    host = (urlparse(url).hostname or "").lower()
    parts = host.split(".")
    name, domain = (parts[0], ".".join(parts[1:])) if len(parts) > 2 else ("@" if host else "link", host)
    found = _ips(host) if host else []
    points = bool(found) and bool(server) and set(found) & set(server) != set()
    https_ok = _link_https_ok(host) if points else (None if not host else False)
    if points and not https_ok:
        _ask_owner_to_serve(host)
    return jsonify(server_ips=server, host=host, record={"type": "A", "name": name, "domain": domain, "value": server[0] if server else ""},
                   found_ips=found, points=points if host else None, https=https_ok)


def _ask_owner_to_serve(host):
    """A link domain points here but the server doesn't serve it yet: tell the platform owner (once a day per domain)
    the one command that adds it. Never the customer's own alert address."""
    pc = _app().platform_conn()
    key = f"link_domain_asked:{host}"
    last = db.get_setting(pc, key)
    if last and (now() - parse_iso(last)).total_seconds() < 86400:
        return
    db.set_setting(pc, key, iso(now()))
    pc.commit()
    who = db.account_id_of(conn())
    with account_env(None):
        notify.owner(f"Link domain to add: {host}",
                     f"Account {who} set the link domain {host}. Its DNS points to this server, but the server doesn't "
                     f"serve it yet, so links in that account's emails won't open.\n\nOn the server run:\n"
                     f"cd ~/adxlead && sudo bash deploy/add-link-domain.sh {host}")


def _link_https_ok(host):
    """True when https://host already serves this app's public pages (the server has the domain and its certificate).
    DNS alone isn't enough: a new link domain also has to be added on the server once."""
    try:
        r = net.fetch_page(f"https://{host}/privacy", timeout=5, max_bytes=200_000, max_seconds=8)
        return r.status_code == 200 and "privacy" in (r.text or "").lower()
    except Exception:
        return False


def _visible_env_fields():
    """Owner: every setting. Customer account: only its own settings (never platform AI or data keys)."""
    from ..config import ACCOUNT_ENV, ACCOUNT_OWN_KEYS
    tenant = db.is_tenant(conn())
    return [f for f in ss.ENV_FIELDS if not tenant or f[0] in ACCOUNT_ENV or f[0] in ACCOUNT_OWN_KEYS]


def _visible_config_fields():
    platform_only = {"hunter.maps.scraper.concurrency"}
    tenant = db.is_tenant(conn())
    return [f for f in ss.CONFIG_FIELDS if not (tenant and f[0] in platform_only)]


@bp.get("/settings")
@api_login_required
def settings_get():
    c, conf = conn(), cfg()
    keys = []
    for name, label, help_, secret, group in _visible_env_fields():
        saved = ss.get_env_value(c, name) or (env(name) if not db.is_tenant(c) else "")
        keys.append({"name": name, "label": label, "help": help_, "secret": secret, "group": group,
                     "value": None if secret else saved, "is_set": bool(saved),
                     "masked": ss.masked(saved) if secret else None, "unreadable": ss.unreadable(c, name)})
    business = [{"path": p, "label": l, "help": h, "kind": k, "value": ss.config_value(conf, p)}
                for p, l, h, k in _visible_config_fields()]
    return jsonify(keys=keys, business=business, first_login=ss.FIRST_PASSWORD_FILE.exists(),
                   autopilot_paused=db.autopilot_paused(c))


@bp.put("/settings/keys")
@api_login_required
@account_owner_required          # mailbox passwords, payment keys, link domain: an invited member could redirect payments
def settings_keys():
    data, c, changed = body(), conn(), 0
    allowed = {f[0] for f in _visible_env_fields()}
    for name, _l, _h, secret, _g in _visible_env_fields():
        if name not in data:
            continue
        val = str(data[name] or "").strip()
        if secret and not val:
            continue
        if name == "BULK_PROVIDER" and val not in ("",) + bulk.PROVIDERS:
            return jsonify(error="bad_request", message="Bulk email service must be Mailchimp or Brevo."), 400
        if name == "BULK_SYNC_CLIENTS" and val not in ("", "on"):
            return jsonify(error="bad_request", message="Turn automatic adding on or off."), 400
        ss.set_env_value(c, name, val)
        changed += 1
    for name in data.get("clear", []):
        if name in allowed:
            ss.set_env_value(c, name, "")
            if not db.is_tenant(c):          # a customer account never touches the process environment
                import os
                os.environ.pop(name, None)
            changed += 1
    return jsonify(ok=True, changed=changed)


@bp.put("/settings/business")
@api_login_required
def settings_business():
    data, errors = body(), []
    if "deals.max_extra_discount" in data and user_role() != "owner":
        # the most a proposal may be discounted is the account owner's limit, not a team member's
        return jsonify(error="forbidden", message="Only the account owner can change the maximum discount."), 403
    for path, label, _h, kind in _visible_config_fields():
        if path not in data:
            continue
        v = data[path]
        try:
            if kind == "bool":
                v = bool(v)
            elif kind == "int":
                v = int(float(v))
                if path == "deals.max_extra_discount" and not 0 <= v <= 100:
                    return jsonify(ok=False, message="Max extra discount must be 0-100%."), 400
            elif kind in ("csv", "lines"):
                v = [str(x).strip() for x in (v if isinstance(v, list) else str(v).replace(",", "\n").splitlines()) if str(x).strip()]
            else:
                v = str(v).strip()
            ss.save_config_value(conn(), path, v)
        except (ValueError, TypeError):
            errors.append(label)
    if errors:
        return jsonify(ok=False, message="Must be a number: " + ", ".join(errors)), 400
    return jsonify(ok=True)


@bp.post("/settings/password")
@api_login_required
def settings_password():
    data = body()
    if session.get("uid"):
        try:
            pc = _app().platform_conn()
            session["tv"] = accounts.change_password(pc, session["uid"], data.get("current", ""), str(data.get("new", "")))
            row = pc.execute("SELECT created_at, password_hash FROM users WHERE id=?", (session["uid"],)).fetchone()
            session["us"] = accounts.session_stamp(row)       # this browser stays signed in, every other one ends
        except accounts.AuthFailed as exc:
            return jsonify(error=exc.reason, message=exc.message), 400
        return jsonify(ok=True)
    if not ss.check_password(_app().platform_conn(), str(data.get("current", ""))):
        return jsonify(error="wrong_password", message="Current password is wrong."), 400
    try:
        ss.change_password(_app().platform_conn(), str(data.get("new", "")))
    except ValueError as exc:
        return jsonify(error="weak_password", message=str(exc)), 400
    session["pv"] = _app()._password_version()
    return jsonify(ok=True)


@bp.post("/settings/test/<what>")
@api_login_required
def settings_test(what):
    if what in ("claude", "ai") and not is_admin():
        # platform AI keys are the owner's: a customer must not read the providers' error texts (or spend calls) here
        return jsonify(error="forbidden", message="AI is included in your plan; there is nothing to test here."), 403
    ok, msg = _app().run_integration_test(what)
    return jsonify(ok=ok, message=msg), (200 if ok else 400)


# ------------------------------------------------------------------ notifications
@bp.get("/notifications")
@api_login_required
def notifications():
    c = conn()
    seen = int(db.get_setting(c, "notifications_seen_id", "0") or 0)
    qs = ",".join("?" * len(NOTIFY_TYPES))
    items = rows(c.execute(
        f"SELECT e.id, e.lead_id, e.type, e.detail, e.created_at, l.company FROM events e LEFT JOIN leads l ON l.id=e.lead_id "
        f"WHERE e.type IN ({qs}) ORDER BY e.id DESC LIMIT 50", NOTIFY_TYPES))
    esc = c.execute("SELECT COUNT(*) FROM messages WHERE status='escalated'").fetchone()[0]
    for i in items:
        i["unread"] = i["id"] > seen
    return jsonify(items=items, unread=sum(1 for i in items if i["unread"]), pending_approvals=esc)


@bp.post("/notifications/read")
@api_login_required
def notifications_read():
    last = conn().execute("SELECT MAX(id) FROM events").fetchone()[0] or 0
    db.set_setting(conn(), "notifications_seen_id", str(last))
    return jsonify(ok=True)


@bp.errorhandler(404)
def not_found(_e):
    return jsonify(error="not_found"), 404


@bp.errorhandler(400)
def bad_request(_e):
    return jsonify(error="bad_request"), 400


# ------------------------------------------------------------------ calls booked on the booking page (booking.py)
def _cal_base():
    """Where the calendar feed link points: a configured address only, never the request's Host header (a forged
    Host would otherwise end up in the link the user pastes into Google Calendar). Same address as sign-up emails."""
    return _app_url("").rstrip("/")


@bp.get("/calendar")
@api_login_required
def calendar_get():
    """Booked calls, calls added by hand, time off and busy times between ?from and ?to (ISO), plus the calendar links."""
    from ..schedule import parse as _p
    try:
        a = _p(request.args.get("from", "")) or None
        b = _p(request.args.get("to", "")) or None
    except Exception:  # noqa: BLE001
        a = b = None
    now = datetime.now(timezone.utc)
    a = (a or now - timedelta(days=7)).astimezone(timezone.utc)
    b = (b or now + timedelta(days=35)).astimezone(timezone.utc)
    if b <= a or b - a > timedelta(days=62):
        return jsonify(error="range", message="Show at most two months at a time."), 400
    c = conn()
    return jsonify(events=bookcal.events(c, a, b), **bookcal.status(c, _cal_base()))


@bp.post("/calendar/blocks")
@api_login_required
def calendar_block_add():
    data = body()
    try:
        bid = bookcal.add_block(conn(), data.get("kind"), data.get("start"), data.get("end"), data.get("title"))
    except bookcal.CalendarError as exc:
        return jsonify(error="invalid", message=str(exc)), 400
    return jsonify(ok=True, id=bid)


@bp.delete("/calendar/blocks/<int:bid>")
@api_login_required
def calendar_block_delete(bid):
    return jsonify(ok=True) if bookcal.delete_block(conn(), bid) else abort(404)


@bp.post("/calendar/feed")
@api_login_required
def calendar_feed_new():
    """Make the private address to add in Google Calendar (a new one replaces the old one)."""
    c = conn()
    bookcal.new_feed(c)
    return jsonify(ok=True, **bookcal.status(c, _cal_base()))


@bp.delete("/calendar/feed")
@api_login_required
def calendar_feed_stop():
    c = conn()
    bookcal.stop_feed(c)
    return jsonify(ok=True, **bookcal.status(c, _cal_base()))


@bp.post("/calendar/busy")
@api_login_required
def calendar_busy_connect():
    """Read busy times from the user's own calendar through its secret iCal address."""
    c = conn()
    try:
        n = bookcal.connect_busy(c, body().get("url"))
    except bookcal.CalendarError as exc:
        return jsonify(error="invalid", message=str(exc)), 400
    return jsonify(ok=True, found=n, **bookcal.status(c, _cal_base()))


@bp.post("/calendar/busy/check")
@api_login_required
def calendar_busy_check():
    c = conn()
    bookcal.refresh_busy(c, force=True)
    return jsonify(ok=True, **bookcal.status(c, _cal_base()))


@bp.delete("/calendar/busy")
@api_login_required
def calendar_busy_disconnect():
    c = conn()
    bookcal.disconnect_busy(c)
    return jsonify(ok=True, **bookcal.status(c, _cal_base()))


@bp.get("/bookings")
@api_login_required
def bookings_list():
    return jsonify(items=booking.upcoming(conn(), days=60))


@bp.post("/bookings/<int:bid>/cancel")
@api_login_required
def booking_cancel(bid):
    data = body()
    if data.get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm to cancel the call. The lead gets an email."), 400
    c = conn()
    row = c.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone() or abort(404)
    lead = db.get_lead(c, row["lead_id"]) or abort(404)
    try:
        booking.cancel(c, row, "owner", campaigns.for_lead(c, cfg(), lead), reason=str(data.get("reason") or ""))
    except booking.BookingError as exc:
        return jsonify(error="bad_request", message=str(exc)), 400
    return jsonify(ok=True)


@bp.post("/bookings/<int:bid>/outcome")
@api_login_required
def booking_outcome(bid):
    """After the call: held | no_show. A no-show queues the recovery email (or a draft, off autopilot)."""
    c = conn()
    row = c.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone() or abort(404)
    db.get_lead(c, row["lead_id"]) or abort(404)
    try:
        d = body()
        row = booking.set_outcome(c, row, str(d.get("outcome") or ""), cfg(), notes=str(d.get("notes") or ""),
                                  next_step=str(d.get("next_step") or ""))
    except booking.BookingError as exc:
        return jsonify(error="bad_request", message=str(exc)), 400
    return jsonify(ok=True, outcome=row["outcome"])


def _call_out(row):
    from datetime import datetime, timezone
    from ..schedule import parse
    started = bool(row["start_at"]) and parse(row["start_at"]) <= datetime.now(timezone.utc)
    return {"id": row["id"], "status": row["status"], "start_at": row["start_at"], "end_at": row["end_at"],
            "lead_tz": row["lead_tz"], "note": row["note"], "outcome": row["outcome"],
            "can_mark": row["status"] == "booked" and started and not row["outcome"]}


@bp.get("/leads/<int:lead_id>/call")
@api_login_required
def lead_call(lead_id):
    """The lead's latest booked call (AdxLead booking page) and its Call Prep Brief, if any."""
    from .. import callprep
    c = conn()
    db.get_lead(c, lead_id) or abort(404)
    row = c.execute("SELECT * FROM bookings WHERE lead_id=? AND start_at IS NOT NULL ORDER BY start_at DESC LIMIT 1",
                    (lead_id,)).fetchone()
    if row is None:
        return jsonify(call=None, prep=None)
    return jsonify(call=_call_out(row), prep=callprep.saved(row))


@bp.post("/leads/<int:lead_id>/call/prep")
@api_login_required
def lead_call_prep(lead_id):
    """Make (or remake) the Call Prep Brief for the lead's latest booked call."""
    from .. import callprep
    c = conn()
    lead = db.get_lead(c, lead_id) or abort(404)
    row = c.execute("SELECT * FROM bookings WHERE lead_id=? AND status='booked' AND start_at IS NOT NULL "
                    "ORDER BY start_at DESC LIMIT 1", (lead_id,)).fetchone()
    if row is None:
        return jsonify(error="bad_request", message="This lead has no booked call."), 400
    return jsonify(prep=callprep.build(c, lead, cfg(), row))


@bp.get("/interest/options")
@api_login_required
def interest_options():
    """Ways a campaign can answer interested people, and whether this plan has the booking page."""
    c = conn()
    allowed = plans.rules(c, db.account_id_of(c)).get("booking") is not False
    return jsonify(modes=[{"id": m, "label": booking.MODE_LABELS[m], "allowed": m != "booking" or allowed} for m in booking.MODES],
                   defaults=booking.DEFAULT_BOOKING, durations=list(booking.DURATIONS), booking_allowed=allowed,
                   link_domain=env("PUBLIC_BASE_URL"))


# ------------------------------------------------------------------ Telegram: booking notifications (telegram.py)
def _telegram_state():
    pc = _app().platform_conn()
    acct = db.account_id_of(conn())
    chat = telegram.chat_of(pc, acct)
    return {"available": telegram.configured(), "connected": bool(chat),
            "name": (chat or {}).get("name") or "", "since": (chat or {}).get("linked_at")}


@bp.get("/telegram")
@api_login_required
def telegram_get():
    return jsonify(_telegram_state())


@bp.post("/telegram/link")
@api_login_required
def telegram_link():
    if not telegram.configured():
        return jsonify(error="not_available", message="Telegram notifications aren't available yet."), 400
    try:
        url = telegram.start_link(_app().platform_conn(), db.account_id_of(conn()))
    except RuntimeError as exc:
        return jsonify(error="telegram", message=str(exc)), 502
    return jsonify(url=url)


@bp.post("/telegram/check")
@api_login_required
def telegram_check():
    if not telegram.configured():
        return jsonify(_telegram_state())
    try:
        telegram.poll(_app().platform_conn())
    except RuntimeError as exc:
        return jsonify(error="telegram", message=str(exc)), 502
    return jsonify(_telegram_state())


@bp.delete("/telegram")
@api_login_required
def telegram_disconnect():
    telegram.disconnect(_app().platform_conn(), db.account_id_of(conn()))
    return jsonify(_telegram_state())


@bp.post("/admin/telegram/test")
@admin_required
def telegram_test():
    """Admin: check the bot token works (getMe)."""
    try:
        return jsonify(ok=True, bot=telegram.bot_username(_app().platform_conn()))
    except RuntimeError as exc:
        return jsonify(error="telegram", message=str(exc)), 400


# ------------------------------------------------------------------ campaign email formats (formats.py)
@bp.post("/campaigns/formats/draft")
@api_login_required
def campaign_formats_draft():
    """AI drafts 2-5 email formats from the campaign as it is in the form (nothing is saved)."""
    data = body()
    c = conn()
    camp = campaigns.get(c, int(data["campaign_id"])) if str(data.get("campaign_id") or "").isdigit() else None
    lcfg = campaigns.with_plan(c, campaigns.merged(cfg(), camp), camp) if camp else campaigns.merged(cfg(), None)
    s = data.get("settings") or {}
    for k, v in ((s.get("offer") or {})).items():
        if k in campaigns.OFFER_KEYS and v not in (None, "", []):
            lcfg.setdefault("offer", {})[k] = v
    if (s.get("qualifier") or {}).get("ideal_customer"):
        lcfg.setdefault("qualifier", {})["ideal_customer"] = s["qualifier"]["ideal_customer"]
    for src in ("maps", "job_boards", "hiring"):
        if (s.get("hunter") or {}).get(src):
            lcfg.setdefault("hunter", {}).setdefault(src, {}).update(s["hunter"][src])
    if data.get("playbook"):
        lcfg["playbook"] = playbook.clean(data["playbook"])
    if data.get("starter"):
        return jsonify(items=formats.starter(lcfg), placeholders=list(formats.PLACEHOLDERS), steps=formats.STEP_NAMES)
    if plans.rules(c, _account(), cfg()).get("ai_drafts") is not None:
        return jsonify(error="not_in_plan", message="On the trial, start from the basic formats and edit them yourself."), 402
    facts = pricing.price_summary_text() if campaigns.uses_cloudesk_pricing(lcfg) else ""
    try:
        items = formats.draft(lcfg, int(data.get("count") or 4), facts)
    except formats.FormatError as exc:
        return jsonify(error="draft_failed", message=str(exc)), 400
    except Exception as exc:
        log.warning("format draft failed: %s", exc)
        return jsonify(error="draft_failed", message="The AI couldn't write formats right now. Try again in a minute."), 502
    return jsonify(items=items, placeholders=list(formats.PLACEHOLDERS), steps=formats.STEP_NAMES)


# ------------------------------------------------------------------ Sales Plan suggestions (insights.plan_suggestions)
@bp.get("/campaigns/<int:cid>/sales-plan/suggestions")
@api_login_required
def sales_plan_suggestions(cid):
    """Ideas for the campaign's Sales Plan from its own results (which buyer types / markets reply). Read only."""
    from .. import salesplan as _sp
    c = conn()
    camp = campaigns.get(c, cid) or abort(404)
    plan = _sp.stored(camp)
    return jsonify(items=insights.plan_suggestions(c, cid, plan) if plan else [])


@bp.post("/campaigns/<int:cid>/sales-plan/suggestions/<sid>/apply")
@api_login_required
def sales_plan_suggestion_apply(cid, sid):
    """Apply one suggestion to the stored plan. The changed plan is no longer approved: the user approves it again."""
    from .. import salesplan as _sp
    if body().get("confirm") is not True:
        return jsonify(error="confirm", message="Confirm the change first."), 400
    c = conn()
    camp = campaigns.get(c, cid) or abort(404)
    plan = _sp.stored(camp)
    if not plan:
        return jsonify(error="no_plan", message="This campaign has no Sales Plan yet."), 404
    hit = next((s for s in insights.plan_suggestions(c, cid, plan) if s["id"] == str(sid)), None)
    if not hit:
        return jsonify(error="gone", message="This suggestion no longer applies. Reload the list."), 404
    try:
        new = insights.apply_change(plan, hit["change"])
    except insights.ChangeError as exc:
        return jsonify(error="change", message=str(exc)), 409
    new["approved"], new["approved_at"] = False, ""
    saved = _sp.save(c, cid, new)
    db.log_event(c, None, "sales_plan.suggestion_applied", json.dumps({"campaign_id": cid, "change": hit["change"]}))
    return jsonify(plan=saved)


# ------------------------------------------------------------------ Sales Plan (salesplan.py, salesplan_ai.py)
SALES_PLAN_AI_PER_DAY = 20          # AI drafts/revisions per account per day


def _plan_content(p):
    """A plan without its approval/time stamps, to tell whether anything really changed."""
    return {k: v for k, v in (p or {}).items() if k not in ("approved", "approved_at", "updated_at")}


def _sales_plan_ai_slot(c):
    """Count one AI Sales Plan draft for today in the account's own database; False when today's are used up."""
    key = f"sales_plan_ai:{datetime.now(timezone.utc).date().isoformat()}"
    row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    used = int(row[0]) if row and str(row[0]).isdigit() else 0
    if used >= SALES_PLAN_AI_PER_DAY:
        return False
    c.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(used + 1)))
    c.commit()
    return True


def _sales_plan_out(p):
    from .. import salesplan
    return jsonify(plan=p, examples=list(salesplan.EXAMPLES), goals=[{"id": k, "label": v["label"]} for k, v in goals.GOALS.items()])


@bp.get("/campaigns/<int:cid>/sales-plan")
@api_login_required
def campaign_sales_plan_get(cid):
    from .. import salesplan
    camp = campaigns.get(conn(), cid) or abort(404)
    return _sales_plan_out(salesplan.stored(camp))


@bp.post("/campaigns/<int:cid>/sales-plan/draft")
@api_login_required
def campaign_sales_plan_draft(cid):
    """AI drafts (or, with feedback, revises) the campaign's Sales Plan from its website, the business profile, the
    user's own words and answers. Saved NOT approved; an approved plan stays approved only if nothing changed."""
    from .. import salesplan, salesplan_ai
    c = conn()
    camp = campaigns.get(c, cid) or abort(404)
    d = body()
    notes = str(d.get("notes") or "")[:4000]
    feedback = str(d.get("feedback") or "")[:2000]
    answers = {str(k)[:30]: str(v)[:600] for k, v in (d.get("answers") or {}).items()} if isinstance(d.get("answers"), dict) else {}
    answers = dict(list(answers.items())[:10])
    if llm.available():
        try:
            plans.use_ai_draft(c, _account(), cfg())
        except plans.NotInPlan as exc:
            return jsonify(error="not_in_plan", message=str(exc)), 402
        if not _sales_plan_ai_slot(c):
            return jsonify(error="rate_limited", message="You've used today's AI drafts for Sales Plans. "
                                                        "Edit the plan yourself, or try again tomorrow."), 429
    lcfg = campaigns.merged(cfg(), camp)
    offer = {"one_liner": str((lcfg.get("offer") or {}).get("one_liner") or "")[:1500]}
    profile = _profile(c, camp["profile_id"], db.account_id_of(c)) or {}
    site_text = ""
    url = str((lcfg.get("offer") or {}).get("website") or profile.get("website") or "").strip()
    if url:
        try:      # read_site fetches through net.fetch_page (SSRF guard)
            site_text = "\n".join(f"{pg['title']}. {pg['description']} {pg['text']}" for pg in site_import.read_site(url, max_pages=3))[:8000]
        except Exception as exc:
            log.info("Sales Plan draft: could not read %s: %s", url[:80], exc)
    old = salesplan.stored(camp)
    if feedback and old:
        new = salesplan_ai.revise(old, feedback, profile, offer, site_text, notes, answers, cfg())
    else:
        new = salesplan_ai.draft(profile, offer, site_text, "\n".join(x for x in (notes, feedback) if x), answers, cfg())
    if old and old["approved"] and _plan_content(old) == _plan_content(new):
        new = old                                    # nothing changed: stays approved
    elif old and old["approved_at"]:
        new = {**new, "approved_at": old["approved_at"]}     # kept so the app can say "changed after approval"
    plan = salesplan.save(c, camp["id"], new)
    db.log_event(c, None, "sales_plan_drafted", camp["name"])
    return _sales_plan_out(plan)


@bp.put("/campaigns/<int:cid>/sales-plan")
@api_login_required
def campaign_sales_plan_put(cid):
    """The user's edits to the plan; approve=true approves it (only an approved plan drives the agents)."""
    from .. import salesplan
    c = conn()
    camp = campaigns.get(c, cid) or abort(404)
    d = body()
    if not isinstance(d.get("plan"), dict):
        return jsonify(error="bad_request", message="Send the plan."), 400
    old = salesplan.stored(camp)
    # the server decides these four (the app sends the plan back as it loaded it)
    edited = {k: v for k, v in d["plan"].items() if k not in ("questions", "approved", "approved_at", "updated_at")}
    new = salesplan.clean({**(old or {}), **edited, "approved": False, "updated_at": "",
                           "approved_at": (old or {}).get("approved_at", "")})   # kept: "changed after approval"
    if d.get("approve"):
        if (cat := abuse.prohibited("", f"{new['offer']}\n{new['summary']}")):
            return jsonify(error="prohibited", message=f"This offer looks like {cat}, which AdxLead can't be used to promote."), 400
        if not any(new["sources"].values()):
            return jsonify(error="bad_request", message="Turn on at least one way to find buyers before approving."), 400
        new = salesplan.approve(new)
    plan = salesplan.save(c, camp["id"], new)
    if plan["approved"]:
        _sales_plan_fill_campaign(c, campaigns.get(c, camp["id"]), plan)
        db.log_event(c, None, "sales_plan_approved", camp["name"])
    return _sales_plan_out(plan)


def _sales_plan_fill_campaign(c, camp, plan):
    """Approving a plan fills the older campaign fields that are still empty (ideal customer, playbook roles and
    angle), so agents that read them work the same way. Nothing the user set is overwritten."""
    s = campaigns._json(camp["settings"])
    q = s.setdefault("qualifier", {})
    if not str(q.get("ideal_customer") or "").strip():
        parts = ["; ".join(b["name"] + (f" ({b['why']})" if b["why"] else "") for b in plan["buyers"])]
        if plan["not_fit"]:
            parts.append("Not a fit: " + "; ".join(plan["not_fit"]))
        q["ideal_customer"] = ". ".join(p for p in parts if p)[:1500]
    pb = playbook.for_campaign(camp)
    raw = playbook.clean(json.loads(camp["playbook"] or "{}")) if pb else playbook.clean(
        {"type": plan["like"] if plan["like"] in playbook.TYPES else "custom"})
    raw["contact_roles"] = raw["contact_roles"] or plan["contact_roles"]
    raw["angle"] = raw["angle"] or plan["angle"]
    raw["buyer"] = raw["buyer"] or q["ideal_customer"][:800]
    raw["report"] = bool(plan["report"])
    c.execute("UPDATE campaigns SET settings=?, playbook=?, updated_at=? WHERE id=?",
              (json.dumps(s), json.dumps(playbook.clean(raw)), db.now(), camp["id"]))
    c.commit()
