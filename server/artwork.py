"""Produce a square album image for every track.

Resolution order:
  1. Art embedded in the mp3's ID3 tag (APIC frame).
  2. A sidecar image next to the file: cover.jpg / folder.jpg / front.png ...
  3. A generated, colorful placeholder based on the song title.

Results are cached as JPEG/PNG on disk so we only do the work once.
"""
from __future__ import annotations

import colorsys
import hashlib
import io
import threading
from pathlib import Path

from mutagen import File as MutagenFile
from PIL import Image, ImageDraw, ImageFont

from . import config
from .library import Track

_lock = threading.Lock()

SIDECAR_NAMES = (
    "cover.jpg", "cover.jpeg", "cover.png",
    "folder.jpg", "folder.jpeg", "folder.png",
    "front.jpg", "front.png", "album.jpg", "album.png",
)


# ----------------------------------------------------------------------------
# Cache
# ----------------------------------------------------------------------------

def cache_path(track_id: str, size: int) -> Path:
    return config.ART_CACHE_DIR / f"{track_id}_{size}.jpg"


def get_art(track: Track, size: int) -> tuple[bytes, str]:
    """Return (image_bytes, mimetype) for the track at the requested size."""
    out = cache_path(track.id, size)
    if out.exists():
        return out.read_bytes(), "image/jpeg"

    with _lock:
        if out.exists():  # another thread may have built it
            return out.read_bytes(), "image/jpeg"
        img = _load_source_image(track) or _placeholder(track, size)
        img = _square_fit(img, size)
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=85)
        data = buf.getvalue()
        try:
            out.write_bytes(data)
        except OSError:
            pass
        return data, "image/jpeg"


# ----------------------------------------------------------------------------
# Sources
# ----------------------------------------------------------------------------

def _load_source_image(track: Track) -> Image.Image | None:
    path = config.MUSIC_DIR / track.rel_path

    # 1. Embedded art
    if track.has_embedded_art:
        data = _embedded_art_bytes(path)
        if data:
            try:
                return Image.open(io.BytesIO(data))
            except Exception:
                pass

    # 2. Sidecar image in the same folder
    folder = path.parent
    for name in SIDECAR_NAMES:
        candidate = folder / name
        if candidate.exists():
            try:
                return Image.open(candidate)
            except Exception:
                pass
    return None


def _embedded_art_bytes(path: Path) -> bytes | None:
    try:
        audio = MutagenFile(path)
        if audio is None or audio.tags is None:
            return None
        tags = audio.tags
        if hasattr(tags, "getall"):
            frames = tags.getall("APIC")
            if frames:
                # Prefer the front-cover picture (type 3) when present.
                frames.sort(key=lambda f: 0 if getattr(f, "type", 0) == 3 else 1)
                return frames[0].data
        pics = getattr(tags, "pictures", None)
        if pics:
            return pics[0].data
    except Exception:
        return None
    return None


# ----------------------------------------------------------------------------
# Image helpers
# ----------------------------------------------------------------------------

def _square_fit(img: Image.Image, size: int) -> Image.Image:
    """Center-crop to a square, then resize to size x size."""
    img = img.convert("RGB")
    w, h = img.size
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    img = img.crop((left, top, left + side, top + side))
    if img.size != (size, size):
        img = img.resize((size, size), Image.LANCZOS)
    return img


def _color_for(text: str) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """Two pleasant, high-saturation colors derived from the text hash."""
    h = int(hashlib.sha1(text.encode("utf-8")).hexdigest(), 16)
    hue = (h % 360) / 360.0
    c1 = colorsys.hls_to_rgb(hue, 0.55, 0.65)
    c2 = colorsys.hls_to_rgb((hue + 0.08) % 1.0, 0.42, 0.70)
    to255 = lambda c: tuple(int(round(v * 255)) for v in c)
    return to255(c1), to255(c2)


def _initial(title: str) -> str:
    """First meaningful character of the title, for the placeholder badge."""
    for ch in (title or "").strip():
        if ch.isalnum():
            return ch.upper()
    return "♪"


def _draw_note(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, color) -> None:
    """A simple vector music note (head + stem + flag) — always renders."""
    head_r = int(14 * scale)
    draw.ellipse([cx - head_r, cy - head_r, cx + head_r, cy + head_r], fill=color)
    stem_w = max(2, int(4 * scale))
    stem_top = cy - int(60 * scale)
    draw.rectangle([cx + head_r - stem_w, stem_top, cx + head_r, cy], fill=color)
    draw.polygon(
        [(cx + head_r, stem_top),
         (cx + head_r + int(22 * scale), stem_top + int(16 * scale)),
         (cx + head_r, stem_top + int(30 * scale))],
        fill=color,
    )


def _placeholder(track: Track, size: int) -> Image.Image:
    size = max(size, 240)
    top, bottom = _color_for(track.album or track.title)
    img = Image.new("RGB", (size, size), top)
    draw = ImageDraw.Draw(img)

    # Vertical gradient
    for y in range(size):
        t = y / max(size - 1, 1)
        r = int(top[0] + (bottom[0] - top[0]) * t)
        g = int(top[1] + (bottom[1] - top[1]) * t)
        b = int(top[2] + (bottom[2] - top[2]) * t)
        draw.line([(0, y), (size, y)], fill=(r, g, b))

    # A soft white circle badge in the middle
    pad = int(size * 0.24)
    draw.ellipse([pad, pad, size - pad, size - pad], fill=(255, 255, 255))

    # Big bold initial letter (DejaVu has A-Z/0-9 everywhere, no emoji font needed)
    letter = _initial(track.title)
    font = _load_font(int(size * 0.34))
    bbox = draw.textbbox((0, 0), letter, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(
        ((size - tw) / 2 - bbox[0], (size - th) / 2 - bbox[1] - int(size * 0.02)),
        letter, font=font, fill=top,
    )
    # A little music note tucked in the corner of the badge for charm
    _draw_note(draw, int(size * 0.63), int(size * 0.66), size / 320.0, top)
    return img


def _load_font(px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "Arial Bold.ttf",
    ):
        try:
            return ImageFont.truetype(name, px)
        except Exception:
            continue
    return ImageFont.load_default()
