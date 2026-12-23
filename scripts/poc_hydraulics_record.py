"""The record of a flight with the POC hydraulics: the rates, the loads and the supply (POC
hydraulics design 5.4, 5.5 and 6, `docs/superpowers/specs/2026-12-22-poc-hydraulics-design.md`).

    HS_STORE=<store> systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \\
        pixi run -e ros python scripts/poc_hydraulics_record.py <gate.json> \\
        --run vessels/poc/plant_hydraulic.py --out <folder> [--load-hold] [--cylinders]

`<gate.json>` is a result of `ros/scripts/vessel_loop_gate.py first-loop` (lockstep). Its `series`
has each true state and each command of epoch 1. The script flies these commands again through
`hydrosandbox.plant.Plant` in lockstep, with no ROS and no controller, and compares each true
state with the file: position, attitude, velocities, rates, command, stamp, epoch and
`command_active`. Then it writes `<folder>/table.json` and prints it as text. `DEFINITION` says
what each number is; the file has it too.

Use the environment `ros`: the plant node of the gate flies in it. Its Warp version is not that
of the default environment, and the two do not give the same bits (`docs/validation/plant_node.md`,
section 6; seen here at step 1 of the POC, with the lags and with the hydraulics).

A run with no drive (`vessels/poc/plant.py`, the lags) flies in the same way. Its table has the
angles and the rates. It has no loads and no supply: they are absent, not zero.

`--load-hold` (a run with a drive only): the plant gives the drive the load of the step before,
held for one step. The script flies the drive alone, three times, with the references of the
flight:

1. with the loads as the plant gave them. The angles must be the bits of the flight
   (`replay_is_the_flight`);
2. the same held loads, at an exchange of 1 ms or 0.5 ms (`exchange_of`; `held_loads`);
3. at that exchange with the load linear between two plant steps, and with no delay
   (`linear_loads`).

The result is the largest difference of 2 and of 3 to 1.

`--cylinders` (a run with the drive of the POC only): the replay 2 again, with the pressures at the
valve ports and the rod force of each cylinder at each exchange (`CYLINDERS_WHAT`). The steps of the
flight are too long to show a ripple above 50 Hz.

Exit codes: 0 the table is written; 1 a true state is not bit equal (the step and the name are
in the message); 2 the input is refused; 3 the plant made no step. With 1, 2 and 3 there is no
new table.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from importlib.metadata import version
from pathlib import Path
from typing import Any, Final, NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.parts import Thing, travel_of
from hydrosandbox.plant import CommandMessage, Drive, Plant, Run, StepRecord, load_run

type Array = NDArray[np.float64]

ROOT: Final = Path(__file__).resolve().parents[1]
SCHEMA: Final = "hs-poc-hydraulics-record/1"
ANGLE: Final = ".angle"
JUNCTION: Final = "p_junction"
PRESSURES: Final = (JUNCTION, "p_pump", "p_acc")
"""The supply pressures of the POC FMU, Pa. The first is that of the junction that feeds the six
actuators (`vessels/poc/hydraulics/README.md`)."""
FLOWS: Final = ("q_pump", "q_relief")
"""The supply flows of the POC FMU, m3/s."""
BAR: Final = 1e-5  # one Pa in bar
L_MIN: Final = 6e4  # one m3/s in l/min
EXCHANGES_S: Final = (1e-3, 5e-4)
"""The exchange step of the replays 2 and 3 (design 6, "Load delay")."""
NOT_EQUAL, REFUSED, NO_STEP = 1, 2, 3

DEFINITION: Final = {
    "steps": (
        "Step k goes from the time (k - 1) dt to k dt. An angle is that of the true actuator "
        "state at the end of its step. Step 0 is the trim."),
    "largest_rate_reached": (
        "The largest rate that the surface had in this flight, in each direction. It is not a "
        "limit and not a capability of the actuator: a flight that asks for no fast move shows "
        "no fast rate. null: no motion in that direction. The whole flight counts, also its "
        "start: before_settle is true when the rate ends before settle_s of the gate."),
    "one_step": (
        "The difference of two successive angles over one step. It is the raw value, with no "
        "filter. If the drive has an oscillation of its own, for a small move this rate shows the "
        "ripple and not the move. In step 1 it also has the small move "
        "from the trim angle to the angle of the settled drive."),
    "one_period": (
        "The difference of two angles over the time of one controller period, for each start "
        "step. It is the same rate over a longer time: the ripple has less effect on it, but it "
        "is not removed. Compare it with the settled part."),
    "settled_part": (
        "The part from settle_s of the gate to its first set (or to the end). The name does not "
        "say that the surfaces are at rest: the controller flies the boat there. "
        "command_change is the change of the reference from one controller period to the next. "
        "When it is small, the rates of this part are the level of the ripple, and a largest "
        "rate near that level is not a fast move. When it is not small, the rates of this part "
        "come from the commands."),
    "ripple": (
        "The angle less its mean over the odd count of steps, centred, that is not below one "
        "controller period. Its peak to peak and its root mean square over the settled part. It "
        "has all the fast motion: the oscillation of the drive and the motion that the commands "
        "cause. Only with a small command_change is it the oscillation of the drive alone. The "
        "samples are one step apart (12.5 ms on the POC), so an oscillation above half of the step "
        "rate (50 Hz on the POC) is aliased; its size is seen only approximately."),
    "load_nm": (
        "The load that the plant gave to the drive, N m, positive toward a positive angle. It is "
        "the load of the end of the step before, held for the step. For a rate over many steps: "
        "the mean, and the range in load_range_nm. load_direction compares its sign with that "
        "of the rate."),
    "command_steps": (
        "The changes of the reference (the command, limited to the travel) that act in the steps "
        "of the rate, each with the step of its controller instant. "
        "difference_at_the_start_deg is the reference less the angle at the start of the rate: "
        "when it is much larger than the change, an earlier command causes the move."),
    "lowest_junction_pressure_bar": (
        "The lowest pressure of the junction at the ends of the steps of the rate, with the end "
        "of the step before."),
    "supply": (
        "The values at the ends of the steps, with step 0 (the settled drive). A dip or a peak "
        "between two samples is not seen. step and time_s are null for a signal that has the "
        "same value in all steps."),
    "largest_difference_to_reference": (
        "The angle at the end of a step less the reference of that step, where its size is "
        "largest."),
    "placeholders": (
        "The sheets of the POC FMU have placeholders (design 7). The numbers show hydraulics of "
        "this kind; they are not properties of the boat."),
}

HOLD_WHAT: Final = (
    "The angles of the drive alone at the ends of the plant steps, against its angles with the "
    "loads as the plant gave them (held for one step). linear_loads: exchange of exchange_s, each "
    "load linear between two plant steps, its value at the middle of each exchange. held_loads: "
    "exchange of exchange_s with the held loads: the effect of the exchange step alone. "
    "largest_difference_deg compares sample with sample. If the drive has an oscillation of its "
    "own, it can take another phase in two runs; then this difference has a part that is "
    "only the phase, up to the peak to "
    "peak of the oscillation. So largest_difference_of_the_period_mean_deg compares the means over "
    "one controller period, in which that part is much smaller. The references are held over a "
    "plant step in each run. The loads are those of the flight: the boat does not react to the "
    "other angles.")

CYLINDERS_WHAT: Final = (
    "The drive alone with the references and the held loads of the flight, at an exchange of "
    "exchange_s, from the time 0. Its values are not the bits of the flight: "
    "largest_difference_to_flight_deg and largest_pressure_difference_to_flight_bar "
    "(pa, pb) compare the ends of the plant steps. "
    "pa and pb are the pressures at the valve ports, not in the chambers: a chamber can be empty "
    "while its port has pressure. So largest_off_balance_n is given too: the mean over 1 s of "
    "pA A1 - pB A2, less that of the load, where its size is largest. It is about 0 at rest with "
    "two full chambers; a motion changes it too. longest_below_s is the longest time that one port "
    "stays below below_bar. near_end_s is the time beyond the angles of near_end_deg, where the "
    "bench has cycles at rest (`docs/validation/poc_actuator_loop.md`, section 3). ripple is the "
    "rod force above 20 Hz, as in the case long_hold of `scripts/poc_actuator_bench.py`: a cycle "
    "is above 20 N for more than 2 s or at the end, a jolt is shorter. A command change also makes "
    "a ripple. The first and the last 0.2 s are not in it.")
BELOW_BAR: Final = 1.0   # a choice
NEAR_END_DEG: Final = {"rake": (-3.4, 9.8), "yaw": (-33.0, 34.5)}
"""The last angles near each end with no cycle on the bench. The flap had none at an end."""


class Stop(Exception):
    """The script stops with the exit code `code`."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


class Flight(NamedTuple):
    """The flight again: the records from step 0, the count of steps of one controller period,
    and the time of a step in s."""

    records: list[StepRecord]
    period: int
    dt_s: float


# The gate file.


def checked_gate(gate: Mapping[str, Any], run_file: Path) -> None:
    """Refuse a file that is not a complete lockstep flight of `run_file`."""
    missing = [key for key in ("run", "dt_s", "period_s", "settle_s", "sets", "series")
               if key not in gate]
    if missing:
        raise Stop(REFUSED, f"the file has no {', '.join(missing)}: give a result of the gate "
                   "first-loop")
    if _named(Path(str(gate["run"]))) != _named(run_file):
        raise Stop(REFUSED, f"the file is a flight of the run file {gate['run']}, not of "
                   f"{run_file}")
    series = gate["series"]
    truth, commands = series.get("truth"), series.get("command")
    if not truth or not commands or len(commands[0]) != 3:
        raise Stop(REFUSED, "the file has no true states and commands of the gate first-loop")
    for k, row in enumerate(truth):
        if row[0] != k:
            raise Stop(REFUSED, f"the file has no true state of step {k}")
    period = round(gate["period_s"] / gate["dt_s"])
    instants = {row[0] for row in commands}
    for k in range(0, len(truth) - 1, period):
        if k not in instants:
            raise Stop(REFUSED, f"the file has no command of the controller instant at step {k}")


def _named(path: Path) -> tuple[str, ...]:
    """The path from its folder `vessels` on: a run file of the repository is the same one in
    another checkout. Another path: the whole path."""
    parts = path.resolve().parts
    return parts[parts.index("vessels"):] if "vessels" in parts else parts


# The flight again.


def flown_again(run: Run, gate: Mapping[str, Any]) -> Flight:
    """Fly the commands of `gate` through a new `Plant` in lockstep, and compare each true state
    with the file. The plant is reset up to the epoch of the file, as the gate does."""
    dt_s = run.simulator.solve.dt_s
    for name, here in (("dt_s", dt_s), ("period_s", run.controller_period_s)):
        if gate[name] != here:
            raise Stop(REFUSED, f"{name} of the file is {gate[name]!r}, that of the run {here!r}")
    truth = gate["series"]["truth"]
    commands = {step: (names, values) for step, names, values in gate["series"]["command"]}
    epoch = int(truth[0][7])
    plant = Plant(run, lockstep=True)
    try:
        while plant.record.epoch < epoch:
            plant.reset()
        records = [plant.record]
        _compare(truth[0], plant.record)
        for row in truth[1:]:
            record = plant.record
            if plant.waits_for() is not None:
                names, values = commands[record.step]
                refusal = plant.offer(CommandMessage(record.time_s, epoch, record.step,
                                                     tuple(names), tuple(values)))
                if refusal is not None:
                    raise Stop(REFUSED, f"the plant refused the command of step {record.step}: "
                               f"{refusal.value}")
            made = plant.step()
            if made.step != row[0]:
                lines = "; ".join(str(line) for line in made.health_lines)
                raise Stop(NO_STEP, f"the plant did not make step {row[0]}: "
                           f"{', '.join(made.notes)}: {lines}")
            _compare(row, made)
            records.append(made)
    finally:
        plant.close()
    return Flight(records, round(run.controller_period_s / dt_s), dt_s)


def _compare(row: Sequence[Any], record: StepRecord) -> None:
    """Stop when a value of the true state `row` (a row of `series["truth"]` of the gate) does
    not have the bits of `record`. The commands are compared by name."""
    truth = record.truth
    filed: dict[str, float] = {}
    here: dict[str, float] = {}
    vectors = (("position_ned_m", truth.position_ned_m),
               ("quaternion_wxyz", truth.quaternion_wxyz),
               ("velocity_body_ms", truth.velocity_body_ms),
               ("rate_body_rads", truth.rate_body_rads))
    for (name, vector), values in zip(vectors, row[1:5], strict=True):
        here |= {f"{name}[{i}]": v for i, v in enumerate(vector)}
        filed |= {f"{name}[{i}]": v for i, v in enumerate(values)}
    here |= {f"command {name}": v for name, v in record.command.items()}
    filed |= {f"command {name}": v for name, v in zip(row[9], row[5], strict=True)}
    # The stamp in whole ns, as `hs_plant.convert.stamp`.
    here |= {"stamp_ns": round(record.time_s * 1e9), "epoch": record.epoch,
             "command_active": record.command_active}
    filed |= {"stamp_ns": row[6], "epoch": row[7], "command_active": row[8]}
    if here.keys() != filed.keys():
        raise Stop(NOT_EQUAL, f"step {row[0]}: the names differ: "
                   f"{', '.join(sorted(here.keys() ^ filed.keys()))}")
    bad = [f"{name} is {float(filed[name]).hex()} in the file and {float(v).hex()} here"
           for name, v in here.items() if float(v).hex() != float(filed[name]).hex()]
    if bad:
        raise Stop(NOT_EQUAL, f"NOT BIT EQUAL at step {row[0]}: {'; '.join(bad)}. The gate flies "
                   f"in the environment `ros`; here is Warp {version('warp-lang')}")


def references_of(things: Mapping[str, Thing], command: Mapping[str, float]) -> dict[str, float]:
    """The reference of each thing: its command limited to its travel, as `Plant` does."""
    limits = {name: travel_of(thing) for name, thing in things.items()}
    return {name: min(max(command[thing.command.name], limits[name][0]), limits[name][1])
            for name, thing in things.items()}


# The table.


def settled_part(gate: Mapping[str, Any], flight: Flight) -> dict[str, Any]:
    """The first and the last step of the settled part (`DEFINITION`), or the reason of none."""
    first = round(gate["settle_s"] / flight.dt_s)
    last = min([len(flight.records) - 1,
                *(round(row["at_s"] / flight.dt_s) for row in gate["sets"])])
    if last - first < 2 * flight.period:
        return {"steps": None, "reason": f"less than two controller periods from settle_s "
                f"(step {first}) to the first set or the end (step {last})"}
    return {"steps": [first, last], "from_s": first * flight.dt_s, "to_s": last * flight.dt_s}


def _rates(angle: Array, steps: int, dt_s: float) -> Array:
    """The rate over `steps` steps that starts at each step."""
    return (angle[steps:] - angle[:-steps]) / (steps * dt_s)


def _settled(angle: Array, reference: Array, flight: Flight) -> dict[str, float]:
    """The ripple, the rates and the command changes of the settled part, from its angles and its
    references (deg)."""
    count = flight.period + (1 - flight.period % 2)   # odd, so that the mean is centred
    mean = np.convolve(angle, np.full(count, 1.0 / count), mode="valid")
    ripple = angle[count // 2:len(angle) - count // 2] - mean
    change = np.diff(reference[::flight.period])
    return {
        "ripple_peak_to_peak_deg": float(np.ptp(ripple)),
        "ripple_rms_deg": float(np.sqrt(np.mean((ripple - ripple.mean()) ** 2))),
        "largest_rate_one_step_deg_s": float(np.abs(_rates(angle, 1, flight.dt_s)).max()),
        "largest_rate_one_period_deg_s": float(
            np.abs(_rates(angle, flight.period, flight.dt_s)).max()),
        "command_change_rms_deg": float(np.sqrt(np.mean(change ** 2))),
        "largest_command_change_deg": float(np.abs(change).max()),
    }


def _reached(name: str, angle: Array, reference: Array, steps: int, sign: int, flight: Flight,
             settle_s: float) -> dict[str, Any] | None:
    """The largest rate of `name` over `steps` steps in the direction `sign`, with its cause."""
    rates = _rates(angle, steps, flight.dt_s)
    first = int(np.argmax(sign * rates))
    rate, last = float(rates[first]), first + steps
    if sign * rate <= 0.0:
        return None
    period = flight.period
    instants = range(first // period * period, last, period)
    out: dict[str, Any] = {
        "rate_deg_s": rate, "from_step": first, "to_step": last, "time_s": last * flight.dt_s,
        "before_settle": last < round(settle_s / flight.dt_s),
        "command_steps": [{"at_step": i, "change_deg": float(reference[i + 1] - reference[i])}
                          for i in instants],
        "difference_at_the_start_deg": float(reference[first + 1] - angle[first]),
    }
    window = flight.records[first:last + 1]
    if f"load.{name}" in window[0].drive:
        loads = [record.drive[f"load.{name}"] for record in window[1:]]
        load = float(np.mean(loads))
        out |= {"load_nm": load, "load_range_nm": [min(loads), max(loads)],
                "load_direction": "with the motion" if load * sign > 0.0
                else "against the motion"}
    if JUNCTION in window[0].drive:
        out["lowest_junction_pressure_bar"] = min(r.drive[JUNCTION] for r in window) * BAR
    return out


def thing_rows(run: Run, flight: Flight, settled: Sequence[int] | None, settle_s: float
               ) -> dict[str, Any]:
    """The row of each joint, flap and moving panel of the craft."""
    records = flight.records
    things = {thing.name: thing for thing in run.simulator.craft.things()
              if f"{thing.name}{ANGLE}" in records[0].actuators}
    references = [references_of(things, record.command) for record in records]
    rows: dict[str, Any] = {}
    for name in things:
        angle = np.degrees([record.actuators[f"{name}{ANGLE}"] for record in records])
        reference = np.degrees([row[name] for row in references])
        # From step 1: step 0 has the trim angle, which no step made.
        worst = 1 + int(np.argmax(np.abs(angle[1:] - reference[1:])))
        rows[name] = row = {
            "driven": f"load.{name}" in records[0].drive,
            "angle_range_deg": [float(angle.min()), float(angle.max())],
            "largest_rate_reached": {
                key: {word: _reached(name, angle, reference, steps, sign, flight, settle_s)
                      for word, sign in (("plus", 1), ("minus", -1))}
                for key, steps in (("one_step", 1), ("one_period", flight.period))},
            "settled_part": None if settled is None
            else _settled(angle[settled[0]:settled[1] + 1],
                          reference[settled[0]:settled[1] + 1], flight),
            "largest_difference_to_reference": {
                "difference_deg": float(angle[worst] - reference[worst]), "step": worst,
                "time_s": worst * flight.dt_s},
        }
        if row["driven"]:
            loads = [record.drive[f"load.{name}"] for record in records[1:]]
            row["load_range_nm"] = [min(loads), max(loads)]
    return rows


def supply_of(flight: Flight, settled: Sequence[int] | None) -> dict[str, Any] | None:
    """The lowest pressures and the largest flows of the supply, and those with the means in the
    settled part; None when the drive has not all the signals of the POC FMU."""
    records = flight.records
    if any(name not in records[0].drive for name in (*PRESSURES, *FLOWS)):
        return None

    signals = {name: np.array([record.drive[name] for record in records])
               for name in (*PRESSURES, *FLOWS)}

    def extreme(name: str, unit: str, scale: float, find: Callable[[Array], Any]
                ) -> dict[str, Any]:
        values = signals[name]
        step = int(find(values))
        value = float(values[step]) * scale
        if np.ptp(values) == 0.0:
            return {unit: value, "step": None, "time_s": None}
        return {unit: value, "step": step, "time_s": step * flight.dt_s}

    part = None
    if settled is not None:
        cut = {name: values[settled[0]:settled[1] + 1] for name, values in signals.items()}
        part = {n: {"lowest_bar": float(cut[n].min()) * BAR, "mean_bar": float(cut[n].mean()) * BAR}
                for n in PRESSURES}
        part |= {n: {"largest_l_min": float(cut[n].max()) * L_MIN,
                     "mean_l_min": float(cut[n].mean()) * L_MIN} for n in FLOWS}
    return {"lowest_pressure": {n: extreme(n, "bar", BAR, np.argmin) for n in PRESSURES},
            "largest_flow": {n: extreme(n, "l_min", L_MIN, np.argmax) for n in FLOWS},
            "settled_part": part}


# The load hold.


def exchange_of(dt_s: float, option: str) -> tuple[float, int]:
    """The exchange step of a replay and its count in one plant step: 1 ms, or 0.5 ms for a plant
    step that is not a whole count of 1 ms (12.5 ms)."""
    for exchange_s in EXCHANGES_S:
        parts = round(dt_s / exchange_s)
        if parts >= 1 and abs(parts * exchange_s - dt_s) <= 1e-9:
            return exchange_s, parts
    raise Stop(REFUSED, f"{option}: dt_s={dt_s!r} is not a whole count of 0.5 ms")


def load_hold(run: Run, flight: Flight) -> dict[str, Any]:
    """The replays of the drive alone (module docstring). The load at the end of the last step is
    in no record, so the replays leave out the last step."""
    records, dt_s = flight.records, flight.dt_s
    exchange_s, parts = exchange_of(dt_s, "--load-hold")
    names = tuple(_driven(records[0]))
    things = {name: run.simulator.craft.thing(name) for name in names}
    references = [references_of(things, record.command) for record in records]
    loads = [{name: record.drive[f"load.{name}"] for name in names} for record in records]
    count = len(records) - 2

    def replay(exchanges: int, linear: bool) -> Array:
        """The angles (deg) at the end of each step; rows: steps, columns: things."""
        assert run.drive is not None   # `main` refuses a run with no drive
        drive: Drive = run.drive()
        try:
            drive.start(references[0], loads[0])
            angles = []
            for k in range(1, count + 1):
                done: Mapping[str, float] = {}
                for j in range(exchanges):
                    part = (j + 0.5) / exchanges if linear else 0.0
                    given = {n: loads[k][n] + part * (loads[k + 1][n] - loads[k][n])
                             for n in names}
                    done = drive.step(references[k], given, dt_s / exchanges).angles
                angles.append([done[name] for name in names])
        finally:
            drive.close()
        return np.degrees(angles)

    base = replay(1, linear=False)
    flown = np.degrees([[record.actuators[f"{name}{ANGLE}"] for name in names]
                        for record in records[1:count + 1]])
    runs = {"held_loads": replay(parts, linear=False), "linear_loads": replay(parts, linear=True)}
    whole = count // flight.period * flight.period

    def difference(other: Array, column: int) -> dict[str, Any]:
        off = other[:, column] - base[:, column]
        means = off[:whole].reshape(-1, flight.period).mean(axis=1)
        at, mean_at = int(np.argmax(np.abs(off))), int(np.argmax(np.abs(means)))
        return {"largest_difference_deg": float(abs(off[at])), "step": at + 1,
                "largest_difference_of_the_period_mean_deg": float(abs(means[mean_at])),
                "period_of_the_mean_to_step": (mean_at + 1) * flight.period}

    return {
        "what": HOLD_WHAT, "steps": count, "exchange_s": exchange_s,
        "replay_is_the_flight": bool(np.array_equal(base, flown)),
        "things": {name: {key: difference(angles, column) for key, angles in runs.items()}
                   for column, name in enumerate(names)},
    }


def longest_run(held: NDArray[np.bool_]) -> int:
    """The largest count of successive true values."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], held.astype(int), [0]))))
    return int(max(edges[1::2] - edges[::2], default=0))


def cylinders(run: Run, flight: Flight) -> dict[str, Any]:
    """The cylinders in a replay of the drive alone at 1 ms or 0.5 ms (`CYLINDERS_WHAT`)."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from scripts.poc_actuator_bench import Bench, ripple_events, rod_force_n

    records = flight.records
    exchange_s, parts = exchange_of(flight.dt_s, "--cylinders")
    names = _driven(records[0])
    links = {link.thing: link for link in Bench(Path()).links}
    ports = {n: tuple(f"{links[n].prefix}_{port}" for port in ("pA", "pB"))
             for n in names if n in links}
    if len(ports) < len(names) or any(p not in records[0].drive for two in ports.values()
                                      for p in two):
        raise Stop(REFUSED, "--cylinders: the drive has not the port pressures of the POC FMU")
    things = {name: run.simulator.craft.thing(name) for name in names}
    angles: dict[str, list[float]] = {n: [] for n in names}
    pressures: dict[str, list[tuple[float, float]]] = {n: [] for n in names}
    assert run.drive is not None   # `main` refuses a run with no drive
    drive: Drive = run.drive()
    try:
        for k, record in enumerate(records):
            references = references_of(things, record.command)
            loads = {n: record.drive[f"load.{n}"] for n in names}
            if k == 0:
                drive.start(references, loads)
                continue
            for _ in range(parts):
                done = drive.step(references, loads, exchange_s)
                for n in names:
                    angles[n].append(done.angles[n])
                    pressures[n].append((done.signals[ports[n][0]], done.signals[ports[n][1]]))
    finally:
        drive.close()

    rows: dict[str, Any] = {}
    second = round(1.0 / exchange_s)
    for n in names:
        kind, angle = n.split("_")[0], np.array(angles[n])
        p_a, p_b = np.array(pressures[n]).T
        force = rod_force_n(kind, p_a, p_b)
        load = np.repeat([record.drive[f"load.{n}"] for record in records[1:]], parts)
        rest = np.array([links[n].force_n(a, m) for a, m in zip(angle, load, strict=True)])
        off = np.convolve(force - rest, np.full(second, 1.0 / second), mode="valid")
        worst = int(np.argmax(np.abs(off)))
        flown = np.array([record.actuators[f"{n}{ANGLE}"] for record in records[1:]])
        low, high = NEAR_END_DEG.get(kind, (-math.inf, math.inf))
        degrees = np.degrees(angle)
        rows[n] = {
            key: {"lowest_bar": float(p.min()) * BAR,
                  "time_s": (int(np.argmin(p)) + 1) * exchange_s,
                  "longest_below_s": longest_run(p * BAR < BELOW_BAR) * exchange_s}
            for key, p in (("pa", p_a), ("pb", p_b))}
        rows[n] |= {
            "largest_off_balance_n": float(off[worst]),
            "off_balance_from_s": worst * exchange_s,
            "last_off_balance_n": float(off[-1]),
            "angle_range_deg": [float(degrees.min()), float(degrees.max())],
            "near_end_s": [float(np.count_nonzero(degrees < low)) * exchange_s,
                           float(np.count_nonzero(degrees > high)) * exchange_s],
            "ripple": ripple_events(force, exchange_s),
            "largest_difference_to_flight_deg": float(
                np.degrees(np.abs(angle[parts - 1::parts] - flown)).max()),
            "largest_pressure_difference_to_flight_bar": [
                float(np.abs(p[parts - 1::parts] - [r.drive[port] for r in records[1:]]).max())
                * BAR for p, port in ((p_a, ports[n][0]), (p_b, ports[n][1]))],
        }
    return {"what": CYLINDERS_WHAT, "exchange_s": exchange_s, "below_bar": BELOW_BAR,
            "near_end_deg": {kind: list(ends) for kind, ends in NEAR_END_DEG.items()},
            "things": rows}


def _driven(record: StepRecord) -> list[str]:
    """The names of the things that the drive moves."""
    return [name.removeprefix("load.") for name in record.drive if name.startswith("load.")]


# The output.


def text_of(table: Mapping[str, Any]) -> str:
    """The table as text."""
    def at(row: Mapping[str, Any]) -> str:
        return "in all steps" if row["step"] is None else f"at {row['time_s']:.3f} s"

    lines = [(f"flight: {table['flight']['vessel']} {table['flight']['label']}, "
             f"{table['flight']['steps']} steps, each true state bit equal to the file"),
             (f"period of the controller: {table['flight']['period_s']:g} s. "
             "\"Largest rate reached\" is not a limit and not a capability.")]
    has_loads = table["drive"]
    lines += ["", "| thing | angle, deg | over | largest rate reached, deg/s | at, s | "
              "before settle | "
              "command steps, deg | difference at start, deg |"
              + (" load, N m | lowest junction pressure, bar |" if has_loads else ""),
              "|---|---|---|---|---|---|---|---|" + ("---|---|" if has_loads else "")]
    for name, row in table["things"].items():
        low, high = row["angle_range_deg"]
        for key, words in (("one_step", "one step"), ("one_period", "one period")):
            for sign in ("plus", "minus"):
                got = row["largest_rate_reached"][key][sign]
                start = f"| {name} | {low:.3f} to {high:.3f} | {words} | "
                if got is None:
                    lines.append(start + f"none ({sign}) |" + " - |" * (6 if has_loads else 4))
                    continue
                steps = ", ".join(f"{c['change_deg']:+.3f}" for c in got["command_steps"])
                line = (start + f"{got['rate_deg_s']:+.3f} | {got['time_s']:.3f} | "
                        f"{'yes' if got['before_settle'] else 'no'} | {steps} | "
                        f"{got['difference_at_the_start_deg']:+.3f} |")
                if has_loads:
                    load = (f"{got['load_nm']:.0f} {got['load_direction']}" if "load_nm" in got
                            else "absent")
                    pressure = got.get("lowest_junction_pressure_bar")
                    line += (f" {load} | "
                             + ("absent" if pressure is None else f"{pressure:.1f}") + " |")
                lines.append(line)
    part = table["settled_part"]
    if part["steps"] is None:
        lines += ["", f"settled part: none: {part['reason']}"]
    else:
        lines += ["", f"settled part: {part['from_s']:g} s to {part['to_s']:g} s", "",
                  ("| thing | ripple peak to peak, deg | ripple rms, deg | "
                  "largest rate one step, deg/s | largest rate one period, deg/s | "
                  "command change rms, deg | largest command change, deg |"),
                  "|---|---|---|---|---|---|---|"]
        for name, row in table["things"].items():
            s = row["settled_part"]
            lines.append(f"| {name} | {s['ripple_peak_to_peak_deg']:.4f} | "
                         f"{s['ripple_rms_deg']:.4f} | {s['largest_rate_one_step_deg_s']:.3f} | "
                         f"{s['largest_rate_one_period_deg_s']:.3f} | "
                         f"{s['command_change_rms_deg']:.4f} | "
                         f"{s['largest_command_change_deg']:.4f} |")
    lines += ["", "| thing | largest difference to its reference, deg | at, s |"
              + (" load range, N m |" if has_loads else ""),
              "|---|---|---|" + ("---|" if has_loads else "")]
    for name, row in table["things"].items():
        worst = row["largest_difference_to_reference"]
        line = f"| {name} | {worst['difference_deg']:+.4f} | {worst['time_s']:.3f} |"
        if has_loads:
            load = row.get("load_range_nm")
            line += " absent |" if load is None else f" {load[0]:.0f} to {load[1]:.0f} |"
        lines.append(line)
    if "absent" in table:
        lines += ["", f"absent: {table['absent']}"]
    if "supply" in table:
        supply = table["supply"]
        lines += [""]
        lines += [f"lowest {name}: {v['bar']:.1f} bar {at(v)}"
                  for name, v in supply["lowest_pressure"].items()]
        lines += [f"largest {name}: {v['l_min']:.2f} l/min {at(v)}"
                  for name, v in supply["largest_flow"].items()]
        for name, v in (supply["settled_part"] or {}).items():
            lines.append(f"settled part, {name}: " + (
                f"lowest {v['lowest_bar']:.1f} bar, mean {v['mean_bar']:.1f} bar"
                if name in PRESSURES else
                f"largest {v['largest_l_min']:.2f} l/min, mean {v['mean_l_min']:.2f} l/min"))
    if "load_hold" in table:
        hold = table["load_hold"]
        lines += ["", (f"load hold over {hold['steps']} steps; the replay with the loads of the "
                  f"plant has the bits of the flight: {hold['replay_is_the_flight']}"), "",
                  ("| thing | linear loads: largest difference, deg | of the period mean, "
                  "deg | held loads: largest difference, deg | of the period mean, deg |"),
                  "|---|---|---|---|---|"]
        for name, row in hold["things"].items():
            cells = [f"{row[run][key]:.5f}" for run in ("linear_loads", "held_loads")
                     for key in ("largest_difference_deg",
                                 "largest_difference_of_the_period_mean_deg")]
            lines.append(f"| {name} | {' | '.join(cells)} |")
    if "cylinders" in table:
        part = table["cylinders"]
        title = (f"cylinders at {1e3 * part['exchange_s']:g} ms, longest time below "
                 f"{part['below_bar']:g} bar")
        lines += ["", title, "",
                  ("| thing | pA lowest, bar (below, s) | pB lowest, bar (below, s) | "
                   "off balance, N: largest at s, last | angle, deg | beyond low, high end, s | "
                   "cycle, N, Hz, s | jolts, N | last ripple, N | "
                   "difference to the flight, deg; pA, pB, bar |"),
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for name, row in part["things"].items():
            r = row["ripple"]
            port = [f"{row[p]['lowest_bar']:.1f} at {row[p]['time_s']:.3f} s "
                    f"({row[p]['longest_below_s']:.3f})" for p in ("pa", "pb")]
            cycle = "none" if r["cycle_hz"] is None else (
                f"{r['cycle_n']:.0f}, {r['cycle_hz']:.0f}, {r['cycle_time_s']:g}")
            lines.append(
                f"| {name} | {port[0]} | {port[1]} | {row['largest_off_balance_n']:.0f} at "
                f"{row['off_balance_from_s']:.2f}, {row['last_off_balance_n']:.1f} | "
                f"{row['angle_range_deg'][0]:.3f} to {row['angle_range_deg'][1]:.3f} | "
                f"{row['near_end_s'][0]:.3f}, {row['near_end_s'][1]:.3f} | {cycle} | "
                f"{r['jolts']}, {r['jolt_n']:.0f} | {r['last_ripple_n']:.2f} | "
                f"{row['largest_difference_to_flight_deg']:.5f}; "
                + ", ".join(f"{v:.3f}" for v in row["largest_pressure_difference_to_flight_bar"])
                + " |")
    return "\n".join(lines)


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True,
                          text=True).stdout.strip()


def table_of(run: Run, gate: Mapping[str, Any], flight: Flight, hold: bool,
             cylinder: bool = False) -> dict[str, Any]:
    """The table of a flight (module docstring), with no facts of the files."""
    settled = settled_part(gate, flight)
    table: dict[str, Any] = {
        "schema": SCHEMA, "definition": DEFINITION,
        "flight": {key: gate.get(key) for key in ("vessel", "strategy", "label", "run", "holds",
                                                  "dt_s", "period_s", "settle_s", "setpoint",
                                                  "sets")}
        | {"steps": len(flight.records) - 1, "bit_equal": True},
        "drive": run.drive is not None,
        "settled_part": settled,
        "things": thing_rows(run, flight, settled["steps"], gate["settle_s"]),
    }
    if run.drive is None:
        table["absent"] = ("the run has no drive: no loads and no supply were in the flight; "
                           "they are not zero")
    else:
        supply = supply_of(flight, settled["steps"])
        if supply is None:
            table["absent"] = "the drive has not the supply signals of the POC FMU"
        else:
            table["supply"] = supply
    if hold:
        table["load_hold"] = load_hold(run, flight)
    if cylinder:
        table["cylinders"] = cylinders(run, flight)
    return table


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="The record of a flight with the POC hydraulics (POC hydraulics design 6).")
    parser.add_argument("gate", type=Path, help="a result of vessel_loop_gate.py first-loop")
    parser.add_argument("--run", type=Path, required=True, help="the run file of that flight")
    parser.add_argument("--out", type=Path, required=True, help="the folder of table.json")
    parser.add_argument("--load-hold", action="store_true",
                        help="replay the drive alone with linear loads at 1 ms or 0.5 ms")
    parser.add_argument("--cylinders", action="store_true",
                        help="replay the drive alone at 1 ms or 0.5 ms for the pressures and "
                             "the rod forces")
    args = parser.parse_args(argv)
    start = time.monotonic()
    try:
        data = args.gate.read_bytes()
        gate = json.loads(data)
        checked_gate(gate, args.run)
        run = load_run(args.run.resolve())
        for given, name in ((args.load_hold, "--load-hold"), (args.cylinders, "--cylinders")):
            if given and run.drive is None:
                raise Stop(REFUSED, f"{name}: the run has no drive")
        loaded = time.monotonic()
        flight = flown_again(run, gate)
        flown = time.monotonic()
        table = table_of(run, gate, flight, args.load_hold, args.cylinders)
    except Stop as stop:
        print(f"poc_hydraulics_record: {stop}", file=sys.stderr)
        return stop.code
    table["made_by"] = {
        "gate_file": str(args.gate.resolve()), "gate_sha256": hashlib.sha256(data).hexdigest(),
        "warp": version("warp-lang"),
        "commit": _git("rev-parse", "HEAD"),
        "changed_files": _git("status", "--porcelain", "--", "src", "vessels",
                              "scripts").splitlines(),
        "load_run_s": loaded - start, "flight_s": flown - loaded,
        "table_s": time.monotonic() - flown,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / "table.json"
    out.write_text(json.dumps(table, indent=1, allow_nan=False) + "\n")
    print(text_of(table))
    print(f"\npoc_hydraulics_record: wrote {out} ({time.monotonic() - start:.1f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
