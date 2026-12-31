"""The merged rows of the far wake on the device against `reference.far_wake`, and a march of
each engine with them."""

import dataclasses

import numpy as np
import pytest

from hydrosandbox.solver.device.compare import KERNEL_BAND, RUN_BAND, band_error
from hydrosandbox.solver.device.far_wake import launch_merged, merged_wake
from hydrosandbox.solver.device.wake import wake_buffer
from hydrosandbox.solver.reference.far_wake import merged_wake as reference_merged
from hydrosandbox.solver.reference.wake import StepWake

from .cases import capacity_of, core_of, craft, gamma_of, reference_states, rows_of, run_wake
from .runs import (
    RUNS,
    check_run_band,
    check_steps_and_health,
    device_run,
    force_magnitude,
    reference_run,
)

MERGED_RUN = "boat merged turn"


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat", "minipoc", "t_ahead_4412"])
@pytest.mark.parametrize("share", [0.2, 1.0])
def test_the_merged_rows_are_those_of_the_reference(gpu, name, share):
    case = reference_states(name)["manoeuvre"]
    found = run_wake(gpu, name, case)
    live = int(found.wake.live.numpy()[0])
    rows = rows_of(found.wake, live).astype(np.float64)
    gamma = gamma_of(found.wake, live).astype(np.float64)
    lay = craft(name)[2]
    strips = len(lay.te_ring)
    core = core_of(found.wake, live).astype(np.float64).reshape(-1, 4)
    nodes = found.geometry.te_nodes.numpy().astype(np.float64)
    want, want_gamma = reference_merged(
        StepWake(rows.reshape(-1, 4, 3), core_m=core, part=np.tile(lay.strip_part, live)),
        rows, gamma, nodes, share)
    made = merged_wake(found.dl, capacity_of(name), gpu)
    launch_merged(made, found.wake, found.geometry.te_nodes, share, gpu)
    groups = int(made.rows.live.numpy()[0])
    assert groups * strips == len(want.corners)
    if share == 1.0:
        assert groups < live
    assert want.core_m is not None
    assert band_error(rows_of(made.rows, groups).reshape(-1, 4, 3), want.corners) <= KERNEL_BAND
    assert band_error(gamma_of(made.rows, groups).reshape(-1), want_gamma) <= KERNEL_BAND
    assert band_error(core_of(made.rows, groups).reshape(-1, 4), want.core_m) <= KERNEL_BAND
    assert not made.rows.gamma.numpy()[groups * strips:].any()
    assert not made.rows.corners.numpy()[groups * strips:].any()


@pytest.mark.gpu
def test_a_merged_wake_of_another_size_is_refused(gpu):
    found = run_wake(gpu, "boat", reference_states("boat")["manoeuvre"])
    made = merged_wake(found.dl, 3, gpu)
    with pytest.raises(ValueError, match="merged wake is of 3 rows"):
        launch_merged(made, wake_buffer(found.dl, 4, gpu), found.geometry.te_nodes, 0.2, gpu)


@pytest.mark.gpu
def test_a_march_with_the_merged_wake_is_in_the_run_band_of_the_reference(gpu):
    check_run_band(MERGED_RUN)
    check_steps_and_health(MERGED_RUN)


@pytest.mark.gpu
def test_the_merged_wake_changes_the_forces_of_a_march_by_less_than_a_thousandth(gpu, monkeypatch):
    # Not zero: the sums read the merged rows.
    monkeypatch.setitem(RUNS, "each row", dataclasses.replace(RUNS[MERGED_RUN], wake_merge=0.0))
    merged, full = device_run(MERGED_RUN), device_run("each row")
    difference = np.abs(merged.part_wrench[..., :3] - full.part_wrench[..., :3]).max()
    assert 0.0 < difference < 1e-3 * force_magnitude(reference_run(MERGED_RUN))
    assert RUN_BAND < 1e-3
