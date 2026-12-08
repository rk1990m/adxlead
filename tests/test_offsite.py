"""Offsite backups: every database leaves the server encrypted, old days are dropped, restore gives the data back."""
import sqlite3
from datetime import datetime, timezone

import pytest
import responses

from salesagent import cli, crypto, db, offsite


class FakeBucket:
    def __init__(self):
        self.objects = {}

    def put(self, key, data):
        self.objects[key] = data

    def get(self, key):
        return self.objects[key]

    def delete(self, key):
        del self.objects[key]

    def list(self, prefix):
        return [k for k in self.objects if k.startswith(prefix)]


def make_db(path, value):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS leads (id INTEGER PRIMARY KEY, company TEXT)")
    c.execute("INSERT INTO leads (company) VALUES (?)", (value,))
    c.commit()
    c.close()


def test_upload_is_encrypted_keeps_30_days_and_restores(tmp_path):
    plat = tmp_path / "sales.db"
    make_db(plat, "Owner Secret Co")
    (tmp_path / "accounts").mkdir()
    make_db(tmp_path / "accounts" / "7.db", "Customer Secret Co")
    copies = []
    dest = db.backup(str(plat), copies=copies)
    b = FakeBucket()
    b.objects["adxlead-backups/2026-10-01/platform.db.gz.enc"] = b"old"      # older than 30 days
    b.objects["adxlead-backups/2026-11-20/platform.db.gz.enc"] = b"recent"
    n = offsite.upload(plat, dest, copies, bucket=b, today=datetime(2026, 12, 6, tzinfo=timezone.utc))
    assert n == 2
    assert "adxlead-backups/2026-10-01/platform.db.gz.enc" not in b.objects
    assert "adxlead-backups/2026-11-20/platform.db.gz.enc" in b.objects
    blob = b.objects["adxlead-backups/2026-12-06/accounts/7.db.gz.enc"]
    assert b"Customer Secret" not in blob and b"SQLite" not in blob          # the storage only sees encrypted bytes
    files = offsite.restore(plat, "2026-12-06", tmp_path / "restore", bucket=b)
    names = sorted(str(f.relative_to(tmp_path / "restore")) for f in files)
    assert names == ["accounts/7.db", "platform.db"]
    got = sqlite3.connect(tmp_path / "restore" / "accounts" / "7.db").execute("SELECT company FROM leads").fetchone()[0]
    assert got == "Customer Secret Co"


def test_settings_come_from_saved_encrypted_values(tmp_path, monkeypatch):
    for n in offsite.NAMES:
        monkeypatch.delenv(n, raising=False)
    plat = tmp_path / "sales.db"
    make_db(plat, "x")
    c = sqlite3.connect(plat)
    for k, v in {"BACKUP_S3_BUCKET": "bkt", "BACKUP_S3_REGION": "ap-south-1", "BACKUP_S3_ACCESS_KEY": "AK",
                 "BACKUP_S3_SECRET_KEY": "SK"}.items():
        c.execute("INSERT INTO settings VALUES (?,?)", (f"env:{k}", crypto.encrypt(v)))
    c.commit()
    c.close()
    s = offsite.settings(plat)
    assert offsite.configured(s) and s["BACKUP_S3_SECRET_KEY"] == "SK"
    assert offsite.upload(tmp_path / "missing.db", plat, []) is None        # no settings there: nothing to do


def test_endpoint_must_be_public_https():
    base = {"BACKUP_S3_BUCKET": "b", "BACKUP_S3_ACCESS_KEY": "a", "BACKUP_S3_SECRET_KEY": "s", "BACKUP_S3_REGION": "auto"}
    for bad in ("http://r2.example.com", "https://127.0.0.1", "https://localhost", "https://x.example.com/path"):
        with pytest.raises(Exception):
            offsite.Bucket({**base, "BACKUP_S3_ENDPOINT": bad})
    with pytest.raises(offsite.OffsiteError):
        offsite.Bucket(base)                                                   # Amazon needs a real region


@responses.activate
def test_real_requests_are_signed_and_go_to_the_bucket(monkeypatch):
    s = {"BACKUP_S3_BUCKET": "my-bkt", "BACKUP_S3_REGION": "ap-south-1", "BACKUP_S3_ACCESS_KEY": "AKID", "BACKUP_S3_SECRET_KEY": "secret"}
    responses.add(responses.PUT, "https://my-bkt.s3.ap-south-1.amazonaws.com/adxlead-backups/x.enc", status=200)
    responses.add(responses.GET, "https://my-bkt.s3.ap-south-1.amazonaws.com/", status=200,
                  body='<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><IsTruncated>false</IsTruncated>'
                       '<Contents><Key>adxlead-backups/x.enc</Key></Contents></ListBucketResult>')
    b = offsite.Bucket(s)
    b.put("adxlead-backups/x.enc", b"data")
    assert b.list("adxlead-backups/") == ["adxlead-backups/x.enc"]
    auth = responses.calls[0].request.headers["Authorization"]
    assert auth.startswith("AWS4-HMAC-SHA256 Credential=AKID/") and "secret" not in auth
    responses.add(responses.PUT, "https://my-bkt.s3.ap-south-1.amazonaws.com/adxlead-backups/y.enc", status=403, body="denied")
    with pytest.raises(offsite.OffsiteError, match="403"):
        b.put("adxlead-backups/y.enc", b"data")


def test_backup_command_records_offsite_failure(tmp_path, monkeypatch):
    plat = tmp_path / "sales.db"
    make_db(plat, "x")
    monkeypatch.setenv("SALESAGENT_DB", str(plat))

    def boom(*a, **k):
        raise offsite.OffsiteError("Storage answered 403")
    monkeypatch.setattr(offsite, "upload", boom)
    assert cli.main(["backup"]) == 1
    val = sqlite3.connect(plat).execute("SELECT value FROM settings WHERE key='last_run:offsite'").fetchone()[0]
    assert "failed" in val and "403" in val


def test_local_folder_copy_on_this_server(tmp_path, monkeypatch):
    for n in offsite.NAMES:
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("BACKUP_LOCAL_DIR", str(tmp_path / "vault"))
    plat = tmp_path / "sales.db"
    make_db(plat, "Owner Secret Co")
    copies = []
    dest = db.backup(str(plat), copies=copies)
    assert offsite.configured(offsite.settings(plat))
    assert offsite.upload(plat, dest, copies) == 1
    f = tmp_path / "vault" / "adxlead-backups"
    blob = next(f.rglob("platform.db.gz.enc")).read_bytes()
    assert b"Owner Secret" not in blob
    assert (next(f.rglob("platform.db.gz.enc")).stat().st_mode & 0o777) == 0o600
    day = next(f.iterdir()).name
    out = offsite.restore(plat, day, tmp_path / "restore")
    assert sqlite3.connect(out[0]).execute("SELECT company FROM leads").fetchone()[0] == "Owner Secret Co"


def test_local_folder_rejects_relative_and_bad_keys(tmp_path):
    assert not offsite.configured({"BACKUP_LOCAL_DIR": "backups/here"})
    lf = offsite.LocalFolder(tmp_path / "v")
    with pytest.raises(offsite.OffsiteError):
        lf.put("../escape", b"x")
