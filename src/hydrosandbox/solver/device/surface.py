"""The negative image of the calm-water plane on the device (free-surface design 5.1, 5.2, 5.7
and 7): the twin of `reference.image` in the step and the captive case. The kernels are in
`_surface_kernels`.

Sources of the image: `young2003` §4 eq. 19-21, `walree1999` eq. 4.35/4.36 and 4.56-4.58,
`godo2023` §2.6 eq. 11, `faltinsen2005` §6.8.2 (design 5.2; `reference.image` gives them). The
velocity of the image of a set of sources at `x` is `-M v(x~)`, with `x~` the mirror point and
`M` the reflection (`solver.surface`). It is exact Biot-Savart on the mirror, not a quadrature.

On the device (design 7) the pose of the step is four values of the pinned inputs
(`geometry.StepInputs.surface`: `z0_m` and `down`). `launch_mirror` runs after
`geometry.launch_geometry`: it writes the mirror points of the collocation points and of the
segment middles and the normals of the image `-(M n)` into arrays of `SurfaceArrays` (made at
build). Each velocity sum then runs a second time on the mirror points and adds `-M` times its
result into the same output (`velocity.launch_induced`, `velocity.launch_wake_induced` and
`junction.launch_patch_velocity` with `image=`); the matrix gets `launch_image_matrix`, and the
patch columns and the straight wake columns of a captive case run again on the mirror points
with the image normals (they add). A mirror point keeps the part and the core radius of its
real point, and has no own segments (as in `reference.loads`).

The free wake nodes exist only in the free wake phase: `free.launch_free` writes their mirror
points after the list of the active nodes, and with the image moves them with the rule of design
5.7 (`plane_shift`: a node that ends above the plane goes on the plane and is counted). The
count `SurfaceArrays.on_plane` goes into the packed output of the step.

The cut at the plane is not built on the device yet (stage 5 plan task 5): `check_wet` refuses
a pose at which a ring corner of a lifting part is at depth 0 or less (`InvalidDefinition`),
so that the engine never gives a wrong number for a part that the plane cuts.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.solver.device._surface_kernels import (
    influence_image,
    mirror_listed,
    mirror_points,
    put_count,
)
from hydrosandbox.solver.device.arrays import DeviceLayout
from hydrosandbox.solver.device.geometry import StepGeometry, StepInputs
from hydrosandbox.solver.device.velocity import check_active_list
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.surface import Pose

CUT_NOT_BUILT = (
    "a ring corner of the part {part!r} is at the depth {depth:.4g} m (at or above the "
    "calm-water plane); the cut at the plane on the warp engine is not built yet (stage 5 plan "
    "task 5): put each lifting part below the plane, or use engine=\"reference\"")
"""The refusal text of `check_wet`."""


@dataclass(frozen=True, eq=False)
class SurfaceArrays:
    """The arrays of the image (made at build by `surface_arrays`). R rings, M bound segments,
    N free wake nodes (0 with no free wake).

    - `pose` (4,) fp32: the pose of the step, `z0_m` and `down` (the view
      `StepInputs.surface` of the engine; `write_inputs` writes it).
    - `collocation` (R,) vec3: the mirror points of the collocation points.
    - `normals` (R,) vec3: the normals of the image, `-(M n)`.
    - `middle` (M,) vec3: the mirror points of the segment middles.
    - `nodes` (N,) vec3: the mirror points of the active free wake nodes; `shift` (N,) vec3: the
      move of each active node with the rule of design 5.7. Written at the active nodes only.
    - `on_plane` (1,) int32: the count of the free nodes put on the plane in the step (set to 0
      by `launch_mirror`).
    """

    pose: wp.array
    collocation: wp.array
    normals: wp.array
    middle: wp.array
    nodes: wp.array
    shift: wp.array
    on_plane: wp.array


def surface_arrays(dl: DeviceLayout, inputs: StepInputs, nodes: int, device: Any
                   ) -> SurfaceArrays:
    """New arrays of the image for the layout `dl` and `nodes` free wake nodes, all 0, with the
    pose of `inputs` (`StepInputs.surface`)."""

    def vec3s(count: int) -> wp.array:
        return wp.zeros(count, dtype=wp.vec3, device=device)

    return SurfaceArrays(pose=inputs.surface, collocation=vec3s(dl.rings), normals=vec3s(dl.rings),
                         middle=vec3s(dl.segments), nodes=vec3s(nodes), shift=vec3s(nodes),
                         on_plane=wp.zeros(1, dtype=wp.int32, device=device))


def launch_mirror(dl: DeviceLayout, geometry: StepGeometry, out: SurfaceArrays,
                  device: Any) -> None:
    """One launch after `geometry.launch_geometry`: the mirror points of the collocation points
    and of the segment middles of `geometry` at the pose `out.pose`, the image normals, and
    `out.on_plane` set to 0."""
    if out.collocation.shape[0] != dl.rings or out.middle.shape[0] != dl.segments:
        raise ValueError("launch_mirror: out is not made for this layout (surface_arrays)")
    wp.launch(mirror_points, dim=dl.rings + dl.segments, device=device,
              inputs=[out.pose, geometry.collocation, geometry.normals, geometry.seg_middle],
              outputs=[out.collocation, out.normals, out.middle, out.on_plane])


def launch_mirror_listed(surface: wp.array, points: wp.array, index: wp.array | None,
                         count: wp.array | None, out: wp.array, device: Any) -> None:
    """The mirror points of `points` (N,) vec3 at the pose `surface` (4,) fp32, into `out` (N,)
    vec3, at the places of the list `index`, `count` (the active free nodes; None and None:
    each point, `velocity.check_active_list`)."""
    size = points.shape[0]
    if out.shape[0] != size:
        raise ValueError(f"launch_mirror_listed: out has the shape {out.shape}, not ({size},)")
    check_active_list("launch_mirror_listed", size, index, count)
    wp.launch(mirror_listed, dim=size, device=device, inputs=[surface, points, index, count],
              outputs=[out])


def launch_image_matrix(dl: DeviceLayout, geometry: StepGeometry, image: SurfaceArrays,
                        matrix: wp.array, device: Any) -> None:
    """Adds to `matrix` (R, R) fp32, after `velocity.launch_matrix`, the image of the bound
    rings of `geometry`: `-(M n_i) . v_j(x~_i)` (`reference.image.image_matrix`)."""
    rings = dl.rings
    if matrix.shape != (rings, rings):
        raise ValueError(f"launch_image_matrix: matrix has the shape {matrix.shape}, not "
                         f"{(rings, rings)}")
    wp.launch(influence_image, dim=(rings, rings), device=device,
              inputs=[image.collocation, image.normals, geometry.corners], outputs=[matrix])


def launch_put_count(image: SurfaceArrays, out: wp.array, offset: int, device: Any) -> None:
    """`out[offset]` gets the count of the free wake nodes put on the plane in the step."""
    wp.launch(put_count, dim=1, device=device, inputs=[image.on_plane, int(offset)],
              outputs=[out])


def surface_values(pose: Pose | None) -> NDArray[np.float64]:
    """The four input values of the pose (`StepInputs.surface`): `z0_m` and `down`; zeros for
    None (unbounded water: no kernel reads them)."""
    if pose is None:
        return np.zeros(4)
    return np.array([pose.z0_m, *np.asarray(pose.down, dtype=np.float64).reshape(3)])


@dataclass(frozen=True, eq=False)
class RestCorners:
    """The ring corners of a layout at rest, for `check_wet`: `corners` (R, 4, 3) fp64 and the
    rigid group `group` (R,) and the part `part` (R,) of each ring, with the names of the parts."""

    corners: NDArray[np.float64]
    group: NDArray[np.int64]
    part: NDArray[np.int64]
    part_names: tuple[str, ...]


def rest_corners(layout: Layout) -> RestCorners:
    """The `RestCorners` of `layout` (made one time at build)."""
    return RestCorners(np.asarray(layout.corners, dtype=np.float64),
                       np.asarray(layout.ring_group, dtype=np.int64),
                       np.asarray(layout.ring_part, dtype=np.int64), tuple(layout.part_names))


def check_wet(rest: RestCorners, rotation: NDArray[np.float64], position: NDArray[np.float64],
              pose: Pose, owner: str) -> None:
    """Refuse (`InvalidDefinition`, owner `owner`, text `CUT_NOT_BUILT`) a pose at which a ring
    corner is at a depth of 0 or less. The corners are those of `Layout.geometry` at the poses
    of the rigid groups `rotation` (G, 3, 3) and `position` (G, 3) (`geometry.write_inputs`):
    `R_g x0 + p_g`, the corners that `reference.cut.cut` reads. The test is on the host in fp64:
    with `a_g = R_g^T down` the depth of a corner `x0` of group g is `z0 + a_g . x0 + down .
    p_g`, one product for each corner.

    Each part on the device is a lifting part. This test is stricter than the cut of the
    reference: a strut whose panel nodes are all in the water and whose last ring has a corner
    above the plane is not cut there, and it is refused here. Cost: no wrong number; such a pose
    runs on the reference engine until task 5."""
    down = np.asarray(pose.down, dtype=np.float64)
    along = np.einsum("gij,i->gj", rotation, down)
    offset = position @ down + pose.z0_m
    depth = np.einsum("rkj,rj->rk", rest.corners, along[rest.group]) + offset[rest.group][:, None]
    ring, corner = np.unravel_index(int(np.argmin(depth)), depth.shape)
    least = float(depth[ring, corner])
    if not least > 0.0:
        part = rest.part_names[int(rest.part[ring])]
        raise refused(owner, CUT_NOT_BUILT.format(part=part, depth=least), caller_site(),
                      field="pose", value=least, part=part)
