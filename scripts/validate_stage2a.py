"""Make the finer reference values of the bands of stage 2a (design sections 19.7 and 19.11) and
the record of stage 2a (design sections 19.2 and 19.7, "Records with no band").

Run: `pixi run validate-2a` (all parts) or `pixi run python scripts/validate_stage2a.py` with:

- `--<part>` for each part of `PARTS`: `--unsteady`, the oscillating wing at N 16 x M 16, the
  finer case of the bands `test_oscillating_wing_*` (`tests/validation/test_unsteady_bands.py`;
  the steady bands make their finer results in the test). The part writes
  `tests/validation/data/stage2a_reference.json` and keeps the parts that it does not run. For
  each case the file holds its settings, the identities of its craft and solve, the version
  of the package and its values.
- `--record` (with `--items` to run some items only, `--workers` processes): the record items
  1 to 6 and 8 to 19 in `docs/validation/stage2a.json`. The file keeps the items that the run does
  not make (and the part `crosscheck` of `scripts/crosscheck_ptera.py`). The script then makes
  the record page `docs/validation/stage2a.md` from the file. Items 14 (`engines`) and 15
  (`free_wake`) need a CUDA device: their jobs run the reference engine, and then this process
  runs the GPU engine and the times (`engines_item`, `free_wake_item`). Items 17
  (`force_balance_trim`) and 19 (`force_balance_step_time`) run in this process on the GPU after
  the jobs, item 19 last; make item 19 alone on a quiet machine
  (`--items force_balance_step_time`).
- `--page`: make the record page again from the record file, and from the step ratios of the
  20 T meshes that item 13f makes again in the script (`_ratio_text`; the file does not hold them).

With no flag, the script runs all parts of `PARTS` and `--record`. In the two files the keys are
sorted and each value has 12 significant digits, so a second run gives the same reference file.

A part or a record case that fails does not stop the others: the file gets each item whose cases
all finished (an item with a failed case keeps its value of the file), the script names each
failed case, and the exit code is 1.
"""

from __future__ import annotations

import argparse
import cmath
import dataclasses
import json
import math
import os
import sys
import time
import traceback
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import partial
from pathlib import Path
from typing import Any, Literal, NamedTuple

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import hydrosandbox as hs
from hydrosandbox.case.cases import BODY_VELOCITIES
from hydrosandbox.definition.craft import command_map_of, frame_tree_of
from hydrosandbox.health import grouped, texts
from hydrosandbox.mesh.gates import step_ratios
from hydrosandbox.mesh.solve import STRUT_LEAST_STRIPS, TIP_INSET
from hydrosandbox.sim.simulator import (
    WAKE_SPANS,
    captive_solve,
    default_wake_length_m,
    force_check_differences,
    largest_span_m,
)
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.kernels import bound_core
from hydrosandbox.solver.reference.loads import free_stream_force
from hydrosandbox.solver.reference.march import MarchInput
from hydrosandbox.solver.reference.march import march as solver_march
from hydrosandbox.solver.reference.step import FlowSettings
from hydrosandbox.validation import wings
from hydrosandbox.validation.analytic import flap_effectiveness, theodorsen_lift, wagner
from hydrosandbox.validation.measure import harmonic, lift_drag
from scripts.validate_lift import run_lines

OUTPUT = ROOT / "tests" / "validation" / "data" / "stage2a_reference.json"

SPEED_MS = 6.0
CHORD_M = 0.1
DENSITY_KGM3 = 1025.0
"""The speed, the chord and the water density of all cases of the bands (design section 19.7)."""

SOLVE_DEFAULTS: dict[str, Any] = {
    field.name: field.default for field in dataclasses.fields(hs.Solve)}
"""The default of each field of `hs.Solve` that has one."""

TE_FRACTION = SOLVE_DEFAULTS["te_fraction"]
"""The first wake ring fraction of each run that does not set its own: the default of
`hs.Solve` (design 19.3 and 19.10). The runs use it and the settings of the two files record
it, so the recorded value is the value of the run."""

FREE_WAKE_M = None
"""The free wake of record items 1 to 14: None, no wake node moves (the wake of design 19.25).
These items are the record of that wake, so each configuration and each `FlowSettings` of this
script has `free_wake_m=FREE_WAKE_M` and its values do not change with the default of
`hs.Solve` (0, the free wake of design 19.31).

A captive case keeps a straight wake for each value, so `steady_coefficients` gives the same
bytes with each value."""

BAND_FREE_WAKE_M = SOLVE_DEFAULTS["free_wake_m"]
"""The free wake of the bands on the oscillating wing (`oscillating_harmonics`, design 19.11,
item 2): the default of `hs.Solve`. Design 19.31, test 7: the bands of 19.7 and 19.11 hold
with the default."""

WAKE_CORE = SOLVE_DEFAULTS["wake_core"]
NO_CORE = 0.0
NO_CORE_SUFFIX = "_no_core"
"""The wake core `delta_v` of the record (design 19.15): `WAKE_CORE`, the default of `hs.Solve`
(1.0, the practical value of `walree1999` §5.2), in each case; `NO_CORE` (0, the law before 19.15)
in the cases of items 9 and 11 that give the value with no core next to it (their keys end with
`NO_CORE_SUFFIX`). The core acts only at points of another lifting part, so a case of one wing has
the same floats for the two values."""

DIGITS = 12
"""The significant digits of each value in the file: the last bits of a solve can change with
the order of the sums of the linear algebra library; 12 digits are far inside each band."""


class Steady(NamedTuple):
    """The coefficients of a captive case on the planform area."""

    lift_coefficient: float
    drag_coefficient: float


def steady_coefficients(
    craft: hs.Craft, solve: hs.Solve, incidence_rad: float, area_m2: float
) -> Steady:
    """The lift and drag coefficients of a captive case at `SPEED_MS` and `incidence_rad`.

    The mesh is `hs.mesh` (the gates must pass). The body velocities give the incidence:
    `surge = U cos(alpha)`, `heave = U sin(alpha)`. The lift and the drag are the force normal
    to and along the velocity of the body origin (`lift_drag`), over `0.5 rho U^2 area_m2`.
    """
    mesh = hs.mesh(craft, solve)
    sim = hs.build(craft, mesh, mesh.solve.with_(
        density_kgm3=DENSITY_KGM3, free_wake_m=FREE_WAKE_M, engine="reference"))
    surge = SPEED_MS * math.cos(incidence_rad)
    heave = SPEED_MS * math.sin(incidence_rad)
    result = sim.captive(hs.Captive({hs.flight.surge: surge, hs.flight.heave: heave}))
    lift, drag = lift_drag(result.total_wrench_body, np.array([surge, 0.0, heave, 0, 0, 0]))
    pressure = 0.5 * DENSITY_KGM3 * SPEED_MS**2 * area_m2
    return Steady(float(lift) / pressure, float(drag) / pressure)


def rounded(value: Any) -> Any:
    """`value` with each float at `DIGITS` significant digits, also inside dicts, lists and
    tuples. A tuple becomes a list (JSON writes it as a list)."""
    if isinstance(value, float):
        return float(f"{value:.{DIGITS - 1}e}")
    if isinstance(value, dict):
        return {key: rounded(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [rounded(item) for item in value]
    return value


# The record (design 19.2 and 19.7, "Records with no band"): values declared, no band. The
# record file holds the measured values and the settings; `page` makes the tables of the record
# page (with the differences) from the file.

RECORD_FILE = ROOT / "docs" / "validation" / "stage2a.json"
RECORD_PAGE = ROOT / "docs" / "validation" / "stage2a.md"

RECORD_ASPECT_RATIO = 6.0
RECORD_SPANWISE = 16
RECORD_CHORDWISE = (2, 3, 4, 8, 16)
CAMBER_STEADY_CHORDWISE = (2, 3, 4, 8, 16, 32)
CAMBER_RATIO = 0.025
RECORD_K = 0.20
RECORD_INCIDENCE_RAD = math.radians(4.0)
RECORD_WAKE_CHORDS = 30.0
"""Items 1 and 2: the rectangular wing of aspect ratio 6 with 16 strips and the free tip width
`TIP_INSET` (`walree1999` §2.5; design 19.11, item 1a), chordwise 2 to 16 (32 for the steady
cambered case), `dt = c / (N U)`; k = 0.20 about a mean incidence of 4 degrees (0 for the
cambered section, f/c = 0.025); wake 30 chords (the setting of the Task 9 dispatch)."""

HEAVE_ANGLE_RAD = math.radians(1.0)
PITCH_AMPLITUDE_RAD = math.radians(1.0)
PERIODS = 3
"""The oscillating cases: heave velocity amplitude `U tan(1 deg)`, pitch amplitude 1 degree
about the quarter chord (the body origin), 3 periods, the first harmonic of the last one."""

STAND_IN_ASPECT_RATIO = 2000.0
STAND_IN_WAKE_CHORDS = 75.0
"""The 2-D stand-in of the bands (`tests/validation/test_unsteady_bands.py`): one strip of
aspect ratio 2000, `hs.mesh_unchecked`, wake 75 chords."""

TE_FRACTIONS = (0.2, 0.25, 0.3)
WAGNER_INCIDENCE_RAD = math.radians(1.0)
WAGNER_CHORDWISE = 8
WAGNER_TRAVEL = (0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0, 10.0, 20.0)
WAGNER_BAND = 0.03
"""Item 3: the Wagner case of the band test at the three fractions of `katz1991` §13.12."""

FIRST_ORDER_CHORDWISE = (4, 8, 16)
FIRST_ORDER_K = 0.25
FIRST_ORDER_TE_FRACTIONS = (0.2, 0.25)
"""Item 3: the 2-D heave case at k = 0.25 with 4, 8 and 16 rings (`dt = c / (N U)`)."""

STEP_RATIOS = (0.5, 1.0, 2.0)
STEP_RATIO_K = 0.10
STEP_RATIO_CHORDWISE = 8
"""Item 4: U dt / (ring chord) at the limits of the `step_ratio` gate and 1, on the 2-D pitch
case at k = 0.10 with 8 rings."""

FLAP_CHORD_RATIO = 0.25
FLAP_CHORDWISE = (4, 8, 16, 32)
FLAP_ANGLE_RAD = math.radians(2.0)
FLAP_STEP_CHORDWISE = 8
FLAP_STEP_TRAVEL = (0.0, 0.125, 0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 10.0, 20.0)
"""Item 5: the 2-D stand-in with a flap of 0.25 chord (the hinge on a ring edge for each count);
the steady `d(alpha) / d(beta)` from two captive cases at 2 degrees; a flap step of 2 degrees at
8 rings, 20 chords of travel after the step."""

CRAFT = (("minipoc", 6.0), ("kitefoil", 4.0))
CRAFT_INCIDENCE_RAD = math.radians(2.0)
CRAFT_STEPS = 40
"""Item 6: the saved craft, captive with heave for an incidence of 2 degrees; the mean wall time
of one step of a 40-step `prescribed` run."""

BOAT_DT_S = 0.005
BOAT_SPEED_MS = 6.0
BOAT_SPEED_RANGE_MS = (4.0, 10.0)
BOAT_DURATION_S = 1.5
"""Items 8 and 9: the reference boat, `hs.Solve` at dt 5 ms, 6 m/s, 4 to 10 m/s,
`hs.mesh`, `hs.Solve` with the wake length and the wake core of the case and
`FREE_WAKE_M`, 1.5 s."""

DEFAULT_WAKE_HEAVE_MS = 0.1
LONG_WAKE_M = 8.0
"""Item 8: surge 6 m/s and heave 0.1 m/s held; the settled march (the last step) against the
captive case, with the wake of 2 lattice spans (the rule before the fix wave), the default and
8 m."""

CROSSING_HEAVE = (0.1, 0.3, 2.0)
CROSSING_FROM_S = 0.5
SHORT_WAKE_M = 0.5
"""Item 9: surge 6 m/s, heave `Sine(0.1, 0.3, 2 Hz)`; measured from 0.5 s. The default wake
reaches the elevator; a wake of 0.5 m does not (the elevator leading edge is 0.70 m behind the
trailing edge of the front foil). The default wake runs with `WAKE_CORE` and with `NO_CORE`."""

SPANWISE_COUNTS = (8, 16, 32, 64)
SPANWISE_CHORDWISE = 8
SPANWISE_TIP_INSETS = (0.0, TIP_INSET)
"""Item 10: the wing of aspect ratio 6 at 4 degrees with 8 chordwise rings, captive, with 8 to 64
strips, with no free tip width and with the free tip width of the source. The reference is the
value extrapolated to 1/M -> 0, linear in 1/M from the two finest counts of the layout with the
free tip width (design 19.11, item 2, row 2; `walree1999` §3.2)."""

WEBER_FILE = ROOT / "tests" / "validation" / "data" / "weber_brebner.json"
WEBER_SPAN_M = 2.489
WEBER_ASPECT_RATIO = 5.0
WEBER_PAPER_ASPECT_RATIO = 4.9
WEBER_SWEEP_DEG = 45.0
WEBER_MESHES = {"8_32": (8, 32, WEBER_ASPECT_RATIO), "16_64": (16, 64, WEBER_ASPECT_RATIO),
                "paper_8_32": (8, 32, WEBER_PAPER_ASPECT_RATIO)}
WEBER_STRIP_ANGLE_DEG = 4.2
"""Item 16, the swept wing of Weber and Brebner (`alvarez2024a` §III.A). The numbers of the
experiment are in `WEBER_FILE` with their source. The planform values are those of the example
`references/FLOWUnsteady/examples/wing/wing.jl`: span 2.489 m (line 37), `b / c` 5 (line 38),
sweep 45 degrees (line 42), no taper, twist or dihedral. `alvarez2024a` says aspect ratio 4.9 and
span 2.5 m: the mesh "paper_8_32" gives that ratio at the same span. The meshes are chordwise
rings by strips by aspect ratio: 8 x 32 is the mesh of the band test of the untapered wings of
aspect ratio 4 (`test_untapered_wings_of_aspect_ratio_4`), 16 x 64 is the finer one. The sectional
lift is given at `WEBER_STRIP_ANGLE_DEG` on the two meshes of aspect ratio 5. The incidence is
the geometric angle; the section is flat (thickness and camber of the RAE 101 are not in the
lattice)."""

LAYOUT_FACTORS = (1, 2, 4, 8)
LAYOUT_BOAT_STRIPS = (8, 12, 16, 20, 24, 32, 48, 64)
LAYOUT_BOAT_FRONT_STRIPS = (12, 14, 18, 20)
LAYOUT_BOAT_ELEVATOR_STRIPS = 16
"""Item 11: the craft of item 6 in the case of item 6, with the saved solve and with strips 2, 4 and
8 times finer on each lifting part (`max_ring_aspect` divided and `least_strips` multiplied by the
factor; design 19.13, "Prototype values"). Each value is compared with the value of the two finest
meshes, extrapolated with an assumed order of 2, `v8 + (v8 - v4) / 3`; the page gives the
differences between successive meshes and their ratios, which show if the record has that order.
The reference boat, captive at surge 6 m/s (the case of the finding of design 19.13 on the
elevator), with `least_strips` `LAYOUT_BOAT_STRIPS` on the front foil and on the elevator, and with
`LAYOUT_BOAT_FRONT_STRIPS` on the front foil and `LAYOUT_BOAT_ELEVATOR_STRIPS` on the elevator.
Each case of item 11 runs with `WAKE_CORE` (the key of the craft) and with `NO_CORE` (the key with
`_no_core`; design 19.15)."""

TEE_PLACES_M = (0.01, -0.005, -0.01, -0.0125, -0.025)


def tee_place(strut_x_m: float) -> str:
    """Item 12a: the shape name of the flat T with the strut leading edge at x = `strut_x_m`."""
    return f"place_{strut_x_m * 1e3:+g}"


TEE_SHAPES: dict[str, tuple[float, float, float, tuple[float, ...]]] = {
    "flat": (CHORD_M, CHORD_M, 0.0, (0.0, 0.001, 0.002)),
    "unequal": (0.14, CHORD_M, -0.01, (0.0, 0.002)),
    **{tee_place(x_m): (CHORD_M, CHORD_M, x_m, (0.0, 0.002)) for x_m in TEE_PLACES_M},
}
TEE_HEAVE_MS = 0.2
TEE_SWAYS_MS = (0.0, 0.5)
JUNCTION_SWAYS_MS = (0.0, 0.25, 0.5)
JUNCTION_FINE_STRIPS = (64, 32)
JUNCTION_STRUT_STRIPS = (4, 8, 16, 32)
JUNCTION_RULE_C = "rule_c"
JUNCTION_WAKE_CORE_ONLY = "no_junction_core"
JUNCTION_NO_CORE = "no_core"
JUNCTION_VARIANTS = (JUNCTION_RULE_C, JUNCTION_WAKE_CORE_ONLY, JUNCTION_NO_CORE)
TIP_PLATE_STRIPS = ((16, 8), (32, 16), (64, 32))
LONE_WING_STRIPS = 32
TIP_PLATE_VARIANTS = (JUNCTION_RULE_C, JUNCTION_WAKE_CORE_ONLY)
TIP_PLATE_SURGE_MS = 6.0
TIP_PLATE_HEAVE_MS = 0.42
TIP_PLATE_WING_Y_M = (-0.3, 0.3)
TIP_PLATE_Z_M = (0.35, 0.45, 0.55)
TIP_PLATE_SPAN_M = TIP_PLATE_WING_Y_M[1] - TIP_PLATE_WING_Y_M[0]
TIP_PLATE_HEIGHT_M = TIP_PLATE_Z_M[2] - TIP_PLATE_Z_M[0]
HOERNER_K = 1.9
"""Item 12: the junction of a strut and a foil (design 19.17). 12a: T-foils (`tee`) at surge
`BOAT_SPEED_MS` and heave `TEE_HEAVE_MS`, with the sways `TEE_SWAYS_MS`. `TEE_SHAPES`: for each
shape, the foil chord, the strut chord, the x of the strut leading edge and the gaps between the
strut foot and the foil. "flat": the flat T of design 19.17, measure 2; "unequal": a foil chord
of 0.14 m under a strut of 0.10 m with its leading edge 10 mm aft (the chords of the front
junction of the reference boat); `tee_place(x)` for each x of `TEE_PLACES_M`: the flat T with
the strut leading edge at that x (the places of the strut, design 19.18, correction 7; the flat
T is the place 0). 12b: the reference boat captive at surge `BOAT_SPEED_MS` with the sways
`JUNCTION_SWAYS_MS`, with the solve of `hs.Solve` (`"default"`) and with
`least_strips` `JUNCTION_FINE_STRIPS` on the two foils and on the two struts (`"fine"`). Each
case of 12a and 12b runs in the three variants of `JUNCTION_VARIANTS`: `JUNCTION_RULE_C`, the
default (`wake_core` 1: the wake core and the junction core); `JUNCTION_WAKE_CORE_ONLY`, the
wake core with no junction core (no public setting: `_captive_parts` with `junction_core` 0);
`JUNCTION_NO_CORE`, `wake_core` 0 (neither). Each case of 12a and 12b also records the force
check (design 19.19, decision 2; a diagnostic with no limit and no health line, design 19.21):
the largest part difference of `force_check_differences`. 12c: the reference boat at sway 0.5
m/s, `JUNCTION_RULE_C`, with `least_strips` `JUNCTION_STRUT_STRIPS` on the two struts. 12d:
the wing of design 19.19, measure 1 (the wing ends at the y of `TIP_PLATE_WING_Y_M`) between
two tip plates with sections at the z of `TIP_PLATE_Z_M` (`tip_plates`), with the strips of
`TIP_PLATE_STRIPS` (wing, each plate), in the variants `TIP_PLATE_VARIANTS`, and the wing
alone with `LONE_WING_STRIPS` strips (`lone_wing`; one part, so no junction core), captive at
surge `TIP_PLATE_SURGE_MS` and heave `TIP_PLATE_HEAVE_MS`. The page compares the drag over the
lift squared, against that of the wing alone, with `1 / (1 + k h / b)`, `k` = `HOERNER_K`
(`hoerner1965` chapter VII, equation 18: "about 1.9"), `h` = `TIP_PLATE_HEIGHT_M`, `b` =
`TIP_PLATE_SPAN_M`."""

JUNCTION_WAKE_SHAPES: dict[str, dict[str, Any]] = {
    "equal": {},
    "ahead_flat": {"foil_chord_m": 0.14, "strut_x_m": -0.01},
    "ahead_4412": {"foil_chord_m": 0.14, "strut_x_m": -0.01, "foil_airfoil": "4412",
                   "strut_end_z_m": 0.444},
    "behind_flat": {"strut_chord_m": 0.13},
    "behind_4412": {"strut_chord_m": 0.13, "foil_airfoil": "4412", "strut_end_z_m": 0.444},
}
JUNCTION_WAKE_MESHES = ((16, 8, 4), (32, 16, 4), (64, 32, 4), (64, 32, 8))
JUNCTION_WAKE_SWAY_MS = 0.5
JUNCTION_WAKE_LENGTH_M = 3.0
JUNCTION_WAKE_DURATION_S = 0.7
JUNCTION_WAKE_BAND_N = 1.5
JUNCTION_WAKE_PROTOTYPE_N: dict[str, tuple[float, ...]] = {
    "equal": (-5.85, -5.90, -5.64, -6.40), "ahead_flat": (-4.03, -3.87, -3.95, -4.40),
    "ahead_4412": (-3.52, -3.53, -3.82, -4.21), "behind_flat": (-7.61, -7.96, -8.21, -8.78),
    "behind_4412": (-7.59, -7.93, -8.07, -8.64)}
"""Item 13: the wakes at a junction (design 19.23, rules D, E and F). The T of `tee` with no gap
(`strut_end_z_m` where the shape gives it) in the shapes of `JUNCTION_WAKE_SHAPES` (the keywords
of `tee`): "equal", the flat T (equal chords, one trailing edge); "ahead_flat", a foil chord of
0.14 m with the strut leading edge 10 mm aft (the strut trailing edge is 30 mm ahead of that of
the foil); "behind_flat", a strut chord of 0.13 m (30 mm behind); "_4412", the same with a NACA
4412 foil and the strut foot defined 6 mm above the chord line of the foil (the foot snap of
rule F puts it on the foil). The meshes of `JUNCTION_WAKE_MESHES`: foil strips, strut strips and
chordwise rings of the two parts. Each case: the captive solve (`captive_solve`, the solve of
`Simulator.captive`) at surge `BOAT_SPEED_MS`, heave `TEE_HEAVE_MS` and the sways 0 and
`JUNCTION_WAKE_SWAY_MS`, and a march (`Simulator.prescribed`) of `JUNCTION_WAKE_DURATION_S` from
rest with the same motions (`hs.Solve` with `wake_length_m=JUNCTION_WAKE_LENGTH_M`,
`free_wake_m=FREE_WAKE_M`, dt `BOAT_DT_S`), at its last step. "dFz" is the change of the total
Fz with the sway. The bands of design 19.23 (hard; `JUNCTION_WAKE_BAND_N`, no source): band 1, for
each shape the largest minus the smallest captive far-field dFz over the four meshes; band 2, for
each shape and mesh the march-end dFz minus the captive dFz, both from the loads; band 3, for
each shape the largest minus the smallest march-end dFz over the four meshes.
`JUNCTION_WAKE_PROTOTYPE_N`: the captive far-field dFz of the prototype of design 19.23 on the
four meshes (for the page only; the foot snap of the prototype is not that of the code on the
cambered foil)."""


def _no_angles(*_: Any) -> dict[Any, Any]:
    return {}


class EngineMarch(NamedTuple):
    """Item 14: a march of `ENGINE_STEPS` steps: the craft (`ENGINE_CRAFT`), the motion (laws of
    `hs.flight` quantities), the angle laws of the parts (`angles(craft)`), the gust, and
    the wake settings of the case (None: the defaults of `hs.Solve`)."""

    craft: str
    motion: dict[Any, Any]
    angles: Callable[[Any], dict[Any, Any]] = _no_angles
    gust: hs.SineGust | None = None
    wake_length_m: float | None = None
    wake_core: float | None = None


class EngineCaptive(NamedTuple):
    """Item 14: a captive case: the craft, the body velocities, the band (`"run"`: the run band
    and the residual band; `"limit"`: a case near or past 90 degrees (design 19.29), recorded with
    `engine_limit`), the angles (`angles(craft, layout)`), `past_servo`: True when an
    angle is outside the travel of its joint, which `Simulator.captive` refuses (such a case runs
    on the engine of the simulator, `engine_values`), and for a limit case `signed_deg`: the
    leeway plus the yaw angle of the aft parts, with its sign (degrees)."""

    craft: str
    motion: dict[Any, float]
    band: str
    angles: Callable[[Any, Layout], dict[Any, float]] = _no_angles
    past_servo: bool = False
    signed_deg: float | None = None


def _each_joint(_: Any, lay: Layout) -> dict[Any, float]:
    return dict.fromkeys(lay.joint_signals, ENGINE_JOINT_RAD)


def _leeway(leeway_deg: float, yaw_rad: float) -> EngineCaptive:
    """Item 14: the reference boat at `BOAT_SPEED_MS` with a leeway of `leeway_deg` (sway to
    port) and the aft yaw joint at `yaw_rad`."""
    leeway = math.radians(leeway_deg)
    return EngineCaptive("boat", _leeway_motion(leeway_deg), "limit",
                         lambda craft, _: ({craft.thing("yaw", hs.Joint).angle: yaw_rad}
                                           if yaw_rad else {}),
                         signed_deg=math.degrees(leeway + yaw_rad))


def _leeway_motion(leeway_deg: float) -> dict[Any, float]:
    leeway = math.radians(leeway_deg)
    return {hs.flight.surge: BOAT_SPEED_MS * math.cos(leeway),
            hs.flight.sway: -BOAT_SPEED_MS * math.sin(leeway)}


def _limit_name(leeway_deg: float, yaw_rad: float) -> str:
    joint = f"yaw {yaw_rad:+g} rad" if yaw_rad else "no joint angle"
    return f"leeway {leeway_deg:g} deg {joint}"


ENGINE_STEPS = 200
ENGINE_TEE_MESH = (32, 16, 4)
ENGINE_TEE_SHAPES: dict[str, dict[str, Any]] = {
    "t_equal": {}, "t_ahead_flat": {"strut_x_m": -0.03},
    "t_ahead_4412": {"strut_x_m": -0.03, "foil_airfoil": "4412"},
    "t_behind_flat": {"strut_x_m": 0.03},
    "t_behind_4412": {"strut_x_m": 0.03, "foil_airfoil": "4412"}}
ENGINE_CRAFT = ("boat", "minipoc", *ENGINE_TEE_SHAPES)
ENGINE_MINIPOC_MS = 8.0
ENGINE_LEEWAY_RAD = math.radians(10.0)
ENGINE_JOINT_RAD = math.radians(15.0)
ENGINE_NO_CORE_RUN = "boat short wake"
ENGINE_LIMIT_CASES = ((70.0, 0.35), (71.0, 0.35), (75.0, 0.35), (80.0, 0.35), (85.0, 0.35),
                      (75.0, -0.35), (80.0, -0.35), (85.0, -0.35), (85.0, 0.0))
ENGINE_INSIDE_DEG = 91.5
ENGINE_PAST_DEG = 95.0
_MINIPOC_MOTION = {hs.flight.surge: ENGINE_MINIPOC_MS * math.cos(CRAFT_INCIDENCE_RAD),
                   hs.flight.heave: ENGINE_MINIPOC_MS * math.sin(CRAFT_INCIDENCE_RAD)}
_TEE_MOTION = {hs.flight.surge: BOAT_SPEED_MS, hs.flight.heave: TEE_HEAVE_MS,
               hs.flight.sway: JUNCTION_WAKE_SWAY_MS}
ENGINE_MARCHES: dict[str, EngineMarch] = {
    "boat sway heave flap": EngineMarch(
        "boat", {hs.flight.surge: 6.0, hs.flight.sway: hs.Sine(0.0, 0.5, 4.0),
                 hs.flight.heave: hs.Sine(0.1, 0.3, 6.0, 0.4)},
        lambda craft: {craft.thing("flap_port", hs.Flap).angle: hs.Sine(0.0, 0.1, 5.0),
                       craft.thing("yaw", hs.Joint).angle: hs.Step(0.0, 0.05, at_s=0.1)}),
    "boat rake held": EngineMarch("boat", {hs.flight.surge: 6.0, hs.flight.sway: 0.5},
                                  lambda craft: {craft.thing("rake", hs.Joint).angle: 0.03}),
    "boat gust": EngineMarch("boat", {hs.flight.surge: 6.0, hs.flight.sway: 0.3}, gust=hs.SineGust(
        amplitude_ms=(0.0, 0.0, 0.1), wavelength_m=2.0, along=(2.0, 0.0, 0.0), phase_rad=0.5)),
    "boat stop and go": EngineMarch("boat", {
        hs.flight.surge: hs.Samples((0.0, 0.03, 0.035, 0.1, 0.105, 0.2),
                                    (6.0, 6.0, 0.0, 0.0, 6.0, 6.0)),
        hs.flight.heave: 0.2}),
    ENGINE_NO_CORE_RUN: EngineMarch("boat", {hs.flight.surge: 6.0, hs.flight.sway: 0.5},
                                    wake_length_m=0.6, wake_core=NO_CORE),
    "boat no wake": EngineMarch("boat", {hs.flight.surge: 6.0}, wake_length_m=0.001),
    "minipoc": EngineMarch("minipoc", _MINIPOC_MOTION),
    **{shape: EngineMarch(shape, _TEE_MOTION) for shape in ENGINE_TEE_SHAPES},
}
ENGINE_CAPTIVE: dict[str, EngineCaptive] = {
    "boat sway flap": EngineCaptive(
        "boat", {hs.flight.surge: 6.0, hs.flight.sway: 0.5, hs.flight.heave: 0.2}, "run",
        lambda craft, _: {craft.thing("flap_port", hs.Flap).angle: 0.05,
                          craft.thing("rake", hs.Joint).angle: 0.02}),
    "boat pitch rate": EngineCaptive("boat", {hs.flight.surge: 6.0, hs.flight.pitch_rate: 0.1},
                                     "run"),
    "boat leeway 10 deg joints 15 deg": EngineCaptive(
        "boat", {hs.flight.surge: 6.0, hs.flight.sway: 6.0 * math.tan(ENGINE_LEEWAY_RAD)}, "run",
        _each_joint, past_servo=True),
    "minipoc": EngineCaptive("minipoc", _MINIPOC_MOTION, "run"),
    "minipoc leeway 10 deg joints 15 deg": EngineCaptive(
        "minipoc", {**_MINIPOC_MOTION, hs.flight.sway:
                    _MINIPOC_MOTION[hs.flight.surge] * math.tan(ENGINE_LEEWAY_RAD)}, "run",
        _each_joint, past_servo=True),
    **{shape: EngineCaptive(shape, _TEE_MOTION, "run") for shape in ENGINE_TEE_SHAPES},
    **{_limit_name(leeway, yaw): _leeway(leeway, yaw) for leeway, yaw in ENGINE_LIMIT_CASES},
}
ENGINE_TIMING_CRAFT = ("minipoc", "boat")
ENGINE_TIMING_SPEEDS_MS = (4.0, 6.0, 10.0)
ENGINE_TIMING_SWAY_MS = 0.5
ENGINE_TIMING_HEAVE_MS = 0.2
ENGINE_WARM_STEPS = 200
ENGINE_TIMED_STEPS = 1000
ENGINE_PHASE_STEP = 600
ENGINE_REPEATS = 300
ENGINE_BUILDS = 5
ENGINE_BEAM_FLOW = (0.0, BOAT_SPEED_MS, 0.0, 0.0, 0.0, 0.0)
"""Item 14: the two engines (design 19.27, "Record"; plan 2026-11-24-stage2b-warp-engine, task
10). Each case runs through `hs.build` with the engine `"reference"` and the engine `"warp"`.

- `ENGINE_MARCHES`: the twelve marches of `tests/solver/device/runs.py` (`RUNS`, the marches of
  the proof probe of design 19.25), `ENGINE_STEPS` steps each. The craft of `ENGINE_CRAFT`: the
  reference boat with the default solve, the saved MiniPOC, and the T shapes of
  `ENGINE_TEE_SHAPES` (the keywords of `tee`) with no gap at `ENGINE_TEE_MESH` (foil strips,
  strut strips, chordwise rings); the solve of the mesh (`mesh.solve`) with the wake
  settings of the case and `free_wake_m=FREE_WAKE_M`. `ENGINE_NO_CORE_RUN` has `wake_core` 0:
  outside the band by rulings P6 and P13 (the reference says that this state is not valid).
- `ENGINE_CAPTIVE`: the captive cases of `tests/solver/device/test_captive.py` (`CAPTIVE`;
  band `"run"`), and the cases near and past 90 degrees (band `"limit"`): the boat at
  `BOAT_SPEED_MS` with the leeway (sway to port) and the aft yaw angle of `ENGINE_LIMIT_CASES`
  (0.35 rad is the travel limit of the yaw joint). When the flow is more than 90 degrees from the
  chord of a part, with its joint angle counted with its sign, the part is outside the lattice
  model and the simulator gives the health line of `sim.validity` on the two engines (design
  19.29). Measured with this joint: the engines agree in the bands at 91.5 degrees, not at
  95.1. A limit case with a signed angle (`EngineCaptive.signed_deg`) below `ENGINE_INSIDE_DEG`
  is inside the limit; above `ENGINE_PAST_DEG` it is past the limit (`engine_limit`).
  The cases of `FAR` of that test file
  have a surge of 0, which `hs.Captive` refuses: they are not in the record.
- For each case: the largest force (moment) difference of a part component over the largest
  part force (moment) magnitude of the reference, the largest relative residual of the solve,
  the health lines that only the device result has, and whether the other lines are those of
  the reference; for a captive case the count of solve runs (ruling P19). For each craft:
  `Simulator.fp32_difference` of a GPU build (decision 14, the case of ruling P22).
- The flow-step time on the GPU (no pass value: the pass value of design 19.1 is for the step
  with the particle wake and the image; this is the ring wake, no particle wake, no image): for
  each craft of `ENGINE_TIMING_CRAFT` and each surge of `ENGINE_TIMING_SPEEDS_MS`, with a sway of
  `ENGINE_TIMING_SWAY_MS` and a heave of `ENGINE_TIMING_HEAVE_MS`, `ENGINE_TIMED_STEPS` steps of
  `DeviceEngine.step` after `ENGINE_WARM_STEPS` steps; the time of each phase, each launched
  alone in its own graph `ENGINE_REPEATS` times on the state after `ENGINE_PHASE_STEP` steps; a
  captive solve with 1 run and with 2 runs (the beam flow `ENGINE_BEAM_FLOW` at the level of the
  engine); a build with each engine (`ENGINE_BUILDS` builds after one)."""

FREE_DEFAULT_M = SOLVE_DEFAULTS["free_wake_m"]
FREE_WING_CHORDWISE = (4, 8)
FREE_BOAT_STEPS = 300
FREE_CRAFT_STEPS = 250
FREE_KITEFOIL_MS = (5.0, 6.0)
FREE_MINIPOC_MS = 8.0
FREE_HEAVES = ((0.02, 2.0), (0.01, 6.0))
FREE_LIMITS_M = (0.0, 0.4, math.inf)
FREE_LONG_STEPS = 800
FREE_TIMING_STEPS = 200
FREE_TIMING_CRAFT = ("boat", "minipoc")
FREE_SHEETS: dict[str, tuple[str, tuple[str, ...]]] = {
    "boat": ("front_foil", ("elevator",)), "kitefoil": ("front_wing", ("stabiliser",)),
    "minipoc": ("front_foil", ("elevator_port", "elevator_stbd"))}
FREE_CRAFT: dict[str, tuple[str, float, float, int, int]] = {
    "boat": ("boat", BOAT_SPEED_MS, 0.0, 1, FREE_BOAT_STEPS),
    "boat_x2": ("boat", BOAT_SPEED_MS, 0.0, 2, FREE_BOAT_STEPS),
    **{f"kitefoil_{speed:g}": ("kitefoil", speed, 2.0, 1, FREE_CRAFT_STEPS)
       for speed in FREE_KITEFOIL_MS},
    "minipoc": ("minipoc", FREE_MINIPOC_MS, 2.0, 1, FREE_CRAFT_STEPS),
}
"""Item 15: the free ring wake (design 19.31, "Tests and bands", tests 1 to 3, 5, 6 and the
records of test 9; plan 2026-11-25-free-ring-wake, task 8). No pass value: the tests of the
bands are `tests/validation/test_free_wake_wing.py` and `test_free_wake_craft.py`.

- The lone wing of tests 1 to 3 (`tests/validation/free_wake_wing.py`, the reference engine,
  `free_wake_m=math.inf`) with `FREE_WING_CHORDWISE` rings along the chord: the values of the
  tests and of their records, in jobs of the pool.
- The rest runs on the GPU engine (`hs.build`), in this process after the jobs. The table of
  design 19.31 "What the prototype measured", made again with `free_wake_m` None and with
  `FREE_DEFAULT_M` (the default of `hs.Solve`): the craft of `FREE_CRAFT` (the craft, the
  surge speed, the incidence in deg, the factor of the least strip counts, the steps). The
  boat is the reference boat with the solve of item 14 (`free_wake_craft.boat`); the kitefoil
  at 5 m/s is at the top of the speed range of its solve (3 to 5 m/s), 6 m/s is the speed of
  the prototype; the MiniPOC is at 8 m/s. For each: the Fz of each lifting part (the mean of
  the last 20 steps), the height of the sheet of the front part below the trailing edge of
  each aft part of `FREE_SHEETS` (the method of the prototype, `fw.sheet_height`), the largest
  node speed, and the health lines.
- The two heave cases of `FREE_HEAVES` (amplitude m, frequency Hz) of the boat at 6 m/s,
  `FREE_BOAT_STEPS` steps: the first harmonic of the elevator Fz over the last whole periods
  (the first period out), and the roughness (the RMS of the second difference from step to
  step; the method of the prototype, `heave_table.py`).
- Test 5 (`FREE_LIMITS_M`, the mesh x2, `FREE_LONG_STEPS` steps) and test 6 (the side-shift
  sweep), with the functions of `tests/validation/free_wake_craft.py`.
- The step time of `FREE_TIMING_CRAFT` with `free_wake_m` None, 0 and `math.inf`: the method of
  task 6 of the plan (the p50 of the wall time of `FREE_TIMING_STEPS` calls of
  `DeviceEngine.step` with its read of the output; boat surge 6, sway 0.5, heave 0.2 m/s;
  MiniPOC 8 m/s at 2 deg). The budget of design 19.1 is 4 ms; not a pass value."""

TRANSITIONS: tuple[Literal["tripped", "free"], ...] = ("tripped", "free")
TRIM_CRAFT_NAMES = ("propelled_boat", "minipoc")
SOLVED_ROWS = (hs.rows.force_x, hs.rows.force_z, hs.rows.moment_y)
SPEED_BACK_GUESS_MS = 5.5
THRUST_SLOPE_STEP_MS = 0.01
"""Items 17 and 19: the force balance (design 19.36, "Tests and records" 6 and 11; plan
2026-11-27-force-balance, task 12). The craft are those of `tests/trim_craft.py`, on the GPU
engine, at 6 m/s, with the default `hs.Solve` (free wake on): the propelled boat (the reference
boat with the cubics of `tests/sim/test_propulsion.py` on its propeller and the tables of
`tests/data/tables/boat`) and the saved MiniPOC (its open-water records and its tables, the two
shafts tied).

- Item 17 (`force_balance_trim`): for each craft and each setting of `TRANSITIONS`, the trim of
  three rows (speed pinned): the pitch, the rake command, the shaft speed, the force along x of
  each term (the method of `tests/sim/test_trim_force_x.py::_terms`), each propeller, and the
  speed that the trim finds with the shaft pinned and the surge free (guess
  `SPEED_BACK_GUESS_MS`). For the MiniPOC also the linear model at its trim with no viscous
  record and with each setting: the eigenvalues and the thrust slope `dT/du` of the two
  propellers (a central difference of `propeller_loads` with `THRUST_SLOPE_STEP_MS` on the
  surge, the shaft speed held).
- Item 19 (`force_balance_step_time`): a release of the trim with `advance`, the p50 of
  `STEP_TIME_STEPS` steps, `STEP_TIME_REPEATS` times, after `STEP_TIME_WARM_STEPS` steps: the
  whole step, the flow step (`Outputs.flow_step_s`) and the host part (the difference of the
  two p50), with the load average of the machine. The cases of `STEP_TIME_CASES`: the craft of
  stage 2 (the reference boat with the stand-in thrust; the MiniPOC with no open-water record)
  and the craft of 19.36 with no viscous record and with the tripped tables. The method is that
  of the quiet session of design 19.34 ("Results of 19.34"); run the item alone."""

STEP_TIME_CASES: tuple[tuple[str, str | None], ...] = (
    ("boat", None), ("propelled_boat", None), ("propelled_boat", "tripped"),
    ("minipoc_stage2", None), ("minipoc", None), ("minipoc", "tripped"))
STEP_TIME_STEPS = 300
STEP_TIME_REPEATS = 3
STEP_TIME_WARM_STEPS = 100
STEP_TIME_19_34_MS = {"boat": (2.09, 2.18), "minipoc": (4.16, 4.26)}
"""Item 19: the whole `advance` of design 19.34 at 6 m/s ("Results of 19.34", the quiet session:
the reference boat and the MiniPOC of stage 2, load average 1.5 to 2.1)."""

MARTINEZ_FILE = ROOT / "tests" / "validation" / "data" / "martinezbarbera2025_deep.json"
OCANA_FILE = ROOT / "tests" / "validation" / "data" / "ocanablanco2017_drag.json"
"""Item 18 (`kitefoil_drag`; design 19.36, "Tests and records" 10): the saved kitefoil with its
tables, captive on the reference engine (`free_wake_m` None, as items 1 to 14), in the water of
`MARTINEZ_FILE`, for each setting of `TRANSITIONS`: at each row of the tank data, and at the
speed and incidence of the RANS of `OCANA_FILE`. No band."""
KITEFOIL_MEAN_CHORD_M = 0.0735
"""Item 18: the mean chord of the main foil of `martinezbarbera2025` and `ocanablanco2017`
(Table 1 of each): the chord of the Reynolds numbers of the papers."""

RECORD_ITEMS = ("resolution", "camber", "te_fraction", "first_order", "step_ratio", "flap",
                "craft", "default_wake", "wake_crossing", "spanwise", "layout", "junction",
                "junction_wake", "engines", "free_wake", "weber_brebner", "force_balance_trim",
                "kitefoil_drag", "force_balance_step_time")
"""The items of the record, in the order of their numbers (1 to 6, 8 to 19). The cross-check
(`crosscheck`, item 7) is written by `scripts/crosscheck_ptera.py`."""


def omega_rad_s(k: float) -> float:
    """The circular frequency of the reduced frequency `k = w c / (2 U)`."""
    return 2.0 * k * SPEED_MS / CHORD_M


def step_count(duration_s: float, dt_s: float) -> int:
    """The step count of a `prescribed` run: the rule of `Simulator.prescribed`."""
    return math.floor(duration_s / dt_s + 1e-9) + 1


def march(
    craft: hs.Craft,
    solve: hs.Solve,
    case: hs.Prescribed,
    *,
    wake_length_m: float | None,
    te_fraction: float = TE_FRACTION,
    unchecked: bool = False,
    free_wake_m: float | None = FREE_WAKE_M,
) -> hs.Result:
    """The result of `case`. `wake_length_m` None: the default of `hs.Solve`. `unchecked`: the
    mesh is `hs.mesh_unchecked` (the 2-D stand-in), else `hs.mesh`. `free_wake_m`: that of
    `hs.Solve` (`FREE_WAKE_M` for the record, `BAND_FREE_WAKE_M` for the bands). A march that
    stops early raises `RuntimeError` with its health lines."""
    mesh = (hs.mesh_unchecked if unchecked else hs.mesh)(craft, solve)
    flow_solve = solve.with_(density_kgm3=DENSITY_KGM3, te_fraction=te_fraction,
                             wake_length_m=wake_length_m, free_wake_m=free_wake_m,
                             engine="reference")
    result = hs.build(craft, mesh, flow_solve).prescribed(case)
    if result.time_s is None or len(result.time_s) != step_count(case.duration_s, solve.dt_s):
        raise RuntimeError(f"the march stopped early: {result.health}")
    return result


def against_motion(amplitude: complex) -> dict[str, float]:
    """The size (N) and the phase (degrees) of a first harmonic `Re(A e^{i w t})` against the
    motion law `sin(w t)` (that is `Re(-i e^{i w t})`): the phase of `A / (-i)`."""
    return {"amplitude_n": abs(amplitude), "phase_deg": math.degrees(cmath.phase(1j * amplitude))}


def against_reference(found: complex, reference: complex) -> dict[str, float]:
    """`|A| / |A_ref| - 1` and the phase of `A / A_ref` in degrees."""
    return {"amplitude_difference": abs(found) / abs(reference) - 1.0,
            "phase_difference_deg": math.degrees(cmath.phase(found / reference))}


def record_wing(chordwise: int, camber_ratio: float) -> tuple[hs.Craft, hs.Solve]:
    """The wing of items 1 and 2: AR 6, 16 strips, free tip width `TIP_INSET`,
    `dt = c / (N U)`."""
    return wings.rectangular(aspect_ratio=RECORD_ASPECT_RATIO, chord_m=CHORD_M,
                             chordwise=chordwise, spanwise=RECORD_SPANWISE, speed_ms=SPEED_MS,
                             camber_ratio=camber_ratio, tip_inset=TIP_INSET)


def wing_steady(chordwise: int, camber_ratio: float, incidence_rad: float) -> dict[str, float]:
    """Items 1 and 2: the steady lift and induced drag coefficients (`steady_coefficients`)."""
    craft, solve = record_wing(chordwise, camber_ratio)
    values = steady_coefficients(craft, solve, incidence_rad,
                                 RECORD_ASPECT_RATIO * CHORD_M**2)
    return {"lift_coefficient": values.lift_coefficient,
            "induced_drag_coefficient": values.drag_coefficient}


def spanwise_steady(spanwise: int, tip_inset: float) -> dict[str, float]:
    """Item 10: the steady lift and induced drag coefficients (`steady_coefficients`, on the
    area 6 c^2) of the wing of aspect ratio 6 at 4 degrees with `SPANWISE_CHORDWISE` rings,
    `spanwise` strips and the free tip width `tip_inset`."""
    craft, solve = wings.rectangular(aspect_ratio=RECORD_ASPECT_RATIO, chord_m=CHORD_M,
                                     chordwise=SPANWISE_CHORDWISE, spanwise=spanwise,
                                     speed_ms=SPEED_MS, tip_inset=tip_inset)
    values = steady_coefficients(craft, solve, RECORD_INCIDENCE_RAD,
                                 RECORD_ASPECT_RATIO * CHORD_M**2)
    return {"lift_coefficient": values.lift_coefficient,
            "induced_drag_coefficient": values.drag_coefficient}


def weber_wing(chordwise: int, spanwise: int, aspect_ratio: float
               ) -> tuple[hs.Craft, hs.Solve, float]:
    """Item 16: the swept wing of `WEBER_*`: span `WEBER_SPAN_M`, chord `span / aspect_ratio`,
    sweep `WEBER_SWEEP_DEG`, flat section. Return the craft, its solve and the area `b c`."""
    chord_m = WEBER_SPAN_M / aspect_ratio
    craft, solve = wings.rectangular(
        aspect_ratio=aspect_ratio, chord_m=chord_m, chordwise=chordwise, spanwise=spanwise,
        speed_ms=SPEED_MS, sweep_rad=math.radians(WEBER_SWEEP_DEG))
    return craft, solve, WEBER_SPAN_M * chord_m


def weber_steady(mesh_key: str, angle_deg: float) -> dict[str, Any]:
    """Item 16: the steady lift and induced drag coefficients (on the area `b c`) of the wing of
    `WEBER_MESHES[mesh_key]` at `angle_deg`. At `WEBER_STRIP_ANGLE_DEG` on the meshes of aspect
    ratio 5 also the lift coefficient of each strip `L / (q area)` (the force of the strip normal
    to the velocity), as the mean of the two mirror strips, at `2 y / b` of the strip centre."""
    chordwise, spanwise, aspect_ratio = WEBER_MESHES[mesh_key]
    craft, solve, area_m2 = weber_wing(chordwise, spanwise, aspect_ratio)
    angle = math.radians(angle_deg)
    mesh = hs.mesh(craft, solve)
    sim = hs.build(craft, mesh, mesh.solve.with_(
        density_kgm3=DENSITY_KGM3, free_wake_m=FREE_WAKE_M, engine="reference"))
    surge, heave = SPEED_MS * math.cos(angle), SPEED_MS * math.sin(angle)
    result = sim.captive(hs.Captive({hs.flight.surge: surge, hs.flight.heave: heave}))
    lift, drag = lift_drag(result.total_wrench_body, np.array([surge, 0.0, heave, 0, 0, 0]))
    pressure = 0.5 * DENSITY_KGM3 * SPEED_MS**2
    values: dict[str, Any] = {"lift_coefficient": float(lift) / (pressure * area_m2),
                              "induced_drag_coefficient": float(drag) / (pressure * area_m2)}
    if angle_deg == WEBER_STRIP_ANGLE_DEG and aspect_ratio == WEBER_ASPECT_RATIO:
        lay = sim.layout
        force = result.loads.of(craft.part("wing", hs.Foil)).strip_force_n
        normal_to_velocity = np.array([math.sin(angle), 0.0, -math.cos(angle)])
        strip_area = lay.strip_chord_m * lay.strip_width_m
        cl = (force @ normal_to_velocity) / (pressure * strip_area)
        y = lay.te_nodes[..., 1].mean(axis=1)
        order = np.argsort(np.abs(y), kind="stable")
        values["strip_two_y_over_b"] = (np.abs(y[order]).reshape(-1, 2).mean(axis=1)
                                        / (0.5 * WEBER_SPAN_M)).tolist()
        values["strip_lift_coefficient"] = cl[order].reshape(-1, 2).mean(axis=1).tolist()
    return values


class Oscillation(NamedTuple):
    """A run of an oscillating wing (`heave_run`, `pitch_run`): the step times, the body wrenches
    (K, 6), the velocity normal to which the lift is measured (K, 6) and the frequency (Hz)."""

    time_s: np.ndarray
    wrench_body: np.ndarray
    flight_nu: np.ndarray
    frequency_hz: float


def heave_run(
    chordwise: int, camber_ratio: float, incidence_rad: float, *, wake_length_m: float | None,
    free_wake_m: float | None = FREE_WAKE_M,
) -> Oscillation:
    """Heave at k = 0.20 on the wing of `record_wing`. Body velocities: surge `U cos(a)`, heave
    `U sin(a) + U tan(1 deg) sin(w t)`. The body does not turn. `flight_nu` is the mean velocity
    `(U cos(a), 0, U sin(a), 0, 0, 0)` at each step. `wake_length_m` None: the default of
    `hs.Solve`. `free_wake_m`: as `march`."""
    craft, solve = record_wing(chordwise, camber_ratio)
    frequency = omega_rad_s(RECORD_K) / (2.0 * math.pi)
    heave = hs.Sine(SPEED_MS * math.sin(incidence_rad),
                    SPEED_MS * math.tan(HEAVE_ANGLE_RAD), frequency)
    motion = {hs.flight.surge: SPEED_MS * math.cos(incidence_rad), hs.flight.heave: heave}
    result = march(craft, solve, hs.Prescribed(motion, duration_s=PERIODS / frequency),
                   wake_length_m=wake_length_m, free_wake_m=free_wake_m)
    assert result.time_s is not None
    mean = [SPEED_MS * math.cos(incidence_rad), 0.0, SPEED_MS * math.sin(incidence_rad), 0, 0, 0]
    return Oscillation(result.time_s, result.total_wrench_body,
                       np.tile(mean, (len(result.time_s), 1)), frequency)


def pitch_run(chordwise: int, *, wake_length_m: float | None,
              free_wake_m: float | None = FREE_WAKE_M) -> Oscillation:
    """Pitch at k = 0.20 on the flat wing of `record_wing`, about the quarter chord (the body
    origin), `theta = 4 deg + 1 deg sin(w t)`. The body origin moves at U on a straight path:
    surge `U cos(theta)`, heave `U sin(theta)`, pitch rate `theta'`, as Samples at the step
    times. `flight_nu` is the velocity of the body origin at each step. `wake_length_m` None:
    the default of `hs.Solve`. `free_wake_m`: as `march`."""
    craft, solve = record_wing(chordwise, 0.0)
    omega = omega_rad_s(RECORD_K)
    frequency = omega / (2.0 * math.pi)
    duration_s = PERIODS / frequency
    time_s = np.arange(step_count(duration_s, solve.dt_s)) * solve.dt_s
    theta = RECORD_INCIDENCE_RAD + PITCH_AMPLITUDE_RAD * np.sin(omega * time_s)
    rate = PITCH_AMPLITUDE_RAD * omega * np.cos(omega * time_s)
    surge, heave = SPEED_MS * np.cos(theta), SPEED_MS * np.sin(theta)
    motion = {quantity: hs.Samples(tuple(time_s.tolist()), tuple(values.tolist()))
              for quantity, values in ((hs.flight.surge, surge), (hs.flight.heave, heave),
                                       (hs.flight.pitch_rate, rate))}
    result = march(craft, solve, hs.Prescribed(motion, duration_s=duration_s),
                   wake_length_m=wake_length_m, free_wake_m=free_wake_m)
    assert result.time_s is not None and np.array_equal(result.time_s, time_s)
    zero = np.zeros_like(time_s)
    return Oscillation(time_s, result.total_wrench_body,
                       np.column_stack((surge, zero, heave, zero, zero, zero)), frequency)


def wing_heave(chordwise: int, camber_ratio: float, incidence_rad: float) -> dict[str, float]:
    """Items 1 and 2: `heave_run` with a wake of 30 chords. The body does not turn: the lift is
    `-Fz`."""
    run = heave_run(chordwise, camber_ratio, incidence_rad,
                    wake_length_m=RECORD_WAKE_CHORDS * CHORD_M)
    return against_motion(harmonic(run.time_s, -run.wrench_body[:, 2], run.frequency_hz))


def wing_pitch(chordwise: int) -> dict[str, float]:
    """Item 1: `pitch_run` with a wake of 30 chords. The lift is `lift_drag` (the force normal
    to the velocity of the body origin)."""
    run = pitch_run(chordwise, wake_length_m=RECORD_WAKE_CHORDS * CHORD_M)
    lift, _ = lift_drag(run.wrench_body, run.flight_nu)
    return against_motion(harmonic(run.time_s, lift, run.frequency_hz))


OSCILLATING_FINER = 16
"""The chordwise count of the finer case of the bands on the oscillating wing (design 19.11,
item 2, rows 3 and 4): N 16 x M 16, the default wake of `hs.Solve`."""


type Motion = Literal["heave", "pitch"]
MOTIONS: tuple[Motion, ...] = ("heave", "pitch")
"""The motions of the oscillating wing (`oscillating_harmonics`)."""


def oscillating_harmonics(motion: Motion, chordwise: int,
                          wake_length_m: float | None = None) -> dict[str, complex]:
    """The bands on the oscillating wing: the first harmonics (N) of the last period of
    `heave_run` (flat wing, mean incidence 4 degrees) or `pitch_run` (`motion` "heave" or
    "pitch"). `lift`: `lift_drag` normal to `flight_nu` (heave: the mean flight path; pitch: the
    velocity of the body origin). `force_x`: the body x force. `wake_length_m` None: the
    default of `hs.Solve`. The free wake is `BAND_FREE_WAKE_M`, the default of `hs.Solve`.
    A `motion` that is not in `MOTIONS` raises `ValueError`."""
    if motion not in MOTIONS:
        raise ValueError(f"motion {motion!r} is not one of {', '.join(MOTIONS)}")
    run = (heave_run(chordwise, 0.0, RECORD_INCIDENCE_RAD, wake_length_m=wake_length_m,
                     free_wake_m=BAND_FREE_WAKE_M)
           if motion == "heave" else pitch_run(chordwise, wake_length_m=wake_length_m,
                                               free_wake_m=BAND_FREE_WAKE_M))
    lift, _ = lift_drag(run.wrench_body, run.flight_nu)
    return {"lift": harmonic(run.time_s, lift, run.frequency_hz),
            "force_x": harmonic(run.time_s, run.wrench_body[:, 0], run.frequency_hz)}


def oscillating_settings() -> dict[str, Any]:
    """The settings of the finer case of the bands on the oscillating wing. The wake length is
    the default of `hs.Solve` for the wing (`default_wake_length_m`); it does not change with
    the chordwise count."""
    craft, solve = record_wing(OSCILLATING_FINER, 0.0)
    layout = hs.build(craft, hs.mesh(craft, solve), solve.with_(
        density_kgm3=DENSITY_KGM3, free_wake_m=FREE_WAKE_M, engine="reference")).layout
    return {
        "aspect_ratio": RECORD_ASPECT_RATIO, "chordwise": OSCILLATING_FINER,
        "spanwise": RECORD_SPANWISE, "tip_inset": solve.part(craft, "wing").tip_inset,
        "speed_ms": SPEED_MS, "chord_m": CHORD_M, "density_kgm3": DENSITY_KGM3,
        "dt_s": solve.dt_s, "te_fraction": TE_FRACTION,
        "wake_length_m": default_wake_length_m(layout), "k": RECORD_K,
        "incidence_rad": RECORD_INCIDENCE_RAD, "heave_angle_rad": HEAVE_ANGLE_RAD,
        "pitch_amplitude_rad": PITCH_AMPLITUDE_RAD, "periods": PERIODS,
    }


def unsteady() -> dict[str, Any]:
    """The unsteady part: the oscillating wing at N 16 x M 16, heave and pitch. Each first
    harmonic is `[re, im]`."""
    craft, solve = record_wing(OSCILLATING_FINER, 0.0)
    entry: dict[str, Any] = {"settings": oscillating_settings(), "vessel_id": craft.id,
                             "plan_id": solve.mesh_id, "version": hs.__version__}
    for motion in MOTIONS:
        start = time.perf_counter()
        values = oscillating_harmonics(motion, OSCILLATING_FINER)
        entry[motion] = {name: [value.real, value.imag] for name, value in values.items()}
        print(f"unsteady {motion} 16 x 16: lift {abs(values['lift']):.6f} N, force_x "
              f"{abs(values['force_x']):.6f} N ({time.perf_counter() - start:.1f} s)", flush=True)
    return {"rectangular_ar6_16x16": entry}


PARTS: dict[str, Callable[[], dict[str, Any]]] = {"unsteady": unsteady}
"""The parts of the reference file, by flag."""


def stand_in(
    chordwise: int, *, flap: bool = False, step_ratio: float = 1.0
) -> tuple[hs.Craft, hs.Solve]:
    """The 2-D stand-in, `chordwise` x 1, with a flap of 0.25 chord if `flap`, with no free tip
    width (the lift for each metre of span is the force over the full span). The part mesh of
    `wings.rectangular` has `least_strips` 1, so the mesher keeps the one strip (design 19.13,
    item 6). Its solve has `dt = step_ratio * c / (N U)`: `solve.with_(dt_s=...)`, with the
    same part mesh and the other fields of the solve."""
    craft, solve = wings.rectangular(
        aspect_ratio=STAND_IN_ASPECT_RATIO, chord_m=CHORD_M, chordwise=chordwise, spanwise=1,
        speed_ms=SPEED_MS, flap_chord_ratio=FLAP_CHORD_RATIO if flap else None, tip_inset=0.0)
    if step_ratio != 1.0:
        solve = solve.with_(dt_s=solve.dt_s * step_ratio)
    return craft, solve


STAND_IN_SPAN_M = STAND_IN_ASPECT_RATIO * CHORD_M


def wagner_curve(te_fraction: float) -> dict[str, Any]:
    """Item 3: the Wagner case of `test_wagner` (8 rings, impulsive start at 1 degree, 20
    chords) at `te_fraction`: the lift over `wagner(2 U t / c)` times `pi rho U^2 c sin(a)`,
    minus 1, at `WAGNER_TRAVEL`; the largest from U t / c = 0.5 and the last travel above 3 %."""
    craft, solve = stand_in(WAGNER_CHORDWISE)
    alpha = WAGNER_INCIDENCE_RAD
    velocity = np.array([SPEED_MS * math.cos(alpha), 0.0, SPEED_MS * math.sin(alpha), 0, 0, 0])
    motion = {hs.flight.surge: float(velocity[0]), hs.flight.heave: float(velocity[2])}
    result = march(craft, solve, hs.Prescribed(motion, duration_s=20.0 * CHORD_M / SPEED_MS),
                   wake_length_m=STAND_IN_WAKE_CHORDS * CHORD_M, te_fraction=te_fraction,
                   unchecked=True)
    assert result.time_s is not None
    lift, _ = lift_drag(result.total_wrench_body, velocity)
    travel = SPEED_MS * result.time_s / CHORD_M
    steady_lift = math.pi * DENSITY_KGM3 * SPEED_MS**2 * CHORD_M * math.sin(alpha)
    difference = lift / STAND_IN_SPAN_M / (wagner(2.0 * travel) * steady_lift) - 1.0
    inside = travel >= 0.5 - 1e-9
    worst = int(np.argmax(np.where(inside, np.abs(difference), 0.0)))
    above = travel[inside & (np.abs(difference) > WAGNER_BAND)]
    return {
        "travel": list(WAGNER_TRAVEL),
        "difference": [float(difference[np.argmin(np.abs(travel - x))]) for x in WAGNER_TRAVEL],
        "largest": float(difference[worst]),
        "largest_at_travel": float(travel[worst]),
        "last_travel_above_band": float(above[-1]) if above.size else None,
    }


def heave_2d(chordwise: int, te_fraction: float) -> dict[str, float]:
    """Item 3: the 2-D heave case of `test_theodorsen_heave` at k = 0.25 with `chordwise`
    rings and `dt = c / (N U)`, against `bisplinghoff1955` eq. 5-311."""
    craft, solve = stand_in(chordwise)
    omega = omega_rad_s(FIRST_ORDER_K)
    frequency = omega / (2.0 * math.pi)
    amplitude_ms = SPEED_MS * math.tan(HEAVE_ANGLE_RAD)
    motion = {hs.flight.surge: SPEED_MS, hs.flight.heave: hs.Sine(0.0, amplitude_ms, frequency)}
    result = march(craft, solve, hs.Prescribed(motion, duration_s=PERIODS / frequency),
                   wake_length_m=STAND_IN_WAKE_CHORDS * CHORD_M, te_fraction=te_fraction,
                   unchecked=True)
    assert result.time_s is not None
    found = harmonic(result.time_s, -result.total_wrench_body[:, 2] / STAND_IN_SPAN_M, frequency)
    reference = theodorsen_lift(FIRST_ORDER_K, heave_m=-amplitude_ms / omega, axis_a=-0.5,
                                semichord_m=0.5 * CHORD_M, speed_ms=SPEED_MS,
                                density_kgm3=DENSITY_KGM3)
    return against_reference(found, reference)


def pitch_2d(step_ratio: float) -> dict[str, float]:
    """Item 4: the 2-D pitch case of `test_theodorsen_pitch` at k = 0.10 with 8 rings and
    `dt = step_ratio * c / (8 U)`, against `bisplinghoff1955` eq. 5-311."""
    craft, solve = stand_in(STEP_RATIO_CHORDWISE, step_ratio=step_ratio)
    omega = omega_rad_s(STEP_RATIO_K)
    frequency = omega / (2.0 * math.pi)
    duration_s = PERIODS / frequency
    time_s = np.arange(step_count(duration_s, solve.dt_s)) * solve.dt_s
    theta = PITCH_AMPLITUDE_RAD * np.sin(omega * time_s)
    rate = PITCH_AMPLITUDE_RAD * omega * np.cos(omega * time_s)
    surge, heave = SPEED_MS * np.cos(theta), SPEED_MS * np.sin(theta)
    motion = {quantity: hs.Samples(tuple(time_s.tolist()), tuple(values.tolist()))
              for quantity, values in ((hs.flight.surge, surge), (hs.flight.heave, heave),
                                       (hs.flight.pitch_rate, rate))}
    result = march(craft, solve, hs.Prescribed(motion, duration_s=duration_s),
                   wake_length_m=STAND_IN_WAKE_CHORDS * CHORD_M, unchecked=True)
    assert result.time_s is not None and np.array_equal(result.time_s, time_s)
    zero = np.zeros_like(time_s)
    lift, _ = lift_drag(result.total_wrench_body,
                        np.column_stack((surge, zero, heave, zero, zero, zero)))
    reference = theodorsen_lift(STEP_RATIO_K, pitch_rad=-1j * PITCH_AMPLITUDE_RAD, axis_a=-0.5,
                                semichord_m=0.5 * CHORD_M, speed_ms=SPEED_MS,
                                density_kgm3=DENSITY_KGM3)
    return {"dt_s": solve.dt_s,
            **against_reference(harmonic(time_s, lift / STAND_IN_SPAN_M, frequency), reference)}


def _flap_lift(chordwise: int, flap_rad: float, incidence_rad: float) -> float:
    """The steady lift of the 2-D stand-in with the flap (captive, `hs.mesh_unchecked`)."""
    craft, solve = stand_in(chordwise, flap=True)
    sim = hs.build(craft, hs.mesh_unchecked(craft, solve), solve.with_(
        density_kgm3=DENSITY_KGM3, free_wake_m=FREE_WAKE_M, engine="reference"))
    velocity = np.array([SPEED_MS * math.cos(incidence_rad), 0.0,
                         SPEED_MS * math.sin(incidence_rad), 0.0, 0.0, 0.0])
    result = sim.captive(hs.Captive({hs.flight.surge: float(velocity[0]),
                                     hs.flight.heave: float(velocity[2])},
                                    {craft.thing("flap", hs.Flap).angle: flap_rad}))
    lift, _ = lift_drag(result.total_wrench_body, velocity)
    return float(lift)


def flap_steady(chordwise: int) -> dict[str, float]:
    """Item 5: `d(alpha) / d(beta)` = the lift of a flap angle of 2 degrees at zero incidence
    over the lift of an incidence of 2 degrees with no flap angle."""
    by_flap = _flap_lift(chordwise, FLAP_ANGLE_RAD, 0.0)
    by_incidence = _flap_lift(chordwise, 0.0, FLAP_ANGLE_RAD)
    return {"effectiveness": by_flap / by_incidence,
            "reference": flap_effectiveness(FLAP_CHORD_RATIO)}


def flap_step() -> dict[str, Any]:
    """Item 5: a flap step of 2 degrees at step 1 (`Step(0, 2 deg, at_s=dt)`), surge U, 8 rings,
    20 chords of travel after the step: the lift over the steady lift of the flap angle (the
    captive case of the same mesh) at `FLAP_STEP_TRAVEL` after the step, and the largest."""
    craft, solve = stand_in(FLAP_STEP_CHORDWISE, flap=True)
    dt = solve.dt_s
    angle = hs.Step(0.0, FLAP_ANGLE_RAD, at_s=dt)
    case = hs.Prescribed({hs.flight.surge: SPEED_MS}, {craft.thing("flap", hs.Flap).angle: angle},
                         duration_s=dt + 20.0 * CHORD_M / SPEED_MS)
    result = march(craft, solve, case, wake_length_m=STAND_IN_WAKE_CHORDS * CHORD_M,
                   unchecked=True)
    assert result.time_s is not None
    velocity = np.array([SPEED_MS, 0.0, 0.0, 0.0, 0.0, 0.0])
    lift, _ = lift_drag(result.total_wrench_body, velocity)
    steady = _flap_lift(FLAP_STEP_CHORDWISE, FLAP_ANGLE_RAD, 0.0)
    ratio = lift / steady
    travel = SPEED_MS * (result.time_s - dt) / CHORD_M
    after = travel >= -1e-9
    worst = int(np.argmax(np.where(after, ratio, -np.inf)))
    return {
        "travel": list(FLAP_STEP_TRAVEL),
        "lift_ratio": [float(ratio[np.argmin(np.abs(travel - x))]) for x in FLAP_STEP_TRAVEL],
        "largest": float(ratio[worst]),
        "largest_at_travel": float(travel[worst]),
        "start": _flap_start(craft, solve, lift[: FLAP_START_STEPS + 1], steady),
    }


FLAP_START_STEPS = 3
"""Item 5: the steps 1 to 3 (the step of the jump and the two after it) in `_flap_start`."""


def _flap_start(
    craft: hs.Craft, solve: hs.Solve, lift: np.ndarray, steady: float
) -> dict[str, list[float]]:
    """Item 5: the first steps of the flap step, from the march of the reference solver on the
    layout of the same simulator (steps 0 to `FLAP_START_STEPS`; the flap jumps at step 1): the
    lift over the steady lift, its added-mass part (`rho dgamma/dt A n`, `loads.loads`), the sum
    of the bound circulation and of the wake circulation at each step from step 1. The march
    must give the lift of the `prescribed` run (`lift`, steps 0 to `FLAP_START_STEPS`)."""
    flow_solve = solve.with_(density_kgm3=DENSITY_KGM3, free_wake_m=FREE_WAKE_M,
                             engine="reference")
    sim = hs.build(craft, hs.mesh_unchecked(craft, solve), flow_solve)
    lay, dt = sim.layout, solve.dt_s
    steps = FLAP_START_STEPS + 1
    angles = tuple({craft.thing("flap", hs.Flap).angle: FLAP_ANGLE_RAD if n >= 1 else 0.0}
                   for n in range(steps))
    nu = np.tile([SPEED_MS, 0.0, 0.0, 0.0, 0.0, 0.0], (steps, 1))
    settings = FlowSettings(dt_s=dt, te_fraction=TE_FRACTION,
                            wake_length_m=STAND_IN_WAKE_CHORDS * CHORD_M,
                            density_kgm3=DENSITY_KGM3, wake_core=flow_solve.wake_core,
                            free_wake_m=FREE_WAKE_M)
    runs = [solver_march(lay, MarchInput(nu[:n], angles[:n], None), settings)
            for n in range(2, steps + 1)]
    out = runs[-1]
    march_lift = -out.part_wrench[:, :, 2].sum(axis=1)
    if not np.allclose(march_lift, lift, rtol=1e-12, atol=1e-9):
        raise RuntimeError(f"the march gives {march_lift}, the prescribed run {lift}")
    rate = np.diff(out.gamma, axis=0) / dt
    normals = lay.geometry(angles[-1]).normals
    added_mass = -DENSITY_KGM3 * np.sum(rate * lay.area_m2 * normals[:, 2], axis=1)
    return {
        "travel": [SPEED_MS * (n - 1) * dt / CHORD_M for n in range(1, steps)],
        "lift_ratio": (march_lift[1:] / steady).tolist(),
        "added_mass_ratio": (added_mass / steady).tolist(),
        "bound_circulation_m2s": out.gamma[1:].sum(axis=1).tolist(),
        "wake_circulation_m2s": [float(run.wake_gamma.sum()) for run in runs],
    }


def _craft_case(
    name: str, speed_ms: float, factor: int = 1, wake_core: float = WAKE_CORE
) -> tuple[hs.Project, hs.Simulator, dict[Any, float], hs.Result, hs.Mesh]:
    """Items 6 and 11: the frozen typed craft `tests/data/crafts/<name>_typed` (the copy of
    `vessels/<name>/project` at commit 8f7404a; `built_crafts.typed_project`) with the strips
    of each lifting part `factor` times finer (`max_ring_aspect` divided and `least_strips`
    multiplied by `factor`), captive at `speed_ms` with heave for an incidence of 2 degrees
    (density 1025, the default of `hs.Solve`; `wake_core` and `free_wake_m=FREE_WAKE_M`): the
    project, the simulator, the motion, the captive result and the mesh. The mesh of the saved
    solve (`factor` 1) is `hs.mesh` (the gates must pass); a finer mesh is
    `hs.mesh_unchecked` (its gate report has the failed gates)."""
    project = _test_module("built_crafts").typed_project(name)
    solve = project.solve
    for part in project.craft.lifting_parts():
        old = solve.part(project.craft, part.name)
        solve = solve.with_part(part.name, max_ring_aspect=old.max_ring_aspect / factor,
                                least_strips=old.least_strips * factor)
    make = hs.mesh if factor == 1 else hs.mesh_unchecked
    mesh = make(project.craft, solve)
    flow_solve = solve.with_(wake_core=wake_core, free_wake_m=FREE_WAKE_M,
                             engine="reference")
    sim = hs.build(project.craft, mesh, flow_solve)
    motion = {hs.flight.surge: speed_ms * math.cos(CRAFT_INCIDENCE_RAD),
              hs.flight.heave: speed_ms * math.sin(CRAFT_INCIDENCE_RAD)}
    return project, sim, motion, sim.captive(hs.Captive(motion)), mesh


def craft(name: str, speed_ms: float) -> dict[str, Any]:
    """Item 6: `_craft_case` with the saved solve: the wrench of each lifting part; the mean wall
    time of one step of a 40-step `prescribed` run of the same motion."""
    project, sim, motion, result, _ = _craft_case(name, speed_ms)
    run = sim.prescribed(hs.Prescribed(motion, duration_s=(CRAFT_STEPS - 1) * project.solve.dt_s))
    if run.time_s is None or len(run.time_s) != CRAFT_STEPS:
        raise RuntimeError(f"the march stopped early: {run.health}")
    return {
        "speed_ms": speed_ms,
        "dt_s": project.solve.dt_s,
        "rings": int(result.fields.gamma.size),
        "wrench_body": {part.name: result.loads.of(part).wrench_body.tolist()
                        for part in project.craft.lifting_parts()},
        "total_wrench_body": result.total_wrench_body.tolist(),
        "step_time_s": run.step_time_s,
    }


def layout_craft(name: str, speed_ms: float, factor: int, wake_core: float) -> dict[str, Any]:
    """Item 11: the rings, the total wrench and the failed gates of `_craft_case` with strips
    `factor` times finer and the wake core `wake_core`."""
    _, _, _, result, mesh = _craft_case(name, speed_ms, factor, wake_core)
    return {"rings": int(result.fields.gamma.size),
            "total_wrench_body": result.total_wrench_body.tolist(),
            "failed_gates": sorted({f"{gate.name} on {gate.part}"
                                    for gate in mesh.report.failed()})}


def _reference_mesh(
    front_strips: int | None = None, elevator_strips: int | None = None
) -> tuple[hs.Mesh, hs.Craft]:
    """Items 8, 9 and 11: the mesh of the reference boat (`hs.Solve`) and, for each
    count that is given, that least strip count on the front foil and on the elevator."""
    craft = hs.reference_boat()
    # "none": the records of stage 2a are in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=BOAT_DT_S, reference_speed_ms=BOAT_SPEED_MS,
                     speed_range_ms=BOAT_SPEED_RANGE_MS, free_surface="none")
    for part, strips in ((craft.part("front_foil", hs.Foil), front_strips),
                         (craft.part("elevator", hs.Foil), elevator_strips)):
        if strips is not None:
            solve = solve.with_part(part.name, least_strips=strips)
    return hs.mesh(craft, solve), craft


def _reference_simulator(
    wake_length_m: float | None, wake_core: float = WAKE_CORE
) -> tuple[hs.Simulator, hs.Craft]:
    """Items 8 and 9: the simulator of the reference boat with the wake length `wake_length_m`
    (None: the default of `hs.Solve`) and the wake core `wake_core`."""
    mesh, craft = _reference_mesh()
    solve = mesh.solve.with_(wake_length_m=wake_length_m, wake_core=wake_core,
                                 free_wake_m=FREE_WAKE_M, engine="reference")
    return hs.build(craft, mesh, solve), craft


def layout_boat(front_strips: int, elevator_strips: int, wake_core: float) -> dict[str, Any]:
    """Item 11: the reference boat captive at surge `BOAT_SPEED_MS` with `front_strips` on the
    front foil and `elevator_strips` on the elevator (`_reference_mesh`, the default wake) and the
    wake core `wake_core`: the rings, the strips of the two foils, the front foil Fz and the
    values of `_pitch_values`."""
    mesh, craft = _reference_mesh(front_strips, elevator_strips)
    solve = mesh.solve.with_(wake_core=wake_core, free_wake_m=FREE_WAKE_M,
                             engine="reference")
    sim = hs.build(craft, mesh, solve)
    result = sim.captive(hs.Captive({hs.flight.surge: BOAT_SPEED_MS}))
    front_foil, elevator = craft.part("front_foil", hs.Foil), craft.part("elevator", hs.Foil)
    return {"rings": int(result.fields.gamma.size),
            "front_foil_strips": int(mesh.of(front_foil).collocation.shape[0]),
            "elevator_strips": int(mesh.of(elevator).collocation.shape[0]),
            "front_foil_fz_n": float(result.loads.of(front_foil).wrench_body[2]),
            **_pitch_values(result, craft, last=False)}


def _wake_length(sim: hs.Simulator, wake: str) -> float | None:
    """The wake length of `wake`: `"two_spans"` (2 lattice spans, the rule before the fix
    wave), `"default"` (None), or `"long"` (`LONG_WAKE_M`)."""
    return {"two_spans": WAKE_SPANS * largest_span_m(sim.layout), "default": None,
            "long": LONG_WAKE_M}[wake]


def _pitch_values(result: hs.Result, craft: hs.Craft, last: bool) -> dict[str, float]:
    """The elevator Fz, the total Fz and the total pitch moment My (about the body origin)."""
    total = result.total_wrench_body[-1] if last else result.total_wrench_body
    elevator = result.loads.of(craft.part("elevator", hs.Foil)).wrench_body
    return {"elevator_fz_n": float((elevator[-1] if last else elevator)[2]),
            "total_fz_n": float(total[2]), "total_my_nm": float(total[4])}


def default_wake(wake: str) -> dict[str, Any]:
    """Item 8: the reference boat with surge 6 m/s and heave 0.1 m/s held. `wake` `"captive"`:
    the captive case. Else the march of 1.5 s with the wake of `_wake_length`, at its last step:
    the values of `_pitch_values`, the wake length and the health."""
    motion = {hs.flight.surge: BOAT_SPEED_MS, hs.flight.heave: DEFAULT_WAKE_HEAVE_MS}
    if wake == "captive":
        sim, craft = _reference_simulator(None)
        return _pitch_values(sim.captive(hs.Captive(motion)), craft, last=False)
    sim, craft = _reference_simulator(None)
    length = _wake_length(sim, wake)
    if length is not None:
        sim, craft = _reference_simulator(length)
    case = hs.Prescribed(motion, duration_s=BOAT_DURATION_S)
    result = sim.prescribed(case)
    if result.time_s is None or len(result.time_s) != step_count(case.duration_s, BOAT_DT_S):
        raise RuntimeError(f"the march stopped early: {result.health}")
    return {**_pitch_values(result, craft, last=True),
            "wake_length_m": default_wake_length_m(sim.layout) if length is None else length,
            "health": list(result.health)}


def _jumps(time_s: np.ndarray, values: np.ndarray) -> dict[str, float]:
    """From `CROSSING_FROM_S`: the amplitude (half the range), the largest one-step difference
    `|F[n] - (F[n - 1] + F[n + 1]) / 2|` and the count of steps where it is above 2 % of the
    amplitude."""
    part = values[time_s >= CROSSING_FROM_S - 1e-9]
    amplitude = 0.5 * float(part.max() - part.min())
    difference = np.abs(part[1:-1] - 0.5 * (part[2:] + part[:-2]))
    return {"amplitude_n": amplitude, "largest_one_step_difference_n": float(difference.max()),
            "steps_above_2_percent": int(np.sum(difference > 0.02 * amplitude)),
            "steps": int(part.size)}


def wake_crossing(wake: str) -> dict[str, Any]:
    """Item 9: the reference boat in heave `Sine(0.1, 0.3, 2 Hz)` at surge 6 m/s for 1.5 s, with
    the default wake (`wake` `"default"`), the default wake with no core (`"default_no_core"`,
    `NO_CORE`) or a wake of `SHORT_WAKE_M` (`"short"`): `_jumps` of the Fz of the elevator and of
    the front foil, the wake length and the health."""
    length = SHORT_WAKE_M if wake == "short" else None
    core = NO_CORE if wake.endswith(NO_CORE_SUFFIX) else WAKE_CORE
    sim, craft = _reference_simulator(length, core)
    mean, amplitude, frequency = CROSSING_HEAVE
    case = hs.Prescribed({hs.flight.surge: BOAT_SPEED_MS,
                          hs.flight.heave: hs.Sine(mean, amplitude, frequency_hz=frequency)},
                         duration_s=BOAT_DURATION_S)
    result = sim.prescribed(case)
    if result.time_s is None or len(result.time_s) != step_count(case.duration_s, BOAT_DT_S):
        raise RuntimeError(f"the march stopped early: {result.health}")
    front_foil, elevator = craft.part("front_foil", hs.Foil), craft.part("elevator", hs.Foil)
    return {
        "wake_length_m": default_wake_length_m(sim.layout) if length is None else length,
        "elevator_fz": _jumps(result.time_s, result.loads.of(elevator).wrench_body[:, 2]),
        "front_foil_fz": _jumps(result.time_s, result.loads.of(front_foil).wrench_body[:, 2]),
        "health": list(result.health),
    }


def _junction_body() -> hs.Body:
    """Items 12a and 12d: the rigid body of the T-foils and of the tip plates."""
    return hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                   inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))


def tee(
    gap_m: float, *, foil_chord_m: float = CHORD_M, strut_chord_m: float = CHORD_M,
    strut_x_m: float = 0.0, foil_airfoil: str = "0012", strut_end_z_m: float | None = None,
    strut_y_m: float = 0.0, foil_strips: int | None = None, strut_strips: int | None = None,
    chordwise: int = 4,
) -> tuple[hs.Craft, hs.Mesh]:
    """Items 12a and 13: a T-foil and its mesh (the flat T of design 19.17, measure 2, with the
    defaults). Foil "foil": NACA `foil_airfoil`, chord `foil_chord_m`, leading edges at x = 0,
    span 0.8 m at z = 0.45 m, sections at y = -0.4, 0 and 0.4 m. Strut "strut": NACA 0012, chord
    `strut_chord_m`, leading edges at x = `strut_x_m`, at y = `strut_y_m`, from z = 0 to z =
    `strut_end_z_m` (None: 0.45 m - `gap_m`). The solve (`BOAT_DT_S`,
    `BOAT_SPEED_MS`, `BOAT_SPEED_RANGE_MS`) with `chordwise` on the two parts and
    `least_strips` `foil_strips` and `strut_strips` (None: the default of the rule);
    `hs.mesh_unchecked`. The foot of the strut (its last end) is declared on the foil
    (`ends_on`). The same T as `tests/helpers.py::tee`."""
    section = hs.Airfoil.naca4("0012")
    foil_section = hs.Airfoil.naca4(foil_airfoil)
    end_z_m = 0.45 - gap_m if strut_end_z_m is None else strut_end_z_m
    body = _junction_body()
    foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y_m, 0.45), foil_chord_m, foil_section)
                                          for y_m in (-0.4, 0.0, 0.4)))
    strut = hs.Strut("strut", sections=(
        hs.Section((strut_x_m, strut_y_m, 0.0), strut_chord_m, section),
        hs.Section((strut_x_m, strut_y_m, end_z_m), strut_chord_m, section)),
        ends_on={"last": foil})
    craft = hs.Craft("tee", [foil, strut], body=body)
    # "none": the records of stage 2a are in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=BOAT_DT_S, reference_speed_ms=BOAT_SPEED_MS,
                    speed_range_ms=BOAT_SPEED_RANGE_MS, free_surface="none")
    for part, strips in ((foil, foil_strips), (strut, strut_strips)):
        solve = solve.with_part(part.name, chordwise=chordwise)
        if strips is not None:
            solve = solve.with_part(part.name, least_strips=strips)
    return craft, hs.mesh_unchecked(craft, solve)


def _captive_parts(
    sim: hs.Simulator, solve: hs.Solve, motion: dict[Any, float], junction_core: float | None
) -> dict[str, Any]:
    """Item 12: `captive_solve`, the solve of `Simulator.captive` (no joint angles), of `sim`,
    built with `solve`, with the loads at `junction_core` (None: `solve.wake_core`, the
    rule of the simulator): the wrench of each lifting part (by name), the total, and the force
    check (`force_check_differences`): the part with the largest difference and that difference
    as a fraction (`"force_check"`, None when there is no check). With `junction_core` 0 it is
    the wake core with no junction core (no public setting)."""
    lay = sim.layout
    nu = np.array([motion.get(quantity, 0.0) for quantity in BODY_VELOCITIES])
    solved = captive_solve(lay, solve, nu, {}, largest_span_m(lay), junction_core=junction_core)
    out = solved.loads
    difference = force_check_differences(lay, solved.geometry, solved.gamma,
                                         solved.junction.lead, nu, out.part_wrench,
                                         solve.density_kgm3)
    check = None
    if difference is not None:
        worst = int(np.argmax(difference))
        check = {"part": lay.part_names[worst], "difference": float(difference[worst])}
    return {"parts": {name: out.part_wrench[k].tolist() for k, name in enumerate(lay.part_names)},
            "total": out.total_wrench.tolist(), "force_check": check}


def _junction_case(
    craft: hs.Craft, mesh: hs.Mesh, motion: dict[Any, float], variant: str
) -> dict[str, Any]:
    """Item 12: `_captive_parts` of the captive `motion` in `variant` (`JUNCTION_VARIANTS`).
    "rule C" and "`wake_core` 0" are the solve of `Simulator.captive` with the junction core
    of the configuration; "no junction core" has the loads at `junction_core` 0."""
    core = NO_CORE if variant == JUNCTION_NO_CORE else WAKE_CORE
    solve = mesh.solve.with_(wake_core=core, free_wake_m=FREE_WAKE_M,
                                 engine="reference")
    sim = hs.build(craft, mesh, solve)
    return _captive_parts(sim, solve, motion,
                          0.0 if variant == JUNCTION_WAKE_CORE_ONLY else None)


def _junction_line(
    craft: hs.Craft, mesh: hs.Mesh, foil: str, strut: str
) -> dict[str, Any]:
    """Item 12: the junction of the strut `strut` on the foil `foil` in `mesh`. The z of the
    strut foot in the definition (its last section); the bound segments of the strut foot (the
    chordwise segments of the last strip of the strut on its free side: the last ring row of
    the lattice, which the foot snap of design 19.23, rule F, puts on the cambered foil at more
    than one z) and of the foil on the plane y = 0 (the junction station): the z range of their
    middles, the x of their ends (the chordwise nodes of the two lines, increasing) and their
    radii of rule C at `WAKE_CORE` (`bound_core`); the strips of each lifting part and the
    rings."""
    solve = mesh.solve.with_(free_wake_m=FREE_WAKE_M, engine="reference")
    lay = hs.build(craft, mesh, solve).layout
    geometry = lay.geometry({})
    _, radius = bound_core(geometry.corners, lay.ring_part, lay.te_ring, geometry.seg_start,
                           geometry.seg_end, lay.seg_plus, lay.seg_minus, lay.seg_chordwise,
                           WAKE_CORE)
    middle = 0.5 * (geometry.seg_start + geometry.seg_end)
    seg_part = np.asarray(lay.ring_part)[lay.seg_plus]
    last_strip = int(np.flatnonzero(lay.strip_part == lay.part_names.index(strut)).max())
    foot = (lay.seg_chordwise & (lay.seg_strip == last_strip)
            & (lay.seg_strip_other < 0))
    line = (seg_part == lay.part_names.index(foil)) & (np.abs(middle[:, 1]) < 1e-9)
    part = craft.part(strut, hs.Strut)

    def nodes_x(on: np.ndarray) -> list[float]:
        ends = np.concatenate((geometry.seg_start[on, 0], geometry.seg_end[on, 0]))
        return [float(x) for x in np.unique(np.round(ends, 12))]

    return {"strut_foot_z_m": float(part.sections[-1].le_m[2]),
            "strut_foot_node_x_m": nodes_x(foot), "foil_line_node_x_m": nodes_x(line),
            "strut_foot_middle_z_m": [float(middle[foot, 2].min()), float(middle[foot, 2].max())],
            "foil_line_middle_z_m": [float(middle[line, 2].min()), float(middle[line, 2].max())],
            "strut_foot_radius_m": [float(radius[foot].min()), float(radius[foot].max())],
            "foil_line_radius_m": [float(radius[line].min()), float(radius[line].max())],
            "strips": {p.name: int(mesh.of(p).collocation.shape[0])
                       for p in craft.lifting_parts()},
            "rings": len(lay.ring_part)}


def _shaped_tee(shape: str, gap_m: float) -> tuple[hs.Craft, hs.Mesh]:
    """Item 12a: `tee` of the shape `shape` of `TEE_SHAPES` with the gap `gap_m`."""
    foil_chord, strut_chord, strut_x, _ = TEE_SHAPES[shape]
    return tee(gap_m, foil_chord_m=foil_chord, strut_chord_m=strut_chord, strut_x_m=strut_x)


def junction_tee(shape: str, gap_m: float, variant: str) -> dict[str, Any]:
    """Item 12a: `_shaped_tee(shape, gap_m)` captive at surge `BOAT_SPEED_MS`, heave
    `TEE_HEAVE_MS` and each sway of `TEE_SWAYS_MS` (keys: the sway as text), in `variant`."""
    craft, mesh = _shaped_tee(shape, gap_m)
    return {f"{sway:g}": _junction_case(craft, mesh, {
        hs.flight.surge: BOAT_SPEED_MS, hs.flight.heave: TEE_HEAVE_MS, hs.flight.sway: sway},
        variant) for sway in TEE_SWAYS_MS}


def tee_junction_line(shape: str, gap_m: float) -> dict[str, Any]:
    """Item 12a: `_junction_line` of `_shaped_tee(shape, gap_m)`."""
    craft, mesh = _shaped_tee(shape, gap_m)
    return _junction_line(craft, mesh, "foil", "strut")


def _junction_boat(mesh_name: str, strut_strips: int | None = None
                   ) -> tuple[hs.Craft, hs.Mesh]:
    """Item 12: the reference boat and its mesh (`hs.mesh`). `mesh_name` `"default"`: the
    part counts of the rule of `hs.Solve`; `"fine"`: with `least_strips`
    `JUNCTION_FINE_STRIPS` on the two foils and on the two struts. `strut_strips`: that
    `least_strips` on the two struts."""
    craft = hs.reference_boat()
    # "none": the records of stage 2a are in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=BOAT_DT_S, reference_speed_ms=BOAT_SPEED_MS,
                     speed_range_ms=BOAT_SPEED_RANGE_MS, free_surface="none")
    foil_strips, strut_strips_fine = JUNCTION_FINE_STRIPS
    if mesh_name == "fine":
        for name, strips in (("front_foil", foil_strips), ("elevator", foil_strips),
                             ("front_strut", strut_strips_fine), ("rudder", strut_strips_fine)):
            solve = solve.with_part(name, least_strips=strips)
    if strut_strips is not None:
        for part in (craft.part("front_strut", hs.Strut), craft.part("rudder", hs.Strut)):
            solve = solve.with_part(part.name, least_strips=strut_strips)
    return craft, hs.mesh(craft, solve)


def junction_boat(mesh_name: str, variant: str) -> dict[str, Any]:
    """Item 12b: the reference boat of `_junction_boat(mesh_name)` captive at surge
    `BOAT_SPEED_MS` and each sway of `JUNCTION_SWAYS_MS` (keys: the sway as text), in
    `variant`."""
    craft, mesh = _junction_boat(mesh_name)
    return {f"{sway:g}": _junction_case(craft, mesh, {
        hs.flight.surge: BOAT_SPEED_MS, hs.flight.sway: sway}, variant)
        for sway in JUNCTION_SWAYS_MS}


def boat_junction_line(mesh_name: str) -> dict[str, Any]:
    """Item 12b: `_junction_line` of the front strut on the front foil (`"front"`) and of the
    rudder on the elevator (`"aft"`) of `_junction_boat(mesh_name)`."""
    craft, mesh = _junction_boat(mesh_name)
    return {"front": _junction_line(craft, mesh, "front_foil", "front_strut"),
            "aft": _junction_line(craft, mesh, "elevator", "rudder")}


def junction_strut_strips(strut_strips: int) -> dict[str, Any]:
    """Item 12c: the reference boat with `least_strips` `strut_strips` on the two struts,
    captive at surge `BOAT_SPEED_MS` and sway 0.5 m/s (`JUNCTION_RULE_C`): the strips and the
    side force Fy of the front strut and of the rudder."""
    craft, mesh = _junction_boat("default", strut_strips)
    case = _junction_case(craft, mesh, {hs.flight.surge: BOAT_SPEED_MS,
                                         hs.flight.sway: JUNCTION_SWAYS_MS[-1]}, JUNCTION_RULE_C)
    return {f"{name}_{key}": value for name in ("front_strut", "rudder")
            for key, value in (("strips", int(mesh.of(craft.part(name, hs.Strut))
                                              .collocation.shape[0])),
                               ("fy_n", case["parts"][name][1]))}


def _tip_plate_wing(ends_on: dict[str, hs.Strut] | None = None) -> hs.Foil:
    """Item 12d: the wing of design 19.19, measure 1: at z = 0.45 m, chord 0.1 m, leading
    edges at x = 0, NACA 0012, sections at the y of `TIP_PLATE_WING_Y_M` (span 0.6 m), with
    `ends_on`."""
    return hs.Foil("wing", sections=tuple(hs.Section((0.0, y_m, 0.45), CHORD_M,
                                                     hs.Airfoil.naca4("0012"))
                                          for y_m in TIP_PLATE_WING_Y_M), ends_on=ends_on)


def _tip_plate_mesh(craft: hs.Craft, strips: dict[Any, int]) -> hs.Mesh:
    """Item 12d: `hs.mesh_unchecked` of `craft` with the solve
    (`BOAT_DT_S`, `BOAT_SPEED_MS`, `BOAT_SPEED_RANGE_MS`), `chordwise` 4 and the `least_strips`
    of `strips` (by part) on each part."""
    # "none": the records of stage 2a are in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=BOAT_DT_S, reference_speed_ms=BOAT_SPEED_MS,
                     speed_range_ms=BOAT_SPEED_RANGE_MS, free_surface="none")
    for part, count in strips.items():
        solve = solve.with_part(part.name, chordwise=4, least_strips=count)
    return hs.mesh_unchecked(craft, solve)


def lone_wing(wing_strips: int) -> tuple[hs.Craft, hs.Mesh]:
    """Item 12d: the wing of `tip_plates` with no plates and `wing_strips` strips. The same
    wing as `tests/helpers.py::lone_wing`."""
    wing = _tip_plate_wing()
    craft = hs.Craft("wing", [wing], body=_junction_body())
    return craft, _tip_plate_mesh(craft, {wing: wing_strips})


def tip_plates(wing_strips: int, plate_strips: int) -> tuple[hs.Craft, hs.Mesh]:
    """Item 12d: the wing of `_tip_plate_wing` between two tip plates (design 19.19, measure
    1): struts "plate_port" and "plate_stbd" of chord 0.1 m, NACA 0012, leading edges at x =
    0, at the y of the two wing ends, sections at the z of `TIP_PLATE_Z_M` (0.2 m high, the wing
    at the middle). `wing_strips` on the wing and `plate_strips` on each plate. The wing ends
    are declared on the plates (`ends_on`). The same craft as `tests/helpers.py::tip_plates`."""
    plates = tuple(hs.Strut(name, sections=tuple(
        hs.Section((0.0, y_m, z_m), CHORD_M, hs.Airfoil.naca4("0012")) for z_m in TIP_PLATE_Z_M))
        for name, y_m in zip(("plate_port", "plate_stbd"), TIP_PLATE_WING_Y_M, strict=True))
    wing = _tip_plate_wing({"first": plates[0], "last": plates[1]})
    craft = hs.Craft("tip_plates", [wing, *plates], body=_junction_body())
    return craft, _tip_plate_mesh(craft, {wing: wing_strips, plates[0]: plate_strips,
                                            plates[1]: plate_strips})


def _drag_lift(case: dict[str, Any]) -> dict[str, float]:
    """Item 12d: the drag (the force against the body velocity) and the lift (the size of the
    force across the body velocity) of the total of `case`, in N."""
    velocity = np.array([TIP_PLATE_SURGE_MS, 0.0, TIP_PLATE_HEAVE_MS])
    along = velocity / np.linalg.norm(velocity)
    force = np.asarray(case["total"][:3])
    drag = -float(force @ along)
    return {"drag_n": drag, "lift_n": float(np.linalg.norm(force + drag * along))}


def _tip_plate_case(craft: hs.Craft, mesh: hs.Mesh, variant: str) -> dict[str, Any]:
    case = _junction_case(craft, mesh, {hs.flight.surge: TIP_PLATE_SURGE_MS,
                                         hs.flight.heave: TIP_PLATE_HEAVE_MS}, variant)
    return {**case, **_drag_lift(case),
            "strips": {part.name: int(mesh.of(part).collocation.shape[0])
                       for part in craft.lifting_parts()}}


def junction_tip_plates(wing_strips: int, plate_strips: int, variant: str) -> dict[str, Any]:
    """Item 12d: `tip_plates(wing_strips, plate_strips)` captive at surge `TIP_PLATE_SURGE_MS`
    and heave `TIP_PLATE_HEAVE_MS` in `variant`: the values of `_junction_case`, the drag, the
    lift and the strips of each part."""
    return _tip_plate_case(*tip_plates(wing_strips, plate_strips), variant)


def junction_lone_wing(wing_strips: int) -> dict[str, Any]:
    """Item 12d: `lone_wing(wing_strips)` as `junction_tip_plates`, `JUNCTION_RULE_C` (one
    part: no junction core)."""
    return _tip_plate_case(*lone_wing(wing_strips), JUNCTION_RULE_C)


def junction_wake_mesh_key(foil_strips: int, strut_strips: int, chordwise: int) -> str:
    """Item 13: the key of a mesh of `JUNCTION_WAKE_MESHES` in the record."""
    return f"{foil_strips}_{strut_strips}_{chordwise}"


def _wake_tee(shape: str, mesh_key: str) -> tuple[hs.Craft, hs.Mesh, hs.Solve]:
    """Item 13: the T of `shape` (`JUNCTION_WAKE_SHAPES`) with no gap, its mesh of `mesh_key`
    and its solve on the reference engine (the solve of the mesh with
    `wake_length_m=JUNCTION_WAKE_LENGTH_M`, `free_wake_m=FREE_WAKE_M`, dt `BOAT_DT_S`)."""
    foil_strips, strut_strips, chordwise = (int(value) for value in mesh_key.split("_"))
    craft, mesh = tee(0.0, foil_strips=foil_strips, strut_strips=strut_strips,
                       chordwise=chordwise, **JUNCTION_WAKE_SHAPES[shape])
    return craft, mesh, mesh.solve.with_(wake_length_m=JUNCTION_WAKE_LENGTH_M,
                                             free_wake_m=FREE_WAKE_M, engine="reference")


def _wake_motion(sway_ms: float) -> dict[Any, float]:
    return {hs.flight.surge: BOAT_SPEED_MS, hs.flight.heave: TEE_HEAVE_MS,
            hs.flight.sway: sway_ms}


def junction_sum(lay: Layout, gamma: np.ndarray) -> float:
    """Item 13: the sum of design 19.23, cause 1, in m^2/s: the circulation of the trailing-edge
    ring of the strut foot strip plus the jump of the foil across the junction line (the strip
    with its side 1 on the line minus the strip with its side 0 on it). Equal chords at 16 / 8 x
    4 with a sway of 0.5 m/s: -0.0275 (design 19.23)."""
    (strut_line, foil_line), = lay.junction_line
    strut, foil = (lay.part_names.index(name) for name in ("strut", "foil"))
    trailing = np.asarray(gamma)[lay.te_ring]
    side = lay.strip_line
    (foot,) = np.flatnonzero((lay.strip_part == strut) & np.any(side == strut_line, axis=1))
    (left,) = np.flatnonzero((lay.strip_part == foil) & (side[:, 1] == foil_line))
    (right,) = np.flatnonzero((lay.strip_part == foil) & (side[:, 0] == foil_line))
    return float(trailing[foot] + trailing[left] - trailing[right])


def junction_wake_captive(shape: str, mesh_key: str) -> dict[str, Any]:
    """Item 13: `_wake_tee(shape, mesh_key)` captive with the sways 0 and
    `JUNCTION_WAKE_SWAY_MS` (keys: the sway as text): the total wrench and the strut wrench from
    the loads, the far-field Fz (the sum over the parts of `free_stream_force` with the start
    corners of the wake, `junction.lead`), the sum of `junction_sum` and the count of patch
    triangles; the rings, the strips and the failed gates of the mesh."""
    craft, mesh, solve = _wake_tee(shape, mesh_key)
    lay = hs.build(craft, mesh, solve).layout
    strut = lay.part_names.index("strut")
    cases: dict[str, Any] = {}
    for sway in (0.0, JUNCTION_WAKE_SWAY_MS):
        motion = _wake_motion(sway)
        nu = np.array([motion.get(quantity, 0.0) for quantity in BODY_VELOCITIES])
        solved = captive_solve(lay, solve, nu, {}, largest_span_m(lay))
        far = free_stream_force(lay, solved.geometry, solved.gamma, -nu[:3], solve.density_kgm3,
                                lead=solved.junction.lead)
        cases[f"{sway:g}"] = {"total": solved.loads.total_wrench.tolist(),
                              "strut": solved.loads.part_wrench[strut].tolist(),
                              "far_field_fz_n": float(far[:, 2].sum()),
                              "junction_sum_m2s": junction_sum(lay, solved.gamma),
                              "patch_triangles": len(solved.junction.patch_strip)}
    return {**cases, "rings": len(lay.ring_part),
            "strips": {p.name: int(mesh.of(p).collocation.shape[0])
                       for p in craft.lifting_parts()},
            "failed_gates": sorted({f"{gate.name} on {gate.part}"
                                    for gate in mesh.report.failed()})}


def junction_wake_march(shape: str, mesh_key: str, sway: str) -> dict[str, Any]:
    """Item 13: `_wake_tee(shape, mesh_key)` in a march of `JUNCTION_WAKE_DURATION_S` from rest
    with the sway `sway` (m/s, as text): the total wrench and the strut wrench at the last step,
    the steps and the health."""
    craft, mesh, solve = _wake_tee(shape, mesh_key)
    sim = hs.build(craft, mesh, solve)
    case = hs.Prescribed(_wake_motion(float(sway)), duration_s=JUNCTION_WAKE_DURATION_S)
    result = sim.prescribed(case)
    steps = step_count(case.duration_s, BOAT_DT_S)
    if result.time_s is None or len(result.time_s) != steps:
        raise RuntimeError(f"the march stopped early: {result.health}")
    return {"total": result.total_wrench_body[-1].tolist(),
            "strut": result.loads.of(craft.part("strut", hs.Strut)).wrench_body[-1].tolist(),
            "steps": steps, "health": list(result.health)}


def junction_wake_values(item: dict[str, Any]) -> dict[str, dict[str, dict[str, float]]]:
    """Item 13: for each shape and mesh of `item` (the record item), the captive far-field dFz
    (`far`), the captive dFz from the loads (`loads`), the march-end dFz from the loads
    (`march`), in N, and at the sway (captive): the strut Fy and Fz (N) and the sum of
    `junction_sum` (m^2/s)."""
    sway = f"{JUNCTION_WAKE_SWAY_MS:g}"
    values: dict[str, dict[str, dict[str, float]]] = {}
    for shape, meshes in item.items():
        values[shape] = {}
        for mesh_key, case in meshes.items():
            captive, march = case["captive"], case["march"]
            values[shape][mesh_key] = {
                "far": captive[sway]["far_field_fz_n"] - captive["0"]["far_field_fz_n"],
                "loads": captive[sway]["total"][2] - captive["0"]["total"][2],
                "march": march[sway]["total"][2] - march["0"]["total"][2],
                "strut_fy": captive[sway]["strut"][1], "strut_fz": captive[sway]["strut"][2],
                "sum": captive[sway]["junction_sum_m2s"]}
    return values


def junction_wake_bands(item: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Item 13: the three bands of design 19.23 for each shape of `item`: `"band_1"` and
    `"band_3"`, the largest minus the smallest captive far-field and march-end dFz over the
    meshes; `"band_2"`, the mesh key and the size of the largest `|march - loads|` (N). A band
    holds when the value is not more than `JUNCTION_WAKE_BAND_N`."""
    bands: dict[str, dict[str, Any]] = {}
    for shape, by_mesh in junction_wake_values(item).items():
        far = [v["far"] for v in by_mesh.values()]
        march = [v["march"] for v in by_mesh.values()]
        worst = max(by_mesh, key=lambda key: abs(by_mesh[key]["march"] - by_mesh[key]["loads"]))
        bands[shape] = {"band_1": max(far) - min(far), "band_3": max(march) - min(march),
                        "band_2": (worst, abs(by_mesh[worst]["march"] - by_mesh[worst]["loads"]))}
    return bands


type Engine = Literal["warp", "reference"]
_ENGINES: tuple[Engine, Engine] = ("warp", "reference")


def _engine_craft(name: str) -> tuple[hs.Craft, hs.Mesh]:
    """Item 14: the craft `name` of `ENGINE_CRAFT` and its mesh (the craft of
    `tests/solver/device/cases.py`)."""
    if name == "boat":
        craft = hs.reference_boat()
        # "none": the records of stage 2a are in unbounded water (free-surface design D1).
        solve = hs.Solve(dt_s=BOAT_DT_S, reference_speed_ms=BOAT_SPEED_MS,
                        speed_range_ms=BOAT_SPEED_RANGE_MS, free_surface="none")
        return craft, hs.mesh(craft, solve)
    if name == "minipoc":
        project = _test_module("built_crafts").typed_project("minipoc")
        return project.craft, hs.mesh(project.craft, project.solve)
    foil_strips, strut_strips, chordwise = ENGINE_TEE_MESH
    return tee(0.0, foil_strips=foil_strips, strut_strips=strut_strips, chordwise=chordwise,
               **ENGINE_TEE_SHAPES[name])


def _engine_simulator(name: str, engine: Engine, wake_length_m: float | None = None,
                      wake_core: float | None = None
                      ) -> tuple[hs.Craft, hs.Simulator, float]:
    """Item 14: the craft, the simulator on `engine` and the time step of the craft `name`:
    the solve of the mesh with the wake settings (None: the defaults) and `engine`."""
    craft, mesh = _engine_craft(name)
    core = WAKE_CORE if wake_core is None else wake_core
    solve = mesh.solve.with_(wake_length_m=wake_length_m, wake_core=core,
                                 free_wake_m=FREE_WAKE_M, engine=engine)
    return craft, hs.build(craft, mesh, solve), mesh.solve.dt_s


def _device_engine(sim: hs.Simulator) -> Any:
    """Item 14: the `DeviceEngine` of a simulator on the engine `"warp"` (an internal of
    `sim.engines.WarpEngine`: the residual of the solve, the count of solve runs and the phases
    of a step are not public)."""
    from hydrosandbox.sim.engines import WarpEngine

    engine = sim._engine
    if not isinstance(engine, WarpEngine):
        raise TypeError(f"the simulator has the engine {sim.engine!r}, not 'warp'")
    return engine._engine


def _kept(engine: Any, method: str) -> list[Any]:
    """Item 14: wrap the method `method` of the `DeviceEngine` `engine` so that each call keeps
    its output in the list that this function returns."""
    outputs: list[Any] = []
    real = getattr(engine, method)

    def kept(*args: Any, **kwargs: Any) -> Any:
        outputs.append(real(*args, **kwargs))
        return outputs[-1]

    setattr(engine, method, kept)
    return outputs


def engine_values(group: str, name: str, engine: Engine) -> dict[str, Any]:
    """Item 14: the case `name` of `group` (`"march"`: `ENGINE_MARCHES`, `"captive"`:
    `ENGINE_CAPTIVE`) through `hs.build` on `engine`: the wrench of each lifting part (steps,
    parts, 6) or (parts, 6) from `Result.loads`, the health lines, and the steps of a march. On
    `"warp"` also the largest relative residual of the solve and, for a captive case, the count
    of solve runs, from the output of the `DeviceEngine` of the same call (a `Result` has
    neither; the sum of its part wrenches must be the total of the result bit for bit).

    A captive case with `past_servo` runs on the engine of the simulator with the body
    velocities of `Simulator.captive` (the call that `Simulator.captive` makes after its
    checks): its wrench is that of the engine record (`EngineRun.part_wrench`, the parts of the
    layout) and its health the lines of the engine and of its build (no rate, so no line of the
    case; the core is on, so no junction line)."""
    if group not in ("march", "captive"):
        raise ValueError(f"group {group!r} is not 'march' or 'captive'")
    values: dict[str, Any] = {}
    if group == "march":
        run = ENGINE_MARCHES[name]
        craft, sim, dt_s = _engine_simulator(run.craft, engine, run.wake_length_m,
                                              run.wake_core)
        outputs = _kept(_device_engine(sim), "march") if engine == "warp" else []
        result = sim.prescribed(hs.Prescribed(run.motion, run.angles(craft),
                                              duration_s=(ENGINE_STEPS - 1) * dt_s,
                                              gust=run.gust))
        values["steps"] = 0 if result.time_s is None else len(result.time_s)
    else:
        captive = ENGINE_CAPTIVE[name]
        craft, sim, _ = _engine_simulator(captive.craft, engine)
        outputs = _kept(_device_engine(sim), "captive") if engine == "warp" else []
        angles = captive.angles(craft, sim.layout)
        if captive.past_servo:
            nu = np.array([float(captive.motion.get(q, 0.0)) for q in BODY_VELOCITIES])
            result = sim._engine.captive(nu, angles, pose=None)
        else:
            result = sim.captive(hs.Captive(captive.motion, angles))
        if captive.band == "limit" and engine == "reference":
            normal = sim.captive(hs.Captive(captive.motion)).loads
            values["normal_force_n"] = max(
                float(np.linalg.norm(normal.of(part).wrench_body[:3]))
                for part in craft.lifting_parts())
    if isinstance(result, hs.Result):
        wrench = np.stack([np.asarray(result.loads.of(part).wrench_body)
                           for part in craft.lifting_parts()], axis=-2)
        health, total = list(result.health), result.total_wrench_body
    else:
        wrench, total = result.part_wrench, result.part_wrench.sum(axis=-2)
        health = [*texts(result.health_lines, steps=False),
                  *texts(sim._engine.health_lines, steps=False)]
    values.update(part_wrench=np.asarray(wrench), health=health)
    if engine == "warp":
        (out,) = outputs
        if not np.array_equal(np.asarray(out.part_wrench).sum(axis=-2), total):
            raise RuntimeError(f"{group}/{name}: the kept output is not that of the result")
        values["residual"] = float(np.max(out.residual))
        if group == "captive":
            values["solve_runs"] = int(out.solve_runs)
    return values


def engine_differences(reference: dict[str, Any], device: dict[str, Any]) -> dict[str, Any]:
    """Item 14: the values of a case from `engine_values` on the two engines: `force`
    (`moment`), the largest difference of a force (moment) component of a part over the
    largest part force (moment) magnitude of the reference (`force_scale_n`,
    `moment_scale_nm`), over all steps of a march; `residual` of the device; `device_lines`,
    the health lines of the device that the reference does not have, and `other_lines_equal`,
    whether the other lines are those of the reference; `steps` and `solve_runs` of the device
    where they exist."""
    ref = np.asarray(reference["part_wrench"], dtype=np.float64)
    dev = np.asarray(device["part_wrench"], dtype=np.float64)
    if ref.shape != dev.shape:
        raise RuntimeError(f"the device gives the shape {dev.shape}, the reference {ref.shape}")
    force_scale = float(np.max(np.linalg.norm(ref[..., :3], axis=-1)))
    moment_scale = float(np.max(np.linalg.norm(ref[..., 3:], axis=-1)))
    lines = [line for line in device["health"] if line not in reference["health"]]
    values = {
        "force": float(np.max(np.abs(dev[..., :3] - ref[..., :3]))) / force_scale,
        "moment": float(np.max(np.abs(dev[..., 3:] - ref[..., 3:]))) / moment_scale,
        "force_scale_n": force_scale, "moment_scale_nm": moment_scale,
        "residual": device["residual"], "device_lines": lines,
        "other_lines_equal": ([line for line in device["health"] if line not in lines]
                              == list(reference["health"])),
    }
    values.update({key: device[key] for key in ("steps", "solve_runs") if key in device})
    return values


def _p50_ms(call: Callable[[], Any], repeats: int) -> float:
    """The median wall time of `repeats` calls of `call` (ms), after one call."""
    call()
    times = []
    for _ in range(repeats):
        start = time.perf_counter()
        call()
        times.append(time.perf_counter() - start)
    return float(np.percentile(times, 50)) * 1e3


def _phase_launches(engine: Any) -> dict[str, Callable[[], None]]:
    """Item 14: the launches of one march step of the `DeviceEngine` `engine`, by phase, with
    the calls of `DeviceEngine._launch` in its order (`_step_timing` checks that they give the
    output of the graph bit for bit). "matrix" has the patch columns, "loads" the rate of the
    circulation and the flap moments (`launch_flap_moments`, none for a craft with no flap),
    "commit" the fault flag and the packed output."""
    import warp as wp

    from hydrosandbox.solver.device._step_kernels import circulation_rate, commit, find_fault, pack
    from hydrosandbox.solver.device.geometry import launch_geometry
    from hydrosandbox.solver.device.junction import launch_patch, launch_patch_columns
    from hydrosandbox.solver.device.loads import launch_flap_moments, launch_loads
    from hydrosandbox.solver.device.solve import launch_solve
    from hydrosandbox.solver.device.velocity import launch_matrix
    from hydrosandbox.solver.device.wake import launch_right_side, launch_wake

    e = engine
    dl, form, device, settings = e._dl, e._form, e._device, e._settings
    inputs, geometry, patch, wake = e._inputs, e._geometry, e._patch, e._wake
    state, solver, loads = e._resident_arrays, e._solver, e._loads

    def matrix() -> None:
        launch_matrix(dl, geometry, e._matrix, device)
        launch_patch_columns(dl, form, geometry, patch, e._matrix, device)

    def loads_phase() -> None:
        wp.launch(circulation_rate, dim=dl.rings, device=device,
                  inputs=[solver.x, state.gamma, inputs.scalars], outputs=[e._rate])
        launch_loads(dl, form, geometry, wake, e._segments, patch, solver.x, e._rate,
                     settings.density_kgm3, settings.wake_core, loads, device)
        launch_flap_moments(dl, inputs, geometry, loads, device)

    def commit_phase() -> None:
        wp.launch(find_fault, dim=1, device=device,
                  inputs=[solver.x, loads.strip_force, loads.part_wrench], outputs=[e._fault])
        wp.launch(pack, dim=e._out.shape[0], device=device,
                  inputs=[loads.part_wrench, loads.strip_force, loads.strip_moment,
                          loads.flap_moment, solver.residual, e._fault, wake.flags,
                          patch.sign_flag, e._flags],
                  outputs=[e._out])
        wp.launch(commit, dim=e._commit_size, device=device,
                  inputs=[e._fault, wake.corners, wake.gamma, wake.core, wake.live, solver.x,
                          patch.lead, geometry.corners, patch.corners],
                  outputs=[state.wake.corners, state.wake.gamma, state.wake.core,
                           state.wake.live, state.gamma, state.lead, state.corners,
                           state.patch])

    return {
        "geometry": partial(launch_geometry, dl, inputs, geometry, device),
        "patch": partial(launch_patch, dl, form, geometry, settings.wake_core, patch, device),
        "wake": partial(launch_wake, dl, inputs, geometry, patch.lead, state.lead, state.gamma,
                        state.wake, wake, settings.wake_length_m, settings.wake_core,
                        e._scratch, device),
        "matrix": matrix,
        "right side": partial(launch_right_side, dl, geometry, e._ring_lift, wake, e._segments,
                              e._right, e._scratch, device),
        "solve": partial(launch_solve, solver, e._matrix, e._right, state.gamma, device),
        "loads": loads_phase,
        "commit": commit_phase,
    }


def _graph_call(graph: Any, device: Any) -> None:
    import warp as wp

    wp.capture_launch(graph)
    wp.synchronize_device(device)


def _step_timing(engine: Any, lay: Layout, speed_ms: float
                 ) -> tuple[dict[str, Any], dict[str, Any]]:
    """Item 14: the times of the march step of the `DeviceEngine` `engine` at the surge
    `speed_ms` (ms), and its health lines (no time: they are the same on each run).

    `ENGINE_WARM_STEPS` steps, then `ENGINE_TIMED_STEPS` steps: the median, the 99th percentile
    and the mean of the wall time of `DeviceEngine.step` (the inputs written, the graph, the read
    of the output, which waits for the device). On the state after `ENGINE_PHASE_STEP` steps,
    with the inputs of the next step: the median of `ENGINE_REPEATS` launches of each phase of
    `_phase_launches`, each captured alone in a graph, with a device synchronisation; of the
    graph of the whole step; of the write of the inputs (`write_inputs`: the poses from the frame
    tree, the values into one pinned host array; the copy to the device is in the graph since
    lever H2 of design 2026-12-07-step-time); of the poses alone; of the read of the output."""
    import warp as wp

    from hydrosandbox.solver.device.geometry import _poses, write_inputs

    device, settings = engine._device, engine._settings
    nu = np.array([speed_ms, ENGINE_TIMING_SWAY_MS, ENGINE_TIMING_HEAVE_MS, 0.0, 0.0, 0.0])
    state, kept = engine.new_state(), None
    times, lines, with_lines = [], set(), 0
    for n in range(ENGINE_WARM_STEPS + ENGINE_TIMED_STEPS):
        if n == ENGINE_PHASE_STEP:
            kept = engine.copy_state(state)
            wp.synchronize_device(device)
        start = time.perf_counter()
        out = engine.step(state, nu, {})
        times.append(time.perf_counter() - start)
        health = texts(out.health_lines, steps=False)
        if not hasattr(out, "part_wrench"):
            raise RuntimeError(f"step {n} at {speed_ms:g} m/s has a fault: {health}")
        lines.update(health)
        with_lines += bool(health)
    if kept is None:
        raise RuntimeError("no state after ENGINE_PHASE_STEP steps")
    at = kept

    def write() -> None:
        write_inputs(engine._inputs, lay, nu, {}, at.last_angles, settings,
                     at.steps_done * settings.dt_s, False, last_poses=at.last_poses)
        wp.synchronize_device(device)

    launches = _phase_launches(engine)
    engine.step(engine.copy_state(at), nu, {})
    expected = engine._out.numpy().copy()
    engine._load(engine.copy_state(at))
    write()
    for launch in launches.values():
        launch()
    if not np.array_equal(engine._out.numpy(), expected):
        raise RuntimeError("the launches by phase do not give the output of the graph")
    engine._load(engine.copy_state(at))
    write()
    phases: dict[str, float] = {}
    for name, launch in launches.items():
        with wp.ScopedCapture(device=device) as capture:
            launch()
        phases[name] = _p50_ms(partial(_graph_call, capture.graph, device), ENGINE_REPEATS)
    phases["graph"] = _p50_ms(partial(_graph_call, engine._graph, device), ENGINE_REPEATS)
    phases["write inputs"] = _p50_ms(write, ENGINE_REPEATS)
    phases["poses"] = _p50_ms(partial(_poses, lay, {}), ENGINE_REPEATS)
    def read_output() -> None:
        # As `DeviceEngine.step`: wait for the copy to the pinned output, then a new fp64 array.
        wp.synchronize_device(device)
        engine._out_values.astype(np.float64)

    phases["read output"] = _p50_ms(read_output, ENGINE_REPEATS)
    steps_ms = np.array(times[ENGINE_WARM_STEPS:]) * 1e3
    return ({"p50_ms": float(np.percentile(steps_ms, 50)),
             "p99_ms": float(np.percentile(steps_ms, 99)), "mean_ms": float(steps_ms.mean()),
             "phases_ms": phases},
            {"steps_with_lines": with_lines, "lines": sorted(lines)})


def _gpu_state() -> str:
    """The line of `nvidia-smi --query-gpu=memory.free,utilization.gpu --format=csv,noheader`
    (the GPU is shared with the desktop and other jobs)."""
    import subprocess

    command = ["nvidia-smi", "--query-gpu=memory.free,utilization.gpu", "--format=csv,noheader"]
    try:
        done = subprocess.run(command, capture_output=True, text=True, check=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as error:
        return f"not read: {error}"
    return f"memory.free {done.stdout.strip().replace(', ', ', utilization.gpu ')}"


def engines_timing() -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Item 14: the times on the GPU (module constants of item 14; a state of the machine, no
    pass value), and the health lines of each timed march by craft and speed."""
    import warp as wp

    timing: dict[str, Any] = {"gpu_before": _gpu_state(),
                              "load_average_1min_before": os.getloadavg()[0],
                              "warp": wp.config.version, "step": {}, "captive": {}, "build": {}}
    health: dict[str, dict[str, Any]] = {}
    for name in ENGINE_TIMING_CRAFT:
        craft, mesh = _engine_craft(name)
        solve = mesh.solve.with_(free_wake_m=FREE_WAKE_M)
        timing["build"][name] = {f"{engine}_ms": _p50_ms(
            partial(hs.build, craft, mesh, solve.with_(engine=engine)),
            ENGINE_BUILDS) for engine in _ENGINES}
        sim = hs.build(craft, mesh, solve)
        engine = _device_engine(sim)
        timing["device"] = engine._device.name
        timing["step"][name], health[name] = {}, {}
        for speed in ENGINE_TIMING_SPEEDS_MS:
            key = f"{speed:g}"
            timing["step"][name][key], health[name][key] = _step_timing(engine, sim.layout,
                                                                          speed)
        captive = {}
        for key, nu in (("one_run", (BOAT_SPEED_MS, ENGINE_TIMING_SWAY_MS,
                                     ENGINE_TIMING_HEAVE_MS, 0.0, 0.0, 0.0)),
                        ("two_runs", ENGINE_BEAM_FLOW)):
            body = np.array(nu)
            captive[key] = {"solve_runs": engine.captive(body, {}).solve_runs,
                            "p50_ms": _p50_ms(partial(engine.captive, body, {}),
                                              ENGINE_REPEATS)}
        timing["captive"][name] = captive
    timing["gpu_after"] = _gpu_state()
    return timing, health


def engine_settings() -> dict[str, Any]:
    """Item 14: the settings of the item (the constants of item 14, and `CAPTIVE_SOLVES` of the
    engines for the page)."""
    from hydrosandbox.solver.reference.step import CAPTIVE_SOLVES

    return {"captive_solves": CAPTIVE_SOLVES, "limit_speed_ms": BOAT_SPEED_MS,
            "tee_motion_ms": [_TEE_MOTION[q] for q in (hs.flight.surge, hs.flight.heave,
                                                       hs.flight.sway)],
            "steps": ENGINE_STEPS, "tee_mesh": list(ENGINE_TEE_MESH),
            "tee_shapes": ENGINE_TEE_SHAPES, "minipoc_ms": ENGINE_MINIPOC_MS,
            "leeway_rad": ENGINE_LEEWAY_RAD, "joint_rad": ENGINE_JOINT_RAD,
            "limit_cases": [list(case) for case in ENGINE_LIMIT_CASES],
            "inside_deg": ENGINE_INSIDE_DEG, "past_deg": ENGINE_PAST_DEG,
            "timing_speeds_ms": list(ENGINE_TIMING_SPEEDS_MS),
            "timing_sway_ms": ENGINE_TIMING_SWAY_MS, "timing_heave_ms": ENGINE_TIMING_HEAVE_MS,
            "warm_steps": ENGINE_WARM_STEPS, "timed_steps": ENGINE_TIMED_STEPS,
            "phase_step": ENGINE_PHASE_STEP, "repeats": ENGINE_REPEATS, "builds": ENGINE_BUILDS,
            "beam_flow": list(ENGINE_BEAM_FLOW)}


def engine_limit(case: EngineCaptive, reference: dict[str, Any], device: dict[str, Any]
                 ) -> dict[str, Any]:
    """Item 14: the values of a limit case (design 19.29) from `engine_values` on the two engines.
    `signed_deg`; for each engine the largest part force and moment magnitude (N, N m), the
    ratio of its largest force to `normal_force_n` (the largest part force of the reference at
    the same leeway with no joint angle), and its health lines; the residual and the solve runs
    of the device; `limit`: `"inside"` (`signed_deg` below `ENGINE_INSIDE_DEG`), `"past"` (above
    `ENGINE_PAST_DEG`) or `"between"`. Only an `"inside"` case gets the differences of
    `engine_differences`: past the limit the two results are not valid, so a difference of
    them has no meaning and the keys are absent."""
    signed = float(case.signed_deg if case.signed_deg is not None else math.nan)
    limit = ("inside" if signed < ENGINE_INSIDE_DEG else
             "past" if signed > ENGINE_PAST_DEG else "between")
    values: dict[str, Any] = {"signed_deg": signed, "limit": limit,
                              "normal_force_n": reference["normal_force_n"],
                              "residual": device["residual"], "solve_runs": device["solve_runs"]}
    for engine, run in (("reference", reference), ("warp", device)):
        wrench = np.asarray(run["part_wrench"], dtype=np.float64)
        force = float(np.max(np.linalg.norm(wrench[..., :3], axis=-1)))
        values.update({f"{engine}_force_n": force,
                       f"{engine}_moment_nm": float(np.max(np.linalg.norm(wrench[..., 3:],
                                                                          axis=-1))),
                       f"{engine}_force_ratio": force / reference["normal_force_n"],
                       f"{engine}_health": list(run["health"])})
    if limit == "inside":
        values.update(engine_differences(reference, device))
    return values


def engines_item(reference: dict[str, Any]) -> dict[str, Any]:
    """Item 14 from `reference`, the values of the reference engine of each case (the jobs of
    `record_jobs`, `engine_values`): the cases on the engine `"warp"` and their differences, the
    test solve of each craft, and the times. It runs in one process after the jobs: one process
    holds the device, and no other case runs while the times are taken."""
    item: dict[str, Any] = {"settings": engine_settings(), "march": {}, "captive": {},
                            "crafts": {}}
    for group, cases in (("march", ENGINE_MARCHES), ("captive", ENGINE_CAPTIVE)):
        for name, case in cases.items():
            device = engine_values(group, name, "warp")
            if isinstance(case, EngineCaptive) and case.band == "limit":
                values = engine_limit(case, reference[group][name], device)
                item[group][name] = {"craft": case.craft, "band": case.band,
                                     "past_servo": case.past_servo, **values}
                print(f"engines/{group}/{name}: {values['limit']}, force reference "
                      f"{values['reference_force_n']:.4g} N, warp {values['warp_force_n']:.4g} "
                      f"N, residual {values['residual']:.2e}", flush=True)
                continue
            values = engine_differences(reference[group][name], device)
            if isinstance(case, EngineCaptive):
                values.update(band=case.band, past_servo=case.past_servo)
            else:
                values["band"] = "no_core" if name == ENGINE_NO_CORE_RUN else "run"
            item[group][name] = {"craft": case.craft, **values}
            print(f"engines/{group}/{name}: force {values['force']:.2e}, moment "
                  f"{values['moment']:.2e}, residual {values['residual']:.2e}", flush=True)
    for name in ENGINE_CRAFT:
        _, sim, dt_s = _engine_simulator(name, "warp")
        lay = sim.layout
        item["crafts"][name] = {
            "rings": len(lay.ring_part), "strips": len(lay.strip_part), "dt_s": dt_s,
            "speed_range_ms": list(_engine_craft(name)[1].solve.speed_range_ms),
            "wake_rows": _device_engine(sim).capacity, "fp32_difference": sim.fp32_difference}
    item["timing"], health = engines_timing()
    for name, by_speed in health.items():
        item["crafts"][name]["timing_health"] = by_speed
    return item


def _validation(name: str) -> Any:
    """Item 15: the module `validation.<name>` of `tests/` (the lone wing and the boat of design
    19.31; the tests use the same functions)."""
    import importlib

    folder = str(ROOT / "tests")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    return importlib.import_module(f"validation.{name}")


def _free_key(free_wake_m: float | None) -> str:
    """Item 15: the key of a value of `free_wake_m` in the record ("none", "0", "0.4", "inf")."""
    return "none" if free_wake_m is None else f"{free_wake_m:g}"


def free_wake_wing(chordwise: int) -> dict[str, Any]:
    """Item 15: the lone wing of tests 1 to 3 with `chordwise` rings along the chord (the
    reference engine): the lift coefficient, the time of the march, and h / (c C_L) at 3 chords
    behind the quarter-chord point. With the first count of `FREE_WING_CHORDWISE`, also the
    values of tests 1 to 3 and of their records, as `test_free_wake_wing.py` computes them."""
    wing = _validation("free_wake_wing")
    run = wing.wing_run(chordwise)
    sheet_x, sheet_h = run.sheet[:, 0], run.sheet[:, 1]
    values: dict[str, Any] = {
        "cl": run.cl, "seconds": run.seconds,
        "h_3_chords": float(np.interp(1.0, sheet_x, sheet_h)) * wing.CHORDS_IN_A_SEMISPAN
        / run.cl}
    if chordwise != FREE_WING_CHORDWISE[0]:
        return values

    def h_percent(x: Any) -> Any:
        return np.interp(x, sheet_x, sheet_h) / run.cl * 100.0

    peak = dict(zip(run.peak[:, 0].tolist(), run.peak[:, 1].tolist(), strict=True))
    values["test_1"] = [
        {"wing": series["wing"], "cl": series["cl"],
         "points": [[x, measured, peak[x] / run.cl * series["cl"]]
                    for x, _, measured in series["points"] if 0.6 <= x <= 1.6]}
        for series in wing.DATA["fig_18"]]
    values["test_2"] = {"model": float(h_percent(1.62) - h_percent(0.62)),
                        "measured": wing.sinking(wing.DATA["fig_20"], 1.09, 0.25)}
    values["intervals"] = {f"{first:g}_{last:g}": list(wing.interval_ratio(run, first, last))
                           for first, last in ((0.5, 2.0), (2.0, 4.0), (0.0, 0.5), (4.0, 14.5))}
    xi, ratio = wing.slope_ratio(run)
    behind = xi >= 0.5
    middle = (xi >= 1.0) & (xi <= 14.5)
    outside = behind & (np.abs(ratio - 1.0) > 0.05)
    values["per_node"] = {
        "from_half_chord": [float(ratio[behind].min()), float(ratio[behind].max())],
        "nodes_from_half_chord": int(behind.sum()),
        "outside": [[float(a), float(b)] for a, b in zip(xi[outside], ratio[outside],
                                                         strict=True)],
        "first_half_chord": [[float(a), float(b)] for a, b in zip(xi[~behind], ratio[~behind],
                                                                  strict=True)],
        "one_to_14_5": [float(ratio[middle].min()), float(ratio[middle].max())]}
    at = np.array([0.62, 1.02, 1.62])
    r648 = np.array(wing.DATA["r648_fig_1"]["points"])
    values["heights"] = {
        "x": at.tolist(), "model": h_percent(at).tolist(),
        "measured": wing.lift_part(wing.DATA["fig_20"], 1.09, 0.25, at).tolist(),
        "r648_x": (r648[:, 0] / 100.0).tolist(), "r648": r648[:, 1].tolist(),
        "r648_model": h_percent(r648[:, 0] / 100.0).tolist()}
    return values


def _free_sim(name: str, strips: int, free_wake_m: float | None) -> tuple[hs.Simulator, float]:
    """Item 15: the GPU simulator of the craft `name` ("boat", "kitefoil", "minipoc") with
    `strips` times the least strip counts (the boat only), `hs.Solve` with the time step of the
    solve and `free_wake_m=free_wake_m` of `hs.Solve`, and the time step."""
    if name == "boat":
        craft, mesh = _validation("free_wake_craft").boat(strips=strips)
    elif name == "kitefoil":
        project = _test_module("built_crafts").typed_project("kitefoil")
        craft, mesh = project.craft, hs.mesh(project.craft, project.solve)
    else:
        craft, mesh = _engine_craft(name)
    solve = mesh.solve.with_(free_wake_m=free_wake_m)
    return hs.build(craft, mesh, solve), mesh.solve.dt_s


def _free_march(sim: hs.Simulator, nus: np.ndarray
                ) -> tuple[np.ndarray, list[str], list[float], Any]:
    """Item 15: a march of the `DeviceEngine` of `sim` with the body velocities `nus` (K, 6) and
    no angle: the part wrenches (K, parts, 6), the health lines, the largest speed of a free
    node at each step (none with `free_wake_m` None: the speed of the wake rings, the patch
    triangles and the bound rings at the active nodes, `FreeWake.velocity` plus
    `bound_velocity`), and the fields of the state after the march."""
    engine = _device_engine(sim)
    free = engine._free
    state = engine.new_state()
    wrench, lines, speeds = [], set(), []
    for n, nu in enumerate(nus):
        out = engine.step(state, nu, {})
        health = texts(out.health_lines, steps=False)
        if not hasattr(out, "part_wrench"):
            raise RuntimeError(f"step {n} has a fault: {health}")
        wrench.append(out.part_wrench)
        lines.update(health)
        if free is not None:
            active = free.active.numpy().astype(bool)
            velocity = (free.velocity.numpy() + free.bound_velocity.numpy())[active]
            speeds.append(float(np.linalg.norm(velocity, axis=1).max()) if len(velocity)
                          else 0.0)
    return np.array(wrench), sorted(lines), speeds, engine.fields(state)


def _sheet(lay: Layout, wake_corners: np.ndarray, source: str, at: str) -> dict[str, Any]:
    """Item 15: the height (mm, positive down) of the wake sheet of the part `source` at the
    mean x of the trailing-edge nodes of the part `at`, below their mean z: the method of the
    prototype (`fw.sheet_height`). For each strip of `source`, the line of corner 0 of its
    wake rings (the newest row first) at that x, by linear interpolation in x; the mean, the
    smallest and the largest of the strips inside the y range of the trailing edge of `at`."""
    names = list(lay.part_names)
    source_strips = lay.strip_part == names.index(source)
    te = lay.te_nodes[lay.strip_part == names.index(at)].reshape(-1, 3)
    x_at, z_at = float(te[:, 0].mean()), float(te[:, 2].mean())
    rows = wake_corners.reshape(-1, len(lay.strip_part), 4, 3)[:, source_strips, 0]
    ys, dz = [], []
    for strip in range(rows.shape[1]):
        x, y, z = rows[:, strip, 0], rows[:, strip, 1], rows[:, strip, 2]
        order = np.argsort(x)
        if x.min() <= x_at <= x.max():
            ys.append(float(np.interp(x_at, x[order], y[order])))
            dz.append(float(np.interp(x_at, x[order], z[order])) - z_at)
    y_at, dz_at = np.array(ys), np.array(dz) * 1e3
    inside = (y_at >= te[:, 1].min()) & (y_at <= te[:, 1].max())
    if not inside.any():
        raise RuntimeError(f"no line of the sheet of {source} at the trailing edge of {at}")
    return {"mean_mm": float(dz_at[inside].mean()), "min_mm": float(dz_at[inside].min()),
            "max_mm": float(dz_at[inside].max()), "lines": int(inside.sum())}


def _free_craft_case(name: str, free_wake_m: float | None) -> dict[str, Any]:
    """Item 15: the case `name` of `FREE_CRAFT` with `free_wake_m`."""
    craft_name, speed, incidence_deg, strips, steps = FREE_CRAFT[name]
    sim, dt_s = _free_sim(craft_name, strips, free_wake_m)
    angle = math.radians(incidence_deg)
    nu = np.array([speed * math.cos(angle), 0.0, speed * math.sin(angle), 0.0, 0.0, 0.0])
    wrench, lines, speeds, fields = _free_march(sim, np.tile(nu, (steps, 1)))
    lay = sim.layout
    mean = wrench[-20:].mean(axis=0)
    source, aft = FREE_SHEETS[craft_name]
    return {"fz_n": {part: float(mean[i, 2]) for i, part in enumerate(lay.part_names)},
            "sheet": {part: _sheet(lay, fields.wake_corners, source, part) for part in aft},
            "node_speed_ms": max(speeds) if speeds else None,
            "node_speed_last_ms": speeds[-1] if speeds else None,
            "health": lines, "steps": len(wrench), "dt_s": dt_s, "rings": len(lay.ring_part)}


def _free_heave(amplitude_m: float, hertz: float, free_wake_m: float | None) -> dict[str, Any]:
    """Item 15: the boat at 6 m/s in the heave `amplitude_m sin(2 pi hertz t)` (a heave velocity
    `amplitude_m 2 pi hertz cos(2 pi hertz t)`, t = n dt) for `FREE_BOAT_STEPS` steps: the mean,
    the amplitude and the phase of the first harmonic of the elevator Fz over the last whole
    periods (`round(1 / (hertz dt))` steps; the first period out), and its roughness."""
    sim, dt_s = _free_sim("boat", 1, free_wake_m)
    omega = 2.0 * math.pi * hertz
    nus = np.array([[BOAT_SPEED_MS, 0.0, amplitude_m * omega * math.cos(omega * n * dt_s), 0.0,
                     0.0, 0.0] for n in range(FREE_BOAT_STEPS)])
    wrench, lines, speeds, _ = _free_march(sim, nus)
    elevator = wrench[:, sim.layout.part_names.index("elevator"), 2]
    period = round(1.0 / hertz / dt_s)
    count = (len(elevator) // period - 1) * period
    values = elevator[-count:]
    time_s = np.arange(len(elevator))[-count:] * dt_s
    first = 2.0 * np.mean(values * np.exp(-2j * np.pi * hertz * time_s))
    return {"mean_n": float(values.mean()), "amplitude_n": float(abs(first)),
            "phase_deg": math.degrees(cmath.phase(first)),
            "roughness_n": float(np.sqrt(np.mean(np.diff(values, 2) ** 2))),
            "period_steps": period, "steps_used": count,
            "node_speed_ms": max(speeds) if speeds else None, "health": lines}


def _free_step_time(name: str, free_wake_m: float | None) -> dict[str, Any]:
    """Item 15: the step time of the craft `name` with `free_wake_m` (the method of task 6)."""
    sim, _ = _free_sim(name, 1, free_wake_m)
    engine = _device_engine(sim)
    motion = (_TEE_MOTION if name == "boat" else _MINIPOC_MOTION)
    nu = np.array([float(motion.get(q, 0.0)) for q in BODY_VELOCITIES])
    state, times = engine.new_state(), []
    for n in range(FREE_TIMING_STEPS):
        start = time.perf_counter()
        out = engine.step(state, nu, {})
        times.append(time.perf_counter() - start)
        if not hasattr(out, "part_wrench"):
            raise RuntimeError(f"step {n} of {name} has a fault: "
                               f"{texts(out.health_lines, steps=False)}")
    steps_ms = np.array(times) * 1e3
    return {"p50_ms": float(np.percentile(steps_ms, 50)),
            "p90_ms": float(np.percentile(steps_ms, 90)), "capacity": engine.capacity,
            "live_rows": int(engine.state_values(state)["wake_live"][0])}


def free_wake_settings() -> dict[str, Any]:
    """Item 15: the settings of the item (the constants of item 15)."""
    return {"default_m": FREE_DEFAULT_M, "wing_chordwise": list(FREE_WING_CHORDWISE),
            "craft": {name: list(case) for name, case in FREE_CRAFT.items()},
            "sheets": {craft: [source, list(aft)] for craft, (source, aft)
                       in FREE_SHEETS.items()},
            "heaves": [list(heave) for heave in FREE_HEAVES],
            "limits_m": [_free_key(m) for m in FREE_LIMITS_M], "long_steps": FREE_LONG_STEPS,
            "timing_steps": FREE_TIMING_STEPS, "timing_craft": list(FREE_TIMING_CRAFT)}


def free_wake_item(jobs: dict[str, Any]) -> dict[str, Any]:
    """Item 15 from `jobs`, the values of the jobs of the lone wing: the cases on the GPU engine
    (`FREE_CRAFT`, `FREE_HEAVES`, tests 5 and 6, the step times). It runs in one process after
    the jobs, as `engines_item`."""
    import warp as wp

    craft = _validation("free_wake_craft")
    item: dict[str, Any] = {"settings": free_wake_settings(), "wing": jobs["wing"],
                            "craft": {}, "heave": {}}
    for name in FREE_CRAFT:
        item["craft"][name] = {_free_key(m): _free_craft_case(name, m)
                               for m in (None, FREE_DEFAULT_M)}
        print(f"free_wake/craft/{name}: done", flush=True)
    for amplitude, hertz in FREE_HEAVES:
        item["heave"][f"{hertz:g}"] = {_free_key(m): _free_heave(amplitude, hertz, m)
                                       for m in (None, FREE_DEFAULT_M)}
    straight = craft.STRAIGHT
    item["test_5"] = {
        "elevator_fz_n": {_free_key(m): float(craft.settled(craft.sim_of(m), straight,
                                                             FREE_BOAT_STEPS)[craft.ELEVATOR, 2])
                          for m in FREE_LIMITS_M},
        "mesh_x2_fz_n": float(craft.settled(craft.sim_of(strips=2), straight,
                                            FREE_BOAT_STEPS)[craft.ELEVATOR, 2])}
    long = craft.sim_of().prescribed(hs.Prescribed(
        straight, duration_s=(FREE_LONG_STEPS - 1) * craft.DT_S))
    last = craft.elevator_fz(long)[-100:]
    item["test_5"]["long"] = {"steps": len(long.time_s) if long.time_s is not None else 0,
                              "trend_n": craft.drift(last), "last_fz_n": float(last[-1]),
                              "health": list(long.health)}
    shifts = np.array(craft.SIDE_SHIFTS_M)
    effects = np.array([craft.sway_effect(dy) for dy in shifts])
    slope, intercept, largest = craft.scatter(shifts, effects)
    item["test_6"] = {"shifts_m": shifts.tolist(), "effects_n": effects.tolist(),
                      "slope_n_mm": slope, "intercept_n": intercept, "largest_n": largest}
    print("free_wake: tests 5 and 6 done", flush=True)
    item["timing"] = {"gpu_before": _gpu_state(), "warp": wp.config.version, "step": {
        name: {_free_key(m): _free_step_time(name, m) for m in (None, 0.0, math.inf)}
        for name in FREE_TIMING_CRAFT}}
    item["timing"]["gpu_after"] = _gpu_state()
    return item


def _test_module(name: str) -> Any:
    """Items 6, 11, 14 to 19: the module `name` of `tests/` (`trim_craft`, `built_crafts`), or of
    the repository: the root and `tests/` go on the path, as in pytest."""
    import importlib

    for folder in (str(ROOT), str(ROOT / "tests")):
        if folder not in sys.path:
            sys.path.insert(0, folder)
    return importlib.import_module(name)


def _force_craft(name: str, transition: str | None) -> Any:
    """Items 17 and 19: the `TrimSetup` of `tests/trim_craft.py` (GPU engine, 6 m/s pinned):
    `"boat"` (the reference boat of stage 2), `"propelled_boat"`, `"minipoc"` (open-water
    records, propeller commands tied) or `"minipoc_stage2"` (no open-water record), with the
    tables in the setting `transition` (None: no viscous record)."""
    module = _test_module("trim_craft")
    if name == "boat":
        return module.boat_craft()
    if name == "propelled_boat":
        return module.propelled_boat_craft(viscous=transition is not None,
                                           transition=transition or "tripped")
    if name == "minipoc":
        return module.minipoc_craft(transition=transition)
    if name == "minipoc_stage2":
        return module.minipoc_craft(open_water=False)
    raise ValueError(f"unknown craft {name!r}")


def _setting_key(transition: str | None) -> str:
    return "none" if transition is None else transition


def _speed_commands(setup: Any) -> list[Any]:
    """The commands of the speeds of the propellers of the craft of `setup`, in the order of its
    commands."""
    return [entry.command for entry in command_map_of(setup.craft) if entry.unit == "rev/s"]


def _trim_terms(setup: Any, solved: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Item 17: the force along x (N) of each term at the point of the trim, each by its own
    path (the method of `tests/sim/test_trim_force_x.py::_terms`): the lattice and the section
    drag of each part as the mean of `WINDOW` steps of a copy of the settled flow state, the
    junctions and the pods (`appendage_loads`), the propellers (`propeller_loads`) and the
    statics (the weight and the buoyancy at the pitch of the trim). Also the load of each
    propeller."""
    from hydrosandbox.sim.appendages import appendage_loads, appendages
    from hydrosandbox.sim.propulsion import propeller_items, propeller_loads
    from hydrosandbox.sim.statics import buoyancy_wrench, masses, volumes, weight_wrench
    from hydrosandbox.sim.trim import WINDOW, context_of, flow_state_of

    trim, problem, sim, craft = solved.trim, solved.problem, setup.sim, setup.craft
    record, density, lay = sim.solve, sim.solve.density_kgm3, sim.layout
    if record.tables is None:
        raise ValueError("the terms of item 17 need section tables")
    context = context_of(problem)
    state = context.engine.copy_state(flow_state_of(trim))
    wired = {s: v for s, v in trim.angles.items() if s in problem.wired}
    lattice, section = [], []
    for _ in range(WINDOW):
        out = context.engine.step(state, trim.nu, wired, Calm(None))
        assert out.drag is not None  # the solve has section tables
        lattice.append(np.asarray(out.part_wrench, dtype=np.float64)[:, 0])
        section.append(np.asarray(out.drag.part_wrench, dtype=np.float64)[:, 0])
    joints = {s: float(trim.angles.get(s, 0.0)) for s in lay.joint_signals}
    loads = appendage_loads(appendages(craft, sim.mesh, lay), lay.frames, trim.nu, joints,
                            record, density)
    props, _ = propeller_loads(propeller_items(craft), frame_tree_of(craft), trim.nu,
                               dict(trim.angles), trim.speeds, density)
    pitch = trim[hs.flight.pitch]
    statics = weight_wrench(masses(craft, trim.angles), 0.0, pitch) + buoyancy_wrench(
        volumes(craft, sim.mesh, trim.angles), 0.0, pitch, density)
    names = list(lay.part_names)
    return {
        "lattice": dict(zip(names, np.mean(lattice, axis=0).tolist(), strict=True)),
        "section": dict(zip(names, np.mean(section, axis=0).tolist(), strict=True)),
        "junction": float(loads.junction_wrench[:, 0].sum()),
        "pod": float(loads.pod_wrench[:, 0].sum()),
        "statics": float(statics[0]),
        "propeller": float(sum(load.wrench_body[0] for load in props)),
    }, {load.propeller: {"thrust_n": load.thrust_n, "torque_nm": load.torque_nm,
                         "power_w": load.power_w, "advance_ratio": load.advance_ratio}
        for load in props}


def _confidence_of(craft: Any, viscous: hs.Solve) -> dict[str, Any]:
    """Items 17 and 18: for each lifting part, over the tables of its sections in the setting of
    `viscous` (`branch_of`): the range of the smallest confidence of the tool (`confidence_min`)
    and the flap angles (deg) where it is, the range of the smallest confidence at the flap node
    nearest 0, and the largest count of cells with a sweep open low and open high (and the count
    of cells of a table). The numbers of the build notes, by part."""
    from hydrosandbox.solver.drag_tables import branch_of

    out: dict[str, Any] = {}
    for part in craft.lifting_parts():
        ids = {hs.section_id(section.airfoil) for section in part.sections}
        given = viscous.tables if isinstance(viscous.tables, tuple) else ()
        tables = [table for table in given if table.section in ids]
        lowest, near_zero, flaps, low, high, cells = [], [], set(), 0, 0, 0
        for table in tables:
            branch = branch_of(table, viscous.transition)
            lowest.append(branch.confidence_min)
            f, _ = np.unravel_index(int(np.argmin(branch.confidence)), branch.confidence.shape)
            flaps.add(round(math.degrees(branch.flap0 + int(f) * branch.dflap), 6))
            zero = int(np.clip(round(-branch.flap0 / branch.dflap), 0, branch.n_flap - 1))
            near_zero.append(float(branch.confidence[zero].min()))
            low = max(low, int(branch.open_low.sum()))
            high = max(high, int(branch.open_high.sum()))
            cells = max(cells, int(branch.open_high.size))
        out[part.name] = {"tables": len(tables),
                          "confidence_min": [min(lowest), max(lowest)],
                          "flap_deg_of_min": sorted(flaps),
                          "confidence_flap_zero": [min(near_zero), max(near_zero)],
                          "open_low_cells": low, "open_high_cells": high, "cells": cells}
    return out


def _thrust_slope(setup: Any, trim: hs.Trim) -> float:
    """Item 17: `dT/du` (N s/m) of the propellers of the craft of `setup` at `trim`: a central
    difference of the summed thrust of `propeller_loads` with `THRUST_SLOPE_STEP_MS` on the surge,
    the propeller speeds and the angles held."""
    from hydrosandbox.sim.propulsion import propeller_items, propeller_loads

    density = setup.sim.solve.density_kgm3
    thrust = []
    for sign in (1.0, -1.0):
        nu = np.array(trim.nu, dtype=np.float64)
        nu[0] += sign * THRUST_SLOPE_STEP_MS
        props, _ = propeller_loads(propeller_items(setup.craft), frame_tree_of(setup.craft), nu,
                                   dict(trim.angles), trim.speeds, density)
        thrust.append(sum(load.thrust_n for load in props))
    return (thrust[0] - thrust[1]) / (2.0 * THRUST_SLOPE_STEP_MS)


def _trim_values(setup: Any, trim: hs.Trim) -> dict[str, Any]:
    """Items 17 and 19: the solved values of a trim and the identities that made it."""
    return {"pitch_deg": math.degrees(trim[hs.flight.pitch]),
            "rake_deg": math.degrees(trim[setup.rake]),
            "speed_ms": trim[hs.flight.speed],
            "shaft_revps": {str(h): v for h, v in trim.speeds.items()},
            # The record keeps the key "vessel": the id of the whole craft (`Craft.id`). Since
            # Task 7 of stage 2 a trim records the ids of the layers that it reads, not this id.
            "made_by": {"vessel": setup.craft.id,
                        **{key: trim.made_by[key]
                           for key in ("mesh", "flow", "viscous", "engine")}}}


def _linear_values(setup: Any, trim: hs.Trim) -> dict[str, Any]:
    """Item 17: the eigenvalues (1/s, sorted, as pairs of the real and the imaginary part) of the
    linear model of the craft of `setup` at `trim`, the thrust slope, `a` of the surge over the
    surge and the health lines of the model."""
    model = setup.sim.linear_model(trim)
    eigenvalues = np.sort_complex(np.asarray(model.eigenvalues, dtype=np.complex128))
    return {"eigenvalues": [[float(e.real), float(e.imag)] for e in eigenvalues],
            "thrust_slope_nsm": _thrust_slope(setup, trim),
            "a_surge_surge": model.a_of(hs.flight.surge, hs.flight.surge),
            "health": list(model.health)}


def _force_trim_case(name: str, transition: str) -> dict[str, Any]:
    """Item 17: the trim of `name` in the setting `transition` (see `TRANSITIONS`), its terms,
    the speed back with the propeller speeds pinned, and for the MiniPOC its linear model."""
    solve = _test_module("trim_craft").solve
    setup = _force_craft(name, transition)
    solved = solve(setup)
    trim = solved.trim
    terms, props = _trim_terms(setup, solved)
    drag = -(sum(terms["lattice"].values()) + sum(terms["section"].values())
             + terms["junction"] + terms["pod"] + terms["statics"])
    solved_speeds = [c for c in _speed_commands(setup) if trim.role(c) == "solved"]
    pins = {h: v for h, v in setup.pins.items() if h is not hs.flight.speed}
    pins.update({c: trim[c] for c in solved_speeds})
    back = setup.sim.trim_problem(motion=hs.STRAIGHT, ties=setup.ties).solve(
        pins, {hs.flight.surge: SPEED_BACK_GUESS_MS})
    case = {**_trim_values(setup, trim),
            "rows_left": {str(r): trim.row_left(r) for r in SOLVED_ROWS},
            "tolerance": {str(r): trim.tolerance_of(r) for r in SOLVED_ROWS},
            "steps": trim.steps, "solve_s": solved.wall_s,
            "force_x_n": terms, "drag_n": drag, "propellers": props,
            "speed_back_ms": back[hs.flight.speed], "speed_back_steps": back.steps,
            "health": list(trim.health),
            "confidence": _confidence_of(setup.craft, setup.sim.solve)}
    if name == "minipoc":
        case["linear"] = _linear_values(setup, trim)
    return case


def force_balance_trim_item() -> dict[str, Any]:
    """Item 17 on the GPU engine, in this process after the jobs (see `TRANSITIONS`)."""
    item: dict[str, Any] = {name: {} for name in TRIM_CRAFT_NAMES}
    for name in TRIM_CRAFT_NAMES:
        for transition in TRANSITIONS:
            item[name][transition] = _force_trim_case(name, transition)
            print(f"force_balance_trim/{name}/{transition}: done", flush=True)
    setup = _force_craft("minipoc", None)
    trim = _test_module("trim_craft").solve(setup).trim
    item["minipoc"]["none"] = {**_trim_values(setup, trim),
                               "linear": _linear_values(setup, trim)}
    print("force_balance_trim/minipoc/none: done", flush=True)
    return item


def _counted_lines(lines: Sequence[Any]) -> list[str]:
    """The text of each condition with the count of its lines ("T (steps: 3)"), and each text of
    a build note one time (a build note is true at each step: no count), sorted. `Group.count` is
    a count of lines; it is the count of steps because a condition has one line at a step."""
    notes = {line.text for line in lines if line.origin == "build"}
    counted = (f"{group.line.text} (steps: {group.count})" for group in
               grouped(line for line in lines if line.origin != "build"))
    return sorted([*counted, *notes])


def _release_step_time(name: str, transition: str | None) -> dict[str, Any]:
    """Item 19: the step times of a release of the trim of `name` with `advance` (see
    `STEP_TIME_CASES`)."""
    setup = _force_craft(name, transition)
    trim = _test_module("trim_craft").solve(setup).trim
    sim = setup.sim
    state, command, push = sim.state(trim), sim.command(trim), sim.thrust_of(trim)
    for _ in range(STEP_TIME_WARM_STEPS):
        sim.advance(state, command, outside=push)
    load_before = os.getloadavg()
    whole, flow, found = [], [], []
    for _ in range(STEP_TIME_REPEATS):
        wall, part = [], []
        for _ in range(STEP_TIME_STEPS):
            start = time.perf_counter()
            out = sim.advance(state, command, outside=push)
            wall.append(time.perf_counter() - start)
            part.append(out.flow_step_s)
            found.extend(out.health_lines)
        whole.append(float(np.median(wall)) * 1e3)
        flow.append(float(np.median(part)) * 1e3)
    return {"whole_ms": whole, "flow_ms": flow,
            "host_ms": [w - f for w, f in zip(whole, flow, strict=True)],
            "load_average_before": list(load_before), "load_average_after":
            list(os.getloadavg()), "free_wake_m": sim.solve.free_wake_m,
            "health": _counted_lines(found), **_trim_values(setup, trim)}


def force_balance_step_time_item() -> dict[str, Any]:
    """Item 19 on the GPU engine, in this process after the jobs and item 17 (see
    `STEP_TIME_CASES`). A state of the machine: no pass value."""
    import warp as wp

    item: dict[str, Any] = {"gpu_before": _gpu_state(), "warp": wp.config.version,
                            "load_average_before": list(os.getloadavg()), "cases": {}}
    for name, transition in STEP_TIME_CASES:
        key = f"{name}/{_setting_key(transition)}"
        item["cases"][key] = _release_step_time(name, transition)
        print(f"force_balance_step_time/{key}: {item['cases'][key]['whole_ms']}", flush=True)
    item["gpu_after"] = _gpu_state()
    item["load_average_after"] = list(os.getloadavg())
    return item


def _kitefoil_case(sim: hs.Simulator, craft: Any, speed_ms: float, alpha_deg: float,
                   water: dict[str, Any], area_m2: float, wet_m: float) -> dict[str, Any]:
    """Item 18: one captive case of the kitefoil at `speed_ms` and the incidence `alpha_deg`
    (surge `U cos(alpha)`, heave `U sin(alpha)`): the lift and the drag coefficients on
    `area_m2` (the lift and the drag of `lift_drag`), the drag coefficient of each term, and that
    of the strips of the mast with their point less than `wet_m` above the body origin."""
    alpha = math.radians(alpha_deg)
    motion = np.array([speed_ms * math.cos(alpha), 0.0, speed_ms * math.sin(alpha),
                       0.0, 0.0, 0.0])
    result = sim.captive(hs.Captive({hs.flight.surge: float(motion[0]),
                                     hs.flight.heave: float(motion[2])}))
    q_area = 0.5 * water["density_kgm3"] * speed_ms**2 * area_m2

    def drag_of(wrench: np.ndarray) -> float:
        return float(lift_drag(wrench, motion)[1]) / q_area

    lift, _ = lift_drag(result.total_wrench_body, motion)
    parts = craft.lifting_parts()
    mast = result.loads.of(craft.part("mast", hs.Strut))
    lay = sim.layout
    mast_z = lay.strip_point[lay.strip_part == lay.part_names.index("mast"), 2]
    wet = np.zeros((int(np.sum(mast_z >= -wet_m)), 6))
    wet[:, :3] = mast.strip_drag_n[mast_z >= -wet_m]
    return {
        "cl": float(lift) / q_area,
        "cd": drag_of(result.total_wrench_body),
        "cd_induced": sum(drag_of(result.loads.of(p).wrench_body) for p in parts),
        "cd_section": {p.name: drag_of(result.loads.of(p).viscous_wrench_body) for p in parts},
        "cd_fuselage": drag_of(result.loads.of(craft.part("fuselage", hs.Pod)).wrench_body),
        "cd_mast_wet": drag_of(wet.sum(axis=0)),
        "wet_m": wet_m,
        "reynolds_mean_chord": speed_ms * KITEFOIL_MEAN_CHORD_M / water["viscosity_m2s"],
        "health": list(texts(run_lines(result.health_lines))),
    }


def kitefoil_drag(transition: Literal["tripped", "free"]) -> dict[str, Any]:
    """Item 18: the kitefoil in the setting `transition` at each row of `MARTINEZ_FILE` (the mast
    cut at the submergence of the tank, `h_c` times the mean chord) and at the case of
    `OCANA_FILE` (the mast cut at the span of the RANS mast)."""
    tank, rans = json.loads(MARTINEZ_FILE.read_text()), json.loads(OCANA_FILE.read_text())
    water = tank["water"]
    typed = _test_module("built_crafts")
    project = typed.typed_project("kitefoil")
    craft, solve = project.craft, project.solve
    tables = typed.typed_tables("kitefoil")
    viscous = solve.with_(
        density_kgm3=water["density_kgm3"], free_wake_m=FREE_WAKE_M, tables=tables,
        transition=transition, viscosity_m2s=water["viscosity_m2s"], engine="reference")
    sim = hs.build(craft, hs.mesh(craft, solve), viscous)
    tank_wet_m = tank["submergence_h_over_c"] * tank["mean_chord_m"]
    return {
        "tank": [_kitefoil_case(sim, craft, row["speed_ms"], row["alpha_deg"], water,
                                tank["reference_area_m2"], tank_wet_m) for row in tank["rows"]],
        "rans": _kitefoil_case(sim, craft, rans["speed_ms"], rans["alpha_deg"], water,
                               rans["reference_area_m2"], rans["mast_span_m"]),
        "build_notes": list(texts(sim._build_notes, steps=False)),
        "confidence": _confidence_of(craft, viscous),
        "made_by_solve": {"flow": viscous.flow_id, "viscous": viscous.viscous_id},
        "mast_span_m": abs(craft.part("mast", hs.Strut).sections[0].le_m[2]
                           - craft.part("mast", hs.Strut).sections[-1].le_m[2]),
        "vessel": craft.id,
    }


type Job = tuple[tuple[str, ...], Callable[..., Any], tuple[Any, ...]]


def record_jobs(items: Sequence[str]) -> list[Job]:
    """The cases of `items`, each as (its key path in the record, function, arguments)."""
    jobs: list[Job] = []
    if "resolution" in items:
        for n in RECORD_CHORDWISE:
            jobs += [(("resolution", "pitch", str(n)), wing_pitch, (n,)),
                     (("resolution", "heave", str(n)), wing_heave,
                      (n, 0.0, RECORD_INCIDENCE_RAD)),
                     (("resolution", "steady", str(n)), wing_steady,
                      (n, 0.0, RECORD_INCIDENCE_RAD))]
    if "camber" in items:
        jobs += [(("camber", "heave", str(n)), wing_heave, (n, CAMBER_RATIO, 0.0))
                 for n in RECORD_CHORDWISE]
        jobs += [(("camber", "steady", str(n)), wing_steady, (n, CAMBER_RATIO, 0.0))
                 for n in CAMBER_STEADY_CHORDWISE]
    if "te_fraction" in items:
        jobs += [(("te_fraction", f"{te:g}"), wagner_curve, (te,)) for te in TE_FRACTIONS]
    if "first_order" in items:
        jobs += [(("first_order", f"{te:g}", str(n)), heave_2d, (n, te))
                 for te in FIRST_ORDER_TE_FRACTIONS for n in FIRST_ORDER_CHORDWISE]
    if "step_ratio" in items:
        jobs += [(("step_ratio", f"{r:g}"), pitch_2d, (r,)) for r in STEP_RATIOS]
    if "flap" in items:
        jobs += [(("flap", "steady", str(n)), flap_steady, (n,)) for n in FLAP_CHORDWISE]
        jobs.append((("flap", "step"), flap_step, ()))
    if "craft" in items:
        jobs += [(("craft", name), craft, (name, speed)) for name, speed in CRAFT]
    if "default_wake" in items:
        jobs += [(("default_wake", wake), default_wake, (wake,))
                 for wake in ("captive", "two_spans", "default", "long")]
    if "wake_crossing" in items:
        jobs += [(("wake_crossing", wake), wake_crossing, (wake,))
                 for wake in ("default", "default" + NO_CORE_SUFFIX, "short")]
    if "spanwise" in items:
        jobs += [(("spanwise", f"{inset:g}", str(m)), spanwise_steady, (m, inset))
                 for inset in SPANWISE_TIP_INSETS for m in SPANWISE_COUNTS]
    if "weber_brebner" in items:
        angles = json.loads(WEBER_FILE.read_text())["angles_deg"]
        jobs += [(("weber_brebner", mesh_key, f"{angle:g}"), weber_steady, (mesh_key, angle))
                 for mesh_key in WEBER_MESHES for angle in angles]
    if "layout" in items:
        for suffix, core in (("", WAKE_CORE), (NO_CORE_SUFFIX, NO_CORE)):
            jobs += [(("layout", name + suffix, str(f)), layout_craft, (name, speed, f, core))
                     for name, speed in CRAFT for f in LAYOUT_FACTORS]
            jobs += [(("layout", "reference_boat" + suffix, str(m)), layout_boat, (m, m, core))
                     for m in LAYOUT_BOAT_STRIPS]
            jobs += [(("layout", "reference_boat_front" + suffix, str(n)), layout_boat,
                      (n, LAYOUT_BOAT_ELEVATOR_STRIPS, core)) for n in LAYOUT_BOAT_FRONT_STRIPS]
    if "junction" in items:
        for shape, (_, _, _, gaps) in TEE_SHAPES.items():
            for gap in gaps:
                gap_mm = f"{gap * 1e3:g}"
                jobs.append((("junction", "tee_line", shape, gap_mm), tee_junction_line,
                             (shape, gap)))
                jobs += [(("junction", "tee", shape, gap_mm, variant), junction_tee,
                          (shape, gap, variant)) for variant in JUNCTION_VARIANTS]
        for mesh_name in ("default", "fine"):
            jobs.append((("junction", "boat_line", mesh_name), boat_junction_line, (mesh_name,)))
            jobs += [(("junction", "boat", mesh_name, variant), junction_boat,
                      (mesh_name, variant)) for variant in JUNCTION_VARIANTS]
        jobs += [(("junction", "strut_strips", str(n)), junction_strut_strips, (n,))
                 for n in JUNCTION_STRUT_STRIPS]
        jobs += [(("junction", "tip_plates", f"{wing}_{plate}", variant), junction_tip_plates,
                  (wing, plate, variant))
                 for wing, plate in TIP_PLATE_STRIPS for variant in TIP_PLATE_VARIANTS]
        jobs.append((("junction", "lone_wing", str(LONE_WING_STRIPS)), junction_lone_wing,
                     (LONE_WING_STRIPS,)))
    if "junction_wake" in items:
        for shape in JUNCTION_WAKE_SHAPES:
            for mesh in JUNCTION_WAKE_MESHES:
                key = junction_wake_mesh_key(*mesh)
                jobs.append((("junction_wake", shape, key, "captive"), junction_wake_captive,
                             (shape, key)))
                jobs += [(("junction_wake", shape, key, "march", f"{sway:g}"),
                          junction_wake_march, (shape, key, f"{sway:g}"))
                         for sway in (0.0, JUNCTION_WAKE_SWAY_MS)]
    if "engines" in items:
        # The reference values only; `run_record` makes the rest of the item (`engines_item`).
        jobs += [(("engines", "march", name), engine_values, ("march", name, "reference"))
                 for name in ENGINE_MARCHES]
        jobs += [(("engines", "captive", name), engine_values, ("captive", name, "reference"))
                 for name in ENGINE_CAPTIVE]
    if "free_wake" in items:
        # The lone wing only; `run_record` makes the rest of the item (`free_wake_item`).
        jobs += [(("free_wake", "wing", str(n)), free_wake_wing, (n,))
                 for n in FREE_WING_CHORDWISE]
    if "kitefoil_drag" in items:
        jobs += [(("kitefoil_drag", transition), kitefoil_drag, (transition,))
                 for transition in TRANSITIONS]
    # The longest cases first (the finest 3-D unsteady runs), so that the pool ends sooner.
    jobs.sort(key=lambda job: -_cost(job))
    return jobs


def _cost(job: Job) -> float:
    key = job[0]
    if key[0] in ("resolution", "camber") and key[1] != "steady":
        return float(key[2]) ** 2
    if key[0] in ("default_wake", "wake_crossing") and key[1] != "captive":
        return 64.0  # 301 steps of the reference boat
    if key[0] == "engines" and key[1] == "march":
        return 100.0  # 200 steps
    if key[0] == "free_wake":
        # 4 rings 75 s and 8 rings 379 s alone; 265 s and 2,707 s in the pool of the full
        # record (12 processes, task 8 of plan 2026-11-25-free-ring-wake).
        return float(key[2]) ** 3
    if key[0] == "junction_wake" and key[3] == "march":
        foil, strut, chordwise = (int(value) for value in key[2].split("_"))
        return ((foil + strut) * chordwise / 24.0) ** 2  # 141 steps; 16/8 x 4 gives 16
    return 0.0


def _timed(function: Callable[..., Any], arguments: tuple[Any, ...]) -> tuple[Any, float]:
    start = time.perf_counter()
    return function(*arguments), time.perf_counter() - start


def record_settings() -> dict[str, Any]:
    """The settings of the record items: the constants of this script."""
    return {
        "speed_ms": SPEED_MS, "chord_m": CHORD_M, "density_kgm3": DENSITY_KGM3,
        "te_fraction": TE_FRACTION, "aspect_ratio": RECORD_ASPECT_RATIO,
        "spanwise": RECORD_SPANWISE, "tip_inset": TIP_INSET,
        "chordwise": list(RECORD_CHORDWISE), "camber_steady_chordwise":
        list(CAMBER_STEADY_CHORDWISE), "camber_ratio": CAMBER_RATIO, "k": RECORD_K,
        "incidence_rad": RECORD_INCIDENCE_RAD, "wake_chords": RECORD_WAKE_CHORDS,
        "heave_angle_rad": HEAVE_ANGLE_RAD, "pitch_amplitude_rad": PITCH_AMPLITUDE_RAD,
        "periods": PERIODS, "stand_in_aspect_ratio": STAND_IN_ASPECT_RATIO,
        "stand_in_wake_chords": STAND_IN_WAKE_CHORDS, "wagner_incidence_rad":
        WAGNER_INCIDENCE_RAD, "wagner_chordwise": WAGNER_CHORDWISE, "first_order_k":
        FIRST_ORDER_K, "step_ratio_k": STEP_RATIO_K, "step_ratio_chordwise":
        STEP_RATIO_CHORDWISE, "flap_chord_ratio": FLAP_CHORD_RATIO, "flap_angle_rad":
        FLAP_ANGLE_RAD, "flap_step_chordwise": FLAP_STEP_CHORDWISE, "craft_incidence_rad":
        CRAFT_INCIDENCE_RAD, "craft_steps": CRAFT_STEPS, "boat_dt_s": BOAT_DT_S,
        "boat_speed_ms": BOAT_SPEED_MS, "boat_duration_s": BOAT_DURATION_S,
        "default_wake_heave_ms": DEFAULT_WAKE_HEAVE_MS, "long_wake_m": LONG_WAKE_M,
        "crossing_heave": list(CROSSING_HEAVE), "crossing_from_s": CROSSING_FROM_S,
        "short_wake_m": SHORT_WAKE_M, "spanwise_counts": list(SPANWISE_COUNTS),
        "spanwise_chordwise": SPANWISE_CHORDWISE,
        "spanwise_tip_insets": list(SPANWISE_TIP_INSETS),
        "weber_span_m": WEBER_SPAN_M, "weber_aspect_ratio": WEBER_ASPECT_RATIO,
        "weber_paper_aspect_ratio": WEBER_PAPER_ASPECT_RATIO,
        "weber_sweep_deg": WEBER_SWEEP_DEG, "weber_strip_angle_deg": WEBER_STRIP_ANGLE_DEG,
        "weber_meshes": {key: list(value) for key, value in WEBER_MESHES.items()},
        "layout_factors": list(LAYOUT_FACTORS), "layout_boat_strips": list(LAYOUT_BOAT_STRIPS),
        "layout_boat_front_strips": list(LAYOUT_BOAT_FRONT_STRIPS),
        "layout_boat_elevator_strips": LAYOUT_BOAT_ELEVATOR_STRIPS,
        "wake_core": WAKE_CORE, "no_core": NO_CORE,
        "tee_shapes": {shape: list(value[:3]) + [list(value[3])]
                       for shape, value in TEE_SHAPES.items()}, "tee_heave_ms": TEE_HEAVE_MS,
        "tee_sways_ms": list(TEE_SWAYS_MS), "junction_sways_ms": list(JUNCTION_SWAYS_MS),
        "junction_fine_strips": list(JUNCTION_FINE_STRIPS),
        "junction_strut_strips": list(JUNCTION_STRUT_STRIPS),
        "junction_variants": list(JUNCTION_VARIANTS),
        "tip_plate_strips": [list(pair) for pair in TIP_PLATE_STRIPS],
        "lone_wing_strips": LONE_WING_STRIPS, "tip_plate_variants": list(TIP_PLATE_VARIANTS),
        "tip_plate_surge_ms": TIP_PLATE_SURGE_MS, "tip_plate_heave_ms": TIP_PLATE_HEAVE_MS,
        "tip_plate_wing_y_m": list(TIP_PLATE_WING_Y_M), "tip_plate_z_m": list(TIP_PLATE_Z_M),
        "hoerner_k": HOERNER_K,
        "junction_wake_shapes": JUNCTION_WAKE_SHAPES,
        "junction_wake_meshes": [list(mesh) for mesh in JUNCTION_WAKE_MESHES],
        "junction_wake_sway_ms": JUNCTION_WAKE_SWAY_MS,
        "junction_wake_length_m": JUNCTION_WAKE_LENGTH_M,
        "junction_wake_duration_s": JUNCTION_WAKE_DURATION_S,
        "junction_wake_band_n": JUNCTION_WAKE_BAND_N,
        "transitions": list(TRANSITIONS), "trim_craft": list(TRIM_CRAFT_NAMES),
        "speed_back_guess_ms": SPEED_BACK_GUESS_MS,
        "thrust_slope_step_ms": THRUST_SLOPE_STEP_MS,
        "step_time_cases": [[name, _setting_key(t)] for name, t in STEP_TIME_CASES],
        "step_time_steps": STEP_TIME_STEPS, "step_time_repeats": STEP_TIME_REPEATS,
        "step_time_warm_steps": STEP_TIME_WARM_STEPS,
        "kitefoil_mean_chord_m": KITEFOIL_MEAN_CHORD_M,
    }


def run_record(items: Sequence[str], workers: int) -> list[str]:
    """Run the cases of `items` in `workers` processes and write them into the record file. The
    file keeps the items that this run does not make, and the items with a failed case. Return
    the failed cases (`item/key`), each with its error printed."""
    made: dict[str, Any] = {item: {} for item in items}
    failed: list[str] = []
    load_1min = os.getloadavg()[0]
    start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_timed, function, arguments): key
                   for key, function, arguments in record_jobs(items)}
        for future in as_completed(futures):
            key = futures[future]
            try:
                values, seconds = future.result()
            except Exception as error:  # noqa: BLE001 - each failed case is named at the end
                failed.append("/".join(key))
                print(f"{'/'.join(key)}: FAILED: {type(error).__name__}: {error}", flush=True)
                traceback.print_exception(error)
                continue
            print(f"{'/'.join(key)}: {seconds:.1f} s ({time.perf_counter() - start:.0f} s)",
                  flush=True)
            place = made
            for part in key[:-1]:
                place = place.setdefault(part, {})
            place[key[-1]] = values
    for item in {name.split("/")[0] for name in failed}:
        del made[item]
    if "engines" in made:
        # Item 14 on the GPU, in this process, after the jobs (`engines_item`).
        try:
            made["engines"] = engines_item(made["engines"])
        except Exception as error:  # noqa: BLE001 - each failed case is named at the end
            failed.append("engines/warp")
            print(f"engines/warp: FAILED: {type(error).__name__}: {error}", flush=True)
            traceback.print_exception(error)
            del made["engines"]
    if "free_wake" in made:
        # Item 15 on the GPU, in this process, after the jobs (`free_wake_item`).
        try:
            made["free_wake"] = free_wake_item(made["free_wake"])
        except Exception as error:  # noqa: BLE001 - each failed case is named at the end
            failed.append("free_wake/warp")
            print(f"free_wake/warp: FAILED: {type(error).__name__}: {error}", flush=True)
            traceback.print_exception(error)
            del made["free_wake"]
    for item, make in (("force_balance_trim", force_balance_trim_item),
                       ("force_balance_step_time", force_balance_step_time_item)):
        # Items 17 and 19 on the GPU, in this process, after the jobs; the step times last.
        if item not in made:
            continue
        try:
            made[item] = make()
        except Exception as error:  # noqa: BLE001 - each failed case is named at the end
            failed.append(f"{item}/warp")
            print(f"{item}/warp: FAILED: {type(error).__name__}: {error}", flush=True)
            traceback.print_exception(error)
            del made[item]
    for values in made.get("craft", {}).values():
        values["step_time_conditions"] = {
            "workers": workers, "items_of_the_run": list(items),
            "load_average_1min_at_start": load_1min}
    # Read the file at the end: the cross-check can write its part while the cases run.
    record = json.loads(RECORD_FILE.read_text()) if RECORD_FILE.exists() else {}
    record.update(made)
    record["settings"] = record_settings()
    record["version"] = hs.__version__
    write_record(record)
    return failed


def write_record(record: dict[str, Any]) -> None:
    """Write the record file (sorted keys, 12 significant digits) and make the page again."""
    RECORD_FILE.parent.mkdir(parents=True, exist_ok=True)
    RECORD_FILE.write_text(json.dumps(rounded(record), sort_keys=True, indent=2) + "\n")
    RECORD_PAGE.write_text(page(json.loads(RECORD_FILE.read_text())))
    print(f"written: {RECORD_FILE.relative_to(ROOT)}, {RECORD_PAGE.relative_to(ROOT)}")


def _pct(value: float) -> str:
    return f"{100.0 * value:+.2f} %"


def _deg(value: float) -> str:
    return f"{value:+.2f} deg"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return lines + ["| " + " | ".join(row) + " |" for row in rows]


def _convergence_rows(
    name: str, by_count: dict[str, float], unit: str, *, phase: bool = False
) -> list[list[str]]:
    """One row for each count: the value, the difference from the finest count and from the
    value extrapolated to 1/N -> 0 from the two finest counts (first order:
    `v = 2 v(N) - v(N / 2)`). A phase difference is in degrees, the others relative."""
    counts = sorted(by_count, key=int)
    finest, second = by_count[counts[-1]], by_count[counts[-2]]
    limit = 2.0 * finest - second

    def difference(value: float, reference: float) -> str:
        return _deg(value - reference) if phase else _pct(value / reference - 1.0)

    return [[name if k == 0 else "", n, f"{by_count[n]:.6g}{unit}",
             difference(by_count[n], finest), difference(by_count[n], limit)]
            for k, n in enumerate(counts)] + [
        ["", "extrapolated", f"{limit:.6g}{unit}", "", ""]]


def _quantities(item: dict[str, Any], names: Sequence[tuple[str, str, str, str]]
                ) -> list[tuple[str, dict[str, float], str, bool]]:
    """(label, values by count, unit, phase) for each (label, case, key, unit) of `names`."""
    return [(label, {n: values[key] for n, values in item[case].items()}, unit,
             key == "phase_deg") for label, case, key, unit in names]


_RESOLUTION = (
    ("steady CL", "steady", "lift_coefficient", ""),
    ("steady CDi", "steady", "induced_drag_coefficient", ""),
    ("heave lift amplitude", "heave", "amplitude_n", " N"),
    ("heave lift phase", "heave", "phase_deg", " deg"),
    ("pitch lift amplitude", "pitch", "amplitude_n", " N"),
    ("pitch lift phase", "pitch", "phase_deg", " deg"),
)
_CAMBER = (
    ("steady CL at 0 deg", "steady", "lift_coefficient", ""),
    ("heave lift amplitude", "heave", "amplitude_n", " N"),
    ("heave lift phase", "heave", "phase_deg", " deg"),
)


def _halvings(by_count: dict[str, Any]) -> list[str]:
    """The counts of `by_count` (keys are counts as text) from the finest down by halving, in
    increasing order: for N = 2, 3, 4, 8, 16 they are 2, 4, 8, 16."""
    counts = {int(n) for n in by_count}
    chain = [max(counts)]
    while chain[-1] % 2 == 0 and chain[-1] // 2 in counts:
        chain.append(chain[-1] // 2)
    return [str(n) for n in reversed(chain)]


def _halving(item: dict[str, Any]) -> str:
    """What the data of item 1 show about the order: the change of the heave and pitch lift
    amplitudes between the counts of `_halvings` and the ratio of two changes in a row."""
    counts = _halvings(item["heave"])
    if _halvings(item["pitch"]) != counts:
        raise ValueError(f"item 1: heave counts {counts}, pitch {_halvings(item['pitch'])}")
    parts = []
    for case in ("heave", "pitch"):
        values = [item[case][n]["amplitude_n"] for n in counts]
        steps = [values[k] - values[k + 1] for k in range(len(values) - 1)]
        ratios = [steps[k] / steps[k + 1] for k in range(len(steps) - 1)]
        parts.append(
            f"{case} {', '.join(f'{v:.4f}' for v in steps)} N (ratios "
            f"{', '.join(f'{r:.2f}' for r in ratios)})")
    pairs = [f"{counts[k]} to {counts[k + 1]}" for k in range(len(counts) - 1)]
    shown = ", ".join(pairs[:-1]) + f" and {pairs[-1]}" if len(pairs) > 1 else pairs[0]
    return (f"In item 1 the change of the lift amplitude from N = {shown} is: "
            + "; ".join(parts) + ". A ratio of 2 is first order, 4 second order.")


def _resolution_section(record: dict[str, Any]) -> list[str]:
    lines = [
        "## 1. Chordwise ring count, flat wing",
        "",
        ("Rectangular wing of aspect ratio 6, 16 strips of one width, free tip width "
        f"{record['settings']['tip_inset']:g} of a strip (`walree1999` §2.5; design 19.11, item "
        "1a), chordwise N = 2, 3, 4, 8, 16, `dt = c / (N U)`, wake 30 chords, `hs.mesh` (the "
        "gates pass). "
        "Steady: captive at an incidence of 4 degrees (`lift_drag`, on the area 6 c^2). Heave: "
        "k = 0.20, body heave velocity `U sin(4 deg) + U tan(1 deg) sin(w t)`, surge "
        "`U cos(4 deg)`; the body does not turn, so the lift is `-Fz` of the body. Pitch: "
        "k = 0.20, `theta = 4 deg + 1 deg sin(w t)` about the quarter chord (the body origin); "
        "the lift is `lift_drag` (normal to the velocity of the body origin, which stays on the "
        "flight path). First harmonic of the last of 3 periods; the phase is against the motion "
        "law `sin(w t)`."),
        "",
        ("Each value is compared with the 16-ring value and with the value extrapolated to "
        "1/N -> 0 from N = 8 and 16 (`2 v(16) - v(8)`). The extrapolation is an assumption: "
        "first-order convergence in 1/N. Table 3b shows first order for the 2-D heave case at "
        "`te_fraction` 0.25 only; at 0.2 (the setting of items 1 and 2) the error falls faster "
        f"than first order. {_halving(record['resolution'])}"),
        "",
    ]
    rows = [row for label, values, unit, phase in _quantities(record["resolution"], _RESOLUTION)
            for row in _convergence_rows(label, values, unit, phase=phase)]
    return lines + _table(("Quantity", "N", "Value", "From N = 16", "From extrapolated"),
                          rows) + [""]


def _camber_section(record: dict[str, Any]) -> list[str]:
    lines = [
        "## 2. Chordwise ring count, cambered section",
        "",
        ("The same wing (16 strips, free tip width "
        f"{record['settings']['tip_inset']:g}) with the parabolic camber line f/c = 0.025 "
        "(`walree1999` §5.2 case), zero incidence. The normal of each ring is the normal of the "
        "mean surface at its collocation point (design 19.11, item 1b; `katz1991` §11.1.1, "
        "Eq. (11.3)). Steady: N = 2 to 32 (compared with N = 32 and with `2 v(32) - v(16)`). "
        "Heave at k = 0.20 with the velocity amplitude `U tan(1 deg)` about zero incidence, "
        "lift `-Fz`: N = 2 to 16 (compared with N = 16 and with `2 v(16) - v(8)`)."),
        "",
    ]
    rows = [row for label, values, unit, phase in _quantities(record["camber"], _CAMBER)
            for row in _convergence_rows(label, values, unit, phase=phase)]
    return lines + _table(("Quantity", "N", "Value", "From finest", "From extrapolated"),
                          rows) + [""]


def _wake_section(record: dict[str, Any]) -> list[str]:
    curves = record["te_fraction"]
    travel = next(iter(curves.values()))["travel"]
    rows = []
    for fraction in sorted(curves, key=float):
        curve = curves[fraction]
        last = curve["last_travel_above_band"]
        rows.append([fraction, *(_pct(v) for v in curve["difference"]),
                     f"{_pct(curve['largest'])} at {curve['largest_at_travel']:g}",
                     "none" if last is None else f"{last:g}"])
    first = record["first_order"]
    order_rows = [[fraction, n, _pct(first[fraction][n]["amplitude_difference"]),
                   _deg(first[fraction][n]["phase_difference_deg"])]
                  for fraction in sorted(first, key=float)
                  for n in sorted(first[fraction], key=int)]
    return [
        "## 3. First wake ring fraction",
        "",
        "### 3a. Wagner case",
        "",
        ("2-D stand-in (one strip of aspect ratio 2000, no free tip width, "
        "`hs.mesh_unchecked`), 8 rings, "
        "`dt = c / (8 U)`, wake 75 chords, impulsive start at 1 degree. The lift over "
        "`wagner(2 U t / c) pi rho U^2 c sin(alpha)` (`bisplinghoff1955` eq. 5-367, 5-369) "
        "minus 1, at U t / c:"),
        "",
        *_table(("te_fraction", *(f"{x:g}" for x in travel), "largest from 0.5",
                 "last U t / c above 3 %"), rows),
        "",
        "### 3b. First order in 1/N: 2-D heave",
        "",
        ("The 2-D heave case of the bands at k = 0.25 (`bisplinghoff1955` eq. 5-311), "
        "`dt = c / (N U)`:"),
        "",
        *_table(("te_fraction", "N", "Amplitude", "Phase"), order_rows),
        "",
    ]


def _step_ratio_section(record: dict[str, Any]) -> list[str]:
    ratios = record["step_ratio"]
    rows = [[ratio, f"{ratios[ratio]['dt_s'] * 1e3:.4g} ms",
             _pct(ratios[ratio]["amplitude_difference"]),
             _deg(ratios[ratio]["phase_difference_deg"])] for ratio in sorted(ratios, key=float)]
    return [
        "## 4. Time step against ring chord",
        "",
        ("The 2-D pitch case of the bands at k = 0.10 (1 degree about the quarter chord, "
        "`bisplinghoff1955` eq. 5-311), 8 rings, wake 75 chords, with U dt / (ring chord) = "
        "0.5, 1 and 2 (the limits of the `step_ratio` gate): a new `hs.Solve` with the same "
        "part mesh and the other `dt_s`, through `hs.mesh_unchecked` (the 2-D stand-in)."),
        "",
        *_table(("U dt / ring chord", "dt", "Amplitude", "Phase"), rows),
        "",
    ]


def _flap_section(record: dict[str, Any]) -> list[str]:
    flap = record["flap"]
    steady = flap["steady"]
    rows = [[n, f"{steady[n]['effectiveness']:.5f}", f"{steady[n]['reference']:.5f}",
             _pct(steady[n]["effectiveness"] / steady[n]["reference"] - 1.0)]
            for n in sorted(steady, key=int)]
    step = flap["step"]
    return [
        "## 5. Flap",
        "",
        ("2-D stand-in (no free tip width) with a flap of 0.25 chord on the full span (the "
        "hinge on a ring edge for each N), flap by rotation of the normals. Steady "
        "`d(alpha) / d(beta)`: the lift of a flap angle of 2 degrees at zero incidence over the "
        "lift of an incidence of 2 degrees with no flap angle (two captive cases), against "
        "`flap_effectiveness(0.25)` (`bisplinghoff1955` eq. 5-298, steady part)."),
        "",
        *_table(("N", "d(alpha) / d(beta)", "Reference", "Difference"), rows),
        "",
        ("Flap step of 2 degrees at 8 rings (`Step(0, 2 deg, at_s=dt)`), surge U, wake 75 "
        "chords: the lift over the steady lift of the same flap angle (captive), at U t / c "
        "after the step:"),
        "",
        *_table(["U t / c", *(f"{x:g}" for x in step["travel"])],
                [["lift / steady", *(f"{v:.4f}" for v in step["lift_ratio"])]]),
        "",
        (f"Largest: {step['largest']:.4f} at U t / c = {step['largest_at_travel']:g} (the "
        "added-mass part of the step)."),
        "",
        *_flap_start_note(step["start"]),
    ]


def _flap_start_note(start: dict[str, list[float]]) -> list[str]:
    """Item 5: what the first steps of the flap step are, from `_flap_start`."""
    lift, added = start["lift_ratio"], start["added_mass_ratio"]
    bound, wake = start["bound_circulation_m2s"], start["wake_circulation_m2s"]
    rows = [[f"{x:g}", f"{lift[k]:.4f}", f"{added[k]:+.4f}", f"{lift[k] - added[k]:.4f}",
             f"{bound[k]:.5f}", f"{wake[k]:.5f}"] for k, x in enumerate(start["travel"])]
    return [
        (f"The value {lift[1]:.4f} at U t / c = {start['travel'][1]:g} is a start-up artefact "
        "of the step in one time step, not a property of the flap. The march of the reference "
        "solver on the same layout (the same lift at each step) gives the parts of the lift at "
        "the step of the jump and at the two steps after it (lift over the steady lift; "
        "added-mass part `rho dgamma/dt A n` with the backward difference; sum of the bound and "
        "of the wake circulation, m^2/s):"),
        "",
        *_table(("U t / c", "Lift / steady", "Added-mass part", "Other part", "Bound circulation",
                 "Wake circulation"), rows),
        "",
        (f"At the step of the jump the flap rate (2 degrees in one step) is in the boundary "
        f"condition and the wake has a circulation of {wake[0]:g} (its row has the circulation "
        f"of the step before the jump): the added-mass part is {added[0]:+.4f}. At the next "
        "step the flap rate is zero, the bound circulation changes from "
        f"{bound[0]:.5f} to {bound[1]:.5f}, and the added-mass part is {added[1]:+.4f}. From "
        f"U t / c = {start['travel'][2]:g} the values of the table above grow toward 1."),
        "",
    ]


def _craft_section(record: dict[str, Any]) -> list[str]:
    lines = [
        "## 6. The saved craft",
        "",
        ("The frozen typed craft `tests/data/crafts/<craft>_typed` (a copy of "
         "`vessels/<craft>/project` at 8f7404a; `built_crafts.typed_project`), `hs.mesh`, "
        "`hs.Solve`, captive with surge `U cos(2 deg)` and heave "
        "`U sin(2 deg)`. Wrench of each lifting part in body axes (N, N m about the body "
        "origin). The step time is the mean wall time of one reference step in a 40-step "
        "`prescribed` run of the same motion, on the machine of the run (for the record only: "
        "the reference is not the real-time engine)."),
        "",
    ]
    for name, craft_values in record["craft"].items():
        rows = [[part, *(f"{v:.4g}" for v in wrench)]
                for part, wrench in craft_values["wrench_body"].items()]
        rows.append(["total", *(f"{v:.4g}" for v in craft_values["total_wrench_body"])])
        lines += [
            (f"### {name}: {craft_values['speed_ms']:g} m/s, dt {craft_values['dt_s'] * 1e3:g} "
            f"ms, {craft_values['rings']} rings, step time "
            f"{craft_values['step_time_s'] * 1e3:.1f} ms"),
            "",
            _conditions(craft_values.get("step_time_conditions")),
            "",
            *_table(("Part", "Fx", "Fy", "Fz", "Mx", "My", "Mz"), rows),
            "",
        ]
    return lines


def _conditions(conditions: dict[str, Any] | None) -> str:
    """The conditions of the measure of a step time."""
    if conditions is None:
        return "Step time measured with no record of its conditions."
    return (f"Step time measured in a run of the items {', '.join(conditions['items_of_the_run'])} "
            f"with {conditions['workers']} worker process(es), at a load average (1 min) of "
            f"{conditions['load_average_1min_at_start']:.1f} at the start of the run.")


def _residual(check: dict[str, Any]) -> str:
    """The part of the end difference that the vortex core of Ptera explains, and what stays."""
    first = f"ours_te_{check['settings']['te_fractions'][0]:g}"
    stock = check["impulsive_differences"][f"{first}_against_ptera"]
    bare = check["impulsive_differences"][f"{first}_against_ptera_without_core"]
    steady = check["steady"]["ptera"]["lift_coefficient"]

    def end(name: str) -> float:
        return check["impulsive"][name]["lift_coefficient"][-1] / steady - 1.0

    return (
        f"At the end the lift of `{first}` is {_pct(stock['lift_end'])} from `ptera` and "
        f"{_pct(bare['lift_end'])} from `ptera_without_core`; the induced drag "
        f"{_pct(stock['induced_drag_end'])} and {_pct(bare['induced_drag_end'])}. The vortex "
        "core of Ptera explains most of the lift difference; a residual stays. At 20 chords "
        f"the lift of `ptera` is {_pct(end('ptera'))} from the steady lift of Ptera and that of "
        f"`ptera_without_core` {_pct(end('ptera_without_core'))}. Candidates for the residual, "
        "not measured: the loads of the trailing-edge ring (7d, Loads), the place of the first "
        "wake row, the first step, and the Squire term of the core that stays in the diagnostic "
        "run.")


def _crosscheck_section(record: dict[str, Any]) -> list[str]:
    lines = ["## 7. Cross-check with Ptera Software", ""]
    if "crosscheck" not in record:
        return [*lines, "Not run yet: `pixi run -e crosscheck crosscheck-ptera`.", ""]
    check = record["crosscheck"]
    settings = check["settings"]
    lines += [
        (f"Ptera Software {check['ptera_version']} (MIT; PyPI `pterasoftware`), an independent "
        "unsteady ring vortex lattice, in the development-only pixi environment `crosscheck`. "
        "Rectangular wing of aspect ratio 6, 8 x 16 rings of equal spacing in the two "
        "directions, no free tip width (ours with `tip_inset` 0, so that the two codes solve "
        "the same lattice), the camber line of a NACA 0012 (flat), chord 0.1 m, "
        f"6 m/s, `dt = c / (N U)`, incidence 4 degrees, a prescribed wake, Kutta-Joukowski "
        "loads. The lift is normal to the mean flight path, the induced drag along it (Ptera: "
        "`-forces_W[2]`, `-forces_W[0]`; ours: `lift_drag` with the mean velocity). Ours runs "
        f"at `te_fraction` {settings['te_fractions'][0]:g} (the value of the Ptera source) and "
        f"{settings['te_fractions'][1]:g} (our default). `ptera` uses the defaults of "
        "Ptera for its vortex core: the growth of the core uses the default kinematic "
        "viscosity of Ptera, 1.506e-5 m^2/s (air), with the water density of the case, so this "
        "run is not a water case. `ptera_without_core` is a diagnostic run of Ptera with "
        "its initial vortex core radius set to 1e-12 m (a wrapper of a private method) and "
        "`nu` 1e-12 m^2/s; the Squire term of the core growth stays; not the published code."),
        "",
        "### 7a. Steady",
        "",
        *_table(("Code", "CL", "CDi"),
                [[name, f"{values['lift_coefficient']:.6f}",
                  f"{values['induced_drag_coefficient']:.7f}"]
                 for name, values in check["steady"].items()]),
        "",
        "### 7b. Impulsive start, 20 chords",
        "",
    ]
    impulsive = check["impulsive"]
    travel = next(iter(impulsive.values()))["travel"]
    rows = [[name, quantity, *(f"{v:.5g}" for v in values[key])]
            for name, values in impulsive.items()
            for quantity, key in (("CL", "lift_coefficient"), ("CDi", "induced_drag_coefficient"))]
    lines += [*_table(("Run", "", *(f"U t / c = {x:g}" for x in travel)), rows), ""]
    rows = [[pair.replace("_against_", " against "),
             f"{_pct(d['lift_largest_after_1_chord'])} at {d['lift_largest_at_travel']:g}",
             _pct(d["lift_end"]),
             (f"{_pct(d['induced_drag_largest_after_1_chord'])} at "
             f"{d['induced_drag_largest_at_travel']:g}"), _pct(d["induced_drag_end"])]
            for pair, d in check["impulsive_differences"].items()]
    lines += [
        ("Ours over Ptera minus 1, at each step: the largest from 1 chord of travel (at U t / c) "
        "and at the end (20 chords):"),
        "",
        *_table(("Pair", "CL largest", "CL end", "CDi largest", "CDi end"), rows),
        "",
        _residual(check),
        "",
        "### 7c. Heave, k = 0.20",
        "",
        ("Wing position up `A sin(w t)`, `A = U tan(1 deg) / w`, about the mean incidence of 4 "
        "degrees, 3 periods, wake 30 chords (Ptera `max_wake_rows` 240). First harmonic of the "
        "lift over the last period; the phase is against `sin(w t)`. `_ptera_velocity`: our "
        "heave velocity is the backward difference of the Ptera positions (zero at the first "
        "step), the motion that Ptera sees."),
        "",
    ]
    heave = check["heave"]
    base = heave["ptera"]
    rows = [[name, f"{v['amplitude_n']:.4f} N", f"{v['phase_deg']:.3f} deg",
             _pct(v["amplitude_n"] / base["amplitude_n"] - 1.0),
             _deg(v["phase_deg"] - base["phase_deg"])] for name, v in heave.items()]
    lines += [*_table(("Run", "Amplitude", "Phase", "Amplitude from ptera",
                       "Phase from ptera"), rows), "", "### 7d. Differences of the schemes", ""]
    return lines + [f"- {sentence}" for sentence in check["scheme_differences"]] + [""]


_CORE_TEXT = (
    "The wake rings have the solid-body vortex core of `walree1999` §5.2 (design 19.15; "
    "`wake_core` 1, the default of `hs.Solve` and the practical value `delta_v = 1.0` of the "
    "source): at a point of another lifting part that is nearer to a wake segment than "
    "`delta_v / 2` times the size of its wake element, the velocity of the segment is the "
    "velocity at the point moved to the core radius, times `r / (core radius)`.")
"""Items 8, 9 and 11: what the wake core is, in one sentence with its source."""


def _default_wake_section(record: dict[str, Any]) -> list[str]:
    item = record["default_wake"]
    captive = item["captive"]
    names = (("two_spans", "2 lattice spans (the rule before the fix wave)"),
             ("default", "default"),
             ("long", f"{LONG_WAKE_M:g} m"))
    rows = [[label, f"{item[key]['wake_length_m']:.4g} m",
             *(f"{item[key][q]:.3f} ({_pct(item[key][q] / captive[q] - 1.0)})"
               for q in ("elevator_fz_n", "total_my_nm", "total_fz_n"))]
            for key, label in names]
    rows.append(["captive", "100 lattice spans, straight",
                 *(f"{captive[q]:.3f}" for q in ("elevator_fz_n", "total_my_nm", "total_fz_n"))])
    health = sorted({line for key, _ in names for line in item[key]["health"]})
    return [
        "## 8. Default wake length, reference boat",
        "",
        ("`hs.reference_boat()`, `hs.Solve` at dt 5 ms, 6 m/s (range 4 to 10), "
        "`hs.mesh`, surge 6 m/s and heave 0.1 m/s held. The last step of a `prescribed` run of "
        "1.5 s (9 m of travel) against the `captive` case, for three wake lengths: 2 times the "
        "largest span of the lattice of a lifting part (the rule before the fix wave), the "
        "default of `hs.Solve` (the distance along x from the foremost to the aftmost "
        "trailing edge plus 2 lattice spans; design "
        "9.3) and 8 m. Elevator Fz, total pitch moment My about the body origin and total Fz, "
        f"with the difference from `captive`. {_CORE_TEXT} Health of the runs: "
        f"{'; '.join(health) if health else 'none'}."),
        "",
        *_table(("Wake", "Length", "Elevator Fz (N)", "Total My (N m)", "Total Fz (N)"), rows),
        "",
    ]


def _wake_crossing_section(record: dict[str, Any]) -> list[str]:
    item = record["wake_crossing"]
    rows = [[label, f"{item[key]['wake_length_m']:.4g} m", part,
             f"{item[key][field]['amplitude_n']:.2f} N",
             f"{item[key][field]['largest_one_step_difference_n']:.2f} N",
             f"{item[key][field]['steps_above_2_percent']} of {item[key][field]['steps']}",
             "; ".join(item[key]["health"]) or "none"]
            for key, label in (("default", "default (reaches the elevator)"),
                               ("default" + NO_CORE_SUFFIX, "default, `wake_core` 0"),
                               ("short", "short (does not reach it)"))
            for part, field in (("elevator", "elevator_fz"), ("front foil", "front_foil_fz"))]
    mean, amplitude, frequency = CROSSING_HEAVE
    return [
        "## 9. A part in the wake of another part, reference boat",
        "",
        ("The elevator of the reference boat is in the plane of the trailing edge of the front "
        f"foil (z 0.45 m). Case: surge 6 m/s, heave `Sine({mean:g}, {amplitude:g}, "
        f"{frequency:g} Hz)`, 1.5 s, dt 5 ms, measured from {CROSSING_FROM_S:g} s. "
        f"{_CORE_TEXT} With `wake_core` 0 (no core, the law before design 19.15) a shed ring "
        "of the front foil that passes near a collocation point of the elevator gives a spike "
        "of the elevator load. `health` does not report a spike (a threshold for it has no "
        "source). The largest one-step difference is `|F[n] - (F[n - 1] + F[n + 1]) / 2|`; a "
        "smooth sine gives about `A (2 pi f dt)^2 / 2`. The steps before the measure, when the "
        "first wake rows reach the elevator (about 0.12 s), are not in it. The limit of 2 % of "
        "the amplitude is the measure of the record (design 19.10); it has no source."),
        "",
        *_table(("Wake", "Length", "Part", "Fz amplitude", "Largest one-step difference",
                 "Steps above 2 % of the amplitude", "Health"), rows),
        "",
    ]


def _spanwise_section(record: dict[str, Any]) -> list[str]:
    item = record["spanwise"]
    with_inset = item[f"{TIP_INSET:g}"]
    counts = sorted(with_inset, key=int)
    finest, second = counts[-1], counts[-2]
    reference = {key: 2.0 * with_inset[finest][key] - with_inset[second][key]
                 for key in ("lift_coefficient", "induced_drag_coefficient")}
    rows = [[inset, m, f"{values['lift_coefficient']:.6f}",
             f"{values['induced_drag_coefficient']:.7f}",
             _pct(values["lift_coefficient"] / reference["lift_coefficient"] - 1.0),
             _pct(values["induced_drag_coefficient"] / reference["induced_drag_coefficient"]
                  - 1.0)]
            for inset in sorted(item, key=float)
            for m, values in sorted(item[inset].items(), key=lambda pair: int(pair[0]))]
    rows.append(["reference", "1/M -> 0", f"{reference['lift_coefficient']:.6f}",
                 f"{reference['induced_drag_coefficient']:.7f}", "", ""])
    return [
        "## 10. Spanwise strip count",
        "",
        ("Rectangular wing of aspect ratio 6, 8 chordwise rings, captive at an incidence of 4 "
        "degrees (`lift_drag`, on the area 6 c^2), `hs.mesh`, with M strips of one width and "
        "the free tip width `tip_inset` (0: strips of one width up to the tips; "
        f"{TIP_INSET:g}: the layout of `walree1999` §2.5). The reference is the value "
        "extrapolated to 1/M -> 0, linear in 1/M from the two finest counts of the layout with "
        f"the free tip width (`2 v({finest}) - v({second})`; design 19.11, item 2, row 2; "
        "`walree1999` §3.2)."),
        "",
        *_table(("tip_inset", "M", "CL", "CDi", "CL from reference", "CDi from reference"),
                rows),
        "",
    ]


_LAYOUT_DECIMALS = {"Fx": 3, "drag": 3, "Fz": 2, "My": 3}
"""Item 11: the quantities of a craft and the decimals of their values on the page."""

LAYOUT_NO_CORE_TABLE = ("minipoc",)
"""Item 11a: the craft whose values with `NO_CORE` are a block of the table (the core changes
them, design 19.15); the page gives the change of each craft in a computed sentence."""


def _layout_values(record: dict[str, Any], name: str) -> dict[str, dict[str, float]]:
    """Item 11: for each factor of craft `name` (keys are the factors as text), the body x force
    Fx, the drag (the force along the onset flow, `lift_drag` with the velocity of the case of
    item 6), Fz and My."""
    speed = record["craft"][name.removesuffix(NO_CORE_SUFFIX)]["speed_ms"]
    incidence = record["settings"]["craft_incidence_rad"]
    velocity = np.array([speed * math.cos(incidence), 0.0, speed * math.sin(incidence), 0, 0, 0])
    values: dict[str, dict[str, float]] = {}
    for factor, case in record["layout"][name].items():
        wrench = case["total_wrench_body"]
        _, drag = lift_drag(np.array(wrench), velocity)
        values[factor] = {"Fx": wrench[0], "drag": float(drag), "Fz": wrench[2], "My": wrench[4]}
    return values


def _extrapolated(by_factor: dict[str, dict[str, float]]) -> dict[str, float]:
    """Item 11: the value of the two finest meshes, extrapolated with an assumed order of 2:
    `v8 + (v8 - v4) / 3` for each quantity (keys of `by_factor` are the factors as text)."""
    half, fine = (by_factor[f] for f in sorted(by_factor, key=int)[-2:])
    return {q: fine[q] + (fine[q] - half[q]) / 3.0 for q in fine}


def _differences(
    by_factor: dict[str, dict[str, float]], quantity: str
) -> tuple[list[float], list[float]]:
    """Item 11: the differences of `quantity` between successive factors (`v1 - v2`, `v2 - v4`,
    `v4 - v8`) and the ratios of two differences in a row."""
    values = [by_factor[f][quantity] for f in sorted(by_factor, key=int)]
    steps = [values[k] - values[k + 1] for k in range(len(values) - 1)]
    return steps, [steps[k] / steps[k + 1] for k in range(len(steps) - 1)]


def _in_order(steps: list[float], ratios: list[float]) -> bool:
    """True when the differences have one sign and each falls (each ratio is above 1)."""
    return all(step * steps[0] > 0.0 for step in steps) and all(ratio > 1.0 for ratio in ratios)


def _order_text(name: str, by_factor: dict[str, dict[str, float]]) -> str:
    """Item 11: what the differences of craft `name` show, in plain words."""
    found = {q: _differences(by_factor, q) for q in _LAYOUT_DECIMALS}
    good = [q for q, (steps, ratios) in found.items() if _in_order(steps, ratios)]
    bad = [q for q in found if q not in good]
    parts = []
    if good:
        ratios = [r for q in good for r in found[q][1]]
        parts.append(f"in order for {', '.join(good)} (the differences have one sign and fall, "
                     f"ratios {min(ratios):.1f} to {max(ratios):.1f})")
    if bad:
        parts.append(f"not in order for {', '.join(bad)} (the differences change sign or grow)")
    return f"{name}: " + "; ".join(parts)


def _change_text(record: dict[str, Any], name: str) -> str:
    """Item 11a: the change of the total wrench of craft `name` with `NO_CORE` from the values
    with `WAKE_CORE`, over the factors, in plain words: the largest relative difference of Fx,
    Fz and My, and the largest absolute difference of Fy and of Mx and Mz."""
    core = {f: np.array(case["total_wrench_body"]) for f, case in record["layout"][name].items()}
    plain = {f: np.array(case["total_wrench_body"])
             for f, case in record["layout"][name + NO_CORE_SUFFIX].items()}
    main = [0, 2, 4]
    relative = max(float(np.max(np.abs(plain[f][main] / core[f][main] - 1.0))) for f in core)
    side_force = max(abs(float(plain[f][1] - core[f][1])) for f in core)
    side_moment = max(float(np.max(np.abs(plain[f][[3, 5]] - core[f][[3, 5]]))) for f in core)
    return (f"{name}: Fx, Fz and My differ by at most {100.0 * relative:.2g} %, Fy by at most "
            f"{side_force:.2g} N, Mx and Mz by at most {side_moment:.2g} N m")


def _elevator_range(cases: dict[str, Any]) -> str:
    """Item 11b: the range of the elevator Fz of `cases` (the values of `layout_boat`)."""
    values = [case["elevator_fz_n"] for case in cases.values()]
    return f"{min(values):.2f} to {max(values):.2f} N"


def _layout_section(record: dict[str, Any]) -> list[str]:
    item = record["layout"]
    crafts = sorted(name for name, _ in CRAFT)
    rows: list[list[str]] = []
    order_rows: list[list[str]] = []
    notes: list[str] = []
    blocks = [(name, name) for name in crafts] + [
        (name + NO_CORE_SUFFIX, f"{name}, `wake_core` 0") for name in LAYOUT_NO_CORE_TABLE]
    for name, label in blocks:
        by_factor = _layout_values(record, name)
        limit = _extrapolated(by_factor)
        for k, factor in enumerate(sorted(by_factor, key=int)):
            values = by_factor[factor]
            rows.append([label if k == 0 else "", "saved plan" if factor == "1" else f"x {factor}",
                         str(item[name][factor]["rings"]),
                         *(f"{values[q]:.{d}f}" for q, d in _LAYOUT_DECIMALS.items()),
                         *(_pct(values[q] / limit[q] - 1.0) for q in _LAYOUT_DECIMALS),
                         ", ".join(item[name][factor]["failed_gates"]) or "none"])
        rows.append(["", "extrapolated", "",
                     *(f"{limit[q]:.{d}f}" for q, d in _LAYOUT_DECIMALS.items()),
                     "", "", "", "", ""])
        for k, quantity in enumerate(_LAYOUT_DECIMALS):
            steps, ratios = _differences(by_factor, quantity)
            digits = _LAYOUT_DECIMALS[quantity] + 1
            order_rows.append([label if k == 0 else "", quantity,
                               ", ".join(f"{step:+.{digits}f}" for step in steps),
                               ", ".join(f"{ratio:.2f}" for ratio in ratios),
                               "yes" if _in_order(steps, ratios) else "no"])
        notes.append(_order_text(label, by_factor))
    boat = item["reference_boat"]
    plain = item["reference_boat" + NO_CORE_SUFFIX]
    boat_rows = [[m, str(boat[m]["front_foil_strips"]), str(boat[m]["elevator_strips"]),
                  str(boat[m]["rings"]),
                  *(f"{case[q]:.2f}" for case in (boat[m], plain[m])
                    for q in ("front_foil_fz_n", "elevator_fz_n", "total_fz_n", "total_my_nm"))]
                 for m in sorted(boat, key=int)]
    front = {**item["reference_boat_front"], str(LAYOUT_BOAT_ELEVATOR_STRIPS):
             boat[str(LAYOUT_BOAT_ELEVATOR_STRIPS)]}
    front_plain = {**item["reference_boat_front" + NO_CORE_SUFFIX],
                   str(LAYOUT_BOAT_ELEVATOR_STRIPS): plain[str(LAYOUT_BOAT_ELEVATOR_STRIPS)]}
    counts = sorted(front, key=int)
    elevator_strips = sorted({front[n]["elevator_strips"] for n in counts})
    front_rows = [["Front foil strips", *(str(front[n]["front_foil_strips"]) for n in counts)],
                  ["Elevator Fz (N)", *(f"{front[n]['elevator_fz_n']:.2f}" for n in counts)],
                  ["Elevator Fz, `wake_core` 0 (N)",
                   *(f"{front_plain[n]['elevator_fz_n']:.2f}" for n in counts)]]
    return [
        "## 11. Strip layout of the craft",
        "",
        ("The craft of item 6 in the case of item 6, with the saved plan and with strips 2, 4 and "
        "8 times finer on each lifting part (`max_ring_aspect` divided and `least_strips` "
        "multiplied by the factor; the layout of design 19.13: ring edges at the hard points "
        "only, strips of one width between them, `least_strips` 16 on a foil). The mesh of the "
        "saved plan is `hs.mesh` (the gates pass); a finer mesh is `hs.mesh_unchecked`, and the "
        "last column gives its failed gates (mesh guards with no source). Total wrench in body "
        "axes (N, N m about the body origin). Fx is the body x force: the forward part of the "
        "lift less the induced drag, a small difference of two larger forces. The drag is the "
        "force along the onset flow (`lift_drag` with the velocity of the case), the induced "
        "drag. Each value is compared with the value of the two finest meshes, extrapolated "
        "with an assumed order of 2 (`v8 + (v8 - v4) / 3`); the table of differences below "
        f"shows if the record has that order. {_CORE_TEXT} Each case also runs with "
        "`wake_core` 0 (no core, the law before design 19.15)."),
        "",
        "### 11a. Saved craft",
        "",
        *_table(("Craft", "Strips", "Rings", "Fx", "Drag", "Fz", "My", "Fx from extrapolated",
                 "Drag from extrapolated", "Fz from extrapolated", "My from extrapolated",
                 "Failed gates"), rows),
        "",
        ("The change of the total wrench with `wake_core` 0 (the largest over the factors): "
        + "; ".join(_change_text(record, name) for name in crafts) + "."),
        "",
        ("The differences between successive meshes (`v1 - v2`, `v2 - v4`, `v4 - v8`) and the "
        "ratio of two differences in a row. A ratio of 4 is second order, 2 first order; a "
        "difference that changes sign or grows shows no order."),
        "",
        *_table(("Craft", "Quantity", "Differences", "Ratios", "In order"), order_rows),
        "",
        ("What the differences show: " + "; ".join(notes) + ". An extrapolated value is an "
        "estimate in each case: it holds only with ratios of 4 (the assumed order of 2). With "
        "ratios in order but below 4 the limit is farther from the finest mesh than the "
        "extrapolated value; where a craft is not in order, the record gives no limit. On the "
        "MiniPOC front foil the saved plan "
        "and x 2 use the short end rule at the flap ends near the tips (the free tip width is "
        "0.25 of a strip of the next segment) and x 4 and x 8 do not (the end segment is not "
        "short there and gets its own strips), so the four meshes of the MiniPOC are not one "
        "family."),
        "",
        "### 11b. Reference boat, strips of the two foils",
        "",
        ("`hs.reference_boat()`, `hs.Solve` (as items 8 and 9) with `least_strips` "
        f"M on the front foil and on the elevator, `hs.mesh`, captive at surge {BOAT_SPEED_MS:g} "
        "m/s (no heave), with the core and with `wake_core` 0. The wake of the front foil lies "
        "in the plane of the elevator (item 9). With no core, when a trailing leg of the front "
        "foil passes near a collocation point of the elevator, the elevator load changes. "
        "`walree1999` §2.5 asks that the element widths of a forward and an aft foil make their "
        "trailing vortex lines coincide when they lie in the same plane; the layout of design "
        "19.13 does not do this. Fz and My are in N and N m about the body origin."),
        "",
        *_table(("M", "Front foil strips", "Elevator strips", "Rings", "Front foil Fz",
                 "Elevator Fz", "Total Fz", "Total My", "Front foil Fz, `wake_core` 0",
                 "Elevator Fz, `wake_core` 0", "Total Fz, `wake_core` 0",
                 "Total My, `wake_core` 0"), boat_rows),
        "",
        (f"The elevator at {', '.join(str(n) for n in elevator_strips)} strips and the front "
        f"foil at {', '.join(counts)} strips (the column {LAYOUT_BOAT_ELEVATOR_STRIPS} is the "
        "case M = 16 of the table above):"),
        "",
        *_table(front_rows[0], front_rows[1:]),
        "",
        (f"The elevator Fz is {_elevator_range(boat)} with the core and "
        f"{_elevator_range(plain)} with `wake_core` 0 for "
        f"{', '.join(sorted(boat, key=int))} strips on the two foils; "
        f"{_elevator_range(front)} with the core and {_elevator_range(front_plain)} with "
        f"`wake_core` 0 for {', '.join(counts)} strips on the front foil."),
        "",
    ]


_JUNCTION_LABELS = {JUNCTION_RULE_C: "rule C", JUNCTION_WAKE_CORE_ONLY: "no junction core",
                    JUNCTION_NO_CORE: "`wake_core` 0"}
"""Item 12: the name of each variant on the page."""


def _fixed(value: float, decimals: int = 3, sign: bool = False) -> str:
    """`value` with `decimals` decimals (and its sign with `sign`); a value that rounds to zero
    has no sign."""
    text = f"{value:{'+' if sign else ''}.{decimals}f}"
    return text.lstrip("+-") if float(text) == 0.0 else text


def _mm(value_m: float) -> str:
    return f"{value_m * 1e3:.2f} mm"


def _z_range(low_high: list[float]) -> str:
    """Item 12: "z = a m to b m", or "z = a m" when the two are equal at 4 decimals."""
    low, high = (f"{value:.4f}" for value in low_high)
    return f"z = {low} m" if low == high else f"z = {low} m to {high} m"


def _pair_radius(line: dict[str, Any]) -> float:
    """Item 12: the smallest pair radius at the junction line of `_junction_line` (rule C,
    item 3: the smaller of the radii of the two segments)."""
    return min(line["strut_foot_radius_m"][0], line["foil_line_radius_m"][0])


def _gap_range(line: dict[str, Any]) -> tuple[float, float]:
    """Item 12: the smallest and the largest z distance from the strut foot to the middles of
    the foil segments on the junction line, in m."""
    low, high = line["foil_line_middle_z_m"]
    foot = line["strut_foot_z_m"]
    return low - foot, high - foot


_TEE_LABELS = {"flat": "flat T", "unequal": "unequal"}
"""Item 12a: the name of the shapes "flat" and "unequal" on the page (`_tee_label`)."""


def _tee_label(shape: str) -> str:
    """Item 12a: the name of a shape of `TEE_SHAPES` on the page."""
    if shape in _TEE_LABELS:
        return _TEE_LABELS[shape]
    return f"strut at {TEE_SHAPES[shape][2] * 1e3:+g} mm"


def _node_offset(line: dict[str, Any]) -> float:
    """Item 12a: the largest x distance in m from a node of the strut foot (inside the x range of
    the foil junction line) to the nearest node of the foil junction line, from `_junction_line`.
    0: the nodes of the two lines are in line."""
    foil = np.array(line["foil_line_node_x_m"])
    strut = np.array(line["strut_foot_node_x_m"])
    inside = strut[(strut >= foil.min() - 1e-9) & (strut <= foil.max() + 1e-9)]
    return float(np.max(np.min(np.abs(inside[:, None] - foil[None, :]), axis=1)))


def _check_value(case: dict[str, Any]) -> float | None:
    """Item 12: the largest part difference of the force check of `case` in percent, or None
    when there is no check."""
    check = case["force_check"]
    return None if check is None else 100.0 * check["difference"]


def _check_percent(case: dict[str, Any]) -> str:
    """Item 12: the largest part difference of the force check of `case` in percent, as text, or
    "no check"."""
    value = _check_value(case)
    return "no check" if value is None else f"{value:.2f} %"


def _check_cell(case: dict[str, Any]) -> str:
    """Item 12: the force check of `case` on the page: the largest part difference in percent
    and the part, or "no check"."""
    check = case["force_check"]
    if check is None:
        return "no check"
    return f"{100.0 * check['difference']:.2f} % ({check['part'].replace('_', ' ')})"


_CHECK_TEXT = (
    "The force check (design 19.19, decision 2; `force_check_differences` of the simulator): "
    "for each lifting part, the size of the difference between its near-field force across the "
    "flow and its free-stream force (`katz1991` §3.11, Eq. 3.113, summed over the strips as in "
    "§8.1.3, Eq. 8.19, on the circulation of the trailing edge), over the sum of the sizes of "
    "the free-stream forces of the parts. The "
    "column gives the largest part difference. The value is a diagnostic (design 19.21): it "
    "is not a load and not a test of a junction, no limit goes with it, and `Simulator.captive` "
    "gives no health line from it. The check is not exact for a part: the velocity that the "
    "other parts induce along the flow changes the force of a part. In part the difference is a "
    "real mutual force between two parts, so the value increases with the load and with a "
    "smaller distance between two parts (design 19.20).")


def _junction_tee_section(item: dict[str, Any]) -> list[str]:
    tee_cases = item["tee"]
    still, sway = (f"{v:g}" for v in TEE_SWAYS_MS)
    shapes = [shape for shape in TEE_SHAPES if shape in tee_cases]
    line = item["tee_line"]

    def gaps_of(shape: str) -> list[str]:
        return sorted(tee_cases[shape], key=float)

    def values(shape: str, gap: str, variant: str) -> dict[str, float]:
        case = tee_cases[shape][gap][variant]
        return {"foil_still": case[still]["parts"]["foil"][2],
                "foil": case[sway]["parts"]["foil"][2],
                "strut_fz": case[sway]["parts"]["strut"][2],
                "strut_fy": case[sway]["parts"]["strut"][1],
                "sum": case[sway]["total"][2], "sum_still": case[still]["total"][2]}

    def sum_change(shape: str, gap: str, variant: str) -> float:
        v = values(shape, gap, variant)
        return v["sum"] - v["sum_still"]

    rows = []
    for shape in shapes:
        for n, gap in enumerate(gaps_of(shape)):
            for k, variant in enumerate(JUNCTION_VARIANTS):
                v = values(shape, gap, variant)
                rows.append([_tee_label(shape) if n == 0 and k == 0 else "",
                             gap if k == 0 else "", _JUNCTION_LABELS[variant],
                             _fixed(v["foil_still"]), _fixed(v["foil"]),
                             _fixed(v["foil"] - v["foil_still"], sign=True),
                             _fixed(v["strut_fz"], sign=True), _fixed(v["strut_fy"]),
                             _fixed(v["sum"]), _fixed(v["sum"] - v["sum_still"], sign=True),
                             _check_cell(tee_cases[shape][gap][variant][sway])])
    gaps = gaps_of("flat")
    reference = values("flat", gaps[0], JUNCTION_RULE_C)
    with_gap = gaps[1:]
    rule_c = {gap: values("flat", gap, JUNCTION_RULE_C) for gap in with_gap}
    plain = {gap: values("flat", gap, JUNCTION_WAKE_CORE_ONLY) for gap in with_gap}
    change = reference["foil"] - reference["foil_still"]
    sum_moves = max(abs(values("flat", gap, JUNCTION_RULE_C)["sum"]
                        - values("flat", gap, JUNCTION_WAKE_CORE_ONLY)["sum"]) for gap in gaps)
    no_core_moves = max(abs(values("flat", gap, JUNCTION_RULE_C)["sum"]
                            - values("flat", gap, JUNCTION_NO_CORE)["sum"]) for gap in gaps)
    radius = {gap: _pair_radius(line["flat"][gap]) for gap in with_gap}
    # The foot snap (design 19.23, rule F) closes a gap: then the pair force is 0 and the part
    # of it that stays is not defined (None).
    stays = {gap: None if plain[gap]["strut_fz"] == reference["strut_fz"]
             else (rule_c[gap]["strut_fz"] - reference["strut_fz"])
             / (plain[gap]["strut_fz"] - reference["strut_fz"]) for gap in with_gap}
    squares = {gap: (float(gap) * 1e-3 / radius[gap]) ** 2 for gap in with_gap}
    first = line["flat"][gaps[0]]

    # The places of the strut: the flat T and the shapes of `TEE_PLACES_M`, from front to aft.
    places = sorted((shape for shape in shapes if shape == "flat" or shape.startswith("place_")),
                    key=lambda shape: -TEE_SHAPES[shape][2])
    place_gaps = sorted(set.intersection(*(set(gaps_of(shape)) for shape in places)), key=float)
    no_gap, gap = place_gaps[0], place_gaps[-1]
    offset = {shape: _node_offset(line[shape][no_gap]) for shape in places}

    def x_mm(shape: str) -> str:
        value = TEE_SHAPES[shape][2] * 1e3
        return "0" if value == 0.0 else f"{value:+g}"

    place_rows = [[x_mm(shape), f"{offset[shape] * 1e3:.2f}",
                   *(_fixed(sum_change(shape, g, variant), sign=True)
                     for g in (no_gap, gap) for variant in JUNCTION_VARIANTS)]
                  for shape in places]
    between = {shape: abs(sum_change(shape, no_gap, JUNCTION_RULE_C)
                          - sum_change(shape, no_gap, JUNCTION_WAKE_CORE_ONLY))
               for shape in places}
    worst = max(places, key=lambda shape: between[shape])
    in_line = [shape for shape in places if offset[shape] < 1e-9]
    out_of_line = [shape for shape in places if offset[shape] >= 1e-9]

    def from_no_gap(shape: str, variant: str) -> float:
        return abs(sum_change(shape, gap, variant) - sum_change(shape, no_gap, variant))

    def spread(variant: str) -> str:
        changes = [sum_change(shape, no_gap, variant) for shape in places]
        return f"{min(changes):+.3f} N to {max(changes):+.3f} N"

    def checks(variant: str) -> dict[str, float]:
        return {f"{_tee_label(shape)} ({g} mm)": value
                for shape in shapes for g in gaps_of(shape)
                if (value := _check_value(tee_cases[shape][g][variant][sway])) is not None}

    def check_range(variant: str) -> str:
        found = checks(variant)
        low, high = min(found, key=found.__getitem__), max(found, key=found.__getitem__)
        return f"{found[low]:.2f} % in {low} to {found[high]:.2f} % in {high}"

    def check_of(shape: str, g: str) -> str:
        return " | ".join(_check_percent(tee_cases[shape][g][variant][sway])
                          for variant in JUNCTION_VARIANTS)

    unequal = "unequal"
    unequal_text = "; ".join(
        f"{'no gap' if float(g) == 0.0 else g + ' mm'} "
        f"{sum_change(unequal, g, JUNCTION_RULE_C):+.3f} | "
        f"{sum_change(unequal, g, JUNCTION_WAKE_CORE_ONLY):+.3f} N"
        for g in gaps_of(unequal)) if unequal in shapes else ""
    shape_rows = [[_tee_label(shape), f"{TEE_SHAPES[shape][0]:g}", f"{TEE_SHAPES[shape][1]:g}",
                   f"{TEE_SHAPES[shape][2]:g}", ", ".join(gaps_of(shape))] for shape in shapes]
    snapped = all(value is None for value in stays.values())
    return [
        "### 12a. T-foils",
        "",
        ("The flat T of design 19.17, measure 2 (`tee` of the record script): foil NACA 0012, "
         "chord 0.1 m, span 0.8 m at z = 0.45 m, sections at y = -0.4, 0 and 0.4 m; strut NACA "
         "0012, chord 0.1 m, the same leading edge, from z = 0 to z = 0.45 m minus the gap (in "
         "the definition: the foot snap of design 19.23, rule F, moves the foot of a junction "
         "end onto the lattice of the foil, so a T with a gap has the mesh of the T with no "
         "gap); "
         f"`hs.Solve` with 4 chordwise rings on each part ({first['strips']['foil']}"
         f" strips on the foil, {first['strips']['strut']} on the strut, {first['rings']} rings), "
         "`hs.mesh_unchecked`. The other shapes change the chords (\"unequal\": the chords of the "
         "front junction of the reference boat) or the place of the strut along x (\"strut at "
         "x\": the flat T with the strut leading edge at x), so that the chordwise nodes of the "
         "strut foot can be at other x than the nodes of the foil on the junction line. All "
         "leading edges of the foil are at x = 0."),
        "",
        *_table(("Shape", "Foil chord (m)", "Strut chord (m)", "Strut leading edge x (m)",
                 "Gaps (mm)"), shape_rows),
        "",
        (f"Surge {BOAT_SPEED_MS:g} m/s, heave {TEE_HEAVE_MS:g} m/s, with no sway and with a sway "
         f"of {sway} m/s. With no gap the foot segments of the strut are on the junction line of "
         "the foil. In the flat T they are on the junction segments of the foil, and the "
         "lattice gives no velocity from one on the other (the cut-off of a point on a line): "
         "this case needs no rule and is the reference. Fz and Fy in N; the change is the value "
         "with the sway minus the value with no sway; the sum is the foil plus the strut."),
        "",
        *_table(("Shape", "Gap (mm)", "Variant", "Foil Fz, no sway", f"Foil Fz, sway {sway}",
                 "Change of the foil Fz", f"Strut Fz, sway {sway}", f"Strut Fy, sway {sway}",
                 f"Sum Fz, sway {sway}", "Change of the sum Fz", f"Force check, sway {sway}"),
                rows),
        "",
        (_CHECK_TEXT + f" At the sway of {sway} m/s (the gap in brackets), rule C | no junction "
         "core | `wake_core` 0: "
         + "; ".join(f"{_tee_label(shape)} ({g} mm) {check_of(shape, g)}"
                     for shape in ("flat", unequal) for g in gaps_of(shape))
         + ". Over all shapes and gaps: rule C " + check_range(JUNCTION_RULE_C)
         + "; no junction core " + check_range(JUNCTION_WAKE_CORE_ONLY) + "; `wake_core` 0 "
         + check_range(JUNCTION_NO_CORE) + "."),
        "",
        ("Flat T: with no gap and rule C the change of the foil Fz with the sway is "
         f"{change:+.3f} N. With a gap of " + " and ".join(f"{gap} mm" for gap in with_gap)
         + (" in the definition (the mesh has no gap: rule F)" if snapped else "")
         + ": with rule C the strut Fz is "
         + " and ".join(f"{rule_c[gap]['strut_fz']:+.3f} N" for gap in with_gap)
         + ", and the change of the foil Fz differs from that of no gap by "
         + " and ".join(f"{rule_c[gap]['foil'] - rule_c[gap]['foil_still'] - change:+.3f} N"
                        for gap in with_gap)
         + "; with no junction core the strut Fz is "
         + " and ".join(f"{plain[gap]['strut_fz']:+.3f} N" for gap in with_gap)
         + f". The sum Fz with the sway differs between rule C and no junction core by at most "
         f"{sum_moves:.3f} N over the gaps; with `wake_core` 0 the wake core is also off, and the "
         f"sum differs from rule C by at most {no_core_moves:.3f} N."),
        "",
        ("The places of the strut: the change of the sum Fz with the sway (N) against the x of "
         "the strut leading edge (mm), with no gap and with a gap of "
         f"{gap} mm. The node offset is the largest x distance from a node of the strut foot "
         "(inside the chord of the foil) to the nearest node of the foil junction line: 0 when "
         "the nodes of the two lines are in line."),
        "",
        *_table(("Strut leading edge x (mm)", "Node offset (mm)",
                 *(f"{'No gap' if float(g) == 0.0 else g + ' mm'}, {_JUNCTION_LABELS[variant]}"
                   for g in (no_gap, gap) for variant in JUNCTION_VARIANTS)), place_rows),
        "",
        ("With no gap, the change of the sum is " + spread(JUNCTION_RULE_C) + " with rule C and "
         + spread(JUNCTION_WAKE_CORE_ONLY) + " with no junction core over the places. Rule C and "
         f"no junction core differ by at most {between[worst]:.3f} N (strut at {x_mm(worst)} mm, "
         f"node offset {offset[worst] * 1e3:.2f} mm); where the nodes are in line (strut at "
         + " and ".join(f"{x_mm(shape)} mm" for shape in in_line) + ") by at most "
         f"{max(between[shape] for shape in in_line):.3f} N, and where they are not by at least "
         f"{min(between[shape] for shape in out_of_line):.3f} N. With a gap of {gap} mm the "
         "change of the sum differs from that of no gap at the same place by at most "
         f"{max(from_no_gap(shape, JUNCTION_RULE_C) for shape in places):.3f} N with rule C and "
         f"by up to {max(from_no_gap(shape, JUNCTION_WAKE_CORE_ONLY) for shape in places):.3f} N "
         "with no junction core. Unequal, rule C | no junction core: " + unequal_text
         + f"; with rule C {from_no_gap(unequal, JUNCTION_RULE_C):.3f} N between a gap of "
         f"{gap} mm and no gap. Design 19.18 gives the reading of these values."),
        "",
        (("Before the foot snap of design 19.23 (rule F) the mesh had the gap, and the limit "
          "of design 19.17 was: " if snapped else "The limit of design 19.17: ")
         + "rule C needs a gap that is small against the pair radius "
         "(the part of the pair force that stays goes as (gap / radius) squared: design 19.17, "
         "from the prototype; no source). Flat T, pair radius at the junction line (the smaller "
         "of the radius of the strut foot segments and of the foil segments on the line, at "
         "`wake_core` 1): "
         + ", ".join(f"{_mm(radius[gap])} at a gap of {gap} mm" for gap in with_gap)
         + ". The part of the strut Fz with no junction core that stays with rule C (each less "
         "the value of no gap) is "
         + " and ".join("not defined" if stays[gap] is None else f"{stays[gap]:.5f}"
                        for gap in with_gap) + "; (gap / radius) squared is "
         + " and ".join(f"{squares[gap]:.5f}" for gap in with_gap) + "."
         + (" Rule F closes the gap: the mesh of a T with a gap is the mesh of no gap, so there "
            "is no pair force of a gap, and the part that stays is not defined. The values of "
            "before the snap are in the record of design 19.20 (record item 12a: strut Fz "
            "+0.290 N with rule C and +49.963 N with no junction core at a gap of 2 mm)."
            if snapped else "")),
        "",
    ]


def _junction_boat_section(item: dict[str, Any]) -> list[str]:
    boat = item["boat"]
    sways = [f"{v:g}" for v in JUNCTION_SWAYS_MS]
    last = sways[-1]
    rows = []
    for mesh_name in ("default", "fine"):
        for k, variant in enumerate(JUNCTION_VARIANTS):
            for n, sway in enumerate(sways):
                case = boat[mesh_name][variant][sway]
                part, total = case["parts"], case["total"]
                rows.append([mesh_name if k == 0 and n == 0 else "",
                             _JUNCTION_LABELS[variant] if n == 0 else "", sway,
                             _fixed(part["front_foil"][2]), _fixed(part["front_strut"][1]),
                             _fixed(part["front_strut"][2], sign=True),
                             _fixed(part["elevator"][2]), _fixed(part["rudder"][1]),
                             _fixed(total[1]), _fixed(total[2]),
                             _fixed(total[4]), _fixed(total[5]), _check_cell(case)])

    def changes(mesh_name: str, variant: str) -> tuple[float, float]:
        cases = boat[mesh_name][variant]
        foil = cases[last]["parts"]["front_foil"][2] - cases["0"]["parts"]["front_foil"][2]
        strut = cases[last]["parts"]["front_strut"][2] - cases["0"]["parts"]["front_strut"][2]
        return foil, strut

    def pair_change(mesh_name: str, variant: str) -> str:
        foil, strut = changes(mesh_name, variant)
        return (f"{_JUNCTION_LABELS[variant]} {foil:+.3f} N, {strut:+.3f} N and "
                f"{foil + strut:+.3f} N")

    def sum_moves(mesh_name: str) -> float:
        return abs(sum(changes(mesh_name, JUNCTION_RULE_C))
                   - sum(changes(mesh_name, JUNCTION_WAKE_CORE_ONLY)))

    still = max(abs(a - b) for mesh_name in ("default", "fine")
                for name in boat[mesh_name][JUNCTION_RULE_C]["0"]["parts"]
                for a, b in zip(boat[mesh_name][JUNCTION_RULE_C]["0"]["parts"][name],
                                boat[mesh_name][JUNCTION_WAKE_CORE_ONLY]["0"]["parts"][name],
                                strict=True))
    line = item["boat_line"]
    front, aft = line["default"]["front"], line["default"]["aft"]
    low, high = _gap_range(front)
    strips = line["default"]["front"]["strips"]
    fine_strips = line["fine"]["front"]["strips"]
    return [
        "### 12b. Reference boat",
        "",
        ("`hs.reference_boat()` captive at surge "
         f"{BOAT_SPEED_MS:g} m/s with a sway of {', '.join(sways)} m/s. Plan \"default\": "
         f"`hs.Solve` ({strips['front_foil']} strips on a foil, "
         f"{strips['front_strut']} on a strut, {line['default']['front']['rings']} rings); plan "
         f"\"fine\": `least_strips` {fine_strips['front_foil']} on the two foils and "
         f"{fine_strips['front_strut']} on the two struts ({line['fine']['front']['rings']} "
         "rings); `hs.mesh`. The gap is in the definition: the front strut ends at z = "
         f"{front['strut_foot_z_m']:g} m, and the middles of the bound segments of the front "
         f"foil on the junction line are at {_z_range(front['foil_line_middle_z_m'])} (on the "
         "mean surface of the cambered root, "
         "over its full chord), so "
         f"the foot is {_mm(low)} to {_mm(high)} above them in the definition. The foot snap "
         "of design 19.23 (rule F) moves the foot onto the lattice of the foil: the middles of "
         "the chordwise bound segments of the strut foot strip on its free side are at "
         f"{_z_range(front['strut_foot_middle_z_m'])} (default plan). The rudder ends at z = "
         f"{aft['strut_foot_z_m']:g} m, and the middles of the elevator segments on its "
         f"junction line are at {_z_range(aft['foil_line_middle_z_m'])}. Pair radius at the front "
         f"junction: {_mm(_pair_radius(front))} (default), "
         f"{_mm(_pair_radius(line['fine']['front']))} (fine). Forces in N, moments in N m "
         "about the body origin."),
        "",
        *_table(("Plan", "Variant", "Sway (m/s)", "Front foil Fz", "Front strut Fy",
                 "Front strut Fz", "Elevator Fz", "Rudder Fy", "Total Fy", "Total Fz",
                 "Total My", "Total Mz", "Force check"), rows),
        "",
        ("With no sway the struts are in the plane of symmetry and carry no load: rule C and no "
         f"junction core differ by at most {still:.2g} N or N m in the wrench of a part. The "
         f"change with the sway of {last} m/s of the front foil Fz, of the front strut Fz and "
         "of the sum of the two: default plan "
         + "; ".join(pair_change("default", v) for v in JUNCTION_VARIANTS) + "; fine plan "
         + "; ".join(pair_change("fine", v) for v in JUNCTION_VARIANTS) + ". So the change "
         "of the sum of the front foil and the front strut differs between rule C and no "
         f"junction core by {sum_moves('default'):.3f} N (default) and "
         f"{sum_moves('fine'):.3f} N (fine). The front junction has the chords (0.14 m root, "
         "0.10 m strut) and the strut leading edge (10 mm aft of the root) of the shape "
         "\"unequal\" of 12a."),
        "",
        ("The variants \"no junction core\" and \"`wake_core` 0\" are controls of the code, "
         "not loads. On the cambered root the snapped foot is a fraction of a millimetre from "
         "the junction segments of the foil (the aft ring node of the foot is not snapped: it "
         "stays on the line of the last panel through the trailing-edge node), and with no "
         "core there the loads are very large (the values above; design 19.23: \"the snap "
         "needs rule C\"). \"No junction core\" has no public setting (`junction_core` 0 of "
         "the record script). A simulator with `wake_core=0.0` of `hs.Solve` on a mesh with "
         "junction records (`Mesh.junctions`) gives each captive and each prescribed result "
         "the health line \"wake_core 0 with a junction (<part> on <other>, ...): the loads at "
         "the junction have no core and are not valid (design 19.23)\"; the loads are "
         "computed as before."),
        "",
        ("The force check (the column; see 12a): the largest part difference with a sway of "
         + ", ".join(sways[1:]) + " m/s, rule C | no junction core | `wake_core` 0: "
         + "; ".join(f"{mesh_name} plan {s} m/s " + " | ".join(
             _check_percent(boat[mesh_name][v][s]) for v in JUNCTION_VARIANTS)
             for mesh_name in ("default", "fine") for s in sways[1:])
         + "."),
        "",
    ]


def _junction_strips_section(item: dict[str, Any]) -> list[str]:
    cases = item["strut_strips"]
    counts = sorted(cases, key=int)
    finest = cases[counts[-1]]
    rows = [[n, str(cases[n]["front_strut_strips"]), _fixed(cases[n]["front_strut_fy_n"]),
             _pct(cases[n]["front_strut_fy_n"] / finest["front_strut_fy_n"] - 1.0),
             str(cases[n]["rudder_strips"]), _fixed(cases[n]["rudder_fy_n"]),
             _pct(cases[n]["rudder_fy_n"] / finest["rudder_fy_n"] - 1.0)] for n in counts]
    return [
        "### 12c. Strips of the struts, reference boat",
        "",
        ("The plan \"default\" of 12b with `least_strips` "
         f"{', '.join(counts)} on the front strut and on the rudder ({STRUT_LEAST_STRIPS} is the "
         "default of rule B), "
         f"surge {BOAT_SPEED_MS:g} m/s and sway {JUNCTION_SWAYS_MS[-1]:g} m/s, rule C. Side force "
         f"Fy in N, and its difference from the value at `least_strips` {counts[-1]}."),
        "",
        *_table(("least_strips", "Front strut strips", "Front strut Fy",
                 f"From {counts[-1]}", "Rudder strips", "Rudder Fy", f"From {counts[-1]}"),
                rows),
        "",
    ]


def _hoerner_ratio() -> float:
    """Item 12d: `1 / (1 + k h / b)` (`hoerner1965` chapter VII, equation 18) with `k` =
    `HOERNER_K`, `h` = `TIP_PLATE_HEIGHT_M`, `b` = `TIP_PLATE_SPAN_M`."""
    return 1.0 / (1.0 + HOERNER_K * TIP_PLATE_HEIGHT_M / TIP_PLATE_SPAN_M)


def _junction_plates_section(item: dict[str, Any]) -> list[str]:
    plates = item["tip_plates"]
    (alone_strips, alone), = item["lone_wing"].items()

    def factor(case: dict[str, Any]) -> float:
        return case["drag_n"] / case["lift_n"] ** 2

    def plate_drag(case: dict[str, Any]) -> float:
        velocity = np.array([TIP_PLATE_SURGE_MS, 0.0, TIP_PLATE_HEAVE_MS])
        along = velocity / np.linalg.norm(velocity)
        return -sum(float(np.asarray(case["parts"][name][:3]) @ along)
                    for name in ("plate_port", "plate_stbd"))

    counts = sorted(plates, key=lambda key: int(key.split("_")[0]))
    hoerner = _hoerner_ratio()
    rows = []
    for key in counts:
        for k, variant in enumerate(TIP_PLATE_VARIANTS):
            case = plates[key][variant]
            rows.append([key.replace("_", " / ") if k == 0 else "",
                         _JUNCTION_LABELS[variant], _fixed(case["drag_n"]),
                         _fixed(case["lift_n"], 2), _fixed(plate_drag(case), sign=True),
                         f"{factor(case) / factor(alone):.4f}",
                         _pct(factor(case) / factor(alone) / hoerner - 1.0), _check_cell(case)])
    rows.append([f"{alone_strips} (wing alone)", "one part", _fixed(alone["drag_n"]),
                 _fixed(alone["lift_n"], 2), "", "1", "", _check_cell(alone)])
    moves = max(abs(plates[key][JUNCTION_RULE_C]["drag_n"]
                    - plates[key][JUNCTION_WAKE_CORE_ONLY]["drag_n"]) for key in counts)
    return [
        "### 12d. A wing between two tip plates",
        "",
        ("Design 19.19, measure 1 (`tip_plates` of the record script): a wing of span "
         f"{TIP_PLATE_SPAN_M:g} m, chord {CHORD_M:g} m, NACA 0012, at z = 0.45 m, between two "
         f"plates of {TIP_PLATE_HEIGHT_M:g} m (struts of chord {CHORD_M:g} m, NACA 0012, the wing "
         "at their middle); 4 chordwise rings on each part, `hs.mesh_unchecked`. Surge "
         f"{TIP_PLATE_SURGE_MS:g} m/s, heave {TIP_PLATE_HEAVE_MS:g} m/s. The drag is the force "
         "against the body velocity, the lift the size of the force across it (N); the plate "
         "drag is the drag of the two plates (a negative value is a thrust). The ratio is the "
         "drag over the lift squared, over that of the wing alone; `hoerner1965` chapter VII, "
         f"equation 18 gives `1 / (1 + k h / b)` = {hoerner:.4f} with `k` about {HOERNER_K:g} "
         f"and `h / b` = {TIP_PLATE_HEIGHT_M / TIP_PLATE_SPAN_M:.4f}. The comparison is a reading "
         "of the source: the equation takes the effective aspect ratio of the wing alone as `A` "
         "(design 19.20). Strips: wing / each plate."),
        "",
        *_table(("Strips", "Variant", "Drag", "Lift", "Plate drag", "Ratio",
                 "From hoerner1965", "Force check"), rows),
        "",
        ("The plates carry the tip vortex of the wing: a leading segment of a plate is half a "
         "strip from the end of the wing. Rule C acts at the load points of the chordwise bound "
         "segments only (design 19.19, decision 1), so the drag with rule C and with no "
         f"junction core differs by at most {moves:.2g} N."),
        "",
    ]


def _junction_section(record: dict[str, Any]) -> list[str]:
    item = record["junction"]
    return [
        "## 12. The junction of a strut and a foil",
        "",
        ("Design 19.17. The lattice has the foot of a strut and the junction line of its foil "
         "as two lines. With a gap between them, the bound rings of each part induce a velocity "
         "at the load points (the middles of the bound segments) of the other part, and the "
         "force of each part on the other goes as 1 / gap. The foot snap of design 19.23 (rule "
         "F) now moves each node of a junction end onto the lattice of the other part (and "
         "onto a node line of it when that line is near), so the meshes of this item have no "
         "gap at a junction end; a gap is in the definition only. Rule C, the junction core "
         "(design "
         "19.17, in the narrow form of design 19.19, decision 1; no source, the references "
         "are the flat T with no gap and the end-plate value of 12d): at the load point of a "
         "chordwise bound segment, a bound segment of a ring of another lifting part has the "
         "solid-body core of the wake core (`walree1999` §5.2), with the smaller of the radii of "
         "the two segments; the radius of a segment is `delta_v / 2` times the size of its ring "
         "across the segment. At the load point of a leading segment no bound segment has a "
         "core. The junction core acts at the load points only: the circulation does not "
         "change. `delta_v` is `hs.Solve.wake_core`. Each case of 12a and 12b has three "
         "variants: "
         "\"rule C\" (`wake_core` 1, the default: the wake core and the junction core); \"no "
         "junction core\" (the wake core and no junction core, the code before rule C: the "
         "captive solve of `Simulator.captive` with the loads at `junction_core` 0, which has "
         "no public setting); \"`wake_core` 0\" (neither core); 12d has the first two. "
         "Captive cases, dt 5 ms."),
        "",
        *_junction_tee_section(item),
        *_junction_boat_section(item),
        *_junction_strips_section(item),
        *_junction_plates_section(item),
    ]


_WAKE_SHAPE_LABELS = {
    "equal": "equal chords, flat", "ahead_flat": "strut 30 mm ahead, flat",
    "ahead_4412": "strut 30 mm ahead, NACA 4412", "behind_flat": "strut 30 mm behind, flat",
    "behind_4412": "strut 30 mm behind, NACA 4412"}
"""Item 13: the name of a shape of `JUNCTION_WAKE_SHAPES` on the page (the names of design
19.23)."""


def _wake_mesh_label(mesh_key: str) -> str:
    """Item 13: "16/8 x 4" for the mesh key "16_8_4"."""
    foil, strut, chordwise = mesh_key.split("_")
    return f"{foil}/{strut} x {chordwise}"


def _band_result(value: float) -> str:
    return "holds" if value <= JUNCTION_WAKE_BAND_N else "FAILS"


def _ratio_text(chordwise: int, end: int) -> str:
    """Item 13, page: the smallest and the largest value of the gate `step_ratio`
    (`gates.step_ratios`: U dt / mean trailing ring chord) at the end `end` (0 low, 1 high) of
    the speed range of the plan of each mesh (`tee` sets it to `BOAT_SPEED_RANGE_MS`), over the two
    parts of each mesh of `JUNCTION_WAKE_MESHES` with `chordwise` rings and each shape of
    `JUNCTION_WAKE_SHAPES`. The meshes are made again (`tee`): the record keeps the names of the
    failed gates only."""
    ratios = []
    for keywords in JUNCTION_WAKE_SHAPES.values():
        for foil_strips, strut_strips, rings in JUNCTION_WAKE_MESHES:
            if rings != chordwise:
                continue
            craft, mesh = tee(0.0, foil_strips=foil_strips, strut_strips=strut_strips,
                               chordwise=rings, **keywords)
            ratios += [step_ratios(mesh.of(part), mesh.solve)[end]
                       for part in craft.lifting_parts()]
    return f"{min(ratios):.4g} to {max(ratios):.4g}"


def _junction_wake_section(record: dict[str, Any]) -> list[str]:
    item = record["junction_wake"]
    values = junction_wake_values(item)
    bands = junction_wake_bands(item)
    sway = f"{JUNCTION_WAKE_SWAY_MS:g}"
    meshes = [junction_wake_mesh_key(*mesh) for mesh in JUNCTION_WAKE_MESHES]
    lines = [
        "## 13. The wakes at a junction",
        "",
        ("Design 19.23, rules D (the aft corners of the march on their node lines), E (one wake "
         "start at a junction, the patch along the other part) and F (the foot snap). The T of "
         "item 12a (`tee` of the record script) with no gap: \"equal chords\" is the flat T; "
         "\"strut 30 mm ahead\" has a foil chord of 0.14 m and the strut leading edge 10 mm aft "
         "of that of the foil; \"strut 30 mm behind\" has a strut chord of 0.13 m; \"NACA 4412\" "
         "is the same with a NACA 4412 foil and the strut foot defined at z = 0.444 m, 6 mm "
         "above the chord line of the foil (rule F puts it on the foil). Meshes: foil strips / "
         "strut strips x chordwise rings on the two parts, `hs.mesh_unchecked`. Surge "
         f"{BOAT_SPEED_MS:g} m/s, heave {TEE_HEAVE_MS:g} m/s, with no sway and with a sway of "
         f"{sway} m/s; dFz is the change of the total Fz with the sway (N). Captive: the solve "
         "of `Simulator.captive`; the far field is the sum over the parts of the free-stream "
         "force (`katz1991` §3.11, Eq. 3.113, summed as §8.1.3, Eq. 8.19) on the circulation "
         "that each strip sheds, from the start corners of its wake. March: "
         f"`Simulator.prescribed` of {JUNCTION_WAKE_DURATION_S:g} s from rest, dt "
         f"{BOAT_DT_S * 1e3:g} ms, `wake_length_m` {JUNCTION_WAKE_LENGTH_M:g}, the last step. "
         "\"Loads\" is the total of the loads (the near field). The strut Fy and Fz and the sum "
         f"are of the captive case with the sway. The sum is that of design 19.23, cause 1 "
         "(m^2/s): the circulation of the trailing-edge ring of the strut foot strip plus the "
         "jump of the foil circulation across the junction line; the lattice does not make it "
         "0. The prototype column is the captive far-field dFz of the prototype of design 19.23 "
         "(its foot snap on the cambered foil is not that of the code)."),
        "",
    ]
    for letter, shape in zip("abcde", JUNCTION_WAKE_SHAPES, strict=True):
        if shape not in values:
            continue
        label = _WAKE_SHAPE_LABELS[shape]
        rows = []
        for n, key in enumerate(meshes):
            v = values[shape][key]
            captive = item[shape][key]["captive"]
            rows.append([_wake_mesh_label(key), str(captive["rings"]),
                         str(captive[sway]["patch_triangles"]), _fixed(v["far"], sign=True),
                         f"{JUNCTION_WAKE_PROTOTYPE_N[shape][n]:+.2f}",
                         _fixed(v["loads"], sign=True), _fixed(v["march"], sign=True),
                         _fixed(v["march"] - v["loads"], sign=True), _fixed(v["strut_fy"]),
                         _fixed(v["strut_fz"], sign=True), f"{v['sum']:+.4f}"])
        lines += [
            f"### 13{letter}. {label[0].upper()}{label[1:]}",
            "",
            *_table(("Mesh", "Rings", "Patch triangles", "Captive dFz, far field",
                     "Prototype, far field", "Captive dFz, loads", "March dFz, loads",
                     "March minus captive", f"Strut Fy, sway {sway}",
                     f"Strut Fz, sway {sway}", "Sum of cause 1"), rows),
            "",
        ]
    band_rows = []
    for shape in JUNCTION_WAKE_SHAPES:
        if shape not in bands:
            continue
        band = bands[shape]
        worst_mesh, worst = band["band_2"]
        band_rows.append([_WAKE_SHAPE_LABELS[shape], f"{band['band_1']:.3f}",
                          _band_result(band["band_1"]),
                          f"{worst:.3f} ({_wake_mesh_label(worst_mesh)})", _band_result(worst),
                          f"{band['band_3']:.3f}", _band_result(band["band_3"])])
    failed = [row[0] for row in band_rows if "FAILS" in row]
    finest_worst = sum(band["band_2"][0] == meshes[-1] for band in bands.values())
    health = sorted({line for meshes_of in item.values() for case in meshes_of.values()
                     for march in case["march"].values() for line in march["health"]})
    gates = sorted({f"{gate} ({_wake_mesh_label(key)})" for meshes_of in item.values()
                    for key, case in meshes_of.items()
                    for gate in case["captive"]["failed_gates"]})
    low_ms, high_ms = BOAT_SPEED_RANGE_MS
    lines += [
        "### 13f. The bands",
        "",
        ("The bands of design 19.23 (hard, first settings with no source, "
         f"{JUNCTION_WAKE_BAND_N:g} N each): band 1, for each shape the largest minus the "
         "smallest captive far-field dFz over the four meshes; band 2, for each shape and mesh "
         "the size of the march dFz minus the captive dFz, both from the loads (the table gives "
         "the largest over the meshes and its mesh); band 3, for each shape the largest minus "
         "the smallest march dFz over the four meshes. Values in N. "
         "`tests/validation/test_junction.py` checks the three bands on this record."),
        "",
        *_table(("Shape", "Band 1", "Result", "Band 2, largest", "Result", "Band 3", "Result"),
                band_rows),
        "",
        ("Each band holds for each shape." if not failed else
         "A band fails for: " + ", ".join(failed) + ". The band is not changed and the code is "
         "not tuned (design 19.24)."),
        "",
        ("Health of the marches: " + ("none" if not health else "; ".join(health))
         + ". Gates that fail on a mesh of the item (`hs.mesh_unchecked`; each shape): "
         + ("none" if not gates else ", ".join(gates))
         + (". The gate `step_ratio` (design 19.3) asks for U dt / trailing ring chord from 0.5 "
            f"to 2 at {low_ms:g} and {high_ms:g} m/s (dt {BOAT_DT_S * 1e3:g} ms). On the five "
            f"shapes with 8 chordwise rings it is {_ratio_text(8, 1)} at {high_ms:g} m/s "
            f"(from {_ratio_text(8, 0)} at {low_ms:g} m/s), so these meshes "
            f"fail at {high_ms:g} m/s only; with 4 chordwise rings it is "
            f"{_ratio_text(4, 1)} at {high_ms:g} m/s. Band 2 has its "
            f"largest value on the finest mesh for {finest_worst} of the {len(bands)} shapes."
            if gates else ".")),
        "",
    ]
    return lines


ENGINE_RUN_BAND = 1e-4
ENGINE_RESIDUAL_BAND = 1e-5
"""Item 14, page: `RUN_BAND` and `RESIDUAL_BAND` of `hydrosandbox.solver.device.compare` (the
page is made with no import of the device package; `test_reference_script.py` checks the two
values)."""

_PHASES = ("geometry", "patch", "wake", "matrix", "right side", "solve", "loads", "commit")


def _lines_cell(lines: list[str]) -> str:
    return "none" if not lines else "; ".join(f"`{line}`" for line in lines)


def _engine_band(case: dict[str, Any]) -> str:
    """Item 14, page: the result of the run band and the residual band of a case."""
    holds = (case["force"] <= ENGINE_RUN_BAND and case["moment"] <= ENGINE_RUN_BAND
             and case["residual"] <= ENGINE_RESIDUAL_BAND)
    if case["band"] == "no_core":
        return "not asked (rulings P6, P13): " + ("holds" if holds else "outside")
    if case["band"] == "limit":
        return "the engines agree in the bands: " + ("yes" if holds else "NO")
    return "holds" if holds else "FAILS"


def _limit_row(name: str, case: dict[str, Any]) -> list[str]:
    """Item 14, page: the row of a limit case (`engine_limit`)."""
    inside = "force" in case
    return [name, f"{case['signed_deg']:.1f}", case["limit"],
            f"{case['reference_force_n']:.4g}", f"{case['warp_force_n']:.4g}",
            f"{case['normal_force_n']:.4g}", f"{case['reference_force_ratio']:.3g}",
            f"{case['warp_force_ratio']:.3g}", f"{case['reference_moment_nm']:.4g}",
            f"{case['warp_moment_nm']:.4g}", f"{case['residual']:.2e}", str(case["solve_runs"]),
            _lines_cell(case["reference_health"]), _lines_cell(case["warp_health"]),
            f"{case['force']:.2e}" if inside else "not valid",
            f"{case['moment']:.2e}" if inside else "not valid",
            _engine_band(case) if inside else "past 95 deg: the loads have no value"]


def _engines_section(record: dict[str, Any]) -> list[str]:
    item = record["engines"]
    settings, timing, crafts = item["settings"], item["timing"], item["crafts"]

    def row(name: str, case: dict[str, Any], *extra: str) -> list[str]:
        return [name, case["craft"], f"{case['force']:.2e}", f"{case['moment']:.2e}",
                f"{case['force_scale_n']:.4g}", f"{case['moment_scale_nm']:.4g}",
                f"{case['residual']:.2e}", *extra, _lines_cell(case["device_lines"]),
                "yes" if case["other_lines_equal"] else "NO", _engine_band(case)]

    columns = ("Force", "Moment", "Force scale (N)", "Moment scale (N m)", "Residual")
    tail = ("Device lines", "Other lines equal", "Band")
    marches = [row(name, case) for name, case in item["march"].items()]
    captive = [row(name + (" (*)" if case["past_servo"] else ""), case, str(case["solve_runs"]))
               for name, case in item["captive"].items() if case["band"] != "limit"]
    limit = [_limit_row(name, case) for name, case in item["captive"].items()
             if case["band"] == "limit"]
    past = [float(f"{case['reference_force_ratio']:.2g}") for case in item["captive"].values()
            if case["band"] == "limit" and case["limit"] == "past"]
    failed = [name for name, case in [*item["march"].items(), *item["captive"].items()]
              if "force" in case and _engine_band(case).endswith("FAILS")]
    surge, heave, sway = settings["tee_motion_ms"]
    lines = [
        "## 14. The two engines",
        "",
        ("Design 19.27 (\"Bands\", \"Record\"). Each case runs through `hs.build` with the engine "
         "`\"reference\"` (fp64 NumPy on the host, the oracle) and with the engine `\"warp\"` "
         "(fp32 on the GPU): the marches of `tests/solver/device/runs.py` "
         f"({settings['steps']} steps each) and the captive cases of "
         "`tests/solver/device/test_captive.py` (`CAPTIVE`). The craft: the reference boat with "
         "the default plan, the saved MiniPOC at "
         f"{settings['minipoc_ms']:g} m/s with an incidence of 2 deg, and the five T shapes of "
         "the proof probe of design 19.25 with no gap at "
         f"{_wake_mesh_label('_'.join(str(n) for n in settings['tee_mesh']))} (surge {surge:g}, "
         f"heave {heave:g}, sway {sway:g} m/s); the solve of the mesh (`mesh.solve`) with "
         "the engine of the run. Force (moment) is the largest difference of a force (moment) "
         "component of a part, over all steps of a march, over the largest part force (moment) "
         "magnitude of "
         "the reference (the scale columns). Residual is the largest relative residual "
         "|b - A x| / |b| of the solve on the GPU (each step of a march; the last run of a "
         "captive case). Device lines are the health lines of the GPU result that the "
         "reference result does not have; \"other lines equal\" says whether its other lines "
         "are those of the reference. The bands (design 19.27; hard, no source): "
         f"{ENGINE_RUN_BAND:g} for the force and the moment, {ENGINE_RESIDUAL_BAND:g} for the "
         "residual. `tests/validation/test_engines.py` checks "
         "the bands on this record."),
        "",
        "### 14a. Marches",
        "",
        *_table(("Run", "Craft", *columns, *tail), marches),
        "",
        ("`boat short wake` has `wake_core` 0 (a wake of 0.6 m): the reference gives the line "
         "of `junction_without_core` (this state is not valid), and rulings P6 and P13 of plan "
         "2026-11-24-stage2b-warp-engine do not ask the run band of it (the welded foot of the "
         "front strut is 4.2e-6 m from the foil line, and with no core the fp32 positions change "
         "the velocity there). This state is not supported (ruling of Denis, 2026-11-27, design "
         "19.35): no test asks the run band of it, and `test_device_runs.py` keeps a guard on "
         "the size of the known difference (force 1.70e-3, moment 1.66e-3 of the largest part "
         "force and moment)."),
        "",
        "### 14b. Captive cases",
        "",
        *_table(("Case", "Craft", *columns, "Solve runs", *tail), captive),
        "",
        ("(*) `Simulator.captive` refuses an angle outside the limits of its servo, and 15 deg is "
         "outside the limits of the rake joints (boat 0.26 rad, MiniPOC -4 to 10 deg). These "
         "cases run on the engine of the simulator with the body velocities that "
         "`Simulator.captive` makes (the call after its checks), as in the device tests."),
        "",
        ("Each band holds for each march and captive case that asks it." if not failed else
         "A band fails for: " + ", ".join(failed) + ". The band is not changed and the code is "
         "not tuned."),
        "",
        "### 14c. A flow near and past 90 deg from the chord of a part (design 19.29)",
        "",
        ("The wake of the lattice leaves the trailing edge. When the flow is more than 90 deg "
         "from the chord of a part, with its joint angle counted with its sign, the part moves "
         "trailing edge first and is outside the lattice model: the simulator gives the health "
         "line \"flow from the trailing edge of <parts>: outside the lattice model\" on the two "
         "engines, in a captive case and for each run of such steps of a march (design 19.29). "
         "The record has captive cases only. The cases: the reference boat at "
         f"{settings['limit_speed_ms']:g} m/s with a leeway (sway to port) and the aft yaw joint "
         "at an angle (0.35 rad is its servo limit). The signed angle is the leeway plus the "
         f"yaw angle, the angle at the aft parts. Below {settings['inside_deg']:g} deg the two "
         f"engines still agree in the bands. Above {settings['past_deg']:g} deg the loads have "
         f"no value: the largest part force of the reference is {min(past):,.0f} to "
         f"{max(past):,.0f} times the normal force in the cases below (the probe of the "
         "controller, `controller/limit_probe.log` of the run records of the Warp plan, gives "
         "up to 5.4e4 with the yaw joint at +0.2 rad and a signed angle of 100.5 deg), and the "
         "GPU result has the solve-residual line too, after "
         f"{settings['captive_solves']} runs of the solve. The record gives no difference of "
         "two such results (\"not valid\"). Normal force: the largest part force of the "
         "reference at the same leeway with no joint angle; the ratios are the largest part "
         "force of each engine over it."),
        "",
        ("A prescribed march past 90 deg (not in the record; design 19.28, \"Limits\"): the "
         "loads grow step by step (at 95.1 deg the largest part force is 3.9e21 N after 80 "
         "steps), and a GPU march stops with a fault when its fp32 values overflow (at 100.1 "
         "and 105.1 deg, at steps 33 and 38). Each such step has the line of the simulator."),
        "",
        *_table(("Case", "Signed angle (deg)", "Limit", "Largest force, reference (N)",
                 "Largest force, GPU (N)", "Normal force (N)", "Ratio, reference",
                 "Ratio, GPU", "Largest moment, reference (N m)", "Largest moment, GPU (N m)",
                 "Residual", "Solve runs", "Reference lines", "GPU lines", "Force", "Moment",
                 "Result"), limit),
        "",
        "### 14d. The test solve of a GPU build",
        "",
        ("`Simulator.fp32_difference` (design 19.27, decision 14; the case of ruling P22: the "
         "reference speed of the plan, an incidence and a leeway of 2 deg): the largest "
         "difference of the circulation over its largest value. Above 2e-05 each result of the "
         "simulator gets a health line. Wake rows: the rows of the wake buffer of the GPU "
         "engine (decision 6)."),
        "",
        *_table(("Craft", "Rings", "Strips", "dt (ms)", "Wake rows", "fp32_difference"),
                [[name, str(c["rings"]), str(c["strips"]), f"{c['dt_s'] * 1e3:g}",
                  str(c["wake_rows"]), f"{c['fp32_difference']:.2e}"]
                 for name, c in crafts.items()]),
        "",
    ]
    speeds = [f"{speed:g}" for speed in settings["timing_speeds_ms"]]
    step_rows, phase_rows = [], []
    for craft, by_speed in timing["step"].items():
        for speed in speeds:
            case, health = by_speed[speed], crafts[craft]["timing_health"][speed]
            phases = case["phases_ms"]
            said = ("none" if not health["lines"] else
                    f"{health['steps_with_lines']} steps: " + _lines_cell(health["lines"]))
            step_rows.append([craft, speed, f"{case['p50_ms']:.3f}", f"{case['p99_ms']:.3f}",
                              f"{case['mean_ms']:.3f}", said])
            phase_rows.append([craft, speed, *(f"{phases[name]:.3f}" for name in _PHASES),
                               f"{sum(phases[name] for name in _PHASES):.3f}",
                               f"{phases['graph']:.3f}", f"{phases['write inputs']:.3f}",
                               f"{phases['poses']:.3f}", f"{phases['read output']:.3f}"])
    other_rows = [[craft, f"{timing['captive'][craft]['one_run']['p50_ms']:.3f}",
                   f"{timing['captive'][craft]['two_runs']['p50_ms']:.3f}",
                   f"{timing['build'][craft]['warp_ms']:.1f}",
                   f"{timing['build'][craft]['reference_ms']:.1f}"]
                  for craft in timing["captive"]]
    lines += [
        "### 14e. The flow-step time on the GPU",
        "",
        ("Ring wake, no particle wake, no image; no pass value (the pass value of design 19.1, "
         "4 ms, is for the step with the particle wake and the image). A state of the machine: "
         f"{timing['device']}, Warp {timing['warp']}, shared with the desktop; before the "
         f"times `nvidia-smi` gave {timing['gpu_before']}, after them {timing['gpu_after']}; "
         f"load average (1 min) {timing['load_average_1min_before']:.1f} at the start. The "
         "case: constant body velocities, the surge of the table, a sway of "
         f"{settings['timing_sway_ms']:g} m/s and a heave of {settings['timing_heave_ms']:g} "
         "m/s, no angle, `free_wake_m=None` of `hs.Solve` with the other fields at their "
         "defaults; the speed range of the plan: "
         + ", ".join(f"{craft} {crafts[craft]['speed_range_ms'][0]:g} to "
                     f"{crafts[craft]['speed_range_ms'][1]:g} m/s" for craft in timing["step"])
         + " (below it the wake buffer is full and drops its oldest row, design 19.27, decision "
         "6). The step is `DeviceEngine.step`: the inputs written "
         "from the host, the graph of the step, the read of the output, which waits for the "
         "device. p50, p99 and mean of the wall time of "
         f"{settings['timed_steps']} steps after {settings['warm_steps']} steps (ms); the health "
         "column gives the lines of the run."),
        "",
        *_table(("Craft", "Surge (m/s)", "Step p50", "Step p99", "Step mean", "Health"),
                step_rows),
        "",
        ("Each phase column is the median of "
         f"{settings['repeats']} launches of one phase alone, in its own graph, with a device "
         "synchronisation, on the state after "
         f"{settings['phase_step']} steps with the inputs of the next step (ms). \"matrix\" has "
         "the columns of the junction patch, \"loads\" the rate of the circulation, \"commit\" "
         "the fault flag and the packed output. \"sum\" is the sum of the eight phases; "
         "\"graph\" is the graph of the whole step. The host part of a step: \"write inputs\" "
         "(`write_inputs`: the poses of one step from the frame tree in fp64 and nine copies to "
         "the device), \"poses\" (the frame tree alone), \"read output\" (one copy from the "
         "device). These values are from before design 2026-12-07-step-time. Since its lever H2, "
         "`write_inputs` puts the values in one pinned host array and the graph copies it to the "
         "device, and the read of the output is a synchronize, then the pinned output that the "
         "graph wrote into a new fp64 array (as `DeviceEngine.step`). The next run of this item "
         "measures that."),
        "",
        *_table(("Craft", "Surge (m/s)", *_PHASES, "sum", "graph", "write inputs", "poses",
                 "read output"), phase_rows),
        "",
        ("A captive solve (`DeviceEngine.captive`, the whole call with the reads of the output "
         f"and the fields; the median of {settings['repeats']} calls) with 1 run of the solve "
         "(surge 6, sway 0.5, heave 0.2 m/s) and with 2 runs (a beam flow of 6 m/s at the "
         "level of the engine: `hs.Captive` refuses a surge of 0), and a build (`hs.build`, the "
         f"median of {settings['builds']} builds after one; a GPU build solves the test case "
         "on the two engines) (ms):"),
        "",
        *_table(("Craft", "Captive, 1 run", "Captive, 2 runs", "Build, warp",
                 "Build, reference"), other_rows),
        "",
    ]
    return lines


FREE_PROTOTYPE: dict[str, tuple[str, str]] = {
    "boat_sheet": ("0.6", "28.7"), "boat_elevator": ("75.77", "72.81 (-3.9 %)"),
    "boat_front": ("-594.90", "-594.77"), "boat_x2": ("+1.0 %", "-0.1 %"),
    "kitefoil_stabiliser": ("72.20", "77.03 (+6.7 %)"), "kitefoil_sheet": ("-26.6", "+2.0"),
    "minipoc_elevator": ("-18.30", "-18.32"), "minipoc_sheet": ("-13.1", "+22.2 (-10 to +45)"),
    "heave_2_amplitude": ("132.3", "128.6 (-2.8 %), phase +0.5 deg"),
    "heave_6_roughness": ("3.1", "5.7 (amplitude 122)")}
FREE_PROTOTYPE_KITEFOIL_MS = 6.0
"""Item 15, page: the values of the prototype in the table "What the prototype measured" of
design 19.31 (today, free). The prototype freed the nodes for 1.2 m behind each trailing edge
(not rule 3), and ran the kitefoil at `FREE_PROTOTYPE_KITEFOIL_MS` only: a kitefoil row at
another speed has no prototype value ("—")."""


def _sheet_text(sheet: dict[str, Any]) -> str:
    return (f"{sheet['mean_mm']:+.1f} ({sheet['min_mm']:+.1f} to {sheet['max_mm']:+.1f}, "
            f"{sheet['lines']} lines)")


def _change(new: float, old: float) -> str:
    return f"{new:.2f} ({_pct(new / old - 1.0)})"


def _speed_text(value: float | None) -> str:
    return "no free node" if value is None else f"{value:.3f}"


def _free_wake_section(record: dict[str, Any]) -> list[str]:
    item = record["free_wake"]
    settings, craft, wing = item["settings"], item["craft"], item["wing"]
    default = _free_key(settings["default_m"])
    proto = FREE_PROTOTYPE

    def pair(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
        return craft[name]["none"], craft[name][default]

    boat_none, boat_free = pair("boat")
    x2_none, x2_free = pair("boat_x2")
    rows = [
        ["Boat 6 m/s: height of the front sheet below the elevator (mm)",
         _sheet_text(boat_none["sheet"]["elevator"]), _sheet_text(boat_free["sheet"]["elevator"]),
         *proto["boat_sheet"]],
        ["Boat: elevator Fz (N)", f"{boat_none['fz_n']['elevator']:.2f}",
         _change(boat_free["fz_n"]["elevator"], boat_none["fz_n"]["elevator"]),
         *proto["boat_elevator"]],
        ["Boat: front foil Fz (N)", f"{boat_none['fz_n']['front_foil']:.2f}",
         f"{boat_free['fz_n']['front_foil']:.2f}", *proto["boat_front"]],
        ["Boat, mesh x2: change of the elevator Fz",
         _pct(x2_none["fz_n"]["elevator"] / boat_none["fz_n"]["elevator"] - 1.0),
         _pct(x2_free["fz_n"]["elevator"] / boat_free["fz_n"]["elevator"] - 1.0),
         *proto["boat_x2"]],
    ]
    for speed in settings["craft"]:
        if not speed.startswith("kitefoil_"):
            continue
        k_none, k_free = pair(speed)
        label = f"Kitefoil {speed.split('_')[1]} m/s, 2 deg"
        of_prototype = float(speed.split("_")[1]) == FREE_PROTOTYPE_KITEFOIL_MS
        rows += [
            [f"{label}: stabiliser Fz (N)", f"{k_none['fz_n']['stabiliser']:.2f}",
             _change(k_free["fz_n"]["stabiliser"], k_none["fz_n"]["stabiliser"]),
             *(proto["kitefoil_stabiliser"] if of_prototype else ("—", "—"))],
            [f"{label}: height of the front sheet at the stabiliser (mm)",
             _sheet_text(k_none["sheet"]["stabiliser"]),
             _sheet_text(k_free["sheet"]["stabiliser"]),
             *(proto["kitefoil_sheet"] if of_prototype else ("—", "—"))]]
    m_none, m_free = pair("minipoc")
    for side in ("elevator_port", "elevator_stbd"):
        rows += [
            [f"MiniPOC 8 m/s, 2 deg: {side} Fz (N), not settled (design 19.31)",
             f"{m_none['fz_n'][side]:.2f}", f"{m_free['fz_n'][side]:.2f}",
             *proto["minipoc_elevator"]],
            [f"MiniPOC: height of the front sheet at {side} (mm)",
             _sheet_text(m_none["sheet"][side]), _sheet_text(m_free["sheet"][side]),
             *proto["minipoc_sheet"]]]
    speed_rows = [[name, str(craft[name][default]["steps"]),
                   _speed_text(craft[name][default]["node_speed_ms"]),
                   _speed_text(craft[name][default]["node_speed_last_ms"]),
                   _lines_cell(craft[name][default]["health"]),
                   _lines_cell(craft[name]["none"]["health"])]
                  for name in settings["craft"]]
    heave_rows = []
    for amplitude, frequency in settings["heaves"]:
        hertz = f"{frequency:g}"
        none, free = item["heave"][hertz]["none"], item["heave"][hertz][default]
        phase = f"{free['phase_deg'] - none['phase_deg']:+.2f}"
        exact = 1.0 / (frequency * craft["boat"]["none"]["dt_s"])
        if abs(exact - free["period_steps"]) > 1e-6:
            phase += (f" (not a clean value: {free['period_steps']} steps a period for "
                      f"{exact:.1f})")
        heave_rows.append([
            f"{amplitude * 1e3:g} mm at {hertz} Hz", f"{none['amplitude_n']:.2f}",
            _change(free["amplitude_n"], none["amplitude_n"]),
            phase, f"{none['roughness_n']:.2f}",
            f"{free['roughness_n']:.2f}", f"{none['mean_n']:.2f}", f"{free['mean_n']:.2f}",
            _speed_text(free["node_speed_ms"]),
            proto["heave_2_amplitude"][1] if hertz == "2" else proto["heave_6_roughness"][1]])
    lines = [
        "## 15. The free ring wake",
        "",
        ("Design 19.31 (plan 2026-11-25-free-ring-wake, task 8). Records with no pass value: "
         "the tests of the bands are `tests/validation/test_free_wake_wing.py` (tests 1 to 3) "
         "and `tests/validation/test_free_wake_craft.py` (tests 5 and 6); this item gives their "
         "values again. The GPU engine (`hs.build`) with `free_wake_m=None` of `hs.Solve` (no node "
         f"moves, the wake of design 19.25) and with `free_wake_m={settings['default_m']:g}` "
         "(the default: a node moves by a weight, 0 at and behind the limit, the x of the "
         "aftmost trailing-edge node, 1 two wake rows ahead of it, linear between; rule 3 with "
         "amendment 2; the ramp and its length have no source). The prototype freed the nodes "
         "for 1.2 m behind each trailing edge; its values are those of the table "
         "\"What the prototype measured\" of "
         "19.31. Items 1 to 14 are made with `free_wake_m=None`; the finer values of the bands "
         "on the oscillating wing (`--unsteady`, not in this record) are made with the default, "
         "and they are the values of None bit for bit (no node of that wing is free, design "
         "19.31, test 7)."),
        "",
        "### 15a. The table of the prototype, made again",
        "",
        ("The boat: the reference boat with the plan of item 14 (dt 5 ms), surge 6 m/s, "
         f"{settings['craft']['boat'][4]} steps; mesh x2: twice the least strip count of each "
         "lifting part. The kitefoil and the MiniPOC: the saved projects with the incidence of "
         f"2 deg, {settings['craft']['minipoc'][4]} steps; the speed range of the plan of the "
         "kitefoil is 3 to 5 m/s, so 5 m/s is the case of this record and 6 m/s (the speed of "
         "the prototype) is for the comparison only (the simulator gives no line at 6 m/s). "
         "Fz: the mean of the last 20 steps. The height of the sheet: the corner line of each "
         "strip of the front part at the mean x of the trailing edge of the aft part, below "
         "the mean z of that trailing edge (positive: the sheet is below), the mean over the "
         "strips inside the span of the aft part (the smallest and the largest in brackets)."),
        "",
        *_table(("Case", "free_wake_m None", f"free_wake_m {settings['default_m']:g}",
                 "Prototype, today", "Prototype, free"), rows),
        "",
        ("The largest node speed (m/s) with the default: the largest speed of a free node over "
         "all steps, and at the last step (design 19.31, test 9), and the health lines of the "
         "march:"),
        "",
        *_table(("Case", "Steps", "Largest node speed", "At the last step",
                 f"Health ({default})", "Health (None)"), speed_rows),
        "",
        "### 15b. The boat in heave",
        "",
        ("Surge 6 m/s and the heave of the row, "
         f"{settings['craft']['boat'][4]} steps. The first harmonic of the elevator Fz over the "
         "last whole periods (the first period out); the roughness is the RMS of the second "
         "difference of the elevator Fz from step to step (N). Phase: the free wake minus "
         "None. Prototype: the free value of the table of 19.31."),
        "",
        *_table(("Heave", "Amplitude, None (N)", f"Amplitude, {default} (N)", "Phase (deg)",
                 "Roughness, None", f"Roughness, {default}", "Mean, None", f"Mean, {default}",
                 "Largest node speed", "Prototype"), heave_rows),
        "",
    ]
    return lines + _free_wing_lines(wing) + _free_boat_lines(item, default)


def _free_wing_lines(wing: dict[str, Any]) -> list[str]:
    """Item 15, page: tests 1 to 3 of design 19.31 on the lone wing."""
    coarse, fine = wing["4"], wing["8"]
    test_1 = []
    worst = 0.0
    for series in coarse["test_1"]:
        differences = [model - measured for _, measured, model in series["points"]]
        largest = max(abs(value) for value in differences)
        worst = max(worst, largest)
        test_1.append([series["wing"].split(",")[0], f"{series['cl']:.2f}",
                       ", ".join(f"{x:g}: {value:+.3f}" for (x, _, _), value
                                 in zip(series["points"], differences, strict=True)),
                       f"{largest:.3f}"])
    test_2, intervals, per_node = coarse["test_2"], coarse["intervals"], coarse["per_node"]
    heights = coarse["heights"]
    first = ", ".join(f"{ratio:.4f} at xi {xi:.3f}" for xi, ratio in per_node["first_half_chord"])
    outside = per_node["outside"]
    near = [pair for pair in outside if pair[0] < 1.0]
    far = [pair for pair in outside if pair[0] >= 1.0]
    far_text = (f"; and {len(far)} nodes from xi {far[0][0]:.3f} c to the cut at 20 c (up to "
                f"{max(ratio for _, ratio in far):.4f})." if far else ".")
    return [
        "### 15c. Tests 1 to 3: the lone wing against NACA Reports 651 and 648",
        "",
        ("The wing of `tests/validation/free_wake_wing.py` (aspect ratio 6, 4 x 24 rings, "
         "10 deg, `free_wake_m=math.inf`, the reference engine). The values for another lift "
         f"coefficient are in proportion. C_L {coarse['cl']:.5f}; march {coarse['seconds']:.0f} "
         "s. Test 1: the model at each x of R651 Fig. 18 minus the measured largest downwash "
         "(deg), band 0.5 deg:"),
        "",
        *_table(("Wing", "C_L", "Model minus measured at x (semispans)", "Largest"), test_1),
        "",
        f"- Test 1: largest {worst:.3f} deg (band 0.5 deg; prototype 0.47 between stations).",
        (f"- Test 2: the sheet sinks from x 0.62 to 1.62 by {test_2['model']:.3f} % of the "
         f"semispan for C_L 1 against {test_2['measured']:.3f} measured (R651 Fig. 20, C_L 1.09 "
         f"minus 0.25), ratio {test_2['model'] / test_2['measured']:.4f} (band 0.90 to 1.10; "
         "prototype 9.3)."),
        (f"- Test 3a: the interval ratio (h(b) - h(a)) over the integral of tan(downwash) is "
         f"{intervals['0.5_2'][0]:.4f} on 0.5 to 2 chords behind the trailing edge and "
         f"{intervals['2_4'][0]:.4f} on 2 to 4 chords (band 0.95 to 1.05; prototype 1.03, "
         "1.01)."),
        (f"- Test 3b, a record with no band (amendment 1: the interval form is test 3): the "
         f"ratio at each node from 0.5 chord is {per_node['from_half_chord'][0]:.4f} to "
         f"{per_node['from_half_chord'][1]:.4f} ({per_node['nodes_from_half_chord']} nodes); "
         "outside 0.95 to 1.05 near the wing: "
         + ", ".join(f"{ratio:.4f} at xi {xi:.3f} c" for xi, ratio in near) + far_text),
        (f"- Record: the ratio in the first half chord, interval {intervals['0_0.5'][0]:.4f} "
         f"(design 1.10), per node {first}; interval 4 to 14.5 chords "
         f"{intervals['4_14.5'][0]:.4f}; per node from 1.0 to 14.5 chords "
         f"{per_node['one_to_14_5'][0]:.4f} to {per_node['one_to_14_5'][1]:.4f}."),
        ("- Record: h of the model sheet minus the measured wake centre for C_L 1 (percent of "
         "the semispan) at x " + ", ".join(
             f"{x:.2f}: {model - measured:+.2f}" for x, model, measured
             in zip(heights["x"], heights["model"], heights["measured"], strict=True))
         + "; against R648 Fig. 1 (model, R648) at x " + ", ".join(
             f"{x:.3f}: {model:.2f} ({value:.1f})" for x, model, value
             in zip(heights["r648_x"], heights["r648_model"], heights["r648"], strict=True))
         + "."),
        (f"- Record: h / (c C_L) at 3 chords behind the quarter-chord point "
         f"{coarse['h_3_chords']:.4f} (dt c / (4 U)), {fine['h_3_chords']:.4f} with 8 rings "
         f"(dt c / (8 U)), change {_pct(fine['h_3_chords'] / coarse['h_3_chords'] - 1.0)} "
         f"(prototype 2.3 %); C_L with 8 rings {fine['cl']:.5f}; march {fine['seconds']:.0f} s."),
        "",
    ]


def _free_boat_lines(item: dict[str, Any], default: str) -> list[str]:
    """Item 15, page: tests 5 and 6 and the step times."""
    test_5, test_6, timing = item["test_5"], item["test_6"], item["timing"]
    fz = test_5["elevator_fz_n"]
    long = test_5["long"]
    step_rows = [[craft, *(f"{timing['step'][craft][key]['p50_ms']:.2f}"
                          for key in ("none", "0", "inf")),
                  str(timing["step"][craft]["0"]["capacity"]),
                  str(timing["step"][craft]["0"]["live_rows"])]
                 for craft in timing["step"]]
    return [
        "### 15d. Tests 5 and 6: the reference boat",
        "",
        ("- Test 5, the free limit: elevator Fz " + ", ".join(
            f"{value:.3f} N with {key}" for key, value in fz.items())
         + f"; 0.4 against `inf`: {_pct(fz['0.4'] / fz['inf'] - 1.0)} (the test, band 0.1 %). The "
         f"value at 0 is a record and a limit: {_pct(fz['0'] / fz['inf'] - 1.0)} from `inf` "
         "(rule 3 at 0 leaves the wake of the aftmost lifting part fixed; the guard of the test "
         "is 0.5 %, no source)."),
        (f"- Test 5, mesh x2: elevator Fz {test_5['mesh_x2_fz_n']:.3f} N against {fz['0']:.3f} "
         f"N, {_pct(test_5['mesh_x2_fz_n'] / fz['0'] - 1.0)} (band 0.5 %; prototype -0.1 %)."),
        (f"- Test 5, {long['steps']} steps: the change of the least-squares line of the "
         f"elevator Fz in the last 100 steps is {long['trend_n']:+.6f} N (limit 0.01 N, a guard "
         "against a regression, no source; prototype 0.0000 N); health lines: "
         f"{_lines_cell(long['health'])}."),
        ("- Test 6: sway 0.5 m/s, the elevator and the rudder moved -60 to +60 mm: the sway "
         "effect (N) " + ", ".join(
             f"{dy * 1e3:+.0f} mm {effect:.3f}" for dy, effect
             in zip(test_6["shifts_m"], test_6["effects_n"], strict=True))
         + f"; line {test_6['slope_n_mm']:.4f} N/mm; the largest distance from the line "
         f"{test_6['largest_n']:.3f} N (band 2 N; prototype 1.2 N, 0.13 N/mm)."),
        "",
        "### 15e. The step time on the GPU",
        "",
        ("The method of task 6 of the plan: the p50 of the wall time of "
         f"{item['settings']['timing_steps']} calls of `DeviceEngine.step` with its read of the "
         "output (ms); boat surge 6, sway 0.5, heave 0.2 m/s; MiniPOC 8 m/s at 2 deg. The "
         "budget of design 19.1 is 4 ms (not a pass value). A state of the machine: Warp "
         f"{timing['warp']}; before the times `nvidia-smi` gave {timing['gpu_before']}, after "
         f"them {timing['gpu_after']}."),
        "",
        *_table(("Craft", "free_wake_m None", "0", "inf", "Wake rows", "Live rows at the end"),
                step_rows),
        "",
        ("Amendment 1 of design 19.31 (part E), made again on an idle GPU (0 %, the same method, "
         "3 runs of 200 steps, with the default `free_wake_m`). Tree 0f937ee, before the rule 9 "
         "kernel: the p50 of the MiniPOC is 3.815, 3.821 and 3.807 ms (p90 3.85 to 3.86), and "
         "that of the boat 1.929, 1.945 and 1.937 ms. Tree 5c4b2f1, the head with rule 9, the CPU "
         "load average 3.7 from other sessions: the p50 of the MiniPOC is 2.38 to 2.40 ms with "
         "None and 3.88 to 3.89 ms with the default (p90 4.00 to 4.13 ms), and that of the boat "
         "with the default is 1.97 to 2.00 ms. None is slower by the same share as the default "
         "(about 3 to 5 %), so the difference is the machine load, not the rule 9 kernel. With a "
         "loaded CPU the p90 of the MiniPOC with the default passes the 4 ms of the budget. "
         "The thin margin of the MiniPOC to the 4 ms is real: it is not an effect of a busy GPU. "
         "These values are not in the record file."),
        ("Amendment 2 of design 19.31 (the weight in place of the switch). The ramp ahead of the "
         "limit adds no node to the set of the switch: 724 active nodes on the boat and 890 on "
         "the MiniPOC (the ramp behind the limit, built first and dropped, had 854 and 1088). "
         "Measured in turn with the switch, 4 pairs, the machine under load from another job: "
         "the boat p50 is 2.077 to 2.231 ms with the weight and 2.107 to 2.149 ms with the "
         "switch, and the MiniPOC 4.201 to 4.786 ms against 4.290 to 4.336 ms (the last pair "
         "had a load peak). No added cost is seen. These values are not in the record file."),
        "",
    ]


def _working_resolution(record: dict[str, Any]) -> list[str]:
    """The paragraph on the measured error of 2, 3 and 4 chordwise rings (no judgement)."""

    def errors(item: str, case: str, key: str, phase: bool) -> str:
        by_count = {n: values[key] for n, values in record[item][case].items()}
        counts = sorted(by_count, key=int)
        finest = by_count[counts[-1]]
        limit = 2.0 * finest - by_count[counts[-2]]
        parts = []
        for n in ("2", "3", "4"):
            value = by_count[n]
            if phase:
                parts.append(f"{_deg(value - finest)} ({_deg(value - limit)})")
            else:
                parts.append(f"{_pct(value / finest - 1.0)} ({_pct(value / limit - 1.0)})")
        return ", ".join(parts)

    sentences = [
        ("flat wing, steady lift", "resolution", "steady", "lift_coefficient", False),
        ("flat wing, steady induced drag", "resolution", "steady", "induced_drag_coefficient",
         False),
        ("flat wing, heave lift amplitude", "resolution", "heave", "amplitude_n", False),
        ("flat wing, heave lift phase", "resolution", "heave", "phase_deg", True),
        ("flat wing, pitch lift amplitude", "resolution", "pitch", "amplitude_n", False),
        ("flat wing, pitch lift phase", "resolution", "pitch", "phase_deg", True),
        ("cambered section, steady lift at zero incidence", "camber", "steady",
         "lift_coefficient", False),
        ("cambered section, heave lift amplitude", "camber", "heave", "amplitude_n", False),
        ("cambered section, heave lift phase", "camber", "heave", "phase_deg", True),
    ]
    lines = [
        "## What the record says about the working resolution",
        "",
        ("The saved craft use 2 to 4 chordwise rings (design 19.2). The normal of each ring is "
        "the normal of the mean surface at its collocation point (design 19.11, item 1b): the "
        "cambered section does not lose the factor (1 - 1/N) of the lift that the normal of "
        "the flat panel gave (design 19.10, finding 2). Measured on the wing of aspect ratio 6 "
        "with 16 strips and the free tip width "
        f"{record['settings']['tip_inset']:g} (items 1 and 2), the error of N = 2, 3 and 4 "
        "against the finest count (16; 32 for the steady cambered lift) and, in brackets, "
        "against the value extrapolated to 1/N -> 0:"),
        "",
    ]
    lines += [f"- {label}: {errors(item, case, key, phase)}."
              for label, item, case, key, phase in sentences]
    flap = record["flap"]["steady"]
    lines += [
        (f"- flap effectiveness (2-D, 0.25 chord), N = 4: "
        f"{_pct(flap['4']['effectiveness'] / flap['4']['reference'] - 1.0)} against "
        "`flap_effectiveness(0.25)`."),
        "",
    ]
    if "layout" in record:
        item = record["layout"]
        lines += [
            ("The strips of the saved craft (item 11, the layout of design 19.13): the saved plan "
            "against the value of the strips 4 and 8 times finer, extrapolated with an assumed "
            "order of 2 (an estimate in each case: it holds only with ratios of 4, and the "
            "record gives no limit where the craft is not in order):"),
            "",
        ]
        for name in sorted(name for name, _ in CRAFT):
            by_factor = _layout_values(record, name)
            limit = _extrapolated(by_factor)
            saved = by_factor["1"]
            lines.append(f"- {name}, {item[name]['1']['rings']} rings: " + ", ".join(
                f"{q} {_pct(saved[q] / limit[q] - 1.0)}" for q in _LAYOUT_DECIMALS)
                + f"; {_order_text(name, by_factor).split(': ', 1)[1]}.")
        boat = item["reference_boat"]

        def trend(name: str) -> str:
            elevator = [item[name][m]["elevator_fz_n"] for m in sorted(boat, key=int)]
            steps = np.sign(np.diff(elevator))
            shape = ("monotonic" if np.all(steps == steps[0]) else
                     "not monotonic: the load is not converged in the strip count")
            return f"{min(elevator):.1f} to {max(elevator):.1f} N, {shape}"

        lines += [
            (f"- reference boat (item 11b), {', '.join(sorted(boat, key=int))} strips on the two "
            f"foils: with the core the elevator Fz is {trend('reference_boat')}; with "
            f"`wake_core` 0 it is {trend('reference_boat' + NO_CORE_SUFFIX)}."),
            "",
        ]
    return lines


def _weber_stations(item: dict[str, Any], mesh_key: str, data: dict[str, Any]
                    ) -> list[float | None]:
    """Item 16: the strip lift coefficient of the mesh `mesh_key` at 4.2 degrees, linear between
    the strip centres, at each station of the experiment; None for a station outside the first
    and the last strip centre (the experiment has stations at the root and near the tip)."""
    case = item[mesh_key][f"{WEBER_STRIP_ANGLE_DEG:g}"]
    x, cl = case["strip_two_y_over_b"], case["strip_lift_coefficient"]
    return [float(np.interp(s, x, cl)) if x[0] <= s <= x[-1] else None
            for s in data["sectional"]["two_y_over_b"]]


def _weber_section(record: dict[str, Any]) -> list[str]:
    item = record["weber_brebner"]
    data = json.loads(WEBER_FILE.read_text())
    angles = [f"{angle:g}" for angle in data["angles_deg"]]
    exp_cl = data["integrated"]["lift_coefficient"]
    exp_cd = data["integrated"]["drag_coefficient"]
    coarse, fine, paper = (item[key] for key in WEBER_MESHES)
    lift_rows, drag_rows, differences = [], [], []
    mesh_changes = [fine[a]["lift_coefficient"] / coarse[a]["lift_coefficient"] - 1.0
                    for a in angles]
    for k, angle in enumerate(angles):
        ours = [coarse[angle]["lift_coefficient"], fine[angle]["lift_coefficient"]]
        differences += [value / exp_cl[k] - 1.0 for value in ours]
        lift_rows.append([angle, f"{exp_cl[k]:.3f}", f"{ours[0]:.4f}",
                          _pct(ours[0] / exp_cl[k] - 1.0), f"{ours[1]:.4f}",
                          _pct(ours[1] / exp_cl[k] - 1.0), _pct(ours[1] / ours[0] - 1.0),
                          f"{paper[angle]['lift_coefficient']:.4f}"])
        drag_rows.append([angle, "none" if exp_cd[k] is None else f"{exp_cd[k]:.3f}",
                          f"{coarse[angle]['induced_drag_coefficient']:.5f}",
                          f"{fine[angle]['induced_drag_coefficient']:.5f}"])
    stations = data["sectional"]["two_y_over_b"]
    exp_sec = data["sectional"]["lift_coefficient"][f"{WEBER_STRIP_ANGLE_DEG:g}"]
    ours_sec = [_weber_stations(item, key, data) for key in ("8_32", "16_64")]
    sec_rows, sec_diff = [], []
    for k, station in enumerate(stations):
        row = [f"{station:.3f}", "none" if exp_sec[k] is None else f"{exp_sec[k]:.3f}"]
        for ours in ours_sec:
            if ours[k] is None or exp_sec[k] is None:
                row += ["-", "-"]
                continue
            sec_diff.append((ours[k] / exp_sec[k] - 1.0, station))
            row += [f"{ours[k]:.3f}", _pct(ours[k] / exp_sec[k] - 1.0)]
        sec_rows.append(row)
    largest = max(sec_diff, key=lambda pair: abs(pair[0]))
    return [
        "## 16. The swept wing of Weber and Brebner",
        "",
        ("What is compared: the steady lift coefficient of a 45 degree swept-back wing, at 2.1 to "
         "10.5 degrees, and the lift of its strips along the span at 4.2 degrees, with the "
         "values of the experiment (`alvarez2024a` §III.A, Fig. 9; Weber and Brebner, R&M 2882, "
         "1951). This is a record: no band, no pass or fail. The lift slope of the same kind of "
         "wing against `katz1991` Fig. 12.17 is a band test and is not repeated."),
        "",
        ("Source and limits. The experiment is a wind tunnel test at 49.7 m/s, Reynolds number "
         "1.7e6 on the chord. The wing has a RAE 101 section, 12 % thick, no taper, twist or "
         "dihedral (`alvarez2024a` §III.A). The paper does not give the error of the "
         "measurement. Weber and Brebner is not in the corpus, so the numbers are the "
         "transcription of E. J. Alvarez in `references/FLOWUnsteady/examples/wing/"
         "wing_postprocessing.jl` (MIT licence; Table 3 at lines 58 to 67, Table 4B at lines 80 "
         "to 82), copied to `tests/validation/data/weber_brebner.json`. They were not compared "
         "with the report. The paper says aspect ratio 4.9 and span 2.5 m; the example says "
         f"span {WEBER_SPAN_M:g} m and `b / c` {WEBER_ASPECT_RATIO:g} (`wing.jl` lines 37 and 38). "
         "The record uses the example. The example divides the forces by `q b^2 / ar`, which is "
         "`b c`, before it compares them with Table 4B (`wing_postprocessing.jl` lines 17 to "
         "22)."),
        "",
        ("Our model. Flat thin wing: the thickness and the camber of the RAE 101 are not in the "
         f"lattice. Span {WEBER_SPAN_M:g} m, chord {WEBER_SPAN_M / WEBER_ASPECT_RATIO:.4f} m, "
         f"sweep {WEBER_SWEEP_DEG:g} degrees, `hs.mesh` (the gates pass), steady captive, "
         "straight wake (`free_wake_m=None`), no viscosity. The speed is 6 m/s; the steady "
         "coefficients do not depend on it. The mesh 8 x 32 (chordwise rings by strips) is the "
         "mesh of the band test of the untapered wings of aspect ratio 4; 16 x 64 is the finer "
         "mesh. The last column is the 8 x 32 mesh with the aspect ratio of the paper "
         f"({WEBER_PAPER_ASPECT_RATIO:g}) at the same span, to show what the difference of "
         "the sources does to our value."),
        "",
        "Lift coefficient on the area `b c` (difference: ours over the experiment, minus 1).",
        "",
        *_table(("alpha (deg)", "CL experiment", "CL 8 x 32", "difference", "CL 16 x 64",
                 "difference", "16 x 64 from 8 x 32", "CL 8 x 32, AR 4.9"), lift_rows),
        "",
        ("Drag: not the same quantity, so no difference is given. The experiment has the "
         "pressure drag from the taps, with induced and form drag and no skin friction. Ours is "
         "the induced drag of the lattice, with no form drag."),
        "",
        *_table(("alpha (deg)", "CD experiment", "CDi 8 x 32", "CDi 16 x 64"), drag_rows),
        "",
        (f"Sectional lift at {WEBER_STRIP_ANGLE_DEG:g} degrees: lift of a strip over `q` and its "
         "area, mean of the two mirror strips, linear between strip centres, at the stations "
         "of Table 3 (2y/b). A dash is a station with no experiment value or outside the "
         "strip centres. The other angles of Table 3 are not shown."),
        "",
        *_table(("2y/b", "cl experiment", "ours 8 x 32", "difference", "ours 16 x 64",
                 "difference"), sec_rows),
        "",
        ("Reading. The lift coefficient of ours is "
         f"{_pct(min(differences))} to {_pct(max(differences))} from the experiment over the "
         "five angles and the two meshes; the mesh changes it by "
         f"{_pct(min(mesh_changes))} to {_pct(max(mesh_changes))}. "
         f"The largest sectional difference at the stations inside the strip centres is "
         f"{_pct(largest[0])} at 2y/b = {largest[1]:.3f}. The cause of the differences is not "
         "examined."),
        "",
    ]


def _sum_x(terms: dict[str, Any], name: str) -> float:
    """Item 17: the force along x of the term `name` (summed over the parts for the lattice and
    the section drag)."""
    value = terms[name]
    return float(sum(value.values())) if isinstance(value, dict) else float(value)


def _one_shaft(case: dict[str, Any]) -> float:
    """Item 17: the shaft speed of a trim (the two shafts of the MiniPOC are tied)."""
    return float(next(iter(case["shaft_revps"].values())))


def _slow_pair(model: dict[str, Any]) -> str:
    """Item 17: the two smallest of the real parts below 5 1/s of a model (the third is the roll
    pole)."""
    return _eigen_text(sorted(p for p in model["eigenvalues"] if abs(p[0]) < 5.0)[:2])


def _roll_pole(model: dict[str, Any]) -> str:
    """Item 17: the roll pole of a model, the largest real part of its poles below 5 1/s."""
    return f"{max(p[0] for p in model['eigenvalues'] if abs(p[0]) < 5.0):+.3f}"


def _eigen_text(pairs: list[list[float]]) -> str:
    return ", ".join(f"{re:+.3f}" if im == 0.0 else f"{re:+.3f} {im:+.3f}i" for re, im in pairs)


def _other_lines(lines: list[str]) -> list[str]:
    """Items 17 to 19: the health lines that are not build notes of the section tables: the notes
    of the viscous record (the notes of the tables, and the line of the setting of ruling F12 of
    the plan `2026-11-27-force-balance`) and the notes of the hinge value (`hinge_notes`: the
    free setting, the lift gap, the empty cells)."""
    return [line for line in lines if not line.startswith(
        ("viscous: part", "viscous: the ", "hinge: part", "hinge: the "))]


def _trim_rows(item: dict[str, Any], craft: str) -> list[list[str]]:
    """Item 17: the rows of the table of the trims of `craft` (tripped, free, ratio)."""
    cases = [item[craft][t] for t in TRANSITIONS]
    terms = [case["force_x_n"] for case in cases]

    def row(label: str, values: list[float], digits: int = 2, ratio: bool = False) -> list[str]:
        cells = [_fixed(v, digits) for v in values]
        return [label, *cells, f"{values[0] / values[1]:.3f}" if ratio else "-"]

    names = list(cases[0]["propellers"])
    rows = [
        row("Pitch (deg)", [c["pitch_deg"] for c in cases], 4),
        row("Rake command (deg)", [c["rake_deg"] for c in cases], 4),
        row("Shaft speed (rev/s)", [_one_shaft(c) for c in cases], 2, True),
        row("Thrust of the propellers (N)", [t["propeller"] for t in terms], 2, True),
        row("Lattice, minus its force along x (N)", [-_sum_x(t, "lattice") for t in terms]),
        row("Section drag (N)", [-_sum_x(t, "section") for t in terms], 2, True),
        row("Junction drag (N)", [-t["junction"] for t in terms]),
        row("Pod drag (N)", [-t["pod"] for t in terms]),
        row("Weight and buoyancy, minus their force along x (N)", [-t["statics"] for t in terms]),
        row("Thrust minus the drag terms (N)",
            [t["propeller"] - c["drag_n"] for t, c in zip(terms, cases, strict=True)], 5),
        row("Tolerance of the row `force_x` (N)",
            [c["tolerance"]["force_x"] for c in cases], 5),
    ]
    for name in names:
        rows += [row(f"`{name}`: advance ratio J", [c["propellers"][name]["advance_ratio"]
                                                   for c in cases], 4),
                 row(f"`{name}`: shaft power (W)", [c["propellers"][name]["power_w"]
                                                   for c in cases], 1, True)]
    rows.append(row("Speed with the shaft pinned and the surge free (m/s)",
                    [c["speed_back_ms"] for c in cases], 6))
    return rows


def _section_rows(item: dict[str, Any], craft: str) -> list[list[str]]:
    """Item 17: the section drag of each part of `craft` (N), tripped, free and their ratio."""
    tripped, free = (item[craft][t]["force_x_n"]["section"] for t in TRANSITIONS)
    return [[f"`{part}`", f"{-tripped[part]:.2f}", f"{-free[part]:.2f}",
             f"{tripped[part] / free[part]:.3f}"] for part in tripped if free[part] != 0.0]


def _force_balance_trim_section(record: dict[str, Any]) -> list[str]:
    item = record["force_balance_trim"]
    out = [
        "## 17. The force balance: the trims with the drag and the thrust",
        "",
        ("What is recorded: the trim of three rows (design 19.36, test 6) of the propelled boat "
         "and of the MiniPOC at 6 m/s, with the tripped and with the free tables: the solved "
         "values, the force along x of each term at the point of the trim, the load of each "
         "propeller, and the speed that the trim finds with the shaft pinned at its value and "
         "the surge free (guess 5.5 m/s). Then the linear model of the MiniPOC. This is a "
         "record. The bands of test 6 are in `tests/sim/test_trim_force_x.py`; its pins are the "
         "same values."),
        "",
        ("Conditions. The craft of `tests/trim_craft.py` on the GPU engine (fp32), the defaults "
         "of `hs.Solve` (the free wake is on; with the tables, the lift factors of the default "
         "`lift=\"factors\"`), density 1025 kg/m^3, viscosity 1.189e-6 m^2/s. "
         "The propelled boat is the reference boat with the cubics of "
         "`tests/sim/test_propulsion.py` on its propeller and the tables of "
         "`tests/data/tables/boat`; the unknowns are the pitch, the rake command and the shaft "
         "command (the flaps and the yaw at 0). The MiniPOC is the saved project with the "
         "open-water records of its two propellers and its tables; the two shafts are tied; the "
         "unknowns are the pitch, the rake command and the shaft command. The force of each "
         "term is along body x: the lattice term has the lift turned by the pitch, and the "
         "weight and the buoyancy have a part along x at the pitch of the trim."),
        "",
    ]
    for craft, label in (("propelled_boat", "The propelled boat"), ("minipoc", "The MiniPOC")):
        sections = _section_rows(item, craft)
        cases = [item[craft][t] for t in TRANSITIONS]
        lines = sum(len(_other_lines(c["health"])) for c in cases)
        out += [f"{label} at 6 m/s.", "",
                *_table(("Quantity", "tripped", "free", "tripped over free"),
                        _trim_rows(item, craft)), "",
                "Section drag of each part (N):", "",
                *_table(("Part", "tripped", "free", "tripped over free"), sections), "",
                (f"Health of the two trims: the build notes of the tables only ({lines} other "
                 "lines). The confidence of each part is in the field `confidence` of this "
                 "item; that of the kitefoil is in item 18."), ""]
    linear = item["minipoc"]
    rows = []
    for key in ("none", *TRANSITIONS):
        case = linear[key]
        model = case["linear"]
        slow = [pair for pair in model["eigenvalues"] if abs(pair[0]) < 5.0]
        rows.append([key, f"{case['pitch_deg']:.4f}", f"{_one_shaft(case):.2f}",
                     f"{model['thrust_slope_nsm']:.2f}", f"{model['a_surge_surge']:.4f}",
                     _eigen_text(slow), _eigen_text([p for p in model["eigenvalues"]
                                                     if abs(p[0]) >= 5.0])])
    none, tripped, free = (linear[key]["linear"] for key in ("none", *TRANSITIONS))
    out += [
        ("The linear model of the MiniPOC at its trim at 6 m/s (`sim.linear_model`, GPU engine; "
         "the setting \"none\" has no viscous record). `dT/du` is the slope of the thrust of the "
         "two propellers with the surge at the trim, the shaft speeds held (a central difference "
         "of `propeller_loads` with 0.01 m/s). `a(u, u)` is the entry of `a` of the surge over "
         "the surge. The eigenvalues are in 1/s."),
        "",
        *_table(("Setting", "Pitch (deg)", "Shaft (rev/s)", "dT/du (N s/m)", "a(u, u) (1/s)",
                 "Slow poles", "Fast poles"), rows),
        "",
        ("Reading (measured, no band). With the drag the two real slow poles of the MiniPOC move "
         f"apart: {_slow_pair(none)} with no viscous record, {_slow_pair(tripped)} tripped and "
         f"{_slow_pair(free)} free; the pole of the roll (the largest slow pole of each row) is "
         f"{_roll_pole(none)}, {_roll_pole(tripped)} and {_roll_pole(free)}. The free MiniPOC "
         "has two unstable poles in each "
         "setting. The thrust slope is steeper at the higher shaft speed of a trim with drag. "
         "The cause of the move of the poles with the drag is not measured. With no viscous "
         "record, task 11 of the plan 2026-11-27-force-balance measured the cause of the two "
         "real poles (a probe outside the repository): the thrust falls with the surge and acts "
         "0.425 m below the body origin; with only the row `force_x` of these slopes the pair "
         "stays a damped pair."),
        "",
    ]
    return out


def _kitefoil_rows(item: dict[str, Any], tank: dict[str, Any]) -> list[list[str]]:
    """Item 18: the coefficients of each row of the tank against ours (free, tripped)."""
    rows = []
    for k, row in enumerate(tank["rows"]):
        free, tripped = item["free"]["tank"][k], item["tripped"]["tank"][k]
        cut = [case["cd"] - case["cd_section"]["mast"] + case["cd_mast_wet"]
               for case in (free, tripped)]
        rows.append([f"{row['alpha_deg']:g}", f"{row['speed_ms']:g}",
                     f"{row['cl']:.4f} +- {row['u_cl']:.4f}", f"{free['cl']:.4f}",
                     f"{tripped['cl']:.4f}",
                     f"{row['cd']:.4f} +- {row['u_cd']:.4f}", f"{free['cd']:.4f}",
                     f"{tripped['cd']:.4f}", f"{cut[0]:.4f}", f"{cut[1]:.4f}",
                     f"{cut[0] / row['cd']:.2f} to {cut[1] / row['cd']:.2f}"])
    return rows


def _kitefoil_term_rows(item: dict[str, Any], tank: dict[str, Any], setting: str
                        ) -> list[list[str]]:
    """Item 18: the drag coefficient of each term of each row of the tank, in `setting`."""
    rows = []
    for k, row in enumerate(tank["rows"]):
        case = item[setting]["tank"][k]
        section = case["cd_section"]
        rows.append([f"{row['alpha_deg']:g}", f"{row['speed_ms']:g}",
                     f"{case['cd_induced']:.5f}", f"{section['front_wing']:.5f}",
                     f"{section['stabiliser']:.5f}", f"{section['mast']:.5f}",
                     f"{case['cd_mast_wet']:.5f}", f"{case['cd_fuselage']:.5f}",
                     f"{case['reynolds_mean_chord']:.3g}"])
    return rows


def _range_text(pair: list[float], digits: int = 3) -> str:
    low, high = pair
    return f"{low:.{digits}g}" if f"{low:.{digits}g}" == f"{high:.{digits}g}" else (
        f"{low:.{digits}g} to {high:.{digits}g}")


def _kitefoil_drag_section(record: dict[str, Any]) -> list[str]:
    item = record["kitefoil_drag"]
    tank, rans = json.loads(MARTINEZ_FILE.read_text()), json.loads(OCANA_FILE.read_text())
    water = tank["water"]
    wet_m = tank["submergence_h_over_c"] * tank["mean_chord_m"]
    free, tripped = item["free"]["rans"], item["tripped"]["rans"]
    rans_rows = [
        ["Total drag", f"{rans['cd_total']:.5f}", f"{free['cd']:.5f}",
         f"{tripped['cd']:.5f}", "ours: the mast over its full span"],
        ["Total drag, the mast cut at 0.200 m", f"{rans['cd_total']:.5f}",
         *[f"{c['cd'] - c['cd_section']['mast'] + c['cd_mast_wet']:.5f}"
           for c in (free, tripped)], ("ours: the mast strips less than 0.200 m above the "
         "body origin")],
        ["Pressure (RANS) and induced (ours)", f"{rans['cd_pressure']:.5f}",
         f"{free['cd_induced']:.5f}", f"{tripped['cd_induced']:.5f}",
         "the RANS pressure drag has the induced drag and the form drag"],
        ["Potential (Apame) and induced (ours)", f"{rans['cd_potential']:.5f}",
         f"{free['cd_induced']:.5f}", f"{tripped['cd_induced']:.5f}", "the same kind of drag"],
        ["Friction (RANS); section and fuselage, mast cut (ours)",
         f"{rans['cd_friction']:.5f} +- {rans['cd_friction_scatter']:.5f}",
         *[f"{c['cd'] - c['cd_induced'] - c['cd_section']['mast'] + c['cd_mast_wet']:.5f}"
           for c in (free, tripped)], "ours has the form drag of the sections in it"],
        ["Reynolds number on 0.0735 m", f"{rans['reynolds']:.3g}",
         f"{free['reynolds_mean_chord']:.3g}", f"{tripped['reynolds_mean_chord']:.3g}",
         "the RANS does not state its fluid"],
    ]
    confidence = {s: item[s]["confidence"] for s in TRANSITIONS}
    order = ("free", "tripped")
    conf_rows = [[f"`{part}`", str(confidence["free"][part]["tables"]),
                  *[_range_text(confidence[s][part]["confidence_min"]) for s in order],
                  ", ".join(f"{f:g}" for f in confidence["tripped"][part]["flap_deg_of_min"]),
                  *[_range_text(confidence[s][part]["confidence_flap_zero"]) for s in order],
                  (f"{confidence['tripped'][part]['open_high_cells']} of "
                  f"{confidence['tripped'][part]['cells']}")]
                 for part in confidence["free"]]
    stall = [f"{s} at {row['alpha_deg']:g} deg and {row['speed_ms']:g} m/s: "
             f"{line.split(';')[0]}" for s in TRANSITIONS
             for row, case in zip(tank["rows"], item[s]["tank"], strict=True)
             for line in case["health"]]
    cut_rans = [(c["cd"] - c["cd_section"]["mast"] + c["cd_mast_wet"]) / rans["cd_total"]
                for c in (free, tripped)]
    return [
        "## 18. The kitefoil against the towing tank and the RANS",
        "",
        ("What is compared: the lift and the drag coefficients of the kitefoil with its tables, "
         "free and tripped, against the deep rows of the tank data of `martinezbarbera2025` "
         "(Tables B1 to B3 at `h_c` 9.5: the whole assembly, 3.5 and 4 m/s, -5 to 10 deg), and "
         "the drag at 10 m/s and 0 deg against the RANS of `ocanablanco2017` (design 19.36, "
         "record 10). This is a comparison with no band, no pass or fail. The data are typed in "
         "`tests/validation/data/martinezbarbera2025_deep.json` and "
         "`tests/validation/data/ocanablanco2017_drag.json` with their source lines."),
        "",
        ("Our model. The frozen typed kitefoil (`tests/data/crafts/kitefoil_typed`, a copy of "
         "`vessels/kitefoil/project` at 8f7404a), captive on the reference engine "
         "(`free_wake_m=None`), the elevator at 0, its tables "
         "(`tests/data/crafts/kitefoil_typed/tables`, made up to 10 m/s), in the water of the "
         "tank file: density "
         f"{water['density_kgm3']:g} kg/m^3 and viscosity {water['viscosity_m2s']:g} m^2/s "
         "(fresh water at 20 deg C, `ittc2024`; the paper states neither, see the file). The "
         "incidence is the angle between the body x axis and the flow (surge `U cos(alpha)`, "
         "heave `U sin(alpha)`): we take the x axis of the device of the paper as our body x "
         "axis (not checked). The coefficients are on the area of the main foil, "
         f"{tank['reference_area_m2']:g} m^2. The 10 m/s case is in the same water (Reynolds "
         "number 7.3e5 on the mean chord, the value that `martinezbarbera2025` gives at 10 m/s)."),
        "",
        "Limits of the comparison:",
        "",
        ("- The lift has the lift factors (part A of the lift corrections design, the default "
         "`lift=\"factors\"`), from the tables of each setting: the lift of the two settings "
         "differs. There is no stall in the lift."),
        (f"- The mast is wet over its full span here ({item['free']['mast_span_m']:.3f} m in "
         "the model; 0.889 m in Table 1 of the paper). In the tank only about "
         f"{wet_m:.3f} m of it is wet (`h_c` 9.5 times 0.0735 m); the RANS has a mast of "
         "0.200 m. The columns \"mast cut\" take the section drag of the mast strips with their "
         "point less than that height above the body origin (a cut at the strip point, at the "
         "body axes). The cut does not model the free surface."),
        ("- The kitefoil has no junction term: its mast does not meet the wing in the mesh (the "
         "leading edge of the mast is 24.7 mm aft of the trailing edge of the wing)."),
        ("- The Reynolds number of the tank (2.6e5 to 2.9e5 on the mean chord) is in the "
         "laminar-turbulent transition regime; the paper gives the same warning, and the tests "
         "have no turbulence stimulator."),
        ("- The confidence of NeuralFoil is low for the kitefoil tables (table below): the "
         "section drag of this record is not reliable where the confidence is low."),
        "",
        ("Lift and drag coefficients. The last column is the cut drag of ours over the drag of "
         "the tank (free to tripped)."),
        "",
        *_table(("alpha (deg)", "U (m/s)", "CL tank", "CL free", "CL tripped", "CD tank",
                 "CD free",
                 "CD tripped", "CD free, mast cut", "CD tripped, mast cut", "cut over tank"),
                _kitefoil_rows(item, tank)),
        "",
        *[line for setting in TRANSITIONS for line in (
            (f"Drag coefficient of each term, {setting} (the column \"mast below\" is the part of "
            f"the mast drag of the strips less than {wet_m:.3f} m above the body origin):"),
            "",
            *_table(("alpha (deg)", "U (m/s)", "induced", "front wing", "stabiliser", "mast",
                     "mast below", "fuselage", "Re"), _kitefoil_term_rows(item, tank, setting)),
            "")],
        "Against the RANS at 10 m/s and 0 deg (the values of the RANS are read from Fig. 14):",
        "",
        *_table(("Quantity", "RANS", "ours free", "ours tripped", "Note"), rans_rows),
        "",
        ("NeuralFoil confidence of the kitefoil tables (the build notes; the smallest value of "
         "each table over its branch, the range over the tables of a part; the flap angle of the "
         "smallest value; the value at the flap node nearest 0; the cells of a tripped table "
         "with a sweep that does not reach the stall at the high end):"),
        "",
        *_table(("Part", "Tables", "Smallest, free", "Smallest, tripped",
                 "At flap (deg), tripped",
                 "Flap 0, free", "Flap 0, tripped", "Open high, tripped"), conf_rows),
        "",
        "Health lines of the cases other than the build notes (the stall line):",
        "",
        *([f"- {line}." for line in stall] or ["- none."]),
        "",
        ("Reading (measured, no band). The lift coefficient of ours is "
         f"{_kitefoil_cl_text(item, tank)} from the tank. The cut drag of ours is "
         f"{_kitefoil_cd_text(item, tank)} of the tank drag. Against the RANS the drag with "
         f"the mast cut at 0.200 m is {cut_rans[0]:.2f} (free) and {cut_rans[1]:.2f} "
         "(tripped) of the RANS total. The causes of the differences are not examined."),
        "",
    ]


def _kitefoil_cl_text(item: dict[str, Any], tank: dict[str, Any]) -> str:
    differences = {s: [item[s]["tank"][k]["cl"] - row["cl"] for k, row in enumerate(tank["rows"])]
                   for s in TRANSITIONS}
    return (f"{min(differences['free']):+.3f} to {max(differences['free']):+.3f} (free) and "
            f"{min(differences['tripped']):+.3f} to {max(differences['tripped']):+.3f} (tripped)")


def _kitefoil_cd_text(item: dict[str, Any], tank: dict[str, Any]) -> str:
    ratios = {s: [(c["cd"] - c["cd_section"]["mast"] + c["cd_mast_wet"]) / row["cd"]
                  for c, row in zip(item[s]["tank"], tank["rows"], strict=True)]
              for s in TRANSITIONS}
    return (f"{min(ratios['free']):.2f} to {max(ratios['free']):.2f} (free) and "
            f"{min(ratios['tripped']):.2f} to {max(ratios['tripped']):.2f} (tripped)")


def _step_rows(item: dict[str, Any]) -> list[list[str]]:
    labels = {"boat/none": "Reference boat, stand-in thrust (stage 2)",
              "propelled_boat/none": "Propelled boat, no viscous record",
              "propelled_boat/tripped": "Propelled boat, tripped tables",
              "minipoc_stage2/none": "MiniPOC, no open-water record (stage 2)",
              "minipoc/none": "MiniPOC, open-water records, no viscous record",
              "minipoc/tripped": "MiniPOC, open-water records, tripped tables"}

    def three(values: list[float]) -> str:
        return " / ".join(f"{v:.3f}" for v in values)

    return [[labels[key], three(case["whole_ms"]), three(case["flow_ms"]),
             three(case["host_ms"]),
             f"{case['load_average_before'][0]:.2f} to {case['load_average_after'][0]:.2f}"]
            for key, case in ((f"{n}/{_setting_key(t)}", item["cases"][f"{n}/{_setting_key(t)}"])
                              for n, t in STEP_TIME_CASES)]


def _spread(case: dict[str, Any]) -> str:
    """Item 19: the smallest and the largest of the three whole step times of a case (ms)."""
    return f"{min(case['whole_ms']):.3f} to {max(case['whole_ms']):.3f}"


def _step_cost(item: dict[str, Any], new: str, old: str) -> str:
    cases = item["cases"]
    whole, flow, host = (float(np.median(cases[new][f])) - float(np.median(cases[old][f]))
                         for f in ("whole_ms", "flow_ms", "host_ms"))
    return f"{whole:+.3f} ms (flow step {flow:+.3f} ms, host part {host:+.3f} ms)"


def _force_balance_step_time_section(record: dict[str, Any]) -> list[str]:
    item = record["force_balance_step_time"]
    cases = item["cases"]
    lines = sorted({line for case in cases.values() for line in _other_lines(case["health"])})
    boat_low, boat_high = STEP_TIME_19_34_MS["boat"]
    poc_low, poc_high = STEP_TIME_19_34_MS["minipoc"]
    return [
        "## 19. The step time with the terms of design 19.36",
        "",
        ("What is recorded: the wall time of one `advance` in a release of the trim (design "
         "19.36, record 11). For each case: the trim at 6 m/s, `sim.state(trim)` and "
         "`sim.command(trim)` (and the stand-in thrust `sim.thrust_of(trim)` of a craft with two "
         f"rows), {STEP_TIME_WARM_STEPS} steps, then the p50 of {STEP_TIME_STEPS} steps, "
         f"{STEP_TIME_REPEATS} times: the whole `advance`, the flow step "
         "(`Outputs.flow_step_s`, with the read of its output) and the host part (the whole p50 "
         "minus the flow p50). The method of the quiet session of design 19.34. A state of the "
         "machine: no pass value."),
        "",
        (f"Conditions. One session, {item['warp']} Warp, the GPU of the machine (an RTX 5060 Ti; "
         f"before: {item['gpu_before']}; after: {item['gpu_after']}). Each craft at 6 m/s from "
         "its settled trim state, the free wake on (`free_wake_m` 0, the default of "
         "`hs.Solve`), the craft of `tests/trim_craft.py` (item 17). The 1-minute load "
         f"average of the machine: {item['load_average_before'][0]:.2f} at the start, "
         f"{item['load_average_after'][0]:.2f} at the end; the load of each case is in the "
         "table and has the process of the run in it. The `made_by` of each case has the "
         "keys of before `hs.Solve` (`mesh_plan`, `config`): this item is a time measure, made "
         "alone on a quiet machine, and it was not made again after that change."),
        "",
        *_table(("Craft, 6 m/s", "Whole `advance` (ms)", "Flow step (ms)", "Host part (ms)",
                 "Load average, 1 min"), _step_rows(item)),
        "",
        (f"Health lines of the timed steps other than the build notes: {len(lines)}."),
        "",
        ("Reading (measured). The craft of stage 2 take the time of design 19.34 in this session: "
         f"the boat {_spread(cases['boat/none'])} ms (19.34: {boat_low} to {boat_high} ms), the "
         f"MiniPOC {_spread(cases['minipoc_stage2/none'])} ms "
         f"(19.34: {poc_low} to {poc_high} ms). The difference of the medians of the three "
         "values, against the craft of stage 2 in this session: the propelled boat with the "
         f"tripped tables {_step_cost(item, 'propelled_boat/tripped', 'boat/none')}; the "
         f"MiniPOC with its records and the tripped tables "
         f"{_step_cost(item, 'minipoc/tripped', 'minipoc_stage2/none')}, of which the "
         "open-water records alone (no viscous record) "
         f"{_step_cost(item, 'minipoc/none', 'minipoc_stage2/none')}. The whole step of the "
         f"MiniPOC with all terms is {_spread(cases['minipoc/tripped'])} ms: above the 4 ms "
         "of a step at 250 Hz. The cost is in the host part; its parts were not measured."),
        "",
    ]


def page(record: dict[str, Any]) -> str:
    """The record page (Markdown) of the record file."""
    lines = [
        "# Record of stage 2a",
        "",
        ("Made from `docs/validation/stage2a.json` by `scripts/validate_stage2a.py` (`pixi run "
        "validate-2a`, items 1 to 6 and 8 to 19; `pixi run -e crosscheck crosscheck-ptera`, "
        "item 7). Do not edit this file; `tests/validation/test_record_page.py` checks that it "
        "is current."),
        "",
        ("Fields of the record file that measure the machine, not the solver: `step_time_s` "
        "and `step_time_conditions` of item 6 (a wall time, the worker count and the load "
        "average at the start of the run), `timing` of items 14 and 15 (the times on the GPU "
        "and the state of the GPU), `seconds` of the wing of item 15 (the time of a march), "
        "`solve_s` of item 17 (the time of a trim) and item 19 (the step times, the load "
        "average and the state of the GPU). A second run gives other values for these fields."),
        "",
        ("Values declared, no band (design 19.2 and 19.7, \"Records with no band\"). "
        f"hydrosandbox {record.get('version', '?')}. Unless a section says otherwise: 6 m/s, "
        "chord 0.1 m, density 1025 kg/m^3, `te_fraction` 0.2 and `wake_core` 1 (the defaults of "
        "`hs.Solve`). Items 1 to 14 are made with `free_wake_m=None` (no wake node moves, the "
        "wake of design 19.25), not with the default of `hs.Solve` (0, the free wake of "
        "design 19.31); item 15 compares the two. Items 17 and 19 (design 19.36) use the default "
        "(the free wake is on); item 18 uses None."),
        "",
    ]
    for item, section in (("resolution", _resolution_section), ("camber", _camber_section),
                          ("te_fraction", _wake_section), ("step_ratio", _step_ratio_section),
                          ("flap", _flap_section), ("craft", _craft_section)):
        if item in record:
            lines += section(record)
    lines += _crosscheck_section(record)
    for item, section in (("default_wake", _default_wake_section),
                          ("wake_crossing", _wake_crossing_section),
                          ("spanwise", _spanwise_section), ("layout", _layout_section),
                          ("junction", _junction_section),
                          ("junction_wake", _junction_wake_section),
                          ("engines", _engines_section),
                          ("free_wake", _free_wake_section),
                          ("weber_brebner", _weber_section),
                          ("force_balance_trim", _force_balance_trim_section),
                          ("kitefoil_drag", _kitefoil_drag_section),
                          ("force_balance_step_time", _force_balance_step_time_section)):
        if item in record:
            lines += section(record)
    if "resolution" in record and "camber" in record and "flap" in record:
        lines += _working_resolution(record)
    return "\n".join(lines).rstrip("\n") + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Make the finer reference values of the bands and the record of stage 2a."
    )
    for name in PARTS:
        parser.add_argument(f"--{name}", action="store_true", help=f"run the {name} part")
    parser.add_argument("--record", action="store_true", help="run the record")
    parser.add_argument("--items", nargs="+", choices=RECORD_ITEMS, default=list(RECORD_ITEMS),
                        help="the record items to run (default: all)")
    parser.add_argument("--page", action="store_true",
                        help="make the record page again from the record file and from the "
                             "step ratios of the 20 T meshes of item 13f (the code makes them)")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2),
                        help="the processes of the record (default: half the CPUs)")
    args = parser.parse_args(argv)
    if args.page:
        write_record(json.loads(RECORD_FILE.read_text()))
        return
    chosen = [name for name in PARTS if getattr(args, name)]
    everything = not chosen and not args.record
    if everything:
        chosen = list(PARTS)
    failed: list[str] = []
    if chosen:
        reference = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
        for name in chosen:
            try:
                reference[name] = rounded(PARTS[name]())
            except Exception as error:  # noqa: BLE001 - the record still runs
                failed.append(name)
                print(f"{name}: FAILED: {type(error).__name__}: {error}", flush=True)
                traceback.print_exception(error)
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(json.dumps(reference, sort_keys=True, indent=2) + "\n")
        print(f"written: {OUTPUT.relative_to(ROOT)}")
    if args.record or everything:
        failed += run_record(args.items, args.workers)
    if failed:
        print(f"failed: {', '.join(failed)}; the files keep their old values for these",
              flush=True)
        sys.exit(1)

if __name__ == "__main__":
    main()
