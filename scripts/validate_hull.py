"""The checks of the hull contact against measurements and CFD: the record
`docs/validation/hull.md` (design `docs/superpowers/specs/2026-12-23-hull-contact-design.md`,
section 7).

    pixi run python scripts/validate_hull.py wedges
    pixi run python scripts/validate_hull.py float|steps|cfd --store <folder>
    HS_STORE=<folder> pixi run python scripts/validate_hull.py flight

Each check prints its table and ends in about 1 minute (`flight`: 2 minutes, a GPU). `<folder>` is
a store with the hull tables of the MiniPOC (`hs hull vessels/minipoc/minipoc.py --kept <folder>`);
for `flight` it has the drag tables too.
"""

import argparse
import csv
import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np

import hydrosandbox as hs
from hydrosandbox.hull.forces import Fluid, HullStrips, Pose, pile_up
from hydrosandbox.hull.kept import kept_tables, triangles
from hydrosandbox.hull.section import added_mass_m2
from hydrosandbox.sim import body
from hydrosandbox.sim.statics import G_MS2
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[1]
CRAFT = ROOT / "vessels/minipoc/minipoc.py"
CFD = ROOT / "docs/validation/hull_cfd_minipoc.csv"
WATER = Fluid(1025.0, 1.2e-6, G_MS2)
CFD_POINT_M = np.array([0.862667, 0.0, -0.266667])  # the moment point of the CFD, body axes
# tveitnes2001 table 6-1: the slamming coefficient F / (rho w^2 z) of the drop tests; at 60 deg
# there is no test, so the value is of his CFD.
WEDGES = {5: 825.0, 10: 180.0, 15: 72.1, 30: 12.9, 45: 3.56, 60: 0.818}
# (speed down m/s, trim deg, forward speed m/s, heel deg, side speed m/s)
CONTACTS = ((0.5, 0, 0, 0, 0), (1, 0, 0, 0, 0), (2, 0, 0, 0, 0), (1, 3, 0, 0, 0),
            (0.5, 3, 6, 0, 0), (1, -3, 6, 0, 0), (0.5, 1, 6, 8, 0), (0.5, 2, 6, 0, 1.0))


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
    """The MiniPOC on its hulls alone: its mass and inertia, no foil."""

    def __init__(self, store: Path) -> None:
        self.craft = hs.load(CRAFT).craft
        self.strips = []
        for hull in self.craft.hulls:
            tables = kept_tables(hull, Store(store))
            if tables is None:
                raise SystemExit(f"{store} has no tables of {hull.name}: run hs hull {CRAFT}")
            self.strips.append(HullStrips(tables, hull.placement.at_m, WATER))
        rigid = self.craft.body
        self.mass, self.cg = rigid.mass_kg, np.array(rigid.cg_m)
        x, y, z = self.cg
        cross = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
        self.matrix = np.block([
            [self.mass * np.eye(3), -self.mass * cross],
            [self.mass * cross, np.array(rigid.inertia_cg_kgm2) - self.mass * cross @ cross]])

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

    def drop(self, contact: tuple[float, ...], dt: float, gap_m: float,
             end_s: float = 0.2) -> tuple[float, float, float]:
        """A free contact: the largest upward acceleration (20 ms mean, g), and the roll and the
        pitch (deg) at the end."""
        down, trim, forward, heel, side = contact
        q = body.quaternion(np.radians(heel), np.radians(trim))
        r = body.rotation(q)
        nu = np.r_[r.T @ [forward, side, down], 0.0, 0.0, 0.0]
        p = np.array([0.0, 0.0, -self.lowest_m(r) - gap_m])
        last: list[Any] = [None] * len(self.strips)
        up = []
        for _ in range(round(end_s / dt)):
            r = body.rotation(q)
            q1, p1 = body.pose_step(q, p, nu, dt)
            last = [s.load(start=Pose(r, p), end=Pose(body.rotation(q1), p1), nu=nu, dt_s=dt,
                           last=was) for s, was in zip(self.strips, last, strict=True)]
            out = body.body_update(
                mass=self.matrix, inertia=sum(x.added for x in last),
                momentum_before=self.matrix @ nu, relative_now=np.zeros(6), nu=nu,
                accel_before=np.zeros(6), held=(), dt_s=dt,
                wrench=sum(x.wrench for x in last) + self.weight(r))
            nu, a = out.nu, out.accel
            q, p = body.pose_step(q, p, nu, dt)
            up.append(-body.rotation(q)[2] @ (a[:3] + np.cross(a[3:], self.cg)
                                              + np.cross(nu[3:], nu[:3])) / G_MS2)
        n = round(0.02 / dt)
        roll, pitch = np.degrees(body.roll_pitch(q))
        return float(np.convolve(up, np.ones(n) / n, "valid").max()), float(roll), float(pitch)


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


def floating(store: Path) -> None:
    """C4: the floating position of the hulls alone, from the tables and from the mesh."""
    boat = Boat(store)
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
        at = np.array([0.1, 0.0])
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


def _contact(args: tuple[Path, tuple[float, ...]]) -> str:
    store, contact = args
    boat = Boat(store)
    g0, roll0, pitch0 = boat.drop(contact, 2.5e-4, 2e-4)
    runs = np.array([boat.drop(contact, 5e-3, 2e-4 + contact[0] * 5e-3 * f)
                     for f in np.arange(0.0, 1.0, 0.125)])
    error = 100 * (runs[:, 0] / g0 - 1)
    down, trim, forward, heel, side = contact
    return (f"| {down} | {trim} | {forward} | {heel} | {side} | {g0:.2f} | {error.mean():+.1f} % | "
            f"{error.min():+.1f} to {error.max():+.1f} % | {abs(runs[:, 1] - roll0).max():.3f} | "
            f"{abs(runs[:, 2] - pitch0).max():.3f} |")


def steps(store: Path) -> None:
    """C5: contacts at 5 ms steps, at 8 places of the contact in a step, against 0.25 ms."""
    print("| Down m/s | Trim deg | Forward m/s | Heel deg | Side m/s | Mean of 20 ms, g | Error, "
          "mean of 8 | Error, range | Roll error deg | Pitch error deg |")
    print("|" + "---|" * 10)
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        for row in pool.map(_contact, [(store, contact) for contact in CONTACTS]):
            print(row)


def cfd(store: Path) -> None:
    """C6: the steady loads of the two hulls against the CFD of the Gomboc project."""
    boat = Boat(store)
    with CFD.open(newline="") as file:
        rows = list(csv.DictReader(line for line in file if not line.startswith("#")))
    beam = float(boat.strips[0].tables.beam_m.max())
    found, given, froude = [], [], []
    print("| Set | Speed kt | Trim deg | CG height m | C_v | Lift CFD, N | Lift HS | Pitch moment "
          "CFD, N m | HS | Drag CFD, N | HS |")
    print("|" + "---|" * 11)
    for row in rows:
        speed, trim, high = (float(row[k]) for k in ("speed_kts", "trim_deg", "cg_height_m"))
        ms = speed * 1852 / 3600
        r = body.rotation(body.quaternion(0.0, np.radians(trim)))
        pose = Pose(r, np.array([0.0, 0.0, -high - (r @ CFD_POINT_M)[2]]))
        w = boat.water(pose, np.r_[r.T @ [ms, 0.0, 0.0], 0.0, 0.0, 0.0])
        level = r @ w[:3]
        hs_value = (-level[2], w[4] - np.cross(CFD_POINT_M, w[:3])[1], -level[0])
        value = (float(row["lift_n"]), float(row["pitch_moment_nm"]), float(row["drag_n"]))
        found.append(hs_value)
        given.append(value)
        froude.append(ms / np.sqrt(G_MS2 * beam))
        pairs = " | ".join(f"{b:.0f} | {a:.0f}" for a, b in zip(hs_value, value, strict=True))
        print(f"| {row['set']} | {speed:.2f} | {trim:g} | {high:.3f} | {froude[-1]:.1f} | "
              f"{pairs} |")
    weight = boat.mass * G_MS2
    least = np.array([0.05 * weight, 0.05 * weight * 2.0, 0.01 * weight])
    share = 100 * (np.array(found) - given) / np.maximum(np.abs(given), least)
    fast, new = np.array(froude) >= 2.0, np.array([row["set"] == "new" for row in rows])
    print("\n| Cases | Count | Median error, lift | Pitch moment | Drag (with sign) |")
    print("|---|---|---|---|---|")
    for name, pick in (("new", new), ("scaled", ~new), ("C_v 2 and more", fast),
                       ("C_v below 2", ~fast)):
        print(f"| {name} | {pick.sum()} | {np.median(abs(share[pick, 0])):.1f} % | "
              f"{np.median(abs(share[pick, 1])):.0f} % | {np.median(share[pick, 2]):+.0f} % |")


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
    parser.add_argument("check", choices=("wedges", "float", "steps", "cfd", "flight"))
    parser.add_argument("--store", type=Path, default=os.environ.get("HS_STORE"))
    args = parser.parse_args()
    if args.check == "wedges":
        return wedges()
    if args.store is None:
        parser.error("give --store or HS_STORE")
    if args.check == "flight":
        return flight()
    return {"float": floating, "steps": steps, "cfd": cfd}[args.check](Path(args.store))


if __name__ == "__main__":
    main()
