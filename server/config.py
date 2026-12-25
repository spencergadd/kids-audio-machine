"""Configuration for the kids audio machine.

Everything is overridable via environment variables so the same code runs
unchanged on your laptop and on the Raspberry Pi.
"""
from __future__ import annotations

import os
from pathlib import Path

# Project root = the directory that contains this `server/` package.
ROOT = Path(__file__).resolve().parent.parent


def _path(env: str, default: Path) -> Path:
    raw = os.environ.get(env)
    return Path(raw).expanduser().resolve() if raw else default


# Where the music lives. Subfolders are scanned too; read-only is fine.
MUSIC_DIR = _path("KAM_MUSIC_DIR", ROOT / "music")

# Where we keep state (favorites, play counts) and the artwork cache.
DATA_DIR = _path("KAM_DATA_DIR", ROOT / "data")
ART_CACHE_DIR = DATA_DIR / "art"

# Network
HOST = os.environ.get("KAM_HOST", "127.0.0.1")
PORT = int(os.environ.get("KAM_PORT", "8080"))

# How many tiles to show in the "Suggested" rail.
SUGGESTED_COUNT = int(os.environ.get("KAM_SUGGESTED_COUNT", "24"))

# Max results returned by a search.
SEARCH_LIMIT = int(os.environ.get("KAM_SEARCH_LIMIT", "60"))

# Default rendered size (px, square) for album art served to the UI.
ART_SIZE = int(os.environ.get("KAM_ART_SIZE", "320"))

# Re-read the music folder this often, in minutes (0 = only at startup).
RESCAN_MINUTES = float(os.environ.get("KAM_RESCAN_MINUTES", "0"))

# Only these addresses may act as the kiosk, separated by commas (empty = any).
KIOSK_IPS = {ip.strip() for ip in os.environ.get("KAM_KIOSK_IPS", "").split(",") if ip.strip()}

# A folder containing a file with this name is hidden, with its subfolders.
HIDE_MARKER = ".nokids"

# Playable audio: extension -> MIME type.
AUDIO_TYPES = {
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
}


def ensure_dirs() -> None:
    """Create the directories we rely on if they do not exist yet."""
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ART_CACHE_DIR.mkdir(parents=True, exist_ok=True)
