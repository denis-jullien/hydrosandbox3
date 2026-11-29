"""Measure the times of the core of the workbench on the MiniPOC, for the targets of section 4
of `docs/superpowers/specs/2026-11-28-studio-workbench-design.md`.

Run (it reads the STEP reference: run it under the memory cap, one such run at a time; no GPU):

    systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 \\
        pixi run python scripts/measure_workbench_core.py

Each row is one call of the core, on `vessels/minipoc/minipoc.yaml`: the time of the first
call, then the median of the 5 calls after it. At the end the script prints the peak memory of
the process. Before the rows, the script fills a store with every result (a load, both
references, the distances): so the libraries (OCP, libigl) are imported before the first row,
and their import time is not in a row. The row "a new process" is the start of a Python
process that imports hydrosandbox.

An edit is given through `texts` (the unsaved buffer of an editor), not written to the disk:
the craft files do not change. Each edit call uses another value, so that no call finds the
result of the call before it. "new store" is a new `Store` on the kept folder, as a new
process opens it (it has only the kinds of `hs.store.ON_DISK`). The store is in a temporary
folder that the script removes. The script makes no lattice solve and uses no GPU.
"""

import resource
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import hydrosandbox as hs

TOP = Path(__file__).resolve().parents[1] / "vessels" / "minipoc" / "minipoc.yaml"
RUNS = 5
"""The calls after the first; the table gives their median."""
TOLERANCE_M = 1e-3
"""The tolerance of `hs.craft.distances` (the default of `hs distance`)."""
GOMBOC_EDIT = ("from: {source: front, incidence_deg: 2}",
               "from: {{source: front, incidence_deg: {}}}")
"""An edit of a part made from a Gomboc file: the incidence of the front foil."""
LIGHT_EDIT = ("craft_mass_kg: 71.1", "craft_mass_kg: {}")
"""An edit that changes no part made from a source: the mass of the body."""
POSE_ANGLES = {"rake_stbd.angle": 0.05}
"""One servo angle for `hs.export.pose`, in rad."""


def timed(call: Callable[[int], Any]) -> tuple[float, float, Any]:
    """The time of the first call, the median time of the next `RUNS` calls (s), and the last
    result. `call` gets the index of the call (0 is the first)."""
    times, result = [], None
    for k in range(RUNS + 1):
        start = time.perf_counter()
        result = call(k)
        times.append(time.perf_counter() - start)
    return times[0], statistics.median(times[1:]), result


def edited(edit: tuple[str, str], value: float) -> dict[Path, str]:
    """The top file with one value changed, as a `texts` overlay."""
    text = TOP.read_text()
    old, new = edit
    assert text.count(old) == 1, old
    return {TOP: text.replace(old, new.format(value))}


def meshed(craft: hs.craft.Craft) -> hs.Mesh:
    """`hs.mesh` of a craft with a `mesh` key (the MiniPOC has one)."""
    assert craft.plan is not None
    return hs.mesh(craft.vessel, craft.plan)


def main() -> None:
    rows: list[tuple[str, float, float, str]] = []

    def row(what: str, call: Callable[[int], Any], stands_for: str) -> Any:
        first, median, result = timed(call)
        rows.append((what, first, median, stands_for))
        return result

    row("a new process: import hydrosandbox",
        lambda k: subprocess.run([sys.executable, "-c", "import hydrosandbox"], check=True),
        "open: before the first call")
    with tempfile.TemporaryDirectory(prefix="workbench_core_") as folder:
        kept_folder = Path(folder) / "kept"
        full = hs.store.Store(kept_folder)   # one session: every result kept before the rows
        kept = hs.craft.load(TOP, store=full, costly="compute")
        for spec in kept.references:
            hs.craft.reference(kept, spec.name, store=full)
        hs.craft.distances(kept, meshed(kept), tolerance_m=TOLERANCE_M, store=full)

        def reopened() -> hs.store.Store:
            """A new store on the kept folder, as a new process opens it: the kinds that are
            kept on the disk only (`hs.store.ON_DISK`)."""
            return hs.store.Store(kept_folder)

        row("hs.craft.read", lambda k: hs.craft.read(TOP), "the text pass of each edit")
        craft = row("load, compute, no store", lambda k: hs.craft.load(TOP),
                    "open, nothing kept")
        row("load, kept, new store on kept folder",
            lambda k: hs.craft.load(TOP, store=reopened(), costly="kept"), "open, results kept")
        light = row("load, kept, light edit",
                    lambda k: hs.craft.load(TOP, edited(LIGHT_EDIT, 71.2 + 0.1 * k), full, "kept"),
                    "picture of an edit with no source part (< 0.5 s)")
        assert not light.waiting, "a light edit must find every measure kept"
        gomboc = row("load, kept, incidence edit",
                     lambda k: hs.craft.load(TOP, edited(GOMBOC_EDIT, 0.25 * k), full, "kept"),
                     "picture of an edit of a Gomboc part (< 1 s)")
        assert gomboc.waiting, "an incidence edit must make the measure of the part wait"
        waiting = [hs.craft.load(TOP, edited(GOMBOC_EDIT, 3.0 + 0.25 * k), full, "kept")
                   for k in range(RUNS + 1)]
        row("measure after the incidence edit", lambda k: hs.craft.measure(waiting[k], full),
            "the measures of the edit, to the source (< 2 s)")

        mesh = row("hs.mesh", lambda k: meshed(craft), "picture: the lofts")
        scene = row("hs.export.scene", lambda k: hs.export.scene(craft.vessel, mesh),
                    "picture: the arrays")
        row("hs.export.pose, one angle", lambda k: hs.export.pose(scene, POSE_ANGLES),
            "a slider move, core part (< 50 ms)")

        references = {}
        for name in [spec.name for spec in craft.references]:
            references[name] = row(f"reference {name}, nothing kept",
                                   lambda k, n=name: hs.craft.reference(craft, n),
                                   "open, nothing kept")
            row(f"reference {name}, new store", lambda k, n=name: hs.craft.reference(
                craft, n, store=reopened()), "open, results kept")
        row("distances, nothing kept",
            lambda k: hs.craft.distances(craft, mesh, tolerance_m=TOLERANCE_M,
                                         references=references), "open (nothing kept or kept)")
        row("distances, kept in the session",
            lambda k: hs.craft.distances(craft, mesh, tolerance_m=TOLERANCE_M, store=full,
                                         references=references), "a second call in a session")
        moved = [hs.craft.measure(each, full) for each in waiting]   # kept: no new measure
        meshes = [meshed(each) for each in moved]
        row("distances after the incidence edit",   # the other parts are kept in `full`
            lambda k: hs.craft.distances(moved[k], meshes[k], tolerance_m=TOLERANCE_M,
                                         store=full, references=references),
            "the measures of the edit, to the references (< 2 s)")

    print(f"{'what':40s} {'first s':>8s} {'median s':>9s}  stands for (design section 4)")
    for what, first, median, stands_for in rows:
        print(f"{what:40s} {first:8.3f} {median:9.3f}  {stands_for}")
    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0   # kB on Linux
    print(f"peak memory of the process: {peak_mb:.0f} MB; median of {RUNS} calls after the first")


if __name__ == "__main__":
    main()
