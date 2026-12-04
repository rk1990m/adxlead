"""Encryption at rest for saved secrets (API keys, passwords).

Master key: ADXLEAD_MASTER_KEY in .env (comma-separated list: first key encrypts, all keys decrypt,
so keys can be rotated). If it is missing, a key is generated once into data/.master_key (0600) so the
app still works; deploy/update.sh moves you to the .env key.
Values are stored as "enc:v1:<fernet token>". Old plain-text values are still read and get encrypted
by `settings_store.migrate_plaintext`.
"""
import logging
import os

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from .config import ROOT

log = logging.getLogger(__name__)

PREFIX = "enc:v1:"
KEY_FILE = ROOT / "data" / ".master_key"


class SecretUnreadable(Exception):
    pass


def _key_list():
    raw = os.environ.get("ADXLEAD_MASTER_KEY", "").strip()
    keys = [k.strip() for k in raw.split(",") if k.strip()]
    if keys:
        return keys
    if KEY_FILE.exists():
        return [KEY_FILE.read_text().strip()]
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key().decode()
    KEY_FILE.write_text(key)
    try:
        os.chmod(KEY_FILE, 0o600)
    except OSError:
        pass
    log.warning("ADXLEAD_MASTER_KEY not set; generated %s. Put a key in .env (deploy/update.sh does this).", KEY_FILE)
    return [key]


def _fernet():
    return MultiFernet([Fernet(k.encode()) for k in _key_list()])


def is_encrypted(value):
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt(value):
    if not value or is_encrypted(value):
        return value
    return PREFIX + _fernet().encrypt(value.encode()).decode()


def decrypt(value):
    if not value or not is_encrypted(value):
        return value or ""
    try:
        return _fernet().decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken as exc:
        raise SecretUnreadable("saved secret cannot be decrypted with the current master key") from exc
