"""The straight wake of a flight near zero speed (`hydrosandbox.sim.low_speed`) and the start at
rest (`Simulator.rest_state`)."""

import math
from typing import Any, ClassVar

import numpy as np
import pytest
from trim_craft import SPEED_MS, boat_craft, boat_solve
from trim_craft import solve as solved_trim

import hydrosandbox as hs
from hydrosandbox.project.document import from_document, to_document
from hydrosandbox.sim.actuators import Command
from hydrosandbox.sim.low_speed import DOWN, STRAIGHT_WAKE_KIND, straight_wake

F = hs.flight


def test_the_change_of_the_model_has_a_band():
    assert not straight_wake(0.0, None, True)
    assert straight_wake(0.99, 1.0, True) and not straight_wake(1.0, 1.0, True)
    assert not straight_wake(0.99, 1.0, False) and not straight_wake(DOWN, 1.0, False)
    assert straight_wake(DOWN - 0.01, 1.0, False) and straight_wake(-1.0, 1.0, False)


def test_the_setting_has_no_trace_at_its_default():
    base = boat_solve()
    given = base.with_(straight_wake_below_ms=1.0)
    assert base.straight_wake_below_ms is None
    assert "straight_wake_below_ms" not in to_document(base)
    assert given.flow_id != base.flow_id
    assert from_document(to_document(given)) == given
    with pytest.raises(hs.InvalidDefinition, match="straight_wake_below_ms"):
        base.with_(straight_wake_below_ms=0.0)


def _boat(engine: str, limit: float | None) -> Any:
    solve = boat_solve().with_(free_surface="image", straight_wake_below_ms=limit)
    return boat_craft(engine=engine, settings=solve)  # type: ignore[arg-type]


def _still(setup: Any) -> Command:
    return Command(dict.fromkeys(setup.craft.controls(), 0.0), setup.sim._state_ids)


def _settle(state: Any) -> None:
    """The body has the speed of `state` from before: no acceleration to it."""
    state._momentum = state._table.mass_matrix(state._places) @ state._nu
    state._accel[:] = 0.0


def test_rest_state_is_refused_without_the_setting():
    with pytest.raises(hs.InvalidDefinition, match="straight_wake_below_ms"):
        _boat("reference", None).sim.rest_state(height_m=-1.0)
    with pytest.raises(hs.InvalidDefinition, match="height_m"):
        _boat("reference", 1.0).sim.rest_state(height_m=math.nan)


@pytest.mark.gpu
def test_a_flight_from_rest_to_the_wake_of_a_march():
    """At rest and backward the foils give no load and the added mass is that of the boat in
    flight. At the change to the march the load has no large jump."""
    setup = _boat("warp", 1.0)
    command = _still(setup)
    state = setup.sim.rest_state(height_m=-1.0, pitch_rad=0.02)
    assert (state[F.surge], state[F.height]) == (0.0, -1.0)
    assert state[F.pitch] == pytest.approx(0.02)
    added = np.diag(state.mass_added.matrix)
    assert added[2] > 0.0 and added[4] > 0.0
    out = setup.sim.advance(state, command)
    assert out.stepped and STRAIGHT_WAKE_KIND in [line.kind for line in out.health_lines]
    assert not out._step.part_wrench.any()
    assert state.start_flow() is None
    assert np.isnan(out.flap_load_of(setup.craft.thing("flap_port", hs.Flap)).lattice_nm)

    state._nu[:] = [1.02, 0.0, 0.03, 0.0, 0.0, 0.0]  # the next step is the first of a march
    _settle(state)
    straight = state.copy()
    limit = "straight_wake_below_ms"
    marched = setup.sim.advance(state, command)
    assert STRAIGHT_WAKE_KIND not in [line.kind for line in marched.health_lines]
    object.__setattr__(straight._context, limit, 5.0)
    quasi = setup.sim.advance(straight, command)
    object.__setattr__(straight._context, limit, 1.0)
    weight = float(marched.mass_rigid.matrix[0, 0]) * 9.81
    jump = (marched._step.part_wrench - quasi._step.part_wrench).sum(axis=0)[:3]
    assert np.abs(jump).max() < 0.01 * weight  # check T3 of the take-off design
    np.testing.assert_allclose(np.diag(state.mass_added.matrix)[2], added[2], rtol=0.02)

    state._nu[0] = 0.79  # and back to the straight wake
    _settle(state)
    twin = state.copy()
    out = setup.sim.advance(state, command)
    assert STRAIGHT_WAKE_KIND in [line.kind for line in out.health_lines] and state._flow is None
    setup.sim.advance(twin, command)
    assert twin._nu.tobytes() == state._nu.tobytes()


@pytest.mark.gpu
def test_the_setting_does_not_change_a_flight_above_the_speed():
    ends = []
    for limit in (None, 0.5 * SPEED_MS):
        setup = _boat("warp", limit)
        setup = setup._replace(pins={**setup.pins, F.height: -1.0})
        trim = solved_trim(setup).trim
        state = setup.sim.state(trim)
        for _ in range(5):
            setup.sim.advance(state, setup.sim.command(trim))
        ends.append(state._nu.tobytes())
    assert ends[0] == ends[1]


@pytest.mark.gpu
def test_a_plant_that_starts_at_rest():
    """`Run.rest`: step 0 and each reset are the craft at rest with each command 0."""
    from hydrosandbox.plant import CommandMessage, Plant, Rest, Run

    setup = _boat("warp", 1.0)
    trim = solved_trim(setup._replace(pins={**setup.pins, F.height: -1.0})).trim
    plant = Plant(Run(setup.sim, trim, rest=Rest(-1.0, 0.02)))
    for epoch in (0, 1):
        record = plant.record
        assert (record.epoch, record.step) == (epoch, 0)
        assert record.truth.position_ned_m == (0.0, 0.0, 1.0)
        assert record.truth.velocity_body_ms == (0.0, 0.0, 0.0)
        assert set(record.command.values()) == set(record.actuators.values()) == {0.0}
        names = plant.control_names
        assert plant.offer(CommandMessage(0.0, epoch, 0, names, (0.0,) * len(names))) is None
        assert plant.step().step == 1
        plant.reset()
    with pytest.raises(hs.InvalidDefinition, match="drive"):
        Run(setup.sim, trim, rest=Rest(-1.0), drive=lambda: _NoDrive())  # type: ignore[arg-type]


class _NoDrive:
    things = ()
    failures: ClassVar[dict[str, dict[str, str]]] = {}

    def close(self) -> None:
        """Nothing to close."""
