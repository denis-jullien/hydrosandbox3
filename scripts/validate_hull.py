"""The checks of the hull contact against measurements and CFD: the record
`docs/validation/hull.md` (designs `docs/superpowers/specs/2026-12-23-hull-contact-design.md`,
section 7, `2026-12-24-poc-hull-contact-design.md`, section 6, and
`2026-12-25-hull-take-off-landing-design.md`, section 6) and of the board of the SiFly
(`2026-12-24-sifly-take-off-design.md`, T4 to T6; the record `docs/validation/sifly.md`).

    pixi run python scripts/validate_hull.py wedges
    pixi run python scripts/validate_hull.py float|steps|cfd|crash --store <folder> [--vessel poc]
    pixi run python scripts/validate_hull.py float|steps|tow --store <folder> --vessel sifly
    pixi run python scripts/validate_hull.py plate
    pixi run python scripts/validate_hull.py ferry
    pixi run python scripts/validate_hull.py landing
    pixi run python scripts/validate_hull.py measured
    pixi run python scripts/validate_hull.py waves
    HS_STORE=<folder> pixi run python scripts/validate_hull.py flight

Each check prints its table and ends in about 1 minute (`flight`: 2 minutes, a GPU). `<folder>` is
a store with the hull tables of the vessel (`hs hull vessels/minipoc/minipoc.py --kept <folder>`,
`vessels/poc/poc.py` or `vessels/sifly/sifly.py`); for `flight`, of the MiniPOC only, it has the
drag tables too.
"""

import argparse
import csv
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from itertools import pairwise
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np

import hydrosandbox as hs
from hydrosandbox.hull.forces import Fluid, HullStrips, Pose, pile_up
from hydrosandbox.hull.kept import apart_m, kept_strips, triangles
from hydrosandbox.hull.radiation import radiation_tables
from hydrosandbox.hull.section import added_mass_m2
from hydrosandbox.hull.tables import StationTables, one_blas_thread, station_tables
from hydrosandbox.hull.wave import wave_drag, with_hollow
from hydrosandbox.sim import body
from hydrosandbox.sim.hulls import FlightHulls
from hydrosandbox.sim.statics import G_MS2
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[1]
WATER = Fluid(1025.0, 1.2e-6, G_MS2)
# smiley1952 table II, the landings with speed: run, trim (deg), sinking and forward speed (ft/s),
# peak load (g), draught at the peak and largest draught (ft; 0: not in the table), weight (lb).
# A V hull with a beam of 3.4 ft and 22.5 deg of deadrise, on a carriage of 5400 lb.
LANDINGS = (
    (4, 3.2, 10.1, 80.0, 4.81, 0.36, 0.55, 1177), (5, 3.2, 10.7, 56.7, 4.41, 0.39, 0.68, 1177),
    (6, 6.3, 10.5, 57.2, 4.58, 0.46, 0.64, 1177), (7, 9.3, 7.2, 89.0, 3.77, 0.40, 0.43, 1177),
    (8, 9.3, 10.2, 56.6, 4.57, 0.50, 0.62, 1177), (9, 9.3, 6.9, 80.2, 3.73, 0.41, 0.42, 1177),
    (10, 12.4, 8.7, 78.8, 4.84, 0.46, 0.48, 1177), (11, 12.4, 8.9, 80.0, 5.15, 0.48, 0.51, 1177),
    (12, 12.4, 10.8, 57.9, 4.88, 0.58, 0.68, 1177), (13, 12.4, 10.6, 46.7, 4.17, 0.60, 0.75, 1177),
    (14, 12.4, 10.5, 45.9, 4.08, 0.57, 0.75, 1177), (15, 20.5, 10.5, 38.0, 3.67, 0.67, 0.80, 1177),
    (16, 30.3, 10.8, 22.2, 2.24, 0.91, 1.34, 1177), (19, 6.3, 8.0, 82.8, 3.02, 0.51, 0.66, 2369),
    (20, 6.3, 11.1, 82.8, 4.64, 0.55, 0.80, 2369), (21, 6.3, 11.1, 62.8, 3.92, 0.57, 0.89, 2369),
    (22, 12.4, 7.8, 81.8, 3.53, 0.54, 0.58, 2369), (23, 12.4, 11.0, 45.2, 3.13, 0.68, 1.05, 2369),
    (24, 15.4, 11.3, 62.5, 4.24, 0.72, 0.86, 2369), (25, 15.4, 11.4, 45.4, 3.14, 0.79, 1.10, 2369),
    (26, 20.5, 7.7, 81.8, 4.13, 0.53, 0.54, 2369), (27, 20.5, 10.8, 82.4, 5.59, 0.63, 0.67, 2369),
    (28, 20.5, 11.1, 62.9, 4.31, 0.74, 0.84, 2369), (29, 20.5, 10.9, 40.8, 2.88, 0.84, 1.14, 2369),
    (30, 30.3, 11.2, 42.8, 2.95, 0, 0, 2369),
)
# tveitnes2001 table 6-1: the slamming coefficient F / (rho w^2 z) of the drop tests; at 60 deg
# there is no test, so the value is of his CFD.
WEDGES = {5: 825.0, 10: 180.0, 15: 72.1, 30: 12.9, 45: 3.56, 60: 0.818}


@dataclass(frozen=True)
class Vessel:
    """One craft and the values of its checks."""

    craft: Path
    cfd: Path | None
    """The CFD cases, or None: the next three values are then not read."""
    cfd_point_m: tuple[float, float, float]
    """The point of the CFD poses (and moments), body axes."""
    cfd_hulls: tuple[str, ...]
    """The hulls that the loads of the CFD are for."""
    cfd_body_axes: bool
    """The lift and the drag of the CFD are along the axes of the body, not level."""
    float_from_m: float
    """The depth of the origin from which `float` starts: near the answer, or the solution is a
    boat that stands on its end."""
    dt_s: float
    fine_s: float
    """The step of the reference of `steps`."""
    mean_s: float
    end_s: float
    carried: bool
    """In `steps` the foils carry the weight, so it is left out."""
    contacts: tuple[tuple[float, ...], ...]
    """(speed down m/s, trim deg, forward speed m/s, heel deg, side speed m/s)."""
    crashes: tuple[tuple[float, ...], ...] = ()
    """The same five values for `crash`."""
    crash_s: float = 0.0


VESSELS = {
    "minipoc": Vessel(
        ROOT / "vessels/minipoc/minipoc.py", ROOT / "docs/validation/hull_cfd_minipoc.csv",
        (0.862667, 0.0, -0.266667), ("hull_stbd", "hull_port"), False,
        0.1, 5e-3, 2.5e-4, 0.02, 0.2, False,
        ((0.5, 0, 0, 0, 0), (1, 0, 0, 0, 0), (2, 0, 0, 0, 0), (1, 3, 0, 0, 0), (0.5, 3, 6, 0, 0),
         (1, -3, 6, 0, 0), (0.5, 1, 6, 8, 0), (0.5, 2, 6, 0, 1.0)),
        ((1, 2, 6, 0, 0), (1, -5, 6, 0, 0), (1.5, -10, 6, 0, 0), (1.5, -15, 6, 0, 0),
         (1, 2, 6, 25, 0), (1.5, -15, 6, 25, 0)), 1.5),
    "poc": Vessel(
        ROOT / "vessels/poc/poc.py", ROOT / "docs/validation/hull_cfd_poc.csv",
        (6.439597, 0.0, 0.0), ("hull_port",), True,
        1.0, 12.5e-3, 5e-4, 0.05, 0.5, True,
        ((1, 0, 0, 0, 0), (2, 0, 0, 0, 0), (0.5, 0, 12.86, 0, 0), (1, 0, 12.86, 0, 0),
         (2, 0, 12.86, 0, 0), (1, 2, 12.86, 0, 0), (1, -2, 12.86, 0, 0), (0.5, 0, 12.86, 8, 0),
         (0.5, 0, 12.86, 20, 0), (0.5, 0, 12.86, 20, 1), (1, 0, 18, 0, 0), (1, 3, 7.7, 0, 0)),
        ((1.5, 2, 12.86, 0, 0), (1.5, -5, 12.86, 0, 0), (2.5, -10, 12.86, 0, 0),
         (2.5, -15, 12.86, 0, 0), (1.5, 2, 12.86, 25, 0), (2.5, -15, 12.86, 25, 0)), 3.0),
    "sifly": Vessel(
        ROOT / "vessels/sifly/sifly.py", None, (0.0, 0.0, 0.0), (), False,
        0.06, 5e-3, 2.5e-4, 0.02, 0.3, False,
        ((0.25, 0, 0, 0, 0), (0.5, 0, 0, 0, 0), (1, 0, 0, 0, 0), (0.5, 0, 4.5, 0, 0),
         (0.5, -2, 4.5, 0, 0), (0.5, 3, 4.5, 0, 0), (1, 3, 4.5, 0, 0), (0.5, 2, 4.5, 8, 0),
         (0.5, 5, 3, 0, 0))),
}


def wedges() -> None:
    """C3: the entry of a wedge with dry chines."""
    print("| Deadrise | Measured | No pile-up | HS (`garme2005` factor) | Factor pi/2 |")
    print("|---|---|---|---|---|")
    for deg, measured in WEDGES.items():
        slope = np.tan(np.radians(deg))
        line = np.array([[-1 / slope, 0.0], [0.0, 1.0], [1 / slope, 0.0]])
        unit = added_mass_m2([line])[1, 1]  # the added mass is unit * z^2, the force 2 unit C^2
        factors = (1.0, float(pile_up(1.0, 2 / slope)), np.pi / 2)
        errors = (f"{100 * (2 * unit * c * c / measured - 1):+.0f} %" for c in factors)
        print(f"| {deg} deg | {measured:g} | " + " | ".join(errors) + " |")


class Boat:
    """The vessel on its hulls alone: its mass and inertia, no foil."""

    def __init__(self, vessel: Vessel, store: Path) -> None:
        self.vessel = vessel
        self.craft = hs.load(vessel.craft).craft
        self.strips = []
        for hull in self.craft.hulls:
            strips = kept_strips(hull, Store(store), WATER, apart_m(hull, self.craft.hulls))
            if strips is None:
                raise SystemExit(f"{store} has no tables of {hull.name}: run hs hull "
                                 f"{vessel.craft}")
            self.strips.append(strips)
        rigid = self.craft.body
        parts = [(rigid.mass_kg, np.array(rigid.cg_m), np.array(rigid.inertia_cg_kgm2))]
        parts += [(p.mass_kg, np.array(p.position_m), np.zeros((3, 3)))
                  for p in self.craft.parts if isinstance(p, hs.PointMass)]
        self.mass = sum(m for m, _, _ in parts)
        self.cg = sum((m * c for m, c, _ in parts), np.zeros(3)) / self.mass
        self.matrix = np.zeros((6, 6))
        for mass, (x, y, z), inertia in parts:
            cross = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
            self.matrix += np.block([[mass * np.eye(3), -mass * cross],
                                     [mass * cross, inertia - mass * cross @ cross]])

    def water(self, pose: Pose, nu: np.ndarray) -> np.ndarray:
        """The steady wrench of the water at `pose` and `nu`."""
        return sum((s.load(start=pose, end=pose, nu=nu, dt_s=5e-4).wrench for s in self.strips),
                   np.zeros(6))

    def weight(self, rotation: np.ndarray) -> np.ndarray:
        force = self.mass * G_MS2 * rotation[2]
        return np.r_[force, np.cross(self.cg, force)]

    def lowest_m(self, rotation: np.ndarray) -> float:
        """The depth of the lowest point below the body origin."""
        pose, calm = Pose(rotation, np.zeros(3)), np.zeros(len(self.strips[0].x_m))
        return max(float(s.immersion_m(pose, calm).max()) for s in self.strips) * float(
            np.hypot(rotation[2, 1], rotation[2, 2]))

    def fall(self, contact: tuple[float, ...], dt: float, gap_m: float,
             end_s: float) -> np.ndarray:
        """A contact with no foils and no thrust: for each step the upward and the backward
        acceleration of the centre of gravity (level axes, g), the roll and the pitch (deg), the
        depth of the origin and the largest immersion of a station (m) and the forward speed
        (m/s)."""
        down, trim, forward, heel, side = contact
        q = body.quaternion(np.radians(heel), np.radians(trim))
        r = body.rotation(q)
        nu = np.r_[r.T @ [forward, side, down], 0.0, 0.0, 0.0]
        p = np.array([0.0, 0.0, -self.lowest_m(r) - gap_m])
        hulls = FlightHulls({str(i): each for i, each in enumerate(self.strips)})
        last, rows = None, []
        for _ in range(round(end_s / dt)):
            r = body.rotation(q)
            last = hulls.step(p, q, nu, dt, 0.0, None, last)
            out = (body.middle_update if last.wet else body.body_update)(
                mass=self.matrix, inertia=last.added,
                momentum_before=self.matrix @ nu, relative_now=np.zeros(6), nu=nu,
                accel_before=np.zeros(6), held=(), dt_s=dt,
                wrench=last.wrench + self.weight(r) * (not self.vessel.carried))
            moves = 0.5 * (nu + out.nu) if last.wet else out.nu
            nu, a = out.nu, out.accel
            q, p = body.pose_step(q, p, moves, dt)
            r = body.rotation(q)
            g = r @ (a[:3] + np.cross(a[3:], self.cg) + np.cross(moves[3:], moves[:3])) / G_MS2
            rows.append((-g[2], -g[0], *np.degrees(body.roll_pitch(q)), p[2],
                         max((float(x.immersion_m.max()) for x in last.loads if x is not None),
                             default=0.0),
                         float(r[0] @ nu[:3])))
        return np.array(rows)

    def drop(self, contact: tuple[float, ...], dt: float,
             gap_m: float) -> tuple[float, float, float, float]:
        """A free contact: the largest upward acceleration (mean over `mean_s`, g), and the roll,
        the pitch (deg) and the depth of the origin (m) at the end."""
        rows = self.fall(contact, dt, gap_m, self.vessel.end_s)
        n = round(self.vessel.mean_s / dt)
        up = float(np.convolve(rows[:, 0], np.ones(n) / n, "valid").max())
        roll, pitch, depth = rows[-1, 2:5]
        return up, float(roll), float(pitch), float(depth)


def _wet_volume(tri: np.ndarray) -> tuple[float, np.ndarray]:
    """The volume of the closed mesh (T, 3, 3) below z = 0 and its centroid: each triangle cut at
    the plane. The missing lid is at z = 0 and adds nothing to the volume or its x moment."""
    parts = []
    for t in tri[(tri[..., 2] > 0).any(axis=1)]:
        poly = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            if t[a, 2] > 0:
                poly.append(t[a])
            if (t[a, 2] > 0) != (t[b, 2] > 0):
                poly.append(t[a] + (t[b] - t[a]) * t[a, 2] / (t[a, 2] - t[b, 2]))
        parts += [(poly[0], poly[k], poly[k + 1]) for k in range(1, len(poly) - 1)]
    q = np.array(parts)
    v = np.einsum("ij,ij->i", q[:, 0], np.cross(q[:, 1], q[:, 2])) / 6
    return float(v.sum()), (v[:, None] * q.sum(axis=1) / 4).sum(axis=0) / v.sum()


def floating(vessel: Vessel, store: Path) -> None:
    """C4: the floating position of the hulls alone, from the tables and from the mesh."""
    boat = Boat(vessel, store)
    tri = [triangles(h) + np.array(h.placement.at_m) for h in boat.craft.hulls]

    def by_tables(z: float, pitch: float) -> np.ndarray:
        r = body.rotation(body.quaternion(0.0, pitch))
        w = boat.water(Pose(r, np.array([0.0, 0.0, z])), np.zeros(6)) + boat.weight(r)
        return w[[2, 4]] / (boat.mass * G_MS2)

    def by_mesh(z: float, pitch: float) -> np.ndarray:
        r = body.rotation(body.quaternion(0.0, pitch))
        found = [_wet_volume(t @ r.T + [0.0, 0.0, z]) for t in tri]
        volume = sum(v for v, _ in found)
        x = sum(v * c[0] for v, c in found) / volume
        lift = WATER.density_kgm3 * volume / boat.mass
        return np.array([1 - lift, lift * x - (r @ boat.cg)[0]])

    def solve(f: Any) -> np.ndarray:
        at = np.array([vessel.float_from_m, 0.0])
        for _ in range(12):
            here = f(*at)
            slope = np.column_stack([(f(*(at + d)) - f(*(at - d))) / 2e-4
                                     for d in 1e-4 * np.eye(2)])
            at = at - np.linalg.solve(slope, here)
        return at

    mesh, tables = solve(by_mesh), solve(by_tables)
    print(f"mesh: origin {mesh[0]:.5f} m below the water, trim {np.degrees(mesh[1]):.4f} deg")
    print(f"tables: {1e3 * (tables[0] - mesh[0]):+.3f} mm, "
          f"{np.degrees(tables[1] - mesh[1]):+.4f} deg")


def _contact(args: tuple[Vessel, Path, tuple[float, ...]]) -> str:
    vessel, store, contact = args
    boat, dt = Boat(vessel, store), vessel.dt_s
    g0, *end0 = boat.drop(contact, vessel.fine_s, 2e-4)
    runs = np.array([boat.drop(contact, dt, 2e-4 + contact[0] * dt * f)
                     for f in np.arange(0.0, 1.0, 0.125)])
    error = 100 * (runs[:, 0] / g0 - 1)
    roll, pitch, depth = abs(runs[:, 1:] - end0).max(axis=0)
    down, trim, forward, heel, side = contact
    return (f"| {down} | {trim} | {forward} | {heel} | {side} | {g0:.3f} | {error.mean():+.1f} % "
            f"| {error.min():+.1f} to {error.max():+.1f} % | {roll:.3f} | {pitch:.3f} | "
            f"{1e3 * depth:.1f} |")


def steps(vessel: Vessel, store: Path) -> None:
    """C5 and P4: contacts at the step of the vessel, at 8 places of the contact in a step,
    against a fine step."""
    print(f"Steps of {1e3 * vessel.dt_s:g} ms against {1e3 * vessel.fine_s:g} ms, "
          f"{vessel.end_s:g} s; the weight is {'carried' if vessel.carried else 'free'}.\n")
    print("| Down m/s | Trim deg | Forward m/s | Heel deg | Side m/s | Mean of "
          f"{1e3 * vessel.mean_s:g} ms, g | Error, mean of 8 | Error, range | Roll error deg | "
          "Pitch error deg | Height error mm |")
    print("|" + "---|" * 11)
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        for row in pool.map(_contact, [(vessel, store, c) for c in vessel.contacts]):
            print(row)


def cfd(vessel: Vessel, store: Path) -> None:
    """C6 and P5: the steady loads of the hulls against the CFD. A case is in the medians when the
    lift of the CFD is more than 0.7 % of the weight of its hulls."""
    if vessel.cfd is None:
        raise SystemExit("this vessel has no CFD cases")
    boat = Boat(vessel, store)
    names = [h.name for h in boat.craft.hulls]
    boat.strips = [boat.strips[names.index(name)] for name in vessel.cfd_hulls]
    weight = boat.mass * G_MS2 * len(boat.strips) / len(names)
    with vessel.cfd.open(newline="") as file:
        rows = list(csv.DictReader(line for line in file if not line.startswith("#")))
    point = np.array(vessel.cfd_point_m)
    beam = float(boat.strips[0].tables.beam_m.max())
    found, given, froude, length_froude = [], [], [], []
    print("| Set | Speed kt | Trim deg | Point height m | C_v | Lift CFD, N | Lift HS | "
          "Drag CFD, N | HS | Pitch moment CFD, N m | HS |")
    print("|" + "---|" * 11)
    for row in rows:
        speed, trim, high = (float(row[k]) for k in ("speed_kts", "trim_deg", "point_height_m"))
        ms = speed * 1852 / 3600
        r = body.rotation(body.quaternion(0.0, np.radians(trim)))
        pose = Pose(r, np.array([0.0, 0.0, -high - (r @ point)[2]]))
        w = boat.water(pose, np.r_[r.T @ [ms, 0.0, 0.0], 0.0, 0.0, 0.0])
        force = w[:3] if vessel.cfd_body_axes else r @ w[:3]
        hs_value = (-force[2], -force[0], w[4] - np.cross(point, w[:3])[1])
        value = tuple(float(row[k] or "nan") for k in ("lift_n", "drag_n", "pitch_moment_nm"))
        found.append(hs_value)
        given.append(value)
        froude.append(ms / np.sqrt(G_MS2 * beam))
        strips = boat.strips[0]
        wet_m = (strips.immersion_m(pose, np.zeros(len(strips.x_m))) > 0.0).sum()
        length_froude.append(ms / np.sqrt(G_MS2 * max(wet_m, 1) * strips.tables.length_m))
        pairs = " | ".join("no value | " + f"{a:.0f}" if np.isnan(b) else f"{b:.0f} | {a:.0f}"
                           for a, b in zip(hs_value, value, strict=True))
        print(f"| {row['set']} | {speed:.2f} | {trim:g} | {high:.3f} | {froude[-1]:.1f} | "
              f"{pairs} |")
    lift = np.array(given)[:, 0]
    least = np.array([0.05 * weight, 0.01 * weight, 0.05 * weight * 2.0])
    share = 100 * (np.array(found) - given) / np.maximum(np.abs(given), least)
    length_froude = np.array(length_froude)
    fast, sets = np.array(froude) >= 2.0, np.array([row["set"] for row in rows])
    wet = np.abs(lift) > 0.007 * weight if vessel.cfd_body_axes else np.full(len(rows), True)
    print("\n| Cases | Count | Median error, lift | Lift (with sign) | Drag (with sign) | "
          "Drag (size) | Pitch moment |")
    print("|---|---|---|---|---|---|---|")
    picks = [(name, sets == name) for name in dict.fromkeys(sets)]
    for name, pick in (*picks, ("C_v 2 and more", fast), ("C_v below 2", ~fast),
                       ("Fn (wet length) below 0.6", length_froude < 0.6),
                       ("Fn 0.6 to 1", (length_froude >= 0.6) & (length_froude < 1.0)),
                       ("Fn 1 and more", length_froude >= 1.0)):
        at = share[pick & wet]
        if not len(at):
            continue
        moment = f"{np.median(abs(at[:, 2])):.0f} %" if not np.isnan(at).any() else "no value"
        print(f"| {name} | {len(at)} | {np.median(abs(at[:, 0])):.1f} % | "
              f"{np.median(at[:, 0]):+.1f} % | {np.median(at[:, 1]):+.0f} % | "
              f"{np.median(abs(at[:, 1])):.0f} % | {moment} |")


def plate() -> None:
    """T6 of the SiFly design: the lift of a flat plate with chines and a stern edge, held at a
    trim, against `savitsky1964` eq. 15 (its `C_v` 0.60 to 13, trim 2 to 15 deg, wetted length to
    4 beams). The wetted length on calm water is 0.30 beams less (his eq. 11)."""
    beam, length, rho = 0.55, 2.4, WATER.density_kgm3
    p = np.array([[i & 1, i >> 1 & 1, i >> 2] for i in range(8)]) * (length, beam, 0.6) - (
        0.0, beam / 2, 0.6)
    faces = ((0, 4, 6, 2), (1, 3, 7, 5), (0, 1, 5, 4), (2, 6, 7, 3), (0, 2, 3, 1), (4, 5, 7, 6))
    tri = np.array([p[[q[0], q[k], q[k + 1]]] for q in faces for k in (1, 2)])
    tables = station_tables(tri, stations=60, heel_rad=np.radians([-5.0, 0.0, 5.0]),
                            immersions=32, workers=8)
    strips = HullStrips(tables, (0.0, 0.0, 0.0), WATER, sharp_stern=True)
    print("| C_v | HS lift / Savitsky, 12 cases | HS drag / (lift x tan(trim)), 12 cases |")
    print("|---|---|---|")
    for cv in (0.6, 1.0, 1.5, 2.0, 3.0, 4.0):
        lifts, drags = [], []
        for trim in (2.0, 4.0, 6.0, 10.0):
            for wet in (1.0, 2.0, 3.0):  # the mean wetted length over the beam
                speed, angle = cv * np.sqrt(G_MS2 * beam), np.radians(trim)
                r = body.rotation(body.quaternion(0.0, angle))
                pose = Pose(r, np.array([0.0, 0.0, (wet - 0.30) * beam * np.sin(angle)]))
                force = r @ strips.load(start=pose, end=pose, dt_s=5e-4, nu=np.r_[
                    r.T @ [speed, 0.0, 0.0], 0.0, 0.0, 0.0]).wrench[:3]
                source = trim**1.1 * (0.0120 * wet**0.5 + 0.0055 * wet**2.5 / cv**2)
                lifts.append(-force[2] / (0.5 * rho * speed**2 * beam**2 * source))
                drags.append(force[0] / force[2] / np.tan(angle))
        print(f"| {cv:g} | {min(lifts):.2f} to {max(lifts):.2f} | "
              f"{min(drags):.2f} to {max(drags):.2f} |")


def _ferry_hull(draught: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The places, the depths and the half widths of the hull NTNU FF1 of `godo2024` (section
    2.1 and appendix A) at 1.6 m of length, `draught` times his design draught. The values of the
    shape are those of the class `HighLevelHull1` of his program FASTSHIPS, with a transom at half
    of the draught (github.com/NTNU-IMT/fastships_hull_generator, 2023)."""
    length = 1.6
    beam, deep, extra = length / 16, length / 40, (draught - 1.0) * length / 40
    x, z = np.linspace(0.0, length, 241), np.linspace(0.0, deep + extra, 49)
    r = x / length

    def fall(share: np.ndarray) -> np.ndarray:
        return 0.5 * (1.0 + np.cos(np.pi * np.clip(share, 0.0, 1.0)))

    full = fall((r - 0.375) / 0.625)
    half = 0.5 * (full * beam + (1.0 - full) * (length - x) * np.tan(np.radians(2.0)))
    keel = np.where(r > 0.85, (1.0 - np.clip((r - 0.85) / 0.15, 0.0, 1.0) ** 3) ** (1 / 3),
                    1.0 - 0.5 * fall(r / 0.5)) * deep
    power = 1.5 + 2.5 * fall((r - 0.25) / 0.65)
    ahead = np.clip((r - 0.5) / 0.5, 0.0, 1.0) ** 2
    flare, height = 0.3 * np.sqrt(1.0 - ahead) * length / 40, (1.5 + 0.5 * ahead) * length / 40
    level = z - extra  # below the design water line
    share = level / np.maximum(keel, 1e-9)[:, None]
    under = half[:, None] * np.clip(1.0 - np.clip(share, 0.0, 1.0) ** power[:, None], 0.0, 1.0
                                    ) ** (1.0 / power[:, None])
    over = half[:, None] + flare[:, None] * (level / height[:, None]) ** 2
    return x, z, np.where(level < 0.0, over, under)


def ferry() -> None:
    """A2: the pressure drag of the hull NTNU FF1 against the RANS of `godo2024` tables D.1 and
    D.2 (`C_T - C_F`; the transom is dry in each case), with and without his transom term."""
    x, z, half = _ferry_hull(1.0)
    volume = 2.0 * np.trapezoid(np.trapezoid(half, z, axis=1), x)
    print(f"Volume: {volume / (52.426856 / 25**3) - 1:+.2%} of his value\n")
    print("| Froude number | Draught / design | RANS, 1e-3 | Wave drag | Error | With the transom "
          "term | Error |")
    print("|---|---|---|---|---|---|---|")
    speeds = ((0.5, 4.5997, 3.2589), (0.6, 4.2116, 3.2426), (0.7, 3.9937, 3.2677),
              (0.8, 3.8540, 3.2690), (0.9, 3.7326, 3.2414), (1.0, 3.6147, 3.1938))
    draughts = ((0.75, 3.5275, 3.1958), (0.88, 3.8142, 3.2155), (1.12, 3.6235, 3.2061),
                (1.25, 3.9765, 3.2755))
    cases = [(fn, 1.0, t - f) for fn, t, f in speeds] + [(0.9, d, t - f) for d, t, f in draughts]
    for froude, draught, given in cases:
        x, z, half = _ferry_hull(draught)
        speed = froude * np.sqrt(G_MS2 * 1.6)
        unit = 0.5 * speed**2 * 0.192422 * 1e-3  # his wet area, m2, at the design draught
        places, closed = with_hollow(x, z, half, speed, G_MS2)
        wave = wave_drag(places, z, closed, speed, G_MS2) / unit
        both = wave + G_MS2 * 2.0 * np.trapezoid(half[0] * z, z) / unit
        print(f"| {froude:g} | {draught:g} | {given:.3f} | {wave:.3f} | {wave / given - 1:+.0%} | "
              f"{both:.3f} | {both / given - 1:+.0%} |")


def _milwitzky(kappa: float) -> tuple[float, float]:
    """The largest load-factor coefficient and the largest draught coefficient of `milwitzky1948`
    (his eq. 13, 14 and 28) at the approach parameter `kappa`."""
    ratio = np.linspace(1.0, 0.0, 20001)[1:]  # the sinking speed over that at the contact
    cube = (1 + kappa) / (ratio + kappa) * np.exp(
        kappa * (1 / (1 + kappa) - 1 / (ratio + kappa))) - 1
    load = 3 * cube ** (2 / 3) * (ratio + kappa) ** 2 / (1 + cube)
    return float(load.max()), float(cube[-1] ** (1 / 3))


def _touch(section: StationTables, trim: float, sink: float, ahead: float, dt: float,
           length: float, mass_kg: float, towed_kg: float = 0.0) -> tuple[float, float, float]:
    """One landing of a prismatic hull at a fixed trim (rad) whose weight is carried, to its largest
    draught: the peak upward acceleration (m/s2), the draught at the peak and the largest draught
    (m). `section`: its tables, of one station, taken 60 times over `length`. `towed_kg`: a mass
    that moves ahead with it and not down."""
    count = 60
    each = {name: np.repeat(getattr(section, name), count, axis=0) for name in
            ("lowest_m", "area_m2", "centroid_m", "beam_m", "girth_m", "side_m", "added_m")}
    tables = replace(section, x_m=(np.arange(count) + 0.5) * length / count,
                     length_m=length / count, **each)
    strips = HullStrips(tables, (0.0, 0.0, 0.0), WATER)
    turn = body.rotation(body.quaternion(0.0, trim))
    pick = np.ix_([0, 2], [0, 2])
    mass = (turn.T @ np.diag([mass_kg + towed_kg, 1.0, mass_kg]) @ turn)[pick]
    nu = np.r_[turn.T @ [ahead, 0.0, sink], 0.0, 0.0, 0.0]
    # The keel at the end of the first station, the step of the float, is on the water.
    place = np.array([0.0, 0.0, -float(section.lowest_m.max()) * np.cos(trim)])
    start, last, most, at, deep = place[2], None, 0.0, 0.0, 0.0
    for _ in range(4000):
        after = place + dt * turn @ nu[:3]
        last = strips.load(start=Pose(turn, place), end=Pose(turn, after), nu=nu, dt_s=dt,
                           last=last)
        accel = np.zeros(3)
        accel[[0, 2]] = np.linalg.solve(mass + last.added[pick], last.wrench[[0, 2]])
        nu[:3] += dt * accel
        place = place + dt * turn @ nu[:3]
        up, now = -float((turn @ accel)[2]), float(place[2] - start)
        if up > most:
            most, at = up, now
        deep = max(deep, now)
        if (turn @ nu[:3])[2] < 0.0:
            break
    return most, at, deep


def _land(section: StationTables, deadrise: float, trim_deg: float, path_deg: float,
          speed: float, mass_kg: float) -> tuple[float, float, float]:
    """One landing (`_touch`): the approach parameter and the two coefficients of `_milwitzky`,
    from HS."""
    trim, path, beta = np.radians([trim_deg, path_deg, deadrise])
    kappa = float(np.sin(trim) / np.sin(path) * np.cos(trim + path))
    factor = np.pi / (2 * beta) - 1  # his eq. 45, and his eq. 49 for the ends
    alpha = factor**2 * (1 - np.tan(trim) / (2 * np.tan(beta))) * WATER.density_kgm3 * np.pi / (
        6 * np.sin(trim) * np.cos(trim) ** 2)
    unit = (mass_kg / alpha) ** (1 / 3)
    sink = speed * np.sin(path)
    # Two times the wet length at the largest draught of his theory.
    length = 2.0 * unit * _milwitzky(kappa)[1] / np.sin(trim)
    most, _, deep = _touch(section, float(trim), float(sink), float(speed * np.cos(path)),
                           float(unit / sink / 400), float(length), mass_kg)
    return kappa, most * unit / sink**2, deep / unit


def _vee(half: float, deadrise: float) -> StationTables:
    """The tables of a V hull of the half beam `half` (m) with vertical sides, of one station."""
    chine = half * np.tan(np.radians(deadrise))
    ring = np.array([[0.0, 0.0], [half, -chine], [half, -chine - 0.5], [-half, -chine - 0.5],
                     [-half, -chine]])
    aft, bow = (np.column_stack([np.full(5, x), ring]) for x in (0.0, 1.0))
    tri = []
    for k in range(1, 4):
        tri += [[aft[0], aft[k + 1], aft[k]], [bow[0], bow[k], bow[k + 1]]]
    for i in range(5):
        j = (i + 1) % 5
        tri += [[aft[i], aft[j], bow[j]], [aft[i], bow[j], bow[i]]]
    mesh = np.array(tri)
    if np.einsum("ij,ij->", mesh[:, 0], np.cross(mesh[:, 1], mesh[:, 2])) < 0:
        mesh = mesh[:, ::-1]
    return station_tables(mesh, stations=1, heel_rad=np.radians([-5.0, 0.0, 5.0]),
                          immersions=48)


def _landings(deadrise: float) -> list[tuple[float, ...]]:
    """The landings of the V hull of one deadrise: one task of a worker."""
    # The beam of 0.986 m is that of each test of his figure 10, from the draught coefficient at
    # which the chines go into the water.
    tables = _vee(0.493, deadrise)
    rows = []
    for trim, path, speed in ((3.0, 1.5, 25.0), (3.0, 6.0, 25.0), (6.0, 2.0, 25.0),
                              (6.0, 5.0, 25.0), (6.0, 14.0, 12.0), (12.0, 5.0, 25.0),
                              (12.0, 14.0, 12.0), (12.0, 45.0, 5.0), (15.0, 60.0, 4.0)):
        kappa, load, deep = _land(tables, deadrise, trim, path, speed, 500.0)
        theory = _milwitzky(kappa)
        rows.append((deadrise, trim, path, kappa, load / theory[0], deep / theory[1]))
    return rows


def landing() -> None:
    """C1: landings of a V hull with forward speed against `milwitzky1948`, the theory that he
    checks with tank tests (figures 10 and 12) at 22.5, 30 and 40 deg of deadrise. The mass, the
    speeds and the angles are in the range of the tests."""
    print("| Deadrise | Trim | Path angle | Approach parameter | Peak load, HS / theory | "
          "Largest draught, HS / theory |")
    print("|---|---|---|---|---|---|")
    with (one_blas_thread(),
          ProcessPoolExecutor(3, mp_context=get_context("spawn")) as pool):
        rows = [row for part in pool.map(_landings, (22.5, 30.0, 40.0)) for row in part]
    for row in rows:
        print("| {:g} | {:g} | {:g} | {:.2f} | {:.2f} | {:.2f} |".format(*row))
    for name, column in zip(("Peak load", "Largest draught"), np.array(rows)[:, 4:].T,
                            strict=True):
        print(f"\n{name}: median {np.median(column):.2f}, {column.min():.2f} to "
              f"{column.max():.2f}, {int((abs(column - 1) <= 0.2).sum())} of {len(column)} "
              "within 20 %")


def _measured(run: tuple[float, ...]) -> tuple[float, ...]:
    number, trim, sink, ahead, load, at, most, weight = run
    foot, pound = 0.3048, 0.45359237
    length = 2.0 * (most or 1.0) * foot / np.sin(np.radians(trim))
    found = _touch(_vee(1.7 * foot, 22.5), float(np.radians(trim)), sink * foot, ahead * foot,
                   2.5e-4, length, weight * pound, 5400 * pound)
    none = float("nan")
    return (number, trim, float(np.degrees(np.arctan2(sink, ahead))), weight,
            found[0] / G_MS2 / load, found[1] / foot / at if at else none,
            found[2] / foot / most if most else none)


def measured() -> None:
    """The landings of a V hull with forward speed that `smiley1952` measured (`LANDINGS`)."""
    print("| Run | Trim | Path angle | Weight, lb | Peak load, HS / test | Draught at the peak | "
          "Largest draught |\n|" + "---|" * 7)
    with (one_blas_thread(),
          ProcessPoolExecutor(5, mp_context=get_context("spawn")) as pool):
        rows = np.array(list(pool.map(_measured, LANDINGS)))
    for row in rows:
        print("| {:g} | {:g} | {:.1f} | {:g} | {:.2f} | {:.2f} | {:.2f} |".format(*row))
    for name, column in zip(("Peak load", "Draught at the peak", "Largest draught"),
                            rows[:, 4:].T, strict=True):
        good = column[np.isfinite(column)]
        print(f"\n{name}: median {np.median(good):.2f}, {good.min():.2f} to {good.max():.2f}, "
              f"{int((abs(good - 1) <= 0.2).sum())} of {len(good)} within 20 %")


def _crash(args: tuple[Vessel, Path, tuple[float, ...]]) -> str:
    vessel, store, contact = args
    with one_blas_thread():
        boat = Boat(replace(vessel, carried=False), store)
        full = min(float(s.tables.immersion_m[-1]) for s in boat.strips)
        cells, ends = [], []
        for dt in (vessel.dt_s, vessel.dt_s / 4):
            r = boat.fall(contact, dt, 1e-3, vessel.crash_s)
            n = round(vessel.mean_s / dt)
            up, back = (np.convolve(r[:, k], np.ones(n) / n, "valid").max() for k in (0, 1))
            cells.append(f"{up:.1f}, {back:.1f} | {r[:, 3].min():.1f} to {r[:, 3].max():.1f} "
                         f"| {np.abs(r[:, 2]).max():.0f} | {r[:, 5].max():.3f} | {r[-1, 6]:.2f}")
            ends.append((r[:, 5].max(), r[-1, 6], r[:, 3].min(), r[:, 3].max()))
    (d1, u1, *p1), (d4, u4, *p4) = ends
    down, trim, forward, heel, _ = contact
    turn = max(abs(a - b) for a, b in zip(p1, p4, strict=True)) / (max(p4) - min(p4))
    return (f"| {trim:g}, {heel:g} | {down:g}, {forward:g} | " + " | ".join(cells)
            + f" | {100 * abs(d1 / d4 - 1):.0f}, {100 * abs(u1 / u4 - 1):.0f}, {100 * turn:.0f} "
            f"| {full:.2f} |")


def crash(vessel: Vessel, store: Path) -> None:
    """D2: the hulls and the weight alone from the speed of flight, no foils, no thrust and no
    deck, at the step of the flight and at a quarter of it."""
    if not vessel.crashes:
        raise SystemExit(f"{vessel.craft.stem} has no crash cases")
    print("Up, back: the largest acceleration, mean over "
          f"{1e3 * vessel.mean_s:g} ms, g. The first group is at {1e3 * vessel.dt_s:g} ms, the "
          f"second at {250 * vessel.dt_s:g} ms; {vessel.crash_s:g} s.\n")
    one = "Up, back | Pitch, deg | Roll, largest | Deepest, m | End speed, m/s"
    print(f"| Trim, heel, deg | Down, forward, m/s | {one} | {one} | Change of depth, speed, "
          "pitch range, % | Table to, m |\n|" + "---|" * 14)
    with ProcessPoolExecutor(6, mp_context=get_context("spawn")) as pool:
        for row in pool.map(_crash, [(vessel, store, c) for c in vessel.crashes]):
            print(row, flush=True)


def tow(vessel: Vessel, store: Path) -> None:
    """T6 of the SiFly design: the hull alone, towed at its centre of gravity, free to heave and
    trim: each steady position that is found from a grid of starts."""
    boat = Boat(vessel, store)
    weight = boat.mass * G_MS2

    def forces(at: np.ndarray, speed: float) -> tuple[np.ndarray, float]:
        z, pitch = float(at[0]), float(at[1])
        r = body.rotation(body.quaternion(0.0, pitch))
        w = boat.water(Pose(r, np.array([0.0, 0.0, z])),
                       np.r_[r.T @ [speed, 0.0, 0.0], 0.0, 0.0, 0.0])
        force = r @ w[:3]
        return np.array([force[2] / weight + 1.0,
                         (w[3:] - np.cross(boat.cg, w[:3]))[1] / weight]), -force[0]

    print("| Speed m/s | Steady positions: depth of the origin mm, trim deg, drag N |")
    print("|---|---|")
    for speed in (0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 6.0):
        found: list[tuple[float, float, float]] = []
        for start in ((z, np.radians(t)) for z in (0.0, 0.02, 0.04, 0.06) for t in (-1, 2, 5)):
            at = np.array(start)
            for _ in range(40):
                here = forces(at, speed)[0]
                slope = np.column_stack([(forces(at + d, speed)[0]
                                          - forces(at - d, speed)[0]) / 2e-5
                                         for d in 1e-5 * np.eye(2)])
                if abs(np.linalg.det(slope)) < 1e-9:
                    break
                move = -np.linalg.solve(slope, here)
                at = at + move * min(1.0, 0.02 / float(np.abs(move).max() + 1e-30))
            z, pitch = float(at[0]), float(np.degrees(at[1]))
            if (np.abs(forces(at, speed)[0]).max() < 1e-6 and abs(pitch) < 20.0
                    and all(abs(z - o[0]) > 1e-3 or abs(pitch - o[1]) > 0.1 for o in found)):
                found.append((z, pitch, forces(at, speed)[1]))
        print(f"| {speed:g} | " + ("; ".join(f"{1e3 * z:.0f}, {pitch:.1f}, {drag:.0f}"
                                             for z, pitch, drag in found) or "none") + " |")


def _lqr(a: np.ndarray, b: np.ndarray, cost: np.ndarray, price: np.ndarray) -> np.ndarray:
    """The gain of the linear-quadratic regulator: the Riccati solution from the stable half of
    the eigenvectors of the Hamiltonian matrix."""
    n = len(a)
    push = np.linalg.solve(price, b.T)
    values, vectors = np.linalg.eig(np.block([[a, -b @ push], [-cost, -a.T]]))
    stable = vectors[:, values.real < 0]
    if stable.shape[1] != n:
        raise SystemExit("the linear model has no regulator with these weights")
    return push @ np.real(stable[n:] @ np.linalg.inv(stable[:n]))


def flight() -> None:
    """C1 and C7: the MiniPOC of `vessels/minipoc/plant.py` with an LQR of its linear model."""
    from hydrosandbox.sim.trim import ROW_ORDER

    run = hs.plant.load_run(ROOT / "vessels/minipoc/plant.py")
    sim, trim = run.simulator, run.trim
    bare = hs.build(sim.craft, sim.mesh, sim.solve, store=hs.Store(Path(os.environ["HS_STORE"])),
                    sensors=sim.sensors, hulls=False)
    model = sim.linear_model(trim)
    base = sim.command(trim)
    cost = np.diag([1.0] * 6 + [400.0, 400.0, 4000.0])  # the attitude and the height
    price = np.diag([1 / np.radians(4.0) ** 2] * 6 + [1 / 15.0**2] * 2)  # 4 deg, 15 rev/s
    gain = _lqr(model.a, model.b, cost, price)
    start, controls = sim.state(trim), list(base.values)
    starts = {True: (sim, start, base), False: (bare, bare.state(trim), bare.command(trim))}
    rest = np.array([start[s] for s in model.states])
    arm = float(sim.craft.body.cg_m[0])
    weight = sim.craft.body.mass_kg * G_MS2

    def fly(steps: int, *, push_n: float = 0.0, sea: Any = None, hulls: bool = True,
            loop: bool = True) -> tuple[Any, np.ndarray]:
        plant, first, held = starts[hulls]
        state, rows = first.copy(), []
        for i in range(steps):
            command = held
            if loop:
                u = -gain @ (np.array([state[s] for s in model.states]) - rest)
                for c, v in zip(controls, u, strict=True):
                    command = command.with_(c, held[c] + float(v))
            push = None  # 30 steps of 5 ms, down, at the centre of gravity
            if push_n and i < 30:
                push = {ROW_ORDER[2]: push_n, ROW_ORDER[4]: -arm * push_n}
            out = plant.advance(state, command, outside=push, sea=sea)
            if not out.stepped:
                raise SystemExit(f"step {i}: {out.health}")
            each = list(out.hulls.values())
            rows.append((out[hs.flight.height], np.degrees(out[hs.flight.pitch]),
                         -sum(c.wrench_body[2] for c in each) / weight,
                         max((c.immersion_m.max() for c in each), default=0.0)))
        return state, np.array(rows)

    dry, plain = fly(60, loop=False)[0], fly(60, loop=False, hulls=False)[0]
    same = dry.position_m.tobytes() == plain.position_m.tobytes() and all(
        dry[s] == plain[s] for s in model.states)
    print(f"C1: 60 steps with dry hulls and with no hulls: bit-equal {same}\n")
    print("| Case | Hulls | Lowest origin, m | At the end | Pitch, deg | Wet steps | Deepest, m | "
          "Hull lift / weight, 20 ms |")
    print("|" + "---|" * 8)
    seas = {f"head sea {h} m, {t} s": hs.Sea.jonswap(significant_height_m=h, peak_period_s=t,
                                                     from_deg=0.0, seed=1)
            for h, t in ((0.10, 2.0), (0.25, 2.5))}
    cases = [(f"push {n:.0f} N, 150 ms", 200, {"push_n": n}) for n in (1000.0, 2000.0)]
    cases += [(name, 300, {"sea": sea}) for name, sea in seas.items()]
    for name, count, given in cases:
        for hulls in (True, False):
            r = fly(count, hulls=hulls, **given)[1]
            mean = np.convolve(r[:, 2], np.ones(4) / 4, "valid")
            print(f"| {name} | {'yes' if hulls else 'no'} | {r[:, 0].min():.3f} | {r[-1, 0]:.3f} | "
                  f"{r[:, 1].min():.1f} to {r[:, 1].max():.1f} | {(r[:, 3] > 0).sum()} | "
                  f"{r[:, 3].max():.3f} | {mean.min():.2f} to {mean.max():.2f} |")


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as file:
        return list(csv.DictReader(line for line in file if not line.startswith("#")))


def _loft(x: np.ndarray, rings: np.ndarray) -> np.ndarray:
    """The closed mesh through the rings (N, P, 2) of (y, z) at `x` (N,)."""
    at = np.array([np.column_stack([np.full(len(r), a), r]) for a, r in zip(x, rings, strict=True)])
    tri, count = [], at.shape[1]
    for a, b in pairwise(at):
        for i in range(count):
            j = (i + 1) % count
            tri += [[a[i], a[j], b[j]], [a[i], b[j], b[i]]]
    for ring, turn in ((at[0], 1), (at[-1], -1)):
        middle = ring.mean(axis=0)
        tri += [[middle, ring[(i + 1) % count], ring[i]][::turn] for i in range(count)]
    mesh = np.array(tri)
    volume = np.einsum("ij,ij->", mesh[:, 0], np.cross(mesh[:, 1], mesh[:, 2]))
    return mesh if volume > 0 else mesh[:, ::-1]


def _catamaran() -> np.ndarray:
    """One hull of the catamaran of `navalhydro1990`: 1 m long, B / 2 = the draught = 0.043 m."""
    lines = _rows(ROOT / "docs/validation" / "hull_waves_catamaran_lines.csv")
    levels = [k for k in lines[0] if k.startswith("z")]
    station = np.array([float(row["station"]) for row in lines])
    width = np.array([[float(row[k]) for k in levels] for row in lines])
    x = np.linspace(0.0, 1.0, 61)
    half = np.stack([np.interp(10 * x, station[::-1], width[::-1, i])
                     for i in range(len(levels))], axis=1) * 0.043
    # The bow has no width there; the sides go straight up above the water.
    half = np.maximum(np.column_stack([half[:, 0], half]), 1e-4)
    z = np.r_[-0.02, 0.0, (1 - np.array([float(k[1:]) for k in levels[1:]])) * 0.043]
    return _loft(x, np.array([np.r_[np.c_[h, z], np.c_[-h[::-1], z[::-1]]] for h in half]))


def _shaken(args: tuple[Any, ...]) -> tuple[float, float]:
    """The added mass (or inertia) and the damping of forced heave (`mode` 2) or pitch (4) about
    `middle`, from the last two periods. `strips`: the hulls; without `radiation` they have no
    waves."""
    strips, speed, omega, mode, size, periods, step, middle = args
    count = round(2 * np.pi / omega / step)
    dt = 2 * np.pi / omega / count
    hulls = FlightHulls({str(i): each for i, each in enumerate(strips)})
    arm, last, rows = np.array([middle, 0.0, 0.0]), None, []
    for i in range(periods * count):
        phase = omega * i * dt
        move, rate = size * np.sin(phase), size * omega * np.cos(phase)
        accel = -size * omega**2 * np.sin(phase + 0.5 * omega * dt)  # at the middle of the step
        heave, pitch = (move, 0.0) if mode == 2 else (0.0, move)
        q = body.quaternion(0.0, pitch)
        r = body.rotation(q)
        spin = np.array([0.0, rate if mode == 4 else 0.0, 0.0])
        slow = r.T @ [speed, 0.0, rate if mode == 2 else 0.0]
        nu = np.r_[slow - np.cross(spin, arm), spin]
        place = np.array([middle, 0.0, heave]) - r @ arm
        last = hulls.step(place, q, nu, dt, 0.0, None, last)
        turn = np.array([0.0, accel if mode == 4 else 0.0, 0.0])
        gain = (r.T @ [0.0, 0.0, accel if mode == 2 else 0.0] - np.cross(turn, arm)
                - np.cross(spin, slow))
        pose = Pose(r, place)
        w = last.wrench - last.added @ np.r_[gain, turn] - sum(
            s.load(start=pose, end=pose, nu=np.zeros(6), dt_s=dt).wrench for s in strips)
        force = r @ w[:3]
        rows.append((phase + 0.5 * omega * dt,
                     force[2] if mode == 2 else (w[3:] - np.cross(arm, w[:3]))[1]))
    phase, force = np.array(rows[-2 * count:]).T
    fit = np.linalg.lstsq(np.c_[np.sin(phase), np.cos(phase), np.ones(len(phase))], force,
                          rcond=None)[0]
    return fit[0] / (size * omega**2), -fit[1] / (size * omega)


def waves() -> None:
    """The waves of a hull in forced heave and pitch, with them and without: R1 and R2 of the
    design `2026-12-30-hull-radiation-design.md`."""
    water, heel = Fluid(1000.0, 1e-6, G_MS2), np.radians([-5.0, 0.0, 5.0])
    radius, long = 0.15, 3.0
    t = np.linspace(0.0, np.pi, 61)
    ring = np.r_[np.c_[radius * np.cos(t), radius * np.sin(t)], [[-radius, -0.1], [radius, -0.1]]]
    mesh = _loft(np.array([0.0, long]), np.array([ring, ring]))
    tables = station_tables(mesh, stations=6, heel_rad=heel, immersions=32)
    made = radiation_tables(mesh, tables)
    mass = water.density_kgm3 * np.pi * radius**2 / 2 * long
    root = np.sqrt(radius / G_MS2)
    circle = [HullStrips(tables, (0.0, 0.0, 0.0), water, radiation=r) for r in (None, made)]
    at = (0.3, 0.5, 0.6, 0.75, 1.0, 1.25, 1.47)
    boat = _catamaran()
    tables = station_tables(boat, stations=60, heel_rad=heel, immersions=32)
    made = radiation_tables(boat, tables, apart_m=0.15)
    pairs = [[HullStrips(tables, (0.0, y, 0.0), water, radiation=r) for y in (-0.15, 0.15)]
             for r in (None, made)]
    grid = (5.0, 6.5, 8.0, 10.0, 12.5, 14.6)
    keys = [(fn, mode, x) for fn in (0.5, 0.89) for mode in (2, 4) for x in grid]
    tasks = [([each], 0.0, x / root, 2, 0.003, 8, 0.004, 1.5) for each in circle for x in at]
    tasks += [(pair, fn * np.sqrt(G_MS2), np.sqrt(x * G_MS2), mode, 0.002 if mode == 2 else 0.008,
               3, 0.002, 0.5) for pair in pairs for fn, mode, x in keys]
    with one_blas_thread(), ProcessPoolExecutor(8, mp_context=get_context("spawn")) as pool:
        found = np.array(list(pool.map(_shaken, tasks)))
    print("Half circle at rest, heave, against `vugts1968`. x = omega sqrt(B / 2 g).\n\n"
          "| x | Added mass, test | No waves | HS | Damping, test | No waves | HS |\n" + "|---" * 7
          + "|")
    rows = _rows(ROOT / "docs/validation" / "hull_waves_vugts.csv")
    test = [np.interp(at, *np.array(sorted((float(r["x"]), float(r["value"])) for r in rows
                                           if r["quantity"] == name)).T)
            for name in ("added", "damping")]
    old, new = found[:len(at)] / mass, found[len(at):2 * len(at)] / mass
    for i, x in enumerate(at):
        print(f"| {x} | {test[0][i]:.3f} | {old[i, 0]:.3f} | {new[i, 0]:.3f} | {test[1][i]:.3f} | "
              f"{old[i, 1] * root:.3f} | {new[i, 1] * root:.3f} |")
    scale = water.density_kgm3 * 0.086**2
    old, new = np.split(found[2 * len(at):] / (scale, scale * np.sqrt(G_MS2)), 2)
    rows = [r for r in _rows(ROOT / "docs/validation" / "hull_waves_catamaran.csv")
            if r["doubt"] == "0"]
    print("\nCatamaran, against `navalhydro1990`: median of the errors at the points of the tests, "
          "size (with sign), %.\n\n| Value | Fn | Points | No waves | HS |\n|---|---|---|---|---|")
    for name, mode, column in (("A33", 2, 0), ("B33", 2, 1), ("A55", 4, 0), ("B55", 4, 1)):
        for fn in (0.5, 0.89):
            x, value = np.array([(float(r["x"]), float(r["value"])) for r in rows
                                 if r["quantity"] == name and float(r["froude"]) == fn]).T
            pick = [i for i, key in enumerate(keys) if key[:2] == (fn, mode)]
            cells = []
            for part in (old, new):
                error = 100 * (np.interp(x, grid, part[pick, column]) / value - 1)
                cells.append(f"{np.median(abs(error)):.0f} ({np.median(error):+.0f})")
            print(f"| {name} | {fn} | {len(x)} | {cells[0]} | {cells[1]} |")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("check", choices=("wedges", "float", "steps", "cfd", "flight", "plate",
                                          "ferry", "landing", "measured", "tow", "crash", "waves"))
    parser.add_argument("--vessel", choices=tuple(VESSELS), default="minipoc")
    parser.add_argument("--store", type=Path, default=os.environ.get("HS_STORE"))
    args = parser.parse_args()
    if args.check == "wedges":
        return wedges()
    if args.check == "plate":
        return plate()
    if args.check == "ferry":
        return ferry()
    if args.check == "landing":
        return landing()
    if args.check == "measured":
        return measured()
    if args.check == "waves":
        return waves()
    if args.store is None:
        parser.error("give --store or HS_STORE")
    if args.check == "flight":
        if args.vessel != "minipoc":
            parser.error("flight is for the minipoc only")
        return flight()
    return {"float": floating, "steps": steps, "cfd": cfd, "tow": tow, "crash": crash}[args.check](
        VESSELS[args.vessel], Path(args.store))


if __name__ == "__main__":
    main()
