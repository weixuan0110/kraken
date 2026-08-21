#!/usr/bin/env bash
# screen_record.sh — companion script for /report-capture.
#
# Claude cannot trigger OS-level screen capture itself. This is a script the
# *user* runs locally, alongside Claude driving a browser repro via the
# claude-in-chrome skill, to record evidence video for a finding.
#
# Usage:
#   ./tools/screen_record.sh start findings/<target>/<finding>/evidence/repro.mp4
#   ./tools/screen_record.sh stop
#
# Linux (X11) uses ffmpeg x11grab. On Wayland or macOS, install ffmpeg and
# adjust the capture backend below (wf-recorder / avfoundation respectively)
# — this script only covers the common X11 case out of the box.

set -euo pipefail

PIDFILE="/tmp/kraken-screen-record.pid"

usage() {
  echo "Usage: $0 start <output.mp4> | stop" >&2
  exit 1
}

cmd="${1:-}"

case "$cmd" in
  start)
    out="${2:-}"
    [ -z "$out" ] && usage
    if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
      echo "already recording (pid $(cat "$PIDFILE")) — run 'stop' first" >&2
      exit 1
    fi
    if ! command -v ffmpeg >/dev/null 2>&1; then
      echo "ffmpeg not found — install it first (apt install ffmpeg)" >&2
      exit 1
    fi
    mkdir -p "$(dirname "$out")"
    if [ -n "${WAYLAND_DISPLAY:-}" ]; then
      echo "Wayland session detected — x11grab won't work here." >&2
      echo "Install wf-recorder and record manually, then move the file to: $out" >&2
      exit 1
    fi
    display="${DISPLAY:-:0}"
    ffmpeg -y -f x11grab -video_size "$(xdpyinfo | awk '/dimensions/{print $2}')" \
      -i "$display" -f pulse -i default -c:v libx264 -preset ultrafast \
      -pix_fmt yuv420p "$out" \
      > /tmp/kraken-screen-record.log 2>&1 &
    echo $! > "$PIDFILE"
    echo "recording -> $out (pid $(cat "$PIDFILE")). Run '$0 stop' when done."
    ;;
  stop)
    if [ ! -f "$PIDFILE" ]; then
      echo "no active recording" >&2
      exit 1
    fi
    pid="$(cat "$PIDFILE")"
    kill -INT "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
    rm -f "$PIDFILE"
    echo "stopped."
    ;;
  *)
    usage
    ;;
esac
