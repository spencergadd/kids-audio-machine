#!/usr/bin/env python3
"""Whichever starts last plays: the kids' player (Chromium) or Spotify (Soloist)."""
import json
import os
import subprocess
import sys

SOLOIST = os.environ.get("KAM_SOLOIST", "/opt/soloist/soloist")
WS = ["--ws", "127.0.0.1:8091"]
PLAYER = "org.mpris.MediaPlayer2.Player"
PATH = "/org/mpris/MediaPlayer2"


class SpotifyState:
    """Follows Soloist's event lines and says when Spotify starts playing here."""

    def __init__(self):
        self.playing = False

    def started(self, line: str) -> bool:
        try:
            event = json.loads(line.split(" ", 1)[1])
        except (IndexError, ValueError):
            return False
        if event.get("type") != "playback_state" or event.get("status") == "buffering":
            return False
        before = self.playing
        self.playing = event.get("status") == "playing" and event.get("is_active", True)
        return self.playing and not before


def main() -> None:
    import dbus
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib

    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    spotify = SpotifyState()

    def pause_player():
        for name in bus.list_names():
            if name.startswith("org.mpris.MediaPlayer2.chromium"):
                try:
                    dbus.Interface(bus.get_object(name, PATH), PLAYER).Pause()
                    print("Spotify started: paused the player", flush=True)
                except dbus.DBusException as e:
                    print(f"Could not pause the player: {e}", flush=True)

    def player_changed(interface, changed, _invalidated):
        if changed.get("PlaybackStatus") == "Playing" and spotify.playing:
            print("Player started: pausing Spotify", flush=True)
            subprocess.Popen([SOLOIST, "ctl", "pause", *WS])

    bus.add_signal_receiver(
        player_changed, "PropertiesChanged", "org.freedesktop.DBus.Properties",
        path=PATH, arg0=PLAYER)

    trace = subprocess.Popen([SOLOIST, "ctl", "trace", *WS], stdout=subprocess.PIPE)
    pending = b""

    def on_event(fd, _condition):
        nonlocal pending
        data = os.read(fd, 65536)
        if not data:
            loop.quit()
            return False
        *lines, pending = (pending + data).split(b"\n")
        for line in lines:
            if spotify.started(line.decode(errors="replace")):
                pause_player()
        return True

    loop = GLib.MainLoop()
    GLib.io_add_watch(trace.stdout.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, on_event)
    try:
        loop.run()
    finally:
        trace.kill()
        trace.wait()
    sys.exit("Lost the connection to Soloist")


if __name__ == "__main__":
    main()
