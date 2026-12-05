"""Measure the time from a change of the craft to the frame of the studio page that shows the
new shape, on a copy of the MiniPOC (the time band of section 8 of
`docs/superpowers/specs/2026-12-01-craft-in-python-design.md`: under 0.5 s).

Run in the environment `studio`, with the page built (`npm --prefix studio/web run build`),
one such run at a time:

    pixi run -e studio python scripts/measure_viewer.py --rough --out FOLDER [--gl software]

The script copies `vessels/minipoc/` into `FOLDER` and changes only that copy. It starts a
headless Chrome (`studio/web/scripts/measure_viewer.mjs`), then the server of the copy under a
memory cap of 6 GB (`systemd-run --user --scope`) on a free port, then opens the page. After
the first picture has its frame, it makes 5 changes of each kind:

- `mass_kg`: a write of `minipoc.params.json` (the set in use);
- `incidence_deg`: a write of `minipoc.params.json`;
- place: the first number of `at_m` of the front file, by a save of the craft file.

Each write is in one step (a temporary file, then a replace). Before each change the script
waits until the page has no picture in work, then 0.5 s more. The time of a change is from the
write (the wall clock of this script, just before the replace) to the first frame that the page
drew after it got `picture` `shape` of the first picture with a higher number
(`performance.timeOrigin` + the mark of the page). The split: the write to `loading`, `loading`
to `shape`, `shape` to the frame. The clock of the page is compared with the clock of this
script at the start and at the end.

`--rough`: the changes of `mass_kg` and `incidence_deg` are writes of the params file, not the
message of a slider (the page has no slider yet). Only this form exists now. `--gl hardware`
(the default): Chrome with the flags of the GPU and of WebGPU; a software rasteriser stops the
run. `--gl software`: Chrome with no flag, for the record under its own name.

The script writes `FOLDER/viewer_times.json` and prints the table. It ends the server and the
browser that it started, by their process ids.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import select
import shutil
import signal
import statistics
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CRAFT = ROOT / "vessels" / "minipoc" / "minipoc.py"
WEB = ROOT / "studio" / "web"
NODE_SCRIPT = WEB / "scripts" / "measure_viewer.mjs"
CAP = ["systemd-run", "--user", "--scope", "-q", "-p", "MemoryMax=6G", "-p", "MemorySwapMax=0"]
"""The memory cap of the server process."""
ADDRESS = re.compile(r"hs studio: (http://127\.0\.0\.1:\d+)$")
START_LIMIT_S = 60.0
"""The time limit for the address line of the server and for the first frame."""
CHANGE_LIMIT_S = 20.0
"""The time limit for the frame of one change, and for a page with no picture in work."""
END_LIMIT_S = 15.0
"""The time that the server and the browser get to end; after it, SIGKILL."""
PAUSE_S = 0.5
"""The time after the page has no picture in work, before the next change."""
CHANGES = 5
"""The changes of each kind."""
BAND_MS = 500.0
"""The time band: the median of each kind must be under it."""
PLACE = "at_m=(0.86759, 0.372125, 0.04861)"
"""The place of the front file in the craft file: the change moves its first number."""
SET = "measure"
"""The name of the set in use in the params file."""


def replaced(path: Path, text: str) -> float:
    """Write `text` into `path` in one step. The result: the wall clock (s) just before the
    replace."""
    temporary = path.with_name(path.name + ".measure.tmp")
    temporary.write_text(text, encoding="utf-8")
    at = time.time()
    os.replace(temporary, path)
    return at


def params_text(values: dict[str, float]) -> str:
    """The params file with one set in use, `values`."""
    return json.dumps({"use": SET, "sets": {SET: values}}, indent=1) + "\n"


def changes(craft: Path) -> list[tuple[str, str, Callable[[], float]]]:
    """Each change in order: its kind, the cause that the server gives, and the function that
    writes it (the result: the wall clock of the write)."""
    params = craft.with_name("minipoc.params.json")
    first = craft.read_text(encoding="utf-8")
    if first.count(PLACE) != 1:
        raise RuntimeError(f"the craft file has {first.count(PLACE)} times {PLACE!r}, not 1")
    found: list[tuple[str, str, Callable[[], float]]] = []
    for k in range(CHANGES):
        found.append(("mass", "param", lambda k=k: replaced(
            params, params_text({"mass_kg": 56.0 + k}))))
    for k in range(CHANGES):
        found.append(("incidence", "param", lambda k=k: replaced(
            params, params_text({"mass_kg": 55.0 + CHANGES, "incidence_deg": 2.5 + 0.5 * k}))))
    for k in range(CHANGES):
        moved = PLACE.replace("0.86759", f"{0.86759 + 0.001 * (k + 1):.5f}")
        found.append(("place", "file", lambda moved=moved: replaced(
            craft, first.replace(PLACE, moved))))
    return found


class Browser:
    """The node script and its page: one JSON command and one JSON answer for each line."""

    def __init__(self, gl: str) -> None:
        self.child = subprocess.Popen(
            ["node", str(NODE_SCRIPT), json.dumps({"gl": gl, "viewport": [1600, 900]})],
            cwd=WEB, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.read(START_LIMIT_S)

    def read(self, limit_s: float) -> dict[str, Any]:
        assert self.child.stdout is not None
        ready, _, _ = select.select([self.child.stdout], [], [], limit_s)
        line = self.child.stdout.readline() if ready else ""
        if not line:
            raise RuntimeError(f"the browser gave no answer in {limit_s:g} s")
        found = json.loads(line)
        if "error" in found:
            raise RuntimeError(f"the browser: {found['error']}")
        return found

    def ask(self, command: dict[str, Any], limit_s: float) -> dict[str, Any]:
        assert self.child.stdin is not None
        self.child.stdin.write(json.dumps(command) + "\n")
        self.child.stdin.flush()
        return self.read(limit_s + 10.0)

    def offset_ms(self) -> dict[str, float]:
        """The clock of the page minus the clock of this script (ms), and the time of the
        question and its answer (ms): the offset is known to half of it."""
        before = time.time()
        page_ms = self.ask({"do": "clock"}, 10.0)["page_ms"]
        after = time.time()
        return {"offset_ms": page_ms - 500.0 * (before + after),
                "round_trip_ms": 1000.0 * (after - before)}

    def end(self) -> None:
        if self.child.poll() is None:
            assert self.child.stdin is not None
            try:
                self.child.stdin.write(json.dumps({"do": "quit"}) + "\n")
                self.child.stdin.close()
                self.child.wait(END_LIMIT_S)
            except (OSError, subprocess.TimeoutExpired):
                os.kill(self.child.pid, signal.SIGKILL)
                self.child.wait()


def start_server(craft: Path) -> tuple[subprocess.Popen[str], str]:
    """The server of `craft` (a copy in the scratch folder) on a free port under the memory cap,
    and its address. `systemd-run --scope` runs the command in its own process, so the pid is
    that of the server. Its entry goes into `server-run` of the scratch folder, not into the run
    folder of the user."""
    run = craft.parent.parent / "server-run"
    server = subprocess.Popen([*CAP, sys.executable, "-m", "hydrosandbox_studio", str(craft),
                               "--no-open", "--port", "0"], stdout=subprocess.PIPE, text=True,
                              env={**os.environ, "HYDROSANDBOX_STUDIO_RUN": str(run)})
    assert server.stdout is not None
    ready, _, _ = select.select([server.stdout], [], [], START_LIMIT_S)
    line = server.stdout.readline().rstrip("\n") if ready else ""
    found = ADDRESS.match(line)
    if found is None:
        end_server(server)
        raise RuntimeError(f"the server gave no address in {START_LIMIT_S:g} s: {line!r}")
    return server, found[1]


def end_server(server: subprocess.Popen[str]) -> None:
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


def machine() -> dict[str, Any]:
    """The load of the machine and of the GPU now."""
    def run(*command: str) -> str:
        try:
            return subprocess.run(command, check=False, capture_output=True, text=True,
                                  timeout=20).stdout
        except (OSError, subprocess.TimeoutExpired) as error:
            return f"not read: {error}"
    return {
        "uptime": run("uptime").strip(),
        "gpu": run("nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.free,"
                   "memory.total", "--format=csv").strip(),
        "gpu_processes": run("nvidia-smi", "--query-compute-apps=pid,process_name,used_memory",
                             "--format=csv").strip(),
    }


def walled(origin: float, mark: float | None) -> float | None:
    """A mark of the page (ms from its time origin) on the wall clock, ms."""
    return None if mark is None else origin + mark


def less(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else a - b


def timed(kind: str, cause: str, write_s: float, answer: dict[str, Any],
          above: int) -> dict[str, Any]:
    """The times of one change (ms): from the write to the frame, and its split."""
    origin = answer["timeOrigin"]
    after = [each for each in answer["pictures"] if each["picture"] > above]
    entry = min(after, key=lambda each: each["picture"]) if after else None
    write = 1000.0 * write_s
    loading = walled(origin, entry and entry["loading_ms"])
    shape = walled(origin, entry and entry["shape_ms"])
    frame = walled(origin, entry and entry["frame_ms"])
    return {"kind": kind, "cause": cause, "picture": entry and entry["picture"],
            "picture_cause": entry and entry["cause"], "timeout": answer["timeout"],
            "total_ms": less(frame, write), "write_to_loading_ms": less(loading, write),
            "loading_to_shape_ms": less(shape, loading), "shape_to_frame_ms": less(frame, shape),
            "errors": answer["errors"]}


def medians(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """For each kind: the median of the total times and the split of the median change. A
    change with no frame gives no median for its kind."""
    found: dict[str, Any] = {}
    for kind in ("mass", "incidence", "place"):
        each = [row for row in rows if row["kind"] == kind]
        totals = [row["total_ms"] for row in each]
        if any(total is None for total in totals):
            found[kind] = {"median_ms": None, "values_ms": totals}
            continue
        middle = sorted(each, key=lambda row: row["total_ms"])[len(each) // 2]
        found[kind] = {"median_ms": statistics.median(totals), "values_ms": totals,
                       "split_ms": {key: middle[key] for key in (
                           "write_to_loading_ms", "loading_to_shape_ms", "shape_to_frame_ms")}}
    return found


def text(value: float | None) -> str:
    return "none" if value is None else f"{value:7.1f}"


def table(result: dict[str, Any]) -> str:
    start, end = result["clock"]
    cold = ", ".join(f"{key[:-3]} {text(value)}" for key, value in result["cold"].items())
    lines = [f"back end {result['view']['backend']}, GL renderer {result['view']['renderer']}",
             (f"clock of the page minus clock of the script: start {start['offset_ms']:+.1f} ms"
              f" (round trip {start['round_trip_ms']:.1f} ms), end {end['offset_ms']:+.1f} ms"
              f" (round trip {end['round_trip_ms']:.1f} ms)"),
             f"cold, from the start of the server (ms): {cold}",
             "", "kind        total  write>loading  loading>shape  shape>frame  picture"]
    for row in result["changes"]:
        lines.append(f"{row['kind']:<9} {text(row['total_ms'])}  {text(row['write_to_loading_ms'])}"
                     f"        {text(row['loading_to_shape_ms'])}        "
                     f"{text(row['shape_to_frame_ms'])}      {row['picture']}")
    lines.append("")
    for kind, each in result["medians"].items():
        median = each["median_ms"]
        if median is None:
            lines.append(f"{kind}: no median, a change has no frame")
            continue
        split = each["split_ms"]
        mark = "ABOVE THE BAND" if median >= BAND_MS else "under the band"
        lines.append(f"{kind}: median {median:.1f} ms ({mark} of {BAND_MS:g} ms); split "
                     f"{split['write_to_loading_ms']:.1f} + {split['loading_to_shape_ms']:.1f}"
                     f" + {split['shape_to_frame_ms']:.1f} ms")
    return "\n".join(lines)


def measure(out: Path, gl: str, result: dict[str, Any]) -> None:
    """Measure on a copy of the craft in `out`; put each result into `result` when it comes,
    so that a run that stops keeps what it found."""
    from hydrosandbox_studio.testing import copied  # pyright: ignore[reportMissingImports]

    shutil.rmtree(out / CRAFT.parent.name, ignore_errors=True)
    craft = copied(CRAFT, out)
    plan = changes(craft)
    result.update({"gl": gl, "machine_before": machine()})
    browser = Browser(gl)
    server: subprocess.Popen[str] | None = None
    try:
        start = time.time()
        server, address = start_server(craft)
        result["server_pid"] = server.pid
        addressed = time.time()
        opened = browser.ask({"do": "open", "url": address + "/",
                              "limit_ms": 1000 * START_LIMIT_S}, START_LIMIT_S)
        if opened["timeout"]:
            raise RuntimeError("the first picture has no frame")
        result["view"] = {key: opened[key] for key in ("backend", "renderer", "adapter")}
        first = min(opened["pictures"], key=lambda each: each["picture"])
        origin = opened["timeOrigin"]
        result["cold"] = {
            "address_ms": 1000.0 * (addressed - start),
            "navigation_ms": origin - 1000.0 * start,
            "shape_ms": less(walled(origin, first["shape_ms"]), 1000.0 * start),
            "frame_ms": less(walled(origin, first["frame_ms"]), 1000.0 * start)}
        result["first_picture"] = first
        result["clock"] = [browser.offset_ms()]
        rows: list[dict[str, Any]] = []
        result["changes"] = rows
        for kind, cause, write in plan:
            idle = browser.ask({"do": "idle", "limit_ms": 1000 * CHANGE_LIMIT_S}, CHANGE_LIMIT_S)
            if idle["timeout"]:
                raise RuntimeError(f"a picture is in work after {CHANGE_LIMIT_S:g} s: "
                                   f"{idle['pictures'][-1]}")
            above = max(each["picture"] for each in idle["pictures"])
            time.sleep(PAUSE_S)
            write_s = write()
            answer = browser.ask({"do": "wait", "above": above,
                                  "limit_ms": 1000 * CHANGE_LIMIT_S}, CHANGE_LIMIT_S)
            rows.append(timed(kind, cause, write_s, answer, above))
            print(f"{kind}: {text(rows[-1]['total_ms'])} ms", flush=True)
        result["clock"].append(browser.offset_ms())
        result["medians"] = medians(rows)
        result["machine_after"] = machine()
    finally:
        browser.end()
        if server is not None:
            end_server(server)


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure the time from a change of the craft "
                                                 "to the frame of the studio page (MiniPOC).")
    parser.add_argument("--out", type=Path, required=True,
                        help="a scratch folder: the copy of the craft and the results")
    parser.add_argument("--rough", action="store_true",
                        help="the params file in place of the message of a slider")
    parser.add_argument("--gl", choices=("hardware", "software"), default="hardware")
    args = parser.parse_args()
    if not args.rough:
        print("the page has no slider yet: give --rough", file=sys.stderr)
        return 2
    out = args.out.resolve()
    if out == ROOT or ROOT / "vessels" in (out, *out.parents):
        print(f"--out {out} is in the repository or under vessels/: give a scratch folder",
              file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {}
    try:
        measure(out, args.gl, result)
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        (out / "viewer_times.json").write_text(json.dumps(result, indent=1) + "\n")
    print(table(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
