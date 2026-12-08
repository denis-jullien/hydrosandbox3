"""The phase `wake_free` on the device (design 19.31, rules 1 and 3 to 6, 8): the twin of
`free_wake.wake_free`. The kernels are in `_free_kernels`; those of the fault check
(`clear_wake_flag`, `find_wake_flag`, `merge_wake_fault`) are in `_step_kernels`.

After the loads of a step, each free wake node moves by `dt_s` times its weight (0 to 1, the
ramp ahead of the free limit, design 19.31) times the induced velocity at the node: of the wake
rings, of the patch triangles and of the bound rings of the step (`katz1991` Eq. 13.153). The
node array (`FreeWake`) has a fixed size, N = (K + 2) * L for a wake buffer of K rows and L node
lines (the order is in the docstring of `_free_kernels`); the count of live rows is a device
value that only the kernels read (one captured graph, design 19.27, decision 4). `free_wake`
makes each array at build; `launch_free` makes no array.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp

from hydrosandbox.solver.device._free_kernels import (
    bound_radii,
    displace,
    displace_lead,
    free_limit,
    node_points,
    wake_node_radii,
)
from hydrosandbox.solver.device._step_kernels import (
    clear_wake_flag,
    find_wake_flag,
    merge_wake_fault,
)
from hydrosandbox.solver.device.arrays import DeviceLayout, ints
from hydrosandbox.solver.device.geometry import StepGeometry, StepInputs
from hydrosandbox.solver.device.junction import PatchForm, StepPatch, launch_patch_velocity
from hydrosandbox.solver.device.segments import WakeSegments
from hydrosandbox.solver.device.velocity import (
    NO_POINT_CORE,
    launch_induced,
    launch_wake_induced,
    partial_sums,
)
from hydrosandbox.solver.device.wake import WakeBuffer
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.free_wake import node_lines


@dataclass(frozen=True, eq=False)
class FreeWake:
    """The arrays of the phase `wake_free` for a wake buffer of K = `capacity` rows (made at
    build by `free_wake`). S strips, L = `lines` node lines, R bound rings, N = `nodes` =
    (K + 2) * L.

    - `strip_line` (S, 2) int32: the node line of each strip side (`Layout.strip_line`).
    - `line_strip`, `line_side` (L,) int32: the first strip side of each node line
      (`free_wake.node_lines`).
    - `points` (N,) vec3: the place of each node (0 for a node that does not exist).
    - `weight` (N,) fp32: the weight of each node (design 19.31, rule 3 with amendment 2): 0 at
      and behind the limit, 1 at and ahead of the limit plus the ramp length, linear between;
      0 for a node that does not exist.
    - `active` (N,) int32: 1 for a node with a weight above 0, else 0.
    - `point_part` (N,) int32, all -1: no ring has the part of a node, so each pair has its core
      (rule 4).
    - `point_core` (N,) fp32, all `NO_POINT_CORE`: a node has no radius of its own.
    - `velocity` (N,) vec3: the velocity of the wake rings and of the patch triangles.
      `bound_velocity` (N,) vec3: the velocity of the bound rings. Read at the active nodes only.
    - `partial` (N, `CHUNKS`) vec3: the partial sums of `launch_wake_induced` and
      `launch_induced`.
    - `bound_core` (R,) vec4: the radii of the bound rings at a node (`bound_node_core`).
    - `wake_core` (K * S,) vec4: the radii of the wake rings at a node (`node_wake_core`).
    - `limit` (2,) fp32: `limit[0]` is the x of the limit (the smallest x of the trailing-edge
      nodes minus `free_wake_m`; plus infinity on a step with no forward motion, rule 9);
      `limit[1]` is the ramp length `L = 2 * nu[0] * dt_s` (0 with no forward motion).
    - `lead` (S, 2) vec3: the start corners after the move.
    - `fault_flag` (1,) int32: the scratch flag of `launch_wake_fault` (1: a value that is not
      finite).
    """

    strip_line: wp.array
    line_strip: wp.array
    line_side: wp.array
    points: wp.array
    weight: wp.array
    active: wp.array
    point_part: wp.array
    point_core: wp.array
    velocity: wp.array
    bound_velocity: wp.array
    partial: wp.array
    bound_core: wp.array
    wake_core: wp.array
    limit: wp.array
    lead: wp.array
    fault_flag: wp.array
    lines: int
    nodes: int


def free_wake(layout: Layout, dl: DeviceLayout, capacity: int, device: Any) -> FreeWake:
    """New arrays of the phase `wake_free` of the layout `layout` (`dl` on `device`) for a wake
    buffer of `capacity` rows."""
    if capacity < 1:
        raise ValueError(f"free_wake: capacity {capacity} is not 1 or more")
    strip_line = np.asarray(layout.strip_line, dtype=np.int64)
    if strip_line.shape != (dl.strips, 2):
        raise ValueError(f"free_wake: strip_line has the shape {strip_line.shape}, not "
                         f"{(dl.strips, 2)} (the layout of dl)")
    line_strip, line_side = node_lines(strip_line)
    lines = len(line_strip)
    nodes = (capacity + 2) * lines
    return FreeWake(
        strip_line=ints(strip_line, device),
        line_strip=ints(line_strip, device),
        line_side=ints(line_side, device),
        points=wp.zeros(nodes, dtype=wp.vec3, device=device),
        weight=wp.zeros(nodes, dtype=wp.float32, device=device),
        active=wp.zeros(nodes, dtype=wp.int32, device=device),
        point_part=wp.full(nodes, -1, dtype=wp.int32, device=device),
        point_core=wp.full(nodes, NO_POINT_CORE, dtype=wp.float32, device=device),
        velocity=wp.zeros(nodes, dtype=wp.vec3, device=device),
        bound_velocity=wp.zeros(nodes, dtype=wp.vec3, device=device),
        partial=partial_sums(nodes, device),
        bound_core=wp.zeros(dl.rings, dtype=wp.vec4, device=device),
        wake_core=wp.zeros(capacity * dl.strips, dtype=wp.vec4, device=device),
        limit=wp.zeros(2, dtype=wp.float32, device=device),
        lead=wp.zeros((dl.strips, 2), dtype=wp.vec3, device=device),
        fault_flag=wp.zeros(1, dtype=wp.int32, device=device),
        lines=lines,
        nodes=nodes,
    )


def _check(dl: DeviceLayout, free: FreeWake, wake: WakeBuffer, site: str) -> None:
    if wake.strips != dl.strips or free.strip_line.shape != (dl.strips, 2):
        raise ValueError(f"{site}: the buffer has {wake.strips} strips and the free wake "
                         f"{free.strip_line.shape[0]}, not {dl.strips}")
    if free.bound_core.shape[0] != dl.rings:
        raise ValueError(f"{site}: the free wake has {free.bound_core.shape[0]} bound rings, not "
                         f"{dl.rings}")
    if free.nodes != (wake.capacity + 2) * free.lines or (
            free.wake_core.shape[0] != wake.corners.shape[0]):
        raise ValueError(f"{site}: the free wake is not that of a buffer of {wake.capacity} "
                         "rows (free_wake)")


def launch_free(dl: DeviceLayout, form: PatchForm, free: FreeWake, inputs: StepInputs,
                geometry: StepGeometry, patch: StepPatch, wake: WakeBuffer, segs: WakeSegments,
                gamma: wp.array, free_wake_m: float, wake_core: float, device: Any) -> None:
    """The twin of `free_wake.wake_free` and of rule 9 in `step`: moves the corners of the live
    rows of `wake` in place and writes the moved start corners into `free.lead`. Rule 9 (no
    node moves with `nu[0] <= 0`) is in this launch on the device.

    `geometry`: the geometry of the step, with the aft corners. `patch`: the patch of the step
    (its start corners `lead`, its triangles and their radii). `gamma` (R,) fp32: the
    circulation of the step. `wake`: the rows of the step, with their circulation and radii;
    `segs`: their segments (`segments.wake_segments`).
    `inputs.scalars[0]` is `dt_s`. `free_wake_m`: 0, a length in m, or `math.inf`.
    `wake_core`: `delta_v` (0: no core in the wake and bound rings; the patch has its own radii,
    `patch.core`).

    The launches, in this order:
    1. `free_limit` (one thread): `free.limit`, the limit and the ramp length. With
       `inputs.nu[0] <= 0` (no forward motion; the rule has no source) the limit is plus
       infinity and the length is 0: each weight is 0 (rule 9).
    2. `node_points` (one thread for each node): `free.points`, `free.weight`, `free.active`
       (1 when the weight is above 0).
    3. `bound_radii` (one thread for each bound ring), `wake_node_radii` (one thread for each
       wake ring): `free.bound_core`, `free.wake_core`.
    4. The velocity at the active nodes: the wake rings (`launch_wake_induced`), the patch
       triangles
       (`launch_patch_velocity`, which adds) into `free.velocity`; the bound rings
       (`launch_induced`) into `free.bound_velocity`.
    5. `displace` (one thread for each wake ring), `displace_lead` (one thread for each strip).

    A corner moves by its weight times `dt_s` times the velocity. A corner of a node that is not
    active keeps its bits. No launch size and no launch argument
    reads a device value."""
    site = "launch_free"
    _check(dl, free, wake, site)
    if not free_wake_m >= 0.0:
        raise ValueError(f"{site}: free_wake_m {free_wake_m} is not 0, a length or infinity")
    if not (wake_core >= 0.0 and math.isfinite(wake_core)):
        raise ValueError(f"{site}: wake_core {wake_core} is not 0 or more")
    if gamma.shape[0] != dl.rings:
        raise ValueError(f"{site}: gamma has {gamma.shape[0]} values, not {dl.rings}")
    if patch.lead.shape != (dl.strips, 2):
        raise ValueError(f"{site}: patch.lead has the shape {patch.lead.shape}, not "
                         f"{(dl.strips, 2)}")
    rows, strips, lines = wake.capacity, dl.strips, free.lines
    wp.launch(free_limit, dim=1, device=device,
              inputs=[geometry.te_nodes, inputs.nu, inputs.scalars, float(free_wake_m)],
              outputs=[free.limit])
    wp.launch(node_points, dim=free.nodes, device=device,
              inputs=[wake.corners, wake.live, patch.lead, free.line_strip, free.line_side,
                      free.limit],
              outputs=[free.points, free.weight, free.active])
    wp.launch(bound_radii, dim=dl.rings, device=device,
              inputs=[geometry.corners, float(wake_core)], outputs=[free.bound_core])
    wp.launch(wake_node_radii, dim=rows * strips, device=device,
              inputs=[wake.core, wake.live, dl.te_ring, free.bound_core, float(wake_core)],
              outputs=[free.wake_core])
    launch_wake_induced(free.points, free.point_part, free.point_core, wake, free.wake_core,
                        segs, free.velocity, free.partial, device, active=free.active)
    launch_patch_velocity(dl, form, patch, free.points, free.point_part, gamma, free.velocity,
                          device)
    launch_induced(free.points, free.point_part, free.point_core, geometry.corners, gamma,
                   free.bound_core, dl.ring_part, dl.rings, free.bound_velocity, free.partial,
                   device, active=free.active)
    wp.launch(displace, dim=(rows, strips), device=device,
              inputs=[free.strip_line, lines, wake.live, free.active, free.weight, free.velocity,
                      free.bound_velocity, inputs.scalars],
              outputs=[wake.corners])
    wp.launch(displace_lead, dim=strips, device=device,
              inputs=[free.strip_line, (rows + 1) * lines, free.active, free.weight,
                      free.velocity, free.bound_velocity, inputs.scalars, patch.lead],
              outputs=[free.lead])


def launch_wake_fault(free: FreeWake, wake: WakeBuffer, fault: wp.array, device: Any) -> None:
    """The fault of the phase `wake_free` (rule 8, `free_wake.WAKE_FAULT`): `fault[0]` (1,)
    int32 becomes 3 when it is 0 and a corner of a live row of `wake` or a value of `free.lead`
    is not finite. An earlier fault stays. Three launches: `clear_wake_flag` (one thread) clears
    `free.fault_flag`, `find_wake_flag` (one thread for each wake ring and for each strip) sets
    it, `merge_wake_fault` (one thread) writes the fault."""
    if fault.shape[0] != 1:
        raise ValueError(f"launch_wake_fault: fault has {fault.shape[0]} values, not 1")
    if free.lead.shape != (wake.strips, 2):
        raise ValueError(f"launch_wake_fault: free.lead has the shape {free.lead.shape}, not "
                         f"{(wake.strips, 2)}")
    wp.launch(clear_wake_flag, dim=1, device=device, inputs=[], outputs=[free.fault_flag])
    wp.launch(find_wake_flag, dim=wake.corners.shape[0] + wake.strips, device=device,
              inputs=[wake.corners, wake.live, free.lead], outputs=[free.fault_flag])
    wp.launch(merge_wake_fault, dim=1, device=device, inputs=[free.fault_flag],
              outputs=[fault])
