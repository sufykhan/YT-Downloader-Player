"""'Do I already have this song?' and duplicate cleanup.

The downloader names files `<title> [<videoId>].<ext>`, so the video id in the filename is a reliable key
even for songs downloaded by hand with `music dl`, outside this connector's state.
"""
from __future__ import annotations

import os
import re
import shutil
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import config

EXTS = ("mp3", "m4a", "m4b", "wav", "aac", "flac", "opus", "ogg", "mp4", "m4v", "mkv", "webm")
ID_RE = re.compile(r"\[([A-Za-z0-9_-]{11})\]\.(" + "|".join(EXTS) + r")$", re.I)
BARE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def video_id(s: str) -> str | None:
    """Video id from a watch/youtu.be/music.youtube.com URL or a bare id; None if not a single video."""
    s = s.strip()
    if BARE_ID.match(s):
        return s
    u = urlparse(s)
    if u.netloc.endswith("youtu.be"):
        vid = u.path.strip("/")
    else:
        vid = (parse_qs(u.query).get("v") or [""])[0]
    return vid if BARE_ID.match(vid or "") else None


def _in_music_library(rel: Path) -> bool:
    # Never touch the Music app's own library copies (~/Music/Music/Media, *.musiclibrary)
    return any(p.startswith("Media") or p.endswith(".musiclibrary") or p.startswith("Automatically Add")
               for p in rel.parts)


def scan_disk(base: Path | None = None) -> dict[str, list[Path]]:
    base = base or config.base_dir()
    found: dict[str, list[Path]] = defaultdict(list)
    for root, dirs, files in os.walk(base):
        rel = Path(root).relative_to(base)
        dirs[:] = [d for d in dirs if not _in_music_library(rel / d)]
        for f in files:
            m = ID_RE.search(f)
            if m:
                found[m.group(1)].append(Path(root) / f)
    return found


def have(st, vid: str, base: Path | None = None, kind: str | None = None) -> list[str]:
    """Paths of existing copies of this video (known to the sync state or just sitting on disk).
    kind ('audio'|'audiobook'|'video') limits it: owning the mp3 doesn't mean you have the video."""
    paths = []
    t = st.tracks.get(vid)
    if t and t.get("path") and Path(t["path"]).exists():
        paths.append(t["path"])
    paths += [str(p) for p in scan_disk(base).get(vid, []) if str(p) not in paths]
    # videos moved into the TV library lose the [id] in their name, so their paths are recorded in state
    paths += [p for p in st.data["media"].get(vid, []) if Path(p).exists() and p not in paths]
    return [p for p in paths if not kind or config.kind_of(Path(p).suffix) == kind]


def norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").casefold()
    s = re.sub(r"[\(\[][^\)\]]*(official|video|audio|lyric|lyrics|hd|4k|visualizer)[^\)\]]*[\)\]]", " ", s)
    s = re.sub(r"[^\w\s]", " ", s)
    return " ".join(s.split())


def possible_duplicates(st) -> list[dict]:
    """Same normalized title + artist under different video ids (e.g. audio vs lyric video). Report only."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for t in st.tracks.values():
        key = (norm_text(t["title"]), norm_text(t["artist"]))
        if key[0]:
            groups[key].append(t)
    return [{"title": v[0]["title"], "artist": v[0]["artist"], "ids": [t["id"] for t in v],
             "paths": [t["path"] for t in v]} for v in groups.values() if len(v) > 1]


def find_duplicates(st, base: Path | None = None) -> dict:
    """exact: same video id stored more than once on disk (safe to clean). possible: needs your call."""
    exact = []
    for vid, all_paths in scan_disk(base).items():
        for kind in ("audio", "audiobook", "video"):  # an mp3 and an mp4 of one song are not duplicates
            paths = sorted(p for p in all_paths if config.kind_of(p.suffix) == kind)
            if len(paths) < 2:
                continue
            known = (st.tracks.get(vid) or {}).get("path")
            keep = next((p for p in paths if str(p) == known), paths[0])
            exact.append({"id": vid, "kind": kind, "keep": str(keep), "remove": [str(p) for p in paths if p != keep]})
    return {"exact": exact, "possible": possible_duplicates(st)}


def remove_duplicates(st, base: Path | None = None, dry_run=True, trash: Path | None = None) -> dict:
    """Moves the extra exact copies to the Trash (recoverable). Dry run by default."""
    dupes = find_duplicates(st, base)["exact"]
    trash = trash or Path.home() / ".Trash"
    moved = []
    for d in dupes:
        for p in map(Path, d["remove"]):
            if dry_run:
                moved.append(str(p))
                continue
            trash.mkdir(parents=True, exist_ok=True)
            dest = trash / p.name
            n = 1
            while dest.exists():
                dest = trash / f"{p.stem} ({n}){p.suffix}"
                n += 1
            shutil.move(str(p), str(dest))
            moved.append(str(p))
    return {"dry_run": dry_run, "removed" if not dry_run else "would_remove": moved,
            "kept": [d["keep"] for d in dupes]}
