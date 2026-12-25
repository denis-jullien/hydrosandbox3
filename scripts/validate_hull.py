"""The checks of the hull contact against measurements and CFD: the record
`docs/validation/hull.md` (designs `docs/superpowers/specs/2026-12-23-hull-contact-design.md`,
section 7, and `2026-12-24-poc-hull-contact-design.md`, section 6) and of the board of the SiFly
(`2026-12-24-sifly-take-off-design.md`, T4 to T6; the record `docs/validation/sifly.md`).

    pixi run python scripts/validate_hull.py wedges
    pixi run python scripts/validate_hull.py float|steps|cfd --store <folder> [--vessel poc]
    pixi run python scripts/validate_hull.py float|steps|tow --store <folder> --vessel sifly
    pixi run python scripts/validate_hull.py plate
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
from dataclasses import dataclass
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np

import hydrosandbox as hs
from hydrosandbox.hull.forces import Fluid, HullStrips, Pose, pile_up
from hydrosandbox.hull.kept import kept_tables, triangles
from hydrosandbox.hull.section import added_mass_m2
from hydrosandbox.hull.tables import station_tables
from hydrosandbox.sim import body
from hydrosandbox.sim.statics import G_MS2
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[1]
WATER = Fluid(1025.0, 1.2e-6, G_MS2)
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


VESSELS = {
    "minipoc": Vessel(
        ROOT / "vessels/minipoc/minipoc.py", ROOT / "docs/validation/hull_cfd_minipoc.csv",
        (0.862667, 0.0, -0.266667), ("hull_stbd", "hull_port"), False,
        0.1, 5e-3, 2.5e-4, 0.02, 0.2, False,
        ((0.5, 0, 0, 0, 0), (1, 0, 0, 0, 0), (2, 0, 0, 0, 0), (1, 3, 0, 0, 0), (0.5, 3, 6, 0, 0),
         (1, -3, 6, 0, 0), (0.5, 1, 6, 8, 0), (0.5, 2, 6, 0, 1.0))),
    "poc": Vessel(
        ROOT / "vessels/poc/poc.py", ROOT / "docs/validation/hull_cfd_poc.csv",
        (6.439597, 0.0, 0.0), ("hull_port",), True,
        1.0, 12.5e-3, 5e-4, 0.05, 0.5, True,
        ((1, 0, 0, 0, 0), (2, 0, 0, 0, 0), (0.5, 0, 12.86, 0, 0), (1, 0, 12.86, 0, 0),
         (2, 0, 12.86, 0, 0), (1, 2, 12.86, 0, 0), (1, -2, 12.86, 0, 0), (0.5, 0, 12.86, 8, 0),
         (0.5, 0, 12.86, 20, 0), (0.5, 0, 12.86, 20, 1), (1, 0, 18, 0, 0), (1, 3, 7.7, 0, 0))),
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
            tables = kept_tables(hull, Store(store))
            if tables is None:
                raise SystemExit(f"{store} has no tables of {hull.name}: run hs hull "
                                 f"{vessel.craft}")
            self.strips.append(HullStrips(
                tables, hull.placement.at_m, WATER, sharp_stern=hull.stern_edge_x_m is not None))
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

    def drop(self, contact: tuple[float, ...], dt: float,
             gap_m: float) -> tuple[float, float, float, float]:
        """A free contact: the largest upward acceleration (mean over `mean_s`, g), and the roll,
        the pitch (deg) and the depth of the origin (m) at the end."""
        down, trim, forward, heel, side = contact
        q = body.quaternion(np.radians(heel), np.radians(trim))
        r = body.rotation(q)
        nu = np.r_[r.T @ [forward, side, down], 0.0, 0.0, 0.0]
        p = np.array([0.0, 0.0, -self.lowest_m(r) - gap_m])
        last: list[Any] = [None] * len(self.strips)
        up = []
        for _ in range(round(self.vessel.end_s / dt)):
            r = body.rotation(q)
            q1, p1 = body.pose_step(q, p, nu, dt)
            last = [s.load(start=Pose(r, p), end=Pose(body.rotation(q1), p1), nu=nu, dt_s=dt,
                           last=was) for s, was in zip(self.strips, last, strict=True)]
            out = body.body_update(
                mass=self.matrix, inertia=sum(x.added for x in last),
                momentum_before=self.matrix @ nu, relative_now=np.zeros(6), nu=nu,
                accel_before=np.zeros(6), held=(), dt_s=dt,
                wrench=sum(x.wrench for x in last) + self.weight(r) * (not self.vessel.carried))
            nu, a = out.nu, out.accel
            q, p = body.pose_step(q, p, nu, dt)
            up.append(-body.rotation(q)[2] @ (a[:3] + np.cross(a[3:], self.cg)
                                              + np.cross(nu[3:], nu[:3])) / G_MS2)
        n = round(self.vessel.mean_s / dt)
        roll, pitch = np.degrees(body.roll_pitch(q))
        return float(np.convolve(up, np.ones(n) / n, "valid").max()), float(roll), float(
            pitch), float(p[2])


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
    found, given, froude = [], [], []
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
        pairs = " | ".join("no value | " + f"{a:.0f}" if np.isnan(b) else f"{b:.0f} | {a:.0f}"
                           for a, b in zip(hs_value, value, strict=True))
        print(f"| {row['set']} | {speed:.2f} | {trim:g} | {high:.3f} | {froude[-1]:.1f} | "
              f"{pairs} |")
    lift = np.array(given)[:, 0]
    least = np.array([0.05 * weight, 0.01 * weight, 0.05 * weight * 2.0])
    share = 100 * (np.array(found) - given) / np.maximum(np.abs(given), least)
    fast, sets = np.array(froude) >= 2.0, np.array([row["set"] for row in rows])
    wet = np.abs(lift) > 0.007 * weight if vessel.cfd_body_axes else np.full(len(rows), True)
    print("\n| Cases | Count | Median error, lift | Lift (with sign) | Drag (with sign) | "
          "Pitch moment |")
    print("|---|---|---|---|---|---|")
    picks = [(name, sets == name) for name in dict.fromkeys(sets)]
    for name, pick in (*picks, ("C_v 2 and more", fast), ("C_v below 2", ~fast)):
        at = share[pick & wet]
        moment = f"{np.median(abs(at[:, 2])):.0f} %" if not np.isnan(at).any() else "no value"
        print(f"| {name} | {len(at)} | {np.median(abs(at[:, 0])):.1f} % | "
              f"{np.median(at[:, 0]):+.1f} % | {np.median(at[:, 1]):+.0f} % | {moment} |")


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
    from hydrosandbox.sim.actuators import Command
    from hydrosandbox.sim.trim import ROW_ORDER

    run = hs.plant.load_run(ROOT / "vessels/minipoc/plant.py")
    sim, trim = run.simulator, run.trim
    model = sim.linear_model(trim)
    base = sim.command(trim)
    cost = np.diag([1.0] * 6 + [400.0, 400.0, 4000.0])  # the attitude and the height
    price = np.diag([1 / np.radians(4.0) ** 2] * 6 + [1 / 15.0**2] * 2)  # 4 deg, 15 rev/s
    gain = _lqr(model.a, model.b, cost, price)
    start, controls = sim.state(trim), list(base.values)
    rest = np.array([start[s] for s in model.states])
    arm = float(sim.craft.body.cg_m[0])
    weight = sim.craft.body.mass_kg * G_MS2

    def fly(steps: int, *, push_n: float = 0.0, sea: Any = None, hulls: bool = True,
            loop: bool = True) -> tuple[Any, np.ndarray]:
        state = start.copy()
        if not hulls:
            state._hulls = None
        rows = []
        for i in range(steps):
            command = base
            if loop:
                u = -gain @ (np.array([state[s] for s in model.states]) - rest)
                command = Command({c: base.values[c] + float(v)
                                   for c, v in zip(controls, u, strict=True)}, base.made_by)
            push = None  # 30 steps of 5 ms, down, at the centre of gravity
            if push_n and i < 30:
                push = {ROW_ORDER[2]: push_n, ROW_ORDER[4]: -arm * push_n}
            out = sim.advance(state, command, outside=push, sea=sea)
            if not out.stepped:
                raise SystemExit(f"step {i}: {out.health}")
            each = list(out.hulls.values())
            rows.append((out[hs.flight.height], np.degrees(out[hs.flight.pitch]),
                         -sum(c.wrench_body[2] for c in each) / weight,
                         max((c.immersion_m.max() for c in each), default=0.0)))
        return state, np.array(rows)

    dry, plain = fly(60, loop=False)[0], fly(60, loop=False, hulls=False)[0]
    same = dry._nu.tobytes() == plain._nu.tobytes() and (
        dry._position.tobytes() == plain._position.tobytes())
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("check", choices=("wedges", "float", "steps", "cfd", "flight", "plate",
                                          "tow"))
    parser.add_argument("--vessel", choices=tuple(VESSELS), default="minipoc")
    parser.add_argument("--store", type=Path, default=os.environ.get("HS_STORE"))
    args = parser.parse_args()
    if args.check == "wedges":
        return wedges()
    if args.check == "plate":
        return plate()
    if args.store is None:
        parser.error("give --store or HS_STORE")
    if args.check == "flight":
        if args.vessel != "minipoc":
            parser.error("flight is for the minipoc only")
        return flight()
    return {"float": floating, "steps": steps, "cfd": cfd, "tow": tow}[args.check](
        VESSELS[args.vessel], Path(args.store))


if __name__ == "__main__":
    main()
