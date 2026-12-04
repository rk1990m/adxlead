"""The built Next.js app is served from Flask; API, public pages and /classic keep working."""
import pytest

from salesagent.web import app as webapp


@pytest.fixture
def site(tmp_path, monkeypatch):
    (tmp_path / "_next/static/chunks").mkdir(parents=True)
    (tmp_path / "leads").mkdir()
    (tmp_path / "index.html").write_text("<p>overview</p>")
    (tmp_path / "leads.html").write_text("<p>leads</p>")
    (tmp_path / "leads/view.html").write_text("<p>lead view</p>")
    (tmp_path / "404.html").write_text("<p>missing</p>")
    (tmp_path / "_next/static/chunks/app.js").write_text("console.log(1)")
    (tmp_path.parent / "secret.txt").write_text("nope")
    monkeypatch.setattr(webapp, "FRONTEND_DIR", tmp_path)
    return webapp.app.test_client()


def test_pages_and_assets(site):
    assert b"overview" in site.get("/").data
    assert b"leads" in site.get("/leads").data
    assert b"lead view" in site.get("/leads/view?id=3").data
    r = site.get("/_next/static/chunks/app.js")
    assert r.status_code == 200 and "immutable" in r.headers["Cache-Control"]
    assert site.get("/leads").headers["Cache-Control"] == "no-cache"


def test_unknown_page_is_404_page(site):
    r = site.get("/no-such-page")
    assert r.status_code == 404 and b"missing" in r.data


def test_no_path_traversal(site):
    for p in ("/../secret.txt", "/%2e%2e/secret.txt", "/leads/../../secret.txt"):
        r = site.get(p)
        assert b"nope" not in r.data


def test_api_and_public_routes_not_shadowed(site):
    assert site.get("/api/v1/auth/me").json["authenticated"] is False
    assert site.get("/api/v1/leads").status_code == 401
    assert site.get("/api/v1/does-not-exist").status_code == 404
    assert site.get("/api/v1/does-not-exist").is_json
    assert site.get("/audit/badtoken").status_code == 404
    assert site.get("/classic/").status_code == 302   # classic dashboard asks for login


def test_falls_back_to_classic_when_not_built(tmp_path, monkeypatch):
    monkeypatch.setattr(webapp, "FRONTEND_DIR", tmp_path / "missing")
    r = webapp.app.test_client().get("/")
    assert r.status_code == 302 and r.headers["Location"].endswith("/classic/")
