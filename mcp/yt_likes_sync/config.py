"""Settings, all overridable by env vars (same ones the bash app uses)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

LIKES_URL = "https://music.youtube.com/playlist?list=LM"  # YouTube Music "Your Likes"
STAGING_FOLDER = "YT Music Likes"   # sub-folder of the downloader's BASE_DIR
PLAYLIST_FOLDER = "YT Likes"        # folder playlist inside the Music app
FORMATS = ("mp3", "m4a", "alac", "wav")  # what the iPod nano 7 can play


def music_bin() -> str:
    """The existing downloader. `alias music=...` isn't visible to subprocesses, so find the script."""
    cand = os.environ.get("MUSIC_MANAGER_BIN")
    if cand:
        return cand
    local = REPO_ROOT / "bin" / "music"
    if local.exists():
        return str(local)
    found = shutil.which("music")
    if found:
        return found
    raise FileNotFoundError("Can't find the music downloader; set MUSIC_MANAGER_BIN=/path/to/bin/music")


def browser() -> str:
    return os.environ.get("MUSIC_MANAGER_BROWSER", "safari")


def state_dir() -> Path:
    return Path(os.environ.get("YT_LIKES_STATE_DIR", Path.home() / ".local/share/music_manager/yt_likes"))


def base_dir() -> Path:
    """Where the downloader puts files (same default as lib/config.sh)."""
    return Path(os.environ.get("MUSIC_MANAGER_BASE", Path.home() / "Music/Music"))
