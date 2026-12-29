"""The cavitation warning of a flight (`hs.build(..., cavitation=True)`; design 2026-12-28, section
17). It reads the loads of a step and gives health lines. It changes no force and no id.

For each strip in the water, with no air on it:

    K = (p_atm - p_v + rho g d) / (1/2 rho V^2)

`d` is the depth of the quarter-chord point of the strip below the plane of the step (0 or more) and
`V` the speed of the water at the strip. The limits come from the kept cavitation tables
(`solver.cavitation_tables`) at the lift coefficient, the flap angle and the Reynolds number of the
strip.

- `CAVITATION_STARTS_KIND`: `K < K_start` on a strip of the part.
- `CAVITATION_LIFT_KIND`: `K < K_fall` on a strip, on the side with the low pressure: the upper side
  for a lift toward it, else the lower side. The lift may start to fall. An estimate: the rule did
  not pass its limit (section 15.5).
- `CAVITATION_NOT_KNOWN_KIND`: the lift of a strip is outside its table and the end value of the
  table gives no cavitation: the check has no answer there.

Limits: the flap gaps of the tables are sealed. The tables are of two dimensions and steady. The
strips of a strut are at their places at rest: the engine moves them between the lower end and the
surface, so near the surface K has an error of a few per cent. The tip vortex, the junctions, the
pods and the propellers are not checked.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Final, NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox.definition.craft import Craft
from hydrosandbox.handles import Signal
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.sim.group_frames import GroupFrames
from hydrosandbox.sim.ventilation import VAPOUR_MARGIN_PA
from hydrosandbox.solver.cavitation_tables import (
    LIMITS,
    StripLimits,
    read_limits,
    strip_cavitation,
)
from hydrosandbox.solver.drag_tables import StripDrag
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.surface import Pose
from hydrosandbox.solver.wave_table import G_MS2
from hydrosandbox.store import Store

if TYPE_CHECKING:
    from hydrosandbox.solver.ventilation import AirInput

__all__ = ["CAVITATION_LIFT_KIND", "CAVITATION_NOT_KNOWN_KIND", "CAVITATION_STARTS_KIND",
           "CavitationCheck", "cavitation_check"]

Array = NDArray[np.float64]

CAVITATION_STARTS_KIND = Kind("cavitation_starts")
"""The kind of the line of a part with a strip whose K is below `K_start`. Its subject: the part.
Its number: `K_start - K` of the worst strip."""
CAVITATION_LIFT_KIND = Kind("cavitation_lift_may_fall")
"""The kind of the line of a part with a strip whose K is below `K_fall`. Its subject: the part. Its
number: `K_fall - K` of the worst strip."""
CAVITATION_NOT_KNOWN_KIND = Kind("cavitation_not_known")
"""The kind of the line of a part with a strip whose lift is outside its table, with no cavitation
at the end value. Its subject: the part. Its number: the part of its wet area."""

_ZONES: Final = 4
"""The first rows of `LIMITS`: `K_start` is the highest of them."""


class CavitationLimits(NamedTuple):
    """`K`, `K_start`, `K_fall` (toward the low-pressure side) and True for a lift outside the
    table, each (S,), of one step (`CavitationCheck.limits`)."""

    k: Array
    start: Array
    fall: Array
    outside: NDArray[np.bool_]


class CavitationCheck:
    """The cavitation warning of the flights of a craft (module docstring). Make it with
    `cavitation_check`."""

    def __init__(self, lay: Layout, limits: StripLimits, density_kgm3: float) -> None:
        self._lay = lay
        self._limits = limits
        self._density = density_kgm3
        self._frames = GroupFrames(lay)
        self._group = lay.ring_group[lay.te_ring]
        self._area = lay.strip_chord_m * lay.strip_width_m
        self._parts = [np.flatnonzero(lay.strip_part == p) for p in range(len(lay.part_names))]

    def limits(self, drag: StripDrag, angles: Mapping[Signal, float], pose: Pose
               ) -> CavitationLimits:
        """The limits of the strips for the loads `drag` at the joint and flap `angles` and the
        plane `pose`. A strip with no flow has a K of `inf`."""
        lay = self._lay
        rotation, position = self._frames.at(angles)
        down = pose.down @ rotation
        depth = (pose.z0_m + (position @ pose.down)[self._group]
                 + np.einsum("si,si->s", lay.strip_point, down[self._group]))
        speed = np.asarray(drag.strip_speed_ms, float)
        cl = np.asarray(drag.strip_cl, float)
        head = 0.5 * self._density * speed * speed
        with np.errstate(divide="ignore"):
            k = (VAPOUR_MARGIN_PA + self._density * G_MS2 * np.maximum(depth, 0.0)) / head
        flap = np.array([float(angles.get(s, 0.0)) for s in lay.flap_signals] + [0.0])
        found, low, high = read_limits(self._limits, cl, speed, lay.strip_chord_m,
                                       flap[lay.strip_flap])
        fall = np.where(cl >= 0.0, found[LIMITS.index("fall_up")], found[LIMITS.index("fall_low")])
        return CavitationLimits(k, found[:_ZONES].max(axis=0), fall, (cl < low) | (cl > high))

    def lines(self, limits: CavitationLimits, wet: Array | None, air: AirInput | None = None, *,
              loses: bool = False) -> tuple[HealthLine, ...]:
        """The lines of one step (module docstring) with the limits `limits`. `wet` (S,): the wet
        part of each strip (None: all is wet). `air`: the strips with air, which are not checked.
        `loses`: the flight has the loss of `sim.cavitation_loss`."""
        k, start, fall, outside = limits
        area = self._area if wet is None else self._area * wet
        checked = area > 0.0
        if air is not None:
            checked &= air.air == 0.0
        starts, falls = checked & (k < start), checked & (k < fall)
        unknown = checked & outside & ~starts & np.isfinite(k)
        if not (starts.any() or falls.any() or unknown.any()):
            return ()
        what_falls = "the lift may fall by cavitation (estimate" + (
            ")" if loses else ", the forces do not change)")
        lines = []
        for name, strips in zip(self._lay.part_names, self._parts, strict=True):
            total = float(area[strips].sum())
            for kind, found, limit, what in (
                    (CAVITATION_STARTS_KIND, starts, start, "cavitation starts"),
                    (CAVITATION_LIFT_KIND, falls, fall, what_falls)):
                hit = strips[found[strips]]
                if hit.size:
                    worst = hit[int(np.argmax(limit[hit] - k[hit]))]
                    lines.append(kind.line(
                        f"{name}: {what}: K {k[worst]:.2f} is below {limit[worst]:.2f} at the "
                        f"worst strip; {100.0 * area[hit].sum() / total:.0f} % of the wet area",
                        subject=(name,), number=float(limit[worst] - k[worst])))
            hit = strips[unknown[strips]]
            if hit.size:
                share = float(area[hit].sum()) / total
                lines.append(CAVITATION_NOT_KNOWN_KIND.line(
                    f"{name}: cavitation not known on {100.0 * share:.0f} % of the wet area: the "
                    "lift is outside the cavitation table", subject=(name,), number=share))
        return tuple(lines)


def cavitation_check(craft: Craft, lay: Layout, solve: Solve, store: Store | None, site: str
                     ) -> tuple[CavitationCheck, tuple[HealthLine, ...]]:
    """The check of the flights of a build and its build notes. Refused (`InvalidDefinition`, with
    the site of the build): a solve with no section tables or with no free surface, because the
    check needs the lift coefficient and the depth of each strip. The refusals of the kept tables:
    `cavitation_tables.strip_cavitation`."""
    missing = [text for text, bad in (
        ("section tables (tables)", solve.tables is None),
        ('free_surface="image" or "wave"', solve.free_surface == "none")) if bad]
    if missing:
        raise refused("build", f"cavitation=True needs a solve with {' and '.join(missing)}", site,
                      field="cavitation", value=True)
    limits, notes = strip_cavitation(craft, lay, solve, store)
    return CavitationCheck(lay, limits, solve.density_kgm3), notes
