"""Measure the time from a change of the craft to the frame of the studio page that shows the
new shape, on a copy of the MiniPOC (the time band of section 8 of
`docs/superpowers/specs/2026-12-01-craft-in-python-design.md`: a median under 0.5 s).

Run in the environment `studio`, with the page built (`pixi run -e studio build-page`), one
such run at a time, under a memory cap:

    pixi run -e studio python scripts/measure_viewer.py --out FOLDER [--gl software]
    pixi run -e studio python scripts/measure_viewer.py --mode results --tables STORE --out FOLDER
    pixi run -e studio python scripts/measure_viewer.py --mode open --craft CRAFT.py \\
        --kept FOLDER --out FOLDER

The script copies the folder of the craft into `FOLDER` and changes only that copy. It starts a
headless Chrome (`studio/web/scripts/measure_viewer.mjs`), then the server of the copy under a
memory cap of 6 GB (`systemd-run --user --scope`) on a free port, with its own run folder
`FOLDER/server-run`, then opens the page.

`--mode gate` (the default): no `--kept`. After the first picture, 5 changes of each kind:

- `mass_kg` and `incidence_deg`: the message of the slider (the page hook
  `__studio.setParam`: the path of the parameters card), timed from the call in the page;
- place: the first number of `at_m` of the front file, by a save of the craft file (one step:
  a temporary file, then a replace), timed from the wall clock of this script just before the
  replace (`performance.timeOrigin` joins the two clocks).

A change ends at the first frame that the page drew after `picture` `shape` of its picture.
The split: the change to `loading`, `loading` to `shape`, `shape` to the frame. Also the time
to the frame after the mesh (`mesh`, no band) and to the next animation frame after the frame
(`next`, a later end for the record). A change is done when the page got `picture`
`complete` of its picture; the next change comes `PAUSE_S` after it. Each change is checked:
its picture has the cause of the change and came after it, no other picture came after it, the
new value or place reached what the page shows, the `part` messages came (none for a change of
the mass; `front_foil` for a change of the incidence or of the place: the part that they move)
and are drawn, and the view is not empty (it has pixels that are not the background). Then one
change by the pointer on the slider and one by the number field (reported apart, not in the
medians). Then, `GPU_WAIT_S` after the last picture, the lines of `nvidia-smi` for the server
and each process under it: none must be there.

At each open, outside each timed window: the share of the view that is not the background with
the parts shown, then with the layers loft and outlines of all parts off (`__studio.layers`),
then with them on again. The craft is drawn when the share with the parts is larger than the
share without them (the references, the grid and the view cube stay in both).

`--mode results`: the server with `--kept` on a new store that holds a copy of the kept drag
tables of `--tables` (its folder `drag_table`). Each of 5 times: a change of `mass_kg` by the
hook starts a picture; when the page got the mark `results running` of that picture, a save of
the place is timed. The page marks of the start and of the end of the job are compared with
the write: the table says how many saves landed while the job `results` ran. On this tree the
job takes a few ms, so a save cannot land inside it: that is a fact for the table, not a
failure. (The check of the kept drag tables, about 0.15 s, is not in the job `results`: after a
change that keeps the mesh it runs after `shape` and before the settle; after a change of the
shape it runs at the end of the mesh job.) Reported only, with its own table.

`--mode open`: two opens of the craft `--craft` with `--kept FOLDER` (empty at the first open):
the time from the start of the server process to the frame of the first picture. Reported only.

The script writes `FOLDER/viewer_times.json` (each result when it comes, also for a run that
stops) and prints one table. It ends the server and the browser that it started, by their
process ids. Exit code 0: each median under the band, each check passed, no console error and
no GPU line; 1: not so (the table says why).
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
import threading
import time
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
"""The time limit for the address line of the server and for the first picture of the
MiniPOC."""
OPEN_LIMIT_S = 300.0
"""The time limit for the first picture of `--mode open` (a craft with solid files can cut them
first)."""
CHANGE_LIMIT_S = 20.0
"""The time limit for the picture of one change."""
END_LIMIT_S = 15.0
"""The time that the server and the browser get to end; after it, SIGKILL."""
PAUSE_S = 0.5
"""The time after `picture` `complete`, before the next change."""
GPU_WAIT_S = 5.0
"""The time after the last picture, before the read of the GPU processes."""
CHANGES = 5
"""The changes of each kind."""
BAND_MS = 500.0
"""The time band: the median of each kind must be under it."""
KINDS = ("mass", "incidence", "place")
CAUSE = {"mass": "param", "incidence": "param", "place": "file", "pointer": "param",
         "field": "param"}
"""The cause that the server gives to the picture of each kind of change."""
PLACE = "at_m=(0.86759, 0.372125, 0.04861)"
"""The place of the front file in the craft file: the change moves its first number."""
FRONT_KEY = "files.assets/front_251017_v4.foil"
"""The thing of the front file in the `craft` message: its placement row shows the place."""
MOVED = "front_foil"
"""The part of the front file whose shape `incidence_deg` and the place change
(`front_parts` of the MiniPOC)."""
RUN_FOLDER = Path(os.environ.get("XDG_RUNTIME_DIR", "/nonexistent")) / "hydrosandbox"
"""The run folder of the user: a server of this script must not write into it."""


def replaced(path: Path, text: str) -> float:
    """Write `text` into `path` in one step. The result: the wall clock (s) just before the
    replace."""
    temporary = path.with_name(path.name + ".measure.tmp")
    temporary.write_text(text, encoding="utf-8")
    at = time.time()
    os.replace(temporary, path)
    return at


def place_x(k: int) -> float:
    """The first number of `at_m` of the front file in the change `k` (from 1)."""
    return round(0.86759 + 0.001 * k, 5)


class Places:
    """The saves of the craft file that move the front file."""

    def __init__(self, craft: Path) -> None:
        self.craft = craft
        self.first = craft.read_text(encoding="utf-8")
        if self.first.count(PLACE) != 1:
            raise RuntimeError(f"the craft file has {self.first.count(PLACE)} times {PLACE!r}, "
                               "not 1")

    def save(self, k: int) -> float:
        """Save the craft file with the place `place_x(k)`. The result: the wall clock of the
        write (s)."""
        return replaced(self.craft, self.first.replace(PLACE, PLACE.replace(
            "0.86759", f"{place_x(k):.5f}")))


class Browser:
    """The node script and its page: one JSON command and one JSON answer for each line. Each
    console error of the page goes into `errors`, with the command of its answer."""

    def __init__(self, gl: str) -> None:
        self.errors: list[dict[str, Any]] = []
        self.child = subprocess.Popen(
            ["node", str(NODE_SCRIPT), json.dumps({"gl": gl, "viewport": [1600, 900]})],
            cwd=WEB, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.read(START_LIMIT_S, "launch")

    def read(self, limit_s: float, what: str) -> dict[str, Any]:
        assert self.child.stdout is not None
        ready, _, _ = select.select([self.child.stdout], [], [], limit_s)
        line = self.child.stdout.readline() if ready else ""
        if not line:
            raise RuntimeError(f"the browser gave no answer to {what} in {limit_s:g} s")
        found = json.loads(line)
        self.errors.extend({"command": what, **each} for each in found.get("errors", []))
        if "error" in found:
            raise RuntimeError(f"the browser, at {what}: {found['error']}")
        return found

    def ask(self, command: dict[str, Any], limit_s: float = 10.0) -> dict[str, Any]:
        assert self.child.stdin is not None
        self.child.stdin.write(json.dumps(command) + "\n")
        self.child.stdin.flush()
        return self.read(limit_s + 10.0, command["do"])

    def offset_ms(self) -> dict[str, float]:
        """The clock of the page minus the clock of this script (ms), and the time of the
        question and its answer (ms): the offset is known to half of it."""
        before = time.time()
        page_ms = self.ask({"do": "clock"})["page_ms"]
        after = time.time()
        return {"offset_ms": page_ms - 500.0 * (before + after),
                "round_trip_ms": 1000.0 * (after - before)}

    def end(self) -> None:
        """Quit the browser. Its last answer has the console errors since the answer before it
        (for example those of the wait for the GPU lines): they go into `errors`."""
        if self.child.poll() is None:
            assert self.child.stdin is not None
            try:
                self.child.stdin.write(json.dumps({"do": "quit"}) + "\n")
                self.child.stdin.flush()
                self.read(END_LIMIT_S, "quit")
                self.child.stdin.close()
                self.child.wait(END_LIMIT_S)
            except (OSError, RuntimeError, subprocess.TimeoutExpired):
                os.kill(self.child.pid, signal.SIGKILL)
                self.child.wait()


def start_server(craft: Path, kept: Path | None = None) -> tuple[subprocess.Popen[str], str]:
    """The server of `craft` (a copy in the scratch folder) on a free port under the memory cap,
    and its address. `systemd-run --scope` runs the command in its own process, so the pid is
    that of the server. Its entry goes into `server-run` of the scratch folder, not into the run
    folder of the user. After the address line, a thread copies the rest of its output into
    `server.log` of the scratch folder (a full pipe would stop the server)."""
    out = craft.parent.parent
    run = out / "server-run"
    server = subprocess.Popen(
        [*CAP, sys.executable, "-m", "hydrosandbox_studio", str(craft), "--no-open", "--port",
         "0", *([] if kept is None else ["--kept", str(kept)])],
        stdout=subprocess.PIPE, text=True,
        env={**os.environ, "HYDROSANDBOX_STUDIO_RUN": str(run)})
    assert server.stdout is not None
    ready, _, _ = select.select([server.stdout], [], [], START_LIMIT_S)
    line = server.stdout.readline().rstrip("\n") if ready else ""
    found = ADDRESS.match(line)
    if found is None:
        end_server(server)
        raise RuntimeError(f"the server gave no address in {START_LIMIT_S:g} s: {line!r}")
    stream = server.stdout

    def drain() -> None:
        with (out / "server.log").open("a", encoding="utf-8") as log:
            for each in stream:
                log.write(each)

    threading.Thread(target=drain, daemon=True).start()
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


def run(*command: str) -> str:
    """The output of `command`, or the words of its fault."""
    try:
        return subprocess.run(command, check=False, capture_output=True, text=True,
                              timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"not read: {error}"


def machine() -> dict[str, Any]:
    """The load of the machine and of the GPU now."""
    return {
        "uptime": run("uptime").strip(),
        "gpu": run("nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.free,"
                   "memory.total", "--format=csv").strip(),
        "gpu_processes": run("nvidia-smi", "--query-compute-apps=pid,process_name,used_memory",
                             "--format=csv").strip(),
    }


def processes(pid: int) -> list[dict[str, Any]]:
    """The process `pid` and each process under it (`pgrep -P`, to the end), with its command
    line."""
    found: list[dict[str, Any]] = []
    todo = [pid]
    while todo:
        each = todo.pop()
        found.append({"pid": each, "command": run("ps", "-o", "args=", "-p", str(each)).strip()})
        todo.extend(int(child) for child in run("pgrep", "-P", str(each)).split())
    return found


def gpu_lines(server: subprocess.Popen[str]) -> dict[str, Any]:
    """The lines of `nvidia-smi --query-compute-apps` of the server and of each process under it
    (the worker, the child of the device while it runs)."""
    tree = processes(server.pid)
    pids = {str(each["pid"]) for each in tree}
    lines = run("nvidia-smi", "--query-compute-apps=pid,used_memory",
                "--format=csv,noheader").strip().splitlines()
    return {"processes": tree, "all_lines": lines,
            "lines": [line for line in lines if line.split(",")[0].strip() in pids]}


def run_folder_state() -> list[str] | None:
    """The names in the run folder of the user, or None when it does not exist."""
    return sorted(each.name for each in RUN_FOLDER.iterdir()) if RUN_FOLDER.is_dir() else None


def wall(origin: float, mark: float | None) -> float | None:
    """A mark of the page (ms from its time origin) on the wall clock, ms."""
    return None if mark is None else origin + mark


def less(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else a - b


def entry_of(answer: dict[str, Any], above: int) -> dict[str, Any] | None:
    """The first picture above `above` in an answer of the browser."""
    after = [each for each in answer["pictures"] if each["picture"] > above]
    return min(after, key=lambda each: each["picture"]) if after else None


def row_of(kind: str, start_wall_ms: float, answer: dict[str, Any],
           entry: dict[str, Any] | None) -> dict[str, Any]:
    """The times of one change (ms, from the change): to the frame, its split, to the mesh, to
    the next animation frame and to `complete`."""
    origin = answer["timeOrigin"]

    def since(key: str) -> float | None:
        return None if entry is None else less(wall(origin, entry[key]), start_wall_ms)

    loading = since("loading_ms")
    shape = since("shape_ms")
    frame = since("frame_ms")
    return {"kind": kind, "picture": entry and entry["picture"],
            "picture_cause": entry and entry["cause"], "files": entry and entry["files"],
            "cause": answer["ended"], "start_wall_ms": start_wall_ms,
            "total_ms": frame, "start_to_loading_ms": loading,
            "loading_to_shape_ms": less(shape, loading), "shape_to_frame_ms": less(frame, shape),
            "scene_ms": since("scene_ms"), "mesh_ms": since("mesh_frame_ms"),
            "next_frame_ms": since("next_frame_ms"), "complete_ms": since("complete_ms"),
            "parts": entry and entry["parts"], "jobs": entry and {
                key: less(wall(origin, value), start_wall_ms)
                for key, value in entry["jobs"].items()},
            "checks": []}


def check(row: dict[str, Any], passed: bool, words: str) -> None:
    """Add a failed check to the row (a check that passed adds nothing)."""
    if not passed:
        row["checks"].append(words)


def checked(row: dict[str, Any], settled: dict[str, Any], view: dict[str, Any] | None,
            value: float | None = None, x: float | None = None) -> None:
    """The checks of one change after its pause (module docstring). `value`: the new value of
    the parameter of the change; `x`: the new first number of the place of the front file."""
    kind, picture = row["kind"], row["picture"]
    shown = settled["shown"]
    check(row, picture is not None, "no picture came")
    if picture is None:
        return
    check(row, row["cause"] == "complete", f"the wait ended by {row['cause']}, not complete")
    check(row, row["picture_cause"] == CAUSE[kind],
          f"the cause of the picture is {row['picture_cause']}, not {CAUSE[kind]}")
    check(row, row["start_to_loading_ms"] is not None and row["start_to_loading_ms"] > 0,
          "the picture did not start after the change")
    # the files of a picture are the outside files that changed; the craft file is not one
    check(row, row["files"] == [], f"the picture names the files {row['files']}")
    newer = [each["picture"] for each in settled["pictures"] if each["picture"] > picture]
    row["above"] = len(newer)
    check(row, not newer, f"{len(newer)} pictures came after the measured one")
    check(row, shown["scene"] == picture,
          f"the page holds the scene of picture {shown['scene']}, not {picture}")
    parts = row["parts"] or []
    if kind in ("mass", "pointer", "field"):
        check(row, not parts, f"a change of the mass sent the parts {parts}")
        got = shown["params"].get("mass_kg")
        check(row, got is not None and shown["body_mass_kg"] == got,
              f"the body mass {shown['body_mass_kg']} kg is not the parameter {got}")
    else:
        # the incidence and the place of the front file move the front foil
        check(row, MOVED in parts, f"no part message of {MOVED} came: {parts}")
        missing = sorted(set(parts) - set(shown["drawnArrays"]))
        check(row, not missing, f"the view does not draw the new arrays of {missing}")
    if value is not None:
        name = "incidence_deg" if kind == "incidence" else "mass_kg"
        check(row, shown["params"].get(name) == value,
              f"{name} of the page is {shown['params'].get(name)}, not {value}")
        field = shown["fields"].get(name)
        check(row, field is not None and float(field) == value,
              f"the number field of {name} shows {field!r}, not {value}")
        if name == "mass_kg":
            check(row, shown["body_mass_kg"] == value,
                  f"the body mass is {shown['body_mass_kg']} kg, not {value}")
    if x is not None:
        rows = shown["rows"].get(FRONT_KEY, [])
        words = f"origin ({x:.6g}, "
        check(row, any(words in each["text"] for each in rows),
              f"no row of {FRONT_KEY} says {words!r}: {rows}")
    if view is not None:  # the view is not empty (the check of the open shows the craft)
        row["view_share"] = view["share"]
        check(row, view["share"] > 0, "the view shows the background only")


def median_of(rows: list[dict[str, Any]], key: str) -> float | None:
    values = [row[key] for row in rows]
    return None if not values or None in values else statistics.median(values)


def kinds_of(rows: list[dict[str, Any]], kinds: tuple[str, ...]) -> dict[str, Any]:
    """For each kind: the times, the median and the split of the median change (a change with
    no frame gives no median for its kind), the median to the mesh and the median of the
    later end minus the frame."""
    found: dict[str, Any] = {}
    for kind in kinds:
        each = [row for row in rows if row["kind"] == kind]
        median = median_of(each, "total_ms")
        later = [{"later_ms": less(row["next_frame_ms"], row["total_ms"])} for row in each]
        found[kind] = {"values_ms": [row["total_ms"] for row in each], "median_ms": median,
                       "mesh_values_ms": [row["mesh_ms"] for row in each],
                       "mesh_median_ms": median_of(each, "mesh_ms"),
                       "next_frame_median_ms": median_of(each, "next_frame_ms"),
                       "later_median_ms": median_of(later, "later_ms")}
        if median is not None:
            middle = sorted(each, key=lambda row: row["total_ms"])[len(each) // 2]
            found[kind]["split_ms"] = {key: middle[key] for key in (
                "start_to_loading_ms", "loading_to_shape_ms", "shape_to_frame_ms")}
    return found


def text(value: float | None, width: int = 7) -> str:
    return f"{'none':>{width}}" if value is None else f"{value:{width}.1f}"


def changes_table(rows: list[dict[str, Any]]) -> list[str]:
    lines = [("kind       pic cause      total  >loading  >shape  >frame    mesh    next  "
              "complete  checks")]
    for row in rows:
        lines.append(
            f"{row['kind']:<10}{row['picture'] or 0:>4} {row['cause']:<9}"
            f"{text(row['total_ms'])}{text(row['start_to_loading_ms'], 10)}"
            f"{text(row['loading_to_shape_ms'], 8)}{text(row['shape_to_frame_ms'], 8)}"
            f"{text(row['mesh_ms'], 8)}{text(row['next_frame_ms'], 8)}"
            f"{text(row['complete_ms'], 10)}  {'; '.join(row['checks']) or 'passed'}")
    return lines


def kinds_table(kinds: dict[str, Any], band: bool) -> list[str]:
    lines = ["kind       times to the frame (ms)                 median    band  verdict"]
    for kind, each in kinds.items():
        values = " ".join(text(value) for value in each["values_ms"])
        median = each["median_ms"]
        verdict = ("miss" if median is None or median >= BAND_MS else "pass") if band else "-"
        lines.append(f"{kind:<10} {values:<40}{text(median, 8)}"
                     f"{f'{BAND_MS:8.0f}' if band else '       -'}  {verdict}")
    for kind, each in kinds.items():
        split = each.get("split_ms")
        if split is not None:
            lines.append(f"{kind}: split of the median change {split['start_to_loading_ms']:.1f}"
                         f" + {split['loading_to_shape_ms']:.1f} + "
                         f"{split['shape_to_frame_ms']:.1f} ms; to the mesh (no band): "
                         f"median {text(each['mesh_median_ms'], 1)} ms of "
                         f"{', '.join(text(v, 1) for v in each['mesh_values_ms'])}; next "
                         f"animation frame: median {text(each['next_frame_median_ms'], 1)} ms, "
                         f"{text(each['later_median_ms'], 1)} ms after the frame")
    return lines


def verdict_lines(result: dict[str, Any], band: bool) -> list[str]:
    """The last lines: what failed. Empty when all passed."""
    failed: list[str] = []
    if band:
        for kind, each in result.get("kinds", {}).items():
            if each["median_ms"] is None or each["median_ms"] >= BAND_MS:
                failed.append(f"{kind}: median {text(each['median_ms'], 1)} ms, not under "
                              f"{BAND_MS:g} ms")
    for row in result.get("changes", []) + result.get("paths", []):
        failed.extend(f"{row['kind']} picture {row['picture']}: {words}"
                      for words in row["checks"])
    for k, each in enumerate(result.get("craft_views", []), 1):
        if not each["hidden"] < min(each["shown"], each["again"]):
            failed.append(f"open {k}: the view with the parts ({each['shown']:.5f}, again "
                          f"{each['again']:.5f}) is not more than the view without them "
                          f"({each['hidden']:.5f}): the craft is not drawn")
    gpu = result.get("gpu")
    if gpu is not None and gpu["lines"]:
        failed.append(f"GPU lines of the server and its processes: {gpu['lines']}")
    failed.extend(f"console error at {each['command']}: {each['text']}"
                  for each in result.get("console_errors", []))
    if result.get("run_folder_after") is not None:
        failed.append(f"{RUN_FOLDER} exists after the run: {result['run_folder_after']}")
    if "error" in result:
        failed.append(f"the run stopped: {result['error']}")
    return failed


def head_lines(result: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    if "view" in result:
        view = result["view"]
        lines.append(f"back end {view['backend']}, GL renderer {view['renderer']}, "
                     f"adapter {view['adapter']}")
    if "clock" in result and len(result["clock"]) == 2:
        start, end = result["clock"]
        lines.append(f"clock of the page minus clock of the script: start "
                     f"{start['offset_ms']:+.2f} ms (round trip {start['round_trip_ms']:.1f} ms), "
                     f"end {end['offset_ms']:+.2f} ms (round trip {end['round_trip_ms']:.1f} ms)")
    for k, cold in enumerate(result.get("cold", []), 1):
        lines.append(f"open {k}, from the start of the server process (ms): " + ", ".join(
            f"{key[:-3]} {text(value, 1)}" for key, value in cold.items()))
    for k, each in enumerate(result.get("craft_views", []), 1):
        lines.append(f"open {k}, share of the view that is not the background: with the parts "
                     f"{each['shown']:.5f}, without them {each['hidden']:.5f}, with them "
                     f"again {each['again']:.5f} (the craft is drawn when the first is more "
                     "than the second; at each change the check is only that the view is not "
                     "empty)")
    return lines


def table(result: dict[str, Any]) -> str:
    mode = result.get("mode")
    lines = head_lines(result)
    if result.get("changes"):
        lines += ["", *changes_table(result["changes"])]
    if result.get("kinds"):
        lines += ["", *kinds_table(result["kinds"], band=mode == "gate")]
    if result.get("paths"):
        lines += ["", "the real controls, one time each (not in the medians):",
                  *changes_table(result["paths"])]
    if result.get("during"):
        during = result["during"]
        inside = sum(1 for each in during if each["inside"])
        took = [each["job_ms"] for each in during if each["job_ms"] is not None]
        lines += ["", "when the timed save came (ms, page marks against the write): "
                  + "; ".join(f"picture {each['picture']}: results running "
                              f"{text(each['running_before_ms'], 1)} before, results ended "
                              f"{text(each['ended_after_ms'], 1)} after"
                              for each in during),
                  f"{inside} of {len(during)} saves landed while the job results ran; the job "
                  f"took {min(took, default=0.0):.1f} to {max(took, default=0.0):.1f} ms "
                  "(page marks)" + ("" if inside else ": a save cannot land inside it on this "
                                    "tree (a fact, not a failure)")]
    gpu = result.get("gpu")
    if gpu is not None:
        lines += ["", f"GPU, {GPU_WAIT_S:g} s after the last picture: processes "
                  + ", ".join(f"{each['pid']} (...{each['command'][-50:]})"
                              for each in gpu["processes"]),
                  f"their lines of nvidia-smi: {gpu['lines'] or 'none'}"]
    lines.append(f"console errors: {len(result.get('console_errors', []))}")
    failed = verdict_lines(result, band=mode == "gate")
    lines += ["", "FAILED: " + " | ".join(failed) if failed else "all passed"]
    return "\n".join(lines)


class Run:
    """One server of a copy of a craft and one page: the common steps of the modes."""

    def __init__(self, browser: Browser, result: dict[str, Any]) -> None:
        self.browser = browser
        self.result = result
        self.server: subprocess.Popen[str] | None = None
        self.origin = 0.0

    def open(self, craft: Path, kept: Path | None, limit_s: float) -> dict[str, Any]:
        """Start the server and open the page; wait until the first picture is done. The
        result: the cold times (ms from the start of the server process)."""
        start = time.time()
        self.server, address = start_server(craft, kept)
        addressed = time.time()
        opened = self.browser.ask({"do": "open", "url": address + "/",
                                   "limit_ms": 1000 * limit_s}, limit_s)
        self.result["view"] = {key: opened[key] for key in ("backend", "renderer", "adapter")}
        self.origin = opened["timeOrigin"]
        first = min(opened["pictures"], key=lambda each: each["picture"], default=None)
        start_ms = 1000.0 * start

        def since(key: str) -> float | None:
            return less(wall(self.origin, first and first[key]), start_ms)

        cold = {"address_ms": 1000.0 * (addressed - start),
                "navigation_ms": self.origin - start_ms, "loading_ms": since("loading_ms"),
                "shape_ms": since("shape_ms"), "frame_ms": since("frame_ms"),
                "mesh_ms": since("mesh_frame_ms"), "complete_ms": since("complete_ms")}
        self.result.setdefault("cold", []).append(cold)
        self.result.setdefault("first_pictures", []).append(first)
        if opened["timeout"]:
            raise RuntimeError(f"the first picture is not done in {limit_s:g} s: {first}")
        # the craft is drawn: the view with the parts against the view without them (module
        # docstring), after the cold times and before each timed change
        shares = self.browser.ask({"do": "craft"}, 30.0)
        self.result.setdefault("craft_views", []).append(
            {key: shares[key] for key in ("shown", "hidden", "again")})
        return cold

    def settle(self, rows: tuple[str, ...] = ()) -> dict[str, Any]:
        """Wait until the newest picture is done, then `PAUSE_S`; what the page shows then."""
        settled = self.browser.ask({"do": "settle", "pause_ms": 1000 * PAUSE_S,
                                    "limit_ms": 1000 * CHANGE_LIMIT_S, "rows": list(rows)},
                                   CHANGE_LIMIT_S + PAUSE_S)
        if settled["timeout"]:
            raise RuntimeError(f"a picture is not done after {CHANGE_LIMIT_S:g} s: "
                               f"{settled['pictures'][-1]}")
        return settled

    def newest(self, settled: dict[str, Any]) -> int:
        return max(each["picture"] for each in settled["pictures"])

    def wait(self, above: int) -> dict[str, Any]:
        return self.browser.ask({"do": "wait", "above": above,
                                 "limit_ms": 1000 * CHANGE_LIMIT_S}, CHANGE_LIMIT_S)

    def view(self) -> dict[str, Any]:
        return self.browser.ask({"do": "view"}, 30.0)

    def gpu(self) -> None:
        """The GPU lines, `GPU_WAIT_S` after the last picture."""
        time.sleep(GPU_WAIT_S)
        assert self.server is not None
        self.result["gpu"] = gpu_lines(self.server)

    def end(self) -> None:
        if self.server is not None:
            end_server(self.server)
            self.server = None


def gate(run_: Run, craft: Path, result: dict[str, Any]) -> None:
    """The gate: 5 changes of each kind, then the two real controls, then the GPU lines."""
    places = Places(craft)
    run_.open(craft, None, START_LIMIT_S)
    result["clock"] = [run_.browser.offset_ms()]
    settled = run_.settle()
    rows: list[dict[str, Any]] = []
    result["changes"] = rows
    plan: list[tuple[str, float]] = [
        *(("mass", 56.0 + k) for k in range(CHANGES)),
        *(("incidence", 2.5 + 0.5 * k) for k in range(CHANGES)),
        *(("place", k + 1) for k in range(CHANGES))]
    for kind, value in plan:
        above = run_.newest(settled)
        if kind == "place":
            start_ms = 1000.0 * places.save(int(value))
        else:
            name = "mass_kg" if kind == "mass" else "incidence_deg"
            at_ms = run_.browser.ask({"do": "set", "name": name, "value": value})["at_ms"]
            start_ms = run_.origin + at_ms
        answer = run_.wait(above)
        row = row_of(kind, start_ms, answer, entry_of(answer, above))
        settled = run_.settle((FRONT_KEY,))
        checked(row, settled, run_.view(), value=None if kind == "place" else value,
                x=place_x(int(value)) if kind == "place" else None)
        rows.append(row)
        print(f"{kind}: {text(row['total_ms'])} ms {'; '.join(row['checks'])}", flush=True)
    result["kinds"] = kinds_of(rows, KINDS)
    # the real controls of the card: the pointer on the slider, then the number field
    paths: list[dict[str, Any]] = []
    result["paths"] = paths
    for kind, command in (("pointer", {"do": "slider", "name": "mass_kg", "fraction": 0.25}),
                          ("field", {"do": "field", "name": "mass_kg", "text": "61"})):
        above = run_.newest(settled)
        before = settled["shown"]["params"].get("mass_kg")
        at_ms = run_.browser.ask(command)["at_ms"]
        answer = run_.wait(above)
        row = row_of(kind, run_.origin + at_ms, answer, entry_of(answer, above))
        settled = run_.settle()
        checked(row, settled, run_.view(), value=61.0 if kind == "field" else None)
        after = settled["shown"]["params"].get("mass_kg")
        row["value"] = after
        check(row, after != before, f"mass_kg stayed {before}")
        paths.append(row)
        print(f"{kind}: {text(row['total_ms'])} ms, mass_kg {before} to {after}", flush=True)
    result["clock"].append(run_.browser.offset_ms())
    run_.gpu()


def during_results(run_: Run, craft: Path, kept: Path, result: dict[str, Any]) -> None:
    """5 saves, each when the page got the mark `results running` of the picture before it.
    Each says if it landed while the job ran; a save after the end of the job is not a
    failure (module docstring)."""
    places = Places(craft)
    run_.open(craft, kept, START_LIMIT_S)
    result["clock"] = [run_.browser.offset_ms()]
    settled = run_.settle()
    rows: list[dict[str, Any]] = []
    during: list[dict[str, Any]] = []
    result["changes"] = rows
    result["during"] = during
    for k in range(CHANGES):
        above = run_.newest(settled)
        # a change of the mass starts the picture whose `results` runs. The job `results` takes
        # a few ms. The check of the kept drag tables (about 0.15 s) is not in it: after a
        # change that keeps the mesh (the mass) it runs after `shape` and before the settle;
        # after a change of the shape it runs at the end of the mesh job.
        trigger_ms = run_.browser.ask({"do": "set", "name": "mass_kg", "value": 56.0 + k})[
            "at_ms"]
        running = run_.browser.ask({"do": "job", "above": above, "job": "results running",
                                    "limit_ms": 1000 * CHANGE_LIMIT_S}, CHANGE_LIMIT_S)
        start_ms = 1000.0 * places.save(k + 1)
        if running["timeout"]:
            raise RuntimeError("no job results ran in the picture of a save")
        first = next(each for each in sorted(running["pictures"], key=lambda e: e["picture"])
                     if each["picture"] > above and "results running" in each["jobs"])
        answer = run_.wait(first["picture"])
        row = row_of("place", start_ms, answer, entry_of(answer, first["picture"]))
        settled = run_.settle((FRONT_KEY,))
        checked(row, settled, run_.view(), x=place_x(k + 1))
        then = next(each for each in settled["pictures"] if each["picture"] == first["picture"])
        ended = [value for key, value in then["jobs"].items()
                 if key in ("results done", "results failed", "results stopped")]
        landed = {"picture": first["picture"],
                  "running_before_ms": less(start_ms, wall(run_.origin,
                                                           then["jobs"]["results running"])),
                  "ended_after_ms": less(wall(run_.origin, min(ended)), start_ms)
                  if ended else None,
                  "job_ms": less(min(ended), then["jobs"]["results running"])
                  if ended else None, "jobs": then["jobs"],
                  "trigger_wall_ms": wall(run_.origin, trigger_ms), "trigger": then}
        # inside: the page got `results running` before the save and the end of the job after
        landed["inside"] = all(value is not None and value > 0 for value in (
            landed["running_before_ms"], landed["ended_after_ms"]))
        during.append(landed)
        rows.append(row)
        print(f"place during results: {text(row['total_ms'])} ms {'; '.join(row['checks'])}",
              flush=True)
    result["kinds"] = kinds_of(rows, ("place",))
    result["clock"].append(run_.browser.offset_ms())
    run_.gpu()


def opens(run_: Run, craft: Path, kept: Path, result: dict[str, Any]) -> None:
    """Two opens of the craft with `--kept`: the cold times of each."""
    for k in range(2):
        cold = run_.open(craft, kept, OPEN_LIMIT_S)
        run_.result.setdefault("views", []).append(run_.view())
        print(f"open {k + 1}: frame {text(cold['frame_ms'], 1)} ms, complete "
              f"{text(cold['complete_ms'], 1)} ms", flush=True)
        if k == 1:
            run_.gpu()
        run_.end()
    result["kept_after"] = sorted(str(path.relative_to(kept)) for path in kept.rglob("*"))


def measure(args: argparse.Namespace, out: Path, result: dict[str, Any]) -> None:
    """The run of `args.mode` (module docstring); each result goes into `result` when it
    comes, so that a run that stops keeps what it found."""
    from hydrosandbox_studio.testing import copied  # pyright: ignore[reportMissingImports]

    source = CRAFT if args.mode != "open" else args.craft.resolve()
    shutil.rmtree(out / source.parent.name, ignore_errors=True)
    craft = copied(source, out)
    result.update({"mode": args.mode, "gl": args.gl, "craft": str(craft),
                   "machine_before": machine(), "run_folder_before": run_folder_state()})
    if result["run_folder_before"] is not None:
        raise RuntimeError(f"{RUN_FOLDER} exists before the run: its state after the run "
                           "cannot be checked")
    browser = Browser(args.gl)
    run_ = Run(browser, result)
    try:
        if args.mode == "gate":
            gate(run_, craft, result)
        elif args.mode == "results":
            kept = out / "kept"
            shutil.rmtree(kept, ignore_errors=True)
            shutil.copytree(args.tables / "drag_table", kept / "drag_table")
            during_results(run_, craft, kept, result)
        else:
            args.kept.mkdir(parents=True, exist_ok=True)
            opens(run_, craft, args.kept.resolve(), result)
        result["machine_after"] = machine()
    finally:
        try:
            browser.end()
        finally:
            run_.end()
            result["console_errors"] = browser.errors
            result["run_folder_after"] = run_folder_state()


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure the time from a change of the craft "
                                                 "to the frame of the studio page.")
    parser.add_argument("--out", type=Path, required=True,
                        help="a scratch folder: the copy of the craft and the results")
    parser.add_argument("--mode", choices=("gate", "results", "open"), default="gate")
    parser.add_argument("--gl", choices=("hardware", "software"), default="hardware")
    parser.add_argument("--tables", type=Path,
                        help="--mode results: a store folder with the kept drag tables")
    parser.add_argument("--craft", type=Path, help="--mode open: the craft file")
    parser.add_argument("--kept", type=Path, help="--mode open: the store folder of the server")
    args = parser.parse_args()
    if args.mode == "results" and (args.tables is None
                                   or not (args.tables / "drag_table").is_dir()):
        parser.error("--mode results needs --tables, a folder with a folder drag_table")
    if args.mode == "open" and (args.craft is None or args.kept is None):
        parser.error("--mode open needs --craft and --kept")
    out = args.out.resolve()
    inside = [ROOT, *([] if args.kept is None else [args.kept.resolve()])]
    if any(each in (out, *out.parents) for each in inside):
        parser.error(f"--out {out} is in the repository or in --kept: give a scratch folder")
    if args.kept is not None and ROOT / "vessels" in (args.kept.resolve(),
                                                      *args.kept.resolve().parents):
        parser.error("--kept is under vessels/: give a scratch folder")
    out.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {}
    try:
        measure(args, out, result)
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        (out / "viewer_times.json").write_text(json.dumps(result, indent=1) + "\n")
        try:
            print(table(result))
        except Exception as error:  # noqa: BLE001 (a part of a result that stopped)
            print(f"no table: {type(error).__name__}: {error}")
    return 1 if verdict_lines(result, band=args.mode == "gate") else 0


if __name__ == "__main__":
    raise SystemExit(main())
