"""Generate sample .mp3 files for local testing (NOT part of the app).

Creates valid, silent MPEG-1 Layer III files (real frame headers, zeroed
audio data) so players treat them as genuine silent mp3s and mutagen can
read/write their tags. Some get embedded cover art, some get a sidecar
cover.jpg, and some get nothing so the placeholder generator is exercised.

Usage:
    python scripts/make_sample_music.py [MUSIC_DIR]
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

from mutagen.id3 import ID3, TIT2, TPE1, TALB, APIC, ID3NoHeaderError
from PIL import Image, ImageDraw

# One silent MPEG-1 Layer III frame: 128 kbps, 44.1 kHz, stereo.
# Header 0xFF 0xFB 0x90 0x00 ; frame length = 417 bytes ; rest = silence.
FRAME = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)
FRAMES_PER_SEC = 44100 / 1152  # ~38.28


def silent_mp3(seconds: float) -> bytes:
    n = max(1, int(round(seconds * FRAMES_PER_SEC)))
    return FRAME * n


def cover_bytes(label: str, color) -> bytes:
    img = Image.new("RGB", (400, 400), color)
    d = ImageDraw.Draw(img)
    d.ellipse([120, 120, 280, 280], fill=(255, 255, 255))
    d.text((150, 185), label[:3].upper(), fill=color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


# (title, artist, album, seconds, art): art is "embed", "sidecar", or None
SONGS = [
    ("Twinkle Twinkle Little Star", "Nursery Friends", "Bedtime Favorites", 3.0, "embed"),
    ("The Wheels on the Bus", "Nursery Friends", "Bedtime Favorites", 3.5, "embed"),
    ("Old MacDonald Had a Farm", "Nursery Friends", "Farmyard Fun", 3.2, "embed"),
    ("Baa Baa Black Sheep", "Nursery Friends", "Farmyard Fun", 2.8, "sidecar"),
    ("If You're Happy and You Know It", "Sunny Singers", "Clap Along", 3.1, "embed"),
    ("Head Shoulders Knees and Toes", "Sunny Singers", "Clap Along", 2.9, None),
    ("Row Row Row Your Boat", "Sunny Singers", "Clap Along", 2.5, None),
    ("Itsy Bitsy Spider", "Tiny Tunes", "Rainy Day Songs", 2.7, "embed"),
    ("Rain Rain Go Away", "Tiny Tunes", "Rainy Day Songs", 2.4, "sidecar"),
    ("Five Little Ducks", "Tiny Tunes", "Rainy Day Songs", 3.3, None),
    ("The Alphabet Song", "Learning Kids", "Learn With Me", 3.0, "embed"),
    ("Count to Ten", "Learning Kids", "Learn With Me", 2.6, None),
    ("Days of the Week", "Learning Kids", "Learn With Me", 2.8, "embed"),
    ("You Are My Sunshine", "Cozy Choir", "Lullabies", 3.6, "embed"),
    ("Hush Little Baby", "Cozy Choir", "Lullabies", 3.4, None),
    ("Rock-a-bye Baby", "Cozy Choir", "Lullabies", 3.1, "sidecar"),
    ("Dinosaur Stomp", "The Roar Band", "Dino Dance Party", 3.2, "embed"),
    ("Robots Can Dance", "The Roar Band", "Dino Dance Party", 2.9, None),
    ("Jump Up High", "The Roar Band", "Dino Dance Party", 2.7, "embed"),
    ("Ocean Waves Goodnight", "Cozy Choir", "Lullabies", 4.0, None),
]

PALETTE = [
    (230, 90, 120), (90, 160, 230), (120, 200, 120), (235, 170, 70),
    (160, 110, 220), (90, 200, 200), (220, 120, 180), (120, 140, 230),
]


def slug(s: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in s).strip("_")


def main() -> None:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("music")
    root.mkdir(parents=True, exist_ok=True)

    made = 0
    for i, (title, artist, album, secs, art) in enumerate(SONGS):
        album_dir = root / slug(artist) / slug(album)
        album_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{i + 1:02d} - {slug(title)}.mp3"
        path = album_dir / fname
        path.write_bytes(silent_mp3(secs))

        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            tags = ID3()
        tags.add(TIT2(encoding=3, text=title))
        tags.add(TPE1(encoding=3, text=artist))
        tags.add(TALB(encoding=3, text=album))

        color = PALETTE[i % len(PALETTE)]
        if art == "embed":
            tags.add(APIC(encoding=3, mime="image/jpeg", type=3,
                          desc="Cover", data=cover_bytes(album, color)))
        tags.save(path)

        if art == "sidecar":
            (album_dir / "cover.jpg").write_bytes(cover_bytes(album, color))

        made += 1

    print(f"Created {made} sample songs under {root.resolve()}")


if __name__ == "__main__":
    main()
