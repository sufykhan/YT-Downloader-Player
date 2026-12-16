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
give it **Full Disk Access**. Set `MUSIC_MANAGER_BROWSER=chrome` (etc.) in the server `env` if you aren't on Safari.

## Tools
| Tool | What it does |
|---|---|
| `search_songs(query)` | Fuzzy search of your likes first, then YouTube Music; returns links, flags songs you already have. Claude retries with a romanized spelling if a Devanagari query finds nothing. |
| `download_url(url, format, force)` | Sends URL + format (mp3/m4a/alac/wav) to `music dl`, **after checking you don't already have it** (by video id: this connector's records plus any `[id]` file under your music folder, including ones from plain `music dl`). New songs are imported into Music and ready to tag. |
| `find_duplicates` / `remove_duplicates` | Exact = same video stored twice (extra copies go to the Trash; preview first, `dry_run` by default). Possible = same title+artist under different videos, reported only. The Music app's own library files are never touched. |
| `sync_likes(dry_run, first_run_limit, format)` | Downloads new likes, imports them into Music. |
| `untagged_tracks` / `tag_tracks` | Claude picks genre + mood per song; written to the files (Genre, Grouping) and the Music app. |
| `build_playlists` | Regular playlists `Mood - X`, `Genre - X`, `Artist - X` in the Music folder **YT Likes**. |
| `shuffle_playlist(by, value, limit)` | Pre-shuffled playlist (no same artist back to back). |
| `list_tracks`, `status` | Overview. |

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
