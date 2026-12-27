#!/usr/bin/env bash
#
# Install the Kids Audio Machine. Run from the project folder:
#
#   ./deploy/install.sh                       everything on one Raspberry Pi
#   ./deploy/install.sh --server              only the server (any Debian machine)
#   ./deploy/install.sh --screen http://HOST:8080   only the screen and sound (the Pi)
#
# Safe to re-run. It does not delete your music or data.
set -euo pipefail

usage() { sed -n '3,9s/^# \{0,1\}//p' "$0"; exit "${1:-1}"; }

SERVER=1 SCREEN=1 URL=""
case "${1:-}" in
  "") ;;
  --server) SCREEN=0 ;;
  --screen) SERVER=0; URL="${2:-}"; [[ "$URL" =~ ^https?://[^/]+$ ]] || usage ;;
  -h|--help) usage 0 ;;
  *) usage ;;
esac

APPDIR="$(cd "$(dirname "$0")/.." && pwd)"
RUN_USER="${SUDO_USER:-$USER}"
RUN_UID="$(id -u "$RUN_USER")"
CONF=/etc/default/kids-audio

if [ "$RUN_USER" = "root" ]; then
  echo "Please run as your normal user (not root). It will sudo when needed." >&2
  exit 1
fi
echo "==> $APPDIR, user $RUN_USER, server=$SERVER screen=$SCREEN"

render() {  # fill placeholders in a unit file and install it
  sed -e "s|__APPDIR__|$APPDIR|g" -e "s|__USER__|$RUN_USER|g" -e "s|__UID__|$RUN_UID|g" \
    "$APPDIR/deploy/$1" | sudo tee "/etc/systemd/system/$1" >/dev/null
}

echo "==> Installing system packages (sudo)…"
sudo apt-get update
packages=(curl fonts-dejavu-core)
if [ $SERVER = 1 ]; then packages+=(python3 python3-venv); fi
if [ $SCREEN = 1 ]; then
  # cage shows one app full-screen without a desktop; pipewire plays the sound;
  # the emoji font draws the icons.
  chromium=chromium
  apt-cache show chromium >/dev/null 2>&1 || chromium=chromium-browser
  packages+=("$chromium" python3 cage wlr-randr pipewire pipewire-pulse wireplumber fonts-noto-color-emoji)
fi
sudo apt-get install -y "${packages[@]}"
chmod +x "$APPDIR"/deploy/*.sh "$APPDIR"/deploy/*.py

if [ $SERVER = 1 ]; then
  echo "==> Setting up the server…"
  [ -d "$APPDIR/.venv" ] || python3 -m venv "$APPDIR/.venv"
  "$APPDIR/.venv/bin/pip" install -q -r "$APPDIR/requirements.txt"
  mkdir -p "$APPDIR/music" "$APPDIR/data"
  render kids-audio-server.service
  sudo systemctl daemon-reload
  sudo systemctl reenable kids-audio-server.service
  sudo systemctl restart kids-audio-server.service
elif systemctl cat kids-audio-server.service >/dev/null 2>&1; then
  sudo systemctl disable --now kids-audio-server.service
fi

if [ $SCREEN = 1 ]; then
  echo "==> Setting up the screen…"
  sudo touch "$CONF"
  sudo sed -i '/^KAM_URL=/d' "$CONF"
  [ -z "$URL" ] || echo "KAM_URL=$URL" | sudo tee -a "$CONF" >/dev/null
  render kids-audio-kiosk.service
  render kids-audio-screen.service
  render kids-audio-power.service
  sudo install -D -m 755 "$APPDIR/deploy/screen-dark.sh" /usr/lib/systemd/system-shutdown/kids-audio-screen
  sudo systemctl daemon-reload
  sudo systemctl reenable kids-audio-kiosk.service kids-audio-screen.service kids-audio-power.service
  sudo systemctl restart kids-audio-screen.service kids-audio-power.service
  # Keep the user's sound service running without a login.
  sudo loginctl enable-linger "$RUN_USER"
  XDG_RUNTIME_DIR="/run/user/$RUN_UID" systemctl --user enable --now pipewire pipewire-pulse wireplumber || true
fi

echo
echo "Installed. Settings for this machine go in $CONF (see README)."
if [ $SERVER = 1 ]; then echo "  Check the server:  curl -s localhost:8080/api/status"; fi
if [ $SCREEN = 1 ]; then
  echo "  Choose a speaker:  ./deploy/set-audio-output.sh"
  echo "  Start the screen:  sudo systemctl restart kids-audio-kiosk   (also starts on boot)"
fi
