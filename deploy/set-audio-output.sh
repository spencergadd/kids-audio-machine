#!/usr/bin/env bash
# Pick the USB speaker as the default audio output.
#
# Raspberry Pi OS (Bookworm) uses PipeWire. This lists the available sinks
# and lets you set the default; the choice persists across reboots.
set -euo pipefail

if ! command -v wpctl >/dev/null 2>&1; then
  cat >&2 <<'EOF'
wpctl (WirePlumber) not found. On Raspberry Pi OS Bookworm it ships with the
desktop. If you are on Lite, install audio support first:

  sudo apt install -y pipewire pipewire-pulse wireplumber

Then re-run this script. (On older ALSA-only systems, set the default card in
/etc/asound.conf instead — see deploy/asound.conf.example.)
EOF
  exit 1
fi

echo "Available audio outputs (sinks):"
echo
wpctl status | sed -n '/Sinks:/,/Sources:/p' | grep -E '^\s+[*]?\s+[0-9]+\.' || true
echo
read -rp "Enter the ID number of your USB speaker: " SINK_ID

if ! [[ "$SINK_ID" =~ ^[0-9]+$ ]]; then
  echo "That wasn't a number. Aborting." >&2
  exit 1
fi

wpctl set-default "$SINK_ID"
wpctl set-volume "$SINK_ID" 0.8
echo "Default output set to sink $SINK_ID at 80% volume."
echo "Test it with:  wpctl status   (look for the * next to your speaker)"
