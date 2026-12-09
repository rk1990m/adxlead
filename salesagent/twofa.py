"""Two-step sign-in for the platform owner: a 6-digit code from an authenticator app (TOTP, RFC 6238).

The owner account controls every customer account, so a stolen password alone must not be enough.
- Setup: `start` makes a secret (kept encrypted, pending) and an otpauth:// link the app reads as a QR code;
  `confirm` with a first code turns it on and returns 10 one-time recovery codes (only their SHA-256 is kept).
- Sign-in: `check` accepts the current code (one step either side for clock drift) or an unused recovery code.
  A code already used can't be used again (replay guard on the time step).
- Turning it off needs the password and a code.
Everything lives in the owner's settings, encrypted with the master key (crypto.encrypt).
"""
import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from urllib.parse import quote

from . import crypto, db

KEY = "owner_2fa"
PENDING = "owner_2fa_pending"
STEP = 30
DIGITS = 6
ISSUER = "AdxLead"


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret):
    s = secret.strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def code_at(secret, counter):
    mac = hmac.new(_key(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    o = mac[-1] & 0x0F
    n = (struct.unpack(">I", mac[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)
    return str(n).zfill(DIGITS)


def match(secret, code, now=None, after=-1):
    """The time step the code belongs to (within one step of now and newer than `after`), else None."""
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return None
    now_step = int((now if now is not None else time.time()) // STEP)
    for c in (now_step - 1, now_step, now_step + 1):
        if c > after and hmac.compare_digest(code_at(secret, c), code):
            return c
    return None


def _load(conn, key=KEY):
    raw = db.get_setting(conn, key)
    if not raw:
        return None
    try:
        return json.loads(crypto.decrypt(raw))
    except Exception:
        return None


def _save(conn, data, key=KEY):
    db.set_setting(conn, key, crypto.encrypt(json.dumps(data)))


def enabled(conn):
    """On as soon as the setting exists, even if it can't be read (wrong master key, damaged row): two-step
    sign-in fails closed, never silently off. Lost phone and codes: delete the owner_2fa row on the server."""
    return bool(db.get_setting(conn, KEY))


def status(conn):
    d = _load(conn) or {}
    return {"enabled": enabled(conn), "recovery_left": len(d.get("recovery") or [])}


def uri(secret, account):
    label = quote(f"{ISSUER}:{account}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}&algorithm=SHA1&digits={DIGITS}&period={STEP}"


def start(conn, account):
    secret = new_secret()
    _save(conn, {"secret": secret, "at": time.time()}, PENDING)
    return {"secret": secret, "uri": uri(secret, account)}


def _hash(code):
    return hashlib.sha256(code.replace("-", "").strip().lower().encode()).hexdigest()


def confirm(conn, code, now=None):
    """Turn it on with the first code from the app. Returns the recovery codes (shown once) or None."""
    p = _load(conn, PENDING)
    if not p or time.time() - p.get("at", 0) > 15 * 60:
        return None
    step = match(p["secret"], code, now)
    if step is None:
        return None
    codes = [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(10)]
    _save(conn, {"secret": p["secret"], "last_step": step, "recovery": [_hash(c) for c in codes]})
    conn.execute("DELETE FROM settings WHERE key=?", (PENDING,))
    conn.commit()
    return codes


def check(conn, code, now=None):
    """True if the code (app code or unused recovery code) is right; it can't be used again."""
    if not db.get_setting(conn, KEY):
        return True
    d = _load(conn)
    if not d or not d.get("secret"):
        return False                       # saved but unreadable: refuse, never let everyone in
    step = match(d["secret"], code, now, after=d.get("last_step", -1))
    if step is not None:
        d["last_step"] = step
        _save(conn, d)
        return True
    h = _hash(str(code or ""))
    if len(str(code or "").replace("-", "").strip()) == 8 and h in (d.get("recovery") or []):
        d["recovery"].remove(h)
        _save(conn, d)
        return True
    return False


def disable(conn, code):
    if not check(conn, code):
        return False
    conn.execute("DELETE FROM settings WHERE key IN (?, ?)", (KEY, PENDING))
    conn.commit()
    return True
