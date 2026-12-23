"""The plant core (`hydrosandbox.plant.core`; ROS node design 5.1): the run state and the rules
of a step (the start wait, the stale command, the reset, the lockstep, the sea fade).

The simulator is the frozen typed MiniPOC of `tests/trim_craft.py` with one VN-300 part and a
suite of one `Vn300Model`, so that a step gives samples. The simulator and its trim are built
one time for the module. A spy on `sim.advance` (monkeypatch) records the sea of each step, or
puts a value that is not finite into the command of one step (the gate refuses such a value, so
it cannot come through `Plant.offer`).
"""

import dataclasses
import math
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from built_crafts import typed_project
from trim_craft import TrimSetup, solve

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.plant import (
    CommandMessage,
    Fade,
    Plant,
    Refusal,
    Run,
    StepRecord,
    load_run,
)

pytestmark = pytest.mark.gpu

A = hs.Sea.regular(height_m=0.1, period_s=2.0, from_deg=0.0)
"""A small regular sea (one component); no band is checked on its values."""


def _big(n: int) -> hs.Sea:
    return hs.Sea.from_table(np.full(n, 0.001), np.linspace(1.0, 3.0, n), np.zeros(n),
                             np.zeros(n))


@pytest.fixture(scope="module")
def made() -> tuple[hs.Simulator, hs.Trim]:
    """The typed MiniPOC with the VN-300 part "imu" (its place has no source: a test place) and
    a suite of one `Vn300Model`, and its trim (the pins and ties of `minipoc_craft`)."""
    project = typed_project("minipoc")
    craft = project.craft.with_parts(hs.Vn300("imu", (1.0, 0.0, -0.3)))
    suite = hs.SensorSuite((hs.Vn300Model("imu", "imu"),), seed=1)
    sim = hs.build(craft, hs.mesh(craft, project.solve), project.solve, sensors=suite)
    flap, yaw = craft.thing("flap_port", hs.Flap), craft.thing("yaw_port", hs.Joint)
    pins = {hs.flight.speed: project.solve.reference_speed_ms, flap.command: 0.0,
            yaw.command: 0.0}
    rake = craft.thing("rake_port", hs.Joint).command
    ties = {
        craft.thing("flap_stbd", hs.Flap).command: flap.command,
        craft.thing("yaw_stbd", hs.Joint).command: yaw.command,
        craft.thing("rake_stbd", hs.Joint).command: rake,
        craft.thing("prop_stbd", hs.Propeller).command:
            craft.thing("prop_port", hs.Propeller).command,
    }
    return sim, solve(TrimSetup(sim, craft, pins, ties, rake)).trim


def _message(base: hs.Command, *, stamp_s: float = 0.0, epoch: int = 0,
             answers_step: int = -1, values: tuple[float, ...] | None = None) -> CommandMessage:
    names = tuple(control.name for control in base.values)
    given = tuple(base.values.values()) if values is None else values
    return CommandMessage(stamp_s, epoch, answers_step, names, given)


def _values(command: hs.Command) -> tuple[float, ...]:
    return tuple(command.values.values())


def _spy(monkeypatch: pytest.MonkeyPatch, sim: hs.Simulator,
         change: Callable[[int, hs.Command], hs.Command] | None = None) -> list[Any]:
    """Record the sea of each call of `sim.advance`; `change(call, command)` gives the command
    of the call (None: the command as it is)."""
    seas: list[Any] = []
    real = sim.advance

    def advance(state: Any, command: hs.Command, **kwargs: Any) -> Any:
        seas.append(kwargs.get("sea"))
        if change is not None:
            command = change(len(seas), command)
        return real(state, command, **kwargs)

    monkeypatch.setattr(sim, "advance", advance)
    return seas


def test_the_plant_waits_at_step_0_until_the_first_valid_command(made):
    sim, trim = made
    plant = Plant(Run(sim, trim))
    start = sim.state(trim)
    record = plant.record
    assert (record.epoch, record.step, record.time_s) == (0, 0, 0.0)
    assert record.truth.position_ned_m == tuple(float(x) for x in start.position_m)
    assert record.truth.quaternion_wxyz == tuple(float(x) for x in start.attitude)
    assert record.truth.velocity_body_ms == (start[hs.flight.surge], start[hs.flight.sway],
                                             start[hs.flight.heave])
    assert record.truth.rate_body_rads == (start[hs.flight.roll_rate], start[hs.flight.pitch_rate],
                                           start[hs.flight.yaw_rate])
    assert set(record.actuators) == {
        str(t.speed if isinstance(t, hs.Propeller) else t.angle) for t in sim.craft.things()}
    assert record.samples == () and record.health_lines == ()
    assert not record.command_active and record.notes == ("waits for the first command",)
    assert plant.control_names == tuple(c.name for c in sim.craft.controls())
    assert plant.dt_s == sim.solve.dt_s
    assert not plant.ready()
    assert plant.step() == record  # no step: the present record with its note
    assert plant.offer(_message(sim.command(trim))) is None
    assert plant.ready() and plant.record.command_active and plant.record.notes == ()
    after = plant.step()
    assert (after.step, after.time_s) == (1, sim.solve.dt_s)
    assert after.samples and after.command_active


def test_a_refused_command_does_not_start_the_plant(made):
    sim, trim = made
    plant = Plant(Run(sim, trim))
    base = sim.command(trim)
    bad = (math.nan, *_values(base)[1:])
    assert plant.offer(_message(base, values=bad)) is Refusal.NOT_FINITE
    assert plant.offer(_message(base, epoch=1)) is Refusal.OLD_EPOCH
    assert plant.offer(_message(base, stamp_s=-1.0)) is Refusal.TOO_OLD
    assert not plant.ready()
    assert plant.step().step == 0


def test_a_flight_through_the_core_equals_advance_with_the_same_commands(made):
    sim, trim = made
    plant = Plant(Run(sim, trim))
    first = sim.command(trim)
    rake = sim.craft.thing("rake_port", hs.Joint).command
    second = first.with_(rake, first[rake] + 0.01)
    reference = sim.state(trim)
    assert plant.offer(_message(first, values=_values(first))) is None
    for i in range(40):
        command = first if i < 10 else second
        if i == 10:
            assert plant.offer(_message(first, stamp_s=plant.record.time_s,
                                        values=_values(second))) is None
        record = plant.step()
        out = sim.advance(reference, command)
        assert record.step == i + 1 and record.time_s == reference.time_s
        assert np.array(record.truth.position_ned_m).tobytes() == reference.position_m.tobytes()
        assert np.array(record.truth.quaternion_wxyz).tobytes() == reference.attitude.tobytes()
        assert record.truth.rate_body_rads == (reference[hs.flight.roll_rate],
                                               reference[hs.flight.pitch_rate],
                                               reference[hs.flight.yaw_rate])
        assert record.samples == out.samples
        assert record.health_lines == out.health_lines
        # the strip forces of the desk: the rows of the part loads, in the order of the layout
        assert np.array_equal(record.strip_force_n, out.strip_force_n)
        held = [out.loads.of(part) for part in sim.craft.lifting_parts()]
        assert sum(len(load.strip_force_n) for load in held) == len(record.strip_force_n)
        assert record.strip_force_n.sum(axis=0) == pytest.approx(
            sum(load.wrench_body[:3] for load in held), abs=1e-3)  # sums of f32 values of the device
    assert plant.record.actuators[str(sim.craft.thing("rake_port", hs.Joint).angle)] == \
        reference[sim.craft.thing("rake_port", hs.Joint).angle]


def test_a_stale_command_is_held_and_noted_after_the_timeout(made):
    # The age of the command is `time_s - stamp_s` of the record (the time after the step), as
    # the gate takes the present time: with the stamp 0, the record at 0.2 s (step 40) is
    # active and the record of step 41 is stale.
    sim, trim = made
    plant = Plant(Run(sim, trim))
    base = sim.command(trim)
    assert plant.offer(_message(base, stamp_s=0.0)) is None
    records = [plant.step() for _ in range(41)]
    assert all(r.command_active and r.notes == () for r in records[:40])
    assert records[39].time_s == 0.2
    assert not records[40].command_active and records[40].notes == ("command stale",)
    assert plant.ready()
    assert plant.step().step == 42  # the stale command is held: the plant goes on
    assert plant.offer(_message(base, stamp_s=plant.record.time_s)) is None
    assert plant.record.command_active and plant.record.notes == ()


def test_reset_raises_the_epoch_keeps_the_sea_and_waits(made, monkeypatch):
    sim, trim = made
    plant = Plant(Run(sim, trim), sea_fade_s=1.0)
    base = sim.command(trim)
    assert plant.offer(_message(base)) is None
    for _ in range(3):
        plant.step()
    assert plant.set_sea(A) is None  # a fade of 1 s starts at 0.015 s
    plant.step()
    record = plant.reset()
    assert plant.record == record
    assert (record.epoch, record.step, record.time_s) == (1, 0, 0.0)
    assert record.truth == Plant(Run(sim, trim)).record.truth
    assert not plant.ready() and record.notes == ("waits for the first command",)
    seas = _spy(monkeypatch, sim)
    assert plant.offer(_message(base, epoch=1)) is None
    for _ in range(2):
        plant.step()
    # the sea of the last set_sea, at once: time starts again at 0, so the fade does not go on
    assert seas == [A, A] and all(sea is A for sea in seas)


def test_a_command_of_the_old_epoch_after_reset_is_refused(made):
    sim, trim = made
    plant = Plant(Run(sim, trim))
    base = sim.command(trim)
    assert plant.offer(_message(base)) is None
    plant.step()
    plant.reset()
    assert plant.offer(_message(base, epoch=0)) is Refusal.OLD_EPOCH
    assert not plant.ready()
    assert plant.offer(_message(base, epoch=1)) is None
    assert plant.ready()


def test_two_runs_after_reset_give_the_same_samples(made):
    sim, trim = made
    plant = Plant(Run(sim, trim))
    base = sim.command(trim)

    def flight(epoch: int) -> list[Any]:
        assert plant.offer(_message(base, epoch=epoch)) is None
        return [plant.step() for _ in range(20)]

    first = flight(0)
    plant.reset()
    second = flight(1)
    assert sum(len(r.samples) for r in first) > 0
    assert [r.samples for r in first] == [r.samples for r in second]
    assert [r.truth for r in first] == [r.truth for r in second]


def test_lockstep_waits_at_each_controller_instant_for_its_answer(made):
    sim, trim = made
    run = Run(sim, trim, controller_period_s=0.05)  # 10 steps of 5 ms
    plant = Plant(run, lockstep=True)
    base = sim.command(trim)

    def answer(step: int) -> Refusal | None:
        return plant.offer(_message(base, stamp_s=plant.record.time_s,
                                    answers_step=step))

    assert answer(-1) is None  # accepted, but step 0 is a controller instant
    assert not plant.ready() and plant.record.notes == ("waits for the answer of step 0",)
    assert answer(0) is None and plant.ready()
    records = [plant.step() for _ in range(10)]
    assert [r.step for r in records] == list(range(1, 11))
    assert all(r.command_active for r in records[:9])
    assert not plant.ready()
    assert records[-1].notes == ("waits for the answer of step 10",)
    assert not records[-1].command_active
    assert plant.step().step == 10
    assert answer(7) is None and not plant.ready()  # another answers_step does not free it
    assert answer(10) is None and plant.ready()
    for _ in range(10):
        plant.step()
    assert plant.record.step == 20 and not plant.ready()
    record = plant.reset()  # a reset works while the plant waits (Review Focus 4)
    assert (record.epoch, record.step) == (1, 0)
    assert record.notes == ("waits for the first command",) and not plant.ready()


def test_a_sea_change_fades_and_a_too_large_sea_is_refused_with_the_reason(made, monkeypatch):
    sim, trim = made
    plant = Plant(Run(sim, trim))  # sea_fade_s 5.0
    base = sim.command(trim)
    assert plant.offer(_message(base)) is None
    plant.step()
    start_s = plant.record.time_s
    assert plant.set_sea(A) is None
    seas = _spy(monkeypatch, sim)
    for _ in range(3):
        plant.step()
    fade = Fade(None, A, start_s, 5.0)
    assert seas == [fade.at(start_s + k * plant.dt_s) for k in range(3)]
    assert seas[0] is None and len(seas[2]) == len(A)  # the weight of A is 0 at the start
    # The new sea and the sea of the fade in progress (one component of A) have 1 + 1024 = 1025
    # components: more than SEA_ROWS (1024).
    reason = plant.set_sea(_big(1024))
    assert reason is not None and "1 + 1024 = 1025 components" in reason and "1024" in reason
    assert plant.record.notes == (f"sea refused: {reason}",)
    plant.step()
    assert seas[-1] == fade.at(start_s + 3 * plant.dt_s)  # the fade in progress goes on
    assert plant.set_sea(None) is None


@pytest.mark.parametrize(("fields", "match"), [
    ({"command_timeout_s": 0.0}, "command_timeout_s"),
    ({"command_timeout_s": math.nan}, "command_timeout_s"),
    ({"sea_fade_s": -1.0}, "sea_fade_s=-1.0"),
    ({"sea_fade_s": math.inf}, "sea_fade_s=inf"),
    ({"sea_fade_s": math.nan}, "sea_fade_s=nan"),
])
def test_the_plant_refuses_a_timeout_or_a_fade_length_that_is_not_valid(made, fields, match):
    # A fade length is a parameter of the plant: the refusal names it (final review of the ROS
    # node; before, the text was that of `Fade`, "length_s", with the field `sea`).
    sim, trim = made
    with pytest.raises(InvalidDefinition, match=match) as caught:
        Plant(Run(sim, trim), **fields)
    assert caught.value.data["field"] == next(iter(fields))


def test_a_fault_of_the_step_stops_the_plant_until_reset(made, monkeypatch):
    sim, trim = made
    plant = Plant(Run(sim, trim))
    base = sim.command(trim)
    rake = sim.craft.thing("rake_port", hs.Joint).command
    seas = _spy(monkeypatch, sim,
                lambda call, command: command.with_(rake, math.nan) if call == 3 else command)
    assert plant.offer(_message(base)) is None
    plant.step()
    plant.step()
    record = plant.step()  # the third call has a nan command value: no step
    assert record.step == 2 and record.notes == ("faulted",) and not record.command_active
    assert record.health_lines and record.samples == ()
    assert not plant.ready()
    assert plant.step() == record and len(seas) == 3  # no call of advance
    assert plant.offer(_message(base, stamp_s=record.time_s)) is None
    assert not plant.ready()
    plant.reset()
    assert plant.offer(_message(base, epoch=1)) is None and plant.ready()
    assert plant.step().step == 1


def _named(command: hs.Command) -> dict[str, float]:
    """The values of `command` by control name, in the order of the craft."""
    return {control.name: value for control, value in command.values.items()}


def _two_commands(sim: hs.Simulator, trim: hs.Trim) -> tuple[hs.Command, hs.Command]:
    """The commands A and B: the command of the trim with the rake of port + 0.01 rad and + 0.02
    rad (test values, no source)."""
    base = sim.command(trim)
    rake = sim.craft.thing("rake_port", hs.Joint).command
    return base.with_(rake, base[rake] + 0.01), base.with_(rake, base[rake] + 0.02)


def test_the_command_of_step_0_and_after_a_reset_is_the_command_of_the_trim(made):
    # Controller design 6.1 item 3: at step 0 (no step yet) `record.command` is the command of
    # the trim. A caller with no controller can send it back (ros/scripts/gate_parts.py).
    sim, trim = made
    plant = Plant(Run(sim, trim))
    trim_named = _named(sim.command(trim))
    assert dict(plant.record.command) == trim_named
    assert tuple(plant.record.command) == plant.control_names  # the order of the craft
    with pytest.raises(TypeError):
        plant.record.command["rake_port_cmd"] = 0.0  # pyright: ignore[reportIndexIssue]
    a, _ = _two_commands(sim, trim)
    assert plant.offer(_message(a)) is None
    assert plant.step().command == _named(a)
    assert dict(plant.reset().command) == trim_named


def test_realtime_each_record_has_the_command_of_its_step_also_when_stale(made):
    sim, trim = made
    plant = Plant(Run(sim, trim))
    a, b = _two_commands(sim, trim)
    assert plant.offer(_message(a)) is None
    assert dict(plant.step().command) == _named(a)
    assert plant.offer(_message(b, stamp_s=plant.record.time_s)) is None
    # A command accepted after the step has not flown yet: the record keeps A.
    assert dict(plant.record.command) == _named(a)
    assert dict(plant.step().command) == _named(b)
    records = [plant.step() for _ in range(45)]  # 0.225 s with no new command: stale
    assert records[-1].notes == ("command stale",)
    assert all(dict(r.command) == _named(b) for r in records)  # the held command flew


def test_lockstep_the_command_waits_for_its_step_while_the_plant_waits(made):
    # A period of 2 steps: answer A at instant 0, the steps 1 and 2 fly A; while the plant waits
    # at instant 2 the answer B does not change the record (`_remade`); after the step it is B.
    sim, trim = made
    plant = Plant(Run(sim, trim, controller_period_s=2 * sim.solve.dt_s), lockstep=True)
    a, b = _two_commands(sim, trim)
    assert plant.offer(_message(a, answers_step=0)) is None
    assert dict(plant.record.command) == _named(sim.command(trim))
    assert [dict(plant.step().command) for _ in range(2)] == [_named(a)] * 2
    assert not plant.ready()
    assert plant.offer(_message(b, stamp_s=plant.record.time_s, answers_step=2)) is None
    assert plant.ready() and dict(plant.record.command) == _named(a)
    assert dict(plant.step().command) == _named(b)


def test_the_warm_step_does_not_change_the_command_of_the_record(made):
    sim, trim = made
    plant = Plant(Run(sim, trim))
    before = plant.record.command
    plant.warm()
    assert plant.record.command == before
    a, b = _two_commands(sim, trim)
    assert plant.offer(_message(a)) is None
    plant.step()
    assert plant.offer(_message(b, stamp_s=plant.record.time_s)) is None
    plant.warm()  # with the accepted command B, which has not flown
    assert dict(plant.record.command) == _named(a)


def _lockstep_flight(plant: Plant, base: hs.Command, steps: int) -> list[StepRecord]:
    """`steps` steps of `plant` in lockstep: at each controller instant the command of the trim
    that answers it (stamped with the time of the record)."""
    records: list[StepRecord] = []
    while len(records) < steps:
        if not plant.ready():
            record = plant.record
            assert plant.offer(_message(base, stamp_s=record.time_s,
                                        answers_step=record.step)) is None
        records.append(plant.step())
    return records


def _bits(records: list[StepRecord]) -> list[tuple[Any, ...]]:
    """The values of the records as `float.hex` (bit for bit), with the epoch and the step."""
    out = []
    for r in records:
        t = r.truth
        floats = (*t.position_ned_m, *t.quaternion_wxyz, *t.velocity_body_ms, *t.rate_body_rads,
                  *r.actuators.values(), r.time_s)
        out.append((r.epoch, r.step, tuple(float(v).hex() for v in floats)))
    return out


def _warm_and_compare(run: Run, monkeypatch: pytest.MonkeyPatch, steps: int) -> None:
    """A lockstep flight of `steps` steps of a new plant of `run` with no warm step, then of a
    new plant of `run` after `warm()`: the two flights and the seas of their steps are equal,
    bit for bit; `warm` makes one call of `advance`, in the sea of the first step, and changes
    no record."""
    sim = run.simulator
    base = sim.command(run.trim)
    seas = _spy(monkeypatch, sim)
    without = _lockstep_flight(Plant(run, lockstep=True), base, steps)
    seas_without = list(seas)
    warmed = Plant(run, lockstep=True)
    start = warmed.record
    seas.clear()
    warmed.warm()
    assert len(seas) == 1 and seas[0] == run.sea  # one throwaway step in the sea of step 1
    assert warmed.record == start and not warmed.ready()
    seas.clear()
    with_warm = _lockstep_flight(warmed, base, steps)
    assert seas == seas_without  # the kept sea
    assert sum(len(r.samples) for r in without) > 0
    assert _bits(with_warm) == _bits(without)
    assert with_warm == without  # also the samples (the noise streams) and the health lines


def test_the_warm_step_changes_no_value_of_a_run(made, monkeypatch):
    # Ruling P19 (Denis, 2026-12-16): the plant node makes one throwaway step at its start, so
    # the first real step of the process is in time. The step is on a copy of the state: the
    # state, the epoch, the step count, the sensor state and its noise, and the sea of the run
    # are as with no warm step.
    sim, trim = made
    _warm_and_compare(Run(sim, trim, sea=A, controller_period_s=0.025), monkeypatch, 40)


@pytest.mark.plant_run
@pytest.mark.skipif("HS_STORE" not in os.environ,
                    reason="needs HS_STORE: the folder of a store with the kept drag tables")
def test_the_warm_step_changes_no_value_of_the_minipoc_run_file(monkeypatch):
    # The run of the plant node: the two A121 radars (their trackers leave ACQUIRING after about
    # 0.1 s) and the VN-300, in the small sea A.
    run = load_run(Path(__file__).parents[2] / "vessels" / "minipoc" / "plant.py")
    _warm_and_compare(dataclasses.replace(run, sea=A), monkeypatch, 100)


def test_the_same_command_two_times_does_not_change_the_run(made):
    # command order design (2026-12-20): the gate has no order check; a node can send a command
    # two times (a repeat of a waiting record) and the plant accepts both
    sim, trim = made
    base = sim.command(trim)

    def flight(copies: int) -> list[Any]:
        plant = Plant(Run(sim, trim))
        for _ in range(copies):
            assert plant.offer(_message(base)) is None
        return [plant.step() for _ in range(5)]

    one, two = flight(1), flight(2)
    assert [r.truth for r in one] == [r.truth for r in two]
