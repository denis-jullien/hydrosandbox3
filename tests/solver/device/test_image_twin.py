# tests/solver/device/test_image_twin.py
"""The negative image of the calm-water plane on the device (free-surface design 5.2, 5.7 and 7;
stage 5 plan task 4): check I4 (the twin of the reference, captive and march, within
`RUN_BAND`), check I1 on the device in fp32, the rule of design 5.7 against the reference, and
the graph of `"none"`, which must stay that of today. The cut at the plane (task 5) has its
checks in `test_cut_twin`.

The pose of I4: the MiniPOC at 6 m/s, roll 5 degrees, pitch 2 degrees (the incidence, given as
pitch: the earth velocity is level, decision D3), the body origin at the height that puts the
shallowest ring corner 0.05 m under the plane (the strut tops; plan ruling P1: no part reaches
the plane, so no cut). The residual of each run is printed, so that a miss of the band points
to the preconditioner first (task 5 makes the one of the march at the pose, plan ruling P8).
"""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import math
from collections.abc import Iterator
from contextlib import contextmanager

import numpy as np
import pytest
import warp as wp
from numpy.typing import NDArray
from oracle import stored

from hydrosandbox.health import HealthLine
from hydrosandbox.sim.simulator import (
    STRAIGHT_WAKE_SPANS,
    CaptiveSolve,
    captive_solve,
    largest_span_m,
)
from hydrosandbox.solver.device import runtime
from hydrosandbox.solver.device.arrays import device_layout, floats, ints, vec3s
from hydrosandbox.solver.device.compare import RUN_BAND
from hydrosandbox.solver.device.step import DeviceEngine, DeviceMarchOutput, DeviceStepOutput
from hydrosandbox.solver.device.surface import launch_mirror_listed, surface_values
from hydrosandbox.solver.device.velocity import NO_POINT_CORE, launch_induced, partial_sums
from hydrosandbox.solver.reference.march import MarchInput, MarchOutput, march
from hydrosandbox.solver.reference.step import FlowSettings
from hydrosandbox.solver.surface import WAKE_ON_PLANE, WAKE_ON_PLANE_KIND, Pose, depth, pose_of

from .cases import craft
from .runs import without_device_lines

SPEED_MS = 6.0
ROLL = math.radians(5.0)
PITCH = math.radians(2.0)
TOP_DEPTH_M = 0.05
"""The depth of the shallowest ring corner (the strut tops) in the I4 cases (module
docstring)."""
STEPS = 20


def _settings(free_wake_m: float | None = None) -> FlowSettings:
    _, _, _, settings = craft("minipoc")
    return dataclasses.replace(settings, free_surface="image", free_wake_m=free_wake_m)


@functools.cache
def _pose() -> Pose:
    """The pose of the I4 cases (module docstring)."""
    _, _, lay, _ = craft("minipoc")
    level = pose_of(0.0, ROLL, PITCH)
    least = float(np.min(depth(level, lay.geometry({}).corners)))
    # depth = -height + down . x: the height that gives TOP_DEPTH_M at the shallowest corner.
    return pose_of(least - TOP_DEPTH_M, ROLL, PITCH)


DESCENT_MS = 1.0
"""The earth down velocity of the march `"descent"`: the pose is held, so the wake rows go up
against the body by `DESCENT_MS * dt_s` in each step, and the top nodes of the strut wakes
(about 0.05 m deep at the trailing edge) pass the plane in the 20 steps (the rule of design
5.7)."""


def _nu(descent_ms: float = 0.0) -> NDArray[np.float64]:
    """The body velocities of the earth velocity `(SPEED_MS, 0, descent_ms)` at the roll and the
    pitch of the pose: `R^T` of `fossen2011` Eq. 2.18 with no yaw. With no descent its NED z is 0
    (decision D3)."""
    cp, sp = math.cos(PITCH), math.sin(PITCH)
    cr, sr = math.cos(ROLL), math.sin(ROLL)
    rotation = np.array([[cp, sp * sr, sp * cr], [0.0, cr, -sr], [-sp, cp * sr, cp * cr]])
    return np.concatenate((rotation.T @ np.array([SPEED_MS, 0.0, descent_ms]), np.zeros(3)))


@functools.cache
def _engine(free_wake_m: float | None = None) -> DeviceEngine:
    _, mesh, lay, _ = craft("minipoc")
    solve = mesh.solve
    return DeviceEngine(lay, _settings(free_wake_m), solve.speed_range_ms[0],
                        solve.reference_speed_ms, runtime.start(None),
                        straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))


@functools.cache
def _reference_captive() -> CaptiveSolve:
    _, mesh, lay, settings = craft("minipoc")
    config = dataclasses.replace(mesh.solve, density_kgm3=settings.density_kgm3,
                                 wake_core=settings.wake_core, free_surface="image")
    return captive_solve(lay, config, _nu(), {}, largest_span_m(lay), pose=_pose())


MARCHES = {"level": (None, 0.0), "free": (0.0, 0.0), "descent": (math.inf, DESCENT_MS)}
"""The marches of I4: `(free_wake_m, descent_ms)`. `"free"` has the free wake of design 19.31
behind the aftmost trailing edge; `"descent"` has each node free."""


@stored
def _reference_march(name: str) -> MarchOutput:
    """The reference march `MARCHES[name]`, `STEPS` steps at the pose of the case."""
    _, _, lay, _ = craft("minipoc")
    free_wake_m, descent_ms = MARCHES[name]
    nu = np.tile(_nu(descent_ms), (STEPS, 1))
    return march(lay, MarchInput(nu, tuple({} for _ in range(STEPS)), None,
                                 poses=(_pose(),) * STEPS), _settings(free_wake_m))


@functools.cache
def _device_march(name: str) -> DeviceMarchOutput:
    free_wake_m, descent_ms = MARCHES[name]
    return _engine(free_wake_m).march(np.tile(_nu(descent_ms), (STEPS, 1)), [{}] * STEPS,
                                      poses=[_pose()] * STEPS)


def _errors(device: NDArray[np.float64], reference: NDArray[np.float64]) -> tuple[float, float]:
    """The largest force and moment difference of the parts over the largest part force and
    moment magnitude of the reference (`runs.run_errors`)."""
    force = np.abs(device[..., :3] - reference[..., :3]).max()
    moment = np.abs(device[..., 3:] - reference[..., 3:]).max()
    return (float(force) / float(np.linalg.norm(reference[..., :3], axis=-1).max()),
            float(moment) / float(np.linalg.norm(reference[..., 3:], axis=-1).max()))


# 1. Check I4: the twin of the reference.


@pytest.mark.gpu
@pytest.mark.parametrize("case", ["captive", "march_20_steps", "march_20_steps_free"])
def test_i4_image_twin(gpu, case):
    # `march_20_steps_free`: the march with the free wake (the image in the sums at the nodes).
    if case == "captive":
        reference = _reference_captive()
        device = _engine().captive(_nu(), {}, pose=_pose())
        force, moment = _errors(device.part_wrench, reference.loads.part_wrench)
        print(f"I4 captive: force {force:.2e}, moment {moment:.2e}, residual "
              f"{device.residual:.2e}, solve runs {device.solve_runs}")
        assert device.health_lines == (), device.health_lines
    else:
        name = "free" if case.endswith("free") else "level"
        reference, device = _reference_march(name), _device_march(name)
        assert len(device.time_s) == STEPS
        force, moment = _errors(device.part_wrench, reference.part_wrench)
        print(f"I4 {case}: force {force:.2e}, moment {moment:.2e}, largest residual "
              f"{device.residual.max():.2e}")
        assert without_device_lines(device.health_lines) == reference.health_lines
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment


# 2. Check I1 on the device.


@pytest.mark.gpu
def test_i1_on_warp(gpu):
    # The bound rings of the MiniPOC, each with a circulation of 1, and their image: at points
    # on the plane the velocity is along the down vector (`young2003` eq. 19). fp32 band: the
    # horizontal part below 1e-5 of the largest velocity of the real rings at the points.
    _, _, lay, _ = craft("minipoc")
    dl = device_layout(lay, gpu)
    pose = _pose()
    down = pose.down
    # A grid on the plane over the craft: the points 0.02 m to 0.4 m above the rings.
    xs = np.linspace(-0.6, 0.6, 13)
    ys = np.linspace(-0.6, 0.6, 13)
    grid = np.array([[x, y, 0.0] for x in xs for y in ys])
    # Put each point on the plane along `down`: depth(p - d(p) down) = 0.
    points = grid - depth(pose, grid)[:, None] * down
    count = len(points)
    on_plane = vec3s(points, gpu)
    image = wp.zeros(count, dtype=wp.vec3, device=gpu)
    surface = floats(surface_values(pose), gpu)
    launch_mirror_listed(surface, on_plane, None, None, image, gpu)
    part = ints(np.full(count, -1), gpu)
    core = floats(np.full(count, NO_POINT_CORE), gpu)
    gamma = floats(np.ones(dl.rings), gpu)
    radii = wp.zeros(dl.rings, dtype=wp.vec4, device=gpu)
    partial = partial_sums(count, gpu)
    real = wp.zeros(count, dtype=wp.vec3, device=gpu)
    launch_induced(on_plane, part, core, dl.corners, gamma, radii, dl.ring_part, dl.rings, real,
                   partial, gpu)
    real_values = real.numpy().astype(np.float64)
    both = wp.clone(real)
    launch_induced(image, part, core, dl.corners, gamma, radii, dl.ring_part, dl.rings, both,
                   partial, gpu, image=surface)
    values = both.numpy().astype(np.float64)
    horizontal = values - np.outer(values @ down, down)
    scale = float(np.max(np.linalg.norm(real_values, axis=1)))
    found = float(np.max(np.linalg.norm(horizontal, axis=1))) / scale
    print(f"I1 on the device: largest horizontal velocity {found:.2e} of the real velocity")
    assert scale > 0.0
    assert found <= 1e-5, found
    # The vertical part is doubled (the image adds the same normal velocity).
    vertical = real_values @ down
    assert np.allclose(values @ down, 2.0 * vertical, rtol=1e-4, atol=1e-5 * scale)


# 3. The rule of design 5.7 on the device.


def _on_plane(lines: tuple[HealthLine, ...]) -> list[HealthLine]:
    return [line for line in lines if line.kind == WAKE_ON_PLANE_KIND]


@pytest.mark.gpu
def test_free_nodes_above_the_plane_are_put_on_it_and_counted(gpu):
    # The march "descent" (`DESCENT_MS`): the wake nodes of the strut tops pass the plane, and
    # each engine puts them on it and counts them (design 5.7, no source). The loads stay in
    # the run band.
    reference, device = _reference_march("descent"), _device_march("descent")
    force, moment = _errors(device.part_wrench, reference.part_wrench)
    want, lines = _on_plane(reference.health_lines), _on_plane(device.health_lines)
    print(f"descent: force {force:.2e}, moment {moment:.2e}; reference {want}; device {lines}")
    assert want, "the case must put nodes on the plane"
    assert lines == want
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment


@pytest.mark.gpu
def test_an_early_finish_gives_the_count_of_the_nodes_with_the_next_step(gpu):
    # `finish(wake=False)` gives the bits of `finish` for each step of "descent" and for the state
    # after it. The line of the nodes on the plane comes one step later.
    free_wake_m, descent_ms = MARCHES["descent"]
    engine, nu, pose = _engine(free_wake_m), _nu(descent_ms), _pose()
    whole, early = engine.new_state(), engine.new_state()
    counts, late = [], []
    for _ in range(STEPS):
        one = engine.finish(engine.start(whole, nu, {}, pose=pose))
        two = engine.finish(engine.start(early, nu, {}, pose=pose), wake=False)
        assert isinstance(one, DeviceStepOutput) and isinstance(two, DeviceStepOutput)
        assert two.part_wrench.tobytes() == one.part_wrench.tobytes()
        assert two.strip_force_n.tobytes() == one.strip_force_n.tobytes()
        counts.append(_on_plane(one.health_lines))
        late.append(_on_plane(two.health_lines))
    assert any(counts), "the case must put nodes on the plane"
    assert late == [[], *counts[:-1]]
    want, found = engine.state_values(whole), engine.state_values(early)
    for name, values in want.items():
        assert found[name].tobytes() == values.tobytes(), name


# 4. The graph of "none" stays that of today.

NONE_LAUNCHES = {None: ({"launch": 39, "copy": 3}, {"launch": 47, "copy": 1}),
                 0.0: ({"launch": 56, "copy": 3}, {"launch": 47, "copy": 1})}
"""The launches of one MiniPOC march step and of one captive case (the three graphs) with
`free_surface="none"`, with no free wake and with the free wake, counted at 88fae8b (before
stage 5 plan task 4): 91 and 151, 108 and 151. Then the solve in one kernel (kernel joining task
1: 53 launches of a solve become 1; the captive case has two solves). The third copy of a step is
the fault flag after the wake phase (step time 3). A count has `wp.launch` and
`wp.launch_tiled`."""
NONE_DIGESTS = {None: "d2d3b9961e9f614b", 0.0: "0bb1145892fa387c"}
"""The digest of the results of `_none_digest` on the RTX 5060 Ti (the bits of the device depend
on the GPU, the driver and the Warp version, as the `sim/warp` keys of the baseline). Written
again with one block of the preconditioner for each part and at most 8 iterations
(`tests/baseline/rulings.md`, the section of 2027-01-01 on the blocks). Before: 6ddd7e127d0c6049
and ca035606bda4daa9 (the stop test of the solve, the last section of 2026-12-31: fewer
iterations); c725786b94713014 and 90bb794cfc8bcc0d (the far wake, the
first section of 2026-12-31 with `sim/warp` keys: the chunks of a wake sum are those of the live
rows, so the sum has another order); a07c237f2328aec4 and
2d7fd3e9b3c9918e (step time 2, the section of 2026-12-30: the records and the cheaper form of the
wake sum); 12b36c0cc0b9ff7d and 6aac5af6f002424d (fast math V1, the section of 2026-12-11, design 19.42: the velocity kernels
compile with fast math);
d6847f8300813470 and 1377c3ccf2cb970e (kernel joining, the second section of 2026-12-10, design
19.41: the solve in one kernel adds in another order); 54d87cee73b1810f and 037648505f2cb3b4 (at
88fae8b)."""
NONE_PLATFORM = ("NVIDIA GeForce RTX 5060 Ti", "1.19.0")
"""The device name and the Warp version of `NONE_DIGESTS`. On another device or Warp version
the digest check is skipped with a reason (final fix wave of stage 5, item 14); the launch counts
are still checked. The driver is not in the guard (as the brief of the fix wave says); a new
driver that changes the bits fails the check, and the failure text names the driver too."""


@contextmanager
def _counted() -> Iterator[dict[str, int]]:
    counts = {"launch": 0, "copy": 0}
    launch, launch_tiled, copy = wp.launch, wp.launch_tiled, wp.copy

    def counted_launch(*args, **kwargs):
        counts["launch"] += 1
        return launch(*args, **kwargs)

    def counted_launch_tiled(*args, **kwargs):
        counts["launch"] += 1
        return launch_tiled(*args, **kwargs)

    def counted_copy(*args, **kwargs):
        counts["copy"] += 1
        return copy(*args, **kwargs)

    wp.launch, wp.launch_tiled, wp.copy = counted_launch, counted_launch_tiled, counted_copy
    try:
        yield counts
    finally:
        wp.launch, wp.launch_tiled, wp.copy = launch, launch_tiled, copy


def _launch_counts(engine: DeviceEngine) -> tuple[dict[str, int], dict[str, int]]:
    with _counted() as counts:
        engine._launch()  # pyright: ignore[reportPrivateUsage]
        step = dict(counts)
        counts.update(launch=0, copy=0)
        for launch in engine._captive_launches():  # pyright: ignore[reportPrivateUsage]
            if launch is not None:   # the matrix launches of a captive case: only with the cut
                launch()
        return step, dict(counts)


def _none_digest(engine: DeviceEngine) -> str:
    state = engine.new_state()
    digest = hashlib.sha256()
    for _ in range(5):
        out = engine.step(state, np.array([6.0, 0.1, 0.2, 0.0, 0.05, 0.02]), {})
        assert isinstance(out, DeviceStepOutput)
        digest.update(np.ascontiguousarray(out.part_wrench).tobytes())
        digest.update(np.ascontiguousarray(out.strip_force_n).tobytes())
    captive = engine.captive(np.array([6.0, 0.1, 0.2, 0.0, 0.0, 0.0]), {})
    digest.update(np.ascontiguousarray(captive.part_wrench).tobytes())
    return digest.hexdigest()[:16]


@pytest.mark.gpu
@pytest.mark.parametrize("free_wake_m", [None, 0.0])
def test_none_graph_unchanged(gpu, free_wake_m):
    _, mesh, lay, settings = craft("minipoc")
    settings = dataclasses.replace(settings, free_wake_m=free_wake_m)
    solve = mesh.solve

    def engine(of: FlowSettings, graph: bool) -> DeviceEngine:
        return DeviceEngine(lay, of, solve.speed_range_ms[0], solve.reference_speed_ms, gpu,
                            straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay),
                            graph=graph)

    assert _launch_counts(engine(settings, False)) == NONE_LAUNCHES[free_wake_m]
    # The image adds launches; "none" has none of them.
    image = dataclasses.replace(settings, free_surface="image")
    step, captive = _launch_counts(engine(image, False))
    assert step["launch"] > NONE_LAUNCHES[free_wake_m][0]["launch"]
    assert captive["launch"] > NONE_LAUNCHES[free_wake_m][1]["launch"]
    found = (runtime.start(None).name, wp.__version__)
    if found != NONE_PLATFORM:
        pytest.skip(f"the digests of NONE_DIGESTS are of {NONE_PLATFORM[0]} with Warp "
                    f"{NONE_PLATFORM[1]}; this run has {found[0]} with Warp {found[1]} (the bits "
                    "of the device depend on the GPU and the Warp version); the launch counts "
                    "passed")
    assert _none_digest(engine(settings, True)) == NONE_DIGESTS[free_wake_m], (
        "the bits of the device depend on the GPU, the driver and the Warp version; this run: "
        f"{runtime.platform(None)}")


def test_wake_on_plane_text_is_that_of_the_reference():
    assert WAKE_ON_PLANE.format(count=3).startswith("3 free wake nodes were above")
