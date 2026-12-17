"""The record of a tap stream: the messages that the tap sends to the studio server, in the form
that `studio/web/src/lib/testing/record.ts` (`recorded()`) reads (design 13).

The folder holds `session.json` and `frame-<k>.bin`. `session.json` is a list of steps, each a
list of messages; a record of a tap has one step. The binary frames of the messages, one for
each item of `arrays`, are numbered from 000 in the order of the messages, as
`scripts/record_studio_session.py` does.

`write` only appends: it writes the frame files at once and keeps the JSON text of the message
(so a later change of the message by the caller does not change the record). `session.json` is
written one time, in one step (it is never a part of a file), by `close()`. `close()` is also
registered with `atexit`, so a normal end and a Ctrl-C of the tap leave a whole folder (the node
calls `close()` in its `finally`). A process that is killed by a signal with no handler leaves
the frame files and no `session.json`: the node must turn SIGTERM into a normal end. The writer
of the script is not shared (it is a script that imports no package); one shared writer is a
later change.
"""

from __future__ import annotations

import atexit
import json
import os
from pathlib import Path
from typing import Any

SESSION_FILE = "session.json"
"""The file of the messages."""


class Recorder:
    """Write the messages of a tap to `folder` (module docstring). The folder is made; the
    files of an older record in it are removed at the first write."""

    def __init__(self, folder: Path) -> None:
        self._folder = Path(folder)
        self._texts: list[str] = []
        self._frames = 0
        self._started = False
        self._closed = False
        atexit.register(self.close)

    def write(self, message: dict[str, Any], frames: list[bytes]) -> None:
        """Add `message` with its `frames` (one for each entry of its `arrays`) to the record.
        Raises `ValueError`, and records nothing, when the count of frames is not the count of
        entries."""
        count = len(message.get("arrays", ()))
        if len(frames) != count:
            raise ValueError(f"the message {message.get('type')!r} has {count} arrays and "
                             f"{len(frames)} frames")
        text = json.dumps(message, indent=1, allow_nan=False, ensure_ascii=False)
        if not self._started:
            self._folder.mkdir(parents=True, exist_ok=True)
            for old in self._folder.glob("frame-*.bin"):
                old.unlink()
            self._started = True
        for frame in frames:
            (self._folder / f"frame-{self._frames:03d}.bin").write_bytes(frame)
            self._frames += 1
        self._texts.append(text)

    def close(self) -> None:
        """Write `session.json` with each message that was written. A record with no message
        writes nothing; a second call writes nothing."""
        if self._closed or not self._started:
            return
        self._closed = True
        text = "[[" + ",\n".join(self._texts) + "]]\n"
        temporary = self._folder / f".{SESSION_FILE}.tmp"
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, self._folder / SESSION_FILE)
