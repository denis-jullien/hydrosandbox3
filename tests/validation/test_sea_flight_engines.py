"""F2 of plan C of stage 6: the two engines fly the same in a sea.

The test boat (the reference boat of `boat_craft`, `free_surface="none"`, no tables) flies 2 s
(400 steps at dt 5 ms) in a regular sea on the Warp engine and on the reference engine. Each
engine has its own trim. The two flights have the same controller and the same gains: the
literals `PROTOTYPE` of `tests/sim/test_flight_control.py` (ruling C11), so that the key of the
stored reference flight does not hold a value of the GPU. The thrust is the stand-in
`sim.thrust_of(trim)` from outside. The reference flight is a stored result (`tests/oracle.py`),
but the tier `test-reference` runs with `--oracle live` (it reads and writes no stored result):
there the reference flight is computed in each run, about 358 s (measured in task 5). The stored
result serves only a run by hand with the default `--oracle stored` (the test took 2.1 s with a
warm store, measured in task 5).
The Warp flight in calm water is the same flight with no `sea=`.

Marks: `validation_slow` (a band of the flow solver), `reference_slow` (the reference trim takes
139 s and the 400 reference steps about 210 s, measured in the spike), `gpu`."""

import hashlib
import math
from pathlib import Path

import flight_craft
import numpy as np
import pytest
import trim_craft
from flight_craft import Gains, Loop, pitch_and_roll_loops, pitch_step
from oracle import stored
from sim.test_flight_control import PROTOTYPE
from trim_craft import boat_craft, solve

import hydrosandbox as hs

pytestmark = [pytest.mark.validation_slow, pytest.mark.reference_slow]

SEA = hs.Sea.regular(height_m=0.1, period_s=2.5, from_deg=0.0)
STEPS = 400  # 2 s at dt 5 ms (spec section 8, F2)
ENGINE_BAND = 1e-5  # the present twin band of the free flight
SEA_MOVES = 0.05  # m/s of heave; measured in the spike: 0.094

FL = hs.flight
VELOCITIES = (FL.surge, FL.sway, FL.heave, FL.roll_rate, FL.pitch_rate, FL.yaw_rate)


def _gains(values: tuple[float, ...]) -> Gains:
    """The `Gains` of the six `values`: kp, kd and the sign of the pitch loop, then of the roll
    loop. The controller does not read `authority`."""
    pitch_kp, pitch_kd, pitch_sign, roll_kp, roll_kd, roll_sign = values
    return Gains(Loop(pitch_kp, pitch_kd, pitch_sign, authority=math.nan),
                 Loop(roll_kp, roll_kd, roll_sign, authority=math.nan))


def _fly(engine: str, with_sea: bool, steps: int, *gains: float) -> tuple[np.ndarray, tuple]:
    """The flight of `steps` steps on `engine`: the six body velocities of each step (steps, 6)
    and the health lines of each step. `gains` are the arguments of the key of the stored result
    (kp, kd and the sign of the pitch loop, then of the roll loop): the loops are made from them
    (`_gains`), so the key holds each value that the flight reads."""
    boat = boat_craft(engine=engine)  # pyright: ignore[reportArgumentType]
    trim = solve(boat).trim
    sim = boat.sim
    controller = pitch_and_roll_loops(_gains(gains), boat.craft, sim.command(trim),
                                      pitch_step(trim))
    push = sim.thrust_of(trim)
    state = sim.state(trim)
    rows, lines = [], []
    for _ in range(steps):
        command = controller(state)
        out = (sim.advance(state, command, outside=push, sea=SEA) if with_sea
               else sim.advance(state, command, outside=push))
        assert out.stepped and not state.faulted, out.health
        rows.append([out[key] for key in VELOCITIES])
        lines.append(out.health)
    return np.array(rows), tuple(lines)


def _helpers_digest() -> str:
    """The sha256 of the bytes of `tests/trim_craft.py` and `tests/flight_craft.py`, in this
    order."""
    both = hashlib.sha256()
    for module in (trim_craft, flight_craft):
        both.update(Path(str(module.__file__)).read_bytes())
    return both.hexdigest()


@stored
def _reference_flight(steps: int, helpers_digest: str, *gains: float) -> tuple[np.ndarray, tuple]:
    """The reference flight in the sea (kept in the store). `gains` is part of the key.
    `helpers_digest` is not used in the body: the flight reads `tests/trim_craft.py` and
    `tests/flight_craft.py`, which are not in `KEY_PATHS` of `tests/oracle.py`, so their digest is
    an argument and a change of one of them makes this flight again."""
    del helpers_digest
    return _fly("reference", True, steps, *gains)


def _new_lines(flight: tuple[np.ndarray, tuple]) -> set[str]:
    """The new lines of a flight. A "new line" is a health line of a step that is not one of the
    lines that each `Outputs` of that simulator gets: the build and solve lines, which are there
    before the first step. Here these are the lines of the first step of the same flight (a
    sea line at the first step is then not counted: the probe of this task found no line at all
    on both engines)."""
    standing = set(flight[1][0])
    return {line for step in flight[1] for line in step} - standing


@pytest.mark.gpu
def test_f2_the_two_engines_fly_the_same_in_a_sea(gpu):
    gains = tuple(v for name in ("pitch", "roll") for v in PROTOTYPE[name])  # kp, kd, sign
    reference = _reference_flight(STEPS, _helpers_digest(), *gains)
    warp = _fly("warp", True, STEPS, *gains)
    warp_calm = _fly("warp", False, STEPS, *gains)
    difference = np.abs(warp[0] - reference[0])
    at = np.unravel_index(np.argmax(difference), difference.shape)
    heave = float(np.abs(warp[0][:, 2] - warp_calm[0][:, 2]).max())
    new = {"warp": _new_lines(warp), "reference": _new_lines(reference),
           "warp calm": _new_lines(warp_calm)}
    print(f"F2 largest difference {difference.max():.3e} at step {at[0]}, column {at[1]}; "
          f"at step 100 {difference[100].max():.3e}; heave change by the sea {heave:.4f} m/s; "
          f"new lines {({k: len(v) for k, v in new.items()})}")
    assert np.abs(warp[0] - reference[0]).max() <= ENGINE_BAND
    assert np.abs(warp[0][:, 2] - warp_calm[0][:, 2]).max() >= SEA_MOVES
    assert new == {"warp": set(), "reference": set(), "warp calm": set()}  # no new line
