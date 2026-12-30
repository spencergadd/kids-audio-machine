"""HTTP API + static file serving.

Everything the UI needs is here:
  GET  /                       -> the app (static/index.html)
  GET  /api/status             -> library size + counts
  GET  /api/favorites          -> ordered favorite tracks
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
  GET, PATCH /api/settings     -> {"favorites": bool}, show hearts and Favorites
  POST /api/remote             -> control the kiosk, see "Remote control" in the README
  GET  /api/remote/state       -> what the kiosk is playing
  POST /api/remote/kiosk/poll, /state -> used by the kiosk itself
  POST /api/played/<id>        -> count a play
  POST /api/rescan             -> re-read the music folder
"""
from __future__ import annotations

import random

from flask import Blueprint, Response, current_app, jsonify, request, send_file

from . import config
from .artwork import get_art
from .library import Track, library
from .remote import RemoteError, remote
from .store import SETTINGS, store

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


@bp.route("/api/settings")
def get_settings():
    return jsonify(store.settings())


@bp.route("/api/settings", methods=["PATCH"])
def change_settings():
    changes = request.get_json(silent=True)
    if not isinstance(changes, dict) or not changes or any(
            k not in SETTINGS or not isinstance(v, bool) for k, v in changes.items()):
        return jsonify({"error": "Unknown setting"}), 400
    store.set_settings(changes)
    return jsonify(store.settings())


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
# Remote control
# ---------------------------------------------------------------------------

@bp.errorhandler(RemoteError)
def remote_error(error):
    return jsonify({"error": str(error)}), error.status


def _remote_command(payload) -> dict:
    """Check a command and add the songs to it, so the kiosk needs no lookups."""
    if not isinstance(payload, dict):
        raise RemoteError(400, "send one command as JSON")
    action = payload.get("action")
    if action in ("play", "pause", "next", "previous"):
        return {"action": action}
    if action == "volume":
        percent = payload.get("percent")
        if type(percent) not in (int, float) or not 0 <= percent <= 100:
            raise RemoteError(400, "percent must be a number from 0 to 100")
        return {"action": action, "percent": round(percent)}
    if action == "play_song":
        track = library.playable(str(payload.get("id")))
        if track is None:
            raise RemoteError(404, "unknown song")
        return {"action": "play_tracks", "tracks": [_track_json(track)]}
    if action == "play_playlist":
        playlist = next((p for p in store.playlists() if p["id"] == payload.get("id")), None)
        if playlist is None:
            raise RemoteError(404, "unknown playlist")
        tracks = [t for t in map(library.playable, playlist["tracks"]) if t]
        if not tracks:
            raise RemoteError(409, "the playlist is empty")
        return {"action": "play_tracks", "tracks": _track_list_json(tracks)}
    if action == "face":
        if payload.get("mood") not in ("listening", "processing", "responding", "idle"):
            raise RemoteError(400, "unknown mood")
        return {"action": action, "mood": payload["mood"]}
    if action == "shuffle":
        ids = [t.id for t in library.all()]
        if "id" in payload:
            playlist = next((p for p in store.playlists() if p["id"] == payload["id"]), None)
            if playlist is None:
                raise RemoteError(404, "unknown playlist")
            ids = playlist["tracks"]
        tracks = [t for t in map(library.playable, ids) if t]
        if not tracks:
            raise RemoteError(409, "there are no songs to shuffle")
        random.shuffle(tracks)
        return {"action": "play_tracks", "tracks": _track_list_json(tracks)}
    raise RemoteError(400, "unknown action")


def _remote_state() -> dict:
    state = remote.state()
    if state is None:
        return {"connected": False, "state": None, "song": None, "volume": None}
    track = library.get(str(state.get("song_id")))
    playing = "playing" if state.get("playing") else "paused"
    return {
        "connected": True,
        "state": playing if track else "idle",
        "song": _track_json(track) if track else None,
        "volume": state.get("volume"),
    }


@bp.route("/api/remote", methods=["POST"])
def remote_command():
    remote.send(_remote_command(request.get_json(silent=True)))
    return jsonify({"ok": True, **_remote_state()})


@bp.route("/api/remote/state")
def remote_state():
    return jsonify(_remote_state())


def _from_kiosk() -> tuple[str, dict | None, float, dict | None]:
    if config.KIOSK_IPS and request.remote_addr not in config.KIOSK_IPS:
        raise RemoteError(403, "only the kiosk may do this")
    payload = request.get_json(silent=True)
    try:
        state, result = payload.get("state"), payload.get("result")
        if not all(part is None or isinstance(part, dict) for part in (state, result)):
            raise TypeError
        return str(payload["kiosk"]), state, float(payload["order"]), result
    except (AttributeError, KeyError, TypeError, ValueError):
        raise RemoteError(400, "not a kiosk message") from None


@bp.route("/api/remote/kiosk/poll", methods=["POST"])
def kiosk_poll():
    kiosk, state, order, _ = _from_kiosk()
    return jsonify({"command": remote.poll(kiosk, state, order)})


@bp.route("/api/remote/kiosk/state", methods=["POST"])
def kiosk_state():
    remote.report(*_from_kiosk())
    return jsonify({"ok": True})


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
