"""The M7 stand-in rule (`hydrosandbox.plant.standin`; ROS node design 5.3, 5.4 and 9): the state
vector `x`, the command from a setpoint `u`, the stale rule and the fallback to the trim command.

The simulator is the frozen typed MiniPOC of `tests/trim_craft.py`; it and its trim are built
one time for the module. The tests of the rule make records with `dataclasses.replace` of the
record of a plant at step 0 (no step); the last test flies the plant in lockstep.
"""

import dataclasses
import math
from collections.abc import Sequence
from types import MappingProxyType

import pytest
from trim_craft import minipoc_craft, solve

import hydrosandbox as hs
from hydrosandbox import plant
from hydrosandbox.plant import (
    RECOVER_COUNT,
    CommandMessage,
    ControlEntry,
    Plant,
    Run,
    StandIn,
    StateEntry,
    StepRecord,
)

pytestmark = pytest.mark.gpu

DT_S = 0.005
"""The step of the solve of the typed MiniPOC (`vessels/minipoc/project/solve.json`)."""


@pytest.fixture(scope="module")
def made() -> tuple[hs.Simulator, hs.Trim]:
    """The simulator and the trim of the frozen typed MiniPOC."""
    setup = minipoc_craft()
    return setup.sim, solve(setup).trim


def _controls(sim: hs.Simulator) -> tuple[ControlEntry, ...]:
    """Each control of the craft, in the reverse order of the craft, with scales that are not 1
    (test values, no source)."""
    names = tuple(control.name for control in sim.craft.controls())
    return tuple(ControlEntry(name, 2.0 + i) for i, name in enumerate(reversed(names)))


TEST_PERIOD_S = 0.05
"""The controller period of the runs of these tests (a test value, not the default 0.02 s of
`Run`): 10 steps of 5 ms per period. The stale limit is `stale_periods` = 2 periods = 100 ms =
20 steps. The step counts of the tests are written for it."""


def _run(made: tuple[hs.Simulator, hs.Trim], **fields: object) -> Run:
    sim, trim = made
    flap = str(sim.craft.thing("flap_port", hs.Flap).angle)
    prop = str(sim.craft.thing("prop_port", hs.Propeller).speed)
    states = (StateEntry("down_m", 2.0), StateEntry("qw"), StateEntry(flap, -1.0),
              StateEntry(prop, 0.5), StateEntry("p_rads", 3.0))
    given = {"states": states, "controls": _controls(sim), "controller_period_s": TEST_PERIOD_S,
             **fields}
    return Run(sim, trim, **given)  # pyright: ignore[reportArgumentType]


@pytest.fixture(scope="module")
def start(made: tuple[hs.Simulator, hs.Trim]) -> StepRecord:
    """The record of a plant of the MiniPOC at step 0."""
    return Plant(Run(*made)).record


def _record(start: StepRecord, step: int, *, epoch: int = 0) -> StepRecord:
    """`start` with the step, the time `step * dt` and the epoch."""
    return dataclasses.replace(start, step=step, time_s=step * DT_S, epoch=epoch)


def _trim_values(run: Run) -> tuple[float, ...]:
    return tuple(run.simulator.command(run.trim).values.values())


def _u(run: Run, values: Sequence[float] | None = None) -> tuple[float, ...]:
    """`u` with the trim value of each control of `run.controls` (or `values`), each divided by
    its scale."""
    command = run.simulator.command(run.trim)
    if values is None:
        values = tuple(command[hs.Control(entry.control)] for entry in run.controls)
    return tuple(v / entry.scale for v, entry in zip(values, run.controls, strict=True))


def _answer(stand: StandIn, record: StepRecord, u: Sequence[float], *,
            n_u: int | None = None) -> CommandMessage:
    """Send the state of `record`, answer it with `u` at the time of the record, and give the
    command."""
    out = stand.state_due(record)
    assert out is not None
    stand.setpoint(state_seq=out.seq, u=u, n_u=len(u) if n_u is None else n_u, status=0,
                   now_s=record.time_s)
    return stand.command(record)


def _recovered(stand: StandIn, start: StepRecord, u: Sequence[float]) -> CommandMessage:
    """Answer the instants of steps 0, 10, 20, 30 and 40 with `u`: the stand-in leaves the
    fallback at step 40. The command of step 40."""
    commands = [_answer(stand, _record(start, 10 * k), u) for k in range(RECOVER_COUNT)]
    assert not stand.in_fallback
    return commands[-1]


def test_x_is_the_table_of_the_run_with_its_scales(made, start):
    run = _run(made)
    stand = StandIn(run)
    record = dataclasses.replace(_record(start, 10), truth=dataclasses.replace(
        start.truth, rate_body_rads=(0.25, 0.0, 0.0)))
    out = stand.state_due(record)
    assert out is not None
    named = record.truth.named()
    flap, prop = run.states[2].source, run.states[3].source
    assert out.x == (2.0 * named["down_m"], named["qw"], -record.actuators[flap],
                     0.5 * record.actuators[prop], 0.75)
    assert out.seq == 1  # the index of the controller instant of step 10 in the epoch
    assert out.t_ns == 50_000_000


def test_an_applied_entry_is_the_command_of_the_record_with_its_scale(made, start):
    # Controller design 6.1 item 3: `x[i] = scale * record.command[<control>]`. The command of
    # the record is not the trim and not the actuator state, so a wrong source shows.
    sim, trim = made
    flap = str(sim.craft.thing("flap_port", hs.Flap).angle)
    run = Run(sim, trim, controller_period_s=TEST_PERIOD_S,
              states=(StateEntry("prop_port_cmd.applied", 0.5), StateEntry(flap),
                      StateEntry("flap_port_cmd.applied", -2.0)))
    command = dict(start.command)
    assert list(command) == [c.name for c in sim.craft.controls()]
    command.update(flap_port_cmd=0.0625, prop_port_cmd=33.0)  # test values, no source
    record = dataclasses.replace(_record(start, 10), command=MappingProxyType(command))
    out = StandIn(run).state_due(record)
    assert out is not None
    assert out.x == (16.5, record.actuators[flap], -0.125)
    assert record.actuators[flap] != 0.0625


def test_a_state_is_due_only_at_controller_instants_and_its_seq_goes_up(made, start):
    run = _run(made)
    stand = StandIn(run)
    due = {}
    for step in range(31):
        out = stand.state_due(_record(start, step))
        if out is not None:
            due[step] = out.seq
    assert due == {0: 0, 10: 1, 20: 2, 30: 3}
    # A plant that waits gives the record of one step again: no second state for that step.
    assert stand.state_due(_record(start, 30)) is None
    assert stand.state_due(_record(start, 40)).seq == 4  # pyright: ignore[reportOptionalMemberAccess]


def test_a_dropped_record_gives_a_gap_in_the_sequence_not_an_offset(made, start):
    # Design 6.1 item 2 (plan Review Focus 3): the sequence is `step // period_steps`. The record
    # of step 10 is dropped (the stand-in node drops a truth that lost its actuator state).
    run = _run(made)
    stand = StandIn(run)
    u = _u(run)
    first = stand.state_due(_record(start, 0))
    after = stand.state_due(_record(start, 20))
    assert first is not None and after is not None
    assert (first.seq, after.seq) == (0, 2)
    # The map of the sent states keeps the sequence as its key: `state_seq` 1 names no state,
    # `state_seq` 2 names the state of step 20.
    stand.setpoint(state_seq=1, u=u, n_u=len(u), status=0, now_s=20 * DT_S)
    assert stand.command(_record(start, 20)).answers_step == -1
    stand.setpoint(state_seq=2, u=u, n_u=len(u), status=0, now_s=20 * DT_S)
    assert stand.command(_record(start, 20)).answers_step == 20


def test_the_sequence_of_a_state_is_the_index_of_its_instant_also_after_a_late_start(made,
                                                                                    start):
    # A stand-in whose first record is at step 30 (the records before it were lost) gives the
    # sequence 3, the number that a controller computes from `t_ns`: round(t_ns / period_ns).
    stand = StandIn(_run(made))
    out = stand.state_due(_record(start, 30))
    assert out is not None
    assert out.seq == 3 == round(out.t_ns / round(TEST_PERIOD_S * 1e9))


def test_the_stand_in_starts_in_fallback_and_leaves_it_after_5_fresh_setpoints(made, start):
    run = _run(made)
    stand = StandIn(run)
    assert stand.in_fallback
    changed = tuple(1.5 * v for v in _u(run))
    for k in range(RECOVER_COUNT - 1):
        command = _answer(stand, _record(start, 10 * k), changed)
        assert stand.in_fallback and command.values == _trim_values(run)
    command = _answer(stand, _record(start, 10 * (RECOVER_COUNT - 1)), changed)
    assert not stand.in_fallback
    assert command.values != _trim_values(run)
    assert RECOVER_COUNT == 5


def test_no_setpoint_for_more_than_2_periods_gives_the_trim_command(made, start):
    run = _run(made)
    stand = StandIn(run)
    changed = tuple(1.5 * v for v in _u(run))
    _recovered(stand, start, changed)  # the last fresh setpoint at 0.2 s (step 40)
    # The limit is 2 periods of 50 ms = 100 ms = 20 steps: step 60 is exactly at the limit.
    exact = stand.command(_record(start, 60))  # 0.30 s: exactly 100 ms
    assert not stand.in_fallback and exact.values != _trim_values(run)
    assert (exact.answers_step, exact.stamp_s) == (40, 40 * DT_S)  # the state of the setpoint
    late = stand.command(_record(start, 61))  # 0.305 s: 105 ms
    assert stand.in_fallback and late.values == _trim_values(run)
    assert (late.answers_step, late.stamp_s) == (40, 61 * DT_S)  # P8: the time of the record
    # The count starts again: a setpoint 105 ms after the last fresh one is the first of five.
    stand = StandIn(run)
    _recovered(stand, start, changed)
    out = stand.state_due(_record(start, 50))
    assert out is not None
    stand.setpoint(state_seq=out.seq, u=changed, n_u=len(changed), status=0, now_s=0.305)
    assert stand.in_fallback
    for k in range(6, 6 + RECOVER_COUNT - 1):
        _answer(stand, _record(start, 10 * k), changed)
    assert not stand.in_fallback


def test_the_stale_limit_is_2_periods_at_a_period_of_20_ms_too(made, start):
    run = _run(made, controller_period_s=0.02)
    stand = StandIn(run)
    assert stand.stale_s == pytest.approx(0.04)
    changed = tuple(1.5 * v for v in _u(run))
    for k in range(RECOVER_COUNT):  # the period is 4 steps; the last fresh setpoint at step 16
        _answer(stand, _record(start, 4 * k), changed)
    assert not stand.in_fallback
    # The limit is 2 periods of 20 ms = 40 ms = 8 steps: step 24 is exactly at the limit.
    assert stand.command(_record(start, 24)).values != _trim_values(run)
    assert stand.command(_record(start, 25)).values == _trim_values(run)
    assert stand.in_fallback


def test_the_stale_limit_is_stale_periods_times_the_period(made):
    assert StandIn(_run(made)).stale_s == pytest.approx(0.1)
    assert StandIn(Run(*made)).stale_s == pytest.approx(0.04)
    assert StandIn(_run(made, stale_periods=3)).stale_s == pytest.approx(0.15)


def test_the_old_fixed_limit_and_the_warning_are_gone():
    assert not hasattr(plant, "STALE_S")
    assert not hasattr(StandIn, "warning")


def test_a_setpoint_with_an_unknown_or_old_state_seq_is_not_fresh(made, start):
    run = _run(made)
    stand = StandIn(run)
    u = _u(run)
    for k in range(RECOVER_COUNT - 1):
        _answer(stand, _record(start, 10 * k), u)
    last = 10 * (RECOVER_COUNT - 1)
    out = stand.state_due(_record(start, last))
    assert out is not None
    now_s = last * DT_S
    stand.setpoint(state_seq=out.seq + 1, u=u, n_u=len(u), status=0, now_s=now_s)  # not sent
    stand.setpoint(state_seq=out.seq - 1, u=u, n_u=len(u), status=0, now_s=now_s)  # used one
    assert stand.in_fallback
    stand.setpoint(state_seq=out.seq, u=u, n_u=len(u), status=0, now_s=now_s)
    assert not stand.in_fallback


@pytest.mark.parametrize("bad", [math.nan, math.inf])
def test_a_setpoint_with_a_value_that_is_not_finite_is_not_fresh(made, start, bad):
    run = _run(made)
    stand = StandIn(run)
    u = _u(run)
    for k in range(RECOVER_COUNT - 1):
        _answer(stand, _record(start, 10 * k), u)
    record = _record(start, 40)
    out = stand.state_due(record)
    assert out is not None
    stand.setpoint(state_seq=out.seq, u=(*u[:-1], bad), n_u=len(u), status=0,
                   now_s=record.time_s)
    assert stand.in_fallback
    stand.setpoint(state_seq=out.seq, u=u, n_u=len(u), status=0, now_s=record.time_s)
    assert not stand.in_fallback


def _out_of_fallback_after(run: Run, start: StepRecord, *, u: Sequence[float],
                           n_u: int, status: int) -> None:
    """Four fresh setpoints, then a setpoint with `u`, `n_u` and `status` for the state of step
    40: it is the fifth of the row (ruling P7) but its values are not used. A good setpoint for
    the state of step 50 then ends the fallback at once."""
    stand = StandIn(run)
    good = _u(run)
    for k in range(RECOVER_COUNT - 1):
        _answer(stand, _record(start, 10 * k), good)
    out = stand.state_due(_record(start, 40))
    assert out is not None
    stand.setpoint(state_seq=out.seq, u=u, n_u=n_u, status=status, now_s=40 * DT_S)
    assert stand.in_fallback
    command = stand.command(_record(start, 40))
    assert command.values == _trim_values(run)
    assert command.answers_step == 40
    out = stand.state_due(_record(start, 50))
    assert out is not None
    stand.setpoint(state_seq=out.seq, u=good, n_u=len(good), status=0, now_s=50 * DT_S)
    assert not stand.in_fallback


@pytest.mark.parametrize("bad", ["n_u", "short"])
def test_a_setpoint_with_a_wrong_n_u_counts_but_gives_the_trim_command(made, start, bad):
    run = _run(made)
    u = _u(run)
    if bad == "n_u":
        _out_of_fallback_after(run, start, u=(*u, 0.0), n_u=len(u) + 1, status=0)
    else:
        _out_of_fallback_after(run, start, u=u[:-1], n_u=len(u), status=0)


def test_a_setpoint_with_status_not_0_gives_the_trim_command_for_that_tick(made, start):
    run = _run(made)
    stand = StandIn(run)
    changed = tuple(1.5 * v for v in _u(run))
    used = _recovered(stand, start, changed)
    assert used.values != _trim_values(run)
    out = stand.state_due(_record(start, 50))
    assert out is not None
    stand.setpoint(state_seq=out.seq, u=changed, n_u=len(changed), status=3, now_s=50 * DT_S)
    assert stand.in_fallback
    tick = stand.command(_record(start, 50))
    assert tick.values == _trim_values(run)
    assert (tick.answers_step, tick.stamp_s) == (50, 50 * DT_S)
    # It resets the stale timer: 50 ms after it the stand-in does not recover.
    out = stand.state_due(_record(start, 60))
    assert out is not None
    assert stand.command(_record(start, 60)).values == _trim_values(run)
    stand.setpoint(state_seq=out.seq, u=changed, n_u=len(changed), status=0, now_s=60 * DT_S)
    assert not stand.in_fallback
    assert stand.command(_record(start, 60)).values == used.values


def test_a_setpoint_with_status_not_0_counts_for_the_recover_count(made, start):
    run = _run(made)
    u = _u(run)
    _out_of_fallback_after(run, start, u=u, n_u=len(u), status=3)


def test_u_goes_to_the_named_controls_with_its_scales(made, start):
    run = _run(made)
    stand = StandIn(run)
    wanted = tuple(0.01 * (i + 1) for i in range(len(run.controls)))
    u = _u(run, wanted)
    command = _recovered(stand, start, u)
    got = dict(zip(command.names, command.values, strict=True))
    assert command.names == tuple(c.name for c in run.simulator.craft.controls())
    for entry, value, given in zip(run.controls, wanted, u, strict=True):
        assert got[entry.control] == entry.scale * given
        assert got[entry.control] == pytest.approx(value, rel=1e-15)
    assert (command.answers_step, command.stamp_s, command.epoch) == (40, 40 * DT_S, 0)


def test_a_run_with_no_controls_gives_the_trim_command_also_out_of_fallback(made, start):
    run = _run(made, controls=())
    stand = StandIn(run)
    command = _recovered(stand, start, ())
    assert command.values == _trim_values(run)


def test_a_new_epoch_clears_the_sequence_and_the_fallback_state(made, start):
    run = _run(made)
    stand = StandIn(run)
    u = _u(run)
    _recovered(stand, start, u)
    stand.state_due(_record(start, 50))  # seq 5 of epoch 0
    first = stand.command(_record(start, 0, epoch=1))
    assert stand.in_fallback
    assert (first.epoch, first.sequence, first.answers_step, first.stamp_s) == (1, 0, -1, 0.0)
    assert first.values == _trim_values(run)
    # The setpoint of a state of epoch 0 names no state of epoch 1.
    stand.setpoint(state_seq=5, u=u, n_u=len(u), status=0, now_s=0.0)
    assert stand.command(_record(start, 0, epoch=1)).answers_step == -1
    out = stand.state_due(_record(start, 0, epoch=1))
    assert out is not None and out.seq == 0
    stand.setpoint(state_seq=out.seq, u=u, n_u=len(u), status=0, now_s=0.0)
    assert stand.in_fallback
    assert stand.command(_record(start, 0, epoch=1)).answers_step == 0


def test_in_fallback_the_command_does_not_answer_a_state_that_no_setpoint_answered(made, start):
    run = _run(made)
    stand = StandIn(run)
    u = _u(run)
    before = stand.command(_record(start, 3))
    assert (before.answers_step, before.stamp_s, before.sequence) == (-1, 3 * DT_S, 0)
    assert before.values == _trim_values(run)
    answered = _answer(stand, _record(start, 0), u)
    assert (answered.answers_step, answered.stamp_s, answered.sequence) == (0, 0.0, 1)
    out = stand.state_due(_record(start, 10))  # sent, no setpoint yet
    assert out is not None
    waiting = stand.command(_record(start, 10))
    assert (waiting.answers_step, waiting.stamp_s, waiting.sequence) == (0, 10 * DT_S, 2)
    assert stand.in_fallback and waiting.values == _trim_values(run)
    # A setpoint that is not fresh still answers its state; the values stay the trim command.
    stand.setpoint(state_seq=out.seq, u=(math.nan, *u[1:]), n_u=len(u), status=0, now_s=0.05)
    bad = stand.command(_record(start, 10))
    assert (bad.answers_step, bad.stamp_s, bad.sequence) == (10, 10 * DT_S, 3)
    assert bad.values == _trim_values(run)
    # A fresh setpoint of an older state, after a newer state was answered, does not move the
    # answer back.
    older, newer = stand.state_due(_record(start, 20)), stand.state_due(_record(start, 30))
    assert older is not None and newer is not None
    stand.setpoint(state_seq=newer.seq, u=(math.nan, *u[1:]), n_u=len(u), status=0, now_s=0.15)
    stand.setpoint(state_seq=older.seq, u=u, n_u=len(u), status=0, now_s=0.15)
    assert stand.command(_record(start, 30)).answers_step == 30


def test_core_and_stand_in_in_lockstep_with_a_trim_controller_fly_2_s(made):
    run = _run(made)
    plant = Plant(run, lockstep=True)
    stand = StandIn(run)
    u = _u(run)
    fallback: list[bool] = []
    steps = round(2.0 / plant.dt_s)
    for i in range(steps):
        record = plant.record
        out = stand.state_due(record)
        if out is not None:
            stand.setpoint(state_seq=out.seq, u=u, n_u=len(u), status=0, now_s=record.time_s)
            assert plant.offer(stand.command(record)) is None
            fallback.append(stand.in_fallback)
        assert plant.ready(), plant.record.notes
        after = plant.step()
        assert after.step == i + 1
        # The command is never stale: at an instant the plant only waits for its answer.
        assert after.command_active or after.notes == (
            f"waits for the answer of step {after.step}",)
    assert plant.record.step == steps
    assert plant.record.time_s == pytest.approx(2.0, abs=1e-12)
    assert fallback == [True] * (RECOVER_COUNT - 1) + [False] * (steps // 10 - RECOVER_COUNT + 1)


def test_a_stopped_controller_gives_fallback_commands_that_the_plant_accepts(made):
    run = _run(made)
    plant = Plant(run)
    stand = StandIn(run)
    u = _u(run)
    stop_step = 100  # the controller answers the instants before 0.5 s, then stops
    steps = stop_step + round(0.4 / plant.dt_s)  # 0.4 s after the stop: more than the timeout
    fallback: list[bool] = []
    commands: list[CommandMessage] = []
    for i in range(steps):
        record = plant.record
        out = stand.state_due(record)
        if out is not None and record.step < stop_step:
            stand.setpoint(state_seq=out.seq, u=u, n_u=len(u), status=0, now_s=record.time_s)
        commands.append(stand.command(record))
        assert plant.offer(commands[-1]) is None
        fallback.append(stand.in_fallback)
        after = plant.step()
        assert after.step == i + 1
        assert after.command_active and after.notes == (), after.notes
    assert fallback[40] is False  # out of fallback at the fifth setpoint (step 40)
    # The last setpoint is at step 90 (0.45 s); the limit is 100 ms = 20 steps, so more than
    # that after it is the step 111.
    assert fallback[110] is False and all(fallback[111:])
    last = commands[-1]
    assert last.values == _trim_values(run)
    assert last.stamp_s == (steps - 1) * plant.dt_s  # P8: the time of the record
    assert last.answers_step == 90
