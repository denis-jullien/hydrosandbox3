"""Cross-check of the reference solver with Ptera Software (design section 19.9).

Run: `pixi run -e crosscheck crosscheck-ptera`. Ptera Software (MIT, PyPI `pterasoftware`) is
an independent unsteady ring vortex lattice after Katz and Plotkin. It is in the pixi
environment `crosscheck` only; no file of `src/` imports it.

The cases (the same wing, ring counts and time step in the two codes):

- (a) The rectangular wing of aspect ratio 6, flat (the camber line of a NACA 0012), 8 x 16
  rings of equal spacing in the two directions, no free tip width (ours with `tip_inset` 0 and
  `least_strips` 1, from `wings.rectangular`: Ptera has strips of one width up to the tips, so
  the two codes solve the same lattice),
  chord 0.1 m, 6 m/s,
  `dt = c / (N U)`: an impulsive start at an incidence of 4 degrees, 20 chords of travel, a
  prescribed wake, Kutta-Joukowski loads. The lift and induced drag coefficients at each step.
- (b) The same wing in heave at k = 0.20 about the mean incidence of 4 degrees, 3 periods,
  wake 30 chords: the first harmonic of the lift over the last period. In Ptera Software the
  position of the wing oscillates (`WingMovement`, up = `A sin(w t)`, `A = U tan(1 deg) / w`);
  in our solver the body heave velocity is the time derivative of the same position.

The axes and signs of the two codes differ, so the script compares coefficients and harmonics,
not vector parts. The lift is the force normal to the mean flight path (Ptera: `-forces_W[2]`
in its wind axes; ours: `lift_drag` with the mean velocity), the induced drag the force along
it.

Our solver runs at `te_fraction` 0.25, the value in the Ptera source ("a quarter of the distance
traveled by the trailing edge"), and at 0.2 (our default) beside it.

The published run uses the defaults of Ptera for its vortex core (`OperatingPoint.nu` 1.506e-5
m^2/s, the air value of the default). A diagnostic run of Ptera without the core (the initial
core radius set to 1e-12 m in a wrapper of a private method, and `nu` 1e-12 m^2/s; the Squire
term `1e-4 |gamma|` of the core growth stays; not the published code) shows the cause of the
difference in (a).

The script writes the part `crosscheck` of `docs/validation/stage2a.json` and makes the record
page again (`validate_stage2a.write_record`).
"""

from __future__ import annotations

import json
import math
import time
from importlib.metadata import version
from typing import Any

import numpy as np
import pterasoftware as ps  # pyright: ignore[reportMissingImports]
from numpy.typing import NDArray
from validate_stage2a import (
    CHORD_M,
    DENSITY_KGM3,
    RECORD_FILE,
    SPEED_MS,
    steady_coefficients,
    write_record,
)

import hydrosandbox as hs
from hydrosandbox.validation import wings
from hydrosandbox.validation.measure import harmonic, lift_drag

ASPECT_RATIO = 6.0
CHORDWISE = 8
SPANWISE = 16
INCIDENCE_RAD = math.radians(4.0)
TRAVEL_CHORDS = 20.0
K = 0.20
HEAVE_ANGLE_RAD = math.radians(1.0)
PERIODS = 3
WAKE_CHORDS = 30
TE_FRACTIONS = (0.25, 0.2)
SHOWN_TRAVEL = (1.0, 2.0, 5.0, 10.0, 20.0)
TIP_INSET = 0.0
"""The settings of the two cases (module docstring)."""

SPAN_M = ASPECT_RATIO * CHORD_M
AREA_M2 = SPAN_M * CHORD_M
DT_S = CHORD_M / (CHORDWISE * SPEED_MS)
OMEGA_RAD_S = 2.0 * K * SPEED_MS / CHORD_M
FREQUENCY_HZ = OMEGA_RAD_S / (2.0 * math.pi)
HEAVE_AMPLITUDE_M = SPEED_MS * math.tan(HEAVE_ANGLE_RAD) / OMEGA_RAD_S
PRESSURE_N = 0.5 * DENSITY_KGM3 * SPEED_MS**2 * AREA_M2
IMPULSIVE_STEPS = round(TRAVEL_CHORDS * CHORDWISE) + 1
HEAVE_STEPS = math.floor(PERIODS / FREQUENCY_HZ / DT_S + 1e-9) + 1
MEAN_VELOCITY = np.array([SPEED_MS * math.cos(INCIDENCE_RAD), 0.0,
                          SPEED_MS * math.sin(INCIDENCE_RAD), 0.0, 0.0, 0.0])

SCHEME_DIFFERENCES = (
    ("Rings: the two codes put the leading segment of each ring on the quarter chord of its "
    "panel and the collocation point on the three-quarter chord; the steady ring solver of "
    "Ptera (`SteadyRingVortexLatticeMethodSolver`) and our captive case give the steady values "
    "of the table `steady`."),
    ("Vortex core: Ptera regularises each bound and wake segment with a core of initial radius "
    "0.03 mean chords that grows with the age of a wake ring as "
    "`r_c^2 = r_c0^2 + 4 * 1.25643 * (nu + 1e-4 |gamma|) * age` "
    "(`_aerodynamics_functions.py`; `nu` 1.506e-5 m^2/s by default); in this case no segment "
    "of ours has a core (one lifting part: the wake core of design 19.15 acts at points of "
    "other parts only), only a cut-off at 1e-12 of the segment length on the line of the "
    "segment."),
    ("First wake row: Ptera puts the aft edge of each trailing-edge ring at 0.25 of "
    "(onset minus the motion of the trailing edge by a backward difference of its positions) "
    "times dt behind the trailing edge; ours puts it at `te_fraction` (0.2 by default) of the "
    "onset at the trailing edge from the body velocity of the step times dt."),
    ("Motion: Ptera gets the velocity of each panel point from a backward difference of its "
    "positions (zero at the first step); ours uses the body velocity of the case at each step."),
    ("Loads: Ptera applies Kutta-Joukowski on all four legs of each ring with half the "
    "difference to the neighbour ring on a shared leg, the whole ring side up to the aft corner "
    "of a trailing-edge ring, and the aft leg of a trailing-edge ring with the change of its "
    "circulation in the step; ours applies it on the bound segments that end at the "
    "trailing-edge node (the piece from the node to the aft corner is a shed piece, no load)."),
    ("Unsteady load: both codes use rho dgamma/dt A n with the panel area and a backward "
    "difference; at the first step Ptera takes the change from zero (a large first lift), "
    "ours takes no rate at the first step."),
    ("Wake: both codes move the wake with the onset only (Ptera `prescribed_wake=True`); Ptera "
    "keeps a number of rows (`max_wake_rows`), ours a length behind the trailing edge."),
)
"""One sentence for each difference of the scheme, read in the Ptera source (version of
`pterasoftware` in the environment `crosscheck`, `unsteady_ring_vortex_lattice_method.py`)."""


# Ptera Software


def _airplane() -> Any:
    """The wing in Ptera geometry axes (x aft, y right, z up): one wing from y = -b/2 to b/2,
    the leading edge at x = -c/4 (the quarter chord on the origin, as our test wing)."""
    airfoil = ps.geometry.airfoil.Airfoil(name="naca0012")
    sections = [
        ps.geometry.wing_cross_section.WingCrossSection(
            airfoil=airfoil, num_spanwise_panels=SPANWISE, chord=CHORD_M,
            Lp_Wcsp_Lpp=(0.0, 0.0, 0.0), spanwise_spacing="uniform"),
        ps.geometry.wing_cross_section.WingCrossSection(
            airfoil=airfoil, num_spanwise_panels=None, chord=CHORD_M,
            Lp_Wcsp_Lpp=(0.0, SPAN_M, 0.0), spanwise_spacing=None),
    ]
    wing = ps.geometry.wing.Wing(
        wing_cross_sections=sections, name="wing", Ler_Gs_Cgs=(-0.25 * CHORD_M, -SPAN_M / 2, 0.0),
        num_chordwise_panels=CHORDWISE, chordwise_spacing="uniform")
    return ps.geometry.airplane.Airplane(wings=[wing], name="ar6", s_ref=AREA_M2, c_ref=CHORD_M,
                                         b_ref=SPAN_M)


def _without_core() -> Any:
    """The Ptera solver class with its initial core radius set to 1e-12 m (diagnostic; the
    caller also sets `nu` to 1e-12 m^2/s)."""
    module = ps.unsteady_ring_vortex_lattice_method
    base = module.UnsteadyRingVortexLatticeMethodSolver

    class WithoutCore(base):  # pyright: ignore[reportUntypedBaseClass]
        def _collapse_geometry(self) -> None:
            super()._collapse_geometry()
            self._currentStackBoundRc0s[:] = 1e-12
            self._currentStackWakeRc0s[:] = 1e-12

    return WithoutCore


def ptera_forces(*, heave: bool, core: bool) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The lift and the induced drag (N) at each step of a Ptera run: `-forces_W[2]` and
    `-forces_W[0]` in its wind axes (the mean flight path at 4 degrees)."""
    airplane = _airplane()
    wing = airplane.wings[0]
    sections = [ps.movements.wing_cross_section_movement.WingCrossSectionMovement(
        base_wing_cross_section=section) for section in wing.wing_cross_sections]
    if heave:
        motion = {"ampLer_Gs_Cgs": (0.0, 0.0, HEAVE_AMPLITUDE_M),
                  "periodLer_Gs_Cgs": (0.0, 0.0, 1.0 / FREQUENCY_HZ),
                  "spacingLer_Gs_Cgs": ("sine", "sine", "sine")}
        rows, steps = WAKE_CHORDS * CHORDWISE, HEAVE_STEPS
    else:
        motion, rows, steps = {}, None, IMPULSIVE_STEPS
    wing_movement = ps.movements.wing_movement.WingMovement(
        base_wing=wing, wing_cross_section_movements=sections, **motion)
    airplane_movement = ps.movements.airplane_movement.AirplaneMovement(
        base_airplane=airplane, wing_movements=[wing_movement])
    viscosity = {} if core else {"nu": 1e-12}
    point = ps.operating_point.OperatingPoint(rho=DENSITY_KGM3, vCg__E=SPEED_MS,
                                              alpha=math.degrees(INCIDENCE_RAD), **viscosity)
    movement = ps.movements.movement.Movement(
        airplane_movements=[airplane_movement],
        operating_point_movement=ps.movements.operating_point_movement.OperatingPointMovement(
            base_operating_point=point),
        delta_time=DT_S, num_steps=steps, max_wake_rows=rows)
    problem = ps.problems.UnsteadyProblem(movement=movement)
    solver_class = (ps.unsteady_ring_vortex_lattice_method.UnsteadyRingVortexLatticeMethodSolver
                    if core else _without_core())
    solver = solver_class(unsteady_problem=problem)
    solver.run(prescribed_wake=True, show_progress=False)
    forces = np.array([problem_n.airplanes[0].forces_W for problem_n in solver.steady_problems])
    if heave:
        heights = [problem_n.airplanes[0].wings[0].Ler_Gs_Cgs[2]
                   for problem_n in solver.steady_problems]
        expected = HEAVE_AMPLITUDE_M * np.sin(OMEGA_RAD_S * DT_S * np.arange(steps))
        assert np.allclose(heights, expected, rtol=0.0, atol=1e-12), "Ptera time is not n dt"
    assert forces.shape == (steps, 3)
    return -forces[:, 2], -forces[:, 0]


def ptera_steady() -> tuple[float, float]:
    """The lift and induced drag coefficients of the Ptera steady ring solver at 4 degrees."""
    point = ps.operating_point.OperatingPoint(rho=DENSITY_KGM3, vCg__E=SPEED_MS,
                                              alpha=math.degrees(INCIDENCE_RAD))
    problem = ps.problems.SteadyProblem(airplanes=[_airplane()], operating_point=point)
    solver = ps.steady_ring_vortex_lattice_method.SteadyRingVortexLatticeMethodSolver(problem)
    solver.run()
    forces = solver.airplanes[0].forces_W
    return -forces[2] / PRESSURE_N, -forces[0] / PRESSURE_N


# Our solver


def ours_steady() -> tuple[float, float]:
    """The lift and induced drag coefficients of our captive case at 4 degrees."""
    vessel, plan = wings.rectangular(aspect_ratio=ASPECT_RATIO, chord_m=CHORD_M,
                                     chordwise=CHORDWISE, spanwise=SPANWISE, speed_ms=SPEED_MS,
                                     tip_inset=TIP_INSET)
    values = steady_coefficients(vessel, plan, INCIDENCE_RAD, AREA_M2)
    return values.lift_coefficient, values.drag_coefficient


def ours_forces(
    *, te_fraction: float, heave: str | None
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The lift and the induced drag (N) at each step of our run (`lift_drag` with the mean
    velocity). `heave`: None (impulsive start), "exact" (the heave velocity is the derivative
    of the Ptera position law) or "ptera" (the backward difference of the Ptera positions, zero
    at the first step, as Samples at the step times)."""
    vessel, plan = wings.rectangular(aspect_ratio=ASPECT_RATIO, chord_m=CHORD_M,
                                     chordwise=CHORDWISE, spanwise=SPANWISE, speed_ms=SPEED_MS,
                                     tip_inset=TIP_INSET)
    assert plan.dt_s == DT_S
    steps = IMPULSIVE_STEPS if heave is None else HEAVE_STEPS
    wake_m = (TRAVEL_CHORDS + 5.0 if heave is None else WAKE_CHORDS) * CHORD_M
    config = hs.Config(dt_s=DT_S, density_kgm3=DENSITY_KGM3,
                       model=hs.Lattice(te_fraction=te_fraction, wake_length_m=wake_m,
                                        free_wake_m=None))
    sim = hs.build(vessel, hs.mesh(vessel, plan), config, engine="reference")
    surge, mean_heave = float(MEAN_VELOCITY[0]), float(MEAN_VELOCITY[2])
    time_s = np.arange(steps) * DT_S
    # The body z axis is down; the Ptera position is up, A sin(w t): the heave velocity is
    # -A w cos(w t) = A w sin(w t - pi / 2).
    heave_law: Any
    if heave == "exact":
        heave_law = hs.Sine(mean_heave, HEAVE_AMPLITUDE_M * OMEGA_RAD_S, FREQUENCY_HZ,
                            phase_rad=-math.pi / 2.0)
    elif heave == "ptera":
        up = HEAVE_AMPLITUDE_M * np.sin(OMEGA_RAD_S * time_s)
        rate = np.concatenate(([0.0], -np.diff(up) / DT_S))
        heave_law = hs.Samples(tuple(time_s.tolist()), tuple((mean_heave + rate).tolist()))
    else:
        heave_law = mean_heave
    case = hs.Prescribed({hs.flight.surge: surge, hs.flight.heave: heave_law},
                         duration_s=(steps - 1) * DT_S)
    result = sim.prescribed(case)
    assert result.time_s is not None and len(result.time_s) == steps, result.health
    return lift_drag(result.total_wrench_body, MEAN_VELOCITY)


# The comparison


def _at_travel(values: NDArray[np.float64]) -> list[float]:
    return [float(values[round(x * CHORDWISE)]) for x in SHOWN_TRAVEL]


def impulsive_values(lift: NDArray[np.float64], drag: NDArray[np.float64]) -> dict[str, Any]:
    """The coefficients at `SHOWN_TRAVEL`."""
    return {"travel": list(SHOWN_TRAVEL), "lift_coefficient": _at_travel(lift / PRESSURE_N),
            "induced_drag_coefficient": _at_travel(drag / PRESSURE_N)}


def impulsive_difference(
    ours: tuple[NDArray[np.float64], NDArray[np.float64]],
    ptera: tuple[NDArray[np.float64], NDArray[np.float64]],
) -> dict[str, float]:
    """Ours over Ptera minus 1: the largest (signed) from 1 chord of travel, and at the end."""
    after = np.arange(IMPULSIVE_STEPS) >= CHORDWISE
    found: dict[str, float] = {}
    for name, mine, theirs in (("lift", ours[0], ptera[0]), ("induced_drag", ours[1], ptera[1])):
        relative = mine / theirs - 1.0
        worst = int(np.argmax(np.where(after, np.abs(relative), -1.0)))
        found[f"{name}_largest_after_1_chord"] = float(relative[worst])
        found[f"{name}_largest_at_travel"] = worst / CHORDWISE
        found[f"{name}_end"] = float(relative[-1])
    return found


def heave_values(lift: NDArray[np.float64]) -> dict[str, float]:
    """The first harmonic of the lift over the last period: its size (N) and its phase
    (degrees) against the position law `sin(w t)` (up) of the wing."""
    amplitude = harmonic(np.arange(HEAVE_STEPS) * DT_S, lift, FREQUENCY_HZ)
    return {"amplitude_n": abs(amplitude), "phase_deg": math.degrees(np.angle(1j * amplitude))}


def _timed(label: str, run: Any, **arguments: Any) -> Any:
    start = time.perf_counter()
    found = run(**arguments)
    print(f"{label}: {time.perf_counter() - start:.1f} s", flush=True)
    return found


def main() -> None:
    runs: dict[str, tuple[NDArray[np.float64], NDArray[np.float64]]] = {}
    for core, name in ((True, "ptera"), (False, "ptera_without_core")):
        runs[f"impulsive/{name}"] = _timed(f"{name} impulsive", ptera_forces, heave=False,
                                           core=core)
        runs[f"heave/{name}"] = _timed(f"{name} heave", ptera_forces, heave=True, core=core)
    for te in TE_FRACTIONS:
        runs[f"impulsive/ours_te_{te:g}"] = _timed(f"ours te {te:g} impulsive", ours_forces,
                                                   te_fraction=te, heave=None)
        runs[f"heave/ours_te_{te:g}"] = _timed(f"ours te {te:g} heave", ours_forces,
                                               te_fraction=te, heave="exact")
        runs[f"heave/ours_te_{te:g}_ptera_velocity"] = _timed(
            f"ours te {te:g} heave, Ptera velocity", ours_forces, te_fraction=te, heave="ptera")

    impulsive = {key.split("/")[1]: impulsive_values(*value)
                 for key, value in runs.items() if key.startswith("impulsive/")}
    differences = {
        f"{ours}_against_{ptera}": impulsive_difference(runs[f"impulsive/{ours}"],
                                                        runs[f"impulsive/{ptera}"])
        for ours in (f"ours_te_{te:g}" for te in TE_FRACTIONS)
        for ptera in ("ptera", "ptera_without_core")
    }
    heave = {key.split("/")[1]: heave_values(value[0])
             for key, value in runs.items() if key.startswith("heave/")}
    steady = {name: dict(zip(("lift_coefficient", "induced_drag_coefficient"),
                             _timed(f"{name} steady", run), strict=True))
              for name, run in (("ptera", ptera_steady), ("ours", ours_steady))}
    crosscheck = {
        "ptera_version": version("pterasoftware"),
        "settings": {
            "aspect_ratio": ASPECT_RATIO, "chordwise": CHORDWISE, "spanwise": SPANWISE,
            "tip_inset": TIP_INSET, "chord_m": CHORD_M, "speed_ms": SPEED_MS,
            "density_kgm3": DENSITY_KGM3,
            "dt_s": DT_S, "incidence_rad": INCIDENCE_RAD, "travel_chords": TRAVEL_CHORDS,
            "k": K, "heave_amplitude_m": HEAVE_AMPLITUDE_M, "periods": PERIODS,
            "wake_chords": WAKE_CHORDS, "te_fractions": list(TE_FRACTIONS),
        },
        "steady": steady,
        "impulsive": impulsive,
        "impulsive_differences": differences,
        "heave": heave,
        "scheme_differences": list(SCHEME_DIFFERENCES),
    }
    record = json.loads(RECORD_FILE.read_text()) if RECORD_FILE.exists() else {}
    record["crosscheck"] = crosscheck
    write_record(record)


if __name__ == "__main__":
    main()
