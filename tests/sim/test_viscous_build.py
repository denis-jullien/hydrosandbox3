"""The match of section tables to strips, and the build notes (design 19.36, "The config")."""

import dataclasses
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from flight_craft import with_parts
from helpers import BODY_PART, USER_PLAN, user_boat
from table_fixture import make_table

import hydrosandbox as hs
from hydrosandbox.health import texts
from hydrosandbox.sim.validity import HINGE_FLAP_OUTSIDE_KIND, SECTION_FLAP_KIND
from hydrosandbox.solver.drag_tables import (
    DRAG_TABLE_LOW_CONFIDENCE_KIND,
    DRAG_TABLE_OPEN_SWEEP_KIND,
    StripTables,
    branch_of,
    read_drag,
    read_strip_drag,
    strip_tables,
)
from hydrosandbox.solver.hinge import (
    HINGE_EMPTY_CELLS_KIND,
    HINGE_GAP_NOT_CHECKED_KIND,
    HINGE_LIFT_GAP_KIND,
)
from hydrosandbox.solver.layout import layout

TABLES = Path(__file__).parents[1] / "data" / "tables"
FLAP_ANGLE_KINDS = (SECTION_FLAP_KIND, HINGE_FLAP_OUTSIDE_KIND, HINGE_LIFT_GAP_KIND,
                    HINGE_GAP_NOT_CHECKED_KIND, HINGE_EMPTY_CELLS_KIND)
"""The kinds whose words name the flap angle (`DragCheck`, `HingeCheck` and the hinge notes)."""
NACA0012 = hs.Airfoil.naca4("0012")
NACA4412 = hs.Airfoil.naca4("4412")


@pytest.fixture(scope="module")
def boat():
    vessel = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    return vessel, hs.mesh(vessel, plan)


def _solve(tables, **fields):
    """The solve of the boat with the section tables `tables` and the other `fields`."""
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), tables=tables,
                    **fields, free_surface="none")


def _tables(solve):
    """The section tables of `solve` (it has some, given by hand)."""
    assert isinstance(solve.tables, tuple)
    return solve.tables


def _viscous(folder="boat", **fields):
    return _solve(hs.read_section_tables(TABLES / folder), **fields)


def _build(boat, viscous):
    """The reference simulator of `boat` with the solve `viscous` (None: the solve of the
    mesh, no tables)."""
    vessel, mesh = boat
    solve = mesh.solve if viscous is None else viscous
    return hs.build(vessel, mesh, dataclasses.replace(solve, engine="reference"))


def _table(airfoil, hinge=None, **changes):
    table = make_table(hinge=hinge)
    return dataclasses.replace(
        table, section=hs.section_id(airfoil), name=airfoil.name, **changes
    )


def test_each_strip_has_its_tables(boat):
    vessel, mesh = boat
    lay = layout(vessel, mesh)
    viscous = _viscous()
    tables, notes = strip_tables(vessel, lay, viscous)
    assert isinstance(tables, StripTables) and isinstance(notes, tuple)
    index = {(t.name, t.hinge_x_over_c): i for i, t in enumerate(_tables(viscous))}
    front = index[("NACA 4412", 0.75)]
    plain = index[("NACA 0012", None)]
    for part in vessel.lifting_parts():
        rows = lay.strip_part == lay.part_names.index(part.name)
        want = front if part.name == "front_foil" else plain
        assert (tables.strip_table[rows] == want).all()
    assert tables.strip_table.shape == (len(lay.strip_part), 2)
    assert (tables.strip_mix >= 0).all() and (tables.strip_mix <= 1).all()
    assert tables.viscosity_m2s == 1.189e-6
    assert tables.n_flap.tolist() == [t.flap_rad.size for t in _tables(viscous)]
    assert tables.cd.shape[0] == 2 and tables.cd.shape[-1] == 33


def test_the_tables_of_a_strip_with_no_flap_come_from_the_hinged_table():
    # The flaps of the main foil of the user boat cover part of the span: the other strips use
    # the table with the hinge of the foil, read at flap 0.
    vessel = user_boat()
    mesh = hs.mesh(vessel, hs.Solve(**USER_PLAN, free_surface="none"))
    lay = layout(vessel, mesh)
    viscous = _viscous("user")
    tables, _ = strip_tables(vessel, lay, viscous)
    rows = lay.strip_part == lay.part_names.index("main_foil")
    assert (lay.strip_flap[rows] == -1).any() and (lay.strip_flap[rows] >= 0).any()
    hinged = [i for i, t in enumerate(_tables(viscous)) if t.hinge_x_over_c == 0.7]
    assert set(tables.strip_table[rows].ravel()) == set(hinged)


def test_a_strip_between_two_shapes_mixes():
    sections = (
        hs.Section((0.0, -0.4, 0.0), 0.1, NACA0012),
        hs.Section((0.0, 0.0, 0.0), 0.1, NACA4412),
        hs.Section((0.0, 0.5, 0.0), 0.1, NACA0012),
    )
    wing = hs.Foil("wing", sections=sections)
    vessel = hs.Craft("two", [wing], body=BODY_PART)
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    mesh = hs.mesh(vessel, plan)
    lay = layout(vessel, mesh)
    viscous = _solve((_table(NACA0012), _table(NACA4412)))
    tables, _ = strip_tables(vessel, lay, viscous)
    stations = wing.shape.stations
    assert stations.shape == (3,)
    for i, eta in enumerate(lay.strip_eta):
        k = min(int(np.searchsorted(stations, eta, side="right")) - 1, 1)
        mix = (eta - stations[k]) / (stations[k + 1] - stations[k])
        # table 0 is the plain shape (section 0 and 2), table 1 the cambered one (section 1)
        assert tables.strip_table[i].tolist() == ([0, 1] if k == 0 else [1, 0])
        assert tables.strip_mix[i] == pytest.approx(mix, abs=1e-12)
    assert 0.0 < tables.strip_mix.min() and tables.strip_mix.max() < 1.0


def test_read_strip_drag_mixes_the_two_tables(boat):
    vessel, mesh = boat
    lay = layout(vessel, mesh)
    tables, _ = strip_tables(vessel, lay, _viscous())
    s = len(lay.strip_part)
    cl = np.full(s, 0.4)
    speed, flap = np.full(s, 6.0), np.zeros(s)
    cd, low, high, log_re = read_strip_drag(tables, cl, speed, lay.strip_chord_m, flap)
    assert cd.shape == low.shape == high.shape == log_re.shape == (s,)
    np.testing.assert_allclose(log_re, np.log10(6.0 * lay.strip_chord_m / 1.189e-6))
    assert (cd > 0).all() and (low < 0.4).all() and (high > 0.4).all()
    # a strip with two equal tables gives the same cd for any mix
    other = dataclasses.replace(tables, strip_mix=np.full(s, 0.5))
    np.testing.assert_allclose(
        read_strip_drag(other, cl, speed, lay.strip_chord_m, flap)[0], cd, rtol=1e-14
    )
    # two different tables mix: 0.75 of the first and 0.25 of the second
    first = np.zeros((s, 2), dtype=np.int64)
    second = np.ones((s, 2), dtype=np.int64)
    one = [
        read_strip_drag(dataclasses.replace(tables, strip_table=index), cl, speed,
                        lay.strip_chord_m, flap)
        for index in (first, second)
    ]
    assert not np.allclose(one[0][0], one[1][0])
    mixed = dataclasses.replace(
        tables, strip_table=np.stack((first[:, 0], second[:, 0]), axis=1),
        strip_mix=np.full(s, 0.25),
    )
    got = read_strip_drag(mixed, cl, speed, lay.strip_chord_m, flap)
    for part in range(3):
        np.testing.assert_allclose(got[part], 0.75 * one[0][part] + 0.25 * one[1][part],
                                   rtol=1e-14)


def test_the_build_keeps_the_tables_and_adds_no_note_with_no_viscous_record(boat):
    sim = _build(boat, None)
    assert sim._strip_tables is None
    assert sim.captive({hs.flight.surge: 6.0}).health == ()


def test_the_build_makes_the_strip_tables(boat):
    sim = _build(boat, _viscous())
    assert isinstance(sim._strip_tables, StripTables)
    assert sim.id != _build(boat, None).id
    assert sim.id == _build(boat, _viscous()).id


def test_the_build_refuses_a_part_with_no_table(boat):
    only_foil = _solve(
        tuple(t for t in hs.read_section_tables(TABLES / "boat") if t.name == "NACA 4412")
    )
    with pytest.raises(hs.MissingKeys) as error:
        _build(boat, only_foil)
    text = str(error.value)
    assert "front_strut" in text and "NACA 0012" in text and "make_tables" in text
    assert hs.section_id(NACA0012) in text
    assert error.value.data["part"] == "front_strut"


def test_the_build_refuses_a_table_of_another_hinge(boat):
    tables = []
    for table in hs.read_section_tables(TABLES / "boat"):
        if table.name == "NACA 4412":
            table = dataclasses.replace(table, hinge_x_over_c=0.6)
        tables.append(table)
    with pytest.raises(hs.MissingKeys) as error:
        _build(boat, _solve(tuple(tables)))
    text = str(error.value)
    assert "front_foil" in text and "make_tables" in text and "0.75" in text


def _elevator_on_4412():
    """The reference boat with the elevator on NACA 4412, the section of the flapped front foil
    (the probe of the final review of the plan `2026-11-27-force-balance`)."""
    base = hs.reference_boat()
    elevator = base.part("elevator", hs.Foil)
    sections = tuple(dataclasses.replace(s, airfoil=NACA4412) for s in elevator.sections)
    vessel = with_parts(base, name="shared_section",
                        elevator=dataclasses.replace(elevator, sections=sections))
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    return vessel, hs.mesh(vessel, plan)


def test_a_part_with_no_flap_reads_the_hinged_table_of_its_section():
    """Ruling F11: the elevator (no flap) has the section of the front foil (a flap, hinge 0.75);
    the tables have the hinged table only. The build takes it, and the elevator drag is the
    drag of that table at flap angle 0. With `lift="factors"` the drag is read at the lift
    coefficient, so the test can find it from the circulation."""
    vessel, mesh = _elevator_on_4412()
    viscous = _viscous(lift="factors")
    sim = hs.build(vessel, mesh, dataclasses.replace(viscous, engine="reference"))
    lay = sim.layout
    hinged = next(i for i, t in enumerate(_tables(viscous)) if t.hinge_x_over_c == 0.75)
    rows = lay.strip_part == lay.part_names.index("elevator")
    tables = sim._strip_tables
    assert tables is not None and (tables.strip_table[rows] == hinged).all()
    result = sim.captive({hs.flight.surge: 6.0})
    chord, width = lay.strip_chord_m[rows], lay.strip_width_m[rows]
    cl = 2.0 * result.fields.gamma[lay.te_ring[rows]] / (6.0 * chord)
    cd, _, _ = read_drag(
        branch_of(_tables(viscous)[hinged], "tripped"), cl, np.log10(6.0 * chord / 1.189e-6),
        np.zeros_like(cl),
    )
    got = result.loads.of(vessel.part("elevator", hs.Foil)).strip_drag_n
    print(f"\nelevator section drag {got[:, 0].sum():.6f} N, cl {cl.min():.4f} to {cl.max():.4f}")
    np.testing.assert_allclose(got[:, 0], -0.5 * 1025.0 * 6.0**2 * chord * width * cd,
                               rtol=1e-12)
    assert np.abs(got[:, 1:]).max() < 1e-12
    assert not [line for line in result.health_lines if line.kind in FLAP_ANGLE_KINDS]


def test_a_flap_axis_without_0_gives_the_flap_line_to_a_strip_with_no_flap():
    """M6 of the final review: a strip with no flap reads the hinged table at flap angle 0; when
    0 is outside the flap axis the strip gets the flap line."""
    vessel, mesh = _elevator_on_4412()
    tables = tuple(
        dataclasses.replace(t, flap_rad=t.flap_rad + 0.5) if t.hinge_x_over_c else t
        for t in hs.read_section_tables(TABLES / "boat")
    )
    # `lift="lattice"`: this test checks the read of the drag flap line, not the lift. The lift
    # fit of part A refuses this flap axis (see below), so the build stays on the lattice.
    plan = dataclasses.replace(mesh.solve, tables=tables, engine="reference", lift="lattice")
    sim = hs.build(vessel, mesh, plan)
    flap = [line for line in sim.captive({hs.flight.surge: 6.0}).health_lines
            if line.kind == SECTION_FLAP_KIND]
    print("\n" + "\n".join(line.text for line in flap))
    # The value 0 deg is in the words only (decision 2 of design 19.46).
    # The subject is the part, then its strips: two strips or more (the words "strips").
    parts = {line.subject[0] for line in flap
             if "flap angle 0 deg is outside" in line.text and len(line.subject) >= 3}
    assert {"elevator", "front_foil"} <= parts


def test_the_lift_fit_refuses_a_flap_axis_without_0():
    """The lift of part A fits the flap line of a section: with fewer than two flap nodes inside
    +-5 deg it refuses the build (spec 6.1). Part B has part A in it, so the default `"coupled"`
    refuses too."""
    vessel, mesh = _elevator_on_4412()
    tables = tuple(
        dataclasses.replace(t, flap_rad=t.flap_rad + 0.5) if t.hinge_x_over_c else t
        for t in hs.read_section_tables(TABLES / "boat")
    )
    for lift in ("factors", "coupled"):
        plan = dataclasses.replace(mesh.solve, tables=tables, engine="reference", lift=lift)
        with pytest.raises(hs.InvalidDefinition, match="fewer than two flap nodes inside"):
            hs.build(vessel, mesh, plan)


def test_two_hinge_places_of_one_section_are_refused(boat):
    """Ruling F11: a part with no flap and two hinged tables of its section (two hinge places)
    is refused, and the message says what the user can do."""
    vessel, mesh = _elevator_on_4412()
    tables = list(hs.read_section_tables(TABLES / "boat"))
    hinged = next(t for t in tables if t.hinge_x_over_c == 0.75)
    tables.append(dataclasses.replace(hinged, hinge_x_over_c=0.6))
    with pytest.raises(hs.MissingKeys) as error:
        hs.build(vessel, mesh, dataclasses.replace(mesh.solve, tables=tuple(tables), engine="reference"))
    text = str(error.value)
    print("\n" + text)
    assert "elevator" in text and "two hinge places" in text and "one hinge place" in text


def _with_confidence(value):
    """The tables of the boat; the tripped confidence of the cambered section is `value` at
    one cell (flap node 3, Reynolds node 2) and 1 elsewhere."""
    out = []
    for table in hs.read_section_tables(TABLES / "boat"):
        confidence = np.ones_like(table.confidence)
        if table.hinge_x_over_c is not None:
            confidence[1, 3, 2, :] = value
        out.append(dataclasses.replace(table, confidence=confidence))
    return _solve(tuple(out))


def _confidence_notes(sim):
    return [line for line in sim._build_notes if line.kind == DRAG_TABLE_LOW_CONFIDENCE_KIND]


def test_a_low_confidence_gives_a_build_note(boat):
    viscous = _with_confidence(0.3)
    sim = _build(boat, viscous)
    notes = _confidence_notes(sim)
    assert len(notes) == 1
    note = notes[0]
    table = next(t for t in _tables(viscous) if t.hinge_x_over_c is not None)
    assert note.origin == "build" and note.number is None
    assert note.subject == ("front_foil", "NACA 4412", table.section)
    # The values of the cell are in the words only (decision 2 of design 19.46).
    line = note.text
    assert "0.3" in line
    assert f"{np.rad2deg(table.flap_rad[3]):.1f} deg" in line
    assert f"{table.re[2]:.3g}" in line
    result = sim.captive({hs.flight.surge: 6.0})
    assert tuple(line for line in result.health_lines if line.origin == "build") == (
        sim._build_notes)
    # the free setting is the other branch: its confidence is 1, so no note
    free = dataclasses.replace(_with_confidence(0.3), transition="free")
    assert not _confidence_notes(_build(boat, free))
    assert not _confidence_notes(_build(boat, _with_confidence(0.6)))


def test_the_text_of_a_result_is_that_of_the_text_function(boat):
    """Design 19.46, change 10: the text of a result is `health.texts` of its lines (the order of
    the text function, which `tests/test_health.py` proves). A reader finds the build notes by
    their origin, not by the place of a text (question 24)."""
    sim = _build(boat, _viscous())
    turn = {hs.flight.surge: 6.0, hs.flight.yaw_rate: 0.1}  # a run line: the rotation rate
    result = sim.captive(turn)
    # This line is near the definition of `Result.health` (`case/result.py`); it stays as a guard
    # of that definition. The value of this test is in the build notes below.
    assert result.health == texts(result.health_lines)
    origins = Counter(line.origin for line in result.health_lines)
    assert sim._build_notes and origins["run"] >= 1
    assert Counter(line for line in result.health_lines if line.origin == "build") == Counter(
        sim._build_notes)


def _open_sweeps(notes):
    return [note.subject for note in notes if note.kind == DRAG_TABLE_OPEN_SWEEP_KIND]


def test_an_open_branch_gives_a_build_note(boat):
    # The tables of the formula fixture start at -16 deg with the smallest lift (open low); the
    # one that stops at 10 deg is open high too.
    vessel, mesh = boat
    lay = layout(vessel, mesh)
    tables = (_table(NACA0012), _table(NACA4412, hinge=0.75))
    _, notes = strip_tables(vessel, lay, _solve(tables))
    section = hs.section_id(NACA0012)
    assert ("front_strut", "NACA 0012", section, "low") in _open_sweeps(notes)
    assert not any(subject[-1] == "high" for subject in _open_sweeps(notes))
    cut = dataclasses.replace(
        make_table(alpha_max_deg=10.0, hinge=None),
        section=section, name=NACA0012.name,
    )
    _, notes = strip_tables(vessel, lay, _solve((cut, tables[1])))
    assert ("elevator", "NACA 0012", section, "high") in _open_sweeps(notes)
    (high,) = [note for note in notes if note.kind == DRAG_TABLE_OPEN_SWEEP_KIND
               and note.subject[0] == "elevator" and note.subject[-1] == "high"]
    assert "part 'elevator'" in high.text and "open high" in high.text


def test_two_parts_with_one_section_give_two_notes(boat):
    """H5: the subject of a note of a table holds the part. Parts that share one section give
    one note each, and the subjects differ by the part only."""
    vessel, mesh = boat
    lay = layout(vessel, mesh)
    tables = (_table(NACA0012), _table(NACA4412, hinge=0.75))
    _, notes = strip_tables(vessel, lay, _solve(tables))
    shared = [subject for subject in _open_sweeps(notes)
              if subject[1:] == ("NACA 0012", hs.section_id(NACA0012), "low")]
    parts = [subject[0] for subject in shared]
    assert len(shared) >= 2 and len(set(parts)) == len(parts), shared
    assert "front_strut" in parts and "elevator" in parts


@pytest.mark.parametrize("lift", ["factors", "coupled"])
def test_a_lift_coefficient_that_is_not_a_number_gives_the_fault_line(boat, monkeypatch, lift):
    """M3 of the final review: on the reference path a lift coefficient that is not a number
    gives a drag that is not a number and the fault line of the step, not an `IndexError`."""
    vessel, mesh = boat
    tables, _ = strip_tables(vessel, layout(vessel, mesh), _viscous())
    count = len(tables.strip_mix)
    cl = np.full(count, 0.3)
    cl[[0, 5]] = np.nan
    cd, _, _, _ = read_strip_drag(tables, cl, np.full(count, 6.0), np.full(count, 0.1),
                                  np.zeros(count))
    assert np.isnan(cd[[0, 5]]).all() and np.isfinite(np.delete(cd, [0, 5])).all()
    sim = _build(boat, dataclasses.replace(_viscous(), lift=lift))
    from hydrosandbox.sim import simulator

    # Part A solves with `solve_steady`; part B solves in `captive_solve` with the right side of
    # `kinematic_normal`.
    name = "solve_steady" if lift == "factors" else "kinematic_normal"
    made = getattr(simulator, name)
    monkeypatch.setattr(
        simulator, name, lambda *args, **kwargs: np.full_like(made(*args, **kwargs), np.nan))
    result = sim.captive({hs.flight.surge: 6.0})
    print("\n" + "\n".join(result.health))
    from hydrosandbox.solver.reference.step import NOT_A_NUMBER_KIND

    faults = [line for line in result.health_lines if line.kind.fault]
    assert [(line.kind, line.subject, line.origin) for line in faults] == [
        (NOT_A_NUMBER_KIND, ("gamma",), "run")]
    assert "fault, not a number in gamma" in result.health
    assert not np.isfinite(result.total_wrench_body).any()
