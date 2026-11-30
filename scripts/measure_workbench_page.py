"""Measure the times of the studio page on the MiniPOC, for the targets of section 4 of
`docs/superpowers/specs/2026-11-28-studio-workbench-design.md`.

Run in the environment `studio`, with the page built (`pixi run -e studio build-page`), one
such run at a time:

    pixi run -e studio python scripts/measure_workbench_page.py --out FOLDER

Each server runs under a memory cap of 6 GB (`systemd-run --user --scope`). The page runs in
a headless Chrome through Playwright (`studio/web/scripts/measure_page.mjs`), with the WebGL2
back end (`?gl=webgl2`). `--gl hardware` (the default) gives Chrome the flags of the GPU and
refuses a run on a software rasteriser (SwiftShader, llvmpipe, softpipe, a "Software" renderer:
`studio/web/scripts/renderer.mjs`); `--gl software` is a run on SwiftShader,
for the record, under its own name. The GL renderer of each run is in the results. Each open is
a new server process and a new browser; the time starts at the start of the navigation.

- open with results kept: the kept folder of the repository is copied to `FOLDER/kept`; the
  first open (not counted) keeps what the copy does not have yet;
- open with nothing kept: an empty kept folder for each open; also the time to the `craft`
  message with no waiting check, and the peak memory (VmHWM) of the server and of its worker;
  the first open (not counted) gives the screenshot `FOLDER/cold-jobs.png` while a job runs;
- on `--runs` more servers with the results kept, one page each: 50 steps of an orbit drag,
  each from the pointer move to the next animation frame after its draw, and 20 picks, each to
  the mark of the key in the text, with the long tasks of the main thread of each; then the
  measures of slice 2 on the same page: 20 clicks on the row `Mass`, each to its marks drawn;
  50 orbit steps with the group `Parts` selected and 50 with the group `Mass` selected, with
  the work of the main thread in each drawn frame; 20 picks with the layer "Mass and sensors"
  on. The results: the median of each page and the median of these medians (the fields of
  slice 1, `orbit_step_ms` and `pick_to_text_ms`, keep the first page);
- then, on a second page of each of these servers, the measures of the view tools: the frames
  after a click that clears the selection; with a view cube, the clicks on the faces Top and
  Stbd to the end of their turn; the clicks that clear again with the layer "Grid and axes"
  off; the orbit in each state of the cube and of that layer (`split_orbits`,
  `measure_page.mjs`). `--tools` measures only these on the opened pages;
- the size of the built page (each chunk, raw and gzip).

Each measure of the open is the median of `--runs` runs (default 5) after one run. `--top`
gives another craft (its kept results are not copied: its first open builds it), and
`--picked` the two parts of its picks; `--interact` measures only on the opened page.
`--kept-from` gives the kept folder to copy (default: the kept folder of the MiniPOC in the
repository); a `--kept-from` that is not a folder stops the script with exit code 2. A run
with a step that has no value (a click with no drawn frame) is left out of the median of that
measure, and the output gives the count (`left_out`). The variable `HYDROSANDBOX_STUDIO_PAGE`
gives the built page to serve and to measure (default `studio/web/build`). The script writes
`FOLDER/page_times.json` and prints the table. It changes no file of the repository: the
servers keep their results in `FOLDER`.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import select
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import time
from importlib.util import find_spec
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TOP = ROOT / "vessels" / "minipoc" / "minipoc.yaml"
KEPT = ROOT / "vessels" / "minipoc" / "build" / "minipoc" / "kept"
WEB = ROOT / "studio" / "web"
NODE_SCRIPT = WEB / "scripts" / "measure_page.mjs"
CAP = ["systemd-run", "--user", "--scope", "-q", "-p", "MemoryMax=6G", "-p", "MemorySwapMax=0"]
"""The memory cap of each server process."""
START_LIMIT_S = 60.0
"""The time limit for the address line of a server."""
STOP_LIMIT_S = 15.0
"""The time that a server gets to end after SIGTERM; after it, SIGKILL."""
NODE_LIMIT_S = 400.0
"""The time limit of one run of the node script."""


def free_port() -> int:
    """A free port of 127.0.0.1."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def start(port: int, kept: Path, top: Path = TOP) -> tuple[subprocess.Popen[str], float]:
    """A server of the craft `top` (default: the MiniPOC) on `port` with the kept folder `kept`,
    under the memory cap, and the time from its start to its address line (s). `systemd-run
    --scope` runs the command in its own process, so the pid is that of the server."""
    begin = time.perf_counter()
    child = subprocess.Popen(
        [*CAP, sys.executable, "-m", "hydrosandbox_studio", str(top), "--port", str(port),
         "--no-open", "--kept", str(kept)], cwd=ROOT, stdout=subprocess.PIPE, text=True)
    assert child.stdout is not None
    ready, _, _ = select.select([child.stdout], [], [], START_LIMIT_S)
    line = child.stdout.readline() if ready else ""
    if f"http://127.0.0.1:{port}" not in line:
        stop(child)
        raise RuntimeError(f"the server gave no address in {START_LIMIT_S} s: {line!r}")
    return child, time.perf_counter() - begin


def peak_mb(pid: int) -> dict[str, float | None]:
    """VmHWM (MB) of the server `pid` and of its child processes (the worker)."""
    def hwm(each: int) -> float | None:
        try:
            for line in Path(f"/proc/{each}/status").read_text().splitlines():
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) / 1024
        except OSError:
            return None
        return None

    children = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
    return {"server": hwm(pid), **{f"child {each}": hwm(int(each)) for each in children}}


def stop(child: subprocess.Popen[str]) -> None:
    """End the server `child` by its pid: SIGTERM, then SIGKILL after `STOP_LIMIT_S`."""
    if child.poll() is None:
        child.send_signal(signal.SIGTERM)
        try:
            child.wait(timeout=STOP_LIMIT_S)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=STOP_LIMIT_S)
    if child.stdout is not None:
        child.stdout.close()


def page(port: int, out: Path, mode: str, gl: str, *, cold: bool = False,
         shot: Path | None = None, picked: list[str] | None = None) -> dict[str, Any]:
    """Run the node script on the page of the server on `port` with the GL `gl` (`hardware` or
    `software`); its JSON document."""
    document = {"url": f"http://127.0.0.1:{port}/?gl=webgl2", "out": str(out), "mode": mode,
                "cold": cold, "shot": None if shot is None else str(shot),
                "viewport": [1600, 900], "gl": gl, "picked": picked}
    subprocess.run(["node", str(NODE_SCRIPT), json.dumps(document)], cwd=WEB, check=True,
                   timeout=NODE_LIMIT_S)
    return json.loads(out.read_text())


def opens(port: int, folder: Path, runs: int, gl: str, top: Path, *,
          cold: bool) -> list[dict[str, Any]]:
    """`runs` + 1 opens, each on a new server; the first is not counted."""
    name = "cold" if cold else "kept"
    found = []
    for k in range(runs + 1):
        kept = folder / ("kept-cold" if cold else "kept")
        if cold:
            shutil.rmtree(kept, ignore_errors=True)
        child, start_s = start(port, kept, top)
        try:
            shot = folder / "cold-jobs.png" if cold and k == 0 else None
            document = page(port, folder / f"{name}-{k}.json", "open", gl, cold=cold,
                            shot=shot)
            document["server_start_s"] = start_s
            document["peak_mb"] = peak_mb(child.pid)
        finally:
            stop(child)
        if k > 0:
            found.append(document)
        print(f"{name} open {k}: first frame {document['times']['firstFrame']:.0f} ms",
              flush=True)
    return found


def page_folder() -> Path:
    """The folder of the built page that the servers serve: the variable
    `HYDROSANDBOX_STUDIO_PAGE` (as the server reads it), else `studio/web/build`."""
    named = os.environ.get("HYDROSANDBOX_STUDIO_PAGE")
    return Path(named) if named else WEB / "build"


def built() -> list[dict[str, Any]]:
    """Each file of the built page: its path, its size and its gzip size (bytes)."""
    folder = page_folder()
    rows = []
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.suffix in (".js", ".css", ".html"):
            data = path.read_bytes()
            rows.append({"file": str(path.relative_to(folder)), "bytes": len(data),
                         "gzip": len(gzip.compress(data, compresslevel=9))})
    return rows


def summary(values: list[float]) -> dict[str, Any]:
    return {"median": statistics.median(values), "values": values}


INTERACT_KEYS = ("orbit_ms", "pick_ms", "mass_click_ms", "orbit_parts_ms", "orbit_mass_ms",
                 "pick_layer_ms", "orbit_parts_work_ms", "orbit_mass_work_ms",
                 "orbit_parts_input_ms", "orbit_mass_input_ms", "clear_ms", "clear_frames",
                 "clear_off_ms", "clear_off_frames", "cube_top_ms", "cube_top_frames",
                 "cube_side_ms", "cube_side_frames")
"""The measures of a page that is open: each a list of steps (`*_work_ms`: the work of the
main thread in each animation frame of that orbit; `*_input_ms`: the work of the input
handlers of each pointer move; `*_frames`: the count of frames of each click). The page of a
click that clears the selection and of a click on the cube has each frame in `*_rounds`."""


def interacts(port: int, folder: Path, runs: int, gl: str, top: Path,
              picked: list[str] | None, mode: str = "interact") -> list[dict[str, Any]]:
    """`runs` pages that are open, each on a new server with the results kept; `mode`
    `tools`: the measures of the view tools only."""
    found = []
    for k in range(runs):
        child, _ = start(port, folder / "kept", top)
        try:
            document = page(port, folder / f"{mode}-{k}.json", mode, gl, picked=picked)
        finally:
            stop(child)
        found.append(document)
        print(f"interact {k}: " + ", ".join(
            f"{key} {statistics.median(document[key]):.1f} ms" if whole(document[key])
            else f"{key} has a step with no value"
            for key in INTERACT_KEYS if document.get(key)), flush=True)
    return found


def whole(steps: list[float | None]) -> bool:
    """True when each step has a value. A click with no drawn frame has `ms` null."""
    return all(step is not None for step in steps)


def interact_summary(found: list[dict[str, Any]]) -> dict[str, Any]:
    """For each measure: the median of each run, the median of these medians, the least and
    the most step, and the count of long tasks. A run with a step that has no value (`whole`)
    is left out of that measure; `left_out` gives the count of such runs for each measure."""
    results: dict[str, Any] = {}
    left_out: dict[str, int] = {}
    for key in INTERACT_KEYS:
        found_runs = [each[key] for each in found if each.get(key)]
        runs = [steps for steps in found_runs if whole(steps)]
        if len(runs) < len(found_runs):
            left_out[key] = len(found_runs) - len(runs)
        if not runs:
            continue
        medians = [statistics.median(steps) for steps in runs]
        tasks = key.replace("_ms", "_long_tasks")
        results[key] = {"median": statistics.median(medians), "values": medians,
                        "least": min(min(steps) for steps in runs),
                        "most": max(max(steps) for steps in runs)}
        if key.endswith("_ms") and tasks in found[0]:
            results[key]["long_tasks"] = [len(each.get(tasks, [])) for each in found]
    results["errors"] = [each["pick_layer_error"] for each in found
                         if "pick_layer_error" in each]
    results["mass_marks"] = found[-1].get("mass_marks")
    results["orbit_mass_labels"] = [each.get("orbit_mass_labels") for each in found]
    results["has_cube"] = [each.get("has_cube") for each in found]
    results["left_out"] = left_out
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure the times of the studio page on the "
                                                 "MiniPOC (design section 4).")
    parser.add_argument("--out", type=Path, required=True,
                        help="the folder of the results and of the kept results of the servers")
    parser.add_argument("--runs", type=int, default=5, help="the counted runs of each measure")
    parser.add_argument("--gl", choices=("hardware", "software"), default="hardware",
                        help="hardware: the GL of the GPU (a run on a software rasteriser is "
                             "refused); software: SwiftShader, for the record")
    parser.add_argument("--top", type=Path, default=TOP,
                        help="the top file of the craft (default: the MiniPOC)")
    parser.add_argument("--picked", nargs=2, default=None,
                        help="the two parts of the picks (default: two parts of the MiniPOC)")
    parser.add_argument("--interact", action="store_true",
                        help="measure only on the opened page (no times of the open)")
    parser.add_argument("--tools", action="store_true",
                        help="measure only the view tools on the opened page")
    parser.add_argument("--kept-from", type=Path, default=None,
                        help="the kept folder to copy (default: that of the MiniPOC)")
    args = parser.parse_args()
    if args.kept_from is not None and not args.kept_from.is_dir():
        print(f"--kept-from: {args.kept_from} is not a folder", file=sys.stderr)
        return 2
    kept_from = KEPT if args.kept_from is None else args.kept_from
    if find_spec("hydrosandbox_studio") is None:
        print("run it in the environment studio: pixi run -e studio python ...", file=sys.stderr)
        return 2
    if not (page_folder() / "index.html").is_file():
        print("build the page first: pixi run -e studio build-page", file=sys.stderr)
        return 2
    folder = args.out.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    top = args.top.resolve()
    if top != TOP:
        (folder / "kept").mkdir(exist_ok=True)
    else:
        shutil.rmtree(folder / "kept", ignore_errors=True)
        if kept_from.is_dir():
            shutil.copytree(kept_from, folder / "kept")
    port = free_port()
    if args.interact or args.tools:
        found = interacts(port, folder, args.runs, args.gl, top, args.picked,
                          "tools" if args.tools else "interact")
        results = {"gl": args.gl, "top": str(top), "page": str(page_folder()),
                   "renderer": sorted({each["renderer"] for each in found}),
                   "interact": interact_summary(found)}
        (folder / "page_times.json").write_text(json.dumps(results, indent=1))
        print(json.dumps(results["interact"], indent=1))
        return 0

    kept = opens(port, folder, args.runs, args.gl, top, cold=False)
    cold = opens(port, folder, args.runs, args.gl, top, cold=True)
    shutil.rmtree(folder / "kept-cold", ignore_errors=True)
    found = interacts(port, folder, args.runs, args.gl, top, args.picked)
    interact = found[0]  # the orbit and the pick of slice 1: the first page, as in slice 1

    def times(found: list[dict[str, Any]], key: str) -> dict[str, Any]:
        return summary([each["times"][key] for each in found])

    renderers = sorted({each["renderer"] for each in [*kept, *cold, *found]})
    results = {
        "gl": args.gl,
        "renderer": renderers[0] if len(renderers) == 1 else renderers,
        "backend": kept[0]["backend"],
        "page": str(page_folder()),
        "has_cube": sorted({each["has_cube"] for each in [*kept, *cold, *found]}),
        "kept": {key: times(kept, key)
                 for key in ("firstMessage", "scene", "lastPart", "firstFrame")},
        "kept_references": {name: summary([each["times"]["references"][name] for each in kept])
                            for name in kept[0]["times"]["references"]},
        "cold": {key: times(cold, key)
                 for key in ("firstMessage", "scene", "lastPart", "firstFrame", "noWaiting")},
        "cold_references": {name: summary([each["times"]["references"][name] for each in cold])
                            for name in cold[0]["times"]["references"]},
        "server_start_s": summary([each["server_start_s"] for each in kept + cold]),
        "cold_peak_mb": [each["peak_mb"] for each in cold],
        "kept_peak_mb": [each["peak_mb"] for each in kept],
        "server_messages_kept": kept[-1]["times"]["server"],
        "server_messages_cold": cold[-1]["times"]["server"],
        "websocket_at_open": kept[-1]["frames"],
        "orbit_step_ms": summary(interact["orbit_ms"]),
        "orbit_long_tasks": interact["orbit_long_tasks"],
        "pick_to_text_ms": summary(interact["pick_ms"]),
        "pick_long_tasks": interact["pick_long_tasks"],
        "interact": interact_summary(found),
        "kept_long_tasks_open": [each["long_tasks_open"] for each in kept],
        "cold_long_tasks_open": [each["long_tasks_open"] for each in cold],
        "built_page": built(),
    }
    (folder / "page_times.json").write_text(json.dumps(results, indent=1))

    def row(name: str, value: dict[str, Any], unit: str = "ms") -> None:
        values = ", ".join(f"{v:.0f}" for v in value["values"])
        print(f"{name:<52} {value['median']:>8.0f} {unit}   ({values})")

    print(f"GL {args.gl}: {results['renderer']}")
    print(f"back end: {results['backend']}; {args.runs} runs after one; median (values)")
    for key, value in results["kept"].items():
        row(f"kept: {key}", value)
    for name, value in results["kept_references"].items():
        row(f"kept: reference {name}", value)
    for key, value in results["cold"].items():
        row(f"nothing kept: {key}", value)
    for name, value in results["cold_references"].items():
        row(f"nothing kept: reference {name}", value)
    row("orbit step to the frame after its draw", results["orbit_step_ms"])
    row("pick to the mark in the text", results["pick_to_text_ms"])
    for key, value in results["interact"].items():
        if isinstance(value, dict) and "median" in value:
            row(f"{key}, median of the run medians", value)
    for key, count in results["interact"]["left_out"].items():
        print(f"{key}: {count} runs left out (a step with no value)")
    for name in ("orbit_long_tasks", "pick_long_tasks"):
        tasks = results[name]
        print(f"{name}: {len(tasks)}, {sum(task['duration'] for task in tasks):.0f} ms in all")
    start_s = results["server_start_s"]
    print(f"server start to its address line: median {start_s['median']:.2f} s (not in the "
          "times of the page)")
    frames = results["websocket_at_open"]
    print(f"websocket at open: JSON {frames['json']} B in {frames['jsonCount']} frames, "
          f"arrays {frames['arrays']} B in {frames['arrayCount']} frames")
    for each in results["cold_peak_mb"]:
        peaks = {name: None if mb is None else round(mb) for name, mb in each.items()}
        print("nothing kept: peak MB", peaks)
    total = sum(each["bytes"] for each in results["built_page"])
    total_gzip = sum(each["gzip"] for each in results["built_page"])
    print(f"built page: {total} B, gzip {total_gzip} B")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    sys.exit(main())
