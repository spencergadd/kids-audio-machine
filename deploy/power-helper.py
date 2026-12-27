#!/usr/bin/env python3
"""Turns this machine or its Bluetooth off when the player's page asks. See the README."""
import json
import os
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PORT = 8090
SPEAKER = Path("/etc/systemd/system/kids-audio-bluetooth.service")
PLAYER = (os.environ.get("KAM_URL") or "http://127.0.0.1:8080").rstrip("/")
PAGE = """<!doctype html><meta charset="utf-8"><title>Kids Music</title>{head}
<style>html,body{{height:100%;margin:0}}body{{display:grid;place-content:center;text-align:center;
background:#000;color:#f1f0f5;font:700 28px system-ui,sans-serif;cursor:none}}div{{font-size:80px}}</style>
<div>{emoji}</div>{text}"""


def power_off() -> bool:
    return subprocess.run(["systemctl", "--no-block", "poweroff"]).returncode == 0


def bluetooth() -> str | None:
    """"on", "off", or None when no speaker is set up."""
    if not SPEAKER.exists():
        return None
    return "on" if subprocess.run(["systemctl", "-q", "is-active", "bluetooth"]).returncode == 0 else "off"


def set_bluetooth(on: bool) -> bool:
    """Lasts until the next restart."""
    command = ["systemctl", "start" if on else "stop", "bluetooth.service", SPEAKER.name]
    return subprocess.run(command).returncode == 0


class Handler(BaseHTTPRequestHandler):
    def from_player(self) -> bool:
        # Browsers send Origin with these requests, so other websites are refused.
        if self.headers.get("Origin") == PLAYER:
            return True
        self.send_error(403)
        return False

    def do_GET(self):
        if not self.from_player():
            return
        if self.path != "/bluetooth":
            self.send_error(404)
            return
        self.reply_bluetooth(200)

    def do_POST(self):
        if not self.from_player():
            return
        if self.path in ("/bluetooth/on", "/bluetooth/off"):
            worked = bluetooth() is not None and set_bluetooth(self.path.endswith("/on"))
            self.reply_bluetooth(200 if worked else 500)
        elif self.path != "/off":
            self.send_error(404)
        elif power_off():
            self.reply(200, PAGE.format(head="", emoji="🌙", text="Good night!"))
        else:
            head = f'<meta http-equiv="refresh" content="4;url={PLAYER}/?kiosk">'
            self.reply(500, PAGE.format(head=head, emoji="🤔", text="That didn't work."))

    def reply_bluetooth(self, status: int) -> None:
        self.reply(status, json.dumps({"bluetooth": bluetooth()}), "application/json")

    def reply(self, status: int, page: str, kind: str = "text/html; charset=utf-8") -> None:
        body = page.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Access-Control-Allow-Origin", PLAYER)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
