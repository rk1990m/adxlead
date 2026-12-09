"""Platform hardening (security review 2026-12-09): headers, deploy units, cron, proxies, scraper container, crypto."""
import re
from pathlib import Path

import pytest

from salesagent import crypto
from salesagent.sources import gmaps_scraper
from salesagent.web import app as webapp

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"


@pytest.fixture
def client(tmp_path):
    webapp._conn = None
    webapp.app.config.update(TESTING=True, DB_PATH=str(tmp_path / "s.db"))
    yield webapp.app.test_client()
    webapp._conn = None


def unit(name):
    out = {}
    for line in (DEPLOY / name).read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out.setdefault(k.strip(), []).append(v.strip())
    return out


# ------------------------------------------------------------------ HTTP headers
def test_api_answers_are_never_cached(client):
    r = client.get("/api/v1/auth/me")
    assert r.headers["Cache-Control"] == "no-store"
    assert r.headers["X-Permitted-Cross-Domain-Policies"] == "none"
    assert "Access-Control-Allow-Origin" not in r.headers       # the API is same-origin only


def test_secret_link_pages_are_not_indexed_or_cached(client):
    for path in ("/proposal/nope", "/audit/nope", "/pay/nope", "/book/nope", "/u/nope"):
        r = client.get(path)
        assert r.headers["X-Robots-Tag"].startswith("noindex"), path
        assert "no-store" in r.headers["Cache-Control"], path
        assert r.headers["X-Frame-Options"] == "DENY"
        assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]


def test_capture_link_cors_never_allows_credentials(client):
    from salesagent import campaigns, inbound
    c = webapp.conn()
    src = inbound.source_for(c, campaigns.default_id(c) if hasattr(campaigns, "default_id")
                             else c.execute("SELECT id FROM campaigns ORDER BY id LIMIT 1").fetchone()["id"])
    c.commit()
    r = client.open(f"/in/{src['token']}", method="OPTIONS")
    assert r.headers["Access-Control-Allow-Origin"] == "*"
    assert "Access-Control-Allow-Credentials" not in r.headers  # "*" + credentials would let any site read answers
    assert "Set-Cookie" not in r.headers


def test_session_cookie_flags():
    cfg = webapp.app.config
    assert cfg["SESSION_COOKIE_HTTPONLY"] is True and cfg["SESSION_COOKIE_SAMESITE"] in ("Lax", "Strict")
    assert cfg["PERMANENT_SESSION_LIFETIME"].total_seconds() <= 24 * 3600
    assert not webapp.app.debug


def test_landing_csp_keeps_scripts_to_google_tags_only():
    csp = webapp.CSP_LANDING
    script = re.search(r"script-src ([^;]+)", csp).group(1).split()
    assert all(s in ("'self'", "'unsafe-inline'") or ".google" in s or "doubleclick" in s or "googletagmanager" in s
               for s in script)
    assert "'unsafe-eval'" not in webapp.CSP and "'unsafe-eval'" not in csp
    assert "connect-src 'self';" in webapp.CSP                 # the app sends data nowhere else


# ------------------------------------------------------------------ systemd, cron, proxies
def test_dashboard_runs_unprivileged_and_without_docker():
    u = unit("salesagent-dashboard.service")
    assert u["User"] == ["salesagent"] and u["UMask"] == ["0077"] and u["NoNewPrivileges"] == ["true"]
    assert u["ProtectSystem"] == ["strict"] and u["ReadWritePaths"] == ["/opt/cloudesk-sales-agent/data"]
    assert u["CapabilityBoundingSet"] == [""]
    assert "-/run/docker.sock" in u["InaccessiblePaths"][0].split()   # docker group = root: not from the web process
    assert "127.0.0.1:" in u["ExecStart"][0] and "--reload" not in u["ExecStart"][0]


def test_worker_runs_as_the_app_user():
    u = unit("salesagent-worker.service")
    assert u["User"] == ["salesagent"] and u["UMask"] == ["0077"] and u["NoNewPrivileges"] == ["true"]


def test_cron_runs_create_private_files():
    jobs = [line for line in (DEPLOY / "crontab.txt").read_text().splitlines()
            if line.strip() and not line.startswith("#") and "salesagent" in line]
    assert jobs and all("umask 077 &&" in j for j in jobs)


def test_link_domains_never_reach_the_dashboard():
    nginx = (DEPLOY / "nginx-links.conf").read_text()
    assert "location / { return 404; }" in nginx and "Strict-Transport-Security" in nginx
    assert not re.search(r"location[^{]*(api|classic|login|admin)", nginx)
    caddy = (DEPLOY / "Caddyfile.adxlead").read_text()
    link = caddy[caddy.index("LINK_DOMAIN {"):]
    assert "respond 404" in link and "Strict-Transport-Security" in link
    assert not re.search(r"@public path_regexp[^\n]*(api|classic|login)", link)


def test_main_site_proxies_send_hsts_and_cover_the_app_host():
    nginx = (DEPLOY / "nginx.conf").read_text()
    assert "app.adxlead.com" in nginx and "includeSubDomains" in nginx and "client_max_body_size 6m" in nginx
    assert "server_tokens off" in nginx and re.search(r"deny all", nginx)
    caddy = (DEPLOY / "Caddyfile.adxlead").read_text()
    assert "app.adxlead.com" in caddy and "max_size 6MB" in caddy


def test_cron_log_is_rotated():
    rot = (DEPLOY / "logrotate-adxlead").read_text()
    assert "data/cron.log" in rot and "su salesagent salesagent" in rot
    assert "logrotate-adxlead" in (DEPLOY / "update.sh").read_text()


# ------------------------------------------------------------------ scraper container
def test_scraper_container_is_locked_down(tmp_path):
    cmd = gmaps_scraper.build_command({"emails": True}, tmp_path / "q.txt", tmp_path / "r.jsonl")
    joined = " ".join(cmd)
    assert "--security-opt no-new-privileges" in joined and "--cap-drop NET_RAW" in joined and "--pids-limit" in joined
    assert "--privileged" not in cmd and "/var/run/docker.sock" not in joined
    assert cmd[cmd.index("--network") + 1] == gmaps_scraper.NETWORK
    with pytest.raises(RuntimeError):                         # isolated network missing -> the scraper never starts
        gmaps_scraper.build_command({"emails": True, "_network_ready": False}, tmp_path / "q.txt", tmp_path / "r.jsonl")


def test_scraper_network_blocks_metadata_and_private_ranges():
    sh = (DEPLOY / "scraper-network.sh").read_text()
    for net in ("169.254.0.0/16", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "100.64.0.0/10"):
        assert net in sh
    assert "iptables -I INPUT 1 -i br-adxscraper -j DROP" in sh


# ------------------------------------------------------------------ crypto
def test_secrets_are_encrypted_and_keys_rotate(monkeypatch):
    from cryptography.fernet import Fernet
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setenv("ADXLEAD_MASTER_KEY", old)
    token = crypto.encrypt("sk_live_secret")
    assert token.startswith("enc:v1:") and "sk_live_secret" not in token
    monkeypatch.setenv("ADXLEAD_MASTER_KEY", f"{new},{old}")      # rotation: new key first, old still decrypts
    assert crypto.decrypt(token) == "sk_live_secret"
    assert crypto.decrypt(crypto.encrypt("x")) == "x"
    monkeypatch.setenv("ADXLEAD_MASTER_KEY", new)                 # old key dropped: unreadable, never garbage
    with pytest.raises(crypto.SecretUnreadable):
        crypto.decrypt(token)


def test_every_secret_setting_is_encrypted_at_rest(client, monkeypatch):
    from salesagent import db, settings_store as ss
    for name in ss.ENV_NAMES:                  # set_env_value copies values into os.environ: undone after the test
        monkeypatch.setenv(name, "")
    c = webapp.conn()
    for name, _label, _help, is_secret, _group in ss.ENV_FIELDS:
        if is_secret:
            ss.set_env_value(c, name, "value-" + name)
            assert db.get_setting(c, f"env:{name}").startswith("enc:v1:"), name
    assert db.get_setting(c, ss.FLASK_SECRET_KEY).startswith("enc:v1:")
    rows = c.execute("SELECT key, value FROM settings WHERE key LIKE 'env:%'").fetchall()
    assert not [r["key"] for r in rows if "value-" in (r["value"] or "")]
