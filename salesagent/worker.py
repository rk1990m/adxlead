"""Background worker: long jobs (Find leads) run in their own process, so the dashboard stays quick.

The API puts a job in the platform table `job_queue` when a worker is alive (`alive`: it writes the setting
`worker_seen` at least every HEARTBEAT seconds); without a worker it falls back to a thread inside the dashboard,
as before. `python -m salesagent worker` (systemd `salesagent-worker.service`) claims one queued job at a time,
runs it as the account that asked (that account's own database and settings) and writes progress, result or the
error back to the row, which the app's job panel reads. Only job types in JOBS can run; the payload is data.
"""
import json
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from . import campaigns, db, settings_store
from .config import load_config

log = logging.getLogger(__name__)

HEARTBEAT = 20          # seconds between "I'm alive" writes
ALIVE_FOR = 90          # the API trusts a worker seen this recently
STUCK_AFTER = timedelta(hours=3)
KEEP_DAYS = 2


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- job types (the only code a queued job can run)
def _campaign_find(conn, cfg, payload, progress):
    from . import auditor, hunter, qualifier
    cid, count = int(payload["campaign_id"]), int(payload["count"])
    if campaigns.get(conn, cid) is None:
        raise ValueError("That campaign no longer exists.")
    progress("Searching for leads...")
    found = hunter.run(conn, cfg, campaign_id=cid, target=count, progress=progress)
    progress(f"Found {found} new leads. Checking their websites and emails...")
    audited = auditor.run(conn, cfg, limit=found + 50)
    progress("Picking the ones that fit...")
    ready = qualifier.run(conn, cfg, limit=found + 50)
    db.set_setting(conn, "last_run:find", db.now())
    return {"new_leads": found, "audited": audited, "ready": ready, "asked": count}


def _find_all(conn, cfg, payload, progress):
    from . import cli
    progress("Finding, auditing and qualifying leads...")
    return cli.find_and_prepare(conn, cfg)


def _master_scan(conn, cfg, payload, progress):
    from . import master_import
    progress("Looking at websites...")
    return master_import.scan(conn, int(payload.get("count") or master_import.SCAN_MAX), progress,
                              ids=payload.get("ids"), force=bool(payload.get("force")))


JOBS = {"campaign_find": _campaign_find, "find_all": _find_all, "master_scan": _master_scan}


# ---------------------------------------------------------------- used by the dashboard
def alive(pc, now=None):
    seen = db.get_setting(pc, "worker_seen")
    try:
        t = datetime.fromisoformat(seen)
    except (TypeError, ValueError):
        return False
    return ((now or _now()) - t).total_seconds() < ALIVE_FOR


def _out(row):
    """Same shape as the dashboard's in-memory jobs."""
    status = {"queued": "running", "running": "running"}.get(row["status"], row["status"])
    try:
        result = json.loads(row["result"]) if row["result"] else None
    except ValueError:
        result = None
    return {"id": row["id"], "kind": row["kind"], "label": row["label"], "status": status,
            "progress": row["progress"] or ("Waiting to start..." if row["status"] == "queued" else ""),
            "account": row["account_id"], "started_at": row["started_at"] or row["created_at"],
            "finished_at": row["finished_at"], "result": result, "error": row["error"]}


def busy(pc, account_id, kind):
    return pc.execute("SELECT 1 FROM job_queue WHERE account_id=? AND kind=? AND status IN ('queued','running')",
                      (account_id, kind)).fetchone() is not None


def enqueue(pc, account_id, kind, job_type, label, payload):
    """Queue a job for the worker. None when one of the same kind is already waiting or running for this account."""
    if job_type not in JOBS:
        raise ValueError(f"unknown job type {job_type}")
    if busy(pc, account_id, kind):
        return None
    jid = "q" + uuid.uuid4().hex[:10]
    pc.execute("INSERT INTO job_queue (id, account_id, kind, job_type, label, payload, created_at) VALUES (?,?,?,?,?,?,?)",
               (jid, int(account_id), kind, job_type, (label or "")[:200], json.dumps(payload), _iso(_now())))
    pc.commit()
    return _out(pc.execute("SELECT * FROM job_queue WHERE id=?", (jid,)).fetchone())


def jobs_for(pc, account_id, limit=30):
    return [_out(r) for r in pc.execute("SELECT * FROM job_queue WHERE account_id=? ORDER BY created_at DESC LIMIT ?",
                                        (int(account_id), limit)).fetchall()]


def get(pc, jid, account_id):
    row = pc.execute("SELECT * FROM job_queue WHERE id=? AND account_id=?", (jid, int(account_id))).fetchone()
    return _out(row) if row else None


# ---------------------------------------------------------------- the worker process
def _claim(pc):
    pc.execute("BEGIN IMMEDIATE")
    try:
        row = pc.execute("SELECT * FROM job_queue WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
        if row:
            pc.execute("UPDATE job_queue SET status='running', started_at=? WHERE id=? AND status='queued'", (_iso(_now()), row["id"]))
        pc.execute("COMMIT")
    except Exception:
        pc.execute("ROLLBACK")
        raise
    return row


def _housekeeping(pc, now=None):
    n = now or _now()
    pc.execute("UPDATE job_queue SET status='failed', error='The worker stopped while running this job.', finished_at=? "
               "WHERE status='running' AND started_at<?", (_iso(n), _iso(n - STUCK_AFTER)))
    pc.execute("DELETE FROM job_queue WHERE status IN ('done','failed') AND finished_at<?", (_iso(n - timedelta(days=KEEP_DAYS)),))
    pc.commit()


def run_job(pc, owner_cfg, row, config_loader=load_config):
    """Run one claimed job as its account. Writes the outcome to the row; never raises."""
    from .config import account_env
    last = {"t": 0.0}

    def progress(text):
        if time.monotonic() - last["t"] < 2:           # don't write to the database on every line
            return
        last["t"] = time.monotonic()
        pc.execute("UPDATE job_queue SET progress=? WHERE id=?", (str(text)[:200], row["id"]))
        pc.commit()

    try:
        fn = JOBS[row["job_type"]]
        payload = json.loads(row["payload"] or "{}")
        acct = int(row["account_id"])
        if acct == 1:
            result = fn(pc, owner_cfg, payload, progress)
        else:
            status = pc.execute("SELECT status FROM accounts WHERE id=?", (acct,)).fetchone()
            if not status or status["status"] not in ("active",):
                raise ValueError("This account isn't active.")
            tc = db.connect_tenant(acct, db.platform_file(pc))
            try:
                with account_env(settings_store.account_values(tc)):
                    tcfg = settings_store.config_for(tc, config_loader)
                    campaigns.ensure_default(tc, tcfg)
                    result = fn(tc, tcfg, payload, progress)
            finally:
                tc.close()
        pc.execute("UPDATE job_queue SET status='done', result=?, progress='', finished_at=? WHERE id=?",
                   (json.dumps(result, default=str)[:20000], _iso(_now()), row["id"]))
    except Exception as exc:
        log.exception("job %s failed", row["id"])
        pc.execute("UPDATE job_queue SET status='failed', error=?, finished_at=? WHERE id=?",
                   (str(exc)[:300], _iso(_now()), row["id"]))
    pc.commit()


def _heartbeat():
    conn = db.connect()
    while True:
        try:
            db.set_setting(conn, "worker_seen", _iso(_now()))
        except Exception as exc:
            log.warning("worker heartbeat failed: %s", exc)
        time.sleep(HEARTBEAT)


def run_forever(config_path=None, sleep=time.sleep, once=False):
    pc = db.connect()
    settings_store.apply_env(pc)
    owner_cfg = settings_store.apply_config(pc, load_config(config_path))
    campaigns.ensure_default(pc, owner_cfg)
    loader = (lambda: load_config(config_path))
    if not once:
        threading.Thread(target=_heartbeat, daemon=True).start()   # keeps beating while a long job runs
    db.set_setting(pc, "worker_seen", _iso(_now()))
    log.info("worker started")
    while True:
        _housekeeping(pc)
        row = _claim(pc)
        if row:
            owner_cfg = settings_store.apply_config(pc, load_config(config_path))   # settings may have changed
            run_job(pc, owner_cfg, row, loader)
            continue
        if once:
            return
        sleep(3)
