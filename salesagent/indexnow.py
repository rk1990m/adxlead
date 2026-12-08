"""IndexNow: tell Bing (and the search engines that share IndexNow, such as Yandex and Seznam) about new public pages.

The key file is frontend/public/<KEY>.txt, served at https://adxlead.com/<KEY>.txt. After each deploy,
`python -m salesagent.indexnow` compares the built sitemap.xml with the list already sent (data/indexnow_sent.json)
and submits only new URLs. `--all` submits every URL once (use sparingly). Only api.indexnow.org is called.
"""
import json
import re
import sys
from pathlib import Path

from . import net

KEY = "087b2d58f977cd144aa3c342a73047fb"
HOST = "adxlead.com"
ENDPOINT = "https://api.indexnow.org/indexnow"
ROOT = Path(__file__).resolve().parents[1]


def urls_in(sitemap_xml):
    return [u for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sitemap_xml) if u.startswith(f"https://{HOST}/") or u == f"https://{HOST}"]


def submit(urls, post=None):
    if not urls:
        return 0
    body = {"host": HOST, "key": KEY, "keyLocation": f"https://{HOST}/{KEY}.txt", "urlList": urls[:10000]}
    r = (post or net.post)(ENDPOINT, json=body, timeout=20, headers={"Content-Type": "application/json; charset=utf-8"})
    if r.status_code not in (200, 202):
        raise RuntimeError(f"IndexNow answered {r.status_code}")
    return len(body["urlList"])


def run(out_dir=None, state=None, everything=False, post=None):
    out = Path(out_dir or ROOT / "frontend" / "out")
    state = Path(state or ROOT / "data" / "indexnow_sent.json")
    xml = (out / "sitemap.xml").read_text(encoding="utf-8")
    now = urls_in(xml)
    sent = set() if everything or not state.is_file() else set(json.loads(state.read_text()))
    new = [u for u in now if u not in sent]
    n = submit(new, post)
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps(sorted(set(now) | sent)))
    return n, len(new)


if __name__ == "__main__":
    try:
        n, new = run(everything="--all" in sys.argv)
        print(f"IndexNow: {n} URL(s) submitted ({new} new)")
    except Exception as exc:                      # never fail a deploy over this
        print(f"IndexNow skipped: {exc}")
