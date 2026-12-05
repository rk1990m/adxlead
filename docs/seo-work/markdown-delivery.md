# Public Markdown, llms.txt and sitemap.md

Status: implemented locally (validated by tests and a local server); not yet delivered live. Owner: technical + sitemap lanes.
Maintenance owner: the deploy script (regenerated on every `deploy/update.sh` run). Date: 2026-12-06.

## What exists
- `salesagent/site_markdown.py` runs after each build on `frontend/out`. Every page whose meta robots is "index" gets a `.md`
  next to its `.html` (home = `/index.md`), converted from the same built HTML, so content parity holds by construction.
  Forms, buttons, navigation, scripts and breadcrumbs are dropped; headings, text, lists, tables, FAQs and links are kept.
- `/sitemap.md`: all 33 pages by topic, each with its Markdown URL, description and canonical page.
- Topic maps `/maps/{product,who-its-for,free-tools,guides,blog,company}.md`.
- `/llms.txt`: summary, the two reader navigation sentences, links to the maps and key pages.
- robots.txt and sitemap.xml keep every native record; one `#` comment / one XML comment points to llms.txt and sitemap.md.
  The script is idempotent (notes are added once).
- Served by Flask as `text/markdown; charset=utf-8` (llms.txt `text/plain; charset=utf-8`), `Cache-Control: no-cache`, with a
  `Link: <html page>; rel="canonical"` header so search engines treat the HTML page as the original.
- Private manifest with SHA-256 of every Markdown file: `frontend/site-markdown-manifest.json` (git-ignored, beside `out/`).

## Inventory and dispositions
33 indexable pages exported (8 product/company core, 5 solutions, 5 tools, 7 help, 4 blog, 4 legal). Excluded: all app pages
(noindex), `/login`, 404 pages, `/privacy` (Flask page, not part of the static build; linked, not mirrored), report, proposal,
unsubscribe and payment pages (private, per lead).

## Acceptance (local)
- `tests/test_site_markdown.py`: conversion, noindex exclusion, maps, llms.txt, robots/sitemap invariance and idempotence, MIME and
  canonical header. Full suite 238 passed.
- Link check: every adxlead.com link in the Markdown resolves to a built file, except `/privacy` (served by Flask, exists).
- Live verification (MIME on the real host, no SPA fallback, CDN) is pending deploy; it is not claimed here.

These files are a publisher convention. They don't grant crawl permission and don't show that any AI engine reads or cites them.
