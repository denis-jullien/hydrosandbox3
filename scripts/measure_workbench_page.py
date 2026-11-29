"""Measure the times of the studio page on the MiniPOC, for the targets of section 4 of
`docs/superpowers/specs/2026-11-28-studio-workbench-design.md`.

Run in the environment `studio`, with the page built (`pixi run -e studio build-page`), one
such run at a time:

    pixi run -e studio python scripts/measure_workbench_page.py --out FOLDER

Each server runs under a memory cap of 6 GB (`systemd-run --user --scope`). The page runs in
a headless Chrome through Playwright (`studio/web/scripts/measure_page.mjs`), with the WebGL2
back end (`?gl=webgl2`): a headless Chrome on this machine has no WebGPU adapter. Each open is
a new server process and a new browser; the time starts at the start of the navigation.

- open with results kept: the kept folder of the repository is copied to `FOLDER/kept`; the
  first open (not counted) keeps what the copy does not have yet;
- open with nothing kept: an empty kept folder for each open; also the time to the `craft`
  message with no waiting check, and the peak memory (VmHWM) of the server and of its worker;
  the first open (not counted) gives the screenshot `FOLDER/cold-jobs.png` while a job runs;
- on one more server with the results kept: 50 steps of an orbit drag, each to its frame,
  and 20 picks, each to the mark of the key in the text;
- the size of the built page (each chunk, raw and gzip).

Each measure is the median of `--runs` runs (default 5) after one run. The script writes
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


def start(port: int, kept: Path) -> tuple[subprocess.Popen[str], float]:
    """A server of the MiniPOC on `port` with the kept folder `kept`, under the memory cap, and
    the time from its start to its address line (s). `systemd-run --scope` runs the command in
    its own process, so the pid is that of the server."""
    begin = time.perf_counter()
    child = subprocess.Popen(
        [*CAP, sys.executable, "-m", "hydrosandbox_studio", str(TOP), "--port", str(port),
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


def page(port: int, out: Path, mode: str, *, cold: bool = False,
         shot: Path | None = None) -> dict[str, Any]:
    """Run the node script on the page of the server on `port`; its JSON document."""
    document = {"url": f"http://127.0.0.1:{port}/?gl=webgl2", "out": str(out), "mode": mode,
                "cold": cold, "shot": None if shot is None else str(shot),
                "viewport": [1600, 900]}
    subprocess.run(["node", str(NODE_SCRIPT), json.dumps(document)], cwd=WEB, check=True,
                   timeout=NODE_LIMIT_S)
    return json.loads(out.read_text())


def opens(port: int, folder: Path, runs: int, *, cold: bool) -> list[dict[str, Any]]:
    """`runs` + 1 opens, each on a new server; the first is not counted."""
    name = "cold" if cold else "kept"
    found = []
    for k in range(runs + 1):
        kept = folder / ("kept-cold" if cold else "kept")
        if cold:
            shutil.rmtree(kept, ignore_errors=True)
        child, start_s = start(port, kept)
        try:
            shot = folder / "cold-jobs.png" if cold and k == 0 else None
            document = page(port, folder / f"{name}-{k}.json", "open", cold=cold, shot=shot)
            document["server_start_s"] = start_s
            document["peak_mb"] = peak_mb(child.pid)
        finally:
            stop(child)
        if k > 0:
            found.append(document)
        print(f"{name} open {k}: first frame {document['times']['firstFrame']:.0f} ms",
              flush=True)
    return found


def built() -> list[dict[str, Any]]:
    """Each file of the built page: its path, its size and its gzip size (bytes)."""
    folder = WEB / "build"
    rows = []
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.suffix in (".js", ".css", ".html"):
            data = path.read_bytes()
            rows.append({"file": str(path.relative_to(folder)), "bytes": len(data),
                         "gzip": len(gzip.compress(data, compresslevel=9))})
    return rows


def summary(values: list[float]) -> dict[str, Any]:
    return {"median": statistics.median(values), "values": values}


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure the times of the studio page on the "
                                                 "MiniPOC (design section 4).")
    parser.add_argument("--out", type=Path, required=True,
                        help="the folder of the results and of the kept results of the servers")
    parser.add_argument("--runs", type=int, default=5, help="the counted runs of each measure")
    args = parser.parse_args()
    if find_spec("hydrosandbox_studio") is None:
        print("run it in the environment studio: pixi run -e studio python ...", file=sys.stderr)
        return 2
    if not (WEB / "build" / "index.html").is_file():
        print("build the page first: pixi run -e studio build-page", file=sys.stderr)
        return 2
    folder = args.out.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(folder / "kept", ignore_errors=True)
    if KEPT.is_dir():
        shutil.copytree(KEPT, folder / "kept")
    port = free_port()

    kept = opens(port, folder, args.runs, cold=False)
    cold = opens(port, folder, args.runs, cold=True)
    shutil.rmtree(folder / "kept-cold", ignore_errors=True)
    child, _ = start(port, folder / "kept")
    try:
        interact = page(port, folder / "interact.json", "interact")
    finally:
        stop(child)

    def times(found: list[dict[str, Any]], key: str) -> dict[str, Any]:
        return summary([each["times"][key] for each in found])

    results = {
        "backend": kept[0]["backend"],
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
        "pick_to_text_ms": summary(interact["pick_ms"]),
        "built_page": built(),
    }
    (folder / "page_times.json").write_text(json.dumps(results, indent=1))

    def row(name: str, value: dict[str, Any], unit: str = "ms") -> None:
        values = ", ".join(f"{v:.0f}" for v in value["values"])
        print(f"{name:<52} {value['median']:>8.0f} {unit}   ({values})")

    print(f"back end: {results['backend']}; {args.runs} runs after one; median (values)")
    for key, value in results["kept"].items():
        row(f"kept: {key}", value)
    for name, value in results["kept_references"].items():
        row(f"kept: reference {name}", value)
    for key, value in results["cold"].items():
        row(f"nothing kept: {key}", value)
    for name, value in results["cold_references"].items():
        row(f"nothing kept: reference {name}", value)
    row("orbit step to its frame", results["orbit_step_ms"])
    row("pick to the mark in the text", results["pick_to_text_ms"])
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
