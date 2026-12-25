#!/usr/bin/env bash
# Tests for install.sh with stand-in tools: nothing is installed, and only --dry-run is used.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL="$REPO_ROOT/install.sh"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
PASS=0; FAIL=0
ok() { # <name> <condition result: 0 is a pass>
  if [ "$2" = 0 ]; then echo "  ✓ $1"; PASS=$((PASS + 1))
  else echo "  ✗ $1"; echo "      output: $OUT" | head -6; FAIL=$((FAIL + 1)); fi
}
has() { printf '%s' "$OUT" | grep -qF -- "$1"; }

# a PATH of only what each case lists, plus the basics the script itself needs
BASICS="$TMP/basics"; mkdir -p "$BASICS"
for tool in bash grep sed cat dirname mktemp printf env mkdir ln; do
  path="$(command -v "$tool")" && ln -s "$path" "$BASICS/$tool"
done
stub() { # <dir> <name> <script body>
  mkdir -p "$1"; printf '#!/bin/sh\n%s\n' "$3" > "$1/$2"; chmod +x "$1/$2"
}
setup() { # <name>: a fresh set of stand-ins, macOS, Python 3.12
  CASE="$TMP/$1"; rm -rf "$CASE"; mkdir -p "$CASE/bin" "$CASE/home"
  stub "$CASE/bin" uname 'echo Darwin'
  stub "$CASE/bin" python3 'exit 0'
}
install() { # <args>: runs it; sets OUT and RC
  OUT="$(env -i HOME="$CASE/home" MMM_VENV="$CASE/home/venv" MMM_BIN="$CASE/home/bin" \
        PATH="$CASE/bin:$BASICS" ${ENVV:-} bash "$INSTALL" "$@" 2>&1)"; RC=$?
}

echo "── choosing a tool"
setup uv; stub "$CASE/bin" uv 'exit 0'; stub "$CASE/bin" pipx 'exit 0'
install --dry-run
has "installing mmm with uv" && has "+ uv tool install --force git+https://github.com/V01DL1NG/MMM_CLI"; ok "uv wins when there is one" $?
has "nothing was changed"; ok "a dry run says it changed nothing" $?
setup pipx; stub "$CASE/bin" pipx 'exit 0'
install --dry-run
has "installing mmm with pipx" && has "+ pipx install --force"; ok "pipx is next" $?
setup venv
install --dry-run
has "installing mmm with venv" && has "-m venv $CASE/home/venv" && has "ln -sf $CASE/home/venv/bin/mmm $CASE/home/bin/mmm"; ok "else a venv, linked into the bin folder" $?

echo "── what is already there"
setup have-uv; stub "$CASE/bin" uv '[ "$1 $2" = "tool list" ] && echo "mmm-cli v0.5.1"; exit 0'
install --dry-run
has "upgrading mmm with uv"; ok "an install by uv is upgraded the same way" $?
setup have-pipx; stub "$CASE/bin" uv 'exit 0'; stub "$CASE/bin" pipx '[ "$1" = list ] && echo "mmm-cli 0.5.1"; exit 0'
install --dry-run
has "upgrading mmm with pipx"; ok "uv is passed over for the tool that holds it" $?
setup have-venv; mkdir -p "$CASE/home/venv/bin"; stub "$CASE/home/venv/bin" mmm 'exit 0'
stub "$CASE/bin" uv 'exit 0'
install --dry-run
has "upgrading mmm with venv"; ok "an existing venv is upgraded, even when uv is there" $?
setup foreign; stub "$CASE/bin" mmm 'exit 0'
install --dry-run
[ "$RC" != 0 ] && has "did not put it there"; ok "an mmm from elsewhere is left alone" $?

echo "── versions and sources"
setup pin; stub "$CASE/bin" uv 'exit 0'
ENVV="MMM_VERSION=0.6.2" install --dry-run
has "git+https://github.com/V01DL1NG/MMM_CLI@v0.6.2"; ok "MMM_VERSION picks a tag" $?
ENVV="MMM_VERSION=0.6;rm" install --dry-run
[ "$RC" != 0 ] && has "MMM_VERSION is like"; ok "a version with anything else in it is refused" $?
ENVV="MMM_SOURCE=/some/folder" install --dry-run
has "uv tool install --force /some/folder"; ok "MMM_SOURCE installs from a folder" $?

echo "── what it refuses"
setup linux; stub "$CASE/bin" uname 'echo Linux'
install --dry-run
[ "$RC" != 0 ] && has "needs macOS"; ok "not on Linux" $?
setup old; stub "$CASE/bin" python3 'exit 1'
install --dry-run
[ "$RC" != 0 ] && has "Python 3.9 or later"; ok "Python before 3.9 is refused when it is needed" $?
setup old-uv; stub "$CASE/bin" python3 'exit 1'; stub "$CASE/bin" uv 'exit 0'
install --dry-run
[ "$RC" = 0 ]; ok "but uv brings its own, so it is not asked" $?
install --nope
[ "$RC" != 0 ] && has "unknown argument"; ok "an unknown argument is refused" $?
install --help
[ "$RC" = 0 ] && has "Usage" || has "Installs mmm"; ok "--help prints what it does" $?

echo "── it never edits startup files or uses sudo"
! grep -nE '(^|[^a-z])sudo ' "$INSTALL" | grep -v '^[0-9]*:#\|never uses sudo' >/dev/null; ok "no sudo" $?
! grep -nE '>>? *"?(\$HOME|~)/\.(zsh|bash|profile)' "$INSTALL" >/dev/null; ok "no writing to ~/.zshrc and friends" $?

echo "── a real install, from this checkout, into a folder of its own"
setup real; REAL="$CASE"
for tool in uname pgrep ps tr awk sort head; do
  path="$(command -v "$tool")" && ln -sf "$path" "$BASICS/$tool"
done
mkdir -p "$REAL/py"; ln -s "$(command -v python3)" "$REAL/py/python3"  # no uv or pipx on this PATH
OUT="$(env -i HOME="$REAL/home" MMM_VENV="$REAL/home/venv" MMM_BIN="$REAL/home/bin" MMM_SOURCE="$REPO_ROOT" \
      PATH="$REAL/py:$BASICS" bash "$INSTALL" 2>&1)"; RC=$?
[ "$RC" = 0 ] && has "installing mmm with venv"; ok "it installs" $?
VERSION="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$REPO_ROOT/src/mmm_cli/__init__.py")"
OUT="$(env -i HOME="$REAL/home" "$REAL/home/bin/mmm" --version 2>&1)"
has "mmm $VERSION"; ok "the linked mmm is this version" $?
OUT="$(env -i HOME="$REAL/home" PATH="$BASICS" "$REAL/home/bin/mmm" completions bash 2>&1)"
has "complete -F _mmm mmm"; ok "and it runs" $?
OUT="$(env -i HOME="$REAL/home" MMM_VENV="$REAL/home/venv" MMM_BIN="$REAL/home/bin" MMM_SOURCE="$REPO_ROOT" \
      PATH="$REAL/py:$BASICS" bash "$INSTALL" 2>&1)"; RC=$?
[ "$RC" = 0 ] && has "upgrading mmm with venv"; ok "running it again upgrades in place" $?

echo
echo "  passed: $PASS  failed: $FAIL"
[ "$FAIL" = 0 ]
