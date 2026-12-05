#!/usr/bin/env bash
# Serve a user's link domain (e.g. link.trycloudeskwork.com) from this server with HTTPS.
# Usage: sudo bash deploy/add-link-domain.sh link.yourbusiness.com
# First add the DNS A record (Settings, Integrations, Website shows it) and wait until it points here.
set -euo pipefail
DOMAIN="${1:-}"
if ! [[ "$DOMAIN" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$ ]]; then
  echo "Give the link domain, e.g.: sudo bash deploy/add-link-domain.sh link.yourbusiness.com"; exit 1
fi
HERE="$(cd "$(dirname "$0")" && pwd)"
MY_IP="$(curl -fsS -4 https://checkip.amazonaws.com | tr -d '[:space:]' || true)"
DNS_IP="$(getent ahostsv4 "$DOMAIN" | awk '{print $1; exit}' || true)"
if [ -z "$DNS_IP" ]; then
  echo "$DOMAIN doesn't resolve yet. Add the A record ($DOMAIN -> ${MY_IP:-the server IP}) and try again in 15-30 minutes."; exit 1
fi
if [ -n "$MY_IP" ] && [ "$DNS_IP" != "$MY_IP" ]; then
  echo "$DOMAIN points to $DNS_IP, but this server is $MY_IP. Fix the A record first."; exit 1
fi
SITE="/etc/nginx/sites-available/link-$DOMAIN"
sed "s/LINK_DOMAIN/$DOMAIN/" "$HERE/nginx-links.conf" > "$SITE"
ln -sf "$SITE" "/etc/nginx/sites-enabled/link-$DOMAIN"
nginx -t
systemctl reload nginx
certbot --nginx -d "$DOMAIN" --non-interactive --redirect
echo "Done: https://$DOMAIN serves your email links. Put https://$DOMAIN in Settings, Integrations, Website, Public address."
