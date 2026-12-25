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

sys.exit(1 if failed else 0)
