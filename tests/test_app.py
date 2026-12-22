"""End-to-end tests for the kids audio machine.

Runs against a throwaway music folder and data folder so it never touches
your real library. No external services, no network.

    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import io
import os
import tempfile
import unittest
from pathlib import Path

# Point the app at temp dirs BEFORE importing the app (config reads env at import).
_TMP = tempfile.mkdtemp(prefix="kam_test_")
_MUSIC = Path(_TMP) / "music"
_DATA = Path(_TMP) / "data"
_MUSIC.mkdir(parents=True)
_DATA.mkdir(parents=True)
os.environ["KAM_MUSIC_DIR"] = str(_MUSIC)
os.environ["KAM_DATA_DIR"] = str(_DATA)

from mutagen.id3 import ID3, TIT2, TPE1, TALB, APIC, ID3NoHeaderError  # noqa: E402
from PIL import Image  # noqa: E402

FRAME = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)


def _silent_mp3(path: Path, title, artist, album, embed_art=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(FRAME * 100)  # ~2.6s
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()
    tags.add(TIT2(encoding=3, text=title))
    tags.add(TPE1(encoding=3, text=artist))
    tags.add(TALB(encoding=3, text=album))
    if embed_art:
        buf = io.BytesIO()
        Image.new("RGB", (200, 200), (200, 80, 120)).save(buf, format="JPEG")
        tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="c", data=buf.getvalue()))
    tags.save(path)


# Build a tiny library: one with embedded art, one with a sidecar, one bare.
_silent_mp3(_MUSIC / "A" / "01 - Alpha Song.mp3", "Alpha Song", "Band A", "Album A", embed_art=True)
_silent_mp3(_MUSIC / "B" / "02 - Beta Tune.mp3", "Beta Tune", "Band B", "Album B")
_silent_mp3(_MUSIC / "C" / "03 - Gamma Jam.mp3", "Gamma Jam", "Band C", "Album C")
Image.new("RGB", (150, 150), (60, 160, 90)).save(_MUSIC / "C" / "cover.jpg", format="JPEG")

from server import create_app  # noqa: E402
from server.library import library  # noqa: E402


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.c = cls.app.test_client()

    def _all_tracks(self):
        return self.c.get("/api/suggested").get_json()

    def _find(self, title):
        for t in library.all():
            if t.title == title:
                return t.id
        raise AssertionError("track not found: " + title)

    # -- library + status --------------------------------------------------
    def test_01_library_scanned(self):
        self.assertEqual(len(library), 3)
        st = self.c.get("/api/status").get_json()
        self.assertEqual(st["tracks"], 3)

    def test_02_tags_parsed(self):
        titles = {t.title for t in library.all()}
        self.assertEqual(titles, {"Alpha Song", "Beta Tune", "Gamma Jam"})
        alpha = next(t for t in library.all() if t.title == "Alpha Song")
        self.assertEqual(alpha.artist, "Band A")
        self.assertGreater(alpha.duration, 0)
        self.assertTrue(alpha.has_embedded_art)

    # -- favorites ---------------------------------------------------------
    def test_03_favorites_flow(self):
        tid = self._find("Beta Tune")
        self.assertEqual(self.c.get("/api/favorites").get_json(), [])
        r = self.c.post("/api/favorites/" + tid)
        self.assertTrue(r.get_json()["is_favorite"])
        favs = self.c.get("/api/favorites").get_json()
        self.assertEqual([t["id"] for t in favs], [tid])
        self.assertTrue(favs[0]["is_favorite"])
        # remove
        self.c.delete("/api/favorites/" + tid)
        self.assertEqual(self.c.get("/api/favorites").get_json(), [])

    def test_04_favorite_unknown_track_404(self):
        self.assertEqual(self.c.post("/api/favorites/doesnotexist").status_code, 404)

    def test_05_suggested_excludes_favorites(self):
        tid = self._find("Gamma Jam")
        self.c.post("/api/favorites/" + tid)
        sug_ids = [t["id"] for t in self.c.get("/api/suggested").get_json()]
        self.assertNotIn(tid, sug_ids)
        self.c.delete("/api/favorites/" + tid)  # cleanup

    # -- search ------------------------------------------------------------
    def test_06_search(self):
        res = self.c.get("/api/search?q=beta").get_json()
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["title"], "Beta Tune")
        # multi-term AND
        self.assertEqual(len(self.c.get("/api/search?q=band+c").get_json()), 1)
        # empty query -> empty list
        self.assertEqual(self.c.get("/api/search?q=").get_json(), [])

    # -- artwork -----------------------------------------------------------
    def test_07_art_embedded(self):
        tid = self._find("Alpha Song")
        r = self.c.get("/api/art/" + tid + "?size=120")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "image/jpeg")
        img = Image.open(io.BytesIO(r.data))
        self.assertEqual(img.size, (120, 120))

    def test_08_art_sidecar_and_placeholder(self):
        for title in ("Gamma Jam", "Beta Tune"):  # sidecar, then placeholder
            tid = self._find(title)
            r = self.c.get("/api/art/" + tid)
            self.assertEqual(r.status_code, 200)
            img = Image.open(io.BytesIO(r.data))
            self.assertEqual(img.size[0], img.size[1])  # square

    def test_09_art_unknown_404(self):
        self.assertEqual(self.c.get("/api/art/nope").status_code, 404)

    # -- audio streaming + range -------------------------------------------
    def test_10_audio_full(self):
        tid = self._find("Alpha Song")
        r = self.c.get("/api/audio/" + tid)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "audio/mpeg")
        self.assertGreater(len(r.data), 1000)

    def test_11_audio_range(self):
        tid = self._find("Alpha Song")
        r = self.c.get("/api/audio/" + tid, headers={"Range": "bytes=0-99"})
        self.assertEqual(r.status_code, 206)
        self.assertEqual(len(r.data), 100)
        self.assertIn("Content-Range", r.headers)

    # -- play recording ----------------------------------------------------
    def test_12_played_increments(self):
        tid = self._find("Beta Tune")
        from server.store import store
        before = store.counts().get(tid, 0)
        self.assertEqual(self.c.post("/api/played/" + tid).status_code, 200)
        self.assertEqual(store.counts().get(tid, 0), before + 1)

    # -- static page -------------------------------------------------------
    def test_13_index_served(self):
        r = self.c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Favorites", r.data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
