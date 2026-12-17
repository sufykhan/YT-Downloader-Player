"""Core operations behind the MCP tools (also driven by the CLI for scheduled runs)."""
from __future__ import annotations

import subprocess
from pathlib import Path

from . import apple_apps, config, dedupe, downloader, likes, playlists, search, state, tags
from .music_app import MusicApp

MAX_PER_RUN = 100


def _warn(msgs: list[str], text: str) -> None:
    if text not in msgs:
        msgs.append(text)


def _ingest(st, e: dict, fmt: str, download, base=None) -> tuple[str, dict]:
    """Get one song into state. Reuses a file already on disk instead of downloading it again.
    Returns ("adopted" | "downloaded" | "failed", info)."""
    existing = dedupe.have(st, e["id"], base)
    if existing and e["id"] not in st.tracks:
        path, f = existing[0], {"title": "", "artist": "", "album": ""}
        kind = "adopted"
    elif e["id"] in st.tracks:
        return "adopted", st.tracks[e["id"]]
    else:
        res = (download or downloader.download)(likes.watch_url(e["id"]), fmt)
        f = next((f for f in res["files"] if f["id"] == e["id"]), None) or (res["files"][0] if res["files"] else None)
        if not res["ok"] or not f:
            return "failed", {"id": e["id"], "title": e["title"], "log": res["log"][-300:]}
        path, kind = f["path"], "downloaded"
    st.tracks[e["id"]] = {
        "id": e["id"], "title": f["title"] or e["title"], "artist": f["artist"] or e.get("artist", ""),
        "album": f["album"], "path": path, "format": path.rsplit(".", 1)[-1].lower(), "music_pid": None,
        "genre": "", "mood": "", "synced_at": state.now(),
    }
    return kind, st.tracks[e["id"]]


def _import_pending(st, music, warnings) -> int:
    imported = 0
    pending = [t for t in st.tracks.values() if not t["music_pid"]]
    if pending:
        try:
            for t, pid in zip(pending, music.import_files([t["path"] for t in pending])):
                if pid:
                    t["music_pid"] = pid
                    imported += 1
            st.save()
        except RuntimeError as ex:
            _warn(warnings, f"Saved but not imported into Music (will retry next run): {ex}")
    return imported


def sync_likes(*, dry_run=False, first_run_limit=40, fmt="mp3", import_to_music=True, recent=0,
               max_per_run=MAX_PER_RUN, music: MusicApp | None = None, fetch=None,
               download=None, state_dir=None) -> dict:
    fmt = config.ALIASES.get(fmt.lower(), fmt.lower())
    if fmt not in config.SONG_FORMATS:
        raise ValueError(f"sync_likes needs an audio format {config.SONG_FORMATS}; use download_url for video/audiobook")
    music = music or MusicApp()
    with state.locked(state_dir) as st:
        warnings: list[str] = []
        entries = (fetch or likes.fetch_likes)()  # newest like first
        if not entries:
            raise RuntimeError("YouTube Music returned no liked songs; refusing to continue "
                               "(check the browser login) so nothing is marked as handled.")
        first = not st.data["first_run_done"]
        # recent=N: the newest N likes that were marked handled (e.g. as older baseline) but never
        # downloaded are treated as unseen again. Likes that are in the library stay handled.
        redo = {e["id"] for e in entries[:recent] if e["id"] in st.seen and e["id"] not in st.tracks}
        unseen = [e for e in entries if e["id"] not in st.seen or e["id"] in redo]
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

        for i in redo:
            del st.seen[i]
        downloaded, adopted, failed = [], [], []
        for e in reversed(window):  # oldest first, so "date added" follows like order
            kind, info = _ingest(st, e, fmt, download)
            if kind == "failed":
                failed.append(info)
                continue
            st.seen[e["id"]] = kind
            (downloaded if kind == "downloaded" else adopted).append(e["id"])
            st.save()  # persist per track: a crash never re-downloads finished work
        if downloaded and download is None:
            downloader.reindex()
        for e in baseline:
            st.seen[e["id"]] = "baseline"
        if first:
            st.data["first_run_done"] = True
        st.data["last_run"] = state.now()
        st.save()

        imported = _import_pending(st, music, warnings) if import_to_music else 0
        return {
            "first_run": first, "downloaded": [{"id": i, "title": st.tracks[i]["title"], "artist": st.tracks[i]["artist"]}
                                              for i in downloaded],
            "already_on_disk_adopted": len(adopted), "failed": failed, "imported_to_music": imported,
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


def download_song(url: str, fmt="mp3", force=False, import_to_music=True, music: MusicApp | None = None,
                  download=None, state_dir=None, base=None, max_height=None,
                  to_tv=None, to_books=None) -> dict:
    """One URL. Duplicate-checked (per kind: owning the mp3 doesn't block downloading the video).
    Songs (mp3, m4a, ...) are then registered so they can be tagged, and imported into Music.
    mp4 goes into the TV app as a Movie and m4b into Books; neither is tagged."""
    fmt = config.ALIASES.get(fmt.lower(), fmt.lower())
    if fmt not in config.FORMATS:
        raise ValueError(f"format must be one of {config.FORMATS}")
    kind, vid = config.kind_of(fmt), dedupe.video_id(url)
    dl = download or downloader.download

    def fetch(u):
        return dl(u, fmt, max_height=max_height) if (max_height and download is None) else dl(u, fmt)

    extra = [] if fmt in config.NANO_FORMATS else [f"The iPod nano can't play .{fmt}; use mp3/m4a (audio) or mp4 (video) for it."]
    if vid and not force:
        with state.locked(state_dir) as st:
            have = dedupe.have(st, vid, base, kind)
            if have:
                return {"ok": True, "skipped": f"already downloaded ({kind})", "paths": have,
                        "in_music_app": bool((st.tracks.get(vid) or {}).get("music_pid")),
                        "hint": "Pass force=true to download again."}
    if not vid or fmt not in config.SONG_FORMATS:
        res = fetch(url)
        files, imported = [], 0
        add = {"mp4": to_tv or apple_apps.add_to_tv, "m4b": to_books or apple_apps.add_to_books}.get(fmt)
        for f in res["files"]:
            path = f["path"]
            if add and import_to_music:
                try:
                    path = add(path)
                    imported += 1
                except (RuntimeError, OSError, subprocess.TimeoutExpired) as ex:
                    _warn(extra, f"Saved to {path} but not imported: {ex}")
            files.append(path)
            if f.get("id"):
                with state.locked(state_dir) as st:
                    known = st.data["media"].setdefault(f["id"], [])
                    if path not in known:
                        known.append(path)
                        st.save()
        out = {"ok": res["ok"], "files": files, "imported": imported, "log": res["log"], "warnings": extra}
        out["note"] = ("Not tagged. mp4 is imported into the TV app (Movies), m4b into Books (Audiobooks); "
                       "other formats and playlists of songs stay as files.")
        return out
    music = music or MusicApp()
    with state.locked(state_dir) as st:
        warnings: list[str] = list(extra)
        e = {"id": vid, "title": "", "artist": ""}
        if force:
            st.tracks.pop(vid, None)
        kind_, info = _ingest(st, e, fmt, download, base if not force else Path("/nonexistent"))
        if kind_ == "failed":
            return {"ok": False, "log": info["log"]}
        st.seen[vid] = "manual"  # so a later likes sync won't fetch it again
        st.save()
        imported = _import_pending(st, music, warnings) if import_to_music else 0
        t = st.tracks[vid]
        if [x for x in dedupe.possible_duplicates(st) if vid in x["ids"]]:
            _warn(warnings, "Same title+artist already exists under another video id; run find_duplicates.")
        return {"ok": True, "downloaded": {"id": vid, "title": t["title"], "artist": t["artist"], "path": t["path"]},
                "imported_to_music": imported, "needs_tags": True, "warnings": warnings}


def search_songs(query: str, limit=8, state_dir=None, **kw) -> dict:
    with state.locked(state_dir) as st:
        return search.search_songs(query, st, limit, **kw)


def find_duplicates(state_dir=None, base=None) -> dict:
    with state.locked(state_dir) as st:
        return dedupe.find_duplicates(st, base)


def remove_duplicates(dry_run=True, state_dir=None, base=None, trash=None) -> dict:
    with state.locked(state_dir) as st:
        return dedupe.remove_duplicates(st, base, dry_run, trash)
