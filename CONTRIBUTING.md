# Contributing to mmm

Thanks for looking. Bug reports, fixes and small features are welcome.

## Before you start

- **Bugs:** open an issue and paste the output of `mmm doctor`. It changes nothing and lists what is
  set and found. Read it first and remove anything you do not want public (your name in a path,
  for example).
- **Features:** open an issue first for anything bigger than a few lines, so we agree on it before
  you write it. mmm is deliberately small: macOS only, no telemetry, nothing sent anywhere but
  Spotify's own API when you choose `spotify = "web"`.

## Set up

```bash
git clone https://github.com/V01DL1NG/MMM_CLI.git
cd MMM_CLI
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/mmm doctor
```

Python 3.9 must keep working: CI runs 3.9 and the latest 3.x.

## Run the tests

```bash
for t in core spotify web apps player; do .venv/bin/python tests/test_$t.py; done
bash tests/test-sp.sh; bash tests/test-install.sh; bash tests/test-open-source.sh
```

Each prints a ✓ or ✗ per check. Nothing real is asked: Spotify, Music and the network are
stand-ins, so the tests need no account and no sign-in. Keep it that way. A new behaviour gets a
test, and a bug fix gets a test that fails without the fix.

## Pull requests

- One change per pull request, based on `main`.
- Say what changed and why, in a sentence or two.
- Do not change `__version__` or `CHANGELOG.md`. A release is made by the maintainer, who raises
  the version; that is what tags and publishes it.
- Never commit a secret, a token, a Client ID of your own, a cache file or a path with your
  name in it. The tests and examples use made-up names. GitHub secret scanning is on and will
  reject a push that holds a known token.
- CI must pass. It runs the same tests as above.

## What is not accepted

Anything that makes mmm contact a service other than Spotify's own API, records what you play,
or needs a login to run the tests.

## Security problems

Do not open a public issue for a vulnerability. See [SECURITY.md](SECURITY.md).

By contributing you agree that your work is released under the [MIT licence](LICENSE).
