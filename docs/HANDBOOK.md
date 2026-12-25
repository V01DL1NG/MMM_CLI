# mmm handbook

How to use mmm. Installation and requirements are in the [README](../README.md).

## First run

```bash
mmm doctor   # shows the settings and what was found; changes nothing
mmm
```

Tab completion for `mmm` and `mmm sp`: `eval "$(mmm completions zsh)"` in `~/.zshrc` (after
`compinit`), or `source <(mmm completions bash)` in `~/.bashrc`.

For a status bar: `mmm now` prints one line about what plays, and nothing (exit 1) when nothing
does. `--format` takes `{icon} {status} {source} {name} {artist} {album} {position} {length}`, and
`--max 40` cuts the line. In tmux: `set -g status-right '#(mmm now --max 50)'`.

macOS asks once to let your terminal control Spotify or Music. If you refused, allow it under
System Settings > Privacy & Security > Automation.

## The screen

| Panel | Shows |
|---|---|
| `1` Now Playing | the track, position, volume, shuffle, repeat and the sources |
| `2` Library | the sections of the current source |
| `3` List | what is in the section, playlist, album or search |

`1`, `2` and `3` move between panels. The footer shows what works where you are; `?` shows all
keys. A `▶` marks what plays, a `♥` a liked song, and `›` something Enter opens.

## Everyday tasks

| I want to | Do |
|---|---|
| pause or resume | `space` |
| skip | `n` next, `b` previous |
| seek or change the volume | `1`, then hold `←→` or `↑↓` |
| play something | `3`, `↑↓`, `Enter` |
| open a playlist, album or artist, and go back | `Enter`, then `Esc` |
| search | `/`, type, `Enter`; `Esc` leaves the results |
| search every source at once | `S`, type, `Enter`; rows say where they are from; `Esc` leaves |
| narrow the list to some words | `f`, type, `Enter`; `Esc` clears it |
| switch between Spotify, Music and the browser | `o` |
| see what else can be done (copy link, random liked song) | `a` |
| quit | `q` |

Results from another source play there, and mmm goes to that source. An album or artist from
another source is opened there (`o`). A source that is closed or has no search says so in one
row and does not stop the rest. With only one source, `S` is the same as `/`.

## Likes and playlists (Spotify with `spotify = "api"`)

- `l` likes the track that **plays**, or unlikes it. It does not act on the highlighted row.
- `p` adds the highlighted track, or else the playing one, to a playlist you choose.
- `c` creates a private playlist. Go to the Playlists section first.
- `x` removes the highlighted track. Open the playlist first; mmm asks before removing.
- `x` on a playlist in the Playlists section removes it from your library; mmm asks first. One
  of someone else's is only unfollowed. mmm cannot rename a playlist.
- A removed row leaves the list at once; a few seconds later the list is fetched again.

### In Music

The same keys work with Apple Music, with these differences:

- `l` adds the playing track to Favorites, or takes it out. Older versions of macOS call this "loved".
- `p`, `c` and `x` on a track work as above. Smart and Genius playlists and folders are shown but
  tracks cannot be added to them or removed from them, and `x` does not delete a playlist.
- Removing a track from a playlist leaves it in your library.
- Run it once with Music open: the first change may ask to let your terminal control Music.

## Sources

| | Spotify `applescript` | Spotify `api` | Music | Browser |
|---|---|---|---|---|
| pause, skip, seek | yes | yes | yes | yes |
| volume, shuffle, repeat | yes | yes | yes | no |
| library | recent tracks | recent, playlists, liked, albums, artists, top, queue | local playlists | none |
| search | recent tracks | all of Spotify | local library | no |
| likes, editing playlists | no | yes | yes (not deleting a playlist) | no |

Apple Music and the browser source have had less testing than Spotify.

## Spotify through its Web API (`spotify = "web"`)

An alternative to `spotify = "api"` that does not need `spotify_player`: mmm talks to Spotify itself.
It needs Spotify Premium, and it adds:

- `Q` adds the highlighted track (or else the playing one) to the end of your queue.
- `l` likes or unlikes the **highlighted** track, not only the one that plays.
- `a` on a playlist offers **Rename…**.
- `d` lists the devices Spotify can play on (this Mac, a phone, a speaker) and moves playback to the one you pick.
- When Spotify limits requests, the message says for how long ("try again in 42s").

What it cannot do, because Spotify's API does not offer it: clear the queue, put a track *next*
(only last), or list an artist's top tracks (an artist shows its albums). A search shows up to 10
of each kind. Playback is still the Spotify app's: mmm starts it there when no device is active.

**Set it up once** (a few minutes; your Spotify password never goes near mmm):

1. Open the [developer dashboard](https://developer.spotify.com/dashboard), sign in, and create an
   app. Any name. Choose **Web API**.
2. Under **Redirect URIs** add exactly `http://127.0.0.1:8898/callback` (not `localhost`).
3. Copy the app's **Client ID** into `~/.config/mmm/config.toml`:

   ```toml
   spotify = "web"
   spotify_client_id = "paste the 32 letters and digits here"
   ```

4. Run `mmm login`. The browser opens; allow it. `mmm doctor` then says "signed in".

Good to know: a new app is in Spotify's *Personal* tier, which needs Premium and allows a few users
(you). The sign-in ends after 180 days and `mmm doctor` warns two weeks before: run `mmm login`
again. `mmm logout` forgets it. mmm keeps the sign-in in `~/.cache/mmm/web-token.json`, readable by
you only, and asks for permission to read your library and playlists, change them, and control
playback. There is no client secret.

## Spotify sign-in

`spotify = "api"` needs [`spotify_player`](https://github.com/aome510/spotify-player) and
Spotify Premium:

```bash
spotify_player authenticate
```

It is a third-party app: signing in lets it read your library and change playlists and likes.

## Configuration

`~/.config/mmm/config.toml`, then `local.toml` beside it for one machine. Write only what
differs from the default. A value that is not allowed turns that thing off.

| Setting | Values | Default |
|---|---|---|
| `spotify` | `off`, `applescript`, `api` | `applescript` |
| `music` | `off`, `applescript` | `applescript` |
| `browser` | `off`, `nowplaying` (needs `nowplaying-cli`) | `off` |
| `autostart` | `on`, `off` | `on` |

With `autostart` on, a closed app is started behind the terminal when you play something, or
when you press `1` and then `Enter`.

## When something does not work

| You see | Try |
|---|---|
| anything unexpected | `mmm doctor` |
| "did not answer. Allow this terminal…" | the Automation setting above |
| "sign in first" | `spotify_player authenticate` |
| the library is empty or old | it is fetched at most once an hour, because Spotify limits requests; `mmm doctor` says when it was last fetched |
| nothing for the browser | play something in it; another app may be the current media source |

## Files mmm keeps

`~/.cache/mmm` holds your recent tracks, a copy of your library and your last place. It is safe
to delete; mmm builds it again.

## Updating

```bash
./install.sh     # from a checkout; or the curl line in the README
```

It upgrades the way mmm was installed (`uv`, `pipx` or its venv). `MMM_VERSION=0.7.0` installs a
particular version. To do it by hand with `uv`: `uv tool upgrade mmm-cli`. What
changed is in the [changelog](../CHANGELOG.md).
