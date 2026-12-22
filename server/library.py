"""Scan the music folder and read tags from each .mp3.

The library is held in memory as a dict of {track_id: Track}. A rescan is
cheap for a few thousand files and can be triggered from the API, so new
songs appear without restarting the service.
"""
from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, asdict
from pathlib import Path

from mutagen import File as MutagenFile
from mutagen.id3 import ID3

from . import config


@dataclass(frozen=True)
class Track:
    id: str
    rel_path: str        # path relative to MUSIC_DIR (stable id source)
    title: str
    artist: str
    album: str
    duration: float      # seconds, 0.0 if unknown
    has_embedded_art: bool

    def to_dict(self) -> dict:
        d = asdict(self)
        # The UI never needs the on-disk path; keep it server-side only.
        d.pop("rel_path", None)
        return d


def _track_id(rel_path: str) -> str:
    return hashlib.sha1(rel_path.encode("utf-8")).hexdigest()[:16]


def _clean(value: str | None) -> str:
    return value.strip() if value and value.strip() else ""


def _title_from_filename(path: Path) -> str:
    # "03 - The Wheels on the Bus.mp3" -> "The Wheels on the Bus"
    stem = path.stem
    for sep in (" - ", "_-_", "-"):
        if sep in stem:
            head, _, tail = stem.partition(sep)
            if head.strip().isdigit():
                return tail.strip() or stem
    return stem


def _read_one(path: Path, music_dir: Path) -> Track | None:
    try:
        rel_path = str(path.relative_to(music_dir))
    except ValueError:
        return None

    title = artist = album = ""
    duration = 0.0
    has_art = False

    try:
        audio = MutagenFile(path)
        if audio is not None:
            if audio.info is not None:
                duration = float(getattr(audio.info, "length", 0.0) or 0.0)
            tags = audio.tags
            if tags is not None:
                title = _clean(_first(tags, "TIT2", "title"))
                artist = _clean(_first(tags, "TPE1", "artist"))
                album = _clean(_first(tags, "TALB", "album"))
                has_art = _has_embedded_art(tags)
    except Exception:
        # Corrupt or unusual file: fall back to filename, still playable.
        pass

    if not title:
        title = _title_from_filename(path)
    if not artist:
        artist = "Unknown"
    if not album:
        album = artist

    return Track(
        id=_track_id(rel_path),
        rel_path=rel_path,
        title=title,
        artist=artist,
        album=album,
        duration=round(duration, 1),
        has_embedded_art=has_art,
    )


def _first(tags, id3_key: str, easy_key: str):
    """Read a tag whether `tags` is an ID3 object or an easy-style dict."""
    # ID3 frames (full MP3 tags)
    try:
        frame = tags.get(id3_key)
        if frame is not None:
            text = getattr(frame, "text", None)
            if text:
                return str(text[0])
    except Exception:
        pass
    # Easy/dict-style
    try:
        value = tags.get(easy_key)
        if value:
            return str(value[0]) if isinstance(value, list) else str(value)
    except Exception:
        pass
    return None


def _has_embedded_art(tags) -> bool:
    try:
        if isinstance(tags, ID3) or hasattr(tags, "getall"):
            return bool(tags.getall("APIC"))
    except Exception:
        pass
    try:
        return bool(getattr(tags, "pictures", None))  # FLAC-style, harmless
    except Exception:
        return False


class Library:
    """Thread-safe in-memory index of the music folder."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._tracks: dict[str, Track] = {}

    def scan(self) -> int:
        music_dir = config.MUSIC_DIR
        found: dict[str, Track] = {}
        if music_dir.exists():
            for path in sorted(music_dir.rglob("*")):
                if not path.is_file():
                    continue
                if path.suffix.lower() not in config.AUDIO_EXTENSIONS:
                    continue
                track = _read_one(path, music_dir)
                if track is not None:
                    found[track.id] = track
        with self._lock:
            self._tracks = found
        return len(found)

    def all(self) -> list[Track]:
        with self._lock:
            return list(self._tracks.values())

    def get(self, track_id: str) -> Track | None:
        with self._lock:
            return self._tracks.get(track_id)

    def path_for(self, track_id: str) -> Path | None:
        track = self.get(track_id)
        if track is None:
            return None
        return config.MUSIC_DIR / track.rel_path

    def __len__(self) -> int:
        with self._lock:
            return len(self._tracks)


# Singleton used across the app.
library = Library()
