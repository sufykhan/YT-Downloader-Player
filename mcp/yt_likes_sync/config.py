"""Settings, all overridable by env vars (same ones the bash app uses)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

LIKES_URL = "https://music.youtube.com/playlist?list=LM"  # YouTube Music "Your Likes"
STAGING_FOLDER = "YT Music Likes"   # sub-folder of the downloader's BASE_DIR
PLAYLIST_FOLDER = "YT Likes"        # folder playlist inside the Music app
SONG_FORMATS = ("mp3", "m4a", "alac", "wav", "flac", "opus", "ogg")  # tagged, tracked, imported into Music
OTHER_FORMATS = ("m4b", "mp4", "mkv", "webm")  # audiobook + video: downloaded and duplicate-checked only
FORMATS = SONG_FORMATS + OTHER_FORMATS
# Apple's Podcasts app takes no local files, so a "podcast" is an audiobook (Books keeps your place in it)
ALIASES = {"aac": "m4a", "vorbis": "ogg", "audiobook": "m4b", "podcast": "m4b"}
NANO_FORMATS = ("mp3", "m4a", "alac", "wav", "m4b", "mp4")  # the nano 7 can't play flac/opus/ogg/mkv/webm


def kind_of(ext: str) -> str:
    """'audio' | 'audiobook' | 'video' for a format or file extension (with or without the dot)."""
    ext = ext.lower().lstrip(".")
    return "video" if ext in ("mp4", "m4v", "mkv", "webm") else "audiobook" if ext == "m4b" else "audio"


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
