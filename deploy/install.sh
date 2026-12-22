#!/usr/bin/env bash
#
# Install the Kids Audio Machine on a Raspberry Pi so it boots straight into
# the app. Run this ON THE PI, from the project folder:
#
#     cd ~/kids-audio-machine
#     ./deploy/install.sh
#
# It is safe to re-run (idempotent). It does NOT delete your music or data.
set -euo pipefail

# --- where are we / who are we ----------------------------------------------
APPDIR="$(cd "$(dirname "$0")/.." && pwd)"
RUN_USER="${SUDO_USER:-$USER}"
RUN_UID="$(id -u "$RUN_USER")"

echo "==> App dir : $APPDIR"
echo "==> User    : $RUN_USER (uid $RUN_UID)"

if [ "$RUN_USER" = "root" ]; then
  echo "Please run as your normal user (not root). It will sudo when needed." >&2
  exit 1
fi

# --- system packages --------------------------------------------------------
# chromium  : the browser that shows the UI
# cage      : minimal single-app Wayland kiosk compositor (no desktop needed)
# pipewire* : audio stack Chromium plays through (USB speaker)
# fonts     : so placeholder covers and the UI render nicely
# python3-venv, curl
echo "==> Installing system packages (sudo)…"
sudo apt-get update
sudo apt-get install -y \
  cage \
  chromium-browser \
  pipewire pipewire-pulse wireplumber \
  fonts-dejavu-core \
  python3 python3-venv \
  curl || {
    # Some images ship 'chromium' instead of 'chromium-browser'.
    sudo apt-get install -y chromium || true
  }

# --- python environment -----------------------------------------------------
echo "==> Creating Python virtual environment…"
if [ ! -d "$APPDIR/.venv" ]; then
  python3 -m venv "$APPDIR/.venv"
fi
"$APPDIR/.venv/bin/pip" install --upgrade pip >/dev/null
"$APPDIR/.venv/bin/pip" install -r "$APPDIR/requirements.txt"

mkdir -p "$APPDIR/music" "$APPDIR/data"

# --- make helper scripts executable ----------------------------------------
chmod +x "$APPDIR"/deploy/*.sh

# --- install systemd services ----------------------------------------------
echo "==> Installing systemd services…"
render() {  # fill placeholders in a unit file
  sed -e "s|__APPDIR__|$APPDIR|g" \
      -e "s|__USER__|$RUN_USER|g" \
      -e "s|__UID__|$RUN_UID|g" "$1"
}
render "$APPDIR/deploy/kids-audio-server.service" | sudo tee /etc/systemd/system/kids-audio-server.service >/dev/null
render "$APPDIR/deploy/kids-audio-kiosk.service"  | sudo tee /etc/systemd/system/kids-audio-kiosk.service  >/dev/null

sudo systemctl daemon-reload
sudo systemctl enable kids-audio-server.service
sudo systemctl enable kids-audio-kiosk.service
sudo systemctl restart kids-audio-server.service

# Let the user's session linger so audio/pipewire are ready for the kiosk.
sudo loginctl enable-linger "$RUN_USER" || true

echo
echo "============================================================"
echo " Installed. Two things left to do:"
echo
echo " 1) Copy your .mp3 files into:   $APPDIR/music"
echo "    (sub-folders are fine), then: sudo systemctl restart kids-audio-server"
echo
echo " 2) Choose your USB speaker as the output:"
echo "       ./deploy/set-audio-output.sh"
echo
echo " Then start the screen now with:  sudo systemctl start kids-audio-kiosk"
echo " It will also launch automatically on every boot."
echo
echo " Check it's healthy:  curl -s localhost:8080/api/status"
echo "============================================================"
