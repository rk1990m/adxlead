#!/usr/bin/env bash
# Adds the ClamAV virus scanner to the upload vault (salesagent/vault.py). Optional: without it the vault still
# runs its own checks (file type by content, no macros or embedded files in Excel, zip bombs, test virus signature).
#
#   sudo bash deploy/install-clamav.sh            # scanner runs only when a file is uploaded (no memory used otherwise;
#                                                 # each scan takes ~20-40 s and ~1 GB of memory while it runs)
#   sudo bash deploy/install-clamav.sh --daemon   # scanner stays loaded (~1-1.5 GB memory all the time, scans in <1 s)
#
# Pick the first on a server that also runs other websites. The virus signatures update themselves daily (freshclam).
set -euo pipefail

DAEMON=0
[[ "${1:-}" == "--daemon" ]] && DAEMON=1

apt-get update -q
apt-get install -y -q clamav clamav-freshclam
systemctl enable --now clamav-freshclam

echo "Downloading virus signatures (first time takes a few minutes)..."
for _ in $(seq 1 30); do
  ls /var/lib/clamav/*.c[lv]d &>/dev/null && break
  sleep 10
done

if [[ $DAEMON -eq 1 ]]; then
  apt-get install -y -q clamav-daemon
  systemctl enable --now clamav-daemon
  echo "ClamAV daemon running: uploads are scanned with clamdscan."
else
  echo "ClamAV installed: uploads are scanned with clamscan when a file comes in."
fi

# quick self-test with the harmless EICAR test signature
TMP=$(mktemp)
printf '%s' 'X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > "$TMP"
if clamscan --no-summary "$TMP" | grep -q FOUND; then echo "Self-test passed: the scanner finds test viruses."; else echo "Self-test FAILED: check 'sudo journalctl -u clamav-freshclam'."; fi
rm -f "$TMP"
systemctl restart salesagent-dashboard 2>/dev/null || true
