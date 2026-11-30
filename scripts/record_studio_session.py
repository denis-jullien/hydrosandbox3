"""Record the sessions of the unit tests of the studio page: the guide catamaran, its variant
with the point masses and a radar, the MiniPOC and a mistake of the guide.

Run in the environment `studio`:

    pixi run -e studio python scripts/record_studio_session.py

For each craft of `SESSIONS` (`tests/craft/data/guide/cat.yaml` and `cat_mass.yaml`) it opens
the session through the websocket of the server (the test client of Starlette; no network),
with an empty store in a temporary folder, until each job of the session ended: the worker
process reads the reference `planform` and measures the parts from a `.foil` source for real,
and the last `craft` message has their checks. The job ids count from 1 in the order of the
file. It writes to `studio/web/src/lib/testing/<name>/`:

- `session.json`: the list of the messages, in the order of the session, with `t_s` 0 and
  `folder` the folder of the top file from the root of the repository.
- `frame-<k>.bin`: the binary frame `k` of the session (from 000), in the order of the frames.
  The frames of a message come after it, one for each item of its `arrays`.

Two runs give the same bytes. The server package is imported in `record`, not at the top: the
worker process of the jobs imports this file again (the `spawn` method), and it must not import
the core before its memory limit. `studio/server/tests/test_session.py` checks that the files are
current: run the script again after a change of the messages.

It also writes, for the tests of the text panel, `studio/web/src/lib/testing/<name>/craft.json`
for each craft of `CRAFTS`: `{"session": ..., "craft": ...}`, the `session` message and the last
`craft` message of the session (after each job ended: for the MiniPOC, after its measures), with
`t_s` 0 and the same `folder` rule. These two messages have no arrays.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "tests" / "craft" / "data" / "guide"
TESTING = ROOT / "studio" / "web" / "src" / "lib" / "testing"
SESSION_FILE = "session.json"
CRAFT_FILE = "craft.json"
SESSIONS = {"cat": GUIDE / "cat.yaml", "cat_mass": GUIDE / "cat_mass.yaml"}
"""The crafts of `record`, by the name of their folder in `TESTING`."""
CRAFTS = {
    "minipoc": ROOT / "vessels" / "minipoc" / "minipoc.yaml",
    "mistake_key": GUIDE / "mistake_key.yaml",
    "cat_mass": GUIDE / "cat_mass.yaml",
}
"""The crafts of `record_craft`, by the name of their folder in `TESTING`."""


def messages_of(top: Path, kept: Path) -> list[tuple[dict, list[bytes]]]:
    """The messages of the session of `top`, with their frames, until each job ended."""
    # The server package and Starlette are in the environment `studio` only.
    from hydrosandbox_studio.app import app  # pyright: ignore[reportMissingImports]
    from hydrosandbox_studio.protocol import PROTOCOL  # pyright: ignore[reportMissingImports]
    from hydrosandbox_studio.testing import settled  # pyright: ignore[reportMissingImports]
    from starlette.testclient import TestClient  # pyright: ignore[reportMissingImports]

    with TestClient(app(top, kept=kept)) as client, client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        return settled(ws)


def document_of(message: dict, top: Path) -> dict:
    """`message` with `t_s` 0, and for a `session` message its folder from the root."""
    document = {**message, "t_s": 0}
    if document["type"] == "session":
        document["folder"] = top.parent.relative_to(ROOT).as_posix()
    return document


def json_text(data: object) -> str:
    """The JSON text of a record file: the same bytes for the same data."""
    return json.dumps(data, indent=1, sort_keys=True, allow_nan=False, ensure_ascii=False) + "\n"


def record(top: Path, out: Path, kept: Path) -> list[Path]:
    """Write the record of the session of `top` to `out` (made if needed; the old record files
    in it are removed, `craft.json` stays), with the store of the folder `kept`. Return the
    files, in the order of the session."""
    messages = messages_of(top, kept)
    out.mkdir(parents=True, exist_ok=True)
    for old in [*out.glob("frame-*.bin"), out / SESSION_FILE]:
        old.unlink(missing_ok=True)
    documents = []
    files = [out / SESSION_FILE]
    for message, frames in messages:
        documents.append(document_of(message, top))
        for frame in frames:
            files.append(out / f"frame-{len(files) - 1:03d}.bin")
            files[-1].write_bytes(frame)
    files[0].write_text(json_text(documents), encoding="utf-8")
    return files


def record_craft(top: Path, out: Path, kept: Path) -> Path:
    """Write `out/craft.json` (`out` is made if needed): the `session` message and the last
    `craft` message of the session of `top`, with the store of the folder `kept`. Return the
    file."""
    messages = [message for message, _ in messages_of(top, kept)]
    session = next(message for message in messages if message["type"] == "session")
    craft = [message for message in messages if message["type"] == "craft"][-1]
    out.mkdir(parents=True, exist_ok=True)
    file = out / CRAFT_FILE
    file.write_text(json_text({"session": document_of(session, top),
                               "craft": document_of(craft, top)}), encoding="utf-8")
    return file


def main() -> int:
    with tempfile.TemporaryDirectory() as kept:
        files = []
        # each record has its own empty store: a kept result would change the messages
        for name, top in SESSIONS.items():
            files.extend(record(top, TESTING / name, Path(kept) / "session" / name))
        for name, top in CRAFTS.items():
            files.append(record_craft(top, TESTING / name, Path(kept) / "craft" / name))
    size = sum(file.stat().st_size for file in files)
    print(f"{len(files)} files, {size} bytes in {TESTING.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
