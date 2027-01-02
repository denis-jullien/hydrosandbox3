"""The section drag of the strips (design 19.36, "The section drag of a strip"): the fp64 rule
of the reference. The GPU engine must give the same values.

The lattice gives the induced drag and no other drag; the section drag of a table adds the
drag of the boundary layer, so nothing is counted two times. The section drag is quasi-steady
(design 9.8). It is a pure function of the step: it keeps no state, and it does not change the
loads of the lattice (`loads.loads`).
"""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._cross import cross
from hydrosandbox.solver.drag_tables import StripDrag, StripTables, read_strip_drag
from hydrosandbox.solver.layout import Geometry, Layout, read_only
from hydrosandbox.solver.reference.loads import sum_by


def section_drag(
    layout: Layout,
    geometry: Geometry,
    gamma: ArrayLike,
    strip_onset: ArrayLike,
    tables: StripTables,
    flap: ArrayLike,
    density_kgm3: float,
    *,
    wet: ArrayLike | None = None,
    coefficient: ArrayLike | None = None,
) -> StripDrag:
    """The section drag of each strip of `layout` at `geometry`, from the circulation `gamma`
    (R,) in m^2/s, the onset `strip_onset` (S, 3) in m/s, the tables `tables`, the flap angles
    `flap` (F,) in rad (in the order of `Layout.flap_signals`) and the density `density_kgm3`.

    The rule, for each strip (design 19.36, items 1 to 6):

    1. `V = strip_onset[s]`: the velocity of the water relative to the strip at its point, with
       no induced velocity. The caller makes it (`step.step`, `simulator.captive_solve`).
       `|V| = sqrt(V . V)` is `strip_speed_ms`.
    2. `Gamma = gamma[te_ring[s]]`: the circulation that the strip sheds (its last ring).
    3. `c_l = 2 Gamma / (|V| c)` (`alvarez2024a` §II.D.3), with `c = Layout.strip_chord_m`.
       A positive `Gamma` gives lift toward the upper side (`hs.CONVENTIONS.gamma_sign`), so a
       positive `c_l` is toward the upper side of the section.
    4. `c_d` is the first value of `read_strip_drag(tables, c_l, |V|, c, flap_s)`, with
       `flap_s = flap[Layout.strip_flap[s]]`, or 0 for a strip with no flap (`strip_flap` -1).
       So `Re = |V| c / nu`, and a value outside an axis of a table takes the end value.
       With `coefficient` (S,) the caller gives `c_d`: part B of the lift reads it at the
       incidence of the strip (`lift_tables.table_cd`), and the lift coefficient reads nothing.
    5. `dF = 1/2 rho |V| c w c_d V` (that is `1/2 rho |V|^2 c w c_d V / |V|`), with
       `w = Layout.strip_width_m`: the planform area `c w` (`walree1999` §2.6), along the
       relative flow (`savinoa_unknown` eq. 1.36).
    6. The force acts at `geometry.strip_point[s]`, the quarter chord of the strip at the middle
       of its width: the moment about the body origin is `strip_point x dF`.

    `wet` (S,) or None: the panel area of each strip at the step over its rest area
    (`reference.cut.Cut.strip_wet`, free-surface design 5.3). With a value, `w` of item 5 is
    `Layout.strip_width_m * wet`, so `c w` is the planform area of the laid-out strip (the chord
    `c` of the rest strip stays). A dry strip (0) has no drag. None: the rest width (no cut).

    A strip with `|V| = 0` has `c_l = 0` and no drag. `part_wrench` (parts, 6) is the sum of
    `dF` and of `strip_point x dF` over the strips of each part (`Layout.strip_part`).

    No source (each is a call of design 19.36): the onset speed and direction in place of the
    local velocity with the induced part; the point where the force acts; the full speed for a
    strip with sweep or a flow along the span; the drag of a flap in an unsteady motion.
    """
    onset = np.asarray(strip_onset, dtype=np.float64).reshape(-1, 3)
    speed = np.sqrt(np.sum(onset * onset, axis=1))
    shed = np.asarray(gamma, dtype=np.float64)[layout.te_ring]
    chord = layout.strip_chord_m
    moving = speed > 0.0
    cl = np.where(moving, 2.0 * shed / (np.where(moving, speed, 1.0) * chord), 0.0)
    if coefficient is None:
        strip_flap = np.append(np.asarray(flap, dtype=np.float64), 0.0)[layout.strip_flap]
        cd = read_strip_drag(tables, cl, speed, chord, strip_flap)[0]
    else:
        cd = np.asarray(coefficient, dtype=np.float64)
    width = layout.strip_width_m
    if wet is not None:
        width = width * np.asarray(wet, dtype=np.float64)
    force = (0.5 * float(density_kgm3) * speed * chord * width * cd)[:, None] * onset
    parts = len(layout.part_names)
    part_wrench = np.concatenate(
        (
            sum_by(layout.strip_part, force, parts),
            sum_by(layout.strip_part, cross(geometry.strip_point, force), parts),
        ),
        axis=1,
    )
    return StripDrag(
        strip_drag_n=read_only(force, np.float64),
        part_wrench=read_only(part_wrench, np.float64),
        strip_cl=read_only(cl, np.float64),
        strip_speed_ms=read_only(speed, np.float64),
    )


def strip_drag_moments(geometry: Geometry, drag: StripDrag) -> NDArray[np.float64]:
    """The moment (..., S, 3) about the body origin of the section drag of each strip, N m:
    `strip_point x dF` (item 6 of `section_drag`), the terms that `StripDrag.part_wrench` adds
    for the moment of a part. `geometry` is the geometry that `section_drag` got (in a march, the
    geometry of the step); `drag` its result. `section_drag` does not call this function: its
    sums keep their order (stage 3, Task 5)."""
    return read_only(cross(geometry.strip_point, drag.strip_drag_n), np.float64)
