"""Writes genre/mood into the audio file itself (mood goes in the Grouping field)."""
from __future__ import annotations

from pathlib import Path

from mutagen.flac import FLAC
from mutagen.id3 import ID3, ID3NoHeaderError, TCON, TIT1, TXXX
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis


def write_tags(path: str, genre: str | None, mood: str | None) -> bool:
    """True if written. wav has no reliable tag support, so it's skipped (Music app copy still gets tagged)."""
    p = Path(path)
    ext = p.suffix.lower()
    if not p.exists():
        return False
    if ext == ".mp3":
        try:
            t = ID3(p)
        except ID3NoHeaderError:
            t = ID3()
        if genre:
            t.setall("TCON", [TCON(encoding=3, text=[genre])])
        if mood:
            t.setall("TIT1", [TIT1(encoding=3, text=[mood])])
            t.setall("TXXX:MOOD", [TXXX(encoding=3, desc="MOOD", text=[mood])])
        t.save(p)
        return True
    if ext in (".m4a", ".mp4"):
        f = MP4(p)
        if genre:
            f["\xa9gen"] = [genre]
        if mood:
            f["\xa9grp"] = [mood]
            f["----:com.apple.iTunes:MOOD"] = [mood.encode()]
        f.save()
        return True
    if ext in (".flac", ".opus", ".ogg"):
        f = {".flac": FLAC, ".opus": OggOpus, ".ogg": OggVorbis}[ext](p)
        if genre:
            f["genre"] = [genre]
        if mood:
            f["grouping"] = [mood]
            f["mood"] = [mood]
        f.save()
        return True
    return False
