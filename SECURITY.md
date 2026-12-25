# Security

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private report instead:
**Security → Report a vulnerability** on this repository's page. Say what you found, how to
reproduce it, and which version (`mmm --version`). You will get an answer within a week.

This is a small project maintained by one person, so there is no bounty and no formal SLA,
but a real problem will be fixed and released quickly, and you will be credited if you wish.

## What mmm touches

So you can judge what matters:

- It controls Spotify and Music through AppleScript and what a browser plays through
  `nowplaying-cli`. It sends keys; it does not read other apps' data.
- With `spotify = "web"` it talks to `accounts.spotify.com` and `api.spotify.com` only, using
  a sign-in you create with your own Spotify developer app (PKCE: no client secret exists).
  The token is kept in `~/.cache/mmm/web-token.json`, mode `0600`; `mmm logout` deletes it.
- It keeps recent tracks, a copy of your library and your last place in `~/.cache/mmm`, mode `0600`.
- It runs no network service of its own beyond a short-lived listener on `127.0.0.1` (this
  machine only) during `mmm login`. It takes a redirect only when its random `state` value
  matches and answers anything else with an error; it never logs the address, which holds the code.
- Text from outside (track names, window titles, paths) is shown as text: control characters
  are stripped before it reaches your terminal.

## Supported versions

Only the latest release gets fixes.
