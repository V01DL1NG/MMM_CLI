"""What a web browser plays (YouTube, SoundCloud, …): control only, through
nowplaying-cli. macOS has one current media source; when that is not a browser,
nothing is shown and nothing is sent, so the keys cannot reach another app."""
from __future__ import annotations

import re
import shutil

from . import core as dash
from .base import Source

BROWSERS = ("com.google.Chrome", "com.brave.Browser", "com.microsoft.edgemac",
            "com.apple.Safari", "com.apple.WebKit", "org.mozilla.", "company.thebrowser")


def cli(*args: str):
    return dash.run("nowplaying-cli", *args, timeout=5)


def current_app() -> str:
    match = re.search(r'ClientBundleIdentifier" *: *"([A-Za-z0-9._-]+)"', cli("get-raw")[1])
    return match.group(1) if match else ""


def number(value: str) -> int:
    match = re.match(r"\d+", value)
    return int(match.group()) if match else 0


class Browser(Source):
    name, label = "browser", "Browser"

    def __init__(self) -> None:
        self.position = 0

    def state(self):
        if not shutil.which("nowplaying-cli"):
            return None, "nowplaying-cli is not installed."
        if not current_app().startswith(BROWSERS):
            return None, "No browser is the current media source. Play something in it."
        code, out, error = cli("get", "playbackRate", "title", "artist", "duration", "elapsedTime")
        f = out.split("\n")
        if code or len(f) < 5:
            return None, dash.clean(error.strip()) or "nowplaying-cli did not answer"

        def text(value: str) -> str:
            return "" if value == "null" else dash.clean(value)

        self.position = number(f[4])
        return {"playing": f[0] not in ("0", "0.0", "null", ""), "name": text(f[1]),
                "artist": text(f[2]), "album": "", "position": self.position,
                "length": number(f[3]), "volume": None, "shuffle": None, "repeat": None,
                "uri": "", "liked": False}, ""

    def control(self, command, value=None):
        if not current_app().startswith(BROWSERS):  # checked again just before sending
            return 1, "", "no browser is the current media source"
        simple = {"toggle": "togglePlayPause", "next": "next", "prev": "previous"}
        if command in simple:
            return cli(simple[command])
        if command == "seek" and value and re.fullmatch(r"[+-]\d+", value):
            return cli("seek", str(max(0, self.position + int(value))))
        return 1, "", "the browser cannot do that"

    def set_value(self, kind, value):
        if kind != "seek" or not current_app().startswith(BROWSERS):
            return 1, "", "the browser cannot do that"
        return cli("seek", str(int(value)))

    def actions(self, row, inside):
        return []
