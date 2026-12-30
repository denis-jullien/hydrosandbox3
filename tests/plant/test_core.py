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
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import numpy as np
import pytest
from built_crafts import typed_project
from lag_drive import DriveMaker, LagDrive
from trim_craft import TABLES, TrimSetup, boat_craft, boat_solve, solve

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.plant import (
    CommandMessage,
    Fade,
    Plant,
    Refusal,
    Rest,
    Run,
    StepRecord,
    load_run,
    with_ventilation,
)
from hydrosandbox.sim.kept import trim_arrays
from hydrosandbox.sim.ventilation import VENTILATION_STARTED_KIND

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


def _check_frame_loads(sim: hs.Simulator, out: hs.Outputs) -> None:
    """`Outputs.frame_loads`, turned back to the body axes here, against `Outputs.loads` and
    `hs.export.frame_motion`."""
    loads, lay = out.frame_loads(), sim.layout
    angles = {str(t.angle): out[t.angle] for t in sim.craft.things() if isinstance(t, hs.Joint)}
    moved = hs.export.frame_motion(sim.craft, angles)
    for p, name in enumerate(lay.part_names):
        part = sim.craft.part(name)
        assert isinstance(part, hs.Foil | hs.Strut)
        rotation, origin = moved["body" if part.on is None else part.on.name]
        assert loads.rotation[p] == pytest.approx(rotation, abs=1e-12)
        assert loads.origin_m[p] == pytest.approx(origin, abs=1e-12)
        held = out.loads.of(part)
        force = rotation @ loads.part_wrench[p, :3]
        moment = rotation @ loads.part_wrench[p, 3:] + np.cross(origin, force)
        want = held.wrench_body + held.viscous_wrench_body
        assert np.concatenate((force, moment)) == pytest.approx(want, abs=1e-9)
        # the strips of the part: with the lattice part of the wrench and the section drag
        rows = np.flatnonzero(lay.strip_part == p)
        forces = loads.strip_wrench[rows, :3] @ rotation.T
        assert forces == pytest.approx(held.strip_force_n + held.strip_drag_n, abs=1e-9)
        places = lay.strip_point[rows] @ rotation.T + origin
        moments = loads.strip_wrench[rows, 3:] @ rotation.T + np.cross(places, forces)
        drag = np.cross(places, held.strip_drag_n).sum(axis=0)  # it acts at the quarter chord
        # sums of f32 values of the device
        assert moments.sum(axis=0) - drag == pytest.approx(held.wrench_body[3:], abs=5e-3)


def test_the_flow_of_a_step_is_read_after_the_next_step(made):
    sim, trim = made
    plant = Plant(Run(sim, trim))
    assert plant.offer(_message(sim.command(trim))) is None
    plant.step()
    read = plant.start_flow()
    plant.step()
    assert read is not None
    flow = read()
    assert flow.gamma.shape == (len(sim.layout.ring_part),)
    assert np.isfinite(flow.wake_corners).all() and np.abs(flow.wake_gamma).max() > 0.0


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
        assert record.outputs is not None
        _check_frame_loads(sim, record.outputs)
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


def test_a_calm_plant_warms_a_step_in_a_sea_too(made, monkeypatch):
    # The first step in a sea loads the kernels of the sea (784 ms with an empty cache of Numba,
    # 7.9 ms with a full one, against 2.8 ms): a sea that comes in the flight must not pay for it.
    sim, trim = made
    seas = _spy(monkeypatch, sim)
    Plant(Run(sim, trim)).warm()
    assert len(seas) == 2 and seas[0] is None and seas[1] is not None


def test_a_plant_warms_the_load_of_its_hulls(made, monkeypatch):
    # The first touch of the water loads the kernel of the hull load (2.25 s with an empty cache of
    # Numba, 5.2 ms with a full one, against 0.1 ms): a landing must not pay for it.
    sim, trim = made
    seas: list[Any] = []
    monkeypatch.setattr(sim, "warm_hulls", seas.append)
    Plant(Run(sim, trim)).warm()
    assert len(seas) == 1 and seas[0] is not None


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


STRUT = "front_strut"
FLAPS = ("flap_port", "flap_stbd")


@pytest.fixture(scope="module")
def ventilated() -> tuple[hs.Simulator, hs.Trim]:
    """The reference boat with its struts through the surface and `ventilation="on"`. Its flaps have
    no actuator, so a run with a drive can use the same simulator."""
    setup = boat_craft(hs.reference_boat().without_actuators(*FLAPS), settings=boat_solve(
        free_surface="image", ventilation="on", tables=hs.read_section_tables(TABLES / "boat")))
    setup = setup._replace(pins={**setup.pins, hs.flight.height: 0.15})
    return setup.sim, solve(setup).trim


def _slip(plant: Plant, sway_ms: float = 1.5) -> StepRecord:
    """One step with a sway of `sway_ms`. At 1.5 m/s (14 deg) no strut starts by the rule, and air
    that the user starts stays."""
    plant._state[hs.flight.sway] = sway_ms
    return plant.step()


def _flying(plant: Plant, steps: int = 3) -> Plant:
    """`plant` after `steps` steps with a slip."""
    sim, trim = plant._run.simulator, plant._run.trim
    assert plant.offer(_message(sim.command(trim), epoch=plant.record.epoch)) is None
    for _ in range(steps):
        _slip(plant)
    return plant


def _force(record: StepRecord) -> bytes:
    assert record.strip_force_n is not None
    return record.strip_force_n.tobytes()


def _started(record: StepRecord) -> list[Any]:
    return [line for line in record.health_lines if line.kind == VENTILATION_STARTED_KIND]


def test_the_plant_starts_air_at_the_next_step(ventilated):
    sim, trim = ventilated
    plain, plant = _flying(Plant(Run(sim, trim))), Plant(Run(sim, trim))
    assert plant.record.ventilation == {} and plant.record.air_since_s == {}
    _flying(plant)
    assert plant.ventilation_on and plant.air_units == sim.air_units == tuple(
        plant.record.ventilation)
    assert plant.air_sides == sim.air_sides and plant.strip_unit is sim.strip_unit
    before = plant.record
    assert plant.start_air(STRUT, None) is None
    assert plant.record == before and before.air_since_s == {}  # no change before the step
    assert _force(before) == _force(plain.record)
    record, other = _slip(plant), _slip(plain)
    assert record.step == before.step + 1 and record.notes == ()
    assert record.air_since_s == {STRUT: record.time_s}
    assert record.ventilation[STRUT].by_user and record.ventilation[STRUT].air != 0.0
    assert [line.subject for line in _started(record)] == [(STRUT,)] and not _started(other)
    assert _force(record) != _force(other)
    with pytest.raises(TypeError):
        record.air_since_s[STRUT] = 0.0  # pyright: ignore[reportIndexIssue]
    later = _slip(plant)  # one start only, and the time stays
    assert not _started(later) and later.air_since_s == record.air_since_s
    # The air goes away with no slip, and the next air has its own time.
    gone, steps = _slip(plant, 0.0), 1
    while gone.air_since_s and steps < 20:
        gone, steps = _slip(plant, 0.0), steps + 1
    assert gone.air_since_s == {} and gone.ventilation[STRUT].air == 0.0
    _slip(plant)
    assert plant.start_air(STRUT, None) is None
    again = _slip(plant)
    assert again.air_since_s == {STRUT: again.time_s} and again.time_s > record.time_s


def test_the_plant_refuses_a_start_with_the_reason(made, ventilated, monkeypatch):
    off = Plant(Run(*made))
    assert not off.ventilation_on and off.air_units == () and off.air_sides == ()
    assert off.offer(_message(made[0].command(made[1]))) is None
    assert off.step().ventilation == {} and off.record.air_since_s == {}
    assert off.start_air(STRUT, None) == (
        'ventilation is off: build with hs.Solve(ventilation="on")')
    assert off.step().step == 2

    sim, trim = ventilated
    plant = Plant(Run(sim, trim))
    assert plant.start_air(STRUT, None) == (
        "the flight has made no step: start the air after the first step")
    _flying(plant)
    unknown, side = plant.start_air("x", None), plant.start_air(STRUT, "port")
    assert unknown is not None and "there is no unit 'x'; the units are" in unknown
    assert side == ("StartAir: side='port', give \"upper\" or \"lower\" (or None: the low-pressure "
                    "side)")  # no source position: the desk shows the text
    assert not _started(_slip(plant)) and plant.record.notes == ()  # no refused start flies
    assert plant.start_air(STRUT, None) is None
    assert plant.start_air("rudder", None) == "a start of air waits for the next step"
    record = _slip(plant)
    assert set(record.air_since_s) == {STRUT}  # the first request only
    assert plant.start_air(STRUT, None) == f"{STRUT} has air"

    faulted = _flying(Plant(Run(sim, trim)))
    control = sim.craft.controls()[0]
    _spy(monkeypatch, sim, lambda _, command: command.with_(control, math.nan))
    assert faulted.start_air(STRUT, None) is None
    record = faulted.step()
    assert record.notes == ("faulted",)
    assert record.ventilation == {} and record.air_since_s == {}
    assert faulted.start_air(STRUT, None) == "the plant is faulted: reset it"
    monkeypatch.undo()
    faulted.reset()
    assert not _started(_flying(faulted).record) and faulted.record.air_since_s == {}


def test_a_start_that_becomes_impossible_before_its_step_is_a_note(ventilated, monkeypatch):
    sim, trim = ventilated
    plant = _flying(Plant(Run(sim, trim)))
    assert plant.start_air(STRUT, None) is None
    monkeypatch.setattr(sim, "air_refusal", lambda state, start: "a reason")
    record = _slip(plant)
    assert record.step == 4 and record.command_active
    assert record.notes == ("start of air refused: a reason",)
    assert not _started(record) and record.air_since_s == {}
    monkeypatch.undo()
    assert _slip(plant).notes == () and not _started(plant.record)  # the start does not wait
    assert plant.start_air(STRUT, None) is None


def test_a_reset_takes_the_air_and_a_waiting_start_away(ventilated):
    plant = _flying(Plant(Run(*ventilated)))
    assert plant.start_air(STRUT, None) is None
    assert _slip(plant).air_since_s
    assert plant.start_air("rudder", None) is None
    record = plant.reset()
    assert record.ventilation == {} and record.air_since_s == {}
    _flying(plant)
    assert plant.record.air_since_s == {} and not _started(plant.record)
    assert plant.start_air("rudder", None) is None  # no other start waits


def test_a_call_with_no_step_keeps_the_waiting_start(ventilated):
    sim, trim = ventilated
    plant = Plant(Run(sim, trim, controller_period_s=2 * sim.solve.dt_s), lockstep=True)
    base = sim.command(trim)
    assert plant.offer(_message(base, answers_step=0)) is None
    _slip(plant)
    _slip(plant)
    assert plant.start_air(STRUT, None) is None
    assert not plant.ready() and _slip(plant).step == 2 and not plant.record.air_since_s
    assert plant.start_air(STRUT, None) == "a start of air waits for the next step"
    assert plant.offer(_message(base, stamp_s=plant.record.time_s, answers_step=2)) is None
    record = _slip(plant)
    assert record.step == 3 and record.air_since_s == {STRUT: record.time_s}


def test_a_throwaway_step_does_not_use_a_waiting_start(ventilated, monkeypatch):
    sim, trim = ventilated
    starts: list[Any] = []
    real = sim.advance

    def advance(*args: Any, **kwargs: Any) -> Any:
        starts.append(kwargs.get("start_air"))
        return real(*args, **kwargs)

    monkeypatch.setattr(sim, "advance", advance)
    plant = _flying(Plant(Run(sim, trim, drive=DriveMaker(lambda: LagDrive(FLAPS)))))
    assert plant.start_air(STRUT, "lower") is None
    plant.warm()
    assert starts == [None] * 6  # the start of the drive, 3 steps, the two warm steps
    _slip(plant)
    assert starts[6:] == [hs.StartAir(STRUT, "lower")]
    assert plant.start_air("rudder", None) is None
    plant.reset()
    _flying(plant)
    assert starts[7:] == [None] * 4
    plant.close()
    assert plant.start_air(STRUT, None) == "the drive is closed: reset the plant"


def test_with_ventilation_keeps_the_run_and_its_trim(ventilated):
    sim, trim = ventilated
    run = Run(sim, trim, sea=A, controller_period_s=0.05, controller_point_m=(0.1, 0.0, 0.2),
              drive=DriveMaker(lambda: LagDrive(FLAPS)))
    assert with_ventilation(run, "on") is run
    with pytest.raises(InvalidDefinition, match="ventilation='x' is not a setting"):
        with_ventilation(run, "x")
    off = with_ventilation(run, "off")
    assert off.simulator.solve.ventilation == "off" and sim.solve.ventilation == "on"
    assert off.simulator.mesh is sim.mesh and off.simulator.craft is sim.craft
    assert dataclasses.replace(off, simulator=sim, trim=trim) == run
    (found, record), (expected, other) = trim_arrays(off.trim), trim_arrays(trim)
    assert record == other and found.keys() == expected.keys()
    assert all(found[name].tobytes() == expected[name].tobytes() for name in found)


def test_with_ventilation_of_a_simulator_builds_with_the_same_arguments(monkeypatch):
    solve = boat_solve(free_surface="image", ventilation="on",
                       tables=hs.read_section_tables(TABLES / "boat"))
    own = SimpleNamespace(_solve=solve, _craft=object(), _mesh=object(), _device=object(),
                          _store=object(), _sensors=object(), _with_hulls=False,
                          _with_cavitation=True, _loss_name="64A309")
    real = hs.Simulator.with_ventilation
    calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    built = object()

    def spy(*args: Any, **kwargs: Any) -> Any:
        calls.append((args, kwargs))
        return built

    monkeypatch.setattr(sys.modules[hs.Simulator.__module__], "Simulator", spy)
    assert real(cast(Any, own), "on") is own and calls == []
    assert real(cast(Any, own), "off") is built
    [(args, kwargs)] = calls
    assert args[0] is own._craft and args[1] is own._mesh
    assert args[2:] == (solve.with_(ventilation="off"),)
    assert kwargs.keys() == {"device", "store", "sensors", "hulls", "cavitation",
                             "cavitation_loss"}
    assert kwargs["device"] is own._device and kwargs["store"] is own._store
    assert kwargs["sensors"] is own._sensors and kwargs["hulls"] is False
    assert kwargs["cavitation"] is True


class _NoBuild:
    """The parts of a simulator that `Run` and `with_ventilation` use, with no build."""

    def __init__(self) -> None:
        self.solve = SimpleNamespace(dt_s=0.005)

    def command(self, trim: Any) -> None:
        pass

    def rest_state(self, *, height_m: float, pitch_rad: float) -> tuple[float, float]:
        return height_m, pitch_rad

    def with_ventilation(self, setting: str) -> _NoBuild:
        return _NoBuild()

    def trim_problem(self, *, motion: Any, ties: Any) -> Any:
        return SimpleNamespace(solve=lambda pins, guess: SimpleNamespace(case=None))


def test_with_ventilation_keeps_a_start_at_rest():
    case = SimpleNamespace(motion=None, ties={}, pins={}, guess=None)
    run = Run(cast(Any, _NoBuild()), cast(Any, SimpleNamespace(case=case)), rest=Rest(0.3, 0.1))
    other = with_ventilation(run, "off")
    assert other.simulator is not run.simulator
    assert other.rest == Rest(0.3, 0.1) and other.start_state() == (0.3, 0.1)
