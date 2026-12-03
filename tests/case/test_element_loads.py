# tests/case/test_element_loads.py
"""`result.loads.element(part, element_name)` (design 6.4, Task 6 of stage 2): the loads of
the strips of an element. The one element of a typed part gives the loads of the part, the same
record. On the reference engine."""

import dataclasses
from functools import cache
from typing import Any, cast

import numpy as np
import pytest
from helpers import BODY_PART

import hydrosandbox as hs
from hydrosandbox.definition.typed_shape import TypedShape
from hydrosandbox.errors import InvalidDefinition, UnknownKeys

AF = hs.Airfoil.naca4("0012")
PLAN = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                engine="reference")
MOTION = hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: 0.2})


class _TwoElements(TypedShape):
    """A typed shape with the elements "inboard" (eta 0 to 0.3) and "outboard" (0.3 to 1) and
    a break at 0.3: no kind of the package has breaks yet."""

    @property
    def elements(self):
        return (hs.Element("inboard", 0.0, 0.3), hs.Element("outboard", 0.3, 1.0))

    @property
    def breaks(self):
        return (hs.Break(0.3, "inboard", "outboard"),)


def _wing(broken=False):
    wing = hs.Foil("wing", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.1, AF)
                                          for y_m in (-0.3, 0.3)))
    if broken:
        vars(wing)["shape"] = _TwoElements(wing.sections, wing.shape.owner, wing.declared_at,
                                           name=wing.name)
    return wing


@cache
def _result(broken=False):
    wing = _wing(broken)
    craft = hs.Craft("wing", [wing], body=BODY_PART)
    sim = hs.build(craft, hs.mesh(craft, PLAN), PLAN)
    return wing, sim.captive(MOTION)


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


def test_an_element_that_covers_a_part_of_the_span_is_refused():
    # The engines give the force of each strip but not its moment: the wrench of the strips of
    # "inboard" (eta 0 to 0.3) is not known.
    wing, out = _result(broken=True)
    assert [item.name for item in wing.shape.elements] == ["inboard", "outboard"]
    with pytest.raises(InvalidDefinition, match="the element 'inboard' of the part 'wing' covers eta 0 to 0.3, "
                                                "a part of the span"):
        out.loads.element(wing, "inboard")
    assert dataclasses.is_dataclass(out.loads.of(wing))
