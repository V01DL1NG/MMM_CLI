"""The mmm command."""
from __future__ import annotations

import argparse
import os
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
    if conf["spotify"] == "api":
        from .core import FRESH_FOR, load_fresh
        at = load_fresh()[0]
        age = time.time() - at
        print("  Spotify library: " + ("never fetched" if not at else
              f"fetched {ago(max(0, age))}" + ("" if age < FRESH_FOR else " (fetched again when the library is next loaded)")))
    for problem in problems:
        print(f"  ! {problem}")
    return 1 if problems else 0


def sp(args: list) -> None:
    """mmm sp: the Spotify app from the shell (the script mmm itself plays through)."""
    script = Path(__file__).resolve().parent / "sh" / "sp.sh"
    sys.stdout.flush()
    os.execvp("bash", ["bash", str(script), *args])


def main() -> None:
    if sys.argv[1:2] == ["sp"]:  # everything after it belongs to sp.sh
        sp(sys.argv[2:])
    parser = argparse.ArgumentParser(prog="mmm", description="Multimedia manager for the terminal.")
    parser.add_argument("command", nargs="?", choices=["doctor", "sp"],
                        help="doctor: check the setup; sp: control Spotify (mmm sp help)")
    parser.add_argument("--version", action="version", version=f"mmm {__version__}")
    args = parser.parse_args()
    if args.command == "doctor":
        raise SystemExit(doctor())
    from .app import Player, sources  # Textual is loaded only for the screen

    Player(sources(read_config())).run()
