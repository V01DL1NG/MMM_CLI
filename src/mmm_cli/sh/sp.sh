#!/usr/bin/env bash
# sp.sh — control the Spotify app from the terminal (macOS)
#
# It talks to the app through AppleScript: no sign-in, no tokens, no network
# calls of its own ("find" is separate, see sp-find.sh). It never starts Spotify,
# except with "sp open".
# Bash 3.2 is enough.
set -uo pipefail

usage() {
  cat <<'TXT'
Usage: sp [command]

  status                 what is playing (the default)
  play [link]            resume, or play a Spotify link or spotify: URI
  pause | toggle         pause, or switch between play and pause
  next | prev            skip
  seek <time>            1:30 or 90 jumps there; +15 or -15 moves
  vol [level]            show or set the volume: 40, +10, -10
  shuffle [on|off]       switch shuffle
  repeat [on|off]        switch repeat
  link                   print a link to the current track
  open                   open the Spotify app
  find [words]           search your library or all of Spotify, then play
  viz                    open spotify_player with its audio visualizer on
  help                   this text
TXT
}

die() { echo "sp: $1" >&2; exit 1; }

# Runs lines inside "tell application Spotify". Values from outside go in as
# arguments (item 1 of argv), never into the script text.
spotify() { # <script> [argument]
  osascript - "${2:-}" 2>/dev/null <<APPLESCRIPT
on run argv
  if application "Spotify" is not running then return "not-running"
  tell application "Spotify"
$1
  end tell
end run
APPLESCRIPT
}

# like spotify, but stops with a reason when it cannot be done
ask() { # <script> [argument]
  local out
  out="$(spotify "$1" "${2:-}")" \
    || die "Spotify did not answer. Allow this terminal under System Settings > Privacy & Security > Automation."
  [ "$out" != not-running ] || die "Spotify is not running (try: sp open)"
  printf '%s' "$out"
}

# Titles are untrusted: control characters could send codes to the terminal
clean() { printf '%s' "$1" | LC_ALL=C tr -d '\000-\037\177'; }

# AppleScript writes decimals with a comma in some locales; keep whole numbers
whole() {
  local n="${1%%[.,]*}"
  case "$n" in ''|*[!0-9]*) echo 0 ;; *) echo "$((10#$n))" ;; esac
}

number() { case "$1" in ''|*[!0-9]*) return 1 ;; esac; [ ${#1} -le 6 ]; }

clock() { printf '%d:%02d' $(($1 / 60)) $(($1 % 60)); }

seconds() { # <90 | 1:30>
  local m s
  case "$1" in
    *:*) m="${1%%:*}"; s="${1#*:}"
         number "$m" && number "$s" && [ ${#s} -eq 2 ] && [ $((10#$s)) -lt 60 ] || return 1
         echo $((10#$m * 60 + 10#$s)) ;;
    *)   number "$1" || return 1; echo $((10#$1)) ;;
  esac
}

# A spotify: URI from a URI or a share link; fails for anything else
uri() { # <link>
  local in="$1" kind id rest
  case "$in" in
    https://open.spotify.com/*)
      rest="${in#https://open.spotify.com/}"
      rest="${rest%%\?*}"; rest="${rest%%#*}"; rest="${rest%/}"
      case "$rest" in intl-*/*) rest="${rest#*/}" ;; esac
      case "$rest" in */*) in="spotify:${rest%%/*}:${rest#*/}" ;; *) return 1 ;; esac ;;
  esac
  case "$in" in spotify:*:*) ;; *) return 1 ;; esac
  rest="${in#spotify:}"; kind="${rest%%:*}"; id="${rest#*:}"
  case "$kind" in track|album|playlist|artist|episode|show) ;; *) return 1 ;; esac
  case "$id" in ''|*[!A-Za-z0-9]*) return 1 ;; esac
  printf 'spotify:%s:%s\n' "$kind" "$id"
}

on_off() { [ "$1" = true ] && echo on || echo off; }

status() {
  local out line i f=()
  out="$(ask '    if (player state as string) is "stopped" then return "stopped"
    set t to current track
    return (player state as string) & linefeed & (name of t) & linefeed & (artist of t) & linefeed & (album of t) & linefeed & (player position as string) & linefeed & (duration of t as string) & linefeed & (sound volume as string) & linefeed & (shuffling as string) & linefeed & (repeating as string)')" || exit 1
  if [ "$out" = stopped ]; then echo "Nothing is playing."; return 0; fi
  while IFS= read -r line; do f+=("$(clean "$line")"); done <<< "$out"
  [ ${#f[@]} -ge 9 ] || die "Spotify gave an answer that could not be read"
  i=$(($(whole "${f[5]}") / 1000))   # the app gives the length in milliseconds
  printf '%s  %s\n   %s — %s\n' "$([ "${f[0]}" = playing ] && echo '▶' || echo '❚❚')" "${f[1]}" "${f[2]}" "${f[3]}"
  printf '   %s / %s   vol %s%%   shuffle %s   repeat %s\n' "$(clock "$(whole "${f[4]}")")" \
    "$(clock "$i")" "$(whole "${f[6]}")" "$(on_off "${f[7]}")" "$(on_off "${f[8]}")"
}

# the same facts for the dashboard, one per line: state, name, artist, album,
# position, length in ms, volume, shuffle, repeat, URI
state() {
  local out line
  out="$(ask '    if (player state as string) is "stopped" then return "stopped"
    set t to current track
    return (player state as string) & linefeed & (name of t) & linefeed & (artist of t) & linefeed & (album of t) & linefeed & (player position as string) & linefeed & (duration of t as string) & linefeed & (sound volume as string) & linefeed & (shuffling as string) & linefeed & (repeating as string) & linefeed & (spotify url of t)')" || exit 1
  while IFS= read -r line; do clean "$line"; echo; done <<< "$out"
}

switch() { # <property> <name> [on|off]
  local value now
  case "${3:-}" in
    on) value=true ;; off) value=false ;; '') value="not $1" ;;
    *) die "$2 takes on, off or nothing" ;;
  esac
  now="$(ask "    set $1 to $value
    delay 0.2
    return $1 as string")" || exit 1
  echo "$2 $(on_off "$now")"
}

volume() { # [level]
  local arg="${1:-}" now to
  if [ -z "$arg" ]; then
    now="$(ask '    return sound volume as string')" || exit 1
    echo "volume $(whole "$now")%"; return 0
  fi
  number "${arg#[+-]}" || die "vol takes 0-100, +N or -N"
  to=$((10#${arg#[+-]}))
  case "$arg" in
    [+-]*)
      now="$(ask '    return sound volume as string')" || exit 1
      case "$arg" in +*) to=$(($(whole "$now") + to)) ;; *) to=$(($(whole "$now") - to)) ;; esac ;;
  esac
  [ "$to" -le 100 ] || to=100
  [ "$to" -ge 0 ] || to=0
  ask "    set sound volume to $to" >/dev/null || exit 1
  echo "volume $to%"
}

seek() { # <time>
  local arg="${1:-}" by now to
  by="$(seconds "${arg#[+-]}")" || die "seek takes 1:30, 90, +15 or -15"
  case "$arg" in
    [+-]*)
      now="$(ask '    return player position as string')" || exit 1
      case "$arg" in +*) to=$(($(whole "$now") + by)) ;; *) to=$(($(whole "$now") - by)) ;; esac ;;
    *) to=$by ;;
  esac
  [ "$to" -ge 0 ] || to=0
  ask "    set player position to $to" >/dev/null || exit 1
  echo "at $(clock "$to")"
}

cmd="${1:-status}"
[ $# -eq 0 ] || shift
# its own script: unlike the rest, it can use spotify_player and the network
[ "$cmd" != find ] || exec bash "$(dirname "$0")/sp-find.sh" "$@"
if [ "$cmd" = viz ]; then
  [ $# -eq 0 ] || die "viz takes no arguments"
  command -v spotify_player >/dev/null 2>&1 || die "viz needs spotify_player (brew install spotify_player)"
  # for this run only; the bars show when spotify_player itself plays the audio
  exec spotify_player -o ap_port=443 -o enable_audio_visualization=true -o enable_streaming=Always
fi
[ $# -le 1 ] || die "too many arguments (sp help)"

case "$cmd" in
  help|-h|--help) usage; exit 0 ;;
esac
command -v osascript >/dev/null 2>&1 || die "this needs macOS"

case "$cmd" in
  status) status ;;
  state)  state ;;
  play)
    if [ $# -eq 0 ]; then ask '    play' >/dev/null || exit 1
    else
      target="$(uri "$1")" || die "not a Spotify link or spotify: URI"
      ask '    play track (item 1 of argv)' "$target" >/dev/null || exit 1
    fi ;;
  pause)   ask '    pause' >/dev/null ;;
  toggle)  ask '    playpause' >/dev/null ;;
  next)    ask '    next track' >/dev/null ;;
  prev)    ask '    previous track' >/dev/null ;;
  seek)    seek "${1:-}" ;;
  vol)     volume "${1:-}" ;;
  shuffle) switch shuffling shuffle "${1:-}" ;;
  repeat)  switch repeating repeat "${1:-}" ;;
  link)
    id="$(ask '    return spotify url of current track')" || exit 1
    id="$(uri "$id")" || die "this track has no link"
    rest="${id#spotify:}"
    echo "https://open.spotify.com/${rest%%:*}/${rest#*:}" ;;
  open) open -b com.spotify.client ;;
  *) die "unknown command (sp help)" ;;
esac
