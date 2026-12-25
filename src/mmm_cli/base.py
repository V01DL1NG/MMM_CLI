"""What every source shares."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from . import core as dash

Result = tuple[int, str, str]  # exit code, output, error
Row = tuple[str, str, str, str]  # id, kind, name, detail; no id: a message


class Source:
    """One place music comes from. Nothing is shared between sources: each has
    its own tabs, rows, search and actions."""

    name = ""
    label = ""
    tabs: tuple = ()  # (key, label); none means there is no library
    notice = ""  # something to tell once, at the start
    autostart = True
    late = ""  # something that came up while loading; told once, by take_late()
    row_likes = False  # whether l acts on the highlighted row; else on what plays

    def devices(self) -> list | None:
        """Where it can play, as rows; None when the source cannot choose."""
        return None

    def owns(self, item: str) -> bool:
        """Whether an item (a row's first field) belongs to this source."""
        return False

    def take_late(self) -> str:
        said, self.late = self.late, ""
        return said

    def closed(self) -> bool:
        """An app that is installed and not running."""
        return False

    def state(self) -> tuple[dict | None, str]:
        """What plays now, or why that cannot be shown."""
        raise NotImplementedError

    def control(self, command: str, value: str | None = None) -> Result:
        """toggle, next, prev, seek ±s, vol ±n, shuffle, repeat (off, all, one track)"""
        raise NotImplementedError

    def set_value(self, kind: str, value: int) -> Result:
        """Seek to a second, or set the volume ("seek" or "vol")."""
        raise NotImplementedError

    def can_create(self) -> bool:
        """Whether a playlist can be made."""
        return False

    def create_playlist(self, name: str) -> Result:
        return 1, "", "this source cannot do that"

    def refresh(self, section: str) -> None:
        """Fetch a section again, after it was changed."""

    def liked(self) -> list[Row]:
        return []

    def rows(self, tab: str) -> list[Row]:
        return []

    def search(self, query: str) -> list[Row]:
        return []

    def contents(self, item: str) -> list[Row]:
        return []

    def play(self, item: str, inside: str = "") -> Result:
        return 1, "", "this source cannot do that"

    def actions(self, row: Row | None, inside: str) -> list[tuple[str, str]]:
        """(key, label) of what can be done with a row, or with the current track."""
        return [("shuffle", "Shuffle on/off"), ("repeat", "Repeat on/off")]

    def act(self, key: str, row: Row | None, extra: Row | None) -> Result:
        return self.control(key)


def app_folders() -> list[Path]:
    given = os.environ.get("PLAYER_APPS")
    if given:
        return [Path(p) for p in given.split()]
    return [Path("/Applications"), Path("/System/Applications"), Path.home() / "Applications"]


class AppSource(Source):
    """A source that is a Mac app. It is checked before anything is asked of it:
    AppleScript about a missing app can open a "where is it?" dialog."""

    app = ""  # the name of the app and of its program
    bundle = ""
    guard_for = 10  # seconds a started app is kept from staying in front
    autostart = True

    def installed(self) -> bool:
        return any(os.access(folder / f"{self.app}.app/Contents/MacOS/{self.app}", os.X_OK)
                   for folder in app_folders())

    def running(self) -> bool:
        return dash.run("pgrep", "-x", self.app, timeout=5)[0] == 0

    def problem(self) -> str:
        """Why the app cannot be used now; "" when it can."""
        if not self.installed():
            return f"{self.label} is not installed."
        if not self.running():
            return f"{self.label} is not running." + (
                " Press 1, then Enter, to start it." if self.autostart else "")
        return ""

    def closed(self) -> bool:
        return self.installed() and not self.running()

    def launch(self) -> Result:
        """Start the app behind the terminal and wait until it answers."""
        if not self.installed():
            return 1, "", f"{self.label} is not installed."
        if not self.autostart:
            return 1, "", f"{self.label} is not running, and autostart is off."
        front = dash.front_app()
        # -g does not activate it and -j starts it hidden, but an app can still
        # bring itself forward while starting
        done = dash.run("open", "-g", "-j", "-a", self.app, timeout=10)
        if done[0]:
            return 1, "", f"{self.label} could not be started."
        threading.Thread(target=self.keep_behind, args=(front,), daemon=True).start()
        for _ in range(30):
            if dash.closing.is_set():
                break
            if self.running() and self.answers():
                return 0, "", ""
            time.sleep(0.5)
        return 1, "", f"{self.label} was started but does not answer yet; try again."

    def keep_behind(self, front: str) -> None:
        """For a while, give the focus back each time the started app takes it."""
        if not front or front == self.bundle:
            return
        end = time.monotonic() + self.guard_for
        while time.monotonic() < end and not dash.closing.is_set():
            if dash.front_app() == self.bundle:
                dash.run("open", "-b", front, timeout=5)
            time.sleep(0.1)

    def answers(self) -> bool:
        return True
