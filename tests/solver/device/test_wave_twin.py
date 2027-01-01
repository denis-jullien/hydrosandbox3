# tests/solver/device/test_wave_twin.py
"""The wave part of the free surface on the device (free-surface design 5.5 and 7; stage 5 plan
task 11) against the reference wave part (`solver.reference.waves`, task 10): check I4 (the
twin within `RUN_BAND`: captive with no tables, with the lift factors of part A and with part B
"coupled", the section drag too; a march of 20 steps and a march with the free wake), the health
lines of the wave part (the low speed, the depth floor, the clamped reads), and the table on the
device: one `DeviceTable` for each table key while an engine holds it, gone after the last one. The
reference results are kept by `tests/oracle.py` (`stored`).

The MiniPOC at 6 m/s at the ride height of `test_cut_twin`: roll 5 degrees and pitch 2 degrees
(the incidence, given as pitch: the earth velocity is level, decision D3), the plane `ABOVE_M`
above the shallowest rest ring corner, so the plane crosses the struts and the foils stay under
it. The tests read the coarse table of `tests/data` (`pytest_configure`).
"""

from __future__ import annotations

import dataclasses
import functools
import math

import numpy as np
import pytest
from built_crafts import typed_tables
from numpy.typing import NDArray
from oracle import stored

from hydrosandbox.health import texts
from hydrosandbox.sim.engines import EngineRun, ReferenceEngine
from hydrosandbox.sim.simulator import STRAIGHT_WAKE_SPANS, largest_span_m
from hydrosandbox.solver import wave_table
from hydrosandbox.solver.device import runtime
from hydrosandbox.solver.device.compare import RESIDUAL_BAND, RUN_BAND
from hydrosandbox.solver.device.step import (
    SOLVE_RESIDUAL_KIND,
    DeviceEngine,
    DeviceMarchOutput,
    DeviceStepOutput,
)
from hydrosandbox.solver.device.surface import device_table, wave_arrays
from hydrosandbox.solver.drag_tables import strip_tables
from hydrosandbox.solver.lift_tables import strip_lift
from hydrosandbox.solver.reference import waves
from hydrosandbox.solver.reference.march import MarchInput, MarchOutput, march
from hydrosandbox.solver.reference.step import FlowSettings
from hydrosandbox.solver.surface import (
    PRECONDITIONER_LINE,
    PRECONDITIONER_MADE_AGAIN_KIND,
    Pose,
    depth,
    pose_of,
)

from .cases import craft
from .runs import without_device_lines

SPEED_MS = 6.0
ROLL = math.radians(5.0)
PITCH = math.radians(2.0)
ABOVE_M = 0.15
"""The height of the shallowest rest ring corner (the strut tops) above the plane."""
STEPS = 20
FREE_STEPS = 10
"""The steps of the march with the free wake (final fix wave, item 6): short, so that a cold
run of the reference stays near the time rule."""


@functools.cache
def _setup(min_speed_ms: float | None = None) -> waves.WaveSetup:
    """The coarse table and the lowest speed of k0: `min_speed_ms`, or that of the MiniPOC
    (plan ruling P4) with None."""
    _, _, lay, _ = craft("minipoc")
    table = wave_table.load(wave_table.DEFAULT_FILE)
    low = waves.min_speed_of(lay, table.grid) if min_speed_ms is None else min_speed_ms
    return waves.WaveSetup(table, low)


def _settings(min_speed_ms: float | None = None, lift: str = "lattice",
              free_wake_m: float | None = None) -> FlowSettings:
    """The settings of the MiniPOC with the wave part. `lift` `"factors"` or `"coupled"`: with
    the frozen section tables of the MiniPOC and its lift record (part A; part B too with
    `"coupled"`, 2 passes, the default of `Solve.lift_passes`), as `test_cut_twin`. `free_wake_m`:
    the free wake of design 19.31 (None: none)."""
    vessel, mesh, lay, settings = craft("minipoc")
    settings = dataclasses.replace(settings, free_surface="wave", wave=_setup(min_speed_ms),
                                   free_wake_m=free_wake_m)
    if lift == "lattice":
        return settings
    solve = dataclasses.replace(mesh.solve, tables=typed_tables("minipoc"),
                                density_kgm3=settings.density_kgm3, wake_core=settings.wake_core)
    found, _ = strip_tables(vessel, lay, solve)
    record, _ = strip_lift(vessel, lay, solve, found)
    assert record is not None and record.mode == "factors"
    if lift == "coupled":
        record = dataclasses.replace(record, mode="coupled", passes=2)
    return dataclasses.replace(settings, tables=found, lift=record)


def _nu(speed_ms: float = SPEED_MS, sway_ms: float = 0.0) -> NDArray[np.float64]:
    """The body velocities of the earth velocity `(speed_ms, sway_ms, 0)` at the roll and the
    pitch of the ride (`R^T` of `fossen2011` Eq. 2.18 with no yaw): its NED z is 0 (D3)."""
    cp, sp = math.cos(PITCH), math.sin(PITCH)
    cr, sr = math.cos(ROLL), math.sin(ROLL)
    rotation = np.array([[cp, sp * sr, sp * cr], [0.0, cr, -sr], [-sp, cp * sr, cp * cr]])
    return np.concatenate((rotation.T @ np.array([speed_ms, sway_ms, 0.0]), np.zeros(3)))


def _pose(above_m: float = ABOVE_M) -> Pose:
    """The pose with the shallowest rest ring corner `above_m` above the plane."""
    _, _, lay, _ = craft("minipoc")
    least = float(np.min(depth(pose_of(0.0, ROLL, PITCH), lay.geometry({}).corners)))
    return pose_of(least + above_m, ROLL, PITCH)


@functools.cache
def _engine(min_speed_ms: float | None = None, lift: str = "lattice",
            free_wake_m: float | None = None) -> DeviceEngine:
    _, mesh, lay, _ = craft("minipoc")
    solve = mesh.solve
    return DeviceEngine(lay, _settings(min_speed_ms, lift, free_wake_m),
                        solve.speed_range_ms[0], solve.reference_speed_ms, runtime.start(None),
                        straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))


def _reference(free_surface: str = "wave", min_speed_ms: float | None = None,
               lift: str = "lattice") -> ReferenceEngine:
    _, mesh, lay, base = craft("minipoc")
    config = dataclasses.replace(mesh.solve, density_kgm3=base.density_kgm3,
                                 wake_core=base.wake_core, free_surface=free_surface)
    settings = (_settings(min_speed_ms, lift) if free_surface == "wave"
                else dataclasses.replace(base, free_surface=free_surface))
    return ReferenceEngine(lay, config, settings, largest_span_m(lay))


@stored
def _reference_captive(free_surface: str, lift: str) -> EngineRun:
    """The reference captive case at the ride pose (`tests/oracle.py` keeps it: its inputs are
    the frozen MiniPOC and tables, and the coarse wave table of `KEY_PATHS`)."""
    return _reference(free_surface, lift=lift).captive(_nu(), {}, pose=_pose())


MARCHES = {"march_20_steps": (STEPS, None), "march_free_wake": (FREE_STEPS, 0.0)}
"""The marches of I4: `(steps, free_wake_m)`. `"march_free_wake"` has the free wake of design
19.31 behind the aftmost trailing edge."""


@stored
def _reference_march(name: str) -> MarchOutput:
    """The reference march `MARCHES[name]` at the ride pose (kept by `tests/oracle.py`)."""
    _, _, lay, _ = craft("minipoc")
    steps, free_wake_m = MARCHES[name]
    nu = np.tile(_nu(), (steps, 1))
    return march(lay, MarchInput(nu, tuple({} for _ in range(steps)), None,
                                 poses=(_pose(),) * steps), _settings(free_wake_m=free_wake_m))


@functools.cache
def _device_march(name: str) -> DeviceMarchOutput:
    steps, free_wake_m = MARCHES[name]
    return _engine(free_wake_m=free_wake_m).march(np.tile(_nu(), (steps, 1)), [{}] * steps,
                                                  poses=[_pose()] * steps)


def _errors(device: NDArray[np.float64], reference: NDArray[np.float64]) -> tuple[float, float]:
    """The largest force and moment difference of the parts over the largest part force and
    moment magnitude of the reference (`runs.run_errors`)."""
    force = np.abs(device[..., :3] - reference[..., :3]).max()
    moment = np.abs(device[..., 3:] - reference[..., 3:]).max()
    return (float(force) / float(np.linalg.norm(reference[..., :3], axis=-1).max()),
            float(moment) / float(np.linalg.norm(reference[..., 3:], axis=-1).max()))


# 1. Check I4: the twin of the reference.


@pytest.mark.gpu
@pytest.mark.parametrize("case", ["captive", "captive_factors", "captive_coupled",
                                  "march_20_steps", "march_free_wake"])
def test_i4_wave_twin(gpu, case):
    if case.startswith("captive"):
        lift = {"captive": "lattice", "captive_factors": "factors",
                "captive_coupled": "coupled"}[case]
        reference = _reference_captive("wave", lift)
        device = _engine(lift=lift).captive(_nu(), {}, pose=_pose())
        force, moment = _errors(device.part_wrench, reference.part_wrench)
        print(f"I4 {case}: force {force:.2e}, moment {moment:.2e}, residual "
              f"{device.residual:.2e}, solve runs {device.solve_runs}")
        if lift == "lattice":
            # The wave part acts at this pose: it moves the loads of the reference far more
            # than the band (so a device with no wave part cannot pass).
            image = _reference_captive("image", "lattice")
            acts = _errors(reference.part_wrench, image.part_wrench)
            print(f"wave against image (reference) force {acts[0]:.2e}, moment {acts[1]:.2e}")
            assert min(acts) > 10.0 * RUN_BAND, acts
        else:
            # The section drag of the strips (factors: part A; coupled: part B too).
            assert device.drag is not None and reference.drag is not None
            drag = _errors(device.drag.part_wrench, reference.drag.part_wrench)
            print(f"drag: force {drag[0]:.2e}, moment {drag[1]:.2e}")
            assert drag[0] <= RUN_BAND, drag
            assert drag[1] <= RUN_BAND, drag
        assert texts(without_device_lines(device.health_lines), steps=False) == texts(
            reference.health_lines, steps=False)
    else:
        reference, device = _reference_march(case), _device_march(case)
        assert len(device.time_s) == MARCHES[case][0]
        force, moment = _errors(device.part_wrench, reference.part_wrench)
        print(f"I4 {case}: force {force:.2e}, moment {moment:.2e}, largest residual "
              f"{device.residual.max():.2e}")
        assert without_device_lines(device.health_lines) == reference.health_lines
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment


@pytest.mark.gpu
def test_the_march_reads_the_circulation_of_the_step_before(gpu):
    # One step from a state with the steady circulation (plan ruling P7) and one from rest: the
    # wave part of the right side reads the circulation of the state, so the two steps differ;
    # each is the twin of the reference step from the same state.
    from hydrosandbox.solver.reference.step import FlowState

    _, _, lay, _ = craft("minipoc")
    seed = _reference_captive("wave", "lattice").gamma
    engine = _engine()
    for gamma in (None, seed):
        state = FlowState.start(lay)
        if gamma is not None:
            state.gamma = np.array(gamma, dtype=np.float64)
        reference = march(lay, MarchInput(_nu()[None, :], ({},), None, poses=(_pose(),)),
                          _settings(), state=state)
        device = engine.march(_nu()[None, :], [{}], poses=[_pose()],
                              state=engine.new_state(gamma=gamma))
        force, moment = _errors(device.part_wrench, reference.part_wrench)
        print(f"one step from {'rest' if gamma is None else 'the steady state'}: force "
              f"{force:.2e}, moment {moment:.2e}")
        assert force <= RUN_BAND, force
        assert moment <= RUN_BAND, moment
    rest = engine.march(_nu()[None, :], [{}], poses=[_pose()])
    seeded = engine.march(_nu()[None, :], [{}], poses=[_pose()],
                          state=engine.new_state(gamma=seed))
    assert not np.array_equal(rest.part_wrench, seeded.part_wrench)


@pytest.mark.gpu
def test_a_crossing_march_with_the_wave_part_and_coupled_lift_runs_again_with_no_trace(
        gpu, monkeypatch, no_early_blocks):
    # Final review of stage 5 decisions, item 3: the tests of the rebuild on a missed band
    # (decision D-a) in `test_cut_twin` use "image" only. The crossing march of
    # `test_cut_twin` with "wave" and lift "coupled" (part B): each step ends in RESIDUAL_BAND,
    # with no residual line, and some steps run again. The first step that runs again gives the
    # bits of one run of a copy of the state taken before that step, with the preconditioner,
    # the dry set and the place that the repair left in the state: the same loads, device
    # arrays and `lift_incidence`. Measured 2026-12-10 (host `part_inverse` for a repair):
    # rebuilds at steps 11 and 13, worst residual 2.3e-6. With the device repair (2026-12-13):
    # rebuilds at step 11, worst residual 2.2e-6. With one
    # block for each part and 8 iterations (2027-01-01) no step misses the band of 1e-5, so the
    # band of the hold is 1e-6 here, patched before the build (the graph keeps it).
    from hydrosandbox.solver.device import step

    from .test_cut_twin import CROSS_STEPS, _crossing, _rebuilt_steps

    monkeypatch.setattr(step, "RESIDUAL_BAND", 1e-6)
    engine, lay = _engine.__wrapped__(lift="coupled"), craft("minipoc")[2]
    poses, nus = _crossing()
    device = engine.march(nus, [{}] * CROSS_STEPS, poses=poses)
    rebuilt = _rebuilt_steps(device.health_lines)
    print(f"wave coupled crossing: worst residual {device.residual.max():.1e}, rebuilds "
          f"{rebuilt}")
    assert np.all(np.isfinite(device.part_wrench))
    assert np.all(device.residual <= RESIDUAL_BAND), device.residual
    assert SOLVE_RESIDUAL_KIND not in [line.kind for line in device.health_lines]
    assert rebuilt, device.health_lines

    at = rebuilt[0]
    state = engine.new_state()
    engine.march(nus[:at], [{}] * at, state=state, poses=poses[:at])
    # `again`: the state marched to the first step that runs again, then that step. `once`: a
    # copy of the state taken BEFORE that step, with the preconditioner, the dry set and the
    # place that the repair left in the state; its step runs one time.
    before = state.copy()
    again = engine.step(state, nus[at], {}, pose=poses[at])
    before.preconditioner = state.preconditioner
    before.preconditioner_dry = state.preconditioner_dry
    before.preconditioned_at = state.preconditioned_at
    once = engine.step(before, nus[at], {}, pose=poses[at])
    assert isinstance(again, DeviceStepOutput) and isinstance(once, DeviceStepOutput)
    assert [line.text for line in again.health_lines
            if line.kind == PRECONDITIONER_MADE_AGAIN_KIND] == [PRECONDITIONER_LINE]
    assert PRECONDITIONER_MADE_AGAIN_KIND not in [line.kind for line in once.health_lines]
    assert tuple(line for line in again.health_lines
                 if line.kind != PRECONDITIONER_MADE_AGAIN_KIND) == once.health_lines
    assert again.blocks_made >= len(lay.part_names) and once.blocks_made == 0
    assert again.lift_incidence is not None and once.lift_incidence is not None
    for name in ("part_wrench", "strip_force_n", "strip_moment_nm", "flap_moment_nm",
                 "lift_incidence"):
        assert getattr(again, name).tobytes() == getattr(once, name).tobytes(), name
    assert again.residual == once.residual
    live, copy = engine.state_values(state), engine.state_values(before)
    assert live.keys() == copy.keys() and "lift_incidence" in live
    for name in live:
        assert live[name].tobytes() == copy[name].tobytes(), name
    # The step `once` put no new object in `before`.
    assert before.preconditioner is state.preconditioner
    assert before.preconditioner_dry is state.preconditioner_dry
    assert before.preconditioned_at is state.preconditioned_at


# 2. The health lines of the wave part.


SHALLOW_M = 5e-4
"""The depth of the shallowest corner of a foil in the case of the depth floor."""


def _shallow_pose() -> Pose:
    """The pose that puts the shallowest ring corner of a foil (a part that is not a strut)
    `SHALLOW_M` under the plane: some sources and receivers are above the depth floor of 1 mm."""
    _, _, lay, _ = craft("minipoc")
    foil = ~np.asarray(lay.strut_parts)[lay.ring_part]
    corners = lay.geometry({}).corners[foil]
    least = float(np.min(depth(pose_of(0.0, ROLL, PITCH), corners)))
    return pose_of(least - SHALLOW_M, ROLL, PITCH)


@pytest.mark.gpu
def test_the_lines_of_the_wave_part_are_those_of_the_reference(gpu):
    # A captive case at 2 m/s with a sideslip of 45 degrees and the lowest speed of k0 at 2.2
    # m/s: the low-speed line, and pairs out of the range of the table (the craft turned in the
    # frame of `morch1992`) give the clamped line; the shallow foil gives the depth floor line.
    # The counts are integers: the two engines give the same lines. The loads of this case are
    # outside the linear model (a foil at the plane): not compared. The table of `U_LOW_MS`
    # 2.0 m/s holds every pair of this case at 2.5 m/s (no clamped line); at 2.2 m/s 8920 reads
    # clamp.
    low = 2.2
    nu = _nu(2.0 / math.sqrt(2.0), 2.0 / math.sqrt(2.0))
    reference = _reference(min_speed_ms=low).captive(nu, {}, pose=_shallow_pose())
    device = _engine(low).captive(nu, {}, pose=_shallow_pose())
    print(f"reference {list(reference.health_lines)}; device {list(device.health_lines)}")
    # One line of each kind, read by its kind; the words typed here are the guard of the words of
    # the three templates (rows A14 to A16 of design 19.46: no gate case makes them).
    (speed,) = [line for line in reference.health_lines if line.kind == waves.WAVE_LOW_SPEED_KIND]
    (floor,) = [line for line in reference.health_lines
                if line.kind == waves.WAVE_DEPTH_FLOOR_KIND]
    (end,) = [line for line in reference.health_lines if line.kind == waves.WAVE_TABLE_END_KIND]
    assert speed.text == ("wave part: the horizontal speed is below wave_min_speed_ms=2.2 m/s; "
                          "k0 uses that speed (plan ruling P4)")
    assert floor.number is not None and floor.number > 0
    assert floor.text == (f"wave part: {int(floor.number)} sources or receivers above the depth "
                          "floor of 1 mm took the floor (morch1992 §2.5)")
    assert end.number is not None and end.number > 0
    assert end.text == (f"wave part: {int(end.number)} table reads were outside the range of the "
                        "wave table and were read at its end (free-surface design 5.5)")
    assert texts(without_device_lines(device.health_lines), steps=False) == texts(
        reference.health_lines, steps=False)
    assert np.all(np.isfinite(device.part_wrench))


# 3. The table on the device.


@pytest.mark.gpu
def test_table_loaded_once_per_process(gpu):
    # Two loads of the table file (two `WaveTable` objects of one key) and two builds of the
    # arrays of the wave part give one device table: the full table is 626 MB.
    _, _, lay, _ = craft("minipoc")
    first = wave_table.load(wave_table.DEFAULT_FILE)
    second = wave_table.load(wave_table.DEFAULT_FILE)
    assert first is not second and first.key == second.key
    device = runtime.start(None)
    one = wave_arrays(lay, waves.WaveSetup(first, 3.0), device)
    two = wave_arrays(lay, waves.WaveSetup(second, 4.0), device)
    assert one.table is two.table
    assert device_table(first, device) is one.table
    made = _engine()._wave  # pyright: ignore[reportPrivateUsage]
    assert made is not None and made.table is one.table
    # The layout of the device arrays: node by node with b last, the first four functions in
    # the vec4 array, the fifth in the fp32 array; 20 B a node.
    quad, last = one.table.quad.numpy(), one.table.last.numpy()
    a, b, z = 3, 2, 1
    na, nb, nz = first.grid.shape
    node = (a * nz + z) * nb + b
    assert np.array_equal(quad[node], first.values[:4, a, b, z])
    assert last[node] == first.values[4, a, b, z]
    assert quad.shape == (na * nb * nz, 4) and last.shape == (na * nb * nz,)
    assert one.table.quad.ptr is not None and one.table.quad.ptr % 16 == 0


@pytest.mark.gpu
def test_the_device_table_goes_with_the_last_engine(gpu):
    # Final fix wave, item 3: the cache of the device tables holds each table weakly. An engine
    # of a table with its own key (the module engines of this file keep the coarse key) makes
    # the entry; a captive case and a march use it; after the engine, its states and its runs
    # are deleted and collected, the entry is gone.
    import gc

    import warp as wp

    from hydrosandbox.solver.device import surface

    _, mesh, lay, _ = craft("minipoc")
    base = _setup()
    table = dataclasses.replace(base.table, key="release-test-" + base.table.key)
    settings = dataclasses.replace(_settings(), wave=waves.WaveSetup(table, base.min_speed_ms))
    device = runtime.start(None)
    engine = DeviceEngine(lay, settings, mesh.solve.speed_range_ms[0],
                          mesh.solve.reference_speed_ms, device,
                          straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))
    name = (table.key, str(wp.get_device(device)))
    assert name in surface._TABLES.tables  # pyright: ignore[reportPrivateUsage]
    captive = engine.captive(_nu(), {}, pose=_pose())
    state = engine.new_state()
    run = engine.march(np.tile(_nu(), (2, 1)), [{}] * 2, poses=[_pose()] * 2, state=state)
    assert np.all(np.isfinite(captive.part_wrench)) and len(run.time_s) == 2
    del engine, state, run, captive
    gc.collect()
    assert name not in surface._TABLES.tables  # pyright: ignore[reportPrivateUsage]


@pytest.mark.gpu
def test_a_simulator_lets_its_device_table_go(gpu):
    # Final fix wave, item 3, through the public calls: in a new process (the module engines of
    # this file keep the coarse key here), a Warp build with "wave", a captive case and a march;
    # after the simulator is deleted and collected, no device table is left.
    import subprocess
    import sys
    from pathlib import Path

    tests = Path(__file__).resolve().parents[2]
    code = ("import gc, sys\n"
            f"sys.path.insert(0, {str(tests)!r})\n"
            "from wave_fixture import use_coarse_table\n"
            "use_coarse_table()\n"
            "import hydrosandbox as hs\n"
            "from trim_craft import boat_craft, coarse_boat_solve\n"
            "from hydrosandbox.solver.device import surface\n"
            "boat = boat_craft(engine='warp', settings=coarse_boat_solve('wave'))\n"
            "pose = {hs.flight.height: 0.30, hs.flight.pitch: 0.0}\n"
            "boat.sim.captive(hs.Captive({hs.flight.surge: 6.0}, pose=pose))\n"
            "boat.sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.06,"
            " pose=pose))\n"
            "assert len(surface._TABLES.tables) == 1, dict(surface._TABLES.tables)\n"
            "del boat\n"
            "gc.collect()\n"
            "assert len(surface._TABLES.tables) == 0, dict(surface._TABLES.tables)\n")
    subprocess.run([sys.executable, "-c", code], check=True)
