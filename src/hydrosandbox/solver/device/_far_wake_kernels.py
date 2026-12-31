# pyright: reportInvalidTypeForm=false
# See `_wake_kernels.py` for this rule.
"""The Warp kernels of the merged rows of the far wake (`far_wake`): the twins of
`reference.far_wake.row_groups` and `merged_wake`. fp32. Ring `k * S + s` is row k, strip s."""

import warp as wp


@wp.func
def ring_length(corners: wp.array2d(dtype=wp.vec3), ring: int) -> float:
    """The length of a ring: between the middles of its leading and its aft side."""
    return wp.length(0.5 * (corners[ring, 2] + corners[ring, 3])
                     - 0.5 * (corners[ring, 0] + corners[ring, 1]))


@wp.kernel
def row_places(
    corners: wp.array2d(dtype=wp.vec3),
    te_nodes: wp.array2d(dtype=wp.vec3),
    live: wp.array(dtype=wp.int32),
    strips: int,
    front: wp.array(dtype=wp.float32),
    size: wp.array(dtype=wp.float32),
    aftmost: wp.array(dtype=wp.float32),
):
    """One thread for each (row k, strip s) of a live row: `front[k]`, the largest body x of the
    leading corners, and `size[k]`, the largest length of a ring; the threads of row 0 also
    write `aftmost[0]`, the smallest body x of the trailing-edge nodes. The largest and the
    smallest value do not depend on the order of the threads."""
    k, s = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    if k >= live[0]:
        return
    if k == 0:
        wp.atomic_min(aftmost, 0, wp.min(te_nodes[s, 0][0], te_nodes[s, 1][0]))
    ring = k * strips + s
    wp.atomic_max(front, k, wp.max(corners[ring, 0][0], corners[ring, 1][0]))
    wp.atomic_max(size, k, ring_length(corners, ring))


@wp.kernel
def group_rows(
    front: wp.array(dtype=wp.float32),
    size: wp.array(dtype=wp.float32),
    aftmost: wp.array(dtype=wp.float32),
    live: wp.array(dtype=wp.int32),
    share: float,
    first: wp.array(dtype=wp.int32),
    groups: wp.array(dtype=wp.int32),
):
    """One thread: `first[g]`, the first row of group g, `first[G]` the count of the live rows,
    and `groups[0]` = G, the live rows of the merged wake."""
    low = aftmost[0]
    count = live[0]
    group = int(0)  # noqa: UP018, RUF046  (Warp: a dynamic variable)
    row = int(0)  # noqa: UP018, RUF046
    while row < count:
        first[group] = row
        room = share * (low - front[row])
        total = size[row]
        row += 1
        while row < count and total + size[row] <= room:
            total += size[row]
            row += 1
        group += 1
    first[group] = count
    groups[0] = group


@wp.kernel
def merge_rows(
    first: wp.array(dtype=wp.int32),
    groups: wp.array(dtype=wp.int32),
    strips: int,
    corners: wp.array2d(dtype=wp.vec3),
    gamma: wp.array(dtype=wp.float32),
    core: wp.array(dtype=wp.vec4),
    out_corners: wp.array2d(dtype=wp.vec3),
    out_gamma: wp.array(dtype=wp.float32),
    out_core: wp.array(dtype=wp.vec4),
):
    """One thread for each (group g, strip s): the merged ring (`merged_wake`). A ring of a row
    that is not live gets zeros."""
    g, s = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    ring = g * strips + s
    if g >= groups[0]:
        for corner in range(4):
            out_corners[ring, corner] = wp.vec3(0.0)
        out_gamma[ring] = 0.0
        out_core[ring] = wp.vec4(0.0)
        return
    a = first[g] * strips + s
    b = (first[g + 1] - 1) * strips + s
    out_corners[ring, 0] = corners[a, 0]
    out_corners[ring, 1] = corners[a, 1]
    out_corners[ring, 2] = corners[b, 2]
    out_corners[ring, 3] = corners[b, 3]
    if a == b:
        out_gamma[ring] = gamma[a]
        out_core[ring] = core[a]
        return
    total = float(0.0)  # noqa: UP018
    weight = float(0.0)  # noqa: UP018
    for k in range(first[g], first[g + 1]):
        length = ring_length(corners, k * strips + s)
        total += length * gamma[k * strips + s]
        weight += length
    out_gamma[ring] = total / weight
    out_core[ring] = wp.vec4(core[a][0], core[a][1], core[b][2], core[a][3])  # pyright: ignore
