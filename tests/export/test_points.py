# tests/export/test_points.py
"""`hs.export.points`: the named points of each lifting part, from the geometry. `first` is
section 0 and `last` is the last section (ruling Z3 of stage 0)."""

import numpy as np
import pytest

import hydrosandbox as hs


@pytest.fixture(scope="module")
def boat():
    vessel = hs.reference_boat()
    return vessel, hs.export.points(vessel)


def test_the_first_leading_edge_of_the_rudder_is_its_section_0(boat):
    vessel, named = boat
    rudder = vessel.part("rudder")
    assert isinstance(rudder, hs.Strut)
    np.testing.assert_array_equal(named["rudder.first.le"], rudder.sections[0].le_m)


def test_the_last_trailing_edge_of_the_rudder_is_on_its_last_section(boat):
    vessel, named = boat
    rudder = vessel.part("rudder")
    assert isinstance(rudder, hs.Strut)
    last = rudder.sections[-1]
    assert last.twist_rad == 0.0  # with no twist the chord line is along -x
    le = np.array(last.le_m)
    np.testing.assert_allclose(named["rudder.last.te"], le + [-last.chord_m, 0.0, 0.0],
                               rtol=0.0, atol=1e-15)
    np.testing.assert_allclose(named["rudder.last.qc"], le + [-0.25 * last.chord_m, 0.0, 0.0],
                               rtol=0.0, atol=1e-15)


def test_the_first_leading_edge_of_the_front_foil_is_its_port_tip(boat):
    vessel, named = boat
    foil = vessel.part("front_foil")
    assert isinstance(foil, hs.Foil)
    np.testing.assert_array_equal(named["front_foil.first.le"], foil.sections[0].le_m)
    assert named["front_foil.first.le"][1] < 0.0          # the sections go from port to starboard


def test_six_names_for_each_lifting_part_and_none_for_another_part(boat):
    vessel, named = boat
    want = [f"{part.name}.{place}.{edge}" for part in vessel.lifting_parts()
            for place in ("first", "last") for edge in ("le", "te", "qc")]
    assert list(named) == want
    assert len(want) == 6 * len(vessel.lifting_parts()) == 24
    lifting = {part.name for part in vessel.lifting_parts()}
    assert {name.split(".")[0] for name in named} == lifting
    assert "prop" in vessel.part_names() and "prop" not in lifting


def test_an_array_of_the_mapping_cannot_be_written(boat):
    _, named = boat
    for name, point in named.items():
        assert point.shape == (3,), name
        with pytest.raises(ValueError, match="read-only"):
            point[0] = 1.0
