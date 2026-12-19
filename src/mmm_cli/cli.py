"""The mmm command."""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from . import __version__
from .config import files, read_config


# name, whether the configuration needs it, what is missing without it
OPTIONAL = (
    ("spotify_player", lambda c: c["spotify"] == "api",
     "no Spotify search, library, likes or playlists"),
    ("nowplaying-cli", lambda c: c["browser"] == "nowplaying", "no browser source"),
)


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
        print(f"  {source.label} app: {'installed' if source.installed() else 'not installed'}")
    for tool, needed, without in OPTIONAL:
        found = shutil.which(tool)
        print(f"  {tool}: {'found' if found else 'not found (optional): ' + without}")
        if needed(conf) and not found:
            problems.append(f"{tool} is needed by this configuration: brew install {tool}")
    if conf["spotify"] == "api" and shutil.which("spotify_player") and not signed_in():
        problems.append("not signed in to Spotify: run: spotify_player authenticate")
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
