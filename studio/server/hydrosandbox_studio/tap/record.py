"""The record of a tap stream: the messages that the tap sends to the studio server, in the form
that `studio/web/src/lib/testing/record.ts` (`recorded()`) reads (design 13).

The folder holds `session.json` and `frame-<k>.bin`. `session.json` is a list of steps, each a
list of messages; a record of a tap has one step. The binary frames of the messages, one for
each item of `arrays`, are numbered from 000 in the order of the messages, as
`scripts/record_studio_session.py` does. The frame files are written at each `write`.
`session.json` is replaced in one step (it is never a part of a file) at the first `write`, then
at most each `FLUSH_S`, and at `close`: the folder is whole after `close`, and at most `FLUSH_S`
of messages are missing after a tap that is killed. The writer of that script is not shared (it
is a script that imports no package); one shared writer is a later change.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

SESSION_FILE = "session.json"
"""The file of the messages."""
FLUSH_S = 1.0
"""The longest time between two writes of `session.json` (it grows with each message: a write
for each message would cost the square of their count). No source."""


class Recorder:
    """Write the messages of a tap to `folder` (module docstring). The folder is made; the
    files of an older record in it are removed at the first write."""

    def __init__(self, folder: Path) -> None:
        self._folder = Path(folder)
        self._messages: list[dict[str, Any]] = []
        self._frames = 0
        self._started = False
        self._flushed = 0.0

    def write(self, message: dict[str, Any], frames: list[bytes]) -> None:
        """Add `message` with its `frames` (one for each entry of its `arrays`) to the record.
        Raises `ValueError`, and records nothing, when the count of frames is not the count of
        entries."""
        count = len(message.get("arrays", ()))
        if len(frames) != count:
            raise ValueError(f"the message {message.get('type')!r} has {count} arrays and "
                             f"{len(frames)} frames")
        if not self._started:
            self._folder.mkdir(parents=True, exist_ok=True)
            for old in self._folder.glob("frame-*.bin"):
                old.unlink()
            self._started = True
        for frame in frames:
            (self._folder / f"frame-{self._frames:03d}.bin").write_bytes(frame)
            self._frames += 1
        self._messages.append(message)
        if time.monotonic() - self._flushed >= FLUSH_S:
            self._flush()

    def close(self) -> None:
        """Write `session.json` with each message that was written. A record with no message
        writes nothing."""
        if self._started:
            self._flush()

    def _flush(self) -> None:
        self._flushed = time.monotonic()
        text = json.dumps([self._messages], indent=1, allow_nan=False, ensure_ascii=False)
        temporary = self._folder / f".{SESSION_FILE}.tmp"
        temporary.write_text(text + "\n", encoding="utf-8")
        os.replace(temporary, self._folder / SESSION_FILE)
