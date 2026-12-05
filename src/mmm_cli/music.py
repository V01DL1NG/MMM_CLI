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
        return code, "", FAILED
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

    def answers(self):
        return osa("    return player state as string")[0] == 0

    def state(self):
        problem = self.problem()
        if problem:
            return None, problem
        code, out, error = osa('''    if (player state as string) is "stopped" then return "stopped"
    set t to current track
    return (player state as string) & linefeed & my clean(name of t) & linefeed & my clean(artist of t) & linefeed & my clean(album of t) & linefeed & (player position as string) & linefeed & (duration of t as string) & linefeed & (sound volume as string) & linefeed & (shuffle enabled as string) & linefeed & (song repeat as string)''')
        f = out.split("\n")
        if code or len(f) < 9:
            return None, error or "Nothing is playing."

        def number(value: str) -> int:
            match = re.match(r"\d+", value)
            return int(match.group()) if match else 0

        return {"playing": f[0] == "playing", "name": dash.clean(f[1]), "artist": dash.clean(f[2]),
                "album": dash.clean(f[3]), "position": number(f[4]), "length": number(f[5]),
                "volume": number(f[6]), "shuffle": f[7] == "true", "repeat": {"one": "track", "all": "all"}.get(f[8], ""),
                "uri": "", "liked": False}, ""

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
      set out to out & (persistent ID of p) & tab & my clean(name of p) & tab & "" & linefeed
    end repeat
    return out''')
        return [dash.message(error)] if code else parse(out, "playlist")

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

    def actions(self, row, inside):
        first = [("play", "Play")] if row and row[1] == "track" else []
        return first + super().actions(row, inside)

    def act(self, key, row, extra):
        return self.play(row[0], extra or "") if key == "play" and row else self.control(key)
