#!/bin/sh
# systemd runs this at the very end of a shutdown: leave the screen dark, not glowing.
[ "$1" = poweroff ] || [ "$1" = halt ] || exit 0
for light in /sys/class/backlight/*/brightness; do
  [ ! -e "$light" ] || echo 0 > "$light"
done
