"""Checks of mmm's configuration and of its handling of outside text."""
import json
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from mmm_cli import config, core as dash

failed = 0
scratch = tempfile.TemporaryDirectory()
dash.HISTORY = Path(scratch.name) / "history.json"
dash.FRESH = Path(scratch.name) / "library.json"


def check(name, ok):
    global failed
    failed += not ok
    print(f"  {'✓' if ok else '✗'} {name}")


check("a bad id from Spotify is not playable",
      dash.track_row({"id": "a;rm", "name": "x"}) is None)
state = dash.parse_state("playing\nSong\nBand\nRec\n65,4\n200000\n40\ntrue\nfalse\nspotify:track:abc")
check("state is read", (state["position"], state["length"], state["shuffle"], state["uri"])
      == (65, 200, True, "spotify:track:abc"))
check("stopped gives no state", dash.parse_state("stopped\n") is None)
with tempfile.TemporaryDirectory() as folder:
    dash.HISTORY = Path(folder) / "sub/history.json"
    dash.save_history([("spotify:track:a", "track", "n", "w")])
    check("history is for you alone", dash.HISTORY.stat().st_mode & 0o777 == 0o600)
    dash.HISTORY.write_text(json.dumps([["$(id)", "track", "n", "w"]]))
    check("a tampered history entry is ignored", dash.load_history() == [])
    dash.CACHE = Path(folder)
    check("without a sign-in nothing is asked of Spotify",
          "sign in first" in dash.remote_rows("queue")[0][2])
dash.signed_in = lambda: True
dash.run = lambda *c, **k: (0, '[{"id":"p1","name":"Mi\\u001bne","owner":["me","x"]},{"id":"$(x)"}]', "")
check("the library comes fresh from Spotify",
      dash.library_rows("user-playlists") == [("spotify:playlist:p1", "playlist", "Mi ne", "me")])
dash.run = lambda *c, **k: (1, "", "rate limited")
check("when that fails, the cached library is kept",
      dash.library_rows("user-playlists") is None)
calls = []
dash.front_app = lambda: ""
dash.run = lambda *c, **k: (calls.append(c), (0, "", ""))[1]
dash.sp = lambda *a: (calls.append(("sp", *a)), (0, "", ""))[1]
dash.signed_in = lambda: True
dash.time.sleep = lambda _: None
old = {"playing": True, "uri": "spotify:track:old", "position": 30}
states = [old, {**old, "uri": "spotify:track:abc", "position": 0}]
dash.now_state = lambda: states.pop(0) if len(states) > 1 else states[0]
dash.play("spotify:track:abc")
check("playing goes through spotify_player, not the app",
      len(calls) == 1 and calls[0][-5:] == ("playback", "start", "track", "--id", "abc"))
calls.clear()
states[:] = [old]
dash.play("spotify:track:abc")
check("when nothing starts, the app plays it", calls[-1] == ("sp", "play", "spotify:track:abc"))
calls.clear()
dash.play("spotify:track:abc")
check("after that, the app is asked right away", calls == [("sp", "play", "spotify:track:abc")])
calls.clear()
dash.like(True)
dash.like(False)
likes = [c[-1] for c in calls]
calls.clear()
dash.play("spotify:track:abc", "spotify:playlist:def")
check("a track in a playlist is played inside it",
      [c[-2:] for c in calls if c[0] == "osascript"] == [("spotify:track:abc", "spotify:playlist:def")]
      and not any("spotify_player" in c for c in calls))
calls[:] = [(x,) for x in likes]
check("like and unlike", [c[-1] for c in calls] == ["like", "--unlike"])
song = {"uri": "spotify:track:abc", "name": "Song", "artist": "Band"}
check("a liked track is recognised, also under another URI",
      dash.is_liked(song, [("spotify:track:abc", "track", "x", "y")])
      and dash.is_liked(song, [("spotify:track:zzz", "track", "Song", "Band, Other")])
      and not dash.is_liked(song, [("spotify:album:q", "album", "Song", "Band")]))
calls.clear()
dash.edit_playlist("add", "spotify:track:abc", "spotify:playlist:def")
check("a track is added by its ids",
      calls[-1][-6:] == ("playlist", "edit", "--track-id", "abc", "add", "def"))
calls.clear()
dash.new_playlist("-p mix\x1b")
check("a playlist name is never read as an option", calls[-1][-3:] == ("new", "--", "-p mix"))
check("only a track and a playlist are edited",
      dash.edit_playlist("delete", "spotify:album:abc", "spotify:playlist:def")[0] == 1)
mine = [("spotify:playlist:a", "playlist", "A", "me"), ("spotify:playlist:b", "playlist", "B", "me"),
        ("spotify:playlist:c", "playlist", "C", "other")]
check("only your own playlists are offered", dash.own_playlists(mine) == mine[:2])



import json

cache = Path(scratch.name) / "spotify"
cache.mkdir()
dash.CACHE = cache
(cache / "SavedTracks_cache.json").write_text(json.dumps(
    {"k": {"id": "t1", "name": "So\x1bng", "artists": [{"name": "A"}, {"name": "B"}]},
     "x": {"id": "$(id)", "name": "bad"}, "y": "not an item"}))
(cache / "Playlists_cache.json").write_text(json.dumps(
    [{"Folder": {}}, {"Playlist": {"id": "p1", "name": "Mix", "owner": ["me", "id"]}}]))
(cache / "SavedAlbums_cache.json").write_text("not json")
check("the cached library is read, cleaned and checked, without jq",
      dash.cached_library() == [("spotify:track:t1", "track", "So ng", "A, B"),
                                ("spotify:playlist:p1", "playlist", "Mix", "me")])
dash.shutil.which = lambda name: None
check("without spotify_player the search says what to install",
      "brew install spotify_player" in dash.search_rows("x")[0][2])
dash.shutil.which = lambda name: "/x"
dash.signed_in = lambda: True
asked = []
dash.run = lambda *c, **k: (asked.append(c), (0, json.dumps(
    {"tracks": [{"id": "t2", "name": "N", "artists": []}],
     "episodes": [{"id": "e1", "name": "E", "show": {"name": "S"}}]}), ""))[1]
check("a search is read, and the query is never an option",
      [r[0] for r in dash.search_rows("-x")] == ["spotify:track:t2", "spotify:episode:e1"]
      and asked[0][-2:] == ("--", "-x"))
dash.run = lambda *c, **k: (0, "[]", "")
check("an odd answer is a message", dash.search_rows("x")[0][0] == "")

base, local = Path(scratch.name) / "config.toml", Path(scratch.name) / "local.toml"
check("without files the defaults are careful",
      config.read_config(base, local) == config.DEFAULTS and config.DEFAULTS["browser"] == "off")
base.write_text('[sources]\nspotify = "api"  # mine\nbrowser = "nowplaying"\n')
local.write_text('browser = "off"\n')
check("this machine's file wins",
      [config.read_config(base, local)[k] for k in ("spotify", "browser")] == ["api", "off"])
problems = []
base.write_text('radio = "on"\nmusic = "$(x)"\n')
local.write_text("")
check("what is not understood is reported, and a bad value means off",
      config.read_config(base, local, problems=problems)["music"] == "off" and len(problems) == 2)

from mmm_cli import cli
check("a library age is told in the largest whole unit",
      [cli.ago(s) for s in (5, 59, 60, 3599, 3600, 7300, 86400, 200000)]
      == ["just now", "just now", "1 minute ago", "59 minutes ago", "1 hour ago",
          "2 hours ago", "1 day ago", "2 days ago"])

from mmm_cli import __version__
check("the changelog names this version",
      f"## [{__version__}]" in (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text())

sys.exit(1 if failed else 0)
