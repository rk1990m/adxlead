"""Discount coupons for AdxLead's own plans (made by the platform owner in Admin).

Built so a leaked database, a guessed code or a changed request can't give anyone a discount they weren't given:
- Codes are made by the server only (ADX-XXXX-XXXX-XX, ~60 bits of randomness). Only an HMAC of the code (keyed with
  ADXLEAD_MASTER_KEY) and its last 4 characters are stored; the full code is shown once, when it is made.
- The price is worked out on the server from the plan list; the browser only sends the code. The payment provider
  is given the discounted amount, and the webhook only switches a plan on when the paid amount equals the full price
  or the discount the account really reserved (`expected_amounts`).
- Every failure answers the same "That code isn't valid." (wrong, expired, used up, not for this plan, not for this
  account), and wrong tries are capped per account and per IP (TRIES_PER_HOUR) before the code is even looked at.
- One coupon per account, ever. Percent 1-MAX_PERCENT, expiry within a year, a use limit, optional "new customers
  only" and plan list. Uses are reserved inside BEGIN IMMEDIATE (confirmed + reservations under HOLD_HOURS old), so
  two people racing for the last use can't both get it. A disabled coupon stops at once, also for reservations
  not yet paid.
- Razorpay: the subscription starts on a discounted plan; after the coupon's months it is moved to the full-price
  plan at the end of that cycle (Razorpay "update subscription", schedule_change_at=cycle_end). Stripe: a one-use
  Stripe coupon (percent, months) made for that reservation only.
- Free-month codes (`free_months` 1-MAX_FREE_MONTHS, only for the plans picked, new customers only): the customer
  gives a card / UPI mandate now and pays nothing; the subscription is on the FULL price and its first charge is
  after the free months (Razorpay start_at, Stripe trial_period_days). The plan switches on (billing status
  "trialing") when the mandate is authorised for that exact subscription; nothing is ever charged at a discount.
"""
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone

from . import db
from .config import env

MAX_PERCENT = 50
MAX_FREE_MONTHS = 3
FREE_DAYS_PER_MONTH = 30
MAX_USES = 1000
MAX_DAYS = 365
HOLD_HOURS = 2
TRIES_PER_HOUR = 10          # wrong codes per account, and per IP (x2)
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"        # no 0/O, 1/I/L
GENERIC = "That code isn't valid."

SCHEMA = """
CREATE TABLE IF NOT EXISTS saas_coupons (
    id INTEGER PRIMARY KEY,
    code_hash TEXT NOT NULL UNIQUE,
    hint TEXT NOT NULL,
    label TEXT,
    percent INTEGER NOT NULL,
    months INTEGER NOT NULL DEFAULT 0,          -- 0 = for as long as the subscription runs
    free_months INTEGER NOT NULL DEFAULT 0,     -- >0 = free months with a card mandate, then full price
    max_uses INTEGER NOT NULL,
    new_only INTEGER NOT NULL DEFAULT 1,
    plans TEXT NOT NULL DEFAULT '[]',           -- [] = every paid plan
    expires_at TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS saas_coupon_redemptions (
    id INTEGER PRIMARY KEY,
    coupon_id INTEGER NOT NULL,
    account_id INTEGER NOT NULL UNIQUE,         -- one coupon per account, ever
    status TEXT NOT NULL,                       -- pending | confirmed | released
    plan_id TEXT NOT NULL,
    currency TEXT NOT NULL,
    full_minor INTEGER NOT NULL,
    amount_minor INTEGER NOT NULL,
    months INTEGER NOT NULL DEFAULT 0,
    free_months INTEGER NOT NULL DEFAULT 0,
    charges INTEGER NOT NULL DEFAULT 0,
    subscription_id TEXT,
    switched INTEGER NOT NULL DEFAULT 0,        -- moved to the full price after its months
    created_at TEXT NOT NULL,
    confirmed_at TEXT
);
CREATE TABLE IF NOT EXISTS saas_coupon_tries (
    id INTEGER PRIMARY KEY,
    account_id INTEGER,
    ip_hash TEXT,
    created_at TEXT NOT NULL
);
"""
TABLES = {"saas_coupons", "saas_coupon_redemptions", "saas_coupon_tries"}


class CouponError(Exception):
    pass


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat(timespec="seconds")


def ensure(conn):
    conn.executescript(SCHEMA)
    for table in ("saas_coupons", "saas_coupon_redemptions"):       # tables made before free-month codes
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if "free_months" not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN free_months INTEGER NOT NULL DEFAULT 0")
            conn.commit()
    cols = {r[1] for r in conn.execute("PRAGMA table_info(saas_coupon_redemptions)")}
    if "domain_hash" not in cols:     # one coupon per business domain too (a closed account's domain can sign up again)
        conn.execute("ALTER TABLE saas_coupon_redemptions ADD COLUMN domain_hash TEXT")
        conn.commit()


def normalize(code):
    return "".join(ch for ch in str(code or "").upper() if ch.isalnum())[:40]


def _secret():
    key = env("ADXLEAD_MASTER_KEY")
    if not key:
        raise CouponError("Coupons need ADXLEAD_MASTER_KEY on the server.")
    return key.encode()


def code_hash(code):
    return hmac.new(_secret(), b"adxlead-coupon:" + normalize(code).encode(), hashlib.sha256).hexdigest()


def _new_code():
    raw = "".join(secrets.choice(ALPHABET) for _ in range(12))
    return f"ADX-{raw[:4]}-{raw[4:8]}-{raw[8:]}"


def _ip_hash(ip):
    return hashlib.sha256(f"coupon-ip:{ip or '?'}".encode()).hexdigest()[:24] if ip else None


# ------------------------------------------------------------------ admin
def create(conn, percent, months, max_uses, days, label="", new_only=True, plan_ids=None, valid_plans=None, now=None,
           free_months=0):
    """Make a coupon. Returns (row as dict, the full code - shown once, never stored)."""
    ensure(conn)
    try:
        free_months = int(free_months or 0)
        if free_months:
            percent, months = 100, free_months
        percent, months, max_uses, days = int(percent), int(months), int(max_uses), int(days)
    except (TypeError, ValueError):
        raise CouponError("Use whole numbers.")
    if free_months:
        if not 1 <= free_months <= MAX_FREE_MONTHS:
            raise CouponError(f"Free months must be 1-{MAX_FREE_MONTHS}.")
        if not [p for p in (plan_ids or []) if str(p)]:
            raise CouponError("Pick the plan the free months are for.")
        new_only = True                       # free months are for new customers only
    elif not 1 <= percent <= MAX_PERCENT:
        raise CouponError(f"Discount must be 1-{MAX_PERCENT}%.")
    if not 0 <= months <= 12:
        raise CouponError("Months must be 0 (whole subscription) to 12.")
    if not 1 <= max_uses <= MAX_USES:
        raise CouponError(f"Uses must be 1-{MAX_USES}.")
    if not 1 <= days <= MAX_DAYS:
        raise CouponError(f"It must end within {MAX_DAYS} days.")
    plan_ids = [str(p) for p in (plan_ids or []) if str(p)]
    if valid_plans is not None and any(p not in valid_plans for p in plan_ids):
        raise CouponError("Unknown plan.")
    now = now or _now()
    for _ in range(5):
        code = _new_code()
        try:
            cur = conn.execute("INSERT INTO saas_coupons (code_hash, hint, label, percent, months, free_months, max_uses, new_only, "
                               "plans, expires_at, active, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,1,?)",
                               (code_hash(code), normalize(code)[-4:], str(label or "").strip()[:60], percent, months, free_months,
                                max_uses, 1 if new_only else 0, json.dumps(plan_ids), _iso(now + timedelta(days=days)), _iso(now)))
            conn.commit()
            db.log_event(conn, None, "coupon_created", f"#{cur.lastrowid} " + (f"{free_months} free mo" if free_months else
                                                                                f"{percent}%") + f" x{max_uses}")
            return get(conn, cur.lastrowid), code
        except Exception as exc:              # a clash with an existing code (astronomically rare): make another
            if "UNIQUE" not in str(exc):
                raise
    raise CouponError("Couldn't make a code. Try again.")


def get(conn, cid):
    r = conn.execute("SELECT * FROM saas_coupons WHERE id=?", (int(cid),)).fetchone()
    return _out(conn, r) if r else None


def _used(conn, cid, now=None):
    now = now or _now()
    hold = _iso(now - timedelta(hours=HOLD_HOURS))
    return conn.execute("SELECT COUNT(*) FROM saas_coupon_redemptions WHERE coupon_id=? AND (status='confirmed' OR "
                        "(status='pending' AND created_at>=?))", (cid, hold)).fetchone()[0]


def _out(conn, r):
    confirmed = conn.execute("SELECT COUNT(*) FROM saas_coupon_redemptions WHERE coupon_id=? AND status='confirmed'",
                             (r["id"],)).fetchone()[0]
    return {"id": r["id"], "label": r["label"], "hint": r["hint"], "percent": r["percent"], "months": r["months"],
            "free_months": r["free_months"],
            "max_uses": r["max_uses"], "used": confirmed, "new_only": bool(r["new_only"]), "plans": json.loads(r["plans"] or "[]"),
            "expires_at": r["expires_at"], "active": bool(r["active"]), "created_at": r["created_at"],
            "expired": r["expires_at"] <= _iso(_now())}


def all_coupons(conn):
    ensure(conn)
    return [_out(conn, r) for r in conn.execute("SELECT * FROM saas_coupons ORDER BY id DESC LIMIT 200")]


def set_active(conn, cid, on):
    ensure(conn)
    conn.execute("UPDATE saas_coupons SET active=? WHERE id=?", (1 if on else 0, int(cid)))
    if not on:          # reservations not paid yet die with it
        conn.execute("UPDATE saas_coupon_redemptions SET status='released' WHERE coupon_id=? AND status='pending'", (int(cid),))
    conn.commit()
    db.log_event(conn, None, "coupon_" + ("enabled" if on else "disabled"), f"#{int(cid)}")


# ------------------------------------------------------------------ customers
def _limited(conn, account_id, ip, now):
    since = _iso(now - timedelta(hours=1))
    by_acct = conn.execute("SELECT COUNT(*) FROM saas_coupon_tries WHERE account_id=? AND created_at>=?",
                           (account_id, since)).fetchone()[0]
    ih = _ip_hash(ip)
    by_ip = conn.execute("SELECT COUNT(*) FROM saas_coupon_tries WHERE ip_hash=? AND created_at>=?",
                         (ih, since)).fetchone()[0] if ih else 0
    return by_acct >= TRIES_PER_HOUR or by_ip >= TRIES_PER_HOUR * 2


def _miss(conn, account_id, ip, now):
    conn.execute("INSERT INTO saas_coupon_tries (account_id, ip_hash, created_at) VALUES (?,?,?)",
                 (account_id, _ip_hash(ip), _iso(now)))
    conn.execute("DELETE FROM saas_coupon_tries WHERE created_at<?", (_iso(now - timedelta(days=2)),))


def discounted(full_minor, percent):
    return max(100, int(round(full_minor * (100 - int(percent)) / 100)))


def _domain_hash(conn, account_id):
    """Keyed hash of the account's business domain (accounts.domain is cleared when an account closes, and the same
    domain may then sign up again: without this, close + sign up again = another coupon / more free months)."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(accounts)")}
    if "domain" not in cols:
        return None
    row = conn.execute("SELECT domain FROM accounts WHERE id=?", (int(account_id),)).fetchone()
    dom = str(row["domain"] or "").strip().lower() if row else ""
    return hmac.new(_secret(), b"adxlead-coupon-domain:" + dom.encode(), hashlib.sha256).hexdigest() if dom else None


def _eligible(conn, coupon, account_id, plan_id, now):
    if not coupon or not coupon["active"] or coupon["expires_at"] <= _iso(now):
        return False
    plans_ok = json.loads(coupon["plans"] or "[]")
    if plans_ok and plan_id not in plans_ok:
        return False
    own = conn.execute("SELECT status, coupon_id, created_at FROM saas_coupon_redemptions WHERE account_id=?", (account_id,)).fetchone()
    if own and own["status"] == "confirmed":
        return False                                           # one coupon per account, ever
    dh = _domain_hash(conn, account_id)
    if dh and conn.execute("SELECT 1 FROM saas_coupon_redemptions WHERE domain_hash=? AND account_id!=? AND status='confirmed'",
                           (dh, account_id)).fetchone():
        return False                                           # ... and per business domain, ever
    if coupon["new_only"]:
        acct = conn.execute("SELECT billing_status FROM accounts WHERE id=?", (account_id,)).fetchone()
        if not acct or acct["billing_status"]:              # has paid before (a webhook set a billing status)
            return False
    taken = _used(conn, coupon["id"], now)
    if own and own["status"] == "pending" and own["coupon_id"] == coupon["id"] \
            and own["created_at"] >= _iso(now - timedelta(hours=HOLD_HOURS)):
        taken -= 1                                             # their own hold doesn't block them
    return taken < coupon["max_uses"]


def check(conn, account_id, code, plan_id, full_minor, ip=None, now=None):
    """Preview only (nothing reserved). Returns {percent, months, amount_minor}. CouponError(GENERIC) on any miss."""
    ensure(conn)
    now = now or _now()
    account_id = int(account_id)
    if account_id <= 1:
        raise CouponError(GENERIC)
    if _limited(conn, account_id, ip, now):
        raise CouponError("Too many tries. Try again in an hour.")
    c = conn.execute("SELECT * FROM saas_coupons WHERE code_hash=?", (code_hash(code),)).fetchone() if normalize(code) else None
    if not _eligible(conn, c, account_id, plan_id, now):
        _miss(conn, account_id, ip, now)
        conn.commit()
        raise CouponError(GENERIC)
    return {"percent": c["percent"], "months": c["months"], "free_months": c["free_months"],
            "amount_minor": 0 if c["free_months"] else discounted(full_minor, c["percent"]), "coupon_id": c["id"]}


def reserve(conn, account_id, code, plan_id, currency, full_minor, ip=None, now=None):
    """Hold one use for this account (BEGIN IMMEDIATE, so the last use can't go twice). Returns the redemption row."""
    ensure(conn)
    now = now or _now()
    account_id = int(account_id)
    if account_id <= 1:
        raise CouponError(GENERIC)
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        if _limited(conn, account_id, ip, now):
            raise CouponError("Too many tries. Try again in an hour.")
        c = conn.execute("SELECT * FROM saas_coupons WHERE code_hash=?", (code_hash(code),)).fetchone() if normalize(code) else None
        if not _eligible(conn, c, account_id, plan_id, now):
            _miss(conn, account_id, ip, now)
            conn.commit()
            raise CouponError(GENERIC)
        amount = 0 if c["free_months"] else discounted(full_minor, c["percent"])
        conn.execute("DELETE FROM saas_coupon_redemptions WHERE account_id=? AND status!='confirmed'", (account_id,))
        cur = conn.execute("INSERT INTO saas_coupon_redemptions (coupon_id, account_id, status, plan_id, currency, full_minor, "
                           "amount_minor, months, free_months, created_at, domain_hash) VALUES (?,?, 'pending', ?,?,?,?,?,?,?,?)",
                           (c["id"], account_id, plan_id, currency, int(full_minor), amount, c["months"], c["free_months"],
                            _iso(now), _domain_hash(conn, account_id)))
        conn.commit()
    except CouponError:
        if conn.in_transaction:
            conn.commit()                 # keeps the counted wrong try
        raise
    except Exception:
        conn.rollback()
        raise
    return redemption(conn, cur.lastrowid)


def redemption(conn, rid):
    ensure(conn)
    return conn.execute("SELECT * FROM saas_coupon_redemptions WHERE id=?", (int(rid),)).fetchone() if rid else None


def for_account(conn, account_id):
    ensure(conn)
    return conn.execute("SELECT * FROM saas_coupon_redemptions WHERE account_id=?", (int(account_id),)).fetchone()


def attach(conn, rid, subscription_id):
    conn.execute("UPDATE saas_coupon_redemptions SET subscription_id=? WHERE id=?", (subscription_id, int(rid)))
    conn.commit()


def expected_amounts(conn, rid, account_id, full_minor, currency):
    """Amounts a payment may have for this account and plan: the full price, plus the reserved discount while it
    still applies (never a discount the account didn't reserve, for another plan/currency, or a disabled coupon)."""
    out = {int(full_minor)}
    r = redemption(conn, rid) if rid else None
    if not r or r["account_id"] != int(account_id) or r["status"] == "released" or r["currency"] != currency \
            or r["full_minor"] != int(full_minor):
        return out
    c = conn.execute("SELECT active FROM saas_coupons WHERE id=?", (r["coupon_id"],)).fetchone()
    if r["status"] == "pending" and not (c and c["active"]):
        return out
    if r["free_months"]:
        # free months: only the Stripe checkout itself may be 0 (trial, card saved); every real charge is full price
        if r["status"] == "pending":
            out.add(0)
        return out
    if r["months"] == 0 or r["charges"] < r["months"]:
        out.add(int(r["amount_minor"]))
    return out


def free_ready(conn, rid, account_id, subscription_id):
    """The free-month redemption this account reserved for exactly this subscription, still usable; else None."""
    r = redemption(conn, rid) if rid else None
    if not r or not r["free_months"] or r["account_id"] != int(account_id) or r["status"] == "released" \
            or not subscription_id or r["subscription_id"] != subscription_id:
        return None
    if r["status"] == "pending":
        c = conn.execute("SELECT active, max_uses FROM saas_coupons WHERE id=?", (r["coupon_id"],)).fetchone()
        if not (c and c["active"]):
            return None
        if r["created_at"] < _iso(_now() - timedelta(hours=HOLD_HOURS)):     # hold ran out: a use must still be free
            done = conn.execute("SELECT COUNT(*) FROM saas_coupon_redemptions WHERE coupon_id=? AND status='confirmed'",
                                (r["coupon_id"],)).fetchone()[0]
            if done >= c["max_uses"]:
                return None
    return r


def confirm(conn, rid, now=None):
    """First real payment with the discount: the use counts from now on."""
    conn.execute("UPDATE saas_coupon_redemptions SET status='confirmed', confirmed_at=COALESCE(confirmed_at, ?) "
                 "WHERE id=? AND status='pending'", (_iso(now or _now()), int(rid)))
    conn.commit()


def count_charge(conn, rid):
    """A discounted payment arrived. Returns True when this was the last discounted month (switch to full price)."""
    conn.execute("UPDATE saas_coupon_redemptions SET charges=charges+1 WHERE id=?", (int(rid),))
    conn.commit()
    r = redemption(conn, rid)
    return bool(r and r["months"] and r["charges"] >= r["months"] and not r["switched"])


def mark_switched(conn, rid):
    conn.execute("UPDATE saas_coupon_redemptions SET switched=1 WHERE id=?", (int(rid),))
    conn.commit()
