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
build_frontend || echo "App build failed - the previous build (if any) is kept. See the output above." >&2

rsync -a --delete --exclude .git --exclude data --exclude venv --exclude .env --exclude config.yaml \
  --exclude frontend/node_modules --exclude frontend/.next "$SRC"/ "$APP"/
"$APP"/venv/bin/pip install -q -r "$APP"/requirements.txt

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
chmod 700 "$APP"/data 2>/dev/null || true
systemctl restart salesagent-dashboard
# the dashboard creates its database (and first password) on the first request
for i in $(seq 1 15); do curl -s -o /dev/null http://127.0.0.1:43140/api/v1/auth/me && break; sleep 1; done
echo
echo "Updated."
if [ -f "$APP/data/FIRST_LOGIN_PASSWORD.txt" ]; then
  echo "Dashboard login -> user: admin"
  cat "$APP/data/FIRST_LOGIN_PASSWORD.txt"
fi
