"""Tests for how deploy/spotify-handoff.py reads Soloist's events."""
import importlib.util
import json
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "spotify_handoff", Path(__file__).parent.parent / "deploy" / "spotify-handoff.py")
handoff = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(handoff)


def event(status, active=True, kind="playback_state"):
    return "1747654321000 " + json.dumps({"type": kind, "status": status, "is_active": active})


class SpotifyState(unittest.TestCase):
    def setUp(self):
        self.state = handoff.SpotifyState()

    def test_only_the_start_counts(self):
        steps = [("idle", False), ("playing", True), ("playing", False), ("buffering", False),
                 ("playing", False), ("paused", False), ("playing", True)]
        for status, expected in steps:
            self.assertEqual(self.state.started(event(status)), expected, status)

    def test_playing_on_another_device_is_ignored(self):
        self.assertFalse(self.state.started(event("playing", active=False)))
        self.assertTrue(self.state.started(event("playing")))

    def test_other_lines_are_ignored(self):
        for line in ("", "connected", "123 not json", event("playing", kind="volume_changed")):
            self.assertFalse(self.state.started(line), line)
        self.assertFalse(self.state.playing)


if __name__ == "__main__":
    unittest.main()
