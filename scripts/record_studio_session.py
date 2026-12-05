"""Record the sessions of the tests of the studio page, from the real studio server.

Run in the environment `studio`:

    pixi run -e studio python scripts/record_studio_session.py [--check] [--scratch FOLDER]
        [small] [minipoc]

With no name it records each craft of `STORIES`. For each craft it copies the folder of the
craft file into a temporary folder under `--scratch FOLDER` (default `build/records/` of the
repository, which git ignores; not the temporary folder of the system, which can be a RAM disk;
no file is written under `vessels/` or `studio/server/`), starts the server on the copy
(`python -m hydrosandbox_studio <copy> --no-open --port 0`, a free port), plays the story of
the craft through a websocket, ends the server by its process id and writes to
`studio/web/src/lib/testing/<name>/`:

- `session.json`: the steps of the story, each a list of the messages of the server, in their
  order;
- `frame-<k>.bin`: the binary frame `k` of the record (from 000), in the order of the frames.
  The frames of a message come after it, one for each item of its `arrays`.

The first step is the open: a first link waits for picture 1 and closes, then a second link
gets the held messages of the server in their order (as a page that opens late), up to the last
`part` that the held `scene` names (or up to the `scene` when it names no drawn part). With no
craft (a story whose load fails at the open) the held messages are `picture` `failed`, `error`
and `params`: the step ends at that `params`. The held order sends `solve`, `lattice`,
`reference`, `source`, `results` and `job` after the parts: when the server runs the jobs of a
picture, the first link must wait for `picture` `complete` and the held step must end after
those messages, else the step has a part of them that depends on the time. Each
next step changes the craft file of the copy (one write in one step) and takes the messages of
the second link up to the next picture with the state that the step gives. In a record `t_s`
is 0 and the folder of the copy is `/record/<name>`. Two runs give the same bytes.

`--check` writes nothing; the exit code is 1 when a file of a record would change.

The top level imports no module of the core: the server and its worker import it.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import select
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / "build" / "records"
"""The default folder of the copies (git ignores `build/`)."""
TESTING = ROOT / "studio" / "web" / "src" / "lib" / "testing"
SESSION_FILE = "session.json"
PROTOCOL = 5
ADDRESS = re.compile(r"hs studio: (http://127\.0\.0\.1:\d+)$")
LIMIT_S = 60.0
"""The longest wait for the address line of the server and for the end of a step."""
END_LIMIT_S = 15.0
"""The longest wait for the end of the server after SIGINT (then SIGKILL)."""

Message = tuple[dict[str, Any], list[bytes]]


@dataclass(frozen=True)
class Step:
    """One step of a story. `change(text, first)` gives the new text of the craft file from the
    text before the step and the first text (None: no change). The step ends at the next
    `picture` with the state `end`."""

    name: str
    change: Callable[[str, str], str] | None
    end: str


def _replaced(old: str, new: str) -> Callable[[str, str], str]:
    def change(text: str, first: str) -> str:
        if text.count(old) != 1:
            raise RuntimeError(f"the craft file does not hold {old!r} one time")
        return text.replace(old, new)

    return change


SMALL_STORY = (
    Step("open", None, "shape"),
    Step("the body mass 13", _replaced('p.number("mass_kg", 12.0', 'p.number("mass_kg", 13.0'),
         "shape"),
    Step("the axis of the joint rake as two numbers",
         _replaced("(0.0, 0.0, 0.3), (0.0, 1.0, 0.0)", "(0.0, 0.0, 0.3), (0.0, 1.0)"), "failed"),
    Step("the first text again", lambda text, first: first, "shape"),
)
MINIPOC_STORY = (Step("open", None, "shape"),)

STORIES: dict[str, tuple[Path, tuple[Step, ...]]] = {
    "small": (ROOT / "studio" / "server" / "tests" / "data" / "small" / "small.py", SMALL_STORY),
    "minipoc": (ROOT / "vessels" / "minipoc" / "minipoc.py", MINIPOC_STORY),
}
"""The crafts of the records, by the name of their folder in `TESTING`: the craft file and the
story. A later step goes at the end of a story."""


def record(name: str, scratch: Path) -> dict[str, bytes]:
    """The files of the record `name` (by file name), from its story played on a copy of the
    folder of its craft file in `scratch`."""
    from hydrosandbox_studio.testing import copied  # pyright: ignore[reportMissingImports]

    craft_file, story = STORIES[name]
    copy = copied(craft_file, scratch).resolve()
    folder, shown = str(copy.parent), f"/record/{name}"
    files: dict[str, bytes] = {}
    documents = []
    for messages in played(copy, story):
        step = []
        for header, frames in messages:
            step.append(_cleaned({**header, "t_s": 0}, folder, shown))
            for frame in frames:
                files[f"frame-{len(files):03d}.bin"] = frame
        documents.append(step)
    text = json.dumps(documents, indent=1, allow_nan=False, ensure_ascii=False)
    return {SESSION_FILE: (text + "\n").encode("utf-8"), **files}


def played(craft_file: Path, story: Sequence[Step]) -> list[list[Message]]:
    """The messages of each step of `story` on a server of `craft_file` that this function
    starts and ends."""
    from hydrosandbox_studio.testing import saved  # pyright: ignore[reportMissingImports]
    from websockets.sync.client import connect  # pyright: ignore[reportMissingImports]

    first = craft_file.read_text(encoding="utf-8")
    server = subprocess.Popen([sys.executable, "-m", "hydrosandbox_studio", str(craft_file),
                               "--no-open", "--port", "0"], stdout=subprocess.PIPE, text=True)
    try:
        url = _address(server).replace("http://", "ws://") + "/ws"
        open_text = json.dumps({"type": "open", "protocol": PROTOCOL})
        with connect(url, max_size=None) as early:
            early.send(open_text)
            _until(early, lambda m: m["type"] == "picture" and m["state"] == story[0].end)
        with connect(url, max_size=None) as ws:
            ws.send(open_text)
            steps = [_held(ws)]
            number = max(m["picture"] for m, _ in steps[0] if m["type"] == "picture")
            text = first
            for step in story[1:]:
                if step.change is not None:
                    text = step.change(text, first)
                    saved(craft_file, text)
                steps.append(_until(ws, lambda m, n=number, end=step.end: (
                    m["type"] == "picture" and m["picture"] > n and m["state"] == end)))
                number = steps[-1][-1][0]["picture"]
        return steps
    finally:
        _end(server)


def _address(server: subprocess.Popen[str]) -> str:
    assert server.stdout is not None
    ready, _, _ = select.select([server.stdout], [], [], LIMIT_S)
    line = server.stdout.readline().rstrip("\n") if ready else ""
    found = ADDRESS.match(line)
    if found is None:
        raise RuntimeError(f"the server gave no address in {LIMIT_S:g} s: {line!r}")
    return found[1]


def _message(ws: Any, timeout: float) -> Message:
    header = json.loads(ws.recv(timeout=timeout))
    return header, [ws.recv(timeout=timeout) for _ in header.get("arrays", ())]


def _until(ws: Any, done: Callable[[dict[str, Any]], bool]) -> list[Message]:
    """The messages of `ws` up to the first one for which `done` is true."""
    got: list[Message] = []
    end = time.monotonic() + LIMIT_S
    while True:
        got.append(_message(ws, max(0.0, end - time.monotonic())))
        header = got[-1][0]
        if header["type"] == "error" and header["kind"] == "InternalError":
            raise RuntimeError(f"a fault of the server: {header['message']}")
        if done(header):
            return got


def _held(ws: Any) -> list[Message]:
    """The held messages of a new link `ws`: up to the last `part` that the `scene` names with a
    digest (a drawn part), or up to the `scene` when it names no drawn part. With a failed
    picture and no craft (a load that failed at the open: no scene comes), up to the `params`
    of the failed load (the held order: `picture`, `error`, `params`)."""
    wanted: set[str] | None = None
    failed = crafted = False

    def done(header: dict[str, Any]) -> bool:
        nonlocal wanted, failed, crafted
        kind = header["type"]
        if kind == "scene":
            wanted = {part["name"] for part in header["parts"] if part["digest"] is not None}
        elif kind == "part" and wanted is not None:
            wanted.discard(header["name"])
        elif kind == "picture":
            failed = header["state"] == "failed"
        elif kind == "craft":
            crafted = True
        elif kind == "params" and failed and not crafted:
            return True
        return wanted is not None and not wanted

    return _until(ws, done)


def _end(server: subprocess.Popen[str]) -> None:
    """End the server by its process id: SIGINT, then SIGKILL after `END_LIMIT_S`."""
    if server.poll() is None:
        os.kill(server.pid, signal.SIGINT)
        try:
            server.wait(END_LIMIT_S)
        except subprocess.TimeoutExpired:
            os.kill(server.pid, signal.SIGKILL)
            server.wait()
    if server.stdout is not None:
        server.stdout.close()


def _cleaned(value: Any, folder: str, shown: str) -> Any:
    """`value` with `folder` replaced by `shown` in each text."""
    if isinstance(value, str):
        return value.replace(folder, shown)
    if isinstance(value, list):
        return [_cleaned(each, folder, shown) for each in value]
    if isinstance(value, dict):
        return {key: _cleaned(each, folder, shown) for key, each in value.items()}
    return value


def changed(name: str, files: dict[str, bytes]) -> list[str]:
    """The files of the folder of the record `name` that `files` would write, change or
    remove."""
    out = TESTING / name
    old = {path.name for path in out.glob("frame-*.bin")}
    old |= {each for each in (SESSION_FILE, "craft.json") if (out / each).is_file()}
    return sorted(each for each in old | set(files) if each not in files or each not in old
                  or (out / each).read_bytes() != files[each])


def write(name: str, files: dict[str, bytes]) -> None:
    """Write the record `name`: its files, and no other `frame-*.bin` or `craft.json`."""
    out = TESTING / name
    out.mkdir(parents=True, exist_ok=True)
    for old in [*out.glob("frame-*.bin"), out / "craft.json"]:
        if old.name not in files:
            old.unlink(missing_ok=True)
    for each, data in files.items():
        (out / each).write_bytes(data)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record the sessions of the studio page.")
    parser.add_argument("--check", action="store_true",
                        help="write nothing; exit code 1 when a file would change")
    parser.add_argument("--scratch", type=Path, default=SCRATCH, metavar="FOLDER",
                        help="the folder of the copies of the craft folders "
                             f"(default: {SCRATCH.relative_to(ROOT)}/)")
    parser.add_argument("names", nargs="*", help=f"the records (default: {', '.join(STORIES)})")
    args = parser.parse_args(argv)
    unknown = [name for name in args.names if name not in STORIES]
    if unknown:
        parser.error(f"no record {', '.join(unknown)}: give {' or '.join(STORIES)}")
    stale = []
    args.scratch.mkdir(parents=True, exist_ok=True)
    for name in args.names or list(STORIES):
        with tempfile.TemporaryDirectory(prefix=f"record-{name}-", dir=args.scratch) as scratch:
            files = record(name, Path(scratch))
        different = changed(name, files)
        stale += [f"{name}/{each}" for each in different]
        if not args.check:
            write(name, files)
        size = sum(len(data) for data in files.values())
        print(f"{name}: {len(files)} files, {size} bytes, {len(different)} changed")
    if args.check and stale:
        print("not current: " + ", ".join(stale[:10]) + (" ..." if len(stale) > 10 else ""))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
