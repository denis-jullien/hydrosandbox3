# tests/validation/test_wings.py
# The wings use `hs.mesh`: their gates pass, because the plan of each wing gives the
# `max_ring_aspect` of its widest strip and a step dt = c / (N U) (step ratio 1).
import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.validation.measure import harmonic, lift_drag
from hydrosandbox.validation.wings import elliptic, rectangular


def _ring_areas(nodes):
    first = nodes[1:, 1:] - nodes[:-1, :-1]
    second = nodes[1:, :-1] - nodes[:-1, 1:]
    return 0.5 * np.linalg.norm(np.cross(first, second), axis=-1)


ELLIPTIC_SPAN_M = 20.0 * np.pi * 0.1 / 4.0


def _layout_case(name, tip_inset):
    """A test wing, its spanwise count and the y of its end (the tip of the rectangular wing,
    0.995 of the half span for the elliptic wing)."""
    if name == "elliptic":
        made = elliptic(aspect_ratio=20.0, root_chord_m=0.1, chordwise=8, spanwise=32,
                        speed_ms=6.0, tip_inset=tip_inset)
        return made, 32, 0.995 * 0.5 * ELLIPTIC_SPAN_M
    sweep = np.pi / 4 if name == "swept" else 0.0
    made = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=8, spanwise=16, speed_ms=6.0,
                       sweep_rad=sweep, tip_inset=tip_inset)
    return made, 16, 0.3


@pytest.mark.parametrize("tip_inset", [0.25, 0.0])
@pytest.mark.parametrize("name", ["rectangular", "swept", "elliptic"])
def test_wing_has_strips_of_one_width_and_the_free_tip_width_of_the_source(name, tip_inset):
    # walree1999 §2.5 (design 19.11, item 1a): M strips of one width w = 2 y_end / (M + 2 d);
    # the outermost ring edge is d w inside the end of the wing.
    (vessel, plan), spanwise, end_m = _layout_case(name, tip_inset)
    lattice = hs.mesh(vessel, plan).of(vessel.parts.wing)
    assert lattice.collocation.shape[:2] == (spanwise, 8)
    edges = lattice.nodes[:, 0, 1]                     # y of each strip edge
    width = 2.0 * end_m / (spanwise + 2.0 * tip_inset)
    np.testing.assert_allclose(np.diff(edges), width, rtol=1e-9)
    assert edges[0] == pytest.approx(-end_m + tip_inset * width, abs=1e-12)
    assert edges[-1] == pytest.approx(end_m - tip_inset * width, abs=1e-12)
    if name == "swept":
        assert np.min(np.abs(edges)) < 1e-15           # a ring edge at y = 0
    if name == "elliptic":                             # the chord of the ellipse at each edge
        chords = lattice.nodes[:, -1, 0] - lattice.nodes[:, 0, 0]
        ellipse = 0.1 * np.sqrt(1.0 - (2.0 * edges / ELLIPTIC_SPAN_M) ** 2)
        np.testing.assert_allclose(-chords, ellipse, rtol=1e-12)


@pytest.mark.parametrize("sweep_rad", [0.0, np.pi / 4])
def test_rectangular_wing_has_the_rings_the_step_and_the_quarter_chord_line(sweep_rad):
    chord, speed = 0.1, 6.0
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=chord, chordwise=8, spanwise=16,
                               speed_ms=speed, sweep_rad=sweep_rad)
    mesh = hs.mesh(vessel, plan)
    lattice = mesh.of(vessel.parts.wing)
    assert lattice.collocation.shape[:2] == (16, 8)
    leading = lattice.nodes[:, 0]
    np.testing.assert_allclose(np.diff(leading[:, 1]), 0.6 / 16.5, rtol=1e-9)   # inset 0.25
    assert mesh.plan.dt_s == chord / (8 * speed)
    quarter = 0.75 * leading + 0.25 * lattice.nodes[:, -1]
    np.testing.assert_allclose(quarter[:, 0], -np.abs(quarter[:, 1]) * np.tan(sweep_rad),
                               atol=1e-15)
    np.testing.assert_allclose(quarter[:, 2], 0.0, atol=1e-15)


def test_camber_of_the_wing_shows_in_the_lattice():
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=8, spanwise=4,
                               speed_ms=6.0, camber_ratio=0.025)
    nodes = hs.mesh(vessel, plan).of(vessel.parts.wing).nodes
    height = -nodes[..., 2] / 0.1                      # upper side is -z
    assert np.max(height) == pytest.approx(0.025, rel=0.02)
    assert np.all(height[:, 1:-1] > 0.0)               # toward the upper side


@pytest.mark.parametrize("chordwise", [4, 8, 16, 32])
def test_flap_hinge_is_on_a_ring_edge(chordwise):
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=chordwise, spanwise=4,
                               speed_ms=6.0, flap_chord_ratio=0.25)
    lattice = hs.mesh(vessel, plan).of(vessel.parts.wing)
    assert lattice.hinge_index == 3 * chordwise // 4
    assert lattice.x_over_c[lattice.hinge_index] == pytest.approx(0.75, abs=1e-15)
    np.testing.assert_allclose(np.diff(lattice.x_over_c), 1.0 / chordwise, rtol=1e-12)
    assert np.all(lattice.flap[:, lattice.hinge_index:] == 0)
    assert np.all(lattice.flap[:, :lattice.hinge_index] == -1)


def test_elliptic_wing_has_the_area_of_the_ellipse():
    root = 0.1
    vessel, plan = elliptic(aspect_ratio=20.0, root_chord_m=root, chordwise=8, spanwise=32,
                            speed_ms=6.0)
    lattice = hs.mesh(vessel, plan).of(vessel.parts.wing)
    assert lattice.collocation.shape[:2] == (32, 8)
    nodes = lattice.nodes
    span = 20.0 * np.pi * root / 4.0
    assert np.sum(_ring_areas(nodes)) == pytest.approx(np.pi * root * span / 4.0, rel=0.01)


@pytest.mark.parametrize("tip_inset", [1.0, 3.0, -0.6])
def test_elliptic_wing_refuses_a_tip_inset_outside_0_to_1(tip_inset):
    # The part plan of the elliptic wing gets 0 (the builder makes the inset), so the builder
    # makes the check of `PartPlan` on its argument: the same text and field.
    with pytest.raises(hs.InvalidDefinition, match="tip_inset is the free tip width") as caught:
        elliptic(aspect_ratio=20.0, root_chord_m=0.1, chordwise=8, spanwise=32, speed_ms=6.0,
                 tip_inset=tip_inset)
    assert caught.value.data["field"] == "tip_inset"


def test_harmonic_recovers_amplitude_and_phase():
    frequency = 3.0
    amplitude = 0.7 * np.exp(1j * 0.4)
    time = np.arange(0.0, 2.0, 1.0 / 300.0)
    values = 5.0 + np.real(amplitude * np.exp(2j * np.pi * frequency * time)) + 0.1 * (time < 1.0)
    found = harmonic(time, values, frequency)
    assert abs(found - amplitude) < 1e-10


def test_lift_drag_of_a_force_along_minus_z_for_a_motion_along_x():
    lift, drag = lift_drag(np.array([0.0, 0.0, -12.0, 0.0, 0.0, 0.0]),
                           np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.0]))
    assert lift == pytest.approx(12.0) and drag == pytest.approx(0.0)


@pytest.mark.parametrize("time, values, frequency", [
    (np.array([]), np.array([]), 3.0),                                      # empty
    (np.arange(0.0, 0.2, 0.01), np.zeros(20), 3.0),                         # shorter than T
    (np.arange(0.0, 2.0, 0.01), np.zeros(200), 0.0),                        # frequency 0
    (np.arange(0.0, 2.0, 0.01), np.zeros(200), -3.0),                       # frequency < 0
])
def test_harmonic_refuses_a_record_it_cannot_measure(time, values, frequency):
    with pytest.raises(hs.InvalidDefinition):
        harmonic(time, values, frequency)


@pytest.mark.parametrize("velocity", [(0.0, 0.0, 0.0), (0.0, 0.0, 2.0), (-6.0, 0.0, 0.0)])
def test_lift_drag_refuses_a_velocity_with_no_forward_part(velocity):
    with pytest.raises(hs.InvalidDefinition):
        lift_drag(np.zeros(6), np.array([*velocity, 0.0, 0.0, 0.0]))
