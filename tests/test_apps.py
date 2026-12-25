"""Checks of the Music and browser sources with stand-in commands: nothing real is asked."""
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from mmm_cli import browser, core as dash, music
from mmm_cli.spotify import Spotify


def spotify_owns(item):
    return Spotify(api=False).owns(item)


failed = 0
scratch = tempfile.TemporaryDirectory()
dash.HISTORY = Path(scratch.name) / "history.json"
dash.FRESH = Path(scratch.name) / "library.json"
calls = []
reply = [(0, "", "")]
dash.run = lambda *c, **k: (calls.append(c), reply[0])[1]


def check(name, ok):
    global failed
    failed += not ok
    print(f"  {'✓' if ok else '✗'} {name}")


ID = "0123456789ABCDEF"

# ── Music ─────────────────────────────────────────────────────────────────
reply[0] = (0, "ok\n\n", "")
calls.clear()
done = music.osa("    return 1", "a b", '"; quit')
check("a script gets its values as arguments, after the script",
      calls[0][:2] == ("osascript", "-e") and calls[0][3:] == ("a b", '"; quit')
      and "quit" not in calls[0][2] and "return 1" in calls[0][2])
check("its answer loses the trailing newlines", done == (0, "ok", ""))
reply[0] = (1, "", "-1743 not allowed")
check("a refusal is explained, not shown raw", music.osa("x") == (1, "", music.FAILED))
reply[0] = (0, "not-running\n", "")
check("a Music that is not running is said so", music.osa("x") == (1, "", "Music is not running."))

check("rows are checked: the id, the field count and lower case",
      music.parse(f"{ID}\tOne\tA\n0123456789abcdef\tlow\tx\n{ID}\ttoo\tmany\tfields\n\n"
                  f"{ID[:-1]}\tshort\tx", "track") == [(f"music:track:{ID}", "track", "One", "A")])
check("a playlist id is a playlist row",
      music.parse(f"{ID}\tMix\t", "playlist") == [(f"music:playlist:{ID}", "playlist", "Mix", "")])


def fresh(installed=True, running=True):
    m = music.Music()
    m.installed, m.running = (lambda: installed), (lambda: running)
    return m


m = fresh(installed=False)
calls.clear()
check("a missing Music is not asked",
      m.state()[1] == "Music is not installed." and m.control("toggle")[0] == 1
      and m.play(f"music:track:{ID}")[0] == 1 and not calls)
m = fresh(running=False)
check("a closed Music is not started by a control or a state",
      "not running" in m.state()[1] and m.control("next")[0] == 1 and not calls)

m = fresh()
reply[0] = (0, "playing\nSo\x1bng\nBand\nAlbum\n65.4\n200.9\n40\ntrue\none", "")
s = m.state()[0]
check("state is read and cleaned",
      (s["playing"], s["name"], s["artist"], s["position"], s["length"], s["volume"],
       s["shuffle"], s["repeat"], s["uri"]) == (True, "So ng", "Band", 65, 200, 40, True, "track", ""))
reply[0] = (0, "paused\nS\nB\nA\n1\n2\n3\nfalse\nall", "")
s = m.state()[0]
check("paused, shuffle off, repeat all", (s["playing"], s["shuffle"], s["repeat"]) == (False, False, "all"))
reply[0] = (0, "paused\nS\nB\nA\n1\n2\n3\nfalse\noff", "")
check("repeat off is empty", m.state()[0]["repeat"] == "")
reply[0] = (0, "stopped", "")
check("a stopped player has no state", m.state() == (None, "Nothing is playing."))
reply[0] = (1, "", "")
check("a failed answer has no state", m.state()[0] is None)

reply[0] = (0, "", "")
calls.clear()
for command in ("toggle", "next", "prev", "shuffle", "repeat"):
    m.control(command)
bodies = [c[2] for c in calls]
check("each control runs its own script",
      len(bodies) == 5 and "playpause" in bodies[0] and "next track" in bodies[1]
      and "previous track" in bodies[2] and "shuffle enabled" in bodies[3]
      and "song repeat" in bodies[4])
calls.clear()
m.control("seek", "+5")
check("seek is relative and the number is an argument",
      calls[0][3:] == ("+5",) and "player position" in calls[0][2])
calls.clear()
m.control("vol", "-10")
check("volume likewise", calls[0][3:] == ("-10",) and "sound volume" in calls[0][2])
calls.clear()
check("a bad number or command runs nothing",
      m.control("seek", '5"; do shell script "x')[0] == 1 and m.control("seek")[0] == 1
      and m.control("vol", "5")[0] == 1 and m.control("eject")[0] == 1 and not calls)
m.set_value("seek", 61.7)
m.set_value("vol", "30")
check("a set value is a whole number argument, to the right property",
      calls[0][3:] == ("61",) and "player position" in calls[0][2]
      and calls[1][3:] == ("30",) and "sound volume" in calls[1][2])

reply[0] = (0, f"{ID}\tMix\t\nbad\tx\t", "")
check("the playlists are rows", m.rows("playlists") == [(f"music:playlist:{ID}", "playlist", "Mix", "")])
reply[0] = (1, "", "")
check("a failure is a message row, not a crash", m.rows("playlists")[0][0] == "" and m.search("x")[0][0] == "")
reply[0] = (0, f"{ID}\tSong\tBand", "")
calls.clear()
found = m.search('"; do shell script "x')
check("a search sends the words as an argument only",
      found == [(f"music:track:{ID}", "track", "Song", "Band")]
      and calls[0][3] == '"; do shell script "x' and "do shell script" not in calls[0][2])
calls.clear()
check("a made-up playlist id is not opened", m.contents("music:playlist:$(x)") == [] and not calls)
rows = m.contents(f"music:playlist:{ID}")
check("a playlist opens with a play-all row first, and its id alone is sent",
      rows[0] == (f"music:playlist:{ID}", "play", "▶  Play this playlist", "")
      and rows[1][1] == "track" and calls[0][3] == ID)

calls.clear()
check("a made-up id is not played", m.play("music:track:$(x)")[0] == 1 and not calls)
m.play(f"music:track:{ID}")
m.play(f"music:playlist:{ID}")
check("a track and a playlist are played from their own place",
      "library playlist 1" in calls[0][2] and calls[0][3] == ID
      and "user playlist" in calls[1][2] and "library playlist 1" not in calls[1][2])
m = fresh(running=False)
m.launch = lambda: (1, "", "could not start")
calls.clear()
check("if Music cannot be started, nothing is played", m.play(f"music:track:{ID}") == (1, "", "could not start")
      and not calls)
m.launch = lambda: (0, "", "")
m.play(f"music:track:{ID}")
check("a closed Music is started first, then plays", len(calls) == 1)

m = fresh()
check("a track can be played from the menu, a playlist row cannot",
      ("play", "Play") in m.actions((f"music:track:{ID}", "track", "n", ""), "")
      and ("play", "Play") not in m.actions((f"music:playlist:{ID}", "playlist", "n", ""), ""))
calls.clear()
m.act("play", (f"music:track:{ID}", "track", "n", ""), None)
m.act("toggle", None, None)
check("act plays a row, or else controls", len(calls) == 2 and "playpause" in calls[1][2])

# ── Music: favorites and playlists ────────────────────────────────────────
PL, PL2, TR = "0123456789ABCDE0", "0123456789ABCDE1", "FEDCBA9876543210"
track = (f"music:track:{TR}", "track", "Song", "Band")
playlist = (f"music:playlist:{PL}", "playlist", "Mix", "")

m = fresh()
reply[0] = (1, "", "script.scpt:1:2: execution error: Not authorized to send Apple events to Music. (-1743)")
check("a refusal of Automation says so", music.osa("x") == (1, "", music.FAILED))
reply[0] = (1, "", "")
check("so does an answer with no reason", music.osa("x") == (1, "", music.FAILED))
reply[0] = (1, "", "5:9: execution error: that playlist is made by rules, so its tracks cannot be changed (-2700)")
check("any other failure says what it was, not that Automation is off",
      music.osa("x") == (1, "", "that playlist is made by rules, so its tracks cannot be changed"))
reply[0] = (1, "", "execution error: Can\u0027t get track \x1b[2J. (-1728)")
check("and what it says is cleaned", "\x1b" not in music.osa("x")[2])

reply[0] = (0, f"playing\nS\nB\nA\n1\n2\n3\nfalse\noff\n{TR}\ntrue", "")
s = m.state()[0]
check("state has the playing track's id and whether it is a favorite",
      (s["uri"], s["liked"]) == (f"music:track:{TR}", True))
calls.clear()
m.state()
check("the id and the favorite flag are read inside a try, so they cannot stop the title",
      "try" in calls[-1][2].split("set t to current track")[1].split("return (player state")[0]
      and "set pid to persistent ID of t" in calls[-1][2])
reply[0] = (0, f"playing\nS\nB\nA\n1\n2\n3\nfalse\noff\n$(x)\nfalse", "")
s = m.state()[0]
check("a made-up id is not kept, and false is not a favorite", (s["uri"], s["liked"]) == ("", False))
reply[0] = (0, "playing\nS\nB\nA\n1\n2\n3\nfalse\noff", "")
check("an answer without them still works", m.state()[0]["uri"] == "")

reply[0] = (0, f"playing\nSong\nBand\nA\n1\n2\n3\nfalse\noff\n{TR}\nfalse", "")
m.state()
keys = lambda row=None, inside="": [k for k, _ in m.actions(row, inside)]
check("the playing track can be added to Favorites", "like" in keys() and "unlike" not in keys())
reply[0] = (0, f"playing\nSong\nBand\nA\n1\n2\n3\nfalse\noff\n{TR}\ntrue", "")
m.state()
check("or taken out", "unlike" in keys() and "like" not in keys())
other = (f"music:track:{PL}", "track", "Other", "x")
check("another row is not liked from here, as with Spotify, but can be added",
      "like" not in keys(other) and "unlike" not in keys(other) and "add" in keys(other))
check("remove is for a track in an opened playlist only",
      keys(track, f"music:playlist:{PL}").count(f"remove:music:playlist:{PL}") == 1
      and not [k for k in keys(track, "") if k.startswith("remove:")])
check("a playlist row offers none of it", not {"like", "unlike", "add"} & set(keys(playlist)))
reply[0] = (0, "stopped", "")
m.state()
check("with nothing playing and no row, there is nothing to add", "add" not in keys())

reply[0] = (0, f"playing\nSong\nBand\nA\n1\n2\n3\nfalse\noff\n{TR}\nfalse", "")
m.state()
reply[0] = (0, "", "")
calls.clear()
m.act("like", None, None)
check("liking sends the track and true, as arguments only",
      calls[0][3:] == (TR, "true") and "pLov" in calls[0][2] and "persistent ID is (item 1 of argv)" in calls[0][2])
calls.clear()
m.act("unlike", None, None)
check("unliking sends false", calls[0][3:] == (TR, "false"))
calls.clear()
m.act("add", other, (f"music:playlist:{PL}", "playlist", "Mix", ""))
check("adding sends the track and the playlist ids, and checks for rules",
      calls[0][3:] == (PL, PL) and "duplicate t to p" in calls[0][2] and "if smart of p or genius of p then error" in calls[0][2])
calls.clear()
m.act("add", None, (f"music:playlist:{PL2}", "playlist", "Two", ""))
check("with no row, the playing track is added", calls[0][3:] == (TR, PL2))
calls.clear()
m.act(f"remove:music:playlist:{PL2}", track, None)
check("removing sends the track and the playlist ids, from that playlist only",
      calls[0][3:] == (TR, PL2) and "delete (first track of p" in calls[0][2]
      and "library playlist" not in calls[0][2]
      and "if smart of p or genius of p then error" in calls[0][2])
calls.clear()
check("made-up ids reach nothing",
      m.act("add", ("music:track:$(x)", "track", "n", ""), (f"music:playlist:{PL}",))[0] == 1
      and m.act("add", other, ("music:playlist:$(x)",))[0] == 1
      and m.act("add", other, None)[0] == 1
      and m.act("remove:music:playlist:$(x)", track, None)[0] == 1
      and m.act("remove:music:track:" + PL, track, None)[0] == 1
      and m.act("add", playlist, (f"music:playlist:{PL}",))[0] == 1 and not calls)
m = fresh(running=False)
check("a closed Music is not asked", all(m.act(k, track, (f"music:playlist:{PL}",))[0] == 1
                                          for k in ("like", "add", f"remove:music:playlist:{PL}")) and not calls)
m = fresh()
check("with nothing playing, a like has nothing to like", m.act("like", None, None)[0] == 1 and not calls)

m = fresh()
check("before the playlists are read, none can be added to", m.playlists() == [])
reply[0] = (0, f"{PL}\tMix\t\n{PL2}\tRules\tsmart\n0123456789ABCDE2\tGroup\tfolder", "")
rows = m.rows("playlists")
check("smart playlists and folders are listed, with what they are",
      [(r[2], r[3]) for r in rows] == [("Mix", ""), ("Rules", "smart"), ("Group", "folder")])
check("but only the others are offered to add to", [r[2] for r in m.playlists()] == ["Mix"])
reply[0] = (1, "", "")
m.rows("playlists")
check("a failed read keeps the last list", [r[2] for r in m.playlists()] == ["Mix"])

reply[0] = (0, "", "")
calls.clear()
check("Music can make playlists", m.can_create())
m.create_playlist('"; do shell script "x\x1b')
check("a new playlist's name is an argument, and cleaned",
      "do shell script" not in calls[0][2] and calls[0][3].startswith('"; do shell script')
      and "\x1b" not in calls[0][3] and "make new user playlist" in calls[0][2])
calls.clear()
check("a blank name makes nothing", m.create_playlist(" \x07 ")[0] == 1 and not calls)
check("nor does a closed Music", fresh(running=False).create_playlist("x")[0] == 1 and not calls)

check("each source owns its own items and no one else's",
      music.Music().owns(f"music:track:{ID}") and not music.Music().owns("spotify:track:abc")
      and spotify_owns("spotify:track:abc") and not spotify_owns(f"music:track:{ID}")
      and not browser.Browser().owns("spotify:track:abc"))

# ── browser ───────────────────────────────────────────────────────────────
real_which = browser.shutil.which
browser.shutil.which = lambda name: "/bin/nowplaying-cli"
raw = lambda who: (0, f'{{\n  "ClientBundleIdentifier" : "{who}"\n}}', "")


def answer(who, get=(0, "1\nTitle\nArtist\n240.5\n12.9", "")):
    def run(*c, **k):
        calls.append(c)
        return raw(who) if c[1] == "get-raw" else get if c[1] == "get" else (0, "", "")
    dash.run = run


calls.clear()
answer("com.google.Chrome")
check("the current media source is read from its bundle id", browser.current_app() == "com.google.Chrome")
dash.run = lambda *c, **k: (0, "nothing useful", "")
check("no source gives an empty id", browser.current_app() == "")
check("numbers are read from the start of the text, never negative",
      browser.number("12.9") == 12 and browser.number("null") == 0 and browser.number("-3") == 0)

b = browser.Browser()
browser.shutil.which = lambda name: None
calls.clear()
check("without nowplaying-cli it says so and asks nothing",
      b.state() == (None, "nowplaying-cli is not installed.") and not calls)
browser.shutil.which = lambda name: "/bin/nowplaying-cli"
answer("com.spotify.client")
check("when another app is the source, there is no state",
      b.state()[0] is None and "No browser" in b.state()[1])
answer("com.google.Chrome")
s = b.state()[0]
check("a browser's state is read",
      (s["playing"], s["name"], s["artist"], s["position"], s["length"], s["volume"], s["shuffle"], s["repeat"])
      == (True, "Title", "Artist", 12, 240, None, None, None))
for rate, playing in (("0", False), ("0.0", False), ("null", False), ("", False), ("1.0", True)):
    answer("org.mozilla.firefox", (0, f"{rate}\nT\nA\n10\n5", ""))
    check(f"a rate of {rate!r} is {'playing' if playing else 'paused'}", b.state()[0]["playing"] is playing)
answer("com.google.Chrome", (0, "1\nnull\nnull\n10\n5", ""))
s = b.state()[0]
check("null names are empty", (s["name"], s["artist"]) == ("", ""))
answer("com.google.Chrome", (0, "1\nT\x1b[2J", ""))
check("a short answer is no state", b.state()[0] is None)
answer("com.google.Chrome", (1, "", "bad\x1b[2Jnews"))
check("an error is shown cleaned", b.state() == (None, "bad [2Jnews"))
answer("org.mozillafoo")
check("only the listed browsers count", b.state()[0] is None)

answer("com.google.Chrome")
b.state()  # position 12
calls.clear()
for command in ("toggle", "next", "prev"):
    b.control(command)
check("controls map to nowplaying-cli commands",
      [c[1] for c in calls if c[1] != "get-raw"] == ["togglePlayPause", "next", "previous"])
calls.clear()
b.control("seek", "+5")
b.control("seek", "-30")
check("seek is from the last position, and not below 0",
      [c[1:] for c in calls if c[1] == "seek"] == [("seek", "17"), ("seek", "0")])
calls.clear()
check("a bad seek, volume or command sends nothing",
      b.control("seek", "5;x")[0] == 1 and b.control("seek")[0] == 1
      and b.control("vol", "+5")[0] == 1 and b.control("shuffle")[0] == 1
      and not [c for c in calls if c[1] not in ("get-raw",)])
calls.clear()
b.set_value("seek", 99.9)
check("a set position is a whole number", ("nowplaying-cli", "seek", "99") in calls)
calls.clear()
check("volume cannot be set", b.set_value("vol", 5)[0] == 1
      and not [c for c in calls if c[1] == "seek"])
answer("com.spotify.client")
calls.clear()
check("keys never reach another app",
      all(f()[0] == 1 for f in (lambda: b.control("toggle"), lambda: b.control("seek", "+5"),
                                lambda: b.set_value("seek", 5)))
      and [c[1] for c in calls] == ["get-raw"] * 3)
check("the browser has no menu actions", b.actions(None, "") == [])
browser.shutil.which = real_which

sys.exit(1 if failed else 0)
