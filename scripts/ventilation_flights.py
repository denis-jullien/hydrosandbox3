"""A turn and a beam sea of the three boats with ventilation, a side push on the MiniPOC (check
8 of `docs/superpowers/specs/2026-12-26-ventilation-one-setting-design.md`), and the air that the
user starts on an elevator of the MiniPOC in a turn (section 6 of
`docs/superpowers/specs/2026-12-27-near-surface-tip-ventilation-design.md`). The results are in
sections 6 and 7 of `docs/validation/ventilation.md`.

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store with the tables of the boat> \\
        systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 \\
        pixi run python scripts/ventilation_flights.py fly --vessel poc --folder <folder> \\
        [--setting on] [--case turn] [--slip] [--pycontrol <pycontrol checkout>] \\
        [--tip [--ballast] [--rudder | --no-air | --unit <name>] [--turn 20] [--height <m>] \\
        [--start 11] [--hold 2] [--slow <s> [--slow-to 5]]]
    pixi run python scripts/ventilation_flights.py report --folder <folder>

`fly` flies the turn and the sea for each setting of `Solve.ventilation` (`--setting` and `--case`,
repeatable; the default is all) and writes `<vessel>_<case>_<setting>.json`. `--slip` flies the case
`slip` in their place: the push `PUSH` to the side, which gives a start. `--tip` flies the case
`tip` of the MiniPOC, only with "on" (`TipTurn`): `--ballast` with the ballast `BALLAST`, `--rudder`
with air on the rudder of the elevator too, `--no-air` with no start by the user, to compare,
`--unit` (repeatable) with air on these units in their place, `--turn` with another turn rate
(deg/s), `--height` with another height command (m) than that of the tip at the surface, `--start`
with another time of the first start (s), `--hold` with another time from that start to the end of
the turn command (s), `--slow` with a speed command that falls in the turn from this time on (s), to
`--slow-to` (m/s). Its file is `minipoc_tip<turn rate>[-<height>][-start<s>][-hold<s>]
[-slow<s>-to<m/s>][-ballast][-rudder | -no-air | -<unit>...]_on.json` (`tip_case`). `report` prints
the tables of all the files. The folder must be outside the repository.

`--pycontrol`: the FS2 process imports `fcs_poc_pycontrol` from this checkout (its folder `src`),
not the one of the FS2 environment. An FS2 checkout that imports `PlannedWater` needs a pycontrol
that has it (branch `wave-input`).

The plant is that of `vessels/<vessel>/plant.py` at its trim, with no sensors. The controller is a
strategy of the FS2 composition on the true state (`scripts/fs2_lockstep.py`): `lqi` for the
MiniPOC and the POC, `tracking` for the SiFly.
"""

import argparse
import dataclasses
import json
import math
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fs2_lockstep
from fs2_lockstep import PERIOD_S

G_MS2 = 9.80665

ROOT = Path(__file__).resolve().parents[1]
CASES = ("turn", "sea")
"""`turn`: calm water; the turn rate goes from 0 to its largest value in `RAMP_S`, stays for
`HOLD_S` and goes back to 0 in `RAMP_S`. `sea`: straight flight, the sea from starboard."""
START_S, RAMP_S, HOLD_S, END_S = 2.0, 8.0, 2.0, 24.0
SETTINGS = ("off", "on")
"""The values of `Solve.ventilation`."""
FIELDS = ("time_s", "speed_ms", "height_m", "pitch_deg", "roll_deg", "turn_deg_s", "slip_deg",
          "side_n", "down_n")
UNIT_FIELDS = ("air", "load", "start_ratio", "stay_ratio", "reach")
"""What a flight keeps of each unit at each step (`hs.Outputs.ventilation`)."""


@dataclasses.dataclass(frozen=True)
class Push:
    """A force from outside to starboard in body axes, in calm water: the case `slip`."""

    force_n: float
    down_m: float
    """The height of its line of action, m below the body origin, at the centre of gravity along
    the body."""
    start_s: float
    seconds: float


@dataclasses.dataclass(frozen=True)
class Boat:
    """The values of the flights of one boat: chosen, no source."""

    strategy: str
    turn_deg_s: float
    sea: tuple[float, float]
    """JONSWAP: height m, period s; seed 1."""


BOATS = {"minipoc": Boat("lqi", 30.0, (0.25, 3.0)), "poc": Boat("lqi", 8.0, (0.50, 4.0)),
         "sifly": Boat("tracking", 45.0, (0.10, 3.0))}


SLOW_MS2 = 0.5
"""How fast the speed command falls in the turn (`TipTurn.slow_s`), m/s2: choice, no source."""


@dataclasses.dataclass(frozen=True)
class TipTurn:
    """The case `tip`: a turn to starboard in calm water, so the port elevator is the outer one.

    The controller gets the speed `speed_ms`, a turn rate that goes from 0 to `turn_deg_s` in
    `ramp_s` from `start_s`, a roll of `bank` times the ideal bank of that turn, and one height for
    the whole flight: `height_m`, or that at which the outer tip of the port elevator is at the
    surface in the turn (`tip_height`). At `air_s` the user starts the air. `after_s` later the
    turn rate command, and the roll command with it, go to 0, and the speed command goes to
    `end_speed_ms`. With `slow_s` the speed command falls from that time on in the turn, by
    `SLOW_MS2`, to `slow_to_ms`, and stays there after the turn; the roll command is `bank` times
    the ideal bank at the speed command."""

    speed_ms: float = 7.5  # [observed] the air started at 7 to 8 m/s
    end_speed_ms: float = 6.0  # [observed] it stopped at about 6 m/s
    turn_deg_s: float = 20.0  # choice: the turn of section 2 of the design; not known
    bank: float = 0.45  # choice; [observed] less than half of the ideal bank
    start_s: float = 3.0  # choice
    ramp_s: float = 5.0  # choice
    air_s: float = 11.0  # choice: 3 s after the end of the ramp
    after_s: float = 2.0  # choice
    height_m: float | None = None  # None: `tip_height`
    slow_s: float | None = None  # None: the speed command does not fall in the turn
    slow_to_ms: float = 5.0  # choice: below the 6 m/s [observed] at which the air stopped

    def commands(self, now: float) -> dict[str, float]:
        """The speed (m/s), the turn rate (rad/s) and the roll (rad) that are asked for."""
        share = max(0.0, min(1.0, (now - self.start_s) / self.ramp_s))
        over = now >= self.air_s + self.after_s - 1e-9
        rate = 0.0 if over else math.radians(self.turn_deg_s) * share
        speed = self.end_speed_ms if over else self.speed_ms
        if self.slow_s is not None:
            fall = SLOW_MS2 * max(0.0, now - self.slow_s)
            speed = max(self.slow_to_ms, self.speed_ms - fall)
        return {"speed": speed, "turn_rate": rate, "roll": self.bank * ideal_bank(speed, rate)}

    def roll(self, rate_rads: float) -> float:
        """The roll command (rad) at a turn rate command and the speed `speed_ms`."""
        return self.bank * ideal_bank(self.speed_ms, rate_rads)


PITCH_RAD = math.radians(-2.9)
"""The pitch command of the `lqi` of the MiniPOC (FS2 `fcs_vessels/minipoc/control.py`,
`LQI_PITCH`)."""
TIP_TIMES = (2.9, 5.5, 8.0, 10.9, 11.1, 11.25, 11.5, 12.0, 12.5, 12.95, 13.25, 13.5, 14.0, 15.0,
             17.0, 20.0, 24.0)
"""The times of the rows that `report` prints."""
TIP_UNITS = ("elevator_port port half", "rudder_port")
"""The outer elevator half, whose tip comes to the surface, and the rudder that carries it."""
TIP_FIELDS = ("point_height_m", "tip_depth_m", "elevator_up_n", "rudder_side_n",
              "asked_turn_deg_s", "asked_roll_deg", "asked_speed_ms")
"""What the case `tip` keeps of each step: the height of the controller point, the depth of the free
end of `TIP_UNITS[0]` (its highest corner, as the rule reads it), the lift of the port elevator (its
two halves), the force of the port rudder to starboard, and the commands."""
BALLAST = {"mass_kg": 57.54, "x_m": 0.769}
"""The load condition of the MiniPOC simulation with 8 kg of ballast (design 2026-12-27, sections 2
and 7): its mass and the place of the centre of gravity, forward of the transom. The height of the
centre of gravity and the radii of gyration are those of the craft file (choice: no other value)."""
PUSH = Push(force_n=1400.0, down_m=-0.1, start_s=2.0, seconds=0.5)
"""Chosen by tries on the MiniPOC, no source: at the same place 1200 N gives no start. It is 2.6
times the weight of the boat."""


def turn_rate(boat: Boat, now: float) -> float:
    """The turn rate that is asked for in the case `turn`, rad/s."""
    up = (now - START_S) / RAMP_S
    down = (START_S + 2.0 * RAMP_S + HOLD_S - now) / RAMP_S
    return math.radians(boat.turn_deg_s) * max(0.0, min(1.0, up, down))


def tip_case(tip: TipTurn, ballast: bool, starts: tuple[str, ...]) -> str:
    """The name of a flight of the case `tip`: only what is not the default is in it."""
    default = TipTurn()
    words = [f"tip{tip.turn_deg_s:g}"]
    words += [] if tip.height_m is None else [f"{tip.height_m:.2f}"]
    words += [] if tip.air_s == default.air_s else [f"start{tip.air_s:g}"]
    words += [] if tip.after_s == default.after_s else [f"hold{tip.after_s:g}"]
    if tip.slow_s is not None:
        words += [f"slow{tip.slow_s:g}", f"to{tip.slow_to_ms:g}"]
    words += ["ballast"] * ballast
    if starts != TIP_UNITS[:1]:
        words += (["no-air"] if not starts else ["rudder"] if starts == TIP_UNITS else
                  [name.replace(" ", "_") for name in starts])
    return "-".join(words)


def ideal_bank(speed_ms: float, rate_rads: float) -> float:
    """The bank (rad) at which the weight and the force of the turn have their sum along the down
    axis of the body: `tan(bank) = U r / g`."""
    return math.atan(speed_ms * rate_rads / G_MS2)


def tip_height(run: Any, roll: float, pitch: float) -> float:
    """The height (m) of the controller point above calm water at which the free end of
    `TIP_UNITS[0]` is at the surface, at `roll` and `pitch` (rad) and the joint angles of the trim.
    It comes from the geometry only."""
    from hydrosandbox.solver.surface import depth, pose_of

    pose = pose_of(0.0, roll, pitch)
    # At the body height 0 the tip is `down . tip` deep, so there the body height is that number.
    return tip_depth(run.simulator, run.simulator.state(run.trim), pose) - float(
        depth(pose, run.controller_point_m))


def tip_depth(sim: Any, state: Any, pose: Any) -> float:
    """The depth (m) of the free end of `TIP_UNITS[0]` at the joint angles of `state`, from the
    points of the ventilation rule (private: `FlightAir` has no public form of them)."""
    rule = sim._air
    angles = {s: state[s] for s in (*sim.layout.joint_signals, *sim.layout.flap_signals)}
    points = rule._tip_points[rule.names.index(TIP_UNITS[0])]
    return float(rule._depths(angles, pose)[0][points].min())


def controller(vessel: str, cache: Path, pycontrol: Path | None, tip: bool) -> None:
    """The FS2 side (`fs2_lockstep.serve`). `tip`: the `lqi` follows the roll command too. It has
    an integral of the roll error, and without the command it holds the bank of its own trims
    (nearly the ideal one)."""
    if pycontrol is not None:
        sys.path.insert(0, str(pycontrol / "src"))
    lines = fs2_lockstep.answers()
    from fcs_apps.compositions import load  # type: ignore[import-not-found]

    composition = load(vessel).controller()
    plan = composition.strategies[BOATS[vessel].strategy]
    plan = plan.hs or plan
    # `applied`: the strategy for a plant whose applied commands hold the shaft (the SiFly).
    build = plan.applied or plan.build
    strategy = build(plan.subject(cache, None, True), cache)
    setpoint = {**composition.default_setpoint, **plan.setpoint}
    if tip:
        from fcs_apps.compositions.strategies import flight  # type: ignore[import-not-found]

        # `LqiStrategy` has no public argument for this in the FS2 composition.
        strategy._tracked = (*strategy._tracked, flight.roll)
        strategy.uses = (*strategy.uses, "roll")

    def step(tick: Any, got: dict[str, Any]) -> Any:
        if tick.first:
            strategy.start(tick.x, tick.u)
        return strategy.step(tick.x, tick.u, {**setpoint, **got["asked"]}), {}

    fs2_lockstep.serve(composition, lambda _facts: step, lines)


def plant(vessel: str, setting: str, ballast: bool = False) -> Any:
    """The run file of the boat with the ventilation `setting`. `ballast`: with `BALLAST` (the
    MiniPOC only: the numbers are in the axes of its craft file)."""
    import hydrosandbox as hs

    build, body = hs.build, hs.Body

    def loaded(**values: Any) -> Any:
        _, y, z = values["cg_m"]
        return body(**{**values, "mass_kg": BALLAST["mass_kg"], "cg_m": (BALLAST["x_m"], y, z)})

    def built(craft: Any, mesh: Any, solve: Any, **more: Any) -> Any:
        more.pop("sensors", None)
        return build(craft, mesh, solve.with_(ventilation=setting), **more)

    hs.build = built  # type: ignore[assignment]
    if ballast:
        hs.Body = loaded  # type: ignore[assignment,misc]
    try:
        return hs.plant.load_run(ROOT / f"vessels/{vessel}/plant.py")
    finally:
        hs.build, hs.Body = build, body  # type: ignore[misc]


def push_wrench(sim: Any, now: float) -> dict[Any, float] | None:
    """The wrench of `PUSH` about the body origin, or None outside its time."""
    import hydrosandbox as hs

    if not PUSH.start_s - 1e-9 <= now < PUSH.start_s + PUSH.seconds - 1e-9:
        return None
    return {hs.rows.force_y: PUSH.force_n, hs.rows.moment_x: -PUSH.down_m * PUSH.force_n,
            hs.rows.moment_z: sim.craft.body.cg_m[0] * PUSH.force_n}


def ratios(units: dict[str, list[list[float]]], dt: float) -> dict[str, dict[str, float]]:
    """From the `UNIT_FIELDS` of each unit at each step: the largest `start_ratio` and
    `stay_ratio`, the time with `stay_ratio` above 1 and the time with air (weighted with it)."""
    return {name: {"start": max(row[2] for row in rows), "stay": max(row[3] for row in rows),
                   "stay_s": dt * sum(row[3] > 1.0 for row in rows),
                   "air_s": dt * sum(abs(row[0]) for row in rows)}
            for name, rows in units.items() if rows}


def fly(vessel: str, case: str, setting: str, run: Any, folder: Path,
        pycontrol: Path | None = None, tip: TipTurn | None = None,
        starts: tuple[str, ...] = ()) -> dict[str, Any]:
    """One flight: a row of `FIELDS` for each step, the `UNIT_FIELDS` of each unit at each step
    with their `ratios`, and the starts and returns. `tip`: the flight of the case `tip`, which
    also keeps a row of `TIP_FIELDS` and the lines of a near tip. `starts`: the units on which the
    user starts air in it, one at each step from `TipTurn.air_s`."""
    import numpy as np

    import hydrosandbox as hs
    from hydrosandbox.sim.ventilation import (
        VENTILATION_ENDED_KIND,
        VENTILATION_NEAR_KIND,
        VENTILATION_STARTED_KIND,
    )
    from hydrosandbox.solver.surface import depth, pose_from

    boat, sim, flight = BOATS[vessel], run.simulator, hs.flight
    dt = sim.solve.dt_s
    controls = {c.name: c for c in sim.craft.controls()}
    sea = None
    if case == "sea":
        sea = hs.Sea.jonswap(significant_height_m=boat.sea[0], peak_period_s=boat.sea[1],
                             from_deg=90.0, seed=1)
    state, command = sim.state(run.trim), sim.command(run.trim)
    values = {name: run.trim[control] for name, control in controls.items()}
    rows: list[list[float]] = []
    events: list[list[Any]] = []
    units: dict[str, list[list[float]]] = {}
    every, fault = round(PERIOD_S / dt), None
    more = [] if pycontrol is None else ["--pycontrol", str(pycontrol)]
    tips: list[list[float]] = []
    asked: dict[str, float] = {}
    kinds = (VENTILATION_STARTED_KIND, VENTILATION_ENDED_KIND)
    waiting, height = list(starts), 0.0
    strips = [np.flatnonzero(np.asarray(sim.layout.strip_part) == k)
              for name in ("elevator_port", "rudder_port")
              for k, part in enumerate(sim.layout.part_names) if part == name]
    if tip is not None:
        more.append("--tip")
        kinds = (*kinds, VENTILATION_NEAR_KIND)
        height = (tip.height_m if tip.height_m is not None else
                  tip_height(run, tip.roll(math.radians(tip.turn_deg_s)), PITCH_RAD))
    with fs2_lockstep.Controller(Path(__file__), ["--vessel", vessel, *more],
                                 folder / f"controller_{vessel}",
                                 folder / f"controller_{vessel}_{case}_{setting}.log", sim) as fs2:
        for step in range(round(END_S / dt)):
            now = step * dt
            if step % every == 0:
                asked = {"turn_rate": turn_rate(boat, now) if case == "turn" else 0.0}
                if tip is not None:
                    asked = {**tip.commands(now), "height": height}
                values = fs2.answer(state, step, values, asked=asked)["values"]
                for name, value in values.items():
                    command = command.with_(controls[name], value)
            begun = None
            if tip is not None and waiting and now >= tip.air_s - 1e-9:
                begun = hs.StartAir(waiting.pop(0))
                refusal = sim.air_refusal(state, begun)
                if refusal is not None:
                    events.append([now, "refused", f"start by the user refused: {refusal}"])
                    begun = None
            out = sim.advance(state, command, sea=sea, start_air=begun,
                              outside=push_wrench(sim, now) if case == "slip" else None)
            if not out.stepped:
                fault = [now, [line.text for line in out.health_lines if line.kind.fault]]
                break
            for name, unit in out.ventilation.items():
                units.setdefault(name, []).append([getattr(unit, f) for f in UNIT_FIELDS])
            events += [[now, line.kind.name, line.text] for line in out.health_lines
                       if line.kind in kinds]
            force = out.strip_force_n.sum(axis=0)
            rows.append([state.time_s, state[flight.speed], state[flight.height],
                         math.degrees(state[flight.pitch]), math.degrees(state[flight.roll]),
                         math.degrees(state[flight.yaw_rate]),
                         math.degrees(math.atan2(state[flight.sway], state[flight.surge])),
                         float(force[1]), float(force[2])])
            if tip is not None:
                elevator, rudder = (out.strip_force_n[at].sum(axis=0) for at in strips)
                pose = pose_from(state.position_m, state.attitude)
                tips.append([-float(depth(pose, run.controller_point_m)),
                             tip_depth(sim, state, pose), -float(elevator[2]), float(rudder[1]),
                             math.degrees(asked["turn_rate"]), math.degrees(asked["roll"]),
                             asked["speed"]])
            if abs(state[flight.roll]) > math.radians(60.0):
                fault = [now, ["the roll is larger than 60 deg: the flight stops"]]
                break
    struts = [part.name for part in sim.craft.lifting_parts() if isinstance(part, hs.Strut)]
    made = {"rows": rows, "events": events, "struts": struts, "units": units,
            "ratio": ratios(units, dt), "fault": fault}
    if tip is not None:
        chord = {name: float(c) for name, c in zip(sim.air_units, sim._air._chord, strict=True)}
        made |= {"tips": tips, "height_command_m": height, "chord_m": chord,
                 "mass_kg": sim.craft.body.mass_kg, "cg_m": list(sim.craft.body.cg_m),
                 "tip": dataclasses.asdict(tip)}
    return made


def angle_deg(unit: list[float], chord_m: float, speed_ms: float, strut: bool) -> float:
    """The size of the angle of a unit, deg, from the ratios of its `UNIT_FIELDS` and their limits:
    that of the start of a strut, that of the return of a foil half (with the speed of the boat;
    the rule has that of the part). 0 for a foil half whose angle is not toward its air."""
    from hydrosandbox.sim.ventilation import VAPOUR_MARGIN_PA
    from hydrosandbox.sim.ventilation_limits import strut_start_angle, tip_return_angle

    if strut:
        sigma_v = VAPOUR_MARGIN_PA / (0.5 * 1025.0 * speed_ms**2)
        return math.degrees(unit[2] * float(strut_start_angle(sigma_v)))
    return math.degrees(unit[3] * float(tip_return_angle(speed_ms / math.sqrt(G_MS2 * chord_m))))


def report_tips(folder: Path) -> None:
    """The tables of the case `tip`: one for each flight."""
    import numpy as np

    for path in sorted(folder.glob("minipoc_tip*_on.json")):
        found = json.loads(path.read_text())
        a, tips = np.array(found["rows"]), np.array(found["tips"])
        roll, turn, slip = np.abs(a[:, 4:7]).max(axis=0)
        print(f"\n{path.stem}: {found['mass_kg']:.2f} kg, centre of gravity "
              f"{found['cg_m'][0]:.3f} m, height command {found['height_command_m']:.3f} m, "
              f"end: {found['fault'] or 'flown'}\nlargest roll {roll:.1f} deg, "
              f"slip {slip:.1f} deg, turn rate {turn:.1f} deg/s")
        print("| Time, s | Speed, m/s | Height, m | Roll, deg | Asked | Turn, deg/s | Asked "
              "| Slip, deg | Pitch, deg | Tip under water, cm | Elevator: air | Angle, deg "
              "| Lift, N | Rudder: air | Angle, deg | Side force, N |\n|" + "---|" * 16)
        for time in TIP_TIMES:
            k = round(time / (a[1, 0] - a[0, 0])) - 1
            if k >= len(a):
                break
            r, t, words = a[k], tips[k], []
            for unit, force in zip(TIP_UNITS, (t[2], t[3]), strict=True):
                u = found["units"][unit][k]
                size = angle_deg(u, found["chord_m"][unit], r[1], unit in found["struts"])
                words += [f"{u[0]:.2f}", f"{size:.1f}", f"{force:.0f}"]
            print(f"| {time:.2f} | {r[1]:.2f} | {t[0]:.3f} | {r[4]:.1f} | {t[5]:.1f} | {r[5]:.1f} "
                  f"| {t[4]:.0f} | {r[6]:.1f} | {r[3]:.1f} | {100.0 * t[1]:.1f} "
                  f"| {' | '.join(words)} |")
        for now, _, text in found["events"]:
            print(f"- {now:.3f} s: {text}")


def report(folder: Path) -> None:
    """The tables of the page."""
    import numpy as np

    print("| Boat | Case | Setting | Starts | Returns | First start, s | Height, m | Roll, deg "
          "| Pitch, deg | Slip, deg | Slowest, m/s | Same as off | End |\n|" + "---|" * 13)
    units, groups = [], []
    for vessel in BOATS:
        for case in (*CASES, "slip"):
            off = None
            for setting in SETTINGS:
                path = folder / f"{vessel}_{case}_{setting}.json"
                if not path.exists():
                    continue
                found = json.loads(path.read_text())
                off = found["rows"] if setting == "off" else off
                same = "" if off is None or setting == "off" else (
                    "each bit" if found["rows"] == off else "no")
                a = np.array(found["rows"])
                starts = [e for e in found["events"] if e[1].endswith("started")]
                span = [f"{a[:, k].min():.{n}f} to {a[:, k].max():.{n}f}"
                        for k, n in ((2, 3), (4, 1), (3, 1), (6, 1))]
                fault = found["fault"]
                print(f"| {vessel} | {case} | {setting} | {len(starts)} "
                      f"| {len(found['events']) - len(starts)} "
                      f"| {f'{starts[0][0]:.2f}' if starts else 'none'} | {' | '.join(span)} "
                      f"| {a[:, 1].min():.2f} | {same} "
                      f"| {'flown' if fault is None else f'{fault[0]:.2f} s: {fault[1]}'} |")
                units += [f"| {vessel} | {case} | {setting} | {name} | {value['start']:.2f} "
                          f"| {value['stay']:.2f} | {value['stay_s']:.2f} | {value['air_s']:.2f} |"
                          for name, value in found["ratio"].items()]
                for word, strut in (("struts", True), ("foils", False)):
                    of = [v for n, v in found["ratio"].items() if (n in found["struts"]) == strut]
                    if of:
                        most = [f"{max(v[key] for v in of):.2f}" for key in ("start", "stay")]
                        times = sorted(v["stay_s"] for v in of)
                        groups.append(f"| {vessel} | {case} | {word} | {' | '.join(most)} "
                                      f"| {times[0]:.1f} to {times[-1]:.1f} |")
    print("\n| Boat | Case | Units | Largest start_ratio | Largest stay_ratio "
          "| stay_ratio above 1, s, of one unit |\n|" + "---|" * 6)
    print("\n".join(groups))
    print("\n| Boat | Case | Setting | Unit | Largest start_ratio | Largest stay_ratio "
          "| stay_ratio above 1, s | Air, s |\n|" + "---|" * 8)
    print("\n".join(units))
    report_tips(folder)


def keep(made: dict[str, Any], folder: Path, name: str) -> None:
    """Write the flight and print its size."""
    (folder / f"{name}.json").write_text(json.dumps(made))
    print(name, "steps", len(made["rows"]), "events", len(made["events"]), "fault", made["fault"],
          flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n", 1)[0])
    parser.add_argument("what", choices=("fly", "report", "controller"))
    parser.add_argument("--vessel", choices=tuple(BOATS))
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--case", action="append", choices=CASES, default=None)
    parser.add_argument("--setting", action="append", choices=SETTINGS, default=None)
    parser.add_argument("--slip", action="store_true",
                        help="fly the case `slip`, not the turn and the sea (MiniPOC only)")
    parser.add_argument("--tip", action="store_true",
                        help="fly the case `tip`, not the turn and the sea (MiniPOC only)")
    parser.add_argument("--ballast", action="store_true", help="--tip with 8 kg of ballast")
    air = parser.add_mutually_exclusive_group()
    air.add_argument("--rudder", action="store_true",
                     help="--tip: air on the rudder of the elevator too")
    air.add_argument("--unit", action="append", default=None,
                     help="--tip: air on this unit (repeatable: one unit at each step)")
    air.add_argument("--no-air", action="store_true", help="--tip with no air of the user")
    parser.add_argument("--turn", type=float, default=TipTurn.turn_deg_s,
                        help="--tip: the turn rate, deg/s (default: %(default)g)")
    parser.add_argument("--height", type=float, default=None,
                        help="--tip: the height command, m (default: the tip at the surface)")
    parser.add_argument("--start", type=float, default=TipTurn.air_s,
                        help="--tip: the time of the first start by the user, s "
                             "(default: %(default)g)")
    parser.add_argument("--hold", type=float, default=TipTurn.after_s,
                        help="--tip: the turn command goes to 0 this time after the start, s "
                             "(default: %(default)g)")
    parser.add_argument("--slow", type=float, default=None,
                        help="--tip: the speed command falls in the turn from this time on, s "
                             "(default: it does not)")
    parser.add_argument("--slow-to", type=float, default=TipTurn.slow_to_ms,
                        help="--tip --slow: the speed command at the end of the fall, m/s "
                             "(default: %(default)g)")
    parser.add_argument("--pycontrol", type=Path, default=None,
                        help="a pycontrol checkout for the FS2 process")
    a = parser.parse_args()
    pycontrol = None if a.pycontrol is None else a.pycontrol.expanduser().resolve()
    if pycontrol is not None and not (pycontrol / "src/fcs_poc_pycontrol").is_dir():
        raise SystemExit(f"--pycontrol: {pycontrol} has no src/fcs_poc_pycontrol")
    folder: Path = a.folder.expanduser().resolve()
    if a.what == "report":
        return report(folder)
    if a.vessel is None:
        raise SystemExit("--vessel is necessary")
    if a.what == "controller":
        return controller(a.vessel, folder, pycontrol, a.tip)
    if (a.slip or a.tip) and a.vessel != "minipoc":
        raise SystemExit("--slip and --tip: the values are chosen for the MiniPOC")
    if a.slip + a.tip + bool(a.case) > 1:
        raise SystemExit("--slip and --tip fly one case of their own: give one, and no --case")
    if not a.tip and (a.ballast or a.rudder or a.no_air or a.unit or (
            a.turn, a.height, a.start, a.hold, a.slow, a.slow_to) != (
            TipTurn.turn_deg_s, None, TipTurn.air_s, TipTurn.after_s, None, TipTurn.slow_to_ms)):
        raise SystemExit("--ballast, --rudder, --no-air, --unit, --turn, --height, --start, "
                         "--hold, --slow and --slow-to are for --tip")
    if folder.is_relative_to(ROOT):
        raise SystemExit("--folder must be outside the repository")
    folder.mkdir(parents=True, exist_ok=True)
    if a.tip:
        tip = TipTurn(turn_deg_s=a.turn, height_m=a.height, air_s=a.start, after_s=a.hold,
                      slow_s=a.slow, slow_to_ms=a.slow_to)
        starts = (() if a.no_air else TIP_UNITS if a.rudder else tuple(a.unit) if a.unit else
                  TIP_UNITS[:1])
        case = tip_case(tip, a.ballast, starts)
        run = plant(a.vessel, "on", a.ballast)
        made = fly(a.vessel, case, "on", run, folder, pycontrol, tip, starts)
        return keep(made, folder, f"{a.vessel}_{case}_on")
    for setting in a.setting or SETTINGS:
        run = plant(a.vessel, setting)
        for case in ("slip",) if a.slip else a.case or CASES:
            keep(fly(a.vessel, case, setting, run, folder, pycontrol), folder,
                 f"{a.vessel}_{case}_{setting}")


if __name__ == "__main__":
    main()
