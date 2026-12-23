"""Bench of the POC actuators: the FMU alone, with no boat.

    python scripts/poc_actuator_bench.py --fmu <file.fmu> --out <file.json> [--case NAME]...

Run it in the environment `ros`. It uses no GPU, and at most 6 processes (in `hold`). Any
FMU with the inputs and outputs of `vessels/poc/hydraulics/poc_fmu.fmu` works, so the same bench
measures the loop before and after a change of the loop.

Cases (the exchange step is 1 ms, the internal step is 50 us, the settling is 2 s):

- `steps`: one port surface steps by 0.1, 0.5 and 2 deg, up and down, with the load at 0, at the
  trim load, and at the margin load (each sign, with the two starts below). Gives t63, t90, the
  overshoot and the offset from the reference at the end of the settling.
- `ramp`: one port surface follows a ramp for 1 s. Gives the following error after 0.5 s.
- `all_six`: the six surfaces go to a large angle and come back. Gives the 10 to 90 % rate and
  the 20 to 60 % rate for each surface and direction, the part of the commanded move that was
  reached, and the lowest junction pressure.
- `alone`: each port surface makes the move of `all_six` with its loads, the others hold.
- `load`: the references are constant and the load steps from 0 to the trim load. Gives the
  largest error and the error after 1 s.
- `hold`: constant loads and references for 10 s. One kind at a time, both sides together, is at
  each angle of `HOLD_ANGLES_DEG` with each load of `hold_loads`; the other surfaces are at the
  trim. At 1 s the two references move by 0.1 deg for 50 ms. The last 5 s are judged. Gives the
  peak to peak of the angle, and of the rod force `pA A1 - pB A2` above 20 Hz (the ripple: a
  cycle) and below it (the drift), and if the ripple grows. Each point has the two starts below.
- `long_hold`: as `hold`, for 80 s, with the margin loads only, and with one more angle near each
  end of the travel. The ripple is judged from 5 s to the end, in windows of 0.5 s. A ripple above
  20 N for more than 2 s, or at the end of the run, is a cycle. A shorter one is a jolt: a chamber
  that was empty and fills.
- `flip`: all six references change by plus and minus 0.5 deg each 50 ms for 3 s. Gives the rms
  of the angle over the rms of the reference, and the lowest junction pressure.

Two starts: `loaded` has the load from the time 0, when the two chambers have the same pressure. A
large load then moves the rod so fast that one chamber becomes empty, and the FMU keeps it empty
for tens of seconds (the cavitation check of the Hopsan blocks). `unloaded` starts with no load and
puts it on in 0.5 s. `off_balance_n` shows the difference: it is the force at the valve ports less
the load, about 0 at rest with two full chambers.

The JSON has the units in the names of the keys: deg, deg/s, ms, bar, N, N m, Hz. Each row names
its case, surface, sign and load. A value that was never reached is null.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

EXCHANGE_S = 1e-3
INTERNAL_STEP_S = 5e-5   # the value of vessels/poc/plant_hydraulic.py
SETTLE_S = 2.0           # the value of vessels/poc/plant_hydraulic.py

# Trim angles (rad) and trim loads (N m) of vessels/poc/plant_hydraulic.py. They are the
# `Plant(load_run(...)).record` values, as in `step_times.py` of the first measurement.
# Source: main at commit 15aa4da2.
THINGS = ("flap_port", "flap_stbd", "rake_port", "rake_stbd", "yaw_port", "yaw_stbd")
PORT = ("flap_port", "rake_port", "yaw_port")
TRIM_RAD: dict[str, float] = {
    "flap_port": 0.021219734518331267, "flap_stbd": 0.021219734518331267,
    "rake_port": 0.007577004658023195, "rake_stbd": 0.007577004658023195,
    "yaw_port": 0.0, "yaw_stbd": 0.0,
}
TRIM_LOAD_NM: dict[str, float] = {
    "flap_port": -6239.338722414897, "flap_stbd": -6239.267547827021,
    "rake_port": -4310.032981884258, "rake_stbd": -4309.825678578393,
    "yaw_port": -89.52642811876603, "yaw_stbd": 89.52278455841133,
}

# The numbers below are the choices of the task brief (the margin loads and the sizes are not
# measured values).
# "zero" load of `steps`, `load` and `hold`: 0 N m on the six surfaces, not on one only.
MARGIN_LOAD_NM = {"flap": 9000.0, "rake": 25000.0, "yaw": 6000.0}
STEP_SIZES_DEG = (0.1, 0.5, 2.0)
RAMP_RATE_DEG_S = {"flap": 5.0, "rake": 2.5, "yaw": 5.0}
RAMP_S = 1.0
RAMP_SKIP_S = 0.5
ALL_SIX_TARGET_DEG = {"flap": 10.0, "rake": 5.0, "yaw": 20.0}
# The largest loads of the flights. The yaw load of the starboard side has the opposite sign, as
# at the trim (a choice); its move has the same sign as that of the port side (a choice).
ALL_SIX_LOAD_NM = {"flap": -6986.0, "rake": -6941.0, "yaw": 633.0}
ALL_SIX_LEG_S = 3.0   # a choice: a surface that needs more time gives a reached part below 1
STEP_S = 1.0
LOAD_S = 2.0
LOAD_LATE_S = 1.0
HOLD_S = 10.0
HOLD_JUDGED_S = 5.0   # the last part; a slow decay of the start is not in it
# The angles of `hold`, with the trim angle of each kind: choices over the travel.
HOLD_ANGLES_DEG = {"flap": (-7.0, -5.0, -2.0, 3.0, 6.0, 10.0), "rake": (-3.0, 3.0, 6.0, 9.0),
                   "yaw": (-30.0, -15.0, 15.0, 30.0)}
# The largest loads of the flights, `ALL_SIX_LOAD_NM`, rounded up. The flap has 8 kN m too: a cycle
# can be larger there than at the margin load.
HOLD_LOADS_NM = {"flap": (7000.0, 8000.0, 9000.0), "rake": (7000.0, 25000.0),
                 "yaw": (650.0, 6000.0)}
# A small disturbance (a choice): it shows a cycle that grows too slowly from nothing.
STARTS = ("loaded", "unloaded")
LOAD_ON_S = 0.5   # of the start `unloaded`: a choice
HOLD_KICK_DEG, HOLD_KICK_AT_S, HOLD_KICK_S = 0.1, 1.0, 0.05
RIPPLE_FROM_HZ = 20.0
FORCE_PAD_S = 0.2   # half of the length of the filter that parts ripple and drift
GROWTH, GROWTH_FROM_N = 1.5, 20.0   # a ripple that grows more than this in 2.5 s is a cycle
LONG_HOLD_S = 80.0   # a choice: the review found a yaw cycle that starts after 44 s
LONG_FROM_S = 5.0
LONG_MORE_DEG = {"flap": (-8.5, 14.0), "rake": (-3.7, 9.7), "yaw": (-34.0, 34.0)}
WINDOW_S = 0.5
JOLT_S = 2.0   # a choice: the longest time of a jolt
PROCESSES = 6
FLIP_AMPLITUDE_DEG = 0.5
FLIP_PERIOD_S = 0.05
FLIP_S = 3.0
BAR_PER_PA = 1e-5
# Bore and rod diameter in m of the actuator sheets (vessels/poc/hydraulics/models/).
BORE_ROD_M = {"flap": (74e-3, 25.4e-3), "rake": (44e-3, 19e-3), "yaw": (44e-3, 19e-3)}

CASES = ("steps", "ramp", "all_six", "alone", "load", "hold", "long_hold",
         "flip")


Samples = Sequence[float] | np.ndarray


def time_to(part: Samples, level: float, dt_s: float) -> float:
    """The time in s to the first sample at or above `level`, linear between samples. The sample
    0 is at the time 0. NaN if no sample reaches the level."""
    for k, value in enumerate(part):
        if value >= level:
            if k == 0:
                return 0.0
            before = part[k - 1]
            return (k - 1 + (level - before) / (value - before)) * dt_s
    return math.nan


def rate_between(part: Samples, size: float, dt_s: float, low: float, high: float
                 ) -> float:
    """The rate of a move of `size` between the parts `low` and `high` of it, in the unit of
    `size` per s. `part` is the move from 0 to 1. NaN if the move starts above `low`."""
    if part[0] > low:
        return math.nan
    return (high - low) * size / (time_to(part, high, dt_s) - time_to(part, low, dt_s))


def rate_10_90(part: Samples, size: float, dt_s: float) -> float:
    """The rate between 10 % and 90 % of a move of `size`, in the unit of `size` per s."""
    return rate_between(part, size, dt_s, 0.1, 0.9)


def following_error(reference: Samples, angle: Samples, dt_s: float,
                    skip_s: float) -> float:
    """The mean of reference minus angle over the samples from `skip_s` on."""
    first = round(skip_s / dt_s)
    return float(np.mean(np.asarray(reference[first:]) - np.asarray(angle[first:])))


def peak_to_peak(angle: Samples) -> float:
    """The largest value minus the smallest."""
    return float(np.ptp(np.asarray(angle)))


def rms(values: Samples) -> float:
    """The root mean square."""
    return float(np.sqrt(np.mean(np.square(np.asarray(values)))))


def main_frequency_hz(values: Samples, dt_s: float) -> float:
    """The frequency of the largest peak of the spectrum without the mean (Hann window). NaN for a
    constant. A frequency above `0.5 / dt_s` shows at a lower, wrong value."""
    signal = np.asarray(values) - np.mean(values)
    if not np.any(signal):
        return math.nan
    spectrum = np.abs(np.fft.rfft(signal * np.hanning(len(signal))))
    return float(np.fft.rfftfreq(len(signal), dt_s)[1 + np.argmax(spectrum[1:])])


def rod_force_n(kind: str, p_a: Any, p_b: Any) -> Any:
    """The force of the oil on the rod in N, `pA A1 - pB A2`, positive when it extends the rod.
    At rest it is equal to the load that retracts the rod."""
    bore, rod = BORE_ROD_M[kind]
    return math.pi / 4 * (p_a * bore**2 - p_b * (bore**2 - rod**2))


def ripple_and_drift(force_n: Samples, dt_s: float) -> tuple[np.ndarray, np.ndarray]:
    """The parts of a force above and below 20 Hz, without the first and the last `FORCE_PAD_S` of
    the samples."""
    force, pad = np.asarray(force_n, dtype=float), round(FORCE_PAD_S / dt_s)
    # A low-pass of 20 Hz: a sinc with a Hamming window, with no phase shift.
    k = np.arange(-pad, pad + 1)
    weights = np.sinc(2.0 * RIPPLE_FROM_HZ * dt_s * k) * np.hamming(2 * pad + 1)
    drift = np.convolve(force, weights / weights.sum(), mode="valid")
    return force[pad:-pad] - drift, drift


def ripple_events(force_n: Samples, dt_s: float) -> dict[str, float | int | None]:
    """The cycles and the jolts in the ripple of a long force (`long_hold` in the module text). The
    times are from the first sample after the pad. `cycle_n` and `jolt_n` are the largest peak to
    peak of a window, 0 with no event. `last_ripple_n` is that of the last window."""
    ripple, _ = ripple_and_drift(force_n, dt_s)
    size = round(WINDOW_S / dt_s)
    count = len(ripple) // size
    sizes = np.array([peak_to_peak(ripple[k * size:(k + 1) * size]) for k in range(count)])
    edges = np.flatnonzero(np.diff(np.concatenate(([0], sizes > GROWTH_FROM_N, [0]))))
    events = [(int(a), int(b)) for a, b in edges.reshape(-1, 2)]
    cycles = [(a, b) for a, b in events if (b - a) * WINDOW_S > JOLT_S or b == count]
    jolts = [event for event in events if event not in cycles]

    def largest(some: list[tuple[int, int]]) -> float:
        return max((float(sizes[a:b].max()) for a, b in some), default=0.0)
    worst = max(cycles, key=lambda e: sizes[e[0]:e[1]].max(), default=None)
    return {
        "cycle_n": largest(cycles),
        "cycle_hz": None if worst is None else main_frequency_hz(
            ripple[worst[0] * size:worst[1] * size], dt_s),
        "cycle_from_s": cycles[0][0] * WINDOW_S if cycles else None,
        "cycle_time_s": sum(b - a for a, b in cycles) * WINDOW_S,
        "jolt_n": largest(jolts), "jolts": len(jolts),
        "jolt_at_s": jolts[0][0] * WINDOW_S if jolts else None,
        "last_ripple_n": float(sizes[-1]),
    }


def force_ripple(force_n: Samples, dt_s: float) -> dict[str, float | bool | int]:
    """The ripple above 20 Hz and the drift below it of a force, without the first and the last
    `FORCE_PAD_S` of the samples. The ripple grows if its peak to peak in the second half is more
    than 1.5 times that in the first half and more than 20 N; a slower growth is for
    `ripple_events`. `force_drift_turns` is the number of times that the drift crosses the line
    from its first to its last value."""
    ripple, drift = ripple_and_drift(force_n, dt_s)
    first, second = (peak_to_peak(half) for half in np.array_split(ripple, 2))
    side = np.sign(drift - np.linspace(drift[0], drift[-1], len(drift)))[1:-1]
    return {
        "force_ripple_n": peak_to_peak(ripple),
        "force_ripple_hz": main_frequency_hz(ripple, dt_s),
        "force_ripple_grows": second > max(GROWTH * first, GROWTH_FROM_N),
        "force_drift_n": peak_to_peak(drift),
        "force_drift_turns": int(np.count_nonzero(np.diff(side))),
    }


def json_text(result: Any) -> str:
    """`result` as JSON, with null for each value that is not finite."""
    def clean(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items()}
        if isinstance(value, list):
            return [clean(v) for v in value]
        return None if isinstance(value, float) and not math.isfinite(value) else value
    return json.dumps(clean(result), indent=1, allow_nan=False)


# ---------------------------------------------------------------- the FMU

Plan = Callable[[int], tuple[Mapping[str, float], Mapping[str, float]]]


@dataclass(frozen=True)
class Trace:
    """What one run gives. `before_deg` are the angles at the end of the settling, and
    `angle_deg[name][j]` is the angle after j+1 steps. All in deg, junction pressure in bar.
    `force_n` is the force of the oil on each rod at the same samples."""

    before_deg: dict[str, float]
    angle_deg: dict[str, np.ndarray]
    force_n: dict[str, np.ndarray]
    lowest_junction_bar: float


class Bench:
    """The runs of the FMU `fmu`."""

    def __init__(self, fmu: Path) -> None:
        from hydrosandbox.plant.fmu_drive import RodLink

        self.fmu = fmu
        # The rods of `vessels/poc/plant_hydraulic.py`. That file makes a trim, which needs a GPU.
        self.links = tuple(
            RodLink(f"{kind}_{side}", f"{kind}_{letter}", lever_m, math.radians(end_deg), retract)
            for kind, lever_m, end_deg, retract in (
                ("flap", 0.14, 15.0, True), ("rake", 0.98, 4.0, False), ("yaw", 0.25, 35.0, False))
            for side, letter in (("port", "P"), ("stbd", "S")))

    def run(self, start_loads: Mapping[str, float], plan: Plan, steps: int,
            start_rad: Mapping[str, float] = TRIM_RAD, start: str = "loaded") -> Trace:
        """`steps` samples of `plan`. With the start `unloaded` the start loads come on in
        `LOAD_ON_S` after the settling, then the rod rests as long as the settling; the samples
        come after that."""
        from hydrosandbox.plant.fmu_drive import FmuDrive

        drive = FmuDrive(self.fmu, self.links, internal_step_s=INTERNAL_STEP_S,
                         settle_s=SETTLE_S)
        try:
            if start == "loaded":
                first = drive.start(start_rad, start_loads)
            else:
                first = drive.start(start_rad, dict.fromkeys(THINGS, 0.0))
                for k in range(round((LOAD_ON_S + SETTLE_S) / EXCHANGE_S)):
                    on = min(1.0, (k + 1) * EXCHANGE_S / LOAD_ON_S)
                    first = drive.step(start_rad, {n: on * v for n, v in start_loads.items()},
                                       EXCHANGE_S)
            before = {n: math.degrees(first.angles[n]) for n in THINGS}
            angles: dict[str, list[float]] = {n: [] for n in THINGS}
            forces: dict[str, list[float]] = {n: [] for n in THINGS}
            prefix = {link.thing: link.prefix for link in self.links}
            lowest = first.signals["p_junction"]
            for k in range(steps):
                refs, loads = plan(k)
                step = drive.step(refs, loads, EXCHANGE_S)
                for n in THINGS:
                    angles[n].append(math.degrees(step.angles[n]))
                    forces[n].append(rod_force_n(_kind(n), step.signals[f"{prefix[n]}_pA"],
                                                 step.signals[f"{prefix[n]}_pB"]))
                lowest = min(lowest, step.signals["p_junction"])
        finally:
            drive.close()
        return Trace(before, {n: np.array(a) for n, a in angles.items()},
                     {n: np.array(f) for n, f in forces.items()}, lowest * BAR_PER_PA)


def _kind(thing: str) -> str:
    return thing.split("_")[0]


def _trim_deg(thing: str) -> float:
    return math.degrees(TRIM_RAD[thing])


def _part(trace: Trace, thing: str, start_deg: float, target_deg: float, first: int = 0,
          last: int | None = None) -> np.ndarray:
    """The move of `thing` from `start_deg` to `target_deg`, as a part from 0 to 1. The sample 0
    is the angle before the sample `first` of the trace; the next samples are those from `first`."""
    before = trace.angle_deg[thing][first - 1] if first else trace.before_deg[thing]
    samples = np.concatenate(([before], trace.angle_deg[thing][first:last]))
    return (samples - start_deg) / (target_deg - start_deg)


def _rad(deg: float) -> float:
    return math.radians(deg)


# ---------------------------------------------------------------- the cases


def case_steps(bench: Bench) -> list[dict]:
    rows = []
    for thing in PORT:
        kind = _kind(thing)
        loads = {
            "zero": {n: 0.0 for n in THINGS},
            "trim": dict(TRIM_LOAD_NM),
            "margin_plus": {**TRIM_LOAD_NM, thing: MARGIN_LOAD_NM[kind]},
            "margin_minus": {**TRIM_LOAD_NM, thing: -MARGIN_LOAD_NM[kind]},
        }
        points = [(name, load, start) for name, load in loads.items()
                  for start in (STARTS if name.startswith("margin") else STARTS[:1])]
        for load_name, load, start in points:
            for size in STEP_SIZES_DEG:
                for sign in (1, -1):
                    target = TRIM_RAD[thing] + sign * _rad(size)
                    refs = {**TRIM_RAD, thing: target}
                    trace = bench.run(load, lambda k, refs=refs, load=load: (refs, load),
                                      round(STEP_S / EXCHANGE_S), start=start)
                    a0 = trace.before_deg[thing]
                    part = _part(trace, thing, a0, math.degrees(target))
                    rows.append({
                        "case": "steps", "surface": thing, "sign": sign, "step_deg": size,
                        "load_case": load_name, "load_nm": load[thing], "start": start,
                        "start_offset_deg": a0 - _trim_deg(thing),
                        "t63_ms": 1e3 * time_to(part, 1 - math.exp(-1), EXCHANGE_S),
                        "t90_ms": 1e3 * time_to(part, 0.9, EXCHANGE_S),
                        "part_at_50ms": float(part[round(0.05 / EXCHANGE_S)]),
                        "overshoot": float(part.max() - 1.0),
                        "lowest_junction_bar": trace.lowest_junction_bar,
                    })
    return rows


def case_ramp(bench: Bench) -> list[dict]:
    rows = []
    steps = round(RAMP_S / EXCHANGE_S)
    for thing in PORT:
        rate = RAMP_RATE_DEG_S[_kind(thing)]
        for sign in (1, -1):
            def plan(k: int, thing: str = thing, rate: float = rate, sign: int = sign):
                ref = TRIM_RAD[thing] + sign * _rad(rate * (k + 1) * EXCHANGE_S)
                return {**TRIM_RAD, thing: ref}, TRIM_LOAD_NM
            trace = bench.run(TRIM_LOAD_NM, plan, steps)
            ref_deg = [sign * rate * (k + 1) * EXCHANGE_S for k in range(steps)]
            moved = sign * (trace.angle_deg[thing] - _trim_deg(thing))
            rows.append({
                "case": "ramp", "surface": thing, "sign": sign, "rate_deg_s": rate,
                "load_nm": TRIM_LOAD_NM[thing],
                # In the direction of the move: positive when the angle is late.
                "following_error_deg": following_error([sign * r for r in ref_deg], moved,
                                                       EXCHANGE_S, RAMP_SKIP_S),
                "lowest_junction_bar": trace.lowest_junction_bar,
            })
    return rows


def _out_and_back(bench: Bench, case: str, movers: Sequence[str]) -> list[dict]:
    """The surfaces `movers` go to the large angle and come back, the others hold."""
    leg = round(ALL_SIX_LEG_S / EXCHANGE_S)
    target = {n: TRIM_RAD[n] + (_rad(ALL_SIX_TARGET_DEG[_kind(n)]) if n in movers else 0.0)
              for n in THINGS}
    loads = {n: ALL_SIX_LOAD_NM[_kind(n)] * (-1.0 if n == "yaw_stbd" else 1.0) for n in THINGS}
    # The references move at the sample 0 of each leg; the second leg brings them back.
    trace = bench.run(loads, lambda k: (target if k < leg else TRIM_RAD, loads), 2 * leg)
    rows = []
    for thing in movers:
        top, end = math.degrees(target[thing]), _trim_deg(thing)
        for direction, a0, a1, first, last in (("out", trace.before_deg[thing], top, 0, leg),
                                               ("back", top, end, leg, 2 * leg)):
            part = _part(trace, thing, a0, a1, first, last)
            size = abs(a1 - a0)
            rows.append({
                "case": case, "surface": thing, "direction": direction,
                "sign": 1 if a1 > a0 else -1, "load_nm": loads[thing], "size_deg": size,
                "start_part": float(part[0]), "reached_part": float(part[-1]),
                "rate_10_90_deg_s": rate_10_90(part, size, EXCHANGE_S),
                "rate_20_60_deg_s": rate_between(part, size, EXCHANGE_S, 0.2, 0.6),
                "lowest_junction_bar": trace.lowest_junction_bar,
            })
    return rows


def case_all_six(bench: Bench) -> list[dict]:
    return _out_and_back(bench, "all_six", THINGS)


def case_alone(bench: Bench) -> list[dict]:
    return [row for thing in PORT for row in _out_and_back(bench, "alone", (thing,))]


def case_load(bench: Bench) -> list[dict]:
    trace = bench.run({n: 0.0 for n in THINGS}, lambda k: (TRIM_RAD, TRIM_LOAD_NM),
                      round(LOAD_S / EXCHANGE_S))
    late = round(LOAD_LATE_S / EXCHANGE_S) - 1
    rows = []
    for thing in THINGS:
        error = trace.angle_deg[thing] - _trim_deg(thing)
        rows.append({
            "case": "load", "surface": thing, "sign": 1, "load_nm": TRIM_LOAD_NM[thing],
            "largest_error_deg": float(error[np.argmax(np.abs(error))]),
            "error_after_1s_deg": float(error[late]),
            "lowest_junction_bar": trace.lowest_junction_bar,
        })
    return rows


def hold_loads(kind: str) -> dict[str, dict[str, float]]:
    """The loads of the two surfaces of `kind` in `hold`, by the name of the load."""
    names = [n for n in THINGS if _kind(n) == kind]
    loads: dict[str, dict[str, float]] = {
        "zero": {n: 0.0 for n in names}, "trim": {n: TRIM_LOAD_NM[n] for n in names}}
    for size in HOLD_LOADS_NM[kind]:
        for sign in (1.0, -1.0):
            loads[f"{sign * size / 1000.0:+g} kN m"] = {n: sign * size for n in names}
    return loads


def _held(fmu: Path, angle_rad: float, load: Mapping[str, float], start: str, time_s: float
          ) -> tuple[Bench, Trace, dict[str, float]]:
    """The two surfaces of `load` at `angle_rad` with `load`, and the disturbance, for `time_s` and
    the pad of the filter. The other surfaces are at the trim. Gives the loads too."""
    references = {**TRIM_RAD, **dict.fromkeys(load, angle_rad)}
    kicked = {**references, **dict.fromkeys(load, angle_rad + _rad(HOLD_KICK_DEG))}
    loads = {**TRIM_LOAD_NM, **load}
    kick = range(round(HOLD_KICK_AT_S / EXCHANGE_S),
                 round((HOLD_KICK_AT_S + HOLD_KICK_S) / EXCHANGE_S))
    bench = Bench(fmu)
    trace = bench.run(loads, lambda k: (kicked if k in kick else references, loads),
                      round((time_s + FORCE_PAD_S) / EXCHANGE_S), references, start)
    return bench, trace, loads


def _off_balance_n(bench: Bench, trace: Trace, thing: str, load_nm: float, from_s: float,
                   to_s: float) -> float:
    """The mean force of the oil between two times of the run, less the load at rest."""
    link = next(link for link in bench.links if link.thing == thing)
    part = slice(round(from_s / EXCHANGE_S), round(to_s / EXCHANGE_S))
    angle_rad = _rad(float(trace.angle_deg[thing][part][-1]))
    return float(np.mean(trace.force_n[thing][part])) - link.force_n(angle_rad, load_nm)


def hold_point(fmu: Path, kind: str, angle_rad: float, load_name: str,
               load: Mapping[str, float], start: str) -> list[dict]:
    """One run of `hold`: the two surfaces of `kind` at `angle_rad` with `load`."""
    bench, trace, loads = _held(fmu, angle_rad, load, start, HOLD_S)
    pad, judged = round(FORCE_PAD_S / EXCHANGE_S), round(HOLD_JUDGED_S / EXCHANGE_S)
    return [{
        "case": "hold", "surface": n, "angle_deg": math.degrees(angle_rad), "sign": 1,
        "load_case": load_name, "load_nm": loads[n], "start": start,
        "peak_to_peak_deg": peak_to_peak(trace.angle_deg[n][-judged - pad:-pad]),
        "off_balance_n": _off_balance_n(bench, trace, n, loads[n],
                                        HOLD_S - HOLD_JUDGED_S, HOLD_S),
        **force_ripple(trace.force_n[n][-judged - 2 * pad:], EXCHANGE_S),
        "lowest_junction_bar": trace.lowest_junction_bar,
    } for n in load]


def long_hold_point(fmu: Path, kind: str, angle_rad: float, load_name: str,
                    load: Mapping[str, float], start: str) -> list[dict]:
    """One run of `long_hold`. The times are those of the run, as in `hold`."""
    bench, trace, loads = _held(fmu, angle_rad, load, start, LONG_HOLD_S)
    first = round((LONG_FROM_S - FORCE_PAD_S) / EXCHANGE_S)
    rows = []
    for n in load:
        events = ripple_events(trace.force_n[n][first:], EXCHANGE_S)
        for key in ("cycle_from_s", "jolt_at_s"):
            at = events[key]
            events[key] = None if at is None else at + LONG_FROM_S
        rows.append({
            "case": "long_hold", "surface": n, "angle_deg": math.degrees(angle_rad), "sign": 1,
            "load_case": load_name, "load_nm": loads[n], "start": start, **events,
            "off_balance_at_10s_n": _off_balance_n(bench, trace, n, loads[n], 9.0, 10.0),
            "off_balance_n": _off_balance_n(bench, trace, n, loads[n],
                                            LONG_HOLD_S - 1.0, LONG_HOLD_S),
            "lowest_junction_bar": trace.lowest_junction_bar,
        })
    return rows


def _in_parallel(point: Callable[..., list[dict]], points: Sequence[tuple]) -> list[dict]:
    with ProcessPoolExecutor(PROCESSES) as pool:
        return [row for rows in pool.map(point, *zip(*points, strict=True)) for row in rows]


def hold_points(fmu: Path, kind: str) -> list[tuple]:
    """The arguments of `hold_point` for the points of `kind`."""
    angles = sorted([TRIM_RAD[f"{kind}_port"], *map(_rad, HOLD_ANGLES_DEG[kind])])
    return [(fmu, kind, angle, name, load, start) for angle in angles
            for name, load in hold_loads(kind).items() for start in STARTS]


def long_hold_points(fmu: Path, kind: str) -> list[tuple]:
    """The arguments of `long_hold_point` for the points of `kind`."""
    angles = sorted([TRIM_RAD[f"{kind}_port"],
                     *map(_rad, HOLD_ANGLES_DEG[kind] + LONG_MORE_DEG[kind])])
    margin = list(hold_loads(kind).items())[-2:]   # the margin load comes last, with each sign
    return [(fmu, kind, angle, name, load, start) for angle in angles for name, load in margin
            for start in STARTS]


def case_hold(bench: Bench) -> list[dict]:
    return _in_parallel(hold_point, [p for k in HOLD_LOADS_NM for p in hold_points(bench.fmu, k)])


def case_long_hold(bench: Bench) -> list[dict]:
    return _in_parallel(long_hold_point,
                        [p for k in HOLD_LOADS_NM for p in long_hold_points(bench.fmu, k)])


def case_flip(bench: Bench) -> list[dict]:
    half = round(FLIP_PERIOD_S / EXCHANGE_S)
    steps = round(FLIP_S / EXCHANGE_S)

    def sign_at(k: int) -> int:
        return 1 if (k // half) % 2 == 0 else -1

    def plan(k: int):
        return {n: TRIM_RAD[n] + sign_at(k) * _rad(FLIP_AMPLITUDE_DEG) for n in THINGS}, \
            TRIM_LOAD_NM
    trace = bench.run(TRIM_LOAD_NM, plan, steps)
    reference_deg = [sign_at(k) * FLIP_AMPLITUDE_DEG for k in range(steps)]
    rows = []
    for thing in THINGS:
        moved = trace.angle_deg[thing] - _trim_deg(thing)
        rows.append({
            "case": "flip", "surface": thing, "sign": 1, "load_nm": TRIM_LOAD_NM[thing],
            "rms_ratio": rms(moved) / rms(reference_deg),
            "lowest_junction_bar": trace.lowest_junction_bar,
        })
    return rows


RUNNERS: dict[str, Callable[[Bench], list[dict]]] = {
    "steps": case_steps, "ramp": case_ramp, "all_six": case_all_six,
    "alone": case_alone, "load": case_load, "hold": case_hold,
    "long_hold": case_long_hold, "flip": case_flip,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--fmu", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--case", action="append", choices=CASES,
                        help="a case to run; give more than one time; default is all")
    args = parser.parse_args(argv)
    os.environ["CUDA_VISIBLE_DEVICES"] = ""   # before the import of hydrosandbox
    fmu = args.fmu.resolve()
    bench = Bench(fmu)
    result: dict = {
        "fmu": str(fmu), "fmu_sha256": hashlib.sha256(fmu.read_bytes()).hexdigest(),
        "exchange_s": EXCHANGE_S, "internal_step_s": INTERNAL_STEP_S, "settle_s": SETTLE_S,
        "trim_rad": TRIM_RAD, "trim_load_nm": TRIM_LOAD_NM, "rows": [],
    }
    for name in args.case or CASES:
        rows = RUNNERS[name](bench)
        result["rows"] += rows
        print(f"{name}: {len(rows)} rows", flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json_text(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
