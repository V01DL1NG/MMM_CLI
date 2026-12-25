# Changelog

All notable changes to mmm. Versions are git tags `vX.Y.Z`.

## [0.12.0] - 2026-12-25

### Added
- `d` (with `spotify = "web"`) lists the devices Spotify can play on and moves playback to the one you choose.

## [0.11.0] - 2026-12-25

### Added
- `spotify = "web"`: Spotify through its own Web API, without `spotify_player` (Premium, and an app of your own: see the handbook). `mmm login` signs in with PKCE (no client secret) and `mmm logout` forgets it.
- With it: `Q` adds a track to the queue, `l` likes the highlighted track, a playlist can be renamed, and a rate limit says for how long.

## [0.10.1] - 2026-12-25

### Changed
- Music: a track whose id or favorite flag cannot be read no longer hides what plays.

## [0.10.0] - 2026-12-25

### Added
- `S` searches every source at once. Each row says where it is from, and plays there.

## [0.9.0] - 2026-12-25

### Added
- Music: `l` adds the playing track to Favorites, `p` adds a track to a playlist, `c` makes a playlist, and `x` removes a track from one. Smart and Genius playlists and folders cannot be changed.

### Changed
- A failure in Music says what went wrong, not always that Automation is off.

## [0.8.0] - 2026-12-25

### Added
- `install.sh` installs mmm, or upgrades it, with `uv`, `pipx` or a venv of its own, then runs `mmm doctor`. `--dry-run` shows what it would do.

## [0.7.0] - 2026-12-25

### Added
- `mmm completions bash` and `mmm completions zsh` print a completion script for `mmm` and `mmm sp`.
- `mmm now` prints one line about what plays, for tmux or a status bar (`--format`, `--max`). It
  prints nothing and exits 1 when nothing plays.

## [0.6.2] - 2026-12-25

### Changed
- When Spotify does not answer (perhaps a rate limit), mmm says so and shows the saved library, instead of saying nothing.

## [0.6.1] - 2026-12-25

### Changed
- `mmm doctor` says whether Spotify and Music are running, and how old the saved library is.

## [0.6.0] - 2026-12-25

### Added
- `f` filters the list on screen by words in the name or artist. `Esc` clears the filter.

## [0.5.1] - 2026-12-20

### Changed
- `mmm sp find` and `mmm sp dash` say where those commands are, instead of "unknown command".

## [0.5.0] - 2026-12-20

### Added
- `mmm sp` controls the Spotify app from the shell (`mmm sp help`): the script mmm plays through, now usable by itself.

## [0.4.0] - 2026-12-07

### Added
- `x` removes a playlist from your library (Spotify with the API), after asking.

### Fixed
- A removed track leaves the list at once, and the list is checked against Spotify again.

## [0.3.0] - 2026-12-05

### Added
- `?` shows all keys on one card.
- A handbook (`docs/HANDBOOK.md`) and this changelog.
- Weekly tests and dependency updates; a new version on `main` is tagged by itself.

### Changed
- A shorter footer that fits 60 columns.

## [0.2.0]

### Added
- MIT licence, and installation instructions in the README.
- `mmm doctor` says what is missing without each optional tool.

### Changed
- The library and search are read in Python; `jq` is no longer needed.

### Fixed
- It opens on the source that plays, not only the one left last.

## [0.1.0]

### Added
- The three-panel player for Spotify, Apple Music and the browser.
