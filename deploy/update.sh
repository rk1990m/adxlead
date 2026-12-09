#!/usr/bin/env bash
# Update the installed agent from this git folder:  cd ~/adxlead && git pull && sudo bash deploy/update.sh
set -euo pipefail
APP=/opt/cloudesk-sales-agent
SRC="$(cd "$(dirname "$0")/.." && pwd)"
command -v rsync >/dev/null 2>&1 || apt-get install -y rsync

# Build the app (Next.js static export -> frontend/out). Uses local Node 20+ if present,
# otherwise a throwaway node:22 container (Docker is already on this server). Nothing stays running.
build_frontend() {
  local owner; owner="$(stat -c %u:%g "$SRC")"
  if command -v node >/dev/null 2>&1 && [ "$(node -p 'process.versions.node.split(".")[0]')" -ge 20 ]; then
    (cd "$SRC/frontend" && sudo -u "#${owner%%:*}" sh -c "npm ci --no-audit --no-fund && npm run build")
  elif command -v docker >/dev/null 2>&1; then
    docker run --rm --memory=1500m --user "$owner" -e HOME=/tmp -e NEXT_TELEMETRY_DISABLED=1 \
      -v "$SRC/frontend":/app -w /app node:22-alpine sh -c "npm ci --no-audit --no-fund && npm run build"
  else
    echo "No Node 20+ or Docker: skipping the app build. The classic dashboard stays at /classic/." >&2
    return 0
  fi
}
# Folder for the second, encrypted backup copy on this server (Admin > Offsite backup > BACKUP_LOCAL_DIR).
id salesagent >/dev/null 2>&1 && install -d -m 700 -o salesagent -g salesagent /var/backups/adxlead

build_frontend || echo "App build failed - the previous build (if any) is kept. See the output above." >&2

# Back up the database BEFORE the new code is copied in (new code may upgrade the tables on its first run;
# cron could start it any minute). Plain Python sqlite backup, so it doesn't depend on either code version.
if [ -f "$APP/data/sales.db" ]; then
  mkdir -p "$APP/data/backups"
  "$APP"/venv/bin/python - "$APP/data/sales.db" "$APP/data/backups/sales-pre-update-$(date -u +%Y%m%d-%H%M%S).db" <<'PY' || {
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as a, sqlite3.connect(sys.argv[2]) as b:
    a.backup(b)
print("Database backed up to", sys.argv[2])
PY
    echo "Backup failed - update stopped, nothing changed." >&2; exit 1; }
  ls -1t "$APP"/data/backups/sales-pre-update-*.db 2>/dev/null | tail -n +11 | xargs -r rm -f
fi

rsync -a --delete --exclude .git --exclude data --exclude venv --exclude .env --exclude config.yaml \
  --exclude frontend/node_modules --exclude frontend/.next "$SRC"/ "$APP"/
"$APP"/venv/bin/pip install -q -r "$APP"/requirements.txt
# Markdown copies of the public pages + /llms.txt + /sitemap.md, made from the build that was just copied in
if [ -f "$APP/frontend/out/index.html" ]; then
  "$APP"/venv/bin/python -m salesagent.site_markdown "$APP/frontend/out" || echo "Markdown pages not generated." >&2
  "$APP"/venv/bin/python -m salesagent.indexnow || true       # new public pages to Bing and other IndexNow engines
fi

# Master key for encrypting saved secrets (created once, never overwritten)
if ! grep -q '^ADXLEAD_MASTER_KEY=.\+' "$APP/.env" 2>/dev/null; then
  if [ -f "$APP/data/.master_key" ]; then key="$(cat "$APP/data/.master_key")"; else
    key="$("$APP"/venv/bin/python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"; fi
  sed -i '/^ADXLEAD_MASTER_KEY=/d' "$APP/.env"
  echo "ADXLEAD_MASTER_KEY=$key" >> "$APP/.env"
  chmod 600 "$APP/.env"
  echo "Created ADXLEAD_MASTER_KEY in $APP/.env - back up this file: without it saved keys cannot be read."
fi
chown -R salesagent:salesagent "$APP"
chmod 600 "$APP/.env" 2>/dev/null || true
chmod 700 "$APP"/data 2>/dev/null || true
find "$APP"/data -maxdepth 4 -type f \( -name '*.db*' -o -name '.master_key' -o -name '*.txt' -o -name '*.log*' \) -exec chmod 600 {} + 2>/dev/null || true
chmod 600 "$APP/config.yaml" 2>/dev/null || true      # private banned phrases and business settings
# cron.log would grow forever (and could fill the disk): weekly rotation, 8 kept, readable only by the app user
install -m 644 "$APP/deploy/logrotate-adxlead" /etc/logrotate.d/adxlead 2>/dev/null || true
# keep the systemd unit (security settings) in step with the repo
if ! cmp -s "$APP/deploy/salesagent-dashboard.service" /etc/systemd/system/salesagent-dashboard.service; then
  cp "$APP/deploy/salesagent-dashboard.service" /etc/systemd/system/
  systemctl daemon-reload
fi
# the Maps scraper's own Docker network, with internal addresses blocked (also re-applied at boot)
bash "$APP/deploy/scraper-network.sh" || echo "Scraper network not set up (see deploy/scraper-network.sh)" >&2
if ! cmp -s "$APP/deploy/adxlead-scraper-net.service" /etc/systemd/system/adxlead-scraper-net.service; then
  cp "$APP/deploy/adxlead-scraper-net.service" /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable adxlead-scraper-net >/dev/null 2>&1 || true
fi
systemctl restart salesagent-dashboard
# the worker runs long jobs (Find leads) outside the dashboard; the app falls back to threads if it is down
if ! cmp -s "$APP/deploy/salesagent-worker.service" /etc/systemd/system/salesagent-worker.service; then
  cp "$APP/deploy/salesagent-worker.service" /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable salesagent-worker >/dev/null 2>&1 || true
fi
systemctl restart salesagent-worker || echo "Worker did not start; Find leads runs inside the dashboard" >&2
# the dashboard creates its database (and first password) on the first request
ok=""
for i in $(seq 1 15); do curl -sf -o /dev/null http://127.0.0.1:43140/api/v1/auth/me && { ok=1; break; }; sleep 1; done
echo
if [ -z "$ok" ]; then
  echo "The dashboard did not start. Last log lines:" >&2
  journalctl -u salesagent-dashboard -n 30 --no-pager >&2
  exit 1
fi
echo "Updated."
if [ -f "$APP/data/FIRST_LOGIN_PASSWORD.txt" ]; then
  echo "Dashboard login -> user: admin"
  cat "$APP/data/FIRST_LOGIN_PASSWORD.txt"
fi
