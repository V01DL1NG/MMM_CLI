"""Raises the patch number in __version__, notes it in CHANGELOG.md and prints it."""
import datetime
import pathlib
import re
import sys

path = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "src/mmm_cli/__init__.py")
pattern = re.compile(r'^__version__ = "(\d+)\.(\d+)\.(\d+)"$', re.M)
text = path.read_text()
found = pattern.search(text)
if not found:
    sys.exit(f"no __version__ = \"X.Y.Z\" in {path}")
major, minor, patch = map(int, found.groups())
new = f"{major}.{minor}.{patch + 1}"
path.write_text(pattern.sub(f'__version__ = "{new}"', text, count=1))
log = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else "CHANGELOG.md")
entry = f"## [{new}] - {datetime.date.today()}\n\n### Changed\n- Updated dependencies.\n\n"
log.write_text(log.read_text().replace("## [", entry + "## [", 1))
print(new)
