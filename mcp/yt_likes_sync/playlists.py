"""Grouping by mood/genre/artist and artist-spread shuffling. Pure functions, no I/O."""
from __future__ import annotations

import random
from collections import defaultdict

KEYS = ("mood", "genre", "artist")
LABEL = {"mood": "Mood", "genre": "Genre", "artist": "Artist"}


def norm(s: str | None) -> str:
    return " ".join((s or "").split()).title()


def group(tracks: list[dict], key: str, min_tracks: int = 1) -> dict[str, list[dict]]:
    if key not in KEYS:
        raise ValueError(f"group_by entries must be among {KEYS}")
    buckets: dict[str, list[dict]] = defaultdict(list)
    for t in tracks:
        label = (t.get(key) or "").strip() if key == "artist" else norm(t.get(key))
        if label and t.get("music_pid"):
            buckets[label].append(t)
    return {k: v for k, v in sorted(buckets.items()) if len(v) >= min_tracks}


def playlist_name(key: str, label: str) -> str:
    return f"{LABEL[key]} - {label}"


def spread_shuffle(tracks: list[dict], seed: int | None = None) -> list[dict]:
    """Random order with no same-artist neighbours whenever that is possible.

    Picks a random artist (weighted by how many tracks they have left), except when one artist has more
    tracks left than everyone else combined: then they must go next or they'd end up stranded back to back.
    """
    rng = random.Random(seed)
    by_artist: dict[str, list[dict]] = defaultdict(list)
    for t in tracks:
        by_artist[t.get("artist") or ""].append(t)
    for v in by_artist.values():
        rng.shuffle(v)
    out: list[dict] = []
    prev = None
    left = len(tracks)
    while left:
        cands = {a: v for a, v in by_artist.items() if v and a != prev} or {a: v for a, v in by_artist.items() if v}
        must = [a for a, v in by_artist.items() if v and len(v) > left - len(v) and a in cands]
        pick = must[0] if must else rng.choices(list(cands), weights=[len(v) for v in cands.values()])[0]
        out.append(by_artist[pick].pop())
        prev, left = pick, left - 1
    return out
