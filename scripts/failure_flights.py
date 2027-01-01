"""The failures of the POC in flight, with the controllers that it has (section 6 of
`docs/superpowers/specs/2026-12-31-failure-events-design.md`). The results are in
`docs/validation/failures.md`.

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store with the tables of the POC> \\
        systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 \\
        pixi run -e ros python scripts/failure_flights.py fly --folder <folder> \\
        --strategy lqi [--motion straight] [--failure prop_port:off] [--pycontrol <checkout>]
    pixi run python scripts/failure_flights.py report --folder <folder>

`fly` flies each motion (`--motion`, repeatable; the default is straight and turn) with each failure
(`--failure`, repeatable: `name:mode`, or more than one with `+`, and `@s` after one that starts `s`
seconds later, or `@low` after one that starts when the supply pressure is low; the default is the
list of the motion, `FAILURES`, or with `--safe` the cases of the
hydraulic safe state, `SAFE`) and, with no `--safe`, one flight with none. It writes
`<strategy>_<motion>_<failure>.json`. A file that is there is not flown again. `report` prints the
table of all the files. The folder must be outside the repository. The environment `ros` has the
package of the hydraulic model.

The plant is `vessels/poc/plant_hydraulic.py`, and `plant_sensors.py` for the strategy `mpc_waves`,
which flies from the sensors. The failure starts at `FAIL_S`. Nobody reacts to it: the setpoints
stay as they are, and the controller does not know of the failure.

What a row of the table is judged by: the HSC Code (IMO resolution MSC.97(73)), annex 3, table 1:
the largest acceleration "measured horizontally", 0.20 g for level 1 and 0.35 g for level 2. The
Code does not say in which axes. This script gives two values at the centre of gravity: that of the
motion in the horizontal plane of the earth, and that which a person feels in the plane of the deck
(it has a part of gravity when the boat rolls or pitches). The level is that of the larger one."""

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

ROOT = Path(__file__).resolve().parents[1]
G_MS2 = 9.80665
FAIL_S, END_S = 10.0, 40.0
TURN_DEG_S, RAMP_S = (8.0, (1.0, 6.0))
"""8 deg/s is the largest turn of the POC `lqi`; to starboard, so port is the outer side. The turn
rate goes up between the two times and stays to the end of the flight. Choice."""
SEA = (1.0, 5.0)
"""JONSWAP from ahead, seed 1: height m, period s: the sea of the POC in the other records."""
LEVELS = (0.20, 0.35)
"""The HSC Code, annex 3, table 1, in g."""
ALONE = (0.15, 2.5)
STOP_ROLL_DEG = 60.0
LOWEST_MS = 7.71667
"""The lowest speed of the speed range of the solve of the run file (its health line): below it the
mesh gates did not check the step ratio of the lattice."""
SIDED = (*(f"prop_{{}}:{mode}" for mode in ("hold", "off", "high")),
         *(f"{thing}_{{}}:{mode}" for thing in ("yaw", "flap", "rake")
           for mode in ("hold", "low", "high")))
ENGINES = "prop_port:off+prop_stbd:off"
RADARS = tuple(f"radar_{end}_{side}" for end in ("bow", "mid", "aft") for side in ("port", "stbd"))
FAILURES = {
    # Straight in calm water the boat is symmetric, so one side is enough.
    "straight": (ENGINES, *(name.format("port") for name in SIDED)),
    "turn": (ENGINES, *(name.format(side) for name in SIDED for side in ("port", "stbd"))),
    "sea": (ENGINES, *(name.format("port") for name in SIDED)),
}
SENSOR_FAILURES = ("imu:silent", "imu:frozen", "+".join(f"{name}:silent" for name in RADARS),
                   "+".join(f"{name}:frozen" for name in RADARS), "radar_bow_port:frozen")
# The safe state (docs/superpowers/specs/2027-01-01-hydraulic-safe-state-design.md, section 11): a
# servo valve with no enable goes to its spring position: a flap and a rake toward less lift, a yaw
# stays. After a fault of a flap or a rake the four lift valves go off together, with the engines,
# and the yaws continue to steer. After a fault of a yaw only its own valve goes off and the flight
# continues. A safety controller does this `DETECT_S` after the fault (choice). A pump that stops:
# all six when the supply pressure is below `LOW_BAR` ("@low"): the accumulator is almost empty
# then, and a yaw whose valve follows its command with no pressure is free: it went to 35 deg,
# 2.6 g. With no electrical power all go at once.
DETECT_S, LOW_BAR = 0.2, 200.0
"""`LOW_BAR`: choice; below the dips of a normal flight (233 bar in the short-sea replay)."""
LIFT = tuple(f"{thing}_{side}" for thing in ("flap", "rake") for side in ("port", "stbd"))
YAWS = ("yaw_port", "yaw_stbd")


def _then(names: tuple[str, ...], late: str = "", engines: bool = True) -> str:
    parts = [*(f"{name}_enable:off" for name in names), *(ENGINES.split("+") if engines else ())]
    return "+".join(part + late for part in parts)


def _fault(name: str, one: str) -> str:
    """The case of the fault `one` of a servo valve, with what the safety controller does."""
    if name in YAWS:
        return one if one.startswith(f"{name}_enable") else "+".join(
            (one, _then((name,), f"@{DETECT_S}", engines=False)))
    others = tuple(n for n in LIFT if not one.startswith(f"{n}_enable"))
    return "+".join((one, _then(others, f"@{DETECT_S}")))


SAFE_CASES = {
    "power": _then((*LIFT, *YAWS)),
    "pump-off": "pump:off",
    "pump-off-safe": "pump:off+" + _then((*LIFT, *YAWS), "@low"),
    **{f"{name}-{mode}-safe": _fault(name, f"{name}:{mode}")
       for name in (*LIFT, *YAWS) for mode in ("valve_low", "valve_high")},
    **{f"{name}-no_enable-safe": _fault(name, f"{name}_enable:off") for name in (*LIFT, *YAWS)},
}
SAFE = {motion: tuple(case for name, case in SAFE_CASES.items()
                      if motion == "turn" or "stbd" not in name) for motion in FAILURES}
FIELDS = ("time_s", "speed_ms", "height_m", "pitch_deg", "roll_deg", "yaw_rate_deg_s", "level_g",
          "deck_g", "hull_depth_m", "foil_out")
"""`height_m`: of the body origin. `level_g`, `deck_g`: the two accelerations of the docstring.
`hull_depth_m`: the largest immersion of a hull station. `foil_out`: 1 with a foil out of
the water: the loads are outside the model."""


def controller(strategy_name: str, cache: Path, pycontrol: Path | None) -> None:
    """The FS2 side (`fs2_lockstep.serve`): one tick as the controller node of FS2 makes it. The
    command that the strategy has ready goes out before its step. When the strategy raises, the
    command of the instant before goes out again."""
    if pycontrol is not None:
        sys.path.insert(0, str(pycontrol / "src"))
    lines = fs2_lockstep.answers()
    from fcs_apps.compositions import load  # type: ignore[import-not-found]
    from fcs_apps.compositions.sensed import (  # type: ignore[import-not-found]
        Surface,
        inertial_at_origin,
    )

    composition = load("poc").controller()
    plan = composition.strategies[strategy_name]
    plan = plan.hs or plan
    strategy = plan.build(plan.subject(cache, None, True), cache)
    setpoint = {**composition.default_setpoint, **plan.setpoint}
    started = False

    def step(tick: Any, got: dict[str, Any]) -> Any:
        nonlocal started
        out = None
        try:
            if hasattr(strategy, "hear"):
                for name, t_s, *value in got["samples"]:
                    strategy.hear(name, round(t_s * 1e9), inertial_at_origin(
                        *value, composition.hs.sensors.lever_m) if name == strategy.inertial
                        else Surface(*(math.nan if v is None else v for v in value)))
                strategy.at(tick.stamp_ns)
            if not started:
                strategy.start(tick.x, tick.u)
                started = True
            waiting = getattr(strategy, "waiting_command", lambda: None)()
            out = waiting
            solved = strategy.step(tick.x, tick.u, {**setpoint, **got["asked"]})
            out = solved if waiting is None else waiting
        except Exception as error:  # noqa: BLE001 (as the node)
            print(f"{tick.stamp_ns / 1e9:.2f} s: {error!r}", file=sys.stderr, flush=True)
            if out is None:
                return None
            return out, {"raised": True}
        return out, {"raised": False}

    fs2_lockstep.serve(composition, lambda _facts: step, lines)


def turn_rate(motion: str, now: float) -> float:
    """The turn rate that is asked for, rad/s."""
    start, end = RAMP_S
    share = max(0.0, min(1.0, (now - start) / (end - start)))
    return math.radians(TURN_DEG_S) * share if motion == "turn" else 0.0


def _sent(sample: Any) -> list[Any]:
    value = sample.value
    if hasattr(value, "quaternion_xyzw"):
        return [sample.sensor, sample.t_sample_s, list(value.quaternion_xyzw),
                list(value.omega_rad), list(value.vel_body_ms)]
    numbers = [None] * 4 if value is None else [
        value.range_m, value.normal_along, value.normal_across, value.closing_ms]
    return [sample.sensor, sample.t_sample_s,
            *(None if v is None or not math.isfinite(v) else float(v) for v in numbers)]


def fly(strategy: str, motion: str, failure: str, run: Any, folder: Path,
        pycontrol: Path | None) -> dict[str, Any]:
    """One flight: a row of `FIELDS` for each step, the angles (rad) and the shaft speeds (rev/s)
    after it, the times at which the strategy raised (the reason is in the log of the controller),
    and how the flight ended."""
    import numpy as np

    import hydrosandbox as hs

    parts = starts(failure)
    planned = tuple((time_s, hs.plant.Failure(*one)) for time_s, one in parts
                    if math.isfinite(time_s))
    waiting = [one for time_s, one in parts if not math.isfinite(time_s)]
    low_at: float | None = None
    sea = None if motion != "sea" else hs.Sea.jonswap(
        significant_height_m=SEA[0], peak_period_s=SEA[1], from_deg=0.0, seed=1)
    # The commands come from `answer`, so a stale command cannot be: one instant is one period.
    plant = hs.plant.Plant(dataclasses.replace(run, failures=planned, sea=sea))
    sim, flight = run.simulator, hs.flight
    dt, every = plant.dt_s, round(PERIOD_S / plant.dt_s)
    values = {name: float(v) for name, v in plant.record.command.items()}
    arm = np.array(sim.craft.body.cg_m, float)
    rows: list[list[float]] = []
    raised: list[float] = []
    things: list[list[float]] = []
    samples: list[Any] = []
    ended, before = None, None
    more = [] if pycontrol is None else ["--pycontrol", str(pycontrol)]
    tag = f"{strategy}_{motion}_{short(failure)}"
    try:
        with fs2_lockstep.Controller(Path(__file__), ["--strategy", strategy, *more],
                                     folder / f"controller_{strategy}",
                                     folder / f"controller_{tag}.log", sim) as fs2:
            for step in range(round(END_S / dt)):
                now = step * dt
                state = plant._state
                if step % every == 0:
                    answer = fs2.answer(state, step, values, samples=samples,
                                        asked={"turn_rate": turn_rate(motion, now)})
                    samples = []
                    if answer is None or answer["raised"]:
                        raised.append(now)
                    if answer is not None:
                        values = answer["values"]
                    refused = plant.offer(hs.plant.CommandMessage(
                        now, 0, -1, tuple(values), tuple(values.values())))
                    if refused is not None:
                        raise SystemExit(f"{tag}: command refused: {refused.value}")
                record = plant.step()
                out = record.outputs
                if out is None:
                    ended = [now, "; ".join(line.text for line in record.health_lines
                                            if line.kind.fault)]
                    break
                samples += [_sent(sample) for sample in record.samples]
                if waiting and record.drive["p_junction"] < LOW_BAR * 1e5:
                    for one in waiting:
                        if (why := plant.fail(*one)) is not None:
                            raise SystemExit(f"{tag}: failure refused: {why}")
                    waiting, low_at = [], record.time_s
                roll, pitch = state[flight.roll], state[flight.pitch]
                body = np.array(record.truth.velocity_body_ms) + np.cross(
                    record.truth.rate_body_rads, arm)
                w, x, y, z = record.truth.quaternion_wxyz
                to_ned = np.array([
                    [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                    [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                    [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])
                velocity = to_ned @ body
                accel = np.zeros(3) if before is None else (velocity - before) / dt
                before = velocity
                felt = to_ned.T @ (accel - np.array([0.0, 0.0, G_MS2]))
                rows.append([
                    record.time_s, state[flight.speed], state[flight.height], math.degrees(pitch),
                    math.degrees(roll), math.degrees(state[flight.yaw_rate]),
                    math.hypot(accel[0], accel[1]) / G_MS2, math.hypot(felt[0], felt[1]) / G_MS2,
                    max((float(h.immersion_m.max()) for h in out.hulls.values()), default=0.0),
                    float(any(line.kind.name == "foil_cuts_surface"
                              for line in record.health_lines))])
                things.append([*record.actuators.values()])
                if abs(rows[-1][4]) > STOP_ROLL_DEG:
                    ended = [now, f"the roll is larger than {STOP_ROLL_DEG:g} deg"]
                    break
    finally:
        plant.close()
    return {"strategy": strategy, "motion": motion, "failure": failure, "rows": rows,
            "things": things, "names": list(plant.record.actuators), "raised": raised,
            "ended": ended, "low_at": low_at}


def starts(failure: str) -> list[tuple[float, tuple[str, str]]]:
    """The time and the (name, mode) of each part of a failure of `--failure`; the time of a part
    that waits for a low supply pressure is infinite."""
    if failure == "none":
        return []
    found = []
    for part in failure.split("+"):
        one, _, late = part.partition("@")
        name, mode = one.split(":")
        found.append((math.inf if late == "low" else FAIL_S + float(late or 0.0), (name, mode)))
    return found


def short(failure: str) -> str:
    """The name of a failure for a file and for a row."""
    for name, case in SAFE_CASES.items():
        if failure == case:
            return name
    names = failure.split("+")
    if failure == ENGINES:
        return "engines-off"
    if len(names) == len(RADARS):
        return f"radars-{names[0].split(':')[1]}"
    return failure.replace(":", "-").replace("+", "_")


def level_of(accel_g: float) -> str:
    """The level of the HSC Code of an acceleration."""
    return "1" if accel_g <= LEVELS[0] else "2" if accel_g <= LEVELS[1] else "above 2"


def valid_to(rows: Any) -> int:
    """The number of the first rows that are inside the model: no foil out of the water and no
    speed below `LOWEST_MS`, after the start of the failure."""
    import numpy as np

    out = (rows[:, 0] > FAIL_S + 1e-9) & ((rows[:, 9] > 0.0) | (rows[:, 1] < LOWEST_MS))
    return int(np.argmax(out)) if out.any() else len(rows)


def one_step(accel: Any) -> Any:
    """Which values stand alone: above `ALONE[0]` g and more than `ALONE[1]` times the step before
    and the step after. A choice, no source. The part forces of three of them showed a false force
    of a strut near the waterline (`docs/validation/failures.md` section 5, repaired 2027-01-01)."""
    import numpy as np

    alone = np.zeros(len(accel), bool)
    alone[1:-1] = (accel[1:-1] > ALONE[0]) & (
        accel[1:-1] > ALONE[1] * np.maximum(accel[:-2], accel[2:]))
    return alone


def report(folder: Path) -> None:
    """The table: the values after the start of the failure against the state just before it, to
    the end of the flight or to the time at which the boat leaves the model. A hull touch after that
    time has the mark `*`. An acceleration of one step (`one_step`) is not counted: the row then has
    the mark `+` and the value."""
    import numpy as np

    print("| Controller | Motion | Failure | Largest horizontal accel., g: earth, deck | Level "
          "| Roll change, deg | Pitch change, deg | Height change, m | First hull touch, s after "
          "| Leaves the model, s after | State there, or at the end |")
    print("|" + "---|" * 11)
    order = {name: i for i, name in enumerate(["none", *map(short, FAILURES["turn"]),
                                               *map(short, SENSOR_FAILURES), *SAFE_CASES])}
    found = [json.loads(path.read_text()) for path in folder.glob("*.json")]
    for made in sorted(found, key=lambda m: (m["strategy"], tuple(FAILURES).index(m["motion"]),
                                             order.get(short(m["failure"]), 99))):
        every = np.array(made["rows"])
        inside = valid_to(every)
        rows = every[:inside]
        after = rows[:, 0] > FAIL_S + 1e-9
        head = f"| {made['strategy']} | {made['motion']} | {short(made['failure'])} "
        if not after.any():
            print(f"{head}| the flight has no step after the failure |" + " |" * 7)
            continue
        start, a = rows[~after][-1], rows[after]
        larger = a[:, 6:8].max(axis=1)
        alone = one_step(larger)
        earth, deck = a[~alone, 6].max(), a[~alone, 7].max()
        mark = f" + {larger[alone].max():.2f} in one step" if alone.any() else ""

        def change(k: int, digits: int = 1, a: Any = a, start: Any = start) -> str:
            low, high = (a[:, k] - start[k]).min(), (a[:, k] - start[k]).max()
            return f"{low:+.{digits}f} to {high:+.{digits}f}"

        touched = np.flatnonzero((every[:, 0] > FAIL_S + 1e-9) & (every[:, 8] > 0.0))
        touch = "none" if not len(touched) else (
            f"{every[touched[0], 0] - FAIL_S:.1f}{'*' if touched[0] >= inside else ''}")
        left = "no"
        if inside < len(every):
            why = "foil out" if every[inside, 9] > 0.0 else f"below {LOWEST_MS:.1f} m/s"
            left = f"{every[inside, 0] - FAIL_S:.1f} ({why})"
        elif made["ended"] is not None:
            left = f"{made['ended'][0] - FAIL_S:.1f} ({made['ended'][1]})"
        end = (f"{'on the hulls' if a[-80:, 8].max() > 0.0 else 'flies'}, {a[-1, 1]:.1f} m/s, "
               f"roll {a[-1, 4]:+.1f} deg")
        print(f"{head}| {earth:.2f}, {deck:.2f}{mark} | {level_of(max(earth, deck))} | {change(4)} "
              f"| {change(3)} | {change(2, 2)} | {touch} | {left} | {end} |")


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n", 1)[0])
    parser.add_argument("what", choices=("fly", "report", "controller"))
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--strategy", choices=("lqi", "mpc", "mpc_waves"), default="lqi")
    parser.add_argument("--motion", action="append", choices=tuple(FAILURES), default=None)
    parser.add_argument("--failure", action="append", default=None, metavar="NAME:MODE[+...]")
    parser.add_argument("--safe", action="store_true",
                        help="the default failures are those of the hydraulic safe state")
    parser.add_argument("--pycontrol", type=Path, default=None,
                        help="a pycontrol checkout for the FS2 process")
    a = parser.parse_args()
    folder: Path = a.folder.expanduser().resolve()
    pycontrol = None if a.pycontrol is None else a.pycontrol.expanduser().resolve()
    if a.what == "report":
        return report(folder)
    if a.what == "controller":
        return controller(a.strategy, folder, pycontrol)
    if folder.is_relative_to(ROOT):
        raise SystemExit("--folder must be outside the repository")
    folder.mkdir(parents=True, exist_ok=True)
    import hydrosandbox as hs

    sensed = a.strategy == "mpc_waves"
    run = hs.plant.load_run(ROOT / "vessels/poc" / (
        "plant_sensors.py" if sensed else "plant_hydraulic.py"))
    for motion in a.motion or ("straight", "turn"):
        for failure in a.failure or (SAFE[motion] if a.safe else (
                "none", *(SENSOR_FAILURES if sensed else FAILURES[motion]))):
            file = folder / f"{a.strategy}_{motion}_{short(failure)}.json"
            if file.exists():
                continue
            made = fly(a.strategy, motion, failure, run, folder, pycontrol)
            file.write_text(json.dumps(made))
            print(file.stem, len(made["rows"]), made["ended"], flush=True)


if __name__ == "__main__":
    main()
