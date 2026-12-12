"""The sea in body axes: the frame, the harmonic rows and the plane of the host.

One row of the table holds one component of the sea as seen from the body: its wave vector, its
phase and its decay rate, and the amplitudes of its velocity and height. The values of a row do
not assume the linear relation between them (spec 6.4). Source of the formulas: walree1999
eq. 4.23 to 4.25. The functions here do no check of their arguments: the engines call them.

Axes: NED for the world, body FSD (+x forward, +y starboard, +z down). The height is positive up.
"""

from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.sea.sea import Sea
from hydrosandbox.sea.spectrum import G_MS2

ROW_VALUES = 12
# One row: the wave vector in body axes (3, rad/m); the phase at the body origin (1, rad, in
# [0, 2 pi)); the decay rate (1, 1/m); the velocity amplitude of the cosine in body axes
# (3, m/s); the velocity amplitude of the sine in body axes (3, m/s); the height amplitude (1, m).
# The sine amplitude is vertical and up: `R^T (0, 0, -1)` times `a w`, as NED z is down (the NED
# vertical velocity is `-a w exp(-k h) sin(psi)`, walree1999 eq. 4.23 to 4.25).
_WAVE, _PHASE, _DECAY, _COSINE, _SINE, _HEIGHT = (
    slice(0, 3),
    3,
    4,
    slice(5, 8),
    slice(8, 11),
    11,
)


class SeaFrame(NamedTuple):
    """Where the body is: the origin in NED (m), the rotation body to NED, the time (s)."""

    position_ned: NDArray[np.float64]  # (3,) the body origin, m
    rotation: NDArray[np.float64]  # (3, 3) body to NED
    time_s: float


class Plane(NamedTuple):
    """The wave plane: the local sea surface as a plane, in body axes.

    The depth below the plane is along its normal `down`, not along gravity (designer): at the
    slope angle `s` of the plane the two depths differ by `(1 - cos(s))` of the depth (0.4 % at
    0.09 rad). The decay depth of the sea is this depth, and the wave part of the free surface
    takes the normal as its vertical."""

    z0_m: float  # the depth of the body origin below the plane, m
    down: NDArray[np.float64]  # (3,) the unit normal in body axes, into the water
    miss_m: float  # the largest |sea height - plane| at the fit points, m
    height_m: NDArray[np.float64]  # (P,) the sea height at the fit points (read-only)


def rows(sea: Sea, frame: SeaFrame) -> NDArray[np.float64]:
    """The table of rows (N, ROW_VALUES) of `sea` seen from `frame` (spec 5.1, 7)."""
    turn = frame.rotation.T
    omega, chi = sea.omega_rads, sea.toward_rad
    k = omega**2 / G_MS2  # deep water
    cos_chi, sin_chi = np.cos(chi), np.sin(chi)
    x0, y0 = float(frame.position_ned[0]), float(frame.position_ned[1])
    # reduced modulo 2 pi in fp64, as the gust does today (spec 7)
    phase = np.mod(
        k * (x0 * cos_chi + y0 * sin_chi) - omega * frame.time_s + sea.phase_rad, 2.0 * math.pi
    )
    phase[phase >= 2.0 * math.pi] = 0.0
    out = np.empty((len(sea), ROW_VALUES))
    # direction of each component in body axes: R^T (cos chi, sin chi, 0)
    direction = np.column_stack((cos_chi, sin_chi, np.zeros_like(chi))) @ turn.T
    out[:, _WAVE] = k[:, None] * direction
    out[:, _PHASE] = phase
    out[:, _DECAY] = k
    speed = sea.amplitude_m * omega
    out[:, _COSINE] = speed[:, None] * direction
    out[:, _SINE] = speed[:, None] * (turn @ np.array([0.0, 0.0, -1.0]))[None, :]
    out[:, _HEIGHT] = sea.amplitude_m
    return out


def _psi(table: NDArray[np.float64], points_body: NDArray[np.float64]) -> NDArray[np.float64]:
    return points_body @ table[:, _WAVE].T + table[:, _PHASE][None, :]


def row_velocity(
    table: NDArray[np.float64], points_body: ArrayLike, depth_m: ArrayLike
) -> NDArray[np.float64]:
    """The water velocity (P, 3) in body axes at the body points (P, 3) from the rows. A depth
    below 0 is read as 0."""
    points = np.asarray(points_body, dtype=np.float64)
    depth = np.maximum(np.broadcast_to(np.asarray(depth_m, dtype=np.float64), (len(points),)), 0.0)
    psi = _psi(table, points)
    decay = np.exp(-table[None, :, _DECAY] * depth[:, None])
    return (decay * np.cos(psi)) @ table[:, _COSINE] + (decay * np.sin(psi)) @ table[:, _SINE]


def row_height(table: NDArray[np.float64], points_body: ArrayLike) -> NDArray[np.float64]:
    """The sea height (P,) at the body points (P, 3) from the rows."""
    psi = _psi(table, np.asarray(points_body, dtype=np.float64))
    return np.cos(psi) @ table[:, _HEIGHT]


def _ned(frame: SeaFrame, points_body: NDArray[np.float64]) -> NDArray[np.float64]:
    return frame.position_ned + points_body @ frame.rotation.T


def velocity_body(
    sea: Sea, frame: SeaFrame, points_body: ArrayLike, depth_m: ArrayLike
) -> NDArray[np.float64]:
    """The water velocity (P, 3) in body axes from the host function of the sea (the oracle of
    the rows)."""
    ned = _ned(frame, np.asarray(points_body, dtype=np.float64))
    return sea._velocity(ned[:, :2], depth_m, frame.time_s) @ frame.rotation


def height_at(sea: Sea, frame: SeaFrame, points_body: ArrayLike) -> NDArray[np.float64]:
    """The sea height (P,) at the body points (P, 3) from the host function of the sea."""
    ned = _ned(frame, np.asarray(points_body, dtype=np.float64))
    return sea._height(ned[:, :2], frame.time_s)


def _held(height: NDArray[np.float64]) -> NDArray[np.float64]:
    height.flags.writeable = False
    return height


def fit_plane(sea: Sea, frame: SeaFrame, points_body: ArrayLike, weights: ArrayLike) -> Plane:
    """The plane that fits the sea height at the fit points (spec 5.3; the fit is of the
    designer): the weighted least-squares solution of `level + s . (X_h - c) = eta`, with `c` the
    weighted mean of the horizontal places. `lstsq` gives the smallest slope when the points do
    not fix a slope."""
    points = np.asarray(points_body, dtype=np.float64)
    weight = np.asarray(weights, dtype=np.float64)
    eta = height_at(sea, frame, points)
    horizontal = _ned(frame, points)[:, :2]
    centre = weight @ horizontal / np.sum(weight)
    around = horizontal - centre
    design = np.column_stack((np.ones(len(points)), around))
    root = np.sqrt(weight)
    level, s_n, s_e = np.linalg.lstsq(design * root[:, None], eta * root, rcond=None)[0]
    normal = np.array([s_n, s_e, 1.0]) / math.sqrt(1.0 + s_n * s_n + s_e * s_e)
    origin = np.array([centre[0], centre[1], -level])
    miss = float(np.max(np.abs(design @ np.array([level, s_n, s_e]) - eta)))
    return Plane(
        float(normal @ (frame.position_ned - origin)),
        frame.rotation.T @ normal,
        miss,
        _held(eta),
    )


def calm_plane(sea: Sea, frame: SeaFrame, points_body: ArrayLike) -> Plane:
    """The calm plane (z = 0 in NED): `miss_m` is how far it is from the sea at the fit points."""
    eta = height_at(sea, frame, np.asarray(points_body, dtype=np.float64))
    return Plane(
        float(frame.position_ned[2]),
        frame.rotation.T @ np.array([0.0, 0.0, 1.0]),
        float(np.max(np.abs(eta))),
        _held(eta),
    )
