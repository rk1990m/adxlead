#!/usr/bin/env bash
# The Google Maps scraper container opens every business website it finds. This gives it its own Docker network
# and drops that network's traffic to private, link-local, CGNAT and loopback addresses (the server itself, other
# containers, cloud metadata at 169.254.169.254). Public websites still work. Safe to run again (idempotent).
# Run once as root; deploy/update.sh runs it on every update, and a systemd unit re-applies it after a reboot.
set -euo pipefail
NET=adx-scraper
SUBNET=172.31.250.0/24
command -v docker >/dev/null 2>&1 || { echo "docker not installed, skipping"; exit 0; }
docker network inspect "$NET" >/dev/null 2>&1 || docker network create --driver bridge --subnet "$SUBNET" \
  -o com.docker.network.bridge.name=br-adxscraper "$NET" >/dev/null
iptables -nL DOCKER-USER >/dev/null 2>&1 || iptables -N DOCKER-USER
add() { iptables -C "$@" 2>/dev/null || iptables -I "$@"; }
for dst in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10 127.0.0.0/8 0.0.0.0/8 224.0.0.0/4; do
  add DOCKER-USER -s "$SUBNET" -d "$dst" -j DROP
done
# DNS and replies to connections the container opened still pass
add DOCKER-USER -s "$SUBNET" -m conntrack --ctstate RELATED,ESTABLISHED -j RETURN
# the server's own addresses (its public IP too) are reached through INPUT, not FORWARD
add INPUT -i br-adxscraper -p udp --dport 53 -j ACCEPT
add INPUT -i br-adxscraper -p tcp --dport 53 -j ACCEPT
iptables -C INPUT -i br-adxscraper -j DROP 2>/dev/null || iptables -A INPUT -i br-adxscraper -j DROP
echo "scraper network $NET ready ($SUBNET), internal addresses blocked"
