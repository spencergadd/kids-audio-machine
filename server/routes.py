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
  GET  /parents                -> playlist editor, for a phone or computer
  GET  /api/playlists          -> playlists with their tracks
  POST /api/playlists          -> create {"name", "emoji"}
  PATCH, DEL /api/playlists/<id>            -> rename, delete
  PUT, DEL   /api/playlists/<id>/songs/<id> -> add, remove a song
  GET, PUT /api/layout         -> home screen rows [{"id", "show"}], in order
  POST /api/played/<id>        -> record a play (for suggestions)
  POST /api/rescan             -> re-read the music folder
"""
from __future__ import annotations

from flask import Blueprint, Response, current_app, jsonify, request, send_file

from . import config
from .artwork import get_art
from .library import Track, library
from .store import HOME_ROWS, store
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


@bp.route("/parents")
def parents():
    return current_app.send_static_file("parents.html")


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


@bp.route("/api/playlists")
def get_playlists():
    favorites = set(store.favorites())
    return jsonify([
        {**p, "tracks": [_track_json(t, favorites) for t in map(library.get, p["tracks"]) if t]}
        for p in store.playlists()
    ])


def _playlist_details() -> tuple[str, str] | None:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None
    name = str(payload.get("name") or "").strip()
    emoji = str(payload.get("emoji") or "🎵").strip()
    return (name, emoji) if 0 < len(name) <= 40 and len(emoji) <= 16 else None


@bp.route("/api/playlists", methods=["POST"])
def add_playlist():
    details = _playlist_details()
    if details is None:
        return jsonify({"error": "The name must be 1 to 40 letters long"}), 400
    return jsonify(store.add_playlist(*details)), 201


@bp.route("/api/playlists/<playlist_id>", methods=["PATCH", "DELETE"])
def change_playlist(playlist_id):
    if request.method == "DELETE":
        found = store.delete_playlist(playlist_id)
    else:
        details = _playlist_details()
        if details is None:
            return jsonify({"error": "The name must be 1 to 40 letters long"}), 400
        found = store.rename_playlist(playlist_id, *details)
    return jsonify({"ok": True}) if found else (jsonify({"error": "unknown playlist"}), 404)


@bp.route("/api/playlists/<playlist_id>/songs/<track_id>", methods=["PUT", "DELETE"])
def change_playlist_song(playlist_id, track_id):
    adding = request.method == "PUT"
    if adding and library.get(track_id) is None:
        return jsonify({"error": "unknown track"}), 404
    if not store.set_in_playlist(playlist_id, track_id, adding):
        return jsonify({"error": "unknown playlist"}), 404
    return jsonify({"ok": True})


@bp.route("/api/layout")
def get_layout():
    return jsonify(store.layout())


@bp.route("/api/layout", methods=["PUT"])
def set_layout():
    rows = request.get_json(silent=True)
    try:
        rows = [{"id": r["id"], "show": bool(r["show"])} for r in rows]
        valid = sorted(r["id"] for r in rows) == sorted(HOME_ROWS)
    except (TypeError, KeyError):
        valid = False
    if not valid:
        return jsonify({"error": "Each row must be listed once"}), 400
    store.set_layout(rows)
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
