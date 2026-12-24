"""Persistent state: favorites, playlists and play history.

Stored as small JSON files in DATA_DIR. Writes are atomic (write temp +
rename) and guarded by a lock so concurrent requests cannot corrupt them.
"""
from __future__ import annotations

import json
import os
import secrets
import tempfile
import threading
import time
from pathlib import Path

from . import config

_lock = threading.RLock()

# Rows of the home screen, in their usual order.
HOME_ROWS = ("playlists", "favorites", "suggested")


def _load(path: Path, default):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def _save_atomic(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


class Store:
    def __init__(self) -> None:
        self._fav_path = config.DATA_DIR / "favorites.json"
        self._playlist_path = config.DATA_DIR / "playlists.json"
        self._layout_path = config.DATA_DIR / "layout.json"
        self._play_path = config.DATA_DIR / "playcounts.json"

    # -- favorites (ordered list of track ids) -----------------------------

    def favorites(self) -> list[str]:
        with _lock:
            data = _load(self._fav_path, {"favorites": []})
            return list(data.get("favorites", []))

    def is_favorite(self, track_id: str) -> bool:
        return track_id in self.favorites()

    def add_favorite(self, track_id: str) -> list[str]:
        with _lock:
            favs = self.favorites()
            if track_id not in favs:
                favs.append(track_id)
                _save_atomic(self._fav_path, {"favorites": favs})
            return favs

    def remove_favorite(self, track_id: str) -> list[str]:
        with _lock:
            favs = [f for f in self.favorites() if f != track_id]
            _save_atomic(self._fav_path, {"favorites": favs})
            return favs

    def set_favorites(self, ids: list[str]) -> list[str]:
        """Replace the whole ordered list (used for reordering)."""
        with _lock:
            seen, ordered = set(), []
            for tid in ids:
                if tid not in seen:
                    seen.add(tid)
                    ordered.append(tid)
            _save_atomic(self._fav_path, {"favorites": ordered})
            return ordered

    # -- playlists: {"id", "name", "emoji", "tracks": [track ids]} ----------

    def playlists(self) -> list[dict]:
        with _lock:
            return _load(self._playlist_path, {"playlists": []})["playlists"]

    def add_playlist(self, name: str, emoji: str) -> dict:
        with _lock:
            playlist = {"id": secrets.token_hex(4), "name": name, "emoji": emoji, "tracks": []}
            _save_atomic(self._playlist_path, {"playlists": self.playlists() + [playlist]})
            return playlist

    def delete_playlist(self, playlist_id: str) -> bool:
        with _lock:
            before = self.playlists()
            after = [p for p in before if p["id"] != playlist_id]
            if len(after) == len(before):
                return False
            _save_atomic(self._playlist_path, {"playlists": after})
            return True

    def _change_playlist(self, playlist_id: str, change) -> bool:
        with _lock:
            playlists = self.playlists()
            for playlist in playlists:
                if playlist["id"] == playlist_id:
                    change(playlist)
                    _save_atomic(self._playlist_path, {"playlists": playlists})
                    return True
            return False

    def rename_playlist(self, playlist_id: str, name: str, emoji: str) -> bool:
        return self._change_playlist(playlist_id, lambda p: p.update(name=name, emoji=emoji))

    def set_in_playlist(self, playlist_id: str, track_id: str, included: bool) -> bool:
        def change(playlist):
            if not included:
                playlist["tracks"] = [t for t in playlist["tracks"] if t != track_id]
            elif track_id not in playlist["tracks"]:
                playlist["tracks"].append(track_id)
        return self._change_playlist(playlist_id, change)

    # -- home screen: ordered [{"id", "show"}] ------------------------------

    def layout(self) -> list[dict]:
        rows = _load(self._layout_path, {"rows": []})["rows"]
        saved = {r["id"] for r in rows}
        return rows + [{"id": r, "show": True} for r in HOME_ROWS if r not in saved]

    def set_layout(self, rows: list[dict]) -> None:
        with _lock:
            _save_atomic(self._layout_path, {"rows": rows})

    # -- play history ------------------------------------------------------

    def _play_data(self) -> dict:
        return _load(self._play_path, {"counts": {}, "last": {}})

    def record_play(self, track_id: str) -> None:
        with _lock:
            data = self._play_data()
            counts = data.setdefault("counts", {})
            last = data.setdefault("last", {})
            counts[track_id] = int(counts.get(track_id, 0)) + 1
            last[track_id] = int(time.time())
            _save_atomic(self._play_path, data)

    def counts(self) -> dict[str, int]:
        return dict(self._play_data().get("counts", {}))

    def last_played(self) -> dict[str, int]:
        return dict(self._play_data().get("last", {}))


store = Store()
