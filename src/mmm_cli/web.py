"""Spotify's Web API, signed in with PKCE: no client secret, and no spotify_player.

Only accounts.spotify.com and api.spotify.com are ever contacted. The sign-in token is
kept for you alone (mode 600) and is never printed. Answers are read defensively: a
field that is not there turns one row off, not the screen."""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from . import core as dash

AUTH = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
PORT = 8898  # the redirect URI registered for the app has this port
SCOPES = ("user-read-playback-state user-modify-playback-state user-library-read "
          "user-library-modify user-follow-read user-top-read playlist-read-private "
          "playlist-modify-private playlist-modify-public")
TOKEN = Path.home() / ".cache/mmm/web-token.json"
REFRESH_LIFE = 180 * 86400  # Spotify ends a sign-in after this, whatever is done
CLIENT_ID = re.compile(r"[0-9a-fA-F]{32}")
DEVICE = re.compile(r"[A-Za-z0-9]{8,64}")
CAP = 500  # rows kept of one part of the library: Spotify limits how often it can be asked
NOT_SIGNED_IN = "sign in first: run: mmm login"
now = time.time  # replaced in tests


def redirect() -> str:
    return f"http://127.0.0.1:{PORT}/callback"


# ── sign-in ───────────────────────────────────────────────────────────────
def make_pkce() -> tuple[str, str]:
    """A verifier, and its challenge: base64url(sha256(verifier)) without padding."""
    verifier = secrets.token_urlsafe(64)[:96]  # 43 to 128 characters of [A-Za-z0-9_-]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def challenge_of(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def auth_url(client_id: str, challenge: str, state: str) -> str:
    return AUTH + "?" + urllib.parse.urlencode({
        "client_id": client_id, "response_type": "code", "redirect_uri": redirect(),
        "state": state, "scope": SCOPES, "code_challenge_method": "S256",
        "code_challenge": challenge})


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # an answer that sends us elsewhere is an error, not a place to go


_opener = urllib.request.build_opener(NoRedirect)


def fetch(method: str, url: str, headers: dict, body: bytes | None, timeout: int = 15):
    """(status, headers in lower case, bytes); status 0 when the network failed."""
    if not (url.startswith(API + "/") or url == TOKEN_URL):
        raise ValueError("only Spotify's own addresses are used")
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with _opener.open(request, timeout=timeout) as answer:
            return answer.status, {k.lower(): v for k, v in answer.headers.items()}, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, {k.lower(): v for k, v in error.headers.items()}, error.read()
    except (urllib.error.URLError, OSError, TimeoutError) as error:
        return 0, {}, str(error).encode()


def load_token() -> dict | None:
    try:
        data = json.loads(TOKEN.read_text())
        token = {"access_token": str(data["access_token"]), "refresh_token": str(data["refresh_token"]),
                 "expires_at": float(data["expires_at"]), "client_id": str(data["client_id"]),
                 "authorized_at": float(data.get("authorized_at") or 0)}
        return token if token["refresh_token"] and CLIENT_ID.fullmatch(token["client_id"]) else None
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def forget_token() -> None:
    try:
        TOKEN.unlink()
    except OSError:
        pass


def token_request(form: dict) -> tuple[int, dict]:
    status, _, raw = fetch("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded",
                                              "Accept": "application/json"},
                          urllib.parse.urlencode(form).encode())
    try:
        data = json.loads(raw)
    except ValueError:
        data = {}
    return status, data if isinstance(data, dict) else {}


class Listener(http.server.ThreadingHTTPServer):
    """One thread per connection, so a client that connects and says nothing cannot hold up
    the sign-in's deadline or the real callback."""
    daemon_threads = True
    block_on_close = False  # closing does not wait for such a client
    state = ""
    result: dict | None = None


class Callback(http.server.BaseHTTPRequestHandler):
    """Takes the one request the browser makes after sign-in, and no other."""

    server: Listener
    timeout = 2  # seconds a client may be silent before it is dropped

    def log_message(self, *args) -> None:
        pass  # the address carries the sign-in code: keep it out of any output

    def do_GET(self) -> None:
        url = urllib.parse.urlparse(self.path)
        params = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        good = url.path == "/callback" and params.get("state") == self.server.state
        self.send_response(200 if good else 400)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("mmm: signed in. You can close this tab.\n".encode() if good
                         else b"mmm: that was not the sign-in. Go back to the terminal.\n")
        if good:
            self.server.result = params


def login(client_id: str, say=print, opener=webbrowser.open, timeout: float = 180) -> tuple[bool, str]:
    """Sign in through the browser; (True, "") or (False, why)."""
    if not CLIENT_ID.fullmatch(client_id):
        return False, 'set spotify_client_id = "..." in ~/.config/mmm/config.toml first'
    verifier, challenge = make_pkce()
    state = secrets.token_urlsafe(24)
    try:
        server = Listener(("127.0.0.1", PORT), Callback)  # this machine only
    except OSError as error:
        return False, f"port {PORT} is not free ({error}); close what uses it, then try again"
    server.state, server.result, server.timeout = state, None, 0.5
    url = auth_url(client_id, challenge, state)
    say("Opening Spotify in your browser. If it does not open, go to:\n" + url)
    try:
        opener(url)
    except Exception:
        pass  # the address is printed
    end = time.monotonic() + timeout
    try:
        while server.result is None and time.monotonic() < end:
            server.handle_request()
    finally:
        server.server_close()
    params = server.result
    if params is None:
        return False, "no answer from the browser in time"
    if "code" not in params:
        return False, f"Spotify said: {dash.clean(params.get('error') or 'no code')}"
    status, data = token_request({"grant_type": "authorization_code", "code": params["code"],
                                  "redirect_uri": redirect(), "client_id": client_id,
                                  "code_verifier": verifier})
    if status != 200 or not data.get("access_token") or not data.get("refresh_token"):
        return False, f"Spotify did not give a token ({status}): {dash.clean(data.get('error_description') or data.get('error') or '')}"
    dash.write_private(TOKEN, {
        "access_token": data["access_token"], "refresh_token": data["refresh_token"],
        "expires_at": now() + float(data.get("expires_in") or 3600),
        "client_id": client_id, "authorized_at": now()})
    return True, ""


# ── the client ────────────────────────────────────────────────────────────
def artists_of(item: dict) -> str:
    return dash.who(item)


def owner_of(item: dict) -> str:
    owner = item.get("owner")
    return dash.clean((owner.get("display_name") or owner.get("id") or "") if isinstance(owner, dict) else "")


class Web:
    """The same things spotify_player gives (see spotify.CliBackend), and more."""

    queue = True       # Q adds to the queue
    row_likes = True   # l can act on the highlighted row
    rename = True
    can_choose_device = True
    cycles_repeat = False  # the app's own repeat is used

    def __init__(self, client_id: str) -> None:
        self.client_id = client_id
        self.problem = ""  # why the last request failed, in words
        self.lock = threading.Lock()

    def signed_in(self) -> bool:
        token = load_token()
        return bool(token and token["client_id"].lower() == self.client_id.lower())

    def _refresh(self, token: dict) -> dict | None:
        status, data = token_request({"grant_type": "refresh_token", "client_id": self.client_id,
                                      "refresh_token": token["refresh_token"]})
        if status == 200 and data.get("access_token"):
            new = {**token, "access_token": data["access_token"],
                   "expires_at": now() + float(data.get("expires_in") or 3600),
                   # a new refresh token replaces the old one; none means the old one stays
                   "refresh_token": data.get("refresh_token") or token["refresh_token"]}
            dash.write_private(TOKEN, new)
            return new
        if status == 400 and data.get("error") == "invalid_grant":
            forget_token()  # ended or revoked: only a new sign-in helps
            self.problem = "your Spotify sign-in has ended: run: mmm login"
        elif status == 400 and data.get("error") == "invalid_client":
            self.problem = "Spotify does not know this spotify_client_id"
        else:
            self.problem = "could not reach Spotify to sign in again" if status == 0 else \
                f"Spotify did not renew the sign-in ({status})"  # tokens stay: try again later
        return None

    def _access(self, force: bool = False) -> str | None:
        with self.lock:
            token = load_token()
            if not token or token["client_id"].lower() != self.client_id.lower():
                self.problem = NOT_SIGNED_IN
                return None
            if force or token["expires_at"] - now() < 60:
                token = self._refresh(token)
            return token["access_token"] if token else None

    def call(self, method: str, path: str, params: dict | None = None, body: object = None):
        """(status, parsed JSON or None). Status 0: no answer. self.problem says why not."""
        self.problem = ""
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        data = json.dumps(body).encode() if body is not None else None
        status, answer, raw = 0, {}, b""
        for attempt in (0, 1):
            access = self._access(force=attempt == 1)
            if not access:
                return 401, None
            headers = {"Authorization": f"Bearer {access}", "Accept": "application/json"}
            if data is not None:
                headers["Content-Type"] = "application/json"
            status, answer, raw = fetch(method, url, headers, data)
            if status != 401:
                break  # a 401 gets one new token, then is believed
        if status == 429:
            try:
                wait = max(1, int(float(answer.get("retry-after", "")) + 0.999))
            except ValueError:
                wait = 30
            self.problem = f"Spotify says too many requests: try again in {wait}s"
        elif status == 401:
            self.problem = self.problem or "Spotify did not accept the sign-in: run: mmm login"
        elif status == 403:
            self.problem = ("Spotify refused: is this account Premium, and is it allowed to use "
                            "this app (see the handbook)?")
        elif status == 404:
            self.problem = "Spotify has no active device: start something in the Spotify app"
        elif status == 0:
            self.problem = "could not reach Spotify"
        elif status >= 400:
            self.problem = f"Spotify answered {status}"
        try:
            parsed = json.loads(raw) if raw and status < 400 else None
        except ValueError:
            parsed = None
        return status, parsed

    def _done(self, status: int, *ok: int) -> tuple[int, str, str]:
        return (0, "", "") if status in ok else (1, "", self.problem or f"Spotify answered {status}")

    def _items(self, path: str, params: dict | None = None, key: str = "", cap: int | None = None,
               size: int = 50) -> list | None:
        """Every item of a paged answer, up to cap; None when Spotify did not answer."""
        cap = cap or CAP
        items: list = []
        while len(items) < cap:
            status, data = self.call("GET", path, {**(params or {}), "limit": size, "offset": len(items)})
            page = (data or {}).get(key) if key and isinstance(data, dict) else data
            if status != 200 or not isinstance(page, dict) or not isinstance(page.get("items"), list):
                return None
            batch = page["items"]
            items += batch
            if not page.get("next") or not batch:
                break
        return items[:cap]

    # ── what the screen asks for ──────────────────────────────────────────
    def library_rows(self, key: str) -> list | None:
        kind = dash.LIBRARY[key]
        if not self.signed_in():
            self.problem = NOT_SIGNED_IN
            return None
        if key == "user-followed-artists":
            return self._followed()
        path = {"user-liked-tracks": "/me/tracks", "user-saved-albums": "/me/albums",
                "user-playlists": "/me/playlists"}[key]
        items = self._items(path)
        if items is None:
            return None
        rows = []
        for item in items:
            try:
                if kind == "track":
                    row = dash.track_row(item["track"])
                elif kind == "album":
                    row = dash.item_row(item["album"], "album", artists_of(item["album"]))
                else:
                    row = dash.item_row(item, "playlist", owner_of(item))
            except (KeyError, TypeError, AttributeError):
                continue
            if row:
                rows.append(row)
        return rows

    def _followed(self) -> list | None:
        rows, after = [], ""
        while len(rows) < CAP:
            status, data = self.call("GET", "/me/following",
                                     {"type": "artist", "limit": 50, **({"after": after} if after else {})})
            page = (data or {}).get("artists") if isinstance(data, dict) else None
            if status != 200 or not isinstance(page, dict) or not isinstance(page.get("items"), list):
                return None
            batch = [r for r in (dash.item_row(i, "artist", "") for i in page["items"]) if r]
            rows += batch
            after = str(((page.get("cursors") or {}).get("after")) or "")
            if not page.get("next") or not after or not page["items"]:
                break
        return rows[:CAP]

    def remote_rows(self, key: str) -> list:
        if not self.signed_in():
            return [dash.message(NOT_SIGNED_IN)]
        if key == "queue":
            status, data = self.call("GET", "/me/player/queue")
            items = (data or {}).get("queue") if isinstance(data, dict) else None
        else:
            status, data = self.call("GET", "/me/top/tracks", {"limit": 50, "time_range": "medium_term"})
            items = (data or {}).get("items") if isinstance(data, dict) else None
        if status != 200 or not isinstance(items, list):
            return [dash.message(self.problem or "Spotify did not answer; try again")]
        rows = [r for r in (dash.track_row(i) for i in items if isinstance(i, dict)
                            and i.get("type", "track") == "track") if r]
        return rows or [dash.message("nothing here")]

    def search_rows(self, query: str) -> list:
        if not query.strip():
            return [dash.message("type something first")]
        if not self.signed_in():
            return [dash.message(NOT_SIGNED_IN)]
        status, data = self.call("GET", "/search", {"q": query.strip()[:250], "limit": 10,
                                                    "type": "track,artist,album,playlist"})
        if status != 200 or not isinstance(data, dict):
            return [dash.message(self.problem or "the search failed; try again")]

        def part(name: str, kind: str, detail) -> list:
            items = (data.get(name) or {}).get("items") if isinstance(data.get(name), dict) else None
            return dash.rows_of(items, kind, detail)

        rows = (part("tracks", "track", artists_of) + part("artists", "artist", lambda _: "")
                + part("albums", "album", artists_of) + part("playlists", "playlist", owner_of))
        return rows or [dash.message("nothing found")]

    def item_rows(self, uri: str) -> list:
        if not dash.URI.fullmatch(uri):
            return [dash.message("not a Spotify item")]
        if not self.signed_in():
            return [dash.message(NOT_SIGNED_IN)]
        _, kind, ident = uri.split(":")
        whole = (uri, "play", f"▶  Play this {kind}", "")

        def broken() -> list:  # the reason is known only after the request
            return [whole, dash.message(self.problem or "could not load what is inside; Esc, then try again")]

        if kind == "playlist":
            items = self._items(f"/playlists/{ident}/items", cap=300, size=100)
            if items is None:
                return broken()
            rows = []
            for entry in items:
                track = (entry.get("item") or entry.get("track")) if isinstance(entry, dict) else None
                if isinstance(track, dict) and track.get("type", "track") == "track":
                    row = dash.track_row(track)
                    if row:
                        rows.append(row)
        elif kind == "album":
            items = self._items(f"/albums/{ident}/tracks", cap=200)
            if items is None:
                return broken()
            rows = [r for r in (dash.track_row(i) for i in items if isinstance(i, dict)) if r]
        elif kind == "artist":  # Spotify no longer gives an artist's top tracks
            items = self._items(f"/artists/{ident}/albums", {"include_groups": "album,single"}, cap=100)
            if items is None:
                return broken()
            rows = [(r[0], "album", r[2], dash.clean(str(i.get("release_date") or ""))[:4])
                    for i in items if isinstance(i, dict)
                    for r in [dash.item_row(i, "album", "")] if r]
        else:
            return [whole, dash.message("nothing to open here")]
        return [whole] + (rows or [dash.message("nothing here")])

    # ── doing things ──────────────────────────────────────────────────────
    def play(self, uri: str, context: str = "") -> tuple[int, str, str]:
        if not dash.URI.fullmatch(uri):
            return 1, "", "not a Spotify item"
        kind = uri.split(":")[1]
        if kind == "track":
            in_list = dash.URI.fullmatch(context) and context.split(":")[1] in ("playlist", "album")
            body = {"context_uri": context, "offset": {"uri": uri}} if in_list else {"uris": [uri]}
        elif kind in ("playlist", "album", "artist"):
            body = {"context_uri": uri}
        else:
            return 1, "", "that cannot be played from here"
        return self._done(self.call("PUT", "/me/player/play", None, body)[0], 200, 202, 204)

    def devices(self) -> list | None:
        """Where Spotify can play, as rows (id, "device", name, what it is); None when not known."""
        status, data = self.call("GET", "/me/player/devices")
        items = data.get("devices") if isinstance(data, dict) else None
        if status != 200 or not isinstance(items, list):
            return None
        rows = []
        for item in items:
            if not isinstance(item, dict) or item.get("is_restricted") or \
                    not DEVICE.fullmatch(str(item.get("id") or "")):
                continue  # a restricted device takes no commands
            kind = dash.clean(item.get("type") or "device")
            rows.append((str(item["id"]), "device", dash.clean(item.get("name") or kind),
                         kind + (" · playing" if item.get("is_active") else "")))
        return rows

    def transfer(self, device: str) -> tuple[int, str, str]:
        if not DEVICE.fullmatch(device):
            return 1, "", "not a device"
        return self._done(self.call("PUT", "/me/player", None, {"device_ids": [device]})[0], 200, 202, 204)

    def queue_add(self, uri: str) -> tuple[int, str, str]:
        if not (dash.URI.fullmatch(uri) and uri.startswith("spotify:track:")):
            return 1, "", "only a track can be queued"
        return self._done(self.call("POST", "/me/player/queue", {"uri": uri})[0], 200, 204)

    def like(self, liked: bool, uri: str = "") -> tuple[int, str, str]:
        if not (dash.URI.fullmatch(uri) and uri.startswith("spotify:track:")):
            return 1, "", "no track to like"
        return self._done(self.call("PUT" if liked else "DELETE", "/me/library", {"uris": uri})[0], 200)

    def edit_playlist(self, action: str, track: str, playlist: str) -> tuple[int, str, str]:
        if not (dash.URI.fullmatch(track) and dash.URI.fullmatch(playlist)
                and track.startswith("spotify:track:") and playlist.startswith("spotify:playlist:")):
            return 1, "", "not a track and a playlist"
        path = f"/playlists/{playlist.split(':')[2]}/items"
        if action == "add":
            return self._done(self.call("POST", path, {"uris": track})[0], 200, 201)
        return self._done(self.call("DELETE", path, None, {"items": [{"uri": track}]})[0], 200)

    def new_playlist(self, name: str) -> tuple[int, str, str]:
        name = dash.CONTROL.sub(" ", name).strip()[:100]
        if not name:
            return 1, "", "a playlist needs a name"
        return self._done(self.call("POST", "/me/playlists", None, {"name": name, "public": False})[0],
                          200, 201)

    def delete_playlist(self, playlist: str) -> tuple[int, str, str]:
        if not (dash.URI.fullmatch(playlist) and playlist.startswith("spotify:playlist:")):
            return 1, "", "not a playlist"
        return self._done(self.call("DELETE", "/me/library", {"uris": playlist})[0], 200)

    def rename_playlist(self, playlist: str, name: str) -> tuple[int, str, str]:
        name = dash.CONTROL.sub(" ", name).strip()[:100]
        if not (dash.URI.fullmatch(playlist) and playlist.startswith("spotify:playlist:")) or not name:
            return 1, "", "a playlist and a name are needed"
        return self._done(self.call("PUT", f"/playlists/{playlist.split(':')[2]}", None,
                                    {"name": name})[0], 200)
