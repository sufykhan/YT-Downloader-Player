"""Reads the YouTube Music 'Your Likes' playlist (newest like first)."""
from __future__ import annotations

import json
import subprocess

from . import config
from .downloader import clean_artist


def fetch_likes(run=subprocess.run) -> list[dict]:
    cmd = ["yt-dlp", "--flat-playlist", "-J", "--no-warnings"]
    if config.browser() != "none":
        cmd += ["--cookies-from-browser", config.browser()]
    cmd.append(config.LIKES_URL)
    p = run(cmd, capture_output=True, text=True, timeout=600)
    if p.returncode != 0 or not p.stdout.strip():
        raise RuntimeError(
            "Couldn't read your YouTube Music likes (needs a logged-in browser: "
            f"MUSIC_MANAGER_BROWSER={config.browser()}; Safari needs Full Disk Access for the process "
            f"running this server). yt-dlp said: {(p.stderr or '').strip()[-400:]}"
        )
    out = []
    for e in json.loads(p.stdout).get("entries") or []:
        if e and e.get("id"):
            out.append({"id": e["id"], "title": e.get("title") or "",
                        "artist": clean_artist(e.get("uploader") or e.get("channel"))})
    return out


def watch_url(video_id: str) -> str:
    return f"https://music.youtube.com/watch?v={video_id}"
