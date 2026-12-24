#!/usr/bin/env bash
# Make this machine a speaker in the Spotify app. Run it on the Pi, after
# install.sh. It asks for a Spotify Soloist API key (see "Spotify" in the README).
set -euo pipefail

APPDIR="$(cd "$(dirname "$0")/.." && pwd)"
RUN_USER="${SUDO_USER:-$USER}"
[ "$RUN_USER" != root ] || { echo "Please run as your normal user (not root)." >&2; exit 1; }
DATA=/var/lib/soloist

if ! dpkg -s python3-dbus python3-gi gpgv xz-utils >/dev/null 2>&1; then
  sudo apt-get update
  sudo apt-get install -y python3-dbus python3-gi gpgv xz-utils
fi
sudo "$APPDIR/deploy/soloist-update.sh"

for unit in kids-audio-spotify.service kids-audio-spotify-handoff.service \
            kids-audio-spotify-update.service kids-audio-spotify-update.timer; do
  sed -e "s|__APPDIR__|$APPDIR|g" -e "s|__USER__|$RUN_USER|g" -e "s|__UID__|$(id -u "$RUN_USER")|g" \
    "$APPDIR/deploy/$unit" | sudo tee "/etc/systemd/system/$unit" >/dev/null
done
sudo systemctl daemon-reload
sudo systemctl enable --now kids-audio-spotify-update.timer

sudo install -d -m 700 -o "$RUN_USER" "$DATA"
sudo systemctl stop kids-audio-spotify.service
if [ "${1:-}" = "--no-key" ]; then
  echo "Installed. Run this again without --no-key to add the key and turn it on."
  exit 0
fi
sudo -u "$RUN_USER" /opt/soloist/soloist setup-api-key --data-dir "$DATA"
sudo systemctl enable --now kids-audio-spotify.service kids-audio-spotify-handoff.service
echo
echo "Done. In the Spotify app on the same Wi-Fi, open the speaker list and pick this player."
