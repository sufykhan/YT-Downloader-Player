#!/usr/bin/env bash
# ipod_fit.sh - make an mp4 playable on the iPod nano 7, replacing it in place.
# Limits (Apple): H.264 up to 720x576, 30 fps, level 3.0, AAC stereo, 48 kHz.
# A file already inside the limits is left untouched. If conversion fails the
# file is removed, so only videos the iPod can sync are ever kept.

set -u
f="${1:?Usage: ipod_fit.sh FILE.mp4}"

probe() { ffprobe -v error -select_streams "$1" -show_entries "stream=$2" -of default=nw=1:nk=1 "$f" | head -n1; }

fits() {
  local w h level fps
  [ "$(probe v:0 codec_name)" = "h264" ] || return 1
  w=$(probe v:0 width); h=$(probe v:0 height); level=$(probe v:0 level); fps=$(probe v:0 avg_frame_rate)
  [ "$w" -le 720 ] && [ "$h" -le 576 ] && [ "$level" -le 30 ] || return 1
  awk -F/ -v r="$fps" 'BEGIN { split(r, a, "/"); exit !(a[2] > 0 && a[1] / a[2] <= 30.01) }' || return 1
  case "$(probe a:0 codec_name)" in ""|aac) ;; *) return 1 ;; esac
}

fits && exit 0

tmp="${f%.*}.ipodfit.tmp.mp4"
if ffmpeg -nostdin -v error -y -i "$f" -map 0:v:0 -map '0:a:0?' -map_metadata 0 \
     -vf "scale='min(720,iw)':'min(576,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2" \
     -fpsmax 30 -c:v libx264 -profile:v main -level:v 3.0 -pix_fmt yuv420p -crf 21 -maxrate 2500k -bufsize 5000k \
     -c:a aac -b:a 160k -ar 48000 -ac 2 -movflags +faststart "$tmp"; then
  mv -f -- "$tmp" "$f"
else
  rm -f -- "$tmp" "$f"
  echo "ipod_fit: could not convert, removed: $f" >&2
  exit 1
fi
