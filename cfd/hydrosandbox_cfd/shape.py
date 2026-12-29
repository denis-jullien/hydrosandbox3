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


def naca_16(thickness: float, camber: float = 0.0, n: int = 200) -> NDArray[np.float64]:
    """The section of the NACA 16 series on an a = 0.8 mean line, in Selig order with a closed
    trailing edge (Kutta condition): the sections of `fine1992` and `kinnas1993`."""
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, n + 1)))
    front = 0.989665 * np.sqrt(x) - 0.23925 * x - 0.041 * x**2 - 0.5594 * x**3
    b = 1.0 - x
    thick = thickness * np.where(x < 0.5, front, 0.01 + 2.325 * b - 3.42 * b**2 + 1.46 * b**3)
    thick -= x * thick[-1]
    a, s = 0.8, np.clip(x, 1e-12, 1.0 - 1e-12)
    g = -(a**2 * (0.5 * np.log(a) - 0.25) + 0.25) / (1.0 - a)
    h = (0.5 * (1.0 - a) ** 2 * np.log(1.0 - a) - 0.25 * (1.0 - a) ** 2) / (1.0 - a) + g
    d = np.abs(a - s) + 1e-12
    mean = ((0.5 * d**2 * np.log(d) - 0.5 * (1.0 - s) ** 2 * np.log(1.0 - s)
             + 0.25 * (1.0 - s) ** 2 - 0.25 * d**2) / (1.0 - a) - s * np.log(s) + g - h * s)
    mean *= camber / mean.max()
    slope = np.gradient(mean, x, edge_order=2)
    slope[0] = slope[1]
    normal = np.stack([-slope, np.ones_like(x)], axis=1) / np.hypot(1.0, slope)[:, None]
    line = np.stack([x, mean], axis=1)
    upper, lower = line + thick[:, None] * normal, line - thick[:, None] * normal
    return np.concatenate([upper[::-1], lower[1:]])
