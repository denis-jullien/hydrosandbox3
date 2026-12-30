"""The induced velocity on the device: the matrix of the bound rings and the velocity of rings at
points (design 19.27). The kernels and the functions `segment_scaled` and `ring` are
in `_velocity_kernels`; the kernels of the other modules import the two from there.

`launch_matrix` is the twin of `kernels.assemble`, `launch_induced` the twin of
`kernels.induced_velocity` with the core inputs of `kernels._ring_core` (the wake core of
design 19.15 and the junction core of design 19.17, rule C). One thread for each matrix entry.
The sum over the rings is split over several threads (design section 12): the rings are cut
into `CHUNKS` fixed chunks, one thread for each (point, chunk) sums its rings in their order
into an array of partial sums, and a second launch adds the partial sums of each point in the
order of the chunks. The order of each sum is fixed, so each run gives the same bits.

`launch_wake_induced` is the same sum over the rings of a wake buffer, by segment (lever K1 of
design 2026-12-07-step-time, `segments`): a line that two wake rings share is computed one time
with the net circulation of the two rings. Each sum over the wake uses it; the sums over the
bound rings use `launch_induced` (two bound rings can have two radii on their shared side).

The own segments of a load point (ruling P9): at the segment middles against the bound rings,
`launch_induced` gets `DeviceLayout.seg_own_ring` and `seg_own_side`, and the two ring segments
on which a middle lies give nothing, by their index.

The negative image of the calm-water plane (free-surface design 5.2, `surface`): with `image`
(the four values of the pose, `StepInputs.surface`) `launch_induced` and `launch_wake_induced`
run their sum on the mirror points that the caller gives, and the last launch adds `-M` times
the sum into `out` (`_surface_kernels.image_total`) in place of a write. So the call after the
sum of the real sources at the real points gives `out` the real sources and their image.

`CUTOFF_SINE` (6.6e-5) is the fp32 guard of decision 8; its docstring in `_velocity_kernels`
gives the measurement that sets it.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

import warp as wp

from hydrosandbox.solver.device._surface_kernels import image_total
from hydrosandbox.solver.device._velocity_kernels import (
    CHUNKS,
    induced_chunks,
    induced_total,
    influence,
    wake_chunks,
    wake_lines,
)
from hydrosandbox.solver.device.arrays import DeviceLayout
from hydrosandbox.solver.device.geometry import StepGeometry
from hydrosandbox.solver.device.segments import WakeSegments

if TYPE_CHECKING:
    from hydrosandbox.solver.device.wake import WakeBuffer

__all__ = ["CHUNKS", "NO_POINT_CORE", "TOTAL_BLOCK", "TOTAL_BLOCKS", "check_active_list",
           "launch_induced", "launch_matrix", "launch_wake_induced", "partial_sums"]

TOTAL_BLOCK = 32
"""The block size of the totals (`induced_total`, `image_total`): one warp for each point at a
time. The warp loads the 128 partial sums of the point in one coalesced load, then adds them in
the order of the chunks. The order of each sum does not change, so the bits do not change.
Measured on the RTX 5060 Ti (kernel joining task 2, a graph of 200 launches): 224 points 31.3 us
with one thread for each point in blocks of 256, 7.6 us in blocks of 32, 2.1 us in this form;
12,032 points with 1,800 in the list 36.4, 10.9 and 7.3 us."""

TOTAL_BLOCKS = 1152
"""The largest count of blocks of a total; each block works for the points b, b + blocks, ...
With the list of the free nodes (12,032 points, 1,800 in the list) 1,152 blocks gave 7.3 us,
one block for each point 16.3 us (most blocks stop at once), 576 blocks 8.2 us."""

POINT_LANES = 2048
"""The most threads of `launch_induced` and `launch_wake_induced` along the points. A thread does
the points `lane`, `lane + lanes`, ... to the count of active points and then stops, so a launch
with few active points of a large array starts fewer threads. The POC has 364 collocation points and
760 segment middles, so there each thread has one point at most."""

NO_POINT_CORE = math.inf
"""The point radius of `launch_induced` for a point with no radius of its own: the radius of a
pair is then the radius of the segment."""


def launch_matrix(dl: DeviceLayout, geometry: StepGeometry, matrix: wp.array,
                  device: Any) -> None:
    """The twin of `kernels.assemble` into `matrix` (R, R) fp32: `matrix[i, j]` is the velocity
    of bound ring j with unit circulation at collocation point i, along `normals[i]`, with the
    corners, collocation points and normals of `geometry` (no core). The patch columns are not
    in it."""
    rings = dl.rings
    if matrix.shape != (rings, rings):
        raise ValueError(f"launch_matrix: matrix has the shape {matrix.shape}, not "
                         f"{(rings, rings)}")
    wp.launch(influence, dim=(rings, rings), device=device,
              inputs=[geometry.collocation, geometry.normals, geometry.corners],
              outputs=[matrix])


def partial_sums(points: int, device: Any) -> wp.array:
    """A new array of the partial sums of `launch_induced` for `points` points: (points,
    `CHUNKS`) vec3. The caller makes it at build and gives it to each launch (no allocation in
    a captured graph); one array can serve each launch with that count of points, one launch at
    a time."""
    return wp.zeros((points, CHUNKS), dtype=wp.vec3, device=device)


def check_active_list(site: str, size: int, active_index: wp.array | None,
                      active_count: wp.array | None) -> None:
    """Refuse a list of active points that is not (`size`,) and (1,) int32 arrays, or that has
    only one of the two arrays. Two None: no list (each point)."""
    if (active_index is None) != (active_count is None):
        raise ValueError(f"{site}: active_index and active_count come together")
    if active_index is not None and active_count is not None and (
            active_index.shape != (size,) or active_count.shape != (1,)):
        raise ValueError(f"{site}: active_index {active_index.shape} and active_count "
                         f"{active_count.shape} are not ({size},) and (1,)")


def launch_induced(points: wp.array, point_part: wp.array, point_core: wp.array,
                   corners: wp.array, gamma: wp.array, core: wp.array, ring_part: wp.array,
                   count: int, out: wp.array, partial: wp.array, device: Any,
                   own_ring: wp.array | None = None, own_side: wp.array | None = None,
                   active_index: wp.array | None = None,
                   active_count: wp.array | None = None, image: wp.array | None = None) -> None:
    """The twin of `kernels.induced_velocity` into `out` (P,) vec3: the velocity at `points`
    (P,) vec3 of the rings 0 to `count - 1` of `corners` (Q, 4) vec3 with the circulation
    `gamma` (Q,) fp32.

    The core: `core` (Q,) vec4, the radius of segment k of each ring (0: no core); `ring_part`
    (Q,) and `point_part` (P,) int32, a ring has its core only at the points of another part;
    `point_core` (P,) fp32, the radius of each point (`NO_POINT_CORE`: none), the radius of a
    pair is the smaller of the two.

    `count` is a fixed Python int (the size of the ring array, known at build; design 19.27,
    decision 4: a launch argument is not a device value). A ring that must give no velocity has
    a circulation of 0 and finite corners. `partial` (P, `CHUNKS`) vec3: the partial sums
    (`partial_sums`), written by the first launch and read by the second. Chunk c holds the
    rings `c * chunk` to `(c + 1) * chunk - 1`, with `chunk = ceil(count / CHUNKS)`.

    `own_ring`, `own_side` (P, 2) int32, or None and None: the own segments of the points
    (ruling P9). Segment `own_side[i, n]` of ring `own_ring[i, n]` gives no velocity at point i;
    -1 and -1 for none. For the segment middles against the bound rings give
    `DeviceLayout.seg_own_ring` and `seg_own_side`; at other points give None (the kernel then
    gets NULL arrays: no allocation). The sums over the wake rings use `launch_wake_induced`.

    `active_index` (P,) int32 and `active_count` (1,) int32, or None and None: the list of the
    points to sum (the active free nodes of design 19.31, lever K3 of design
    2026-12-07-step-time): the points `active_index[0]` to `active_index[active_count[0] - 1]`.
    The launch sizes do not read the count: the sum has those of P points, and the total
    `min(P, TOTAL_BLOCKS)` blocks; the threads past the count stop. The value of `out`
    at a point that is not in the list is not written. At a point of the list the sum has the
    bits of the sum with no list (each point; the kernels then get NULL arrays).

    `image` (4,) fp32 or None: with the pose of the step (`StepInputs.surface`), `points` are
    mirror points and the sum is added to `out` as `-M` times the sum (the image, module
    docstring); give no own segments then (`reference.loads`: a mirror point has none)."""
    size = points.shape[0]
    if not 0 <= count <= corners.shape[0]:
        raise ValueError(f"launch_induced: count {count} is not in 0 to {corners.shape[0]}")
    for name, array in (("gamma", gamma), ("core", core), ("ring_part", ring_part)):
        if array.shape[0] < count:
            raise ValueError(f"launch_induced: {name} has {array.shape[0]} values, fewer than "
                             f"count {count}")
    for name, array in (("point_part", point_part), ("point_core", point_core), ("out", out)):
        if array.shape[0] != size:
            raise ValueError(f"launch_induced: {name} has {array.shape[0]} values, not the "
                             f"{size} points")
    check_active_list("launch_induced", size, active_index, active_count)
    if partial.shape != (size, CHUNKS):
        raise ValueError(f"launch_induced: partial has the shape {partial.shape}, not "
                         f"{(size, CHUNKS)} (use partial_sums)")
    if (own_ring is None) != (own_side is None):
        raise ValueError("launch_induced: own_ring and own_side come together")
    for name, array in (("own_ring", own_ring), ("own_side", own_side)):
        if array is not None and array.shape != (size, 2):
            raise ValueError(f"launch_induced: {name} has the shape {array.shape}, not "
                             f"{(size, 2)}")
    chunk = max(1, -(-count // CHUNKS))
    if image is not None and own_ring is not None:
        raise ValueError("launch_induced: a mirror point has no own segments; give image or "
                         "own_ring, not both")
    lanes = min(size, POINT_LANES)
    wp.launch(induced_chunks, dim=(lanes, CHUNKS), device=device,
              inputs=[points, point_part, point_core, own_ring, own_side, active_index,
                      active_count, corners, gamma, core, ring_part, count, chunk, lanes],
              outputs=[partial])
    _launch_total(partial, active_index, active_count, image, out, device)


def _launch_total(partial: wp.array, active_index: wp.array | None,
                  active_count: wp.array | None, image: wp.array | None, out: wp.array,
                  device: Any) -> None:
    """The last launch of a sum: the total of the partial sums into `out` (`induced_total`), or
    with `image` its image added to `out` (`image_total`)."""
    blocks = min(out.shape[0], TOTAL_BLOCKS)
    if image is None:
        wp.launch_tiled(induced_total, dim=[blocks], block_dim=TOTAL_BLOCK, device=device,
                        inputs=[partial, active_index, active_count, blocks], outputs=[out])
    else:
        wp.launch_tiled(image_total, dim=[blocks], block_dim=TOTAL_BLOCK, device=device,
                        inputs=[partial, active_index, active_count, image, blocks],
                        outputs=[out])


def launch_wake_induced(points: wp.array, point_part: wp.array, point_core: wp.array,
                        wake: WakeBuffer, core: wp.array, segs: WakeSegments, out: wp.array,
                        partial: wp.array, device: Any, active_index: wp.array | None = None,
                        active_count: wp.array | None = None, image: wp.array | None = None
                        ) -> None:
    """The velocity at `points` (P,) vec3 of all K * S rings of `wake`, into `out` (P,) vec3,
    by segment (`segments.WakeSegments` `segs`, made for the rows and strips of `wake`): the
    sum of `launch_induced` over the wake rings, with each shared line one time.

    Two launches and the total:
    1. `wake_lines` (one thread for each segment) writes `segs.pair`: ring b when the two sides
       of a merged pair are one line in the corners and radii of this sum (the same corners,
       radii and part), else `-2 - b` (-1: a segment of one ring). A step with no shed
       (`nu[0] <= 0`) keeps a row whose front is not on the aft line of the new row: that pair
       is not one line.
    2. `wake_chunks` (one thread for each chunk and point; 32 points in a warp): a pair on one
       line is one segment with `gamma[a] - gamma[b]`; a pair that is not one line is its two
       sides, each with its own circulation, corners and radius (side a, then side b). So the
       sum is that of the rings for each state of the wake; only the last bits change.

    `core` (K * S,) vec4: the radii of the rings (`wake.core`, or the radii at a free node of
    `free.FreeWake.wake_core`). The core rule of a side is that of `launch_induced`: the radius
    when `point_part` is not the part of its ring (`wake.part`), the smaller of it and
    `point_core`. `partial` (P, `CHUNKS`) vec3: the partial sums (`partial_sums`). Chunk c
    holds the segments `c * chunk` to `(c + 1) * chunk - 1`, with `chunk = ceil(M / CHUNKS)`;
    then the total of each point in the order of the chunks, so each run gives the same bits.
    `active_index`, `active_count`: the list of the points to sum, as `launch_induced`.

    A side of a ring of a row that is not live has corners 0 and circulation 0: it gives 0.
    So both kernels stop at the end of the live rows, `segs.row_end[wake.live[0] - 1]` (0 with
    no live row), read on the device (the graph is captured). The chunks stay the fixed split of
    all M segments, so each sum keeps its order and its bits. `wake_lines` stops there too: the
    flags after it are never read. The segment count M is a Python int of the build (no launch
    argument reads a device value). `segs.pair` is written by each launch: one launch at a time
    for one table.

    `image` (4,) fp32 or None: as `launch_induced` (the sum on mirror points, added as `-M`
    times the sum). The flags of `wake_lines` read only the corners, the radii and the parts of
    the rings, not the points, so they are the same for the mirror points."""
    site = "launch_wake_induced"
    size = points.shape[0]
    if segs.capacity != wake.capacity or segs.strips != wake.strips:
        raise ValueError(f"{site}: the segments are of {segs.capacity} rows of {segs.strips} "
                         f"strips, the buffer of {wake.capacity} rows of {wake.strips} strips")
    if core.shape[0] != wake.corners.shape[0]:
        raise ValueError(f"{site}: core has {core.shape[0]} values, not the "
                         f"{wake.corners.shape[0]} rings of the buffer")
    for name, array in (("point_part", point_part), ("point_core", point_core), ("out", out)):
        if array.shape[0] != size:
            raise ValueError(f"{site}: {name} has {array.shape[0]} values, not the {size} "
                             "points")
    check_active_list(site, size, active_index, active_count)
    if partial.shape != (size, CHUNKS):
        raise ValueError(f"{site}: partial has the shape {partial.shape}, not "
                         f"{(size, CHUNKS)} (use partial_sums)")
    count = segs.count
    chunk = max(1, -(-count // CHUNKS))
    # The flags "one line" come from the corners and radii that this sum reads, in the launch
    # just before it: a flag of an earlier sum is never read.
    wp.launch(wake_lines, dim=count, device=device,
              inputs=[wake.corners, core, wake.part, segs.ring_a, segs.side_a, segs.ring_b,
                      segs.row_end, wake.live, wake.gamma, segs.strips],
              outputs=[segs.pair, segs.start, segs.end, segs.part])
    lanes = min(size, POINT_LANES)
    # Blocks of 128 threads: faster than the 256 of Warp on the RTX 5060 Ti.
    wp.launch(wake_chunks, dim=(CHUNKS, lanes), device=device, block_dim=128,
              inputs=[points, point_part, point_core, active_index, active_count, wake.corners,
                      wake.gamma, core, wake.part, segs.side_a, segs.pair, segs.start, segs.end,
                      segs.part, segs.row_end, wake.live, count, chunk, lanes],
              outputs=[partial])
    _launch_total(partial, active_index, active_count, image, out, device)
