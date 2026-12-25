"""Search for better settings of the MPC of the POC: the lag of the loop and two weight scales.

    python scripts/poc_mpc_search.py run --out <folder> [--workers N] [--setting NAME]...
    python scripts/poc_mpc_search.py table --out <folder>

Run it in the default environment of this repository. Each setting is one process in the
environment `ros` of FS2, started as `vessel_loop_gate.py` starts the node; that process runs `fly`
of this file. `FCS_SANDBOX2` must name an FS2 checkout that has the late command (`late=True` in
`fcs_apps/compositions/poc.py`), the speed limits (`rate_limits` in `fcs_vessels/poc/hs.py`) and
a new target driver at each start (FS2 `d2321a56` or later).
No file of FS2 is changed: the process sets
`fcs_vessels.poc.physical.SERVO_TAU` and two entries of `fcs_vessels.poc.control.LARGE` before the
model is made. `SERVO_TAU` is the lag of the servos and that of the flap acceleration (`FlapRate`).

**The flights** are `height`, `speed`, `kick` and `turn6` of the plan (docs/superpowers/plans/
2026-12-23-poc-mpc.md), 65 s, with the strategy that the node flies: a period of 0.05 s and each
command one period late. The plant is the model of the MPC with two changes: the servos have the
real lag, 0.5, 1 or 2 times the lag `T` that the MPC knows, and a hard limit of their speed at
`rate_limits` of the HS craft. At the limit the flap has no acceleration. There is no other model
error, no hydraulics, no noise and no sea.

The steady-state target of the MPC is solved in a thread of its own, so its time of arrival
depends on the load of the computer. Here it always arrives one period after it was asked for, so
that a flight does not depend on the other processes. This is optimistic: in the model flights of
Task 2 of the plan the target came two periods after it was asked for. It is equal for all
settings.

**The choice rule** (`judge`, `choose`), written before the results:

- A setting is good when each flight ends in the air and its lateral mode decays, at each of the
  three real lags. In the air: 65 s flown, and the point of the hull at the transom on the base
  line was never at the water. The lateral mode decays: see `lateral_decays` below.
- The error of a setting is the mean of the height errors of `height` and `turn6`, at the real lag
  where this mean is the largest. The height error of a flight is the mean of the distance to the
  set height, from the first set to the end.
- A setting takes the place of today's when its error is at least 10 % smaller, or when today's is
  not good. Of these, the smallest error is the best.
- Settings within 10 % of the best are equal to it (a choice: the same 10 %). Of the equals, the
  one with the smallest sum of the angle speeds is taken. The sum is over the six surfaces, the
  mean over the time from the first set and over the four flights, at the real lag where it is the
  largest.

**`lateral_decays`** reads the lateral commands: half of the flap difference, half of the rake
difference, the mean of the yaws. Two signals, each from the last set on: the 10 Hz part (it
changes its sign each period), and the change in one period, which shows a cycle of any frequency.
Each must die out: its largest value in the last 10 s is at most its floor, or at most half of the
largest value in the 10 s before. The floors are choices: 1e-5 deg for the 10 Hz part (the HS
flights of the MPC have up to 6e-7 deg) and 1e-3 deg for the change (the floor of "calm").

**What "good" does not show.** In the search of 2026-12-24 all 36 settings were good, and 338 of
the 432 flights passed the check of the 10 Hz part only by its floor. So "good" did not separate
the settings there: it only says that none of them has a cycle on the model. The check can fail:
today's setting in `turn6` fails it at a real lag of 1 s (10 times T), and at 2 s the hull is in
the water too.

The other columns (steps, lowest heights, refused plans, solve time) are not in the rule.
"""

from __future__ import annotations

import argparse
import importlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import numpy as np

# The grid of the plan, Task 5.
LAGS_S = (0.1, 0.07, 0.05, 0.03)
COMMAND_DEG = (2.5, 5.0, 10.0)
SERVO_RATE_DEG_S = (5.0, 10.0, 20.0)
LAGS = (0.5, 1.0, 2.0)                     # the real lag of the plant, over T

PERIOD_S, PLANT_STEP_S, END_S = 0.05, 0.0125, 65.0
# RK4 steps in one plant step, a choice: 3.1 ms, about 1/5 of the shortest real lag (15 ms). The
# flights agree with those of an implicit integrator (Task 2 of the plan) within 0.7 mm of height.
SUBSTEPS = 4
DEG = math.pi / 180.0

# The flights of the plan: (time in s, set, value added to the start value in SI units).
FLIGHTS: dict[str, tuple[tuple[float, str, float], ...]] = {
    "height": ((20.0, "height", 0.2),),
    "speed": ((20.0, "speed", 1.0288889),),
    "kick": ((20.0, "turn_rate", 0.034906585), (21.0, "turn_rate", 0.0)),
    "turn6": ((20.0, "turn_rate", 0.104719755), (40.0, "turn_rate", 0.0)),
}
THINGS = ("flap_P", "flap_S", "rake_P", "rake_S", "yaw_P", "yaw_S")

BETTER = 0.10          # of the plan
EQUAL = 0.10           # a choice: what is not better by this is equal
LATE_S = 10.0          # choices, from here on
TEN_HZ_FLOOR_DEG, CHANGE_FLOOR_DEG = 1e-5, 1e-3
AFTER_TURN_S = 5.0
CALM_DEG = 0.05        # of the plan

FCS_SANDBOX2 = Path(os.environ.get(
    "FCS_SANDBOX2", "/home/denis/chGit/fcs-sandbox2"))     # the default of vessel_loop_gate.py


@dataclass(frozen=True)
class Setting:
    """The lag of the model of the MPC (s), and what counts as large for the distance of a command
    from its target (deg) and for the speed of a servo (deg/s)."""

    lag_s: float
    command_deg: float
    servo_rate_deg_s: float

    @property
    def name(self) -> str:
        return f"T{self.lag_s:g}_c{self.command_deg:g}_r{self.servo_rate_deg_s:g}"


SETTINGS = tuple(Setting(t, c, r) for t in LAGS_S for c in COMMAND_DEG for r in SERVO_RATE_DEG_S)
TODAY = Setting(0.1, 5.0, 10.0)


@dataclass(frozen=True)
class Series:
    """One flight. The first row of the plant series is the start; the others are after each plant
    step. Angles, attitudes and commands in deg, turn rate in deg/s, SI units else."""

    flight: str
    t: np.ndarray             # the plant steps
    height: np.ndarray        # of the model origin
    height_set: np.ndarray
    lowest_hull: np.ndarray   # height of the HS body origin: transom, centre line, base line
    surge: np.ndarray
    turn: np.ndarray
    roll: np.ndarray
    pitch: np.ndarray
    angle: np.ndarray         # (n, 6), in the order of THINGS
    tick: np.ndarray          # the periods
    command: np.ndarray       # (k, 6), the command that the plant gets in the period
    accepted: np.ndarray
    solve_s: np.ndarray


# --- the measures ---------------------------------------------------------------------------------

def lateral(a: np.ndarray) -> np.ndarray:
    """Half of the flap difference, half of the rake difference, the mean of the yaws."""
    return np.c_[(a[:, 0] - a[:, 1]) / 2, (a[:, 2] - a[:, 3]) / 2, (a[:, 4] + a[:, 5]) / 2]


def ten_hz(m: np.ndarray, n: int = 11, width: int = 8) -> np.ndarray:
    """The amplitude of the part of `m` (samples, columns) that changes its sign at each sample:
    the difference of order `n` over 2^n, the sign turned, the mean of `width`. Row k uses the
    samples k to k + n + width - 1."""
    d = np.diff(m, n=n, axis=0) / 2.0**n * ((-1.0) ** np.arange(len(m) - n))[:, None]
    c = np.cumsum(np.vstack([np.zeros(m.shape[1]), d]), axis=0)
    return np.abs((c[width:] - c[:-width]) / width)


def hull_height(height: Any, roll_deg: Any, pitch_deg: Any, origin_in_hs: Sequence[float]) -> Any:
    """The height of the origin of the HS body axes (transom, centre line, base line), when the
    model origin, at `origin_in_hs` (m) in those axes, is at `height`. x forward, y starboard, z
    down."""
    roll, pitch = np.asarray(roll_deg) * DEG, np.asarray(pitch_deg) * DEG
    x, y, z = (-v for v in origin_in_hs)      # the HS origin seen from the model origin
    return height - (-np.sin(pitch) * x + np.sin(roll) * np.cos(pitch) * y
                     + np.cos(roll) * np.cos(pitch) * z)


def dies_out(before: float, late: float, floor: float) -> bool:
    """`late` is at most `floor`, or at most half of `before`. False for a NaN."""
    return bool(late <= floor or late <= 0.5 * before)


def step_answer(t: np.ndarray, value: np.ndarray, at: float, end: float, start: float,
                goal: float) -> dict[str, float | None]:
    """The answer to a set at `at` from `start` to `goal`, up to `end`: the time to 90 % (None: not
    reached) and the overshoot in % of the step."""
    k = (t > at + 1e-9) & (t <= end + 1e-9)
    part = (value[k] - start) / (goal - start)
    reached = np.flatnonzero(part >= 0.9)
    return {"t90_s": float(t[k][reached[0]] - at) if len(reached) else None,
            "overshoot_pct": max(0.0, 100.0 * float(part.max() - 1.0)) if len(part) else None}


def numbers(s: Series) -> dict[str, Any]:
    """The numbers of one flight (see the module text)."""
    sets = FLIGHTS[s.flight]
    first, last, end = sets[0][0], sets[-1][0], float(s.t[-1])
    whole = end > END_S - 1e-6 and bool(np.isfinite(s.height).all())
    after = s.t > first + 1e-9
    off = 1e3 * (s.height - s.height_set)
    speed = np.abs(np.diff(s.angle, axis=0)) / PLANT_STEP_S
    out: dict[str, Any] = {
        "end_s": end, "lowest_hull_m": float(s.lowest_hull.min()),
        "in_the_air": whole and bool(s.lowest_hull.min() > 0.0),
        "height_error_mm": float(np.abs(off[after]).mean()) if after.any() else math.nan,
        "height_error_end_mm": float(off[-1]),
        "lowest_mm": float(off.min()) if s.flight != "height" else None,
        "angle_speed_sum_deg_s": float(speed[after[1:]].mean(0).sum()) if after.any() else math.nan,
        "largest_speed_deg_s": speed.max(0).tolist(),
        "largest_roll_deg": float(np.abs(s.roll).max()),
        "largest_pitch_deg": float(np.abs(s.pitch).max()),
        "refused": int((~s.accepted).sum()), "ticks": len(s.tick),
        "solve_ms": [1e3 * float(s.solve_s.mean()), 1e3 * float(s.solve_s.max())],
    }

    side = lateral(s.command)
    ten = ten_hz(side).max(1) if len(side) > 20 else np.zeros(0)
    change = np.abs(np.diff(side, axis=0)).max(1)
    decays = whole
    for name, signal, floor in (("ten_hz", ten, TEN_HZ_FLOOR_DEG),
                                ("change", change, CHANGE_FLOOR_DEG)):
        at = s.tick[:len(signal)]
        late, before = at > end - LATE_S, (at > end - 2 * LATE_S) & (at <= end - LATE_S)
        a, b = ((float(signal[before & (at >= last)].max()), float(signal[late].max()))
                if whole else (math.nan, math.nan))
        out[f"{name}_before_deg"], out[f"{name}_late_deg"] = a, b
        decays = decays and dies_out(a, b, floor)
    out["lateral_decays"] = decays
    all_six = np.diff(s.command, axis=0)[s.tick[1:] > end - LATE_S]
    rms = float(np.sqrt((all_six**2).mean(0)).max()) if len(all_six) else math.nan
    out["late_rms_change_deg"], out["late_calm"] = rms, whole and rms < CALM_DEG

    if s.flight == "height":
        out["step"] = step_answer(s.t, s.height, first, END_S, s.height[0],
                                  s.height[0] + sets[0][2])
    if s.flight == "speed":
        out["step"] = step_answer(s.t, s.surge, first, END_S, s.surge[0], s.surge[0] + sets[0][2])
    if s.flight == "turn6":
        turn = sets[0][2] / DEG
        out["step"] = step_answer(s.t, s.turn, first, last, 0.0, turn)
        out["step_out"] = step_answer(s.t, s.turn, last, END_S, turn, 0.0)
        inside = after & (s.t <= last + 1e-9)
        behind = (s.t > last + 1e-9) & (s.t <= last + AFTER_TURN_S + 1e-9)
        out["lowest_in_turn_mm"] = float(off[inside].min()) if inside.any() else None
        out["lowest_after_turn_mm"] = float(off[behind].min()) if behind.any() else None
    return out


# --- the choice rule ------------------------------------------------------------------------------

def judge(flights: Mapping[tuple[float, str], Mapping[str, Any]]) -> dict[str, Any]:
    """The judgement of one setting from the numbers of its 12 flights, by (real lag, flight)."""
    gone = [f"{flight} at {lag:g}" for lag in LAGS for flight in FLIGHTS
            if (lag, flight) not in flights]
    if gone:
        raise ValueError(f"no flight: {', '.join(gone)}")
    why = [f"{flight} at {lag:g}: {what}" for lag in LAGS for flight in FLIGHTS
           for key, what in (("in_the_air", "not in the air"), ("lateral_decays", "no decay"))
           if not flights[lag, flight][key]]
    error = {lag: (flights[lag, "height"]["height_error_mm"]
                   + flights[lag, "turn6"]["height_error_mm"]) / 2 for lag in LAGS}
    speed = {lag: float(np.mean([flights[lag, flight]["angle_speed_sum_deg_s"]
                                 for flight in FLIGHTS])) for lag in LAGS}
    worst = max(LAGS, key=lambda lag: math.inf if math.isnan(error[lag]) else error[lag])
    return {"good": not why, "why": why, "error_mm": error[worst], "worst_lag": worst,
            "error_by_lag_mm": error, "speed_sum_deg_s": max(speed.values())}


def choose(judged: Mapping[str, Mapping[str, Any]], today: str) -> str | None:
    """The name of the setting that the rule takes. None when no setting is good."""
    good = {name: j for name, j in judged.items() if j["good"]}
    if today in good:
        limit = (1.0 - BETTER) * good[today]["error_mm"]
        good = {name: j for name, j in good.items() if j["error_mm"] <= limit}
        if not good:
            return today
    if not good:
        return None
    best = min(j["error_mm"] for j in good.values())
    equal = [name for name, j in good.items() if j["error_mm"] <= (1.0 + EQUAL) * best]
    return min(equal, key=lambda name: (good[name]["speed_sum_deg_s"], good[name]["error_mm"]))


# --- the files ------------------------------------------------------------------------------------

def file_of(out: Path, setting: Setting, lag: float, flight: str) -> Path:
    return out / f"{setting.name}_lag{lag:g}_{flight}.json"


def save_numbers(out: Path, setting: Setting, lag: float, flight: str,
                 values: Mapping[str, Any]) -> None:
    """Written under another name first: a file with its final name is complete."""
    path = file_of(out, setting, lag, flight)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(values, indent=1))
    part.replace(path)


def missing(out: Path, setting: Setting) -> list[tuple[float, str]]:
    """The flights of the setting that have no file yet: (real lag, flight)."""
    return [(lag, flight) for lag in LAGS for flight in FLIGHTS
            if not file_of(out, setting, lag, flight).exists()]


# --- the flights: this part runs in the environment `ros` of FS2 ----------------------------------

class _NextPeriod:
    """The executor of the target driver of the MPC: it solves at once, and the driver reads the
    result at its next update, one period later."""

    def __init__(self) -> None:
        self.solve_s: list[float] = []

    def submit(self, call: Any, *args: Any) -> Any:
        from concurrent.futures import Future

        done, began = Future(), time.perf_counter()
        done.set_result(call(*args))    # a failed solve is a result; an exception is a defect
        self.solve_s.append(time.perf_counter() - began)
        return done

    def shutdown(self, wait: bool = True) -> None:
        del wait


def reset(thing: Any, **values: Any) -> None:
    """Set attributes that `thing` already has. An AttributeError, and nothing set, for a name that
    it does not have: a plain assignment would make a new one and leave the old value in use."""
    gone = [name for name in values if not hasattr(thing, name)]
    if gone:
        raise AttributeError(f"{type(thing).__name__} has no {', '.join(gone)}: FS2 or pycontrol "
                             "changed, and a flight would start with the state of the one before")
    for name, value in values.items():
        setattr(thing, name, value)


def start_flight(strategy: Any, x: np.ndarray, u: np.ndarray) -> _NextPeriod:
    """Start a flight and give the executor of its targets. `MpcStrategy.start` makes a new target
    driver, with a thread, so the executor is put in after each start. A ValueError if the driver
    is still the old one: then the flight would start with the target of the one before."""
    before = strategy._driver
    strategy.start(x, u)
    driver, targets = strategy._driver, _NextPeriod()
    if driver is before:
        raise ValueError("MpcStrategy.start kept the old target driver: FS2 is older than d2321a56")
    driver._executor.shutdown()
    reset(driver, _executor=targets)
    return targets


def check_plant(servos: Sequence[Any], flap_rates: Sequence[Any], lag_s: float,
                limits: Mapping[str, float]) -> None:
    """ValueError if the six servos and the flap rates of the plant do not have the real lag
    `lag_s` and the hard speed limits (rad/s by kind: flap, rake, yaw)."""
    gone = set(THINGS) - {servo.name for servo in servos}
    if gone or not flap_rates:
        raise ValueError(f"the plant has no servo {', '.join(sorted(gone))}" if gone
                         else "no flap of the plant has a FlapRate")
    parts = [(servo.name, servo, limits[servo.name.split("_")[0]]) for servo in servos]
    parts += [("FlapRate", rate, limits["flap"]) for rate in flap_rates]
    for name, part, limit in parts:
        if part.time_constant != lag_s:
            raise ValueError(f"{name} of the plant has the lag {part.time_constant}, not {lag_s}")
        if getattr(part, "hard_limit", None) != limit:
            raise ValueError(f"{name} of the plant has the hard limit "
                             f"{getattr(part, 'hard_limit', None)}, not {limit}")


def _module(name: str) -> Any:
    """A module of FS2: the default environment, where the rest of this file runs, has none."""
    return importlib.import_module(name)


def _plant_craft(lag_s: float) -> Any:
    """The HS model with the lag `lag_s` in the servos and a hard limit of their speed."""
    ca = _module("casadi")
    contributor = _module("fcs_poc_pycontrol.core.contributor")
    hs, physical, rom = (_module(f"fcs_vessels.poc.{m}")
                         for m in ("hs", "physical", "rom"))
    servo_class, flap_rate_class = rom.Servo, rom.FlapRate
    limit = hs.HS_VALUES.rate_limits["flap"]

    class LimitedServo(servo_class):
        @property
        def hard_limit(self) -> float:
            return self.rate_limit

        def contribute(self, s: Any) -> Any:
            top = self.hard_limit
            rate = ca.fmax(-top, ca.fmin(top, (s[self.command] - s[self.angle])
                                         / self.time_constant))
            return contributor.Contribution(states_dot={self.angle: rate},
                                            signals={self.rate: rate},
                                            limits={self.angle: self.angle_limits})

    class LimitedFlapRate(flap_rate_class):
        @property
        def hard_limit(self) -> float:
            return limit

        def normal_lift(self, rho: Any, chord: Any, span: Any, in_plane_speed: Any,
                        beta_dot: Any) -> Any:
            """As the parent, with no acceleration at the speed limit."""
            b = 0.5 * chord
            free = ca.fabs(beta_dot) < self.hard_limit * (1.0 - 1e-9)
            beta_ddot = ca.if_else(free, -beta_dot / self.time_constant, 0.0)
            return -rho * b * b * (in_plane_speed * self.T4 * beta_dot
                                   + b * self.T1 * beta_ddot) * span

    before = physical.SERVO_TAU
    try:
        physical.SERVO_TAU, rom.Servo, rom.FlapRate = lag_s, LimitedServo, LimitedFlapRate
        craft = hs.craft()
    finally:
        physical.SERVO_TAU, rom.Servo, rom.FlapRate = before, servo_class, flap_rate_class
    check_plant(rom.servos_of(craft.parts),
                [s.flap.unsteady for s in craft.parts.surfaces if s.flap], lag_s,
                hs.HS_VALUES.rate_limits)
    return craft


def fly(out: Path, setting: Setting, build: Path) -> None:
    """The flights of the setting that have no file yet."""
    todo = missing(out, setting)
    if not todo:
        return
    began = time.perf_counter()
    control = _module("fcs_vessels.poc.control")
    physical = _module("fcs_vessels.poc.physical")
    if TODAY != Setting(physical.SERVO_TAU, control.LARGE["command"] / DEG,
                        control.LARGE["servo_rate"] / DEG):
        raise ValueError("the settings of FS2 are not those of TODAY")
    physical.SERVO_TAU = setting.lag_s
    control.LARGE["command"] = setting.command_deg * DEG
    control.LARGE["servo_rate"] = setting.servo_rate_deg_s * DEG

    pycontrol = _module("fcs_poc_pycontrol")
    rotations = _module("fcs_poc_pycontrol.geometry.rotations")
    rom = _module("fcs_vessels.poc.rom")
    hs = _module("fcs_vessels.poc.hs")
    poc = _module("fcs_apps.compositions").load("poc").controller()
    plan = poc.strategies["mpc"].hs
    subject = plan.subject(build, None, True)
    level, model = subject.trim, subject.craft.model
    servos = rom.servos_of(subject.craft.parts)
    lags = {servo.time_constant for servo in servos}
    lags |= {s.flap.unsteady.time_constant for s in subject.craft.parts.surfaces if s.flap}
    if lags != {setting.lag_s}:
        raise ValueError(f"the model of the MPC has the lags {lags}, not {setting.lag_s}")
    names = _module("fcs_apps.compositions.strategies").rom_to_plant(model)
    order = [names[c] for c in model.controls]
    surfaces = [order.index(name) for name in THINGS]
    angles = [model.index(servo.angle).start for servo in servos]
    flight_ = pycontrol.flight
    down, attitude, velocity = (model.index(q) for q in (flight_.down, flight_.q, flight_.nu))
    x0, u0 = np.asarray(level.x, float), np.asarray(level.u, float)

    strategy = plan.build(subject, build)
    plants = {lag: pycontrol.Plant(_plant_craft(lag * setting.lag_s), PLANT_STEP_S, SUBSTEPS)
              for lag in {lag for lag, _ in todo}}
    for plant in plants.values():
        if [str(c) for c in plant.craft.model.controls] != [str(c) for c in model.controls] or (
                plant.craft.model.x.numel() != model.x.numel()):
            raise ValueError("the plant and the model of the MPC have different states")
    print(f"{setting.name}: ready after {time.perf_counter() - began:.1f} s", flush=True)

    steps = round(PERIOD_S / PLANT_STEP_S)
    corner = hs.HS_ORIGIN_M
    for lag, flight in todo:
        began, plant = time.perf_counter(), plants[lag]
        x, u = x0.copy(), u0.copy()
        targets = start_flight(strategy, x, u)
        start, states, sets, commands, accepted, solve = (dict(poc.default_setpoint), [x], [], [],
                                                          [], [])
        setpoint = dict(start)
        for k in range(round(END_S / PERIOD_S)):
            for at, name, value in FLIGHTS[flight]:
                if k == round(at / PERIOD_S):
                    setpoint[name] = start[name] + value
            command = strategy.step(x, u, setpoint, interval=PERIOD_S)
            u = np.array([command[name] for name in order])
            commands.append(u)
            accepted.append(bool(strategy.result.accepted))
            solve.append(float(strategy.result.solve_time))
            for _ in range(steps):
                x = plant(x, u)
                states.append(x)
                sets.append(setpoint["height"])
            if not np.isfinite(x).all() or x[down].item() > 0.0:
                break
        series = _series(flight, np.array(states), np.array([sets[0], *sets]),
                         np.array(commands)[:, surfaces] / DEG, np.array(accepted),
                         np.array(solve), rotations.quat_to_euler, attitude, velocity, down, angles,
                         corner)
        values = numbers(series)
        values["target_ms"] = [1e3 * float(np.mean(targets.solve_s)),
                               1e3 * float(np.max(targets.solve_s)), len(targets.solve_s)]
        values["target_error"] = strategy._driver.error
        values["wall_s"] = time.perf_counter() - began
        np.savez_compressed(file_of(out, setting, lag, flight).with_suffix(".npz"),
                            **{f.name: getattr(series, f.name) for f in fields(series)})
        save_numbers(out, setting, lag, flight, values)
        print(f"{setting.name} real lag {lag:g} {flight}: {values['wall_s']:.1f} s", flush=True)
    strategy.close()


def _series(flight: str, x: np.ndarray, sets: np.ndarray, command: np.ndarray, accepted: np.ndarray,
            solve: np.ndarray, euler: Any, attitude: slice, velocity: slice, down: slice,
            angles: Sequence[int], corner: Sequence[float]) -> Series:
    """The series of the states `x` (rows; model axes: x forward, y starboard, z down)."""
    roll, pitch, _ = np.array([np.array(euler(q)).ravel() for q in x[:, attitude]]).T
    nu, z = x[:, velocity], x[:, down].ravel()
    turn = (nu[:, 4] * np.sin(roll) + nu[:, 5] * np.cos(roll)) / np.cos(pitch)
    return Series(flight=flight, t=np.arange(len(x)) * PLANT_STEP_S, height=-z, height_set=sets,
                  lowest_hull=hull_height(-z, roll / DEG, pitch / DEG, corner),
                  surge=nu[:, 0], turn=turn / DEG, roll=roll / DEG,
                  pitch=pitch / DEG, angle=x[:, angles] / DEG,
                  tick=np.arange(len(command)) * PERIOD_S, command=command, accepted=accepted,
                  solve_s=solve)


# --- the run and the table ------------------------------------------------------------------------

def _environment() -> dict[str, str]:
    """That of a login shell with no pixi activation, as the gate has it, with one thread."""
    done = subprocess.run(["env", "-i", f"HOME={os.environ['HOME']}",
                           f"USER={os.environ.get('USER', '')}", "bash", "-l", "-c", "env -0"],
                          check=True, capture_output=True)
    env = dict(item.split("=", 1) for item in done.stdout.decode().split("\0") if "=" in item)
    for key in ("PWD", "OLDPWD", "SHLVL", "_"):
        env.pop(key, None)
    threads = ("OMP", "OPENBLAS", "MKL", "NUMEXPR")
    return env | {f"{name}_NUM_THREADS": "1" for name in threads} | {"JAX_PLATFORMS": "cpu"}


def run(out: Path, settings: Sequence[Setting], workers: int) -> int:
    """Each setting in a new process with its own build folder, which is deleted after it. Gives
    the number of settings whose process failed; the log of each is `<name>.log`."""
    out.mkdir(parents=True, exist_ok=True)
    env = _environment()
    pixi = shutil.which("pixi", path=env.get("PATH")) or shutil.which("pixi")
    if pixi is None:
        raise RuntimeError("no pixi on the PATH")

    def one(setting: Setting) -> int:
        if not missing(out, setting):
            return 0
        build, began = out / "build" / setting.name, time.perf_counter()
        shutil.rmtree(build, ignore_errors=True)
        build.mkdir(parents=True)
        with (out / f"{setting.name}.log").open("a") as log:
            code = subprocess.run(
                [pixi, "run", "--manifest-path", str(FCS_SANDBOX2 / "pixi.toml"), "--locked", "-e",
                 "ros", "python", str(Path(__file__).resolve()), "fly", "--out", str(out),
                 "--setting", setting.name, "--build", str(build)],
                cwd=build, env=env, stdout=log, stderr=subprocess.STDOUT,
                check=False).returncode
        shutil.rmtree(build, ignore_errors=True)
        print(f"{setting.name}: exit {code}, {time.perf_counter() - began:.0f} s", flush=True)
        return code

    with ThreadPoolExecutor(workers) as pool:
        return sum(code != 0 for code in pool.map(one, settings))


def table(out: Path) -> dict[str, Any]:
    """The judgement of each setting with all its flights, the choice, and the text table."""
    judged, rows = {}, {}
    for s in SETTINGS:
        if missing(out, s):
            continue
        rows[s.name] = {(lag, flight): json.loads(file_of(out, s, lag, flight).read_text())
                        for lag in LAGS for flight in FLIGHTS}
        judged[s.name] = judge(rows[s.name])
    chosen = choose(judged, TODAY.name) if len(judged) == len(SETTINGS) else None
    print(f"{len(judged)} of {len(SETTINGS)} settings flown, "
          f"{sum(j['good'] for j in judged.values())} good; the rule takes: "
          f"{chosen if len(judged) == len(SETTINGS) else '(not all settings are flown)'}")
    print("error: mean height error of height and turn6, mm, at real lag 0.5 / 1 / 2 and at the "
          "worst; speeds: sum of the angle speeds, deg/s.\nturn6: lowest height in the turn / in "
          "the 5 s after it, mm. t90, s, and overshoot, %: height, speed, turn in, turn out.\n"
          "These columns are at the real lag of the worst error; refused: all 12 flights.")
    for name, j in sorted(judged.items(), key=lambda item: (not item[1]["good"],
                                                            item[1]["error_mm"])):
        r, lag = rows[name], j["worst_lag"]
        turn = r[lag, "turn6"]
        steps = [r[lag, "height"]["step"], r[lag, "speed"]["step"], turn["step"],
                 turn.get("step_out")]
        low = [_text(turn[f"lowest_{when}_turn_mm"], 1) for when in ("in", "after")]
        text = " ".join(f"{_text(s['t90_s'], 2)}/{_text(s['overshoot_pct'], 1)}" for s in steps)
        by_lag = " ".join(f"{j['error_by_lag_mm'][k]:.3f}" for k in LAGS)
        print(f"{name:<16}{'good' if j['good'] else 'BAD ':<5} error {by_lag} | "
              f"{j['error_mm']:.3f} (lag {lag:g}) speeds {j['speed_sum_deg_s']:.3f} "
              f"turn6 {low[0]}/{low[1]} t90 {text} refused {sum(v['refused'] for v in r.values())}"
              f"{'  ' + '; '.join(j['why'][:3]) if j['why'] else ''}")
    return {"chosen": chosen, "today": TODAY.name, "judged": judged}


def _text(value: float | None, digits: int) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("what", choices=("run", "fly", "table"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--setting", action="append", choices=[s.name for s in SETTINGS])
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--build", type=Path, help="the build folder of acados (fly)")
    a = parser.parse_args(argv)
    out = a.out.resolve()
    settings = [s for s in SETTINGS if a.setting is None or s.name in a.setting]
    if a.what == "run":
        return min(run(out, settings, a.workers), 1)
    if a.what == "fly":
        if a.build is None or len(settings) != 1:
            parser.error("fly takes one --setting and a --build")
        fly(out, settings[0], a.build.resolve())
        return 0
    result = table(out)
    (out / "table.json").write_text(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
