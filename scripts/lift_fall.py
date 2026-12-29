"""Where the lift of the front foil may start to fall by cavitation (design of 2026-12-28, 16).

    pixi run python scripts/lift_fall.py strips poc <store> <folder>
    pixi run -e tables python scripts/lift_fall.py fall poc <folder>

`strips` trims the craft at each speed, then turns both flaps down at the pose of the trim and
keeps the lift of each strip of the front foil. It needs the store with the kept section tables of
the craft. `fall` reads this file and compares K of each strip with `K_start` and with `K_fall` of
the Navy rule (R3 of `scripts/lift_ceiling.py`) from XFOIL. An estimate for a warning, not a load:
R3 did not pass its limit. The simulator does not read this.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT)]

import hydrosandbox as hs
from hydrosandbox.sim.trim import Handle
from hydrosandbox.sim.ventilation import VAPOUR_MARGIN_PA
from hydrosandbox.solver.table_jobs import read_jobs, write_jobs

KNOT_MS = 1852.0 / 3600.0
GRAVITY = 9.81
FLAPS_DEG = np.arange(-7.5, 15.1, 1.5)
"""The nodes of the flap sweep (choice); the sweep starts at the flap of the trim."""
HELD_FLAP_DEG = -5.0
"""The flap of the trim with a free pitch, when pitch 0 needs a flap beyond its stop (choice)."""
ALPHA = np.arange(-9.0, 12.25, 0.5)
EARLY = 0.34
"""R3 is this much too early, in K, on the NACA 4412 (design, 15.5)."""
VISCOSITY = 1.189e-6
"""m2 / s, that of the section tables."""
BOATS = {"poc": (1.0, [v * KNOT_MS for v in (25, 30, 35, 40, 45)], 35 * KNOT_MS),
         "minipoc": (0.065, [8.0, 10.0, 12.0, 14.0, 16.0], 8.0)}
"""Height of the body origin (m), speeds (m / s), end of the speed band of the solve (m / s)."""


def strips(boat: str, store: Path, folder: Path) -> None:
    """Write `<folder>/<boat>.npz` and the jobs file with the sections."""
    height, speeds, _ = BOATS[boat]
    loaded = hs.load(ROOT / "vessels" / boat / f"{boat}.py", params={})
    craft, solve = loaded.craft, loaded.solve
    assert solve is not None
    folder.mkdir(parents=True, exist_ok=True)
    empty = hs.Store(folder / f"{boat}-jobs")
    jobs = write_jobs(hs.tables_needed(craft, solve, store=empty), folder / f"{boat}-jobs")
    sim = hs.build(craft, hs.mesh(craft, solve), solve, store=hs.Store(store))
    flaps = (craft.thing("flap_port", hs.Flap), craft.thing("flap_stbd", hs.Flap))
    rakes = (craft.thing("rake_port", hs.Joint), craft.thing("rake_stbd", hs.Joint))
    yaws = (craft.thing("yaw_port", hs.Joint), craft.thing("yaw_stbd", hs.Joint))
    props = (craft.thing("prop_port", hs.Propeller), craft.thing("prop_stbd", hs.Propeller))
    problem = sim.trim_problem(
        motion=hs.STRAIGHT,
        ties={right.command: left.command for left, right in (flaps, rakes, yaws, props)})
    foil, lay = craft.part("front_foil", hs.Foil), sim.layout
    mine = lay.strip_part == lay.part_names.index("front_foil")
    chord, width = lay.strip_chord_m[mine], lay.strip_width_m[mine]
    point = lay.strip_point[mine]
    rows = []
    prop = props[0].command
    shaft = float("nan")
    for speed in speeds:
        pins = {hs.flight.speed: speed, hs.flight.height: height, yaws[0].command: 0.0}
        # The shaft speed of the trim before, at the same advance ratio.
        guess: dict[Handle, float] | None = (
            {prop: shaft * speed / rows[-1][0]} if rows else None)
        try:
            trim = problem.solve({**pins, hs.flight.pitch: 0.0}, guess=guess)
            if trim.angles[flaps[0].angle] < flaps[0].limits_rad[0]:
                trim = problem.solve({**pins, flaps[0].command: math.radians(HELD_FLAP_DEG)},
                                     guess=guess)
        except hs.HsError as error:
            print(f"{speed:.2f} m/s: no trim: {str(error)[:200]}")
            break
        shaft = trim[prop]
        pitch = trim[hs.flight.pitch]
        flow = {hs.flight.surge: float(trim.nu[0]), hs.flight.heave: float(trim.nu[2])}
        depth = point[:, 2] * math.cos(pitch) - point[:, 0] * math.sin(pitch) - height
        up = np.array([trim.nu[2], 0.0, -trim.nu[0]]) / speed  # normal to the flow, body axes
        level = math.degrees(trim.angles[flaps[0].angle])
        for flap in (level, *FLAPS_DEG[level + 0.25 < FLAPS_DEG]):
            angles = {**trim.angles, **{side.angle: math.radians(flap) for side in flaps}}
            got = sim.captive(hs.Captive(flow, angles, pose={
                hs.flight.height: height, hs.flight.pitch: pitch}))
            force = np.asarray(got.loads.of(foil).strip_force_n, float)
            lift = np.copysign(np.hypot(force[:, 1], force @ up), force @ up)
            cl = lift / (0.5 * solve.density_kgm3 * speed**2 * chord * width)
            rows.append((speed, flap, pitch, float((force @ up).sum()), cl, depth))
        weight = trim.weight_n - trim.buoyancy_n
        print(f"{speed:.2f} m/s: flap {level:+.2f} deg, pitch {math.degrees(pitch):+.2f} deg, "
              "front foil "
              f"{next(r[3] for r in rows if r[0] == speed) / weight:.2f} of the weight less the "
              "buoyancy")
    names = ("speed", "flap", "pitch", "lift", "cl", "depth")
    columns = {n: np.array(c) for n, c in zip(names, zip(*rows, strict=True), strict=True)}
    np.savez(folder / f"{boat}.npz", allow_pickle=False, chord=chord, area=chord * width,
             density=solve.density_kgm3, jobs=str(jobs), **columns)


def crossing(flap: NDArray[np.float64], over: NDArray[np.float64]) -> float:
    """The first flap angle where `over` goes above 0, on a line between two nodes. NaN: none; the
    first node when it is above 0 there."""
    if over[0] > 0.0:
        return float(flap[0])
    for i in range(1, len(flap)):
        if over[i] > 0.0:
            return float(flap[i - 1] - over[i - 1] * (flap[i] - flap[i - 1])
                         / (over[i] - over[i - 1]))
    return float("nan")


def half_area(over: NDArray[np.float64], area: NDArray[np.float64]) -> float:
    """The value of `over` that half of the area is above or at."""
    order = np.argsort(-over)
    share = np.cumsum(area[order]) / area.sum()
    return float(over[order][np.searchsorted(share, 0.5)])


def fall(boat: str, folder: Path) -> None:
    """Print the table of the design, 16."""
    import xfoil_hinge  # `section_pressure` needs aerosandbox: the environment `tables` has it
    from section_pressure import wet_flow

    data = np.load(folder / f"{boat}.npz")
    job = next(j for j in read_jobs(Path(str(data["jobs"])))[1] if j.hinge_x_over_c is not None)
    xfoil_hinge.programs()
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    env["LD_PRELOAD"] = str(xfoil_hinge.preload_library())
    area, depth, density = data["area"], data["depth"], float(data["density"])
    chord = float(np.average(data["chord"], weights=area))

    def one(i: int) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
        speed, flap, cl = float(data["speed"][i]), float(data["flap"][i]), data["cl"][i]
        wet = wet_flow(job.airfoil, job.hinge_x_over_c, flap, speed * chord / VISCOSITY, ALPHA, env)
        k = (VAPOUR_MARGIN_PA + density * GRAVITY * depth[i]) / (0.5 * density * speed**2)
        start, drop = (np.interp(cl, wet.cl, row, left=np.nan, right=np.nan)
                       for row in (wet.start, wet.fall))
        return k, start - k, drop - k

    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        found = list(pool.map(one, range(len(data["flap"]))))
    print(f"\n{boat}: {job.airfoil.name}, hinge {job.hinge_x_over_c:g}, mean chord {chord:.3f} m, "
          f"depth {depth.min():.2f} to {depth.max():.2f} m\n\n"
          "| Speed | K | Trim flap, pitch | Trim lift coefficient | Cavitation starts | "
          "Lift may fall, first strip | Half of the area | First strip, rule 0.34 lower |\n"
          + "|---" * 8 + "|")
    out = []
    for speed in np.unique(data["speed"]):
        rows = np.flatnonzero(data["speed"] == speed)
        flap, lift = data["flap"][rows], data["lift"][rows]
        holes = sum(int(np.isnan(found[i][1]).sum()) for i in rows)
        start, first = (np.array([np.nanmax(found[i][n]) for i in rows]) for n in (1, 2))
        half = np.array([half_area(np.nan_to_num(found[i][2], nan=-np.inf), area) for i in rows])
        cells = []
        for over in (start, first, half, first - EARLY):
            at = crossing(flap, over)
            cells.append("not to 15 deg" if math.isnan(at) else "at the trim" if over[0] > 0.0
                         else f"{at:.1f} deg, {np.interp(at, flap, lift) / lift[0]:.2f} x")
            out.append({"speed": float(speed), "flap": at})
        text = f"{speed / KNOT_MS:.0f} kt" if boat == "poc" else f"{speed:g} m/s"
        mark = " (outside the band)" if speed > BOATS[boat][2] + 1e-6 else ""
        mean = float(np.average(data["cl"][rows[0]], weights=area))
        print(f"| {text}{mark} | {found[rows[0]][0].min():.2f} | {flap[0]:.1f}, "
              f"{math.degrees(data['pitch'][rows[0]]):.1f} deg | {mean:.2f} | "
              + " | ".join(cells) + " |")
        if holes:
            print(f"<!-- {text}: {holes} strip values with no XFOIL solution at that lift -->")
        print(f"<!-- {text}: over K at the trim: start {start[0]:+.2f}, fall {first[0]:+.2f} -->")
    (folder / f"{boat}.json").write_text(json.dumps(out))


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    first = commands.add_parser("strips", help="trim, turn the flaps, keep the lift of the strips")
    second = commands.add_parser("fall", help="compare with K_start and K_fall of XFOIL")
    for command in (first, second):
        command.add_argument("boat", choices=sorted(BOATS))
    first.add_argument("store", type=Path)
    for command in (first, second):
        command.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.command == "strips":
        strips(args.boat, args.store, args.folder)
    else:
        fall(args.boat, args.folder)


if __name__ == "__main__":
    main()
