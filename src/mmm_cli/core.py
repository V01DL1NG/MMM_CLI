"""Spotify, running commands, and the list widgets. No screens."""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from collections import Counter
from pathlib import Path

from rich.text import Text
from textual.markup import escape
from textual.widgets import OptionList
from textual.widgets.option_list import Option

HERE = Path(__file__).resolve().parent
CACHE = Path.home() / ".cache/spotify-player"
HISTORY = Path.home() / ".cache/mmm/history.json"
FRESH = Path.home() / ".cache/mmm/library.json"  # as last fetched
FRESH_FOR = 3600  # seconds; Spotify limits how often it can be asked
URI = re.compile(r"spotify:(track|album|playlist|artist|show|episode):[A-Za-z0-9]+")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
KEEP = 50  # history length


def colours() -> dict[str, str]:
    """The built-in colour set (Street Punk), read as text."""
    text = (HERE / "colours.conf").read_text()
    return dict(re.findall(r"^(\w+)=(#[0-9a-fA-F]{6})\s*$", text, re.M))


C = colours()


def clean(value: object) -> str:
    # names come from other people: they must not send codes to the terminal
    return CONTROL.sub(" ", str(value or ""))


running: set[subprocess.Popen] = set()  # killed on quit, which would wait for them
closing = threading.Event()


def kill(process: subprocess.Popen) -> None:
    try:  # the whole group: sp.sh has children of its own
        os.killpg(process.pid, signal.SIGKILL)
    except OSError:
        pass  # it has just ended


def stop_commands() -> None:
    closing.set()
    for process in list(running):
        kill(process)


def run(*command: str, timeout: int = 30) -> tuple[int, str, str]:
    if closing.is_set():
        return 1, "", "closing"
    try:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, errors="replace",
                                   start_new_session=True)
    except OSError as error:
        return 1, "", str(error)
    running.add(process)
    try:
        if closing.is_set():  # quit came while it was starting
            kill(process)
        out, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as error:
        kill(process)
        process.communicate()
        return 1, "", str(error)
    finally:
        running.discard(process)
    return process.returncode, out, err


# Spotify's usual port, 4070, is blocked on some networks, and spotify_player
# then hangs instead of trying another
SPOTIFY_PLAYER = ("spotify_player", "-o", "enable_streaming=Never", "-o", "ap_port=443")


def sp(*args: str) -> tuple[int, str, str]:
    return run("bash", str(HERE / "sh/sp.sh"), *args, timeout=10)


SPOTIFY_APP = "com.spotify.client"


def front_app() -> str:
    """The bundle id of the app in front, or "" when it cannot be told."""
    front = run("lsappinfo", "front", timeout=3)[1].strip()
    if not front:
        return ""
    info = run("lsappinfo", "info", "-only", "bundleid", front, timeout=3)[1]
    match = re.search(r'="([A-Za-z0-9.-]+)"', info)
    return match.group(1) if match else ""


def edit_playlist(action: str, track: str, playlist: str) -> tuple[int, str, str]:
    """Add a track to a playlist, or delete it from one."""
    if not (URI.fullmatch(track) and URI.fullmatch(playlist)
            and track.startswith("spotify:track:") and playlist.startswith("spotify:playlist:")):
        return 1, "", "not a track and a playlist"
    if not signed_in():
        return 1, "", "sign in first: run: spotify_player authenticate"
    return run(*SPOTIFY_PLAYER, "playlist", "edit", "--track-id", track.split(":")[2],
               action, playlist.split(":")[2], timeout=20)


def new_playlist(name: str) -> tuple[int, str, str]:
    """A new private playlist."""
    name = CONTROL.sub(" ", name).strip()[:100]
    if not name:
        return 1, "", "a playlist needs a name"
    if not signed_in():
        return 1, "", "sign in first: run: spotify_player authenticate"
    # "--": a name that starts with a dash is still a name
    return run(*SPOTIFY_PLAYER, "playlist", "new", "--", name, timeout=20)


def delete_playlist(playlist: str) -> tuple[int, str, str]:
    """Remove a playlist from your library; one of someone else's is unfollowed."""
    if not (URI.fullmatch(playlist) and playlist.startswith("spotify:playlist:")):
        return 1, "", "not a playlist"
    if not signed_in():
        return 1, "", "sign in first: run: spotify_player authenticate"
    return run(*SPOTIFY_PLAYER, "playlist", "delete", playlist.split(":")[2], timeout=20)


def own_playlists(library: list) -> list:
    """The playlists that can likely be added to. The library does not say who
    is signed in, so the most frequent owner, Spotify aside, is taken to be you."""
    lists = [r for r in library if r[1] == "playlist"]
    owners = Counter(r[3] for r in lists if r[3] and r[3].lower() != "spotify")
    if not owners:
        return lists
    me = owners.most_common(1)[0][0]
    return [r for r in lists if r[3] == me]


def copy(text: str) -> tuple[int, str, str]:
    try:
        subprocess.run(["pbcopy"], input=text, text=True, check=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return 1, "", "could not copy"
    return 0, "", ""


def now_state() -> dict | None:
    code, out, _ = sp("state")
    return parse_state(out) if code == 0 else None


def started(uri: str, before: dict | None) -> bool:
    """Whether the app shows that something new began. The app learns of it a
    moment later, so it is asked a few times."""
    for _ in range(8):
        now = now_state()
        if now and now["playing"] and (
                not before or not before["playing"] or now["uri"] != before["uri"]
                or now["position"] < before["position"]):
            return True
        if closing.is_set():
            break
        time.sleep(0.25)
    return False


# after spotify_player fails to start something (VPN, rate limit), it is left
# alone for a while, so the next one does not wait for it again
RETRY_AFTER = 300
avoid_until = 0.0


IN_CONTEXT = """on run argv
  tell application "Spotify"
    set was to shuffling
    play track (item 1 of argv) in context (item 2 of argv)
    delay 0.5
    set shuffling to was
  end tell
end run"""


def bring_back(front: str) -> None:
    """The app comes forward when AppleScript tells it to play; go back."""
    if not front or front == SPOTIFY_APP:
        return
    for _ in range(40):
        if front_app() == SPOTIFY_APP:
            run("open", "-b", front, timeout=5)
            return
        time.sleep(0.05)


def play_in(uri: str, context: str) -> tuple[int, str, str]:
    """A track inside its playlist or album, so that next and previous have
    somewhere to go. Only AppleScript can name both."""
    front = front_app()
    watcher = threading.Thread(target=bring_back, args=(front,))
    watcher.start()  # at the same time: the script itself takes a moment
    done = run("osascript", "-e", IN_CONTEXT, uri, context, timeout=10)
    watcher.join()
    return done


def play(uri: str, context: str = "") -> tuple[int, str, str]:
    """Play without bringing the Spotify app to the front.

    spotify_player does that, but it can report success with nothing playing, so
    the app is checked. What it cannot play, or did not, goes to the app with
    AppleScript, and the terminal is brought back.
    """
    if not URI.fullmatch(uri):
        return 1, "", "not a Spotify item"
    global avoid_until
    _, kind, ident = uri.split(":")
    if (kind == "track" and URI.fullmatch(context)
            and context.split(":")[1] in ("playlist", "album")):
        return play_in(uri, context)
    if (kind in ("track", "playlist", "album", "artist") and signed_in()
            and time.monotonic() >= avoid_until):
        what = ["track"] if kind == "track" else ["context", kind]
        before = now_state()
        done = run(*SPOTIFY_PLAYER, "playback", "start", *what, "--id", ident, timeout=6)
        if done[0] == 0 and started(uri, before):
            return done
        avoid_until = time.monotonic() + RETRY_AFTER
    return play_app(uri)


def play_app(uri: str, context: str = "") -> tuple[int, str, str]:
    """Play in the Spotify app itself, and bring the terminal back."""
    if (uri.startswith("spotify:track:") and URI.fullmatch(context)
            and context.split(":")[1] in ("playlist", "album")):
        return play_in(uri, context)
    front = front_app()
    done = sp("play", uri)
    if done[0] == 0:
        bring_back(front)
    return done


def like(liked: bool) -> tuple[int, str, str]:
    """Add the current track to Liked Songs, or remove it."""
    if not signed_in():
        return 1, "", "sign in first: run: spotify_player authenticate"
    return run(*SPOTIFY_PLAYER, "like", *([] if liked else ["--unlike"]), timeout=15)


ID = re.compile(r"[A-Za-z0-9]+")


def item_row(item: object, kind: str, detail: object = "") -> tuple | None:
    """A row from Spotify's JSON; None when it has no usable id."""
    if not isinstance(item, dict) or not ID.fullmatch(str(item.get("id") or "")):
        return None
    return f"spotify:{kind}:{item['id']}", kind, clean(item.get("name")), clean(detail)


def who(item: dict) -> str:
    return ", ".join(str(a.get("name") or "") for a in item.get("artists") or []
                     if isinstance(a, dict))


def owner(item: dict) -> str:
    return (item.get("owner") or [""])[0]


def rows_of(items: object, kind: str, detail) -> list:
    """Rows for a list, or for the values of a dictionary; bad items are left out."""
    if isinstance(items, dict):
        items = list(items.values())
    rows = []
    for item in items if isinstance(items, list) else []:
        try:
            row = item_row(item, kind, detail(item))
        except (AttributeError, TypeError, KeyError, IndexError):
            continue
        if row:
            rows.append(row)
    return rows


# spotify_player's cache files: kind, detail
CACHED = (("SavedTracks", "track", who), ("SavedAlbums", "album", who),
          ("Playlists", "playlist", owner), ("FollowedArtists", "artist", lambda _: ""),
          ("SavedShows", "show", lambda _: ""))


def cached_library() -> list[tuple[str, str, str, str]]:
    """The library as spotify_player last saved it, without the network."""
    rows = []
    for name, kind, detail in CACHED:
        try:
            data = json.loads((CACHE / f"{name}_cache.json").read_text())
        except (OSError, ValueError):
            continue
        if kind == "playlist" and isinstance(data, list):  # folders are mixed in
            data = [i.get("Playlist") for i in data if isinstance(i, dict)]
        rows += rows_of(data, kind, detail)
    return rows


def search_rows(query: str) -> list[tuple[str, str, str, str]]:
    """A search of all of Spotify; a row without a URI is a message."""
    if not query.strip():
        return [message("type something first")]
    if not shutil.which("spotify_player"):
        return [message("search needs spotify_player: brew install spotify_player")]
    if not signed_in():
        return [message("sign in first: run: spotify_player authenticate")]
    code, out, _ = run(*SPOTIFY_PLAYER, "search", "--", query)
    try:
        data = json.loads(out) if code == 0 else None
        rows = (rows_of(data.get("tracks"), "track", who)
                + rows_of(data.get("artists"), "artist", lambda _: "")
                + rows_of(data.get("albums"), "album", who)
                + rows_of(data.get("playlists"), "playlist", owner)
                + rows_of(data.get("shows"), "show", lambda _: "")
                + rows_of(data.get("episodes"), "episode",
                          lambda e: (e.get("show") or {}).get("name")))
    except (ValueError, AttributeError):
        return [message("the search failed; try again")]
    return rows or [message("nothing found")]


def signed_in() -> bool:
    # without a sign-in spotify_player would start one in the browser
    return (CACHE / "credentials.json").is_file() and any(
        f.stat().st_size for f in CACHE.glob("*_token.json"))


def track_row(item: dict) -> tuple[str, str, str, str] | None:
    uri = f"spotify:track:{item.get('id')}"
    if not URI.fullmatch(uri):
        return None
    who = ", ".join(a.get("name", "") for a in item.get("artists") or [])
    return uri, "track", clean(item.get("name")), clean(who)


def remote_rows(key: str) -> list[tuple[str, str, str, str]]:
    """Top tracks or the queue; a row without a URI is a message."""
    if not signed_in():
        return [message("sign in first: run: spotify_player authenticate")]
    code, out, _ = run(*SPOTIFY_PLAYER, "get", "key", key)
    try:
        data = json.loads(out)
        items = data["queue"] if key == "queue" else data
        rows = [row for row in map(track_row, items) if row]
    except (ValueError, KeyError, TypeError, AttributeError):
        return [message("Spotify did not answer; try again")]
    return rows or [message("nothing here")]


# what the library shows: spotify_player's key and the kind of its items
LIBRARY = {"user-liked-tracks": "track", "user-saved-albums": "album",
           "user-playlists": "playlist", "user-followed-artists": "artist"}


def library_rows(key: str) -> list | None:
    """One part of the library as Spotify has it now; None when it cannot be told."""
    if not signed_in():
        return None
    code, out, _ = run(*SPOTIFY_PLAYER, "get", "key", key)
    kind, rows = LIBRARY[key], []
    try:
        for item in json.loads(out) if code == 0 else None:
            uri = f"spotify:{kind}:{item.get('id')}"
            if kind == "playlist":
                who = clean((item.get("owner") or [""])[0])
            else:
                who = clean(", ".join(a.get("name", "") for a in item.get("artists") or []))
            if URI.fullmatch(uri):
                rows.append((uri, kind, clean(item.get("name")), who))
    except (ValueError, TypeError, AttributeError, KeyError):
        return None
    return rows


def load_fresh() -> tuple[float, dict]:
    """When the library was last asked for, and what came, by kind."""
    try:
        data = json.loads(FRESH.read_text())
        kinds = {kind: [tuple(clean(p) for p in row) for row in rows
                        if len(row) == 4 and URI.fullmatch(row[0])]
                 for kind, rows in data["kinds"].items() if kind in LIBRARY.values()}
        return float(data["at"]), kinds
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return 0.0, {}


OPENABLE = ("playlist", "album", "artist")  # Enter opens these


def item_rows(uri: str) -> list[tuple[str, str, str, str]]:
    """What is inside a playlist or album, or an artist's top tracks and albums.
    The first row plays the whole thing."""
    if not URI.fullmatch(uri):
        return [message("not a Spotify item")]
    if not signed_in():
        return [message("sign in first: run: spotify_player authenticate")]
    _, kind, ident = uri.split(":")
    whole = (uri, "play", f"▶  Play this {kind}", "")
    code, out, _ = run(*SPOTIFY_PLAYER,
                       "get", "item", "--id", ident, kind)
    try:
        data = json.loads(out) if code == 0 else None
        tracks = data["top_tracks" if kind == "artist" else "tracks"]
        rows = [row for row in map(track_row, tracks) if row]
        for album in data["albums"] if kind == "artist" else []:
            link = f"spotify:album:{album.get('id')}"
            if URI.fullmatch(link):
                year = clean(album.get("release_date"))[:4]
                rows.append((link, "album", clean(album.get("name")), year))
    except (ValueError, KeyError, TypeError, AttributeError):
        # it can still be played, even when its contents cannot be read
        return [whole, message("could not load what is inside; Esc, then try again")]
    return [whole] + (rows or [message("nothing here")])


def message(text: str) -> tuple[str, str, str, str]:
    return "", "!", text, ""


def parse_state(text: str) -> dict | None:
    """The lines of "sp state"; None when nothing can be shown."""
    f = text.split("\n")
    if len(f) < 10:
        return None

    def number(value: str) -> int:
        match = re.match(r"\d+", value)
        return int(match.group()) if match else 0

    return {"playing": f[0] == "playing", "name": clean(f[1]), "artist": clean(f[2]),
            "album": clean(f[3]),
            "position": number(f[4]), "length": number(f[5]) // 1000,
            "volume": number(f[6]), "shuffle": f[7] == "true",
            "repeat": f[8] == "true", "uri": f[9] if URI.fullmatch(f[9]) else ""}


def load_history() -> list[tuple[str, str, str, str]]:
    try:
        rows = json.loads(HISTORY.read_text())
        return [tuple(clean(p) for p in r) for r in rows
                if len(r) == 4 and URI.fullmatch(r[0])][:KEEP]
    except (OSError, ValueError, TypeError):
        return []


def write_private(path: Path, data: object) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_suffix(f".{os.getpid()}.new")
        with open(new, "w", opener=lambda p, flags: os.open(p, flags, 0o600)) as out:
            json.dump(data, out)
        new.replace(path)
    except OSError:
        pass  # a convenience; playing goes on without it


def save_history(rows: list) -> None:
    write_private(HISTORY, rows)


def is_liked(state: dict, library: list) -> bool:
    """By URI, or by name and artist: one song can come under several URIs."""
    return any(kind == "track" and (
        uri == state["uri"]
        or (name == state["name"] and who.split(", ")[0] == state["artist"]))
        for uri, kind, name, who in library)


def clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


class Menu(OptionList):
    """An OptionList that survives paging when a small window leaves it no room:
    Textual raises KeyError there, which would end the whole app."""

    def action_page_up(self) -> None:
        if self.scrollable_content_region.height > 0:
            super().action_page_up()

    def action_page_down(self) -> None:
        if self.scrollable_content_region.height > 0:
            super().action_page_down()


class Rows(Menu):
    """A list of Spotify items. Names are shown as plain text, never as markup."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.rows: list = []

    def show(self, rows: list, kinds: bool = False) -> None:
        # keep the same item selected, even when others arrive above it
        before, index = self.current(), self.highlighted or 0
        if before and before[0]:
            index = next((i for i, row in enumerate(rows) if row[0] == before[0]), index)
        self.rows = rows
        options = []
        for uri, kind, name, detail in rows:
            line = Text(no_wrap=True, overflow="ellipsis")
            if kinds and uri:
                line.append(f"{kind:<9}", style=C["accent"])
            line.append(name, style=f"bold {C['text']}" if uri else C["muted"])
            if detail:
                line.append(f" — {detail}", style=C["muted"])
            options.append(Option(line))
        self.clear_options()
        self.add_options(options)
        if rows:
            self.highlighted = min(index, len(rows) - 1)

    def current(self):
        index = self.highlighted
        return self.rows[index] if index is not None and index < len(self.rows) else None


