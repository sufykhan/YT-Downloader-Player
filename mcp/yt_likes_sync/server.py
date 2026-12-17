"""MCP server (stdio). Tools are thin wrappers over sync.py."""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from . import config, downloader, sync

mcp = FastMCP(
    "yt-likes-ipod",
    instructions=(
        "Moves YouTube Music likes into the Mac's Music app so Finder can sync them to an iPod nano 7.\n"
        "Typical flow: sync_likes -> untagged_tracks -> YOU pick a genre and mood for each track from your "
        "own knowledge of the song -> tag_tracks -> build_playlists. Use shuffle_playlist for shuffled mixes.\n"
        "Requests to download something: if the user names a song, call search_songs, then download_url. "
        "Map their words to a format: 'video' / 'watch' -> mp4 (add max_height 480 for the iPod); "
        "'audiobook' / 'book' / 'podcast' -> m4b; 'lossless' / 'FLAC' -> flac; no format words -> mp3. Do not default to "
        "mp3 when they said video. If search_songs returns several close matches (e.g. studio vs live vs lyric "
        "video) or the best match is unclear, list them and ask before downloading; if one is clearly right, "
        "just download it. If the result says already downloaded, tell the user instead of forcing. If a "
        "search finds nothing for a non-music video, ask for the link.\n"
        "Moods: use a small consistent set (e.g. Chill, Happy, Energetic, Focus, Workout, Party, Romantic, "
        "Melancholy, Dark, Nostalgic) so playlists stay few. Genres: broad ones (Pop, Hip-Hop, Rock, "
        "Electronic, R&B, Indie, Bollywood, Classical...). Prefer a dry_run first on the very first sync."
    ),
)


class TagItem(BaseModel):
    id: str = Field(description="track id from untagged_tracks")
    genre: str = ""
    mood: str = ""


@mcp.tool()
def search_songs(query: str, limit: int = 8) -> dict:
    """Fuzzy-search a song by name, in your YouTube Music likes first and then YouTube Music.
    Works with any script; if the query is e.g. Devanagari and finds nothing, retry with a romanized
    spelling (e.g. 'kaun mera hai dulara'). Each result has a url and already_have. Show the candidates to
    the user if the best match is not obvious, then pass the chosen url to download_url."""
    return sync.search_songs(query, limit)


@mcp.tool()
def download_url(url: str, format: str = "mp3", force: bool = False, import_to_music: bool = True,
                 max_height: int = 0) -> dict:
    """Download a URL via the existing downloader app. Formats: audio mp3, m4a (AAC), alac, wav, flac, opus,
    ogg; audiobook m4b; video mp4 (H.264, plays on Apple devices), mkv, webm. max_height caps video
    resolution (e.g. 480). The iPod nano plays mp3/m4a/alac/wav/m4b/mp4 only. Skips what is already
    downloaded in that kind (audio/video/audiobook) unless force=true. New songs are imported into
    Music and need tags (untagged_tracks -> tag_tracks). mp4 is imported into the TV app as a Movie, m4b
    (also 'audiobook' or 'podcast') into Books; the Podcasts app can't take local files. Set
    import_to_music=false to skip any import."""
    return sync.download_song(url, format, force, import_to_music, max_height=max_height or None)


@mcp.tool()
def find_duplicates() -> dict:
    """Re-verify the library: 'exact' = the same video stored more than once on disk; 'possible' = same
    title+artist under different videos (e.g. audio vs lyric video; report only, your decision)."""
    return sync.find_duplicates()


@mcp.tool()
def remove_duplicates(dry_run: bool = True) -> dict:
    """Move extra exact copies to the Trash (recoverable). Defaults to a preview: show the user the list
    and only call with dry_run=false after they agree. Never touches the Music app's own library files."""
    return sync.remove_duplicates(dry_run)


@mcp.tool()
def sync_likes(dry_run: bool = False, first_run_limit: int = 40, format: str = "mp3",
               import_to_music: bool = True, recent: int = 0) -> dict:
    """Download newly liked YouTube Music songs and import them into the Music app.
    First ever run: only the newest `first_run_limit` likes (YouTube exposes no like dates, so '30 days'
    can't be computed; pick a number matching ~30 days of liking, preview with dry_run). Everything older
    is recorded as already handled. Later runs: only likes not seen before.
    `recent`=N also re-fetches any of the newest N likes that were marked handled without being
    downloaded; likes already in the library are left alone."""
    return sync.sync_likes(dry_run=dry_run, first_run_limit=first_run_limit, fmt=format,
                           import_to_music=import_to_music, recent=recent)


@mcp.tool()
def untagged_tracks(limit: int = 100) -> list[dict]:
    """Tracks missing a genre or mood. Decide both for each, then call tag_tracks."""
    return sync.untagged(limit)


@mcp.tool()
def tag_tracks(tags: list[TagItem]) -> dict:
    """Set genre/mood (stored in Grouping) on tracks: in the files, and in the Music app."""
    return sync.tag_tracks([t.model_dump() for t in tags])


@mcp.tool()
def list_tracks(mood: str = "", genre: str = "", artist: str = "") -> dict:
    """Library overview: group sizes by mood/genre/artist, plus tracks matching the optional filters."""
    return sync.list_tracks(mood or None, genre or None, artist or None)


@mcp.tool()
def build_playlists(group_by: list[str] = ["mood", "genre", "artist"], min_artist_tracks: int = 3) -> dict:
    """(Re)build regular playlists in the Music app's 'YT Likes' folder, one per mood/genre/artist.
    Tick them in Finder > iPod > Music > Sync selected playlists."""
    return sync.build_playlists(tuple(group_by), min_artist_tracks)


@mcp.tool()
def shuffle_playlist(by: str = "all", value: str = "", name: str = "", limit: int = 0, seed: int | None = None) -> dict:
    """Create/refresh a pre-shuffled playlist (same artist rarely back to back) for the iPod.
    by: all | mood | genre | artist, with value (e.g. by=mood value=Chill). limit caps track count."""
    return sync.shuffle_playlist(by, value or None, name or None, limit or None, seed)


@mcp.tool()
def status() -> dict:
    """Sync state: last run, track counts, how many still need tags or Music import."""
    return sync.status()


def main() -> None:
    mcp.run()
