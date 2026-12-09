"""Customer sign-up, sign-in, email verification and password reset (platform database only).

Sign-up is built to keep out spam and repeat trials:
- business email only: free mailboxes (gmail.com...) and disposable addresses are refused, and the domain must
  receive email (MX record);
- one account per business domain, and never a domain whose account was banned;
- rate limits per IP (and per email for password resets), a hidden honeypot field and a minimum time to fill the
  form, so scripts fail quietly;
- new accounts start "pending" and send nothing; confirming the business email approves them at once while the
  platform setting `signup_auto_approve` is on (default), else the owner approves them in the admin panel;
- the terms version accepted, the time and the IP are recorded.
Verification and reset links are single-use, expire, and only their SHA-256 hash is stored.
"""
import hashlib
import json
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

from . import db

log = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"^[a-z0-9._%+\-]{1,64}@[a-z0-9.\-]{1,190}\.[a-z]{2,24}$")
STATUSES = ("pending", "active", "suspended", "banned")
SIGNUPS_PER_IP_HOUR, SIGNUPS_PER_IP_DAY = 3, 6
RESETS_PER_HOUR = 3
MIN_FILL_SECONDS = 3
VERIFY_HOURS, RESET_HOURS = 48, 1
FREE_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.co.uk", "ymail.com", "outlook.com", "hotmail.com",
    "hotmail.co.uk", "live.com", "msn.com", "icloud.com", "me.com", "mac.com", "aol.com", "proton.me", "protonmail.com",
    "pm.me", "yandex.com", "yandex.ru", "gmx.com", "gmx.net", "mail.com", "rediffmail.com", "zoho.com", "zohomail.com",
    "zohomail.in", "tutanota.com", "tuta.io", "hey.com", "fastmail.com", "qq.com", "163.com", "126.com", "mail.ru", "inbox.com",
}
DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "guerrillamail.net", "sharklasers.com", "10minutemail.com", "10minutemail.net",
    "tempmail.com", "temp-mail.org", "tempmail.net", "throwawaymail.com", "yopmail.com", "yopmail.net", "getnada.com",
    "nada.email", "trashmail.com", "trashmail.de", "maildrop.cc", "dispostable.com", "fakeinbox.com", "mintemail.com",
    "mohmal.com", "emailondeck.com", "spamgourmet.com", "mailnesia.com", "mytemp.email", "tempr.email", "discard.email",
    "burnermail.io", "spambox.us", "moakt.com", "mail.tm", "mailpoof.com", "tempinbox.com", "inboxkitten.com", "1secmail.com",
    "1secmail.org", "1secmail.net", "emailfake.com", "fakemail.net", "luxusmail.org", "tmpmail.org", "tmpmail.net",
    "dropmail.me", "anonaddy.me", "33mail.com", "harakirimail.com", "mailcatch.com", "spam4.me", "grr.la", "pokemail.net",
    "byom.de", "trbvm.com", "mailsac.com", "minuteinbox.com", "tempmailo.com", "linshiyouxiang.net", "emailtemporanea.net",
    "wegwerfmail.de", "einrot.com", "cuvox.de", "armyspy.com", "dayrep.com", "fleckens.hu", "gustr.com", "jourrapide.com",
    "rhyta.com", "superrito.com", "teleworm.us",
}
COMMON_PASSWORDS = {"password", "password1", "password123", "12345678", "123456789", "1234567890", "qwerty123", "qwertyuiop",
                    "iloveyou", "admin123", "welcome123", "letmein123", "abc12345", "11111111", "00000000", "changeme123"}


class SignupBlocked(Exception):
    def __init__(self, reason, message):
        super().__init__(message)
        self.reason, self.message = reason, message


class AuthFailed(Exception):
    def __init__(self, reason, message):
        super().__init__(message)
        self.reason, self.message = reason, message


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat(timespec="seconds")


def _hash(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def domain_of(email):
    return email.rpartition("@")[2].lower()


def legal_version():
    path = Path(__file__).resolve().parents[1] / "frontend" / "components" / "site" / "legal.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("version", "")
    except (OSError, ValueError):
        return ""


def password_problem(password, email=""):
    if len(password) < 10:
        return "Use at least 10 characters."
    if len(password) > 200:
        return "That password is too long."
    low = password.lower()
    if low in COMMON_PASSWORDS or len(set(low)) < 4:
        return "That password is too easy to guess. Try a short sentence."
    local = email.partition("@")[0].lower()
    if local and len(local) >= 4 and local in low:
        return "Don't use your email address in the password."
    return None


def _count(conn, sql, params):
    return conn.execute(sql, params).fetchone()[0]


def _log(conn, ip, email, outcome):
    conn.execute("INSERT INTO signup_log (ip, email, domain, outcome, created_at) VALUES (?,?,?,?,?)",
                 (ip, email, domain_of(email) if email else None, outcome, _iso(_now())))
    conn.commit()


_LINK = re.compile(r"(https?:|www\.|://|@)", re.I)
_LINKISH = re.compile(r"(https?:|www\.|://|@|\.(com|net|org|io|ru|xyz|top|info|biz|link|click)\b)", re.I)


def _release_stale_signups(conn, email, dom):
    """Anyone can type someone else's business address into the sign-up form. Such an account stays pending and
    unconfirmed, and without this it would hold that email and the whole business domain forever ("domain_taken").
    Pending accounts that were never approved and whose users never confirmed their email within VERIFY_HOURS are
    removed when someone signs up with the same email or domain."""
    cutoff = _iso(_now() - timedelta(hours=VERIFY_HOURS))
    stale = conn.execute(
        "SELECT a.id FROM accounts a WHERE a.id != 1 AND a.status='pending' AND a.approved_at IS NULL AND a.created_at < ? "
        "AND (a.domain=? OR a.id IN (SELECT account_id FROM users WHERE email=?)) "
        "AND NOT EXISTS (SELECT 1 FROM users u WHERE u.account_id=a.id AND (u.email_verified_at IS NOT NULL OR u.created_at >= ?))",
        (cutoff, dom, email, cutoff)).fetchall()
    for row in stale:
        uids = [r[0] for r in conn.execute("SELECT id FROM users WHERE account_id=?", (row[0],))]
        for uid in uids:
            conn.execute("DELETE FROM auth_tokens WHERE user_id=?", (uid,))
        conn.execute("DELETE FROM users WHERE account_id=?", (row[0],))
        conn.execute("DELETE FROM accounts WHERE id=?", (row[0],))
        log.info("Released unconfirmed sign-up account %s (%s)", row[0], dom)
    if stale:
        conn.commit()


def check_signup(conn, data, ip, has_mx):
    """Raise SignupBlocked if this sign-up must not go ahead. Returns the cleaned fields."""
    email = str(data.get("email") or "").strip().lower()[:254]
    if data.get("website_url"):                                  # honeypot (hidden field, people never fill it)
        raise SignupBlocked("honeypot", "")
    try:
        started = float(data.get("started_at") or 0)
    except (TypeError, ValueError):
        started = 0
    if started and _now().timestamp() - started / 1000 < MIN_FILL_SECONDS:
        raise SignupBlocked("too_fast", "")
    hour, day = _iso(_now() - timedelta(hours=1)), _iso(_now() - timedelta(days=1))
    if (_count(conn, "SELECT COUNT(*) FROM signup_log WHERE ip=? AND created_at>=? AND outcome NOT LIKE 'reset%'", (ip, hour)) >= SIGNUPS_PER_IP_HOUR
            or _count(conn, "SELECT COUNT(*) FROM signup_log WHERE ip=? AND created_at>=? AND outcome NOT LIKE 'reset%'", (ip, day)) >= SIGNUPS_PER_IP_DAY):
        raise SignupBlocked("rate_limited", "Too many sign-ups from this network. Try again tomorrow or write to us.")
    if not EMAIL_RE.match(email):
        raise SignupBlocked("bad_email", "Enter a valid work email.")
    dom = domain_of(email)
    if dom in DISPOSABLE_DOMAINS or any(dom.endswith("." + d) for d in DISPOSABLE_DOMAINS):
        raise SignupBlocked("disposable", "Use your work email. Temporary email addresses can't be used.")
    if dom in FREE_DOMAINS:
        raise SignupBlocked("free_email", "Use your work email (you@yourbusiness.com). AdxLead is for businesses, so free "
                                          "mailboxes like Gmail can't be used to sign up.")
    if conn.execute("SELECT 1 FROM accounts WHERE domain=? AND status='banned'", (dom,)).fetchone():
        raise SignupBlocked("banned_domain", "This business can't open an account. Write to us if you think this is a mistake.")
    _release_stale_signups(conn, email, dom)
    if conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        raise SignupBlocked("exists", "There's already an account for this email. Log in or reset your password.")
    if conn.execute("SELECT 1 FROM accounts WHERE domain=? AND id != 1", (dom,)).fetchone():
        raise SignupBlocked("domain_taken", "Your business already has an account. Ask its owner to add you, or write to us.")
    if not has_mx(dom):
        raise SignupBlocked("no_mx", "We couldn't find a mail server for that domain. Check the email address.")
    password = str(data.get("password") or "")
    problem = password_problem(password, email)
    if problem:
        raise SignupBlocked("weak_password", problem)
    if not data.get("accept_terms"):
        raise SignupBlocked("terms", "Please accept the terms, acceptable use policy and privacy policy.")
    name = re.sub(r"\s+", " ", str(data.get("name") or "")).strip()[:100]
    company = re.sub(r"\s+", " ", str(data.get("company") or "")).strip()[:120]
    if not name or not company:
        raise SignupBlocked("missing", "Enter your name and your company's name.")
    if _LINKISH.search(name) or _LINK.search(company):    # our emails must never carry someone else's link
        raise SignupBlocked("bad_name", "Enter your name and company name without links or email addresses.")
    return {"email": email, "domain": dom, "password": password, "name": name, "company": company,
            "website": str(data.get("website") or "").strip()[:200]}


def signup(conn, data, ip, has_mx):
    """Create a pending account and its first user. Returns (account_id, user_id, verify_token).
    Raises SignupBlocked; every attempt is logged for rate limits."""
    try:
        f = check_signup(conn, data, ip, has_mx)
    except SignupBlocked as exc:
        _log(conn, ip, str(data.get("email") or "").strip().lower()[:254], f"blocked:{exc.reason}")
        raise
    now = _iso(_now())
    acct = conn.execute("INSERT INTO accounts (name, plan, created_at, status, domain) VALUES (?, 'trial', ?, 'pending', ?)",
                        (f["company"], now, f["domain"])).lastrowid
    uid = conn.execute("INSERT INTO users (account_id, email, name, password_hash, role, terms_version, terms_accepted_at, "
                       "signup_ip, created_at) VALUES (?,?,?,?, 'owner', ?,?,?,?)",
                       (acct, f["email"], f["name"], generate_password_hash(f["password"]), legal_version(), now, ip, now)).lastrowid
    _log(conn, ip, f["email"], "created")
    token = make_token(conn, uid, "verify", VERIFY_HOURS)
    conn.commit()
    return acct, uid, token


def auto_approve_on(conn):
    return (db.get_setting(conn, "signup_auto_approve") or "1") != "0"


def auto_approve(conn, user_id, sender=None):
    """After a verified business email: start the trial of a pending account that was never approved, when the
    owner's switch is on. Suspended or banned accounts are never touched. Returns True when it approved."""
    if not auto_approve_on(conn):
        return False
    row = conn.execute("SELECT a.id, a.status, a.approved_at FROM users u JOIN accounts a ON a.id=u.account_id "
                       "WHERE u.id=?", (user_id,)).fetchone()
    if not row or row["id"] == 1 or row["status"] != "pending" or row["approved_at"]:
        return False
    set_status(conn, row["id"], "active", sender=sender)
    return True


def make_token(conn, user_id, purpose, hours):
    raw = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO auth_tokens (token_hash, user_id, purpose, expires_at, created_at) VALUES (?,?,?,?,?)",
                 (_hash(raw), user_id, purpose, _iso(_now() + timedelta(hours=hours)), _iso(_now())))
    conn.commit()
    return raw


def use_token(conn, raw, purpose):
    """The user id for a valid, unused, unexpired token (and marks it used), else None."""
    row = conn.execute("SELECT * FROM auth_tokens WHERE token_hash=? AND purpose=?", (_hash(str(raw or "")), purpose)).fetchone()
    if not row or row["used_at"] or row["expires_at"] < _iso(_now()):
        return None
    conn.execute("UPDATE auth_tokens SET used_at=? WHERE token_hash=?", (_iso(_now()), row["token_hash"]))
    conn.commit()
    return row["user_id"]


def verify_email(conn, raw):
    uid = use_token(conn, raw, "verify")
    if not uid:
        return None
    conn.execute("UPDATE users SET email_verified_at=COALESCE(email_verified_at, ?) WHERE id=?", (_iso(_now()), uid))
    conn.commit()
    return uid


_DUMMY_HASH = generate_password_hash("not a real password, only used for equal timing")


def authenticate(conn, email, password):
    """The user row if the email and password match and the account may sign in; raises AuthFailed."""
    email = str(email or "").strip().lower()
    user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    # an unknown email still checks a password hash, so the answer takes as long and doesn't tell who has an account
    ok = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, str(password or ""))
    if not user or not ok:
        raise AuthFailed("invalid", "Wrong email or password.")
    acct = conn.execute("SELECT * FROM accounts WHERE id=?", (user["account_id"],)).fetchone()
    if not acct or acct["status"] == "banned":
        raise AuthFailed("banned", "This account has been closed for breaking our terms.")
    if not user["email_verified_at"]:
        raise AuthFailed("unverified", "Confirm your email first: open the link we sent you. You can ask for a new link below.")
    conn.execute("UPDATE users SET last_login_at=? WHERE id=?", (_iso(_now()), user["id"]))
    conn.commit()
    return user


def request_reset(conn, email, ip):
    """A reset token for this email, or None (unknown email or too many requests). Callers answer the same either way."""
    email = str(email or "").strip().lower()[:254]
    hour = _iso(_now() - timedelta(hours=1))
    recent = _count(conn, "SELECT COUNT(*) FROM signup_log WHERE (email=? OR ip=?) AND outcome='reset' AND created_at>=?",
                    (email, ip, hour))
    _log(conn, ip, email, "reset")
    if recent >= RESETS_PER_HOUR:
        return None
    user = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
    return (user["id"], make_token(conn, user["id"], "reset", RESET_HOURS)) if user else None


def reset_password(conn, raw, new_password):
    """Set a new password with a reset token. Signs out every other session. Raises AuthFailed."""
    row = conn.execute("SELECT * FROM auth_tokens WHERE token_hash=? AND purpose='reset'", (_hash(str(raw or "")),)).fetchone()
    user = conn.execute("SELECT * FROM users WHERE id=?", (row["user_id"],)).fetchone() if row else None
    if not user or row["used_at"] or row["expires_at"] < _iso(_now()):
        raise AuthFailed("bad_token", "This link has expired or was already used. Ask for a new one.")
    problem = password_problem(new_password, user["email"])
    if problem:
        raise AuthFailed("weak_password", problem)
    use_token(conn, raw, "reset")
    conn.execute("UPDATE users SET password_hash=?, token_version=token_version+1, email_verified_at=COALESCE(email_verified_at, ?) "
                 "WHERE id=?", (generate_password_hash(new_password), _iso(_now()), user["id"]))
    conn.commit()
    return user["id"]


def change_password(conn, user_id, current, new_password):
    user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not user or not check_password_hash(user["password_hash"], str(current or "")):
        raise AuthFailed("wrong_password", "Current password is wrong.")
    problem = password_problem(new_password, user["email"])
    if problem:
        raise AuthFailed("weak_password", problem)
    conn.execute("UPDATE users SET password_hash=?, token_version=token_version+1 WHERE id=?",
                 (generate_password_hash(new_password), user_id))
    conn.commit()
    return conn.execute("SELECT token_version FROM users WHERE id=?", (user_id,)).fetchone()[0]


def set_status(conn, account_id, status, reason="", sender=None):
    """Owner (admin) decision. Approving starts the trial; banning also stops the domain from signing up again."""
    account_id = int(account_id)
    if account_id == 1:
        raise ValueError("The owner account can't be changed.")
    if status not in STATUSES:
        raise ValueError(status)
    acct = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    if not acct:
        raise ValueError("No such account.")
    now = _now()
    if status == "active" and not acct["approved_at"]:
        from . import plans
        conn.execute("UPDATE accounts SET approved_at=?, trial_ends_at=? WHERE id=?",
                     (_iso(now), _iso(now + timedelta(days=plans.TRIAL["rules"]["days"])) if acct["plan"] == "trial" else None,
                      account_id))
    conn.execute("UPDATE accounts SET status=?, status_reason=? WHERE id=?", (status, (reason or "")[:300] or None, account_id))
    if status in ("suspended", "banned"):           # sign out everyone in that account at once
        conn.execute("UPDATE users SET token_version=token_version+1 WHERE account_id=?", (account_id,))
    conn.commit()
    if status != acct["status"]:
        tell_account(conn, account_id, status, reason, first_approval=status == "active" and not acct["approved_at"],
                     sender=sender)
    return status


def platform_app_url(path=""):
    """The platform's own app address for links in AdxLead's emails (verify, reset, invite, status). Process
    environment only (the owner's): DASHBOARD_URL is also a customer account setting (config.ACCOUNT_ENV), so env()
    inside a customer's request would answer with that customer's own value."""
    import os
    base = (os.environ.get("APP_URL") or os.environ.get("DASHBOARD_URL") or "").strip()
    if not base.startswith(("https://", "http://")):
        base = "https://adxlead.com"
    return base.rstrip("/") + path


def _app_link(path):
    return platform_app_url(path)


def status_email(status, reason, trial_ends=None, first_approval=False):
    """Subject and text telling a customer their account changed. None when there is nothing to say."""
    login = _app_link("/login")
    if status == "active" and first_approval:
        trial = f"Your free trial runs until {trial_ends[:10]}.\n\n" if trial_ends else ""
        return ("Your AdxLead account is ready",
                f"Good news: your AdxLead account is ready.\n\n{trial}Sign in and set up your first campaign:\n{login}\n\n"
                "Please keep to our acceptable use policy: only email businesses with a real reason to hear from you, "
                "and stop when someone asks.\n\nAdxLead")
    if status == "active":
        return ("Your AdxLead account is running again",
                f"Your AdxLead account has been resumed. Searching and sending start again on the next run.\n\n{login}\n\nAdxLead")
    if status == "suspended":
        why = f"Reason: {reason}\n\n" if reason else ""
        return ("Your AdxLead account is paused",
                f"Your AdxLead account has been paused, so nothing is searched or sent for now.\n\n{why}"
                "Reply to this email if you think this is a mistake, and we'll look at it with you.\n\nAdxLead")
    if status == "banned":
        why = f"Reason: {reason}\n\n" if reason else ""
        return ("Your AdxLead account has been closed",
                f"Your AdxLead account has been closed for breaking our terms of service or acceptable use policy.\n\n{why}"
                "Under our terms, no refund is due for a closed account. Reply to this email if you believe this is wrong.\n\nAdxLead")
    return None


def tell_account(conn, account_id, status, reason="", first_approval=False, sender=None):
    """Email every user of the account about the change (AdxLead's own mailbox). Never raises."""
    acct = conn.execute("SELECT trial_ends_at FROM accounts WHERE id=?", (int(account_id),)).fetchone()
    msg = status_email(status, reason, acct["trial_ends_at"] if acct else None, first_approval)
    if not msg:
        return 0
    from . import platform_mail
    n = 0
    for u in conn.execute("SELECT email FROM users WHERE account_id=? AND email_verified_at IS NOT NULL", (int(account_id),)):
        try:
            (sender or platform_mail.send)(u["email"], *msg)
            n += 1
        except Exception as exc:
            log.warning("account status email to account %s failed: %s", account_id, exc)
    return n


def session_stamp(user):
    """A fingerprint of this exact login (its creation time and salted password hash). user ids are reused by SQLite
    after a member is removed, so a session must also prove it belongs to the same row, not just the same id."""
    raw = f"{user['created_at']}|{user['password_hash']}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def session_valid(conn, uid, account_id, token_version, stamp=None):
    """True if a customer session still matches its user (same login row, password not changed, account not closed)."""
    row = conn.execute("SELECT u.token_version, u.account_id, u.created_at, u.password_hash, a.status FROM users u "
                       "JOIN accounts a ON a.id=u.account_id WHERE u.id=?", (uid,)).fetchone()
    if not row or not stamp or not secrets.compare_digest(str(stamp), session_stamp(row)):
        return False
    return row["account_id"] == int(account_id) and row["token_version"] == int(token_version or 0) \
        and row["status"] != "banned"


# ------------------------------------------------------------------ emails (sent from the platform mailbox)
def send_verify(email, name, link, sender=None):
    from . import platform_mail
    body = (f"Hi {name or 'there'},\n\nConfirm your email to finish signing up for AdxLead:\n\n{link}\n\n"
            f"The link works for {VERIFY_HOURS} hours. If you didn't sign up, ignore this email.\n\nAdxLead")
    (sender or platform_mail.send)(email, "Confirm your email for AdxLead", body)


def send_reset(email, link, sender=None):
    from . import platform_mail
    body = (f"Someone asked to reset the password for your AdxLead account.\n\nSet a new password:\n\n{link}\n\n"
            f"The link works for {RESET_HOURS} hour and only once. If it wasn't you, ignore this email; "
            f"your password stays the same.\n\nAdxLead")
    (sender or platform_mail.send)(email, "Reset your AdxLead password", body)
