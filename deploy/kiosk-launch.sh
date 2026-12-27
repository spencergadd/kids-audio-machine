#!/usr/bin/env bash
# Launch Chromium in kiosk mode. It opens a waiting page, which switches to the
# player as soon as the server answers.
# Run by cage (see kids-audio-kiosk.service). Edit the URL/flags here.
set -euo pipefail

URL="${KAM_URL:-http://127.0.0.1:8080}"
WAITING="file://$(cd "$(dirname "$0")" && pwd)/waiting.html#$URL"

# Chromium's package/binary name varies across Raspberry Pi OS releases.
BROWSER=""
for cand in chromium-browser chromium chromium-browser-stable google-chrome; do
  if command -v "$cand" >/dev/null 2>&1; then BROWSER="$cand"; break; fi
done
if [ -z "$BROWSER" ]; then
  echo "No Chromium/Chrome binary found. Install with: sudo apt install -y chromium-browser" >&2
  exit 1
fi

# See flip-screen.sh.
if [ "${KAM_SCREEN_FLIP:-}" = 1 ]; then
  wlr-randr --output "$(wlr-randr | awk 'NR == 1 { print $1 }')" --transform 180 || true
fi

# A fresh, throwaway profile keeps the kiosk clean between boots.
PROFILE="$(mktemp -d)"
trap 'rm -rf "$PROFILE"' EXIT

exec "$BROWSER" \
  --kiosk "$WAITING" \
  --user-data-dir="$PROFILE" \
  --ozone-platform=wayland \
  --enable-features=OverlayScrollbar \
  --autoplay-policy=no-user-gesture-required \
  --noerrdialogs \
  --disable-infobars \
  --disable-translate \
  --disable-pinch \
  --overscroll-history-navigation=0 \
  --check-for-update-interval=31536000 \
  --disable-session-crashed-bubble \
  --disable-features=TranslateUI
