"""The dashboard: one source at a time, in three panels: now playing, the
sections of the library, and a list. 1 2 3 moves between them."""
from __future__ import annotations

import json
import random
import re
import shutil
import time
from pathlib import Path

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult, ScreenStackError
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.markup import escape
from textual.screen import ModalScreen
from textual.widgets import Input, Static
from textual.widgets.option_list import Option

from . import core as dash
from .base import Source
from .browser import Browser
from .config import read_config
from .music import ID as MUSIC_ID, Music
from .spotify import Spotify
from .web import Web

C = dash.C
SESSION = Path.home() / ".cache/mmm/session.json"  # where you left off


def read_session() -> dict:
    """The saved place, checked: it is a file anyone could have edited."""
    try:
        data = json.loads(SESSION.read_text())
        views = {}
        for name, view in data["views"].items():
            views[str(name)] = {
                "section": str(view["section"]), "query": dash.clean(view["query"])[:200],
                "row": str(view["row"]),
                "inside": [(str(item), dash.clean(label)) for item, label in view["inside"]
                           if dash.URI.fullmatch(str(item)) or MUSIC_ID.fullmatch(str(item))]}
        return {"source": str(data["source"]), "views": views}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {"source": "", "views": {}}


def sources(conf: dict) -> list[Source]:
    """Only what is allowed is made, so the rest is never asked anything."""
    out: list[Source] = []
    if conf["spotify"] == "web":
        if conf["spotify_client_id"]:
            spotify = Spotify(api=True, backend=Web(conf["spotify_client_id"]))
            if not spotify.backend.signed_in():
                spotify.notice = "not signed in to Spotify: run: mmm login"
        else:
            spotify = Spotify(api=False)
            spotify.notice = 'spotify = "web" needs spotify_client_id: see the handbook'
        out.append(spotify)
    elif conf["spotify"] in ("applescript", "api"):
        api = conf["spotify"] == "api"
        spotify = Spotify(api=api and bool(shutil.which("spotify_player")))
        if api and not spotify.api:
            spotify.notice = "spotify_player is not installed: no search or library"
        out.append(spotify)
    if conf["music"] == "applescript":
        out.append(Music())
    if conf["browser"] == "nowplaying":
        out.append(Browser())
    for source in out:  # anything but "on" does not start an app
        source.autostart = conf["autostart"] == "on"
    return out


class Menu(ModalScreen):
    """The ⋯ menu and other short lists; gives back the chosen row, or None."""

    def __init__(self, title: str, rows: list) -> None:
        super().__init__()
        self.title_shown, self.choices = title, rows

    def compose(self) -> ComposeResult:
        yield dash.Rows(id="menu")

    def on_mount(self) -> None:
        box = self.query_one(dash.Rows)
        box.border_title = escape(self.title_shown)
        box.show(self.choices)
        box.focus()

    def on_option_list_option_selected(self, event) -> None:
        event.stop()
        self.dismiss(self.query_one(dash.Rows).current())

    def on_key(self, event) -> None:
        if event.key in ("escape", "backspace") or event.character == "a":
            event.stop()
            event.prevent_default()
            self.dismiss(None)


class Ask(ModalScreen):
    """One line of text; gives it back, or None on Esc."""

    def __init__(self, title: str, value: str = "") -> None:
        super().__init__()
        self.title_shown, self.value = title, value

    def compose(self) -> ComposeResult:
        yield Input(id="ask", max_length=100)

    def on_mount(self) -> None:
        box = self.query_one(Input)
        box.border_title = self.title_shown
        box.value = self.value
        box.focus()

    def on_input_submitted(self, event) -> None:
        event.stop()
        self.dismiss(event.value.strip())

    def on_key(self, event) -> None:
        if event.key == "escape":
            event.stop()
            self.dismiss(None)


class Keys(ModalScreen):
    """All keys on one card; ? or Esc closes it."""

    def compose(self) -> ComposeResult:
        text = Text()
        for left, right in KEY_HELP:
            for (key, what), width in ((left, 11), (right, 0)):
                text.append(f"{key:<7}", style=f"bold {C['accent2']}")
                text.append(f"{what:<{width}}  ")
            text.append("\n")
        text.append("Esc or ? closes", style=C["muted"])
        yield Static(text, id="keys")

    def on_mount(self) -> None:
        self.query_one("#keys").border_title = "keys"

    def on_key(self, event) -> None:
        event.stop()
        event.prevent_default()
        if event.key == "escape" or event.character in ("?", "q"):
            self.dismiss(None)


class Now(Static, can_focus=True):
    """What plays. With the focus, held arrows seek and change the volume."""

    def on_click(self, event) -> None:
        self.focus()
        if event.y <= 1 and event.x >= self.size.width - 6:  # the ⋯ in the corner
            self.app.show_actions()


class Library(dash.Rows):
    """The list, with a mark on what plays and on liked songs."""

    playing = ""
    liked: frozenset = frozenset()
    kinds = False

    def show(self, rows: list, kinds: bool = False) -> None:
        self.kinds = kinds
        super().show(rows, kinds)
        for index, row in enumerate(rows):
            self.mark_row(index, row)

    def mark_row(self, index: int, row) -> None:
        item, kind, name, detail = row
        line = Text(no_wrap=True, overflow="ellipsis")
        if item and item == self.playing:
            line.append("▶ ", style=C["accent"])
        elif item in self.liked:
            line.append("♥ ", style=C["accent"])
        else:
            line.append("♫ " if kind in ("playlist", "album") else "  ", style=C["muted"])
        if self.kinds and item:
            line.append(f"{kind:<9}", style=C["accent"])
        line.append(name, style=f"bold {C['text']}" if item else C["muted"])
        if detail:
            line.append(f" · {detail}", style=C["muted"])
        if kind in dash.OPENABLE:
            line.append("  ›", style=C["muted"])
        self.replace_option_prompt_at_index(index, line)

    def mark(self, playing: str, liked: frozenset) -> None:
        if (playing, liked) != (self.playing, self.liked):
            self.playing, self.liked = playing, liked
            for index, row in enumerate(self.rows):
                self.mark_row(index, row)


class View:
    """Where one source was left; nothing here is shared between sources."""

    def __init__(self) -> None:
        self.state: dict | None = None
        self.reason = "Looking…"
        self.section = 0
        self.query = ""
        self.filter = ""  # narrows the list on screen; not kept between visits
        self.everywhere = False  # the query was asked of every source, not only this one
        self.inside: list = []  # the opened playlists, albums or artists: (id, name)
        self.rows: list = []
        self.polling = False
        self.request = 0  # a late answer to an older one is dropped
        self.queue: list = []  # the list a lone track was played from
        self.queued = 0
        self.row = ""  # to highlight again, once its list has loaded
        self.wanted: dict = {}  # seek and volume not yet confirmed: value, until


STEP = {"seek": 2, "vol": 2}  # per press; a held key repeats it
SETTLE = 4  # seconds until a changed list is fetched again; Spotify learns of it late
KEYS = "space ⏯  / search  a ⋯  o source  ? keys  q quit"  # fits 60 columns
KEY_HELP = ((("space", "pause"), ("n b", "skip")),
            (("s", "shuffle"), ("r", "repeat")),
            (("/", "search"), ("a", "actions")),
            (("o", "source"), ("1 2 3", "panel")),
            (("l", "like"), ("p", "add to playlist")),
            (("x", "remove"), ("c", "new playlist")),
            (("← →", "seek"), ("↑ ↓", "volume")),
            (("f", "filter list"), ("S", "search all")),
            (("Q", "add to queue"), ("d", "device")),
            (("Esc", "back"), ("q", "quit")))


class Player(App):
    ENABLE_COMMAND_PALETTE = False
    CSS = f"""
    Screen {{ background: {C['bg']}; color: {C['text']}; }}
    Now, #sections, #rows {{ border: round {C['deco']}; padding: 0 1; background: {C['bg']}; }}
    Now:focus, #sections:focus, #main:focus-within #rows {{ border: round {C['accent2']};
      background-tint: transparent; }}
    Now {{ height: 6; }}
    #body {{ height: 1fr; }}
    #sections {{ width: 20; height: 1fr; }}
    #rows {{ height: 1fr; }}
    #search {{ display: none; border: round {C['accent']}; background: {C['panel']}; }}
    OptionList > .option-list--option-highlighted {{ background: {C['line']}; color: {C['text']}; }}
    OptionList:focus > .option-list--option-highlighted {{ background: {C['select']};
      color: {C['text']}; }}
    #foot {{ height: 2; padding: 0 1; color: {C['muted']}; }}
    Ask {{ align: center middle; background: {C['bg']} 60%; }}
    #ask {{ width: 60%; border: round {C['accent']}; background: {C['panel']}; }}
    Menu {{ align: center middle; background: {C['bg']} 60%; }}
    #menu {{ width: 60%; height: auto; max-height: 70%; border: round {C['accent']}; }}
    Keys {{ align: center middle; background: {C['bg']} 60%; }}
    #keys {{ width: 46; max-width: 100%; height: auto; max-height: 100%; padding: 0 1;
      border: round {C['accent']}; background: {C['panel']}; }}
    """

    def __init__(self, available: list[Source]) -> None:
        super().__init__()
        self.available = available
        self.index = 0
        self.views = [View() for _ in available]
        self.base = None
        self.sending = False
        self.touched = False  # a key or click: the source is then the user's choice
        self.unsent: dict = {}  # (source, kind): the newest value

    # the player's own screen, also while a menu is over it
    def query_one(self, *args, **kwargs):
        return (self.base or self.screen).query_one(*args, **kwargs)

    @property
    def source(self) -> Source:
        return self.available[self.index]

    @property
    def at(self) -> View:
        return self.views[self.index]

    def compose(self) -> ComposeResult:
        yield Now(id="now")
        with Horizontal(id="body"):
            yield dash.Menu(id="sections")
            with Vertical(id="main"):
                yield Input(placeholder="search, then Enter", id="search")
                yield Library(id="rows")
        yield Static(id="foot")

    def on_mount(self) -> None:
        self.base = self.screen
        if not self.available:
            self.query_one(Now).update("No source is allowed. Check ~/.config/mmm/config.toml\nq quit")
            return
        self.restore()
        self.show_source()
        self.find_playing()
        self.set_interval(1.0, self.poll)
        for source in self.available:
            if source.notice:
                self.notify(source.notice, severity="warning", markup=False)

    def restore(self) -> None:
        session = read_session()
        for number, source in enumerate(self.available):
            if source.name == session["source"]:
                self.index = number
            saved, view = session["views"].get(source.name), self.views[number]
            keys = [key for key, _ in source.tabs]
            if saved and saved["section"] in keys:  # the API may be off by now
                view.section = keys.index(saved["section"])
                view.query, view.inside, view.row = saved["query"], saved["inside"], saved["row"]

    def remember(self) -> None:
        if not self.available:
            return
        row = self.highlighted()
        if row:
            self.at.row = row[0]
        # sources not allowed this time keep what was saved for them
        views = read_session()["views"]
        for source, view in zip(self.available, self.views):
            if source.tabs:
                views[source.name] = {"section": source.tabs[view.section][0],
                                      "query": "" if view.everywhere else view.query,
                                      "inside": view.inside, "row": view.row}
        dash.write_private(SESSION, {"source": self.source.name, "views": views})

    def show_source(self) -> None:
        view, source = self.at, self.source
        self.query_one("#body").display = bool(source.tabs)
        search = self.query_one("#search", Input)
        search.value, search.display = view.query, bool(view.query)
        sections = self.query_one("#sections", dash.Menu)
        sections.border_title = "2 Library"
        sections.clear_options()
        sections.add_options([Option(label) for _, label in source.tabs])
        if source.tabs:
            sections.highlighted = view.section
            self.load()
            self.query_one("#rows").focus()
        else:
            self.query_one(Now).focus()
        self.draw()
        self.poll()

    # ── what plays at the start ───────────────────────────────────────────
    @work(thread=True)
    def find_playing(self) -> None:
        """Open on the source that plays, else on one that holds a paused track.
        Among equals, the one left last wins."""
        first = self.index
        best, rank = first, 0
        for number in [first] + [n for n in range(len(self.available)) if n != first]:
            try:
                state, _ = self.available[number].state()
            except Exception:
                continue
            found = 0 if not state else 2 if state["playing"] else 1
            if found > rank:
                best, rank = number, found
            if rank == 2:
                break
        if best != first and not dash.closing.is_set():
            self.call_from_thread(self.switch_to_playing, best)

    def switch_to_playing(self, number: int) -> None:
        if not self.touched and not isinstance(self.screen, (Menu, Ask, Keys)):
            self.index = number
            self.show_source()

    def on_mouse_down(self) -> None:
        self.touched = True

    # ── data ──────────────────────────────────────────────────────────────
    def poll(self) -> None:
        try:
            self.query_one("#rows")
        except (NoMatches, ScreenStackError):  # not drawn yet, or being taken down
            return
        self.remember()  # a closed tmux popup gives no chance to save later
        if not self.at.polling:  # only the source on screen is asked
            self.at.polling = True
            self.fetch_state(self.source, self.at)

    @work(thread=True)
    def fetch_state(self, source: Source, view: View) -> None:
        try:
            state, reason = source.state()
        except Exception as error:  # one source failing must not end the player
            state, reason = None, dash.clean(error)
        self.call_from_thread(self.state_arrived, view, state, reason)

    def state_arrived(self, view: View, state: dict | None, reason: str) -> None:
        view.polling, view.state, view.reason = False, state, reason
        if view is self.at:
            self.draw()

    def title_rows(self) -> None:
        view = self.at
        label = self.source.tabs[view.section][1]
        title = (view.inside[-1][1] if view.inside
                 else "search in all sources" if view.query and view.everywhere
                 else f"search in {self.source.label}" if view.query else label)
        more = f" · filter: {view.filter}" if view.filter else ""
        self.query_one("#rows", dash.Rows).border_title = escape(f"3 {title}{more}")

    def load(self, keep_filter: bool = False) -> None:
        """Fills the list for the current section, search or opened item."""
        view = self.at
        view.request += 1
        view.rows = []
        if not keep_filter:
            view.filter = ""
        rows = self.query_one("#rows", dash.Rows)
        section = self.source.tabs[view.section][0]
        self.title_rows()
        rows.show([dash.message("loading…")])
        self.fetch_rows(self.source, view, view.request,
                        view.inside[-1][0] if view.inside else "", view.query, section)

    @work(thread=True)
    def fetch_rows(self, source, view, request, inside, query, section, again=False) -> None:
        try:
            if again and not inside:
                source.refresh(section)
            rows = (source.contents(inside) if inside
                    else self.search_everywhere(query) if query and view.everywhere
                    else source.search(query) if query else source.rows(section))
        except Exception as error:
            rows = [dash.message(dash.clean(error))]
        late = source.take_late()
        if late and not dash.closing.is_set():
            self.call_from_thread(self.notify, late, severity="warning", markup=False)
        self.call_from_thread(self.rows_arrived, view, request, rows)

    def rows_arrived(self, view: View, request: int, rows: list) -> None:
        if view is self.at and view.request == request:
            view.rows = rows
            self.show_rows(view, find=True)

    def show_rows(self, view: View, find: bool = False) -> None:
        """The list on screen: all of view.rows, or what matches its filter."""
        box = self.query_one("#rows", dash.Rows)
        words = view.filter.lower().split()
        rows = [r for r in view.rows if not words or (r[0] and all(
            w in f"{r[2]} {r[3]}".lower() for w in words))]
        empty = f"nothing matches “{view.filter}”" if view.rows and words else "nothing here"
        box.show(rows or [dash.message(empty)], kinds=bool(view.query))
        if find:
            for index, row in enumerate(rows):
                if row[0] and row[0] == view.row:
                    box.highlighted = index
                    break

    def drop(self, item: str) -> None:
        """Take a removed row off the screen at once."""
        view = self.at
        view.request += 1  # a list still on its way would bring it back
        view.rows = [r for r in view.rows if r[0] != item]
        self.show_rows(view)

    def settle(self, source: Source, view: View) -> None:
        """Later, fetch the list again without "loading…", to show what is true."""
        def again() -> None:
            if view is not self.at or view.query:
                return
            row = self.highlighted()
            view.row = row[0] if row else ""
            view.request += 1
            self.fetch_rows(source, view, view.request, view.inside[-1][0] if view.inside else "",
                            "", source.tabs[view.section][0], True)

        self.set_timer(SETTLE, again)

    # ── drawing ───────────────────────────────────────────────────────────
    def shown_state(self) -> dict | None:
        """The state, with a seek or volume still on its way laid over it."""
        view = self.at
        if not view.state:
            return None
        state = dict(view.state)
        for kind, key in (("seek", "position"), ("vol", "volume")):
            if kind in view.wanted:
                value, until = view.wanted[kind]
                if time.monotonic() < until:
                    state[key] = value
                else:
                    del view.wanted[kind]
        return state

    def draw(self) -> None:
        if not self.available:
            return
        box, s = self.query_one(Now), self.shown_state()
        self.query_one(Library).mark(s["uri"] if s else "",
                                     frozenset(r[0] for r in self.source.liked()))
        box.border_title = f"1 Now Playing · {self.source.label}"
        box.border_subtitle = "⋯ a"
        names = "  ".join(f"{'●' if n == self.index else '○'} {x.label}"
                          for n, x in enumerate(self.available))
        focus = self.focused.id if self.focused else ""
        new = "  c new playlist" if self.on_playlists() else ""
        hint = {"now": "←→ seek  ↑↓ volume  Enter pause  l ♥  p add",
                "sections": "↑↓ section  → or Enter to the list" + new,
                "rows": ("Enter open  c new  x delete  f filter  Esc back" if new else
                         "Enter play  l ♥  p add  x remove  f filter  Esc back"),
                "search": "type, Enter to search  Esc cancel"}.get(focus, "")
        self.query_one("#foot", Static).update(Text(f"{hint}\n{KEYS}"))
        if not s:
            box.update(Text(f"{self.at.reason}\n\n{names}", style=C["muted"]))
            return
        width = max(10, (box.content_region.width or 70) - 14)
        done = min(width - 1, s["position"] * width // s["length"]) if s["length"] else 0
        text = Text(no_wrap=True, overflow="ellipsis")
        text.append("▶ " if s["playing"] else "❚❚ ", style=C["accent"])
        text.append("♥ " if s["liked"] else "", style=C["accent"])
        text.append(s["name"], style=f"bold {C['accent2']}")
        text.append(f" · {s['artist']}\n", style=C["muted"])
        text.append(f"{dash.clock(s['position'])} ", style=C["muted"])
        text.append("━" * done, style=C["accent"])
        text.append("●")
        text.append("─" * (width - done - 1), style=C["deco"])
        text.append(f" {dash.clock(s['length'])}\n", style=C["muted"])
        if s["volume"] is not None:
            blocks = (s["volume"] + 5) // 10
            text.append("vol ", style=C["muted"])
            text.append("■" * blocks, style=C["accent2"])
            text.append("□" * (10 - blocks), style=C["deco"])
            text.append(f" {s['volume']}%   ", style=C["muted"])
        if s["shuffle"] is not None:
            text.append(f"⇄ shuffle {'on' if s['shuffle'] else 'off'}   ",
                        style=C["cursor"] if s["shuffle"] else C["muted"])
        if s["repeat"] is not None:
            mode = {"track": "loop", "": "off"}.get(s["repeat"], s["repeat"])
            text.append(f"↻ repeat {mode}", style=C["cursor"] if s["repeat"] else C["muted"])
        text.append(f"\n{names}", style=C["muted"])
        box.update(text)

    def on_descendant_focus(self) -> None:
        if self.base and self.available:
            self.draw()

    # ── moving around ─────────────────────────────────────────────────────
    def on_option_list_option_highlighted(self, event) -> None:
        if event.option_list.id != "sections" or not self.available:
            return
        view = self.at
        if event.option_index != view.section:
            view.section, view.query, view.everywhere = event.option_index, "", False
            view.inside.clear()
            self.query_one("#search", Input).display = False
            self.load()

    def on_option_list_option_selected(self, event) -> None:
        if event.option_list.id == "sections":
            self.query_one("#rows").focus()
        elif event.option_list.id == "rows":
            self.enter()

    def highlighted(self):
        row = self.query_one("#rows", dash.Rows).current()
        return row if row and row[0] else None

    def enter(self) -> None:
        row, view = self.highlighted(), self.at
        if not row:
            return
        if row[1] in dash.OPENABLE and self.owner(row) is not self.source:
            self.notify(f"open it in {self.owner(row).label}: press o", markup=False)
        elif row[1] in dash.OPENABLE:
            view.inside.append((row[0], row[2]))
            self.load()
        else:
            self.start(row)

    def open_search(self) -> None:
        if not self.source.tabs:
            return
        search = self.query_one("#search", Input)
        search.display = True
        search.value = ""
        search.focus()

    def on_input_submitted(self, event) -> None:
        if event.input.id != "search":
            return
        view = self.at
        view.query, view.everywhere = event.value.strip(), False
        view.inside.clear()
        self.query_one("#search", Input).display = bool(view.query)
        self.query_one("#rows").focus()
        self.load()

    def back(self) -> None:
        view = self.at
        if self.focused and self.focused.id == "search":
            self.query_one("#search", Input).display = bool(view.query)
        elif view.filter:
            view.filter = ""
            self.title_rows()
            self.show_rows(view)
        elif view.inside:
            view.inside.pop()
            self.load()
        elif view.query:
            view.query, view.everywhere = "", False
            self.query_one("#search", Input).display = False
            self.load()
        self.query_one("#rows" if self.source.tabs else "#now").focus()

    def next_source(self) -> None:
        self.remember()
        self.index = (self.index + 1) % len(self.available)
        self.show_source()

    def on_key(self, event) -> None:
        self.touched = True
        if isinstance(self.screen, (Menu, Ask, Keys)):
            return
        if self.handle(event.key, event.character):
            event.stop()
            event.prevent_default()

    def handle(self, key: str, char: str | None) -> bool:
        focus = self.focused.id if self.focused else ""
        if focus == "search":  # everything else is typing
            if key == "escape":
                self.back()
                return True
            return False
        if char == "q":
            self.remember()
            dash.stop_commands()
            self.exit()
            return True
        if char == "?":
            self.push_screen(Keys())
            return True
        if not self.available:
            return False
        source = self.source
        simple = {"n": "next", "b": "prev", "s": "shuffle", "r": "repeat"}
        if key == "enter" and focus == "now" and source.closed() and source.autostart:
            self.notify(f"starting {source.label}…", markup=False)
            self.start_app(source)
        elif key == "space" or (key == "enter" and focus == "now"):
            self.send(source, "toggle", None)
        elif char in ("n", "b") and self.step(1 if char == "n" else -1):
            pass
        elif char in simple:
            self.send(source, simple[char], None)
        elif char == "/":
            self.open_search()
        elif char == "a":
            self.show_actions()
        elif char == "l":
            self.toggle_like()
        elif char == "p":
            self.add_highlighted()
        elif char == "x":
            self.remove_highlighted()
        elif char == "c":
            self.new_playlist()
        elif char == "f":
            self.filter_list()
        elif char == "S":
            self.search_all()
        elif char == "Q":
            self.queue_highlighted()
        elif char == "d":
            self.fetch_devices(self.source)
        elif char == "o":
            self.next_source()
        elif key in ("tab", "shift+tab"):
            pass  # taken, so Textual does not move the focus with it
        elif char in ("1", "2", "3"):
            if char == "1" or source.tabs:
                self.query_one(("#now", "#sections", "#rows")[int(char) - 1]).focus()
        elif key == "escape":
            self.back()
        elif focus == "now" and key in ("left", "right", "up", "down"):
            kind = "seek" if key in ("left", "right") else "vol"
            self.nudge(kind, STEP[kind] if key in ("right", "up") else -STEP[kind])
        elif focus == "sections" and key == "right":
            self.query_one("#rows").focus()
        elif focus == "rows" and key == "left":
            self.query_one("#sections").focus()
        else:
            return False
        return True

    # ── seek and volume ───────────────────────────────────────────────────
    def nudge(self, kind: str, by: int) -> None:
        """Moves what is shown at once. Only the newest value is sent, as fast as
        the source takes them, so a held key does not pile up commands."""
        state, view = self.shown_state(), self.at
        key = "position" if kind == "seek" else "volume"
        if not state or state[key] is None:
            return
        top = max(0, state["length"] - 1) if kind == "seek" else 100
        value = min(top, max(0, state[key] + by))
        view.wanted[kind] = (value, time.monotonic() + 2)
        self.draw()
        self.unsent[(self.index, kind)] = value
        if not self.sending:
            self.sending = True
            self.send_values()

    @work(thread=True)
    def send_values(self) -> None:
        while not dash.closing.is_set():
            item = self.call_from_thread(self.take_unsent)
            if item is None:
                return
            (index, kind), value = item
            result = self.available[index].set_value(kind, value)
            if result[0]:
                self.report(result)

    def take_unsent(self):
        if not self.unsent:
            self.sending = False
            return None
        key = next(iter(self.unsent))
        return key, self.unsent.pop(key)

    # ── doing things ──────────────────────────────────────────────────────
    def start(self, row) -> None:
        view = self.at
        inside = view.inside[-1][0] if view.inside else ""
        # in a playlist or album the app has its own queue; elsewhere the list
        # on screen stands in for one
        has_queue = any(f":{kind}:" in inside for kind in ("playlist", "album"))
        owner = self.owner(row)
        view.queue = [] if has_queue or row[1] != "track" else [
            r for r in view.rows if r[0] and r[1] == "track" and self.owner(r) is owner]
        view.queued = view.queue.index(row) if row in view.queue else 0
        self.perform("play", row, inside, owner)
        if owner is not self.source:  # a result from another source: go where it plays
            self.remember()
            self.index = self.available.index(owner)
            self.show_source()

    def step(self, by: int) -> bool:
        """Next or previous in the list a lone track came from, while it plays."""
        view = self.at
        state, queue = view.state, view.queue
        if not queue or not state:
            return False
        now = queue[view.queued]
        if state["uri"] != now[0] and state["name"] != now[2]:
            return False  # something else was started meanwhile
        view.queued = (view.queued + by) % len(queue)
        row = queue[view.queued]
        view.state = {**state, "uri": row[0], "name": row[2]}  # for a quick second press
        self.perform("play", row, "")
        return True

    @work(thread=True, exclusive=True, group="launch")
    def start_app(self, source) -> None:
        self.report(source.launch())

    @work(thread=True)
    def send(self, source: Source, command: str, value: str | None) -> None:
        self.report(source.control(command, value))

    def report(self, result: tuple, done: str = "") -> None:
        code, _, error = result
        if dash.closing.is_set():
            return
        if code:
            self.call_from_thread(self.notify, dash.clean(error.strip()) or "that did not work",
                                  severity="error", markup=False)
        elif done:
            self.call_from_thread(self.notify, done, markup=False)
        self.call_from_thread(self.poll)

    def show_actions(self) -> None:
        view = self.at
        # from the list: the highlighted row; from elsewhere: what plays
        focus = self.focused.id if self.focused else ""
        row = self.highlighted() if focus == "rows" else None
        source = self.owner(row) if row else self.source
        inside = view.inside[-1][0] if row and view.inside else ""
        choices = [(key, "", label, "") for key, label in source.actions(row, inside)
                   if key not in ("shuffle", "repeat")
                  and (key != "delete" or self.on_playlists())]
        liked = source.liked()
        if liked:
            choices.append(("random", "", "Play a random liked song", ""))
        if not choices:
            self.notify(f"{source.label}: no actions", markup=False)
            return
        state = view.state
        title = row[2] if row else state["name"] if state else source.label

        def chosen(choice) -> None:
            if not choice:
                return
            key = choice[0]
            if key == "new":
                self.new_playlist()
            elif key == "random":
                view.queue, view.queued = liked, random.randrange(len(liked))
                self.perform("play", liked[view.queued], "", source)
            elif key == "add":
                self.pick_playlist(source, row, title)
            elif key == "rename" and row:
                self.rename_playlist(source, row)
            elif key == "delete" or key.startswith("remove:"):
                self.confirm_remove(source, key, row, title)
            elif key == "play" and row and source is self.source:
                self.start(row)
            else:
                self.perform(key, row, None, source)

        if self.on_playlists():
            choices.append(("new", "", "New playlist…", ""))
        self.push_screen(Menu(title, choices), chosen)

    def confirm_remove(self, source, key: str, row, title: str) -> None:
        view = self.at

        def sure(answer) -> None:
            if answer and answer[0] == "yes":
                if view is self.at:
                    self.drop(row[0])
                self.perform(key, row, None, source)

        # "no" is first, so Enter pressed twice removes nothing
        where = " from your library" if key == "delete" else ""
        self.push_screen(Menu(f"remove “{title}”{where}?", [
            ("no", "", "No, keep it", ""), ("yes", "", "Yes, remove it", "")]), sure)

    def track_in_list(self):
        focus = self.focused.id if self.focused else ""
        row = self.highlighted() if focus == "rows" else None
        return row if row and row[1] == "track" else None

    def toggle_like(self) -> None:
        # the highlighted track where the source can (the Web API), else what plays:
        # spotify_player can like nothing else
        row = self.track_in_list()
        source = self.owner(row) if row else self.source
        keys = ([k for k, _ in source.actions(row, "") if k in ("like", "unlike")]
                if row and source.row_likes else [])
        if keys:
            self.perform(keys[0], row, None, source)
            return
        keys = [k for k, _ in self.source.actions(None, "") if k in ("like", "unlike")]
        if keys:
            self.perform(keys[0], None, None, self.source)
        else:
            self.notify("liking needs a playing track and the Spotify API", markup=False)

    def add_highlighted(self) -> None:
        row, state = self.track_in_list(), self.at.state
        source = self.owner(row) if row else self.source
        if "add" not in dict(source.actions(row, "")):
            self.notify("no track to add, or the API is off", markup=False)
            return
        self.pick_playlist(source, row, row[2] if row else state["name"])

    def queue_highlighted(self) -> None:
        row = self.track_in_list()
        source = self.owner(row) if row else self.source
        if "queue" not in dict(source.actions(row, "")):
            self.notify('adding to the queue needs spotify = "web" and a track', markup=False)
            return
        self.perform("queue", row, None, source)

    @work(thread=True, group="devices")
    def fetch_devices(self, source: Source) -> None:
        rows = source.devices()
        self.call_from_thread(self.show_devices, source, rows)

    def show_devices(self, source: Source, rows) -> None:
        if rows is None:
            self.notify('choosing a device needs spotify = "web"', markup=False)
        elif not rows:
            self.notify(source.take_late() or "no device found: open Spotify on one", severity="warning",
                        markup=False)
        else:
            def chosen(row) -> None:
                if row:
                    self.perform("device", row, None, source)

            self.push_screen(Menu("play on", rows), chosen)

    def rename_playlist(self, source, row) -> None:
        def named(name) -> None:
            if name and name != row[2]:
                self.perform("rename", row, (name, "", "", ""), source)

        self.push_screen(Ask("rename playlist: new name, then Enter", row[2]), named)

    def remove_highlighted(self) -> None:
        row, view = self.track_in_list(), self.at
        source = self.owner(row) if row else self.source
        if self.focused and self.focused.id == "rows" and self.on_playlists():
            row = self.highlighted()
            if row and "delete" in dict(source.actions(row, "")):
                self.confirm_remove(source, "delete", row, row[2])
            return
        inside = view.inside[-1][0] if view.inside else ""
        keys = [k for k, _ in source.actions(row, inside) if k.startswith("remove:")]
        if not row or not keys:
            self.notify("open a playlist and highlight a track first", markup=False)
            return
        self.confirm_remove(source, keys[0], row, row[2])

    def on_playlists(self) -> bool:
        source, view = self.source, self.at
        return (source.can_create() and bool(source.tabs) and not view.inside and not view.query
                and source.tabs[view.section][0] == "playlists")

    def owner(self, row) -> Source:
        """The source a row belongs to: results of a search of all of them are mixed."""
        for source in self.available:
            if row and source.owns(row[0]):
                return source
        return self.source

    def search_all(self) -> None:
        view = self.at
        if not self.source.tabs:
            return
        if len(self.available) < 2:
            self.open_search()  # there is nothing else to search
            return

        def typed(text) -> None:
            if not text or view is not self.at:
                return
            view.query, view.everywhere = text, True
            view.inside.clear()
            search = self.query_one("#search", Input)
            search.value, search.display = text, True
            self.query_one("#rows").focus()
            self.load()

        self.push_screen(Ask("search all sources: words, then Enter", view.query if view.everywhere else ""), typed)

    def search_everywhere(self, query: str) -> list:
        """What every source finds, one after the other, each row naming its source."""
        from concurrent.futures import ThreadPoolExecutor

        def one(source) -> list:
            try:
                found = source.search(query)
            except Exception as error:
                found = [dash.message(dash.clean(error))]
            return [(uri, kind, name, f"{detail} · {source.label}" if detail else source.label)
                    if uri else (uri, kind, f"{source.label}: {name}", detail)
                    for uri, kind, name, detail in found[:25]]

        with ThreadPoolExecutor(max_workers=len(self.available)) as pool:
            return [row for rows in pool.map(one, list(self.available)) for row in rows]

    def filter_list(self) -> None:
        view = self.at
        if not self.source.tabs:
            return

        def typed(text) -> None:
            if text is None or view is not self.at:
                return
            row = self.highlighted()
            view.row = row[0] if row else view.row
            view.filter = text
            self.title_rows()
            self.show_rows(view, find=True)

        self.push_screen(Ask("filter this list: words, then Enter (empty shows all)", view.filter), typed)

    def new_playlist(self) -> None:
        if not self.on_playlists():
            self.notify("go to the Playlists section first", markup=False)
            return
        source = self.source

        def named(name: str) -> None:
            if name:
                self.create(source, name)

        self.push_screen(Ask("new private playlist: name, then Enter"), named)

    @work(thread=True, group="action")
    def create(self, source: Source, name: str) -> None:
        result = source.create_playlist(name)
        self.report(result, f"playlist created: {name}")
        if result[0] == 0:
            self.call_from_thread(self.reload, source)

    def reload(self, source: Source) -> None:
        if source is self.source:
            self.load(keep_filter=True)

    def pick_playlist(self, source, row, title: str) -> None:
        lists = source.playlists()
        if not lists:
            self.notify("no playlists loaded yet", markup=False)
            return

        def chosen(playlist) -> None:
            if playlist:
                self.perform("add", row, playlist, source)

        self.push_screen(Menu(f"add “{title}” to", lists), chosen)

    @work(thread=True, group="action")
    def perform(self, key: str, row, extra, source: Source | None = None) -> None:
        source = source or self.source
        view = self.views[self.available.index(source)]
        result = source.act(key, row, extra)
        said = {"link": "link copied", "like": "added to Liked", "unlike": "removed from Liked",
                "add": "added", "delete": "playlist removed", "queue": "added to the queue",
                "rename": "renamed", "device": "playing there now"}.get(key, "removed" if key.startswith("remove:") else "")
        self.report(result, said)
        if dash.closing.is_set():
            return
        removal = key == "delete" or key.startswith("remove:")
        in_queue = (view.section < len(source.tabs) and source.tabs[view.section][0] == "queue"
                    and not view.inside and not view.query)
        if key == "rename" and result[0] == 0:
            self.call_from_thread(self.reload, source)
        elif key == "queue" and result[0] == 0 and in_queue:
            self.call_from_thread(self.settle, source, view)
        elif removal and result[0]:
            self.call_from_thread(self.reload, source)  # it is still there: show it
        elif result[0] == 0 and (removal or key == "add" and extra
                                 and view.inside and view.inside[-1][0] == extra[0]):
            self.call_from_thread(self.settle, source, view)
