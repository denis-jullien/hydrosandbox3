# tests/case/test_element_loads.py
"""`result.loads.element(part, element_name)` (design 6.4; ruling W7 of the stage 3 plan): the
loads of the strips of an element. The one element of a typed part gives the loads of the part,
the same record. An element that covers a part of the span gives the sum of its strips: the
force and the moment of the lattice, and with section tables the section drag of the strips.
On the reference engine (fp64).

The values that the tests compare with do not come from the code under test: the segment forces
and the ring forces of the solver (`captive_solve`, `reference.step.step`), the strips of an
element from the node `eta` of the lattice, the share rule of a chordwise segment and the moment
arms are written here."""

import dataclasses
from functools import cache
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest
from helpers import BODY_PART

import hydrosandbox as hs
from hydrosandbox.case.result import element_strips
from hydrosandbox.definition.typed_shape import TypedShape
from hydrosandbox.errors import InvalidGeometry, UnknownKeys
from hydrosandbox.mesh.lattice import SAME_ETA
from hydrosandbox.sim.simulator import captive_solve, largest_span_m
from hydrosandbox.solver.reference.step import FlowState, StepInput, StepOutput, step

AF = hs.Airfoil.naca4("0012")
# "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
PLAN = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                engine="reference", free_surface="none")
MOTION = hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: 0.2})
NU = np.array([6.0, 0.0, 0.2, 0.0, 0.0, 0.0])
TABLES = hs.read_section_tables(Path(__file__).resolve().parents[1] / "data" / "tables" / "boat")
ROUND_OFF = 1e-12
"""The sum of the element loads against the part load, and a load against its sum by hand:
the two sums add the same fp64 terms in another order (round-off only)."""
BREAK = 0.3


class _TwoElements(TypedShape):
    """A typed shape with the elements "inboard" (eta 0 to 0.3) and "outboard" (0.3 to 1) and
    a break at 0.3: no typed kind of the package has breaks."""

    @property
    def elements(self):
        return (hs.Element("inboard", 0.0, BREAK), hs.Element("outboard", BREAK, 1.0))

    @property
    def breaks(self):
        return (hs.Break(BREAK, "inboard", "outboard"),)


def _wing(broken=False):
    wing = hs.Foil("wing", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.1, AF)
                                          for y_m in (-0.3, 0.3)))
    if broken:
        vars(wing)["shape"] = _TwoElements(wing.sections, wing.shape.owner, wing.declared_at,
                                           name=wing.name)
    return wing


@cache
def _sim(broken=False, tables=False):
    wing = _wing(broken)
    craft = hs.Craft("wing", [wing], body=BODY_PART)
    solve = PLAN.with_(tables=TABLES) if tables else PLAN
    return wing, hs.build(craft, hs.mesh(craft, solve), solve)


@cache
def _result(broken=False, tables=False):
    wing, sim = _sim(broken, tables)
    return wing, sim.captive(MOTION)


def _strips_of(sim: hs.Simulator, part: Any, low: float, high: float) -> np.ndarray:
    """The strips (index in the layout) whose two node lines are inside `[low, high]`: from the
    node `eta` of the lattice of the part, not from the code under test."""
    eta = sim.mesh.of(part).eta
    inside = (eta[:-1] >= low) & (eta[1:] <= high)
    first = int(np.flatnonzero(sim.layout.strip_part == sim.layout.part_names.index(part.name))[0])
    return first + np.flatnonzero(inside)


def _by_hand(sim: hs.Simulator, strips: np.ndarray, out: Any, geometry: Any) -> np.ndarray:
    """The wrench (6,) of the lattice loads of `strips` about the body origin, by hand: a segment
    gives all its force to its strip, or half to each of its two strips when it is a chordwise
    segment between two strips; it acts at the middle of the segment. The unsteady force of a
    ring acts at its collocation point."""
    lay = sim.layout
    force = np.asarray(out.segment_force_n)
    middle = 0.5 * (geometry.seg_start + geometry.seg_end)
    shared = lay.seg_strip_other >= 0
    weight = (np.isin(lay.seg_strip, strips).astype(float)
              + np.isin(lay.seg_strip_other, strips).astype(float)) * np.where(shared, 0.5, 1.0)
    ring = np.isin(lay.ring_strip, strips).astype(float)
    unsteady = np.asarray(out.ring_unsteady_n)
    total = weight @ force + ring @ unsteady
    moment = weight @ np.cross(middle, force) + ring @ np.cross(geometry.collocation, unsteady)
    return np.concatenate((total, moment))


def _close(found: np.ndarray, expected: np.ndarray) -> None:
    """Force and moment each within `ROUND_OFF` of the size of the expected vector."""
    for part in (slice(0, 3), slice(3, 6)):
        scale = float(np.linalg.norm(expected[part]))
        assert scale > 0.0
        assert float(np.max(np.abs(found[part] - expected[part]))) <= ROUND_OFF * scale, (
            found, expected)


def test_the_one_element_of_a_typed_part_gives_the_loads_of_the_part_bit_for_bit():
    wing, out = _result()
    (element,) = wing.shape.elements
    assert element == hs.Element("wing", 0.0, 1.0)
    loads = out.loads.element(wing, "wing")
    part = out.loads.of(wing)
    assert loads is part                                          # the same record
    for name in ("wrench_body", "strip_force_n", "viscous_wrench_body", "strip_drag_n"):
        assert np.asarray(getattr(loads, name)).tobytes() == np.asarray(getattr(part, name)).tobytes()


def test_an_unknown_part_or_element_is_refused_with_the_nearest_name():
    wing, out = _result()
    with pytest.raises(UnknownKeys, match="loads.element: no loads of the part 'wings'; did you mean wing?"):
        out.loads.element(dataclasses.replace(wing, name="wings"), "wing")
    with pytest.raises(UnknownKeys, match="the part 'wing' has no element 'wig'; did you mean wing?"):
        out.loads.element(wing, "wig")
    # The part is an object, as for `loads.of` (review M7 of the final review): a text is refused.
    with pytest.raises(UnknownKeys, match=r"loads.element: give the part object \(craft.part\('wing'\)\)"):
        out.loads.element(cast(Any, "wing"), "wing")
    other = dataclasses.replace(wing, sections=tuple(
        dataclasses.replace(s, chord_m=s.chord_m + 0.01) for s in wing.sections))
    with pytest.raises(UnknownKeys, match="same name, other definition"):
        out.loads.element(other, "wing")
    # A part with two elements: the names of its elements in the error.
    broken, two = _result(broken=True)
    with pytest.raises(UnknownKeys, match="the part 'wing' has no element 'inbord'; did you mean "
                                          "inboard[?]. Its elements are inboard, outboard"):
        two.loads.element(broken, "inbord")


def test_an_element_that_covers_a_part_of_the_span_gives_the_loads_of_its_strips():
    # Stage 2 refused this element ("the engines give the force of each strip but not its
    # moment"); ruling W7: both engines give the moment of each strip.
    wing, out = _result(broken=True)
    _, sim = _sim(broken=True)
    assert [item.name for item in wing.shape.elements] == ["inboard", "outboard"]
    part = out.loads.of(wing)
    inboard, outboard = out.loads.element(wing, "inboard"), out.loads.element(wing, "outboard")
    assert isinstance(inboard, type(part)) and inboard.part is part.part
    # The strips of each element by the node eta: each strip is in one element, none crosses
    # the break.
    eta = sim.mesh.of(wing).eta
    assert BREAK in eta
    low, high = _strips_of(sim, wing, 0.0, BREAK), _strips_of(sim, wing, BREAK, 1.0)
    assert len(low) + len(high) == len(eta) - 1 and len(low) > 0 and len(high) > 0
    assert inboard.strip_force_n.tobytes() == part.strip_force_n[low].tobytes()
    assert outboard.strip_force_n.tobytes() == part.strip_force_n[high].tobytes()
    # Each element has a load, the two differ, and their sum is the load of the part.
    for item in (inboard, outboard):
        assert np.linalg.norm(item.wrench_body[:3]) > 1.0
    assert np.abs(inboard.wrench_body - outboard.wrench_body).max() > 1.0
    _close(inboard.wrench_body + outboard.wrench_body, part.wrench_body)
    # With no section tables the viscous terms are zero.
    assert not np.any(inboard.viscous_wrench_body) and not np.any(inboard.strip_drag_n)
    assert inboard.strip_drag_n.shape == (len(low), 3)


def test_the_strip_arrays_of_a_part_record_stay_read_only_after_pickle_and_copy():
    # Review M2 of Task 5: the arrays of `_strips` came back writable after pickle or copy.
    import copy
    import pickle

    wing, out = _result(broken=True)
    part = out.loads.of(wing)
    for back in (pickle.loads(pickle.dumps(part)), copy.deepcopy(part), copy.copy(part)):
        strips = back._strips
        assert strips is not None and strips.moment_nm is not None
        arrays = [strips.moment_nm, strips.rows, *(item.strips for item in strips.elements)]
        assert all(not array.flags.writeable for array in arrays)
        assert back.wrench_body.tobytes() == part.wrench_body.tobytes()
        assert strips.moment_nm.tobytes() == part._strips.moment_nm.tobytes()  # type: ignore[union-attr]
    for name in ("inboard", "outboard"):
        again = pickle.loads(pickle.dumps(out)).loads.element(wing, name)
        assert again.wrench_body.tobytes() == out.loads.element(wing, name).wrench_body.tobytes()


def test_an_element_load_is_the_sum_of_the_segments_and_rings_of_its_strips_by_hand():
    # The segment forces of the solver, the strips of the element from the node eta, the share
    # of a chordwise segment and the moment arms of this file: a wrong map of the strips or a
    # wrong arm fails.
    wing, out = _result(broken=True)
    _, sim = _sim(broken=True)
    lay = sim.layout
    solved = captive_solve(lay, sim.solve, NU, {}, largest_span_m(lay))
    for name, (low, high) in {"inboard": (0.0, BREAK), "outboard": (BREAK, 1.0)}.items():
        expected = _by_hand(sim, _strips_of(sim, wing, low, high), solved.loads, solved.geometry)
        _close(out.loads.element(wing, name).wrench_body, expected)


def test_in_a_march_the_element_loads_have_the_unsteady_force_of_their_rings():
    # A heave that changes gives a circulation rate (the unsteady force of each ring, at its
    # collocation point). Each step: the sum of the two elements is the part, and each element
    # is its sum by hand from the steps of `reference.step.step` (the march of the engine).
    wing, sim = _sim(broken=True)
    case = hs.Prescribed({hs.flight.surge: 6.0,
                          hs.flight.heave: hs.Sine(0.2, 0.3, frequency_hz=8.0)},
                         duration_s=5 * PLAN.dt_s)
    out = sim.prescribed(case)
    assert out.time_s is not None and len(out.time_s) == 6
    part = out.loads.of(wing)
    inboard, outboard = out.loads.element(wing, "inboard"), out.loads.element(wing, "outboard")
    assert inboard.wrench_body.shape == (6, 6)
    settings = sim._engine._settings  # pyright: ignore[reportPrivateUsage, reportAttributeAccessIssue]
    state = FlowState.start(sim.layout)
    unsteady = []
    for k, time_s in enumerate(out.time_s):
        nu = np.array([6.0, 0.0, 0.2 + 0.3 * np.sin(2.0 * np.pi * 8.0 * time_s), 0.0, 0.0, 0.0])
        done = step(sim.layout, settings, state, StepInput(nu, {}, None))
        assert isinstance(done, StepOutput)
        unsteady.append(float(np.abs(done.loads.ring_unsteady_n).max()))
        _close(inboard.wrench_body[k] + outboard.wrench_body[k], part.wrench_body[k])
        for item, (low, high) in ((inboard, (0.0, BREAK)), (outboard, (BREAK, 1.0))):
            expected = _by_hand(sim, _strips_of(sim, wing, low, high), done.loads, done.geometry)
            _close(item.wrench_body[k], expected)
    assert max(unsteady) > 1.0                  # the march has an unsteady force


def test_the_section_drag_of_the_strips_is_in_the_element_loads():
    # The tables of the boat (NACA 0012). The wing has no junction: the viscous wrench of the
    # part is the section drag of its strips only, so the two elements add up to it.
    wing, out = _result(broken=True, tables=True)
    _, sim = _sim(broken=True, tables=True)
    part = out.loads.of(wing)
    point = sim.layout.geometry({}).strip_point
    total = np.zeros(6)
    for name, (low, high) in {"inboard": (0.0, BREAK), "outboard": (BREAK, 1.0)}.items():
        strips = _strips_of(sim, wing, low, high)
        item = out.loads.element(wing, name)
        assert item.strip_drag_n.tobytes() == part.strip_drag_n[strips].tobytes()
        drag = part.strip_drag_n[strips]
        expected = np.concatenate((drag.sum(axis=0), np.cross(point[strips], drag).sum(axis=0)))
        assert np.linalg.norm(expected[:3]) > 0.0
        _close(item.viscous_wrench_body, expected)
        total += item.viscous_wrench_body
    _close(total, part.viscous_wrench_body)


def test_each_strip_is_in_one_element_with_the_hard_point_rule_of_the_lattice():
    # The node eta of a lattice: tip insets at both ends, a node line on each break.
    eta = [0.01, 0.1, 0.3, 0.6, 0.8, 0.99]
    elements = (hs.Element("a", 0.0, 0.3), hs.Element("b", 0.3, 0.8), hs.Element("c", 0.8, 1.0))
    found = element_strips(elements, eta, "wing", SAME_ETA)
    assert [(item.name, item.strips.tolist()) for item in found] == [
        ("a", [0, 1]), ("b", [2, 3]), ("c", [4])]
    # The lattice takes two hard points nearer than `SAME_ETA` as one: a break 2e-16 from the
    # node line 0.3 is on that line (measured: a break at 0.4999999999999998 has the line 0.5).
    near = (hs.Element("a", 0.0, 0.3 - 2e-16), hs.Element("b", 0.3 - 2e-16, 0.8),
            hs.Element("c", 0.8, 1.0))
    assert [item.strips.tolist() for item in element_strips(near, eta, "wing", SAME_ETA)] == [
        [0, 1], [2, 3], [4]]
    # A strip that crosses a break (no node line within SAME_ETA of 0.45) is refused.
    across = (hs.Element("a", 0.0, 0.45), hs.Element("b", 0.45, 1.0))
    with pytest.raises(InvalidGeometry, match="wing: the strip 2 .* is in 0 elements, not one"):
        element_strips(across, eta, "wing", SAME_ETA)
