"""Free Google Maps scraping with gosom/google-maps-scraper (MIT licence, no API key).

https://github.com/gosom/google-maps-scraper - runs as a Docker container (or a
release binary) and also collects emails from each business website.
"""
import json
import logging
import shutil
import subprocess
import uuid
from pathlib import Path

from ..config import ROOT

log = logging.getLogger(__name__)

DOCKER_IMAGE = "gosom/google-maps-scraper"
# The container visits every business website it finds, so it runs on its own Docker network whose traffic to
# private, link-local and loopback addresses (the server itself, other containers, 169.254.169.254) is dropped by
# deploy/scraper-network.sh. If that network is missing the scraper does NOT run (fails closed: on the default
# Docker network it could reach the cloud metadata address and services on this server); the Hunter then uses
# OpenStreetMap / Places. Only an explicit `network: ""` in the scraper config runs it without that network.
NETWORK = "adx-scraper"
_net_ok = {}


def network_ready(name=NETWORK, runner=None):
    if name not in _net_ok:
        try:
            r = (runner or subprocess.run)(["docker", "network", "inspect", name], stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL, timeout=20)
            _net_ok[name] = r.returncode == 0
        except Exception:                 # docker missing, or a test runner that only knows the scrape command
            _net_ok[name] = False
        if not _net_ok[name]:
            _net_ok.pop(name, None)       # not cached: after the owner runs scraper-network.sh it works without a restart
            log.warning("Docker network %s missing: run deploy/scraper-network.sh so the scraper can't reach internal addresses", name)
            return False
    return _net_ok[name]


def _one_line(text):
    """A keyword or city may not add extra lines (searches) to the scraper's query file."""
    return " ".join(str(text or "").replace("#!#", " ").split())


def _query(niche, place):
    """One scraper search: "fruit importer in Dubai" / "fruit importer in Bangladesh" (place = city or country)."""
    n, p = _one_line(niche), _one_line(place)
    return f"{n} in {p}" if p else n


def available(cfg):
    binary = cfg.get("binary")
    if binary:
        return Path(binary).exists()
    return shutil.which("docker") is not None


def build_command(cfg, queries_file, results_file):
    flags = ["-depth", str(cfg.get("depth", 2)), "-json",
             "-exit-on-inactivity", str(cfg.get("exit_on_inactivity", "3m")),
             "-c", str(cfg.get("concurrency", 2))]
    if cfg.get("emails", True):
        flags.append("-email")
    if cfg.get("binary"):
        return [cfg["binary"], "-input", str(queries_file), "-results", str(results_file), *flags]
    net = cfg.get("network", NETWORK)
    if net and not cfg.get("_network_ready", True):
        raise RuntimeError(f"Docker network {net} missing: run deploy/scraper-network.sh (scraper not started)")
    # no privilege gain inside the container, no raw packets (crafted traffic), bounded processes
    return ["docker", "run", "--rm", "--security-opt", "no-new-privileges", "--cap-drop", "NET_RAW", "--pids-limit", "2048",
            *(["--network", net] if net else []),
            "-v", "gmaps-playwright-cache:/opt",
            "-v", f"{queries_file.parent}:/work",
            cfg.get("image", DOCKER_IMAGE),
            "-input", f"/work/{queries_file.name}", "-results", f"/work/{results_file.name}", *flags]


def parse_results(path):
    """Reads the JSON Lines the scraper writes. Yields rows with 'query_id'."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not e.get("title"):
                continue
            emails = [x for x in (e.get("emails") or []) if x]
            yield {
                "query_id": e.get("input_id"),
                "company": e["title"],
                "website": e.get("web_site") or None,
                "phone": e.get("phone") or None,
                "email": emails[0] if emails else None,
                "signal": (f"{e.get('category') or 'Business'} on Google Maps; rating "
                           f"{e.get('review_rating') or '?'} ({e.get('review_count') or 0} reviews); "
                           f"{e.get('address') or ''}").strip(),
                "signal_url": e.get("link"),
            }


def scrape(searches, cfg, runner=None):
    """searches: list of (niche, city). Yields rows with niche and city filled in."""
    # Work folder inside data/ (not /tmp) so Docker can see it even under systemd PrivateTmp
    work = ROOT / "data" / "gmaps-work" / uuid.uuid4().hex[:8]
    work.mkdir(parents=True, exist_ok=True)
    qfile, rfile = work / "queries.txt", work / "results.jsonl"
    qfile.write_text("".join(f"{_query(n, c)} #!#{i}\n" for i, (n, c) in enumerate(searches)), encoding="utf-8")
    runner = runner or subprocess.run
    if not cfg.get("binary") and cfg.get("network", NETWORK):
        cfg = {**cfg, "_network_ready": network_ready(cfg.get("network", NETWORK), runner)}
    try:
        log.info("Google Maps scraper: %d searches", len(searches))
        runner(build_command(cfg, qfile, rfile), check=True,
               timeout=int(cfg.get("timeout_minutes", 60)) * 60,
               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if not rfile.exists():
            return
        for row in parse_results(rfile):
            qid = row.pop("query_id")
            if qid is not None and str(qid).isdigit() and int(qid) < len(searches):
                row["niche"], row["city"] = searches[int(qid)]
            yield row
    finally:
        shutil.rmtree(work, ignore_errors=True)
