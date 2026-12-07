"""Settings and shared fixtures of the tests of hydrosandbox-cfd."""

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import numpy as np
import pytest

import hydrosandbox as hs


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "openfoam: the test runs OpenFOAM (tier test-cfd-run, by hand, about 6 min)"
    )


@pytest.fixture(scope="session")
def naca0009() -> hs.Airfoil:
    """The NACA 0009 of the Toll check: blunt trailing edge, gap 0.00189 c."""
    shape = asb.Airfoil("naca0009").repanel(n_points_per_side=120)
    return hs.Airfoil.from_points("naca0009", np.asarray(shape.coordinates, float))
