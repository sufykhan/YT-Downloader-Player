# dl.sh - download command using yt-dlp
#
# Usage: music dl [-f|--format FMT] [--max-height N] [--manifest FILE] [--no-index] <URL> [FolderName]
#
#   --format     audio: mp3 (default) m4a alac wav flac opus ogg   (aac = m4a)
#                audiobook: m4b      video: mp4 mkv webm
#                iPod nano 7 plays mp3, m4a, alac, wav, m4b and H.264 mp4; flac/opus/ogg/mkv/webm will not play on it.
#   --max-height video only: cap the resolution, e.g. 360 (mp4 defaults to 480)
#                mp4 is always fitted to the iPod nano 7 limits (720x576, 30 fps) by ipod_fit.sh
#   --manifest   append one JSON line per finished file: {id,title,artist,album,uploader,filepath}
#   --no-index   skip the index rebuild (callers doing many downloads rebuild once at the end)
#
# Set MUSIC_MANAGER_BROWSER=none to skip browser cookies (public videos only).

_dl_usage() {
  echo "Usage: music dl [-f|--format FMT] [--max-height N] [--manifest FILE] [--no-index] <URL> [FolderName]"; echo "  FMT: mp3 m4a alac wav flac opus ogg | m4b (audiobook) | mp4 mkv webm (video)"
}

dl_cmd() {
  _require yt-dlp || return 1
  local FORMAT="mp3" MANIFEST="" REINDEX=1 MAXH=""
  local -a pos=()
  while [ $# -gt 0 ]; do
    case "$1" in
      -f|--format|--manifest|--max-height)
        [ $# -ge 2 ] || { echo "Missing value for $1"; return 2; }
        case "$1" in --manifest) MANIFEST="$2" ;; --max-height) MAXH="$2" ;; *) FORMAT="$2" ;; esac
        shift 2 ;;
      --no-index) REINDEX=0; shift ;;
      -h|--help) _dl_usage; return 0 ;;
      --) shift; while [ $# -gt 0 ]; do pos+=("$1"); shift; done ;;
      -*) echo "Unknown option: $1"; _dl_usage; return 2 ;;
      *) pos+=("$1"); shift ;;
    esac
  done
  if [ "${#pos[@]}" -lt 1 ]; then _dl_usage; return 1; fi
  local URL="${pos[0]}" CUSTOM=""
  if [ "${#pos[@]}" -ge 2 ]; then CUSTOM="${pos[1]}"; fi

  local KIND="audio"
  case "$FORMAT" in
    mp3|m4a|alac|wav|flac|opus) ;;
    aac) FORMAT="m4a" ;;
    ogg) FORMAT="vorbis" ;;
    m4b) KIND="audiobook" ;;
    mp4|mkv|webm) KIND="video" ;;
    *) echo "Unsupported format '$FORMAT' (mp3 m4a alac wav flac opus ogg m4b mp4 mkv webm)"; return 2 ;;
  esac
  case "$MAXH" in ""|*[!0-9]*) [ -z "$MAXH" ] || { echo "--max-height must be a number"; return 2; } ;; esac

  local FOLDER
  if [ -n "$CUSTOM" ]; then FOLDER="$CUSTOM"; else
    FOLDER=$(yt-dlp --flat-playlist --print "%(playlist_title)s" "$URL" 2>/dev/null | head -n1 || true)
    [ -z "$FOLDER" ] && FOLDER=$(date +"%Y-%m-%d")
  fi
  local DOWNLOAD_DIR="$BASE_DIR/$FOLDER"
  mkdir -p "$DOWNLOAD_DIR"; cd "$DOWNLOAD_DIR" || return 1

  local -a args=(--embed-metadata --ignore-errors -o "%(title).80s [%(id)s].%(ext)s")
  case "$KIND" in
    audio)
      args+=(-x --audio-format "$FORMAT" --audio-quality 0)
      case "$FORMAT" in mp3|m4a|alac) args+=(--embed-thumbnail --convert-thumbnails jpg) ;; esac
      # ogg needs libvorbis, which Homebrew ships only in the keg-only ffmpeg-full
      if [ "$FORMAT" = "vorbis" ]; then
        local FULL="${HOMEBREW_PREFIX:-/opt/homebrew}/opt/ffmpeg-full/bin"
        [ -x "$FULL/ffmpeg" ] && args+=(--ffmpeg-location "$FULL")
      fi ;;
    audiobook)  # an m4b is an m4a with the audiobook extension; renamed after download
      args+=(-x --audio-format m4a --audio-quality 0 --embed-chapters) ;;
    video)
      if [ "$FORMAT" = "mp4" ]; then
        _require ffmpeg || return 1
        MAXH="${MAXH:-480}"
        args+=(--exec "after_move:bash $(printf '%q' "$(dirname "${BASH_SOURCE[0]}")/ipod_fit.sh") {}")
      fi
      local H=""; [ -n "$MAXH" ] && H="[height<=?$MAXH]"
      local FB=""; [ -n "$MAXH" ] && FB="/wv*+wa/w"   # nothing under the cap: take the smallest, don't fail
      case "$FORMAT" in
        mp4)  # H.264 + AAC so QuickTime / Music / iPod can play it
          args+=(-f "bv*[vcodec^=avc1]${H}+ba[ext=m4a]/b[ext=mp4]${H}/bv*${H}+ba/b${H}${FB}" --merge-output-format mp4) ;;
        webm) args+=(-f "bv*[ext=webm]${H}+ba[ext=webm]/bv*${H}+ba/b${H}${FB}" --merge-output-format webm) ;;
        mkv)  args+=(-f "bv*${H}+ba/b${H}${FB}" --merge-output-format mkv --remux-video mkv) ;;
      esac ;;
  esac
  if [ "$BROWSER" != "none" ]; then args+=(--cookies-from-browser "$BROWSER"); fi
  if [ -n "$MANIFEST" ]; then
    : >> "$MANIFEST"
    args+=(--print-to-file 'after_move:%(.{id,title,artist,album,uploader,filepath})j' "$MANIFEST")
  fi

  log "Downloading ($FORMAT) into $DOWNLOAD_DIR ..."
  local rc=0 MARK=""
  if [ "$KIND" = "audiobook" ]; then MARK="$(mktemp)"; fi
  yt-dlp "${args[@]}" "$URL" || rc=$?
  if [ -n "$MARK" ]; then
    find . -maxdepth 1 -type f -name '*.m4a' -newer "$MARK" -print0 2>/dev/null |
      while IFS= read -r -d '' f; do mv -n -- "$f" "${f%.m4a}.m4b"; done
    [ -n "$MANIFEST" ] && sed -i.bak 's/\.m4a"}$/.m4b"}/' "$MANIFEST" && rm -f "$MANIFEST.bak"
    rm -f "$MARK"
  fi
  if [ "$rc" -eq 0 ]; then log "Download complete."; else log "yt-dlp exited with status $rc."; fi
  # update index after download
  if [ "$REINDEX" -eq 1 ]; then index_cmd; fi
  return "$rc"
}
