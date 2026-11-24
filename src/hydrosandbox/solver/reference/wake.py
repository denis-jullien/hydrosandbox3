"""The wake of one flow step: `StepWake` (design 19.25, decision 4).

The wake phase makes one `StepWake` for a step. The matrix (`kernels.add_patch`,
`kernels.solve_steady`), the right side (`step.right_side`) and the loads (`loads.loads`) take
it, so the phases of one step cannot get two different wakes. The record holds the checks of
its arrays: a consumer does not check them again.

A consumer that has a `point_part` argument (the part of each point) refuses a wake with core
radii and no `point_part` (`check_point_part`).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.layout import read_only
from hydrosandbox.solver.reference.junction import JunctionWake


@dataclass(frozen=True, eq=False)
class StepWake:
    """The wake of one step. W wake rings, P patch triangles.

    - `corners` (W, 4, 3): the wake rings, in the corner order of `kernels.straight_wake`.
    - `core_m` (W, 4) and `part` (W,), or None and None: the core radii of the wake rings
      (`kernels.straight_wake_core`, `kernels.march_wake_core`) and the part of each wake ring.
      The two come together.
    - `junction`, or None: the wake geometry of the junctions (`junction.junction_wake`,
      design 19.23, rule E).
    - `patch_core_m` (P, 4) and `patch_part` (P,), or None and None: the core radii of the
      patch triangles of `junction` (`kernels.patch_core`) and the part of each triangle. The
      two come together, with a `junction`; P is the count of its triangles.

    A patch (`patched`) with `core_m` and no `patch_core_m` is refused: the matrix and the loads
    put the core of the wake on the patch. An empty patch, and a patch with no core at all, are
    legal. Each refusal is an `InvalidGeometry` whose `data` has the `field` (the name of the
    argument) and the `value`.

    The arrays are stored as read-only copies. A value compares and hashes by identity.
    """

    corners: NDArray[np.float64]
    core_m: NDArray[np.float64] | None = None
    part: NDArray[np.int64] | None = None
    junction: JunctionWake | None = None
    patch_core_m: NDArray[np.float64] | None = None
    patch_part: NDArray[np.int64] | None = None

    def __post_init__(self) -> None:
        corners = read_only(self.corners, np.float64)
        if corners.ndim != 3 or corners.shape[1:] != (4, 3):
            raise _refused(f"corners has the shape {corners.shape}, give (W, 4, 3)", "corners",
                           list(corners.shape))
        object.__setattr__(self, "corners", corners)
        rings = len(corners)
        core_m, part = _pair(("core_m", self.core_m), ("part", self.part), rings)
        object.__setattr__(self, "core_m", core_m)
        object.__setattr__(self, "part", part)

        junction = self.junction
        given = self.patch_core_m is not None or self.patch_part is not None
        if junction is None:
            if given:
                raise _refused("patch_core_m and patch_part are given and junction is not; "
                               "the patch core needs the junction", "junction", None)
            return
        patch_core_m, patch_part = _pair(
            ("patch_core_m", self.patch_core_m), ("patch_part", self.patch_part),
            len(junction.patch_strip),
        )
        if self.patched and core_m is not None and patch_core_m is None:
            raise _refused(
                "a junction with a patch and a wake core but no patch_core_m; the matrix and the "
                "loads put the core of the wake on the patch: give patch_core_m "
                "(kernels.patch_core)",
                "patch_core_m", None,
            )
        object.__setattr__(self, "patch_core_m", patch_core_m)
        object.__setattr__(self, "patch_part", patch_part)

    @property
    def patched(self) -> bool:
        """True when the wake has a junction with one patch triangle or more."""
        return self.junction is not None and len(self.junction.patch_strip) > 0


def check_point_part(site: str, wake: StepWake, point_part: ArrayLike | None) -> None:
    """Refuse a `wake` with core radii (`core_m` or `patch_core_m`) and no `point_part`
    (`InvalidGeometry`, field `point_part`): the core of a wake segment acts at a point of
    another part only, so the consumer needs the part of each point."""
    if point_part is None and (wake.core_m is not None or wake.patch_core_m is not None):
        raise InvalidGeometry(
            f"{site}: the wake has core radii and point_part is not given; give the part of "
            "each point",
            data={"field": "point_part", "value": None},
        )


def _refused(text: str, field: str, value: object) -> InvalidGeometry:
    return InvalidGeometry(f"StepWake: {text}", data={"field": field, "value": value})


def _pair(
    radii: tuple[str, ArrayLike | None], parts: tuple[str, ArrayLike | None], count: int
) -> tuple[NDArray[np.float64] | None, NDArray[np.int64] | None]:
    """The core radii (count, 4) and the parts (count,) as read-only copies, or None and None.
    One of the two with no other, or a wrong shape, is refused with the name of the field."""
    (radii_name, radii_value), (parts_name, parts_value) = radii, parts
    if radii_value is None and parts_value is None:
        return None, None
    if parts_value is None:
        raise _refused(f"{radii_name} is given and {parts_name} is not; the two come together",
                       parts_name, None)
    if radii_value is None:
        raise _refused(f"{parts_name} is given and {radii_name} is not; the two come together",
                       radii_name, None)
    radius = read_only(radii_value, np.float64)
    if radius.shape != (count, 4):
        raise _refused(f"{radii_name} has the shape {radius.shape}, give {(count, 4)}",
                       radii_name, list(radius.shape))
    part = read_only(parts_value, np.int64)
    if part.shape != (count,):
        raise _refused(f"{parts_name} has the shape {part.shape}, give {(count,)}",
                       parts_name, list(part.shape))
    return radius, part
