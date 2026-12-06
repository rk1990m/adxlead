"""Booking notifications on Telegram, through one AdxLead bot (the platform owner's).

Connecting: the user presses "Connect Telegram" in Settings. AdxLead makes a one-time code (only its SHA-256 is
kept, 30 minutes) and opens t.me/<bot>?start=<code>. The user presses Start in Telegram (a bot may only message
people who started it). The next check reads the bot's updates, matches the code to the account and remembers
that chat for that account. Nobody types an ID, and a code can't connect someone else's Telegram.

The bot only sends: one account's booking notifications go to that account's chat, nothing else. It reads only
"/start <code>" messages and ignores everything else. A user who blocks the bot is disconnected automatically.
Only api.telegram.org is called. The bot token is a platform secret (Admin, encrypted) and is never logged.
"""
import hashlib
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone

from . import db, net
from .config import env

log = logging.getLogger(__name__)
API = "https://api.telegram.org"
CODE_MINUTES = 30
START = re.compile(r"^/start(?:@\w+)?\s+([A-Za-z0-9_-]{16,64})\s*$")


def _now():
    return datetime.now(timezone.utc)


def token():
    return env("TELEGRAM_BOT_TOKEN")


def configured():
    return bool(token())


def _call(method, payload=None, http_post=None):
    """One Bot API call. Raises RuntimeError with Telegram's description, never with the token in it."""
    try:
        r = (http_post or net.post)(f"{API}/bot{token()}/{method}", json=payload or {}, timeout=15)
        data = r.json()
    except Exception as exc:
        raise RuntimeError(f"Telegram didn't answer ({type(exc).__name__})") from None
    if not data.get("ok"):
        raise RuntimeError(str(data.get("description") or "Telegram refused the request")[:200])
    return data.get("result")


def bot_username(pc, http_post=None):
    """The bot's @username (cached in the platform settings, refreshed when the token changes)."""
    if not configured():
        return None
    key = "telegram_bot:" + hashlib.sha256(token().encode()).hexdigest()[:12]
    cached = db.get_setting(pc, key)
    if cached:
        return cached
    name = (_call("getMe", http_post=http_post) or {}).get("username")
    if name:
        db.set_setting(pc, key, name)
    return name


def start_link(pc, account_id, http_post=None):
    """A one-time t.me link that connects this account's Telegram when the user presses Start."""
    name = bot_username(pc, http_post)
    if not name:
        raise RuntimeError("The Telegram bot isn't set up yet.")
    code = secrets.token_urlsafe(18)
    now = _now()
    pc.execute("DELETE FROM telegram_links WHERE expires_at < ? OR account_id=?", (now.isoformat(), account_id))
    pc.execute("INSERT INTO telegram_links (code_hash, account_id, created_at, expires_at) VALUES (?,?,?,?)",
               (hashlib.sha256(code.encode()).hexdigest(), account_id, now.isoformat(),
                (now + timedelta(minutes=CODE_MINUTES)).isoformat()))
    pc.commit()
    return f"https://t.me/{name}?start={code}"


def poll(pc, http_post=None):
    """Read the bot's new updates once and connect every chat that sent a valid /start code. Returns the account
    ids connected. Updates are acknowledged (offset) after all of them are handled, so no code is lost."""
    if not configured():
        return []
    offset = int(db.get_setting(pc, "telegram_offset") or 0)
    updates = _call("getUpdates", {"offset": offset + 1, "timeout": 0, "allowed_updates": ["message"]}, http_post) or []
    linked, now = [], _now().isoformat()
    for u in updates[:200]:
        offset = max(offset, int(u.get("update_id") or 0))
        msg = u.get("message") or {}
        chat = msg.get("chat") or {}
        m = START.match(str(msg.get("text") or ""))
        if not m or chat.get("type") != "private" or not chat.get("id"):
            continue
        row = pc.execute("SELECT account_id FROM telegram_links WHERE code_hash=? AND expires_at >= ?",
                         (hashlib.sha256(m.group(1).encode()).hexdigest(), now)).fetchone()
        if not row:
            _safe_send(str(chat["id"]), "This link has expired. Open AdxLead, Settings, Integrations and press Connect Telegram again.", http_post)
            continue
        acct = int(row["account_id"])
        name = " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x)[:80] or chat.get("username") or ""
        pc.execute("INSERT OR REPLACE INTO telegram_chats (account_id, chat_id, name, linked_at) VALUES (?,?,?,?)",
                   (acct, str(chat["id"]), name, now))
        pc.execute("DELETE FROM telegram_links WHERE account_id=?", (acct,))
        linked.append(acct)
        _safe_send(str(chat["id"]), "Connected to AdxLead. You'll get booking notifications here: new calls, "
                   "reminders before a call, and changes. Nothing else.", http_post)
    db.set_setting(pc, "telegram_offset", str(offset))
    pc.commit()
    return linked


def chat_of(pc, account_id):
    row = pc.execute("SELECT chat_id, name, linked_at FROM telegram_chats WHERE account_id=?", (account_id,)).fetchone()
    return dict(row) if row else None


def disconnect(pc, account_id):
    pc.execute("DELETE FROM telegram_chats WHERE account_id=?", (account_id,))
    pc.execute("DELETE FROM telegram_links WHERE account_id=?", (account_id,))
    pc.commit()


def _safe_send(chat_id, text, http_post=None):
    try:
        _call("sendMessage", {"chat_id": chat_id, "text": text[:3500], "disable_web_page_preview": True}, http_post)
        return True
    except RuntimeError as exc:
        log.info("Telegram message not sent: %s", exc)
        return str(exc)


def notify(pc, account_id, text, http_post=None):
    """Send a notification to this account's Telegram, if connected. Best-effort, never raises. A chat that
    blocked the bot (or was deleted) is disconnected."""
    if not configured():
        return False
    chat = chat_of(pc, account_id)
    if not chat:
        return False
    result = _safe_send(chat["chat_id"], text, http_post)
    if result is True:
        return True
    if isinstance(result, str) and re.search(r"blocked|chat not found|deactivated|kicked", result, re.I):
        disconnect(pc, account_id)
    return False
