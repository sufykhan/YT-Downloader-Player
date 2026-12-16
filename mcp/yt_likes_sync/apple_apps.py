"""Hands downloaded videos to the TV app and audiobooks to Books, which is where Finder syncs them from."""
from __future__ import annotations

import filecmp
import subprocess
from pathlib import Path

# argv = one file path, never spliced into the script text. Returns where TV keeps the file.
TV_IMPORT = r'''
on run argv
  set f to POSIX file (item 1 of argv)
  tell application "TV"
    set t to add f
    set media kind of t to movie
    set loc to location of t
  end tell
  return POSIX path of loc
end run
'''


def add_to_tv(path: str, run=subprocess.run) -> str:
    """Imports one video as a Movie and returns its path in the TV library. The downloaded file is deleted
    only when TV holds an identical copy elsewhere (TV can be set to reference files instead of copying)."""
    p = run(["osascript", "-e", TV_IMPORT, path], capture_output=True, text=True, timeout=600)
    if p.returncode != 0:
        raise RuntimeError(f"TV import failed: {(p.stderr or '').strip()[-400:]}")
    src, dest = Path(path), Path((p.stdout or "").rstrip("\n"))
    if not dest.is_file():
        raise RuntimeError(f"TV import failed: no file at {dest}")
    if not src.samefile(dest) and filecmp.cmp(src, dest, shallow=False):
        src.unlink()
        return str(dest)
    return str(dest) if src.samefile(dest) else str(src)


def add_to_books(path: str, run=subprocess.run) -> str:
    """Opens the audiobook in Books, which adds it to the library. Books gives no confirmation and may
    read the file later, so the download is kept."""
    p = run(["open", "-g", "-a", "Books", path], capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError(f"Books import failed: {(p.stderr or '').strip()[-400:]}")
    return path
