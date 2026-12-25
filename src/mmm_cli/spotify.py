"""Spotify. Controls go through AppleScript. With api=True the library, search,
likes and playlists go through spotify_player; without it nothing is sent there."""
from __future__ import annotations

import re
import time

from . import core as dash
from .base import AppSource, Row


class CliBackend:
    """What spotify_player gives: the library, search, likes and playlists."""

    queue = False       # spotify_player cannot add to the queue
    can_choose_device = False
    row_likes = False   # it likes the playing track only
    rename = False
    cycles_repeat = True
    problem = ""

    def signed_in(self):
        return dash.signed_in()

    def library_rows(self, key):
        return dash.library_rows(key)

    def remote_rows(self, key):
        return dash.remote_rows(key)

    def search_rows(self, query):
        return dash.search_rows(query)

    def item_rows(self, uri):
        return dash.item_rows(uri)

    def play(self, uri, context=""):
        return dash.play(uri, context)

    def like(self, liked, uri=""):
        return dash.like(liked)

    def edit_playlist(self, action, track, playlist):
        return dash.edit_playlist(action, track, playlist)

    def new_playlist(self, name):
        return dash.new_playlist(name)

    def delete_playlist(self, playlist):
        return dash.delete_playlist(playlist)


class Spotify(AppSource):
    name, label = "spotify", "Spotify"
    app = "Spotify"
    bundle = "com.spotify.client"

    def __init__(self, api: bool, backend=None) -> None:
        self.api = api  # the library, search, likes and playlists: through the backend
        self.backend = backend or CliBackend()
        self.tabs = (("recent", "Recent"), ("playlists", "Playlists"), ("liked", "Liked"),
                     ("albums", "Albums"), ("artists", "Artists"), ("top", "Top tracks"),
                     ("queue", "Queue")) if api else (("recent", "Recent"),)
        self.history = dash.load_history()
        self.library: list | None = None
        self.loaded_at = 0.0
        self.current: dict | None = None
        self.repeat_mode = ""  # "track" or "context", once the API has said

    def devices(self):
        if not (self.api and self.backend.can_choose_device):
            return None
        rows = self.backend.devices()
        if rows is None:
            self.late = self.backend.problem or "Spotify did not answer"
            return []
        return rows

    @property
    def row_likes(self):  # the Web API can like any track; spotify_player, only the playing one
        return self.api and self.backend.row_likes

    def answers(self):
        return dash.sp("state")[0] == 0

    def owns(self, item):
        return item.startswith("spotify:")

    def state(self):
        problem = self.problem()
        if problem:
            self.current = None
            return None, problem
        code, out, error = dash.sp("state")
        s = dash.parse_state(out) if code == 0 else None
        self.current = s
        if s:
            s["liked"] = dash.is_liked(s, self.library or [])
            mode = {"track": "track", "context": "all"}.get(self.repeat_mode, "on")
            s["repeat"] = mode if s["repeat"] else ""
            row = (s["uri"], "track", s["name"], s["artist"])
            if s["playing"] and s["uri"] and (not self.history or self.history[0][0] != row[0]):
                self.history = [row] + [r for r in self.history
                                        if r[0] != row[0] and r[2:] != row[2:]]
                del self.history[dash.KEEP:]
                dash.save_history(self.history)
        return s, "Nothing is playing." if code == 0 else dash.clean(error.strip())

    def control(self, command, value=None):
        problem = self.problem()
        if problem:
            return 1, "", problem
        if command == "repeat" and self.api and self.backend.cycles_repeat and dash.signed_in():
            return self._cycle_repeat()  # only the API knows "one track"
        return dash.sp(command) if value is None else dash.sp(command, value)

    def set_value(self, kind, value):
        problem = self.problem()
        if problem:
            return 1, "", problem
        return dash.sp(kind, str(int(value)))

    def liked(self):
        """Only what is loaded already: this is asked from the screen's thread."""
        return [r for r in self.library or [] if r[1] == "track"]

    def _cycle_repeat(self):
        done = dash.run(*dash.SPOTIFY_PLAYER, "playback", "repeat", timeout=10)
        if done[0]:
            return done
        time.sleep(1)  # Spotify learns of it a moment later
        out = dash.run(*dash.SPOTIFY_PLAYER, "get", "key", "playback", timeout=10)[1]
        match = re.search(r'"repeat_state":"(off|track|context)"', out)
        self.repeat_mode = match[1] if match else ""
        return done

    def _library(self) -> list:
        """The cache at once; Spotify is asked at most once an hour."""
        if not self.api:
            return []
        if self.library is not None and time.time() - self.loaded_at < dash.FRESH_FOR:
            return self.library
        at, kinds = dash.load_fresh()
        if time.time() - at >= dash.FRESH_FOR:
            for key, kind in dash.LIBRARY.items():
                rows = self.backend.library_rows(key)
                if rows is None:
                    if self.backend.signed_in() and not dash.closing.is_set():
                        self.late = ((self.backend.problem or "Spotify did not answer, perhaps a rate limit")
                                     + ": showing the saved library, and asking again in an hour")
                    break  # likely rate limited
                kinds[kind] = rows
            if self.backend.signed_in() and not dash.closing.is_set():
                at = time.time()
                dash.write_private(dash.FRESH, {"at": at, "kinds": kinds})
        cached = [r for r in dash.cached_library() if r[1] not in kinds]
        self.library = cached + [row for rows in kinds.values() for row in rows]
        self.loaded_at = time.time()
        return self.library

    def rows(self, tab):
        if tab == "recent":
            self._library()  # for the hearts
            return list(self.history)
        if tab in ("queue", "top") and self.api:
            return self.backend.remote_rows("queue" if tab == "queue" else "user-top-tracks")
        kind = {"playlists": "playlist", "liked": "track", "albums": "album",
                "artists": "artist"}.get(tab)
        return [r for r in self._library() if r[1] == kind]

    def search(self, query):
        if self.api:
            return self.backend.search_rows(query)
        words = query.lower()
        return [r for r in self.history if words in f"{r[2]} {r[3]}".lower()]

    def _start_and_play(self, item, inside):
        """Straight to the app that was just started: spotify_player would not
        find it yet, and could play on another device instead."""
        front = dash.front_app()
        done = self.launch()
        if done[0]:
            return done
        if item.startswith("spotify:track:") and any(
                kind in inside for kind in (":playlist:", ":album:")):
            return dash.play_in(item, inside)
        done = dash.sp("play", item)
        if done[0] == 0:
            dash.bring_back(front)
        return done

    def contents(self, item):
        return self.backend.item_rows(item) if self.api else []

    def play(self, item, inside=""):
        if not self.installed():
            return 1, "", f"{self.label} is not installed."
        if not self.running():
            return self._start_and_play(item, inside)
        if self.api:
            done = self.backend.play(item, inside)
            # with the Web API, no active device is likely: the app itself can still play it
            return done if done[0] == 0 or self.backend.cycles_repeat else dash.play_app(item, inside)
        return dash.sp("play", item)

    def _target(self, row: Row | None) -> Row | None:
        if row:
            return row
        s = self.current
        return (s["uri"], "track", s["name"], s["artist"]) if s and s["uri"] else None

    def actions(self, row, inside):
        target, out = self._target(row), []
        if target and target[0]:
            if target[1] in ("track", "play"):
                out.append(("play", "Play"))
            current = self.current["uri"] if self.current else ""
            if self.api and target[0].startswith("spotify:track:"):
                if target[0] == current:  # without the Web API, only the current track can be liked
                    out.append(("unlike", "Remove from Liked") if self.current.get("liked")
                               else ("like", "Add to Liked"))
                elif self.backend.row_likes:
                    saved = {r[0] for r in self.library or [] if r[1] == "track"}
                    out.append(("unlike", "Remove from Liked") if target[0] in saved
                               else ("like", "Add to Liked"))
                if self.backend.queue:
                    out.append(("queue", "Add to queue"))
                out.append(("add", "Add to a playlist…"))
                if row and inside.startswith("spotify:playlist:"):
                    out.append(("remove:" + inside, "Remove from this playlist"))
            if self.api and row and target[1] == "playlist":
                out.append(("delete", "Remove from your library"))
                if self.backend.rename:
                    out.append(("rename", "Rename…"))
            out.append(("link", "Copy link"))
        return out + super().actions(row, inside)

    def can_create(self) -> bool:
        return self.api

    def create_playlist(self, name):
        if not self.api:
            return 1, "", "the API is off for Spotify"
        done = self.backend.new_playlist(name)
        if done[0] == 0:
            self._refresh("user-playlists")
        return done

    def _refresh(self, key: str) -> None:
        """Ask for one part of the library again, after changing it."""
        rows = self.backend.library_rows(key)
        if rows is None:
            return
        kind = dash.LIBRARY[key]
        self.library = [r for r in self.library or [] if r[1] != kind] + rows
        at, kinds = dash.load_fresh()
        kinds[kind] = rows
        dash.write_private(dash.FRESH, {"at": at, "kinds": kinds})

    def refresh(self, section: str) -> None:
        if section == "playlists" and self.api:
            self._refresh("user-playlists")

    def playlists(self) -> list[Row]:
        return dash.own_playlists(self._library())

    def act(self, key, row, extra):
        target = self._target(row)
        if key in ("shuffle", "repeat"):
            return self.control(key)
        if not target:
            return 1, "", "nothing to do that with"
        if key == "device":
            if not (self.api and self.backend.can_choose_device):
                return 1, "", "choosing a device needs spotify = web"
            if not target or not target[0]:
                return 1, "", "no device chosen"
            return self.backend.transfer(target[0])
        if key == "play":
            return self.play(target[0], extra or "")
        if key == "link":
            _, kind, ident = target[0].split(":")
            return dash.copy(f"https://open.spotify.com/{kind}/{ident}")
        if not self.api:
            return 1, "", "the API is off for Spotify"
        if key in ("like", "unlike"):
            done = self.backend.like(key == "like", target[0])
            if done[0] == 0:
                others = [r for r in self._library() if r[0] != target[0]]
                self.library = [target, *others] if key == "like" else others
                at, kinds = dash.load_fresh()
                if "track" in kinds:
                    kinds["track"] = [r for r in self.library if r[1] == "track"]
                    dash.write_private(dash.FRESH, {"at": at, "kinds": kinds})
            return done
        if key == "delete":
            done = self.backend.delete_playlist(target[0])
            if done[0] == 0:
                self.library = [r for r in self._library() if r[0] != target[0]]
                at, kinds = dash.load_fresh()
                if "playlist" in kinds:
                    kinds["playlist"] = [r for r in kinds["playlist"] if r[0] != target[0]]
                    dash.write_private(dash.FRESH, {"at": at, "kinds": kinds})
            return done
        if key == "add" and extra:
            return self.backend.edit_playlist("add", target[0], extra[0])
        if key.startswith("remove:"):
            return self.backend.edit_playlist("delete", target[0], key[len("remove:"):])
        if key == "queue" and self.backend.queue:
            return self.backend.queue_add(target[0])
        if key == "rename" and extra and self.backend.rename:
            done = self.backend.rename_playlist(target[0], extra[0])
            if done[0] == 0:
                self._refresh("user-playlists")
            return done
        return 1, "", "that did not work"
