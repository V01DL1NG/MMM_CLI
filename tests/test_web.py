"""Checks of the Spotify Web API client. The network is a stand-in: nothing is sent to Spotify,
and no real token is read or written."""
import json
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from mmm_cli import core as dash, web

failed = 0
scratch = tempfile.TemporaryDirectory()
web.TOKEN = Path(scratch.name) / "token.json"
dash.HISTORY = Path(scratch.name) / "history.json"
dash.FRESH = Path(scratch.name) / "library.json"
CID = "0123456789abcdef0123456789ABCDEF"
NOW = [10_000.0]
web.now = lambda: NOW[0]


def check(name, ok):
    global failed
    failed += not ok
    print(f"  {'✓' if ok else '✗'} {name}")


# ── a stand-in for the network ────────────────────────────────────────────
sent = []     # (method, path, query, body, headers)
routes = {}   # (method, path) -> [(status, headers, object)]; the last one repeats


def give(method, path, status=200, obj=None, headers=None):
    routes.setdefault((method, path), []).append((status, headers or {}, obj))


def fake(method, url, headers, body, timeout=15):
    if not (url.startswith(web.API + "/") or url == web.TOKEN_URL):
        raise ValueError("a foreign address")
    parsed = urllib.parse.urlparse(url)
    path = "TOKEN" if url == web.TOKEN_URL else parsed.path[len("/v1"):]
    query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
    if path == "TOKEN":
        data = {k: v[0] for k, v in urllib.parse.parse_qs((body or b"").decode()).items()}
    else:
        data = json.loads(body) if body else None
    sent.append((method, path, query, data, headers))
    queue = routes.get((method, path)) or [(0, {}, None)]
    status, answer, obj = queue.pop(0) if len(queue) > 1 else queue[0]
    return status, {k.lower(): v for k, v in answer.items()}, (b"" if obj is None else json.dumps(obj).encode())


real_fetch = web.fetch
web.fetch = fake


def reset():
    sent.clear()
    routes.clear()


def signin(expires_in=3600, refresh="refresh-1", client=CID, authorized=None):
    dash.write_private(web.TOKEN, {"access_token": "access-1", "refresh_token": refresh,
                                   "expires_at": NOW[0] + expires_in, "client_id": client,
                                   "authorized_at": NOW[0] if authorized is None else authorized})


def requests(method=None, path=None):
    return [s for s in sent if s[1] != "TOKEN" and (method is None or s[0] == method)
            and (path is None or s[1] == path)]


T1, T2 = "spotify:track:aaaaaaaaaaaaaaaaaaaaaa", "spotify:track:bbbbbbbbbbbbbbbbbbbbbb"
PL, AL = "spotify:playlist:pppppppppppppppppppppp", "spotify:album:cccccccccccccccccccccc"


def track(ident, name="Song", artists=("Band",), **more):
    return {"id": ident, "name": name, "artists": [{"name": a} for a in artists], "type": "track", **more}


# ── PKCE ──────────────────────────────────────────────────────────────────
check("the challenge is the one in the PKCE standard's own example",
      web.challenge_of("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")
      == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")
verifier, challenge = web.make_pkce()
check("a verifier has 43 to 128 allowed characters, and its challenge is made from it",
      43 <= len(verifier) <= 128 and set(verifier) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
      and web.challenge_of(verifier) == challenge and "=" not in challenge)
check("every sign-in has a verifier of its own", web.make_pkce()[0] != web.make_pkce()[0])
url = urllib.parse.urlparse(web.auth_url(CID, challenge, "st"))
query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
check("the sign-in address names the app, S256, the redirect and the scopes, and no secret",
      url.netloc == "accounts.spotify.com" and query["client_id"] == CID and query["response_type"] == "code"
      and query["code_challenge_method"] == "S256" and query["code_challenge"] == challenge
      and query["state"] == "st" and query["redirect_uri"].startswith("http://127.0.0.1:")
      and "user-modify-playback-state" in query["scope"] and "secret" not in url.query)
check("the redirect is a loopback address, with a port",
      web.redirect() == f"http://127.0.0.1:{web.PORT}/callback")

# the real fetch refuses addresses that are not Spotify's, before anything is sent
refused = []
for address in ("https://evil.example/v1/me", "http://api.spotify.com/v1/me", "https://api.spotify.com.evil.example/v1/x",
                "file:///etc/passwd"):
    try:
        real_fetch("GET", address, {}, None)
    except ValueError:
        refused.append(address)
check("the real fetch refuses every address that is not Spotify's own", len(refused) == 4)

# ── the token ─────────────────────────────────────────────────────────────
reset()
w = web.Web(CID)
check("without a sign-in, nothing is sent", w.call("GET", "/me/tracks")[0] == 401 and not sent
      and "mmm login" in w.problem and not w.signed_in())
signin()
check("signed in is known by the saved token", w.signed_in())
check("a token is for your eyes only", web.TOKEN.stat().st_mode & 0o777 == 0o600)
check("a token made for another app is not used", not web.Web("f" * 32).signed_in())
give("GET", "/me/tracks", 200, {"items": []})
w.call("GET", "/me/tracks", {"limit": 5})
check("a request carries the bearer token and its query",
      requests()[0][4]["Authorization"] == "Bearer access-1" and requests()[0][2] == {"limit": "5"})
reset()
give("PUT", "/x", 204)
w.call("PUT", "/x", None, {"a": 1})
check("a body is sent as JSON", requests()[0][3] == {"a": 1} and requests()[0][4]["Content-Type"] == "application/json")

reset()
signin(expires_in=30)  # about to end
give("POST", "TOKEN", 200, {"access_token": "access-2", "expires_in": 3600})
give("GET", "/me/tracks", 200, {"items": []})
w.call("GET", "/me/tracks")
refresh = [s for s in sent if s[1] == "TOKEN"][0][3]
check("a token about to end is renewed first, with the app's id and no secret",
      refresh == {"grant_type": "refresh_token", "client_id": CID, "refresh_token": "refresh-1"}
      and requests()[0][4]["Authorization"] == "Bearer access-2")
check("when no new refresh token comes, the old one is kept",
      web.load_token()["refresh_token"] == "refresh-1" and web.load_token()["access_token"] == "access-2"
      and web.TOKEN.stat().st_mode & 0o777 == 0o600)
reset()
signin(expires_in=30)
give("POST", "TOKEN", 200, {"access_token": "access-3", "expires_in": 3600, "refresh_token": "refresh-2"})
give("GET", "/me/tracks", 200, {"items": []})
w.call("GET", "/me/tracks")
check("a new refresh token replaces the old one", web.load_token()["refresh_token"] == "refresh-2")
reset()
signin(expires_in=30)
give("POST", "TOKEN", 400, {"error": "invalid_grant"})
check("a sign-in that Spotify ended is forgotten, and the user is told to sign in again",
      w.call("GET", "/me/tracks")[0] == 401 and not web.TOKEN.exists() and "mmm login" in w.problem
      and not requests())
reset()
signin(expires_in=30)
give("POST", "TOKEN", 0)
w.call("GET", "/me/tracks")
check("when Spotify cannot be reached to renew, the token is kept", web.TOKEN.exists()
      and "could not reach" in w.problem)
reset()
signin(expires_in=30)
give("POST", "TOKEN", 400, {"error": "invalid_client"})
w.call("GET", "/me/tracks")
check("a wrong app id is said so, and nothing is forgotten", web.TOKEN.exists() and "client_id" in w.problem)

reset()
signin()
give("GET", "/me/tracks", 401, None)
give("POST", "TOKEN", 200, {"access_token": "access-9", "expires_in": 3600})
status = w.call("GET", "/me/tracks")[0]
check("a 401 gets one new token and one more try, not a loop",
      status == 401 and len(requests()) == 2 and len([s for s in sent if s[1] == "TOKEN"]) == 1
      and requests()[1][4]["Authorization"] == "Bearer access-9")
reset()
signin()
give("GET", "/me/tracks", 401, None)
give("GET", "/me/tracks", 200, {"items": []})
give("POST", "TOKEN", 200, {"access_token": "access-8", "expires_in": 3600})
check("and when the second try works, it works", w.call("GET", "/me/tracks")[0] == 200)

for header, words in (({"Retry-After": "7"}, "in 7s"), ({"retry-after": "2.2"}, "in 3s"), ({}, "in 30s"),
                      ({"Retry-After": "soon"}, "in 30s")):
    reset()
    signin()
    give("GET", "/me/tracks", 429, None, header)
    w.call("GET", "/me/tracks")
    check(f"a rate limit with {header or 'no hint'} says {words}", words in w.problem and "too many" in w.problem)
for status, words in ((403, "Premium"), (404, "no active device"), (0, "could not reach"), (500, "500")):
    reset()
    signin()
    give("GET", "/me/tracks", status, None)
    w.call("GET", "/me/tracks")
    check(f"a {status} is explained", words in w.problem)

# ── the library ───────────────────────────────────────────────────────────
reset()
signin()
page1 = {"items": [{"track": track("a" * 22, "One")}, {"track": None}, {"nothing": 1},
                   {"track": track("b" * 22, "Two", ("A", "B"))}], "next": "x"}
page2 = {"items": [{"track": track("c" * 22, "Three\x1b[2J")}], "next": None}
give("GET", "/me/tracks", 200, page1)
give("GET", "/me/tracks", 200, page2)
rows = w.library_rows("user-liked-tracks")
check("liked tracks are read page by page, with the broken ones left out",
      [r[2] for r in rows] == ["One", "Two", "Three [2J"] and rows[1][3] == "A, B"
      and [s[2] for s in requests()] == [{"limit": "50", "offset": "0"}, {"limit": "50", "offset": "4"}])
reset()
give("GET", "/me/albums", 200, {"items": [{"album": {"id": "d" * 22, "name": "Rec", "artists": [{"name": "Band"}]}}]})
give("GET", "/me/playlists", 200, {"items": [
    {"id": "e" * 22, "name": "Mine", "owner": {"display_name": "Me", "id": "me1"}},
    {"id": "f" * 22, "name": "Theirs", "owner": {"display_name": None, "id": "other"}}, None]})
give("GET", "/me/following", 200, {"artists": {"items": [{"id": "g" * 22, "name": "Artist"}],
                                              "next": "n", "cursors": {"after": "g" * 22}}})
give("GET", "/me/following", 200, {"artists": {"items": [{"id": "h" * 22, "name": "Two"}], "next": None,
                                              "cursors": {"after": None}}})
check("albums come with their artists",
      w.library_rows("user-saved-albums") == [(f"spotify:album:{'d' * 22}", "album", "Rec", "Band")])
check("playlists come with their owner, by name or else by id",
      [r[3] for r in w.library_rows("user-playlists")] == ["Me", "other"])
artists = w.library_rows("user-followed-artists")
check("followed artists are read by cursor, and the cursor is the last id",
      [r[2] for r in artists] == ["Artist", "Two"]
      and requests("GET", "/me/following")[1][2].get("after") == "g" * 22
      and requests("GET", "/me/following")[0][2]["type"] == "artist")
reset()
web.CAP = 3
give("GET", "/me/tracks", 200, {"items": [{"track": track(c * 22)} for c in "abcd"], "next": "x"})
check("no more than the cap is kept, and no more pages are asked", len(w.library_rows("user-liked-tracks")) == 3
      and len(requests()) == 1)
web.CAP = 500
reset()
give("GET", "/me/tracks", 200, {"items": [{"track": track("a" * 22)}], "next": "x"})
give("GET", "/me/tracks", 429, None, {"Retry-After": "5"})
check("a page that fails means the part is not known, so the saved one stays",
      w.library_rows("user-liked-tracks") is None and "in 5s" in w.problem)
reset()
give("GET", "/me/tracks", 200, {"nothing": "useful"})
check("an answer of the wrong shape is a failure too", w.library_rows("user-liked-tracks") is None)
web.TOKEN.unlink()
reset()
check("signed out, the library is not asked", w.library_rows("user-playlists") is None and not sent)
signin()

# ── the queue, top tracks, search, and what is inside ────────────────────
reset()
give("GET", "/me/player/queue", 200, {"currently_playing": None, "queue": [
    track("a" * 22, "Next"), {"id": "e" * 22, "name": "Episode", "type": "episode"}, track("b" * 22, "After")]})
check("the queue is its tracks, episodes left out", [r[2] for r in w.remote_rows("queue")] == ["Next", "After"])
reset()
give("GET", "/me/player/queue", 200, {"queue": []})
check("an empty queue says so", w.remote_rows("queue")[0][2] == "nothing here")
reset()
give("GET", "/me/top/tracks", 200, {"items": [track("a" * 22, "Hit")]})
check("top tracks", w.remote_rows("user-top-tracks")[0][2] == "Hit"
      and requests()[0][2]["limit"] == "50")
reset()
give("GET", "/me/player/queue", 403, None)
check("a refusal is a message row with the reason", "Premium" in w.remote_rows("queue")[0][2]
      and w.remote_rows("queue")[0][0] == "")

reset()
give("GET", "/search", 200, {
    "tracks": {"items": [track("a" * 22, "Hit")]},
    "artists": {"items": [{"id": "g" * 22, "name": "Act"}]},
    "albums": {"items": [{"id": "d" * 22, "name": "Rec", "artists": [{"name": "Act"}]}]},
    "playlists": {"items": [None, {"id": "e" * 22, "name": "List", "owner": {"display_name": "Me"}}]}})
rows = w.search_rows("  hello world  ")
check("a search asks for 10 of each kind, which is the most Spotify gives",
      requests()[0][2] == {"q": "hello world", "limit": "10", "type": "track,artist,album,playlist"})
check("and its rows are tracks, artists, albums and playlists, in that order",
      [r[1] for r in rows] == ["track", "artist", "album", "playlist"] and rows[3][3] == "Me")
reset()
give("GET", "/search", 200, {"tracks": {"items": []}})
check("nothing found says so", w.search_rows("zzz")[0][2] == "nothing found")
check("an empty search asks nothing", w.search_rows("  ")[0][2] == "type something first" and len(requests()) == 1)
reset()
give("GET", "/search", 429, None, {"Retry-After": "9"})
check("a failed search says why", "in 9s" in w.search_rows("x")[0][2])

reset()
give("GET", f"/playlists/{'p' * 22}/items", 200, {"items": [
    {"item": track("a" * 22, "New shape")}, {"track": track("b" * 22, "Old shape")},
    {"item": {"id": "e" * 22, "name": "Episode", "type": "episode"}}, {"item": None}, {"is_local": True}], "next": None})
rows = w.item_rows(PL)
check("a playlist is asked at /items, its first row plays it all, and both shapes are read",
      requests()[0][1] == f"/playlists/{'p' * 22}/items" and requests()[0][2]["limit"] == "100"
      and rows[0] == (PL, "play", "▶  Play this playlist", "")
      and [r[2] for r in rows[1:]] == ["New shape", "Old shape"])
reset()
give("GET", f"/albums/{'c' * 22}/tracks", 200, {"items": [track("a" * 22, "Side A"), track("b" * 22, "Side B")]})
check("an album's tracks", [r[2] for r in w.item_rows(AL)[1:]] == ["Side A", "Side B"])
reset()
give("GET", f"/artists/{'g' * 22}/albums", 200, {"items": [
    {"id": "d" * 22, "name": "First", "release_date": "2019-05-01"}, {"id": "e" * 22, "name": "Second"}]})
rows = w.item_rows(f"spotify:artist:{'g' * 22}")
check("an artist's albums, with the year (top tracks are no longer offered)",
      [(r[1], r[2], r[3]) for r in rows[1:]] == [("album", "First", "2019"), ("album", "Second", "")]
      and requests()[0][2]["include_groups"] == "album,single")
reset()
give("GET", f"/playlists/{'p' * 22}/items", 403, None)
rows = w.item_rows(PL)
check("when what is inside cannot be read, it can still be played",
      rows[0][1] == "play" and rows[1][0] == "" and "Premium" in rows[1][2])
check("a made-up item is refused, nothing sent", w.item_rows("spotify:playlist:$(x)")[0][2] == "not a Spotify item")

# ── doing things ──────────────────────────────────────────────────────────
reset()
give("PUT", "/me/player/play", 204)
w.play(T1, PL)
w.play(T1, "")
w.play(PL)
w.play(f"spotify:artist:{'g' * 22}")
bodies = [s[3] for s in requests("PUT", "/me/player/play")]
check("a track in a playlist plays there, so next and previous have somewhere to go",
      bodies[0] == {"context_uri": PL, "offset": {"uri": T1}})
check("a lone track, a playlist and an artist", bodies[1:] == [{"uris": [T1]}, {"context_uri": PL},
                                                                  {"context_uri": f"spotify:artist:{'g' * 22}"}])
check("an episode or a made-up item is not sent", w.play("spotify:episode:" + "e" * 22)[0] == 1
      and w.play("spotify:track:$(x)")[0] == 1 and len(requests()) == 4)
reset()
give("PUT", "/me/player/play", 404, None)
done = w.play(T1)
check("with no active device, play fails with the reason, for the app to take over",
      done[0] == 1 and "no active device" in done[2])

reset()
give("POST", "/me/player/queue", 204)
check("a track is queued", w.queue_add(T1) == (0, "", "") and requests()[0][2] == {"uri": T1}
      and requests()[0][3] is None)
check("only a track can be queued", w.queue_add(PL)[0] == 1 and w.queue_add("x")[0] == 1 and len(requests()) == 1)
reset()
give("POST", "/me/player/queue", 403, None)
check("a refusal of the queue says why", "Premium" in w.queue_add(T1)[2])

reset()
give("PUT", "/me/library", 200)
give("DELETE", "/me/library", 200)
w.like(True, T1)
w.like(False, T2)
check("liking and unliking use the library, by uri",
      [(s[0], s[2]) for s in requests()] == [("PUT", {"uris": T1}), ("DELETE", {"uris": T2})])
check("a like without a track is refused", w.like(True, "")[0] == 1 and w.like(True, PL)[0] == 1 and len(requests()) == 2)

reset()
give("POST", f"/playlists/{'p' * 22}/items", 201, {"snapshot_id": "s"})
give("DELETE", f"/playlists/{'p' * 22}/items", 200, {"snapshot_id": "s"})
check("adding to a playlist succeeds on 201", w.edit_playlist("add", T1, PL) == (0, "", ""))
w.edit_playlist("delete", T1, PL)
check("adding sends the uri, removing sends it in the body",
      requests("POST")[0][2] == {"uris": T1} and requests("DELETE")[0][3] == {"items": [{"uri": T1}]})
check("made-up ids reach nothing", w.edit_playlist("add", "spotify:track:$(x)", PL)[0] == 1
      and w.edit_playlist("add", T1, AL)[0] == 1 and w.edit_playlist("add", PL, PL)[0] == 1
      and len(requests()) == 2)

reset()
give("POST", "/me/playlists", 201, {"id": "n"})
w.new_playlist("  Road\x1b trip  ")
check("a new playlist is private, and its name is cleaned",
      requests()[0][3] == {"name": "Road  trip", "public": False})
check("a blank name makes nothing", w.new_playlist(" \x07 ")[0] == 1 and len(requests()) == 1)
reset()
give("DELETE", "/me/library", 200)
give("PUT", f"/playlists/{'p' * 22}", 200)
w.delete_playlist(PL)
w.rename_playlist(PL, "New name")
check("removing a playlist leaves your library, and a rename changes its details",
      requests("DELETE")[0][2] == {"uris": PL} and requests("PUT")[0][3] == {"name": "New name"})
check("only a playlist is removed or renamed", w.delete_playlist(T1)[0] == 1
      and w.rename_playlist(T1, "x")[0] == 1 and w.rename_playlist(PL, " ")[0] == 1 and len(requests()) == 2)

# ── devices ───────────────────────────────────────────────────────────────
DEV = "a" * 40
reset()
give("GET", "/me/player/devices", 200, {"devices": [
    {"id": DEV, "name": "My\x1b[2J Mac", "type": "Computer", "is_active": True, "is_restricted": False},
    {"id": "b" * 40, "name": "Phone", "type": "Smartphone", "is_active": False},
    {"id": "c" * 40, "name": "Locked speaker", "type": "Speaker", "is_restricted": True},
    {"id": "$(rm)", "name": "Bad id", "type": "Speaker"}, {"id": None, "name": "No id"}, "junk"]})
rows = w.devices()
check("devices are rows, with what they are and which one plays",
      rows == [(DEV, "device", "My [2J Mac", "Computer · playing"), ("b" * 40, "device", "Phone", "Smartphone")])
check("a restricted device, a bad id and junk are left out", len(rows) == 2)
reset()
give("GET", "/me/player/devices", 200, {"devices": []})
check("no device is an empty list, not a failure", w.devices() == [])
reset()
give("GET", "/me/player/devices", 429, None, {"Retry-After": "4"})
check("a failure is None, with the reason", w.devices() is None and "in 4s" in w.problem)
reset()
give("PUT", "/me/player", 204)
check("playback moves to a device by its id", w.transfer(DEV) == (0, "", "")
      and requests()[0][3] == {"device_ids": [DEV]})
check("a made-up id is not sent", w.transfer("$(x)")[0] == 1 and w.transfer("")[0] == 1 and len(requests()) == 1)
reset()
give("PUT", "/me/player", 404, None)
check("a device that has gone says so", "no active device" in w.transfer(DEV)[2])

# ── signing in, with a real local server ─────────────────────────────────
with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    web.PORT = probe.getsockname()[1]
web.TOKEN.unlink()


def browser(*queries, hits=None):
    """An opener that, like a browser, goes to the redirect address with each query in turn."""
    def open_it(url):
        auth = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(url).query).items()}

        def go():
            for query in queries:
                text = query.replace("STATE", auth["state"])
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{web.PORT}/callback?{text}", timeout=5) as r:
                        code = r.status
                except urllib.error.HTTPError as error:
                    code = error.code
                if hits is not None:
                    hits.append(code)
        hits_holder.update(auth=auth)
        threading.Thread(target=go).start()
    return open_it


hits_holder = {}
reset()
give("POST", "TOKEN", 200, {"access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 3600})
hits = []
said = []
done, why = web.login(CID, say=said.append, opener=browser("code=evil&state=forged", "code=thecode&state=STATE", hits=hits),
                      timeout=10)
exchange = [s for s in sent if s[1] == "TOKEN"][0][3]
auth = hits_holder["auth"]
check("a sign-in is finished by the genuine callback only", done and hits == [400, 200])
check("the forged callback's code is never used", exchange["code"] == "thecode")
check("the code is exchanged with the verifier whose challenge was sent, and no secret",
      web.challenge_of(exchange["code_verifier"]) == auth["code_challenge"]
      and exchange["redirect_uri"] == web.redirect() and exchange["client_id"] == CID
      and set(exchange) == {"grant_type", "code", "redirect_uri", "client_id", "code_verifier"})
saved = web.load_token()
check("the token is saved for you alone, with the time of the sign-in",
      saved["access_token"] == "new-access" and saved["refresh_token"] == "new-refresh"
      and saved["client_id"] == CID and saved["authorized_at"] == NOW[0]
      and web.TOKEN.stat().st_mode & 0o777 == 0o600)
check("the sign-in address is shown, but never the token",
      any("accounts.spotify.com/authorize" in line for line in said)
      and not any("new-access" in line or "thecode" in line for line in said))

# a local program that connects and says nothing must not hold up the sign-in
web.forget_token()
reset()
give("POST", "TOKEN", 200, {"access_token": "a2", "refresh_token": "r2", "expires_in": 3600})
silent = []


def stalled_then_real(url):
    mute = socket.create_connection(("127.0.0.1", web.PORT), timeout=5)
    silent.append(mute)
    browser("code=ok&state=STATE")(url)


started = time.monotonic()
done, why = web.login(CID, say=lambda _: None, opener=stalled_then_real, timeout=10)
took = time.monotonic() - started
check("a silent connection does not block the real callback", done and took < 5)
for mute in silent:
    mute.close()
reset()
silent.clear()
started = time.monotonic()
done, why = web.login(CID, say=lambda _: None,
                      opener=lambda url: silent.append(socket.create_connection(("127.0.0.1", web.PORT), timeout=5)),
                      timeout=1.5)
took = time.monotonic() - started
check("and with only a silent one, the deadline still holds", not done and "no answer" in why and took < 4)
for mute in silent:
    mute.close()

web.forget_token()
reset()
done, why = web.login(CID, say=lambda _: None, opener=browser("error=access_denied&state=STATE"), timeout=10)
check("a refusal in the browser is reported", not done and "access_denied" in why and not web.TOKEN.exists())
done, why = web.login(CID, say=lambda _: None, opener=lambda url: None, timeout=0.6)
check("no answer in time is reported", not done and "no answer" in why)
check("a bad app id is refused before anything opens", web.login("nope")[0] is False
      and "spotify_client_id" in web.login("")[1])
with socket.socket() as busy:
    busy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as the real server does
    busy.bind(("127.0.0.1", web.PORT))
    busy.listen()
    done, why = web.login(CID, say=lambda _: None, opener=lambda url: None, timeout=1)
check("a busy port is said so", not done and "not free" in why)
reset()
give("POST", "TOKEN", 400, {"error": "invalid_grant", "error_description": "bad code"})
done, why = web.login(CID, say=lambda _: None, opener=browser("code=c&state=STATE"), timeout=10)
check("a code Spotify will not exchange is reported, and nothing is saved",
      not done and "400" in why and not web.TOKEN.exists())
web.forget_token()
web.forget_token()
check("signing out twice is no error", not web.TOKEN.exists())

sys.exit(1 if failed else 0)
