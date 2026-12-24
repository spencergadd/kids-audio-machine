#!/usr/bin/env bash
# Pair a Bluetooth speaker and keep it connected. Run it on the Pi:
#
#   ./deploy/setup-bluetooth.sh NAME      e.g. "echo" for an Amazon Echo
#
# Put the speaker in pairing mode first. See "Bluetooth speaker" in the README.
set -euo pipefail

NAME="${1:-}"
APPDIR="$(cd "$(dirname "$0")/.." && pwd)"
[ -n "$NAME" ] || { sed -n '2,7s/^# \{0,1\}//p' "$0"; exit 1; }
[ "$(id -u)" != 0 ] || { echo "Please run as your normal user (not root)." >&2; exit 1; }
export XDG_RUNTIME_DIR="/run/user/$(id -u)"

if ! dpkg -s bluez libspa-0.2-bluetooth python3-dbus python3-gi >/dev/null 2>&1; then
  sudo apt-get update
  sudo apt-get install -y bluez libspa-0.2-bluetooth python3-dbus python3-gi
fi

# An Echo ignores devices that do not say what they are: "computer, laptop".
sudo sed -i 's/^#\?Class = .*/Class = 0x00010c/' /etc/bluetooth/main.conf
sudo systemctl restart bluetooth
install -D -m 644 "$APPDIR/deploy/bluetooth-roles.lua" ~/.config/wireplumber/bluetooth.lua.d/60-kids-audio.lua
systemctl --user restart wireplumber
sleep 3
bluetoothctl system-alias "Kids Player" >/dev/null

sudo systemctl stop kids-audio-bluetooth.service 2>/dev/null || true
sudo python3 -u "$APPDIR/deploy/bluetooth-speaker.py" pair "$NAME"
sed -e "s|__APPDIR__|$APPDIR|g" -e "s|__USER__|$USER|g" -e "s|__UID__|$(id -u)|g" \
  "$APPDIR/deploy/kids-audio-bluetooth.service" | sudo tee /etc/systemd/system/kids-audio-bluetooth.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now kids-audio-bluetooth.service

# Bluetooth volume here is on top of the speaker's own, so keep it high.
for _ in $(seq 1 15); do
  sleep 2
  sink="$(wpctl status | sed -n '/Sinks:/,/Sink endpoints/p' | grep -i "$NAME" | grep -oE '[0-9]+' | head -1 || true)"
  if [ -n "$sink" ]; then
    wpctl set-volume "$sink" 0.8
    echo "Connected. Set the loudness on the speaker itself."
    exit 0
  fi
done
echo "Paired, but not connected as a speaker yet. Restart the speaker and check: wpctl status" >&2
exit 1
