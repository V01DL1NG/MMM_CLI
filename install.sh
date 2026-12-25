#!/usr/bin/env bash
# Installs mmm, or upgrades it: uv if there is one, else pipx, else a venv of its own.
# macOS only. It never uses sudo and never edits your shell's startup files.
# Bash 3.2 is enough.
set -euo pipefail

usage() {
  cat <<'TXT'
Installs mmm, or upgrades it: uv if there is one, else pipx, else a venv of its own.
macOS only. It never uses sudo and never edits your shell's startup files.

  ./install.sh [--dry-run]
  curl -fsSL https://raw.githubusercontent.com/V01DL1NG/MMM_CLI/main/install.sh | bash

  MMM_VERSION=0.7.0   install that tag instead of main
  MMM_SOURCE=PATH     install from a folder or another git URL
TXT
}

REPO="https://github.com/V01DL1NG/MMM_CLI"
VENV="${MMM_VENV:-$HOME/.local/share/mmm/venv}"
BIN="${MMM_BIN:-$HOME/.local/bin}"
DRY=0

say() { printf '%s\n' "$*"; }
die() { printf 'install: %s\n' "$*" >&2; exit 1; }
run() { if [ "$DRY" = 1 ]; then printf '+ %s\n' "$*"; else "$@"; fi; }
have() { command -v "$1" >/dev/null 2>&1; }

source_spec() {
  if [ -n "${MMM_SOURCE:-}" ]; then printf '%s' "$MMM_SOURCE"
  elif [ -n "${MMM_VERSION:-}" ]; then
    case "$MMM_VERSION" in *[!0-9.]*|'') die "MMM_VERSION is like 0.7.0" ;; esac
    printf 'git+%s@v%s' "$REPO" "$MMM_VERSION"
  else printf 'git+%s' "$REPO"; fi
}

python_ok() { have python3 && python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))'; }

# how mmm is installed now: uv, pipx, venv, or nothing
installed_by() {
  if have uv && uv tool list 2>/dev/null | grep -q '^mmm-cli '; then echo uv
  elif have pipx && pipx list --short 2>/dev/null | grep -q '^mmm-cli '; then echo pipx
  elif [ -x "$VENV/bin/mmm" ]; then echo venv
  fi
}

main() {
  for arg in "$@"; do
    case "$arg" in
      --dry-run) DRY=1 ;;
      -h|--help) usage; exit 0 ;;
      *) die "unknown argument: $arg (--help)" ;;
    esac
  done
  [ "$(uname -s)" = Darwin ] || die "mmm needs macOS: it controls Spotify and Music through AppleScript"

  local spec how now verb=installing
  spec="$(source_spec)"
  how="$(installed_by)"
  now="$how"
  [ -z "$how" ] || verb=upgrading
  if [ -z "$how" ]; then
    if have mmm; then
      die "mmm is already at $(command -v mmm), and this script did not put it there. Remove it first, or upgrade it the way it was installed"
    fi
    if have uv; then how=uv; elif have pipx; then how=pipx; else how=venv; fi
  fi
  say "$verb mmm with $how from $spec"

  case "$how" in
    uv) run uv tool install --force "$spec" ;;
    pipx)
      python_ok || die "Python 3.9 or later is needed (xcode-select --install gives one)"
      run pipx install --force "$spec" ;;
    venv)
      python_ok || die "Python 3.9 or later is needed (xcode-select --install gives one)"
      [ -x "$VENV/bin/python" ] || run python3 -m venv "$VENV"
      run "$VENV/bin/pip" install --quiet --upgrade pip
      run "$VENV/bin/pip" install --quiet --upgrade "$spec"
      run mkdir -p "$BIN"
      run ln -sf "$VENV/bin/mmm" "$BIN/mmm" ;;
  esac

  if [ "$DRY" = 1 ]; then say "(dry run: nothing was changed)"; exit 0; fi
  case ":$PATH:" in *":$BIN:"*) ;; *) say "note: $BIN is not in your PATH; add it to your shell's startup file" ;; esac
  have mmm || PATH="$BIN:$PATH"
  have mmm || die "installed, but mmm is not found; look in $BIN"
  mmm --version
  say
  mmm doctor || say "(the lines starting with ! above say what is still missing)"
  say
  say "next:"
  say "  mmm                                    open the player"
  say "  eval \"\$(mmm completions zsh)\"          tab completion: add to ~/.zshrc, after compinit"
  say "  brew install spotify_player            for Spotify search, library and likes (optional)"
}

main "$@"
