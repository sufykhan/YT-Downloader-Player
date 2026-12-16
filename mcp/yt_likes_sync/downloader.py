"""Hands a URL + format to the existing `music dl` app and reads back what it produced."""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from . import config

TIMEOUT = 900


def clean_artist(s: str | None) -> str:
    s = (s or "").strip()
    return s[:-8].strip() if s.endswith(" - Topic") else s  # YouTube auto-channels: "Artist - Topic"


def download(url: str, fmt: str = "mp3", folder: str = config.STAGING_FOLDER, run=subprocess.run,
             max_height: int | None = None) -> dict:
    """Returns {"ok", "files": [{id,title,artist,album,path}], "log", "nano_ok"}. Never raises on a failed download."""
    fmt = config.ALIASES.get(fmt.lower(), fmt.lower())
    if fmt not in config.FORMATS:
        raise ValueError(f"format must be one of {config.FORMATS}")
    with tempfile.TemporaryDirectory() as td:
        manifest = Path(td) / "manifest.jsonl"
        cmd = [config.music_bin(), "dl", "--format", fmt, "--manifest", str(manifest), "--no-index"]
        if max_height and config.kind_of(fmt) == "video":
            cmd += ["--max-height", str(int(max_height))]
        cmd += [url, folder]
        try:
            p = run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
            rc, out = p.returncode, (p.stdout or "") + (p.stderr or "")
        except subprocess.TimeoutExpired:
            rc, out = -1, f"timed out after {TIMEOUT}s"
        files = []
        if manifest.exists():
            for line in manifest.read_text().splitlines():
                if not line.strip():
                    continue
                m = json.loads(line)
                files.append({
                    "id": m.get("id"),
                    "title": m.get("title") or "",
                    "artist": clean_artist(m.get("artist") or m.get("uploader")),
                    "album": m.get("album") or "",
                    "path": m.get("filepath"),
                })
    files = [f for f in files if f["path"] and Path(f["path"]).exists()]
    return {"ok": rc == 0 and bool(files), "files": files, "log": out[-1500:], "nano_ok": fmt in config.NANO_FORMATS}


def reindex(run=subprocess.run) -> None:
    """Rebuild the player's track index once after a batch (downloads run with --no-index)."""
    try:
        run([config.music_bin(), "index"], capture_output=True, text=True, timeout=300)
    except Exception:
        pass  # the index is a convenience for the terminal player; never fail a sync over it
