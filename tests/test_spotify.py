"""Checks of Spotify's playlist, like and remove paths with a stand-in spotify_player."""
import json
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from mmm_cli import core as dash
from mmm_cli.spotify import Spotify

failed = 0
scratch = tempfile.TemporaryDirectory()
dash.HISTORY = Path(scratch.name) / "history.json"
dash.FRESH = Path(scratch.name) / "library.json"
calls = []
answer = [(0, "", "")]
signed = [True]
dash.signed_in = lambda: signed[0]
dash.run = lambda *c, **k: (calls.append(c), answer[0])[1]
dash.time.sleep = lambda _: None


def check(name, ok):
    global failed
    failed += not ok
    print(f"  {'✓' if ok else '✗'} {name}")


def last():
    return calls[-1][len(dash.SPOTIFY_PLAYER):]


T, P = "spotify:track:abc", "spotify:playlist:pl1"

# core: the commands and what they refuse
calls.clear()
dash.edit_playlist("add", T, P)
check("add sends the bare ids", last() == ("playlist", "edit", "--track-id", "abc", "add", "pl1"))
dash.edit_playlist("delete", T, P)
check("delete is the other action", last()[-2:] == ("delete", "pl1"))
calls.clear()
check("a made-up track or playlist is refused, and nothing runs",
      dash.edit_playlist("add", "spotify:track:$(x)", P)[0] == 1
      and dash.edit_playlist("add", T, "spotify:album:a")[0] == 1
      and dash.edit_playlist("add", P, P)[0] == 1 and not calls)
signed[0] = False
check("signed out, nothing is asked of Spotify",
      all(f()[0] == 1 and "sign in" in f()[2] for f in (
          lambda: dash.edit_playlist("add", T, P), lambda: dash.new_playlist("x"),
          lambda: dash.delete_playlist(P), lambda: dash.like(True))) and not calls)
signed[0] = True
dash.new_playlist("-rf \x1b[2J  ")
check("a new name is cleaned, and a dash does not make it an option",
      last()[:3] == ("playlist", "new", "--") and "\x1b" not in last()[3] and last()[3].startswith("-rf"))
calls.clear()
check("a blank name makes no playlist", dash.new_playlist(" \x07 ")[0] == 1 and not calls)
check("only a playlist is deleted", dash.delete_playlist(T)[0] == 1 and not calls)
dash.delete_playlist(P)
check("delete sends the id", last() == ("playlist", "delete", "pl1"))
dash.like(True)
check("like", last() == ("like",))
dash.like(False)
check("unlike", last() == ("like", "--unlike"))

# own_playlists: the most frequent owner, Spotify aside, is you
lib = [("spotify:playlist:a", "playlist", "A", "me"), ("spotify:playlist:b", "playlist", "B", "me"),
       ("spotify:playlist:c", "playlist", "C", "other"), ("spotify:playlist:d", "playlist", "D", "Spotify"),
       (T, "track", "t", "w")]
check("only your own playlists are offered", [r[2] for r in dash.own_playlists(lib)] == ["A", "B"])
check("with no owner known, all are offered",
      len(dash.own_playlists([("spotify:playlist:d", "playlist", "D", "Spotify")])) == 1)

# Spotify.act
s = Spotify(api=True)
s.library, s.loaded_at = list(lib), dash.time.time()
row = (T, "track", "Song", "Band")
s.current = {"uri": T, "name": "Song", "artist": "Band", "liked": False}
calls.clear()
s.act("add", row, (P, "playlist", "A", "me"))
check("add goes to the chosen playlist", last() == ("playlist", "edit", "--track-id", "abc", "add", "pl1"))
s.act("remove:" + P, row, None)
check("remove uses the playlist it came from", last()[-2:] == ("delete", "pl1"))
check("add without a chosen playlist does nothing", s.act("add", row, None)[0] == 1)

dash.write_private(dash.FRESH, {"at": 1.0, "kinds": {"track": [], "playlist": [lib[2]]}})
s.act("like", row, None)
check("a like is put first, and cached", s.library[0] == row
      and [tuple(r) for r in dash.load_fresh()[1]["track"]] == [row])
check("the fetch time of the cache is kept", dash.load_fresh()[0] == 1.0)
s.act("unlike", row, None)
check("an unlike takes it out of both", all(r[0] != T for r in s.library)
      and dash.load_fresh()[1]["track"] == [])
answer[0] = (1, "", "boom")
s.act("like", row, None)
check("a failed like changes nothing", all(r[0] != T for r in s.library))
answer[0] = (0, "", "")

dash.write_private(dash.FRESH, {"at": 1.0, "kinds": {"playlist": [list(lib[0]), list(lib[2])]}})
s.act("delete", lib[2], None)
check("a deleted playlist leaves the library and the cache",
      lib[2] not in s.library
      and [r[0] for r in dash.load_fresh()[1]["playlist"]] == [lib[0][0]])
answer[0] = (1, "", "boom")
s.act("delete", lib[0], None)
check("a failed delete keeps the playlist", lib[0] in s.library)
answer[0] = (0, "", "")

signed[0] = False
calls.clear()
check("signed out, a like is refused and the library stays",
      s.act("like", row, None)[0] == 1 and not calls and all(r[0] != T for r in s.library))
s.current = None
check("nothing to act on", s.act("add", None, (P,))[0] == 1)
signed[0] = True
plain = Spotify(api=False)
calls.clear()
check("without the API, nothing reaches spotify_player",
      plain.act("add", row, (P,))[0] == 1 and plain.act("delete", row, None)[0] == 1 and not calls)
copied = []
dash.copy = lambda text: (copied.append(text), (0, "", ""))[1]
plain.act("link", row, None)
check("a link is made from the URI", copied == ["https://open.spotify.com/track/abc"])

# actions offered
s.current = {"uri": T, "name": "Song", "artist": "Band", "liked": False}
keys = lambda r, i="": [k for k, _ in s.actions(r, i)]
check("the playing track can be liked", "like" in keys(None))
s.current["liked"] = True
check("and unliked", "unlike" in keys(None) and "like" not in keys(None))
check("another row cannot be liked",
      "like" not in keys(("spotify:track:zzz", "track", "n", "w")))
check("remove is offered inside a playlist only",
      "remove:" + P in keys(row, P) and not any(k.startswith("remove:") for k in keys(row, "")))
check("a playlist row can be removed from the library", "delete" in keys(lib[0]))
check("no remove for a playlist you only see in a search of artists",
      "delete" not in keys(("spotify:artist:a", "artist", "n", "")))

# create_playlist refreshes the playlists
answer[0] = (0, json.dumps([{"id": "new1", "name": "Fresh", "owner": ["me", "x"]}]), "")
s.library = list(lib)
dash.write_private(dash.FRESH, {"at": 5.0, "kinds": {}})
done = s.create_playlist("Fresh")
check("a new playlist shows at once and is cached",
      done[0] == 0 and ("spotify:playlist:new1", "playlist", "Fresh", "me") in s.library
      and all(r[0] != "spotify:playlist:a" for r in s.library)
      and dash.load_fresh()[0] == 5.0)
answer[0] = (1, "", "rate limited")
before = list(s.library)
s.refresh("playlists")
check("a failed refresh keeps what is shown", s.library == before)
check("without the API there is no playlist to create", Spotify(api=False).create_playlist("x")[0] == 1)

# a library that cannot be fetched: the saved one is shown, and the user is told once
answer[0] = (1, "", "rate limited")
s = Spotify(api=True)
dash.write_private(dash.FRESH, {"at": 1.0, "kinds": {"playlist": [list(lib[0])]}})
shown = s.rows("playlists")
check("when Spotify does not answer, the saved library is shown", [r[0] for r in shown] == [lib[0][0]])
said = s.take_late()
check("and the user is told, once", "did not answer" in said and s.take_late() == "")
check("it is asked again only after an hour", dash.load_fresh()[0] > 1.0)
s.rows("playlists")
check("the next load does not tell it again", s.take_late() == "")
signed[0] = False
dash.write_private(dash.FRESH, {"at": 1.0, "kinds": {}})
s = Spotify(api=True)
s.rows("playlists")
check("signed out is not called a rate limit", s.take_late() == "")
signed[0] = True

# the Web API backend: what it adds, and what the source does with it
class Stand:
    queue = row_likes = rename = True
    cycles_repeat = False
    problem = ""

    def __init__(self):
        self.done, self.play_result, self.library_answer = [], (0, "", ""), []
        self.device_rows = [("d" * 40, "device", "Mac", "Computer · playing")]

    def signed_in(self):
        return True

    def library_rows(self, key):
        return self.library_answer if self.library_answer is not None else None

    def play(self, uri, context=""):
        self.done.append(("play", uri, context))
        return self.play_result

    def like(self, liked, uri=""):
        self.done.append(("like" if liked else "unlike", uri))
        return 0, "", ""

    def queue_add(self, uri):
        self.done.append(("queue", uri))
        return 0, "", ""

    def rename_playlist(self, playlist, name):
        self.done.append(("rename", playlist, name))
        return 0, "", ""

    can_choose_device = True

    def devices(self):
        return self.device_rows

    def transfer(self, device):
        self.done.append(("transfer", device))
        return 0, "", ""

    def new_playlist(self, name):
        return 0, "", ""

    def edit_playlist(self, action, track, playlist):
        self.done.append((action, track, playlist))
        return 0, "", ""

    def delete_playlist(self, playlist):
        self.done.append(("delete", playlist))
        return 0, "", ""


T2 = "spotify:track:def"
backend = Stand()
s = Spotify(api=True, backend=backend)
s.library, s.loaded_at = list(lib), dash.time.time()
s.current = {"uri": T2, "name": "Playing", "artist": "x", "liked": False}
saved_row = lib[4]  # a track the library holds
keys = lambda row, inside="": [k for k, _ in s.actions(row, inside)]
check("with the Web API, any track can be liked or unliked, by what the library holds",
      "like" in keys(("spotify:track:zzz", "track", "n", "w")) and "unlike" not in keys(("spotify:track:zzz", "track", "n", "w"))
      and "unlike" in keys(saved_row))
check("and queued", "queue" in keys(row) and "queue" in keys(None))
check("a playlist can be renamed", "rename" in keys(lib[0]) and "delete" in keys(lib[0]))
check("but a track cannot, and an album is not queued",
      "rename" not in keys(row) and "queue" not in keys(("spotify:album:a", "album", "n", "")))
check("the source says it likes by row", s.row_likes is True and Spotify(api=False, backend=backend).row_likes is False)
cli_source = Spotify(api=True)
cli_source.current = {"uri": T2, "name": "Playing", "artist": "x", "liked": False}
check("spotify_player's source does not offer these, and its likes stay with what plays",
      not {"queue", "rename"} & {k for k, _ in cli_source.actions(row, "")} and cli_source.row_likes is False
      and "like" not in {k for k, _ in cli_source.actions(row, "")})

s.act("queue", row, None)
s.act("like", row, None)
s.act("unlike", saved_row, None)
s.act("rename", lib[0], ("New name", "", "", ""))
check("each action reaches the backend with the row's own uri",
      backend.done == [("queue", T), ("like", T), ("unlike", T), ("rename", lib[0][0], "New name")])
check("a rename needs a name", s.act("rename", lib[0], None)[0] == 1)
check("the source without the API cannot queue", Spotify(api=False).act("queue", row, None)[0] == 1)

backend.done.clear()
played = []
dash.play_app = lambda uri, context="": (played.append((uri, context)), (0, "", ""))[1]
s.running = lambda: True
s.installed = lambda: True
s.play(T, PL_URI := "spotify:playlist:pppppppppppppppppppppp")
check("a track plays through the Web API, in its playlist, and the app is not asked",
      backend.done == [("play", T, PL_URI)] and not played)
backend.play_result = (1, "", "no active device")
s.play(T, PL_URI)
check("with no active device, the app plays it itself", played == [(T, PL_URI)])
played.clear()
cli_like = Spotify(api=True)
cli_like.running, cli_like.installed = (lambda: True), (lambda: True)
dash.play = lambda uri, context="": (1, "", "spotify_player failed")
check("spotify_player's own failure is not hidden by the app taking over",
      cli_like.play(T, "")[0] == 1 and not played)

backend.library_answer = None
backend.problem = "Spotify says too many requests: try again in 42s"
dash.write_private(dash.FRESH, {"at": 1.0, "kinds": {}})
s = Spotify(api=True, backend=backend)
s.rows("playlists")
check("the rate limit is told in Spotify's own words, once",
      "try again in 42s" in s.take_late() and s.take_late() == "")

backend.done.clear()
s = Spotify(api=True, backend=backend)
check("the devices come from the backend", s.devices() == backend.device_rows)
s.act("device", ("d" * 40, "device", "Mac", ""), None)
check("choosing one moves playback to its id", backend.done == [("transfer", "d" * 40)])
check("with no device chosen, nothing moves", s.act("device", None, None)[0] == 1 and len(backend.done) == 1)
backend.device_rows = None
backend.problem = "Spotify says too many requests: try again in 8s"
check("when Spotify did not answer, there is no list and the reason is kept",
      s.devices() == [] and "in 8s" in s.take_late())
check("without the Web API the source cannot choose a device",
      Spotify(api=True).devices() is None and Spotify(api=False, backend=backend).devices() is None
      and Spotify(api=True).act("device", ("d" * 40, "device", "Mac", ""), None)[0] == 1)

calls.clear()
s = Spotify(api=True, backend=backend)
s.running, s.installed = (lambda: True), (lambda: True)
dash.sp = lambda *a: (calls.append(("sp", *a)), (0, "", ""))[1]
s.control("repeat")
check("repeat with the Web API is the app's own, never spotify_player",
      calls == [("sp", "repeat")])

sys.exit(1 if failed else 0)
