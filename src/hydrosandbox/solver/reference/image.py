"""The negative image of all vorticity about the calm-water plane in the reference engine
(free-surface design 5.2).

Sources: `young2003` §4 eq. 19-21 (phi = 0 on the plane, the limit of an infinite Froude number;
each element gets an image of equal strength and opposite sign; the wake is imaged too);
`walree1999` eq. 4.35/4.36 and 4.56-4.58 (each vortex element and its image); `godo2023` §2.6
eq. 11 (the bound, trailing and wake lines are mirrored with a minus sign); `faltinsen2005`
§6.8.2 Fig. 6.50 (the image wake sheet has the same vorticity as the wake sheet).

Form (design 5.2): with `M` the reflection and `x~` the mirror point of `x`
(`solver.surface`), the velocity of the image of a set of sources is `v_img(x) = -M v(x~)`,
with `v` the velocity of the real sources. This is the field of the real elements with their
corners reflected about the plane, in the same corner order and with the same circulation: a
segment along the plane keeps its direction, a segment along the down vector turns over. So
the image goes through the present kernels as mirrored target points, with no new source
array. It is exact Biot-Savart on the mirror, not a quadrature. On the plane the velocity of
an element and its image is along the down vector (check I1).

A matrix entry of the image is `-(M n_i) . v_j(x~_i)`. The image is in every sum that has a
real source: the matrix (bound rings and patch triangles), the right side (wake rings), the
loads at the segment middles (bound rings, wake rings, patch triangles), the free-wake
convection and the steady solve with its straight wake. A mirrored point keeps the part (and
the core radius) of its real point for the core rules: the core of a pair depends on the
distance to the line, which the mirror keeps.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.solver.reference.kernels import assemble
from hydrosandbox.solver.surface import Pose, mirror, reflect


def image_velocity(
    pose: Pose, points: NDArray[np.float64], velocity: Callable[[NDArray[np.float64]],
                                                                NDArray[np.float64]]
) -> NDArray[np.float64]:
    """The velocity (P, 3) at `points` (P, 3) of the image of the sources of `velocity`
    (`points (P, 3) -> (P, 3)`, the velocity of the real sources): `-M v(x~)`."""
    return -reflect(pose, velocity(mirror(pose, points)))


def imaged(
    pose: Pose, points: NDArray[np.float64], velocity: Callable[[NDArray[np.float64]],
                                                                NDArray[np.float64]]
) -> NDArray[np.float64]:
    """The velocity (P, 3) at `points` (P, 3) of the real sources of `velocity` and of their
    image: `velocity(points) - reflect(pose, velocity(mirror(pose, points)))`."""
    return velocity(points) - reflect(pose, velocity(mirror(pose, points)))


def image_matrix(
    pose: Pose,
    collocation: NDArray[np.float64],
    normals: NDArray[np.float64],
    corners: NDArray[np.float64],
) -> NDArray[np.float64]:
    """The matrix (R, R) of the image of the bound rings `corners` (R, 4, 3) at the collocation
    points `collocation` (R, 3) along `normals` (R, 3): `-(M n_k) . v_l(x~_k)`, that is
    `-assemble(mirror(c), reflect(n), corners)`. Added to the matrix of `kernels.assemble`."""
    return -assemble(mirror(pose, collocation), reflect(pose, normals), corners)
