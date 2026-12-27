#!/usr/bin/env bash
# Turn the picture and the touch upside down, for a Pi mounted the other way up:
#
#   ./deploy/flip-screen.sh on      (or: off)
#
# Restart the Pi afterwards.
set -euo pipefail

CONF=/etc/default/kids-audio
RULE=/etc/udev/rules.d/90-kids-audio-flip.rules
BOOT=/boot/firmware/cmdline.txt

case "${1:-}" in on|off) ;; *) sed -n '2,6s/^# \{0,1\}//p' "$0"; exit 1 ;; esac

sudo touch "$CONF"
sudo sed -i '/^KAM_SCREEN_FLIP=/d' "$CONF"
sudo rm -f "$RULE"
[ ! -f "$BOOT" ] || sudo sed -i 's/ fbcon=rotate:2//' "$BOOT"
if [ "$1" = on ]; then
  command -v wlr-randr >/dev/null || sudo apt-get install -y wlr-randr
  echo KAM_SCREEN_FLIP=1 | sudo tee -a "$CONF" >/dev/null
  echo 'ENV{ID_INPUT_TOUCHSCREEN}=="1", ENV{LIBINPUT_CALIBRATION_MATRIX}="-1 0 1 0 -1 1"' | sudo tee "$RULE" >/dev/null
  # Startup text
  [ ! -f "$BOOT" ] || sudo sed -i '1s/[[:space:]]*$/ fbcon=rotate:2/' "$BOOT"
fi
echo "Flip is $1. Restart to apply it: sudo reboot"
