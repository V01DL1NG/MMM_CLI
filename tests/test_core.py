"""Checks of mmm's configuration and of its handling of outside text."""
import json
import os
import re
import shutil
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

conf_file = Path(scratch.name) / "web.toml"
conf_file.write_text('spotify = "web"\nspotify_client_id = "0123456789ABCDEF0123456789abcdef"\n')
problems = []
conf = config.read_config(conf_file, problems=problems)
check("spotify = web and a 32-letter app id are accepted", conf["spotify"] == "web" and not problems
      and conf["spotify_client_id"] == "0123456789ABCDEF0123456789abcdef")
conf_file.write_text('spotify = "web"\nspotify_client_id = "not an id; rm -rf"\n')
problems = []
conf = config.read_config(conf_file, problems=problems)
check("anything else as the app id is dropped, and said", conf["spotify_client_id"] == "" and len(problems) == 1)
check("without it, the id is empty", config.read_config(Path(scratch.name) / "none.toml")["spotify_client_id"] == "")

from mmm_cli import web as webapi
check("login without an app id says what to set", cli.login(config.read_config(Path(scratch.name) / "none.toml")) == 1)
webapi.login = lambda client_id, **k: (True, "")
check("login with one signs in", cli.login({**config.DEFAULTS, "spotify_client_id": "a" * 32}) == 0)
webapi.login = lambda client_id, **k: (False, "no answer")
check("and reports why not", cli.login({**config.DEFAULTS, "spotify_client_id": "a" * 32}) == 1)
import contextlib
import io
import time as _time
webapi.TOKEN = Path(scratch.name) / "web-token.json"
mmm_dir = Path(scratch.name) / "mmm-config"
mmm_dir.mkdir()
os.environ["MMM_CONFIG_DIR"] = str(mmm_dir)


def doctor_says(config_text):
    (mmm_dir / "config.toml").write_text(config_text)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.doctor()
    return code, out.getvalue()


code, text = doctor_says('spotify = "web"\n')
check("doctor says a web setup without an app id is missing it", code == 1 and "needs spotify_client_id" in text)
code, text = doctor_says('spotify = "web"\nspotify_client_id = "' + "a" * 32 + '"\n')
check("and one with an id but no sign-in is told to log in", code == 1 and "run: mmm login" in text)
dash.write_private(webapi.TOKEN, {"access_token": "t", "refresh_token": "r", "expires_at": _time.time() + 3600,
                                  "client_id": "a" * 32, "authorized_at": _time.time()})
code, text = doctor_says('spotify = "web"\nspotify_client_id = "' + "a" * 32 + '"\n')
check("signed in, it says how long the sign-in lasts, and no token is shown",
      "signed in, ends in 17" in text and "refresh_token" not in text and '"t"' not in text)
dash.write_private(webapi.TOKEN, {"access_token": "t", "refresh_token": "r", "expires_at": _time.time() + 3600,
                                  "client_id": "a" * 32, "authorized_at": _time.time() - 175 * 86400})
code, text = doctor_says('spotify = "web"\nspotify_client_id = "' + "a" * 32 + '"\n')
check("a sign-in that ends within two weeks is a problem to act on", code == 1 and "ends soon" in text)
os.environ.pop("MMM_CONFIG_DIR")
check("login and logout are known to tab completion", {"login", "logout"} <= {n for n, _ in cli.TOP})

import subprocess
sp_help = subprocess.run(["bash", str(Path(cli.__file__).parent / "sh/sp.sh"), "help"],
                         capture_output=True, text=True).stdout
listed = set()
for line in sp_help.splitlines():
    if line.startswith("  ") and line[2:3].isalpha():
        names = re.split(r"\s{2,}", line.strip())[0].split()  # "pause | toggle", "seek <time>"
        listed |= {w for w in names if w[0].isalpha()}
check("the completions know each command sp.sh lists, and no other",
      listed == {n for n, _ in cli.SP_COMMANDS} and len(listed) > 10)
check("the shell is named, or it is an error",
      subprocess.run([sys.executable, "-m", "mmm_cli", "completions"], capture_output=True,
                     env={**os.environ, "PYTHONPATH": str(Path(cli.__file__).parent.parent)}
                     ).returncode == 2)


def complete(*words):
    """What bash would offer after these words, using the real script."""
    script = cli.completions("bash")
    run = subprocess.run(["bash", "-c", script + f'COMP_WORDS=({" ".join(words)}); '
                          f'COMP_CWORD={len(words) - 1}; _mmm; printf "%s\\n" "${{COMPREPLY[@]}}"'],
                         capture_output=True, text=True)
    return run.stdout.split()


check("bash completes the commands",
      set(complete("mmm", "")) == {n for n, _ in cli.TOP} | {"--version", "--help"}
      and {"doctor", "sp", "now", "completions"} <= set(complete("mmm", "")))
check("and narrows by what is typed", complete("mmm", "do") == ["doctor"])
check("sp has its commands", set(complete("mmm", "sp", "")) == {n for n, _ in cli.SP_COMMANDS})
check("only shuffle and repeat take on and off",
      complete("mmm", "sp", "shuffle", "") == ["on", "off"]
      and complete("mmm", "sp", "repeat", "o") == ["on", "off"]
      and complete("mmm", "sp", "next", "") == [])
check("completions offers the shells", complete("mmm", "completions", "") == ["bash", "zsh"])
check("the zsh script is valid zsh", subprocess.run(
    ["zsh", "-n"], input=cli.completions("zsh"), text=True).returncode == 0
    if shutil.which("zsh") else True)

class Stand:
    def __init__(self, label, state):
        self.label, self.given = label, state

    def state(self):
        if isinstance(self.given, Exception):
            raise self.given
        return self.given, "why not"


def song(**more):
    return {"playing": True, "name": "Song", "artist": "Band", "album": "Rec", "position": 72,
            "length": 209, **more}


check("nothing plays: no line", cli.now_line([Stand("A", None), Stand("B", None)]) == "")
check("the default line", cli.now_line([Stand("A", song())]) == "▶ Song · Band")
check("a paused track shows the pause icon",
      cli.now_line([Stand("A", song(playing=False))]) == "❚❚ Song · Band")
check("a source that plays beats one that is paused, and the first that plays wins",
      cli.now_line([Stand("A", song(playing=False)), Stand("B", song(name="Two")),
                    Stand("C", song(name="Three"))], "{source} {name}") == "B Two")
check("with only paused ones, the first is shown",
      cli.now_line([Stand("A", song(playing=False, name="One")),
                    Stand("B", song(playing=False, name="Two"))], "{name}") == "One")
check("a source that fails is skipped",
      cli.now_line([Stand("A", RuntimeError("boom")), Stand("B", song())], "{name}") == "Song")
check("every field can be used",
      cli.now_line([Stand("Music", song())],
                   "{status} {source} {name} {artist} {album} {position}/{length}")
      == "playing Music Song Band Rec 1:12/3:29")
check("a word that is not a field stays as typed, braces too",
      cli.now_line([Stand("A", song())], "{name} {nope} {0} {}") == "Song {nope} {0} {}")
check("a long line is cut with an ellipsis, a short one is not",
      cli.now_line([Stand("A", song(name="x" * 50))], "{name}", 10) == "x" * 9 + "…"
      and cli.now_line([Stand("A", song())], "{name}", 10) == "Song")
check("names from outside cannot send codes to the terminal",
      "\x1b" not in cli.now_line([Stand("A", song(name="a\x1b[2Jb"))], "{name}"))

from mmm_cli import __version__
check("the changelog names this version",
      f"## [{__version__}]" in (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text())

sys.exit(1 if failed else 0)
