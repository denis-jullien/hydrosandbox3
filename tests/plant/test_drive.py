"""The drive of the plant (`hydrosandbox.plant.drive`; POC hydraulics design 5.2, 5.4 and 5.5,
`docs/superpowers/specs/2026-12-22-poc-hydraulics-design.md`): a model outside `advance` moves
things of the craft.

The craft is the frozen typed MiniPOC with its section tables (`built_crafts.typed_tables`): the
hinge load of a flap comes from them. `lagged` has the craft with its eight actuators, `driven`
the same craft with no actuator on the two flaps, the two rakes and the two yaw joints. The drive
is `LagDrive` of `tests/lag_drive.py`. Each simulator and its trim are made one time for the
module.
"""

import dataclasses
import math
from collections.abc import Mapping
from typing import Any

import numpy as np
import pytest
from built_crafts import typed_project, typed_tables
from lag_drive import DriveMaker, LagDrive
from panel_wing import SPEED_MS as PANEL_SPEED_MS
from panel_wing import panel_solve, tail_craft
from trim_craft import TrimSetup, solve

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.health import Kind
from hydrosandbox.plant import (
    DRIVE_FAULT_KIND,
    CommandMessage,
    DriveFault,
    DriveStep,
    Plant,
    Run,
    StepRecord,
    core,
    load_of,
    loads_of,
)
from hydrosandbox.plant.drive import NO_LAWS, LoadLaw
from hydrosandbox.sim.actuators import COMMAND_LIMITED_KIND
from hydrosandbox.sim.advance import COMMAND_NOT_FINITE_KIND

pytestmark = pytest.mark.gpu

SIX = ("flap_port", "flap_stbd", "rake_port", "rake_stbd", "yaw_port", "yaw_stbd")
TAU_S = 0.05
"""The time constant of the six actuators of the typed MiniPOC."""

A = hs.Sea.regular(height_m=0.1, period_s=2.0, from_deg=0.0)
"""The small regular sea of `test_core.py`; no band is checked on its values."""

type Made = tuple[hs.Simulator, hs.Trim]


def _made(craft: hs.Craft, tables: bool = True) -> Made:
    """The simulator and the trim of `craft`, with the pins and the ties of `minipoc_craft`."""
    plan = typed_project("minipoc").solve
    if tables:
        plan = dataclasses.replace(plan, tables=typed_tables("minipoc"), transition="tripped")
    sim = hs.build(craft, hs.mesh(craft, plan), plan)
    flap, yaw = craft.thing("flap_port", hs.Flap), craft.thing("yaw_port", hs.Joint)
    rake = craft.thing("rake_port", hs.Joint).command
    pins = {hs.flight.speed: plan.reference_speed_ms, flap.command: 0.0, yaw.command: 0.0}
    ties = {
        craft.thing("flap_stbd", hs.Flap).command: flap.command,
        craft.thing("yaw_stbd", hs.Joint).command: yaw.command,
        craft.thing("rake_stbd", hs.Joint).command: rake,
        craft.thing("prop_stbd", hs.Propeller).command:
            craft.thing("prop_port", hs.Propeller).command,
    }
    return sim, solve(TrimSetup(sim, craft, pins, ties, rake)).trim


@pytest.fixture(scope="module")
def lagged() -> Made:
    return _made(typed_project("minipoc").craft)


@pytest.fixture(scope="module")
def driven() -> Made:
    return _made(typed_project("minipoc").craft.without_actuators(*SIX))


@pytest.fixture(scope="module")
def no_tables() -> Made:
    return _made(typed_project("minipoc").craft.without_actuators(*SIX), tables=False)


def _plant(made: Made, maker: DriveMaker[Any] | None = None) -> tuple[Plant, DriveMaker[Any]]:
    maker = DriveMaker(lambda: LagDrive(SIX)) if maker is None else maker
    return Plant(Run(*made, drive=maker)), maker


def _offer(plant: Plant, command: hs.Command, **changed: float) -> None:
    """Give `command` to the plant, with the values `changed` by control name."""
    values = {c.name: v for c, v in command.values.items()} | changed
    record = plant.record
    assert plant.offer(CommandMessage(record.time_s, record.epoch, -1, tuple(values),
                                      tuple(values.values()))) is None


def _hex(values: Mapping[str, float]) -> dict[str, str]:
    return {name: float(value).hex() for name, value in values.items()}


def _truth_bits(record: StepRecord) -> tuple[str, ...]:
    t = record.truth
    return tuple(float(v).hex() for v in (*t.position_ned_m, *t.quaternion_wxyz,
                                          *t.velocity_body_ms, *t.rate_body_rads))


def test_a_drive_with_the_lag_law_flies_the_bits_of_the_lag(lagged, driven):
    angles = [{str(h): v for h, v in trim.angles.items()} for _, trim in (lagged, driven)]
    assert _hex(angles[0]) == _hex(angles[1])
    lag = Plant(Run(*lagged))
    drive, _ = _plant(driven, DriveMaker(lambda: LagDrive(SIX, TAU_S)))
    for (sim, trim), plant in ((lagged, lag), (driven, drive)):
        _offer(plant, sim.command(trim), flap_port_cmd=math.radians(2.0),
               flap_stbd_cmd=math.radians(2.0))
    for step in range(1, 51):
        a, b = lag.step(), drive.step()
        assert a.step == b.step == step
        assert _truth_bits(a) == _truth_bits(b), step
        assert _hex(a.actuators) == _hex(b.actuators), step
        assert a.strip_force_n is not None and b.strip_force_n is not None
        assert np.array_equal(a.strip_force_n, b.strip_force_n)
    assert drive.record.actuators["flap_port.angle"] == pytest.approx(math.radians(2.0), rel=0.01)


def test_the_command_of_the_record_is_that_of_the_controller(driven):
    sim, trim = driven
    plant, maker = _plant(driven)
    base = sim.command(trim)
    _offer(plant, base, flap_port_cmd=0.03)
    record = plant.step()
    assert dict(record.command) == {c.name: v for c, v in base.values.items()} | {
        "flap_port_cmd": 0.03}
    drive = maker.made[-1]
    assert {n: record.actuators[f"{n}.angle"] for n in SIX} == drive.angles
    assert 0.0 < record.actuators["flap_port.angle"] < 0.03
    assert record.drive["p"] == 1.0


def test_the_loads_are_those_of_the_step_before(driven, monkeypatch):
    sim, trim = driven
    outs: list[Any] = []
    real = sim.advance

    def advance(state: Any, command: hs.Command, **kwargs: Any) -> Any:
        outs.append(real(state, command, **kwargs))
        return outs[-1]

    monkeypatch.setattr(sim, "advance", advance)
    plant, maker = _plant(driven)
    drive = maker.made[-1]
    ((angles, at_start),) = drive.starts
    assert angles == {n: trim.angles[sim.craft.thing(n).angle] for n in SIX}
    assert at_start == loads_of(sim.craft, SIX, outs[0])
    flap, rake = sim.craft.thing("flap_port", hs.Flap), sim.craft.thing("rake_port", hs.Joint)
    assert at_start["flap_port"] == outs[0].flap_load_of(flap).section_nm != 0.0
    assert at_start["rake_port"] == outs[0].joint_load_of(rake).total_nm != 0.0
    assert {n: plant.record.drive[f"load.{n}"] for n in SIX} == at_start
    assert {n: load_of(craft_thing, outs[0]) for n in SIX
            if not isinstance(craft_thing := sim.craft.thing(n), hs.Propeller)} == at_start
    _offer(plant, sim.command(trim), flap_port_cmd=0.03)
    records = [plant.step() for _ in range(4)]
    assert len(outs) == 5  # the throwaway step of the start, then one call for each step
    given = [loads for _, loads, _ in drive.steps]
    assert given == [loads_of(sim.craft, SIX, out) for out in outs[:4]]
    assert given[1] != given[2]
    for record, loads in zip(records, given, strict=True):
        assert {n: record.drive[f"load.{n}"] for n in SIX} == loads
    assert all(dt_s == plant.dt_s for _, _, dt_s in drive.steps)


def test_the_drive_does_not_step_while_the_plant_waits(driven):
    plant, maker = _plant(driven)
    for _ in range(10):
        assert plant.step().step == 0
    assert maker.made[-1].steps == []


def test_the_drive_does_not_step_while_the_lockstep_waits(driven):
    sim, trim = driven
    maker = DriveMaker(lambda: LagDrive(SIX))
    plant = Plant(Run(sim, trim, controller_period_s=2 * sim.solve.dt_s, drive=maker),
                  lockstep=True)
    drive, base = maker.made[-1], sim.command(trim)

    def answer(step: int) -> None:
        assert plant.offer(CommandMessage(
            plant.record.time_s, 0, step, tuple(c.name for c in base.values),
            tuple(base.values.values()))) is None

    answer(-1)
    for steps in (0, 2):
        for _ in range(3):
            assert plant.step().step == steps == len(drive.steps)
        assert plant.record.notes == (f"waits for the answer of step {steps}",)
        answer(steps)
        assert [plant.step().step for _ in range(2)] == [steps + 1, steps + 2]
        assert len(drive.steps) == steps + 2


def test_warm_does_not_step_the_drive(driven):
    sim, trim = driven
    plant, maker = _plant(driven)
    _offer(plant, sim.command(trim))
    before = plant.record
    plant.warm()
    assert plant.record == before
    assert maker.made[-1].steps == [] and len(maker.made[-1].starts) == 1


def test_a_reset_closes_the_drive_and_makes_a_new_one(driven):
    sim, trim = driven
    plant, maker = _plant(driven)
    check, first = maker.made  # the drive of the check of `Run`, then that of the plant
    assert check.closed == 1 and check.starts == []
    _offer(plant, sim.command(trim), flap_port_cmd=0.03)
    before = [plant.step() for _ in range(3)]
    assert first.closed == 0
    plant.reset()
    drives = maker.made[1:]
    assert len(drives) == 2 and first.closed == 1 and drives[1].closed == 0
    assert sum(len(d.starts) for d in drives) == 2
    _offer(plant, sim.command(trim), flap_port_cmd=0.03)
    after = [plant.step() for _ in range(3)]
    assert [(_truth_bits(r), r.actuators, r.drive) for r in before] == \
        [(_truth_bits(r), r.actuators, r.drive) for r in after]


def test_close_closes_the_drive_one_time_and_a_reset_flies_again(driven):
    sim, trim = driven
    plant, maker = _plant(driven)
    _offer(plant, sim.command(trim))
    plant.close()
    plant.close()
    assert maker.made[-1].closed == 1
    assert not plant.ready() and plant.step().step == 0
    assert plant.record.notes == ("drive closed",) and not plant.record.command_active
    plant.reset()
    _offer(plant, sim.command(trim))
    assert plant.step().step == 1


def test_a_reference_is_limited_with_a_line(driven):
    sim, trim = driven
    plant, maker = _plant(driven)
    _offer(plant, sim.command(trim), flap_port_cmd=1.0)
    record = plant.step()
    high = sim.craft.thing("flap_port", hs.Flap).limits_rad[1]
    assert maker.made[-1].steps[0][0]["flap_port"] == high
    (line,) = [x for x in record.health_lines if x.kind == COMMAND_LIMITED_KIND]
    assert "flap_port_cmd is 1 rad" in line.text and line.subject == ("flap_port_cmd",)
    assert line.number == 1.0 - high
    assert (line.origin, line.step) == ("step", 0)
    assert record.command["flap_port_cmd"] == 1.0


class _NotFinite(LagDrive):
    """The second step gives an angle that is not finite."""

    def step(self, references: Mapping[str, float], loads: Mapping[str, float],
             dt_s: float,
             laws: Mapping[str, LoadLaw] = NO_LAWS) -> DriveStep:
        found = super().step(references, loads, dt_s)
        if len(self.steps) == 2:
            return DriveStep({**found.angles, "rake_stbd": math.nan}, found.signals)
        return found


class _Faulty(LagDrive):
    """The second step raises `DriveFault`."""

    def step(self, references: Mapping[str, float], loads: Mapping[str, float],
             dt_s: float,
             laws: Mapping[str, LoadLaw] = NO_LAWS) -> DriveStep:
        if len(self.steps) == 1:
            raise DriveFault("the test model stopped")
        return super().step(references, loads, dt_s)


def _stops_at_the_second_step(made: Made, kind: type[LagDrive], words: str) -> None:
    sim, trim = made
    # The check of `Run`, then the drive of the plant; the drive after the reset has no fault.
    maker = DriveMaker(lambda: (kind if len(maker.made) < 2 else LagDrive)(SIX))
    plant, _ = _plant(made, maker)
    _offer(plant, sim.command(trim), flap_port_cmd=0.03)
    good = plant.step()
    record = plant.step()
    assert not plant.ready()
    assert record.notes == ("faulted",) and not record.command_active
    assert (record.step, record.time_s) == (good.step, good.time_s) == (1, plant.dt_s)
    assert record.truth == good.truth and record.actuators == good.actuators
    assert record.drive == good.drive != {}  # the signals and the loads of the step before
    assert record.samples == ()
    (line,) = record.health_lines
    assert line.kind == DRIVE_FAULT_KIND and line.kind.fault and line.step == 1
    assert "drive" in line.text and words in line.text
    assert plant.step() == record
    plant.reset()
    assert maker.made[1].closed == 1
    _offer(plant, sim.command(trim))
    assert plant.step().step == 1


def test_an_angle_that_is_not_finite_stops_the_plant(driven):
    _stops_at_the_second_step(driven, _NotFinite, "rake_stbd = nan")


def test_a_drive_fault_stops_the_plant(driven):
    _stops_at_the_second_step(driven, _Faulty, "the test model stopped")


def test_an_angle_that_is_missing_stops_the_plant(driven):
    class Missing(LagDrive):
        def step(self, references: Mapping[str, float], loads: Mapping[str, float],
                 dt_s: float,
                 laws: Mapping[str, LoadLaw] = NO_LAWS) -> DriveStep:
            found = super().step(references, loads, dt_s)
            if len(self.steps) < 2:
                return found
            return DriveStep({n: a for n, a in found.angles.items() if n != "yaw_port"},
                             found.signals)

    _stops_at_the_second_step(driven, Missing, "yaw_port")


def _flies_after_a_reset(plant: Plant, base: hs.Command) -> None:
    epoch = plant.record.epoch
    record = plant.reset()
    assert (record.epoch, record.step, record.notes) == (
        epoch + 1, 0, ("waits for the first command",))
    _offer(plant, base)
    assert plant.step().step == 1 and plant.ready()


@pytest.mark.parametrize("place", ["drive", "advance"])
def test_another_error_of_a_step_stops_the_plant_and_comes_out(driven, monkeypatch, place):
    # The drive is ahead of the craft after such an error: the plant must not fly on.
    class Broken(LagDrive):
        def step(self, references: Mapping[str, float], loads: Mapping[str, float],
                 dt_s: float,
                 laws: Mapping[str, LoadLaw] = NO_LAWS) -> DriveStep:
            if len(self.steps) == 1:
                raise RuntimeError("a fault of the code")
            return super().step(references, loads, dt_s)

    sim, trim = driven
    maker = DriveMaker(lambda: (Broken if place == "drive" and len(maker.made) == 1
                                else LagDrive)(SIX))
    plant, _ = _plant(driven, maker)
    _offer(plant, sim.command(trim))
    good = plant.step()

    def no_advance(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("a fault of the code")

    with monkeypatch.context() as patch:
        if place == "advance":
            patch.setattr(sim, "advance", no_advance)
        with pytest.raises(RuntimeError, match="a fault of the code"):
            plant.step()
    assert not plant.ready()
    record = plant.record
    assert record.notes == ("faulted",) and not record.command_active
    assert record.step == 1 and record.truth == good.truth
    count = len(maker.made[1].steps)
    assert plant.step().step == 1 and len(maker.made[1].steps) == count
    _flies_after_a_reset(plant, sim.command(trim))


@pytest.mark.parametrize("place", ["constructor", "start"])
def test_another_error_at_a_reset_leaves_no_record_of_the_old_epoch(driven, place):
    class Broken(LagDrive):
        def start(self, angles: Mapping[str, float], loads: Mapping[str, float]) -> DriveStep:
            raise RuntimeError("a fault of the code")

    calls: list[int] = []

    def make() -> LagDrive:
        calls.append(1)
        if len(calls) != 3:  # the check of `Run`, the first plant start, then the reset
            return LagDrive(SIX)
        if place == "constructor":
            raise RuntimeError("a fault of the code")
        return Broken(SIX)

    sim, trim = driven
    plant, maker = _plant(driven, DriveMaker(make))
    _offer(plant, sim.command(trim))
    plant.step()
    with pytest.raises(RuntimeError, match="a fault of the code"):
        plant.reset()
    record = plant.record
    assert (record.epoch, record.step, record.time_s) == (1, 0, 0.0)
    assert record.notes == ("faulted",) and not plant.ready()
    assert all(drive.closed == 1 for drive in maker.made)
    _flies_after_a_reset(plant, sim.command(trim))


@pytest.mark.parametrize(("call", "steps"), [(1, 0), (3, 1)])
def test_a_fault_of_advance_stops_the_plant(driven, monkeypatch, call, steps):
    # Call 1 of `advance` is the throwaway step of the start; call 3 is the second step.
    sim, trim = driven
    prop = sim.craft.thing("prop_port", hs.Propeller).command
    real, calls = sim.advance, []

    def advance(state: Any, command: hs.Command, **kwargs: Any) -> Any:
        calls.append(1)
        return real(state, command.with_(prop, math.nan) if len(calls) == call else command,
                    **kwargs)

    monkeypatch.setattr(sim, "advance", advance)
    plant, maker = _plant(driven)
    _offer(plant, sim.command(trim))
    for _ in range(steps + 1):
        plant.step()
    record = plant.record
    assert record.step == steps and record.notes == ("faulted",) and not record.command_active
    assert COMMAND_NOT_FINITE_KIND in [line.kind for line in record.health_lines]
    assert not plant.ready() and len(calls) == call
    assert sum(len(d.starts) for d in maker.made) == (0 if call == 1 else 1)
    _flies_after_a_reset(plant, sim.command(trim))


def test_the_sea_reaches_the_step_of_a_run_with_a_drive(lagged, driven):
    maker = DriveMaker(lambda: LagDrive(SIX, TAU_S))
    plants = [Plant(Run(*lagged, sea=A)), Plant(Run(*driven, sea=A, drive=maker)),
              Plant(Run(*driven, drive=maker))]
    for plant in plants:
        _offer(plant, driven[0].command(driven[1]) if plant is not plants[0]
               else lagged[0].command(lagged[1]))
    for _ in range(5):
        lag, sea, calm = (_truth_bits(plant.step()) for plant in plants)
        assert sea == lag
        assert sea != calm


def test_the_loads_of_the_start_are_those_in_the_sea(driven):
    sim, trim = driven
    maker = DriveMaker(lambda: LagDrive(SIX))
    Plant(Run(sim, trim, sea=A, drive=maker))
    ((_, at_start),) = maker.made[-1].starts
    in_sea, calm = (loads_of(sim.craft, SIX, sim.advance(sim.state(trim), sim.command(trim),
                                                         sea=sea)) for sea in (A, None))
    assert at_start == in_sea != calm


def test_the_health_lines_of_the_drive_reach_the_record(driven):
    kind = Kind("a_test_drive_line")

    class Talks(LagDrive):
        def start(self, angles: Mapping[str, float], loads: Mapping[str, float]) -> DriveStep:
            found = super().start(angles, loads)
            return DriveStep(found.angles, found.signals, (kind.line("the start"),))

        def step(self, references: Mapping[str, float], loads: Mapping[str, float],
                 dt_s: float,
                 laws: Mapping[str, LoadLaw] = NO_LAWS) -> DriveStep:
            found = super().step(references, loads, dt_s)
            return DriveStep(found.angles, found.signals,
                             (kind.line(f"step {len(self.steps)}"),))

    def lines(record: StepRecord) -> list[tuple[str, str, int | None]]:
        return [(x.text, x.origin, x.step) for x in record.health_lines if x.kind == kind]

    sim, trim = driven
    plant, _ = _plant(driven, DriveMaker(lambda: Talks(SIX)))
    assert lines(plant.record) == [("the start", "step", 0)]
    _offer(plant, sim.command(trim))
    assert lines(plant.step()) == [("step 1", "step", 0)]
    assert lines(plant.step()) == [("step 2", "step", 1)]


def test_a_drive_fault_of_the_start_stops_the_plant(driven):
    class NoStart(LagDrive):
        def start(self, angles: Mapping[str, float], loads: Mapping[str, float]) -> DriveStep:
            raise DriveFault("no start")

    sim, trim = driven
    plant, maker = _plant(driven, DriveMaker(lambda: NoStart(SIX)))
    _offer(plant, sim.command(trim))
    assert not plant.ready() and plant.record.notes == ("faulted",)
    (line,) = plant.record.health_lines
    assert line.kind == DRIVE_FAULT_KIND and "no start" in line.text and line.step == 0
    assert plant.step().step == 0 and maker.made[-1].steps == []


def test_a_drive_fault_of_the_start_keeps_the_limited_lines(driven, monkeypatch):
    class NoStart(LagDrive):
        def start(self, angles: Mapping[str, float], loads: Mapping[str, float]) -> DriveStep:
            raise DriveFault("no start")

    # The flap of the trim is at 0; a travel that starts at 0.01 rad limits its command.
    real = core.travel_of
    monkeypatch.setattr(core, "travel_of", lambda thing: (0.01, 0.2)
                        if thing.name == "flap_port" else real(thing))
    plant, _ = _plant(driven, DriveMaker(lambda: NoStart(SIX)))
    limited, fault = plant.record.health_lines
    assert limited.kind == COMMAND_LIMITED_KIND and limited.subject == ("flap_port_cmd",)
    assert fault.kind == DRIVE_FAULT_KIND and "no start" in fault.text
    assert limited.step == fault.step == 0


def test_another_error_of_the_start_closes_the_drive(driven):
    class Broken(LagDrive):
        def start(self, angles: Mapping[str, float], loads: Mapping[str, float]) -> DriveStep:
            raise RuntimeError("a fault of the code")

    maker = DriveMaker(lambda: Broken(SIX))
    with pytest.raises(RuntimeError, match="a fault of the code"):
        _plant(driven, maker)
    assert [d.closed for d in maker.made] == [1, 1]


@pytest.mark.parametrize(("made", "things", "match"), [
    ("lagged", ("flap_port",), "flap_port.*has an actuator"),
    ("driven", ("flap_prt",), "flap_prt.*not in the craft"),
    ("driven", ("prop_port",), "prop_port.*propeller"),
    ("no_tables", ("flap_port",), "flap_port.*section tables"),
])
def test_the_run_refuses(request, made, things, match):
    maker = DriveMaker(lambda: LagDrive(things))
    with pytest.raises(InvalidDefinition, match=match) as caught:
        Run(*request.getfixturevalue(made), drive=maker)
    assert caught.value.data["field"] == "drive"
    assert [d.closed for d in maker.made] == [1]


def test_the_run_refuses_a_moving_panel():
    craft = tail_craft().without_actuators("panel_p", "panel_s")
    plan = dataclasses.replace(panel_solve(), free_surface="none")
    sim = hs.build(craft, hs.mesh_unchecked(craft, plan), plan)
    port, stbd = (craft.thing(f"panel_{side}", hs.MovingPanel).command for side in "ps")
    trim = sim.trim_problem(motion=hs.STRAIGHT, ties={stbd: port}).solve(
        {hs.flight.surge: PANEL_SPEED_MS})
    maker = DriveMaker(lambda: LagDrive(("panel_p",)))
    with pytest.raises(InvalidDefinition, match="panel_p.*moving panel.*no hinge load") as caught:
        Run(sim, trim, controller_period_s=sim.solve.dt_s, drive=maker)
    assert caught.value.data["field"] == "drive"
    assert [d.closed for d in maker.made] == [1]


def test_a_joint_needs_no_section_tables(no_tables):
    assert Run(*no_tables, drive=lambda: LagDrive(("rake_port",))).drive is not None


def test_a_run_with_no_drive_has_no_drive_signals(lagged):
    sim, trim = lagged
    plant = Plant(Run(sim, trim))
    assert plant.record.drive == {}
    _offer(plant, sim.command(trim))
    assert plant.step().drive == {}
    plant.close()  # nothing to close: the plant goes on
    assert plant.step().step == 2
