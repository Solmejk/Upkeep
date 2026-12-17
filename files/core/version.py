"""The app's version, e.g. "1.0.1" — or "dev" when running from source.

build.py writes it into _build_info.py just for the PyInstaller run
(from --version, or the latest git tag), so a built Upkeep.exe knows its
own version; that file is deleted again afterwards and never committed.
The updater (updater.py) compares this with the newest GitHub release.

source_version(): from source, the latest git tag (e.g. "1.3.3"), only
for showing which release the code is at — VERSION stays "dev", so a
source run never offers to update itself.
"""

import functools
import subprocess
from pathlib import Path

try:
    from _build_info import VERSION
except ImportError:
    VERSION = "dev"


@functools.lru_cache(maxsize=1)
def source_version() -> str:
    """The latest git tag without its "v" ("1.3.3"), or "" when it can't
    be read (no git, not a checkout, no tags). Asked once."""
    try:
        tag = subprocess.run(
            ["git", "describe", "--tags", "--abbrev=0"], cwd=Path(__file__).resolve().parent,
            capture_output=True, text=True, check=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # no console flash on Windows
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    return tag.lstrip("v")
