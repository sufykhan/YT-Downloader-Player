"""Persistent state: which liked videos were handled, and every track's metadata/tags."""
from __future__ import annotations

import fcntl
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import config


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _fresh() -> dict:
    return {"version": 1, "first_run_done": False, "last_run": None, "seen": {}, "tracks": {}, "media": {}}


class State:
    def __init__(self, path: Path):
        self.path = path
        self.data = _fresh()
        if path.exists():
            self.data.update(json.loads(path.read_text()))

    @property
    def tracks(self) -> dict:
        return self.data["tracks"]

    @property
    def seen(self) -> dict:
        return self.data["seen"]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False))
        os.replace(tmp, self.path)  # atomic: a crash never leaves a half-written file


@contextmanager
def locked(directory: Path | None = None):
    """Exclusive lock so a scheduled run and a Claude-triggered run can't overlap."""
    d = directory or config.state_dir()
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "lock", "w") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another sync is already running; try again when it finishes.") from None
        try:
            yield State(d / "state.json")
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)
