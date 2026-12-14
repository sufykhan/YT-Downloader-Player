import json
import random
import subprocess
import sys
from pathlib import Path

import pytest
from mutagen.id3 import ID3

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from yt_likes_sync import downloader, music_app, playlists, sync  # noqa: E402


class FakeMusic:
    def __init__(self):
        self.imported, self.tagged, self.lists = [], [], {}

    def import_files(self, paths):
        self.imported += paths
        return [f"PID{len(self.imported) - len(paths) + i}" for i in range(len(paths))]

    def set_tags(self, items): self.tagged += items

    def write_playlist(self, name, pids, folder="x"):
        self.lists[name] = pids
        return len(pids)


@pytest.fixture
def env(tmp_path):
    likes = [{"id": f"v{i}", "title": f"Song {i}", "artist": f"Artist {i % 3}"} for i in range(10)]  # v0 newest

    def fake_download(url, fmt="mp3"):
        vid = url.split("=")[-1]
        p = tmp_path / f"{vid}.mp3"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=duration=1", str(p)], check=True)
        return {"ok": True, "log": "", "files": [{"id": vid, "title": f"T {vid}", "artist": "A", "album": "", "path": str(p)}]}

    return likes, fake_download, FakeMusic(), tmp_path / "state"


def run(env, **kw):
    likes, dl, music, sd = env
    return sync.sync_likes(fetch=lambda: likes, download=dl, music=music, state_dir=sd, **kw)


def test_first_run_takes_newest_n_then_only_new(env):
    likes = env[0]
    r = run(env, first_run_limit=3)
    assert [d["id"] for d in r["downloaded"]] == ["v2", "v1", "v0"]  # oldest first
    assert r["skipped_older_baseline"] == 7 and r["imported_to_music"] == 3
    assert run(env)["downloaded"] == []                       # nothing new
    likes.insert(0, {"id": "new1", "title": "N", "artist": "Z"})
    assert [d["id"] for d in run(env)["downloaded"]] == ["new1"]  # only the new like


def test_dry_run_changes_nothing(env):
    r = run(env, dry_run=True, first_run_limit=2)
    assert len(r["would_download"]) == 2 and not env[2].imported
    assert sync.status(env[3])["first_run_done"] is False


def test_failed_download_is_retried_next_run(env):
    likes, dl, music, sd = env
    run(env, first_run_limit=1)
    likes.insert(0, {"id": "bad", "title": "B", "artist": "Z"})
    ok = dl
    r = sync.sync_likes(fetch=lambda: likes, music=music, state_dir=sd,
                        download=lambda u, f="mp3": {"ok": False, "files": [], "log": "boom"})
    assert r["failed"][0]["id"] == "bad"
    assert [d["id"] for d in sync.sync_likes(fetch=lambda: likes, download=ok, music=music, state_dir=sd)["downloaded"]] == ["bad"]


def test_empty_likes_refuses_and_marks_nothing(env):
    with pytest.raises(RuntimeError):
        sync.sync_likes(fetch=lambda: [], download=env[1], music=env[2], state_dir=env[3])
    assert sync.status(env[3])["first_run_done"] is False


def test_import_failure_retried_next_run(env):
    likes, dl, music, sd = env

    class Down(FakeMusic):
        def import_files(self, p): raise RuntimeError("Music not running")
    r = sync.sync_likes(fetch=lambda: likes, download=dl, music=Down(), state_dir=sd, first_run_limit=2)
    assert r["imported_to_music"] == 0 and r["warnings"]
    assert sync.status(sd)["not_in_music_app"] == 2
    assert run(env)["imported_to_music"] == 2


def test_tagging_playlists_shuffle(env):
    run(env, first_run_limit=6)
    likes, dl, music, sd = env
    items = [{"id": f"v{i}", "genre": "hip hop" if i % 2 else "pop", "mood": "chill" if i < 3 else "energetic"} for i in range(6)]
    assert sync.tag_tracks(items, music=music, state_dir=sd)["tagged"] == 6
    assert sync.untagged(state_dir=sd) == []
    tid = [t for t in sync.list_tracks(state_dir=sd)["tracks"] if t["id"] == "v1"][0]
    assert (tid["genre"], tid["mood"]) == ("Hip Hop", "Chill")
    path = next(t for t in json.load(open(sd / "state.json"))["tracks"].values() if t["id"] == "v1")["path"]
    tags = ID3(path)
    assert str(tags["TCON"]) == "Hip Hop" and str(tags["TIT1"]) == "Chill"
    out = sync.build_playlists(music=music, state_dir=sd)["playlists"]
    assert out["Mood - Chill"] == 3 and out["Genre - Pop"] == 3 and "Artist - A" in out
    s = sync.shuffle_playlist("mood", "chill", seed=1, music=music, state_dir=sd)
    assert s["tracks_added"] == 3 and music.lists["Shuffle - chill"]


def test_spread_shuffle_avoids_adjacent_artist():
    tracks = [{"artist": a, "id": i} for i, a in enumerate("AAABBBCCC")]
    for seed in range(20):
        o = playlists.spread_shuffle(tracks, seed)
        assert sorted(t["id"] for t in o) == list(range(9))
        assert all(x["artist"] != y["artist"] for x, y in zip(o, o[1:]))


def test_osascript_gets_data_as_argv_not_script_text():
    calls = []

    def fake(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="PID1\nPID2\n", stderr="")
    m = music_app.MusicApp(run=fake)
    evil = '/x/"; do shell script "rm -rf ~"; ".mp3'
    assert m.import_files([evil, "/y.mp3"]) == ["PID1", "PID2"]
    assert evil not in calls[0][2] and calls[0][3] == evil


def test_downloader_uses_music_dl_with_format(tmp_path, monkeypatch):
    f = tmp_path / "a.mp3"; f.write_text("x")
    seen = {}

    def fake(cmd, **kw):
        seen["cmd"] = cmd
        Path(cmd[cmd.index("--manifest") + 1]).write_text(json.dumps(
            {"id": "i", "title": "T", "uploader": "Band - Topic", "filepath": str(f)}) + "\n")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    monkeypatch.setenv("MUSIC_MANAGER_BIN", "/bin/music")
    r = downloader.download("http://u", "aac", run=fake)
    assert seen["cmd"][:5] == ["/bin/music", "dl", "--format", "m4a", "--manifest"]
    assert r["ok"] and r["files"][0]["artist"] == "Band"
    with pytest.raises(ValueError):
        downloader.download("http://u", "ogg", run=fake)
