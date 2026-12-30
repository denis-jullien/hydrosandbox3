"""`Outputs.flap_load_of`: the moment of the water on a flap about its hinge, from the section
tables (design "The output").

The craft is the propelled boat of `tests/trim_craft.py` with its tripped tables (session fixtures
of `tests/sim/conftest.py`); the two flaps of the boat have a hinge value in the tables. The
tests that run the GPU engine have the marker `gpu`. The build notes are tested on a plate with
made tables (no engine).
"""

import copy
import dataclasses
import math

import numpy as np
import pytest
from helpers import AF, BODY_PART
from table_fixture import make_table
from trim_craft import Solved, TrimSetup, boat_craft, boat_solve

import hydrosandbox as hs
from hydrosandbox.health import HealthLine
from hydrosandbox.sim.actuators import Command
from hydrosandbox.sim.advance import FlapLoad
from hydrosandbox.sim.trim import context_of, flow_state_of
from hydrosandbox.sim.validity import HINGE_BORROWED_CELL_KIND
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.hinge import (
    HINGE_EMPTY_CELLS_KIND,
    HINGE_FREE_SETTING_KIND,
    HINGE_GAP_NOT_CHECKED_KIND,
    HINGE_LIFT_GAP_KIND,
    flap_section_moments,
    flap_tables,
    hinge_notes,
)
from hydrosandbox.solver.layout import layout

FLAP_STEP_RAD = 0.05
ENGINE_BAND = 2e-4
"""The largest difference of the two engines, relative to the largest value of the reference:
the band that `tests/solver/device/test_drag.py` uses for the section drag (the fp32 of the
circulation)."""


def _step(setup: TrimSetup, solved: Solved, flap_rad: float, steps: int = 1) -> hs.Outputs:
    """`steps` steps from the trim with both flap commands at `flap_rad`."""
    sim, trim, craft = setup.sim, solved.trim, setup.craft
    state = sim.state(trim)
    command: Command = sim.command(trim)
    for name in ("flap_port", "flap_stbd"):
        command = command.with_(craft.thing(name, hs.Flap).command, flap_rad)
    out = sim.advance(state, command)
    for _ in range(steps - 1):
        out = sim.advance(state, command)
    assert out.stepped
    return out


@pytest.mark.gpu
def test_the_flap_load_is_the_section_moment_of_the_step(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    """A test of the wiring: `advance` gives `flap_section_moments` the tables, the flap angles,
    the section drag of the step and the density. The expected value comes from the function
    under test; `tests/solver/test_hinge.py` tests the value against a formula."""
    sim, trim, craft = propelled.sim, propelled_solved.trim, propelled.craft
    lay = sim.layout
    # The same step again on a copy of the flow state: the engine is deterministic.
    engine = sim._engine  # pyright: ignore[reportPrivateUsage]
    flow = engine.copy_state(flow_state_of(trim))
    out = _step(propelled, propelled_solved, FLAP_STEP_RAD)
    wired = {s: out[s] for s in (*lay.joint_signals, *lay.flap_signals)}
    step = engine.step(flow, trim.nu, wired, Calm(None))
    tables = flap_tables(craft, lay, sim.solve)
    assert tables is not None and step.drag is not None
    assert out.strip_cl is not None and not out.strip_cl.flags.writeable
    assert np.array_equal(out.strip_cl, step.drag.strip_cl)
    angles = [out[signal] for signal in lay.flap_signals]
    want = flap_section_moments(lay, tables, step.drag, angles, sim.solve.density_kgm3)
    for index, signal in enumerate(lay.flap_signals):
        flap = craft.thing(signal.part, hs.Flap)
        load = out.flap_load_of(flap)
        assert isinstance(load, FlapLoad)
        assert load.section_nm == pytest.approx(want.flap_nm[index], rel=1e-12)
        assert load.section_nm is not None and load.section_nm < 0.0
        print(f"\n{flap.name}: angle {out[signal]:.5f} rad, section_nm {load.section_nm:.6f} N m")
    # The flap as the craft file writes it and an equal flap give the same load.
    port = craft.thing("flap_port", hs.Flap)
    assert out.flap_load_of(copy.copy(port)) == out.flap_load_of(port)


@pytest.mark.gpu
def test_a_hinge_health_line_reaches_the_outputs_of_advance(
    propelled: TrimSetup, propelled_solved: Solved, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The tables of the boat have no empty cell, so a step has no "borrowed" line. With each
    # cell marked borrowed, each strip of the two flaps reads a borrowed cell: one line for each
    # part and flap in `out.health_lines`, at the step of the call (`out.step`).
    sim, craft = propelled.sim, propelled.craft
    def borrowed_lines(out: hs.Outputs) -> list[HealthLine]:
        return [line for line in out.health_lines if line.kind == HINGE_BORROWED_CELL_KIND]
    assert borrowed_lines(_step(propelled, propelled_solved, FLAP_STEP_RAD)) == []
    tables = sim._flap_tables  # pyright: ignore[reportPrivateUsage]
    assert tables is not None
    marked = dataclasses.replace(tables, borrowed=np.ones(tables.borrowed.shape, dtype=bool))
    monkeypatch.setattr(sim, "_flap_tables", marked)
    out = _step(propelled, propelled_solved, FLAP_STEP_RAD)
    lines = borrowed_lines(out)
    print("\n" + "\n".join(line.text for line in lines))
    assert len(lines) == len(sim.layout.flap_signals) == 2
    for line, signal in zip(lines, sim.layout.flap_signals, strict=True):
        assert line.step == out.step == 0 and line.subject[1] == signal.part
        assert f"flap {signal.part}, strips " in line.text and line.text in out.health
        assert "no hinge value of its own" in line.text
    assert {signal.part for signal in sim.layout.flap_signals} == {
        craft.thing(name, hs.Flap).name for name in ("flap_port", "flap_stbd")}


@pytest.mark.gpu
def test_a_larger_flap_angle_gives_a_more_negative_moment(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    port = propelled.craft.thing("flap_port", hs.Flap)
    small = _step(propelled, propelled_solved, 0.02, steps=5)
    large = _step(propelled, propelled_solved, 0.08, steps=5)
    a, b = small.flap_load_of(port).section_nm, large.flap_load_of(port).section_nm
    print(f"\nsection_nm at {small[port.angle]:.4f} rad: {a:.6f}; at {large[port.angle]:.4f} rad: "
          f"{b:.6f} N m")
    assert a is not None and b is not None
    assert b < a < 0.0


@pytest.mark.gpu
@pytest.mark.gpu
def test_the_strip_lift_coefficient_is_that_of_the_strip_force(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    """At the trim the force of a strip of the front foil is about `0.5 rho V^2 c b c_l`, with the
    speed of the boat (the wake adds a small part to the speed of a strip)."""
    out, lay = _step(propelled, propelled_solved, 0.0), propelled.sim.layout
    assert out.strip_cl is not None
    rows = lay.strip_part == lay.part_names.index("front_foil")
    speed = np.linalg.norm(propelled_solved.trim.nu[:3])
    force = np.linalg.norm(out.strip_force_n[rows], axis=1)
    want = force / (0.5 * propelled.sim.solve.density_kgm3 * speed**2
                    * lay.strip_chord_m[rows] * lay.strip_width_m[rows])
    assert np.abs(out.strip_cl[rows]) == pytest.approx(want, rel=0.1)


def test_no_section_tables_gives_none(boat: TrimSetup, boat_solved: Solved) -> None:
    out = _step(boat, boat_solved, FLAP_STEP_RAD)
    load = out.flap_load_of(boat.craft.thing("flap_port", hs.Flap))
    assert load.section_nm is None


@pytest.mark.gpu
def test_the_lattice_value_is_in_the_flap_load(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    # The check value of the lattice: the value of the engine step, beside the section value.
    sim, trim, craft = propelled.sim, propelled_solved.trim, propelled.craft
    lay = sim.layout
    engine = sim._engine  # pyright: ignore[reportPrivateUsage]
    flow = engine.copy_state(flow_state_of(trim))
    out = _step(propelled, propelled_solved, FLAP_STEP_RAD)
    wired = {s: out[s] for s in (*lay.joint_signals, *lay.flap_signals)}
    step = engine.step(flow, trim.nu, wired, Calm(None))
    assert step.flap_moment_nm is not None
    for index, signal in enumerate(lay.flap_signals):
        load = out.flap_load_of(craft.thing(signal.part, hs.Flap))
        assert isinstance(load.lattice_nm, float)
        assert load.lattice_nm == step.flap_moment_nm[index]
        print(f"\n{signal.part}: angle {out[signal]:.5f} rad, section_nm {load.section_nm:.6f}, "
              f"lattice_nm {load.lattice_nm:.6f} N m")


@pytest.mark.gpu
def test_no_section_tables_still_gives_the_lattice_value(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    sim, trim, craft = boat.sim, boat_solved.trim, boat.craft
    lay = sim.layout
    engine = sim._engine  # pyright: ignore[reportPrivateUsage]
    flow = engine.copy_state(flow_state_of(trim))
    out = _step(boat, boat_solved, FLAP_STEP_RAD)
    wired = {s: out[s] for s in (*lay.joint_signals, *lay.flap_signals)}
    step = engine.step(flow, trim.nu, wired, Calm(None))
    assert step.drag is None and step.flap_moment_nm is not None
    for index, signal in enumerate(lay.flap_signals):
        load = out.flap_load_of(craft.thing(signal.part, hs.Flap))
        assert load.section_nm is None
        assert load.lattice_nm == step.flap_moment_nm[index]
        assert math.isfinite(load.lattice_nm) and load.lattice_nm != 0.0


@pytest.mark.gpu
def test_other_objects_are_refused(propelled: TrimSetup, propelled_solved: Solved) -> None:
    out = _step(propelled, propelled_solved, FLAP_STEP_RAD)
    craft = propelled.craft
    port = craft.thing("flap_port", hs.Flap)
    other = [
        craft.thing("rake", hs.Joint),
        craft.part("prop", hs.Propeller),
        hs.Flap("flap_port", 0.5, limits_rad=(-0.1, 0.1)),  # same name, other definition
        hs.Flap("no_such_flap", 0.75, limits_rad=(-0.1, 0.1)),  # a flap of another craft
    ]
    for item in other:
        with pytest.raises(hs.UnknownKeys, match="flap_load_of takes a flap of the craft") as err:
            out.flap_load_of(item)  # type: ignore[arg-type]
        assert "the flaps are flap_port, flap_stbd" in str(err.value)
    # A craft with no flap: the same error, with its own words.
    step = out._step  # pyright: ignore[reportPrivateUsage]
    assert step is not None
    table = copy.copy(step.table)
    table.flap_things = ()
    bare = dataclasses.replace(out, _step=step._replace(table=table))
    with pytest.raises(hs.UnknownKeys, match="the craft has no flap"):
        bare.flap_load_of(port)
    # `joint_load_of` still refuses a flap, and names the new verb.
    with pytest.raises(hs.UnknownKeys, match="flap_load_of"):
        out.joint_load_of(port)  # type: ignore[arg-type]


@pytest.mark.gpu
def test_no_step_made_is_the_error_of_the_joint_load(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    sim, trim = propelled.sim, propelled_solved.trim
    state = sim.state(trim)
    out = sim.advance(state, sim.command(trim), outside={hs.rows.force_x: float("inf")})
    assert not out.stepped
    port = propelled.craft.thing("flap_port", hs.Flap)
    with pytest.raises(hs.UnknownKeys, match=r"no step was made: read `out.stepped`") as flap_err:
        out.flap_load_of(port)
    with pytest.raises(hs.UnknownKeys, match=r"no step was made: read `out.stepped`") as joint_err:
        out.joint_load_of(propelled.craft.thing("rake", hs.Joint))
    assert "there are no flap loads" in str(flap_err.value)
    assert "there are no joint loads" in str(joint_err.value)


@pytest.mark.gpu
def test_the_two_engines_agree(gpu: object) -> None:
    """Each engine makes two steps of its own flow state at the same velocity and flap angles. The
    host sums the moment (`TrimContext.flap_section`) of the section drag of each; the engines
    give the check value of the lattice."""
    found = []
    lattice = []
    for name in ("warp", "reference"):
        setup = boat_craft(engine=name, settings=boat_solve("tripped"))  # type: ignore[arg-type]
        sim, craft = setup.sim, setup.craft
        lay = sim.layout
        engine = sim._engine  # pyright: ignore[reportPrivateUsage]
        context = context_of(sim.trim_problem(motion=hs.STRAIGHT))
        angles = {s: 0.0 for s in (*lay.joint_signals, *lay.flap_signals)}
        angles[craft.thing("flap_port", hs.Flap).angle] = 0.04
        angles[craft.thing("flap_stbd", hs.Flap).angle] = -0.03
        nu = np.array([6.0, 0.0, 6.0 * math.sin(math.radians(2.0)), 0.0, 0.0, 0.0])
        state = engine.new_state()
        step = engine.step(state, nu, angles, Calm(None))
        step = engine.step(state, nu, angles, Calm(None))
        assert step.drag is not None
        nm, _ = context.flap_section(step.drag, angles, step.strip_wet)
        assert nm is not None and step.flap_moment_nm is not None
        found.append(np.asarray(nm))
        lattice.append(np.asarray(step.flap_moment_nm))
    warp, reference = found
    print(f"\nsection_nm: warp {warp.tolist()}, reference {reference.tolist()}")
    assert np.all(reference != 0.0)
    assert np.abs(warp - reference).max() <= ENGINE_BAND * np.abs(reference).max()
    # The check value of the lattice (design check 5) in the same band.
    warp, reference = lattice
    print(f"lattice_nm: warp {warp.tolist()}, reference {reference.tolist()}, difference "
          f"{np.abs(warp - reference).max() / np.abs(reference).max():.2e} of the largest")
    assert np.all(reference != 0.0)
    assert np.abs(warp - reference).max() <= ENGINE_BAND * np.abs(reference).max()


# The build notes


def _plate(gap: float, transition: str = "tripped", empty: int = 0):
    """A foil of span 1 m and chord 0.1 m with one flap, and a solve with a made table whose lift
    gap is `gap` and with `empty` empty cells (the count only; the arrays have no hole)."""
    sections = (hs.Section((0.025, -0.5, 0.0), 0.1, AF), hs.Section((0.025, 0.5, 0.0), 0.1, AF))
    foil = hs.Foil("plate", sections=sections, flaps=(hs.Flap("flap", 0.75, limits_rad=(-0.2, 0.2)),))
    craft = hs.Craft("plate", [foil], body=BODY_PART)
    table = dataclasses.replace(make_table(hinge=0.75, airfoil=AF), ch_cl_gap=gap, ch_empty=empty)
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.1 / 24.0, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    tables=(table,), transition=transition, free_surface="none")  # type: ignore[arg-type]
    return craft, layout(craft, hs.mesh_unchecked(craft, plan)), plan


def _subject(plan: hs.Solve) -> tuple[str, ...]:
    """The subject of a note of the table of `_plate`: the part, the name and the section."""
    assert isinstance(plan.tables, tuple)
    table = plan.tables[0]
    return ("plate", table.name, table.section)


def test_a_large_lift_gap_gives_a_build_note() -> None:
    craft, lay, plan = _plate(0.2)
    notes = hinge_notes(craft, lay, plan)
    assert len(notes) == 1
    (note,) = notes
    assert note.kind == HINGE_LIFT_GAP_KIND and note.subject == _subject(plan)
    assert note.subject[1] == "NACA 0012" and note.number is None
    assert "part 'plate'" in note.text and "NACA 0012" in note.text and "0.2" in note.text
    assert hinge_notes(*_plate(0.05)) == ()
    assert hinge_notes(*_plate(0.10)) == ()  # the limit is "above 0.10"


def test_a_lift_gap_that_is_not_a_number_gives_a_build_note() -> None:
    craft, lay, plan = _plate(float("nan"))
    (note,) = hinge_notes(craft, lay, plan)
    assert note.kind == HINGE_GAP_NOT_CHECKED_KIND and note.subject == _subject(plan)
    assert "part 'plate'" in note.text and "NACA 0012" in note.text
    assert "not checked" in note.text


def test_a_table_with_empty_cells_gives_a_build_note() -> None:
    craft, lay, plan = _plate(0.0, empty=2)
    (note,) = hinge_notes(craft, lay, plan)
    assert isinstance(plan.tables, tuple)
    table = plan.tables[0]
    cells = table.flap_rad.size * table.re.size
    assert note.kind == HINGE_EMPTY_CELLS_KIND and note.subject == _subject(plan)
    assert note.number is None
    assert "part 'plate'" in note.text and "NACA 0012" in note.text
    assert table.section in note.text
    assert f"2 of the {cells} cells of the hinge value are empty" in note.text
    assert "nearest flap angle" in note.text
    assert hinge_notes(*_plate(0.0)) == ()
    (one,) = hinge_notes(*_plate(0.0, empty=1))
    assert f"1 of the {cells} cells of the hinge value is empty" in one.text


def test_a_free_solve_says_that_the_hinge_value_is_tripped() -> None:
    notes = hinge_notes(*_plate(0.0, "free"))
    assert len(notes) == 1
    (note,) = notes
    assert note.kind == HINGE_FREE_SETTING_KIND and note.subject == ()
    assert "free setting" in note.text and "tripped" in note.text
    assert hinge_notes(*_plate(0.0, "tripped")) == ()
    # The simulator puts the note in its build notes, with the notes of the section tables.
    setup = boat_craft(engine="reference", settings=boat_solve("free"))
    notes = setup.sim._build_notes  # pyright: ignore[reportPrivateUsage]
    free = [line for line in notes if line.kind == HINGE_FREE_SETTING_KIND]
    assert len(free) == 1 and free[0].origin == "build"
