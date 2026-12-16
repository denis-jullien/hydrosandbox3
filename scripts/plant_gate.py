"""The gates of the plant core with no ROS (ROS node design 5.1, 6 and 7; plan task 10).

    HS_STORE=<store> systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \
        pixi run [-e ros] python scripts/plant_gate.py <gate> [--out FILE] [...]

The run is the run file of the MiniPOC (`vessels/minipoc/plant.py`, it needs `HS_STORE`). The
ROS gates (real time, lockstep, the start of the three processes) are in
`ros/scripts/loop_gate.py`. Each gate writes its result as JSON to `--out`.

Seas (no source for a sea of the plant: the seas of earlier gates, so the numbers compare):

- `jonswap225`: `Sea.jonswap(0.3 m, 3 s, from 0 deg, seed 1)`, 225 components (the sea of the
  sensors time gate, sensors design 10.2).
- `gate450`: a wind sea (0.2 m, 2.5 s, from 0 deg) and a swell (0.1 m, 4 s, from 40 deg), seed 1,
  450 components (the gate case of the sea design, `docs/validation/sea_step_time.md`).
- `other450`: the same systems with seed 2. `gate450` and `other450` together have 900
  components, below `SEA_ROWS` (1024), so a fade between them is not refused.

Gates:

- `digest`: 480 steps through `Plant` (realtime, one command of the trim at the start) against
  480 calls of `sim.advance` with the command of the trim, from the same trim, in calm water and
  in each sea. The digest of a step holds the true state, the joint, flap and propeller values
  and each sample (all floats as hex). Result: the count of steps that differ.
- `time`: the wall time of `Plant.step()` and of `sim.advance` alone, the same free flight from
  the trim; 50 warm steps, then 480 timed steps; the median of each round; 3 rounds, the cases in
  turn (the method of the sensors time gate).
- `fade`: the cost of a step during a sea fade (design 5.1). Held (the six body velocities held,
  the method of `sea_step_time.md`): `sim.advance` with `gate450`, with the joined table of
  `gate450` and `other450` at half weight (one table of 900 components), and with the sea of
  `Fade(gate450, other450).at(t)` of each step (a new table in each step); and the time of
  `Fade.at` alone. Free: `Plant.step` of a plant with `gate450`, against a plant that starts a
  fade to `other450` at time 0, over the same steps.
- `flight [--sea NAME] [--warm]`: the closed loop of the core with no ROS (`Plant` in lockstep,
  `StandIn`, the answer of the trim controller in float32), 400 steps (2 s), in calm water or in
  the sea `NAME` from the start; with `--warm`, `Plant.warm()` before the first step (ruling
  P19). The true state of each step and each sample, as hex. Run it in each environment, or
  with and with no `--warm` in two processes, then `compare`.
- `compare A B`: the two `flight` files: bit equal, or the largest difference of each quantity.
- `load`: the wall time of one `load_run` of the run file in this process, and the Warp kernel
  cache folder (`WARP_CACHE_PATH` moves it).
- `reset`: 5 times: 50 steps, `Plant.reset()`, the command of the trim for the new epoch, then
  the wall time of `reset` and of the first 5 steps of the new epoch.
- `first-step [--warm]`: in a new process, the wall time of the first 5 steps of a new plant
  (realtime, the command of the trim); with `--warm`, after `Plant.warm()` (ruling P19), and
  the wall time of `warm`. Run each case in its own process: the first step of a process is
  the costly one.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import os
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RUN_FILE = ROOT / "vessels" / "minipoc" / "plant.py"
WARM, STEPS, ROUNDS = 50, 480, 3
FLIGHT_STEPS = 400  # 2 s at dt 5 ms (the length of gate d of the task)
FADE_S = 5.0  # the default `sea_fade_s` of `Plant` (no source)


def seas() -> dict[str, Any]:
    """The seas of the module docstring by name (None: calm water)."""
    import hydrosandbox as hs

    wind, swell = hs.WindSea(0.2, 2.5, from_deg=0.0), hs.Swell(0.1, 4.0, from_deg=40.0)
    made = {
        "calm": None,
        "jonswap225": hs.Sea.jonswap(significant_height_m=0.3, peak_period_s=3.0, from_deg=0.0,
                                     seed=1),
        "gate450": hs.Sea.of(wind, swell, seed=1),
        "other450": hs.Sea.of(wind, swell, seed=2),
    }
    for name, count in (("jonswap225", 225), ("gate450", 450), ("other450", 450)):
        if len(made[name]) != count:
            raise ValueError(f"the sea {name} has {len(made[name])} components, not {count}")
    return made


def _hex(value: Any) -> Any:
    """A value with each float as hex (exact), for a digest or a JSON file."""
    if isinstance(value, bool) or value is None or isinstance(value, int | str):
        return value
    if isinstance(value, float | np.floating):
        return float(value).hex()
    if isinstance(value, np.ndarray):
        return [_hex(v) for v in value.tolist()]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _hex(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, tuple | list):
        return [_hex(v) for v in value]
    name = getattr(value, "name", None)  # an enum (status) or a health kind
    if name is not None:
        return str(name)
    return repr(value)


def _sample(sample: Any) -> dict[str, Any]:
    return {"sensor": sample.sensor, "t_sample_s": _hex(sample.t_sample_s),
            "t_available_s": _hex(sample.t_available_s), "value": _hex(sample.value),
            "status": _hex(sample.status),
            "reason": None if sample.reason is None else sample.reason.name}


def _digest(position: Any, attitude: Any, velocities: Any, things: Any, samples: Any) -> str:
    values = (tuple(float(v) for v in position), tuple(float(v) for v in attitude),
              tuple(float(v) for v in velocities), tuple(float(v) for v in things),
              [_sample(s) for s in samples])
    return hashlib.sha256(json.dumps(_hex(values)).encode()).hexdigest()


def _state_digest(state: Any, things: tuple[Any, ...], samples: tuple[Any, ...]) -> str:
    import hydrosandbox as hs

    fl = hs.flight
    return _digest(state.position_m, state.attitude,
                   [state[q] for q in (fl.surge, fl.sway, fl.heave, fl.roll_rate, fl.pitch_rate,
                                       fl.yaw_rate)],
                   [state[h] for h in things], samples)


def _record_digest(record: Any, things: tuple[str, ...], samples: tuple[Any, ...]) -> str:
    t = record.truth
    return _digest(t.position_ned_m, t.quaternion_wxyz, (*t.velocity_body_ms, *t.rate_body_rads),
                   [record.actuators[name] for name in things], samples)


def _things(sim: Any) -> tuple[Any, ...]:
    import hydrosandbox as hs

    return tuple(t.speed if isinstance(t, hs.Propeller) else t.angle for t in sim.craft.things())


def _trim_message(sim: Any, trim: Any) -> Any:
    from hydrosandbox.plant import CommandMessage

    command = sim.command(trim)
    return CommandMessage(0.0, 0, 0, -1, tuple(c.name for c in command.values),
                          tuple(float(v) for v in command.values.values()))


def _plant(run: Any, sea: Any = None, **options: Any) -> Any:
    """A plant of `run` with `sea` at the start, given the command of the trim (realtime)."""
    from hydrosandbox.plant import Plant

    plant = Plant(dataclasses.replace(run, sea=sea), **options)
    refusal = plant.offer(_trim_message(run.simulator, run.trim))
    if refusal is not None:
        raise RuntimeError(f"the command of the trim was refused: {refusal}")
    return plant


def gate_digest(run: Any) -> dict[str, Any]:
    sim, trim = run.simulator, run.trim
    things = _things(sim)
    names = tuple(str(h) for h in things)
    result: dict[str, Any] = {}
    for name, sea in seas().items():
        if name == "other450":
            continue
        plant = _plant(run, sea)
        state, command = sim.state(trim), sim.command(trim)
        differ, faults = 0, 0
        for _ in range(STEPS):
            record = plant.step()
            out = sim.advance(state, command, sea=sea)
            faults += (not out.stepped) + ("faulted" in record.notes)
            differ += (_record_digest(record, names, record.samples)
                       != _state_digest(state, things, out.samples))
        result[name] = {"steps": STEPS, "differ": differ, "faults": faults,
                        "samples_last_step": len(plant.record.samples)}
        if name == "calm":
            # The control: the same plant flight against `sim.advance` with the first control
            # of the command + 1e-12 (rad or rev/s): the digest must see the change.
            plant = _plant(run, sea)
            first = next(iter(command.values))
            moved = command.with_(first, command[first] + 1e-12)
            state = sim.state(trim)
            control = 0
            for _ in range(STEPS):
                record = plant.step()
                sim.advance(state, moved, sea=sea)
                control += (_record_digest(record, names, ())
                            != _state_digest(state, things, ()))
            result["control: calm, command + 1e-12"] = {"steps": STEPS, "differ": control}
        print(f"digest {name}: {differ} of {STEPS} differ, faults {faults}", flush=True)
    return result


def _timed(step: Callable[[], Any]) -> float:
    for _ in range(WARM):
        step()
    wall = []
    for _ in range(STEPS):
        started = time.perf_counter()
        step()
        wall.append(1e6 * (time.perf_counter() - started))
    return float(np.median(wall))


def gate_time(run: Any) -> dict[str, Any]:
    sim, trim = run.simulator, run.trim
    medians: dict[str, list[float]] = {}
    for r in range(ROUNDS):
        for name, sea in seas().items():
            if name == "other450":
                continue
            plant = _plant(run, sea)
            medians.setdefault(f"Plant.step {name}", []).append(_timed(plant.step))
            state, command = sim.state(trim), sim.command(trim)
            medians.setdefault(f"sim.advance {name}", []).append(
                _timed(lambda s=state, c=command, e=sea: sim.advance(s, c, sea=e)))
            print(f"time round {r} {name}: Plant.step "
                  f"{medians[f'Plant.step {name}'][-1]:.1f} us, sim.advance "
                  f"{medians[f'sim.advance {name}'][-1]:.1f} us", flush=True)
    return _medians(medians)


def _medians(medians: dict[str, list[float]]) -> dict[str, Any]:
    return {k: {"medians_us": v, "median_us": statistics.median(v), "spread_us": max(v) - min(v)}
            for k, v in medians.items()}


def gate_fade(run: Any) -> dict[str, Any]:
    import hydrosandbox as hs
    from hydrosandbox.plant import Fade, joined

    sim, trim = run.simulator, run.trim
    fl = hs.flight
    held = (fl.surge, fl.sway, fl.heave, fl.roll_rate, fl.pitch_rate, fl.yaw_rate)
    all_seas = seas()
    a, b = all_seas["gate450"], all_seas["other450"]
    half = joined(((a, 0.5), (b, 0.5)))
    medians: dict[str, list[float]] = {}
    for r in range(ROUNDS):
        for name, sea_of in (("held gate450", lambda t: a),
                             ("held joined 900, one table", lambda t: half),
                             ("held fade gate450 to other450", Fade(a, b, 0.0, FADE_S).at)):
            state, command = sim.state(trim, held=held), sim.command(trim)
            medians.setdefault(name, []).append(_timed(
                lambda s=state, c=command, f=sea_of: sim.advance(s, c, sea=f(s.time_s))))
        fade = Fade(a, b, 0.0, FADE_S)
        clock = iter(range(10**9))
        medians.setdefault("Fade.at alone", []).append(
            _timed(lambda f=fade, c=clock: f.at(next(c) * sim.solve.dt_s)))
        plain = _plant(run, a)
        medians.setdefault("free Plant.step gate450", []).append(_timed(plain.step))
        fading = _plant(run, a)
        refusal = fading.set_sea(b)
        if refusal is not None:
            raise RuntimeError(f"the fade was refused: {refusal}")
        medians.setdefault("free Plant.step fade gate450 to other450", []).append(
            _timed(fading.step))
        print(f"fade round {r}: " + ", ".join(f"{k} {v[-1]:.1f} us" for k, v in medians.items()),
              flush=True)
    return _medians(medians)


def gate_flight(run: Any, sea: str | None = None, warm: bool = False) -> dict[str, Any]:
    import warp as wp

    from hydrosandbox.plant import Plant, StandIn

    if sea is not None:
        run = dataclasses.replace(run, sea=seas()[sea])
    plant, standin = Plant(run, lockstep=True), StandIn(run)
    if warm:
        plant.warm()
    message = _trim_message(run.simulator, run.trim)
    trim = dict(zip(message.names, message.values, strict=True))
    u = [float(np.float32(trim[e.control] / e.scale)) for e in run.controls]
    record = plant.record
    truths, samples = [], []
    while record.step < FLIGHT_STEPS:
        state = standin.state_due(record)
        plant.offer(standin.command(record))
        if state is not None:
            standin.setpoint(state_seq=state.seq, u=u, n_u=len(run.controls), status=0,
                             now_s=record.time_s)
            plant.offer(standin.command(record))
        if not plant.ready():
            raise RuntimeError(f"the plant does not step at step {record.step}: {record.notes}")
        record = plant.step()
        t = record.truth
        truths.append(_hex((t.position_ned_m, t.quaternion_wxyz, t.velocity_body_ms,
                            t.rate_body_rads)))
        samples.extend(_sample(s) for s in record.samples)
    return {"python": sys.version.split()[0], "numpy": np.__version__,
            "warp": wp.config.version, "numba": _version("numba"), "steps": FLIGHT_STEPS,
            "sea": sea, "warm": warm, "truths": truths, "samples": samples}


def _version(name: str) -> str:
    from importlib.metadata import version

    return version(name)


def _unhex(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return float.fromhex(value)
        except ValueError:
            return value
    if isinstance(value, list):
        return [_unhex(v) for v in value]
    if isinstance(value, dict):
        return {k: _unhex(v) for k, v in value.items()}
    return value


def _leaves(value: Any, path: str = "") -> list[tuple[str, Any]]:
    if isinstance(value, dict):
        return [leaf for k, v in value.items() for leaf in _leaves(v, f"{path}.{k}")]
    if isinstance(value, list):
        return [leaf for i, v in enumerate(value) for leaf in _leaves(v, f"{path}[{i}]")]
    return [(path, value)]


TRUTH_PARTS = ("position_ned_m", "quaternion_wxyz", "velocity_body_ms", "rate_body_rads")


def compare(a_file: Path, b_file: Path) -> dict[str, Any]:
    a, b = (json.loads(f.read_text()) for f in (a_file, b_file))
    result: dict[str, Any] = {k: [a[k], b[k]] for k in ("python", "numpy", "warp", "numba")}
    result["truth_bit_equal"] = a["truths"] == b["truths"]
    result["samples_bit_equal"] = a["samples"] == b["samples"]
    largest: dict[str, float] = {}
    first: dict[str, int] = {}
    for step, (ta, tb) in enumerate(zip(a["truths"], b["truths"], strict=True), start=1):
        for part, va, vb in zip(TRUTH_PARTS, _unhex(ta), _unhex(tb), strict=True):
            d = max(abs(x - y) for x, y in zip(va, vb, strict=True))
            largest[part] = max(largest.get(part, 0.0), d)
            if d and part not in first:
                first[part] = step
    result["truth_largest_difference"] = largest
    result["truth_first_step_that_differs"] = first
    counts = {}
    for name in ("a", "b"):
        for s in (a if name == "a" else b)["samples"]:
            key = (name, s["sensor"], s["status"])
            counts[key] = counts.get(key, 0) + 1
    result["sample_counts"] = {f"{k[0]} {k[1]} {k[2]}": v for k, v in sorted(counts.items())}
    paired = {}
    if len(a["samples"]) == len(b["samples"]):
        for sa, sb in zip(a["samples"], b["samples"], strict=True):
            if (sa["sensor"], sa["status"]) != (sb["sensor"], sb["status"]):
                paired["status or order differs"] = paired.get("status or order differs", 0) + 1
                continue
            for (path, x), (_, y) in zip(_leaves(_unhex(sa)), _leaves(_unhex(sb)), strict=True):
                key = f"{sa['sensor']}{path}"
                if isinstance(x, float) and isinstance(y, float):
                    if math.isnan(x) and math.isnan(y):
                        continue
                    paired[key] = max(paired.get(key, 0.0), abs(x - y))
                elif x != y:
                    paired[key] = f"differs: {x!r} / {y!r}"
    else:
        paired["count differs"] = [len(a["samples"]), len(b["samples"])]
    result["sample_largest_difference"] = paired
    return result


def gate_reset(run: Any) -> dict[str, Any]:
    plant = _plant(run, None)
    message = _trim_message(run.simulator, run.trim)
    rows = []
    for _ in range(5):
        for _ in range(WARM):
            plant.step()
        started = time.perf_counter()
        record = plant.reset()
        reset_ms = 1e3 * (time.perf_counter() - started)
        refusal = plant.offer(dataclasses.replace(message, epoch=record.epoch))
        if refusal is not None:
            raise RuntimeError(f"the command of the trim was refused: {refusal}")
        first = []
        for _ in range(5):
            started = time.perf_counter()
            plant.step()
            first.append(1e3 * (time.perf_counter() - started))
        rows.append({"epoch": record.epoch, "reset_ms": reset_ms, "first_steps_ms": first})
        print(f"reset epoch {record.epoch}: reset {reset_ms:.1f} ms, first steps "
              + ", ".join(f"{v:.1f}" for v in first) + " ms", flush=True)
    return {"rows": rows}


def gate_first_step(run: Any, warm: bool) -> dict[str, Any]:
    plant = _plant(run, None)
    warm_ms = None
    if warm:
        started = time.perf_counter()
        plant.warm()
        warm_ms = 1e3 * (time.perf_counter() - started)
    first = []
    for _ in range(5):
        started = time.perf_counter()
        plant.step()
        first.append(1e3 * (time.perf_counter() - started))
    print(f"warm {warm}: warm step {warm_ms} ms, first steps "
          + ", ".join(f"{v:.2f}" for v in first) + " ms", flush=True)
    return {"warm": warm, "warm_ms": warm_ms, "first_steps_ms": first}


def gate_load() -> dict[str, Any]:
    started = time.perf_counter()
    import warp as wp

    from hydrosandbox.plant import load_run

    load_run(RUN_FILE)
    wall_s = time.perf_counter() - started
    return {"load_run_s": wall_s, "warp": wp.config.version,
            "kernel_cache_dir": wp.config.kernel_cache_dir,
            "WARP_CACHE_PATH": os.environ.get("WARP_CACHE_PATH")}


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("gate", choices=("digest", "time", "fade", "flight", "compare", "load",
                                     "reset", "first-step"))
    ap.add_argument("files", nargs="*", type=Path, help="compare: the two flight files")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--sea", choices=("jonswap225", "gate450", "other450"), default=None,
                    help="flight: the sea from the start (default: calm water)")
    ap.add_argument("--warm", action="store_true",
                    help="flight, first-step: Plant.warm() before the first step")
    a = ap.parse_args()
    if a.gate == "compare":
        result = compare(*a.files)
    elif a.gate == "load":
        result = gate_load()
    else:
        from hydrosandbox.plant import load_run

        run = load_run(RUN_FILE)
        if a.gate == "flight":
            result = gate_flight(run, a.sea, a.warm)
        elif a.gate == "first-step":
            result = gate_first_step(run, a.warm)
        else:
            result = {"digest": gate_digest, "time": gate_time, "fade": gate_fade,
                      "reset": gate_reset}[a.gate](run)
    text = json.dumps(result, indent=1)
    if a.out is not None:
        a.out.write_text(text)
    if a.gate != "flight":
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
