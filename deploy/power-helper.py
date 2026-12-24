#!/usr/bin/env python3
"""Turns this machine off when the player's page asks. See "Turning the Pi off" in the README."""
import os
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = 8090
PLAYER = (os.environ.get("KAM_URL") or "http://127.0.0.1:8080").rstrip("/")
PAGE = """<!doctype html><meta charset="utf-8"><title>Kids Music</title>{head}
<style>html,body{{height:100%;margin:0}}body{{display:grid;place-content:center;text-align:center;
background:#000;color:#f1f0f5;font:700 28px system-ui,sans-serif;cursor:none}}div{{font-size:80px}}</style>
<div>{emoji}</div>{text}"""


def power_off() -> bool:
    return subprocess.run(["systemctl", "--no-block", "poweroff"]).returncode == 0


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        # Browsers always send Origin with a POST, so other websites are refused.
        if self.path != "/off" or self.headers.get("Origin") != PLAYER:
            self.send_error(403)
            return
        if power_off():
            self.reply(200, PAGE.format(head="", emoji="🌙", text="Good night!"))
        else:
            head = f'<meta http-equiv="refresh" content="4;url={PLAYER}/?kiosk">'
            self.reply(500, PAGE.format(head=head, emoji="🤔", text="That didn't work."))

    def reply(self, status: int, page: str) -> None:
        body = page.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
