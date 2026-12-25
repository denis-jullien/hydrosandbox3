"""The load law and the start limits of ventilation against measurements: checks 1, 2, 3 and 6 of
`docs/superpowers/specs/2026-12-25-ventilation-design.md`, in `docs/validation/ventilation.md`.

    OPENBLAS_NUM_THREADS=2 pixi run python scripts/validate_ventilation.py [struts] [foils]

All solves are the steady solve of the reference engine (`captive_solve`) with the wave table, and
the lift of thin-section theory (`lift="lattice"`). About one minute.

- `struts`: the points of `tests/data/ventilation/strut_side_force.json`, all strips ventilated,
  with 20 and with 40 strips.
- `foils`: the wings of `hauville2024` (elliptic, 949 mm) and `bot2025` (IQFoil, 900 mm; here a
  straight wing with a linear taper, because its geometry is not published) with heel, 7 m/s. The
  wet solve and the limits give the start; a solve with air on the upper half gives the lift.
  The section is NACA 2413 in place of H105: its coordinates are not in the corpus.
"""

import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

import hydrosandbox as hs
from hydrosandbox.sim.simulator import captive_solve, largest_span_m, wave_setup
from hydrosandbox.sim.ventilation import TIP_DEPTH, start_limits
from hydrosandbox.solver.surface import pose_of
from hydrosandbox.solver.ventilation import AirInput, strip_faces

G = 9.80665
POINTS = Path(__file__).resolve().parents[1] / "tests/data/ventilation/strut_side_force.json"
SPEED_MS, CHORD_M = 7.0, 0.125
SIGMA_V = (101325.0 - 1700.0) / (0.5 * 1000.0 * SPEED_MS**2)

# By eye from fig. 9 of hauville2024 and fig. 6 of bot2025: (wing, heel deg, angle deg, h/c,
# measured C_L on the full wing, ventilated).
FOILS = (
    *(("hauville2024", 28, 6, h, c, v) for h, c, v in (
        (2.0, 0.645, 0), (1.75, 0.62, 0), (1.5, 0.62, 0), (1.44, 0.345, 1), (1.375, 0.495, 1),
        (1.31, 0.33, 1), (1.25, 0.33, 1), (1.0, 0.325, 1), (0.75, 0.315, 1), (0.5, 0.30, 1))),
    *(("hauville2024", 28, 2, h, c, 0) for h, c in (
        (2.0, 0.385), (1.5, 0.355), (1.0, 0.30), (0.5, 0.225))),
    *(("bot2025", 0, 4, h, c, 0) for h, c in ((0.5, 0.405), (0.25, 0.335))),
    *(("bot2025", 20, 4, h, c, v) for h, c, v in (
        (1.25, 0.47, 0), (1.0, 0.42, 0), (0.875, 0.40, 0), (0.75, 0.22, 1))),
    *(("bot2025", 30, 6, h, c, v) for h, c, v in (
        (2.0, 0.625, 0), (1.5, 0.60, 0), (1.25, 0.335, 1), (1.0, 0.325, 1))),
    *(("bot2025", 30, 4, h, c, v) for h, c, v in (
        (2.0, 0.50, 0), (1.5, 0.477, 0), (1.25, 0.30, 1))),
    *(("bot2025", 30, 2, h, c, 0) for h, c in ((1.5, 0.295), (1.0, 0.24), (0.5, 0.18))),
    *(("bot2025", 60, 6, h, c, 0) for h, c in ((2.0, 0.57), (1.0, 0.44), (0.5, 0.37))),
    ("bot2025", 60, 2, 1.0, 0.21, 0))


def section(name: str) -> hs.Airfoil:
    if name[0].isdigit():
        return hs.Airfoil.naca4(name)
    thickness = 0.12 if name == "arc 12" else 0.10
    x = np.linspace(0.0, 1.0, 81)
    y = 2.0 * thickness * x * (1.0 - x)
    return hs.Airfoil.from_points(
        "arc", np.vstack([np.column_stack([x, y])[::-1], np.column_stack([x, -y])[1:]]))


def craft_of(part: Any) -> hs.Craft:
    return hs.Craft("check", axes=hs.Axes.BODY, parts=[part],
                    body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))


def solve_of(name: str, speed_ms: float, chord_m: float, strips: int) -> hs.Solve:
    return hs.Solve(dt_s=chord_m / (6.0 * speed_ms), reference_speed_ms=speed_ms,
                    speed_range_ms=(0.9 * speed_ms, 1.1 * speed_ms), step_ratio_limits=(0.1, 10.0),
                    parts={name: hs.PartMesh(6, least_strips=strips)}, engine="reference",
                    free_surface="wave", lift="lattice", density_kgm3=1000.0)


def points() -> list[tuple[str, str, float, float, list[tuple[float, float]]]]:
    """(figure, section, aspect, chord Froude number, [(angle, coefficient)]) of each series."""
    made = []
    for figure in json.loads(POINTS.read_text())["figures"]:
        axes = np.array(figure["axes"])
        affine = np.linalg.solve(np.column_stack([axes[:, :2], np.ones(3)]), axes[:, 2:])
        for one in figure["series"]:
            at = np.column_stack([one["points"], np.ones(len(one["points"]))]) @ affine
            made.append((figure["name"], figure["section"], figure["aspect"],
                         one["froude_chord"], [(float(a), float(c)) for a, c in at]))
    return made


def strut(case: tuple[Any, ...]) -> list[tuple[float, float]]:
    """The wet and the ventilated coefficient at each angle of one series."""
    _, name, aspect, froude, measured, strips = case
    chord, speed = 0.3, froude * math.sqrt(G * 0.3)
    shape = section(name)
    craft = craft_of(hs.Strut("strut", (
        hs.Section((0.5 * chord, 0.0, -0.5 * chord), chord, shape),
        hs.Section((0.5 * chord, 0.0, aspect * chord), chord, shape))))
    solve = solve_of("strut", speed, chord, strips)
    lay = hs.build(craft, hs.mesh(craft, solve), solve).layout
    faces = strip_faces(craft, lay)
    if name == "flat face":
        faces = faces.flat()
    more: dict[str, Any] = {"span_m": largest_span_m(lay), "pose": pose_of(0.0, 0.0, 0.0),
                            "wave": wave_setup(lay, solve)}
    scale = 0.5 * solve.density_kgm3 * speed**2 * chord * aspect * chord
    upper = float(np.sign(np.mean(lay.normals[:, 1])))
    found = []
    for angle, _ in measured:
        beta = math.radians(angle)
        for sign in (1.0, -1.0):
            nu = speed * np.array([math.cos(beta), sign * math.sin(beta), 0.0, 0.0, 0.0, 0.0])
            wet = captive_solve(lay, solve, nu, {}, **more)
            if np.sum(wet.gamma[lay.te_ring]) > 0.0:
                break
        air = captive_solve(lay, solve, nu, {}, air=AirInput(np.ones(len(lay.te_ring)), faces),
                            **more)
        found.append((upper * wet.loads.part_wrench[0][1] / scale,
                      upper * air.loads.part_wrench[0][1] / scale))
    return found


def wing(name: str) -> tuple[hs.Craft, float, float]:
    """The craft, the wing area and the span."""
    shape = hs.Airfoil.naca4("2413")
    if name == "hauville2024":
        span = 0.949
        share = np.sin(np.linspace(-0.47 * math.pi, 0.47 * math.pi, 21))
        sections = [(s, CHORD_M * math.sqrt(1.0 - s * s)) for s in share]
    else:
        span = 0.9
        sections = [(-1.0, 2.0 * 0.08 / 0.9 - CHORD_M), (0.0, CHORD_M),
                    (1.0, 2.0 * 0.08 / 0.9 - CHORD_M)]
    foil = hs.Foil("foil", tuple(hs.Section((0.5 * c, 0.5 * span * s, 0.0), c, shape)
                                 for s, c in sections))
    area = math.pi / 4.0 * span * CHORD_M if name == "hauville2024" else 0.08
    return craft_of(foil), area, span


def foil(case: tuple[Any, ...]) -> tuple[float, ...]:
    """The wet lift, the lift with air on the upper half, the load of the upper half on its wet
    area, the mild and the severe limit, the height of the tip above calm water in chords."""
    name, heel_deg, angle, depth, _, _ = case
    craft, area, span = wing(name)
    solve = solve_of("foil", SPEED_MS, CHORD_M, 40)
    lay = hs.build(craft, hs.mesh(craft, solve), solve).layout
    heel, alpha = math.radians(heel_deg), math.radians(angle)
    # Positive roll puts starboard down, so the port half goes up.
    pose = pose_of(-depth * CHORD_M, heel, 0.0)
    nu = SPEED_MS * np.array([math.cos(alpha), 0.0, math.sin(alpha), 0.0, 0.0, 0.0])
    more: dict[str, Any] = {"span_m": largest_span_m(lay), "pose": pose,
                            "wave": wave_setup(lay, solve)}
    across = lay.strip_point[:, 1]
    upper = across < 0.0
    q = 0.5 * solve.density_kgm3 * SPEED_MS**2

    def lift(solved: Any) -> float:
        force = solved.loads.part_wrench[0][:3]
        return float(force[0] * math.sin(alpha) - force[2] * math.cos(alpha)) / (q * area)

    wet = captive_solve(lay, solve, nu, {}, **more)
    air = captive_solve(lay, solve, nu, {},
                        air=AirInput(np.where(upper, 1.0, 0.0), strip_faces(craft, lay)), **more)
    mine = upper & (depth * CHORD_M + across * math.sin(heel) > 0.0)
    cl = 2.0 * wet.gamma[lay.te_ring] / (SPEED_MS * lay.strip_chord_m)
    load = float(np.average(cl[mine], weights=(lay.strip_chord_m * lay.strip_width_m)[mine]))
    # The deepest point of the upper half is the middle of the wing.
    froude = SPEED_MS / math.sqrt(G * depth * CHORD_M)
    mild, closure = start_limits(np.array([froude]), np.array([SIGMA_V]))
    out = 0.5 * span * math.sin(heel) / CHORD_M - depth
    return (lift(wet), lift(air), load, float(mild[0]), float(min(mild[0], closure[0])), out)


def struts(pool: ProcessPoolExecutor) -> None:
    series = points()
    first, second = (list(pool.map(strut, [(*one, strips) for one in series]))
                     for strips in (20, 40))
    print("| Test | U/sqrt(g c) | Points | rms error | Mean error | Largest | 40 strips: largest "
          "change |\n|" + "---|" * 7)
    every = []
    for (figure, _, _, froude, measured), found, fine in zip(series, first, second, strict=True):
        error = np.array([air - c for (_, air), (_, c) in zip(found, measured, strict=True)])
        change = max(abs(a[1] - b[1]) for a, b in zip(found, fine, strict=True))
        every += list(error)
        print(f"| {figure} | {froude:g} | {len(error)} | {np.sqrt(np.mean(error**2)):.3f} "
              f"| {error.mean():+.3f} | {np.abs(error).max():.3f} | {change:.4f} |")
    error = np.array(every)
    print(f"| **All** | | {len(error)} | {np.sqrt(np.mean(error**2)):.3f} | {error.mean():+.3f} "
          f"| {np.abs(error).max():.3f} | |")


def foils(pool: ProcessPoolExecutor) -> None:
    print("\n| Wing | Heel, deg | Angle, deg | h/c | Tip above water, chords | Wet C_L | Load of "
          "the upper half | Limit severe, mild | Start severe, mild | Test | C_L ventilated "
          "| C_L of the test |\n|" + "---|" * 12)
    right = [0, 0]
    for case, made in zip(FOILS, pool.map(foil, FOILS), strict=True):
        name, heel, angle, depth, measured, air = case
        wet, dry, load, mild, severe, out = made
        path = out > -TIP_DEPTH
        starts = [path and load > limit for limit in (severe, mild)]
        for k in (0, 1):
            right[k] += starts[k] == bool(air)
        words = ["air" if s else "wet" for s in starts]
        print(f"| {name} | {heel} | {angle} | {depth:g} | {out:+.2f} | {wet:.3f} | {load:.3f} "
              f"| {severe:.3f}, {mild:.3f} | {words[0]}, {words[1]} | {'air' if air else 'wet'} "
              f"| {dry:.3f} | {measured:.3f} |")
    print(f"\nRight: severe {right[0]}, mild {right[1]} of {len(FOILS)}.")


if __name__ == "__main__":
    parts = sys.argv[1:] or ["struts", "foils"]
    with ProcessPoolExecutor(6) as executor:
        for part in parts:
            {"struts": struts, "foils": foils}[part](executor)
