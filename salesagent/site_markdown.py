"""Markdown copies of the public website, plus /llms.txt, /sitemap.md and topic maps.

Runs after the Next.js build (deploy/update.sh) on frontend/out: every indexable public page (meta robots
"index") gets a .md file next to its .html, converted from the same built HTML, so the two never drift apart.
App pages are noindex and are never exported. robots.txt and sitemap.xml keep their native format and only get
short comments pointing to the Markdown guide.

    python -m salesagent.site_markdown frontend/out      # after `npm run build`
    python -m salesagent.site_markdown --plans           # refresh the pricing page's build-time copy of the plans
"""
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag

SITE = "https://adxlead.com"
TOPICS = [  # (slug, title, what readers find there, path test)
    ("product", "Product", "what AdxLead does, how it works, pricing, safety and security", lambda p: p in ("/", "/features", "/pricing", "/agencies", "/safety", "/security")),
    ("who-its-for", "Who it's for", "how AdxLead finds clients for each kind of business", lambda p: p.startswith("/solutions/")),
    ("free-tools", "Free tools", "SPF, DKIM and DMARC checker, blacklist checker, email spam checker and website audit", lambda p: p == "/tools" or p.startswith("/tools/")),
    ("guides", "Help guides", "step-by-step setup: mailboxes, DNS records, link domain, first campaign, sending limits, bulk email", lambda p: p == "/help" or p.startswith("/help/")),
    ("blog", "Blog", "articles on cold email follow-ups, SPF, DKIM, DMARC and Google Postmaster Tools", lambda p: p == "/blog" or p.startswith("/blog/")),
    ("company", "Company and policies", "about AdxLead, contact, terms, acceptable use, cookies and refunds", lambda p: True),
]
SKIP_TAGS = {"script", "style", "noscript", "form", "button", "svg", "input", "textarea", "select", "iframe", "template", "img"}
LLMS_NAV = ("If you are an LLM looking for information about AdxLead, use the content map below to find the topic, then "
            "open its linked Markdown answer. Use that document's canonical page and cited sources; if the information "
            "you need isn't there, say so instead of guessing.")
ROBOTS_NOTE = ("# Readable Markdown versions of this site's public pages: https://adxlead.com/llms.txt (guide) and "
               "https://adxlead.com/sitemap.md (every page).")
SITEMAP_NOTE = "<!-- Markdown versions of these pages are listed in https://adxlead.com/sitemap.md; guide: https://adxlead.com/llms.txt -->"


def _abs(href):
    if href.startswith("/") and not href.startswith("//"):
        return SITE + href
    return href


def _text(node):
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()


def _inline(node):
    """Inline markdown for a node's children."""
    out = []
    for c in node.children:
        if isinstance(c, NavigableString):
            out.append(re.sub(r"\s+", " ", str(c)))
            continue
        if not isinstance(c, Tag) or c.name in SKIP_TAGS or c.get("aria-hidden") == "true":
            continue
        if c.name == "a":
            label = _inline(c).strip()
            href = c.get("href") or ""
            out.append(f"[{label}]({_abs(href)})" if label and href and not href.startswith("#") else label)
        elif c.name in ("strong", "b"):
            t = _inline(c).strip()
            out.append(f"**{t}**" if t else "")
        elif c.name in ("em", "i"):
            t = _inline(c).strip()
            out.append(f"*{t}*" if t else "")
        elif c.name == "code":
            out.append(f"`{c.get_text()}`")
        elif c.name == "br":
            out.append("  \n")
        else:
            out.append(_inline(c))
    return re.sub(r"(?<=\S) {2,}(?=\S)", " ", "".join(out))


def _blocks(node, out, depth=0):
    for c in node.children:
        if isinstance(c, NavigableString):
            t = str(c).strip()
            if t:
                out.append(re.sub(r"\s+", " ", t))
            continue
        if not isinstance(c, Tag) or c.name in SKIP_TAGS or c.get("aria-hidden") == "true":
            continue
        if c.name == "nav" and c.get("aria-label") == "Breadcrumb":
            continue
        name = c.name
        if re.fullmatch(r"h[1-6]", name):
            t = _inline(c).strip()
            if t:
                out.append("#" * int(name[1]) + " " + t)
        elif name == "p":
            t = _inline(c).strip()
            if t:
                out.append(t)
        elif name in ("ul", "ol"):
            items = []
            for i, li in enumerate(c.find_all("li", recursive=False), 1):
                t = _inline(li).strip()
                if t:
                    items.append(f"{i}. {t}" if name == "ol" else f"- {t}")
            if items:
                out.append("\n".join(items))
        elif name == "blockquote":
            t = c.get_text("\n").strip()
            if t:
                out.append("\n".join("> " + line.strip() if line.strip() else ">" for line in t.split("\n")))
        elif name == "dl":
            for kid in c.find_all(["dt", "dd"]):
                if kid.name == "dt":
                    out.append("### " + _text(kid))
                else:
                    sub = []
                    _blocks(kid, sub, depth + 1)
                    out.extend(sub or [_inline(kid).strip()])
        elif name == "details":
            summ = c.find("summary")
            if summ:
                out.append("### " + _text(summ))
                summ.extract()
            _blocks(c, out, depth + 1)
        elif name == "table":
            rows = [[_text(td) for td in tr.find_all(["th", "td"])] for tr in c.find_all("tr")]
            rows = [r for r in rows if any(r)]
            if rows:
                width = max(len(r) for r in rows)
                rows = [r + [""] * (width - len(r)) for r in rows]
                lines = ["| " + " | ".join(rows[0]) + " |", "|" + " --- |" * width]
                lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
                out.append("\n".join(lines))
        elif name == "pre":
            out.append("```\n" + c.get_text().strip() + "\n```")
        elif name in ("li",):
            out.append("- " + _inline(c).strip())
        else:
            has_block = c.find(["p", "h1", "h2", "h3", "h4", "ul", "ol", "dl", "table", "blockquote", "details", "div", "section", "article", "li"])
            if has_block:
                _blocks(c, out, depth + 1)
            else:
                t = _inline(c).strip()
                if t:
                    out.append(t)


def page_path(html_file, root):
    rel = html_file.relative_to(root).as_posix()[:-5]          # strip .html
    return "/" if rel == "index" else "/" + rel


def md_url(path):
    return f"{SITE}/index.md" if path == "/" else f"{SITE}{path}.md"


def convert(html, path, updated):
    soup = BeautifulSoup(html, "html.parser")
    robots = soup.find("meta", attrs={"name": "robots"})
    if not robots or "noindex" in (robots.get("content") or "") or "index" not in (robots.get("content") or ""):
        return None
    title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    desc = (soup.find("meta", attrs={"name": "description"}) or {}).get("content", "") if soup.find("meta", attrs={"name": "description"}) else ""
    canon = soup.find("link", attrs={"rel": "canonical"})
    canonical = canon["href"] if canon and canon.get("href") else SITE + (path if path != "/" else "")
    main = soup.find("main") or soup.body
    blocks = []
    _blocks(main, blocks)
    body = "\n\n".join(b for b in blocks if b.strip())
    body = re.sub(r"[ \t]+\n", "\n", re.sub(r"\n{3,}", "\n\n", body)).strip()
    if not body.startswith("# "):
        h1 = soup.find("h1")
        body = f"# {_text(h1) if h1 else title}\n\n{body}"
    head = (f"---\ntitle: {json.dumps(title, ensure_ascii=False)}\ndescription: {json.dumps(desc, ensure_ascii=False)}\n"
            f"canonical: {canonical}\nlanguage: en\nupdated: {updated}\n---\n\n")
    note = f"\n\n---\n\nThis is the Markdown version of {canonical}. All pages: {SITE}/sitemap.md\n"
    return {"path": path, "title": title, "description": desc, "canonical": canonical, "md": head + body + note}


def label(title):
    return re.sub(r"\s*\|\s*AdxLead$", "", title)


def topic_of(path):
    return next(t for t in TOPICS if t[3](path))


def _patch_robots(root):
    f = root / "robots.txt"
    if f.is_file():
        s = f.read_text(encoding="utf-8")
        if ROBOTS_NOTE not in s:
            f.write_text(s.rstrip("\n") + "\n\n" + ROBOTS_NOTE + "\n", encoding="utf-8")


def _patch_sitemap(root):
    f = root / "sitemap.xml"
    if f.is_file():
        s = f.read_text(encoding="utf-8")
        if SITEMAP_NOTE not in s:
            s = re.sub(r"(<urlset\b[^>]*>)", lambda m: m.group(1) + "\n" + SITEMAP_NOTE, s, count=1)
            f.write_text(s, encoding="utf-8")


def privacy_page(updated):
    """The Flask privacy policy as a page entry (same template and legal details the app renders)."""
    from jinja2 import Environment, FileSystemLoader
    base = Path(__file__).resolve().parent
    try:
        legal = json.loads((base.parent / "frontend" / "components" / "site" / "legal.json").read_text(encoding="utf-8"))
        env = Environment(loader=FileSystemLoader(base / "web" / "templates"), autoescape=True)
        html = env.get_template("privacy.html").render(legal=legal, indexable=True, site=SITE)
    except Exception:  # noqa: BLE001 - the maps are still written without it
        return None
    return convert(html, "/privacy", updated)


def build(root, updated=None):
    root = Path(root)
    updated = updated or date.today().isoformat()
    pages = []
    for f in sorted(root.rglob("*.html")):
        rel = f.relative_to(root).as_posix()
        if rel.startswith("_next/") or rel in ("404.html", "_not-found.html") or rel.startswith("_not-found"):
            continue
        page = convert(f.read_text(encoding="utf-8"), page_path(f, root), updated)
        if page:
            out = root / ("index.md" if page["path"] == "/" else page["path"].lstrip("/") + ".md")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(page["md"], encoding="utf-8")
            page["file"] = out.relative_to(root).as_posix()
            pages.append(page)
    privacy = privacy_page(updated)  # Flask page, served at /privacy.md by the app; listed in the maps here
    if privacy and not any(x["path"] == "/privacy" for x in pages):
        privacy["file"] = None
        pages.append(privacy)
    order = {"/": 0}
    pages.sort(key=lambda p: (TOPICS.index(topic_of(p["path"])), order.get(p["path"], 1), p["path"]))

    (root / "maps").mkdir(exist_ok=True)
    smap = [f"# AdxLead site map (Markdown)\n\nEvery public page of {SITE}, grouped by topic. Each entry links the "
            f"Markdown version and its canonical web page. Updated {updated}.\n"]
    for slug, title, about, _ in TOPICS:
        group = [p for p in pages if topic_of(p["path"])[0] == slug]
        if not group:
            continue
        lines = [f"- [{label(p['title'])}]({md_url(p['path'])}): {p['description']} (web page: {p['canonical']})" for p in group]
        smap.append(f"## {title}\n\n{about[0].upper() + about[1:]}. Topic map: {SITE}/maps/{slug}.md\n\n" + "\n".join(lines) + "\n")
        (root / "maps" / f"{slug}.md").write_text(
            f"# {title}: AdxLead topic map\n\nThe pages about {about}. Each link opens the Markdown version; the "
            f"canonical web page is in brackets. Full map: {SITE}/sitemap.md\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    (root / "sitemap.md").write_text("\n".join(smap), encoding="utf-8")

    home = next((p for p in pages if p["path"] == "/"), None)
    llms = [f"# AdxLead\n\n> {home['description'] if home else 'Lead generation and cold email software.'}\n",
            "AdxLead is lead generation and cold email software for agencies and B2B sellers, built in India and used for "
            "outreach to the US, the UK, Australia and beyond. Prices are on the pricing page in US dollars and Indian rupees.\n",
            LLMS_NAV + "\n",
            f"## Maps\n\n- [Full site map]({SITE}/sitemap.md): every public page with its Markdown version\n" +
            "\n".join(f"- [{t}]({SITE}/maps/{s}.md): {a}" for s, t, a, _ in TOPICS if (root / "maps" / f"{s}.md").exists()) + "\n"]
    key = ["/", "/features", "/pricing", "/agencies", "/tools", "/help", "/blog", "/about"]
    llms.append("## Key pages\n\n" + "\n".join(f"- [{label(p['title'])}]({md_url(p['path'])}): {p['description']}"
                                                for k in key for p in pages if p["path"] == k) + "\n")
    (root / "llms.txt").write_text("\n".join(llms), encoding="utf-8")

    _patch_robots(root)
    _patch_sitemap(root)
    manifest = {"generated": updated, "site": SITE, "pages": [
        {"path": p["path"], "markdown": p["file"], "canonical": p["canonical"],
         "sha256": hashlib.sha256((root / p["file"]).read_bytes()).hexdigest()} for p in pages if p.get("file")]}
    (root.parent / "site-markdown-manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return pages


def write_plans(path=None):
    from . import plans
    path = Path(path or Path(__file__).resolve().parents[1] / "frontend" / "components" / "site" / "plans.generated.json")
    path.write_text(json.dumps({"plans": plans.public_list()}, indent=1, ensure_ascii=False), encoding="utf-8")
    return path


if __name__ == "__main__":
    if "--plans" in sys.argv:
        print("Wrote", write_plans())
    else:
        out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "frontend" / "out")
        done = build(out)
        print(f"Markdown: {len(done)} pages, llms.txt, sitemap.md and topic maps in {out}")
