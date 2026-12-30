"""Tests for remote control, with a pretend kiosk."""
from __future__ import annotations

import shutil
import threading
import time
import unittest
from unittest import mock

import test_app  # noqa: F401  (sets up the throwaway music folder first)
from server import config, create_app, remote as remote_module
from server.library import library
from server.remote import Remote
from server.store import store


class RemoteTests(unittest.TestCase):
    def setUp(self):
        self.remote = Remote()
        for patch in (mock.patch("server.routes.remote", self.remote),
                      mock.patch.object(remote_module, "POLL_SECONDS", 0.3),
                      mock.patch.object(remote_module, "ANSWER_SECONDS", 0.6)):
            patch.start()
            self.addCleanup(patch.stop)
        self.app = create_app()
        self.c = self.app.test_client()
        self.song = next(t for t in library.all() if t.title == "Beta Tune")
        self.got = []
        self.stop = threading.Event()
        self.addCleanup(self.stop.set)

    def _kiosk_message(self, path, kiosk="pi", ip="127.0.0.1", **extra):
        body = {"kiosk": kiosk, "order": time.time(), "state": None, **extra}
        return self.app.test_client().post(
            "/api/remote/kiosk/" + path, json=body, environ_base={"REMOTE_ADDR": ip})

    def _start_kiosk(self, answer=lambda command: {"ok": True}, state=None):
        """A kiosk that notes each command and answers it. `answer` may return None: no answer."""
        state = state or {"playing": True, "song_id": self.song.id, "volume": 55}
        self._kiosk_message("state", state=state)

        def loop():
            while not self.stop.is_set():
                command = self._kiosk_message("poll", state=state).get_json()["command"]
                if command:
                    self.got.append(command)
                    result = answer(command)
                    if result:
                        self._kiosk_message("state", state=state,
                                            result={"command_id": command["command_id"], **result})

        thread = threading.Thread(target=loop, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(self.stop.set)

    def _send(self, **command):
        r = self.c.post("/api/remote", json=command)
        return r.status_code, r.get_json()

    def test_state(self):
        self.assertEqual(self.c.get("/api/remote/state").get_json(),
                         {"connected": False, "state": None, "song": None, "volume": None})
        self._start_kiosk()
        state = self.c.get("/api/remote/state").get_json()
        self.assertEqual((state["connected"], state["state"], state["volume"]), (True, "playing", 55))
        self.assertEqual(state["song"]["title"], "Beta Tune")

    def test_idle_state(self):
        self._start_kiosk(state={"playing": False, "song_id": None, "volume": 80})
        state = self.c.get("/api/remote/state").get_json()
        self.assertEqual((state["state"], state["song"]), ("idle", None))

    def test_commands_reach_the_kiosk(self):
        self._start_kiosk()
        for action in ("play", "pause", "next", "previous"):
            status, body = self._send(action=action)
            self.assertEqual((status, body["ok"]), (200, True))
        self.assertEqual(self._send(action="volume", percent=0)[0], 200)
        self.assertEqual(self._send(action="play_song", id=self.song.id)[0], 200)
        self.assertEqual([c["action"] for c in self.got],
                         ["play", "pause", "next", "previous", "volume", "play_tracks"])
        self.assertEqual(self.got[4]["percent"], 0)
        self.assertEqual([t["title"] for t in self.got[5]["tracks"]], ["Beta Tune"])

    def test_playlist(self):
        self._start_kiosk()
        playlist = store.add_playlist("Remote", "🎵")
        self.addCleanup(store.delete_playlist, playlist["id"])
        self.assertEqual(self._send(action="play_playlist", id=playlist["id"])[0], 409)
        titles = ["Gamma Jam", "Alpha Song"]
        for title in titles:
            track = next(t for t in library.all() if t.title == title)
            store.set_in_playlist(playlist["id"], track.id, True)
        self.assertEqual(self._send(action="play_playlist", id=playlist["id"])[0], 200)
        self.assertEqual([t["title"] for t in self.got[-1]["tracks"]], titles)

    def test_face(self):
        self._start_kiosk()
        for mood in ("listening", "processing", "responding", "idle"):
            self.assertEqual(self._send(action="face", mood=mood)[0], 200)
            self.assertEqual((self.got[-1]["action"], self.got[-1]["mood"]), ("face", mood))
        self.assertEqual(self._send(action="face", mood="angry")[0], 400)
        self.assertEqual(self._send(action="face")[0], 400)

    def test_shuffle(self):
        self._start_kiosk()
        everything = sorted(t.id for t in library.all())
        with mock.patch("server.routes.random.shuffle", side_effect=list.reverse) as shuffled:
            self.assertEqual(self._send(action="shuffle")[0], 200)
            shuffled.assert_called_once()
        self.assertEqual(self.got[-1]["action"], "play_tracks")
        self.assertEqual(sorted(t["id"] for t in self.got[-1]["tracks"]), everything)
        self.assertEqual([t["id"] for t in self.got[-1]["tracks"]], [t.id for t in library.all()][::-1])

        playlist = store.add_playlist("Mixed", "🎵")
        self.addCleanup(store.delete_playlist, playlist["id"])
        self.assertEqual(self._send(action="shuffle", id=playlist["id"])[0], 409)
        ids = everything[:2]
        for track_id in ids:
            store.set_in_playlist(playlist["id"], track_id, True)
        self.assertEqual(self._send(action="shuffle", id=playlist["id"])[0], 200)
        self.assertEqual(sorted(t["id"] for t in self.got[-1]["tracks"]), ids)
        self.assertEqual(len(store.playlists()[-1]["tracks"]), 2)

    def test_mistakes_never_reach_the_kiosk(self):
        self._start_kiosk()
        for command in ({}, {"action": "dance"}, {"action": "volume"}, {"action": "volume", "percent": 101},
                        {"action": "volume", "percent": -1}, {"action": "volume", "percent": "50"},
                        {"action": "volume", "percent": True}, {"action": ["play"]}):
            self.assertEqual(self._send(**command)[0], 400, command)
        self.assertEqual(self.c.post("/api/remote", json=["play"]).status_code, 400)
        self.assertEqual(self.c.post("/api/remote", data='{"action": "play"}').status_code, 400)
        for command in ({"action": "play_song", "id": "nope"}, {"action": "play_song"},
                        {"action": "play_playlist", "id": "nope"}, {"action": "play_playlist"},
                        {"action": "shuffle", "id": "nope"}, {"action": "shuffle", "id": None}):
            self.assertEqual(self._send(**command)[0], 404, command)
        self.assertEqual(self.got, [])

    def test_hidden_songs(self):
        """A song is unplayable as soon as its folder, or one above it, is hidden."""
        self._start_kiosk()
        folder = config.MUSIC_DIR / "Later"
        test_app._silent_mp3(folder / "Sub" / "a.mp3", "Later Hidden", "X", "Y")
        self.addCleanup(library.scan)
        self.addCleanup(shutil.rmtree, folder)
        library.scan()
        song = next(t for t in library.all() if t.title == "Later Hidden")
        self.assertEqual(self._send(action="play_song", id=song.id)[0], 200)
        (folder / ".nokids").touch()
        self.assertEqual(self._send(action="play_song", id=song.id)[0], 404)
        library.scan()
        self.assertEqual(self._send(action="play_song", id=song.id)[0], 404)
        self.assertEqual(len(self.got), 1)

    def test_no_kiosk_means_an_error_and_nothing_saved(self):
        self.assertEqual(self._send(action="play")[0], 503)
        self._start_kiosk()
        time.sleep(0.4)
        self.assertEqual(self.got, [])

    def test_silent_kiosk(self):
        self._kiosk_message("state")                     # there, but not listening
        self.assertEqual(self._send(action="play")[0], 504)
        self.assertIsNone(self._kiosk_message("poll").get_json()["command"])

    def test_kiosk_goes_away(self):
        self._kiosk_message("state")
        with mock.patch.object(remote_module, "GONE_SECONDS", 0):
            self.assertFalse(self.c.get("/api/remote/state").get_json()["connected"])
            self.assertEqual(self._send(action="play")[0], 503)

    def test_kiosk_reports_a_problem(self):
        self._start_kiosk(answer=lambda c: {"ok": False, "error": "no song is loaded"})
        self.assertEqual(self._send(action="play"), (409, {"error": "no song is loaded"}))

    def test_only_one_kiosk(self):
        self._start_kiosk()
        self.assertEqual(self._kiosk_message("poll", kiosk="other tab").status_code, 409)
        self.assertEqual(self._kiosk_message("state", kiosk="other tab").status_code, 409)
        with mock.patch.object(config, "KIOSK_IPS", {"192.0.2.1"}):
            self.assertEqual(self._kiosk_message("state", ip="192.0.2.9").status_code, 403)
            self.assertEqual(self._kiosk_message("state", ip="192.0.2.1").status_code, 200)

    def test_older_state_does_not_win(self):
        self._kiosk_message("state", order=20, state={"volume": 20})
        self._kiosk_message("state", order=10, state={"volume": 10})
        self.assertEqual(self.c.get("/api/remote/state").get_json()["volume"], 20)

    def test_bad_kiosk_messages(self):
        for body in ({}, [], {"kiosk": "pi"}, {"kiosk": "pi", "order": "x"},
                     {"kiosk": "pi", "order": 1, "state": "loud"}):
            self.assertEqual(self.c.post("/api/remote/kiosk/state", json=body).status_code, 400, body)


if __name__ == "__main__":
    unittest.main()
