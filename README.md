# MMM_CLI

Multimedia manager for the terminal (macOS): Spotify, Apple Music and what a browser plays.
Each source is separate. The command is `mmm`.

## Install

```bash
python3 -m venv .venv && .venv/bin/pip install .     # or: uv tool install .
.venv/bin/mmm doctor
.venv/bin/mmm
```

Search, library, likes and playlists for Spotify need
[`spotify_player`](https://github.com/aome510/spotify-player), signed in
(`spotify_player authenticate`). The browser source needs `nowplaying-cli`.

## Configuration

`~/.config/mmm/config.toml`, and `local.toml` beside it for one machine. Only what differs from
the defaults is needed:

```toml
spotify = "api"          # off, applescript (default), api
music = "applescript"    # off, applescript (default)
browser = "off"          # off (default), nowplaying
autostart = "on"         # on (default), off: may a closed app be started
```

It opens on the source that is playing, else on one with a paused track, else on the one you
used last.

## Keys

| Where | Keys |
|---|---|
| anywhere | `space` pause, `n`/`b` skip, `s` shuffle, `r` repeat, `/` search, `a` actions, `o` source, `1` `2` `3` panel, `q` quit |
| now playing | hold `←→` to seek, `↑↓` for volume |
| a track | `l` like or unlike what plays, `p` add to a playlist, `x` remove from the open one |
| Playlists | `c` new private playlist |

## Tests

```bash
.venv/bin/python tests/test_player.py
```
