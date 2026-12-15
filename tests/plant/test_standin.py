"""The M7 stand-in rule (`hydrosandbox.plant.standin`; ROS node design 5.3, 5.4 and 9): the state
vector `x`, the command from a setpoint `u`, the stale rule and the fallback to the trim command.

The simulator is the frozen typed MiniPOC of `tests/trim_craft.py`; it and its trim are built
one time for the module. The tests of the rule make records with `dataclasses.replace` of the
record of a plant at step 0 (no step); the last test flies the plant in lockstep.
"""

import dataclasses
import math
from collections.abc import Sequence

import pytest
from trim_craft import minipoc_craft, solve

import hydrosandbox as hs
from hydrosandbox.plant import (
    RECOVER_COUNT,
    STALE_S,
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


def _run(made: tuple[hs.Simulator, hs.Trim], **fields: object) -> Run:
    sim, trim = made
    flap = str(sim.craft.thing("flap_port", hs.Flap).angle)
    prop = str(sim.craft.thing("prop_port", hs.Propeller).speed)
    states = (StateEntry("down_m", 2.0), StateEntry("qw"), StateEntry(flap, -1.0),
              StateEntry(prop, 0.5), StateEntry("p_rads", 3.0))
    return Run(sim, trim, **{"states": states, "controls": _controls(sim), **fields})  # pyright: ignore[reportArgumentType]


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
    assert out.seq == 0
    assert out.t_ns == 50_000_000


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
    assert RECOVER_COUNT == 5 and STALE_S == 0.050


def test_no_setpoint_for_more_than_50_ms_gives_the_trim_command(made, start):
    run = _run(made)
    stand = StandIn(run)
    changed = tuple(1.5 * v for v in _u(run))
    _recovered(stand, start, changed)  # the last fresh setpoint at 0.2 s
    exact = stand.command(_record(start, 50))  # 0.25 s: exactly 50 ms
    assert not stand.in_fallback and exact.values != _trim_values(run)
    late = stand.command(_record(start, 51))  # 0.255 s: 55 ms
    assert stand.in_fallback and late.values == _trim_values(run)
    assert (late.answers_step, late.stamp_s) == (40, 40 * DT_S)
    # The count starts again: a setpoint 55 ms after the last fresh one is the first of five.
    stand = StandIn(run)
    _recovered(stand, start, changed)
    out = stand.state_due(_record(start, 50))
    assert out is not None
    stand.setpoint(state_seq=out.seq, u=changed, n_u=len(changed), status=0, now_s=0.255)
    assert stand.in_fallback
    for k in range(6, 6 + RECOVER_COUNT - 1):
        _answer(stand, _record(start, 10 * k), changed)
    assert not stand.in_fallback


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


@pytest.mark.parametrize("bad", ["nan", "inf", "n_u", "short"])
def test_a_setpoint_with_nan_or_a_wrong_n_u_is_not_fresh(made, start, bad):
    run = _run(made)
    stand = StandIn(run)
    u = _u(run)
    for k in range(RECOVER_COUNT - 1):
        _answer(stand, _record(start, 10 * k), u)
    record = _record(start, 40)
    out = stand.state_due(record)
    assert out is not None
    given, n_u = {
        "nan": ((math.nan, *u[1:]), len(u)),
        "inf": ((*u[:-1], math.inf), len(u)),
        "n_u": ((*u, 0.0), len(u) + 1),
        "short": (u[:-1], len(u)),
    }[bad]
    stand.setpoint(state_seq=out.seq, u=given, n_u=n_u, status=0, now_s=record.time_s)
    assert stand.in_fallback
    stand.setpoint(state_seq=out.seq, u=u, n_u=len(u), status=0, now_s=record.time_s)
    assert not stand.in_fallback


def test_a_setpoint_with_a_status_that_is_not_0_is_used_and_counted(made, start):
    run = _run(made)
    stand = StandIn(run)
    changed = tuple(1.5 * v for v in _u(run))
    for k in range(RECOVER_COUNT):
        out = stand.state_due(_record(start, 10 * k))
        assert out is not None
        stand.setpoint(state_seq=out.seq, u=changed, n_u=len(changed), status=3,
                       now_s=10 * k * DT_S)
    assert not stand.in_fallback
    assert stand.command(_record(start, 40)).values != _trim_values(run)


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
    assert (waiting.answers_step, waiting.stamp_s, waiting.sequence) == (0, 0.0, 2)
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


def test_the_warning_when_the_stale_limit_is_less_than_two_periods(made):
    assert StandIn(_run(made)).warning == (
        "the stale limit 0.05 s is less than two periods (0.05 s)")
    assert StandIn(_run(made, controller_period_s=0.02)).warning is None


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
