# mmm

[![test](https://github.com/V01DL1NG/MMM_CLI/actions/workflows/test.yml/badge.svg)](https://github.com/V01DL1NG/MMM_CLI/actions/workflows/test.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![macOS](https://img.shields.io/badge/macOS-only-lightgrey.svg)
![python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)

**One terminal player for Spotify, Apple Music and whatever your browser is playing** (macOS).
Each source is separate. The command is `mmm`.

- A single screen with playback, search, your library and playlists, driven by the keyboard.
- Works with the apps you already use: it controls them, it does not replace them. Nothing to
  sign in to for basic Spotify and Music control.
- Fits a tmux popup, and `mmm now` prints one line about what plays, for a status bar.
- No telemetry and no account of ours. By default it sends nothing over the network; with
  `spotify = "web"` it talks to Spotify's own API and nowhere else ([Privacy](#privacy)).
- Small, tested (Python 3.9 and later, no network in the tests) and MIT licensed.

[Handbook](docs/HANDBOOK.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## Requirements

- macOS. Linux and Windows are not supported.
- Python 3.9 or later: the one from the Command Line Tools (`xcode-select --install`) will do.
- A terminal; tmux is not needed.

Nothing else is needed to control Spotify and Apple Music. Optional:

| Tool | Adds |
|---|---|
| [`spotify_player`](https://github.com/aome510/spotify-player) (needs Spotify Premium) | Spotify search, library, likes, playlists, repeat of one track |
| `nowplaying-cli` | controls for what a browser plays |

## Install

```bash
uv tool install git+https://github.com/V01DL1NG/MMM_CLI      # or: pipx install git+...
mmm doctor     # what is set and found; changes nothing
mmm
```

Or one script, which installs mmm or upgrades it with `uv`, `pipx` or a venv of its own, and then
runs `mmm doctor`. Read it first if you like (`--dry-run` shows what it would do):

```bash
curl -fsSL https://raw.githubusercontent.com/V01DL1NG/MMM_CLI/main/install.sh | bash
```

Without `uv` or `pipx`, by hand:

```bash
python3 -m venv ~/.local/share/mmm/venv
~/.local/share/mmm/venv/bin/pip install --upgrade pip
~/.local/share/mmm/venv/bin/pip install git+https://github.com/V01DL1NG/MMM_CLI
~/.local/share/mmm/venv/bin/mmm
```

Tab completion for `mmm` and `mmm sp`: add `eval "$(mmm completions zsh)"` to `~/.zshrc`, after
`compinit`, or `source <(mmm completions bash)` to `~/.bashrc`.

The first time, macOS asks to let your terminal control Spotify or Music. Allow it, or change
it later under System Settings > Privacy & Security > Automation.

For Spotify search and your library there are two ways. With `spotify_player`: sign in once with
`spotify_player authenticate` and set `spotify = "api"`. It is a third-party app: signing in lets it
read your library and change playlists and likes. Or without it, through Spotify's own API:
`spotify = "web"`, which adds a queue, likes on the highlighted track and renaming. That needs a free
app of your own on Spotify's developer dashboard, then `mmm login`: the handbook has the steps.

**If the sign-in shows "redirect_uri: Not matching configuration":** `spotify_player` 0.25.2 has a
[bug](https://github.com/aome510/spotify-player/issues/1114) (fixed in git, not yet in a
release): its two sign-in steps want different redirect addresses, so no single setting passes
both. The workaround from that issue:

1. In `~/.config/spotify-player/app.toml` set
   `login_redirect_uri = "http://127.0.0.1:8989/ncspot_login"`.
2. Run `spotify_player authenticate`. The Web API step now works; ignore the error on the second.
3. Set `login_redirect_uri` back to `http://127.0.0.1:8989/login`.
4. Run `spotify_player` once and finish the sign-in it asks for.

`mmm doctor` says when the sign-in is missing. `brew install --HEAD spotify_player` builds the
fixed version instead.

## Privacy

By default mmm sends nothing of its own over the network. Playback goes through AppleScript on
your Mac; with `spotify = "api"`, search, library and edits go through `spotify_player` to Spotify.
With `spotify = "web"`, mmm itself talks to Spotify (`accounts.spotify.com` and `api.spotify.com`
only) and keeps the sign-in token in `~/.cache/mmm/web-token.json`, readable by you alone;
`mmm logout` deletes it. Nothing is sent anywhere else, and no search or track name goes to any
other service. It keeps your recent tracks, a copy of your library and your last place in
`~/.cache/mmm`. With the browser source
on, the title of whatever the browser plays is shown. Follow your employer's rules on a work
machine.

## Configuration

`~/.config/mmm/config.toml`, and `local.toml` beside it for one machine. Only what differs from
the defaults is needed:

```toml
spotify = "api"          # off, applescript (default), api, web
spotify_client_id = ""   # for web: your app's Client ID (see the handbook)
music = "applescript"    # off, applescript (default)
browser = "off"          # off (default), nowplaying
autostart = "on"         # on (default), off: may a closed app be started
```

It opens on the source that is playing, else on one with a paused track, else on the one you
used last.

## Keys

| Where | Keys |
|---|---|
| anywhere | `space` pause, `n`/`b` skip, `s` shuffle, `r` repeat, `/` search, `S` search every source, `a` actions, `o` source, `1` `2` `3` panel, `?` all keys, `q` quit |
| now playing | hold `←→` to seek, `↑↓` for volume |
| a list | `f` filter by words, `Esc` clears it |
| a track | `l` like or unlike (what plays; with `spotify = "web"`, the highlighted track), `p` add to a playlist, `x` remove from the open one, `Q` add to the queue (`web`), `d` choose the device to play on (`web`) |
| Playlists | `c` new private playlist, `a` then Rename (`web`) |

## Tests

```bash
for t in core spotify web apps player; do .venv/bin/python tests/test_$t.py; done
bash tests/test-sp.sh; bash tests/test-install.sh; bash tests/test-open-source.sh
```

Each prints a ✓ or ✗ per check, and exits 1 if one fails. Nothing real is asked: Spotify, Music
and the network are stand-ins.

## Releases

GitHub Actions runs the tests on every push to `main` and every pull request, and weekly.
When `__version__` changes on `main` and the tests pass, it is tagged `vX.Y.Z`. Dependabot
proposes updates weekly. A patch update of a Python package is merged by itself when the
tests pass, and released as a new patch version; other updates wait for review.

## Contributing and security

Issues and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). To report a
vulnerability, see [SECURITY.md](SECURITY.md) (privately, not as an issue).

## Licence

MIT. See [LICENSE](LICENSE).
