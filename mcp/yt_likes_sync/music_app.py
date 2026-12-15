"""macOS Music app control via AppleScript. All user data goes in as argv, never spliced into script text."""
from __future__ import annotations

import subprocess

from . import config

IMPORT = r'''
on run argv
  tell application "Music"
    set out to {}
    repeat with p in argv
      try
        set t to (add (POSIX file (contents of p)))
        set end of out to (persistent ID of t)
      on error
        set end of out to ""
      end try
    end repeat
    set AppleScript's text item delimiters to linefeed
    return out as text
  end tell
end run
'''

# argv = triples of (persistent ID, genre, grouping); empty string = leave unchanged
TAG = r'''
on run argv
  tell application "Music"
    repeat with i from 1 to (count of argv) by 3
      try
        set t to (first track of library playlist 1 whose persistent ID is (item i of argv))
        if (item (i + 1) of argv) is not "" then set genre of t to (item (i + 1) of argv)
        if (item (i + 2) of argv) is not "" then set grouping of t to (item (i + 2) of argv)
      end try
    end repeat
  end tell
end run
'''

# argv = folder name, playlist name, persistent IDs in play order. Rebuilds the playlist in place
# (clears its tracks rather than deleting it, so the Finder sync selection for it survives).
PLAYLIST = r'''
on run argv
  set folderName to item 1 of argv
  set plName to item 2 of argv
  tell application "Music"
    if not (exists folder playlist folderName) then make new folder playlist with properties {name:folderName}
    set f to folder playlist folderName
    if exists user playlist plName then
      set pl to user playlist plName
      try
        delete every track of pl
      end try
    else
      set pl to (make new user playlist at f with properties {name:plName})
    end if
    set added to 0
    repeat with i from 3 to (count of argv)
      try
        duplicate (first track of library playlist 1 whose persistent ID is (item i of argv)) to pl
        set added to added + 1
      end try
    end repeat
    return added
  end tell
end run
'''


class MusicApp:
    def __init__(self, run=subprocess.run):
        self._run = run

    def _osa(self, script: str, args: list[str]) -> str:
        p = self._run(["osascript", "-e", script, *args], capture_output=True, text=True, timeout=600)
        if p.returncode != 0:
            raise RuntimeError(f"Music app scripting failed: {(p.stderr or '').strip()[-400:]}")
        return (p.stdout or "").strip()

    def import_files(self, paths: list[str]) -> list[str]:
        """Adds files to the library; returns a persistent ID per path ('' where it failed)."""
        if not paths:
            return []
        ids = self._osa(IMPORT, paths).split("\n")
        return (ids + [""] * len(paths))[: len(paths)]

    def set_tags(self, items: list[tuple[str, str, str]]) -> None:
        if items:
            self._osa(TAG, [x for it in items for x in it])

    def write_playlist(self, name: str, pids: list[str], folder: str = config.PLAYLIST_FOLDER) -> int:
        out = self._osa(PLAYLIST, [folder, name, *pids])
        return int(out) if out.isdigit() else 0
