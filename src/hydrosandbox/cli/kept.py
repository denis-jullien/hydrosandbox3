"""The folder of the kept results of the `hs` commands (decision A2 of 2026-12-07).

Each command that uses kept results has one default folder. `--kept FOLDER` gives another
folder. `--no-kept` keeps the results in the memory of the process. The Python API has no
default folder: only the commands have one."""

import argparse
import os
import sys
from pathlib import Path

VARIABLE = "HYDROSANDBOX_KEPT"
"""The environment variable that gives the default folder. An empty value is not set."""


def default_kept_folder() -> Path:
    """The default folder: `$HYDROSANDBOX_KEPT` when it is set and not empty; else
    `$XDG_CACHE_HOME/hydrosandbox/kept`; else `~/.cache/hydrosandbox/kept`. The folder is not
    made here. It can be deleted at any time."""
    given = os.environ.get(VARIABLE, "")
    if given:
        return Path(given).expanduser()
    cache = os.environ.get("XDG_CACHE_HOME", "")
    base = Path(cache).expanduser() if cache else Path.home() / ".cache"
    return base / "hydrosandbox" / "kept"


def add_kept(parser: argparse.ArgumentParser, help: str) -> None:
    """Add `--kept FOLDER` and `--no-kept` (not both) to `parser`. `help` says what the
    results of the command are; the default is added to it."""
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--kept", type=Path, default=None, metavar="FOLDER",
                       help=f"{help} (default: $HYDROSANDBOX_KEPT, else "
                            "$XDG_CACHE_HOME/hydrosandbox/kept, else "
                            "~/.cache/hydrosandbox/kept)")
    group.add_argument("--no-kept", action="store_true",
                       help="keep the results in the memory of the process only: nothing is "
                            "read or written")


def kept_folder(args: argparse.Namespace) -> Path | None:
    """The folder of the kept results of the command: None with `--no-kept`, the folder of
    `--kept` when it is given, else the default folder."""
    if args.no_kept:
        return None
    kept: Path | None = args.kept
    return default_kept_folder() if kept is None else kept


def say_kept(folder: Path | None) -> None:
    """Print one line on stderr that says where the results are kept."""
    where = "in memory (--no-kept)" if folder is None else f"in {folder}"
    print(f"hs: kept results {where}", file=sys.stderr)
