#!/usr/bin/env bash
# Serve a user's link domain (e.g. link.trycloudeskwork.com) from this server with HTTPS.
# Usage: sudo bash deploy/add-link-domain.sh link.yourbusiness.com
# First add the DNS A record (Settings, Integrations, Website, or the campaign's Sending step, shows it) and wait
# until it points here. One account can have several (one per business / campaign); run this once per domain.
# Caddy (when CADDY_SITE exists): the domain is added to that site's host list, checked, then Caddy reloads.
# Otherwise nginx + certbot.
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
CADDY_SITE="${CADDY_SITE:-/srv/bzaro/shared/caddy-sites/adxlead-link.caddy}"
CADDY_CONTAINER="${CADDY_CONTAINER:-bzaro-caddy}"
if [ -f "$CADDY_SITE" ]; then
  HOSTS="$(head -n1 "$CADDY_SITE" | sed 's/[{]//; s/,/ /g')"
  for h in $HOSTS; do
    if [ "$h" = "$DOMAIN" ]; then echo "$DOMAIN is already served."; exit 0; fi
  done
  BACKUP="$CADDY_SITE.bak-$(date +%s)"
  cp -p "$CADDY_SITE" "$BACKUP"
  sed -i "1s/[[:space:]]*{[[:space:]]*\$/, $DOMAIN {/" "$CADDY_SITE"
  if ! docker exec "$CADDY_CONTAINER" caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; then
    cp -p "$BACKUP" "$CADDY_SITE"
    echo "Caddy didn't accept the change; the old file is back. Nothing changed."; exit 1
  fi
  docker exec "$CADDY_CONTAINER" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
  echo "Done: https://$DOMAIN serves your email links (Caddy gets the certificate on the first visit)."
  exit 0
fi
SITE="/etc/nginx/sites-available/link-$DOMAIN"
sed "s/LINK_DOMAIN/$DOMAIN/" "$HERE/nginx-links.conf" > "$SITE"
ln -sf "$SITE" "/etc/nginx/sites-enabled/link-$DOMAIN"
nginx -t
systemctl reload nginx
certbot --nginx -d "$DOMAIN" --non-interactive --redirect
echo "Done: https://$DOMAIN serves your email links. Put https://$DOMAIN in Settings, Integrations, Website, Public address."
