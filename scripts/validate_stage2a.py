"""Make the finer reference values of the bands of stage 2a (design section 19.7).

Run: `pixi run validate-2a` (all parts) or `pixi run python scripts/validate_stage2a.py --steady`.

- `--steady`: the rectangular wing of aspect ratio 6 at N 16 x M 32, the finer case of the band
  `test_rectangular_wing_8x16_against_16x32` (`tests/validation/test_steady_bands.py`).

With no flag, the script runs all parts. It writes `tests/validation/data/stage2a_reference.json`
and keeps the parts that it does not run. For each case the file holds its settings, the
identities of its vessel and mesh plan, the version of the package and its values. The keys are
sorted and each value has 12 significant digits, so a second run gives the same file.
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

import hydrosandbox as hs
from hydrosandbox.validation import wings
from hydrosandbox.validation.measure import lift_drag

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "validation" / "data" / "stage2a_reference.json"

SPEED_MS = 6.0
CHORD_M = 0.1
DENSITY_KGM3 = 1025.0
"""The speed, the chord and the water density of all cases of the bands (design section 19.7)."""

DIGITS = 12
"""The significant digits of each value in the file: the last bits of a solve can change with
the order of the sums of the linear algebra library; 12 digits are far inside each band."""

RECTANGULAR_ASPECT_RATIO = 6.0
RECTANGULAR_FINER = (16, 32)
RECTANGULAR_INCIDENCE_RAD = math.radians(4.0)
"""The finer case of the rectangular band: uncambered, AR 6, N 16 x M 32 (chordwise by
spanwise), 4 degrees (design section 19.7)."""


class Steady(NamedTuple):
    """The coefficients of a captive case on the planform area, and its result."""

    lift_coefficient: float
    drag_coefficient: float
    result: hs.Result


def steady_coefficients(
    vessel: hs.Vessel[Any], plan: hs.MeshPlan, incidence_rad: float, area_m2: float
) -> Steady:
    """The lift and drag coefficients of a captive case at `SPEED_MS` and `incidence_rad`.

    The mesh is `hs.mesh` (the gates must pass). The body velocities give the incidence:
    `surge = U cos(alpha)`, `heave = U sin(alpha)`. The lift and the drag are the force normal
    to and along the velocity of the body origin (`lift_drag`), over `0.5 rho U^2 area_m2`.
    """
    mesh = hs.mesh(vessel, plan)
    sim = hs.build(vessel, mesh, hs.Config(dt_s=plan.dt_s, density_kgm3=DENSITY_KGM3))
    surge = SPEED_MS * math.cos(incidence_rad)
    heave = SPEED_MS * math.sin(incidence_rad)
    result = sim.captive(hs.Captive({hs.flight.surge: surge, hs.flight.heave: heave}))
    lift, drag = lift_drag(result.total_wrench_body, np.array([surge, 0.0, heave, 0, 0, 0]))
    pressure = 0.5 * DENSITY_KGM3 * SPEED_MS**2 * area_m2
    return Steady(float(lift) / pressure, float(drag) / pressure, result)


def straight_wake_length_m(result: hs.Result) -> float:
    """The length of the straight wake of a captive result: the distance from the leading
    corners to the aft corners of its wake rings."""
    corners = result.fields.wake_corners
    return float(np.max(np.linalg.norm(corners[:, 3] - corners[:, 0], axis=1)))


def _rounded(value: Any) -> Any:
    """`value` with each float at `DIGITS` significant digits, also inside dicts, lists and
    tuples. A tuple becomes a list (JSON writes it as a list)."""
    if isinstance(value, float):
        return float(f"{value:.{DIGITS - 1}e}")
    if isinstance(value, dict):
        return {key: _rounded(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_rounded(item) for item in value]
    return value


def steady() -> dict[str, Any]:
    """The steady part: the rectangular wing at N 16 x M 32."""
    aspect_ratio, (chordwise, spanwise) = RECTANGULAR_ASPECT_RATIO, RECTANGULAR_FINER
    vessel, plan = wings.rectangular(aspect_ratio=aspect_ratio, chord_m=CHORD_M,
                                     chordwise=chordwise, spanwise=spanwise, speed_ms=SPEED_MS)
    start = time.perf_counter()
    values = steady_coefficients(vessel, plan, RECTANGULAR_INCIDENCE_RAD,
                                 aspect_ratio * CHORD_M**2)
    print(f"steady rectangular AR 6, 16 x 32: CL {values.lift_coefficient:.6f}, "
          f"CDi {values.drag_coefficient:.8f} ({time.perf_counter() - start:.1f} s)")
    return {
        "rectangular_ar6_16x32": {
            "settings": {
                "aspect_ratio": aspect_ratio,
                "chordwise": chordwise,
                "spanwise": spanwise,
                "incidence_rad": RECTANGULAR_INCIDENCE_RAD,
                "speed_ms": SPEED_MS,
                "chord_m": CHORD_M,
                "density_kgm3": DENSITY_KGM3,
                "straight_wake_length_m": straight_wake_length_m(values.result),
            },
            "vessel_id": vessel.id,
            "plan_id": plan.id,
            "version": hs.__version__,
            "values": {
                "lift_coefficient": values.lift_coefficient,
                "induced_drag_coefficient": values.drag_coefficient,
            },
        }
    }


PARTS = {"steady": steady}
"""The parts of the script, by flag."""


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Make the finer reference values of the bands of stage 2a."
    )
    for name in PARTS:
        parser.add_argument(f"--{name}", action="store_true", help=f"run the {name} part")
    args = parser.parse_args(argv)
    chosen = [name for name in PARTS if getattr(args, name)] or list(PARTS)
    reference = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
    for name in chosen:
        reference[name] = _rounded(PARTS[name]())
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(reference, sort_keys=True, indent=2) + "\n")
    print(f"written: {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
