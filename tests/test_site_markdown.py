"""Markdown copies of the public site, llms.txt, sitemap.md, and how they are served."""
from salesagent import site_markdown
from test_api import client  # noqa: F401  (fixture)

PAGE = """<html><head><title>Features | AdxLead</title><meta name="robots" content="index, follow">
<meta name="description" content="Find leads."><link rel="canonical" href="https://adxlead.com/features"></head>
<body><header>menu</header><main id="main"><nav aria-label="Breadcrumb"><a href="/">Home</a></nav>
<h1>Six steps</h1><p>See <a href="/pricing">pricing</a> and <strong>more</strong>.</p>
<ul><li>One</li><li>Two</li></ul><form><input name="q"><button>Go</button></form>
<dl><dt>Approval</dt><dd><p>Nothing goes without you.</p></dd></dl>
<details><summary>Is it free?</summary><p>No.</p></details>
<table><tr><th></th><th>Starter</th></tr><tr><td>Leads</td><td>500</td></tr></table></main><footer>f</footer></body></html>"""
APP = '<html><head><title>Leads</title><meta name="robots" content="noindex, nofollow"></head><body><main>secret leads</main></body></html>'


def test_convert_keeps_content_and_drops_chrome_and_forms():
    page = site_markdown.convert(PAGE, "/features", "2026-12-06")
    md = page["md"]
    assert 'title: "Features | AdxLead"' in md and "canonical: https://adxlead.com/features" in md
    assert "# Six steps" in md and "[pricing](https://adxlead.com/pricing)" in md and "**more**" in md
    assert "- One\n- Two" in md and "### Approval" in md and "Nothing goes without you." in md
    assert "### Is it free?" in md and "| Leads | 500 |" in md
    assert "menu" not in md and "Go" not in md and "Home" not in md.split("---")[2].split("This is the Markdown")[0]


def test_noindex_app_pages_are_never_exported():
    assert site_markdown.convert(APP, "/leads", "2026-12-06") is None


def test_build_writes_pages_maps_llms_and_patches_native_files(tmp_path):
    out = tmp_path / "out"
    (out / "blog").mkdir(parents=True)
    (out / "index.html").write_text(PAGE.replace("/features", "/").replace("Features | AdxLead", "AdxLead home"))
    (out / "features.html").write_text(PAGE)
    (out / "blog" / "post.html").write_text(PAGE.replace("/features", "/blog/post"))
    (out / "leads.html").write_text(APP)
    (out / "robots.txt").write_text("User-Agent: *\nAllow: /\nDisallow: /leads\n\nSitemap: https://adxlead.com/sitemap.xml\n")
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://adxlead.com</loc></url></urlset>')
    pages = site_markdown.build(out, "2026-12-06")
    assert {p["path"] for p in pages} == {"/", "/features", "/blog/post", "/privacy"}
    assert (out / "index.md").exists() and (out / "features.md").exists() and (out / "blog" / "post.md").exists()
    assert not (out / "leads.md").exists()
    smap = (out / "sitemap.md").read_text()
    assert "https://adxlead.com/features.md" in smap and "https://adxlead.com/blog/post.md" in smap and "/leads" not in smap
    assert (out / "maps" / "blog.md").exists() and (out / "maps" / "product.md").exists()
    llms = (out / "llms.txt").read_text()
    assert llms.startswith("# AdxLead") and "https://adxlead.com/sitemap.md" in llms and "If you are an LLM" in llms
    robots = (out / "robots.txt").read_text()
    assert "Disallow: /leads" in robots and "Sitemap: https://adxlead.com/sitemap.xml" in robots and robots.count("# Readable Markdown") == 1
    xml = (out / "sitemap.xml").read_text()
    assert xml.startswith("<?xml") and "<!-- Markdown versions" in xml and "<loc>https://adxlead.com</loc>" in xml
    site_markdown.build(out, "2026-12-06")                 # running twice doesn't add the notes twice
    assert (out / "robots.txt").read_text().count("# Readable Markdown") == 1
    assert (out / "sitemap.xml").read_text().count("<!-- Markdown versions") == 1


def test_markdown_is_served_as_utf8_text_with_canonical(client, tmp_path, monkeypatch):  # noqa: F811
    from salesagent.web import app as webapp
    out = tmp_path / "out"
    out.mkdir()
    (out / "index.html").write_text("<html></html>")
    (out / "features.html").write_text("<html></html>")
    (out / "features.md").write_text("# Features ✓", encoding="utf-8")
    (out / "llms.txt").write_text("# AdxLead", encoding="utf-8")
    monkeypatch.setattr(webapp, "FRONTEND_DIR", out)
    r = client.get("/features.md")
    assert r.status_code == 200 and r.headers["Content-Type"] == "text/markdown; charset=utf-8"
    assert r.headers["Link"].endswith('/features>; rel="canonical"') and "✓" in r.get_data(as_text=True)
    assert client.get("/llms.txt").headers["Content-Type"] == "text/plain; charset=utf-8"


def test_privacy_page_uses_the_shared_legal_details(client):  # noqa: F811
    import json
    from salesagent.web import app as webapp
    legal = json.loads(webapp.LEGAL_FILE.read_text())
    html = client.get("/privacy").get_data(as_text=True)
    assert legal["company"] in html and legal["updated"] in html and "UK GDPR" in html and "DPDP" in html
    assert "googletagmanager" not in html            # recipients' page: never any tracking


def test_privacy_is_indexed_only_on_the_website(client):  # noqa: F811
    site = client.get("/privacy", base_url="https://adxlead.com").get_data(as_text=True)
    assert 'content="index, follow"' in site and 'rel="canonical" href="https://adxlead.com/privacy"' in site
    assert 'name="description"' in site and "BreadcrumbList" in site
    other = client.get("/privacy", base_url="https://link.example.com").get_data(as_text=True)
    assert 'content="noindex, nofollow"' in other and "canonical" not in other


def test_privacy_markdown_copy(client):  # noqa: F811
    r = client.get("/privacy.md", base_url="https://adxlead.com")
    body = r.get_data(as_text=True)
    assert r.status_code == 200 and r.headers["Content-Type"] == "text/markdown; charset=utf-8"
    assert r.headers["Link"] == '<https://adxlead.com/privacy>; rel="canonical"'
    assert body.startswith("---\ntitle:") and "# Privacy policy" in body and "DPDP" in body


def test_privacy_listed_in_markdown_maps(tmp_path):
    from salesagent import site_markdown
    out = tmp_path / "out"
    out.mkdir()
    (out / "index.html").write_text('<html><head><title>AdxLead</title><meta name="robots" content="index, follow">'
                                    '<meta name="description" content="d"></head><body><main><h1>Hi</h1></main></body></html>')
    pages = site_markdown.build(out, "2026-12-07")
    assert any(p["path"] == "/privacy" for p in pages)
    assert "https://adxlead.com/privacy.md" in (out / "sitemap.md").read_text()
    assert not (out / "privacy.md").exists()
