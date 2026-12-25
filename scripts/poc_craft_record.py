"""Write the record of the acceptance of the POC craft (design `2026-12-21-poc-craft-design.md`,
section 6.9, items 2 to 7) as one JSON file.

    pixi run python scripts/poc_craft_record.py --store FOLDER --out FILE.json

`--store`: the folder of a store with the four section tables of the POC (`HS_STORE_POC`).
The script loads `vessels/poc/poc.py` with the solve of the file (`tables="kept"`), makes the
mesh and builds the simulator with that store. It writes:

- `mesh` (item 2): the gates that fail, the junction notes, the junction records, the build
  notes, the counts of the lattice.
- `captive` (items 3 and 4): captive at 25 kt (12.861 m/s), pitch 0, the body origin 1.0 m
  above calm water, rake 0, in four cases: flaps 0, both flaps at +5 deg, the port flap only at
  +5 deg, the starboard flap only at +5 deg. For each case: the force of each strip of the
  front foil (the lattice force plus the section drag of the strip), the wrench of each lifting
  part and the total wrench, and the health lines.
- `trim_25kt` (items 5 and 6): the trim of item 5 (25 kt, pitch 0, height 1.0 m, the two sides
  tied, yaw 0; flaps, rakes and shafts free). The six rows with their tolerances, the controls
  with the distance of each to its limits, the advance ratio J, the health lines, the loads of
  each part one step from the trim, and the shaft speeds at which J is at each end of the curve
  at 15, 25 and 35 kt.
- `band` (item 7): the same trim at 18, 20, 30 and 35 kt. The trim solver does not stop at a
  limit: a control beyond its limit is written as that (`beyond` true), and the script does not
  fail on it. A trim that does not solve is written with its refusal text.

Body axes FSD: +x forward, +y starboard, +z down; N and N m about the body origin. Each angle
in the record is in rad and in deg; each shaft speed in rev/s. The script makes no pass or
fail decision; `tests/vessels/test_poc_flight.py` holds the checks.
"""

import argparse
import json
import math
import time
import warnings
from pathlib import Path
from typing import Any

import numpy as np

import hydrosandbox as hs
from hydrosandbox.sim.trim import rows
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[1]
CRAFT_FILE = ROOT / "vessels" / "poc" / "poc.py"
KNOT_MS = 1852.0 / 3600.0
"""One knot in m/s (1852 m in one nautical mile, 3600 s in one hour)."""
TRIM_KT = 25.0
"""Decision 5 of Denis, 2026-12-20: the first flight at 25 kt and 1.0 m."""
HEIGHT_M = 1.0
BAND_KT = (18.0, 20.0, 30.0, 35.0)
"""Spec 6.9 item 7."""
CURVE_KT = (15.0, 25.0, 35.0)
"""Spec 6.9 item 6: the speeds at which the record gives the shaft speeds of the curve ends."""
FLAP_DEG = 5.0
"""Spec 6.9 item 4."""
ROW_NAMES = ("force_x", "force_y", "force_z", "moment_x", "moment_y", "moment_z")
VELOCITIES = (hs.flight.surge, hs.flight.sway, hs.flight.heave, hs.flight.roll_rate,
              hs.flight.pitch_rate, hs.flight.yaw_rate)
KNOWN_KINDS = ("viscous_setting", "drag_table_low_confidence", "drag_table_open_sweep",
               "wave_part_unsteady")
"""The kinds of the health lines of `docs/validation/minipoc_loop.md` that the POC can give
(the plant lines of the flight `mp_rt_lqi`; the POC has no radar, so `radar_acquiring` is not
here). A line of another kind at the trim of item 5 is a stop (spec 6.9 item 5)."""


def line_record(line: Any) -> dict[str, Any]:
    """The kind, origin, subject, number and text of one health line."""
    return {"kind": str(line.kind.name), "origin": str(line.origin),
            "subject": list(line.subject), "number": line.number, "text": str(line.text)}


def lines_record(lines: Any) -> dict[str, Any]:
    """The lines, their kinds and the kinds that are not in `KNOWN_KINDS`."""
    each = [line_record(line) for line in lines]
    kinds = sorted({r["kind"] for r in each})
    return {"lines": each, "kinds": kinds,
            "new_kinds": [k for k in kinds if k not in KNOWN_KINDS]}


class Poc:
    """The craft of the file, its mesh and its simulator with the store."""

    def __init__(self, store: Path) -> None:
        loaded = hs.load(CRAFT_FILE, params={})
        assert loaded.solve is not None
        self.craft, self.solve = loaded.craft, loaded.solve
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            self.made = hs.mesh(self.craft, self.solve)
        self.mesh_warnings = [str(w.message) for w in caught]
        start = time.perf_counter()
        self.sim = hs.build(self.craft, self.made, self.solve, store=Store(store), hulls=False)
        self.build_s = time.perf_counter() - start
        thing = self.craft.thing
        self.flaps = (thing("flap_port", hs.Flap), thing("flap_stbd", hs.Flap))
        self.yaw = (thing("yaw_port", hs.Joint), thing("yaw_stbd", hs.Joint))
        self.rake = (thing("rake_port", hs.Joint), thing("rake_stbd", hs.Joint))
        self.prop = (thing("prop_port", hs.Propeller), thing("prop_stbd", hs.Propeller))
        ties = {s.command: p.command for p, s in (self.flaps, self.yaw, self.rake, self.prop)}
        self.problem = self.sim.trim_problem(motion=hs.STRAIGHT, ties=ties)

    def limits_of(self, command: Any) -> tuple[float, float]:
        """The limits of the thing of `command`: rad for a flap or a joint, rev/s for a
        propeller."""
        for thing in (*self.flaps, *self.yaw, *self.rake):
            if thing.command == command:
                assert thing.limits_rad is not None
                return thing.limits_rad
        for prop in self.prop:
            if prop.command == command:
                return prop.limits_revps
        raise KeyError(str(command))


def mesh_record(poc: Poc) -> dict[str, Any]:
    """Item 2: the gates, the junction notes and records, the build notes, the counts."""
    made = poc.made
    counts = {name: list(lat.collocation.shape[:2]) for name, lat in made.lattices.items()}
    return {
        "gates": len(made.report.results),
        "gates_failed": [f"{r.name} {r.part}: {r.message}" for r in made.report.results
                         if not r.passed],
        "warnings": poc.mesh_warnings,
        "junction_notes": list(made.junction_notes),
        "junctions": [{"part": j.part, "end": j.end, "other": j.other, "line": j.line,
                       "moved_m": j.moved_m} for j in made.junctions],
        "build_notes": list(made.build_notes),
        "strips_chordwise": counts,
        "bound_rings": int(sum(a * b for a, b in counts.values())),
        "strips": int(sum(a for a, _ in counts.values())),
        "build_s": round(poc.build_s, 2),
    }


def captive_record(poc: Poc, flaps_deg: tuple[float, float]) -> dict[str, Any]:
    """Items 3 and 4: one captive case at 25 kt, pitch 0, height 1.0 m, rake 0, with the port
    and the starboard flap at `flaps_deg`."""
    angles = {flap.angle: math.radians(deg) for flap, deg in zip(poc.flaps, flaps_deg,
                                                                  strict=True)}
    case = hs.Captive({hs.flight.surge: TRIM_KT * KNOT_MS}, angles,
                      pose={hs.flight.height: HEIGHT_M, hs.flight.pitch: 0.0})
    result = poc.sim.captive(case)
    parts = {}
    for part in poc.craft.lifting_parts():
        load = result.loads.of(part)
        lattice = np.asarray(load.wrench_body, dtype=float)
        viscous = np.asarray(load.viscous_wrench_body, dtype=float)
        parts[part.name] = {"wrench_body": (lattice + viscous).tolist(),
                            "lattice_wrench_body": lattice.tolist(),
                            "viscous_wrench_body": viscous.tolist()}
    front = result.loads.of(poc.craft.part("front_foil", hs.Foil))
    lattice = np.asarray(front.strip_force_n, dtype=float)
    drag = np.asarray(front.strip_drag_n, dtype=float)
    total = np.asarray(result.total_wrench_body, dtype=float)
    return {"flaps_deg": list(flaps_deg),
            "front_strip_force_n": (lattice + drag).tolist(),
            "front_strip_lattice_n": lattice.tolist(),
            "front_strip_drag_n": drag.tolist(),
            "parts": parts,
            "total_wrench_body": total.tolist(),
            "health": lines_record(result.health_lines)}


def controls_record(poc: Poc, trim: Any) -> dict[str, Any]:
    """Each control of the trim with its limits, the distance to the nearer limit (negative:
    beyond it) and the flag `beyond`."""
    out = {}
    for name, value in poc.sim.command(trim).values.items():
        low, high = poc.limits_of(name)
        distance = min(value - low, high - value)
        each = {"value": value, "low": low, "high": high, "distance": distance,
                "beyond": distance < 0.0}
        if str(name).startswith(("flap", "yaw", "rake")):
            each.update({k + "_deg": math.degrees(each[k])
                         for k in ("value", "low", "high", "distance")})
        out[str(name)] = each
    return out


def trim_record(poc: Poc, speed_kt: float, loads: bool) -> dict[str, Any]:
    """The trim at `speed_kt`, pitch 0, height 1.0 m, yaw 0 (the two sides tied). With `loads`:
    the loads of each part one step from the trim, the six body velocities held."""
    speed = speed_kt * KNOT_MS
    pins = {hs.flight.speed: speed, hs.flight.height: HEIGHT_M, poc.yaw[0].command: 0.0,
            hs.flight.pitch: 0.0}
    record: dict[str, Any] = {"speed_kt": speed_kt, "speed_ms": speed}
    start = time.perf_counter()
    try:
        trim = poc.problem.solve(pins)
    except Exception as error:  # noqa: BLE001 - a trim that does not solve is the result
        record["refused"] = f"{type(error).__name__}: {error}"
        return record
    record["trim_s"] = round(time.perf_counter() - start, 2)
    record["text"] = str(trim)
    record["rows"] = {}
    for name in ROW_NAMES:
        left, tolerance = trim.row_left(getattr(rows, name)), trim.tolerance_of(getattr(rows,
                                                                                         name))
        record["rows"][name] = {"left": left, "tolerance": tolerance,
                                "inside": abs(left) <= tolerance}
    record["controls"] = controls_record(poc, trim)
    shaft = poc.sim.command(trim).values[poc.prop[0].command]
    curve = poc.prop[0].open_water
    assert curve is not None
    record["J"] = (1.0 - curve.wake_fraction) * speed / (shaft * poc.prop[0].diameter_m)
    record["j_range"] = list(curve.j_range)
    record["conditioning"], record["weakest"] = trim.conditioning, str(trim.weakest)
    record["steps"], record["corrections"], record["fall_back"] = (trim.steps, trim.corrections,
                                                                   trim.fall_back)
    record["weight_n"], record["buoyancy_n"] = trim.weight_n, trim.buoyancy_n
    record["health"] = lines_record(trim.health_lines)
    if loads:
        record["loads"] = step_loads(poc, trim)
    return record


def step_loads(poc: Poc, trim: Any) -> dict[str, Any]:
    """The loads of each part of one step from the trim state, the six body velocities held
    (the form of the trim gate of Task 7)."""
    state = poc.sim.state(trim, held=VELOCITIES)
    out = poc.sim.advance(state, poc.sim.command(trim), outside=poc.sim.thrust_of(trim) or None)
    parts: dict[str, Any] = {}
    for part in poc.craft.lifting_parts():
        load = out.loads.of(part)
        lattice = np.asarray(load.wrench_body, dtype=float)
        viscous = np.asarray(load.viscous_wrench_body, dtype=float)
        total = lattice + viscous
        parts[part.name] = {"wrench_body": total.tolist(), "lattice_wrench_body": lattice.tolist(),
                            "viscous_wrench_body": viscous.tolist(),
                            "finite": bool(np.isfinite(total).all())}
    for name in poc.craft.part_names():
        part = poc.craft.part(name)
        if isinstance(part, hs.Pod):
            parts[name] = {"wrench_body": np.asarray(out.loads.of(part).wrench_body,
                                                     dtype=float).tolist()}
        elif isinstance(part, hs.Propeller):
            load = out.loads.of(part)
            parts[name] = {"thrust_n": load.thrust_n, "torque_nm": load.torque_nm,
                           "power_w": load.power_w, "advance_ratio": load.advance_ratio,
                           "wrench_body": np.asarray(load.wrench_body, dtype=float).tolist()}
    return {"parts": parts, "health": lines_record(out.health_lines)}


def curve_ends(poc: Poc) -> dict[str, Any]:
    """Item 6: at 15, 25 and 35 kt, the shaft speed n = (1 - w) U / (J D) at each end of the
    J range of the curve, and J at the shaft limit."""
    prop = poc.prop[0]
    curve = prop.open_water
    assert curve is not None
    low, high = curve.j_range
    out = {}
    for kt in CURVE_KT:
        advance = (1.0 - curve.wake_fraction) * kt * KNOT_MS
        out[f"{kt:g}"] = {f"shaft_at_J_{high:g}": advance / (high * prop.diameter_m),
                          f"shaft_at_J_{low:g}": advance / (low * prop.diameter_m),
                          "J_at_shaft_limit": advance / (prop.limits_revps[1] * prop.diameter_m)}
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    poc = Poc(args.store)
    record: dict[str, Any] = {"craft_file": str(CRAFT_FILE.relative_to(ROOT)),
                              "store": str(args.store),
                              "solve": {"dt_s": poc.solve.dt_s,
                                        "reference_speed_ms": poc.solve.reference_speed_ms,
                                        "speed_range_ms": list(poc.solve.speed_range_ms),
                                        "free_surface": poc.solve.free_surface,
                                        "tables": poc.solve.tables},
                              "axes": "body FSD: +x forward, +y starboard, +z down; N, N m "
                                      "about the body origin"}
    args.out.parent.mkdir(parents=True, exist_ok=True)

    def write() -> None:  # after each section, so a late error keeps the sections before it
        args.out.write_text(json.dumps(record, indent=1, default=str))

    record["mesh"] = mesh_record(poc)
    write()
    print("mesh", record["mesh"]["bound_rings"], record["mesh"]["gates_failed"], flush=True)
    record["captive"] = {}
    for label, flaps in (("flaps_0", (0.0, 0.0)), ("flaps_5", (FLAP_DEG, FLAP_DEG)),
                         ("port_5", (FLAP_DEG, 0.0)), ("stbd_5", (0.0, FLAP_DEG))):
        record["captive"][label] = captive_record(poc, flaps)
        write()
    print("captive done", flush=True)
    record["trim_25kt"] = trim_record(poc, TRIM_KT, loads=True)
    record["trim_25kt"]["curve_ends"] = curve_ends(poc)
    write()
    print(record["trim_25kt"].get("text", record["trim_25kt"].get("refused")), flush=True)
    record["band"] = {}
    for kt in BAND_KT:
        each = trim_record(poc, kt, loads=False)
        record["band"][f"{kt:g}"] = each
        write()
        print(kt, "kt", each.get("refused") or {k: (v.get("value_deg", v["value"]), v["beyond"])
                                                 for k, v in each["controls"].items()},
              flush=True)
    print("written", args.out, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
