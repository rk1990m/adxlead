"""Admin > Business database: a list of businesses straight into the master (no campaign, no leads), then a website
scan that fills in emails. Owner only; the file goes through the vault."""
import io

from salesagent import auditor, db, master, master_import as mi, net
from salesagent.web import app as webapp
from test_api import Api, client  # noqa: F401  (fixture)
from test_isolation import sign_in_as

CSV = ("title,website,phone,address,category,emails\n"
       "Smile Clinic,https://www.smile.example/home,+971 4 123 4567,1 Sheikh Rd,Dentist,hello@smile.example\n"
       "No Site Dental,,04 555 0000,,Dentist,\n"
       "Insta Only,https://instagram.com/instaonly,,,,\n"
       "Evil,javascript:alert(1),,,,not-an-email\n"
       ",,,,,\n")


def test_rows_become_master_companies_and_no_leads(conn):
    out = mi.import_rows(conn, mi.parse(CSV), "Dentist", "Dubai", "maps.csv")
    assert out == {"rows": 5, "added": 4, "known": 0, "skipped": 1, "with_website": 1}
    smile = conn.execute("SELECT * FROM master_companies WHERE domain='smile.example'").fetchone()
    assert smile["phone"] == "+971 4 123 4567" and smile["city"] == "Dubai" and smile["category"] == "Dentist"
    assert [r["email"] for r in conn.execute("SELECT email FROM master_emails")] == ["hello@smile.example"]
    assert not conn.execute("SELECT 1 FROM master_companies WHERE website LIKE 'javascript:%' OR website LIKE '%instagram%'").fetchone()
    assert conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == 0            # nobody becomes a lead, nobody is emailed
    assert conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
    again = mi.import_rows(conn, mi.parse(CSV), "Dentist", "Dubai", "maps.csv")      # the same list again adds nothing
    assert again["added"] == 0 and again["known"] == 4
    assert conn.execute("SELECT COUNT(*) FROM master_companies").fetchone()[0] == 4


def test_keyword_and_place_make_it_count_as_that_maps_search(conn):
    mi.import_rows(conn, mi.parse(CSV), "dentist", "Dubai", "a.csv")
    assert master.recently_searched(conn, "maps", "Dentist", "dubai")
    assert len(master.companies_for(conn, "dentist", "Dubai")) == 4
    mi.import_rows(conn, mi.parse("name,website\nLaw One,lawone.example\n"), "", "", "b.csv")   # no keyword: just stored
    assert conn.execute("SELECT COUNT(*) FROM master_searches").fetchone()[0] == 1


def test_bounced_and_erased_addresses_do_not_come_back(conn):
    master.email_event(conn, "dead@acme.example", "bounced")
    master.erase(conn, "gone@acme.example")
    mi.import_rows(conn, mi.parse("name,website,email\nAcme,acme.example,dead@acme.example\nAcme 2,acme2.example,gone@acme.example\n"))
    assert master.email_status(conn, "dead@acme.example") == "invalid"
    assert not conn.execute("SELECT 1 FROM master_emails WHERE email='gone@acme.example'").fetchone()


def test_scan_fills_in_emails_and_waits_before_retrying_a_failed_site(conn, monkeypatch):
    mi.import_rows(conn, mi.parse("name,website\nSmile,smile.example\nDown,down.example\nInside,inside.example\nNo Site,\n"))
    calls = []

    def fetch(url, *a, **k):
        calls.append(url)
        if "inside" in url:
            raise net.BlockedURL("internal")
        if "down" in url:
            return [{"code": "unreachable", "text": "x"}], {"error": "timeout"}, []
        return [{"code": "slow", "text": "Slow"}], {"title": "Smile", "socials": {"linkedin": "https://linkedin.com/company/smile"},
                                                    "phones": ["+971 4 111 2222"]}, ["info@smile.example", "x@other.example"]
    monkeypatch.setattr(auditor, "fetch_site", fetch)
    assert mi.stats(conn)["waiting"] == 3
    out = mi.scan(conn, 50, sleep=lambda s: None)
    assert out == {"scanned": 1, "emails": 1, "failed": 2, "waiting": 0}
    cid = conn.execute("SELECT id FROM master_companies WHERE domain='smile.example'").fetchone()[0]
    assert master.cached_audit(conn, cid)["facts"]["title"] == "Smile"
    assert [r["email"] for r in conn.execute("SELECT email FROM master_emails")] == ["info@smile.example"]
    assert conn.execute("SELECT phone FROM master_companies WHERE id=?", (cid,)).fetchone()[0] == "+971 4 111 2222"
    assert mi.scan(conn, 50, sleep=lambda s: None)["scanned"] == 0 and len(calls) == 3      # nothing fetched twice
    conn.execute("UPDATE master_scan_tries SET tried_at='2020-01-01T00:00:00+00:00'")       # a week later: failed ones again
    assert mi.stats(conn)["waiting"] == 2
    s = mi.stats(conn)
    assert s["companies"] == 4 and s["with_website"] == 3 and s["scanned"] == 1 and s["with_email"] == 1


def test_scan_is_capped_per_run(conn, monkeypatch):
    monkeypatch.setattr(mi, "SCAN_MAX", 2)
    mi.import_rows(conn, mi.parse("name,website\n" + "".join(f"Co{i},co{i}.example\n" for i in range(5))))
    monkeypatch.setattr(auditor, "fetch_site", lambda url, *a, **k: ([], {"title": "t"}, []))
    assert mi.scan(conn, 999, sleep=lambda s: None) == {"scanned": 2, "emails": 0, "failed": 0, "waiting": 3}


def test_admin_routes_import_through_the_vault_and_start_a_scan(client, monkeypatch):  # noqa: F811
    owner = Api(client)
    h = owner.h()
    up = lambda data, name="maps.csv", **form: client.post(  # noqa: E731
        "/api/v1/admin/master/import", data={"file": (io.BytesIO(data), name), **form}, headers=h, content_type="multipart/form-data")
    assert client.post("/api/v1/admin/master/import", data={}, headers=h, content_type="multipart/form-data").status_code == 400
    assert up(b"MZ\x90\x00binary", "list.csv").status_code == 400                       # not a CSV: refused by the vault
    assert up(CSV.encode(), "list.xlsx").status_code == 400
    assert up(b"name,website\n").status_code == 400                                       # no rows
    ok = up(CSV.encode(), keyword="dentist", location="Dubai")
    assert ok.status_code == 200 and ok.get_json()["added"] == 4
    pc = webapp.platform_conn()
    assert pc.execute("SELECT purpose, status FROM vault_files ORDER BY id DESC").fetchone()[:] == ("master_csv", "clean")
    assert pc.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == 0
    got = owner.get("/admin/master").get_json()
    assert got["companies"] == 4 and got["waiting"] == 1 and got["imports"][0]["keyword"] == "dentist"
    monkeypatch.setattr(auditor, "fetch_site", lambda url, *a, **k: ([], {"title": "t"}, ["hello@smile.example"]))
    monkeypatch.setattr(mi, "SCAN_PAUSE", 0)
    assert owner.post("/admin/master/scan", {"count": "x"}).status_code == 400
    assert owner.post("/admin/master/scan", {"count": 5}).status_code == 202
    import time
    for _ in range(50):
        if owner.get("/admin/master").get_json()["waiting"] == 0:
            break
        time.sleep(0.1)
    assert owner.get("/admin/master").get_json()["scanned"] == 1
    for _ in range(50):                                                                   # the job has ended
        r = owner.post("/admin/master/scan", {"count": 5})
        if r.status_code == 400:
            break
        time.sleep(0.1)
    assert r.get_json()["error"] == "nothing"


def test_customers_cannot_reach_the_business_database(client):  # noqa: F811
    Api(client)
    pc = webapp.platform_conn()
    pc.execute("INSERT INTO accounts (id, name, plan, created_at, status) VALUES (2, 'Customer', 'starter', ?, 'active')", (db.now(),))
    pc.commit()
    h = sign_in_as(client, 2)
    assert client.get("/api/v1/admin/master").status_code == 403
    assert client.post("/api/v1/admin/master/scan", json={"count": 5}, headers=h).status_code == 403
    r = client.post("/api/v1/admin/master/import", data={"file": (io.BytesIO(CSV.encode()), "a.csv")}, headers=h,
                    content_type="multipart/form-data")
    assert r.status_code == 403 and pc.execute("SELECT COUNT(*) FROM master_companies").fetchone()[0] == 0
