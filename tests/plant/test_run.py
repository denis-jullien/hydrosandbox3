"""The run record of the plant (`hydrosandbox.plant.run`): the refusals of `Run`, `load_run`
and the run files of the MiniPOC (`vessels/minipoc/plant.py`; ROS node design 5.1 and 9) and of
the SiFly (`vessels/sifly/plant.py`; SiFly design 5.11 and 5.12).

The tests of `Run` use the frozen typed MiniPOC of `tests/trim_craft.py` (no store) and one trim
of it for the whole module. The files of `load_run` build the coarse reference boat. The tests
of the run files need the kept drag tables of their craft (mark `plant_run`). Each craft has its
own variable, and the skip depends only on that variable: the MiniPOC test is skipped when
`HS_STORE` is not set; the SiFly tests are skipped when `HS_STORE_SIFLY` is not set, and they
load the run file with `HS_STORE` set to that folder (the run file reads `HS_STORE`). A variable
that names a store with no tables of the craft fails the test; it does not skip it.
"""

import dataclasses
import math
import os
from pathlib import Path

import numpy as np
import pytest
from a121_golden import depth_filter
from trim_craft import minipoc_craft, solve

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.plant import TRUTH_NAMES, ControlEntry, Run, StateEntry, load_run
from hydrosandbox.sensors.element import Status
from hydrosandbox.sim.simulator import VISCOUS_SETTING_KIND
from hydrosandbox.sim.trim import TRIM_NOT_SYMMETRIC_KIND, TRIM_OUTSIDE_LIMITS_KIND
from hydrosandbox.solver.drag_tables import (
    DRAG_TABLE_LOW_CONFIDENCE_KIND,
    DRAG_TABLE_OPEN_SWEEP_KIND,
)

pytestmark = pytest.mark.gpu

ROOT = Path(__file__).parents[2]
RUN_FILE = ROOT / "vessels" / "minipoc" / "plant.py"
SIFLY_RUN_FILE = ROOT / "vessels" / "sifly" / "plant.py"


@pytest.fixture(scope="module")
def made() -> tuple[hs.Simulator, hs.Trim]:
    """The simulator and the trim of the frozen typed MiniPOC."""
    setup = minipoc_craft()
    return setup.sim, solve(setup).trim


def _controls(sim: hs.Simulator) -> tuple[ControlEntry, ...]:
    return tuple(ControlEntry(control.name) for control in sim.craft.controls())


def test_run_takes_the_truth_the_things_and_each_control(made):
    sim, trim = made
    things = tuple(StateEntry(str(t.speed if isinstance(t, hs.Propeller) else t.angle))
                   for t in sim.craft.things())
    run = Run(sim, trim, states=(*(StateEntry(name) for name in TRUTH_NAMES), *things),
              controls=_controls(sim))
    assert len(run.states) == 13 + len(things)
    # The default period: the MPC period of the firmware, 20 ms (ruling P18, Denis 2026-12-16;
    # `fw/a55-mpc/Kconfig` FCS_MPC_PERIOD_MS at 86d15a9).
    assert run.controller_period_s == 0.02
    assert run.stale_periods == 2
    assert run.sea is None
    assert Run(sim, trim).controls == ()


def test_run_refuses_a_trim_of_another_simulator(made):
    sim, trim = made
    other = dataclasses.replace(trim, made_by={**trim.made_by, "craft": "0" * 16})
    with pytest.raises(InvalidDefinition, match="trim .*another simulator"):
        Run(sim, other)


@pytest.mark.parametrize("period_s", [0.0123, 0.0, -0.05, math.nan, math.inf])
def test_run_refuses_a_controller_period_that_is_no_whole_count_of_steps(made, period_s):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match="controller_period_s"):
        Run(sim, trim, controller_period_s=period_s)


@pytest.mark.parametrize("periods", [1, 0, -1, 2.0, True])
def test_run_refuses_a_stale_limit_below_2_periods_or_that_is_not_an_int(made, periods):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match="stale_periods") as caught:
        Run(sim, trim, stale_periods=periods)  # pyright: ignore[reportArgumentType]
    assert caught.value.data["field"] == "stale_periods"


def test_run_takes_a_stale_limit_of_2_or_more_periods(made):
    sim, trim = made
    assert Run(sim, trim, stale_periods=2).stale_periods == 2
    assert Run(sim, trim, stale_periods=5).stale_periods == 5


def test_run_takes_a_controller_period_of_one_step(made):
    sim, trim = made
    assert Run(sim, trim, controller_period_s=sim.solve.dt_s).controller_period_s == sim.solve.dt_s


def test_run_has_the_body_origin_as_controller_point_by_default(made):
    sim, trim = made
    assert Run(sim, trim).controller_point_m == (0.0, 0.0, 0.0)
    given = Run(sim, trim, controller_point_m=(0.85, 0.0, -0.135))
    assert given.controller_point_m == (0.85, 0.0, -0.135)


@pytest.mark.parametrize("point", [(0.0, 0.0), (0.0, math.nan, 0.0), (0.0, 0.0, math.inf),
                                   (0.0, 0.0, 0.0, 0.0), (0.0, "0", 0.0), (0.0, True, 0.0), None])
def test_run_refuses_a_controller_point_that_is_not_3_finite_values(made, point):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match="controller_point_m"):
        Run(sim, trim, controller_point_m=point)


def test_run_refuses_more_than_32_states(made):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match="33 states.*at most 32"):
        Run(sim, trim, states=(StateEntry("north_m"),) * 33)


def test_run_refuses_more_than_8_controls(made):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match="9 controls.*at most 8"):
        Run(sim, trim, controls=(*_controls(sim), ControlEntry("flap_port_cmd")))


@pytest.mark.parametrize("source", ["speed_ms", "flap_port.speed", "prop_port.angle",
                                    "no_thing.angle", "flap_port.rate"])
def test_run_refuses_an_unknown_source(made, source):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match=f"source {source!r}"):
        Run(sim, trim, states=(StateEntry("north_m"), StateEntry(source)))


def test_run_takes_the_applied_command_of_each_control_as_a_source(made):
    # Controller design 6.1 item 3 (D4): "<control>.applied" for each control of the craft.
    sim, trim = made
    applied = tuple(StateEntry(f"{control.name}.applied", 0.5)
                    for control in sim.craft.controls())
    run = Run(sim, trim, states=(StateEntry("north_m"), *applied))
    assert [e.source for e in run.states[1:]] == [f"{c.name}.applied"
                                                  for c in sim.craft.controls()]


@pytest.mark.parametrize("source", ["flap_port.applied", "nope.applied", "applied",
                                    "flap_port_cmd.applied.applied"])
def test_run_refuses_an_applied_source_that_is_not_a_control(made, source):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match=f"source {source!r}") as caught:
        Run(sim, trim, states=(StateEntry(source),))
    assert caught.value.data["field"] == "states"
    assert "prop_stbd_cmd.applied" in caught.value.message  # the refusal lists the names


@pytest.mark.parametrize("scale", [0.0, math.nan, math.inf, -math.inf, "2"])
def test_run_refuses_a_scale_that_is_not_a_finite_number_or_is_0(made, scale):
    # Final review of the ROS node: a control scale 0 gave a ZeroDivisionError in the trim
    # controller, a NaN scale NaN values and a fallback with no end and no message.
    sim, trim = made
    with pytest.raises(InvalidDefinition, match="scale") as caught:
        Run(sim, trim, states=(StateEntry("north_m", scale),))  # pyright: ignore[reportArgumentType]
    assert caught.value.data["field"] == "states"
    controls = _controls(sim)
    bad = (dataclasses.replace(controls[0], scale=scale), *controls[1:])
    with pytest.raises(InvalidDefinition, match="scale") as caught:
        Run(sim, trim, controls=bad)
    assert caught.value.data["field"] == "controls"


def test_run_refuses_an_unknown_control(made):
    sim, trim = made
    with pytest.raises(InvalidDefinition, match="control 'flap_cmd'"):
        Run(sim, trim, controls=(*_controls(sim)[:-1], ControlEntry("flap_cmd")))


def test_run_refuses_a_control_named_two_times(made):
    sim, trim = made
    controls = _controls(sim)
    with pytest.raises(InvalidDefinition, match=f"{controls[0].control!r} .*two times"):
        Run(sim, trim, controls=(*controls[:-1], controls[0]))


def test_run_refuses_controls_that_do_not_name_each_control_of_the_craft(made):
    sim, trim = made
    controls = _controls(sim)
    with pytest.raises(InvalidDefinition, match=f"do not name .*{controls[-1].control}"):
        Run(sim, trim, controls=controls[:-1])


BOAT_RUN = """
from trim_craft import boat_craft, coarse_boat_solve, solve
from hydrosandbox.plant import Run

def made():
    setup = boat_craft(settings=coarse_boat_solve("none"))
    return Run(setup.sim, solve(setup).trim, controller_period_s=0.045)
"""


@pytest.mark.parametrize("tail", ["run = made()\n", "run = made\n"])
def test_load_run_gives_the_run_of_a_file(tmp_path, tail):
    file = tmp_path / "boat_run.py"
    file.write_text(BOAT_RUN + tail)
    run = load_run(file)
    assert isinstance(run, Run)
    assert run.controller_period_s == 0.045
    assert run.simulator.craft.name == hs.reference_boat().name


@pytest.mark.parametrize(("name", "text", "match"), [
    ("missing.py", None, "there is no file"),
    ("run.txt", "run = 1\n", "is not a Python file"),
    ("no_run.py", "x = 1\n", "has no name `run`"),
    ("wrong_value.py", "run = 3\n", "`run` is a int"),
    ("wrong_result.py", "def run():\n    return 'a'\n", r"run\(\) gives a str"),
    ("needs_argument.py", "def run(p):\n    return p\n", "TypeError"),
    ("fails.py", "raise RuntimeError('the trim does not converge')\n",
     "RuntimeError: the trim does not converge"),
    ("bad_syntax.py", "run = (\n", "SyntaxError"),
])
def test_load_run_names_the_file_in_each_refusal(tmp_path, name, text, match):
    file = tmp_path / name
    if text is not None:
        file.write_text(text)
    with pytest.raises(InvalidDefinition, match=match) as caught:
        load_run(file)
    assert str(file) in caught.value.message
    assert caught.value.data["file"] == str(file)


def test_load_run_keeps_the_class_of_an_error_of_hydrosandbox(tmp_path):
    file = tmp_path / "unknown.py"
    file.write_text("from hydrosandbox.errors import UnknownKeys\nraise UnknownKeys('no x')\n")
    with pytest.raises(hs.UnknownKeys, match="no x") as caught:
        load_run(file)
    assert str(file) in caught.value.message


def test_the_minipoc_run_file_refuses_with_no_store(monkeypatch):
    monkeypatch.delenv("HS_STORE", raising=False)
    with pytest.raises(InvalidDefinition, match="set the environment variable HS_STORE") as caught:
        load_run(RUN_FILE)
    assert str(RUN_FILE) in caught.value.message


ACCEPTED_BUILD_NOTE_KINDS = (VISCOUS_SETTING_KIND, DRAG_TABLE_LOW_CONFIDENCE_KIND,
                             DRAG_TABLE_OPEN_SWEEP_KIND)
"""The kinds of the "viscous:" build notes of the kept section tables of the MiniPOC."""
LATERAL_ROWS = (hs.rows.force_y, hs.rows.moment_x, hs.rows.moment_z)
"""The rows that the straight motion does not solve (`sim/trim.py`, `TRIM_NOT_SYMMETRIC_KIND`)."""
LONGITUDINAL_ROWS = (hs.rows.force_x, hs.rows.force_z, hs.rows.moment_y)
"""The rows that the straight motion solves."""


def minipoc_trim_stops(trim: hs.Trim) -> list[str]:
    """The findings that stop a MiniPOC trim (controller ruling of 2026-12-20, ledger, Task 5),
    as texts; an empty list: the trim is accepted.

    Why: the trim of the run file of `main` (height 0.15 m, flap 0, pitch free) has 12 health
    lines (measured 2026-12-20, `~/claude-scratch/2026-12-20/minipoc-loop/task5-stop-record.md`):
    9 "viscous:" build notes of the kept section tables and 3 "not symmetric" lines of the
    lateral rows. The trim of the run file of the FS2 controller (height 0.065 m, pitch 0, the
    flaps free) has the same 12 kinds of lines. So the stop is a line that the trim of `main`
    does not have. These two kinds are accepted:

    (a) a build note (origin "build") of the kinds of `ACCEPTED_BUILD_NOTE_KINDS`;
    (b) a line of `TRIM_NOT_SYMMETRIC_KIND` whose subject is a lateral row (force_y, moment_x,
        moment_z).

    A line of another kind (a command at its travel limit, a strut or flow line, a run line) is
    a stop, and so is a longitudinal row (force_x, force_z, moment_y) outside its tolerance. The
    rule reads the fields of the records (`HealthLine.kind`, `origin`, `subject`), not the text.
    Task 6 of the plan applies the same rule in the record script."""
    lateral = tuple((str(row),) for row in LATERAL_ROWS)  # the subject of such a line: its row
    stops = [
        line.text for line in trim.health_lines
        if not ((line.origin == "build" and line.kind in ACCEPTED_BUILD_NOTE_KINDS)
                or (line.kind == TRIM_NOT_SYMMETRIC_KIND and line.subject in lateral))
    ]
    stops.extend(
        f"{row} is {trim.row_left(row):g}, above its tolerance {trim.tolerance_of(row):g}"
        for row in LONGITUDINAL_ROWS if abs(trim.row_left(row)) > trim.tolerance_of(row))
    return stops


class _StubTrim:
    """The fields of a `Trim` that `minipoc_trim_stops` reads: lines, rows left, tolerances."""

    def __init__(self, lines, left=None):
        self.health_lines = tuple(lines)
        self._left = left or {}

    def row_left(self, row):
        return self._left.get(row, 0.0)

    def tolerance_of(self, row):
        return 0.005


def test_the_minipoc_trim_stop_rule_accepts_only_the_two_kinds():
    note =DRAG_TABLE_OPEN_SWEEP_KIND.line("viscous: open sweep", subject=("front_foil",))
    note = dataclasses.replace(note, origin="build")
    roll = TRIM_NOT_SYMMETRIC_KIND.line("moment_x is 0.2", subject=("moment_x",), number=0.2)
    assert minipoc_trim_stops(_StubTrim([note, roll])) == []
    pitch = TRIM_NOT_SYMMETRIC_KIND.line("moment_y is 0.2", subject=("moment_y",), number=0.2)
    run_note = DRAG_TABLE_OPEN_SWEEP_KIND.line("viscous: open sweep", subject=("front_foil",))
    limit = TRIM_OUTSIDE_LIMITS_KIND.line("flap_port at its limit", subject=("flap_port",))
    assert minipoc_trim_stops(_StubTrim([pitch, run_note, limit])) == [
        "moment_y is 0.2", "viscous: open sweep", "flap_port at its limit"]
    assert minipoc_trim_stops(_StubTrim([], {hs.rows.force_z: -0.01})) == [
        "force_z is -0.01, above its tolerance 0.005"]


def golden_echo_width_m() -> float:
    """The echo width of the A121 model that `tests/sensors/test_a121.py` computes; each run
    file computes it again (`echo_width_m`)."""
    weights = depth_filter().astype(np.float64)
    offsets = (np.arange(weights.size) - weights.size // 2) * 0.01
    return math.sqrt((0.080 / (2.0 * math.sqrt(2.0 * math.log(2.0)))) ** 2
                     + float(np.sum(weights * offsets**2)))


@pytest.mark.plant_run
@pytest.mark.skipif("HS_STORE" not in os.environ,
                    reason="needs HS_STORE: the folder of a store with the kept drag tables")
def test_the_minipoc_run_file_loads_and_its_trim_holds_100_steps():
    run = load_run(RUN_FILE)
    sim = run.simulator
    assert len(run.states) == 13 + len(sim.craft.things())
    assert {entry.control for entry in run.controls} == {c.name for c in sim.craft.controls()}
    assert sim.sensors is not None
    width = next(model.echo_width_m for model in sim.sensors.models
                 if isinstance(model, hs.A121Model))
    assert width == golden_echo_width_m()  # the run file computes the width of the golden
    # The period and the trim of the FS2 controller (spec 2026-12-20 section 5.5): 0.05 s, 6 m/s,
    # pitch 0, the flaps free and tied, yaw 0, the FS2 model origin (Gomboc point (0.85, 0,
    # 0.135), HS body (0.85, 0, -0.135)) 0.20 m above calm water, so the body origin is at 0.065 m.
    assert run.controller_period_s == 0.05 and run.controller_point_m == (0.85, 0.0, -0.135)
    flap_port = sim.craft.thing("flap_port", hs.Flap)
    flap_stbd = sim.craft.thing("flap_stbd", hs.Flap)
    assert run.trim[hs.flight.speed] == 6.0
    assert run.trim[hs.flight.pitch] == 0.0
    assert run.trim[hs.flight.height] == pytest.approx(0.065, abs=1e-15)
    assert run.trim[hs.flight.height] - run.controller_point_m[2] == pytest.approx(0.20, abs=1e-12)
    assert run.trim.role(flap_port.command) == "solved"
    assert run.trim.role(hs.flight.pitch) == "pinned"
    assert run.trim[flap_stbd.command] == run.trim[flap_port.command]
    assert run.trim[sim.craft.thing("yaw_port", hs.Joint).command] == 0.0
    assert minipoc_trim_stops(run.trim) == []
    state, command = sim.state(run.trim), sim.command(run.trim)
    names: set[str] = set()
    measured: dict[str, list[float]] = {"radar_port": [], "radar_stbd": []}
    for _ in range(100):  # 0.5 s: the tracker leaves ACQUIRING after 39 frames (about 0.1 s)
        out = sim.advance(state, command)
        assert out.stepped, out.health
        names.update(sample.sensor for sample in out.samples)
        for sample in out.samples:
            if sample.sensor in measured and sample.status is Status.MEASURED:
                measured[sample.sensor].append(sample.value.distance_m)
    assert names == {"radar_port", "radar_stbd", "imu"}
    # The expected range of each radar of minipoc.py at the trim (roll 0, no sea): the radar at
    # body (x, y, z) = (1.7901, +-0.145, -0.2019) is H = h + x sin(pitch) - z cos(pitch) above
    # calm water. Its boresight is body +z, so the slant range to the flat water along it is
    # H / cos(pitch). With h = 0.065 m and pitch 0 (the pins): H = 0.065 + 0.2019 = 0.2669 m, and
    # the slant range is H. Before (the trim of 2026-12-15: h = 0.15 m, pitch -0.0500 rad) it was
    # 0.2624 m; then 151 MEASURED samples of each radar had the mean 0.2639 m (port) and 0.2645 m
    # (starboard), standard deviation 15 mm (the range noise 14.79 mm), extremes 0.222 m and
    # 0.314 m. So each sample is checked against 5 range noises (0.074 m) and the mean against
    # 0.01 m (the converged cone bias of the model is about H mss / 2 = 2.6 mm).
    pitch = run.trim[hs.flight.pitch]
    for name, distances in measured.items():
        x, _, z = sim.craft.part(name, hs.HeightRadar).position_m
        expected = (run.trim[hs.flight.height] + x * math.sin(pitch) - z * math.cos(pitch)) \
            / math.cos(pitch)
        assert expected == pytest.approx(0.2669, abs=1e-4), name  # 0.065 + 0.2019 at pitch 0
        assert len(distances) > 100, (name, len(distances))
        assert abs(float(np.mean(distances)) - expected) < 0.01, (name, np.mean(distances))
        assert max(abs(d - expected) for d in distances) < 5 * 0.01479, name


def test_the_sifly_run_file_refuses_with_no_store(monkeypatch):
    monkeypatch.delenv("HS_STORE", raising=False)
    with pytest.raises(InvalidDefinition, match="set the environment variable HS_STORE") as caught:
        load_run(SIFLY_RUN_FILE)
    assert str(SIFLY_RUN_FILE) in caught.value.message


@pytest.fixture(scope="module")
def sifly_run() -> Run:
    """The run of the SiFly run file, loaded one time for the module with `HS_STORE` set to the
    folder of `HS_STORE_SIFLY`."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HS_STORE", os.environ["HS_STORE_SIFLY"])
        return load_run(SIFLY_RUN_FILE)


needs_sifly_store = pytest.mark.skipif(
    "HS_STORE_SIFLY" not in os.environ,
    reason="needs HS_STORE_SIFLY: the folder of a store with the kept drag tables of the SiFly")


@pytest.mark.plant_run
@needs_sifly_store
def test_the_sifly_run_file_loads_in_contract_order(sifly_run):
    run = sifly_run
    sim = run.simulator
    # 19 states (controller design 6.1 item 3, D4): x16 to x18 are the applied commands.
    assert [e.source for e in run.states] == [
        *TRUTH_NAMES, "elevator_p.angle", "elevator_s.angle", "shaft.speed",
        "elevator_p_cmd.applied", "elevator_s_cmd.applied", "shaft_cmd.applied"]
    assert len(run.states) == 19
    assert [e.control for e in run.controls] == ["elevator_p_cmd", "elevator_s_cmd", "shaft_cmd"]
    assert all(e.scale == 1.0 for e in (*run.states, *run.controls))
    assert run.controller_period_s == 0.05
    assert round(0.05 / sim.solve.dt_s) == 10  # T1: dt 5 ms (sifly.py solve)
    assert sim.sensors is not None
    radars = [m for m in sim.sensors.models if isinstance(m, hs.A121Model)]
    assert len(radars) == 2
    assert all(m.start_m == 0.10 for m in radars)  # ruling PR4, no source
    # The copy of `echo_width_m` in the SiFly run file (a run file imports no other run file).
    assert all(m.echo_width_m == golden_echo_width_m() for m in radars)


@pytest.mark.plant_run
@needs_sifly_store
def test_the_sifly_trim(sifly_run):
    run = sifly_run
    sim, trim = run.simulator, run.trim
    craft = sim.craft
    panel_p = craft.thing("elevator_p", hs.MovingPanel)
    panel_s = craft.thing("elevator_s", hs.MovingPanel)
    shaft = craft.thing("shaft", hs.Propeller)
    # The pins and the tie of design 5.12.
    assert trim[hs.flight.speed] == 6.0
    assert trim[hs.flight.height] == 0.20
    assert trim[panel_s.command] == trim[panel_p.command]
    # The limits of the craft (sifly.py: PANEL_LIMITS_DEG, SHAFT_LIMITS_REVPS), not a pass band
    # of the model.
    assert -math.radians(20.0) <= trim[panel_p.command] <= math.radians(20.0)
    assert 0.0 <= trim[shaft.command] <= 90.0
    state, command = sim.state(trim), sim.command(trim)
    names: set[str] = set()
    measured: dict[str, list[float]] = {"a121_left": [], "a121_right": []}
    for number in range(100):  # 0.5 s at dt 5 ms
        out = sim.advance(state, command)
        assert out.stepped, out.health
        if number == 0:
            # The hydrodynamic load without the thrust (the pattern of
            # tests/sim/test_advance_force_balance.py:302-304): the lattice and the section and
            # junction drag of each lifting part, and the pod drag. Drag opposes the motion.
            lifting = sum((out.loads.of(part).wrench_body
                           + out.loads.of(part).viscous_wrench_body
                           for part in craft.lifting_parts()), np.zeros(6))
            pod = out.loads.of(craft.part("pod", hs.Pod)).wrench_body
            assert (lifting + pod)[0] < 0.0, (lifting + pod)
        names.update(sample.sensor for sample in out.samples)
        for sample in out.samples:
            if sample.sensor in measured and sample.status is Status.MEASURED:
                measured[sample.sensor].append(sample.value.distance_m)
    assert names == {"a121_left", "a121_right", "vn300"}
    # The expected range of each radar at the trim (roll 0, no sea), the formula of the MiniPOC
    # test above: the radar at body (x, y, z) is H = h + x sin(pitch) - z cos(pitch) above calm
    # water and the slant range along its boresight (body +z) is H / cos(pitch). The radars of
    # sifly.py are at x = 0, z = 0, so H is the pin 0.20 m. The tolerances are those of the
    # MiniPOC test: more than 100 MEASURED samples, the mean within 0.01 m, each sample within
    # 5 range noises.
    pitch = trim[hs.flight.pitch]
    for name, distances in measured.items():
        x, _, z = craft.part(name, hs.HeightRadar).position_m
        height = trim[hs.flight.height] + x * math.sin(pitch) - z * math.cos(pitch)
        assert height == 0.20, name
        expected = height / math.cos(pitch)
        assert len(distances) > 100, (name, len(distances))
        assert abs(float(np.mean(distances)) - expected) < 0.01, (name, np.mean(distances))
        assert max(abs(d - expected) for d in distances) < 5 * 0.01479, name
