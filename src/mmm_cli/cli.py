"""The mmm command."""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import time
from pathlib import Path

from . import __version__
from .config import files, read_config


# name, whether the configuration needs it, what is missing without it
OPTIONAL = (
    ("spotify_player", lambda c: c["spotify"] == "api",
     "no Spotify search, library, likes or playlists"),
    ("nowplaying-cli", lambda c: c["browser"] == "nowplaying", "no browser source"),
)


# what mmm sp takes: the commands of sp.sh (tests/test_core.py checks the two agree)
SP_COMMANDS = (("status", "what is playing"), ("play", "resume, or play a Spotify link"),
               ("pause", "pause"), ("toggle", "play or pause"), ("next", "skip"),
               ("prev", "previous track"), ("seek", "jump to a time"), ("vol", "show or set the volume"),
               ("shuffle", "switch shuffle"), ("repeat", "switch repeat"),
               ("link", "print a link to the track"), ("open", "open the Spotify app"),
               ("viz", "spotify_player with its visualizer"), ("help", "list the commands"))
TOP = (("doctor", "check the setup"), ("sp", "control Spotify"),
       ("now", "one line about what plays"),
       ("login", "sign in to Spotify (spotify = web)"), ("logout", "forget the Spotify sign-in"),
       ("completions", "print the shell completion script"))
SHELLS = ("bash", "zsh")
SWITCHES = ("shuffle", "repeat")  # take on or off


def completions(shell: str) -> str:
    """A script for the shell to load: eval "$(mmm completions zsh)"."""
    top, sp = " ".join(n for n, _ in TOP), " ".join(n for n, _ in SP_COMMANDS)
    switches = "|".join(SWITCHES)
    if shell == "bash":
        return f"""_mmm() {{
  local cur="${{COMP_WORDS[COMP_CWORD]}}" words=""
  case "$COMP_CWORD" in
    1) words="{top} --version --help" ;;
    2) case "${{COMP_WORDS[1]}}" in
         sp) words="{sp}" ;;
         completions) words="{' '.join(SHELLS)}" ;;
       esac ;;
    3) [ "${{COMP_WORDS[1]}}" = sp ] && case "${{COMP_WORDS[2]}}" in
         {switches}) words="on off" ;;
       esac ;;
  esac
  COMPREPLY=($(compgen -W "$words" -- "$cur"))
}}
complete -F _mmm mmm
"""
    top_items = " ".join(f"'{n}:{d}'" for n, d in TOP)
    sp_items = " ".join(f"'{n}:{d}'" for n, d in SP_COMMANDS)
    return f"""#compdef mmm
_mmm() {{
  local -a items
  case "$CURRENT" in
    2) items=({top_items}); _describe 'command' items ;;
    3) case "$words[2]" in
         sp) items=({sp_items}); _describe 'sp command' items ;;
         completions) items=({' '.join(SHELLS)}); _describe 'shell' items ;;
       esac ;;
    4) [[ "$words[2]" == sp ]] && case "$words[3]" in
         {switches}) items=(on off); _describe 'switch' items ;;
       esac ;;
  esac
}}
compdef _mmm mmm
"""


NOW_FORMAT = "{icon} {name} · {artist}"
NOW_FIELDS = "icon status source name artist album position length"


def now_line(sources: list, fmt: str = NOW_FORMAT, limit: int = 0) -> str:
    """One line about what plays, for a status bar; "" when nothing does. A source
    that plays beats one that is paused. Nothing is started to find out."""
    from .core import clean, clock
    found = None
    for source in sources:
        try:
            state = source.state()[0]
        except Exception:
            continue
        if state and (found is None or state["playing"] and not found[1]["playing"]):
            found = (source, state)
        if state and state["playing"]:
            break
    if not found:
        return ""
    source, s = found
    values = {"icon": "▶" if s["playing"] else "❚❚", "status": "playing" if s["playing"] else "paused",
              "source": source.label, "name": s["name"], "artist": s["artist"], "album": s["album"],
              "position": clock(s["position"]), "length": clock(s["length"])}
    # only the known {words}; anything else, braces included, stays as typed
    line = clean(re.sub(r"\{(\w+)\}", lambda m: values.get(m[1], m[0]), fmt))
    line = re.sub(r" +", " ", line).strip()
    return line if limit < 2 or len(line) <= limit else line[:limit - 1].rstrip() + "…"


def ago(seconds: float) -> str:
    """"5 minutes ago", for how old the saved library is."""
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= size:
            count = int(seconds // size)
            return f"{count} {unit}{'' if count == 1 else 's'} ago"
    return "just now"


def doctor() -> int:
    """What is set and what is found. It reads only, and starts nothing."""
    problems: list = []
    conf = read_config(problems=problems)
    print(f"mmm {__version__}")
    for path in files():
        print(f"  config  {path}{'' if path.is_file() else '  (not there)'}")
    for key, value in conf.items():
        print(f"  {key:<9} {value}")
    from .core import signed_in
    from .music import Music
    from .spotify import Spotify
    for source in (Spotify(api=False), Music()):
        state = ("not installed" if not source.installed()
                 else "running" if source.running() else "installed, not running")
        print(f"  {source.label} app: {state}")
    for tool, needed, without in OPTIONAL:
        found = shutil.which(tool)
        print(f"  {tool}: {'found' if found else 'not found (optional): ' + without}")
        if needed(conf) and not found:
            problems.append(f"{tool} is needed by this configuration: brew install {tool}")
    if conf["spotify"] == "api" and shutil.which("spotify_player") and not signed_in():
        problems.append("not signed in to Spotify: run: spotify_player authenticate")
    if conf["spotify"] == "web":
        from . import web
        token = web.load_token() if conf["spotify_client_id"] else None
        if not conf["spotify_client_id"]:
            problems.append('spotify = "web" needs spotify_client_id = "..." (see the handbook)')
        elif not token or token["client_id"].lower() != conf["spotify_client_id"].lower():
            problems.append("not signed in to Spotify: run: mmm login")
        else:
            left = (token["authorized_at"] + web.REFRESH_LIFE - time.time()) if token["authorized_at"] else 0
            print("  Spotify sign-in: signed in" + (f", ends in {int(left // 86400)} days" if left > 0 else ""))
            if 0 < left < 14 * 86400:
                problems.append("the Spotify sign-in ends soon: run: mmm login")
    if conf["spotify"] == "api":
        from .core import FRESH_FOR, load_fresh
        at = load_fresh()[0]
        age = time.time() - at
        print("  Spotify library: " + ("never fetched" if not at else
              f"fetched {ago(max(0, age))}" + ("" if age < FRESH_FOR else " (fetched again when the library is next loaded)")))
    for problem in problems:
        print(f"  ! {problem}")
    return 1 if problems else 0


def login(conf: dict) -> int:
    """mmm login: sign in to Spotify in the browser, for spotify = "web"."""
    from . import web
    if not conf["spotify_client_id"]:
        print('mmm login needs spotify_client_id = "..." in ~/.config/mmm/config.toml '
              "(the handbook says how to get one)", file=sys.stderr)
        return 1
    print(f"Spotify will send the browser back to {web.redirect()}: that exact address must be "
          "in your app's Redirect URIs.")
    done, why = web.login(conf["spotify_client_id"])
    print("signed in to Spotify" if done else f"not signed in: {why}", file=None if done else sys.stderr)
    return 0 if done else 1


def sp(args: list) -> None:
    """mmm sp: the Spotify app from the shell (the script mmm itself plays through)."""
    script = Path(__file__).resolve().parent / "sh" / "sp.sh"
    sys.stdout.flush()
    os.execvp("bash", ["bash", str(script), *args])


def main() -> None:
    if sys.argv[1:2] == ["sp"]:  # everything after it belongs to sp.sh
        sp(sys.argv[2:])
    parser = argparse.ArgumentParser(prog="mmm", description="Multimedia manager for the terminal.")
    parser.add_argument("command", nargs="?",
                        choices=["doctor", "sp", "now", "login", "logout", "completions"],
                        help="doctor: check the setup; sp: control Spotify (mmm sp help); "
                             "now: one line about what plays, for a status bar; "
                             "login, logout: the Spotify sign-in for spotify = web; "
                             "completions: print the script for your shell (bash or zsh)")
    parser.add_argument("shell", nargs="?", choices=SHELLS, help="for completions")
    parser.add_argument("--format", default=NOW_FORMAT, metavar="TEXT",
                        help=f"for now: with {{{'}, {'.join(NOW_FIELDS.split())}}} (default: {NOW_FORMAT})")
    parser.add_argument("--max", type=int, default=0, metavar="N",
                        help="for now: cut the line to N characters")
    parser.add_argument("--version", action="version", version=f"mmm {__version__}")
    args = parser.parse_args()
    if args.shell and args.command != "completions":
        parser.error("only completions takes a shell")
    if args.command == "doctor":
        raise SystemExit(doctor())
    if args.command == "login":
        raise SystemExit(login(read_config()))
    if args.command == "logout":
        from . import web
        web.forget_token()
        print("signed out of Spotify (the token mmm kept is deleted)")
        raise SystemExit(0)
    if args.command == "now":
        from .app import sources
        line = now_line(sources(read_config()), args.format, args.max)
        if line:
            print(line)
        raise SystemExit(0 if line else 1)
    if args.command == "completions":
        if not args.shell:
            parser.error("completions needs a shell: bash or zsh")
        sys.stdout.write(completions(args.shell))
        raise SystemExit(0)
    from .app import Player, sources  # Textual is loaded only for the screen

    Player(sources(read_config())).run()
