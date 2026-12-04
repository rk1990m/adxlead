#!/usr/bin/env bash
# One-time setup on an Ubuntu 22.04+ VPS. Run from the project folder:  sudo bash deploy/install.sh
set -euo pipefail
APP=/opt/cloudesk-sales-agent

apt-get update -y
apt-get install -y python3 python3-venv sqlite3
command -v nginx >/dev/null 2>&1 || apt-get install -y nginx
# Never install Ubuntu's docker.io over an existing Docker (it can stop running containers)
command -v docker >/dev/null 2>&1 || apt-get install -y docker.io
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || { echo "Python 3.10+ is needed (Ubuntu 22.04 or newer)"; exit 1; }
systemctl is-active --quiet docker || systemctl enable --now docker

id salesagent &>/dev/null || useradd --system --create-home --shell /usr/sbin/nologin salesagent
mkdir -p "$APP"
cp -r . "$APP"
cd "$APP"
[ -f config.yaml ] || cp config.example.yaml config.yaml
[ -f .env ] || cp .env.example .env
mkdir -p data/imports
python3 -m venv venv
venv/bin/pip install -q -r requirements.txt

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
chmod 600 .env
usermod -aG docker salesagent            # lets the agent run the Google Maps scraper container
docker pull gosom/google-maps-scraper

cp deploy/salesagent-dashboard.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now salesagent-dashboard

for i in $(seq 1 15); do curl -s -o /dev/null http://127.0.0.1:43140/api/v1/auth/me && break; sleep 1; done
echo
echo "Installed. Next:"
echo "  1. Set up nginx + HTTPS with deploy/nginx.conf (see README)"
echo "  2. Open the dashboard -> Settings: fill in keys, email, Razorpay, Calendly link"
echo "  3. Start the agent:  sudo -u salesagent crontab $APP/deploy/crontab.txt"
if [ -f "$APP/data/FIRST_LOGIN_PASSWORD.txt" ]; then
  echo
  echo "Dashboard login -> user: admin"
  cat "$APP/data/FIRST_LOGIN_PASSWORD.txt"
fi
