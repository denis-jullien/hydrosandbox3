"""`Shape.chord_line` at the stations: the points on the chord line of each station of a lifting
part. Body axes: +x forward, +y starboard, +z down. The expected points come from the sections
(leading edge, chord, twist) or from `Shape.mean_surface`, not from `chord_line` itself. These
tests were in `tests/craft/test_points.py` (commit a748f60), on the named points of the deleted
craft files, then in `tests/mesh/test_station_points.py` on `station_points`."""

import math

import numpy as np

import hydrosandbox as hs

NACA0012 = hs.Airfoil.naca4("0012")


def test_the_trailing_edge_follows_the_twist():
    # A foil from port to starboard, chord 1 m, with a twist of 10 degrees at the starboard tip.
    # A positive twist moves the trailing edge toward the lower side: for a foil listed from
    # port to starboard, down (+z). The chord turns about the leading edge.
    angle = math.radians(10.0)
    foil = hs.Foil("wing", sections=(
        hs.Section((0.0, -1.0, 0.5), 1.0, NACA0012),
        hs.Section((0.0, 1.0, 0.5), 1.0, NACA0012, angle),
    ))
    le = np.array(foil.sections[-1].le_m)
    chord = foil.sections[-1].chord_m * np.array([-math.cos(angle), 0.0, math.sin(angle)])
    stations = foil.shape.stations
    np.testing.assert_allclose(foil.shape.chord_line(stations, 1.0)[-1], le + chord,
                               rtol=0.0, atol=1e-15)
    np.testing.assert_allclose(foil.shape.chord_line(stations, 0.25)[-1], le + 0.25 * chord,
                               rtol=0.0, atol=1e-15)
    np.testing.assert_array_equal(foil.shape.chord_line(stations, 0.0)[-1], le)


def test_the_points_of_a_foil_with_dihedral_are_on_its_mean_surface_at_the_mitre():
    # 10 degrees of dihedral, 3 degrees of twist at the centre, chord 0.2 m. The centre station
    # (section 1) is a mitre. The two halves have the same length, so the centre is at eta 0.5.
    # NACA 0012 has no camber: its chord line is its mean surface.
    dihedral, twist = math.radians(10.0), math.radians(3.0)
    foil = hs.Foil("wing", sections=(
        hs.Section((0.0, -math.cos(dihedral), -math.sin(dihedral)), 0.2, NACA0012),
        hs.Section((0.0, 0.0, 0.0), 0.2, NACA0012, twist),
        hs.Section((0.0, math.cos(dihedral), -math.sin(dihedral)), 0.2, NACA0012),
    ))
    stations = foil.shape.stations
    nodes, _ = foil.shape.mean_surface(np.array([0.5]), np.array([0.0, 0.25, 1.0]))
    for k, fraction in enumerate((0.0, 0.25, 1.0)):
        centre = foil.shape.chord_line(stations, fraction)[1]
        assert abs(centre[1]) < 1e-15  # on the centre plane
        np.testing.assert_allclose(centre, nodes[0, k], rtol=0.0, atol=1e-15)
    # The station rule (module docstring of hydrosandbox.definition.typed_shape) at the centre: the
    # segments are l = (0, cos d, +-sin d), so m = (0, 1, 0), u0 = (-X) x m = (0, 0, -1),
    # sigma = 1 / (m . l) = 1 / cos d, and kappa = 0 (no sweep). The chord line is
    # cos(tw) (-X) - sin(tw) sigma u0 = (-cos tw, 0, sin tw / cos d).
    chord = 0.2 * np.array([-math.cos(twist), 0.0, math.sin(twist) / math.cos(dihedral)])
    np.testing.assert_allclose(foil.shape.chord_line(stations, 1.0)[1], chord,
                               rtol=0.0, atol=1e-15)
    np.testing.assert_allclose(foil.shape.chord_line(stations, 0.25)[1], 0.25 * chord,
                               rtol=0.0, atol=1e-15)
    np.testing.assert_array_equal(foil.shape.chord_line(stations, 0.0)[2], foil.sections[2].le_m)
