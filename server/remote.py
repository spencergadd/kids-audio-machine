"""Remote control: passes commands to the kiosk, which is what plays the music.

The kiosk keeps a request open (`poll`) and gets each command as its answer. A
command is never kept for later: it runs right away or the sender gets an error.
"""
from __future__ import annotations

import threading
import time

POLL_SECONDS = 10.0      # how long a poll stays open
GONE_SECONDS = 15.0      # no word for this long: the kiosk is gone
ANSWER_SECONDS = 5.0     # how long the kiosk has to carry out a command


class RemoteError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class Remote:
    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._one_at_a_time = threading.Lock()
        self._kiosk: str | None = None
        self._last_seen = 0.0
        self._state: dict = {}
        self._state_order = 0.0
        self._command: dict | None = None
        self._result: dict | None = None
        self._next_id = 0

    def _connected(self) -> bool:
        return self._kiosk is not None and time.monotonic() - self._last_seen < GONE_SECONDS

    def _heard_from(self, kiosk: str, state: dict | None, order: float) -> bool:
        """The first kiosk keeps the role until it goes quiet."""
        if kiosk != self._kiosk:
            if self._connected():
                return False
            self._kiosk, self._state, self._state_order = kiosk, {}, 0.0
        self._last_seen = time.monotonic()
        if state is not None and order >= self._state_order:
            self._state, self._state_order = state, order
        return True

    # -- for the kiosk ----------------------------------------------------
    def poll(self, kiosk: str, state: dict | None, order: float) -> dict | None:
        with self._changed:
            if not self._heard_from(kiosk, state, order):
                raise RemoteError(409, "another kiosk is connected")
            self._changed.wait_for(lambda: self._command or self._kiosk != kiosk, POLL_SECONDS)
            if self._kiosk != kiosk:
                return None
            self._last_seen = time.monotonic()
            command, self._command = self._command, None
            return command

    def report(self, kiosk: str, state: dict | None, order: float, result: dict | None) -> None:
        with self._changed:
            if not self._heard_from(kiosk, state, order):
                raise RemoteError(409, "another kiosk is connected")
            if result is not None:
                self._result = result
                self._changed.notify_all()

    # -- for everyone else ------------------------------------------------
    def state(self) -> dict | None:
        with self._changed:
            return dict(self._state) if self._connected() else None

    def send(self, command: dict) -> None:
        with self._one_at_a_time, self._changed:
            if not self._connected():
                raise RemoteError(503, "the player is not connected")
            self._next_id += 1
            this = self._next_id
            self._command, self._result = {**command, "command_id": this}, None
            self._changed.notify_all()
            answered = self._changed.wait_for(
                lambda: self._result and self._result.get("command_id") == this, ANSWER_SECONDS)
            self._command = None
            if not answered:
                raise RemoteError(504, "the player did not answer")
            if not self._result.get("ok"):
                raise RemoteError(409, str(self._result.get("error") or "the player could not do that"))


remote = Remote()
