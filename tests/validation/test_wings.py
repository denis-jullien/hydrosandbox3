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


@pytest.mark.parametrize("tip_inset", [0.25, 0.0])
@pytest.mark.parametrize("sweep_rad", [0.0, np.pi / 4])
@pytest.mark.parametrize("spanwise", [8, 16, 32])
def test_rectangular_wing_has_strips_of_one_width_and_the_free_tip_width_of_the_source(spanwise, sweep_rad, tip_inset):
    # walree1999 §2.5 (design 19.11, item 1a; 19.13, item 6): M strips of one width along the
    # leading edge, the stations (d + arange(M + 1)) / (M + 2 d); the outermost ring edge is d
    # strips inside each tip. The part mesh has least_strips 1: the count is M.
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=8, spanwise=spanwise, speed_ms=6.0,
                               sweep_rad=sweep_rad, tip_inset=tip_inset)
    assert plan.part(vessel, "wing").least_strips == 1
    lattice = hs.mesh(vessel, plan).of(vessel.part("wing", hs.Foil))
    assert lattice.collocation.shape[:2] == (spanwise, 8)
    expected = (tip_inset + np.arange(spanwise + 1)) / (spanwise + 2.0 * tip_inset)
    np.testing.assert_allclose(lattice.eta, expected, rtol=0.0, atol=1e-12)
    edges = lattice.nodes[:, 0, 1]                     # y of each strip edge
    width = 0.6 / (spanwise + 2.0 * tip_inset)
    np.testing.assert_allclose(np.diff(edges), width, rtol=1e-9)
    assert edges[0] == pytest.approx(-0.3 + tip_inset * width, abs=1e-12)
    if sweep_rad:                                      # the root turns the leading edge by 90 degrees: a kink
        assert 0.5 in lattice.eta and np.min(np.abs(edges)) < 1e-15


def test_a_small_sweep_makes_no_kink_and_takes_an_odd_count():
    # 2 x 14 degrees is below KINK_RAD (30 degrees): the strips go across the root section.
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=8, spanwise=15, speed_ms=6.0,
                               sweep_rad=np.radians(14.0))
    lattice = hs.mesh(vessel, plan).of(vessel.part("wing", hs.Foil))
    np.testing.assert_allclose(lattice.eta, (0.25 + np.arange(16)) / 15.5, rtol=0.0, atol=1e-12)
    with pytest.raises(hs.InvalidDefinition, match="kink at the root.*even spanwise count, not 15"):
        rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=8, spanwise=15, speed_ms=6.0,
                    sweep_rad=np.radians(16.0))


@pytest.mark.parametrize("tip_inset", [0.25, 0.0])
def test_elliptic_wing_has_its_sections_uniform_in_angle_and_the_strips_of_the_mesher(tip_inset):
    # Design 19.13, item 6: 2 M + 1 sections, uniform in asin(2 y / b) to -+ 0.995 of the half
    # span, with the chord of the ellipse; M strips of one width along the leading edge.
    spanwise = 32
    vessel, plan = elliptic(aspect_ratio=20.0, root_chord_m=0.1, chordwise=8, spanwise=spanwise,
                            speed_ms=6.0, tip_inset=tip_inset)
    wing = vessel.part("wing", hs.Foil)
    angle = np.linspace(-np.arcsin(0.995), np.arcsin(0.995), 2 * spanwise + 1)
    y = np.array([section.le_m[1] for section in wing.sections])
    np.testing.assert_allclose(y, 0.5 * ELLIPTIC_SPAN_M * np.sin(angle), rtol=0.0, atol=1e-15)
    chords = np.array([section.chord_m for section in wing.sections])
    np.testing.assert_allclose(chords, 0.1 * np.sqrt(1.0 - (2.0 * y / ELLIPTIC_SPAN_M) ** 2), rtol=1e-15)
    assert plan.part(vessel, "wing").least_strips == spanwise
    assert plan.part(vessel, "wing").tip_inset == tip_inset
    lattice = hs.mesh(vessel, plan).of(wing)                     # the gates pass
    assert lattice.collocation.shape[:2] == (spanwise, 8)
    np.testing.assert_allclose(lattice.eta, (tip_inset + np.arange(spanwise + 1)) / (spanwise + 2.0 * tip_inset),
                               rtol=0.0, atol=1e-12)            # the first station is tip_inset * w from the end
    widths_y = np.diff(lattice.nodes[:, 0, 1])
    assert widths_y[0] < widths_y[spanwise // 2]                # narrower in y near the tips


@pytest.mark.parametrize("tip_inset", [0.0, 0.25, 0.5, 0.75])
@pytest.mark.parametrize("spanwise", [8, 16, 32])
def test_elliptic_wing_has_spanwise_strips_for_each_tip_inset(spanwise, tip_inset):
    # The strip limit is the strip width L / (M + 2 d): M strips also when d is 0.5 or more.
    vessel, plan = elliptic(aspect_ratio=20.0, root_chord_m=0.1, chordwise=8, spanwise=spanwise,
                            speed_ms=6.0, tip_inset=tip_inset)
    lattice = hs.mesh_unchecked(vessel, plan).of(vessel.part("wing", hs.Foil))
    assert lattice.collocation.shape[:2] == (spanwise, 8)
    np.testing.assert_allclose(lattice.eta, (tip_inset + np.arange(spanwise + 1)) / (spanwise + 2.0 * tip_inset),
                               rtol=0.0, atol=1e-12)


@pytest.mark.parametrize("sweep_rad", [0.0, np.pi / 4])
def test_rectangular_wing_has_the_rings_the_step_and_the_quarter_chord_line(sweep_rad):
    chord, speed = 0.1, 6.0
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=chord, chordwise=8, spanwise=16,
                               speed_ms=speed, sweep_rad=sweep_rad)
    mesh = hs.mesh(vessel, plan)
    lattice = mesh.of(vessel.part("wing", hs.Foil))
    assert lattice.collocation.shape[:2] == (16, 8)
    leading = lattice.nodes[:, 0]
    np.testing.assert_allclose(np.diff(leading[:, 1]), 0.6 / 16.5, rtol=1e-9)   # inset 0.25
    assert mesh.solve.dt_s == chord / (8 * speed)
    quarter = 0.75 * leading + 0.25 * lattice.nodes[:, -1]
    np.testing.assert_allclose(quarter[:, 0], -np.abs(quarter[:, 1]) * np.tan(sweep_rad),
                               atol=1e-15)
    np.testing.assert_allclose(quarter[:, 2], 0.0, atol=1e-15)


def test_camber_of_the_wing_shows_in_the_lattice():
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=8, spanwise=4,
                               speed_ms=6.0, camber_ratio=0.025)
    nodes = hs.mesh(vessel, plan).of(vessel.part("wing", hs.Foil)).nodes
    height = -nodes[..., 2] / 0.1                      # upper side is -z
    assert np.max(height) == pytest.approx(0.025, rel=0.02)
    assert np.all(height[:, 1:-1] > 0.0)               # toward the upper side


@pytest.mark.parametrize("chordwise", [4, 8, 16, 32])
def test_flap_hinge_is_on_a_ring_edge(chordwise):
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=chordwise, spanwise=4,
                               speed_ms=6.0, flap_chord_ratio=0.25)
    lattice = hs.mesh(vessel, plan).of(vessel.part("wing", hs.Foil))
    assert lattice.hinge_index == 3 * chordwise // 4
    assert lattice.x_over_c[lattice.hinge_index] == pytest.approx(0.75, abs=1e-15)
    np.testing.assert_allclose(np.diff(lattice.x_over_c), 1.0 / chordwise, rtol=1e-12)
    assert np.all(lattice.flap[:, lattice.hinge_index:] == 0)
    assert np.all(lattice.flap[:, :lattice.hinge_index] == -1)


def test_elliptic_wing_has_the_area_of_the_ellipse():
    root = 0.1
    vessel, plan = elliptic(aspect_ratio=20.0, root_chord_m=root, chordwise=8, spanwise=32,
                            speed_ms=6.0)
    lattice = hs.mesh(vessel, plan).of(vessel.part("wing", hs.Foil))
    assert lattice.collocation.shape[:2] == (32, 8)
    nodes = lattice.nodes
    span = 20.0 * np.pi * root / 4.0
    assert np.sum(_ring_areas(nodes)) == pytest.approx(np.pi * root * span / 4.0, rel=0.01)


@pytest.mark.parametrize("tip_inset", [1.0, 3.0, -0.6])
def test_elliptic_wing_refuses_a_tip_inset_outside_0_to_1(tip_inset):
    # The part mesh of the elliptic wing has the tip_inset of the argument: the check of `PartMesh`.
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
