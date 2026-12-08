"""Offsite backups: copies of every database leave this server each night, compressed and encrypted.

`python -m salesagent backup` makes the local copies (db.backup); when a bucket is set in Admin (group "Offsite
backup", BACKUP_S3_*) each copy is gzipped, encrypted with the master key (ADXLEAD_MASTER_KEY, Fernet) and uploaded
to any S3-compatible storage: Amazon S3, Cloudflare R2, Backblaze B2. The storage company only ever sees encrypted
bytes. Keep a copy of .env (the master key) somewhere safe off the server: without it the backups can't be opened.

Objects: adxlead-backups/<YYYY-MM-DD>/platform.db.gz.enc and .../accounts/<id>.db.gz.enc. Days older than
KEEP_DAYS are deleted. Restore: `python -m salesagent restore-offsite --date YYYY-MM-DD --to /tmp/restore`.

Requests are signed with AWS Signature V4 by hand (no extra library). The endpoint must be https on a public host.

BACKUP_LOCAL_DIR (owner's pick 2026-12-08): the same encrypted copies also go to a separate folder on this server
(e.g. /var/backups/adxlead, outside the app folder, 0700). It survives a broken app folder or a bad update, not a lost
server - the S3 bucket is still the real offsite copy. Either one counts as set up; with both, both are written.
"""
import gzip
import hashlib
import hmac
import logging
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlparse
from xml.etree import ElementTree

import requests

from . import crypto, net

log = logging.getLogger(__name__)

PREFIX = "adxlead-backups"
KEEP_DAYS = 30
NAMES = ("BACKUP_S3_BUCKET", "BACKUP_S3_REGION", "BACKUP_S3_ENDPOINT", "BACKUP_S3_ACCESS_KEY", "BACKUP_S3_SECRET_KEY",
         "BACKUP_LOCAL_DIR")


class OffsiteError(Exception):
    pass


# ---------------------------------------------------------------- settings (read without opening the app's migrations)
def settings(db_file):
    """BACKUP_S3_* from the process environment or the owner's saved (encrypted) settings."""
    out = {n: os.environ.get(n, "") for n in NAMES}
    if Path(db_file).exists():
        raw = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
        try:
            for n in NAMES:
                if not out[n]:
                    row = raw.execute("SELECT value FROM settings WHERE key=?", (f"env:{n}",)).fetchone()
                    if row and row[0]:
                        try:
                            out[n] = crypto.decrypt(row[0])
                        except Exception:
                            log.warning("Offsite backup: saved %s can't be decrypted", n)
        except sqlite3.OperationalError:
            pass
        finally:
            raw.close()
    return out


def s3_configured(s):
    return bool(s.get("BACKUP_S3_BUCKET") and s.get("BACKUP_S3_ACCESS_KEY") and s.get("BACKUP_S3_SECRET_KEY")
                and (s.get("BACKUP_S3_REGION") or s.get("BACKUP_S3_ENDPOINT")))


def local_dir(s):
    d = (s.get("BACKUP_LOCAL_DIR") or "").strip()
    if not d:
        return None
    p = Path(d)
    if not p.is_absolute() or ".." in p.parts:
        raise OffsiteError("BACKUP_LOCAL_DIR must be an absolute folder path.")
    return p


def configured(s):
    try:
        return s3_configured(s) or bool(local_dir(s))
    except OffsiteError:
        return False


def stores(s):
    out = []
    if local_dir(s):
        out.append(LocalFolder(local_dir(s)))
    if s3_configured(s):
        out.append(Bucket(s))
    return out


class LocalFolder:
    """The bucket interface on a folder of this server (keys = relative paths, files 0600, folders 0700)."""

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def _path(self, key):
        parts = [x for x in key.split("/") if x]
        if not parts or any(x in (".", "..") for x in parts):
            raise OffsiteError("bad backup key")
        return self.root.joinpath(*parts)

    def put(self, key, data):
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = p.with_name(p.name + ".part")
        tmp.write_bytes(data)
        tmp.chmod(0o600)
        tmp.replace(p)

    def get(self, key):
        return self._path(key).read_bytes()

    def delete(self, key):
        p = self._path(key)
        p.unlink(missing_ok=True)
        for parent in p.parents:
            if parent == self.root or not parent.is_relative_to(self.root):
                break
            try:
                parent.rmdir()
            except OSError:
                break

    def list(self, prefix):
        return sorted(str(f.relative_to(self.root)).replace(os.sep, "/") for f in self.root.rglob("*")
                      if f.is_file() and not f.name.endswith(".part")
                      and str(f.relative_to(self.root)).replace(os.sep, "/").startswith(prefix))


# ---------------------------------------------------------------- S3 (Signature V4)
class Bucket:
    def __init__(self, s, session=None):
        self.bucket = s["BACKUP_S3_BUCKET"].strip()
        self.region = (s.get("BACKUP_S3_REGION") or "auto").strip()
        self.access, self.secret = s["BACKUP_S3_ACCESS_KEY"].strip(), s["BACKUP_S3_SECRET_KEY"].strip()
        endpoint = (s.get("BACKUP_S3_ENDPOINT") or "").strip().rstrip("/")
        if endpoint:
            p = urlparse(endpoint)
            if p.scheme != "https" or not p.hostname or p.path not in ("", "/"):
                raise OffsiteError("The backup endpoint must be an https:// address with no path.")
            net.check_url(endpoint)                     # public host only
            self.host, self.base = p.netloc, f"https://{p.netloc}/{quote(self.bucket)}"   # path style
            self.path_prefix = f"/{quote(self.bucket)}"
        else:
            if self.region == "auto":
                raise OffsiteError("Set the region (e.g. ap-south-1) for Amazon S3.")
            self.host = f"{self.bucket}.s3.{self.region}.amazonaws.com"
            self.base, self.path_prefix = f"https://{self.host}", ""
        self.http = session or requests.Session()

    def _sign(self, method, path, query, payload_hash, now):
        amz = now.strftime("%Y%m%dT%H%M%SZ")
        day = now.strftime("%Y%m%d")
        headers = {"host": self.host, "x-amz-content-sha256": payload_hash, "x-amz-date": amz}
        signed = ";".join(sorted(headers))
        canonical = "\n".join([method, path, query, "".join(f"{k}:{headers[k]}\n" for k in sorted(headers)), signed, payload_hash])
        scope = f"{day}/{self.region}/s3/aws4_request"
        to_sign = "\n".join(["AWS4-HMAC-SHA256", amz, scope, hashlib.sha256(canonical.encode()).hexdigest()])
        k = hmac.new(f"AWS4{self.secret}".encode(), day.encode(), hashlib.sha256).digest()
        for part in (self.region, "s3", "aws4_request"):
            k = hmac.new(k, part.encode(), hashlib.sha256).digest()
        sig = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
        headers["Authorization"] = f"AWS4-HMAC-SHA256 Credential={self.access}/{scope}, SignedHeaders={signed}, Signature={sig}"
        del headers["host"]
        return headers

    def request(self, method, key="", params=None, data=b""):
        path = self.path_prefix + "/" + quote(key, safe="/-_.~")
        query = "&".join(f"{quote(k, safe='-_.~')}={quote(str(v), safe='-_.~')}" for k, v in sorted((params or {}).items()))
        headers = self._sign(method, path, query, hashlib.sha256(data).hexdigest(), datetime.now(timezone.utc))
        url = f"https://{self.host}{path}" + (f"?{query}" if query else "")
        r = self.http.request(method, url, data=data or None, headers=headers, timeout=300, allow_redirects=False)
        if r.status_code >= 300:
            raise OffsiteError(f"Storage answered {r.status_code} for {method}: {r.text[:200]}")
        return r

    def put(self, key, data):
        self.request("PUT", key, data=data)

    def get(self, key):
        return self.request("GET", key).content

    def delete(self, key):
        self.request("DELETE", key)

    def list(self, prefix):
        keys, token = [], None
        while True:
            params = {"list-type": "2", "prefix": prefix}
            if token:
                params["continuation-token"] = token
            root = ElementTree.fromstring(self.request("GET", "", params=params).content)
            ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
            keys += [c.findtext(f"{ns}Key") for c in root.iter(f"{ns}Contents")]
            if root.findtext(f"{ns}IsTruncated") != "true":
                return keys
            token = root.findtext(f"{ns}NextContinuationToken")


# ---------------------------------------------------------------- pack / unpack
def pack(path):
    return crypto._fernet().encrypt(gzip.compress(Path(path).read_bytes(), 6))


def unpack(blob):
    return gzip.decompress(crypto._fernet().decrypt(blob))


# ---------------------------------------------------------------- run
def upload(db_file, platform_copy, account_copies, bucket=None, today=None):
    """Upload tonight's copies and drop days older than KEEP_DAYS. Returns the number of files uploaded."""
    s = settings(db_file)
    targets = [bucket] if bucket is not None else stores(s)
    if not targets:
        return None
    day = (today or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    files = [(f"{PREFIX}/{day}/platform.db.gz.enc", pack(platform_copy))]
    files += [(f"{PREFIX}/{day}/accounts/{int(acct_id)}.db.gz.enc", pack(path)) for acct_id, path in account_copies]
    cutoff = ((today or datetime.now(timezone.utc)) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    for b in targets:
        for key, blob in files:
            b.put(key, blob)
        for key in b.list(f"{PREFIX}/"):
            parts = key.split("/")
            if len(parts) > 2 and parts[1] < cutoff:
                b.delete(key)
    return len(files)


def record(db_file, status):
    """Remember the last offsite result in the platform database (shown in Admin). Never raises."""
    try:
        raw = sqlite3.connect(str(db_file))
        raw.execute("INSERT INTO settings (key, value) VALUES ('last_run:offsite', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (f"{datetime.now(timezone.utc).isoformat(timespec='seconds')}|{status[:300]}",))
        raw.commit()
        raw.close()
    except sqlite3.Error as exc:
        log.warning("Offsite backup status not saved: %s", exc)


def restore(db_file, day, dest, bucket=None):
    """Download and decrypt every database of one day into dest/. Returns the written paths."""
    if bucket is None:
        found = stores(settings(db_file))
        if not found:
            raise OffsiteError("No offsite backup is set up.")
        b = found[-1]            # the S3 bucket when there is one, else the local folder
    else:
        b = bucket
    dest = Path(dest)
    out = []
    for key in b.list(f"{PREFIX}/{day}/"):
        rel = key[len(f"{PREFIX}/{day}/"):].replace(".gz.enc", "")
        if ".." in rel.split("/") or rel.startswith("/"):
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(unpack(b.get(key)))
        target.chmod(0o600)
        out.append(target)
    return out
