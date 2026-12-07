"""The shape of a flapped section: one function for two callers.

The table maker (`scripts/make_tables.py`) and the CFD tool use `flap_shape`, so that the lift,
the drag and the hinge moment of a table and of a CFD case are of one shape. A positive flap angle
moves the trailing edge toward the lower side. The tool never closes or smooths the trailing edge.
"""

import math

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs


def selig(airfoil: hs.Airfoil) -> np.ndarray:
    """Coordinates in Selig order: upper surface from the trailing edge to the leading edge, then
    the lower surface to the trailing edge."""
    upper, lower = np.array(airfoil.upper, float), np.array(airfoil.lower, float)
    return np.vstack([upper[::-1], lower[1:]])


def flap_shape(airfoil: hs.Airfoil, hinge: float | None, flap_rad: float) -> asb.Airfoil:
    """The section with the flap turned by `flap_rad` (positive: trailing edge toward the lower
    side). NeuralFoil and XFOIL both get these coordinates."""
    shape = asb.Airfoil(name=airfoil.name, coordinates=selig(airfoil))
    if hinge is not None and flap_rad != 0.0:
        shape = shape.add_control_surface(deflection=math.degrees(flap_rad), hinge_point_x=hinge)
    return shape


def hinge_point(airfoil: hs.Airfoil, hinge: float) -> tuple[float, float]:
    """The hinge point `(hinge, y)`: `y` is the camber line of the section with no flap, at the
    hinge place. It is the same for each flap angle."""
    return (hinge, float(flap_shape(airfoil, hinge, 0.0).local_camber(hinge)))


def section_points(
    airfoil: hs.Airfoil, hinge: float | None, flap_rad: float
) -> NDArray[np.float64]:
    """The points of the section in Selig order, shape `(N, 2)`: exactly the coordinates of
    `flap_shape`."""
    return np.asarray(flap_shape(airfoil, hinge, flap_rad).coordinates, dtype=np.float64)


def trailing_edge_gap(points: NDArray[np.float64]) -> float:
    """The distance between the first and the last point (the base of a blunt trailing edge)."""
    return float(np.linalg.norm(points[0] - points[-1]))
