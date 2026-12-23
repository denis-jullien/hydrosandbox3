"""Check C2 of the hull contact design: the section added mass against closed forms."""

from itertools import pairwise
from math import gamma, pi, radians, sin, tan

import numpy as np
import pytest

from hydrosandbox.hull.section import added_mass_m2


def _circle(points: int = 181) -> np.ndarray:
    t = np.linspace(pi, 0.0, points)
    return np.column_stack([np.cos(t), np.sin(t)])


def test_the_half_circle():
    """`korotkin2009` section 5.7.3: heave pi / 2, sway 2 / pi (eq. 5.36), sway to roll zero. Roll
    about the centre is zero."""
    a = added_mass_m2([_circle()])
    assert a[1, 1] == pytest.approx(pi / 2, rel=0.01)
    assert a[0, 0] == pytest.approx(2 / pi, rel=0.01)
    assert abs(a[2, 2]) < 1e-4
    assert abs(a[0, 2]) < 1e-3
    assert abs(a[0, 1]) < 1e-9


@pytest.mark.parametrize("deadrise_deg", [5.0, 20.0, 45.0, 70.0])
def test_the_wedge(deadrise_deg):
    """`faltinsen2005` eq. 9.63, draught 1 m."""
    beta = radians(deadrise_deg)
    want = (pi / sin(beta) * gamma(1.5 - beta / pi)
            / (gamma(1.0 - beta / pi) ** 2 * gamma(0.5 + beta / pi)) - 1.0) / tan(beta)
    half = 1.0 / tan(beta)
    a = added_mass_m2([[(-half, 0.0), (0.0, 1.0), (half, 0.0)]])
    assert a[1, 1] == pytest.approx(want, rel=0.01)


def test_the_flat_plate():
    """A plate of beam b on the water: rho pi b^2 / 8 (von Karman), as the wedge of 1 degree."""
    draught = tan(radians(1.0))
    a = added_mass_m2([[(-1.0, 0.0), (0.0, draught), (1.0, 0.0)]])
    assert a[1, 1] == pytest.approx(pi / 2, rel=0.02)


def test_size_axis_and_facets():
    """The mass goes with the square of the size, roll follows the axis, and a cut of an edge in
    small facets changes nothing."""
    box = np.array([(-1.0, 0.0), (-0.8, 0.7), (0.9, 0.9), (1.0, 0.0)])
    a = added_mass_m2([box])
    assert added_mass_m2([0.1 * box]) == pytest.approx(
        a * np.array([[1e-2, 1e-2, 1e-3], [1e-2, 1e-2, 1e-3], [1e-3, 1e-3, 1e-4]]), rel=1e-9)
    moved = added_mass_m2([box + (0.5, 0.0)])
    assert moved[2, 2] == pytest.approx(a[2, 2] + 2 * 0.5 * a[1, 2] + 0.25 * a[1, 1], rel=1e-9)
    fine = np.concatenate([np.linspace(p, q, 13)[:-1] for p, q in pairwise(box)]
                          + [box[-1:]])
    assert added_mass_m2([fine]) == pytest.approx(a, rel=1e-9)
    assert np.all(np.linalg.eigvalsh(a) > 0.0)
