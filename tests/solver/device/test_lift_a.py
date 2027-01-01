# tests/solver/device/test_lift_a.py
"""Part A of the lift corrections on the device (lift-corrections design 6.2; check C6): the
twin of `kernels.ring_lift` and `kernels.kinematic_normal` of the reference (Task 4) in the
step graph and in the captive path of `DeviceEngine`.

The reference is `captive_solve` and `march` with `FlowSettings.tables` and `FlowSettings.lift`
(the product path: `Simulator` gives both). The band of a run is `RUN_BAND` (each force
component of each part over the largest part force magnitude of the reference, the same for
the moments), as `runs.check_run_band`. The factor kernels are compared with `ring_lift` of the
reference at `KERNEL_BAND`.
"""

from __future__ import annotations

import dataclasses
import functools
import math
from pathlib import Path

import numpy as np
import pytest
import warp as wp
from built_crafts import typed_tables

import hydrosandbox as hs
from hydrosandbox.handles import Signal
from hydrosandbox.sim.simulator import (
    FP32_DIFFERS_KIND,
    STRAIGHT_WAKE_SPANS,
    captive_solve,
    largest_span_m,
)
from hydrosandbox.solver.device import runtime
from hydrosandbox.solver.device.compare import KERNEL_BAND, RUN_BAND, band_error
from hydrosandbox.solver.device.step import DeviceEngine
from hydrosandbox.solver.drag_tables import strip_tables
from hydrosandbox.solver.lift_tables import read_factors, strip_lift
from hydrosandbox.solver.reference.kernels import ring_lift
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import FlowSettings, onset_of_body

from .cases import craft

TABLES = Path(__file__).parents[2] / "data" / "tables"
INCIDENCE_RAD = math.radians(2.0)
FLAP_RAD = math.radians(3.0)
RAKE_RAD = math.radians(1.0)
SPEED_MS = {"boat": 6.0, "minipoc": 6.0, "kitefoil": 5.0}
"""The speed of each captive case: in the speed range of the solve of the craft (the kitefoil:
3 to 5 m/s)."""
MARCH_STEPS = 20
FLAP_AMPLITUDE_RAD = 0.1
FLAP_HZ = 5.0
LIFT_KERNELS = ("strip_factors", "ring_lift")
"""The kernels of `lift.launch_lift_factors`: the strips, then the rings."""
APART = 10.0 * RUN_BAND
"""Part A must move the wrench of each case by more than this (relative to the band scale), so
that a twin test with a lost lift record does not pass."""


@functools.cache
def lift_settings(name: str) -> tuple[FlowSettings, hs.Solve]:
    """The settings of `cases.craft(name)` with the section tables and the lift tables of the
    craft (the boat: `tests/data/tables/boat`; the MiniPOC and the kitefoil: their frozen
    tables), and the solve of the reference captive solve with the same tables."""
    vessel, mesh, lay, settings = craft(name)
    found = hs.read_section_tables(TABLES / "boat") if name == "boat" else typed_tables(name)
    solve = dataclasses.replace(mesh.solve, tables=found, lift="factors",
                                density_kgm3=settings.density_kgm3,
                                wake_core=settings.wake_core)
    tables, _ = strip_tables(vessel, lay, solve)
    lift, _ = strip_lift(vessel, lay, solve, tables)
    assert lift is not None
    return dataclasses.replace(settings, tables=tables, lift=lift), solve


def make_engine(name: str, settings: FlowSettings, graph: bool = True) -> DeviceEngine:
    _, mesh, lay, _ = craft(name)
    solve = mesh.solve
    return DeviceEngine(lay, settings, solve.speed_range_ms[0], solve.reference_speed_ms,
                        runtime.start(None),
                        straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay), graph=graph)


@functools.cache
def lift_engine(name: str) -> DeviceEngine:
    return make_engine(name, lift_settings(name)[0])


def nu_of(name: str) -> np.ndarray:
    speed = SPEED_MS[name]
    return np.array([speed * math.cos(INCIDENCE_RAD), 0.0, speed * math.sin(INCIDENCE_RAD),
                     0.0, 0.0, 0.0])


def angles_of(name: str) -> dict[Signal, float]:
    """Each flap of the craft at 3 degrees; on the boat also the rake joint at 1 degree (the
    hinge axis of the flap behind it moves with the joint)."""
    vessel, _, lay, _ = craft(name)
    angles: dict[Signal, float] = {signal: FLAP_RAD for signal in lay.flap_signals}
    if name == "boat":
        angles[vessel.thing("rake", hs.Joint).angle] = RAKE_RAD
    return angles


def wrench_errors(found: np.ndarray, expected: np.ndarray) -> tuple[float, float]:
    """The largest force and moment difference over the largest part force and moment magnitude
    of `expected` (`runs.run_errors`; the arrays are (..., parts, 6))."""
    force = float(np.abs(found[..., :3] - expected[..., :3]).max())
    moment = float(np.abs(found[..., 3:] - expected[..., 3:]).max())
    return (force / float(np.linalg.norm(expected[..., :3], axis=-1).max()),
            moment / float(np.linalg.norm(expected[..., 3:], axis=-1).max()))


def reference_captive(name: str, with_lift: bool) -> np.ndarray:
    settings, solve = lift_settings(name)
    _, _, lay, _ = craft(name)
    solved = captive_solve(lay, solve, nu_of(name), angles_of(name), largest_span_m(lay),
                           tables=settings.tables, lift=settings.lift if with_lift else None)
    return solved.loads.part_wrench


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat", "minipoc", "kitefoil"])
def test_twin_captive_lift_factors(gpu, name):
    """C6: the captive case of each craft with part A on the two engines, within `RUN_BAND`."""
    expected = reference_captive(name, True)
    found = lift_engine(name).captive(nu_of(name), angles_of(name))
    force, moment = wrench_errors(found.part_wrench, expected)
    print(f"\n{name} captive with part A: force {force:.2e}, moment {moment:.2e}")
    assert force <= RUN_BAND and moment <= RUN_BAND, (force, moment)
    # Part A acts: the lattice wrench is far from the wrench with A.
    assert max(wrench_errors(reference_captive(name, False), expected)) > APART


def flap_march(name: str) -> tuple[np.ndarray, list[dict[Signal, float]]]:
    """`MARCH_STEPS` steps at the speed of the craft and 2 degrees, with each flap at
    `FLAP_AMPLITUDE_RAD sin(2 pi FLAP_HZ t)` (a flap that moves: the flap rate term)."""
    _, _, lay, settings = craft(name)
    time_s = np.arange(MARCH_STEPS) * settings.dt_s
    flap = FLAP_AMPLITUDE_RAD * np.sin(2.0 * np.pi * FLAP_HZ * time_s)
    angles = [{signal: float(value) for signal in lay.flap_signals} for value in flap]
    return np.tile(nu_of(name), (MARCH_STEPS, 1)), angles


@pytest.mark.gpu
def test_twin_march_lift_factors(gpu):
    """C6: 20 steps of the boat with the flaps in motion, part A on the two engines, within
    `RUN_BAND`."""
    _, _, lay, _ = craft("boat")
    settings = lift_settings("boat")[0]
    nu, angles = flap_march("boat")
    expected = march(lay, MarchInput(nu, tuple(angles), None), settings)
    found = lift_engine("boat").march(nu, angles)
    assert len(found.time_s) == len(expected.time_s) == MARCH_STEPS
    assert found.health_lines == expected.health_lines
    force, moment = wrench_errors(found.part_wrench, expected.part_wrench)
    print(f"\nboat march with part A: force {force:.2e}, moment {moment:.2e}")
    assert force <= RUN_BAND and moment <= RUN_BAND, (force, moment)
    lattice = march(lay, MarchInput(nu, tuple(angles), None),
                    dataclasses.replace(settings, lift=None))
    assert max(wrench_errors(lattice.part_wrench, expected.part_wrench)) > APART


@pytest.mark.gpu
def test_the_factor_kernels_give_the_ring_lift_of_the_reference(gpu):
    """The arrays of the factor kernels after the captive case of the boat (a flap and a joint
    angle) against `read_factors` and `ring_lift` of the reference at the same geometry and
    strip speed, within `KERNEL_BAND`."""
    _, _, lay, _ = craft("boat")
    settings = lift_settings("boat")[0]
    assert settings.lift is not None
    engine = lift_engine("boat")
    nu, angles = nu_of("boat"), angles_of("boat")
    engine.captive(nu, angles)
    geometry = lay.geometry(angles)
    onset = onset_of_body(nu, geometry.strip_point)
    speed = np.sqrt(np.sum(onset * onset, axis=1))
    factors = read_factors(settings.lift, speed, lay.strip_chord_m)
    flap = np.array([float(angles.get(s, 0.0)) for s in lay.flap_signals])
    expected = ring_lift(lay, geometry, factors, speed, flap)
    found = engine._ring_lift
    assert band_error(found.normals_kinematic, expected.normals_kinematic) <= KERNEL_BAND
    assert band_error(found.scale, expected.scale) <= KERNEL_BAND
    assert band_error(found.incidence_rad, expected.incidence_rad) <= KERNEL_BAND
    assert band_error(found.speed_ms, expected.speed_ms) <= KERNEL_BAND
    assert np.array_equal(found.clamped.numpy() != 0, factors.clamped)
    # The flap factor is not 1 on the flapped strips of the boat tables: the test reads it.
    flapped = lay.strip_flap >= 0
    assert np.all(np.abs(factors.f_d[flapped] - 1.0) > 1e-3)


def kernel_keys(engine: DeviceEngine) -> list[list[str]]:
    """The kernel keys of one march step and of the three captive launches, with no graph."""
    matrix, first, again, last = engine._captive_launches()
    assert matrix is None  # the matrix launch is there only with the cut
    found: list[list[str]] = []
    real = wp.launch
    for run in (engine._launch, first, again, last):
        keys: list[str] = []

        def counted(kernel, *args, keys=keys, **kwargs):
            keys.append(kernel.key)
            return real(kernel, *args, **kwargs)

        wp.launch = counted
        try:
            run()
        finally:
            wp.launch = real
        found.append(keys)
    return found


@pytest.mark.gpu
def test_no_tables_graph_has_no_lift_launch(gpu):
    """With no tables, and with tables and no lift record (`Solve.lift="lattice"`), the step and
    the captive launches have no lift kernel. With a lift record the march step and the first
    captive launch have the two lift kernels, one time each, before the right side."""
    _, _, _, plain = craft("boat")
    settings = lift_settings("boat")[0]
    for none in (plain, dataclasses.replace(settings, lift=None)):
        for keys in kernel_keys(make_engine("boat", none, graph=False)):
            assert not set(LIFT_KERNELS) & set(keys), keys
    step, first, again, last = kernel_keys(make_engine("boat", settings, graph=False))
    for keys, right in ((step, "right"), (first, "steady_right")):
        assert [keys.count(k) for k in LIFT_KERNELS] == [1, 1]
        assert keys.index("strip_factors") < keys.index("ring_lift") < keys.index(right)
    for keys in (again, last):
        assert not set(LIFT_KERNELS) & set(keys)


@pytest.mark.gpu
@pytest.mark.parametrize("mode", ["factors", "lattice"])
@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_the_fp32_test_solve_of_a_build_with_tables_has_no_false_line(gpu, name, mode):
    """The test solve of a Warp build (`engines.fp32_test`) gives the reference side the tables
    and the lift record of the device side: with `lift="factors"` (part A on the device) and with
    `lift="lattice"` the difference is in `KERNEL_BAND` and no result gets `FP32_LINE`. Before
    the fix the reference side had no tables: 8.3e-2 (boat) and 6.6e-2 (MiniPOC) with part A."""
    vessel, mesh, _, _ = craft(name)
    found = hs.read_section_tables(TABLES / "boat") if name == "boat" else typed_tables(name)
    solve = dataclasses.replace(mesh.solve, tables=found, lift=mode, engine="warp")
    sim = hs.build(vessel, mesh, solve)
    difference = sim.fp32_difference
    print(f"\n{name} {mode}: fp32_difference {difference:.2e}")
    assert difference is not None and difference <= KERNEL_BAND, difference
    speed = SPEED_MS[name]
    result = sim.captive({hs.flight.surge: speed})
    assert FP32_DIFFERS_KIND not in {line.kind for line in result.health_lines}, result.health
