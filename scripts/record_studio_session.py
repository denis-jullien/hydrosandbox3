"""Record the session of the guide catamaran for the unit tests of the studio page.

Run in the environment `studio`:

    pixi run -e studio python scripts/record_studio_session.py

It opens the session of `tests/craft/data/guide/cat.yaml` through the websocket of the server
(the test client of Starlette; no network), with an empty store in a temporary folder: the
measures of the parts from a `.foil` source wait. It writes to `studio/web/src/lib/testing/cat/`:

- `session.json`: the list of the messages, in the order of the session, with `t_s` 0 and
  `folder` the folder of the top file from the root of the repository.
- `frame-<k>.bin`: the binary frame `k` of the session (from 000), in the order of the frames.
  The frames of a message come after it, one for each item of its `arrays`.

Two runs give the same bytes. `studio/server/tests/test_session.py` checks that the files are
current: run the script again after a change of the messages.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import warnings
from pathlib import Path

# The server package and Starlette are in the environment `studio` only.
from hydrosandbox_studio.app import app  # pyright: ignore[reportMissingImports]
from hydrosandbox_studio.protocol import PROTOCOL  # pyright: ignore[reportMissingImports]
from hydrosandbox_studio.testing import received  # pyright: ignore[reportMissingImports]

# Starlette 1.10.0 asks for httpx2 in place of httpx for its test client: an open question for
# the owner (as in studio/server/tests/conftest.py). Only that one warning is ignored.
warnings.filterwarnings("ignore", message=re.escape(
    "Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead."))
from starlette.testclient import TestClient  # pyright: ignore[reportMissingImports]

ROOT = Path(__file__).resolve().parents[1]
CAT = ROOT / "tests" / "craft" / "data" / "guide" / "cat.yaml"
OUT = ROOT / "studio" / "web" / "src" / "lib" / "testing" / "cat"
SESSION_FILE = "session.json"


def record(out: Path, kept: Path) -> list[Path]:
    """Write the record of the session of the guide catamaran to `out` (made if needed; the
    old record files in it are removed), with the store of the folder `kept`. Return the
    files, in the order of the session."""
    with TestClient(app(CAT, kept=kept)) as client, client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        messages = received(ws)
    out.mkdir(parents=True, exist_ok=True)
    for old in [*out.glob("frame-*.bin"), out / SESSION_FILE]:
        old.unlink(missing_ok=True)
    documents = []
    files = [out / SESSION_FILE]
    for message, frames in messages:
        document = {**message, "t_s": 0}
        if document["type"] == "session":
            document["folder"] = CAT.parent.relative_to(ROOT).as_posix()
        documents.append(document)
        for frame in frames:
            files.append(out / f"frame-{len(files) - 1:03d}.bin")
            files[-1].write_bytes(frame)
    text = json.dumps(documents, indent=1, sort_keys=True, allow_nan=False, ensure_ascii=False)
    files[0].write_text(text + "\n", encoding="utf-8")
    return files


def main() -> int:
    with tempfile.TemporaryDirectory() as kept:
        files = record(OUT, Path(kept))
    size = sum(file.stat().st_size for file in files)
    print(f"{len(files)} files, {size} bytes in {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
