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
    assert out == {"rows": 5, "added": 4, "known": 0, "skipped": 1, "with_website": 1, "import_id": 1}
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
    assert out == {"scanned": 1, "emails": 1, "failed": 2, "details": 0, "waiting": 0}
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
    assert mi.scan(conn, 999, sleep=lambda s: None) == {"scanned": 2, "emails": 0, "failed": 0, "details": 0, "waiting": 3}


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
    assert client.get("/api/v1/admin/master/companies").status_code == 403
    assert client.get("/api/v1/admin/master/companies.csv").status_code == 403


LD = """<html><head><script type="application/ld+json">{"@context": "https://schema.org", "@graph": [
  {"@type": "WebSite", "name": "Smile"},
  {"@type": ["Dentist", "LocalBusiness"], "name": "Smile Clinic", "telephone": "+91 98765 43210",
   "email": "mailto:Hello@smile.example",
   "address": {"@type": "PostalAddress", "addressLocality": "Pune", "addressCountry": {"@type": "Country", "name": "India"}},
   "founder": {"@type": "Person", "name": "Priya Shah", "jobTitle": "Lead Dentist"}}]}</script>
<script type="application/ld+json">{not json</script></head><body></body></html>"""


def test_business_details_read_from_the_sites_own_json_ld():
    from bs4 import BeautifulSoup
    got = auditor.business_details(BeautifulSoup(LD, "html.parser"))
    assert got == {"type": "Dentist", "city": "Pune", "country": "India", "phone": "+91 98765 43210",
                   "email": "hello@smile.example", "contact_name": "Priya Shah", "contact_role": "Lead Dentist"}
    plain = auditor.business_details(BeautifulSoup('<script type="application/ld+json">{"@type": "Organization", '
                                                   '"name": "A", "employee": {"@type": "Person", "name": "Solo"}}</script>', "html.parser"))
    assert plain == {}                                 # generic type, one-word name: nothing guessed
    assert auditor.business_details(BeautifulSoup("<p>no data</p>", "html.parser")) == {}


def test_scan_fills_empty_fields_from_the_site_and_never_overwrites(conn, monkeypatch):
    mi.import_rows(conn, mi.parse("name,website,city\nSmile,smile.example,Mumbai\n"))
    biz = {"type": "Dentist", "city": "Pune", "country": "India", "phone": "+91 98765 43210",
           "email": "hello@smile.example", "contact_name": "Priya Shah", "contact_role": "Lead Dentist"}
    monkeypatch.setattr(auditor, "fetch_site", lambda url, *a, **k: ([], {"title": "t", "business": biz}, []))
    monkeypatch.setattr(auditor, "has_mx", lambda d: True)
    out = mi.scan(conn, 10, sleep=lambda s: None)
    assert out["scanned"] == 1 and out["details"] == 1 and out["emails"] == 1
    row = conn.execute("SELECT * FROM master_companies").fetchone()
    assert row["city"] == "Mumbai"                     # the admin's own value stays
    assert (row["country"], row["category"], row["phone"]) == ("India", "Dentist", "+91 98765 43210")
    assert (row["contact_name"], row["contact_role"]) == ("Priya Shah", "Lead Dentist")
    assert [r["email"] for r in conn.execute("SELECT email FROM master_emails")] == ["hello@smile.example"]


def test_contact_person_from_the_csv_and_erase_forgets_it(conn):
    mi.import_rows(conn, mi.parse("name,website,email,contact person,designation\n"
                                  "Smile,smile.example,hi@smile.example,Priya Shah,Owner\n"))
    row = conn.execute("SELECT contact_name, contact_role FROM master_companies").fetchone()
    assert tuple(row) == ("Priya Shah", "Owner")
    master.erase(conn, "hi@smile.example")
    assert tuple(conn.execute("SELECT contact_name, contact_role FROM master_companies").fetchone()) == (None, None)


def test_list_search_filters_and_owner_lead_contact(conn):
    mi.import_rows(conn, mi.parse("name,website,email,phone\nSmile,smile.example,hi@smile.example,\n"
                                  "Bare,bare.example,,\nNo Site,,,0412345678\n"), "dentist", "Pune")
    db.add_lead(conn, company="Bare", website="https://bare.example", domain="bare.example", contact_name="Ravi Kumar",
                contact_role="Owner", source="import")
    got = mi.list_companies(conn)
    assert got["total"] == 3 and [c["company"] for c in got["items"]] == ["No Site", "Bare", "Smile"]
    bare = got["items"][1]
    assert bare["contact_person"] == "Ravi Kumar" and bare["keywords"] == ["dentist"] and bare["city"] == "Pune"
    assert got["items"][2]["emails"] == ["hi@smile.example"]
    names = lambda **k: [c["company"] for c in mi.list_companies(conn, **k)["items"]]  # noqa: E731
    assert names(filt="website_only") == ["Bare"]
    assert names(filt="no_website") == ["No Site"]
    assert names(filt="with_email") == ["Smile"]
    assert names(filt="not_scanned") == ["Bare", "Smile"]
    assert names(q="hi@smile") == ["Smile"] and names(q="DENTIST") == ["No Site", "Bare", "Smile"]
    assert names(filt="nonsense") == ["No Site", "Bare", "Smile"]            # an unknown filter shows everything
    page2 = mi.list_companies(conn, page=2, per_page=2)
    assert page2["total"] == 3 and [c["company"] for c in page2["items"]] == ["Smile"]


def test_admin_list_and_csv_download(client):  # noqa: F811
    owner = Api(client)
    pc = webapp.platform_conn()
    mi.import_rows(pc, mi.parse("name,website,email\n=HYPERLINK(1),evil.example,\nSmile,smile.example,hi@smile.example\n"))
    got = owner.get("/admin/master/companies?filter=with_email").get_json()
    assert got["total"] == 1 and got["items"][0]["company"] == "Smile"
    r = client.get("/api/v1/admin/master/companies.csv")
    assert r.status_code == 200 and r.mimetype == "text/csv"
    text = r.get_data(as_text=True)
    assert text.splitlines()[0].startswith("company,type,city,country,keywords,emails,phone,website,contact_person")
    assert "'=HYPERLINK(1)" in text                   # a spreadsheet never runs a name as a formula


def test_fetch_website_data_for_one_list_or_picked_businesses(conn, monkeypatch):
    seen = []
    monkeypatch.setattr(auditor, "fetch_site", lambda url, *a, **k: (seen.append(url), ([], {"title": "t"}, []))[1])
    out = mi.import_rows(conn, mi.parse(CSV), fname="a.csv")
    ids = mi.import_ids(conn, out["import_id"])
    assert out["with_website"] == 1 and len(ids) == 1                    # only Smile Clinic has its own website
    assert mi.stats(conn)["imports"][0]["with_website"] == 1 and "company_ids" not in mi.stats(conn)["imports"][0]
    assert mi.scan(conn, ids=ids, sleep=lambda s: None)["scanned"] == 1
    assert mi.to_scan(conn, ids) == []                                   # the list again: scanned today, kept
    assert len(mi.to_scan(conn, ids, force=True)) == 1                   # picked by hand: fetched again
    no_site = conn.execute("SELECT id FROM master_companies WHERE website IS NULL").fetchone()[0]
    assert mi.to_scan(conn, [no_site], force=True) == []
    assert mi.scan(conn, ids=ids + [no_site], force=True, sleep=lambda s: None)["scanned"] == 1
    assert seen == ["https://www.smile.example/home"] * 2


def test_admin_fetch_route_for_a_list_and_picked_rows(client, monkeypatch):  # noqa: F811
    owner = Api(client)
    r = client.post("/api/v1/admin/master/import", data={"file": (io.BytesIO(CSV.encode()), "a.csv")}, headers=owner.h(),
                    content_type="multipart/form-data")
    imp = r.get_json()["import_id"]
    monkeypatch.setattr(auditor, "fetch_site", lambda url, *a, **k: ([], {"title": "t"}, []))
    monkeypatch.setattr(mi, "SCAN_PAUSE", 0)
    import time

    def run(payload):
        for _ in range(50):
            res = owner.post("/admin/master/scan", payload)
            if res.status_code != 409:                                   # an earlier fetch is still running
                return res
            time.sleep(0.1)
        return res
    assert owner.post("/admin/master/scan", {"ids": ["x"]}).status_code == 400
    assert run({"import_id": imp}).status_code == 202
    for _ in range(50):
        if owner.get("/admin/master").get_json()["scanned"] == 1:
            break
        time.sleep(0.1)
    assert run({"import_id": imp}).get_json()["error"] == "nothing"     # already fetched today
    pc = webapp.platform_conn()
    site = pc.execute("SELECT id FROM master_companies WHERE website IS NOT NULL").fetchone()[0]
    no_site = pc.execute("SELECT id FROM master_companies WHERE website IS NULL").fetchone()[0]
    assert run({"ids": [no_site]}).get_json()["error"] == "nothing"
    assert run({"ids": [site]}).status_code == 202                       # picked rows are fetched again
    assert owner.post("/admin/master/scan", {"ids": list(range(mi.SCAN_MAX + 1))}).status_code == 400
