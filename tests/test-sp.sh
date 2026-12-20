#!/usr/bin/env bash
# Tests for src/mmm_cli/sh/sp.sh (mmm sp). osascript is a stand-in: no music is touched.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SP="$REPO_ROOT/src/mmm_cli/sh/sp.sh"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
PASS=0; FAIL=0
eq() { # <name> <got> <wanted>
  if [ "$2" = "$3" ]; then echo "  ✓ $1"; PASS=$((PASS + 1))
  else echo "  ✗ $1: got '$2', wanted '$3'"; FAIL=$((FAIL + 1)); fi
}
mkdir -p "$TMP/bin"
# records the argument and the script, then answers with $REPLY_TEXT
cat > "$TMP/bin/osascript" <<'STUB'
#!/bin/sh
printf 'ARG=%s\n' "$2" >> "$LOG"; cat >> "$LOG"
printf '%b' "$REPLY_TEXT"
exit "${REPLY_CODE:-0}"
STUB
chmod +x "$TMP/bin/osascript"
sp() { # <reply> <arguments...>
  local reply="$1"; shift
  : > "$TMP/log"
  OUT="$(env REPLY_TEXT="$reply" LOG="$TMP/log" PATH="$TMP/bin:$PATH" bash "$SP" "$@" 2>&1)"; RC=$?
}
sent() { grep -cF -- "$1" "$TMP/log"; }

echo "── status"
sp 'playing\nSong\033]0;x\007\nBand\nRecord\n65,4\n200000\n40\ntrue\nfalse'
eq "shows the track" "$(grep -c '▶  Song\]0;x$' <<<"$OUT")" 1
eq "shows time, volume and switches" "$(grep -c '1:05 / 3:20   vol 40%   shuffle on   repeat off' <<<"$OUT")" 1
eq "titles cannot send terminal codes" "$(grep -c $'\033' <<<"$OUT")" 0
sp 'stopped'; eq "nothing playing" "$OUT" "Nothing is playing."
sp 'not-running' next; eq "says when Spotify is closed" "$RC/$OUT" "1/sp: Spotify is not running (try: sp open)"
REPLY_CODE=1 sp '' pause; eq "says when macOS refuses" "$RC$(grep -c Automation <<<"$OUT")" 11

echo "── links"
sp '' play 'https://open.spotify.com/intl-de/track/4uLU6hMC?si=abc'
eq "a share link becomes a URI" "$(sent 'ARG=spotify:track:4uLU6hMC')" 1
sp '' play 'spotify:playlist:37i9dQ'
eq "a URI is passed as an argument" "$(sent 'ARG=spotify:playlist:37i9dQ')$(sent 'play track (item 1 of argv)')" 11
for bad in 'spotify:track:a" & (do shell script "id")' 'https://evil.example/track/abc' 'spotify:user:abc' '-x'; do
  sp '' play "$bad"
  eq "refuses $bad" "$RC/$(wc -c < "$TMP/log" | tr -d ' ')" "1/0"
done
sp 'spotify:track:abc123' link; eq "prints a link" "$OUT" "https://open.spotify.com/track/abc123"

echo "── volume, seek, switches"
sp '95' vol +10; eq "volume stops at 100" "$OUT/$(sent 'set sound volume to 100')" "volume 100%/1"
sp '5' vol -10;  eq "volume stops at 0" "$OUT" "volume 0%"
sp '' vol 08;    eq "a leading zero is not octal" "$OUT" "volume 8%"
sp '' vol '1; beep'; eq "volume takes numbers only" "$RC/$(wc -c < "$TMP/log" | tr -d ' ')" "1/0"
sp '' seek 1:30; eq "seek to a time" "$OUT/$(sent 'set player position to 90')" "at 1:30/1"
sp '12.7' seek -30; eq "seek back stops at the start" "$OUT" "at 0:00"
sp '' seek 1:75; eq "refuses a bad time" "$RC" 1
sp 'true' shuffle;      eq "shuffle flips" "$OUT/$(sent 'set shuffling to not shuffling')" "shuffle on/1"
sp 'false' repeat off;  eq "repeat off" "$OUT/$(sent 'set repeating to false')" "repeat off/1"
sp '' shuffle maybe;    eq "refuses other switch values" "$RC" 1
sp '' dance;            eq "refuses unknown commands" "$RC" 1
sp '' find rock;        eq "find says where it is" "$RC/$(grep -c 'not part of mmm sp' <<<"$OUT")" "1/1"

echo "── mmm sp"
OUT="$(env PYTHONPATH="$REPO_ROOT/src" PATH="$TMP/bin:$PATH" python3 -B -m mmm_cli sp help 2>&1)"; RC=$?
eq "mmm sp runs sp.sh" "$RC/$(grep -c '^Usage: sp' <<<"$OUT")" "0/1"

echo ""
echo "  passed: $PASS  failed: $FAIL"
[ "$FAIL" -eq 0 ]
