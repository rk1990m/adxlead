"""Team members of a customer account.

- The person who signed up is the account's owner (`users.role = 'owner'`); people they invite are members.
- Seats per plan (`plans.*["seats"]`: Starter 1, Growth 3, Agency 10, trial 1); pending invites count as seats.
- An invite is an email with a one-time link (7 days; only its SHA-256 is stored) sent from AdxLead's own mailbox.
  Opening it, the person picks a name and password and accepts the terms; the link proves the email address.
- Limits so invites can't be used to spam: 10 invites a day per account, no disposable addresses, never an address
  that already has an AdxLead login, and the account must be active.
- Members use everything in the account except team, billing, data export and closing the account (owner only).
- Removing a member deletes their login at once (their session stops on the next request).
All rows live in the platform database (users, invites).
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from . import accounts, plans

INVITE_DAYS = 7
INVITES_PER_DAY = 10


class TeamError(Exception):
    def __init__(self, reason, message):
        super().__init__(message)
        self.reason, self.message = reason, message


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat(timespec="seconds")


def _hash(raw):
    return hashlib.sha256(str(raw or "").encode()).hexdigest()


def seats(pc, account_id, cfg=None):
    plan = plans.for_account(pc, account_id, cfg)
    return int(plan.get("seats") or 1)


def members(pc, account_id):
    return [dict(r) for r in pc.execute(
        "SELECT id, email, name, role, last_login_at, created_at FROM users WHERE account_id=? ORDER BY role='owner' DESC, id",
        (int(account_id),))]


def pending(pc, account_id):
    return [dict(r) for r in pc.execute(
        "SELECT id, email, created_at, expires_at FROM invites WHERE account_id=? AND accepted_at IS NULL "
        "AND cancelled_at IS NULL AND expires_at>? ORDER BY id", (int(account_id), _iso(_now())))]


def summary(pc, account_id, cfg=None):
    m, p = members(pc, account_id), pending(pc, account_id)
    return {"members": m, "invites": p, "seats": seats(pc, account_id, cfg), "used": len(m) + len(p)}


def invite(pc, account_id, email, invited_by, cfg=None):
    """Create an invite. Returns the raw token (only for the email link). Raises TeamError."""
    email = str(email or "").strip().lower()[:254]
    acct = pc.execute("SELECT status FROM accounts WHERE id=?", (int(account_id),)).fetchone()
    if not acct or acct["status"] != "active":
        raise TeamError("not_active", "You can invite people once your account is approved and active.")
    if not accounts.EMAIL_RE.match(email):
        raise TeamError("bad_email", "Enter a valid email address.")
    if email.partition("@")[2] in accounts.DISPOSABLE_DOMAINS:
        raise TeamError("disposable", "Use a real email address, not a throwaway one.")
    if pc.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        raise TeamError("exists", "This email already has an AdxLead login. Each person can belong to one account.")
    if any(i["email"] == email for i in pending(pc, account_id)):
        raise TeamError("already_invited", "This person already has an invite waiting. You can send it again.")
    s = summary(pc, account_id, cfg)
    if s["used"] >= s["seats"]:
        raise TeamError("no_seats", f"Your plan includes {s['seats']} team member{'s' if s['seats'] != 1 else ''}. "
                                    "Upgrade to invite more, or cancel a waiting invite.")
    day = _iso(_now() - timedelta(days=1))
    if pc.execute("SELECT COUNT(*) FROM invites WHERE account_id=? AND created_at>=?", (int(account_id), day)).fetchone()[0] >= INVITES_PER_DAY:
        raise TeamError("rate_limited", "That's a lot of invites for one day. Try again tomorrow.")
    raw = secrets.token_urlsafe(32)
    pc.execute("INSERT INTO invites (account_id, email, token_hash, invited_by, created_at, expires_at) VALUES (?,?,?,?,?,?)",
               (int(account_id), email, _hash(raw), invited_by, _iso(_now()), _iso(_now() + timedelta(days=INVITE_DAYS))))
    pc.commit()
    return raw


def resend(pc, account_id, invite_id):
    """A fresh link for a waiting invite (the old link stops working). Returns (email, raw token)."""
    row = pc.execute("SELECT * FROM invites WHERE id=? AND account_id=? AND accepted_at IS NULL AND cancelled_at IS NULL",
                     (int(invite_id), int(account_id))).fetchone()
    if not row:
        raise TeamError("not_found", "That invite isn't waiting any more.")
    raw = secrets.token_urlsafe(32)
    pc.execute("UPDATE invites SET token_hash=?, expires_at=? WHERE id=?",
               (_hash(raw), _iso(_now() + timedelta(days=INVITE_DAYS)), row["id"]))
    pc.commit()
    return row["email"], raw


def cancel(pc, account_id, invite_id):
    pc.execute("UPDATE invites SET cancelled_at=? WHERE id=? AND account_id=? AND accepted_at IS NULL",
               (_iso(_now()), int(invite_id), int(account_id)))
    pc.commit()


def lookup(pc, raw):
    """The waiting invite for this link (with the account's name), or None."""
    row = pc.execute("SELECT i.*, a.name AS account_name, a.status AS account_status FROM invites i JOIN accounts a ON a.id=i.account_id "
                     "WHERE i.token_hash=?", (_hash(raw),)).fetchone()
    if not row or row["accepted_at"] or row["cancelled_at"] or row["expires_at"] < _iso(_now()) or row["account_status"] != "active":
        return None
    return row


def accept(pc, raw, name, password, accept_terms, ip=None):
    """Create the member's login from an invite. Returns the new user id. Raises TeamError."""
    row = lookup(pc, raw)
    if not row:
        raise TeamError("bad_token", "This invite has expired, was cancelled or was already used. Ask the person who invited you to send a new one.")
    name = " ".join(str(name or "").split())[:100]
    if not name:
        raise TeamError("missing", "Enter your name.")
    if accounts._LINKISH.search(name):
        raise TeamError("bad_name", "Enter your name without links or email addresses.")
    problem = accounts.password_problem(str(password or ""), row["email"])
    if problem:
        raise TeamError("weak_password", problem)
    if not accept_terms:
        raise TeamError("terms", "Please accept the terms of service and acceptable use policy.")
    if pc.execute("SELECT 1 FROM users WHERE email=?", (row["email"],)).fetchone():
        raise TeamError("exists", "This email already has an AdxLead login.")
    from werkzeug.security import generate_password_hash
    now = _iso(_now())
    uid = pc.execute("INSERT INTO users (account_id, email, name, password_hash, role, email_verified_at, terms_version, "
                     "terms_accepted_at, signup_ip, created_at) VALUES (?,?,?,?, 'member', ?,?,?,?,?)",
                     (row["account_id"], row["email"], name, generate_password_hash(str(password)), now,
                      accounts.legal_version(), now, ip, now)).lastrowid
    pc.execute("UPDATE invites SET accepted_at=? WHERE id=?", (now, row["id"]))
    pc.commit()
    return uid


def remove(pc, account_id, user_id):
    row = pc.execute("SELECT role FROM users WHERE id=? AND account_id=?", (int(user_id), int(account_id))).fetchone()
    if not row:
        raise TeamError("not_found", "That person isn't in your team.")
    if row["role"] == "owner":
        raise TeamError("owner", "The account owner can't be removed.")
    pc.execute("DELETE FROM auth_tokens WHERE user_id=?", (int(user_id),))
    pc.execute("DELETE FROM users WHERE id=?", (int(user_id),))
    pc.commit()


def send_invite(email, account_name, inviter, link, sender=None):
    from . import platform_mail
    who = f"{inviter} has" if inviter else "You've been"
    verb = "invited you" if inviter else "invited"
    body = (f"{who} {verb} to join {account_name} on AdxLead.\n\nAccept the invite and set your password:\n\n{link}\n\n"
            f"The link works for {INVITE_DAYS} days. If you weren't expecting this, ignore this email.\n\nAdxLead")
    (sender or platform_mail.send)(email, f"Join {account_name} on AdxLead", body)
