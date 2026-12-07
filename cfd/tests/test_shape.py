"""The shared section shape: the CFD points are the points of the table maker."""

from pathlib import Path

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import numpy as np
import pytest
from hydrosandbox_cfd.shape import flap_shape, hinge_point, section_points, trailing_edge_gap

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def front(tmp_path_factory):
    """The front airfoil of the MiniPOC and the hinge of its table job."""
    loaded = hs.load(str(ROOT / "vessels/minipoc/minipoc.py"))
    store = hs.store.Store(tmp_path_factory.mktemp("store"))
    assert loaded.solve is not None
    jobs = hs.tables_needed(loaded.craft, loaded.solve, store=store)
    job = next(j for j in jobs if j.hinge_x_over_c is not None)
    return job.airfoil, job.hinge_x_over_c


@pytest.fixture(scope="module")
def naca0009():
    shape = asb.Airfoil("naca0009").repanel(n_points_per_side=120)
    return hs.Airfoil.from_points("naca0009", np.asarray(shape.coordinates, float))


@pytest.mark.parametrize("flap_deg", [-2.0, 0.0, 2.0, 10.0])
def test_section_points_are_the_flap_shape_coordinates(front, flap_deg):
    airfoil, hinge = front
    flap = np.radians(flap_deg)
    expected = np.asarray(flap_shape(airfoil, hinge, flap).coordinates)
    assert np.array_equal(section_points(airfoil, hinge, flap), expected)


def test_hinge_point_is_on_the_camber_line_of_the_unturned_section(front):
    airfoil, hinge = front
    x, y = hinge_point(airfoil, hinge)
    assert (x, y) == (hinge, float(flap_shape(airfoil, hinge, 0.0).local_camber(hinge)))
    assert abs(y - 0.02125) < 1e-4


def test_a_positive_flap_moves_the_trailing_edge_down(naca0009):
    points = section_points(naca0009, 0.8, np.radians(10.0))
    assert np.mean([points[0, 1], points[-1, 1]]) < 0.0


def test_trailing_edge_gap(naca0009):
    gap = trailing_edge_gap(section_points(naca0009, None, 0.0))
    assert abs(gap - 0.00189) < 2e-5
