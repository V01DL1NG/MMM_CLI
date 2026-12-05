"""~/.config/mmm/config.toml, then local.toml over it for this machine.

Only `key = "value"` lines are read (a [section] line is allowed and ignored),
so Python 3.9 needs no TOML library. Without a file the defaults are careful."""
from __future__ import annotations

import os
import re
from pathlib import Path

DEFAULTS = {"spotify": "applescript", "music": "applescript", "browser": "off", "autostart": "on"}
CHOICES = {"spotify": ("off", "applescript", "api"), "music": ("off", "applescript"),
           "browser": ("off", "nowplaying"), "autostart": ("on", "off")}
LINE = re.compile(r'\s*([A-Za-z_]+)\s*=\s*"([^"]*)"\s*(#.*)?')


def folder() -> Path:
    return Path(os.environ.get("MMM_CONFIG_DIR", Path.home() / ".config/mmm"))


def files() -> list[Path]:
    return [folder() / "config.toml", folder() / "local.toml"]


def read_config(*paths: Path, problems: list | None = None) -> dict[str, str]:
    """Later files win. A value that is not allowed turns the thing off."""
    conf = dict(DEFAULTS)
    for path in paths or files():
        try:
            lines = path.read_text().split("\n")
        except (OSError, UnicodeError):
            continue
        for number, line in enumerate(lines, 1):
            if not line.strip() or line.strip().startswith(("#", "[")):
                continue
            match = LINE.fullmatch(line)
            key, value = (match[1], match[2]) if match else ("", "")
            if key not in CHOICES:
                if problems is not None:
                    problems.append(f"{path.name} line {number}: not understood")
                continue
            if value not in CHOICES[key]:
                if problems is not None:
                    problems.append(f"{path.name}: {key} takes {', '.join(CHOICES[key])}")
                value = "off"
            conf[key] = value
    return conf
