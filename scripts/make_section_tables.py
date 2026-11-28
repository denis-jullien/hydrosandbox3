"""Make the section tables of a craft with NeuralFoil (design 19.36). Offline tool.

Run: `pixi run -e tables python scripts/make_section_tables.py --craft table_craft:boat
--out tests/data/tables/boat`

`--craft` is `module:function`; the function returns `(vessel, mesh plan)`. The folders `tests`
and the repository root are on the path. For each distinct `section_id` of the sections of the
lifting parts the script writes one table `<section>.npz` into `--out`:

- incidence -16 to +20 deg in steps of 0.5 (a call of the plan `2026-11-27-force-balance`);
- Reynolds axis: uniform in `log10`, a ratio of 1.5 at most between nodes, from 0.8 times the
  smallest `U c / nu` to 1.25 times the largest, with `U` from the speed range of the plan (the
  upper end is `--speed-max` when given) and `c` from the chords of the parts that use the
  section (a call of the plan);
- flap axis, when a part with this section has a flap: uniform, a step of 5 deg at most, over
  the limits of the servos (a call of the plan). A part with no flap of that section reads the
  hinged table at flap angle 0 (ruling F11); when the limits do not hold 0 the run gets the flap
  line. Two foils with one section and two hinge places stop the script (a stated limit);
- two settings: free (`xtr` 1.0) and tripped (`xtr` 0.05 on the two sides), `n_crit` 9,
  model `"xlarge"` (numbers of design 19.36).

The flap is `aerosandbox.Airfoil.add_control_surface(deflection=<deg, down positive>,
hinge_point_x=<hinge>)`. A positive flap angle of `hs` moves the trailing edge toward the lower
side, so the two signs are the same; the script asserts it with `cl`.

It prints, for each table and setting, the smallest confidence of all cells and of the cells at
the flap node nearest 0, and the ends of the sweep that are open.
NeuralFoil is not a dependency of `src/` or `tests/`.
"""

import argparse
import importlib
import math
import sys
from pathlib import Path

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import neuralfoil  # pyright: ignore[reportMissingImports]
import numpy as np

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]

import hydrosandbox as hs
from hydrosandbox.definition.section_table import SETTINGS
from hydrosandbox.solver.drag_tables import branch_of

ALPHA_DEG = np.arange(-16.0, 20.0 + 0.25, 0.5)
RE_RATIO = 1.5
FLAP_STEP_DEG = 5.0
N_CRIT = 9.0
TRIP = 0.05
MODEL = "xlarge"


def selig(airfoil: hs.Airfoil) -> np.ndarray:
    """Coordinates in Selig order: upper surface from the trailing edge to the leading edge, then
    the lower surface to the trailing edge."""
    upper, lower = np.array(airfoil.upper, float), np.array(airfoil.lower, float)
    return np.vstack([upper[::-1], lower[1:]])


def servo_limits(vessel: hs.Vessel, flap: hs.Flap) -> tuple[float, float]:
    for part in vessel.parts:
        if isinstance(part, hs.Servo) and part.angle == flap.angle:
            return part.limits_rad
    raise SystemExit(f"no servo for the flap signal {flap.angle}")


def sections_needed(vessel: hs.Vessel) -> dict[str, dict]:
    """For each `section_id`: the airfoil, the chords, and the flap (hinge, limits) if any."""
    found: dict[str, dict] = {}
    for part in vessel.lifting_parts():
        for section in part.sections:
            item = found.setdefault(
                hs.section_id(section.airfoil),
                {"airfoil": section.airfoil, "chords": [], "hinge": None, "limits": None},
            )
            item["chords"].append(section.chord_m)
        for flap in getattr(part, "flaps", ()):
            for section in part.sections:
                item = found[hs.section_id(section.airfoil)]
                lo, hi = servo_limits(vessel, flap)
                if item["hinge"] not in (None, flap.hinge_x_over_c):
                    raise SystemExit(
                        f"the section {item['airfoil'].name} ({hs.section_id(item['airfoil'])})"
                        f" has two hinge places, {item['hinge']:g} and "
                        f"{flap.hinge_x_over_c:g} (part {part.name}). Two foils with one "
                        "section and two hinge places are not supported: this script writes "
                        "one table for each section (<section>.npz). Give the flaps of these "
                        "foils one hinge place, or give one of the foils a section of another "
                        "shape"
                    )
                item["hinge"] = flap.hinge_x_over_c
                old = item["limits"] or (lo, hi)
                item["limits"] = (min(lo, old[0]), max(hi, old[1]))
    return found


def re_axis(low: float, high: float) -> np.ndarray:
    count = max(2, math.ceil(math.log(high / low) / math.log(RE_RATIO) - 1e-9) + 1)
    return np.logspace(math.log10(low), math.log10(high), count)


def flap_axis(limits: tuple[float, float]) -> np.ndarray:
    span_deg = math.degrees(limits[1] - limits[0])
    count = max(2, math.ceil(span_deg / FLAP_STEP_DEG - 1e-9) + 1)
    return np.linspace(limits[0], limits[1], count)


def aero(airfoil: hs.Airfoil, hinge: float | None, flap_rad: float, re: float, xtr: float):
    shape = asb.Airfoil(name=airfoil.name, coordinates=selig(airfoil))
    if hinge is not None and flap_rad != 0.0:
        shape = shape.add_control_surface(deflection=math.degrees(flap_rad), hinge_point_x=hinge)
    out = neuralfoil.get_aero_from_airfoil(
        shape, ALPHA_DEG, re, n_crit=N_CRIT, xtr_upper=xtr, xtr_lower=xtr, model_size=MODEL
    )
    return {k: np.asarray(out[k], float) for k in ("CL", "CD", "CM", "analysis_confidence")}


def make_table(item: dict, speeds: tuple[float, float], nu: float) -> hs.SectionTable:
    airfoil, hinge = item["airfoil"], item["hinge"]
    re = re_axis(0.8 * speeds[0] * min(item["chords"]) / nu,
                 1.25 * speeds[1] * max(item["chords"]) / nu)
    flaps = flap_axis(item["limits"]) if hinge is not None else np.zeros(1)
    shape = (len(SETTINGS), flaps.size, re.size, ALPHA_DEG.size)
    arrays = {key: np.zeros(shape) for key in ("cl", "cd", "cm", "confidence")}
    for s, xtr in enumerate((1.0, TRIP)):
        for f, flap in enumerate(flaps):
            for r, value in enumerate(re):
                out = aero(airfoil, hinge, float(flap), float(value), xtr)
                arrays["cl"][s, f, r], arrays["cd"][s, f, r] = out["CL"], out["CD"]
                arrays["cm"][s, f, r] = out["CM"]
                arrays["confidence"][s, f, r] = out["analysis_confidence"]
    if hinge is not None:
        mid = re.size // 2
        up = aero(airfoil, hinge, math.radians(5.0), float(re[mid]), TRIP)["CL"]
        zero = aero(airfoil, hinge, 0.0, float(re[mid]), TRIP)["CL"]
        at = int(np.argmin(abs(ALPHA_DEG)))
        assert up[at] > zero[at], "a positive flap angle must give more lift"
    return hs.SectionTable(
        section=hs.section_id(airfoil), name=airfoil.name, hinge_x_over_c=hinge,
        tool=f"neuralfoil {neuralfoil.__version__} {MODEL}", n_crit=N_CRIT, trip_x_over_c=TRIP,
        alpha_deg=ALPHA_DEG, re=re, flap_rad=flaps, **arrays,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--craft", required=True, help="module:function -> (vessel, mesh plan)")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--speed-max", type=float, default=None, help="m/s")
    parser.add_argument("--viscosity", type=float, default=1.189e-6, help="m2/s")
    args = parser.parse_args()
    module, _, function = args.craft.partition(":")
    vessel, plan = getattr(importlib.import_module(module), function)()
    low, high = plan.speed_range_ms
    speeds = (low, args.speed_max if args.speed_max is not None else high)
    args.out.mkdir(parents=True, exist_ok=True)
    for key, item in sections_needed(vessel).items():
        table = make_table(item, speeds, args.viscosity)
        table.write(args.out / f"{key}.npz")
        print(f"{key} {item['airfoil'].name}: hinge {table.hinge_x_over_c}, "
              f"Re {table.re[0]:.3g}..{table.re[-1]:.3g} ({table.re.size}), "
              f"flap nodes {table.flap_rad.size}, digest {table.digest}")
        for setting in SETTINGS:
            branch = branch_of(table, setting)
            near = int(np.argmin(abs(table.flap_rad)))
            print(f"  {setting:8} confidence min {branch.confidence_min:.3f} "
                  f"(flap node {near}, nearest 0: {branch.confidence[near].min():.3f}), "
                  f"open low {int(branch.open_low.sum())}/{branch.open_low.size}, "
                  f"open high {int(branch.open_high.sum())}/{branch.open_high.size}")

if __name__ == "__main__":
    main()
