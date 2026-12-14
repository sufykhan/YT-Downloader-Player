# dl.sh - download command using yt-dlp
#
# Usage: music dl [-f|--format mp3|m4a|alac|wav] [--manifest FILE] [--no-index] <URL> [FolderName]
#
#   --format     audio format (default mp3). iPod nano 7 plays mp3, m4a (AAC), alac, wav.
#   --manifest   append one JSON line per finished file: {id,title,artist,album,uploader,filepath}
#   --no-index   skip the index rebuild (callers doing many downloads rebuild once at the end)
#
# Set MUSIC_MANAGER_BROWSER=none to skip browser cookies (public videos only).

_dl_usage() {
  echo "Usage: music dl [-f|--format mp3|m4a|alac|wav] [--manifest FILE] [--no-index] <URL> [FolderName]"
}

dl_cmd() {
  _require yt-dlp || return 1
  local FORMAT="mp3" MANIFEST="" REINDEX=1
  local -a pos=()
  while [ $# -gt 0 ]; do
    case "$1" in
      -f|--format|--manifest)
        [ $# -ge 2 ] || { echo "Missing value for $1"; return 2; }
        if [ "$1" = "--manifest" ]; then MANIFEST="$2"; else FORMAT="$2"; fi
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

  case "$FORMAT" in
    mp3|m4a|alac|wav) ;;
    aac) FORMAT="m4a" ;;
    *) echo "Unsupported format '$FORMAT' (use mp3, m4a, alac or wav - the iPod nano can't play others)"; return 2 ;;
  esac

  local FOLDER
  if [ -n "$CUSTOM" ]; then FOLDER="$CUSTOM"; else
    FOLDER=$(yt-dlp --flat-playlist --print "%(playlist_title)s" "$URL" 2>/dev/null | head -n1 || true)
    [ -z "$FOLDER" ] && FOLDER=$(date +"%Y-%m-%d")
  fi
  local DOWNLOAD_DIR="$BASE_DIR/$FOLDER"
  mkdir -p "$DOWNLOAD_DIR"; cd "$DOWNLOAD_DIR" || return 1

  local -a args=(-x --audio-format "$FORMAT" --audio-quality 0 --embed-metadata --ignore-errors
                 -o "%(title).80s [%(id)s].%(ext)s")
  if [ "$BROWSER" != "none" ]; then args+=(--cookies-from-browser "$BROWSER"); fi
  case "$FORMAT" in
    mp3|m4a|alac) args+=(--embed-thumbnail --convert-thumbnails jpg) ;;
  esac
  if [ -n "$MANIFEST" ]; then
    : >> "$MANIFEST"
    args+=(--print-to-file 'after_move:%(.{id,title,artist,album,uploader,filepath})j' "$MANIFEST")
  fi

  log "Downloading ($FORMAT) into $DOWNLOAD_DIR ..."
  local rc=0
  yt-dlp "${args[@]}" "$URL" || rc=$?
  if [ "$rc" -eq 0 ]; then log "Download complete."; else log "yt-dlp exited with status $rc."; fi
  # update index after download
  if [ "$REINDEX" -eq 1 ]; then index_cmd; fi
  return "$rc"
}
