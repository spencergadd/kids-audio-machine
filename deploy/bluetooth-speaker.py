#!/usr/bin/env python3
"""Play through a Bluetooth speaker.

  sudo ./bluetooth-speaker.py pair NAME   pair with a speaker whose name contains NAME
  ./bluetooth-speaker.py run              keep the paired speaker connected (the service)
"""
import sys
import time

import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

BLUEZ = "org.bluez"
DEVICE = "org.bluez.Device1"
AUDIO_SINK = "0000110b-0000-1000-8000-00805f9b34fb"
AGENT_PATH = "/kidsaudio/agent"
PAIR_MINUTES = 20
SEARCH_SECONDS, VISIBLE_SECONDS = 10, 20   # searching makes this machine harder to find
CHECK_SECONDS = 15
MAX_WAIT_SECONDS = 300


def interface(bus, path, name):
    return dbus.Interface(bus.get_object(BLUEZ, path), name)


def devices(bus):
    objects = interface(bus, "/", "org.freedesktop.DBus.ObjectManager").GetManagedObjects()
    return {path: found[DEVICE] for path, found in objects.items() if DEVICE in found}


class Agent(dbus.service.Object):
    """Accepts pairing while `pair` runs. Speakers have no code to type."""

    @dbus.service.method("org.bluez.Agent1", in_signature="ou", out_signature="")
    def RequestConfirmation(self, device, passkey):
        pass

    @dbus.service.method("org.bluez.Agent1", in_signature="o", out_signature="")
    def RequestAuthorization(self, device):
        pass

    @dbus.service.method("org.bluez.Agent1", in_signature="os", out_signature="")
    def AuthorizeService(self, device, uuid):
        pass

    @dbus.service.method("org.bluez.Agent1", in_signature="", out_signature="")
    def Release(self):
        pass

    @dbus.service.method("org.bluez.Agent1", in_signature="", out_signature="")
    def Cancel(self):
        pass


def pair(bus, wanted: str) -> int:
    adapter = interface(bus, "/org/bluez/hci0", "org.bluez.Adapter1")
    Agent(bus, AGENT_PATH)
    manager = interface(bus, "/org/bluez", "org.bluez.AgentManager1")
    manager.RegisterAgent(AGENT_PATH, "NoInputNoOutput")
    manager.RequestDefaultAgent(AGENT_PATH)
    settings = interface(bus, "/org/bluez/hci0", "org.freedesktop.DBus.Properties")
    for name, value in {"Pairable": True, "DiscoverableTimeout": dbus.UInt32(0), "Discoverable": True}.items():
        settings.Set("org.bluez.Adapter1", name, value)
    adapter.SetDiscoveryFilter({"Transport": "bredr"})
    already = {p for p, d in devices(bus).items() if d.get("Paired")}
    print(f"Looking for a speaker called \"{wanted}\" for {PAIR_MINUTES} minutes", flush=True)

    loop = GLib.MainLoop()
    seen, result, strangers = set(), [], {}
    start = time.monotonic()
    searching = False

    def finish(code):
        result.append(code)
        loop.quit()

    def paired(path, name):
        interface(bus, path, "org.freedesktop.DBus.Properties").Set(DEVICE, "Trusted", True)
        print(f"Paired with {name}", flush=True)
        finish(0)

    def search(on):
        nonlocal searching
        if on != searching:
            (adapter.StartDiscovery if on else adapter.StopDiscovery)()
            searching = on

    def look():
        for path, device in devices(bus).items():
            name = str(device.get("Name", ""))
            if name and name not in seen:
                seen.add(name)
                print(f"Nearby: {name}", flush=True)
            match = wanted.lower() in name.lower()
            if device.get("Paired") and match:          # paired from the speaker's side
                search(False)
                paired(path, name)
                return False
            if device.get("Paired") and path not in already:
                if time.monotonic() - strangers.setdefault(path, time.monotonic()) > 20:
                    print(f"Removing {name or path}: not the speaker", flush=True)
                    adapter.RemoveDevice(path)
            elif match and ("RSSI" in device or device.get("Connected")):
                search(False)
                print(f"Found {name}, pairing", flush=True)

                def failed(error):
                    print(f"Pairing failed, still looking: {error}", flush=True)
                    GLib.timeout_add_seconds(2, look)

                interface(bus, path, DEVICE).Pair(
                    reply_handler=lambda: paired(path, name), error_handler=failed, timeout=60)
                return False
        elapsed = time.monotonic() - start
        if elapsed > PAIR_MINUTES * 60:
            print("Not found", flush=True)
            finish(1)
            return False
        search(elapsed % (SEARCH_SECONDS + VISIBLE_SECONDS) < SEARCH_SECONDS)
        return True

    GLib.timeout_add_seconds(2, look)
    try:
        loop.run()
    finally:
        settings.Set("org.bluez.Adapter1", "Discoverable", False)
    return result[0]


def run(bus) -> None:
    wait, next_try = CHECK_SECONDS, 0.0
    connected = False
    while True:
        speakers = {p: d for p, d in devices(bus).items() if d.get("Trusted") and d.get("Paired")}
        now = any(d.get("Connected") for d in speakers.values())
        if now != connected:
            print("Speaker connected" if now else "Speaker disconnected", flush=True)
            connected, wait, next_try = now, CHECK_SECONDS, time.monotonic()
        if not connected and time.monotonic() >= next_try:
            for path in speakers:
                try:
                    interface(bus, path, DEVICE).ConnectProfile(AUDIO_SINK, timeout=30)
                    break
                except dbus.DBusException as e:
                    print(f"Could not connect, trying again in {wait} s: {e.get_dbus_message()}", flush=True)
            next_try = time.monotonic() + wait
            wait = min(wait * 2, MAX_WAIT_SECONDS)
        time.sleep(5)


if __name__ == "__main__":
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    system = dbus.SystemBus()
    if len(sys.argv) == 3 and sys.argv[1] == "pair":
        sys.exit(pair(system, sys.argv[2]))
    if sys.argv[1:] == ["run"]:
        run(system)
    sys.exit(__doc__)
