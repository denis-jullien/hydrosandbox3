"""The watch of the files of a craft: a poll of each file.

`Watch(paths)` reads the digest (SHA-256) of each path at once: these digests are known. Each
`poll()` reads the stat of each path (the size, the modification time and the inode). When the
stat moved, it reads the bytes again. It gives each path whose digest is not the known digest,
and that digest becomes known. None is the digest of a path with no file.

A file that becomes missing or empty is given only when it stays so for `GONE_WAIT_S`: an
editor or an export tool can write a file in two steps. Each other change is given at the next
poll. `watch(paths)` sets a new list of paths: a path that stays keeps its known digest.
`known(path, digest)` tells the watch which digest the server knows (for example the bytes that
the worker wrote): the next poll is silent when the file has that digest. `known_digest(path)`
reads it.

The server polls every `POLL_S`. A poll reads no bytes of a file whose stat did not move.
"""

from __future__ import annotations

import hashlib
import os
import time
from collections.abc import Callable, Iterable
from pathlib import Path

POLL_S = 0.05
"""The time between two polls of the server."""
GONE_WAIT_S = 0.3
"""The time that a file must stay missing or empty before the watch gives it."""
EMPTY = hashlib.sha256(b"").hexdigest()
"""The digest of an empty file."""

Stat = tuple[int, int, int] | None


class Watch:
    """The watch of the files `paths` (module docstring). `clock` gives the time in seconds."""

    def __init__(self, paths: Iterable[Path], *,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._stat: dict[Path, Stat] = {}
        self._now: dict[Path, str | None] = {}
        """The digest of each path at its last stat."""
        self._known: dict[Path, str | None] = {}
        self._since: dict[Path, float] = {}
        """The time at which a path became missing or empty, while it waits."""
        self.watch(paths)

    def watch(self, paths: Iterable[Path]) -> None:
        """Watch the paths `paths` from now. A path that stays keeps its known digest; the
        digest of a new path is read now and is known."""
        wanted = list(dict.fromkeys(Path(each) for each in paths))
        for table in (self._stat, self._now, self._known, self._since):
            for path in [each for each in table if each not in wanted]:
                del table[path]
        for path in wanted:
            if path not in self._known:
                self._read(path)
                self._known[path] = self._now[path]

    def known_digest(self, path: Path) -> str | None:
        """The digest of the watched path `path` that the watch knows now (None: no file, or a
        path that it does not watch)."""
        return self._known.get(Path(path))

    def known(self, path: Path, digest: str | None) -> None:
        """The server knows the digest `digest` of the watched path `path`: the next poll
        gives the path only when its file has another digest."""
        path = Path(path)
        if path in self._known:
            self._known[path] = digest
            self._stat.pop(path, None)  # the next poll reads the bytes again
            self._since.pop(path, None)

    def poll(self) -> dict[Path, str | None]:
        """The paths whose digest changed since it was known, with their new digest (module
        docstring)."""
        found: dict[Path, str | None] = {}
        now = self._clock()
        for path in self._known:
            if path not in self._stat or _stat(path) != self._stat[path]:
                self._read(path)
            digest = self._now[path]
            if digest == self._known[path]:
                self._since.pop(path, None)
                continue
            if digest is None or digest == EMPTY:
                since = self._since.setdefault(path, now)
                if now - since < GONE_WAIT_S:
                    continue
            self._since.pop(path, None)
            self._known[path] = digest
            found[path] = digest
        return found

    def _read(self, path: Path) -> None:
        """Read the stat and the digest of `path` now."""
        stat = _stat(path)
        digest = digest_of(path)
        self._stat[path], self._now[path] = (None, None) if digest is None else (stat, digest)


def digest_of(path: Path) -> str | None:
    """The SHA-256 of the bytes of `path` now; None when there is no file, or a file that
    cannot be read now."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    return hashlib.sha256(data).hexdigest()


def _stat(path: Path) -> Stat:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return stat.st_size, stat.st_mtime_ns, stat.st_ino
