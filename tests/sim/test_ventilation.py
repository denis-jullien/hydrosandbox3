"""The start and the return of ventilation in a flight (`hydrosandbox.sim.ventilation`; ventilation
design 4 to 7). The rule is tested with loads that are written by hand; one flight tests the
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
from hydrosandbox.sim.actuators import Command
from hydrosandbox.sim.advance import STEP_STOPPED_BY_ERROR_KIND
from hydrosandbox.sim.low_speed import STRAIGHT_WAKE_KIND
from hydrosandbox.sim.sea_report import POINTS_ABOVE_SEA_KIND
from hydrosandbox.sim.ventilation import (
    VENTILATION_ENDED_KIND,
    VENTILATION_STARTED_KIND,
    VENTILATION_WET_FAULT_KIND,
    AirState,
    FlightAir,
    choked,
    flight_air,
    late_return,
    start_limits,
)
from hydrosandbox.solver.device.compare import RUN_BAND
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.cut import FOIL_CUTS_SURFACE_KIND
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


def _rule(setting: str, struts: tuple[float, ...] = (0.0,)) -> FlightAir:
    craft = _craft(struts)
    solve = hs.Solve(dt_s=0.004, reference_speed_ms=SPEED_MS, speed_range_ms=(5.0, 7.0),
                     step_ratio_limits=(0.1, 10.0), ventilation=setting)  # type: ignore[arg-type]
    mesh = hs.mesh(craft, solve)
    return FlightAir(craft, mesh, layout(craft, mesh), solve)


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
    solve = hs.Solve(dt_s=0.004, reference_speed_ms=SPEED_MS, speed_range_ms=(5.0, 7.0),
                     step_ratio_limits=(0.1, 10.0), ventilation="severe")
    mesh = hs.mesh(craft, solve)
    return FlightAir(craft, mesh, layout(craft, mesh), solve), mesh


class _Flight:
    """The rule with loads by hand: `load` by unit name, 0 for the others."""

    def __init__(self, rule: FlightAir) -> None:
        self.rule, self.state = rule, rule.start()

    def step(self, *, height_m: float = 0.0, in_sea: bool = False, drag_n: float = 0.0,
             margin: float = 1.0, **load: float) -> tuple[Any, tuple[Any, ...]]:
        rule = self.rule
        lay = rule._lay
        strips = len(lay.strip_part)
        by_unit = np.array([load.get(name.replace(" ", "_"), 0.0) for name in rule.names])
        parts = len(lay.part_names)
        drag = SimpleNamespace(strip_cl=by_unit[rule._unit], part_wrench=np.zeros((parts, 6)),
                               strip_speed_ms=np.full(strips, SPEED_MS))
        wrench = np.zeros((parts, 6))
        wrench[0, 0] = -drag_n
        last: Any = SimpleNamespace(drag=drag, strip_wet=np.ones(strips), part_wrench=wrench,
                                    air_margin=np.full(strips, margin))
        nu = np.array([SPEED_MS, 0.0, 0.0, 0.0, 0.0, 0.0])
        self.state, air, lines = rule.step(replace(self.state, last=last, wet=last), nu, {},
                                           pose_of(height_m, 0.0, 0.0), in_sea)
        return air, lines

    def of(self, name: str) -> Any:
        return self.rule.units(self.state)[name]


FROUDE = SPEED_MS / math.sqrt(9.80665 * DEPTH_M)
SIGMA_V = (101325.0 - 1700.0) / (0.5 * 1025.0 * SPEED_MS**2)


def test_the_limits_are_the_equations():
    natural, closure = start_limits(np.array([4.0]), np.array([2.0]))
    assert natural[0] == pytest.approx(0.5 * (1.0 - math.exp(-8.0)))
    assert closure[0] == pytest.approx(5.0 / 16.0)
    assert late_return(np.array([4.0]))[0] == pytest.approx((math.pi / 3.0) ** 3 / 20.25)


def test_the_choking_limit_is_eq_23_of_elata():
    """By hand: `C_CH = 0.02 sqrt(1.225 / 1000) 0.1 / 0.01^2 = 0.7`, the limit `5 sqrt(0.7)`."""
    limit = 5.0 * math.sqrt(0.02 * math.sqrt(1.225 / 1000.0) * 0.1 / 0.01**2)
    assert choked(limit - 0.01, 0.02, 0.1, 0.01, 1000.0)
    assert not choked(limit + 0.01, 0.02, 0.1, 0.01, 1000.0)


def test_the_units_of_a_foil_are_divided_at_its_struts():
    assert _rule("severe", ()).names == ("foil port half", "foil starboard half")
    assert _rule("severe").names == ("foil port half", "foil starboard half", "strut_0")
    two = _rule("severe", (-0.25, 0.25))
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
        parts=counts, engine="reference", ventilation="severe",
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


@pytest.mark.parametrize("setting", ["severe", "mild"])
def test_a_strut_starts_above_the_limit_and_keeps_its_state_between_the_limits(setting):
    """Check 5: up and down in the load. The start and the return are at the limits, to one
    step."""
    flight = _Flight(_rule(setting))
    natural, closure = (float(v[0]) for v in start_limits(np.array([FROUDE]),
                                                          np.array([SIGMA_V])))
    start = natural if setting == "mild" else closure
    back = closure if setting == "mild" else float(late_return(np.array([FROUDE]))[0])
    assert back < start
    for load in (0.0, 0.98 * start):
        air, lines = flight.step(strut_0=-load)
        assert air is None and not lines and flight.of("strut_0").air == 0.0
    assert flight.of("strut_0").load_ratio == pytest.approx(0.98, abs=0.005)
    _, lines = flight.step(strut_0=-1.02 * start)
    assert [line.kind for line in lines] == [VENTILATION_STARTED_KIND]
    # The change: 2 or 7 chords of travel, a straight line; the air is on the side of the suction.
    chords = {"severe": 2.0, "mild": 7.0}[setting]
    share = SPEED_MS * 0.004 / (chords * CHORD_M)
    assert flight.of("strut_0").air == pytest.approx(-share)
    for _ in range(math.ceil(1.0 / share)):
        air, _ = flight.step(strut_0=-0.5 * (start + back), margin=-1.0)
    assert flight.of("strut_0").air == -1.0 and air is not None
    assert set(air.air) == {0.0, -1.0}
    _, lines = flight.step(strut_0=-1.02 * back, margin=-1.0)
    assert not lines
    _, lines = flight.step(strut_0=-0.98 * back)
    assert [line.kind for line in lines] == [VENTILATION_ENDED_KIND]
    for _ in range(math.ceil(1.0 / share) + 1):
        flight.step(strut_0=0.0)
    assert flight.of("strut_0").air == 0.0
    # The step after the last air puts the corrections of the flow back to 0; then no input.
    flight.step(strut_0=0.0)
    assert flight.step(strut_0=0.0)[0] is None


def test_auto_is_severe_in_a_sea_and_mild_in_calm_water():
    natural, closure = (float(v[0]) for v in start_limits(np.array([FROUDE]),
                                                          np.array([SIGMA_V])))
    load = 0.5 * (natural + closure)
    calm, sea = _Flight(_rule("auto")), _Flight(_rule("auto"))
    assert not calm.step(strut_0=load)[1]
    assert sea.step(strut_0=load, in_sea=True)[1]


@pytest.mark.parametrize("sea_first", [True, False])
def test_auto_keeps_its_setting_while_a_unit_has_air(sea_first):
    """The end or the start of a sea with air on a strut: the wet face, the time of the change and
    the limit of the return stay until no unit has air. Then the next start has the new setting."""
    flight = _Flight(_rule("auto"))
    rule = flight.rule
    setting = "severe" if sea_first else "mild"
    other = "mild" if sea_first else "severe"
    share = SPEED_MS * rule.dt_s / ({"severe": 2.0, "mild": 7.0}[setting] * CHORD_M)
    flight.step(in_sea=sea_first, strut_0=0.8, margin=-1.0)
    before, _ = flight.step(in_sea=sea_first, strut_0=0.8, margin=-1.0)
    after, lines = flight.step(in_sea=not sea_first, strut_0=0.8, margin=-1.0)
    assert before is not None and after is not None and not lines
    assert after.faces is before.faces is rule._faces[setting]
    assert flight.of("strut_0").air == pytest.approx(3.0 * share)
    # The strut returns at the limit of its setting, and keeps the setting until it is wet.
    natural, closure = (float(v[0]) for v in start_limits(np.array([FROUDE]),
                                                          np.array([SIGMA_V])))
    back = {"severe": float(late_return(np.array([FROUDE]))[0]), "mild": closure}[setting]
    assert not flight.step(in_sea=not sea_first, strut_0=1.02 * back, margin=-1.0)[1]
    assert len(flight.step(in_sea=not sea_first, strut_0=0.98 * back, margin=-1.0)[1]) == 1
    while flight.of("strut_0").air > 0.0:
        air, _ = flight.step(in_sea=not sea_first, margin=-1.0)
        assert air is not None and (not flight.of("strut_0").air
                                    or air.faces is rule._faces[setting])
    flight.step(in_sea=not sea_first)
    limit = {"severe": closure, "mild": natural}[other]
    assert not flight.step(in_sea=not sea_first, strut_0=0.98 * limit)[1]
    lines = flight.step(in_sea=not sea_first, strut_0=1.02 * limit)[1]
    assert len(lines) == 1 and f"the {other} limit" in lines[0].text


def _ventilate(flight: _Flight, steps: int = 30, **load: Any) -> list[Any]:
    lines: list[Any] = []
    for _ in range(steps):
        lines += flight.step(**load)[1]
    return lines


def test_severe_gives_the_air_of_a_strut_to_both_halves_with_no_test_of_their_load():
    flight = _Flight(_rule("severe"))
    load: dict[str, Any] = {"strut_0": 0.5, "foil_port_half": 0.05, "foil_starboard_half": 0.05}
    lines = _ventilate(flight, **load)
    assert [line.subject[0] for line in lines] == ["strut_0", "foil port half",
                                                   "foil starboard half"]
    assert flight.of("foil port half").path == "strut"
    # The strut returns: the foil is 3 chords deep, so it returns too.
    lines = _ventilate(flight, 1, **{**load, "strut_0": 0.0})
    assert [line.kind for line in lines] == [VENTILATION_ENDED_KIND] * 3


def test_a_strut_whose_lower_end_is_wet_gives_no_air():
    flight = _Flight(_rule("severe"))
    for _ in range(30):
        flight.step(strut_0=0.5, foil_port_half=0.3, margin=-0.1)
    assert flight.of("strut_0").air == 1.0 and flight.of("foil port half").air == 0.0


def test_mild_gives_the_air_to_the_half_on_the_side_of_the_strut_above_its_limit():
    rule = _rule("mild")
    sides = {rule.names[f.foil]: f.side for f in rule._feeds}
    near = next(name for name, side in sides.items() if side > 0).replace(" ", "_")
    high: dict[str, Any] = {"foil_port_half": 0.8, "foil_starboard_half": 0.8}
    lines = _ventilate(_Flight(rule), 60, strut_0=0.8, **high)
    assert [line.subject[0].replace(" ", "_") for line in lines] == ["strut_0", near]
    lines = _ventilate(_Flight(rule), 60, strut_0=0.8, foil_port_half=0.2, foil_starboard_half=0.2)
    assert [line.subject[0] for line in lines] == ["strut_0"]


def test_mild_a_choked_foil_stays_wet_until_the_strut_starts_again():
    flight = _Flight(_rule("mild"))
    load: dict[str, Any] = {"strut_0": 0.8, "foil_port_half": 0.8, "foil_starboard_half": 0.8}
    assert len(_ventilate(flight, 60, **load)) == 2
    # A drag that is large enough closes the foil cavity.
    lines = flight.step(drag_n=2000.0, **load)[1]
    assert [line.kind for line in lines] == [VENTILATION_ENDED_KIND] and "choked" in lines[0].text
    assert not _ventilate(flight, 60, **load)
    _ventilate(flight, 60)  # the strut returns, and then all starts again
    assert len(_ventilate(flight, 60, **load)) == 2


@pytest.mark.parametrize("setting", ["severe", "mild"])
def test_a_tip_near_the_surface_starts_and_returns(setting):
    """The path of a tip is less than 0.2 chord. `"severe"` keeps the cavity to 2 chords."""
    flight = _Flight(_rule(setting, ()))
    tips: dict[str, Any] = {"foil_port_half": 0.9, "foil_starboard_half": 0.9}
    # The leading edge is 0.3 m under the body origin: at the height h it is at 0.3 - h.
    assert not flight.step(height_m=DEPTH_M - 0.022, **tips)[1]
    assert len(flight.step(height_m=DEPTH_M - 0.018, **tips)[1]) == 2
    lines = flight.step(height_m=DEPTH_M - 0.05, **tips)[1]
    assert len(lines) == (2 if setting == "mild" else 0)
    if setting == "severe":
        assert not flight.step(height_m=DEPTH_M - 0.19, **tips)[1]
        assert len(flight.step(height_m=DEPTH_M - 0.21, **tips)[1]) == 2


def test_a_strut_out_of_the_water_has_no_air():
    flight = _Flight(_rule("severe"))
    _ventilate(flight, 10, strut_0=0.6)
    assert flight.of("strut_0").air > 0.0
    flight.step(height_m=1.0, strut_0=0.6)
    assert flight.of("strut_0").air == 0.0


def test_a_state_is_not_written_by_a_step():
    flight = _Flight(_rule("severe"))
    before: AirState = flight.state
    flight.step(strut_0=0.6)
    assert not before.on.any() and not before.amount.any()


def test_the_default_is_off_with_no_trace_in_the_document_and_the_flow_id():
    """A document with no `ventilation` (each file made before the model) is a solve with no
    ventilation, with the flow id that it had. Each other value has a flow id of its own."""
    base = boat_solve()
    assert base.ventilation == "off" and "ventilation" not in to_document(base)
    assert base.with_(ventilation="off").flow_id == base.flow_id
    assert from_document(to_document(base)).ventilation == "off"
    others = [base.with_(ventilation=setting) for setting in ("auto", "severe", "mild")]
    assert len({base.flow_id, *(solve.flow_id for solve in others)}) == 4
    for solve in others:
        assert to_document(solve)["ventilation"] == solve.ventilation
        assert from_document(to_document(solve)) == solve
        assert solve.mesh_id == base.mesh_id
    with pytest.raises(hs.InvalidDefinition, match="ventilation"):
        base.with_(ventilation="full")


def test_a_build_with_no_load_law_refuses_a_given_setting():
    craft = _craft((0.0,))
    solve = hs.Solve(dt_s=0.004, reference_speed_ms=SPEED_MS, speed_range_ms=(5.0, 7.0),
                     step_ratio_limits=(0.1, 10.0), engine="reference", free_surface="image")
    mesh = hs.mesh(craft, solve)
    lay = layout(craft, mesh)
    assert flight_air(craft, mesh, lay, solve) is None
    assert flight_air(craft, mesh, lay, solve.with_(ventilation="auto")) is None
    with pytest.raises(hs.InvalidDefinition, match="section tables"):
        flight_air(craft, mesh, lay, solve.with_(ventilation="mild"))


HEIGHT_M = 0.15
"""The height of the reference boat at which its struts go through the surface."""


def _flown(setting: str, sway_ms: float, steps: int = 40, *, base: hs.Solve | None = None,
           engine: Literal["warp", "reference"] = "warp") -> tuple[Any, Any, list[Any]]:
    """The reference boat with all velocities held, its struts through the surface, `sway_ms` from
    the first step. `base`: the solve before its surface, tables and `setting` (None:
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
    _, _, on = _flown("mild", 0.0, 6)
    assert _forces(off) == _forces(on)
    assert not off[-1].ventilation and on[-1].ventilation
    assert all(unit.air == 0.0 and unit.load_ratio < 1.0 for unit in on[-1].ventilation.values())


@pytest.mark.gpu
def test_a_flight_with_a_large_slip_loses_its_side_force():
    setup, state, out = _flown("severe", 1.5)
    lines = [line for o in out for line in o.health_lines if line.kind == VENTILATION_STARTED_KIND]
    assert lines and all(o.stepped for o in out)
    ends = {name: unit for name, unit in out[-1].ventilation.items() if abs(unit.air) == 1.0}
    assert ends
    _, _, wet = _flown("off", 1.5)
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
    of the points above the sea have these words with `"off"`, and not with a ventilation rule."""
    sea = hs.Sea.jonswap(significant_height_m=0.2, peak_period_s=2.0, from_deg=0.0, seed=1)
    for setting, words in (("off", True), ("severe", False)):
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
    """`"auto"`, a sea of 1 mm that ends while all units have air: the step after the end changes
    the side force no more than 5 % (with the setting changed at once: -102 N to -880 N)."""
    setup, state, _ = _flown("auto", 1.5, 1)
    command = Command(dict.fromkeys(setup.craft.controls(), 0.0), setup.sim._state_ids)
    sea = hs.Sea.jonswap(significant_height_m=0.001, peak_period_s=3.0, from_deg=60.0, seed=1)
    out = [setup.sim.advance(state, command, sea=sea if k < 60 else None) for k in range(63)]
    assert all(abs(unit.air) == 1.0 for unit in out[59].ventilation.values())
    side = [float(np.sum(o.strip_force_n[:, 1])) for o in out[59:]]
    print("side force", [round(value, 1) for value in side])
    assert max(abs(value - side[0]) for value in side) <= 0.05 * abs(side[0])


class _Stopped(Fault):
    """The seam of an engine whose `step` (the wet flow of a flight) raises."""

    def step(self, state: Any, nu: Any, angles: Any, water: Any) -> Any:
        raise KeyboardInterrupt


def _with_engine(state: Any, engine: Any) -> None:
    state._context = replace(state._context, engine=engine)


@pytest.mark.gpu
def test_an_error_in_the_wet_step_gives_a_fault():
    """The main flow has made the step and the body has not: the state must not fly on."""
    setup, state, out = _flown("severe", 1.5, 20)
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
    setup, state, _ = _flown("severe", 1.5, 20)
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
def test_the_change_to_the_straight_wake_ends_the_ventilation_with_a_line():
    setup, state, out = _flown("severe", 1.5, 20,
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
    """The coarse reference boat, 25 steps: each unit starts; the same air and the same lines."""
    flights = [_flown("severe", 1.5, 25, base=coarse_boat_solve("image"), engine=engine)[2]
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
    assert all(unit.air != 0.0 for unit in flights[1][-1].ventilation.values())
