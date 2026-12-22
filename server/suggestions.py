"""Pick the 'Suggested' songs.

Goals for a kids' machine:
  * mostly familiar songs they already like (play count helps surface them),
  * but with some variety so it doesn't feel stale,
  * stable through the day (the rail doesn't reshuffle under their finger),
  * refreshed each day.

We exclude anything already in Favorites so the two rails don't duplicate.
"""
from __future__ import annotations

import hashlib
import math
import time

from .library import Track, library
from .store import store


def _daily_jitter(track_id: str) -> float:
    """A 0..1 value that is stable for a given track on a given day."""
    day = time.strftime("%Y-%m-%d")
    h = hashlib.sha1(f"{day}:{track_id}".encode("utf-8")).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF


def suggested(limit: int) -> list[Track]:
    favorites = set(store.favorites())
    counts = store.counts()
    pool = [t for t in library.all() if t.id not in favorites]

    def score(t: Track) -> float:
        plays = counts.get(t.id, 0)
        familiarity = math.log1p(plays)          # 0 for never played, grows slowly
        novelty = 0.6 if plays == 0 else 0.0     # give new songs a fair shot
        variety = _daily_jitter(t.id)            # keeps it fresh + stable per day
        return familiarity * 1.2 + novelty + variety

    pool.sort(key=score, reverse=True)
    return pool[:limit]
