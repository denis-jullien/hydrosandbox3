# tests/solver/device/test_wave_twin.py
"""The wave part of the free surface on the device (free-surface design 5.5 and 7; stage 5 plan
task 11) against the reference wave part (`solver.reference.waves`, task 10): check I4 (the
twin, captive and march, within `RUN_BAND`), the health lines of the wave part (the low speed,
the depth floor, the clamped reads), and the table on the device one time in a process.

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
from numpy.typing import NDArray

from hydrosandbox.sim.engines import EngineRun, ReferenceEngine
from hydrosandbox.sim.simulator import STRAIGHT_WAKE_SPANS, largest_span_m
from hydrosandbox.solver import wave_table
from hydrosandbox.solver.device import runtime
from hydrosandbox.solver.device.compare import RUN_BAND
from hydrosandbox.solver.device.step import DeviceEngine, DeviceMarchOutput
from hydrosandbox.solver.device.surface import device_table, wave_arrays
from hydrosandbox.solver.reference import waves
from hydrosandbox.solver.reference.march import MarchInput, MarchOutput, march
from hydrosandbox.solver.reference.step import FlowSettings
from hydrosandbox.solver.surface import Pose, depth, pose_of

from .cases import craft
from .runs import without_device_lines

SPEED_MS = 6.0
ROLL = math.radians(5.0)
PITCH = math.radians(2.0)
ABOVE_M = 0.15
"""The height of the shallowest rest ring corner (the strut tops) above the plane."""
STEPS = 20


@functools.cache
def _setup(min_speed_ms: float | None = None) -> waves.WaveSetup:
    """The coarse table and the lowest speed of k0: `min_speed_ms`, or that of the MiniPOC
    (plan ruling P4) with None."""
    _, _, lay, _ = craft("minipoc")
    table = wave_table.load(wave_table.DEFAULT_FILE)
    low = waves.min_speed_of(lay, table.grid) if min_speed_ms is None else min_speed_ms
    return waves.WaveSetup(table, low)


def _settings(min_speed_ms: float | None = None) -> FlowSettings:
    _, _, _, settings = craft("minipoc")
    return dataclasses.replace(settings, free_surface="wave", wave=_setup(min_speed_ms))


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
def _engine(min_speed_ms: float | None = None) -> DeviceEngine:
    _, mesh, lay, _ = craft("minipoc")
    solve = mesh.solve
    return DeviceEngine(lay, _settings(min_speed_ms), solve.speed_range_ms[0],
                        solve.reference_speed_ms, runtime.start(None),
                        straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))


def _reference(free_surface: str = "wave", min_speed_ms: float | None = None
               ) -> ReferenceEngine:
    _, mesh, lay, base = craft("minipoc")
    config = dataclasses.replace(mesh.solve, density_kgm3=base.density_kgm3,
                                 wake_core=base.wake_core, free_surface=free_surface)
    settings = (_settings(min_speed_ms) if free_surface == "wave"
                else dataclasses.replace(base, free_surface=free_surface))
    return ReferenceEngine(lay, config, settings, largest_span_m(lay))


@functools.cache
def _reference_captive(free_surface: str = "wave") -> EngineRun:
    return _reference(free_surface).captive(_nu(), {}, pose=_pose())


@functools.cache
def _reference_march() -> MarchOutput:
    _, _, lay, _ = craft("minipoc")
    nu = np.tile(_nu(), (STEPS, 1))
    return march(lay, MarchInput(nu, tuple({} for _ in range(STEPS)), None,
                                 poses=(_pose(),) * STEPS), _settings())


@functools.cache
def _device_march() -> DeviceMarchOutput:
    return _engine().march(np.tile(_nu(), (STEPS, 1)), [{}] * STEPS, poses=[_pose()] * STEPS)


def _errors(device: NDArray[np.float64], reference: NDArray[np.float64]) -> tuple[float, float]:
    """The largest force and moment difference of the parts over the largest part force and
    moment magnitude of the reference (`runs.run_errors`)."""
    force = np.abs(device[..., :3] - reference[..., :3]).max()
    moment = np.abs(device[..., 3:] - reference[..., 3:]).max()
    return (float(force) / float(np.linalg.norm(reference[..., :3], axis=-1).max()),
            float(moment) / float(np.linalg.norm(reference[..., 3:], axis=-1).max()))


# 1. Check I4: the twin of the reference.


@pytest.mark.gpu
@pytest.mark.parametrize("case", ["captive", "march_20_steps"])
def test_i4_wave_twin(gpu, case):
    if case == "captive":
        reference = _reference_captive()
        device = _engine().captive(_nu(), {}, pose=_pose())
        force, moment = _errors(device.part_wrench, reference.part_wrench)
        # The wave part acts at this pose: it moves the loads of the reference far more than
        # the band (so a device with no wave part cannot pass).
        image = _reference_captive("image")
        acts = _errors(reference.part_wrench, image.part_wrench)
        print(f"I4 captive: force {force:.2e}, moment {moment:.2e}, residual "
              f"{device.residual:.2e}, solve runs {device.solve_runs}; wave against image "
              f"(reference) force {acts[0]:.2e}, moment {acts[1]:.2e}")
        assert min(acts) > 10.0 * RUN_BAND, acts
        assert without_device_lines(device.health) == reference.health
    else:
        reference, device = _reference_march(), _device_march()
        assert len(device.time_s) == STEPS
        force, moment = _errors(device.part_wrench, reference.part_wrench)
        print(f"I4 {case}: force {force:.2e}, moment {moment:.2e}, largest residual "
              f"{device.residual.max():.2e}")
        assert without_device_lines(device.health) == reference.health
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment


@pytest.mark.gpu
def test_the_march_reads_the_circulation_of_the_step_before(gpu):
    # One step from a state with the steady circulation (plan ruling P7) and one from rest: the
    # wave part of the right side reads the circulation of the state, so the two steps differ;
    # each is the twin of the reference step from the same state.
    from hydrosandbox.solver.reference.step import FlowState

    _, _, lay, _ = craft("minipoc")
    seed = _reference_captive().gamma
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
    # A captive case at 2 m/s with a sideslip of 45 degrees and the lowest speed of k0 at 2.5
    # m/s: the low-speed line, and pairs out of the range of the table (the craft turned in the
    # frame of `morch1992`) give the clamped line; the shallow foil gives the depth floor line.
    # The counts are integers: the two engines give the same lines. The loads of this case are
    # outside the linear model (a foil at the plane): not compared.
    low = 2.5
    nu = _nu(2.0 / math.sqrt(2.0), 2.0 / math.sqrt(2.0))
    reference = _reference(min_speed_ms=low).captive(nu, {}, pose=_shallow_pose())
    device = _engine(low).captive(nu, {}, pose=_shallow_pose())
    wave_lines = [line for line in reference.health if line.startswith(waves.WAVE_PREFIX)]
    print(f"reference {wave_lines}; device {list(device.health)}")
    assert any(line.startswith(waves.WAVE_LOW_SPEED.split("{")[0]) for line in wave_lines)
    assert any("depth floor" in line for line in wave_lines)
    assert any("outside the range" in line for line in wave_lines)
    assert without_device_lines(device.health) == reference.health
    assert np.all(np.isfinite(device.part_wrench))


# 3. The table on the device.


@pytest.mark.gpu
def test_table_loaded_once_per_process(gpu):
    # Two loads of the table file (two `WaveTable` objects of one key) and two builds of the
    # arrays of the wave part give one device array: the full table is 254 MB.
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
    # The layout of the device array: node by node, the five functions side by side.
    values = one.table.numpy()
    a, b, z = 3, 2, 1
    _, nb, nz = first.grid.shape
    node = (a * nb + b) * nz + z
    assert np.array_equal(values[5 * node: 5 * node + 5], first.values[:, a, b, z])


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
    assert name in surface._TABLES  # pyright: ignore[reportPrivateUsage]
    captive = engine.captive(_nu(), {}, pose=_pose())
    state = engine.new_state()
    run = engine.march(np.tile(_nu(), (2, 1)), [{}] * 2, poses=[_pose()] * 2, state=state)
    assert np.all(np.isfinite(captive.part_wrench)) and len(run.time_s) == 2
    del engine, state, run, captive
    gc.collect()
    assert name not in surface._TABLES  # pyright: ignore[reportPrivateUsage]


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
            "assert len(surface._TABLES) == 1, dict(surface._TABLES)\n"
            "del boat\n"
            "gc.collect()\n"
            "assert len(surface._TABLES) == 0, dict(surface._TABLES)\n")
    subprocess.run([sys.executable, "-c", code], check=True)
