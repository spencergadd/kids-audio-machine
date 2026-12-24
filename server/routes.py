"""HTTP API + static file serving.

Everything the UI needs is here:
  GET  /                       -> the app (static/index.html)
  GET  /api/status             -> library size + counts
  GET  /api/favorites          -> ordered favorite tracks
  GET  /api/suggested          -> suggested tracks
  GET  /api/songs              -> every song, in folder order
  GET  /api/search?q=...       -> search results
  GET  /api/track/<id>         -> one track (with is_favorite)
  GET  /api/art/<id>?size=320  -> album image (jpeg)
  GET  /api/audio/<id>         -> the song (supports range/seek)
  POST /api/favorites/<id>     -> add to favorites
  DEL  /api/favorites/<id>     -> remove from favorites
  PUT  /api/favorites          -> replace/reorder favorites {"ids": [...]}
  POST /api/played/<id>        -> record a play (for suggestions)
  POST /api/rescan             -> re-read the music folder
"""
from __future__ import annotations

from flask import Blueprint, Response, current_app, jsonify, request, send_file

from . import config
from .artwork import get_art
from .library import Track, library
from .store import store
from .suggestions import suggested

bp = Blueprint("kam", __name__)


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------

def _track_json(track: Track, favorites: set[str] | None = None) -> dict:
    if favorites is None:
        favorites = set(store.favorites())
    d = track.to_dict()
    d["is_favorite"] = track.id in favorites
    d["art_url"] = f"/api/art/{track.id}"
    d["audio_url"] = f"/api/audio/{track.id}"
    return d


def _track_list_json(tracks: list[Track]) -> list[dict]:
    favorites = set(store.favorites())
    return [_track_json(t, favorites) for t in tracks]


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@bp.route("/")
def index():
    return current_app.send_static_file("index.html")


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

@bp.route("/api/status")
def status():
    return jsonify({
        "tracks": len(library),
        "favorites": len(store.favorites()),
        "music_dir": str(config.MUSIC_DIR),
    })


@bp.route("/api/favorites")
def get_favorites():
    fav_ids = store.favorites()
    tracks = [library.get(tid) for tid in fav_ids]
    tracks = [t for t in tracks if t is not None]
    return jsonify(_track_list_json(tracks))


@bp.route("/api/favorites/<track_id>", methods=["POST"])
def add_favorite(track_id):
    if library.get(track_id) is None:
        return jsonify({"error": "unknown track"}), 404
    store.add_favorite(track_id)
    return jsonify({"ok": True, "is_favorite": True})


@bp.route("/api/favorites/<track_id>", methods=["DELETE"])
def remove_favorite(track_id):
    store.remove_favorite(track_id)
    return jsonify({"ok": True, "is_favorite": False})


@bp.route("/api/favorites", methods=["PUT"])
def reorder_favorites():
    payload = request.get_json(silent=True) or {}
    ids = payload.get("ids", [])
    if not isinstance(ids, list):
        return jsonify({"error": "ids must be a list"}), 400
    store.set_favorites([str(i) for i in ids])
    return jsonify({"ok": True})


@bp.route("/api/suggested")
def get_suggested():
    return jsonify(_track_list_json(suggested(config.SUGGESTED_COUNT)))


@bp.route("/api/songs")
def songs():
    return jsonify(_track_list_json(sorted(library.all(), key=lambda t: t.rel_path)))


@bp.route("/api/search")
def search():
    q = (request.args.get("q") or "").strip().lower()
    if not q:
        return jsonify([])
    terms = q.split()
    results = []
    for t in library.all():
        haystack = f"{t.title} {t.artist} {t.album}".lower()
        if all(term in haystack for term in terms):
            results.append(t)
    results.sort(key=lambda t: (t.title.lower(), t.artist.lower()))
    return jsonify(_track_list_json(results[: config.SEARCH_LIMIT]))


@bp.route("/api/track/<track_id>")
def get_track(track_id):
    track = library.get(track_id)
    if track is None:
        return jsonify({"error": "unknown track"}), 404
    return jsonify(_track_json(track))


@bp.route("/api/played/<track_id>", methods=["POST"])
def record_play(track_id):
    if library.get(track_id) is None:
        return jsonify({"error": "unknown track"}), 404
    store.record_play(track_id)
    return jsonify({"ok": True})


@bp.route("/api/rescan", methods=["POST"])
def rescan():
    count = library.scan()
    return jsonify({"ok": True, "tracks": count})


# ---------------------------------------------------------------------------
# Media
# ---------------------------------------------------------------------------

@bp.route("/api/art/<track_id>")
def art(track_id):
    track = library.get(track_id)
    if track is None:
        return jsonify({"error": "unknown track"}), 404
    try:
        size = int(request.args.get("size", config.ART_SIZE))
    except ValueError:
        size = config.ART_SIZE
    size = max(64, min(size, 1000))
    data, mimetype = get_art(track, size)
    resp = Response(data, mimetype=mimetype)
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@bp.route("/api/audio/<track_id>")
def audio(track_id):
    path = library.path_for(track_id)
    if path is None or not path.exists():
        return jsonify({"error": "unknown track"}), 404
    # conditional=True enables HTTP range requests so the player can seek.
    return send_file(path, mimetype=config.AUDIO_TYPES[path.suffix.lower()], conditional=True)
