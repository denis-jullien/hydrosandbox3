"""The sea of one flow step on the host (spec 5.2, 5.3): the sea, the frame of the body and the
plane of the decay depth, and the water velocity of the sea at body points.

The reference step (`reference.step`) adds `water_velocity` to the onset where it adds the gust
(`walree1999` section 4.3; `martin1967` eq. 15, 17a, 52), and to the move of the wake
(`walree1999` section 5.2, "Wake roll-up effect"). The plane of each step comes from
`sea_steps`: the wave plane fitted to the sea height at the fit points, or the calm plane.

Axes: body FSD (+x forward, +y starboard, +z down). The depth is positive in the water.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.sea import Plane, Sea, SeaFrame, calm_plane, fit_plane, velocity_body
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.surface import Pose, depth

SEA_ROWS = 1024
"""The capacity of the table of rows of the Warp engine (`solver.device.sea`), set at the build
(designer; sea design 6.4 says 512: plan ruling B12, the default sea of three systems has 675
components). It is in this module, which does not import Warp, so that the simulator
(`engines.WarpEngine.SEA_ROW_LIMIT`) and a host test can read it."""

FIT_POINTS = 48
"""The most fit points of the plane (designer; the cost of the host fit). Measured
(`spike/plane_holds_results.txt` of plan B): a fit at the 224 strips of the MiniPOC with the
public `Sea.height_m` cost 1.5 ms a step, half a flow step."""


@dataclass(frozen=True, eq=False)
class SeaStep:
    """The sea of one flow step: the sea, the frame of the body at the time of the step, the
    plane of the decay depth as a pose (the wave plane or the calm plane, spec 5.3), and the
    record of the fit (None when the caller gives a plane of its own)."""

    sea: Sea
    frame: SeaFrame
    plane: Pose
    fit: Plane | None = None


@dataclass(frozen=True, eq=False)
class SeaFit:
    """What the fit of the plane of each sea step needs, made one time at the build
    (`Simulator._sea_fit`): the fit points (P, 3) in body axes and their weights (P,) of
    `fit_points`, `foil` (P,): True for a fit point of a lifting part that is not a strut (the
    points that the line of the fit points above the sea counts, `sim.sea_report`), and
    `surface`: `Solve.sea_surface` (`"plane"` or `"calm"`, spec 5.3)."""

    points: NDArray[np.float64]
    weights: NDArray[np.float64]
    foil: NDArray[np.bool_]
    surface: str


def water_velocity(step: SeaStep, points_body: NDArray[np.float64]) -> NDArray[np.float64]:
    """The water velocity of the sea at body points (..., 3), in body axes, the same shape:
    `velocity_body` with the depth `max(0, depth(step.plane, points))`. The time is
    `step.frame.time_s`. The decay depth is the depth below the plane, not less than 0 (sea
    design 5.3; at a point above the plane: designer, no source)."""
    points = np.asarray(points_body, dtype=np.float64)
    flat = points.reshape(-1, 3)
    depth_m = np.maximum(depth(step.plane, flat), 0.0)
    return velocity_body(step.sea, step.frame, flat, depth_m).reshape(points.shape)


def fit_points(layout: Layout) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The fit points of the plane (P, 3) in body axes and their weights (P,).

    The rule is of the designer (spec 11, "left to the builder"): the strip points of the
    lifting parts at the rest geometry (`layout.strip_point`: all joint and flap angles 0),
    each with the strip area `strip_chord_m * strip_width_m` as its weight. With more than
    `FIT_POINTS` strips, the strips `round(linspace(0, S - 1, FIT_POINTS))`, each one time
    (`fit_strips`)."""
    points = layout.strip_point
    weights = layout.strip_chord_m * layout.strip_width_m
    if len(points) <= FIT_POINTS:
        return points, weights
    keep = fit_strips(layout)
    return points[keep], weights[keep]


def fit_strips(layout: Layout) -> NDArray[np.int64]:
    """The strip index of each fit point of `fit_points` (P,), in the same order: each strip
    with `FIT_POINTS` strips or fewer, else the strips `round(linspace(0, S - 1, FIT_POINTS))`,
    each one time."""
    count = len(layout.strip_point)
    if count <= FIT_POINTS:
        return np.arange(count, dtype=np.int64)
    return np.unique(np.round(np.linspace(0, count - 1, FIT_POINTS)).astype(np.int64))


def sea_steps(
    sea: Sea,
    frames: Sequence[SeaFrame],
    points: NDArray[np.float64],
    weights: NDArray[np.float64],
    sea_surface: str,
) -> tuple[SeaStep, ...]:
    """One `SeaStep` for each frame: `fit_plane` for `"plane"`, `calm_plane` for `"calm"`
    (spec 5.3), with `plane = Pose(fit.z0_m, fit.down)` and `fit` the `Plane`.

    Another `sea_surface`: `ValueError` (a fault of the code: `hs.Solve` refuses it before).
    With `"plane"`, a sum of `weights` that is not above 0 is also `ValueError`: `fit_plane`
    divides by it (the weights of `fit_points` are strip areas, so it is a fault of the code)."""
    if sea_surface == "plane":
        total = float(np.sum(weights))
        if not total > 0.0:
            raise ValueError(
                f"sea_steps: the sum of the weights of the fit is {total!r}, not above 0; "
                "fit_plane divides by it (a fault of the code, not of the input)"
            )
        fits = [fit_plane(sea, frame, points, weights) for frame in frames]
    elif sea_surface == "calm":
        fits = [calm_plane(sea, frame, points) for frame in frames]
    else:
        raise ValueError(
            f"sea_steps: sea_surface={sea_surface!r} is not \"plane\" or \"calm\" (a fault of "
            "the code, not of the input)"
        )
    return tuple(SeaStep(sea, frame, Pose(fit.z0_m, fit.down), fit)
                 for frame, fit in zip(frames, fits, strict=True))
