"""The moving panel in the lattice (SiFly design 8.3, part `mesh/lattice.py`; T-10): the marks of
the panel strips, no hinge edge, the panel ends on strip edges and the pivot line."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest
from lattice_hinge import flap_wing_mesh
from panel_wing import (
    AF,
    BODY,
    CHORD_M,
    LIMITS_DEG,
    PIVOT,
    SPEED_MS,
    STRIP_M,
    WING_Y_M,
    panel_craft,
    panel_solve,
)

import hydrosandbox as hs
from hydrosandbox.mesh.gates import ring_widths_m
from hydrosandbox.mesh.lattice import MIN_WIDTH_FRACTION
from hydrosandbox.store import Store

CHORDWISE = 4


def _wing(craft: hs.Craft, solve: hs.Solve | None = None):
    """`(lattice, shape)` of the foil "wing" of `craft`."""
    made = hs.mesh_unchecked(craft, panel_solve(CHORDWISE) if solve is None else solve)
    wing = craft.part("wing", hs.Foil)
    return made.of(wing), made.shape_of(wing)


def _plain_wing(y_m=WING_Y_M, panels=()) -> hs.Craft:
    """The panel wing with the sections at `y_m` and the panels `panels` (none: no panel)."""
    sections = tuple(hs.Section((PIVOT * CHORD_M, y, 0.0), CHORD_M, AF) for y in y_m)
    return hs.Craft("plain_wing", [hs.Foil("wing", sections=sections, panels=panels)],
                    body=BODY, axes=hs.Axes.BODY)


def _strips_between(lat, start: float, end: float) -> np.ndarray:
    middle = 0.5 * (lat.eta[:-1] + lat.eta[1:])
    return np.flatnonzero((middle > start) & (middle < end))


def test_all_rings_of_the_panel_strips_are_marked():
    lat, shape = _wing(panel_craft())
    stations = shape.stations
    first = _strips_between(lat, stations[0], stations[1])
    middle = _strips_between(lat, stations[1], stations[2])
    last = _strips_between(lat, stations[2], stations[3])
    assert first.size and middle.size and last.size
    assert first.size + middle.size + last.size == lat.flap.shape[0]
    assert np.all(lat.flap[first, :] == 0)
    assert np.all(lat.flap[middle, :] == -1)
    assert np.all(lat.flap[last, :] == 1)


def test_no_hinge_edge():
    lat, _ = _wing(panel_craft())
    plain, _ = _wing(_plain_wing())
    assert lat.hinge_index == -1
    assert lat.x_over_c.tobytes() == plain.x_over_c.tobytes()


def _off_grid_wing() -> hs.Craft:
    """A straight wing whose inner sections are not on the uniform strip edges of 0.1 m: with no
    hard point there, no ring edge is on them."""
    panels = (hs.MovingPanel("panel_p", PIVOT, sections=(0, 1), limits_deg=LIMITS_DEG),
              hs.MovingPanel("panel_s", PIVOT, sections=(2, 3), limits_deg=LIMITS_DEG))
    return _plain_wing(y_m=(-1.0, -0.37, 0.41, 1.0), panels=panels)


@pytest.mark.parametrize("make", [panel_craft, _off_grid_wing])
def test_the_panel_ends_are_strip_edges(make):
    lat, shape = _wing(make())
    edges = set(lat.eta.tolist())
    assert float(shape.stations[1]) in edges
    assert float(shape.stations[2]) in edges


@pytest.mark.parametrize("make", [panel_craft, _off_grid_wing])
def test_no_tiny_strip(make):
    lat, shape = _wing(make())
    least_m = MIN_WIDTH_FRACTION * shape.mean_chord_m / CHORDWISE
    assert float(np.min(ring_widths_m(lat))) >= least_m


def _quarter(fraction: float, y_m: float) -> np.ndarray:
    """The point at `fraction` of the chord of the section at `y_m` of the flat panel wing: the
    leading edge at x = PIVOT * CHORD_M, the chord along -x."""
    return np.array([(PIVOT - fraction) * CHORD_M, y_m, 0.0])


def test_the_pivot_ends():
    lat, _ = _wing(panel_craft())
    assert lat.pivot.shape == (2, 2, 3)
    for index, (i, j) in enumerate(((0, 1), (2, 3))):
        np.testing.assert_allclose(lat.pivot[index, 0], _quarter(PIVOT, WING_Y_M[i]),
                                   rtol=0.0, atol=1e-12)
        np.testing.assert_allclose(lat.pivot[index, 1], _quarter(PIVOT, WING_Y_M[j]),
                                   rtol=0.0, atol=1e-12)
    panel = hs.MovingPanel("panel_p", 0.4, sections=(0, 1), limits_deg=LIMITS_DEG)
    other, _ = _wing(_plain_wing(panels=(panel,)))
    np.testing.assert_allclose(other.pivot[0, 0], _quarter(0.4, WING_Y_M[0]), rtol=0.0,
                               atol=1e-12)
    np.testing.assert_allclose(other.pivot[0, 1], _quarter(0.4, WING_Y_M[1]), rtol=0.0,
                               atol=1e-12)


def test_a_kept_mesh_is_not_given_for_another_pivot():
    # The pivot and the section range of a panel are in the shape layer (`part_shape_id`), so a
    # store does not give the kept mesh of one pivot for another pivot.
    store = Store()
    made = []
    for fraction in (PIVOT, 0.4):
        panel = hs.MovingPanel("panel_p", fraction, sections=(0, 1), limits_deg=LIMITS_DEG)
        craft = _plain_wing(panels=(panel,))
        wing = craft.part("wing", hs.Foil)
        made.append((hs.part_shape_id(wing),
                     hs.mesh_unchecked(craft, panel_solve(CHORDWISE), store=store).of(wing)))
    (first_id, first), (second_id, second) = made
    assert first_id != second_id
    np.testing.assert_allclose(first.pivot[0, 0], _quarter(PIVOT, WING_Y_M[0]), rtol=0.0,
                               atol=1e-12)
    np.testing.assert_allclose(second.pivot[0, 0], _quarter(0.4, WING_Y_M[0]), rtol=0.0,
                               atol=1e-12)


def test_a_part_with_no_panel_has_an_empty_pivot():
    craft, made, _ = flap_wing_mesh(4)
    lat = made.of(craft.part("wing", hs.Foil))
    # The marks of before the panel (recorded on the tree of 6fd1cdfe): hinge at chord index 3.
    assert lat.flap.tobytes() == np.tile(np.array([-1, -1, -1, 0], dtype=np.int64),
                                         (41, 1)).tobytes()
    assert lat.pivot.shape == (0, 2, 3)
    assert lat.pivot.dtype == np.float64


def test_a_panel_end_that_the_short_end_rule_leaves_out_is_refused():
    # A panel of 0.02 m at a free tip with a tip inset of 0.25 strips of 0.1 m: the short end
    # rule leaves out the inner panel end, so a strip would cross it.
    panel = hs.MovingPanel("panel_p", PIVOT, sections=(0, 1), limits_deg=LIMITS_DEG)
    craft = _plain_wing(y_m=(-1.0, -0.98, 1.0), panels=(panel,))
    # `panel_solve` with a tip inset of 0.25 (no source: a value of the test).
    aspect = STRIP_M / (CHORD_M / CHORDWISE) * (1.0 + 1e-9)
    part = hs.PartMesh(chordwise=CHORDWISE, max_ring_aspect=aspect, tip_inset=0.25,
                       least_strips=1)
    inset = hs.Solve(dt_s=CHORD_M / (CHORDWISE * SPEED_MS), reference_speed_ms=SPEED_MS,
                     speed_range_ms=(SPEED_MS * (1.0 - 1e-6), SPEED_MS * (1.0 + 1e-6)),
                     parts={"wing": part})
    with pytest.raises(hs.InvalidDefinition, match="the end of the panel 'panel_p' at section 1 "):
        _wing(craft, inset)


@pytest.mark.parametrize("bad", [np.zeros(6), np.zeros((2, 3)), np.zeros((1, 3, 3))])
def test_a_pivot_that_is_not_p_by_2_by_3_is_refused(bad):
    # The pivot array is (P, 2, 3): no reshape takes another shape in silence.
    lat, _ = _wing(panel_craft())
    with pytest.raises(ValueError, match=r"pivot has the shape .*give \(P, 2, 3\)"):
        dataclasses.replace(lat, pivot=bad)
