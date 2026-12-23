"""Bench of the POC actuators: the FMU alone, with no boat.

    python scripts/poc_actuator_bench.py --fmu <file.fmu> --out <file.json> [--case NAME]...

Run it in the environment `ros` with `HS_STORE` set (the run file of the POC makes a trim). Any
FMU with the inputs and outputs of `vessels/poc/hydraulics/poc_fmu.fmu` works, so the same bench
measures the loop before and after a change of the loop.

Cases (the exchange step is 1 ms, the internal step is 50 us, the settling is 2 s):

- `steps`: one port surface steps by 0.1, 0.5 and 2 deg, up and down, with the load at 0, at the
  trim load, and at the margin load (each sign). Gives t63, t90 and the overshoot.
- `ramp`: one port surface follows a ramp for 1 s. Gives the following error after 0.5 s.
- `all_six`: the six surfaces go to a large angle and come back. Gives the 10 to 90 % rate and
  the 20 to 60 % rate for each surface and direction, and the lowest junction pressure.
- `load`: the references are constant and the load steps from 0 to the trim load. Gives the
  largest error and the error after 1 s.
- `hold`: constant loads and references for 5 s. Gives the peak to peak of each surface.
- `flip`: all six references change by plus and minus 0.5 deg each 50 ms for 3 s. Gives the rms
  of the angle over the rms of the reference, and the lowest junction pressure.

The JSON has the units in the names of the keys: deg, deg/s, ms, bar, N m. Each row names its
case, surface, sign and load.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import runpy
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent

EXCHANGE_S = 1e-3
INTERNAL_STEP_S = 5e-5   # the value of vessels/poc/plant_hydraulic.py
SETTLE_S = 2.0           # the value of vessels/poc/plant_hydraulic.py

# Trim angles (rad) and trim loads (N m) of vessels/poc/plant_hydraulic.py. They are the
# `Plant(load_run(...)).record` values, as in `step_times.py` of the first measurement.
# Source: main at commit 15aa4da2.
THINGS = ("flap_port", "flap_stbd", "rake_port", "rake_stbd", "yaw_port", "yaw_stbd")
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
MARGIN_LOAD_NM = {"flap": 9000.0, "rake": 25000.0, "yaw": 6000.0}
STEP_SIZES_DEG = (0.1, 0.5, 2.0)
RAMP_RATE_DEG_S = {"flap": 5.0, "rake": 2.5, "yaw": 5.0}
RAMP_S = 1.0
RAMP_SKIP_S = 0.5
ALL_SIX_TARGET_DEG = {"flap": 10.0, "rake": 5.0, "yaw": 20.0}
# The largest loads of the flights. The yaw load of the starboard side has the opposite sign, as
# at the trim (a choice).
ALL_SIX_LOAD_NM = {"flap": -6986.0, "rake": -6941.0, "yaw": 633.0}
ALL_SIX_LEG_S = 3.0   # a choice: long enough for the slowest rod to arrive
STEP_S = 1.0
LOAD_S = 2.0
LOAD_LATE_S = 1.0
HOLD_S = 5.0
FLIP_AMPLITUDE_DEG = 0.5
FLIP_PERIOD_S = 0.05
FLIP_S = 3.0
BAR_PER_PA = 1e-5

CASES = ("steps", "ramp", "all_six", "load", "hold", "flip")


def time_to(part: Sequence[float], level: float, dt_s: float) -> float:
    """The time in s to the first sample at or above `level`, linear between samples. The sample
    0 is at the time 0. NaN if no sample reaches the level."""
    for k, value in enumerate(part):
        if value >= level:
            if k == 0:
                return 0.0
            before = part[k - 1]
            return (k - 1 + (level - before) / (value - before)) * dt_s
    return math.nan


def rate_between(part: Sequence[float], size: float, dt_s: float, low: float, high: float
                 ) -> float:
    """The rate of a move of `size` between the parts `low` and `high` of it, in the unit of
    `size` per s. `part` is the move from 0 to 1."""
    return (high - low) * size / (time_to(part, high, dt_s) - time_to(part, low, dt_s))


def rate_10_90(part: Sequence[float], size: float, dt_s: float) -> float:
    """The rate between 10 % and 90 % of a move of `size`, in the unit of `size` per s."""
    return rate_between(part, size, dt_s, 0.1, 0.9)


def following_error(reference: Sequence[float], angle: Sequence[float], dt_s: float,
                    skip_s: float) -> float:
    """The mean of reference minus angle over the samples from `skip_s` on."""
    first = round(skip_s / dt_s)
    return float(np.mean(np.asarray(reference[first:]) - np.asarray(angle[first:])))


def peak_to_peak(angle: Sequence[float]) -> float:
    """The largest value minus the smallest."""
    return float(np.ptp(np.asarray(angle)))


def rms(values: Sequence[float]) -> float:
    """The root mean square."""
    return float(np.sqrt(np.mean(np.square(np.asarray(values)))))


# ---------------------------------------------------------------- the FMU

Plan = Callable[[int], tuple[Mapping[str, float], Mapping[str, float]]]


@dataclass(frozen=True)
class Trace:
    """What one run gives. `before_deg` are the angles at the end of the settling, and
    `angle_deg[name][j]` is the angle after j+1 steps. All in deg, junction pressure in bar."""

    before_deg: dict[str, float]
    angle_deg: dict[str, np.ndarray]
    lowest_junction_bar: float


class Bench:
    """The runs of the FMU `fmu`."""

    def __init__(self, fmu: Path) -> None:
        self.fmu = fmu
        # The run file makes a trim, so it needs HS_STORE. It is used for its links only.
        self.links = runpy.run_path(str(ROOT / "vessels/poc/plant_hydraulic.py"))["LINKS"]

    def run(self, start_loads: Mapping[str, float], plan: Plan, steps: int) -> Trace:
        from hydrosandbox.plant.fmu_drive import FmuDrive

        drive = FmuDrive(self.fmu, self.links, internal_step_s=INTERNAL_STEP_S,
                         settle_s=SETTLE_S)
        try:
            first = drive.start(TRIM_RAD, start_loads)
            before = {n: math.degrees(first.angles[n]) for n in THINGS}
            angles: dict[str, list[float]] = {n: [] for n in THINGS}
            lowest = first.signals["p_junction"]
            for k in range(steps):
                refs, loads = plan(k)
                step = drive.step(refs, loads, EXCHANGE_S)
                for n in THINGS:
                    angles[n].append(math.degrees(step.angles[n]))
                lowest = min(lowest, step.signals["p_junction"])
        finally:
            drive.close()
        return Trace(before, {n: np.array(a) for n, a in angles.items()}, lowest * BAR_PER_PA)


def _kind(thing: str) -> str:
    return thing.split("_")[0]


def _trim_deg(thing: str) -> float:
    return math.degrees(TRIM_RAD[thing])


def _part(trace: Trace, thing: str, start_deg: float, target_deg: float, first: int = 0,
          last: int | None = None) -> np.ndarray:
    """The move of `thing` from `start_deg` to `target_deg`, as a part from 0 to 1. The sample 0
    is the angle `start_deg`; the next samples are those of the trace from `first`."""
    samples = trace.angle_deg[thing][first:last]
    return np.concatenate(([0.0], (samples - start_deg) / (target_deg - start_deg)))


def _rad(deg: float) -> float:
    return math.radians(deg)


# ---------------------------------------------------------------- the cases


def case_steps(bench: Bench) -> list[dict]:
    rows = []
    for thing in ("flap_port", "rake_port", "yaw_port"):
        kind = _kind(thing)
        loads = {
            "zero": {n: 0.0 for n in THINGS},
            "trim": dict(TRIM_LOAD_NM),
            "margin_plus": {**TRIM_LOAD_NM, thing: MARGIN_LOAD_NM[kind]},
            "margin_minus": {**TRIM_LOAD_NM, thing: -MARGIN_LOAD_NM[kind]},
        }
        for load_name, load in loads.items():
            for size in STEP_SIZES_DEG:
                for sign in (1, -1):
                    target = TRIM_RAD[thing] + sign * _rad(size)
                    refs = {**TRIM_RAD, thing: target}
                    trace = bench.run(load, lambda k, refs=refs, load=load: (refs, load),
                                      round(STEP_S / EXCHANGE_S))
                    a0 = trace.before_deg[thing]
                    part = _part(trace, thing, a0, math.degrees(target))
                    rows.append({
                        "case": "steps", "surface": thing, "sign": sign, "step_deg": size,
                        "load_case": load_name, "load_nm": load[thing],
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
    for thing in ("flap_port", "rake_port", "yaw_port"):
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


def case_all_six(bench: Bench) -> list[dict]:
    leg = round(ALL_SIX_LEG_S / EXCHANGE_S)
    target = {n: TRIM_RAD[n] + _rad(ALL_SIX_TARGET_DEG[_kind(n)]) for n in THINGS}
    loads = {n: ALL_SIX_LOAD_NM[_kind(n)] * (-1.0 if n == "yaw_stbd" else 1.0) for n in THINGS}
    # The references move at the sample 0 of each leg; the second leg brings them back.
    trace = bench.run(loads, lambda k: (target if k < leg else TRIM_RAD, loads), 2 * leg)
    rows = []
    for thing in THINGS:
        start = trace.before_deg[thing]
        top = math.degrees(target[thing])
        end = _trim_deg(thing)
        top_reached = float(trace.angle_deg[thing][leg - 1])
        for direction, a0, a1, first, last in (("out", start, top, 0, leg),
                                               ("back", top_reached, end, leg, 2 * leg)):
            part = _part(trace, thing, a0, a1, first, last)
            size = abs(a1 - a0)
            rows.append({
                "case": "all_six", "surface": thing, "direction": direction,
                "sign": 1 if a1 > a0 else -1, "load_nm": loads[thing], "size_deg": size,
                "rate_10_90_deg_s": rate_10_90(part, size, EXCHANGE_S),
                "rate_20_60_deg_s": rate_between(part, size, EXCHANGE_S, 0.2, 0.6),
                "lowest_junction_bar": trace.lowest_junction_bar,
            })
    return rows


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


def case_hold(bench: Bench) -> list[dict]:
    trace = bench.run(TRIM_LOAD_NM, lambda k: (TRIM_RAD, TRIM_LOAD_NM),
                      round(HOLD_S / EXCHANGE_S))
    return [{"case": "hold", "surface": n, "sign": 1, "load_nm": TRIM_LOAD_NM[n],
             "peak_to_peak_deg": peak_to_peak(trace.angle_deg[n]),
             "lowest_junction_bar": trace.lowest_junction_bar} for n in THINGS]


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
    "steps": case_steps, "ramp": case_ramp, "all_six": case_all_six, "load": case_load,
    "hold": case_hold, "flip": case_flip,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--fmu", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--case", action="append", choices=CASES,
                        help="a case to run; give more than one time; default is all")
    args = parser.parse_args(argv)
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
    args.out.write_text(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
