"""Fuzzy song search: your likes first, then YouTube Music."""
from __future__ import annotations

import json
import subprocess
from difflib import SequenceMatcher
from urllib.parse import quote

from . import config, dedupe, likes


def score(query: str, title: str, artist: str = "") -> float:
    q, hay = dedupe.norm_text(query), dedupe.norm_text(f"{title} {artist}")
    if not q or not hay:
        return 0.0
    qt, ht = set(q.split()), set(hay.split())
    overlap = len(qt & ht) / len(qt)                      # every query word found -> 1.0
    sub = 1.0 if q in hay else 0.0                        # contiguous phrase match
    return max(sub, 0.6 * overlap + 0.4 * SequenceMatcher(None, q, hay).ratio())


def _yt_search(query: str, limit: int, run) -> list[dict]:
    base = ["yt-dlp", "--flat-playlist", "-J", "--no-warnings"]
    if config.browser() != "none":
        base += ["--cookies-from-browser", config.browser()]
    # YouTube Music search first (songs), plain YouTube as a fallback
    for target in (f"https://music.youtube.com/search?q={quote(query)}", f"ytsearch{limit}:{query}"):
        p = run(base + ["--playlist-end", str(limit), target], capture_output=True, text=True, timeout=120)
        if p.returncode == 0 and p.stdout.strip():
            es = [e for e in (json.loads(p.stdout).get("entries") or []) if e and dedupe.video_id(e.get("id") or "")]
            if es:
                return [{"id": e["id"], "title": e.get("title") or "",
                         "artist": likes.clean_artist(e.get("uploader") or e.get("channel")),
                         "duration_s": e.get("duration")} for e in es[:limit]]
    return []


def search_songs(query: str, st, limit=8, fetch=None, yt_search=None, run=subprocess.run, base=None) -> dict:
    """Candidates from your likes (fuzzy ranked) and from YouTube Music, each flagged if already owned."""
    warnings: list[str] = []
    try:
        liked = (fetch or likes.fetch_likes)()
    except RuntimeError as ex:
        liked, _ = [], warnings.append(f"Couldn't read likes ({ex}); showing YouTube Music results only.")
    on_disk = dedupe.scan_disk(base)

    def row(e, sc=None):
        r = {"id": e["id"], "title": e["title"], "artist": e.get("artist", ""),
             "url": likes.watch_url(e["id"]),
             "already_have": e["id"] in st.tracks or e["id"] in on_disk}
        if sc is not None:
            r["match"] = round(sc, 2)
        return r

    ranked = sorted(((score(query, e["title"], e.get("artist", "")), e) for e in liked), key=lambda x: -x[0])
    from_likes = [row(e, s) for s, e in ranked[:limit] if s >= 0.45]
    try:
        web = (yt_search or (lambda q, n: _yt_search(q, n, run)))(query, limit)
    except Exception as ex:  # network/yt-dlp problems shouldn't hide the likes results
        web, _ = [], warnings.append(f"YouTube search failed: {ex}")
    liked_ids = {r["id"] for r in from_likes}
    return {"query": query, "in_your_likes": from_likes,
            "youtube_music": [row(e) for e in web if e["id"] not in liked_ids],
            "warnings": warnings}
