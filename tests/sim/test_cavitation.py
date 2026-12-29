"""The cavitation warning of a flight (`hydrosandbox.sim.cavitation`; design 2026-12-28, section
17), with tables from a formula. The checks with loads by hand compare K with a hand calculation;
one flight tests the connection to `Simulator.advance`."""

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
from hydrosandbox.sim.cavitation import (
    CAVITATION_LIFT_KIND,
    CAVITATION_NOT_KNOWN_KIND,
    CAVITATION_STARTS_KIND,
    cavitation_check,
)
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.surface import pose_of
from hydrosandbox.solver.wave_table import G_MS2

DEPTH_M = 0.3
SPEED_MS = 15.0
START, FALL_UP, FALL_LOW = 1.0, 0.5, 0.3


@pytest.fixture(scope="module")
def foil(tmp_path_factory):
    """A foil of 1 m span at `DEPTH_M` with a strut, and its check: `K_start` 1, `K_fall` 0.5 on the
    upper side and 0.3 on the lower side."""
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
    keep_formula_tables(store, craft, lay, solve, rear_up=START, front_low=0.8, fall_up=FALL_UP,
                        fall_low=FALL_LOW)
    check, notes = cavitation_check(craft, lay, solve, store, "here")
    assert notes == ()
    return SimpleNamespace(check=check, lay=lay, density=solve.density_kgm3)


def _speed_at(foil: Any, k: float, depth_m: float = DEPTH_M) -> float:
    """The speed at which K is `k` at `depth_m` (`solve.density_kgm3`, p_atm 101325 Pa and p_v
    1700 Pa: `sim.ventilation.VAPOUR_MARGIN_PA`)."""
    head = 101325.0 - 1700.0 + foil.density * G_MS2 * depth_m
    return math.sqrt(2.0 * head / (foil.density * k))


def _lines(foil: Any, speed: float, cl: float, *, pose: Any = None, wet: Any = None,
           air: Any = None) -> list[Any]:
    strips = len(foil.lay.strip_part)
    lift = np.where(foil.lay.strip_part == foil.lay.part_names.index("foil"), cl, 0.0)
    drag: Any = SimpleNamespace(strip_cl=lift, strip_speed_ms=np.where(lift != 0.0, speed, 0.0))
    given: Any = None if air is None else SimpleNamespace(air=np.full(strips, air))
    limits = foil.check.limits(drag, {}, pose_of(0.0, 0.0, 0.0) if pose is None else pose)
    return list(foil.check.lines(limits, wet, given))


def test_the_two_lines_come_at_their_k(foil):
    for k, kinds in ((1.01, []), (0.99, [CAVITATION_STARTS_KIND]),
                     (0.51, [CAVITATION_STARTS_KIND]),
                     (0.49, [CAVITATION_STARTS_KIND, CAVITATION_LIFT_KIND])):
        lines = _lines(foil, _speed_at(foil, k), 0.4)
        assert [line.kind for line in lines] == kinds
        assert all(line.subject == ("foil",) for line in lines)
        for line, limit in zip(lines, (START, FALL_UP), strict=False):
            assert line.number == pytest.approx(limit - k, abs=1e-9)
            assert f"K {k:.2f} is below {limit:.2f}" in line.text and "100 %" in line.text


def test_a_lift_down_reads_the_lower_side(foil):
    assert len(_lines(foil, _speed_at(foil, 0.4), 0.4)) == 2
    assert len(_lines(foil, _speed_at(foil, 0.4), -0.4)) == 1
    assert len(_lines(foil, _speed_at(foil, 0.29), -0.4)) == 2


def test_the_depth_is_that_of_the_strip_below_the_surface(foil):
    # At a roll of 90 deg to starboard the starboard end is deep: K is highest there.
    strips = foil.lay.strip_part == foil.lay.part_names.index("foil")
    drag: Any = SimpleNamespace(strip_cl=np.full(strips.size, 0.4),
                                strip_speed_ms=np.full(strips.size, SPEED_MS))
    k = foil.check.limits(drag, {}, pose_of(0.0, math.radians(90.0), 0.0))[0][strips]
    y = foil.lay.strip_point[strips, 1]
    head = 0.5 * foil.density * SPEED_MS**2
    depth = np.maximum(y, 0.0)  # no pressure below that of the air above the surface
    assert np.allclose(k, (101325.0 - 1700.0 + foil.density * G_MS2 * depth) / head)


def test_a_dry_strip_and_a_strip_with_air_have_no_line(foil):
    speed = _speed_at(foil, 0.4)
    strips = len(foil.lay.strip_part)
    assert _lines(foil, speed, 0.4, wet=np.zeros(strips)) == []
    assert _lines(foil, speed, 0.4, air=1.0) == []
    assert len(_lines(foil, speed, 0.4, wet=np.ones(strips), air=0.0)) == 2


def test_a_lift_outside_the_table_is_not_known(foil):
    [line] = _lines(foil, _speed_at(foil, 1.2), 2.0)
    assert line.kind == CAVITATION_NOT_KNOWN_KIND and line.number == pytest.approx(1.0)
    kinds = {line.kind for line in _lines(foil, _speed_at(foil, 0.4), 2.0)}
    assert kinds == {CAVITATION_STARTS_KIND, CAVITATION_LIFT_KIND}


def test_a_build_that_cannot_have_the_check_is_refused():
    craft = hs.reference_boat()
    for solve, words in ((coarse_boat_solve("image"), "section tables"),
                         (coarse_boat_solve("none").with_(
                             tables=hs.read_section_tables(TABLES / "boat")), "free_surface")):
        with pytest.raises(hs.InvalidDefinition, match=words):
            hs.build(craft, hs.mesh(craft, solve), solve, cavitation=True)
    with pytest.raises(hs.InvalidDefinition, match="cavitation"):
        hs.build(craft, hs.mesh(craft, solve), solve, cavitation=1)  # type: ignore[arg-type]


@pytest.mark.gpu
def test_a_flight_with_the_warning_is_the_flight_without(tmp_path):
    """The same trim, ids and loads, bit for bit; the lines of the warning are the difference."""
    solve = boat_solve(free_surface="image", tables=hs.read_section_tables(TABLES / "boat"))
    setup = boat_craft(settings=solve)
    setup = setup._replace(pins={**setup.pins, hs.flight.height: 0.15})
    trim = solved_trim(setup).trim
    store = hs.Store(tmp_path)
    keep_formula_tables(store, setup.craft, setup.sim._layout, solve, front_up=9.0, fall_low=9.0,
                        fall_up=9.0)
    plain = hs.build(setup.craft, setup.sim.mesh, solve, store=store)
    run = Run(simulator=plain, trim=trim)
    on = with_cavitation(run, True)
    assert on.simulator is not plain and with_cavitation(run, False) is run
    assert on.simulator.id == plain.id and on.trim is trim
    outs = []
    for sim in (plain, on.simulator):
        state = sim.state(trim)
        state[hs.flight.sway] = 0.3
        outs.append([sim.advance(state, sim.command(trim)) for _ in range(5)])
    kinds = {CAVITATION_STARTS_KIND, CAVITATION_LIFT_KIND}
    for a, b in zip(*outs, strict=True):
        assert a.strip_force_n.tobytes() == b.strip_force_n.tobytes()
        extra = [line for line in b.health_lines if line.kind in kinds]
        assert {line.kind for line in extra} == kinds
        assert [line for line in b.health_lines if line.kind not in kinds] == list(a.health_lines)
