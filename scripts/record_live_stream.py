"""The record of a real tap stream for the tests of the live desk (design 13 of
`docs/superpowers/specs/2026-12-16-studio-live-design.md`; the commands of the run that made it:
`docs/validation/studio_live.md` section 4).

Two commands, in the environment `studio`:

    pixi run -e studio python scripts/record_live_stream.py cut <tap record folder>
    pixi run -e studio python scripts/record_live_stream.py page [--check]

`cut` reads the record that a tap wrote (`-p record:=<folder>`: `session.json` with one step,
and `frame-<k>.bin`, `hydrosandbox_studio.tap.record`), keeps the messages of the rule of
`kept`, and writes the server form `studio/server/tests/data/live/minipoc.json`. Its form is
that of `small_stream.json` (a JSON list; each item is `{"message": <a message of the tap>,
"frames": [[numbers], ...]}`, one list for each entry of `arrays`, the numbers of the frame in
the dtype of the entry, little-endian), with one item on each line. A float of an `f4` or an
`f8` frame is written as its float64 value, so the bytes of the frames come back exactly. The
content of a kept message does not change. `cut` gives the counts and the bytes before and
after.

`page` plays the server form through the logic of the server (each message through
`protocol.TapFrames`, then `hydrosandbox_studio.live.Live`, one page queue, the tap linked after
the page) and writes what the page gets into
`studio/web/src/lib/testing/live_minipoc/`, in the form of `record.ts` (`recorded()`):
`session.json` (the steps, each a list of messages) and `frame-<k>.bin`, and `README.md` (the
name and the rule of each step). Each message of the tap is played when the page queue is
empty, so the page gets each message (a fast page; no newest message replaces one that
waits). Before each `live_reply` of the stream the page sends the command of that reply (the
ids of the server count from 1 in the order of the commands, as in the run that made the
record). After the stream the tap link ends (the tap of the run ended with SIGTERM). `t_s` and
`since_s` are 0 (the clock of the server is 0): two runs give the same bytes. The record holds
the live messages only: a test plays it after the record `minipoc` (which ends with the
`live_link` "no tap" and the `live_tree` of a page that opens with no tap).

`--check` writes nothing; the exit code is 1 when a file of the page record would change.

The `run_file` of each `live_run` (and its row "run file") is the absolute path of the run file
on the machine of the recording (a folder in `~/claude-scratch/`). It is a text of the record,
not a path to read: no test may depend on its value or on the existence of that path.

The top level imports no module of the studio server, no anyio and no core (the default
environment, which checks the types of this script, has neither the server nor anyio).
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SERVER_FORM = ROOT / "studio" / "server" / "tests" / "data" / "live" / "minipoc.json"
"""The cut tap stream, for the tests of the server."""
PAGE_FORM = ROOT / "studio" / "web" / "src" / "lib" / "testing" / "live_minipoc"
"""The page record, for the tests of the page."""
SESSION_FILE = "session.json"
README = "README.md"
FORMS = {"f4": "<f", "f8": "<d", "u4": "<I"}
"""The `struct` form of one number of each dtype of an array entry (protocol 6)."""
POSE_EVERY = 4
"""In a stretch of the state running, the cut keeps one `live_pose` in this count (no source: it
keeps about 10 poses for each second of sim time of the 40 that the tap sent, and the record
below 3 MB)."""
COMMAND_STEPS = 4
"""The steps of the command `step` of the run (`docs/validation/studio_live.md` section 4). The
page gets only the reply, so the count does not change the page record."""
STEP_NAMES = ("no plant", "waiting", "running", "paused", "step 4", "resumed", "running again",
              "reset", "waiting in epoch 1", "running in epoch 1", "stale", "no tap")
"""The names of the steps of the page record, in their order (`LIVE_MINIPOC_STEPS` of
`record.ts` has the same names). `steps` gives the steps by its rule; the names are for the
record of section 4."""

Item = tuple[dict[str, Any], list[bytes]]


# The tap record and the server form


def read_tap(folder: Path) -> list[Item]:
    """The messages of the tap record in `folder`, each with its frames."""
    [messages] = json.loads((folder / SESSION_FILE).read_text(encoding="utf-8"))
    items: list[Item] = []
    next_frame = 0
    for message in messages:
        frames = []
        for _ in message.get("arrays", ()):
            frames.append((folder / f"frame-{next_frame:03d}.bin").read_bytes())
            next_frame += 1
        items.append((message, frames))
    return items


def kept(items: Sequence[Item]) -> list[int]:
    """The indexes of the messages that the cut keeps: each message that is not a `live_pose`;
    each `live_pose` outside the state running (waiting, paused, the step of a pause, stale);
    and in each stretch of the state running (from a `live_link` running to the next
    `live_link`) the first pose, the last pose and each `POSE_EVERY`-th pose from the first."""
    state: str | None = None
    stretch: list[int] = []
    out: list[int] = []

    def end_stretch() -> None:
        if stretch:
            out.extend(index for k, index in enumerate(stretch)
                       if k % POSE_EVERY == 0 or k == len(stretch) - 1)
            stretch.clear()

    for index, (message, _) in enumerate(items):
        kind = message["type"]
        if kind == "live_link":
            end_stretch()
            state = message["state"]
        if kind == "live_pose" and state == "running":
            stretch.append(index)
        else:
            out.append(index)
    end_stretch()
    return sorted(out)


def numbers(entry: dict[str, Any], frame: bytes) -> list[float | int]:
    """The numbers of `frame`, of the dtype of the array entry `entry`."""
    form = FORMS[entry["dtype"]]
    return [value for (value,) in struct.iter_unpack(form, frame)]


def packed(entry: dict[str, Any], values: Sequence[float | int]) -> bytes:
    """The frame of the numbers `values`, of the dtype of the array entry `entry`."""
    return b"".join(struct.pack(FORMS[entry["dtype"]], value) for value in values)


def server_text(items: Sequence[Item]) -> str:
    """The text of the server form of `items` (module docstring)."""
    lines = [json.dumps({"message": message,
                         "frames": [numbers(entry, frame)
                                    for entry, frame in zip(message.get("arrays", ()), frames,
                                                            strict=True)]},
                        separators=(",", ":"), allow_nan=False, ensure_ascii=False)
             for message, frames in items]
    return "[\n" + ",\n".join(lines) + "\n]\n"


def read_server(path: Path = SERVER_FORM) -> list[Item]:
    """The items of the server form in `path`, each as (message, frames)."""
    return [(item["message"], [packed(entry, values) for entry, values in
                               zip(item["message"].get("arrays", ()), item["frames"],
                                   strict=True)])
            for item in json.loads(path.read_text(encoding="utf-8"))]


def counts(items: Sequence[Item]) -> dict[str, tuple[int, int]]:
    """For each type: the count of messages and their bytes (the JSON text of the record and
    the frames)."""
    found: Counter[str] = Counter()
    size: Counter[str] = Counter()
    for message, frames in items:
        found[message["type"]] += 1
        size[message["type"]] += (len(json.dumps(message, indent=1, ensure_ascii=False))
                                  + sum(map(len, frames)))
    return {kind: (found[kind], size[kind]) for kind in sorted(found)}


# The page record


def steps(items: Sequence[Item]) -> list[int]:
    """The index of the first message of each step of `items`. A step starts at the first
    message, at a `live_link` whose state is not the state of the last `live_link`, at the
    first message of a new epoch (a `live_run`, `live_pose` or `live_samples` whose epoch is not
    the epoch of the last of these: a reset), and at the first
    `live_pose` of a stretch of the state paused whose step is above the step of the pose
    before it in that stretch (the first pose of a command step)."""
    starts = [0]
    state: str | None = None
    epoch: int | None = None
    step: int | None = None
    stepped = False
    for index, (message, _) in enumerate(items):
        kind = message["type"]
        new = False
        if "epoch" in message:
            new = epoch is not None and message["epoch"] != epoch
            epoch = message["epoch"]
        if kind == "live_link":
            new = state is not None and message["state"] != state
            if message["state"] != state:
                stepped, step = False, None
            state = message["state"]
        elif kind == "live_pose":
            rose = (state == "paused" and not stepped and step is not None
                    and message["step"] > step)
            stepped = stepped or rose
            new = new or rose
            step = message["step"]
        if new and index > 0:
            starts.append(index)
    return starts


async def _played(items: Sequence[Item]) -> list[list[Item]]:
    import anyio  # pyright: ignore[reportMissingImports]
    from hydrosandbox_studio.live import Live  # pyright: ignore[reportMissingImports]
    from hydrosandbox_studio.protocol import TapFrames  # pyright: ignore[reportMissingImports]

    got: list[Item] = []

    async def page(header: dict[str, Any], frames: list[bytes]) -> None:
        got.append((header, list(frames)))

    async def tap(header: dict[str, Any], frames: list[bytes]) -> None:
        return None

    def failed(error: Exception) -> None:
        raise RuntimeError(f"the page queue failed: {error}")

    live = Live(lambda: 0.0)
    queue = live.open_page(page, limit_s=60.0, failed=failed)
    starts = set(steps(items))
    out: list[list[Item]] = []
    async with anyio.create_task_group() as group:
        group.start_soon(queue.run)
        if not live.open_tap(tap, limit_s=60.0, failed=failed):
            raise RuntimeError("a tap is linked already")
        live.start_tap(tap, [])
        joined = TapFrames()
        for index, (raw, raw_frames) in enumerate(items):
            # as the server reads a tap: the message as `tap_message` gives it, with its frames
            found = joined.take(json.dumps(raw))
            for frame in raw_frames:
                found = joined.take(None, frame)
            if found is None:
                raise RuntimeError(f"the message {index} ({raw['type']}) fails the check of "
                                   "a tap message")
            message, frames = found
            if index in starts:
                out.append([])
            if message["type"] == "live_reply":
                live.command(queue, {"type": "live_command", "id": message["id"],
                                     "action": message["action"],
                                     "steps": COMMAND_STEPS if message["action"] == "step"
                                     else None})
            live.take(message, frames)
            await anyio.wait_all_tasks_blocked()
            out[-1] += got
            got.clear()
        out.append([])
        live.close_tap()  # the tap of the run ended (SIGTERM)
        await anyio.wait_all_tasks_blocked()
        out[-1] += got
        queue.close()
        group.cancel_scope.cancel()
    return out


def played(items: Sequence[Item]) -> list[list[Item]]:
    """What one page gets in each step when `items` is played through the server (module
    docstring); the last step is the end of the tap link."""
    import anyio  # pyright: ignore[reportMissingImports]

    return anyio.run(_played, items)


def page_files(items: Sequence[Item]) -> dict[str, bytes]:
    """The files of the page record of `items` (by file name)."""
    documents = played(items)
    if len(documents) != len(STEP_NAMES):
        raise RuntimeError(f"the record has {len(documents)} steps and STEP_NAMES has "
                           f"{len(STEP_NAMES)}: name the steps again")
    files: dict[str, bytes] = {}
    for step in documents:
        for _, frames in step:
            for frame in frames:
                files[f"frame-{len(files):03d}.bin"] = frame
    text = json.dumps([[header for header, _ in step] for step in documents], indent=1,
                      allow_nan=False, ensure_ascii=False)
    return {SESSION_FILE: (text + "\n").encode("utf-8"), README: readme(documents).encode(),
            **files}


def readme(documents: Sequence[Sequence[Item]]) -> str:
    """The text of `README.md` of the page record: the name and the content of each step."""
    lines = [
        "# The record `live_minipoc`",
        "",
        "What one page gets from the studio server while a real tap reads the MiniPOC loop",
        "(`controller:=trim`, realtime). Made by `scripts/record_live_stream.py page` from",
        "`studio/server/tests/data/live/minipoc.json`; the run and the cut are in",
        "`docs/validation/studio_live.md` section 4. Do not change a file by hand: make it again.",
        "",
        "Play it after the record `minipoc` (it ends with the `live_link` \"no tap\" of a page",
        "that opened with no tap). `t_s` and `since_s` are 0. A step starts at a new state of",
        "the link, at a new epoch, and at the first pose of the command step while paused",
        "(`steps` of the script); the tap link ends after the last step of the stream.",
        "",
        "| Step | Name | Messages | States of `live_link` | Epochs and sim time of the poses |",
        "| --- | --- | --- | --- | --- |",
    ]
    for number, (name, step) in enumerate(zip(STEP_NAMES, documents, strict=True), 1):
        found = Counter(header["type"] for header, _ in step)
        text = ", ".join(f"{found[kind]} {kind}" for kind in sorted(found))
        states = ", ".join(dict.fromkeys(
            f"{header['state']}" + (f" ({header['note']})" if header["note"] else "")
            for header, _ in step if header["type"] == "live_link")) or "-"
        poses = [header for header, _ in step if header["type"] == "live_pose"]
        span = (", ".join(sorted({f"epoch {pose['epoch']}" for pose in poses}))
                + f": {poses[0]['time_s']:.3f} to {poses[-1]['time_s']:.3f} s") if poses else "-"
        lines.append(f"| {number} | {name} | {text} | {states} | {span} |")
    return "\n".join(lines) + "\n"


def changed(files: dict[str, bytes]) -> list[str]:
    """The files of the page record that `files` would write, change or remove."""
    old = {path.name for path in PAGE_FORM.glob("frame-*.bin")}
    old |= {each for each in (SESSION_FILE, README) if (PAGE_FORM / each).is_file()}
    return sorted(each for each in old | set(files) if each not in files or each not in old
                  or (PAGE_FORM / each).read_bytes() != files[each])


def write_page(files: dict[str, bytes]) -> None:
    """Write the page record: its files, and no other `frame-*.bin`."""
    PAGE_FORM.mkdir(parents=True, exist_ok=True)
    for old in PAGE_FORM.glob("frame-*.bin"):
        if old.name not in files:
            old.unlink()
    for each, data in files.items():
        (PAGE_FORM / each).write_bytes(data)


def _table(found: dict[str, tuple[int, int]]) -> str:
    total = (sum(count for count, _ in found.values()), sum(size for _, size in found.values()))
    return "\n".join(f"  {kind:18s} {count:5d} messages {size:9d} bytes"
                     for kind, (count, size) in [*found.items(), ("all", total)])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The record of a real tap stream.")
    commands = parser.add_subparsers(dest="command", required=True)
    cut = commands.add_parser("cut", help="cut a tap record and write the server form")
    cut.add_argument("folder", type=Path, help="the folder of the tap record")
    page = commands.add_parser("page", help="write the page record from the server form")
    page.add_argument("--check", action="store_true",
                      help="write nothing; exit code 1 when a file would change")
    args = parser.parse_args(argv)
    if args.command == "cut":
        items = read_tap(args.folder)
        out = [items[index] for index in kept(items)]
        text = server_text(out)
        SERVER_FORM.write_text(text, encoding="utf-8")
        print(f"the tap record ({args.folder}):\n{_table(counts(items))}")
        print(f"after the cut:\n{_table(counts(out))}")
        print(f"{SERVER_FORM.relative_to(ROOT)}: {len(text.encode())} bytes")
        return 0
    files = page_files(read_server())
    different = changed(files)
    if not args.check:
        write_page(files)
    size = sum(len(data) for data in files.values())
    print(f"{PAGE_FORM.relative_to(ROOT)}: {len(files)} files, {size} bytes, "
          f"{len(different)} changed")
    if args.check and different:
        print("not current: " + ", ".join(different[:10]) + (" ..." if len(different) > 10
                                                              else ""))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
