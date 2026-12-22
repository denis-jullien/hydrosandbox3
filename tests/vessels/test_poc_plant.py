"""The run file of the POC, `vessels/poc/plant.py` (design `2026-12-21-poc-craft-design.md`,
sections 6.10 and 6.9 item 9).

The run file reads `HS_STORE`. The tests that load it read `HS_STORE_POC` (the folder of a store
with the kept section tables of the POC) and load the run file one time for the module with
`HS_STORE` set to that folder, as the SiFly tests of `tests/plant/test_run.py` do. They are
skipped when `HS_STORE_POC` is not set (mark `plant_run`). A variable that names a store with no
tables of the POC fails the test; it does not skip it. The refusal test needs no store.

Body axes: +x forward, +y starboard, +z down, m from the body origin."""

from __future__ import annotations

import math
import os
from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.plant import TRUTH_NAMES, CommandMessage, Plant, Run, findings_of, load_run

pytestmark = pytest.mark.gpu

ROOT = Path(__file__).parents[2]
RUN_FILE = ROOT / "vessels" / "poc" / "plant.py"
KNOT_MS = 1852.0 / 3600.0
CONTROLS = ("flap_port_cmd", "flap_stbd_cmd", "yaw_stbd_cmd", "rake_stbd_cmd", "yaw_port_cmd",
            "rake_port_cmd", "prop_stbd_cmd", "prop_port_cmd")
"""The 8 controls of `vessels/poc/poc.py`, in the order of the craft."""

needs_poc_store = pytest.mark.skipif(
    "HS_STORE_POC" not in os.environ,
    reason="needs HS_STORE_POC: the folder of a store with the kept section tables of the POC")


@pytest.fixture(scope="module")
def run() -> Run:
    """The run of the run file, loaded one time for the module with `HS_STORE` set to the folder
    of `HS_STORE_POC`."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HS_STORE", os.environ["HS_STORE_POC"])
        return load_run(RUN_FILE)


@pytest.mark.plant_run
@needs_poc_store
def test_the_run_has_8_controls_and_the_period_of_the_fs2_controller(run):
    sim = run.simulator
    assert [e.control for e in run.controls] == list(CONTROLS)
    # The 8 things of the craft file, in its order: the flap, joint and propeller names of
    # `vessels/poc/poc.py` (read from one run of the run file).
    things = ["flap_port.angle", "flap_stbd.angle", "yaw_stbd.angle", "rake_stbd.angle",
              "yaw_port.angle", "rake_port.angle", "prop_stbd.speed", "prop_port.speed"]
    assert [e.source for e in run.states] == [*TRUTH_NAMES, *things]
    assert len(run.states) == 13 + 8
    assert all(e.scale == 1.0 for e in (*run.states, *run.controls))
    # 0.05 s: SAMPLE of the FS2 POC controller (fcs_vessels/poc/control.py:45); dt 0.01 s
    # (poc.py solve), so 5 plant steps.
    assert run.controller_period_s == 0.05
    assert round(run.controller_period_s / sim.solve.dt_s) == 5
    assert sim.sensors is None
    # The trim of spec 6.9 item 5: 25 kt, pitch 0, height 1.0 m, the two sides tied, yaw 0.
    trim = run.trim
    assert trim[hs.flight.speed] == pytest.approx(25 * KNOT_MS, abs=1e-12)
    assert trim[hs.flight.height] == 1.0
    assert trim[hs.flight.pitch] == 0.0
    assert trim[sim.craft.thing("yaw_port", hs.Joint).command] == 0.0
    for port, stbd in (("flap_port", "flap_stbd"), ("yaw_port", "yaw_stbd"),
                       ("rake_port", "rake_stbd"), ("prop_port", "prop_stbd")):
        assert trim[sim.craft.thing(stbd).command] == trim[sim.craft.thing(port).command]
    # The rule of `hydrosandbox.plant.run`: the trim has notes (build notes of the accepted
    # kinds), no stop.
    assert findings_of(trim).stops == ()


@pytest.mark.plant_run
@needs_poc_store
def test_the_controller_point_is_the_origin_of_the_fs2_model(run):
    # The Gomboc point (6.495, 0, 1.72875) (FS2 poc/physical.py MODEL_ORIGIN; Gomboc axes z up),
    # so body (6.495, 0, -1.72875).
    assert run.controller_point_m == (6.495, 0.0, -1.72875)
    # At pitch 0 the point is 1.0 - (-1.72875) = 2.72875 m above the water at the 1.0 m trim.
    assert run.trim[hs.flight.height] - run.controller_point_m[2] == pytest.approx(
        2.72875, abs=1e-12)
    assert run.controller_point_m != run.simulator.craft.body.cg_m


@pytest.mark.plant_run
@needs_poc_store
def test_the_run_has_each_name_that_the_fs2_link_reads(run):
    # The names of FS2 poc/hs.py HS_CONTROLS and HS_FEEDBACK.
    controls = {"flap_port_cmd", "flap_stbd_cmd", "rake_port_cmd", "rake_stbd_cmd",
                "yaw_port_cmd", "yaw_stbd_cmd", "prop_port_cmd", "prop_stbd_cmd"}
    feedback = {"flap_port.angle", "flap_stbd.angle", "rake_port.angle", "rake_stbd.angle",
                "yaw_port.angle", "yaw_stbd.angle", "prop_port.speed", "prop_stbd.speed"}
    assert {str(c) for c in run.simulator.craft.controls()} == controls
    assert feedback <= {entry.source for entry in run.states}


@pytest.mark.plant_run
@needs_poc_store
def test_the_run_flies_open_loop_for_one_second_with_no_stop(run):
    plant = Plant(run)
    names = plant.control_names
    assert names == CONTROLS
    command = run.simulator.command(run.trim)
    values = tuple(float(command.values[c]) for c in run.simulator.craft.controls())
    period = round(run.controller_period_s / plant.dt_s)
    for number in range(100):  # 1 s of plant time at dt 0.01 s
        if number % period == 0:  # the trim command one time in each controller period
            stamp = plant.record.time_s
            assert plant.offer(CommandMessage(stamp, 0, -1, names, values)) is None
        assert plant.ready(), plant.record.notes
        record = plant.step()
        assert record.step == number + 1
        assert record.command_active, record.notes
        assert "faulted" not in record.notes
        truth = record.truth
        assert all(math.isfinite(v) for v in truth.named().values()), (number, truth)
        assert all(math.isfinite(v) for v in record.actuators.values()), (number, record)
    assert plant.record.time_s == pytest.approx(1.0, abs=1e-9)


def test_the_run_file_refuses_a_start_with_no_store(monkeypatch):
    monkeypatch.delenv("HS_STORE", raising=False)
    with pytest.raises(InvalidDefinition, match="set the environment variable HS_STORE") as caught:
        load_run(RUN_FILE)
    assert str(RUN_FILE) in caught.value.message
