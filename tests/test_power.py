"""Tests for deploy/power-helper.py. Nothing is really turned on or off."""
import http.client
import importlib.util
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path
from unittest import mock

_SPEC = importlib.util.spec_from_file_location(
    "power_helper", Path(__file__).parent.parent / "deploy" / "power-helper.py")
helper = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(helper)


class PowerHelper(unittest.TestCase):
    def setUp(self):
        self.httpd = HTTPServer(("127.0.0.1", 0), helper.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        patches = [mock.patch.object(helper, "power_off", return_value=True),
                   mock.patch.object(helper.Handler, "log_message")]
        self.power_off = patches[0].start()
        patches[1].start()
        for p in patches:
            self.addCleanup(p.stop)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def ask(self, method="POST", path="/off", origin=helper.PLAYER):
        conn = http.client.HTTPConnection(*self.httpd.server_address, timeout=5)
        conn.request(method, path, headers={"Origin": origin} if origin else {})
        response = conn.getresponse()
        body = response.read().decode()
        conn.close()
        return response.status, body

    def test_player_can_turn_off(self):
        status, body = self.ask()
        self.assertEqual(status, 200)
        self.assertIn("Good night", body)
        self.power_off.assert_called_once()

    def test_everything_else_is_refused(self):
        self.assertEqual(self.ask(origin="http://example.com")[0], 403)
        self.assertEqual(self.ask(origin=None)[0], 403)
        self.assertEqual(self.ask(path="/")[0], 404)
        self.assertEqual(self.ask(method="GET")[0], 404)
        self.assertEqual(self.ask(method="PUT")[0], 501)
        self.power_off.assert_not_called()

    def test_bluetooth(self):
        with mock.patch.object(helper, "bluetooth", return_value="on"), \
                mock.patch.object(helper, "set_bluetooth", return_value=True) as change:
            self.assertEqual(self.ask("GET", "/bluetooth"), (200, '{"bluetooth": "on"}'))
            for origin in (None, "http://example.com"):
                self.assertEqual(self.ask("GET", "/bluetooth", origin)[0], 403)
                self.assertEqual(self.ask("POST", "/bluetooth/off", origin)[0], 403)
            self.assertEqual(self.ask("POST", "/bluetooth/x")[0], 404)
            change.assert_not_called()
            self.assertEqual(self.ask("POST", "/bluetooth/off")[0], 200)
            change.assert_called_once_with(False)
            change.return_value = False
            self.assertEqual(self.ask("POST", "/bluetooth/on")[0], 500)
        self.power_off.assert_not_called()

    def test_no_speaker_set_up(self):
        with mock.patch.object(helper, "SPEAKER", Path("/nonexistent/x.service")), \
                mock.patch.object(helper, "set_bluetooth") as change:
            self.assertEqual(self.ask("GET", "/bluetooth"), (200, '{"bluetooth": null}'))
            self.assertEqual(self.ask("POST", "/bluetooth/on")[0], 500)
            change.assert_not_called()

    def test_failure_returns_to_the_player(self):
        self.power_off.return_value = False
        status, body = self.ask()
        self.assertEqual(status, 500)
        self.assertIn(helper.PLAYER + "/?kiosk", body)


if __name__ == "__main__":
    unittest.main()
