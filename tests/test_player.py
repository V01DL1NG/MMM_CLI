"""Checks of the player with stand-in commands: nothing real is asked. Needs Textual."""
import asyncio
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from mmm_cli import app, base as common, browser, config, core as dash, music
from mmm_cli.base import Source

failed = 0
scratch = tempfile.TemporaryDirectory()
dash.HISTORY = Path(scratch.name) / "history.json"
dash.FRESH = Path(scratch.name) / "library.json"
app.SESSION = Path(scratch.name) / "session.json"
calls = []
dash.run = lambda *c, **k: (calls.append(c), (1, "", "stand-in"))[1]


def check(name, ok):
    global failed
    failed += not ok
    print(f"  {'✓' if ok else '✗'} {name}")


conf = Path(scratch.name) / "player.conf"
check("without a file the browser is off",
      [s.name for s in app.sources(config.read_config(conf))] == ["spotify", "music"])
conf.write_text('spotify = "off"\nmusic = "whatever"\nbrowser = "nowplaying"\n')
check("off and unknown values make no source",
      [s.name for s in app.sources(config.read_config(conf))] == ["browser"])

plain = app.Spotify(api=False)
plain.rows("recent"), plain.search("x"), plain.contents("spotify:album:a")
plain.act("like", ("spotify:track:a", "track", "n", "w"), None)
check("Spotify without the API never runs spotify_player or a search",
      not any("spotify_player" in str(c) or "sp-find" in str(c) for c in calls))

calls.clear()
browser.current_app = lambda: "com.spotify.client"
check("browser keys never reach another app",
      browser.Browser().control("toggle")[0] == 1 and not calls)

calls.clear()
music.Music().search('"; do shell script "x')
check("Music gets outside text as an argument only",
      'do shell script' not in calls[0][2] and calls[0][3] == '"; do shell script "x')
check("a made-up Music id is not played", music.Music().play("music:track:$(x)")[0] == 1)
check("Music rows are checked and cleaned",
      music.parse("0123456789ABCDEF\tNa\x1bme\tWho\nbad\tx\ty", "track")
      == [("music:track:0123456789ABCDEF", "track", "Na me", "Who")])


class Fake(Source):
    def __init__(self, name):
        self.name = self.label = name
        self.tabs = (("one", "One"), ("two", "Two"))
        self.done = []
        self.now = {"playing": True, "name": "Song", "artist": "Band", "album": "", "position": 10,
                    "length": 200, "volume": 50, "shuffle": False, "repeat": "", "liked": False,
                    "uri": "x:1"}

    def state(self):
        return dict(self.now), ""

    def set_value(self, kind, value):
        self.done.append((kind, value))
        return 0, "", ""

    def control(self, command, value=None):
        self.done.append((command, value))
        return 0, "", ""

    def rows(self, tab):
        return [(f"{self.name}:{tab}", "track", f"{self.name} {tab}", "")]

    def search(self, query):
        return [(f"{self.name}:found", "track", query, "")]

    def play(self, item, inside=""):
        self.done.append(("play", item))
        return 0, "", ""

    def act(self, key, row, extra):
        return self.play(row[0], extra or "")


async def resume():
    def make():
        a, b = Fake("A"), Fake("B")
        a.rows = lambda tab: [(f"spotify:track:{tab}{n}", "track", n, "") for n in "xy"]
        b.rows = a.rows
        return app.Player([a, b])

    app.SESSION.unlink(missing_ok=True)
    first = make()
    async with first.run_test(size=(100, 32)) as pilot:
        await pilot.pause(0.4)
        for key in ("o", "2", "down", "3", "down"):
            await pilot.press(key)
            await pilot.pause(0.4)
        await pilot.press("q")
    dash.closing.clear()  # q is for good in a real run; the tests go on
    again = make()
    async with again.run_test(size=(100, 32)) as pilot:
        await pilot.pause(0.6)
        check("it reopens the same source, section and row",
              again.source.name == "B" and again.at.section == 1
              and again.highlighted()[0] == "spotify:track:twoy")
    check("the saved place is for you alone", app.SESSION.stat().st_mode & 0o777 == 0o600)
    app.SESSION.write_text('{"source": "A", "views": {"A": {"section": "one", "query": "", "row": "",'
                           ' "inside": [["$(x)", "bad"]]}}}')
    check("a tampered place is not opened", app.read_session()["views"]["A"]["inside"] == [])
    app.SESSION.unlink()


asyncio.run(resume())


async def opening():
    def make(first_plays, second_plays):
        app.SESSION.unlink(missing_ok=True)
        a, b = Fake("A"), Fake("B")
        for source, plays in ((a, first_plays), (b, second_plays)):
            if plays is None:
                source.state = lambda: (None, "closed")
            else:
                source.now["playing"] = plays
        return app.Player([a, b])

    for plays, wanted, name in (((False, True), "B", "it opens on the source that plays"),
                                ((True, True), "A", "the last one is kept when it plays too"),
                                ((False, False), "A", "and when both are paused"),
                                ((None, False), "B", "a paused track beats a closed app")):
        player = make(*plays)
        async with player.run_test(size=(100, 32)) as pilot:
            await pilot.pause(0.6)
            check(name, player.source.name == wanted)


asyncio.run(opening())


async def interface():
    app.SESSION.unlink(missing_ok=True)
    a, b = Fake("A"), Fake("B")
    player = app.Player([a, b])
    async with player.run_test(size=(100, 32)) as pilot:
        async def press(*keys):
            await pilot.press(*keys)
            await pilot.pause(0.4)

        def shown():
            return [r[0] for r in player.query_one("#rows").rows]

        await pilot.pause(0.4)
        await press("space", "n", "s", "r")
        check("keys control the source on screen",
              [c for c, _ in a.done] == ["toggle", "next", "shuffle", "repeat"] and not b.done)
        await press("2", "down")
        check("2 goes to the sections, arrows change them", shown() == ["A:two"])
        await press("tab")
        check("Tab leaves the focus where it is", player.focused.id == "sections")
        await press("3")
        check("3 goes to the list", player.focused.id == "rows")
        a.done.clear()
        await press("slash", "n", "s", "enter")
        check("in the search box, letters are typed", shown() == ["A:found"] and not a.done)
        await press("enter")
        check("Enter plays", a.done == [("play", "A:found")])
        a.done.clear()
        await press("question_mark")
        opened = isinstance(player.screen, app.Keys)
        await press("space", "n")
        check("? shows the keys, and nothing is sent from under them",
              opened and isinstance(player.screen, app.Keys) and not a.done)
        await press("escape")
        check("Esc closes them", not isinstance(player.screen, app.Keys))
        await press("1")
        for _ in range(10):
            await pilot.press("right")
        await press("up")
        seeks = [v for c, v in a.done if c == "seek"]
        check("held arrows seek from what is shown, newest value last",
              seeks and seeks[-1] == 30 and ("vol", 52) in a.done and player.shown_state()["position"] == 30)
        a.done.clear()
        await press("o")
        check("the other source has its own section and search",
              shown() == ["B:one"] and player.at.query == "" and not b.done)
        await press("a", "enter")
        check("an action goes to its source", b.done == [("play", "B:one")])
        b.done.clear()
        player.at.state = {**b.now, "uri": "B:x"}
        player.at.queue = [("B:x", "track", "x", ""), ("B:y", "track", "y", "")]
        await press("n")
        check("n goes on through the list a lone track came from", b.done == [("play", "B:y")])


asyncio.run(interface())


async def filtering():
    app.SESSION.unlink(missing_ok=True)
    source = Fake("F")
    names = [("Blue Monday", "New Order"), ("Blue Jeans", "Lana"), ("Atmosphere", "Joy Division")]
    source.rows = lambda tab: [(f"spotify:track:{n}", "track", a, b) for n, (a, b) in enumerate(names)]
    source.act = lambda key, row, extra: (source.done.append((key, row[0])), (0, "", ""))[1]
    player = app.Player([source])
    async with player.run_test(size=(100, 32)) as pilot:
        async def press(*keys):
            await pilot.press(*keys)
            await pilot.pause(0.4)

        def shown():
            return [r[2] for r in player.query_one("#rows").rows]

        await pilot.pause(0.4)
        await press("f", "b", "l", "u", "e", "enter")
        check("f narrows the list to the rows that match", shown() == ["Blue Monday", "Blue Jeans"])
        check("the filter is named in the title",
              "filter: blue" in player.query_one("#rows").border_title)
        await press("f", "space", "l", "a", "n", "a", "enter")
        check("every word must match, in the name or the artist", shown() == ["Blue Jeans"])
        await press("enter")
        check("Enter plays the row that is shown", source.done == [("play", "spotify:track:1")])
        await press("f", "ctrl+u", "z", "z", "enter")
        check("with no match, the list says so and nothing is playable",
              "nothing matches" in shown()[0] and player.highlighted() is None)
        await press("f", "escape")
        check("Esc in the box keeps the filter", player.at.filter == "zz")
        await press("escape")
        check("Esc on the list clears the filter first",
              shown() == [a for a, _ in names] and player.at.filter == "")
        await press("f", "b", "l", "u", "e", "enter", "2", "down", "up")
        check("changing the section clears the filter", player.at.filter == ""
              and len(shown()) == 3)


asyncio.run(filtering())


async def late_news():
    app.SESSION.unlink(missing_ok=True)
    source = Fake("L")

    def rows(tab):
        source.late = "it came up late"
        return [("spotify:track:a", "track", "A", "")]

    source.rows = rows
    source.take_late = lambda: (lambda said: (setattr(source, "late", ""), said)[1])(source.late)
    source.late = ""
    player = app.Player([source])
    async with player.run_test(size=(100, 32)) as pilot:
        await pilot.pause(0.6)
        told = [n.message for n in player._notifications]
        check("something that came up while loading is shown once", told == ["it came up late"])


asyncio.run(late_news())


class Owning(Fake):
    """A source whose items are named after it, as Spotify's and Music's are."""

    def owns(self, item):
        return item.startswith(f"{self.name}:")

    def search(self, query):
        return [(f"{self.name}:t1", "track", f"{query} one", "Band"),
                (f"{self.name}:alb", "album", f"{query} album", ""),
                (f"{self.name}:t2", "track", f"{query} two", "")]

    def actions(self, row, inside):
        return [("like", f"Like in {self.name}")] if row else []


async def everywhere():
    app.SESSION.unlink(missing_ok=True)
    a, b = Owning("A"), Owning("B")
    player = app.Player([a, b])
    async with player.run_test(size=(100, 32)) as pilot:
        async def press(*keys):
            await pilot.press(*keys)
            await pilot.pause(0.5)

        def shown():
            return [(r[0], r[2], r[3]) for r in player.query_one("#rows").rows]

        await pilot.pause(0.4)
        await press("S", "x", "enter")
        rows = shown()
        check("S searches every source, and each row names its source",
              [r[0] for r in rows] == ["A:t1", "A:alb", "A:t2", "B:t1", "B:alb", "B:t2"]
              and rows[0][2] == "Band · A" and rows[1][2] == "A" and rows[3][2] == "Band · B")
        check("the list is titled for it", "all sources" in player.query_one("#rows").border_title)
        await press("down", "down", "down", "down", "up")  # B's first track is row 3
        player.query_one("#rows").highlighted = 3
        await pilot.pause(0.2)
        await press("enter")
        check("Enter plays a result in the source it belongs to, not the one on screen",
              b.done == [("play", "B:t1")] and not [d for d in a.done if d[0] == "play"])
        check("and goes to that source", player.source.name == "B")
        await press("o")
        check("the results are where they were left", player.source.name == "A" and player.at.query == "x"
              and player.at.everywhere)
        player.query_one("#rows").highlighted = 4
        await pilot.pause(0.2)
        await press("enter")
        check("a result that must be opened elsewhere says so, and opens nothing",
              player.at.inside == [] and player.source.name == "A")
        player.query_one("#rows").highlighted = 5
        await pilot.pause(0.2)
        await press("a")
        menu = [c[2] for c in player.screen.choices] if isinstance(player.screen, app.Menu) else []
        check("the menu of a result is its own source's", any("Like in B" in m for m in menu))
        await press("escape")
        await press("escape")
        check("Esc leaves the results", player.at.query == "" and not player.at.everywhere
              and shown() == [("A:one", "A one", "")])
        await press("slash", "y", "enter")
        check("an ordinary search is of this source only",
              [r[0] for r in shown()] == ["A:t1", "A:alb", "A:t2"] and not player.at.everywhere)
        await press("S", "escape")
        check("Esc in the box cancels", player.at.query == "y")
        a.search = lambda query: (_ for _ in ()).throw(RuntimeError("boom"))
        await press("S", "z", "enter")
        names = [r[2] for r in player.query_one("#rows").rows]
        check("a source that fails is named, and the others still answer",
              "A: boom" in names and "z one" in names)

    solo = Owning("A")
    player = app.Player([solo])
    async with player.run_test(size=(100, 32)) as pilot:
        await pilot.pause(0.4)
        await pilot.press("S")
        await pilot.pause(0.3)
        check("with one source, S is the ordinary search", player.focused.id == "search"
              and not player.at.everywhere)


asyncio.run(everywhere())


class Webish(Fake):
    """A source with what the Web API adds: queueing, likes by row, and renaming."""

    row_likes = True

    def __init__(self, name):
        super().__init__(name)
        self.tabs = (("playlists", "Playlists"), ("liked", "Liked"))

    def rows(self, tab):
        if tab == "playlists":
            return [("spotify:playlist:" + "p" * 22, "playlist", "Old name", "me")]
        return [("spotify:track:" + "a" * 22, "track", "Song", "Band")]

    def actions(self, row, inside):
        if row and row[1] == "track":
            return [("like", "Add to Liked"), ("queue", "Add to queue")]
        if row and row[1] == "playlist":
            return [("rename", "Rename…")]
        return [("like", "Add to Liked")]

    def act(self, key, row, extra):
        self.done.append((key, row and row[0], extra and extra[0]))
        return 0, "", ""

    shown_devices = [("d" * 40, "device", "Mac", "Computer · playing"), ("e" * 40, "device", "Phone", "Smartphone")]

    def devices(self):
        return self.shown_devices


async def web_keys():
    app.SESSION.unlink(missing_ok=True)
    source = Webish("W")
    player = app.Player([source])
    async with player.run_test(size=(100, 32)) as pilot:
        async def press(*keys):
            await pilot.press(*keys)
            await pilot.pause(0.5)

        await pilot.pause(0.4)
        await press("2", "down")           # the Liked section
        await press("3")
        await press("Q")
        check("Q adds the highlighted track to the queue", source.done == [("queue", "spotify:track:" + "a" * 22, None)])
        source.done.clear()
        await press("l")
        check("l likes the highlighted track, when the source can", source.done == [("like", "spotify:track:" + "a" * 22, None)])
        source.done.clear()
        await press("1", "Q")
        check("Q from elsewhere queues what plays, or says it cannot", all(d[0] == "queue" for d in source.done))
        source.done.clear()
        await press("2", "up")             # the Playlists section
        await press("3", "a")
        check("a playlist's menu offers Rename", isinstance(player.screen, app.Menu)
              and any("Rename" in c[2] for c in player.screen.choices))
        await press("enter")
        check("choosing it asks for the name, with the old one filled in",
              isinstance(player.screen, app.Ask) and player.screen.query_one("Input").value == "Old name")
        await press("ctrl+u", "N", "e", "w", "enter")
        check("and the new name reaches the source", source.done == [("rename", "spotify:playlist:" + "p" * 22, "New")])
        source.done.clear()
        await press("a", "enter", "escape")
        check("Esc in the name box renames nothing", source.done == [])

        source.done.clear()
        await press("d")
        check("d lists the devices", isinstance(player.screen, app.Menu) and player.screen.choices == source.shown_devices)
        await press("down", "enter")
        check("choosing one moves playback there", source.done == [("device", "e" * 40, None)])
        source.done.clear()
        await press("d", "escape")
        check("Esc chooses nothing", source.done == [])
        source.shown_devices = []
        await press("d")
        check("with no device, it says to open Spotify on one", not isinstance(player.screen, app.Menu)
              and any("no device" in n.message for n in player._notifications))

    plain = Fake("E")
    player = app.Player([plain])
    async with player.run_test(size=(100, 32)) as pilot:
        await pilot.pause(0.4)
        await pilot.press("d")
        await pilot.pause(0.4)
        check("without a source that can, d only says so",
              any("choosing a device" in n.message for n in player._notifications))
        await pilot.press("Q")
        await pilot.pause(0.4)
        check("without a source that can, Q only says so", plain.done == []
              and any("queue" in n.message for n in player._notifications))


asyncio.run(web_keys())


class Editable(Fake):
    def can_create(self):
        return True

    def create_playlist(self, name):
        self.done.append(("create", name))
        return 0, "", ""

    def rows(self, tab):
        return [("p:1", "track", "One", "")]

    def actions(self, row, inside):
        out = [("like", "Like"), ("add", "Add")]
        return out + ([("remove:" + inside, "Remove")] if row and inside else [])

    def playlists(self):
        return [("p:list", "playlist", "Mine", "")]

    def act(self, key, row, extra):
        self.done.append((key, row and row[0], extra and extra[0]))
        return 0, "", ""


async def editing():
    app.SETTLE = 0.5
    app.SESSION.unlink(missing_ok=True)
    source = Editable("E")
    source.tabs = (("playlists", "Playlists"),)
    player = app.Player([source])
    async with player.run_test(size=(100, 32)) as pilot:
        async def press(*keys):
            await pilot.press(*keys)
            await pilot.pause(0.4)

        await pilot.pause(0.4)
        await press("l")
        check("l likes what plays", source.done == [("like", None, None)])
        source.done.clear()
        await press("p", "enter")
        check("p adds the highlighted track", source.done == [("add", "p:1", "p:list")])
        source.done.clear()
        await press("c", "m", "i", "x", "enter")
        check("c makes a playlist", source.done == [("create", "mix")] and player.at.query == "")
        source.done.clear()
        source.contents = lambda item: [("p:1", "track", "One", "")]
        player.at.inside.append(("spotify:playlist:a", "A"))
        await press("x", "enter")
        check("x, then Enter, removes nothing", source.done == [])
        # the list is fetched again SETTLE seconds after a removal. Long here, so a slow
        # runner cannot bring the row back before it is checked; then wait for it.
        app.SETTLE = 3
        await press("x", "down", "enter")
        check("x removes after a yes", source.done == [("remove:spotify:playlist:a", "p:1", None)])
        check("the row leaves the screen at once",
              "p:1" not in [r[0] for r in player.query_one("#rows").rows])
        for _ in range(60):
            if [r[0] for r in player.query_one("#rows").rows] == ["p:1"]:
                break
            await pilot.pause(0.1)
        check("and the list is fetched again", [r[0] for r in player.query_one("#rows").rows] == ["p:1"])
        app.SETTLE = 0.5
        player.at.inside.clear()
        source.rows = lambda tab: [("spotify:playlist:z", "playlist", "Old", "me")]
        source.actions = lambda row, inside: [("delete", "Remove")] if row else []
        player.load()
        await pilot.pause(0.4)
        source.done.clear()
        await press("x", "enter")
        check("x on a playlist, then Enter, keeps it", source.done == [])
        source.act = lambda key, row, extra: (source.done.append((key, row[0])), (1, "", "no"))[1]
        await press("x", "down", "enter")
        check("a yes deletes it, and a refusal brings the row back",
              source.done == [("delete", "spotify:playlist:z")]
              and [r[0] for r in player.query_one("#rows").rows] == ["spotify:playlist:z"])


asyncio.run(editing())


def no_list():
    """A timer can fire before the player is drawn, or while it is taken down."""
    from textual.app import ScreenStackError
    from textual.css.query import NoMatches
    source = Editable("E")
    source.tabs = (("playlists", "Playlists"),)
    for error in (NoMatches("no list"), ScreenStackError("no screen")):
        player = app.Player([source])

        def missing(*args, **kwargs):
            raise error
        player.query_one = missing
        try:
            player.poll()
            ok = True
        except Exception as raised:
            print("   ", type(raised).__name__, raised)
            ok = False
        check(f"a timer firing with {type(error).__name__} does not crash the player", ok)


no_list()

# an app that is missing, closed or running
import os

apps = Path(scratch.name) / "apps"
os.environ["PLAYER_APPS"] = str(apps)
up = [False]


def stand_in(*command, **k):
    calls.append(command)
    if command[0] == "pgrep":
        return (0 if up[0] else 1), "", ""
    if command[0] == "open":
        up[0] = True
    return 0, "", ""


dash.run = stand_in
dash.sp = lambda *a: (calls.append(("sp", *a)), (0, "", ""))[1]
dash.front_app = lambda: ""
common.time.sleep = lambda _: None
spotify = app.Spotify(api=True)
spotify.guard_for = 0
calls.clear()
check("a missing app is said to be missing, and nothing is asked of it",
      spotify.state()[1] == "Spotify is not installed." and spotify.control("toggle")[0] == 1
      and spotify.play("spotify:track:a")[0] == 1 and not calls)
program = apps / "Spotify.app/Contents/MacOS/Spotify"
program.parent.mkdir(parents=True)
program.write_text("")
check("a program that cannot be run counts as missing", not spotify.installed())
program.chmod(0o755)
calls.clear()
check("a closed app is not started by a control",
      "not running" in spotify.state()[1] and spotify.control("next")[0] == 1
      and not any(c[0] in ("open", "sp") for c in calls))
spotify.autostart = False
check("nor by playing, with autostart off",
      spotify.play("spotify:track:a")[0] == 1 and not any(c[0] == "open" for c in calls))
spotify.autostart = True
calls.clear()
spotify.play("spotify:track:a")
check("playing starts it behind the terminal, then plays in the app itself",
      ("open", "-g", "-j", "-a", "Spotify") in calls and calls[-1] == ("sp", "play", "spotify:track:a")
      and not any("spotify_player" in c for c in calls))
fronts = ["com.spotify.client", "com.apple.Terminal"]
dash.front_app = lambda: fronts.pop(0) if fronts else "com.apple.Terminal"
spotify.guard_for = 0.05
calls.clear()
spotify.keep_behind("com.apple.Terminal")
check("an app that comes forward while starting is sent back",
      calls.count(("open", "-b", "com.apple.Terminal")) == 1)
sys.exit(1 if failed else 0)
