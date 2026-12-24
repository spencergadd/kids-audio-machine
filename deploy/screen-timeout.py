#!/usr/bin/env python3
"""Turn the touchscreen's backlight off when nobody has touched it for a while.

The touch that wakes the screen is not passed on to the player.
"""
import fcntl
import os
import select
import signal
import struct
import sys
import time
from pathlib import Path

EVIOCGRAB = 0x40044590
EVENT = struct.Struct("llHHi")
EV_KEY, BTN_TOUCH, ABS_MT_POSITION_X = 1, 330, 53


def find_touchscreen() -> str:
    for dev in sorted(Path("/sys/class/input").glob("event*")):
        words = (dev / "device/capabilities/abs").read_text().split()
        if int(words[-1], 16) >> ABS_MT_POSITION_X & 1:
            return f"/dev/input/{dev.name}"
    sys.exit("No touchscreen found")


def find_backlight() -> Path:
    for path in sorted(Path("/sys/class/backlight").glob("*")):
        return path
    sys.exit("This screen's backlight cannot be controlled")


def main() -> None:
    timeout = float(os.environ.get("KAM_SCREEN_OFF_MINUTES") or 5) * 60
    if timeout <= 0:
        print("Screen timeout is off")
        return

    light = find_backlight()
    brightness = light / "brightness"
    level = brightness.read_text().strip()
    if level == "0":
        level = (light / "max_brightness").read_text().strip()
        brightness.write_text(level)

    touch = os.open(find_touchscreen(), os.O_RDONLY | os.O_NONBLOCK)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print(f"Screen turns off after {timeout / 60:g} minutes", flush=True)

    lit = True
    grabbed = False
    last_touch = time.monotonic()
    try:
        while True:
            wait = max(0, last_touch + timeout - time.monotonic()) if lit else None
            if not select.select([touch], [], [], wait)[0]:
                level = brightness.read_text().strip()
                fcntl.ioctl(touch, EVIOCGRAB, 1)
                brightness.write_text("0")
                grabbed, lit = True, False
                continue

            data = os.read(touch, EVENT.size * 64)
            last_touch = time.monotonic()
            if not lit:
                brightness.write_text(level)
                lit = True
            lifted = any(
                (kind, code, value) == (EV_KEY, BTN_TOUCH, 0)
                for _, _, kind, code, value in EVENT.iter_unpack(data)
            )
            if grabbed and lifted:
                fcntl.ioctl(touch, EVIOCGRAB, 0)
                grabbed = False
    finally:
        brightness.write_text(level)


if __name__ == "__main__":
    main()
