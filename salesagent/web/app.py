"""Dashboard + public audit/proposal pages.
Run: gunicorn -w 1 --threads 4 -b 127.0.0.1:43140 salesagent.web.app:app"""
import logging
import hashlib
import hmac
import json
import os
from urllib.parse import urlparse
from pathlib import Path
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import date, timedelta
from functools import wraps

from flask import Flask, abort, flash, g, has_request_context, redirect, render_template, request, Response, session, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

from .. import campaigns, net, cli, db, deals, mailboxes, optout, webhooks, payments, pricing, twofa
from .. import settings_store as ss
from ..config import env, load_config, reset_account_env, set_account_env
from ..schedule import iso, parse as schedule_parse

app = Flask(__name__)
log = logging.getLogger(__name__)
app.secret_key = secrets.token_hex(32)  # replaced by the saved secret on first request
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=6 * 1024 * 1024,
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=12))
# gunicorn only listens on 127.0.0.1 behind nginx, so the one proxy hop is trusted
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

# Login throttling: 5 failed attempts per IP (or per user name) in 15 minutes -> 15 minute lockout
MAX_FAILS, WINDOW = 5, 15 * 60
USER_MAX_FAILS = 50          # many IPs guessing one user name: slow them down without letting one attacker lock the owner out
MAX_TRACKED = 10000
_fails = defaultdict(deque)

PUBLIC_ENDPOINTS = {"login", "audit_page", "proposal_page", "static", "unsubscribe_page", "payment_webhook", "saas_webhook",
                    "ses_webhook",
                    "booking_page", "inbound_capture", "inbound_google", "subscribe_capture", "subscribe_confirm"}
BOARD = ["in_sequence", "replied", "interested", "meeting_booked", "proposal_sent", "won", "nurture"]

_conn = None
_local = threading.local()
_init_lock = threading.Lock()
_job = {"running": None, "last": None}
_lock = threading.Lock()


def conn():
    """One SQLite connection per thread. gunicorn runs 4 threads and the app fires requests in
    parallel; sharing one sqlite3 connection between threads corrupts calls ("API misuse")."""
    global _conn
    first = _conn
    if first is None:
        with _init_lock:
            if _conn is None:
                c = db.connect(app.config.get("DB_PATH"))
                ss.migrate_plaintext(c)
                ss.apply_env(c)
                ss.ensure_password(c, env("DASHBOARD_PASSWORD"))
                campaigns.ensure_default(c, ss.apply_config(c, load_config()))
                mailboxes.ensure_main(c)
                app.secret_key = ss.flask_secret(c, env("FLASK_SECRET"))
                # the sign-in cookie only travels over HTTPS once the app's own address is HTTPS
                app.config["SESSION_COOKIE_SECURE"] = not app.testing and any(
                    (env(n) or "").startswith("https") for n in ("APP_URL", "DASHBOARD_URL", "PUBLIC_BASE_URL"))
                _local.__dict__.clear()
                _local.c, _local.owner = c, c
                _conn = c
            first = _conn
    if getattr(_local, "owner", None) is not first:      # new thread, or tests reset _conn
        path = app.config.get("DB_PATH")
        _local.c = first if path == ":memory:" else db.connect(path)
        _local.owner = first
        _local.tenants = {}
    acct = current_account()
    if acct == 1:
        return _local.c
    tenants = _local.__dict__.setdefault("tenants", {})
    if acct not in tenants:
        tenants[acct] = db.connect_tenant(acct, app.config.get("DB_PATH"))
    return tenants[acct]


def platform_conn():
    """The platform (owner) database: accounts, users, the shared business directory."""
    acct = getattr(_local, "account", None)
    _local.account = 1
    try:
        return conn()
    finally:
        _local.account = acct


def current_account():
    """The account this request or background job works for. Set only by sign-in (session) or by a job
    started from that session. Anything else is the owner/platform."""
    forced = getattr(_local, "account", None)
    if forced:
        return int(forced)
    if has_request_context():
        try:
            return int(session.get("account_id") or 1)
        except (TypeError, ValueError):
            return 1
    return 1


def run_as(account_id, fn, *a, **kw):
    """Run fn in this thread as an account (its database and its own settings)."""
    prev = getattr(_local, "account", None)
    _local.account = int(account_id)
    try:
        values = ss.account_values(conn())
        token = set_account_env(values)
        try:
            return fn(*a, **kw)
        finally:
            reset_account_env(token)
    finally:
        _local.account = prev


def _password_version():
    h = db.get_setting(platform_conn(), ss.PASSWORD_KEY) or ""
    return hashlib.sha256(h.encode()).hexdigest()[:16]


def login_keys(ip, name):
    """IP alone, IP + user, and the user name alone (with a much higher limit)."""
    # the same spelling sign-in uses (accounts.authenticate strips + lower-cases), so " a@b.com" can't get its own counter
    name = (name or "").strip().lower()[:100]
    return (f"ip:{ip}", f"ipuser:{ip}:{name}", f"user:{name}")


def _locked(*keys):
    now = time.monotonic()
    for k in keys:
        q = _fails.get(k)
        if not q:
            continue
        while q and now - q[0] > WINDOW:
            q.popleft()
        if len(q) >= (USER_MAX_FAILS if k.startswith("user:") else MAX_FAILS):
            return True
    return False


def _record_fail(*keys):
    now = time.monotonic()
    if len(_fails) > MAX_TRACKED:          # random user names must not fill the memory
        for k in [k for k, q in _fails.items() if not q or now - q[-1] > WINDOW]:
            _fails.pop(k, None)
        if len(_fails) > MAX_TRACKED:      # drop the entries with the fewest failures first, never wipe them all:
            # junk names that failed once must not push out a name or IP that is being guessed right now
            rank = lambda k: (len(_fails[k]), _fails[k][-1] if _fails[k] else 0)
            for k in sorted(_fails, key=rank)[:len(_fails) - MAX_TRACKED // 2]:
                _fails.pop(k, None)
    for k in keys:
        _fails[k].append(now)


def cfg():
    return ss.config_for(conn(), load_config)


# Website and app on separate hosts: adxlead.com = the public website, app.adxlead.com = the app. Turned on by the
# owner's app address (APP_URL, else Settings > Website "Dashboard address") pointing at an "app." host; until then
# everything stays on one host. Read from the process environment (the owner's), never a customer's settings.
BOTH_HOSTS = ("/api/v1/public/", "/api/v1/auth/me", "/audit/", "/proposal/", "/pay/", "/u/", "/book/", "/in/", "/s/", "/cal/",
              "/webhooks/", "/static/", "/privacy", "/_next/", "/favicon", "/icon", "/apple-icon", "/og.png",
              "/robots.txt", "/sitemap", "/llms.txt", "/llms-full.txt", "/maps/", "/health", "/" + __import__("salesagent.indexnow", fromlist=["KEY"]).KEY + ".txt")


def split_hosts():
    """(site host, app host, app base URL) when the website and the app live on different hosts, else None."""
    base = (os.environ.get("APP_URL") or os.environ.get("DASHBOARD_URL") or "").strip().rstrip("/")
    host = (urlparse(base).hostname or "").lower() if base.startswith("https://") else ""
    if not host.startswith("app.") or host.count(".") < 2:
        return None
    return host[4:], host, base


@app.before_request
def site_or_app():
    """adxlead.com serves the website (and the public pages every host serves); everything else moves to the app
    host. The app host sends website pages back to the website."""
    hosts = split_hosts()
    if not hosts:
        return None
    site, app_host, base = hosts
    host = (request.host or "").split(":")[0].lower()
    path = request.path
    shared = path.startswith(BOTH_HOSTS) or path.endswith(".md")
    code = 301 if request.method in ("GET", "HEAD") else 308
    qs = ("?" + request.query_string.decode("latin-1")) if request.query_string else ""
    if host == "www." + site:  # one website host: www moves to the bare domain
        return redirect(f"https://{site}{path}{qs}", code=code)
    if host == site:
        if shared or _is_site_page(path):
            return None
        return redirect(base + path + qs, code=code)
    if host == app_host:
        if path in LANDING_PATHS:
            return redirect("/today", code=302)
        if _is_site_page(path) and not shared:
            return redirect(f"https://{site}{path}{qs}", code=code)
    return None


@app.before_request
def init_store():
    conn()
    # a customer account's own settings answer env() for this request (never the owner's environment)
    g.account_env_token = set_account_env(ss.account_values(conn()))


@app.errorhandler(db.AccountClosed)
def account_closed(exc):
    """A closed account's links (audit, proposal, booking, inbound, webhooks...) and stale sign-ins: 404, never a 500.
    A browser still signed in to that account is signed out."""
    try:
        if int(session.get("account_id") or 0) == int(exc.args[0] if exc.args else -1):
            session.clear()
    except (TypeError, ValueError):
        pass
    if request.path.startswith("/api/"):
        return {"error": "not_found"}, 404
    return Response("Not found", status=404, mimetype="text/plain")


@app.teardown_request
def end_account_env(_exc=None):
    token = g.pop("account_env_token", None)
    if token is not None:
        reset_account_env(token)


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not session.get("user"):
            return redirect(url_for("login", next=request.path))
        if int(session.get("account_id") or 1) != 1:     # the classic dashboard is the owner's only
            return redirect("/")
        if session.get("pv") != _password_version():  # password changed -> other sessions end
            session.clear()
            return redirect(url_for("login", next=request.path))
        return fn(*a, **kw)
    return wrapper


API_CSRF_EXEMPT = {"api.api_login", "api.api_logout"}


@app.before_request
def csrf_protect():
    if request.blueprint == "api":
        if request.method in ("GET", "HEAD", "OPTIONS") or request.endpoint in API_CSRF_EXEMPT:
            if request.endpoint == "api.api_login" and not request.is_json:
                abort(415)  # JSON only: a plain HTML form on another site cannot post here
            return None
        token = session.get("csrf")
        if not token or not hmac.compare_digest(token, request.headers.get("X-CSRF-Token", "")):
            return {"error": "csrf", "message": "Session expired - reload the page."}, 403
        return None
    if request.method == "POST" and request.endpoint not in PUBLIC_ENDPOINTS:
        token = session.get("csrf")
        if not token or not hmac.compare_digest(token, request.form.get("csrf", "")):
            abort(400, "Invalid form token, reload the page.")


@app.after_request
def headers(resp):
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    resp.headers.setdefault("Content-Security-Policy", CSP_LANDING if _is_site_page(request.path) else CSP)
    resp.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    # HSTS is sent by nginx (deploy/nginx.conf), so it is not added here twice
    if request.path.startswith(("/api/", "/classic/")):
        # every API answer (JSON, CSV/ZIP exports, invoices) stays out of browser and proxy caches;
        # a route that wants caching sets its own Cache-Control first (setdefault keeps it)
        resp.headers.setdefault("Cache-Control", "no-store")
    elif request.path.startswith(PRIVATE_LINK_PREFIXES):
        # pages opened by a secret link (report, proposal, payment, booking, unsubscribe, sign-up confirm): never
        # indexed by a search engine that finds a forwarded link, never kept by a shared cache
        resp.headers.setdefault("Cache-Control", "private, no-store")
        resp.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
    return resp


PRIVATE_LINK_PREFIXES = ("/audit/", "/proposal/", "/pay/", "/book/", "/u/", "/s/", "/in/", "/cal/")


# The app is a static export with small inline boot scripts, so scripts need 'unsafe-inline'; everything is
# still limited to this site: no outside scripts, no data sent to other hosts, no framing.
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob: https:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
       "base-uri 'self'; form-action 'self'; object-src 'none'")

# The public landing page alone also loads Google Tag Manager (and the Google tags it runs). The app, login,
# audit, proposal and unsubscribe pages keep the strict policy above, so no lead data reaches Google.
LANDING_PATHS = ("/", "/index.html")
SITE_PREFIXES = ("/features", "/solutions", "/pricing", "/agencies", "/safety", "/security", "/help", "/about",
                 "/contact", "/terms", "/acceptable-use", "/cookies", "/refunds", "/tools", "/blog", "/trial", "/dpa", "/welcome",
                 "/outbound-sales-agent", "/inbound-sales-agent", "/proposal-and-payments", "/compare",
                 "/templates", "/integrations", "/glossary", "/demo", "/partners", "/changelog")


def _is_site_page(path):
    """The public website's pages (GTM allowed). The app, login and lead-facing pages are not."""
    return path in LANDING_PATHS or any(path == p or path.startswith(p + "/") or path == p + ".html" for p in SITE_PREFIXES)

_GOOGLE = ("https://www.googletagmanager.com https://*.googletagmanager.com https://*.google-analytics.com "
           "https://*.analytics.google.com https://*.g.doubleclick.net https://www.googleadservices.com "
           "https://www.google.com https://*.google.co.in")
CSP_LANDING = ("default-src 'self'; script-src 'self' 'unsafe-inline' " + _GOOGLE + "; style-src 'self' 'unsafe-inline'; "
               "img-src 'self' data: https:; font-src 'self' data:; connect-src 'self' " + _GOOGLE + "; "
               "frame-src https://www.googletagmanager.com https://td.doubleclick.net https://www.youtube-nocookie.com; frame-ancestors 'none'; "
               "base-uri 'self'; form-action 'self'; object-src 'none'")


app.jinja_env.filters["href"] = net.safe_href


@app.context_processor
def inject():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return {"csrf": session["csrf"], "job": _job, "paused": db.autopilot_paused(conn()),
            "role_names": pricing.ROLE_NAMES}


# ------------------------------------------------------------------ auth
@app.route("/classic/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        name = request.form.get("user", "")[:100]
        keys = login_keys(request.remote_addr, name)
        if _locked(*keys):
            flash("Too many failed attempts. Try again in 15 minutes.")
            return render_template("login.html", first_login=ss.FIRST_PASSWORD_FILE.exists()), 429
        user_ok = hmac.compare_digest(name.encode(), env("DASHBOARD_USER", "admin").encode())
        pw_ok = ss.check_password(conn(), request.form.get("password", ""))
        if not (user_ok and pw_ok):
            _record_fail(*keys)
            db.log_event(conn(), None, "login_failed", f"{request.remote_addr} {name}")
        if user_ok and pw_ok and twofa.enabled(conn()):
            # the old dashboard has no code field: with two-step sign-in on, sign in on the main page
            flash("Two-step sign-in is on. Log in on the main login page.")
            return redirect("/login")
        if user_ok and pw_ok:
            for k in keys:
                _fails.pop(k, None)
            session.clear()
            session.permanent = True
            session["user"] = name
            session["pv"] = _password_version()
            nxt, home_url = request.args.get("next", ""), url_for("home")
            # same-site paths only; a control character or backslash ("/\t/evil.com") is dropped by browsers or werkzeug and
            # would turn the path into "//evil.com"
            local = nxt.startswith("/") and not nxt.startswith("//") and not any(ch == "\\" or ord(ch) < 0x20 or ord(ch) == 0x7f for ch in nxt)
            return redirect(nxt if local else home_url)
        flash("Wrong user or password.")
    return render_template("login.html", first_login=ss.FIRST_PASSWORD_FILE.exists())


@app.route("/classic/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ------------------------------------------------------------------ dashboard
@app.route("/classic/")
@login_required
def home():
    c = conn()
    escalated = c.execute("SELECT m.*, l.company, l.email FROM messages m JOIN leads l ON l.id=m.lead_id "
                          "WHERE m.status IN ('escalated','draft') ORDER BY m.id").fetchall()
    drafts_deals = c.execute("SELECT d.id, d.quote, l.company, l.id AS lead_id FROM deals d JOIN leads l ON l.id=d.lead_id "
                             "WHERE d.status='draft' ORDER BY d.id DESC").fetchall()
    events = c.execute("SELECT e.*, l.company FROM events e LEFT JOIN leads l ON l.id=e.lead_id "
                       "WHERE e.type NOT IN ('inbox_seen','found') ORDER BY e.id DESC LIMIT 25").fetchall()
    from .. import mailer, report
    return render_template("home.html", escalated=escalated, deal_drafts=drafts_deals, events=events,
                           stats=cli.stats(c), sent_today=mailer.sent_today(c), cap=mailer.daily_cap(c, cfg()))


@app.route("/classic/pipeline")
@login_required
def pipeline():
    c = conn()
    cols = {s: c.execute("SELECT * FROM leads WHERE status=? ORDER BY updated_at DESC LIMIT 60", (s,)).fetchall()
            for s in BOARD}
    return render_template("pipeline.html", cols=cols)


@app.route("/classic/leads")
@login_required
def leads():
    status, source = request.args.get("status"), request.args.get("source")
    q, params = "SELECT * FROM leads WHERE 1=1", []
    if status:
        q += " AND status=?"
        params.append(status)
    if source:
        q += " AND source=?"
        params.append(source)
    rows = conn().execute(q + " ORDER BY score DESC NULLS LAST, id DESC LIMIT 500", params).fetchall()
    return render_template("leads.html", leads=rows, status=status, source=source, statuses=db.STATUSES)


@app.route("/classic/lead/<int:lead_id>")
@login_required
def lead(lead_id):
    c = conn()
    row = db.get_lead(c, lead_id) or abort(404)
    msgs = c.execute("SELECT * FROM messages WHERE lead_id=? ORDER BY id", (lead_id,)).fetchall()
    evs = c.execute("SELECT * FROM events WHERE lead_id=? ORDER BY id DESC LIMIT 50", (lead_id,)).fetchall()
    dls = [deals.get_deal(c, d["id"]) for d in c.execute("SELECT id FROM deals WHERE lead_id=? ORDER BY id DESC", (lead_id,))]
    return render_template("lead.html", lead=row, audit=db.latest_audit(c, lead_id), messages=msgs, events=evs,
                           deals=dls, packages=pricing.PACKAGES, max_extra=cfg().get("deals", {}).get("max_extra_discount", 0))


@app.post("/classic/lead/<int:lead_id>/update")
@login_required
def lead_update(lead_id):
    c = conn()
    fields = {}
    for f in ("email", "contact_name"):
        if request.form.get(f) is not None:
            v = request.form[f].strip()
            fields[f] = (v.lower() if f == "email" else v) or None
    if fields:
        db.update_lead(c, lead_id, **fields)
    status = request.form.get("status")
    if status in db.STATUSES and status != db.get_lead(c, lead_id)["status"]:
        if status in ("meeting_booked", "won", "lost", "unsubscribed"):
            db.cancel_pending(c, lead_id)
        if status == "unsubscribed":
            optout.unsubscribe(c, db.get_lead(c, lead_id), "owner")
        db.set_status(c, lead_id, status, "changed by owner")
    return redirect(url_for("lead", lead_id=lead_id))


@app.post("/classic/message/<int:msg_id>")
@login_required
def message_action(msg_id):
    c = conn()
    m = c.execute("SELECT * FROM messages WHERE id=?", (msg_id,)).fetchone() or abort(404)
    if m["status"] not in ("draft", "approved", "escalated"):
        abort(400, "Already sent")
    action = request.form.get("action")
    status = {"approve": "approved", "save": m["status"], "skip": "skipped"}.get(action)
    if not status:
        abort(400)
    c.execute("UPDATE messages SET subject=?, body=?, status=?, scheduled_at=CASE WHEN ?='approved' AND kind='reply' "
              "THEN NULL ELSE scheduled_at END WHERE id=?",
              (request.form.get("subject", m["subject"]), request.form.get("body", m["body"]), status, status, msg_id))
    c.commit()
    return redirect(request.form.get("back") or url_for("home"))


@app.post("/classic/lead/<int:lead_id>/proposal")
@login_required
def proposal_create(lead_id):
    roles = []
    for slug, seats in zip(request.form.getlist("role"), request.form.getlist("seats")):
        if slug in pricing.PREVIOUS_HOURLY and seats.strip().isdigit() and int(seats) > 0:
            roles.append({"role": slug, "seats": int(seats)})
    if not roles:
        flash("Pick at least one role.")
        return redirect(url_for("lead", lead_id=lead_id))
    try:
        extra = float(request.form.get("extra_discount") or 0)
    except ValueError:
        extra = 0
    did = deals.create_proposal(conn(), lead_id, roles, cfg(), request.form.get("package"), request.form.get("billing"),
                                request.form.get("notes", ""), bool(request.form.get("partner_code")), extra)
    flash("Proposal draft created - check it, then press Send.")
    return redirect(url_for("lead", lead_id=lead_id) + f"#deal-{did}")


@app.post("/classic/deal/<int:deal_id>/send")
@login_required
def deal_send(deal_id):
    d = deals.get_deal(conn(), deal_id) or abort(404)
    if d["status"] != "draft":
        abort(400, "Already sent")
    try:
        deals.send_proposal(conn(), deal_id, cfg())
        flash("Proposal queued - it goes out on the next run (within 15 minutes).")
    except Exception as exc:
        flash(f"Could not create the payment link: {exc}")
    return redirect(url_for("lead", lead_id=d["lead_id"]))


@app.post("/classic/deal/<int:deal_id>/paid")
@login_required
def deal_paid(deal_id):
    d = deals.get_deal(conn(), deal_id) or abort(404)
    if d["status"] == "sent":
        deals.mark_won(conn(), d, cfg(), "marked paid by owner")
    return redirect(url_for("lead", lead_id=d["lead_id"]))


@app.post("/classic/autopilot")
@login_required
def autopilot_toggle():
    db.set_setting(conn(), "autopilot_paused", "0" if db.autopilot_paused(conn()) else "1")
    return redirect(url_for("home"))


def _background(name, fn):
    def target():
        try:
            _job["last"] = f"{name}: {fn()}"
        except Exception as exc:
            _job["last"] = f"{name} failed: {exc}"
        finally:
            _job["running"] = None
            _lock.release()

    if not _lock.acquire(blocking=False):
        flash(f"Busy: {_job['running']} is still running.")
        return
    _job["running"] = name
    threading.Thread(target=target, daemon=True).start()
    flash(f"Started {name}. Refresh in a few minutes.")


@app.post("/classic/run/<what>")
@login_required
def run_job(what):
    path = app.config.get("DB_PATH")
    if what == "find":
        _background("Find leads", lambda: cli.find_and_prepare(db.connect(path), cfg()))
    elif what == "work":
        _background("Inbox + send", lambda: cli.work(db.connect(path), cfg()))
    return redirect(url_for("home"))


# ------------------------------------------------------------------ settings
@app.route("/classic/settings")
@login_required
def settings():
    c, conf = conn(), cfg()
    keys = []
    for name, label, help_, secret, group in ss.ENV_FIELDS:
        saved = ss.get_env_value(c, name) or env(name)
        keys.append({"name": name, "label": label, "help": help_, "secret": secret, "group": group,
                     "value": "" if secret else saved, "masked": ss.masked(saved) if secret else "",
                     "unreadable": ss.unreadable(c, name)})
    business = [{"path": p, "label": l, "help": h, "kind": k, "value": ss.display(k, ss.config_value(conf, p))}
                for p, l, h, k in ss.CONFIG_FIELDS]
    return render_template("settings.html", keys=keys, business=business,
                           first_login=ss.FIRST_PASSWORD_FILE.exists())


@app.post("/classic/settings/keys")
@login_required
def settings_keys():
    c = conn()
    changed = 0
    for name, _l, _h, secret, _g in ss.ENV_FIELDS:
        if request.form.get(f"clear_{name}"):
            ss.set_env_value(c, name, "")
            os.environ.pop(name, None)
            changed += 1
            continue
        val = request.form.get(name)
        if val is None:
            continue
        val = val.strip()
        if secret and not val:
            continue  # empty secret field = keep the saved one
        if val != (ss.get_env_value(c, name) or env(name)):
            ss.set_env_value(c, name, val)
            changed += 1
    flash(f"Saved ({changed} changed).")
    return redirect(url_for("settings") + "#keys")


@app.post("/classic/settings/business")
@login_required
def settings_business():
    c = conn()
    errors = []
    for path, label, _h, kind in ss.CONFIG_FIELDS:
        if kind != "bool" and path not in request.form:
            continue
        try:
            ss.save_config_value(c, path, ss.parse_field(kind, request.form.get(path)))
        except ValueError:
            errors.append(label)
    flash("Saved." if not errors else f"Saved, except: {', '.join(errors)} (must be a number).")
    return redirect(url_for("settings") + "#business")


@app.post("/classic/settings/password")
@login_required
def settings_password():
    if not ss.check_password(conn(), request.form.get("current", "")):
        flash("Current password is wrong.")
    elif request.form.get("new") != request.form.get("confirm"):
        flash("The new passwords do not match.")
    else:
        try:
            ss.change_password(conn(), request.form.get("new", ""))
            session["pv"] = _password_version()  # keep this browser signed in, end all others
            flash("Password changed. Other signed-in browsers were logged out.")
        except ValueError as exc:
            flash(str(exc))
    return redirect(url_for("settings") + "#password")


def run_integration_test(what):
    """Returns (ok, message)."""
    from .. import llm, mailer, net
    try:
        if what in ("claude", "ai"):
            ok_list, bad = [], []
            for p in llm.order():
                try:
                    llm.ask("Reply with the single word OK.", model=cfg().get("model", "claude-haiku-5-5"), max_tokens=16, provider=p)
                    ok_list.append(llm.LABELS[p])
                except Exception as exc:
                    bad.append(f"{llm.LABELS[p]}: {str(exc)[:120]}")
            if not ok_list and not bad:
                raise RuntimeError("No AI key is set.")
            if bad and not ok_list:
                raise RuntimeError("; ".join(bad))
            msg = f"Working: {', '.join(ok_list)}." + (f" Not working: {'; '.join(bad)}" if bad else "")
        elif what == "email":
            to = env("OWNER_EMAIL") or env("SMTP_USER")
            mailer.send(to, "Sales Agent test email", "If you can read this, sending works.")
            msg = f"Test email sent to {to}. Check the inbox (and spam)."
        elif what == "inbox":
            import imaplib
            from ..config import customer_scope
            host, port, imap = env("IMAP_HOST"), int(env("IMAP_PORT", "993")), imaplib.IMAP4_SSL
            if customer_scope():      # a customer typed this server in: public mail server only, socket checked too
                net.check_mail_host(host, port, "imap")
                imap = net.guarded_mail(imaplib.IMAP4_SSL)
            with imap(host, port, ssl_context=net.mail_tls()) as im:      # certificate verified
                im.login(env("SMTP_USER"), env("SMTP_PASSWORD"))
                im.select("INBOX", readonly=True)
            msg = "Inbox login works - replies can be read."
        elif what == "razorpay":
            r = net.get("https://api.razorpay.com/v1/payment_links", params={"count": 1},
                        auth=(env("RAZORPAY_KEY_ID"), env("RAZORPAY_KEY_SECRET")), timeout=20)
            if r.status_code != 200:
                raise RuntimeError(f"Razorpay said {r.status_code}: {r.text[:150]}")
            mode = "LIVE" if env("RAZORPAY_KEY_ID").startswith("rzp_live") else "TEST"
            msg = f"Razorpay keys work ({mode} mode)."
        else:
            return False, f"unknown test {what}"
        return True, msg
    except Exception as exc:
        return False, f"{what} test failed: {str(exc)[:200]}"


@app.post("/classic/settings/test/<what>")
@login_required
def settings_test(what):
    if what not in ("claude", "ai", "email", "inbox", "razorpay"):
        abort(404)
    ok, msg = run_integration_test(what)
    flash(("✓ " if ok else "✗ ") + msg)
    return redirect(url_for("settings") + "#keys")


# ------------------------------------------------------------------ public pages (no login)
def _count_view(table, col_id, token_col, token):
    c = conn()
    row = c.execute(f"SELECT * FROM {table} WHERE {token_col}=?", (token,)).fetchone()
    if not row:
        abort(404)
    seen = session.get("seen") if isinstance(session.get("seen"), dict) else {}
    key = f"{table[0]}{row['id']}"
    if seen.get(key) != str(date.today()) and not session.get("user"):
        seen = dict(list(seen.items())[-19:])          # keep the cookie small
        seen[key] = str(date.today())
        session["seen"] = seen
        views_col = "audit_views" if table == "leads" else "views"
        c.execute(f"UPDATE {table} SET {views_col}={views_col}+1 WHERE id=?", (row["id"],))
        c.commit()
        lead_id = row["id"] if table == "leads" else row["lead_id"]
        db.log_event(c, lead_id, "viewed_audit" if table == "leads" else "viewed_proposal", request.headers.get("User-Agent", "")[:120])
    return row


def _token_account(token, kind):
    """Which account a public link belongs to: the owner's database first, then the platform index."""
    pc = platform_conn()
    owner_sql = {"audit": "SELECT 1 FROM leads WHERE audit_token=?", "proposal": "SELECT 1 FROM deals WHERE token=?",
                 "booking": "SELECT 1 FROM bookings WHERE token=?",
                 "calendar": "SELECT 1 FROM calendar_settings WHERE feed_hash=?",
                 "inbound": "SELECT 1 FROM inbound_sources WHERE token=?",
                 "subscribe": "SELECT 1 FROM settings WHERE key='news_subscribe' AND json_valid(value) "
                              "AND json_extract(value, '$.token')=?"}[kind]
    if pc.execute(owner_sql, (token,)).fetchone():
        return 1
    row = pc.execute("SELECT account_id FROM public_tokens WHERE token=? AND kind=?", (token, kind)).fetchone()
    return int(row["account_id"]) if row else None


def as_link_account(kind):
    """Public pages (no sign-in) run as the account that owns the link: its database and its own settings."""
    def deco(fn):
        @wraps(fn)
        def wrapper(token, *a, **kw):
            if kind == "unsubscribe":
                acct, _lid = optout.parse(token)
                acct = acct or optout.parse_contact(token)[0]
            else:
                acct = _token_account(token, kind)
            if not acct:
                if kind == "unsubscribe":
                    return render_template("unsubscribe.html", state="invalid", sender=None), 404
                abort(404)
            return run_as(acct, fn, token, *a, **kw)
        return wrapper
    return deco


@app.route("/audit/<token>")
@as_link_account("audit")
def audit_page(token):
    row = _count_view("leads", "id", "audit_token", token)
    lcfg = campaigns.for_lead(conn(), cfg(), row)
    return render_template("audit_public.html", lead=row, audit=db.latest_audit(conn(), row["id"]), offer=lcfg["offer"],
                           cloudesk=campaigns.uses_cloudesk_pricing(lcfg))


@app.route("/webhooks/saas/<provider>", methods=["POST"])
def saas_webhook(provider):
    """Payments for AdxLead plans (platform database only)."""
    from .. import billing
    body = request.get_data(cache=False)[:1_000_000]
    acct = getattr(_local, "account", None)
    _local.account = 1
    try:
        status, msg = billing.receive(conn(), provider, body, request.headers, cfg())
    finally:
        _local.account = acct
    return {"ok": status == 200, "result": msg}, status


@app.route("/webhooks/ses", methods=["POST"])
def ses_webhook():
    """AdxLead Bulk: Amazon SES bounces / complaints / deliveries via SNS (signature + topic checked)."""
    from .. import webhooks_ses
    body = request.get_data(cache=False)[:webhooks_ses.MAX_BODY + 1]
    plat = platform_conn()

    def run_for(account_id, fn):
        if account_id != 1:
            row = plat.execute("SELECT status FROM accounts WHERE id=?", (account_id,)).fetchone()
            if not row or row["status"] == "closed":
                return False
        return run_as(account_id, lambda: fn(conn()))
    try:
        result = webhooks_ses.handle(body, plat, run_for)
    except webhooks_ses.SnsRejected as exc:
        return {"ok": False, "result": str(exc)}, 403
    return {"ok": True, "result": result}, 200


@app.route("/webhooks/<provider>/<int:campaign_id>", methods=["POST"])
@app.route("/webhooks/<provider>/<int:account_id>/<int:campaign_id>", methods=["POST"])
def payment_webhook(provider, campaign_id, account_id=1):
    body = request.get_data(cache=False)[:1_000_000]
    if account_id != 1 and not platform_conn().execute(
            "SELECT 1 FROM accounts WHERE id=? AND id != 1", (account_id,)).fetchone():
        return {"ok": False, "result": "unknown account"}, 404

    def receive():
        return webhooks.receive(conn(), cfg(), provider, campaign_id, body, request.headers)
    status, msg = run_as(account_id, receive)
    return {"ok": status == 200, "result": msg}, status


LEGAL_FILE = Path(__file__).resolve().parents[2] / "frontend" / "components" / "site" / "legal.json"


def legal_details():
    """Who runs AdxLead (company, address, contact, law). One file shared with the website's legal pages."""
    try:
        return json.loads(LEGAL_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"company": "AdxLead", "address": "", "email": env("PRIVACY_EMAIL") or "", "updated": "", "version": ""}


def _privacy_indexable():
    """The policy is indexed only on the website itself; link domains and the app keep it out of search."""
    from .. import site_markdown
    return (request.host or "").split(":")[0].lower() == urlparse(site_markdown.SITE).hostname


def privacy_html(indexable):
    from .. import site_markdown
    return render_template("privacy.html", legal=legal_details(), indexable=indexable, site=site_markdown.SITE)


@app.route("/privacy")
def privacy_page():
    return privacy_html(_privacy_indexable())


@app.route("/privacy.md")
def privacy_markdown():
    """Markdown copy of the policy (the other pages' copies come from the static build)."""
    from .. import site_markdown
    page = site_markdown.convert(privacy_html(True), "/privacy", legal_details().get("updated") or "")
    resp = Response(page["md"], mimetype="text/markdown")
    resp.charset = "utf-8"
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["Link"] = f'<{site_markdown.SITE}/privacy>; rel="canonical"'
    return resp


@app.route("/u/<token>", methods=["GET", "POST"])
@as_link_account("unsubscribe")
def unsubscribe_page(token):
    """Opt-out link from cold emails. GET shows a confirm button (mail scanners open links; they must not
    unsubscribe anyone); POST unsubscribes - also the RFC 8058 one-click POST from Gmail/Yahoo."""
    c = conn()
    acct_c, cid = optout.parse_contact(token)
    if cid:              # someone on the customer's uploaded newsletter list (AdxLead Bulk)
        from .. import newsletter
        contact = c.execute("SELECT * FROM news_contacts WHERE id=?", (cid,)).fetchone()
        if contact is None:
            return render_template("unsubscribe.html", state="invalid", sender=None), 404
        sender = cfg()["offer"].get("company") or "us"
        if request.method == "POST":
            newsletter.unsubscribe_contact(c, contact)
            return render_template("unsubscribe.html", state="done", sender=sender, token=token)
        return render_template("unsubscribe.html", state="ask", sender=sender, token=token, done=contact["status"] == "unsubscribed")
    _acct, lid = optout.parse(token)
    lead = db.get_lead(c, lid) if lid else None
    if lead is None:
        return render_template("unsubscribe.html", state="invalid", sender=None), 404
    sender = campaigns.for_lead(c, cfg(), lead)["offer"].get("company") or "us"
    if request.method == "POST":
        how = "one-click" if request.form.get("List-Unsubscribe") == "One-Click" else "link"
        if lead["status"] != "unsubscribed":
            optout.unsubscribe(c, lead, how)
        return render_template("unsubscribe.html", state="done", sender=sender, token=token)
    return render_template("unsubscribe.html", state="ask", sender=sender, token=token,
                           done=lead["status"] == "unsubscribed")


@app.route("/proposal/<token>")
@as_link_account("proposal")
def proposal_page(token):
    draft = conn().execute("SELECT status FROM deals WHERE token=?", (token,)).fetchone()
    signed_in_here = bool(session.get("user")) and int(session.get("account_id") or 1) == current_account()
    if draft and draft["status"] == "draft" and not signed_in_here:
        abort(404)          # not sent yet: only its own account can preview it
    row = _count_view("deals", "id", "token", token)
    d = deals.get_deal(conn(), row["id"])
    lead = db.get_lead(conn(), d["lead_id"])
    lcfg = campaigns.for_lead(conn(), cfg(), lead)
    camp = campaigns.get(conn(), lead["campaign_id"] or campaigns.default_id(conn()))
    pay = payments.settings_for(lcfg, camp) if d.get("payment_provider") == "manual" else {}
    return render_template("proposal_public.html", deal=d, q=d["quote"], lead=lead, offer=lcfg["offer"],
                           money=lambda a: deals._money_c(a, d["quote"].get("currency", "USD")),
                           pay_instructions=pay.get("instructions", ""), auto=d.get("payment_provider") in ("stripe", "razorpay"),
                           just_paid=request.args.get("paid") == "1", pay_error=request.args.get("pay_error") == "1")


@app.route("/cal/<token>.ics")
def calendar_feed(token):
    """The user's private calendar feed (they add this address to Google Calendar). No sign-in: the token is the key;
    the account is found by a SHA-256 of it."""
    import hashlib
    from .. import bookcal
    if not token or len(token) > 100:
        abort(404)
    acct = _token_account(hashlib.sha256(token.encode()).hexdigest(), "calendar")
    if not acct:
        abort(404)

    def _feed(_t):
        c = conn()
        if not bookcal.token_ok(c, token):
            abort(404)
        return Response(bookcal.feed(c, host=(request.host or "adxlead").split(":")[0]), mimetype="text/calendar",
                        headers={"Cache-Control": "private, max-age=300", "X-Robots-Tag": "noindex"})
    return run_as(acct, _feed, token)


@app.route("/in/<token>", methods=["POST", "OPTIONS"])
@as_link_account("inbound")
def inbound_capture(token):
    """A campaign's capture link: website forms, Zapier, n8n. No sign-in; the unguessable token is the key.
    Form posts get a thank-you page (or a redirect back to the user's own site); JSON posts get JSON."""
    from .. import inbound
    if request.method == "OPTIONS":
        return _cors(app.response_class(status=204))
    c = conn()
    src = c.execute("SELECT * FROM inbound_sources WHERE token=?", (token,)).fetchone() or abort(404)
    is_json = request.is_json
    data = (request.get_json(silent=True) or {}) if is_json else request.form.to_dict()
    if not isinstance(data, dict):
        data = {}
    ip = request.remote_addr or ""               # ProxyFix: the real client address
    if not inbound.allowed(c, src, ip):
        return _cors(jsonify(ok=False, error="Too many messages, try again later.")), 429
    camp = campaigns.get(c, src["campaign_id"])
    if camp is None:
        abort(404)
    site = (campaigns.for_lead(c, cfg(), {"campaign_id": src["campaign_id"]}).get("offer") or {}).get("website") or ""
    shape = inbound.from_json(data) if is_json else inbound.from_form(data, request.headers, site)
    out = run_bg_safe(lambda: inbound.receive(c, cfg(), src["campaign_id"], data, channel="form", lead_shape=shape, ip=ip))
    ok = out.get("result") not in ("invalid", "error")
    if is_json:
        return _cors(jsonify(ok=ok, error=None if ok else "A valid email and a message are needed.")), 200 if ok else 400
    back = str(data.get("redirect") or "")
    if ok and _same_site_back(back, site):          # never off-site (open redirect), see _same_site_back
        return redirect(back, code=303)
    return render_template("inbound_thanks.html", title="Thank you" if ok else "Something is missing",
                           message="Thanks - your message is in. We'll get back to you soon." if ok else
                           "Please go back and add a valid email address and a message."), 200 if ok else 400


@app.route("/in/<token>/google", methods=["POST"])
@as_link_account("inbound")
def inbound_google(token):
    """Google Ads lead form webhook (Lead form > Webhook integration: this URL + the key saved in the campaign).
    Google expects 200 for a delivered lead; a wrong key gets 403 and nothing is stored."""
    from .. import inbound
    c = conn()
    src = c.execute("SELECT * FROM inbound_sources WHERE token=?", (token,)).fetchone() or abort(404)
    if not inbound.allowed(c, src, request.remote_addr or ""):
        return jsonify(ok=False), 429
    data = request.get_json(silent=True)
    shape, err = inbound.from_google(data if isinstance(data, dict) else {}, inbound.google_key(src))
    if err:
        return jsonify(ok=False, error="key"), 403
    out = run_bg_safe(lambda: inbound.receive(c, cfg(), src["campaign_id"], None, channel="google", lead_shape=shape))
    return jsonify(ok=out.get("result") not in ("error",)), 200


@app.route("/s/<token>", methods=["POST", "OPTIONS"])
@as_link_account("subscribe")
def subscribe_capture(token):
    """Newsletter sign-up link (AdxLead Bulk): a form on the customer's site, or Zapier / Make / n8n with JSON.
    The person gets a confirmation email; only the click in it puts them on the list (subscribe.py)."""
    from .. import subscribe
    if request.method == "OPTIONS":
        return _cors(app.response_class(status=204))
    c = conn()
    if not subscribe.token_ok(c, token):
        abort(404)
    is_json = request.is_json
    data = (request.get_json(silent=True) or {}) if is_json else request.form.to_dict()
    if not subscribe.allowed(c, request.remote_addr or ""):
        return _cors(jsonify(ok=False, error="Too many sign-ups, try again later.")), 429
    result = run_bg_safe(lambda: {"result": subscribe.receive(c, data if isinstance(data, dict) else {}, ip=request.remote_addr)})["result"]
    ok = result not in ("invalid", "error")
    if is_json:
        return _cors(jsonify(ok=ok, error=None if ok else "A valid email address is needed.")), 200 if ok else 400
    s = subscribe.settings(c)
    back = str((data or {}).get("redirect") or s.get("thanks_url") or "")
    site = (cfg().get("offer") or {}).get("website") or ""
    if ok and _same_site_back(back, site):          # never off-site (open redirect), see _same_site_back
        return redirect(back, code=303)
    return render_template("inbound_thanks.html", title="Check your inbox" if ok else "Something is missing",
                           message="We've sent you an email. Click the link in it to confirm your subscription." if ok else
                           "Please go back and enter a valid email address."), 200 if ok else 400


@app.route("/s/<token>/confirm/<code>", methods=["GET", "POST"])
@as_link_account("subscribe")
def subscribe_confirm(token, code):
    """The link in the confirmation email. GET shows a button (mail scanners open links); POST confirms."""
    from .. import subscribe
    c = conn()
    sender = cfg()["offer"].get("company") or "us"
    contact = subscribe.pending_by_code(c, code) if subscribe.token_ok(c, token) else None
    if contact is None:
        return render_template("subscribe_confirm.html", state="invalid", sender=sender), 404
    if request.method == "POST":
        ok = subscribe.confirm(c, contact)
        return render_template("subscribe_confirm.html", state="done" if ok else "invalid", sender=sender), 200 if ok else 404
    return render_template("subscribe_confirm.html", state="done" if contact["status"] == "active" else "ask", sender=sender,
                           action=url_for("subscribe_confirm", token=token, code=code))


def _same_site_back(back, site):
    """True when a form's `redirect` (or thanks_url) may be followed: https, on the campaign's own website.
    Python's urlparse and browsers disagree on some addresses: "https://evil.com\\@site.com" is site.com to urlparse
    but evil.com to a browser (backslash = slash), so backslashes, whitespace/control characters and user-info ("@")
    are refused outright instead of trusting the parsed host."""
    from urllib.parse import urlparse
    back, site = str(back or ""), str(site or "")
    if not back.startswith("https://") or not site:
        return False
    if any(ch == "\\" or ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7f for ch in back):
        return False
    netloc = urlparse(back).netloc
    if "@" in netloc:
        return False
    host = lambda u: (urlparse(u if "://" in u else "https://" + u).hostname or "").lower().removeprefix("www.")
    return bool(host(back)) and host(back) == host(site)


def _cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


def run_bg_safe(fn):
    try:
        return fn()
    except Exception as exc:                       # never show internals to a stranger; the owner sees the log
        log.warning("inbound capture failed: %s", exc)
        return {"result": "error"}


@app.route("/book/<token>", methods=["GET", "POST"])
@as_link_account("booking")
def booking_page(token):
    """The lead's own booking page (link from a reply). No sign-in: the unguessable token is the key."""
    from .. import booking
    from zoneinfo import ZoneInfo
    c = conn()
    row = booking.by_token(c, token) or abort(404)
    lead = db.get_lead(c, row["lead_id"]) or abort(404)
    lcfg = campaigns.for_lead(c, cfg(), lead)
    s = booking.settings_for(lcfg)
    error = None
    if request.method == "POST":
        action = request.form.get("action", "book")
        try:
            if action == "cancel":
                booking.cancel(c, row, "lead", lcfg)
                return redirect(url_for("booking_page", token=token, done="cancelled"), code=303)
            booking.book(c, token, request.form.get("start", ""), request.form.get("tz", ""), request.form.get("note", ""), lcfg)
            return redirect(url_for("booking_page", token=token, done="booked"), code=303)
        except booking.BookingError as exc:
            error = str(exc)
        row = booking.by_token(c, token)
    owner_tz = ZoneInfo(s["booking"]["tz"]) if s["booking"].get("tz") else ZoneInfo("UTC")
    free = booking.slots(c, lcfg, ignore_id=row["id"]) if s["mode"] == "booking" else []
    current = schedule_parse(row["start_at"]) if row["status"] == "booked" else None
    return render_template("book.html", token=token, offer=lcfg["offer"], s=s, row=row, error=error,
                           slots=[(iso(t), booking.when(t, owner_tz)) for t in free],
                           current=(iso(current), booking.when(current, ZoneInfo(row["lead_tz"] or s["booking"]["tz"]))) if current else None,
                           done=request.args.get("done"), owner_tz=s["booking"].get("tz") or "UTC",
                           can_change=row["changes"] < booking.MAX_CHANGES), 200 if not error else 409


PAY_REUSE_SECONDS = 30 * 60


@app.get("/pay/<token>")
@as_link_account("proposal")
def pay_page(token):
    """Opens a fresh Stripe Checkout for a sent proposal (sessions expire, this address doesn't)."""
    c = conn()
    row = c.execute("SELECT id FROM deals WHERE token=?", (token,)).fetchone() or abort(404)
    d = deals.get_deal(c, row["id"])
    back = url_for("proposal_page", token=token)
    if d["status"] != "sent" or d.get("payment_provider") != "stripe" or not d["payment_meta"].get("checkout"):
        return redirect(back)
    lead = db.get_lead(c, d["lead_id"])
    camp = campaigns.get(c, lead["campaign_id"] or campaigns.default_id(c))
    meta = d["payment_meta"]
    # Mail link scanners open this address too: reuse the session made in the last 30 minutes (Stripe keeps a
    # Checkout Session open for at least 30 minutes) instead of making a new one per GET and burning the cap.
    recent = meta.get("stripe_open") or {}
    if recent.get("url") and time.time() - float(recent.get("at") or 0) < PAY_REUSE_SECONDS:
        return redirect(recent["url"], code=303)
    if len(meta.get("stripe_sessions", [])) >= 50:
        return redirect(back + "?pay_error=1")
    try:
        sid, url, coupon = payments.stripe_checkout(d, lead, campaigns.for_lead(c, cfg(), lead), camp)
    except Exception as exc:
        log.warning("Stripe checkout failed for deal %s: %s", d["id"], exc)
        return redirect(back + "?pay_error=1")
    meta["stripe_sessions"] = (meta.get("stripe_sessions") or []) + [sid]
    meta["stripe_open"] = {"id": sid, "url": url, "at": time.time()}
    if coupon:
        meta["stripe_coupon"] = coupon
    deals.save_meta(c, d["id"], meta)
    return redirect(url, code=303)


from .api import bp as api_bp  # noqa: E402  (registered last: it imports helpers from this module)

app.register_blueprint(api_bp)


# ------------------------------------------------------------------ new app (Next.js static export)
from pathlib import Path  # noqa: E402

from flask import jsonify, send_from_directory  # noqa: E402

FRONTEND_DIR = Path(os.environ.get("ADXLEAD_FRONTEND_DIR") or Path(__file__).resolve().parents[2] / "frontend" / "out")


@app.get("/", defaults={"path": ""})
@app.get("/<path:path>")
def frontend(path):
    """Serve the built app. API, public report and classic routes are more specific and win."""
    if path.startswith(("api/", "classic/")):
        return jsonify(error="not_found"), 404
    root = FRONTEND_DIR
    if not (root / "index.html").is_file():
        return redirect(url_for("home"))  # app not built yet: fall back to the classic dashboard
    path = path.strip("/")
    for cand in ([path, f"{path}.html", f"{path}/index.html"] if path else ["index.html"]):
        if ".." in cand.split("/"):
            break
        f = root / cand
        if f.is_file() and f.resolve().is_relative_to(root.resolve()):
            resp = send_from_directory(root, cand)
            if cand.startswith("_next/static/"):
                resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            elif cand.endswith(".md") or cand in ("llms.txt", "llms-full.txt"):
                # Markdown copies of public pages (salesagent/site_markdown.py): UTF-8 text, pointing at the HTML page
                resp.mimetype = "text/markdown" if cand.endswith(".md") else "text/plain"
                resp.charset = "utf-8"
                resp.headers["Cache-Control"] = "no-cache"
                page = "" if cand == "index.md" else "/" + cand[:-3]
                if cand.endswith(".md") and (root / ((page.lstrip("/") or "index") + ".html")).is_file():
                    resp.headers["Link"] = "<" + request.host_url.rstrip("/") + page + '>; rel="canonical"'
            elif cand.endswith(".html"):
                resp.headers["Cache-Control"] = "no-cache"
            return resp
    if (root / "404.html").is_file():
        resp = send_from_directory(root, "404.html")
        resp.status_code = 404
        return resp
    abort(404)
