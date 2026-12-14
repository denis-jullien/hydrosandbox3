# tests/solver/device/test_wake.py
import dataclasses
import math

import numpy as np
import pytest
import warp as wp

import hydrosandbox as hs
from hydrosandbox.solver.device import wake as device_wake
from hydrosandbox.solver.device.arrays import device_layout, floats, vec3s
from hydrosandbox.solver.device.compare import KERNEL_BAND, RUN_BAND, band_error
from hydrosandbox.solver.device.lift import no_lift
from hydrosandbox.solver.device.step import DeviceStepOutput
from hydrosandbox.solver.device.wake import (
    launch_right_side,
    launch_straight_wake,
    launch_wake,
    wake_buffer,
    wake_capacity,
    wake_scratch,
)
from hydrosandbox.solver.reference.kernels import straight_wake, straight_wake_core
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import (
    NO_WAKE_KIND,
    FlowSettings,
    FlowState,
    StepInput,
    cut_fraction,
    cut_last_row,
    march_wake,
    right_side,
    step,
)

from .cases import (
    CRAFT,
    STATES,
    capacity_of,
    core_of,
    craft,
    gamma_of,
    march_on_device,
    phase_one,
    reference_march,
    reference_states,
    rows_of,
    run_wake,
)
from .runs import TEE_MOTION, Run, engine_of, force_magnitude, march_arrays, settings_of

MARCH_STEPS = 60
"""The steps of the march test (the boat)."""
SEEN_STEPS = (1, 2, 30, 60)
"""The steps (counted from 1) at which the march test compares the rows."""


def right_side_of(gpu, run) -> np.ndarray:
    """`launch_right_side` with the wake and the geometry of `run` (R,)."""
    out = wp.zeros(run.dl.rings, dtype=wp.float32, device=gpu)
    launch_right_side(run.dl, run.geometry, no_lift(run.dl, run.geometry, gpu), run.wake,
                      run.segments, out, run.scratch, gpu)
    return out.numpy()


def assert_not_live_rings_give_nothing(wake, live: int) -> None:
    # Ruling P1: a ring that is not live has a circulation of 0, radii of 0 and finite corners.
    strips = wake.strips
    assert np.all(np.isfinite(wake.corners.numpy()))
    assert np.all(wake.gamma.numpy()[live * strips:] == 0.0)
    assert np.all(wake.core.numpy()[live * strips:] == 0.0)


def test_the_capacity_is_the_rows_of_the_lowest_speed_plus_one():
    settings = FlowSettings(dt_s=0.005, te_fraction=0.2, wake_length_m=2.25, density_kgm3=1025.0,
                            wake_core=1.0, free_wake_m=None)
    assert wake_capacity(settings, 4.0) == 114          # ceil(2.25 / 0.02) + 1
    assert wake_capacity(settings, 10.0) == 46          # ceil(45) + 1


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_wake_rows_and_their_radii_are_the_twin_of_march_wake(gpu, name, state):
    case = reference_states(name)[state]
    wake = run_wake(gpu, name, case).wake            # with the reference `lead`
    live = int(wake.live.numpy()[0])
    assert live == len(case.phase.rows)
    assert band_error(rows_of(wake, live), case.phase.rows) <= KERNEL_BAND
    assert band_error(gamma_of(wake, live), case.phase.row_gamma) <= KERNEL_BAND
    assert case.phase.wake.core_m is not None
    assert band_error(core_of(wake, live), case.phase.wake.core_m) <= KERNEL_BAND
    _, _, lay, _ = craft(name)
    assert np.array_equal(wake.part.numpy(), np.tile(lay.strip_part, wake.capacity))
    assert np.array_equal(wake.flags.numpy(), [0, 0])
    assert_not_live_rings_give_nothing(wake, live)
    # The step sheds a row with forward motion only.
    shed = 1 if state == "manoeuvre" else 0
    assert live == len(case.before.wake_rows) + shed


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_a_short_wake_cuts_the_rows_as_march_wake(gpu, name, state):
    # 0.5 m: the rows behind it are cut (the wake of the states is 0.9 to 1.4 m long).
    case = reference_states(name)[state]
    _, _, lay, settings = craft(name)
    short = dataclasses.replace(settings, wake_length_m=0.5)
    phase = march_wake(lay, short, case.before.copy(), case.moved, case.nu)
    assert 0 < len(phase.rows) < len(case.phase.rows)
    wake = run_wake(gpu, name, case, settings=short).wake
    live = int(wake.live.numpy()[0])
    assert live == len(phase.rows)
    assert band_error(rows_of(wake, live), phase.rows) <= KERNEL_BAND
    assert band_error(gamma_of(wake, live), phase.row_gamma) <= KERNEL_BAND
    assert phase.wake.core_m is not None
    assert band_error(core_of(wake, live), phase.wake.core_m) <= KERNEL_BAND
    assert np.array_equal(wake.flags.numpy(), [0, 0])
    assert_not_live_rings_give_nothing(wake, live)


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_right_side_is_the_twin_of_the_reference(gpu, name, state):
    case = reference_states(name)[state]
    right = right_side_of(gpu, run_wake(gpu, name, case))
    assert np.all(np.isfinite(right))
    assert band_error(right, case.right) <= KERNEL_BAND


@pytest.mark.gpu
def test_the_right_side_with_no_core_is_the_twin_of_the_reference(gpu):
    # `wake_core` 0: no radius (the reference gives no part to the induced velocity).
    case = reference_states("boat")["manoeuvre"]
    _, _, lay, settings = craft("boat")
    plain = dataclasses.replace(settings, wake_core=0.0)
    phase = march_wake(lay, plain, case.before.copy(), case.moved, case.nu)
    assert phase.wake.core_m is None
    reference = right_side(phase.geometry, case.onset, phase.wake, phase.row_gamma.reshape(-1),
                           point_part=lay.ring_part)
    run = run_wake(gpu, "boat", case, settings=plain)
    assert np.all(run.wake.core.numpy() == 0.0)
    assert band_error(right_side_of(gpu, run), reference) <= KERNEL_BAND


@pytest.mark.gpu
def test_each_run_gives_the_same_bits(gpu):
    case = reference_states("boat")["manoeuvre"]
    first = run_wake(gpu, "boat", case)
    second = run_wake(gpu, "boat", case)
    for field in ("corners", "gamma", "core", "live", "flags"):
        assert np.array_equal(getattr(first.wake, field).numpy(),
                              getattr(second.wake, field).numpy())
    assert np.array_equal(right_side_of(gpu, first), right_side_of(gpu, second))


@pytest.mark.gpu
def test_a_march_of_60_steps_keeps_the_rows_of_the_reference(gpu):
    # The boat, 60 device steps of the wake phase with the reference inputs of each step: the
    # rows stay on the device, so the fp32 round-off of the moves adds up over the steps.
    seen = []
    for n, (record, run) in enumerate(march_on_device(gpu, "boat", MARCH_STEPS), start=1):
        if n not in SEEN_STEPS:
            continue
        wake = run.wake
        live = int(wake.live.numpy()[0])
        assert live == len(record.rows) == max(n - 1, 0)
        if live:
            assert band_error(rows_of(wake, live), record.rows) <= KERNEL_BAND
            assert band_error(gamma_of(wake, live), record.row_gamma) <= KERNEL_BAND
            assert band_error(core_of(wake, live), record.core) <= KERNEL_BAND
        assert np.array_equal(wake.flags.numpy(), [0, 0])
        assert_not_live_rings_give_nothing(wake, live)
        seen.append(n)
    assert seen == list(SEEN_STEPS)


@pytest.mark.gpu
def test_a_full_buffer_drops_the_oldest_row_and_sets_the_flag(gpu):
    # Capacity 5, 8 steps of the boat (6 m/s): each row stays live in the reference (7 rows).
    flags = []
    for n, (record, run) in enumerate(march_on_device(gpu, "boat", 8, capacity=5), start=1):
        wake = run.wake
        live = int(wake.live.numpy()[0])
        assert live == min(n - 1, 5)
        assert len(record.rows) == n - 1
        if live:
            assert band_error(rows_of(wake, live), record.rows[:live]) <= KERNEL_BAND
            assert band_error(gamma_of(wake, live), record.row_gamma[:live]) <= KERNEL_BAND
        flags.append(wake.flags.numpy().tolist())
    # Step 7 sheds the sixth row into a buffer of 5 live rows: the oldest goes.
    assert flags == [[0, 0]] * 6 + [[1, 0]] * 2


@pytest.mark.gpu
def test_a_wake_shorter_than_one_row_sets_the_no_wake_flag(gpu):
    _, _, lay, settings = craft("boat")
    short = dataclasses.replace(settings, wake_length_m=0.001)
    # The reference: no row after the first shed, and the text "no wake".
    records = reference_march("boat", 3)
    state = FlowState.start(lay)
    step(lay, short, state, StepInput(records[0].nu, records[0].angles))
    moved = lay.geometry(records[1].angles)
    phase = march_wake(lay, short, state, moved, records[1].nu)
    assert len(phase.rows) == 0
    assert NO_WAKE_KIND in [line.kind for line in phase.health_lines]
    found = []
    for record, run in march_on_device(gpu, "boat", 3, settings=short):
        wake = run.wake
        found.append((int(wake.live.numpy()[0]), wake.flags.numpy().tolist()))
        assert_not_live_rings_give_nothing(wake, 0)
    # Step 1 sheds no row (first step), steps 2 and 3 shed one and the cut takes it.
    assert found == [(0, [0, 0]), (0, [0, 1]), (0, [0, 1])]


@pytest.mark.gpu
def test_the_first_step_and_no_forward_motion_shed_no_row(gpu):
    case = reference_states("t_equal")["manoeuvre"]
    held = len(case.before.wake_rows)
    first = dataclasses.replace(case, first=True)
    wake = run_wake(gpu, "t_equal", first).wake
    assert int(wake.live.numpy()[0]) == held
    stop = reference_states("t_equal")["stop"]
    assert stop.nu[0] == 0.0
    wake = run_wake(gpu, "t_equal", stop).wake
    assert int(wake.live.numpy()[0]) == len(stop.before.wake_rows) == len(stop.phase.rows)


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("spans", [1.0, 100.0])
def test_the_straight_wake_is_the_twin_of_the_reference(gpu, name, spans):
    # The start corners and the body velocity of the manoeuvre state; a wake of `spans` times
    # the wake length of the craft (100: the order of the captive wake).
    case = reference_states(name)["manoeuvre"]
    _, _, lay, settings = craft(name)
    length_m = spans * settings.wake_length_m
    lead = case.phase.junction.lead
    dl, inputs, _ = phase_one(gpu, name, case.nu, case.angles, case.last_angles,
                              case.time_s, case.first)
    out = wake_buffer(dl, 3, gpu)
    launch_straight_wake(dl, vec3s(lead, gpu), inputs.nu, length_m,
                         settings.wake_core, out, gpu)
    corners = straight_wake(lead, -case.nu[:3], length_m)
    assert int(out.live.numpy()[0]) == 1
    assert np.array_equal(out.flags.numpy(), [0, 0])
    assert band_error(rows_of(out, 1)[0], corners) <= KERNEL_BAND
    assert band_error(core_of(out, 1),
                      straight_wake_core(corners, lay.strip_part, settings.wake_core)
                      ) <= KERNEL_BAND
    assert np.all(out.gamma.numpy() == 0.0)
    assert_not_live_rings_give_nothing(out, 1)


def test_the_capacity_of_the_test_craft_holds_the_rows_of_the_states():
    for name in CRAFT:
        for state in STATES:
            assert len(reference_states(name)[state].phase.rows) < capacity_of(name)


# The exact cut of the last live row (design 19.33).

@wp.kernel
def no_cut(
    strips: int,
    live: wp.array(dtype=wp.int32),  # pyright: ignore[reportInvalidTypeForm]
    fraction: wp.array(dtype=wp.float32),  # pyright: ignore[reportInvalidTypeForm]
    corners: wp.array2d(dtype=wp.vec3),  # pyright: ignore[reportInvalidTypeForm]
):
    """The kernel `cut_row` with no write: the launches of before the cut."""
    if live[0] < 0 and strips > 0 and fraction[0] < 0.0:
        corners[0, 0] = wp.vec3(0.0)


class CutStep:
    """One step of `cut_marches`: the fraction, the count of live rows, the corners of the wake
    with and without the cut, and the trailing-edge nodes."""

    def __init__(self, fraction, live, cut, plain, te_nodes):
        self.fraction, self.live, self.cut, self.plain, self.te_nodes = (
            fraction, live, cut, plain, te_nodes)


def cut_marches(gpu, monkeypatch, name, steps, wake_length_m):
    """The wake phase of the first `steps` steps of the reference march of the craft `name` on
    the device with `wake_length_m` (the inputs of each step from the reference). At each step
    the launches run two times from one state: with the cut, and with the kernel `cut_row`
    replaced by `no_cut`. Gives one `CutStep` for each step; the state goes on with the cut."""
    _, _, lay, base = craft(name)
    settings = dataclasses.replace(base, wake_length_m=wake_length_m)
    capacity = capacity_of(name, settings)
    dl = device_layout(lay, gpu)
    state, out, plain = (wake_buffer(dl, capacity, gpu) for _ in range(3))
    scratch = wake_scratch(dl, capacity, gpu)
    no_lead = np.zeros((dl.strips, 2, 3))
    found = []
    for record in reference_march(name, steps):
        _, inputs, geometry = phase_one(gpu, name, record.nu, record.angles, record.last_angles,
                                        record.time_s, record.first)
        last_lead = no_lead if record.last_lead is None else record.last_lead
        arguments = (dl, inputs, geometry, vec3s(record.lead, gpu), vec3s(last_lead, gpu),
                     floats(record.last_gamma, gpu))
        tail = (settings.wake_length_m, settings.wake_core, scratch, gpu)
        launch_wake(*arguments, state, out, *tail)
        with monkeypatch.context() as patch:
            patch.setattr(device_wake, "cut_row", no_cut)
            launch_wake(*arguments, state, plain, *tail)
        live = int(out.live.numpy()[0])
        assert live == int(plain.live.numpy()[0])
        found.append(CutStep(float(scratch.fraction.numpy()[0]), live,
                             rows_of(out, capacity), rows_of(plain, capacity),
                             geometry.te_nodes.numpy().astype(np.float64)))
        state, out = out, state
    return found


def first_cut_steps(found):
    """The index of the first step with `t < 1` and of the first step where the row count does
    not grow (the oldest row goes)."""
    first = next(n for n, c in enumerate(found) if c.fraction < 1.0)
    gone = next(n for n in range(1, len(found)) if found[n].live <= found[n - 1].live)
    return first, gone


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_the_device_cut_is_the_cut_of_the_reference(gpu, monkeypatch, name):
    found = cut_marches(gpu, monkeypatch, name, 60, 0.5)
    first, gone = first_cut_steps(found)
    assert first < gone and gone + 30 < len(found)       # a step with `t < 1`, no row gone yet
    for n in (first, gone, gone + 30):
        c = found[n]
        rows = c.plain[: c.live].astype(np.float64)
        fraction = cut_fraction(rows[-1], c.te_nodes, 0.5)
        assert 0.0 <= c.fraction <= 1.0
        assert abs(c.fraction - fraction) <= KERNEL_BAND
        expected = cut_last_row(rows, c.te_nodes, 0.5)
        assert band_error(c.cut[: c.live], expected) <= KERNEL_BAND
        # Each other row has the bytes of the row before the cut.
        assert c.cut[: c.live - 1].tobytes() == c.plain[: c.live - 1].tobytes()
        assert c.cut[c.live:].tobytes() == c.plain[c.live:].tobytes()
        assert c.cut[c.live - 1][:, :2].tobytes() == c.plain[c.live - 1][:, :2].tobytes()
    assert found[first].fraction < 1.0


@pytest.mark.gpu
def test_device_aft_nodes_with_equal_bits_have_equal_bits_after_the_cut(gpu, monkeypatch):
    found = cut_marches(gpu, monkeypatch, "t_equal", 20, 0.2)
    c = next(c for c in found if c.fraction < 1.0)
    part = np.repeat(craft("t_equal")[2].strip_part, 2)
    before = c.plain[c.live - 1][:, [3, 2]].reshape(-1, 3)
    after = c.cut[c.live - 1][:, [3, 2]].reshape(-1, 3)
    groups = {}
    for n, point in enumerate(before):
        groups.setdefault(point.tobytes(), []).append(n)
    shared = [g for g in groups.values() if len(g) > 1 and len(set(part[g])) > 1]
    assert shared                                   # a pair of aft nodes on two parts
    for g in shared:
        assert len({after[n].tobytes() for n in g}) == 1


@pytest.mark.gpu
def test_a_device_last_row_of_zero_length_gives_finite_loads(gpu):
    # The state of the reference test: the last row has its leading nodes at the wake length.
    # The march with a long wake gives the length after 7 steps; then the same 7 steps with that
    # wake length end on a last row with `t = 0` (round-off of the last bit apart).
    _, _, _, base = craft("t_equal")
    run = Run("t_equal", 7, TEE_MOTION)
    arrays = march_arrays(run)
    long_wake = engine_of("t_equal", dataclasses.replace(base, wake_length_m=5.0))
    state = long_wake.new_state()
    long_wake.march(arrays.nu, arrays.angles, None, arrays.shift, state=state)
    values = long_wake.state_values(state)
    strips = long_wake._dl.strips
    last = values["wake_corners"].reshape(-1, strips, 4, 3)[int(values["wake_live"][0]) - 1]
    lead = last[:, [0, 1]] - long_wake._geometry.te_nodes.numpy()
    length = float(np.sqrt(np.sum(lead * lead, axis=-1)).min())
    engine = engine_of("t_equal", dataclasses.replace(base, wake_length_m=length))
    state = engine.new_state()
    for n in range(7):
        out = engine.step(state, arrays.nu[n], arrays.angles[n], None, arrays.shift[n])
        assert isinstance(out, DeviceStepOutput), out
        assert np.all(np.isfinite(out.part_wrench))
    assert 0.0 <= float(engine._scratch.fraction.numpy()[0]) < 1e-3


@pytest.mark.gpu
def test_no_cut_keeps_the_bytes(gpu, monkeypatch):
    # The default wake length is longer than the wake of 40 steps.
    found = cut_marches(gpu, monkeypatch, "boat", 40, craft("boat")[3].wake_length_m)
    for c in found:
        assert c.fraction == 1.0
        assert c.cut.tobytes() == c.plain.tobytes()


@pytest.mark.gpu
def test_the_device_cut_with_each_node_free_stays_in_range(gpu):
    run = Run("boat", 45, TEE_MOTION, wake_length_m=0.5, free_wake_m=math.inf)
    arrays = march_arrays(run)
    settings = settings_of(run)
    engine = engine_of("boat", settings)
    state = engine.new_state()
    fractions, wrenches = [], []
    for n in range(run.steps):
        out = engine.march(arrays.nu[n:n + 1], arrays.angles[n:n + 1], None,
                           arrays.shift[n:n + 1], state=state)
        assert len(out.part_wrench) == 1
        wrenches.append(out.part_wrench[0])
        fractions.append(float(engine._scratch.fraction.numpy()[0]))
    first = next(n for n, t in enumerate(fractions) if t < 1.0)
    assert run.steps - first >= 20
    assert all(0.0 <= t <= 1.0 for t in fractions)
    device = np.asarray(wrenches)
    assert np.all(np.isfinite(device))
    _, _, lay, _ = craft("boat")
    reference = march(lay, MarchInput(arrays.nu, arrays.angles, None), settings)
    force = np.abs(device[-1, :, :3] - reference.part_wrench[-1, :, :3]).max()
    assert force / force_magnitude(reference) <= RUN_BAND


FL = hs.flight
STOP_REVERSE_MOTION = {
    FL.surge: hs.Samples((0.0, 0.15, 0.155, 0.185, 0.19, 0.21, 0.215, 0.3),
                      (6.0, 6.0, 0.0, 0.0, -2.0, -2.0, 6.0, 6.0)),
    FL.heave: 0.2}
"""Forward at 6 m/s for 30 steps, a stop for steps 31 to 37, a reverse at -2 m/s for steps 38
to 42, then forward again (the case of the final review of plan 2026-11-26-exact-wake-cut)."""
STOP_REVERSE_STOP_STEP = 30
"""The steps before the stop (counted from 0)."""


@pytest.mark.gpu
@pytest.mark.parametrize("free_wake_m", [None, 0.0, math.inf])
def test_a_stop_and_a_reverse_on_a_cut_wake_keep_the_two_engines_in_the_run_band(gpu, free_wake_m):
    run = Run("boat", 60, STOP_REVERSE_MOTION, wake_length_m=0.5, free_wake_m=free_wake_m)
    arrays = march_arrays(run)
    settings = settings_of(run)
    engine = engine_of("boat", settings)
    state = engine.new_state()
    fractions, wrenches = [], []
    for n in range(run.steps):
        out = engine.march(arrays.nu[n:n + 1], arrays.angles[n:n + 1], None,
                           arrays.shift[n:n + 1], state=state)
        assert len(out.part_wrench) == 1
        wrenches.append(out.part_wrench[0])
        fractions.append(float(engine._scratch.fraction.numpy()[0]))
    assert all(0.0 <= t <= 1.0 for t in fractions)
    # The wake is cut before the stop.
    assert min(fractions[:STOP_REVERSE_STOP_STEP]) < 1.0, fractions
    device = np.asarray(wrenches)
    assert np.all(np.isfinite(device))
    _, _, lay, _ = craft("boat")
    reference = march(lay, MarchInput(arrays.nu, arrays.angles, None), settings)
    assert np.all(np.isfinite(reference.part_wrench))
    error = (np.abs(device[:, :, :3] - reference.part_wrench[:, :, :3]).max(axis=(1, 2))
             / force_magnitude(reference))
    print(f"stop and reverse, free_wake_m {free_wake_m}: largest run error {error.max():.2e} "
          f"at step {int(error.argmax())}")
    assert error.max() <= RUN_BAND, error.max()
