"""The record and the lines of a run in a sea (plan B and plan C of stage 6): `Result.sea` of a
march and `Outputs.sea` of a free flight come from one function (`sea_record`), and the line of
the fit points above the sea of a march and of a step from one count (`above_counts`).

This module is apart from `simulator.py` because `simulator.py` imports `advance.py`, and
`advance.py` uses these too.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.case.result import SeaRecord
from hydrosandbox.health import HealthLine, Kind, at_step
from hydrosandbox.sea import Plane, height_at
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.sea_step import SeaStep, fit_strips
from hydrosandbox.solver.surface import depth

_ABOVE_TAIL = (
    "fit points are above the local sea height and below the plane of the free surface: the "
    "plane keeps them in the water (ventilation is not modelled, stage 8)"
)

# frontier: task 7 (`scripts/validate_sea.py` imports it; no code of `src` uses it).
POINT_ABOVE_SEA = "steps {first} to {last} ({runs} runs of steps): up to {count} " + _ABOVE_TAIL
"""The form of words of before (design 19.46, change 3): the one health line of a march in a sea
with one or more steps that have fit points above the local sea height and below the plane of the
step (plan B of stage 6, task 7; one line for a march, decision of Denis, 2026-12-12). No code of
`src` makes it now: `points_above_sea` gives step lines. `first` is the first step of the first run
of such steps, `last` the last step of the last run, `runs` the count of runs and `count` the
largest count of one step. SOURCE `walree1999` section 4.3 (sea design 5.5): ventilation in head
waves "occurs when the wave amplitude equals or exceeds the foil submergence"; after the line the
loads are outside the model (stage 8). The line counts fit points on the host, the same for the two
engines (ruling B9, designer: the cost of the host check); with 48 fit points a strip between two of
them is not counted. Only with a free surface (`free_surface` not `"none"`; sea design 6.3: no
health line of the surface with `"none"`): with `"none"` no plane keeps a point in the water, so the
march has no such line. Only the fit points of the lifting parts that are not a strut count
(designer, as ruling B9; the rule of `reference.cut` for `FOIL_CUTS_SURFACE` and `SHALLOW_PART`,
`Layout.strut_parts`): a strut that cuts the surface always has a strip near the waterline between
the local sea and the plane, which is not the foil submergence of the source. Cost if wrong: a strut
strip between the sea and the plane gives no line (the miss of the plane at the fit points is still
in `SeaRecord.plane_miss_m`)."""

POINT_ABOVE_SEA_STEP = "{count} " + _ABOVE_TAIL
"""The health line of one step of a march or of a free flight in a sea with one or more fit
points above the local sea height and below the plane of the step (plan C of stage 6, ruling C6):
the count of `above_counts` for the step, with the rule and the source of `POINT_ABOVE_SEA`. A
march gives it at each such step (`points_above_sea`; the step words come from
`health.texts`); `advance` gives it with the prefix `"advance: step <n>: "`, only with a free
surface."""
POINTS_ABOVE_SEA_KIND = Kind("points_above_sea")
"""The kind of `POINT_ABOVE_SEA_STEP`. No subject. Its number: the count of the fit points."""


def _fit_of(step: SeaStep) -> Plane:
    """The fit of the plane of `step`. `sea_steps` always gives one: None is a fault of the
    code, not of the input (`ValueError`)."""
    if step.fit is None:
        raise ValueError("a sea step (of a march or of a flight) has no fit of its plane (a "
                         "fault of the code)")
    return step.fit


def sea_record(seas: Sequence[SeaStep]) -> SeaRecord:
    """The record of the sea of a march (`Result.sea`) from the sea step of each step that the
    march made: the sea height at the horizontal place of the body origin (`height_at` of the
    body origin at the frame of the step) and `miss_m` of the fit of the plane of the step.
    `advance` makes `Outputs.sea` of one step from it (ruling C7)."""
    origin = np.zeros((1, 3))
    return SeaRecord(
        np.array([float(height_at(step.sea, step.frame, origin)[0]) for step in seas]),
        np.array([_fit_of(step).miss_m for step in seas]),
    )


def above_counts(seas: Sequence[SeaStep], points_body: NDArray[np.float64],
                 foil: NDArray[np.bool_]) -> list[int]:
    """The count of the fit points above the sea of each sea step of `seas`, from the fit points
    (P, 3) in body axes and `foil` (P,): True for a fit point of a lifting part that is not a
    strut (`foil_fit_points`).

    Only a fit point with `foil` True counts (designer, `POINT_ABOVE_SEA`: a strut strip near
    the waterline is not the foil submergence of the source). It counts when it is above the
    local sea height (`z_ned + fit.height_m < 0`, with `z_ned` the NED z of the point at the
    frame of the step and `fit.height_m` the sea height at the fit points, positive up) and
    below the plane of the step (`depth(plane, point) > 0`)."""
    counts: list[int] = []
    for step in seas:
        z_ned = step.frame.position_ned[2] + points_body @ step.frame.rotation[2]
        above = z_ned + _fit_of(step).height_m < 0.0
        below = depth(step.plane, points_body) > 0.0
        counts.append(int(np.count_nonzero(above & below & foil)))
    return counts


def points_above_sea(seas: Sequence[SeaStep], points_body: NDArray[np.float64],
                     foil: NDArray[np.bool_]) -> tuple[HealthLine, ...]:
    """The lines `POINT_ABOVE_SEA_STEP` of a march in a sea from the sea step of each step that
    the march made, the fit points (P, 3) in body axes and `foil` (P,) (`above_counts`): one
    step line (`POINTS_ABOVE_SEA_KIND`, the count as its number) for each step with a count
    above 0, with the step from 0 (the index in `seas`, the row of the result of a march from
    rest). The simulator calls it only with a free surface."""
    counts = above_counts(seas, points_body, foil)
    return tuple(
        line
        for step, count in enumerate(counts) if count > 0
        for line in at_step((POINTS_ABOVE_SEA_KIND.line(POINT_ABOVE_SEA_STEP.format(count=count),
                                                        number=float(count)),), step)
    )


def foil_fit_points(lay: Layout) -> NDArray[np.bool_]:
    """True for each fit point (`sea_step.fit_points`, in its order) of a lifting part that is
    not a strut (`Layout.strut_parts`, the rule of `reference.cut` for its two foil lines)."""
    struts = np.asarray(lay.strut_parts, dtype=bool)
    return ~struts[lay.strip_part[fit_strips(lay)]]
