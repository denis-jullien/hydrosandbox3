"""The closed bodies of source panels (`solver.bodies`, pods design section 4)."""

import numpy as np
import pytest

from hydrosandbox.solver.bodies import added_mass, body_of, panel_flow


def spheroid(slender: float, count: int = 81) -> tuple[tuple[float, float], ...]:
    """Stations of a prolate spheroid of length 1 and length / diameter `slender`."""
    t = np.linspace(0.0, np.pi, count)
    return tuple((float(x), float(r)) for x, r in
                 zip((1.0 - np.cos(t)) / 2.0, np.sin(t) / (2.0 * slender), strict=True))


def lamb(slender: float) -> tuple[float, float, float]:
    """`k1`, `k2`, `k'` of a prolate spheroid (`lewandowski2004` eq. 3.15 to 3.18)."""
    e2 = 1.0 - 1.0 / slender**2
    e = np.sqrt(e2)
    log = np.log((1.0 + e) / (1.0 - e))
    a = 2.0 * (1.0 - e2) / e**3 * (log / 2.0 - e)
    b = 1.0 / e2 - (1.0 - e2) / (2.0 * e**3) * log
    turn = e2**2 * (b - a) / ((2.0 - e2) * (2.0 * e2 - (2.0 - e2) * (b - a)))
    return a / (2.0 - a), b / (2.0 - b), turn


@pytest.mark.parametrize("slender", [4.0, 6.0])
def test_the_added_mass_of_a_spheroid_is_the_exact_one(slender: float) -> None:
    body = body_of(spheroid(slender))
    matrix = added_mass(body)
    volume = np.pi / 6.0 / slender**2
    turning = volume * (0.25 + 0.25 / slender**2) / 5.0
    k1, k2, turn = lamb(slender)
    assert body.volume_m3 == pytest.approx(volume, rel=0.005)
    assert matrix[0, 0] / volume == pytest.approx(k1, rel=0.02)
    assert matrix[1, 1] / volume == pytest.approx(k2, rel=0.02)
    assert matrix[2, 2] / volume == pytest.approx(k2, rel=0.02)
    assert matrix[4, 4] / turning == pytest.approx(turn, rel=0.02)
    assert matrix[5, 5] / turning == pytest.approx(turn, rel=0.02)


def test_the_added_mass_is_symmetric_and_a_turn_about_the_axis_moves_no_water() -> None:
    matrix = added_mass(body_of(((0.0, 0.0), (0.1, 0.05), (0.6, 0.05), (1.0, 0.01))))
    scale = matrix[1, 1]
    np.testing.assert_array_equal(matrix, matrix.T)
    assert abs(matrix[3, 3]) < 1e-3 * scale * 0.05**2
    np.testing.assert_allclose(matrix[0, 1:], 0.0, atol=1e-6 * scale)
    assert np.linalg.eigvalsh(matrix[:3, :3]).min() > 0.0


def test_the_flow_of_a_panel_is_that_of_many_points() -> None:
    corners = np.array([[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.8, 0.7, 0.0], [0.1, 0.7, 0.0]]])
    points = np.array([[0.4, 0.3, 0.5], [0.4, 0.3, -0.5], [1.5, -0.4, 0.2], [30.0, 20.0, 9.0]])
    m = 400
    u, v = np.meshgrid((np.arange(m) + 0.5) / m, (np.arange(m) + 0.5) / m)
    left, right, height = 0.1 * v, 1.0 - 0.2 * v, 0.7 * v
    at = np.stack([left + u * (right - left), height, np.zeros_like(u)], axis=-1).reshape(-1, 3)
    area = ((right - left) * 0.7 / m**2).reshape(-1)
    for point, got in zip(points, panel_flow(points, corners)[:, 0], strict=True):
        away = point - at
        want = (away * (area / (4.0 * np.pi * np.linalg.norm(away, axis=1) ** 3))[:, None]).sum(0)
        np.testing.assert_allclose(got, want, atol=1e-3 * np.linalg.norm(want))


def test_the_flow_around_a_sphere_is_the_exact_one() -> None:
    body = body_of(spheroid(1.0))
    onset = np.array([-1.0, 0.1, 0.2])
    strength = body.strength(np.tile(onset, (len(body.centres), 1)))
    assert float(strength @ body.areas_m2) == pytest.approx(0.0, abs=1e-3 * body.areas_m2.sum())
    middle, radius = np.array([-0.5, 0.0, 0.0]), 0.5
    way = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.3, 0.5, 0.8], [-0.6, 0.2, 0.4]])
    way /= np.linalg.norm(way, axis=1, keepdims=True)
    points = middle + 1.5 * radius * way
    got = np.einsum("ijk,j->ik", panel_flow(points, body.corners), strength)
    # A dipole: the flow of a sphere in a uniform onset U is R^3 / (2 r^3) (U - 3 (U . e) e).
    want = (onset - 3.0 * (way @ onset)[:, None] * way) / (2.0 * 1.5**3)
    np.testing.assert_allclose(got, want, atol=0.01)
