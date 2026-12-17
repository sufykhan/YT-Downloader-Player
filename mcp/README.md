# yt-likes-ipod: Claude connector (local MCP server)

YouTube Music likes -> your downloader (`music dl`) -> Music app -> mood/genre/artist playlists -> Finder sync to the iPod nano 7.

## Setup (on the Mac mini)
```bash
brew install yt-dlp ffmpeg          # ffmpeg is needed for mp3/m4a conversion + cover art
cd <repo>/mcp && ./setup.sh         # makes .venv, prints the register command
claude mcp add yt-likes -- <repo>/mcp/.venv/bin/python -m yt_likes_sync   # Claude Code
```
Claude Desktop: add to `claude_desktop_config.json`
```json
{"mcpServers": {"yt-likes": {"command": "<repo>/mcp/.venv/bin/python", "args": ["-m", "yt_likes_sync"],
  "cwd": "<repo>/mcp"}}}
```
macOS prompts: allow the app running the server to **control Music** (Automation) and, for Safari cookies,
give it **Full Disk Access**. Chrome is the default; set `MUSIC_MANAGER_BROWSER` (e.g. `safari`) in the server `env` to use another browser.

## Tools
| Tool | What it does |
|---|---|
| `search_songs(query)` | Fuzzy search of your likes first, then YouTube Music; returns links, flags songs you already have. Claude retries with a romanized spelling if a Devanagari query finds nothing. |
| `download_url(url, format, force)` | Sends URL + format to `music dl`: audio `mp3 m4a alac wav flac opus ogg`, audiobook `m4b`, video `mp4 mkv webm` (+ `max_height`), **after checking you don't already have it** (by video id: this connector's records plus any `[id]` file under your music folder, including ones from plain `music dl`). New songs are imported into Music and ready to tag. |
| `find_duplicates` / `remove_duplicates` | Exact = same video stored twice (extra copies go to the Trash; preview first, `dry_run` by default). Possible = same title+artist under different videos, reported only. The Music app's own library files are never touched. |
| `sync_likes(dry_run, first_run_limit, format)` | Downloads new likes, imports them into Music. |
| `untagged_tracks` / `tag_tracks` | Claude picks genre + mood per song; written to the files (Genre, Grouping) and the Music app. |
| `build_playlists` | Regular playlists `Mood - X`, `Genre - X`, `Artist - X` in the Music folder **YT Likes**. |
| `shuffle_playlist(by, value, limit)` | Pre-shuffled playlist (no same artist back to back). |
| `list_tracks`, `status` | Overview. |

**Formats.** The iPod nano plays `mp3 m4a alac wav m4b` and H.264 `mp4` only; flac/opus/ogg/mkv/webm are fine for your Mac but Claude will warn
they won't play on the nano. Songs (audio formats) are tagged, tracked and imported into Music. Video and audiobooks are downloaded and duplicate-checked
but not tagged/imported (open m4b in Books, mp4 in Music/TV). Duplicate checks are per kind, so owning the mp3 never blocks downloading the video.

## How "liked recently" works
YouTube gives **no like dates**, only the order (newest first). So:
* **First run:** takes the newest `first_run_limit` likes (default 40, roughly 30 days for a typical listener; ask Claude to `dry_run` and
  adjust). All older likes are recorded as handled and never downloaded.
* **Later runs:** every like not seen before. Failed downloads are retried; un-liking never deletes anything.

Scheduling (yours to set up): either a Claude scheduled task that calls `sync_likes` then tags/builds playlists, or
launchd/cron running `<repo>/mcp/.venv/bin/python -m yt_likes_sync sync` (sync only; tagging needs Claude).

## Getting it onto the nano
Plug in, Finder > iPod > Music > "Sync music onto iPod" > **Selected playlists**, tick the ones in *YT Likes*. Playlists are
refreshed in place, so your Finder ticks survive rebuilds. (The Music app's scripting can't create *smart* playlists, so these are regular
ones rebuilt from the tags; you can still make your own smart playlist on Grouping/Genre.)

State lives in `~/.local/share/music_manager/yt_likes/state.json`. Tests: `pip install pytest && pytest mcp/tests` (needs ffmpeg).

**Where downloads go.** `mp4` is imported into the TV app as a Movie (the downloaded copy is removed once TV holds an identical one). `m4b` opens in Books. `podcast` is treated as `m4b`, because the Podcasts app cannot import local files. `import_to_music=false` skips the import.
