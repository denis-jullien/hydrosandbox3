"""The start and the return of ventilation in a flight (`hydrosandbox.sim.ventilation`; design
2026-12-26, sections 4 to 6). The rule is tested with loads that are written by hand; one flight tests the
connection to `Simulator.advance`."""

from __future__ import annotations

import math
from dataclasses import replace
from types import SimpleNamespace
from typing import Any, Literal

import numpy as np
import pytest
from trim_craft import TABLES, Fault, boat_craft, boat_solve, coarse_boat_solve
from trim_craft import solve as solved_trim

import hydrosandbox as hs
from hydrosandbox.project.document import from_document, to_document
from hydrosandbox.sea import SeaFrame
from hydrosandbox.sim.actuators import Command
from hydrosandbox.sim.advance import STEP_STOPPED_BY_ERROR_KIND
from hydrosandbox.sim.body import rotation
from hydrosandbox.sim.low_speed import STRAIGHT_WAKE_KIND
from hydrosandbox.sim.sea_report import POINTS_ABOVE_SEA_KIND
from hydrosandbox.sim.ventilation import (
    VENTILATION_ENDED_KIND,
    VENTILATION_NEAR_KIND,
    VENTILATION_STARTED_KIND,
    VENTILATION_WET_FAULT_KIND,
    AirState,
    FlightAir,
    change_shape,
    choked,
    flight_air,
)
from hydrosandbox.sim.ventilation_limits import (
    START_MARGIN,
    strut_return_froude,
    strut_start_angle,
    tip_return_angle,
    tip_start_angle,
)
from hydrosandbox.solver.device.compare import RUN_BAND
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.lift_tables import strip_frames, strip_potential
from hydrosandbox.solver.reference.cut import FOIL_CUTS_SURFACE_KIND, cut, wet_geometry
from hydrosandbox.solver.reference.step import onset_of_body
from hydrosandbox.solver.sea_step import SeaStep, sea_steps, water_velocity
from hydrosandbox.solver.surface import pose_of

SPEED_MS = 6.0
CHORD_M = 0.1
DEPTH_M = 0.3
"""The depth of the foil of `_rule` at the height 0."""


def _craft(struts: tuple[float, ...]) -> hs.Craft:
    """A foil of 1 m span at the depth `DEPTH_M`, with a strut at each `y` of `struts`."""
    wing = hs.Airfoil.naca4("0012")
    foil = hs.Foil("foil", (hs.Section((0.0, -0.5, DEPTH_M), CHORD_M, wing),
                            hs.Section((0.0, 0.5, DEPTH_M), CHORD_M, wing)))
    legs = [hs.Strut(f"strut_{k}", (hs.Section((0.0, y, -0.2), CHORD_M, wing),
                                    hs.Section((0.0, y, DEPTH_M), CHORD_M, wing)),
                     ends_on={"last": foil}) for k, y in enumerate(struts)]
    return hs.Craft("air", axes=hs.Axes.BODY, parts=[foil, *legs],
                    body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))


def _solve(**fields: Any) -> hs.Solve:
    return hs.Solve(dt_s=0.004, reference_speed_ms=SPEED_MS, speed_range_ms=(5.0, 7.0),
                    step_ratio_limits=(0.1, 10.0), **fields)


def _rule_of(craft: hs.Craft, solve: hs.Solve | None = None) -> FlightAir:
    solve = _solve(ventilation="on") if solve is None else solve
    mesh = hs.mesh(craft, solve)
    return FlightAir(craft, mesh, layout(craft, mesh), solve)


def _rule(struts: tuple[float, ...] = (0.0,)) -> FlightAir:
    return _rule_of(_craft(struts))


def _mast_rule(tips: tuple[float, float], at_m: float, joined: bool) -> tuple[FlightAir, Any]:
    """The rule and the mesh of a foil from `tips[0]` to `tips[1]` with a mast at y = `at_m`: with
    a junction, or with its end half a chord above the foil."""
    wing = hs.Airfoil.naca4("0012")
    foil = hs.Foil("foil", tuple(hs.Section((0.0, y, DEPTH_M), CHORD_M, wing) for y in tips))
    end_m = DEPTH_M if joined else DEPTH_M - 0.5 * CHORD_M
    mast = hs.Strut("mast", (hs.Section((0.0, at_m, -0.2), CHORD_M, wing),
                             hs.Section((0.0, at_m, end_m), CHORD_M, wing)),
                    ends_on={"last": foil} if joined else {})
    craft = hs.Craft("air", axes=hs.Axes.BODY, parts=[foil, mast],
                     body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))
    solve = _solve(ventilation="on")
    return _rule_of(craft, solve), hs.mesh(craft, solve)


class _Flight:
    """The rule with loads by hand: `load` by unit name, above 0 toward the upper side, 0 for the
    others. The motion: 6 m/s ahead, a sway that gives the slip `slip_deg` and a heave that gives the
    incidence `alpha_deg`; or `nu`. `load` is that of the wet flow; the last step of the flow of the
    flight has `share` of it. The wet part of each strip is that of the cut of the engine at the pose."""

    def __init__(self, rule: FlightAir) -> None:
        self.rule, self.state = rule, rule.start()

    def step(self, *, height_m: float = 0.0, roll_deg: float = 0.0, pitch_deg: float = 0.0,
             slip_deg: float = 0.0,
             alpha_deg: float = 0.0, sea: Any = None, drag_n: float = 0.0, margin: float = 1.0,
             speed_ms: float = SPEED_MS, nu: Any = None, angles: Any = None,
             share: float = 1.0, start: Any = None, **load: float
             ) -> tuple[Any, tuple[Any, ...]]:
        rule = self.rule
        lay = rule._lay
        strips = len(lay.strip_part)
        by_unit = np.array([load.get(name.replace(" ", "_"), 0.0) for name in rule.names])
        parts = len(lay.part_names)
        drag = SimpleNamespace(strip_cl=by_unit[rule._unit], part_wrench=np.zeros((parts, 6)),
                               strip_speed_ms=np.full(strips, speed_ms))
        wrench = np.zeros((parts, 6))
        wrench[0, 0] = -drag_n
        angles = {} if angles is None else angles
        pose = pose_of(height_m, math.radians(roll_deg), math.radians(pitch_deg))
        last: Any = SimpleNamespace(drag=drag, part_wrench=wrench,
                                    strip_wet=cut(lay, lay.geometry(angles), pose).strip_wet,
                                    air_margin=np.full(strips, margin))
        flown = SimpleNamespace(**{**vars(last), "drag": SimpleNamespace(
            **{**vars(drag), "strip_cl": share * drag.strip_cl})})
        if nu is None:
            nu = [SPEED_MS, SPEED_MS * math.tan(math.radians(slip_deg)),
                  SPEED_MS * math.tan(math.radians(alpha_deg)), 0.0, 0.0, 0.0]
        with np.errstate(all="raise"):
            self.state, air, lines = rule.step(
                replace(self.state, last=flown, wet=last), np.array(nu, dtype=np.float64),
                angles, pose, sea, start)
        return air, lines

    def of(self, name: str) -> Any:
        return self.rule.units(self.state)[name]

    def suction(self, slip_deg: float) -> float:
        """The side of a strut (+1 upper, -1 lower) with the low pressure at a slip: the boat goes
        to starboard with a slip above 0, so it is the port side."""
        lay = self.rule._lay
        strut = lay.part_names.index("strut_0")
        upper_is_starboard = float(lay.normals[lay.ring_part == strut][0, 1]) > 0.0
        return -math.copysign(1.0, slip_deg) * (1.0 if upper_is_starboard else -1.0)


FROUDE = SPEED_MS / math.sqrt(9.80665 * DEPTH_M)
BACK_LOAD = (float(strut_return_froude(1.0, DEPTH_M / CHORD_M)) / FROUDE) ** 2
"""The load `C` of a strut of `_rule` with `F_r = Fn_h` (eq. 4.5 goes with `C^-0.5`)."""
FROUDE_C = SPEED_MS / math.sqrt(9.80665 * CHORD_M)
TIP_START_DEG = math.degrees(tip_start_angle(FROUDE_C))
TIP_BACK_DEG = math.degrees(tip_return_angle(FROUDE_C))
CHANGE_STEPS = math.ceil(3.5 * CHORD_M / (SPEED_MS * 0.004))


def test_the_choking_limit_is_eq_23_of_elata():
    """By hand: `C_CH = 0.02 sqrt(1.225 / 1000) 0.1 / 0.01^2 = 0.7`, the limit `5 sqrt(0.7)`."""
    limit = 5.0 * math.sqrt(0.02 * math.sqrt(1.225 / 1000.0) * 0.1 / 0.01**2)
    assert choked(limit - 0.01, 0.02, 0.1, 0.01, 1000.0)
    assert not choked(limit + 0.01, 0.02, 0.1, 0.01, 1000.0)


def test_the_units_of_a_foil_are_divided_at_its_struts():
    assert _rule(()).names == ("foil port half", "foil starboard half")
    assert _rule().names == ("foil port half", "foil starboard half", "strut_0")
    two = _rule((-0.25, 0.25))
    assert two.names[:3] == ("foil port half", "foil middle", "foil starboard half")
    assert [(two.names[f.foil], two.names[f.strut], f.side) for f in two._feeds] == [
        ("foil port half", "strut_0", -two._feeds[1].side),
        ("foil middle", "strut_0", two._feeds[1].side),
        ("foil middle", "strut_1", -two._feeds[1].side),
        ("foil starboard half", "strut_1", two._feeds[1].side)]


@pytest.mark.parametrize(("tips", "at"), [((0.0, 0.5), 0.0), ((-0.5, 0.0), 0.0),
                                          ((-0.5, 0.5), 0.49)])
def test_a_strut_with_no_junction_at_a_foil_tip_does_not_cut_the_foil(tips, at):
    """An L-foil: the mast ends half a chord above the tip. The outermost line of the lattice is
    inside the tip, so its `eta` is not 0 or 1, and a cut there gives a part with no strip."""
    rule, _ = _mast_rule(tips, at, joined=False)
    assert rule.names == ("foil", "mast")
    assert [(rule.names[f.foil], rule.names[f.strut]) for f in rule._feeds] == [("foil", "mast")]
    # The other end of the foil is a tip with an air path of its own.
    assert rule._tip.tolist() == [True, False]


@pytest.mark.parametrize(("tips", "at_m", "names"), [
    ((0.0, 0.5), 0.0, ("foil", "mast")),
    ((-0.5, 0.5), 0.02, ("foil port half", "foil starboard half", "mast")),
    ((0.0, 0.1), None, ("foil",))], ids=["L-foil", "mast near the middle", "one strip, no strut"])
def test_a_build_has_strips_in_each_unit(tips, at_m, names):
    """`hs.build` with the tables of the reference boat. A foil with one strip is not cut at
    mid-span: one half would have no strip."""
    wing = hs.reference_boat().part("front_foil", hs.Foil).sections[0].airfoil
    parts: list[Any] = [hs.Foil("foil", tuple(
        hs.Section((0.0, y, DEPTH_M), CHORD_M, wing) for y in tips))]
    counts = {"foil": hs.PartMesh(2, least_strips=1 if at_m is None else 4, max_ring_aspect=20.0)}
    if at_m is not None:
        parts.append(hs.Strut("mast", tuple(hs.Section((0.0, at_m, z), CHORD_M, wing)
                                            for z in (-0.2, DEPTH_M - 0.5 * CHORD_M))))
        counts["mast"] = hs.PartMesh(2, least_strips=4, max_ring_aspect=20.0)
    craft = hs.Craft("air", axes=hs.Axes.BODY, parts=parts,
                     body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))
    solve = coarse_boat_solve("image").with_(
        parts=counts, engine="reference", ventilation="on",
        tables=hs.read_section_tables(TABLES / "boat"))
    rule = hs.build(craft, hs.mesh(craft, solve), solve)._air
    assert rule is not None and rule.names == names
    assert np.all(np.bincount(rule._unit, minlength=len(names)) > 0)
    fed = [rule.names[feed.foil] for feed in rule._feeds]
    assert fed == [name for name in names if name != "mast" and at_m is not None]


@pytest.mark.parametrize("tips", [(0.0, 0.5), (-0.5, 0.0)])
def test_a_junction_at_a_foil_end_gives_one_pair(tips):
    """The mesh has two junctions for an end on an end: the strut on the foil and the foil on the
    strut."""
    rule, mesh = _mast_rule(tips, 0.0, joined=True)
    assert len(mesh.junctions) == 2
    assert [(rule.names[f.foil], rule.names[f.strut]) for f in rule._feeds] == [("foil", "mast")]


def _kinds(lines: Any) -> list[tuple[Any, str]]:
    return [(line.kind, line.subject[0]) for line in lines]


@pytest.mark.parametrize("way", [1.0, -1.0])
def test_a_strut_starts_above_its_angle_and_returns_at_its_froude_number(way):
    """The start: 21 deg, with a load on the side of the angle. The return: `Fn_h = F_r`, at the
    next step. Between the two limits the state stays."""
    flight = _Flight(_rule())
    side = flight.suction(way)
    load = side * 4.0 * BACK_LOAD
    air, lines = flight.step(slip_deg=20.9 * way, strut_0=load)
    unit = flight.of("strut_0")
    assert air is None and not lines and unit.air == 0.0 and unit.path == "surface"
    # The angle is the yaw angle of a strut in a tank.
    assert unit.start_ratio == pytest.approx(20.9 / 21.0, abs=1e-9)
    assert unit.stay_ratio == pytest.approx(2.0, rel=1e-6) and unit.load == pytest.approx(load)
    _, lines = flight.step(slip_deg=21.1 * way, strut_0=load)
    assert _kinds(lines) == [(VENTILATION_STARTED_KIND, "strut_0")]
    assert lines[0].number == pytest.approx(21.1 / 21.0) and "21.1 deg" in lines[0].text
    # The change: 3.5 chords of travel. The state is linear; the engine and the output have the
    # smooth shape of it. The air is on the low-pressure side.
    u, share = flight.rule.names.index("strut_0"), SPEED_MS * 0.004 / (3.5 * CHORD_M)
    for k in (1, 2, 3):
        assert flight.state.amount[u] == pytest.approx(k * share)
        shape = (k * share) ** 2 * (3.0 - 2.0 * k * share)
        assert flight.of("strut_0").air == pytest.approx(side * shape)
        air, _ = flight.step(slip_deg=10.0 * way, strut_0=load, margin=-1.0)
        assert air is not None and np.abs(air.air).max() == abs(flight.of("strut_0").air)
    for _ in range(CHANGE_STEPS):
        air, _ = flight.step(slip_deg=10.0 * way, strut_0=load, margin=-1.0)
    assert flight.of("strut_0").air == side and air is not None and set(air.air) == {0.0, side}
    assert not flight.step(slip_deg=5.0 * way, strut_0=side * 1.01 * BACK_LOAD, margin=-1.0)[1]
    assert flight.of("strut_0").stay_ratio > 1.0
    _, lines = flight.step(slip_deg=5.0 * way, strut_0=side * 0.99 * BACK_LOAD)
    assert _kinds(lines) == [(VENTILATION_ENDED_KIND, "strut_0")]
    for _ in range(CHANGE_STEPS):
        flight.step()
    assert flight.of("strut_0").air == 0.0
    # The step after the last air puts the corrections of the flow back to 0; then no input.
    assert not flight.state.given or flight.step()[0] is not None
    assert flight.step()[0] is None


def test_the_return_of_a_strut_reads_the_load_of_the_wet_flow():
    """The ventilated flow has 0.2 or 5 times the wet load: the return is at the wet load."""
    for share, load, lines in ((0.2, 1.01, 0), (5.0, 0.99, 1)):
        flight = _Flight(_rule())
        side = flight.suction(1.0)
        _ventilate(flight, slip_deg=25.0, strut_0=side)
        assert len(flight.step(slip_deg=5.0, strut_0=side * load * BACK_LOAD, share=share)[1]) == lines
        assert flight.of("strut_0").load == pytest.approx(side * load * BACK_LOAD)


def test_the_shape_of_the_change_has_no_jump_in_its_speed():
    assert change_shape(np.array([0.0, 0.25, 0.5, 1.0])).tolist() == [0.0, 0.15625, 0.5, 1.0]
    small = 1e-4
    ends = change_shape(np.array([small, 1.0 - small]))
    assert ends[0] / small < 4e-4 and (1.0 - ends[1]) / small < 4e-4


def test_a_return_in_the_middle_of_the_change_makes_no_jump_of_the_input():
    """A start, a return after 8 steps and a start again after 4: the input of the engine goes on from
    its value. `s^2 (3 - 2 s)` changes by 1.5 times the travel of a step at most."""
    flight = _Flight(_rule())
    side, share = flight.suction(1.0), SPEED_MS * 0.004 / (3.5 * CHORD_M)
    strips = flight.rule._unit == flight.rule.names.index("strut_0")
    given, kinds = [0.0], []
    for count, slip_deg, load in ((8, 25.0, 4.0), (4, 5.0, 0.5), (4, 25.0, 4.0)):
        for _ in range(count):
            air, lines = flight.step(slip_deg=slip_deg, strut_0=side * load * BACK_LOAD, margin=-1.0)
            (value,) = set(air.air[strips].tolist())  # each strip of the strut has the same
            given.append(side * value)
            kinds += [line.kind for line in lines]
    assert kinds == [VENTILATION_STARTED_KIND, VENTILATION_ENDED_KIND, VENTILATION_STARTED_KIND]
    travel = share * np.array([*range(9), 7, 6, 5, 4, 5, 6, 7, 8])
    assert 0.5 < max(given) < 0.7
    assert given == pytest.approx(change_shape(travel).tolist(), abs=1e-6)
    assert np.abs(np.diff(given)).max() <= 1.5 * share


def test_half_the_time_step_does_not_change_the_load_of_the_change():
    """The march of `scripts/validate_ventilation.py` (0012, 25 deg, `Fn_h` 4) with 6 strips: 1 chord wet,
    then the change. Less than 5 % of the wet load at each step (a straight line: 5.4 %)."""
    from scripts.validate_ventilation import march

    (travel, load), (at, fine) = (march(("0012", share, 6), 1.0, 6.0) for share in (1.0, 0.5))
    change = np.abs(np.interp(travel, at, fine) - load) / np.interp(1.0, travel, load)
    print(f"the largest change: {change[travel > 1.0].max():.2%}")
    assert change[travel > 1.0].max() < 0.05


def test_a_strut_starts_only_where_its_air_can_stay():
    """`Fn_h > 1.1 F_r`: a load of `1.21 BACK_LOAD`."""
    flight = _Flight(_rule())
    side = flight.suction(1.0)
    assert not flight.step(slip_deg=30.0, strut_0=side * 1.20 * BACK_LOAD)[1]
    assert flight.of("strut_0").start_ratio > 1.0 and flight.of("strut_0").stay_ratio > 1.0
    assert len(flight.step(slip_deg=30.0, strut_0=side * 1.22 * BACK_LOAD)[1]) == 1


def test_a_strut_starts_at_a_smaller_angle_at_a_high_speed():
    """28 deg x `sigma_v` below 0.75: 21 deg is the limit up to 16.1 m/s."""
    flight = _Flight(_rule())
    sigma_v = (101325.0 - 1700.0) / (0.5 * 1025.0 * 20.0**2)
    limit = math.degrees(float(strut_start_angle(sigma_v)))
    assert limit == pytest.approx(28.0 * sigma_v) and limit < 15.0
    load = flight.suction(1.0) * 0.5
    assert not flight.step(slip_deg=limit - 0.1, speed_ms=20.0, strut_0=load)[1]
    assert flight.step(slip_deg=limit + 0.1, speed_ms=20.0, strut_0=load)[1]


@pytest.mark.parametrize("slip_deg, toward", [(0.0, 1.0), (0.0, -1.0), (0.0, 0.0), (30.0, -1.0),
                                              (30.0, 0.0), (-30.0, -1.0)])
def test_a_strut_with_no_load_toward_its_angle_does_not_start(slip_deg, toward):
    """Zero slip, or a load that is 0 or opposite to the angle: `C <= 0`, no division by 0."""
    flight = _Flight(_rule())
    side = flight.suction(slip_deg) if slip_deg else 1.0
    air, lines = flight.step(slip_deg=slip_deg, strut_0=toward * side * 0.8)
    unit = flight.of("strut_0")
    assert air is None and not lines and unit.stay_ratio == 0.0
    assert unit.start_ratio == pytest.approx(abs(slip_deg) / 21.0)


def test_a_load_that_turns_ends_the_air_of_a_strut():
    flight = _Flight(_rule())
    side = flight.suction(1.0)
    _ventilate(flight, 5, slip_deg=25.0, strut_0=side)
    lines = flight.step(slip_deg=25.0, strut_0=-0.1 * side)[1]
    assert _kinds(lines) == [(VENTILATION_ENDED_KIND, "strut_0")]
    assert flight.of("strut_0").stay_ratio == 0.0


@pytest.mark.parametrize("case", [
    {"speed_ms": 0.0, "nu": [0.0] * 6}, {"speed_ms": 1e-3, "nu": [1e-3, 1e-3, 0.0, 0.0, 0.0, 0.0]},
    {"speed_ms": SPEED_MS, "nu": [0.0] * 6}, {"height_m": 1.0, "slip_deg": 30.0},
    {"height_m": DEPTH_M, "slip_deg": 30.0}], ids=["rest", "slow", "stops", "out", "at 0 depth"])
@pytest.mark.parametrize("with_air", [False, True])
def test_a_boat_at_rest_or_out_of_the_water_has_finite_outputs_and_no_start(case, with_air):
    flight = _Flight(_rule())
    side = flight.suction(1.0)
    if with_air:
        _ventilate(flight, 30, slip_deg=30.0, alpha_deg=8.0, strut_0=side)
        assert flight.of("strut_0").air == side
    lines = [line for _ in range(3) for line in flight.step(strut_0=side, drag_n=1.0, **case)[1]]
    assert VENTILATION_STARTED_KIND not in {line.kind for line in lines}
    for unit in flight.rule.units(flight.state).values():
        assert np.all(np.isfinite([unit.air, unit.load, unit.start_ratio, unit.stay_ratio]))
    if "height_m" in case:
        assert flight.of("strut_0").air == 0.0 and flight.of("strut_0").start_ratio == 0.0


def test_an_angle_past_90_degrees_keeps_the_side_of_the_air():
    """The slip goes from 30 to 330 deg, so the boat goes backward and then to port. The angle to
    the chord LINE goes through 90 and 0 deg with no jump, and the air stays on its side."""
    flight = _Flight(_rule())
    side = flight.suction(1.0)
    _ventilate(flight, 30, slip_deg=30.0, strut_0=side)
    last = flight.of("strut_0").start_ratio
    for slip in np.radians(np.arange(30.0, 331.0, 1.0)):
        nu = [SPEED_MS * math.cos(slip), SPEED_MS * math.sin(slip), 0.0, 0.0, 0.0, 0.0]
        assert not flight.step(nu=nu, strut_0=side, margin=-1.0)[1]
        unit = flight.of("strut_0")
        assert unit.air == side
        assert abs(unit.start_ratio - last) < 1.01 / 21.0
        assert unit.start_ratio == pytest.approx(
            abs(math.degrees(math.asin(math.sin(slip)))) / 21.0, abs=1e-6)
        last = unit.start_ratio


def test_a_boat_that_goes_backward_with_no_slip_starts_no_foil():
    flight = _Flight(_rule(()))
    for way in (1.0, -1.0):
        nu = [-SPEED_MS, 0.0, way * 1e-3, 0.0, 0.0, 0.0]
        assert not flight.step(nu=nu, roll_deg=10.0, height_m=_height(flight.rule, 10.0, 0.5))[1]
        assert max(unit.start_ratio for unit in flight.rule.units(flight.state).values()) < 0.01


def _ventilate(flight: _Flight, steps: int = CHANGE_STEPS + 2, **load: Any) -> list[Any]:
    lines: list[Any] = []
    for _ in range(steps):
        lines += flight.step(**load)[1]
    return lines


def _height(rule: FlightAir, roll_deg: float, out: float) -> float:
    """The height at which the highest corner of the foil is `out` chords above the plane at the
    roll angle (above 0: the port tip is up)."""
    foil = rule._lay.lattice_of(0).nodes
    down = pose_of(0.0, math.radians(roll_deg), 0.0).down
    return float((foil @ down).min()) + out * CHORD_M


def test_a_tip_starts_from_0_3_chord_out_of_the_water_and_above_its_angle():
    high = TIP_START_DEG + 0.1
    for out, alpha, starts in ((0.25, 15.0, False), (0.29, high, False), (0.31, high, True),
                               (0.35, 15.0, True), (0.35, TIP_START_DEG - 0.1, False)):
        flight = _Flight(_rule(()))
        # The water meets the foil at `alpha` in the axes of the body.
        lines = flight.step(roll_deg=10.0, height_m=_height(flight.rule, 10.0, out),
                            alpha_deg=alpha)[1]
        assert _kinds(lines) == [(VENTILATION_STARTED_KIND, "foil port half")] * starts, (out, alpha)
        port = flight.of("foil port half")
        assert port.path == ("surface" if out > 0.3 else None)
        assert port.start_ratio == pytest.approx(alpha / TIP_START_DEG)
        assert port.stay_ratio == pytest.approx(alpha / TIP_BACK_DEG)
        assert flight.of("foil starboard half").path is None
        assert (port.air > 0.0) == starts


@pytest.mark.parametrize("struts", [(), (-0.25, 0.25)], ids=["no strut", "two struts"])
def test_the_height_and_the_depth_of_a_tapered_part_are_in_the_largest_chord_of_the_foil(struts):
    """A tip with 0.2 of the chord of the middle. The limits have the largest chord of the strips
    of the whole foil, also for an outer part that is cut at a strut (0.6 of the middle at the
    strut): no start at 0.28 of it out of the water, a start at 0.32. The air stays at 1.9 of it under
    the water and goes away at 2.1. The angle has the Froude number of the mean chord of the part."""
    wing = hs.Airfoil.naca4("0012")
    foil = hs.Foil("foil", tuple(hs.Section((0.0, y, DEPTH_M), chord, wing) for y, chord in (
        (-0.5, 0.2 * CHORD_M), (0.0, CHORD_M), (0.5, 0.2 * CHORD_M))))
    legs = [hs.Strut(f"strut_{k}", (hs.Section((0.0, y, -0.2), CHORD_M, wing),
                                    hs.Section((0.0, y, DEPTH_M), CHORD_M, wing)),
                     ends_on={"last": foil}) for k, y in enumerate(struts)]
    rule = _rule_of(hs.Craft("air", axes=hs.Axes.BODY, parts=[foil, *legs], body=hs.Body(
        10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5))))
    part = "foil port half"
    strips = rule._unit == rule.names.index(part)
    chord = rule._lay.strip_chord_m[strips]
    largest = float(rule._lay.strip_chord_m[rule._lay.strip_part == 0].max()) / CHORD_M
    mean = float(np.average(chord, weights=rule._area[strips]))
    assert largest > 0.9 and mean < 0.75 * CHORD_M
    assert (float(chord.max()) < 0.65 * CHORD_M) == bool(struts)
    for out, starts in ((0.28, False), (0.32, True)):
        flight = _Flight(rule)
        lines = flight.step(roll_deg=10.0, height_m=_height(rule, 10.0, out * largest),
                            alpha_deg=15.0)[1]
        assert _kinds(lines) == [(VENTILATION_STARTED_KIND, part)] * starts, out
        assert flight.of(part).start_ratio == pytest.approx(math.radians(15.0) / float(
            tip_start_angle(SPEED_MS / math.sqrt(9.80665 * mean))))
    for deep, ends in ((1.9, False), (2.1, True)):
        lines = flight.step(roll_deg=10.0, height_m=_height(rule, 10.0, -deep * largest),
                            alpha_deg=15.0)[1]
        assert _kinds(lines) == [(VENTILATION_ENDED_KIND, part)] * ends, deep


@pytest.mark.parametrize("roll_deg, starts", [(44.5, True), (45.5, False), (50.0, False)])
def test_a_steep_part_does_not_start_at_its_tip(roll_deg, starts):
    flight = _Flight(_rule(()))
    lines = flight.step(roll_deg=roll_deg, height_m=_height(flight.rule, roll_deg, 1.0),
                        alpha_deg=20.0)[1]
    assert _kinds(lines) == [(VENTILATION_STARTED_KIND, "foil port half")] * starts


def test_the_side_of_a_foil_is_the_sign_of_its_angle():
    flight = _Flight(_rule(()))
    flight.step(roll_deg=10.0, height_m=_height(flight.rule, 10.0, 0.5), alpha_deg=-10.0)
    assert flight.of("foil port half").air < 0.0


def test_the_air_of_a_tip_stays_to_2_chords_or_to_its_return_angle():
    def ventilated() -> _Flight:
        flight = _Flight(_rule(()))
        _ventilate(flight, roll_deg=10.0, height_m=_height(flight.rule, 10.0, 0.5), alpha_deg=10.0)
        assert flight.of("foil port half").air == 1.0
        return flight

    flight = ventilated()
    where: dict[str, Any] = {"roll_deg": 10.0, "height_m": _height(flight.rule, 10.0, -1.98)}
    assert not flight.step(alpha_deg=TIP_BACK_DEG + 0.01, **where)[1]
    assert flight.of("foil port half").path is None
    lines = flight.step(alpha_deg=TIP_BACK_DEG - 0.01, **where)[1]
    assert _kinds(lines) == [(VENTILATION_ENDED_KIND, "foil port half")]
    flight = ventilated()
    lines = flight.step(roll_deg=10.0, height_m=_height(flight.rule, 10.0, -2.02), alpha_deg=10.0)[1]
    assert _kinds(lines) == [(VENTILATION_ENDED_KIND, "foil port half")]
    flight = ventilated()
    lines = flight.step(height_m=1.0, alpha_deg=10.0)[1]
    assert _kinds(lines) == [(VENTILATION_ENDED_KIND, "foil port half")]
    assert flight.of("foil port half").air == 0.0


def test_air_on_the_other_side_waits_until_the_old_cavity_is_gone():
    """The angle of a ventilated tip changes its sign at one step, with the same size. The air returns,
    because the angle toward it is below 0, and only then air starts on the other side."""
    flight = _Flight(_rule(()))
    where: dict[str, Any] = {"roll_deg": 10.0, "height_m": _height(flight.rule, 10.0, 0.5)}
    _ventilate(flight, alpha_deg=10.0, **where)
    part = "foil port half"
    assert flight.of(part).air == 1.0 and flight.of(part).stay_ratio == pytest.approx(
        10.0 / TIP_BACK_DEG)
    lines = flight.step(alpha_deg=-10.0, **where)[1]
    assert _kinds(lines) == [(VENTILATION_ENDED_KIND, part)]
    # As the return, the ratio reads the angle toward the air. The start has no side.
    assert flight.of(part).stay_ratio == 0.0 and flight.of(part).start_ratio > 1.0
    while flight.of(part).air > 0.0:
        before = flight.of(part).air
        assert not flight.step(alpha_deg=-10.0, **where)[1]
        assert flight.of(part).air < before
    assert _kinds(flight.step(alpha_deg=-10.0, **where)[1]) == [(VENTILATION_STARTED_KIND, part)]
    assert flight.of(part).air < 0.0


def test_a_tip_under_the_water_starts_above_9_deg_when_air_can_reach_its_vortex():
    """Air reaches the vortex at a depth below `0.1 Fr_c C`: 0.303 chord at a load of 0.5."""
    port = "foil port half"
    for deep, alpha, load, starts, near in (
            (0.25, 10.0, 0.5, True, True), (0.25, 8.5, 0.5, False, True),
            (0.36, 10.0, 0.5, False, False), (0.25, 10.0, 0.0, False, False),
            (-0.2, 10.0, 0.5, True, True), (-0.2, 8.5, 0.5, False, True)):
        flight = _Flight(_rule(()))
        lines = flight.step(roll_deg=10.0, height_m=_height(flight.rule, 10.0, -deep),
                            alpha_deg=alpha, foil_port_half=load, foil_starboard_half=load)[1]
        # A start has no near line, but the state of the unit is near.
        kind = VENTILATION_STARTED_KIND if starts else VENTILATION_NEAR_KIND
        assert _kinds(lines) == [(kind, port)] * near, (deep, alpha, load)
        unit = flight.of(port)
        assert (unit.reach > 1.0) == near
        assert flight.state.near.tolist() == [near, False]
        assert flight.of("foil starboard half").reach < 1.0
        if deep > 0.0:
            assert unit.reach == pytest.approx(0.1 * FROUDE_C * load / deep)
        if near:
            assert unit.start_ratio == pytest.approx(alpha / 9.0)
        assert unit.path == ("surface" if starts else None)
        assert (unit.air > 0.0) == starts


def test_the_low_pressure_side_is_that_of_the_angle_at_a_near_tip():
    """A load away from the side of the angle gives no vortex, also with the tip out of the water."""
    for deep in (0.25, -0.2):
        for alpha, load, near in ((-10.0, -0.5, True), (-10.0, 0.5, False), (10.0, -0.5, False)):
            flight = _Flight(_rule(()))
            lines = flight.step(roll_deg=10.0, height_m=_height(flight.rule, 10.0, -deep),
                                alpha_deg=alpha, foil_port_half=load)[1]
            unit = flight.of("foil port half")
            assert (unit.reach > 1.0) == near == bool(lines) == (unit.air < 0.0)
            assert near or unit.reach == 0.0


def test_a_tip_far_out_of_the_water_has_only_the_present_limit():
    """At 2 m/s (`Fr_c` 2.02) the present limit is 27 deg. A tip 0.2 chord out of the water starts at
    10 deg; one 0.35 chord out does not, but it is near."""
    speed = 2.0
    limit = math.degrees(tip_start_angle(speed / math.sqrt(9.80665 * CHORD_M)))
    assert limit > 20.0
    for out, kind, least in ((0.2, VENTILATION_STARTED_KIND, 9.0),
                             (0.35, VENTILATION_NEAR_KIND, limit)):
        flight = _Flight(_rule(()))
        lines = flight.step(roll_deg=10.0, height_m=_height(flight.rule, 10.0, out), alpha_deg=10.0,
                            speed_ms=speed, foil_port_half=0.5)[1]
        assert _kinds(lines) == [(kind, "foil port half")]
        assert flight.of("foil port half").start_ratio == pytest.approx(10.0 / least)


@pytest.mark.parametrize("tips_up", [False, True])
def test_the_number_of_step_1_has_the_depth_of_the_free_tip(tips_up):
    """A foil with its root 0.1 m above its two tips, and the same foil turned over. The highest point
    is 0.1 chord under the water: only the free tips count."""
    wing = hs.Airfoil.naca4("0012")
    root_m, tip_m = (DEPTH_M, DEPTH_M - 0.1) if tips_up else (DEPTH_M - 0.1, DEPTH_M)
    foil = hs.Foil("foil", tuple(hs.Section((0.0, y, z), CHORD_M, wing) for y, z in (
        (-0.5, tip_m), (0.0, root_m), (0.5, tip_m))))
    flight = _Flight(_rule_of(hs.Craft("air", axes=hs.Axes.BODY, parts=[foil], body=hs.Body(
        10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))))
    halves = ("foil port half", "foil starboard half")
    lines = flight.step(height_m=_height(flight.rule, 0.0, -0.1), alpha_deg=10.0,
                        foil_port_half=0.5, foil_starboard_half=0.5)[1]
    assert _kinds(lines) == [(VENTILATION_STARTED_KIND, half) for half in halves] * tips_up
    for half in halves:
        assert (flight.of(half).reach > 1.0) == tips_up


def test_a_foil_of_one_unit_reads_its_free_ends_only():
    """An L-foil has one free end, and a foil with one strip has two: then the higher one counts."""
    rule, _ = _mast_rule((0.0, 0.5), 0.0, joined=False)
    for roll, near in ((-10.0, True), (10.0, False)):  # the free end up, then the end at the mast
        flight = _Flight(rule)
        lines = flight.step(roll_deg=roll, height_m=_height(rule, roll, -0.1), alpha_deg=8.5,
                            foil=0.5)[1]
        assert _kinds(lines) == [(VENTILATION_NEAR_KIND, "foil")] * near
    wing = hs.Airfoil.naca4("0012")
    craft = hs.Craft("air", axes=hs.Axes.BODY, parts=[hs.Foil("foil", tuple(
        hs.Section((0.0, y, DEPTH_M), CHORD_M, wing) for y in (0.0, 0.1)))],
        body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))
    rule = _rule_of(craft, _solve(ventilation="on", parts={
        "foil": hs.PartMesh(2, least_strips=1, max_ring_aspect=20.0)}))
    assert rule.names == ("foil",)
    for roll in (-30.0, 30.0):
        flight = _Flight(rule)
        flight.step(roll_deg=roll, height_m=_height(rule, roll, -0.1), alpha_deg=8.5, foil=0.5)
        assert flight.of("foil").reach == pytest.approx(0.1 * FROUDE_C * 0.5 / 0.1)


def test_a_strut_and_a_middle_part_have_no_near_tip():
    flight = _Flight(_rule((-0.25, 0.25)))
    names = [name.replace(" ", "_") for name in flight.rule.names]
    lines = flight.step(height_m=_height(flight.rule, 0.0, -0.1), alpha_deg=8.5,
                        **dict.fromkeys(names, 0.5))[1]
    halves = ["foil port half", "foil starboard half"]
    assert _kinds(lines) == [(VENTILATION_NEAR_KIND, half) for half in halves]
    assert all((flight.of(name).reach > 0.0) == (name in halves) for name in flight.rule.names)


def test_the_warning_comes_one_time_for_each_approach():
    flight = _Flight(_rule(()))
    counts = []
    for deep in (0.36, 0.25, 0.25, 0.36, 0.25):
        air, lines = flight.step(roll_deg=10.0, height_m=_height(flight.rule, 10.0, -deep),
                                 alpha_deg=8.5, foil_port_half=0.5)
        assert air is None and {line.kind for line in lines} <= {VENTILATION_NEAR_KIND}
        assert all(line.number == flight.of("foil port half").reach for line in lines)
        counts.append(len(lines))
    assert counts == [0, 1, 0, 0, 1]


def test_a_steep_near_tip_does_not_start():
    flight = _Flight(_rule(()))
    air, lines = flight.step(roll_deg=50.0, height_m=_height(flight.rule, 50.0, -0.1),
                             alpha_deg=20.0, foil_port_half=0.5)
    assert air is None and _kinds(lines) == [(VENTILATION_NEAR_KIND, "foil port half")]


def test_a_near_start_returns_by_the_present_rule():
    part = "foil port half"

    def step(flight: _Flight, deep: float, alpha: float) -> list[tuple[Any, str]]:
        return _kinds(flight.step(roll_deg=10.0, height_m=_height(flight.rule, 10.0, -deep),
                                  alpha_deg=alpha, foil_port_half=0.5)[1])

    for returns in (((0.25, TIP_BACK_DEG + 0.01, False), (0.25, TIP_BACK_DEG - 0.01, True)),
                    ((1.9, 10.0, False), (2.1, 10.0, True))):
        flight = _Flight(_rule(()))
        assert step(flight, 0.25, 10.0) == [(VENTILATION_STARTED_KIND, part)]
        for deep, alpha, ends in returns:
            assert step(flight, deep, alpha) == [(VENTILATION_ENDED_KIND, part)] * ends


def test_a_unit_with_air_that_becomes_near_gives_no_near_line():
    """The air came with no lift, so with no vortex. Then the load comes at the same place."""
    flight = _Flight(_rule(()))
    where: dict[str, Any] = {"roll_deg": 10.0, "alpha_deg": 10.0,
                             "height_m": _height(flight.rule, 10.0, 0.5)}
    assert len(_ventilate(flight, **where)) == 1 and not flight.state.near.any()
    assert not flight.step(foil_port_half=0.5, **where)[1]
    assert flight.state.near.tolist() == [True, False]


def test_the_depth_of_step_1_is_in_the_mean_chord_of_the_half():
    """A foil whose tips have 0.2 of the chord of the middle. The limit `0.1 Fr_c C` has the mean chord of
    the half: air at 0.97 of this depth, no air at 1.03 of it. In the largest chord the two have air."""
    wing = hs.Airfoil.naca4("0012")
    foil = hs.Foil("foil", tuple(hs.Section((0.0, y, DEPTH_M), chord, wing) for y, chord in (
        (-0.5, 0.2 * CHORD_M), (0.0, CHORD_M), (0.5, 0.2 * CHORD_M))))
    rule = _rule_of(hs.Craft("air", axes=hs.Axes.BODY, parts=[foil], body=hs.Body(
        10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5))))
    part = "foil port half"
    strips = rule._unit == rule.names.index(part)
    mean = float(np.average(rule._lay.strip_chord_m[strips], weights=rule._area[strips]))
    limit_m = 0.1 * SPEED_MS / math.sqrt(9.80665 * mean) * 0.5 * mean
    for share, starts in ((0.97, True), (1.03, False)):
        flight = _Flight(rule)
        lines = flight.step(roll_deg=10.0, height_m=_height(rule, 10.0, -share * limit_m / CHORD_M),
                            alpha_deg=10.0, foil_port_half=0.5)[1]
        assert _kinds(lines) == [(VENTILATION_STARTED_KIND, part)] * starts, share
        assert flight.of(part).reach == pytest.approx(1.0 / share)


def test_a_half_that_becomes_near_while_the_other_has_air_gives_one_near_line():
    port, starboard = "foil port half", "foil starboard half"
    flight = _Flight(_rule(()))
    _ventilate(flight, roll_deg=10.0, height_m=_height(flight.rule, 10.0, 0.5), alpha_deg=10.0)
    lines = _ventilate(flight, 3, roll_deg=-10.0, height_m=_height(flight.rule, -10.0, -0.25),
                       alpha_deg=8.5, foil_starboard_half=0.5)
    assert _kinds(lines) == [(VENTILATION_NEAR_KIND, starboard)]
    assert flight.of(port).air == 1.0 and flight.of(starboard).air == 0.0


def test_air_below_2_chords_stays_while_air_can_reach_the_tip_vortex():
    """A load of 4 by hand: `0.1 Fr_c C` is 2.4 chords. At 2.1 chords the depth alone ends the air."""
    part = "foil port half"
    for load, ends in ((4.0, False), (3.0, True)):
        flight = _Flight(_rule(()))
        _ventilate(flight, roll_deg=10.0, height_m=_height(flight.rule, 10.0, 0.5), alpha_deg=10.0)
        lines = flight.step(roll_deg=10.0, height_m=_height(flight.rule, 10.0, -2.1), alpha_deg=10.0,
                            foil_port_half=load)[1]
        assert _kinds(lines) == [(VENTILATION_ENDED_KIND, part)] * ends, load
        assert (flight.of(part).reach > 1.0) == (not ends)


def test_a_half_with_its_root_far_out_of_the_water_has_only_the_present_limit():
    """The root is 0.35 chord out of the water and the tips are 0.15 chord under it, at 2 m/s. The highest
    point of the half selects the limit, so it is not 9 deg."""
    wing, speed = hs.Airfoil.naca4("0012"), 2.0
    foil = hs.Foil("foil", tuple(hs.Section((0.0, y, z), CHORD_M, wing) for y, z in (
        (-0.5, DEPTH_M), (0.0, DEPTH_M - 0.5 * CHORD_M), (0.5, DEPTH_M))))
    flight = _Flight(_rule_of(hs.Craft("air", axes=hs.Axes.BODY, parts=[foil], body=hs.Body(
        10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))))
    limit = math.degrees(tip_start_angle(speed / math.sqrt(9.80665 * CHORD_M)))
    lines = flight.step(height_m=_height(flight.rule, 0.0, 0.35), alpha_deg=10.0, speed_ms=speed,
                        foil_port_half=1.0, foil_starboard_half=1.0)[1]
    halves = ("foil port half", "foil starboard half")
    assert _kinds(lines) == [(VENTILATION_NEAR_KIND, half) for half in halves]
    # The angle is in the section plane of a half, which goes down 0.1 m for each metre of span.
    angle = math.degrees(math.atan(math.tan(math.radians(10.0)) * math.cos(math.atan(0.1))))
    for half in halves:
        assert flight.of(half).start_ratio == pytest.approx(angle / limit)


PORT, STARBOARD = "foil port half", "foil starboard half"


def _tip_at(rule: FlightAir, deep: float) -> dict[str, Any]:
    """The port tip `deep` chords under the surface, and a load of 0.3 on the port half."""
    return {"roll_deg": 10.0, "height_m": _height(rule, 10.0, -deep), "foil_port_half": 0.3}


def test_the_user_starts_air_on_one_unit_only():
    flight = _Flight(_rule(()))
    where = _tip_at(flight.rule, 0.25)
    assert not flight.step(alpha_deg=5.0, **where)[1]  # no start of its own
    air, lines = flight.step(alpha_deg=5.0, start=hs.StartAir(PORT), **where)
    assert air is not None and _kinds(lines) == [(VENTILATION_STARTED_KIND, PORT)]
    assert lines[0].text == f"{PORT}: air goes to its upper side: started by the user"
    # The number is that of a start of the rule: below 1, the rule would not start the air.
    assert lines[0].number == flight.of(PORT).start_ratio < 1.0
    assert flight.of(PORT).air > 0.0 and flight.of(PORT).by_user
    assert not _ventilate(flight, alpha_deg=5.0, **where)
    assert flight.of(PORT).air == 1.0 and flight.of(PORT).by_user
    assert flight.of(STARBOARD).air == 0.0 and not flight.of(STARBOARD).by_user


def test_air_of_the_rule_is_not_air_of_the_user():
    flight = _Flight(_rule(()))
    flight.step(roll_deg=10.0, height_m=_height(flight.rule, 10.0, 0.5), alpha_deg=10.0)
    assert flight.of(PORT).air > 0.0 and not flight.of(PORT).by_user


@pytest.mark.parametrize("deep, alpha, cause", [
    (3.0, 5.0, "it has no air path"), (0.25, TIP_BACK_DEG - 0.2, "is below the limit"),
    (-20.0, 5.0, "it is out of the water")], ids=["deep", "small angle", "out of the water"])
def test_air_of_the_user_that_cannot_stay_ends_in_the_same_step(deep, alpha, cause):
    flight = _Flight(_rule(()))
    air, lines = flight.step(alpha_deg=alpha, start=hs.StartAir(PORT), **_tip_at(flight.rule, deep))
    assert _kinds(lines) == [(VENTILATION_STARTED_KIND, PORT), (VENTILATION_ENDED_KIND, PORT)]
    assert cause in lines[1].text
    assert air is None and flight.of(PORT).air == 0.0 and not flight.of(PORT).by_user
    assert not flight.state.on.any() and not flight.state.origin.any()


def test_the_user_selects_the_side():
    where = _tip_at(_rule(()), 0.25)
    flight = _Flight(_rule(()))
    lines = flight.step(alpha_deg=5.0, start=hs.StartAir(PORT, "lower"), **where)[1]
    assert _kinds(lines) == [(VENTILATION_STARTED_KIND, PORT), (VENTILATION_ENDED_KIND, PORT)]
    assert "lower side" in lines[0].text
    flights = []
    for side in ("upper", None):
        flight = _Flight(_rule(()))
        lines = flight.step(alpha_deg=5.0, start=hs.StartAir(PORT, side), **where)[1]
        flights.append((flight.of(PORT), [line.text for line in lines]))
    assert flights[0] == flights[1] and flights[0][0].air > 0.0
    # None is the low-pressure side: the lower one at an angle below 0.
    flight = _Flight(_rule(()))
    lines = flight.step(alpha_deg=-5.0, start=hs.StartAir(PORT), **where)[1]
    assert len(lines) == 1 and "lower side" in lines[0].text and flight.of(PORT).air < 0.0


def test_the_user_starts_air_on_a_strut():
    """The strut has 10 deg (its start: 21) and a load that keeps the air; the foil has 5 deg."""
    flight = _Flight(_rule())
    side = flight.suction(10.0)
    fly: dict[str, Any] = {"slip_deg": 10.0, "alpha_deg": 5.0, "strut_0": side * 4.0 * BACK_LOAD}
    lines = flight.step(start=hs.StartAir("strut_0"), **fly)[1]
    assert _kinds(lines) == [(VENTILATION_STARTED_KIND, "strut_0")]
    assert flight.of("strut_0").air * side > 0.0 and flight.of("strut_0").by_user
    for half in (PORT, STARBOARD):
        assert flight.of(half).air == 0.0 and flight.of(half).path is None


def test_the_user_starts_air_on_a_choked_foil_part():
    """The mark of the choked cavity stays: the part gets no air from the strut. A start of the strut
    by the user takes the mark away, as each start of a strut does."""
    flight = _Flight(_rule())
    side = flight.suction(25.0)
    near, _ = _near(flight, 25.0)
    u = flight.rule.names.index(near)
    fly: dict[str, Any] = {"slip_deg": 25.0, "alpha_deg": 5.0, "strut_0": side}
    _ventilate(flight, drag_n=1e4, **fly)
    assert flight.state.blocked[u] and flight.of(near).air == 0.0
    up = {**fly, "height_m": DEPTH_M - CHORD_M}  # the foil is 1 chord deep
    lines = flight.step(drag_n=1e4, start=hs.StartAir(near), **up)[1]
    assert _kinds(lines) == [(VENTILATION_STARTED_KIND, near)]
    assert flight.of(near).air != 0.0 and flight.state.blocked[u] and flight.state.origin[u] == 1
    blocked = _Flight(_rule())
    blocked.state = replace(blocked.state, blocked=flight.state.blocked)
    blocked.step(slip_deg=10.0, strut_0=side * 4.0 * BACK_LOAD, start=hs.StartAir("strut_0"))
    assert not blocked.state.blocked.any()


def test_by_user_stays_until_the_air_is_gone():
    flight = _Flight(_rule(()))
    where = _tip_at(flight.rule, 0.25)
    flight.step(alpha_deg=5.0, start=hs.StartAir(PORT), **where)
    _ventilate(flight, 5, alpha_deg=5.0, **where)
    assert _kinds(flight.step(**where)[1]) == [(VENTILATION_ENDED_KIND, PORT)]
    while flight.of(PORT).air > 0.0:
        assert flight.of(PORT).by_user
        flight.step(**where)
    assert not flight.of(PORT).by_user and not flight.state.user.any()


def test_a_start_of_the_rule_takes_the_mark_of_the_user_away():
    """The air of the user is on its way back, above 0, when the rule starts the half again."""
    flight = _Flight(_rule(()))
    where = {**_tip_at(flight.rule, 0.25), "foil_port_half": 0.5}
    flight.step(alpha_deg=5.0, start=hs.StartAir(PORT), **where)
    _ventilate(flight, 5, alpha_deg=5.0, **where)
    assert _kinds(flight.step(**where)[1]) == [(VENTILATION_ENDED_KIND, PORT)]
    assert flight.of(PORT).air > 0.0 and flight.of(PORT).by_user
    assert _kinds(flight.step(alpha_deg=10.0, **where)[1]) == [(VENTILATION_STARTED_KIND, PORT)]
    assert flight.of(PORT).air > 0.0 and not flight.of(PORT).by_user


def test_air_of_a_foil_half_does_not_go_to_its_wet_strut():
    """The strut has 10 deg and a load that would keep air, but no path from the foil exists."""
    flight = _Flight(_rule())
    side = flight.suction(10.0)
    near, _ = _near(flight, 10.0)
    fly: dict[str, Any] = {"slip_deg": 10.0, "alpha_deg": 5.0, "strut_0": side * 4.0 * BACK_LOAD,
                           "height_m": DEPTH_M - CHORD_M}  # the foil is 1 chord deep
    for k in range(CHANGE_STEPS + 2):
        lines = flight.step(start=hs.StartAir(near) if k == 0 else None, **fly)[1]
        assert _kinds(lines) == ([(VENTILATION_STARTED_KIND, near)] if k == 0 else [])
        assert flight.of("strut_0").air == 0.0 and flight.of(near).air != 0.0
    assert abs(flight.of(near).air) == 1.0


def test_the_line_of_the_user_has_the_note_of_a_thick_section():
    wing = hs.Airfoil.naca4("0025")
    foil = hs.Foil("foil", tuple(hs.Section((0.0, y, DEPTH_M), CHORD_M, wing)
                                 for y in (-0.5, 0.5)))
    craft = hs.Craft("air", axes=hs.Axes.BODY, parts=[foil],
                     body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))
    rule = _rule_of(craft)
    of_user = _Flight(rule).step(alpha_deg=5.0, start=hs.StartAir(PORT), **_tip_at(rule, 0.25))[1]
    of_rule = _Flight(rule).step(alpha_deg=10.0, roll_deg=10.0,
                                 height_m=_height(rule, 10.0, 0.5))[1]
    note = "; its section is 25 % thick and the tests of the load law have "
    assert note in of_rule[0].text
    assert of_user[0].text == (f"{PORT}: air goes to its upper side: started by the user"
                               + of_rule[0].text[of_rule[0].text.index(note):])


def test_the_sides_of_a_unit_have_words():
    """The order of the sections of a part gives its upper side."""
    wing = hs.Airfoil.naca4("0012")

    def sides(*ends: tuple[float, float, float], strut: bool) -> tuple[tuple[str, str], ...]:
        sections = tuple(hs.Section(end, CHORD_M, wing) for end in ends)
        part = hs.Strut("part", sections) if strut else hs.Foil("part", sections)
        rule = _rule_of(hs.Craft("air", axes=hs.Axes.BODY, parts=[part], body=hs.Body(
            10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5))))
        assert len(rule.sides) == len(rule.names)
        # The upper side by the motion: the water goes toward it at an angle above 0.
        for (upper, _), name in zip(rule.sides, rule.names, strict=True):
            toward = rule._angles(np.array([SPEED_MS, 0.5, 0.5, 0.0, 0.0, 0.0]), {},
                                  pose_of(0.0, 0.0, 0.0), None, rule._area,
                                  np.bincount(rule._unit, rule._area))[rule.names.index(name)]
            # The boat goes to starboard and down: the water goes to port and up.
            assert (toward > 0.0) == (upper in ("port", "up"))
        return rule.sides

    top, foot = (0.0, 0.0, -0.2), (0.0, 0.0, DEPTH_M)
    down, up = sides(top, foot, strut=True), sides(foot, top, strut=True)
    assert {down[0], up[0]} == {("port", "starboard"), ("starboard", "port")}
    port, starboard = (0.0, -0.5, DEPTH_M), (0.0, 0.5, DEPTH_M)
    assert sides(port, starboard, strut=False) == (("up", "down"),) * 2
    assert sides(starboard, port, strut=False) == (("down", "up"),) * 2


def test_a_start_with_a_wrong_unit_or_side_is_refused():
    side: Any
    for side in ("port", "Upper", 1, True):
        with pytest.raises(hs.InvalidDefinition, match='"upper".*"lower"'):
            hs.StartAir(PORT, side)
    wrong: Any = 3
    with pytest.raises(hs.InvalidDefinition, match="unit is int, give str"):
        hs.StartAir(wrong)


def _near(flight: _Flight, slip_deg: float) -> tuple[str, str]:
    """The half on the side of the strut with the air, and the other one."""
    port, starboard = "foil port half", "foil starboard half"
    return (port, starboard) if slip_deg > 0.0 else (starboard, port)


@pytest.mark.parametrize("slip_deg", [25.0, -25.0])
def test_the_half_on_the_side_of_the_air_gets_the_air_of_the_strut(slip_deg):
    flight = _Flight(_rule())
    side = flight.suction(slip_deg)
    near, other = _near(flight, slip_deg)
    fly: dict[str, Any] = {"slip_deg": slip_deg, "strut_0": side}
    lines = _ventilate(flight, alpha_deg=TIP_BACK_DEG - 0.1, **fly)
    assert _kinds(lines) == [(VENTILATION_STARTED_KIND, "strut_0")]
    lines = _ventilate(flight, alpha_deg=1.12 * TIP_BACK_DEG, **fly)
    assert _kinds(lines) == [(VENTILATION_STARTED_KIND, near)]
    assert lines[0].number == pytest.approx(1.12 / START_MARGIN)
    assert flight.of(near).path == "strut" and flight.of(near).air == 1.0
    assert flight.of(other).path is None and flight.of(other).air == 0.0
    # The strut returns; the foil has no path of its own.
    lines = flight.step(alpha_deg=10.0, slip_deg=slip_deg, strut_0=0.0)[1]
    assert _kinds(lines) == [(VENTILATION_ENDED_KIND, "strut_0"), (VENTILATION_ENDED_KIND, near)]


def test_a_foil_part_at_a_strut_has_a_loop():
    """An angle that moves between 1.02 and 1.08 times the return angle gives no start, and after a
    start no return: the start is at `START_MARGIN` times the return angle."""
    flight = _Flight(_rule())
    fly: dict[str, Any] = {"slip_deg": 25.0, "strut_0": flight.suction(25.0)}
    near = _near(flight, 25.0)[0]

    def moves() -> list[Any]:
        return [line for k in range(40) for line in flight.step(
            alpha_deg=(1.02, 1.08)[k % 2] * TIP_BACK_DEG, **fly)[1]]

    assert _kinds(moves()) == [(VENTILATION_STARTED_KIND, "strut_0")]
    assert flight.of("strut_0").air != 0.0 and flight.of(near).path == "strut"
    assert _kinds(flight.step(alpha_deg=1.12 * TIP_BACK_DEG, **fly)[1]) == [
        (VENTILATION_STARTED_KIND, near)]
    assert not moves()
    assert flight.of(near).air == 1.0


def test_the_angle_ends_the_air_of_a_foil_part_at_a_strut():
    flight = _Flight(_rule())
    fly: dict[str, Any] = {"slip_deg": 25.0, "strut_0": flight.suction(25.0)}
    _ventilate(flight, 40, alpha_deg=5.0, **fly)
    assert not flight.step(alpha_deg=TIP_BACK_DEG + 0.1, **fly)[1]
    near = _near(flight, 25.0)[0]
    assert _kinds(flight.step(alpha_deg=TIP_BACK_DEG - 0.1, **fly)[1]) == [
        (VENTILATION_ENDED_KIND, near)]


def test_a_foil_keeps_its_air_from_the_tip_when_its_strut_becomes_wet():
    """The air came from the strut and the tip is 0.5 chord out: the foil keeps its air when the strut
    returns, and then has the rule of a tip (it keeps the air to a depth of 2 chords)."""
    flight = _Flight(_rule())
    side = flight.suction(25.0)
    alpha = 0.5 * (TIP_BACK_DEG + TIP_START_DEG)  # below the start of the tip
    fly: dict[str, Any] = {"slip_deg": 25.0, "alpha_deg": alpha, "roll_deg": 10.0}
    fly["height_m"] = _height(flight.rule, 10.0, 0.5)
    lines = _ventilate(flight, 40, strut_0=side, **fly)
    assert _kinds(lines) == [(VENTILATION_STARTED_KIND, "strut_0"),
                             (VENTILATION_STARTED_KIND, "foil port half")]
    lines = _ventilate(flight, 40, strut_0=0.0, **fly)
    assert _kinds(lines) == [(VENTILATION_ENDED_KIND, "strut_0")]
    assert flight.of("foil port half").air == 1.0 and flight.of("strut_0").air == 0.0
    fly["height_m"] = _height(flight.rule, 10.0, 0.1)
    assert not flight.step(strut_0=0.0, **fly)[1]


def test_a_strut_whose_lower_end_is_wet_gives_no_air():
    flight = _Flight(_rule())
    side = flight.suction(25.0)
    _ventilate(flight, 40, slip_deg=25.0, alpha_deg=10.0, strut_0=side, margin=-0.1)
    assert flight.of("strut_0").air == side
    assert not any(flight.of(name).air for name in _near(flight, 25.0))


def test_a_choked_foil_stays_wet_until_the_strut_starts_again():
    flight = _Flight(_rule())
    fly: dict[str, Any] = {"slip_deg": 25.0, "alpha_deg": 10.0, "strut_0": flight.suction(25.0)}
    assert len(_ventilate(flight, 60, **fly)) == 2
    # A drag that is large enough closes the foil cavity.
    lines = flight.step(drag_n=2000.0, **fly)[1]
    assert [line.kind for line in lines] == [VENTILATION_ENDED_KIND] and "choked" in lines[0].text
    assert not _ventilate(flight, 60, **fly)
    _ventilate(flight, 60)  # the strut returns, and then all starts again
    assert len(_ventilate(flight, 60, **fly)) == 2


def _oracle_deg(rule: FlightAir, nu: Any, angles: Any, unit: str, sea: Any = None,
                pose: Any = None) -> float:
    """The angle of a strut to its chord line, the mean over its wet area, from the functions of the
    engine: `cut` and `wet_geometry` at the pose (the height 0 with none) and `onset_of_body`."""
    lay = rule._lay
    rest = lay.geometry(angles)
    made = cut(lay, rest, pose_of(0.0, 0.0, 0.0) if pose is None else pose)
    moved = wet_geometry(lay, rest, made)
    strips = np.flatnonzero(rule._unit == rule.names.index(unit))
    lead = np.array([moved.corners[(lay.ring_strip == s) & (lay.ring_chord_index == 0)][0, :2]
                     .mean(axis=0) for s in strips])
    chord = moved.te_nodes[strips].mean(axis=1) - lead
    chord /= np.linalg.norm(chord, axis=1, keepdims=True)
    normal = moved.normals[lay.te_ring[strips]]
    normal = normal - np.sum(normal * chord, axis=1, keepdims=True) * chord
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    water = onset_of_body(np.asarray(nu), moved.strip_point[strips])
    if sea is not None:
        water = water + water_velocity(sea, moved.strip_point[strips])
    angle = np.arctan2(np.sum(water * normal, axis=1), np.sum(water * chord, axis=1))
    return math.degrees(float(np.average(angle, weights=(made.strip_wet * rule._area)[strips])))


def _boat_rule() -> FlightAir:
    return _rule_of(hs.reference_boat(), boat_solve(ventilation="on"))


def _start_deg(flight: _Flight, unit: str) -> float:
    """The size of the angle of a unit, from its `start_ratio` (at `SPEED_MS`)."""
    rule = flight.rule
    u = rule.names.index(unit)
    limit = 21.0 if rule._strut[u] else math.degrees(tip_start_angle(
        SPEED_MS / math.sqrt(9.80665 * rule._chord[u])))
    return flight.of(unit).start_ratio * limit


def test_the_angle_of_a_rudder_adds_to_the_slip():
    """The strut of the reference boat on its yaw joint, with a yaw rate too: the angle is that of the
    functions of the engine."""
    flight = _Flight(_boat_rule())
    yaw = hs.reference_boat().thing("yaw", hs.Joint).angle
    found = []
    for turn_deg in (0.0, 10.0, -10.0):
        nu = [6.0, 0.5, 0.1, 0.0, 0.0, 0.2]
        angles = {yaw: math.radians(turn_deg)}
        flight.step(nu=nu, angles=angles)
        found.append(_start_deg(flight, "rudder"))
        for name in ("rudder", "front_strut"):
            assert _start_deg(flight, name) == pytest.approx(
                abs(_oracle_deg(flight.rule, nu, angles, name)), abs=1e-3)
    change = [abs(value - found[0]) for value in found[1:]]
    assert max(change) == pytest.approx(10.0, abs=0.3)


def test_the_angle_is_the_mean_over_the_wet_area():
    """A roll rate gives a side velocity that goes with the depth. By hand: the strut goes from 0.3 m
    below the origin to 0.2 m above it, and only the part from 0.3 m to 0.1 m is in the water, so
    the mean is that of the depth 0.2 m (that of the whole strut: 0.05 m)."""
    flight = _Flight(_rule())
    flight.step(nu=[6.0, 0.0, 0.0, 2.0, 0.0, 0.0], height_m=0.1)
    assert _start_deg(flight, "strut_0") == pytest.approx(
        math.degrees(math.atan2(2.0 * 0.2, 6.0)), abs=0.02)


def _raked_craft() -> hs.Craft:
    """A foil with a strut that is raked aft and tapered: the plane cuts it at an angle to its lines."""
    wing = hs.Airfoil.naca4("0012")
    foil = hs.Foil("foil", tuple(hs.Section((0.0, y, DEPTH_M), CHORD_M, wing) for y in (-0.2, 0.2)))
    leg = hs.Strut("strut_0", (hs.Section((0.15, 0.0, -0.2), 1.6 * CHORD_M, wing),
                               hs.Section((0.05, 0.0, 0.1), 1.2 * CHORD_M, wing),
                               hs.Section((0.0, 0.0, DEPTH_M), CHORD_M, wing)), ends_on={"last": foil})
    return hs.Craft("air", axes=hs.Axes.BODY, parts=[foil, leg],
                    body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))


@pytest.mark.parametrize("roll_deg", [0.0, 20.0, -20.0])
@pytest.mark.parametrize("wet", [0.4, 0.7])
@pytest.mark.parametrize("with_sea", [False, True], ids=["calm", "sea"])
def test_the_angle_of_a_strut_through_the_surface_is_that_of_the_strips_of_the_cut(
        roll_deg, wet, with_sea):
    """A roll rate of 1 rad/s and a yaw rate, a strut with about 0.4 and about 0.7 of its length in the
    water. The expected angle has the strip points and the wet areas of `cut` and `wet_geometry`."""
    sea = hs.Sea.jonswap(significant_height_m=0.25, peak_period_s=2.0, from_deg=90.0, seed=1)
    nu = [SPEED_MS, 0.3, 0.0, 1.0, 0.0, 0.2]
    yaw = hs.reference_boat().thing("yaw", hs.Joint).angle
    worst, moved, off = 0.0, 0.0, 0.0
    for rule, names, angles in ((_rule_of(_raked_craft()), ("strut_0",), {}),
                                (_boat_rule(), ("front_strut", "rudder"), {yaw: 0.1})):
        lay = rule._lay
        for name in names:
            nodes = lay.geometry(angles).te_nodes[lay.strip_part == lay.part_names.index(name)]
            down = pose_of(0.0, math.radians(roll_deg), math.radians(3.0)).down
            low, top = float((nodes @ down).max()), float((nodes @ down).min())
            height = low - wet * (low - top)
            pose = pose_of(height, math.radians(roll_deg), math.radians(3.0))
            part = cut(lay, lay.geometry(angles), pose).strip_wet[
                lay.strip_part == lay.part_names.index(name)]
            assert part.mean() == pytest.approx(wet, abs=0.08) and part.min() > 0.0
            # The strip points are those of the engine.
            rotation, position = rule._frames.at(angles)
            found = rule._legs.points(pose.down @ rotation, pose.z0_m + position @ pose.down)
            assert found is not None
            strips, at = rule._legs.strips[found[0]], found[1][found[0]]
            group = rule._strip_group[strips]
            rest = lay.geometry(angles)
            made = cut(lay, rest, pose)
            assert set(lay.strip_part[strips]) == {span.part for span in made.spans}
            off = max(off, float(np.abs(
                np.einsum("sij,sj->si", rotation[group], at) + position[group]
                - wet_geometry(lay, rest, made).strip_point[strips]).max()))
            flight = _Flight(rule)
            for now in np.arange(0.0, 4.0, 0.5) if with_sea else (0.0,):
                step = SeaStep(sea, SeaFrame(np.zeros(3), np.eye(3), float(now)), pose)
                water = step if with_sea else None
                flight.step(nu=nu, angles=angles, height_m=height, roll_deg=roll_deg, pitch_deg=3.0,
                            sea=water)
                expected = _oracle_deg(rule, nu, angles, name, water, pose)
                worst = max(worst, abs(_start_deg(flight, name) - abs(expected)))
                moved = max(moved, abs(expected))
    print(f"the largest error of the angle: {worst:.4f} deg, the largest angle {moved:.2f} deg")
    assert worst < 0.05 and moved > 2.0 and off < 1e-12


@pytest.mark.parametrize("roll_deg", [0.0, 20.0])
@pytest.mark.parametrize("state", ["dry", "under the water"])
def test_a_strut_that_the_plane_does_not_cut_keeps_its_rest_points(state, roll_deg):
    """The strut 0.05 m above the plane or 0.05 m below it: the cut lays out no strut, and the rule
    moves no strip. Dry: each strip of the cut has the wet part 0, and the unit has no angle, no load and
    no path. Under the water: the angle is that of the strip points of `wet_geometry`."""
    rule = _rule_of(_raked_craft())
    lay, unit = rule._lay, rule.names.index("strut_0")
    strips = rule._unit == unit
    # All the points of the strut that the cut reads: its panel nodes and its ring nodes.
    nodes = np.concatenate((np.asarray(lay.lattice_of(lay.part_names.index("strut_0")).nodes)
                            .reshape(-1, 3), lay.corners[strips[lay.ring_strip]].reshape(-1, 3)))
    depth = nodes @ pose_of(0.0, math.radians(roll_deg), math.radians(3.0)).down
    height = float(depth.max()) + 0.05 if state == "dry" else float(depth.min()) - 0.05
    pose = pose_of(height, math.radians(roll_deg), math.radians(3.0))
    rest = lay.geometry({})
    made = cut(lay, rest, pose)
    assert not made.spans
    assert np.array_equal(wet_geometry(lay, rest, made).strip_point, lay.strip_point)
    rotation, position = rule._frames.at({})
    assert rule._legs.points(pose.down @ rotation, pose.z0_m + position @ pose.down) is None
    nu = [SPEED_MS, 0.3, 0.0, 1.0, 0.0, 0.2]
    flight = _Flight(rule)
    flight.step(nu=nu, height_m=height, roll_deg=roll_deg, pitch_deg=3.0, strut_0=1.0)
    found = flight.of("strut_0")
    if state == "dry":
        assert np.all(made.strip_wet[strips] == 0.0)
        assert (found.start_ratio, found.stay_ratio, found.load, found.path) == (0.0, 0.0, 0.0, None)
    else:
        assert np.all(made.strip_wet[strips] == 1.0) and found.path is None
        assert _start_deg(flight, "strut_0") == pytest.approx(
            abs(_oracle_deg(rule, nu, {}, "strut_0", None, pose)), abs=0.01)


def test_the_angle_of_a_foil_is_to_its_zero_lift_line_with_its_flap():
    """A flap down adds `tau_p` times its angle to the angle of its strips."""
    rule = _boat_rule()
    flight = _Flight(rule)
    boat = hs.reference_boat()
    flaps = {boat.thing(name, hs.Flap).angle: math.radians(5.0) for name in ("flap_port", "flap_stbd")}
    alpha_0p, tau_p = strip_potential(rule._lay)
    unit = "front_foil port half"
    strips = rule._unit == rule.names.index(unit)
    nu = [6.0, 0.0, 0.3, 0.0, 0.0, 0.0]
    for angles, flap_deg in (({}, 0.0), (flaps, 5.0)):
        flight.step(nu=nu, angles=angles)
        # `alpha_0p` is the angle to the chord line of the strip lattice.
        water = np.einsum("ski,si->sk", strip_frames(rule._lay)[4],
                          onset_of_body(np.array(nu), rule._lay.strip_point))
        each = (np.degrees(np.arctan2(water[:, 1], water[:, 0]) - alpha_0p)
                + np.where(np.isnan(tau_p), 0.0, tau_p) * flap_deg)
        expected = float(np.average(each[strips], weights=rule._area[strips]))
        assert _start_deg(flight, unit) == pytest.approx(expected, abs=1e-6)


def test_the_angle_of_a_panel_adds_to_that_of_its_strips():
    """An all-moving panel has no flap in the section tables: its strips turn by its whole angle."""
    wing = hs.Airfoil.naca4("0012")
    foil = hs.Foil("foil", tuple(hs.Section((0.0, y, DEPTH_M), CHORD_M, wing) for y in (-0.5, -0.2, 0.5)),
                   panels=(hs.MovingPanel("panel", 0.25, sections=(0, 1), limits_deg=(-20.0, 20.0)),))
    craft = hs.Craft("air", axes=hs.Axes.BODY, parts=[foil],
                     body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))
    rule = _rule_of(craft)
    flight = _Flight(rule)
    (signal,) = rule._lay.flap_signals
    flight.step(alpha_deg=2.0, angles={signal: math.radians(3.0)})
    strips = rule._unit == rule.names.index("foil port half")
    moving = (rule._lay.ring_flap[rule._lay.te_ring] >= 0)[strips]
    assert moving.any()
    expected = 2.0 + 3.0 * float(np.average(moving, weights=rule._area[strips]))
    assert _start_deg(flight, "foil port half") == pytest.approx(expected, abs=1e-6)


def test_a_side_velocity_of_the_sea_is_the_sway_of_the_boat(monkeypatch):
    """The water goes to port at the speed of the sway: the same angle and the same start."""
    v = SPEED_MS * math.tan(math.radians(22.0))
    monkeypatch.setattr("hydrosandbox.sim.ventilation.water_velocity",
                        lambda step, points: np.broadcast_to([0.0, -v, 0.0], points.shape))
    calm, sea = _Flight(_rule()), _Flight(_rule())
    load = calm.suction(1.0)
    first = calm.step(slip_deg=22.0, strut_0=load)[1]
    second = sea.step(sea=object(), strut_0=load)[1]
    assert len(first) == 1 and [line.text for line in first] == [line.text for line in second]
    for name in calm.rule.names:
        assert sea.of(name).start_ratio == pytest.approx(calm.of(name).start_ratio, abs=1e-9)


def test_the_angle_in_a_sea_is_that_of_the_water_at_all_strips():
    """The reference boat in a short sea. The struts: the functions of the engine at all strips. All
    units: the same rule with the sea at each strip."""
    flight, exact = _Flight(_boat_rule()), _Flight(_boat_rule())
    count = len(exact.rule._lay.strip_part)
    assert len(flight.rule._sea_strips) == 2 * len(flight.rule._lay.part_names) < count // 2
    exact.rule._sea_strips, exact.rule._sea_mix = np.arange(count), np.eye(count)
    sea = hs.Sea.jonswap(significant_height_m=0.25, peak_period_s=2.0, from_deg=60.0, seed=1)
    nu, worst = [6.0, 0.5, 0.0, 0.0, 0.0, 0.1], 0.0
    for now in np.arange(0.0, 6.0, 0.3):
        step = SeaStep(sea, SeaFrame(np.zeros(3), np.eye(3), float(now)), pose_of(0.0, 0.0, 0.0))
        flight.step(nu=nu, sea=step)
        exact.step(nu=nu, sea=step)
        for name in ("front_strut", "rudder"):
            assert _start_deg(exact, name) == pytest.approx(
                abs(_oracle_deg(exact.rule, nu, {}, name, step)), abs=5e-3)
        worst = max(worst, *(abs(_start_deg(flight, name) - _start_deg(exact, name))
                             for name in flight.rule.names))
    print(f"the largest error of the angle: {worst:.4f} deg")
    assert worst < 0.03


def test_the_sea_at_a_turned_joint_is_in_the_axes_of_the_strips():
    """The rudder at 20 deg in a sea from the side: the angle of the functions of the engine."""
    flight = _Flight(_boat_rule())
    angles = {hs.reference_boat().thing("yaw", hs.Joint).angle: math.radians(20.0)}
    sea = hs.Sea.jonswap(significant_height_m=0.25, peak_period_s=2.0, from_deg=60.0, seed=1)
    nu, most = [6.0, 0.5, 0.0, 0.0, 0.0, 0.1], 0.0
    for now in np.arange(0.0, 6.0, 0.3):
        step = SeaStep(sea, SeaFrame(np.zeros(3), np.eye(3), float(now)), pose_of(0.0, 0.0, 0.0))
        flight.step(nu=nu, angles=angles, sea=step)
        found, expected = (abs(_oracle_deg(flight.rule, nu, angles, "rudder", water))
                           for water in (None, step))
        assert _start_deg(flight, "rudder") == pytest.approx(expected, abs=0.03)
        most = max(most, abs(expected - found))
    assert most > 0.5


def test_a_state_is_not_written_by_a_step():
    flight = _Flight(_rule())
    before: AirState = flight.state
    flight.step(slip_deg=25.0, strut_0=flight.suction(25.0))
    assert flight.state.on.any()
    assert not before.on.any() and not before.amount.any() and not before.origin.any()


def test_a_saved_state_with_air_gives_the_same_steps_two_times():
    flight = _Flight(_rule())
    side = flight.suction(25.0)
    _ventilate(flight, 25, slip_deg=25.0, alpha_deg=5.0, strut_0=side)
    saved, runs = flight.state, []
    for _ in range(2):
        flight.state = saved
        run = []
        for k in range(40):
            _, lines = flight.step(slip_deg=25.0 - k, alpha_deg=5.0, strut_0=side * (1.0 - 0.03 * k))
            run.append((tuple(flight.rule.units(flight.state).items()),
                        tuple(line.text for line in lines)))
        runs.append(run)
    assert runs[0] == runs[1] and any(lines for _, lines in runs[0])


def test_the_default_is_off_with_no_trace_in_the_document_and_the_flow_id():
    """A document with no `ventilation` (each file made before the model) is a solve with no
    ventilation, with the flow id that it had. `"on"` has a flow id of its own."""
    base = boat_solve()
    assert base.ventilation == "off" and "ventilation" not in to_document(base)
    assert base.with_(ventilation="off").flow_id == base.flow_id
    assert from_document(to_document(base)).ventilation == "off"
    solve = base.with_(ventilation="on")
    assert solve.flow_id != base.flow_id and solve.mesh_id == base.mesh_id
    assert to_document(solve)["ventilation"] == "on"
    assert from_document(to_document(solve)) == solve


@pytest.mark.parametrize("value", ["severe", "mild", "auto", "full", True])
def test_another_setting_is_refused_with_the_two_values(value):
    with pytest.raises(hs.InvalidDefinition, match='give "off".* or "on"'):
        boat_solve(ventilation=value)


def test_a_build_with_no_load_law_refuses_the_ventilation():
    craft = _craft((0.0,))
    solve = _solve(engine="reference", free_surface="image")
    mesh = hs.mesh(craft, solve)
    lay = layout(craft, mesh)
    assert flight_air(craft, mesh, lay, solve) is None
    with pytest.raises(hs.InvalidDefinition, match="section tables"):
        flight_air(craft, mesh, lay, solve.with_(ventilation="on"))


HEIGHT_M = 0.15
"""The height of the reference boat at which its struts go through the surface."""


def _flown(setting: str, sway_ms: float, steps: int = 40, *, base: hs.Solve | None = None,
           engine: Literal["warp", "reference"] = "warp") -> tuple[Any, Any, list[Any]]:
    """The reference boat with all velocities held, its struts through the surface, `sway_ms` from
    the first step. At 3 m/s (27 deg) its struts start. `base`: the solve before its surface, tables and `setting` (None:
    `boat_solve()`)."""
    solve = (boat_solve() if base is None else base).with_(
        free_surface="image", ventilation=setting,
        tables=hs.read_section_tables(TABLES / "boat"))
    setup = boat_craft(settings=solve, engine=engine)
    setup = setup._replace(pins={**setup.pins, hs.flight.height: HEIGHT_M})
    trim = solved_trim(setup).trim
    state = setup.sim.state(trim, held=[
        hs.flight.surge, hs.flight.sway, hs.flight.heave, hs.flight.roll_rate,
        hs.flight.pitch_rate, hs.flight.yaw_rate])
    state[hs.flight.sway] = sway_ms
    command = setup.sim.command(trim)
    return setup, state, [setup.sim.advance(state, command) for _ in range(steps)]


def _forces(outputs: list[Any]) -> bytes:
    return np.array([o.strip_force_n for o in outputs]).tobytes()


@pytest.mark.gpu
def test_a_flight_with_no_start_is_the_flight_with_no_rule():
    """Check 7: bit for bit."""
    _, _, off = _flown("off", 0.0, 6)
    _, _, on = _flown("on", 0.0, 6)
    assert _forces(off) == _forces(on)
    assert not off[-1].ventilation and on[-1].ventilation
    units = on[-1].ventilation
    assert all(unit.air == 0.0 and unit.stay_ratio >= 0.0 for unit in units.values())
    assert max(units[name].start_ratio for name in ("front_strut", "rudder")) < 0.1


@pytest.mark.gpu
def test_a_flight_with_a_large_slip_loses_its_side_force():
    setup, state, out = _flown("on", 3.0)
    lines = [line for o in out for line in o.health_lines if line.kind == VENTILATION_STARTED_KIND]
    assert lines and all(o.stepped for o in out)
    ends = {name: unit for name, unit in out[-1].ventilation.items() if abs(unit.air) == 1.0}
    assert ends
    _, _, wet = _flown("off", 3.0)
    side = [abs(float(np.sum(o.strip_force_n[:, 1]))) for o in (out[-1], wet[-1])]
    assert side[0] < 0.7 * side[1]
    # A copy flies alone and gives the same steps.
    twin, command = state.copy(), Command(
        dict.fromkeys(setup.craft.controls(), 0.0), setup.sim._state_ids)
    first = setup.sim.advance(state, command)
    second = setup.sim.advance(twin, command)
    assert _forces([first]) == _forces([second])
    assert first.ventilation == second.ventilation


@pytest.mark.gpu
def test_the_health_says_that_ventilation_is_not_modelled_when_it_is_off():
    """The foils are at the surface of a sea. The line of a foil that cuts the plane and the line
    of the points above the sea have these words with `"off"`, and not with the ventilation."""
    sea = hs.Sea.jonswap(significant_height_m=0.2, peak_period_s=2.0, from_deg=0.0, seed=1)
    for setting, words in (("off", True), ("on", False)):
        setup, state, _ = _flown(setting, 0.0, 1, base=coarse_boat_solve("image"))
        lay = setup.sim._layout
        foil = lay.corners[lay.ring_part == lay.part_names.index("front_foil")]
        state._position = np.array([0.0, 0.0, -float(foil[..., 2].min())])
        command = Command(dict.fromkeys(setup.craft.controls(), 0.0), setup.sim._state_ids)
        lines = [line for _ in range(40)
                 for line in setup.sim.advance(state, command, sea=sea).health_lines]
        for kind in (FOIL_CUTS_SURFACE_KIND, POINTS_ABOVE_SEA_KIND):
            texts = [line.text for line in lines if line.kind == kind]
            assert texts, kind
            assert all(("ventilation is not modelled" in text) == words for text in texts)


@pytest.mark.gpu
def test_the_end_of_a_sea_makes_no_jump_of_the_load():
    """A sea of 1 mm that ends while the struts have air: the steps after the end change the side
    force no more than 5 %."""
    setup, state, _ = _flown("on", 3.0, 1)
    command = Command(dict.fromkeys(setup.craft.controls(), 0.0), setup.sim._state_ids)
    sea = hs.Sea.jonswap(significant_height_m=0.001, peak_period_s=3.0, from_deg=60.0, seed=1)
    out = [setup.sim.advance(state, command, sea=sea if k < 60 else None) for k in range(63)]
    assert all(abs(out[59].ventilation[name].air) == 1.0 for name in ("front_strut", "rudder"))
    side = [float(np.sum(o.strip_force_n[:, 1])) for o in out[59:]]
    print("side force", [round(value, 1) for value in side])
    assert max(abs(value - side[0]) for value in side) <= 0.05 * abs(side[0])


@pytest.mark.gpu
def test_a_flight_in_a_sea_has_the_water_of_the_sea_in_its_angle():
    """A beam sea of 0.25 m: the angle of the struts is that of the functions of the engine at the
    sea of each step, and not that of calm water."""
    setup, state, _ = _flown("on", 0.5, 1, base=coarse_boat_solve("image"))
    command = Command(dict.fromkeys(setup.craft.controls(), 0.0), setup.sim._state_ids)
    sea = hs.Sea.jonswap(significant_height_m=0.25, peak_period_s=2.0, from_deg=90.0, seed=1)
    fit, most = setup.sim._sea_fit, 0.0
    for _ in range(40):
        frame = SeaFrame(state._position.copy(), rotation(state._attitude), state._time_s)
        step = sea_steps(sea, (frame,), fit.points, fit.weights, fit.surface)[0]
        nu = state._nu.copy()
        out = setup.sim.advance(state, command, sea=sea)
        for name in ("front_strut", "rudder"):
            calm, expected = (abs(_oracle_deg(setup.sim._air, nu, {}, name, water, step.plane))
                              for water in (None, step))
            found = 21.0 * out.ventilation[name].start_ratio
            assert found == pytest.approx(expected, abs=0.1)
            most = max(most, abs(expected - calm))
    print(f"the largest part of the sea: {most:.2f} deg")
    assert most > 1.0


class _Stopped(Fault):
    """The seam of an engine whose `step` (the wet flow of a flight) raises."""

    def step(self, state: Any, nu: Any, angles: Any, water: Any) -> Any:
        raise KeyboardInterrupt


def _with_engine(state: Any, engine: Any) -> None:
    state._context = replace(state._context, engine=engine)


@pytest.mark.gpu
def test_an_error_in_the_wet_step_gives_a_fault():
    """The main flow has made the step and the body has not: the state must not fly on."""
    setup, state, out = _flown("on", 3.0, 20)
    assert any(unit.air for unit in out[-1].ventilation.values())
    command = Command(dict.fromkeys(setup.craft.controls(), 0.0), setup.sim._state_ids)
    engine = state._context.engine
    _with_engine(state, _Stopped(engine, 0))
    with pytest.raises(KeyboardInterrupt):
        setup.sim.advance(state, command)
    assert state.steps == 20 and state.faulted
    _with_engine(state, engine)
    again = setup.sim.advance(state, command)
    assert not again.stepped and state.steps == 20
    assert again.health_lines[0].kind == STEP_STOPPED_BY_ERROR_KIND


@pytest.mark.gpu
def test_a_fault_of_the_wet_flow_gives_a_line():
    setup, state, _ = _flown("on", 3.0, 20)
    command = Command(dict.fromkeys(setup.craft.controls(), 0.0), setup.sim._state_ids)
    # The first start of a step is the main flow, the second one the wet flow.
    _with_engine(state, Fault(state._context.engine, 2))
    out = setup.sim.advance(state, command)
    assert out.stepped
    (line,) = [line for line in out.health_lines if line.kind == VENTILATION_WET_FAULT_KIND]
    assert "the engine had a fault: a test line" in line.text and not line.kind.fault
    out = setup.sim.advance(state, command)
    assert out.stepped
    assert not [line for line in out.health_lines if line.kind == VENTILATION_WET_FAULT_KIND]


@pytest.mark.gpu
def test_a_fault_of_the_flow_keeps_the_line_of_a_start():
    """The struts start in the second step (27 deg), and the flow of that step has a fault."""
    setup, state, _ = _flown("on", 3.0, 1)
    command = Command(dict.fromkeys(setup.craft.controls(), 0.0), setup.sim._state_ids)
    _with_engine(state, Fault(state._context.engine, 1))
    out = setup.sim.advance(state, command)
    assert not out.stepped and state.faulted
    started = [line for line in out.health_lines if line.kind == VENTILATION_STARTED_KIND]
    assert {"front_strut", "rudder"} <= {line.subject[0] for line in started}
    assert {line.step for line in started} == {1}


@pytest.mark.gpu
@pytest.mark.parametrize("setting", ["on", "off"])
def test_the_build_makes_the_graphs_of_a_step_with_air(setting):
    """The kernels of the air are compiled and the two graphs (calm, sea) are captured at the build,
    so the first start of a flight does not stop a real-time run."""
    solve = boat_solve().with_(free_surface="image", ventilation=setting,
                               tables=hs.read_section_tables(TABLES / "boat"))
    engine: Any = boat_craft(settings=solve, engine="warp").sim._engine
    assert set(engine._engine._air_graphs) == ({False, True} if setting == "on" else set())


@pytest.mark.gpu
def test_the_change_to_the_straight_wake_ends_the_ventilation_with_a_line():
    setup, state, out = _flown("on", 3.0, 20,
                               base=boat_solve().with_(straight_wake_below_ms=5.0))
    wet = {name for name, unit in out[-1].ventilation.items() if unit.air == 0.0}
    assert len(wet) < len(out[-1].ventilation)
    command = Command(dict.fromkeys(setup.craft.controls(), 0.0), setup.sim._state_ids)
    state[hs.flight.surge] = 3.5
    after = setup.sim.advance(state, command)
    assert STRAIGHT_WAKE_KIND in {line.kind for line in after.health_lines}
    ended = [line for line in after.health_lines if line.kind == VENTILATION_ENDED_KIND]
    assert {line.subject[0] for line in ended} == set(after.ventilation) - wet
    assert all("straight wake" in line.text for line in ended)
    assert not any(unit.air for unit in after.ventilation.values())
    again = setup.sim.advance(state, command)
    assert not [line for line in again.health_lines if line.kind == VENTILATION_ENDED_KIND]


@pytest.mark.gpu
def test_the_two_engines_fly_the_same_ventilation():
    """The coarse reference boat, 25 steps: the struts and one half of the front foil start; the
    same air and the same lines. The slip is 23 deg: at 27 deg the two engines differ by 2.4e-4 with
    no ventilation too."""
    flights = [_flown("on", 2.5, 25, base=coarse_boat_solve("image"), engine=engine)[2]
               for engine in ("warp", "reference")]
    for k, (found, expected) in enumerate(zip(*flights, strict=True)):
        error = (np.abs(found.strip_force_n - expected.strip_force_n).max()
                 / np.abs(expected.strip_force_n).max())
        print(f"step {k}: strip force {error:.1e}")
        assert error <= RUN_BAND, k
        assert {n: u.path for n, u in found.ventilation.items()} == {
            n: u.path for n, u in expected.ventilation.items()}
        for name, unit in found.ventilation.items():
            assert unit.air == pytest.approx(expected.ventilation[name].air, abs=1e-6)
        assert [(line.kind, line.subject) for line in found.health_lines] == [
            (line.kind, line.subject) for line in expected.health_lines]
        for name, unit in found.ventilation.items():
            other = expected.ventilation[name]
            assert (unit.start_ratio, unit.stay_ratio) == pytest.approx(
                (other.start_ratio, other.stay_ratio), rel=1e-3)
    assert [name for name, unit in flights[1][-1].ventilation.items() if unit.air] == [
        "front_foil port half", "front_strut", "rudder"]


def _fly(setup: Any, state: Any, **more: Any) -> Any:
    command = Command(dict.fromkeys(setup.craft.controls(), 0.0), setup.sim._state_ids)
    return setup.sim.advance(state, command, **more)


@pytest.mark.gpu
def test_each_refusal_names_its_cause_and_writes_nothing():
    strut = hs.StartAir("front_strut")
    off, off_state, _ = _flown("off", 0.0, 1)
    assert off.sim.air_units == () and off.sim.strip_unit.shape == (0,)
    assert off.sim.air_sides == () and not off.sim.strip_unit.flags.writeable
    slow, slow_state, _ = _flown("on", 0.0, 1, base=boat_solve().with_(straight_wake_below_ms=5.0))
    slow_state[hs.flight.surge] = 3.5  # below 0.8 x 5 m/s: the next step has the straight wake
    setup, state, _ = _flown("on", 3.0, 3)  # the struts have air
    _, new, _ = _flown("on", 3.0, 0)
    units = setup.sim.air_units
    assert units == tuple(_fly(setup, state.copy()).ventilation) and "front_strut" in units
    words = dict(zip(units, setup.sim.air_sides, strict=True))
    assert words["front_foil port half"] == ("up", "down")
    assert set(words["front_strut"]) == {"port", "starboard"}
    lay = setup.sim.layout
    parts = [lay.part_names[p] for p in lay.strip_part]
    assert setup.sim.strip_unit.dtype == np.int64 and not setup.sim.strip_unit.flags.writeable
    assert all(units[u].startswith(part)
               for u, part in zip(setup.sim.strip_unit, parts, strict=True))
    straight = "the straight wake of a low speed has no air"
    for made, one, start, reason in (
            (off, off_state, strut, 'ventilation is off: build with hs.Solve(ventilation="on")'),
            (setup, state, hs.StartAir("x"),
             f"there is no unit 'x'; the units are {', '.join(units)}"),
            (slow, slow_state, strut, straight),
            (setup, new, strut,
             "the flight has made no step: start the air after the first step"),
            (setup, state, strut, "front_strut has air")):
        assert made.sim.air_refusal(one, start) == reason
        before = (one.position_m.tolist(), one.attitude.tolist(), one.steps, one._nu.tolist())
        air, flow, wake = one._air, one._flow, one._straight
        with pytest.raises(hs.InvalidDefinition) as error:
            _fly(made, one, start_air=start)
        assert reason in str(error.value) and __file__ in str(error.value)
        assert before == (one.position_m.tolist(), one.attitude.tolist(), one.steps,
                          one._nu.tolist())
        assert one._air is air and one._flow is flow and one._straight is wake
        assert not one.faulted
    # The step back to the wake of a march has no loads of a step before it.
    assert _fly(slow, slow_state).stepped
    slow_state[hs.flight.surge] = 6.0
    assert slow.sim.air_refusal(slow_state, strut) == straight
    assert _fly(slow, slow_state).stepped and slow.sim.air_refusal(slow_state, strut) is None
    wrong: Any = "front_strut"
    with pytest.raises(hs.InvalidDefinition, match="start_air is str, give StartAir"):
        _fly(setup, state, start_air=wrong)
    with pytest.raises(hs.InvalidDefinition, match="start is str, give StartAir"):
        setup.sim.air_refusal(state, wrong)


@pytest.mark.gpu
def test_a_state_with_a_fault_keeps_its_record_and_gives_a_reason():
    setup, state, _ = _flown("on", 0.0, 1)
    engine = state._context.engine
    _with_engine(state, Fault(engine, 1))
    assert not _fly(setup, state).stepped and state.faulted
    _with_engine(state, engine)
    start = hs.StartAir("front_strut")
    assert setup.sim.air_refusal(state, start) == "the state has a fault: make a new state"
    plain, with_start = _fly(setup, state), _fly(setup, state, start_air=start)
    assert not with_start.stepped and with_start.health_lines == plain.health_lines


@pytest.mark.gpu
@pytest.mark.parametrize("with_sea", [False, True], ids=["calm", "sea"])
def test_advance_starts_the_air_at_the_given_step(with_sea):
    """A slip of 14 deg: the rule starts no strut (21 deg), and the air of the user stays."""
    sea = hs.Sea.jonswap(significant_height_m=0.01, peak_period_s=3.0, from_deg=60.0, seed=1)
    runs = []
    for at in (None, 10):
        setup, state, _ = _flown("on", 1.5, 0)
        runs.append([_fly(setup, state, sea=sea if with_sea else None,
                          start_air=hs.StartAir("front_strut") if k == at else None)
                     for k in range(20)])
    plain, started = runs
    assert not [line for out in plain for line in out.health_lines
                if line.kind == VENTILATION_STARTED_KIND]
    lines = [line for out in started for line in out.health_lines
             if line.kind in (VENTILATION_STARTED_KIND, VENTILATION_ENDED_KIND)]
    assert [(line.kind, line.subject, line.step) for line in lines] == [
        (VENTILATION_STARTED_KIND, ("front_strut",), 10)]
    assert "started by the user" in lines[0].text
    assert _forces(plain[:10]) == _forces(started[:10])
    assert _forces(plain[10:11]) != _forces(started[10:11])
    assert {name for name, unit in started[-1].ventilation.items() if unit.air} == {"front_strut"}
    assert started[-1].ventilation["front_strut"].by_user


def _slips(setting: str, froude: float) -> tuple[Any, float, list[float], list[Any]]:
    """The setup, `h/c` of the front strut, and a flight at one `Fn_h` of that strut whose slip goes
    from 0 to 30 deg and back: the slip and the outputs of each step."""
    setup, state, _ = _flown(setting, 0.0, 1, base=coarse_boat_solve("image"))
    lay = setup.sim._layout
    strut = lay.strip_part == lay.part_names.index("front_strut")
    pose = state._pose()
    depth = float((pose.z0_m + lay.te_nodes[strut] @ pose.down).max())
    depth = max(depth, float((pose.z0_m + lay.corners[
        lay.ring_part == lay.part_names.index("front_strut")] @ pose.down).max()))
    chord = float(np.average(lay.strip_chord_m[strut],
                             weights=(lay.strip_chord_m * lay.strip_width_m)[strut]))
    speed = froude * math.sqrt(9.80665 * depth)
    heave = state[hs.flight.heave] / state[hs.flight.surge]
    command = Command(dict.fromkeys(setup.craft.controls(), 0.0), setup.sim._state_ids)
    ramp = np.linspace(0.0, 30.0, 150)
    slips, out = [*ramp, *ramp[::-1], *[0.0] * 20], []
    for slip in slips:
        # The motion goes along the calm plane, so the depth stays.
        surge = speed * math.cos(math.radians(slip))
        state[hs.flight.surge], state[hs.flight.heave] = surge, heave * surge
        state[hs.flight.sway] = speed * math.sin(math.radians(slip))
        out.append(setup.sim.advance(state, command))
        assert out[-1].stepped
    return setup, depth / chord, slips, out


@pytest.mark.gpu
@pytest.mark.parametrize("froude", [2.5, 4.0])
def test_slip_up_and_down_gives_one_start_and_one_return(froude):
    """Check 3 of the design. One start at 21 deg and one return at `Fn_h = F_r`, to one step. The
    load of the return is the side force of the strut in the same flight with `"off"`."""
    unit = "front_strut"
    setup, ratio, slips, out = _slips("on", froude)
    lines = [(k, line) for k, one in enumerate(out) for line in one.health_lines
             if line.subject == (unit,)]
    assert [line.kind for _, line in lines] == [VENTILATION_STARTED_KIND, VENTILATION_ENDED_KIND]
    (first, _), (last, _) = lines
    assert slips[first - 1] <= 21.05 and slips[first] >= 20.95 and first < 150 < last
    units = [one.ventilation[unit] for one in out]
    assert abs(units[last - 1].air) == 1.0 and units[-1].air == 0.0
    lay = setup.sim._layout
    strut = lay.strip_part == lay.part_names.index(unit)
    wet = (lay.strip_chord_m * lay.strip_width_m * out[0]._air[1].last.strip_wet)[strut].sum()
    speed = froude * math.sqrt(9.80665 * ratio * float(np.average(
        lay.strip_chord_m[strut], weights=(lay.strip_chord_m * lay.strip_width_m)[strut])))
    dry = _slips("off", froude)[3]
    # The slip is to starboard, so a load to port is toward the air.
    load = np.array([-one.strip_force_n[strut, 1].sum() for one in dry]) / (
        0.5 * setup.sim.solve.density_kgm3 * speed**2 * wet)
    # The rule of a step reads the load of the step before it.
    back = np.flatnonzero(froude < strut_return_froude(load[:-1], ratio)) + 1
    expected = int(back[back > 150][0])
    print(f"Fn_h {froude}: start at {slips[first]:.2f} deg, return at {slips[last]:.2f} deg, "
          f"expected {slips[expected]:.2f} deg")
    assert abs(last - expected) <= 1


@pytest.mark.parametrize("group", range(4))
def test_the_lift_of_a_wing_with_air_is_that_of_air_to_the_strut(group):
    """The 11 points of `hauville2024` and `bot2025` with air and a lift: air on the half above the
    strut is nearer to the test than air on the whole wing."""
    from scripts.validate_ventilation import FOILS, foil

    points = [case for case in FOILS if case[5] and not math.isnan(case[4])]
    assert len(points) == 11
    for case in points[group::4]:
        made = foil(case)
        assert abs(made.air - case[4]) < abs(made.whole - case[4])


# A faired end of a strut (design 2026-12-27, air from a strut): its air does not go to the foil.

def _faired_rule(ends: tuple[str, ...], struts: tuple[float, ...] = (0.0,),
                 up: bool = False) -> FlightAir:
    """`_rule` with `faired_ends` = `ends` on the first strut. `up`: this strut is written from
    the foil up, so its low end is its first one."""
    craft = _craft(struts)
    leg = craft.part("strut_0", hs.Strut)
    if up:
        assert leg.ends_on is not None
        leg = replace(leg, sections=leg.sections[::-1], ends_on={"first": leg.ends_on["last"]})
    leg = replace(leg, faired_ends=ends)
    return _rule_of(hs.Craft("air", axes=hs.Axes.BODY, body=craft.body, parts=[
        leg if part.name == "strut_0" else part for part in craft.parts]))


@pytest.mark.parametrize("slip_deg", [25.0, -25.0])
def test_the_air_of_a_strut_stops_at_a_faired_end(slip_deg):
    flight = _Flight(_faired_rule(("last",)))
    fly: dict[str, Any] = {"slip_deg": slip_deg, "strut_0": flight.suction(slip_deg)}
    lines = _ventilate(flight, 3 * CHANGE_STEPS, alpha_deg=1.12 * TIP_BACK_DEG, **fly)
    assert _kinds(lines) == [(VENTILATION_STARTED_KIND, "strut_0")]
    assert abs(flight.of("strut_0").air) == 1.0
    for half in _near(flight, slip_deg):
        assert flight.of(half).air == 0.0 and flight.of(half).path is None


def test_a_faired_end_does_not_change_the_start_at_the_tip():
    lines = []
    for rule in (_rule(), _faired_rule(("last",))):
        flight = _Flight(rule)
        height = _height(rule, 10.0, 0.5)
        lines.append(_kinds(flight.step(height_m=height, roll_deg=10.0,
                                        alpha_deg=1.1 * TIP_START_DEG)[1]))
    assert lines[0] == lines[1] == [(VENTILATION_STARTED_KIND, "foil port half")]


@pytest.mark.parametrize(("ends", "up", "feeds"), [
    ((), False, 2), (("last",), False, 0), (("first",), False, 2), (("first", "last"), False, 0),
    ((), True, 2), (("first",), True, 0), (("last",), True, 2)])
def test_only_a_fairing_at_the_low_end_stops_the_air(ends, up, feeds):
    assert len(_faired_rule(ends, up=up)._feeds) == feeds


def test_a_fairing_of_one_strut_does_not_stop_the_air_of_the_other():
    rule = _faired_rule(("last",), (-0.25, 0.25))
    assert [(rule.names[f.foil], rule.names[f.strut]) for f in rule._feeds] == [
        ("foil middle", "strut_1"), ("foil starboard half", "strut_1")]
    assert rule.names == _rule((-0.25, 0.25)).names


@pytest.mark.parametrize(("ends", "feeds"), [((), 2), (("last",), 0), (("first",), 2)])
def test_a_fairing_stops_the_air_of_a_strut_with_one_strip(ends, feeds):
    """The one strip is at mid-span: it does not show which end is the low one."""
    craft = _craft((0.0,))
    leg = replace(craft.part("strut_0", hs.Strut), faired_ends=ends)
    craft = hs.Craft("air", axes=hs.Axes.BODY, body=craft.body, parts=[craft.parts[0], leg])
    solve = _solve(ventilation="on").with_(parts={"strut_0": hs.PartMesh(
        2, least_strips=1, max_ring_aspect=200.0, tip_inset=0.0)})
    rule = _rule_of(craft, solve)
    assert np.count_nonzero(rule._lay.strip_part == 1) == 1
    assert len(rule._feeds) == feeds
