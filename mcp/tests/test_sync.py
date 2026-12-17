import json
import random
import shutil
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


def run(env, **kw):  # noqa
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


def test_recent_refetches_unfetched_likes_but_keeps_downloaded_ones(env):
    r = run(env, first_run_limit=3)                              # v2 v1 v0 downloaded, v3.. baseline
    assert run(env)["downloaded"] == []                          # without `recent` v3 stays skipped
    preview = run(env, dry_run=True, recent=5)
    assert [d["id"] for d in preview["would_download"]] == ["v3", "v4"]
    assert run(env)["downloaded"] == []                          # dry run changed nothing
    assert [d["id"] for d in run(env, recent=5)["downloaded"]] == ["v4", "v3"]
    assert run(env, recent=5)["downloaded"] == []                # now all handled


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
        downloader.download("http://u", "avi", run=fake)


# ---- search / duplicate handling -------------------------------------------------------------

from yt_likes_sync import dedupe, search, state  # noqa: E402


def vid(n):  # 11-char ids like YouTube's
    return f"abcdefghi{n:02d}"


def mk(base, folder, title, v, ext="mp3"):
    d = base / folder
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{title} [{v}].{ext}"
    p.write_text("x")
    return p


def fake_dl_factory(calls):
    def dl(url, fmt="mp3"):
        calls.append(url)
        v = url.split("=")[-1].split("/")[-1]
        p = Path(__import__("os").environ["MUSIC_MANAGER_BASE"]) / "YT Music Likes" / f"Kaun Mera [{v}].mp3"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
        return {"ok": True, "log": "", "files": [{"id": v, "title": "Kaun Mera", "artist": "Singer", "album": "", "path": str(p)}]}
    return dl


def test_video_id_parsing():
    for u in ("https://music.youtube.com/watch?v=abcdefghi00&list=LM", "https://youtu.be/abcdefghi00", "abcdefghi00"):
        assert dedupe.video_id(u) == "abcdefghi00"
    assert dedupe.video_id("https://www.youtube.com/playlist?list=PLxyz") is None


def test_fuzzy_search_ranks_likes_and_flags_owned(tmp_path, monkeypatch):
    monkeypatch.setenv("MUSIC_MANAGER_BASE", str(tmp_path / "base"))
    mk(tmp_path / "base", "Old", "Kaun Mera Hai Dulara", vid(1))
    likes_ = [{"id": vid(1), "title": "Kaun Mera Hai Dulara (Official Video)", "artist": "Singer"},
              {"id": vid(2), "title": "Totally Different Song", "artist": "X"}]
    st = state.State(tmp_path / "s.json")
    r = search.search_songs("kaun mera dulara", st, fetch=lambda: likes_,
                            yt_search=lambda q, n: [{"id": vid(3), "title": "Kaun Mera Hai Dulara Live", "artist": "Y"}])
    assert [x["id"] for x in r["in_your_likes"]] == [vid(1)]
    assert r["in_your_likes"][0]["already_have"] is True and r["in_your_likes"][0]["url"].endswith(vid(1))
    assert r["youtube_music"][0]["already_have"] is False


def test_search_survives_failures(tmp_path):
    st = state.State(tmp_path / "s.json")

    def boom():
        raise RuntimeError("no login")
    r = search.search_songs("x", st, fetch=boom, yt_search=lambda q, n: [{"id": vid(4), "title": "x", "artist": ""}])
    assert r["youtube_music"] and r["warnings"]


def test_download_skips_if_already_on_disk_then_force(tmp_path, monkeypatch):
    base = tmp_path / "base"
    monkeypatch.setenv("MUSIC_MANAGER_BASE", str(base))
    mk(base, "Playlist A", "Song", vid(5))                      # downloaded earlier with plain `music dl`
    calls = []
    kw = dict(music=FakeMusic(), download=fake_dl_factory(calls), state_dir=tmp_path / "st", base=base)
    r = sync.download_song(f"https://music.youtube.com/watch?v={vid(5)}", **kw)
    assert r["skipped"] == "already downloaded (audio)" and not calls
    r = sync.download_song(f"https://music.youtube.com/watch?v={vid(6)}", **kw)   # new song
    assert r["ok"] and r["downloaded"]["id"] == vid(6) and r["imported_to_music"] == 1 and len(calls) == 1
    assert sync.download_song(f"https://youtu.be/{vid(6)}", **kw)["skipped"]       # now in state too
    assert sync.untagged(state_dir=tmp_path / "st")[0]["id"] == vid(6)             # taggable right away
    assert sync.download_song(f"https://youtu.be/{vid(6)}", force=True, **kw)["ok"] and len(calls) == 2
    assert sync.find_duplicates(tmp_path / "st", base)["exact"] == []   # force didn't leave a second copy


def test_sync_adopts_file_already_on_disk_instead_of_redownloading(tmp_path, monkeypatch):
    base = tmp_path / "base"
    monkeypatch.setenv("MUSIC_MANAGER_BASE", str(base))
    p = mk(base, "Old", "Song", vid(7))
    calls = []
    r = sync.sync_likes(fetch=lambda: [{"id": vid(7), "title": "Song", "artist": "A"}], download=fake_dl_factory(calls),
                        music=FakeMusic(), state_dir=tmp_path / "st", first_run_limit=5)
    assert not calls and r["already_on_disk_adopted"] == 1 and r["imported_to_music"] == 1
    assert json.load(open(tmp_path / "st/state.json"))["tracks"][vid(7)]["path"] == str(p)


def test_find_and_remove_duplicates(tmp_path, monkeypatch):
    base, trash = tmp_path / "base", tmp_path / "trash"
    monkeypatch.setenv("MUSIC_MANAGER_BASE", str(base))
    a, b = mk(base, "A", "Song", vid(8)), mk(base, "B", "Song", vid(8))
    lib = mk(base, "Media/Artist", "Song", vid(8))                # Music app's own copy: must be ignored
    other = mk(base, "A", "Other", vid(9))
    assert sync.find_duplicates(tmp_path / "st", base)["exact"][0]["remove"] == [str(b)]
    pre = sync.remove_duplicates(True, tmp_path / "st", base, trash)
    assert pre["would_remove"] == [str(b)] and b.exists()          # preview touches nothing
    done = sync.remove_duplicates(False, tmp_path / "st", base, trash)
    assert not b.exists() and (trash / b.name).exists()            # recoverable, in Trash
    assert a.exists() and lib.exists() and other.exists()
    assert sync.find_duplicates(tmp_path / "st", base)["exact"] == [] and done["kept"] == [str(a)]


def test_possible_duplicates_reported_not_deleted(tmp_path, monkeypatch):
    monkeypatch.setenv("MUSIC_MANAGER_BASE", str(tmp_path / "base"))
    likes_ = [{"id": vid(10), "title": "Kaun Mera (Official Video)", "artist": "S"},
              {"id": vid(11), "title": "Kaun Mera (Lyrics)", "artist": "S"}]
    sync.sync_likes(fetch=lambda: likes_, download=lambda u, f="mp3": {"ok": True, "log": "", "files": [
        {"id": u[-11:], "title": "Kaun Mera", "artist": "S", "album": "", "path": str(tmp_path / (u[-11:] + ".mp3"))}]},
        music=FakeMusic(), state_dir=tmp_path / "st", first_run_limit=5)
    d = sync.find_duplicates(tmp_path / "st", tmp_path / "base")
    assert len(d["possible"]) == 1 and set(d["possible"][0]["ids"]) == {vid(10), vid(11)}


# ---- formats: audio / audiobook / video ---------------------------------------------------------

from yt_likes_sync import config, tags  # noqa: E402


def test_kind_and_aliases():
    assert [config.kind_of(x) for x in ("mp3", ".mp4", "m4b", "flac", "mkv")] == ["audio", "video", "audiobook", "audio", "video"]
    assert config.ALIASES["aac"] == "m4a"


def test_video_not_blocked_by_owning_the_mp3_and_not_a_duplicate(tmp_path, monkeypatch):
    base = tmp_path / "base"
    monkeypatch.setenv("MUSIC_MANAGER_BASE", str(base))
    mp3 = mk(base, "Songs", "Song", vid(12), "mp3")
    calls = []

    def dl(url, fmt="mp3", **kw):
        calls.append((fmt, kw))
        p = mk(base, "Vids", "Song", vid(12), "mp4")
        return {"ok": True, "log": "", "files": [{"id": vid(12), "title": "Song", "artist": "", "album": "", "path": str(p)}]}
    kw = dict(music=FakeMusic(), download=dl, state_dir=tmp_path / "st", base=base)
    r = sync.download_song(f"https://youtu.be/{vid(12)}", "mp4", **kw)
    assert r["ok"] and len(calls) == 1 and "skipped" not in r and r["files"][0].endswith(".mp4")
    assert "imported_to_music" not in r and not kw["music"].imported            # video: not tagged/imported
    assert sync.download_song(f"https://youtu.be/{vid(12)}", "mp4", **kw)["skipped"].endswith("(video)")
    assert sync.find_duplicates(tmp_path / "st", base)["exact"] == [] and mp3.exists()   # mp3+mp4 aren't dupes


def test_two_videos_same_id_are_duplicates(tmp_path, monkeypatch):
    base = tmp_path / "base"
    monkeypatch.setenv("MUSIC_MANAGER_BASE", str(base))
    mk(base, "A", "S", vid(13), "mp4"); b = mk(base, "B", "S", vid(13), "mp4"); mk(base, "A", "S", vid(13), "mp3")
    ex = sync.find_duplicates(tmp_path / "st", base)["exact"]
    assert len(ex) == 1 and ex[0]["kind"] == "video" and ex[0]["remove"] == [str(b)]


def test_nano_warning_and_alias(tmp_path, monkeypatch):
    monkeypatch.setenv("MUSIC_MANAGER_BASE", str(tmp_path / "base"))
    seen = []

    def dl(url, fmt="mp3", **kw):
        seen.append(fmt)
        return {"ok": True, "log": "", "files": []}
    r = sync.download_song(f"https://youtu.be/{vid(14)}", "webm", download=dl, state_dir=tmp_path / "st", music=FakeMusic())
    assert any("nano" in w for w in r["warnings"]) and seen == ["webm"]
    sync.download_song(f"https://youtu.be/{vid(14)}", "aac", download=dl, state_dir=tmp_path / "st", music=FakeMusic())
    assert seen[-1] == "m4a"
    with pytest.raises(ValueError):
        sync.download_song(f"https://youtu.be/{vid(14)}", "avi", download=dl, state_dir=tmp_path / "st")
    with pytest.raises(ValueError):
        sync.sync_likes(fmt="mp4", fetch=lambda: [], state_dir=tmp_path / "st")


def test_downloader_passes_max_height_only_for_video(monkeypatch):
    monkeypatch.setenv("MUSIC_MANAGER_BIN", "/bin/music")
    cmds = []

    def fake(cmd, **kw):
        cmds.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    downloader.download("http://u", "mp4", run=fake, max_height=480)
    downloader.download("http://u", "mp3", run=fake, max_height=480)
    assert "--max-height" in cmds[0] and "--max-height" not in cmds[1]


@pytest.mark.parametrize("fmt,codec", [("flac", ["-c:a", "flac"]), ("ogg", ["-c:a", "vorbis", "-strict", "-2", "-ac", "2"]), ("opus", ["-c:a", "libopus"]),
                                       ("m4a", ["-c:a", "aac"])])
def test_tags_written_for_other_audio_formats(tmp_path, fmt, codec):
    p = tmp_path / f"t.{fmt}"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=duration=1", *codec, str(p)], check=True)
    assert tags.write_tags(str(p), "Pop", "Chill") is True
    import mutagen
    f = mutagen.File(p)
    got = f.get("genre") or f.get("\xa9gen")
    assert [str(x) for x in got] == ["Pop"]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_ipod_fit_shrinks_large_video_and_removes_unconvertible(tmp_path):
    script = Path(__file__).resolve().parents[2] / "lib" / "ipod_fit.sh"
    big = tmp_path / "It's big [x].mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=60:duration=1",
                    "-pix_fmt", "yuv420p", str(big)], check=True)
    subprocess.run(["bash", str(script), str(big)], check=True)
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate", "-of", "csv=p=0", str(big)],
                         capture_output=True, text=True, check=True).stdout.strip()
    assert out == "720,406,30/1"
    bad = tmp_path / "bad.mp4"; bad.write_text("not a video")
    assert subprocess.run(["bash", str(script), str(bad)]).returncode != 0 and not bad.exists()


# ---- import into TV / Books -------------------------------------------------------------------

from yt_likes_sync import apple_apps  # noqa: E402

real_add_to_tv = apple_apps.add_to_tv


def fake_download(tmp_path, ext):
    def dl(url, fmt, **kw):
        p = tmp_path / f"Clip [{vid(30)}].{ext}"
        p.write_text("data")
        return {"ok": True, "files": [{"id": vid(30), "path": str(p)}], "log": ""}
    return dl


def test_mp4_moves_to_tv_and_is_not_downloaded_again(tmp_path):
    lib = tmp_path / "tv" / "Clip.mp4"
    lib.parent.mkdir()

    def fake_osascript(cmd, **kw):
        lib.write_bytes(Path(cmd[-1]).read_bytes())
        return subprocess.CompletedProcess(cmd, 0, stdout=f"{lib}\n", stderr="")
    kw = dict(download=fake_download(tmp_path, "mp4"), state_dir=tmp_path / "st", base=tmp_path / "none",
              to_tv=lambda p: real_add_to_tv(p, run=fake_osascript))
    r = sync.download_song(f"https://youtu.be/{vid(30)}", "mp4", **kw)
    assert r["files"] == [str(lib)] and r["imported"] == 1 and not list(tmp_path.glob("*.mp4"))
    assert sync.download_song(f"https://youtu.be/{vid(30)}", "mp4", **kw)["paths"] == [str(lib)]


@pytest.mark.parametrize("fmt", ["m4b", "audiobook", "podcast"])
def test_audiobook_and_podcast_go_to_books(tmp_path, fmt):
    opened = []
    r = sync.download_song(f"https://youtu.be/{vid(30)}", fmt, download=fake_download(tmp_path, "m4b"),
                           state_dir=tmp_path / "st", base=tmp_path / "none",
                           to_books=lambda p: opened.append(p) or p)
    assert opened == r["files"] and Path(opened[0]).exists() and r["imported"] == 1


def test_failed_tv_import_keeps_the_download(tmp_path):
    def boom(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="not allowed")
    r = sync.download_song(f"https://youtu.be/{vid(30)}", "mp4", download=fake_download(tmp_path, "mp4"),
                           state_dir=tmp_path / "st", base=tmp_path / "none",
                           to_tv=lambda p: real_add_to_tv(p, run=boom))
    assert r["imported"] == 0 and Path(r["files"][0]).exists() and "not imported" in r["warnings"][0]


@pytest.fixture(autouse=True)
def no_real_apple_apps(monkeypatch):
    """No test may import into the real TV or Books library."""
    monkeypatch.setattr(apple_apps, "add_to_tv", lambda p, **kw: p)
    monkeypatch.setattr(apple_apps, "add_to_books", lambda p, **kw: p)
