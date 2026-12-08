"""Background worker: Find leads goes to the worker's queue when it is alive, runs as the asking account,
and the app's job panel shows its progress. Without a worker the dashboard still runs the job itself."""
import json
from datetime import datetime, timedelta, timezone

from salesagent import auditor, campaigns, db, hunter, qualifier, worker
from test_api import Api, client  # noqa: F401  (fixture)


def _alive(pc):
    db.set_setting(pc, "worker_seen", datetime.now(timezone.utc).isoformat(timespec="seconds"))


def test_find_goes_to_the_worker_queue_and_runs_there(client, monkeypatch):  # noqa: F811
    from salesagent.web import app as webapp
    a = Api(client)
    pc, c = webapp.platform_conn(), webapp.conn()
    cid = campaigns.default_id(c)
    _alive(pc)
    asked = {}
    monkeypatch.setattr(hunter, "run", lambda conn, cfg, **kw: asked.update(kw) or 7)
    monkeypatch.setattr(auditor, "run", lambda conn, cfg, **kw: 5)
    monkeypatch.setattr(qualifier, "run", lambda conn, cfg, **kw: 3)
    r = a.post(f"/campaigns/{cid}/find", {"count": 20})
    assert r.status_code == 202
    job = r.get_json()["job"]
    assert job["id"].startswith("q") and job["status"] == "running" and job["progress"] == "Waiting to start..."
    assert a.post(f"/campaigns/{cid}/find", {"count": 20}).status_code == 409          # one search at a time
    assert not asked                                                                   # nothing ran in the dashboard
    row = worker._claim(pc)
    worker.run_job(pc, {}, row)
    got = a.get(f"/jobs/{job['id']}").get_json()
    assert got["status"] == "done" and got["result"]["new_leads"] == 7 and asked == {"campaign_id": cid, "target": 20,
                                                                                      "progress": asked["progress"]}
    assert any(j["id"] == job["id"] for j in a.get("/jobs").get_json()["items"])


def test_without_a_worker_the_dashboard_runs_it(client, monkeypatch):  # noqa: F811
    from salesagent.web import app as webapp
    a = Api(client)
    pc, c = webapp.platform_conn(), webapp.conn()
    db.set_setting(pc, "worker_seen", (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat())
    monkeypatch.setattr(hunter, "run", lambda conn, cfg, **kw: 0)
    monkeypatch.setattr(auditor, "run", lambda conn, cfg, **kw: 0)
    monkeypatch.setattr(qualifier, "run", lambda conn, cfg, **kw: 0)
    r = a.post(f"/campaigns/{campaigns.default_id(c)}/find", {"count": 5})
    assert r.status_code == 202 and not r.get_json()["job"]["id"].startswith("q")
    assert not pc.execute("SELECT 1 FROM job_queue").fetchone()
    import time
    for _ in range(100):                       # let the dashboard's thread finish while the stubs are in place
        if a.get(f"/jobs/{r.get_json()['job']['id']}").get_json()["status"] != "running":
            break
        time.sleep(0.05)


def test_failed_and_unknown_jobs(conn, cfg):
    jid = worker.enqueue(conn, 1, "hunt", "campaign_find", "Find", {"campaign_id": 99999, "count": 5})["id"]
    worker.run_job(conn, cfg, worker._claim(conn))
    row = conn.execute("SELECT * FROM job_queue WHERE id=?", (jid,)).fetchone()
    assert row["status"] == "failed" and "no longer exists" in row["error"]
    try:
        worker.enqueue(conn, 1, "hunt", "os.system", "x", {})
        assert False, "unknown job types must be refused"
    except ValueError:
        pass
    # a job left running by a crashed worker is marked failed later; old finished jobs are deleted
    conn.execute("INSERT INTO job_queue (id, account_id, kind, job_type, status, created_at, started_at) "
                 "VALUES ('qold', 1, 'hunt', 'find_all', 'running', '2000-01-01T00:00:00+00:00', '2000-01-01T00:00:00+00:00')")
    conn.commit()
    worker._housekeeping(conn)
    assert conn.execute("SELECT status FROM job_queue WHERE id='qold'").fetchone()[0] == "failed"
    worker._housekeeping(conn, now=datetime.now(timezone.utc) + timedelta(days=5))
    assert not conn.execute("SELECT 1 FROM job_queue").fetchone()


def test_alive_needs_a_recent_heartbeat(conn):
    assert not worker.alive(conn)
    _alive(conn)
    assert worker.alive(conn)
    assert not worker.alive(conn, now=datetime.now(timezone.utc) + timedelta(seconds=worker.ALIVE_FOR + 5))
    assert json.loads(json.dumps(worker.jobs_for(conn, 1))) == []
