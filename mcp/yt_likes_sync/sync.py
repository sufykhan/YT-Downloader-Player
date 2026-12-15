"""Core operations behind the MCP tools (also driven by the CLI for scheduled runs)."""
from __future__ import annotations

from . import config, downloader, likes, playlists, state, tags
from .music_app import MusicApp

MAX_PER_RUN = 100


def _warn(msgs: list[str], text: str) -> None:
    if text not in msgs:
        msgs.append(text)


def sync_likes(*, dry_run=False, first_run_limit=40, fmt="mp3", import_to_music=True,
               max_per_run=MAX_PER_RUN, music: MusicApp | None = None, fetch=None,
               download=None, state_dir=None) -> dict:
    music = music or MusicApp()
    with state.locked(state_dir) as st:
        warnings: list[str] = []
        entries = (fetch or likes.fetch_likes)()  # newest like first
        if not entries:
            raise RuntimeError("YouTube Music returned no liked songs; refusing to continue "
                               "(check the browser login) so nothing is marked as handled.")
        first = not st.data["first_run_done"]
        unseen = [e for e in entries if e["id"] not in st.seen]
        if first:
            # YouTube exposes no like timestamps, so "last 30 days" can't be computed exactly.
            # The first run takes the newest N likes; everything older is recorded as baseline.
            window, baseline = unseen[:first_run_limit], unseen[first_run_limit:]
        else:
            window, baseline = unseen, []
        if len(window) > max_per_run:
            _warn(warnings, f"{len(window)} new likes; downloading the newest {max_per_run} now, rest next run.")
            window = window[:max_per_run]

        preview = [{"id": e["id"], "title": e["title"], "artist": e["artist"]} for e in window]
        if dry_run:
            return {"dry_run": True, "first_run": first, "would_download": preview,
                    "would_skip_as_older_baseline": len(baseline), "warnings": warnings}

        downloaded, failed = [], []
        for e in reversed(window):  # oldest first, so "date added" follows like order
            res = (download or downloader.download)(likes.watch_url(e["id"]), fmt)
            f = next((f for f in res["files"] if f["id"] == e["id"]), None) or (res["files"][0] if res["files"] else None)
            if not res["ok"] or not f:
                failed.append({"id": e["id"], "title": e["title"], "log": res["log"][-300:]})
                continue
            st.tracks[e["id"]] = {
                "id": e["id"], "title": f["title"] or e["title"], "artist": f["artist"] or e["artist"],
                "album": f["album"], "path": f["path"], "format": fmt, "music_pid": None,
                "genre": "", "mood": "", "synced_at": state.now(),
            }
            st.seen[e["id"]] = "downloaded"
            downloaded.append(e["id"])
            st.save()  # persist per track: a crash never re-downloads finished work
        if downloaded and download is None:
            downloader.reindex()
        for e in baseline:
            st.seen[e["id"]] = "baseline"
        if first:
            st.data["first_run_done"] = True
        st.data["last_run"] = state.now()
        st.save()

        imported = 0
        pending = [t for t in st.tracks.values() if not t["music_pid"]]
        if import_to_music and pending:
            try:
                for t, pid in zip(pending, music.import_files([t["path"] for t in pending])):
                    if pid:
                        t["music_pid"] = pid
                        imported += 1
                st.save()
            except RuntimeError as ex:
                _warn(warnings, f"Downloaded but not imported into Music (will retry next run): {ex}")
        return {
            "first_run": first, "downloaded": [{"id": i, "title": st.tracks[i]["title"], "artist": st.tracks[i]["artist"]}
                                              for i in downloaded],
            "failed": failed, "imported_to_music": imported,
            "skipped_older_baseline": len(baseline),
            "untagged_tracks": sum(1 for t in st.tracks.values() if not (t["genre"] and t["mood"])),
            "warnings": warnings,
        }


def untagged(limit=100, state_dir=None) -> list[dict]:
    with state.locked(state_dir) as st:
        rows = [t for t in st.tracks.values() if not (t["genre"] and t["mood"])]
        return [{k: t[k] for k in ("id", "title", "artist", "album", "genre", "mood")} for t in rows[:limit]]


def tag_tracks(items: list[dict], music: MusicApp | None = None, state_dir=None) -> dict:
    music = music or MusicApp()
    with state.locked(state_dir) as st:
        applied, unknown, warnings, osa = [], [], [], []
        for it in items:
            t = st.tracks.get(it["id"])
            if not t:
                unknown.append(it["id"])
                continue
            genre = playlists.norm(it.get("genre")) or t["genre"]
            mood = playlists.norm(it.get("mood")) or t["mood"]
            t["genre"], t["mood"] = genre, mood
            if not tags.write_tags(t["path"], genre, mood) and t["format"] != "wav":
                _warn(warnings, f"File missing, tags not written to disk for: {t['title']}")
            if t["music_pid"]:
                osa.append((t["music_pid"], genre, mood))
            applied.append(t["id"])
        st.save()
        try:
            music.set_tags(osa)
        except RuntimeError as ex:
            _warn(warnings, str(ex))
        return {"tagged": len(applied), "unknown_ids": unknown, "warnings": warnings}


def list_tracks(mood=None, genre=None, artist=None, state_dir=None) -> dict:
    with state.locked(state_dir) as st:
        rows = list(st.tracks.values())
        for key, want in (("mood", mood), ("genre", genre), ("artist", artist)):
            if want:
                rows = [t for t in rows if (t[key] or "").lower() == want.lower()]
        groups = {k: {lbl: len(v) for lbl, v in playlists.group(list(st.tracks.values()), k).items()}
                  for k in playlists.KEYS}
        return {"total": len(st.tracks), "groups": groups,
                "tracks": [{k: t[k] for k in ("id", "title", "artist", "genre", "mood")} for t in rows]}


def build_playlists(group_by=("mood", "genre", "artist"), min_artist_tracks=3, music: MusicApp | None = None,
                    state_dir=None) -> dict:
    music = music or MusicApp()
    with state.locked(state_dir) as st:
        tracks = list(st.tracks.values())
        made = {}
        for key in group_by:
            for label, items in playlists.group(tracks, key, min_artist_tracks if key == "artist" else 1).items():
                name = playlists.playlist_name(key, label)
                made[name] = music.write_playlist(name, [t["music_pid"] for t in items])
        return {"playlists": made, "folder": config.PLAYLIST_FOLDER}


def shuffle_playlist(by="all", value=None, name=None, limit=None, seed=None,
                     music: MusicApp | None = None, state_dir=None) -> dict:
    music = music or MusicApp()
    with state.locked(state_dir) as st:
        tracks = [t for t in st.tracks.values() if t["music_pid"]]
        if by != "all":
            if by not in playlists.KEYS or not value:
                raise ValueError("by must be 'all' or one of mood/genre/artist, with value set")
            tracks = [t for t in tracks if (t[by] or "").lower() == value.lower()]
        if not tracks:
            raise ValueError("No matching tracks in the Music library.")
        order = playlists.spread_shuffle(tracks, seed)[: limit or None]
        label = name or f"Shuffle - {value or 'All'}"
        n = music.write_playlist(label, [t["music_pid"] for t in order])
        return {"playlist": label, "tracks_added": n, "order": [f"{t['artist']} - {t['title']}" for t in order]}


def status(state_dir=None) -> dict:
    with state.locked(state_dir) as st:
        t = list(st.tracks.values())
        return {"first_run_done": st.data["first_run_done"], "last_run": st.data["last_run"],
                "tracks": len(t), "untagged": sum(1 for x in t if not (x["genre"] and x["mood"])),
                "not_in_music_app": sum(1 for x in t if not x["music_pid"]),
                "handled_likes": len(st.seen)}
