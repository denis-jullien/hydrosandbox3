# tests/solver/device/test_wake.py
import dataclasses

import numpy as np
import pytest
import warp as wp

from hydrosandbox.solver.device.arrays import vec3s
from hydrosandbox.solver.device.compare import KERNEL_BAND, band_error
from hydrosandbox.solver.device.wake import (
    launch_right_side,
    launch_straight_wake,
    wake_buffer,
    wake_capacity,
)
from hydrosandbox.solver.reference.kernels import straight_wake, straight_wake_core
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepInput,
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

MARCH_STEPS = 60
"""The steps of the march test (the boat)."""
SEEN_STEPS = (1, 2, 30, 60)
"""The steps (counted from 1) at which the march test compares the rows."""


def right_side_of(gpu, run) -> np.ndarray:
    """`launch_right_side` with the wake and the geometry of `run` (R,)."""
    out = wp.zeros(run.dl.rings, dtype=wp.float32, device=gpu)
    launch_right_side(run.dl, run.geometry, run.wake, out, run.scratch, gpu)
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
    assert any(text.startswith("no wake") for text in phase.health)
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
