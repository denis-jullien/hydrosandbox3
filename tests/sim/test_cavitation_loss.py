"""The "what if" loss of lift by cavitation (`hydrosandbox.sim.cavitation_loss`; design
2026-12-29-cavitation-what-if), with cavitation tables from a formula. The checks with loads by hand
compare with a hand calculation; the flights test the connection to `Simulator.advance`."""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from cavitation_fixture import keep_formula_tables
from trim_craft import TABLES, boat_craft, boat_solve, coarse_boat_solve
from trim_craft import solve as solved_trim

import hydrosandbox as hs
from hydrosandbox.plant import Run, with_cavitation
from hydrosandbox.sim.cavitation import CAVITATION_LIFT_KIND, cavitation_check
from hydrosandbox.sim.cavitation_loss import (
    CAVITATION_LOSS_KIND,
    CAVITATION_LOSS_ON_KIND,
    CAVITATION_LOSS_TRIM_KIND,
    CURVES,
    CavitationLoss,
    X,
    cavitation_loss,
)
from hydrosandbox.sim.engines import EngineStep
from hydrosandbox.sim.linearize import VELOCITIES
from hydrosandbox.solver.drag_tables import StripDrag
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.surface import pose_of
from hydrosandbox.solver.ventilation import AirInput
from hydrosandbox.solver.wave_table import G_MS2

DEPTH_M = 0.3
FALL_UP, FALL_LOW = 0.5, 0.25
LEVEL = pose_of(0.0, 0.0, 0.0)
CD = 0.01


@pytest.fixture(scope="module")
def foil(tmp_path_factory):
    """A level foil of 1 m span and 0.1 m chord at `DEPTH_M`, and its loss with the 64A309."""
    wing = hs.Airfoil.naca4("0012")
    part = hs.Foil("foil", tuple(hs.Section((0.0, y, DEPTH_M), 0.1, wing) for y in (-0.5, 0.5)))
    leg = hs.Strut("strut", tuple(hs.Section((0.0, 0.0, z), 0.1, wing) for z in (-0.2, DEPTH_M)),
                   ends_on={"last": part})
    craft = hs.Craft("k", axes=hs.Axes.BODY, parts=[part, leg],
                     body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))
    solve = hs.Solve(dt_s=0.004, reference_speed_ms=6.0, speed_range_ms=(5.0, 20.0),
                     step_ratio_limits=(0.1, 10.0), free_surface="image",
                     tables=hs.read_section_tables(TABLES / "boat"))
    lay = layout(craft, hs.mesh(craft, solve))
    store = hs.Store(tmp_path_factory.mktemp("store"))
    keep_formula_tables(store, craft, lay, solve, rear_up=1.0, front_low=1.0, fall_up=FALL_UP,
                        fall_low=FALL_LOW)
    check, _ = cavitation_check(craft, lay, solve, store, "here")
    loss = cavitation_loss(lay, solve, check, "64A309", "here")
    assert loss is not None
    return SimpleNamespace(loss=loss, lay=lay, density=solve.density_kgm3, solve=solve, check=check,
                           strips=lay.strip_part == lay.part_names.index("foil"))


def _speed_at(foil: Any, k: float) -> float:
    head = 101325.0 - 1700.0 + foil.density * G_MS2 * DEPTH_M
    return math.sqrt(2.0 * head / (foil.density * k))


def _flow(foil: Any, k: float, cl: float, wet: float = 1.0) -> EngineStep:
    """A step of the foil at the cavitation number `k` with the lift `cl` and the drag `CD`."""
    lay, speed = foil.lay, _speed_at(foil, k)
    strips = len(lay.strip_part)
    area = lay.strip_chord_m * lay.strip_width_m
    size = np.where(foil.strips, 0.5 * foil.density * speed**2 * area * CD * wet, 0.0)
    force = size[:, None] * np.array([-1.0, 0.0, 0.0])
    moment = np.cross(lay.strip_point, force)
    wrench = np.zeros((len(lay.part_names), 6))
    np.add.at(wrench, lay.strip_part, np.concatenate((force, moment), axis=1))
    drag = StripDrag(force, wrench, np.where(foil.strips, cl, 0.0),
                     np.where(foil.strips, speed, 0.0))
    return EngineStep(np.zeros_like(wrench), np.zeros((strips, 3)), (), drag,
                      strip_drag_moment_nm=moment, strip_wet=np.full(strips, wet))


def _next(foil: Any, flow: EngineStep, air: AirInput | None = None, loss: Any = None
          ) -> tuple[Any, AirInput | None]:
    """The loss of the step after `flow`."""
    rule = loss or foil.loss
    state = rule.loaded(rule.start(), flow, {}, LEVEL)[0]
    return rule.step(state, air)


@pytest.mark.parametrize("name", CURVES)
def test_a_strip_keeps_the_part_of_its_lift_of_the_curve(foil, name):
    loss = CavitationLoss(foil.lay, foil.check, name, foil.density)
    for x, part in zip(X, CURVES[name].lift, strict=True):
        state, given = _next(foil, _flow(foil, x * FALL_UP + 1e-9, 0.4), loss=loss)
        if part == 1.0:
            assert given is None
            continue
        assert given is not None and given.keep is not None and not given.air.any()
        assert given.keep[foil.strips] == pytest.approx(part, abs=1e-6)
        assert (given.keep[~foil.strips] == 1.0).all() and state.given
    # Between two points a straight line, and below the first one its value.
    for x, part in ((0.65, np.mean(CURVES[name].lift[2:4])), (0.2, CURVES[name].lift[0])):
        given = _next(foil, _flow(foil, x * FALL_UP, 0.4), loss=loss)[1]
        assert given is not None and given.keep is not None
        assert given.keep[foil.strips] == pytest.approx(part, abs=1e-6)


def test_a_lift_down_reads_the_limit_of_the_lower_side(foil):
    assert _next(foil, _flow(foil, 0.4, -0.4))[1] is None
    given = _next(foil, _flow(foil, 0.7 * FALL_LOW, -0.4))[1]
    assert given is not None and given.keep is not None
    assert given.keep[foil.strips] == pytest.approx(CURVES["64A309"].lift[3], abs=1e-6)


def test_a_dry_strip_and_a_strip_with_air_have_no_loss(foil):
    flow = _flow(foil, 0.6 * FALL_UP, 0.4)
    assert _next(foil, flow._replace(strip_wet=np.zeros(foil.strips.size)))[1] is None
    zeros = np.zeros(foil.strips.size)
    air = np.where(np.arange(foil.strips.size) == np.flatnonzero(foil.strips)[0], 1.0, 0.0)
    faces: Any = object()
    given = _next(foil, flow, AirInput(air, faces))[1]
    assert given is not None and given.keep is not None and given.faces is faces
    assert given.air is air and (given.keep[air > 0.0] == 1.0).all()
    assert (given.keep[foil.strips & (air == 0.0)] < 1.0).all()
    # The air of the ventilation goes on as it is when no strip has a loss.
    only = AirInput(zeros, faces)
    assert _next(foil, _flow(foil, 2.0, 0.4), only)[1] is only


def test_the_step_after_the_last_loss_puts_the_corrections_back(foil):
    state, given = _next(foil, _flow(foil, 0.6 * FALL_UP, 0.4))
    assert given is not None
    after = foil.loss.loaded(state, _flow(foil, 2.0, 0.4), {}, LEVEL)[0]
    after, last = foil.loss.step(after, None)
    assert last is not None and last.free.all()
    after = foil.loss.loaded(after, _flow(foil, 2.0, 0.4), {}, LEVEL)[0]
    assert foil.loss.step(after, None)[1] is None


def test_the_wet_lift_goes_to_the_next_step(foil):
    """A strip that has its part of the lift gives the same loss again, not a larger one."""
    k, part = 0.6 * FALL_UP, CURVES["64A309"].lift[2]
    state, _ = _next(foil, _flow(foil, k, 0.4))
    after, _, at_wet, limits, _ = foil.loss.loaded(state, _flow(foil, k, 0.4 * part), {}, LEVEL)
    assert at_wet.strip_cl[foil.strips] == pytest.approx(0.4)
    assert after.seen is limits


@pytest.mark.parametrize("sign", [1.0, -1.0])
def test_the_drag_and_the_moment_of_the_loss(foil, sign):
    """`K g` more drag along the flow and `cl_wet m` about the quarter chord, with the nose toward
    the low-pressure side; half of each strip is wet."""
    fall = FALL_UP if sign > 0.0 else FALL_LOW
    k, curve = 0.5 * fall, CURVES["64A309"]
    state, _ = _next(foil, _flow(foil, k, sign * 0.4))
    flow = _flow(foil, k, sign * 0.4 * curve.lift[1], wet=0.5)
    _, found, _, _, lines = foil.loss.loaded(state, flow, {}, LEVEL)
    assert found.drag is not None and flow.drag is not None
    head = 0.5 * foil.density * _speed_at(foil, k) ** 2
    area = 0.1 * foil.lay.strip_width_m[foil.strips].sum() * 0.5
    part = foil.lay.part_names.index("foil")
    more = found.drag.part_wrench[part] - flow.drag.part_wrench[part]
    drag = head * area * k * curve.drag[1]
    assert more[0] == pytest.approx(-drag, rel=1e-5) and more[1:3] == pytest.approx([0.0, 0.0])
    # Positive pitch is nose up; the drag acts at the depth of the foil.
    pitch = head * area * 0.1 * sign * 0.4 * curve.moment[1]
    assert more[4] == pytest.approx(pitch - DEPTH_M * drag, rel=1e-5)
    assert found.drag.strip_drag_n.sum(axis=0) == pytest.approx(
        found.drag.part_wrench[:, :3].sum(axis=0))
    assert found.strip_drag_moment_nm is not None
    assert found.strip_drag_moment_nm.sum(axis=0) == pytest.approx(
        found.drag.part_wrench[:, 3:].sum(axis=0))
    assert found.drag.strip_cl is flow.drag.strip_cl
    [line, _] = lines
    assert line.kind == CAVITATION_LOSS_KIND and line.subject == ("foil",)
    assert line.number == pytest.approx(1.0 - curve.lift[1], abs=1e-6)
    assert "what if, not a prediction: 55 % less lift" in line.text and "64A309" in line.text


def test_the_lines_of_the_first_loss_and_of_a_k_below_the_test(foil):
    k = 0.3 * FALL_UP
    state, _ = _next(foil, _flow(foil, k, 0.4))
    after, _, _, _, lines = foil.loss.loaded(state, _flow(foil, k, 0.1), {}, LEVEL)
    assert [line.kind for line in lines] == [CAVITATION_LOSS_KIND, CAVITATION_LOSS_TRIM_KIND]
    assert "K is below the range of the test" in lines[0].text
    state, _ = foil.loss.step(after, None)
    lines = foil.loss.loaded(state, _flow(foil, k, 0.1), {}, LEVEL).lines
    assert [line.kind for line in lines] == [CAVITATION_LOSS_KIND]


def test_no_change_with_no_loss(foil):
    flow = _flow(foil, 2.0, 0.4)
    state, given = _next(foil, flow)
    found = foil.loss.loaded(state, flow, {}, LEVEL)
    assert given is None and found.flow is flow and found.lines == ()


def test_a_build_that_cannot_have_the_loss_is_refused(foil):
    assert cavitation_loss(foil.lay, foil.solve, None, None, "here") is None
    for name, check, solve, words in (
            ("4412", foil.check, foil.solve, "give one of '64A309', '16-309'"),
            ("64A309", None, foil.solve, "cavitation=True"),
            ("64A309", foil.check, foil.solve.with_(lift="lattice"), "lift=")):
        with pytest.raises(hs.InvalidDefinition, match=words):
            cavitation_loss(foil.lay, solve, check, name, "here")
    solve = coarse_boat_solve("image")
    craft = hs.reference_boat()
    with pytest.raises(hs.InvalidDefinition, match="cavitation=True"):
        hs.build(craft, hs.mesh(craft, solve), solve, cavitation_loss="64A309")


@pytest.fixture(scope="module")
def boat(gpu, tmp_path_factory):
    """`boat(fall)`: a boat with a trim, a build with the warning and `K_fall` `fall` everywhere."""
    solve = boat_solve(free_surface="image", tables=hs.read_section_tables(TABLES / "boat"))
    setup = boat_craft(settings=solve)
    setup = setup._replace(pins={**setup.pins, hs.flight.height: 0.15})
    trim = solved_trim(setup).trim

    def make(fall: float) -> Run:
        store = hs.Store(tmp_path_factory.mktemp("store"))
        keep_formula_tables(store, setup.craft, setup.sim._layout, solve, fall_low=fall,
                            fall_up=fall)
        sim = hs.build(setup.craft, setup.sim.mesh, solve, store=store, cavitation=True)
        return Run(simulator=sim, trim=trim)

    return make


def _fly(run: Run, steps: int, held: bool = False, copy_at: int | None = None) -> list[Any]:
    sim = run.simulator
    state = sim.state(run.trim, held=VELOCITIES if held else ())
    outs = []
    for n in range(steps):
        if n == copy_at:
            state = state.copy()
        outs.append(sim.advance(state, sim.command(run.trim)))
    return outs


def _kinds(out: Any) -> set[Any]:
    return {line.kind for line in out.health_lines}


@pytest.mark.gpu
def test_a_flight_above_the_limit_is_the_flight_with_no_loss(boat):
    """Check 2 of the design: the same loads, bit for bit."""
    run = boat(0.01)
    on = with_cavitation(run, loss="16-309")
    assert on.simulator.cavitation_loss == "16-309" and on.simulator.id == run.simulator.id
    assert with_cavitation(on) is on and with_cavitation(on, True) is on
    assert with_cavitation(on, loss="off").simulator.cavitation_loss is None
    assert not with_cavitation(on, False).simulator.has_cavitation
    with pytest.raises(hs.InvalidDefinition, match="cavitation=True"):
        with_cavitation(on, False, "64A309")
    for a, b in zip(_fly(run, 5), _fly(on, 5), strict=True):
        assert a.strip_force_n.tobytes() == b.strip_force_n.tobytes()
        assert _kinds(b) - _kinds(a) == {CAVITATION_LOSS_ON_KIND}


@pytest.mark.gpu
def test_a_flight_below_the_limit_loses_lift_and_is_steady(boat):
    """Checks 4 and 6 of the design, at held velocities: the strips keep their part of the wet lift,
    and the lift does not jump. A copy of a state flies as the state."""
    run = boat(20.0)
    on = with_cavitation(run, loss="64A309")
    wet, less = _fly(run, 40, held=True), _fly(on, 40, held=True)
    again = _fly(on, 10, held=True, copy_at=5)
    assert again[-1].strip_force_n.tobytes() == less[9].strip_force_n.tobytes()
    kinds = _kinds(less[-1])
    assert {CAVITATION_LOSS_KIND, CAVITATION_LIFT_KIND} <= kinds
    assert CAVITATION_LOSS_KIND not in _kinds(less[0])
    assert CAVITATION_LOSS_TRIM_KIND in _kinds(less[1])
    lift = np.array([np.linalg.norm(out.strip_force_n, axis=1) for out in less])
    whole = np.linalg.norm(wet[-1].strip_force_n, axis=1)
    big = whole > 0.2 * whole.max()
    assert np.abs(np.diff(lift[20:], axis=0))[:, big].max(axis=0) == pytest.approx(
        0.0, abs=0.01 * whole[big].max())
    assert (lift[-1][big] < 0.95 * whole[big]).all()
