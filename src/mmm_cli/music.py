"""Apple Music, all through AppleScript; its library is the local one. The app is
never started. Values from outside go in as arguments, never into the script."""
from __future__ import annotations

import re

from . import core as dash
from .base import AppSource

ID = re.compile(r"music:(track|playlist):[0-9A-F]{16}")
FAILED = "Music did not answer. Allow this terminal under System Settings > Privacy & Security > Automation."

# one row per line: persistent id, name, detail
ROWS = """
on clean(t)
  set {old, AppleScript's text item delimiters} to {AppleScript's text item delimiters, {tab, linefeed, return}}
  set parts to text items of (t as string)
  set AppleScript's text item delimiters to " "
  set t to parts as string
  set AppleScript's text item delimiters to old
  return t
end clean
"""


def osa(body: str, *args: str) -> tuple[int, str, str]:
    script = f'''{ROWS}
on run argv
  if application "Music" is not running then return "not-running"
  tell application "Music"
{body}
  end tell
end run'''
    code, out, error = dash.run("osascript", "-e", script, *args, timeout=15)
    if code:
        if "-1743" in error or not error.strip():
            return code, "", FAILED  # not allowed to control Music
        said = re.search(r"execution error: (.*?)(?: \(-?\d+\))?\s*$", error.strip().split("\n")[-1])
        return code, "", dash.clean(said[1] if said else error.strip())[:150]
    if out.strip() == "not-running":
        return 1, "", "Music is not running."
    return 0, out.rstrip("\n"), ""


def parse(text: str, kind: str) -> list:
    rows = []
    for line in text.split("\n"):
        parts = line.split("\t")
        item = f"music:{kind}:{parts[0]}"
        if len(parts) == 3 and ID.fullmatch(item):
            rows.append((item, kind, dash.clean(parts[1]), dash.clean(parts[2])))
    return rows


TRACKS = '''    set out to ""
    set n to 0
    repeat with t in {tracks}
      set out to out & (persistent ID of t) & tab & my clean(name of t) & tab & my clean(artist of t) & linefeed
      set n to n + 1
      if n is 100 then exit repeat
    end repeat
    return out'''


class Music(AppSource):
    name, label = "music", "Music"
    app = "Music"
    bundle = "com.apple.Music"
    tabs = (("playlists", "Playlists"),)

    def __init__(self) -> None:
        self.current: dict | None = None
        self.listed: list = []  # the playlists as last read: the screen's thread must not wait for Music

    def answers(self):
        return osa("    return player state as string")[0] == 0

    def owns(self, item):
        return item.startswith("music:")

    def state(self):
        problem = self.problem()
        if problem:
            self.current = None
            return None, problem
        code, out, error = osa('''    if (player state as string) is "stopped" then return "stopped"
    set t to current track
    set pid to ""
    set fav to "false"
    try -- these two must never stop the title from showing
      set pid to persistent ID of t
      set fav to («property pLov» of t as string)
    end try
    return (player state as string) & linefeed & my clean(name of t) & linefeed & my clean(artist of t) & linefeed & my clean(album of t) & linefeed & (player position as string) & linefeed & (duration of t as string) & linefeed & (sound volume as string) & linefeed & (shuffle enabled as string) & linefeed & (song repeat as string) & linefeed & pid & linefeed & fav''')
        f = out.split("\n")
        if code or len(f) < 9:
            self.current = None
            return None, error or "Nothing is playing."

        def number(value: str) -> int:
            match = re.match(r"\d+", value)
            return int(match.group()) if match else 0

        uri = f"music:track:{f[9]}" if len(f) > 9 else ""
        uri = uri if ID.fullmatch(uri) else ""
        s = {"playing": f[0] == "playing", "name": dash.clean(f[1]), "artist": dash.clean(f[2]),
             "album": dash.clean(f[3]), "position": number(f[4]), "length": number(f[5]),
             "volume": number(f[6]), "shuffle": f[7] == "true", "repeat": {"one": "track", "all": "all"}.get(f[8], ""),
             "uri": uri, "liked": len(f) > 10 and f[10] == "true"}
        self.current = s
        return s, ""

    def control(self, command, value=None):
        problem = self.problem()
        if problem:
            return 1, "", problem
        simple = {"toggle": "playpause", "next": "next track", "prev": "previous track",
                  "shuffle": "set shuffle enabled to not shuffle enabled",
                  "repeat": "if song repeat is off then\nset song repeat to all\nelse if song repeat is all then\nset song repeat to one\nelse\nset song repeat to off\nend if"}
        if command in simple:
            return osa(simple[command])
        prop = {"seek": "player position", "vol": "sound volume"}.get(command)
        if prop and value and re.fullmatch(r"[+-]\d+", value):
            return osa(f"set {prop} to ({prop}) + ((item 1 of argv) as integer)", value)
        return 1, "", "unknown command"

    def set_value(self, kind, value):
        prop = "player position" if kind == "seek" else "sound volume"
        return osa(f"set {prop} to ((item 1 of argv) as integer)", str(int(value)))

    def rows(self, tab):
        code, out, error = osa('''    set out to ""
    repeat with p in user playlists
      set kind to ""
      if (special kind of p) is folder then
        set kind to "folder"
      else if (smart of p) or (genius of p) or (special kind of p) is not none then
        set kind to "smart"
      end if
      set out to out & (persistent ID of p) & tab & my clean(name of p) & tab & kind & linefeed
    end repeat
    return out''')
        if code:
            return [dash.message(error)]
        self.listed = parse(out, "playlist")
        return self.listed

    def search(self, query):
        code, out, error = osa(TRACKS.format(
            tracks="(search library playlist 1 for (item 1 of argv))"), query)
        return [dash.message(error)] if code else parse(out, "track")

    def contents(self, item):
        if not ID.fullmatch(item):
            return []
        code, out, error = osa(TRACKS.format(
            tracks="(tracks of (first user playlist whose persistent ID is (item 1 of argv)))"),
            item.split(":")[2])
        whole = (item, "play", "▶  Play this playlist", "")
        return [dash.message(error)] if code else [whole] + parse(out, "track")

    def play(self, item, inside=""):
        if not ID.fullmatch(item):
            return 1, "", "not a Music item"
        if not self.installed():
            return 1, "", f"{self.label} is not installed."
        if not self.running():
            done = self.launch()
            if done[0]:
                return done
        _, kind, ident = item.split(":")
        what = "track of library playlist 1" if kind == "track" else "user playlist"
        return osa(f"play (first {what} whose persistent ID is (item 1 of argv))", ident)

    def _target(self, row):
        if row:
            return row
        s = self.current
        return (s["uri"], "track", s["name"], s["artist"]) if s and s["uri"] else None

    def actions(self, row, inside):
        target, out = self._target(row), []
        if row and row[1] == "track":
            out.append(("play", "Play"))
        if target and target[0].startswith("music:track:"):
            if self.current and target[0] == self.current["uri"]:  # the playing track, as with Spotify
                out.append(("unlike", "Remove from Favorites") if self.current.get("liked")
                           else ("like", "Add to Favorites"))
            out.append(("add", "Add to a playlist…"))
            if row and inside.startswith("music:playlist:"):
                out.append(("remove:" + inside, "Remove from this playlist"))
        return out + super().actions(row, inside)

    def can_create(self) -> bool:
        return True

    def create_playlist(self, name):
        name = dash.CONTROL.sub(" ", name).strip()[:100]
        if not name:
            return 1, "", "a playlist needs a name"
        problem = self.problem()
        if problem:
            return 1, "", problem
        return osa("    make new user playlist with properties {name:(item 1 of argv)}", name)

    def playlists(self):
        """Those that tracks can be put in: not smart, Genius or folders."""
        return [r for r in self.listed if not r[3]]

    def act(self, key, row, extra):
        if key == "play" and row:
            return self.play(row[0], extra or "")
        target = self._target(row)
        if key in ("like", "unlike", "add") or key.startswith("remove:"):
            problem = self.problem()
            if problem:
                return 1, "", problem
            if not target or not ID.fullmatch(target[0]) or target[1] != "track":
                return 1, "", "nothing to do that with"
        track = target[0].split(":")[2] if target else ""
        find = "first track of library playlist 1 whose persistent ID is (item 1 of argv)"
        rules = 'if smart of p or genius of p then error "that playlist is made by rules, so its tracks cannot be changed"'
        if key in ("like", "unlike"):
            # «property pLov» is "favorited", or "loved" on older versions of macOS
            return osa(f"    set t to {find}\n    set «property pLov» of t to (item 2 of argv is \"true\")",
                       track, "true" if key == "like" else "false")
        if key == "add" and extra and ID.fullmatch(extra[0]) and extra[0].startswith("music:playlist:"):
            return osa(f"    set t to {find}\n    set p to first user playlist whose persistent ID is (item 2 of argv)\n"
                       f"    {rules}\n    duplicate t to p", track, extra[0].split(":")[2])
        if key.startswith("remove:") and ID.fullmatch(key[7:]) and key[7:].startswith("music:playlist:"):
            return osa("    set p to first user playlist whose persistent ID is (item 2 of argv)\n"
                       f"    {rules}\n    delete (first track of p whose persistent ID is (item 1 of argv))",
                       track, key[7:].split(":")[2])
        if key in ("add", "like", "unlike") or key.startswith("remove:"):
            return 1, "", "that did not work"
        return self.control(key)
