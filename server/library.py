"""Scan the music folder and read tags from each audio file.

The library is held in memory as a dict of {track_id: Track}. A rescan is
cheap because unchanged files are not re-read. It can be triggered from the API
or run on a timer, so new songs appear without restarting the service.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from dataclasses import dataclass, asdict
from pathlib import Path

from mutagen import File as MutagenFile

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


# Some albums include blank tracks between songs.
_SILENCE = re.compile(r"^[\[(]?silence[\])]?$", re.IGNORECASE)


def _title_from_filename(path: Path) -> str:
    # "03 - The Wheels on the Bus.mp3" -> "The Wheels on the Bus"
    stem = path.stem
    numbered = re.match(r"\d+\.\s+(.+)", stem)
    if numbered:
        return numbered[1]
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
                title = _clean(_first(tags, "TIT2", "title", "\xa9nam"))
                artist = _clean(_first(tags, "TPE1", "artist", "\xa9ART"))
                album = _clean(_first(tags, "TALB", "album", "\xa9alb"))
            has_art = embedded_art(audio) is not None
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


def _first(tags, *keys: str) -> str | None:
    """First non-empty value among `keys`, for ID3, Vorbis and MP4 tags."""
    for key in keys:
        try:
            value = tags.get(key)
        except Exception:
            continue
        value = getattr(value, "text", value)  # ID3 frames keep it in .text
        if isinstance(value, (list, tuple)):
            value = value[0] if value else None
        if value:
            return str(value)
    return None


def embedded_art(audio) -> bytes | None:
    """The cover stored inside an audio file, preferring the front cover."""
    tags = audio.tags
    if hasattr(tags, "getall"):                      # mp3
        pictures = tags.getall("APIC")
    else:
        pictures = getattr(audio, "pictures", None)  # flac
    if pictures:
        return min(pictures, key=lambda p: p.type != 3).data
    if tags and "covr" in tags:                      # m4a
        return bytes(tags["covr"][0])
    return None


def _audio_files(music_dir: Path):
    for folder, subfolders, names in os.walk(music_dir):
        if config.HIDE_MARKER in names:
            subfolders.clear()
            continue
        subfolders.sort()
        for name in sorted(names):
            if Path(name).suffix.lower() in config.AUDIO_TYPES and not name.startswith("._"):
                yield Path(folder) / name


class Library:
    """Thread-safe in-memory index of the music folder."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._scan_lock = threading.Lock()
        self._tracks: dict[str, Track] = {}
        self._seen: dict[Path, tuple[tuple[int, int], Track]] = {}

    def scan(self) -> int:
        music_dir = config.MUSIC_DIR
        with self._scan_lock:
            seen = {}
            for path in _audio_files(music_dir):
                try:
                    info = path.stat()
                except OSError:
                    continue
                version = (info.st_mtime_ns, info.st_size)
                known = self._seen.get(path)
                if known and known[0] == version:
                    seen[path] = known
                    continue
                track = _read_one(path, music_dir)
                if track is not None:
                    seen[path] = (version, track)
            self._seen = seen
            found = {t.id: t for _, t in seen.values() if not _SILENCE.match(t.title)}
        with self._lock:
            self._tracks = found
        return len(found)

    def scan_every(self, minutes: float) -> None:
        """Rescan in the background for as long as the process runs."""
        def loop() -> None:
            while True:
                time.sleep(minutes * 60)
                try:
                    self.scan()
                except Exception as exc:
                    print(f"rescan failed: {exc}", flush=True)

        threading.Thread(target=loop, daemon=True, name="rescan").start()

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

    def playable(self, track_id: str) -> Track | None:
        """Like get(), but checks the disk, in case the song was just hidden or removed."""
        path = self.path_for(track_id)
        if path is None or not path.is_file():
            return None
        for folder in path.parents:
            if (folder / config.HIDE_MARKER).exists():
                return None
            if folder == config.MUSIC_DIR:
                break
        return self.get(track_id)

    def __len__(self) -> int:
        with self._lock:
            return len(self._tracks)


# Singleton used across the app.
library = Library()
