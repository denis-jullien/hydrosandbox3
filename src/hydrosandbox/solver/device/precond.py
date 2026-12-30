"""The own blocks of the solve preconditioner made again on the device, from the device matrix
of the step (block Jacobi: the inverse of each rigid group block of the matrix that the solve
uses). The kernel is `_precond_kernels.invert_blocks`; its method and sources are in its module
docstring.

The rule for group g: make the block when `force[0] != 0`, or when the dry flag of a ring of g
differs from `made_dry` (the dry set at which the block was made). The arrays are made at the
build; the launch reads no device value on the host, so it can be in a captured graph.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import NDArray

from hydrosandbox.solver.device._precond_kernels import PRECOND_BLOCK, invert_blocks


@dataclass(frozen=True, eq=False)
class BlockInverse:
    """The device arrays of the block inverse (G groups, R rings, N the largest block):
    `index` (R,) the rings by group; `offsets`, `sizes` (G,); `force` (1,) (not 0: make each
    block); `made_dry` (R,) (the dry set at which the block was made; -1 forces the block);
    the work arrays `work` (G, N, N) fp32, `column` and `peak` (G, N) fp32, `pivot` (G, N) and
    `want`, `bad` (G,) int32; and the ints `groups` G and `largest` N. All int arrays are int32."""

    index: wp.array
    offsets: wp.array
    sizes: wp.array
    force: wp.array
    made_dry: wp.array
    work: wp.array
    column: wp.array
    pivot: wp.array
    peak: wp.array
    want: wp.array
    bad: wp.array
    groups: int
    largest: int


def make_block_inverse(ring_group: NDArray[Any], groups: int, device: Any) -> BlockInverse:
    """The arrays for the groups of `ring_group` (R,). `made_dry` starts at -1 for each ring
    and `force` at 0: the first launch makes each block."""
    members = [np.flatnonzero(np.asarray(ring_group) == g) for g in range(groups)]
    sizes = np.array([len(m) for m in members], dtype=np.int32)
    largest = int(sizes.max())
    offsets = np.concatenate([[0], np.cumsum(sizes)[:-1]]).astype(np.int32)
    rings = len(ring_group)
    return BlockInverse(
        index=wp.array(np.concatenate(members).astype(np.int32), dtype=wp.int32, device=device),
        offsets=wp.array(offsets, dtype=wp.int32, device=device),
        sizes=wp.array(sizes, dtype=wp.int32, device=device),
        force=wp.zeros(1, dtype=wp.int32, device=device),
        made_dry=wp.full(rings, -1, dtype=wp.int32, device=device),
        work=wp.zeros((groups, largest, largest), dtype=wp.float32, device=device),
        column=wp.zeros((groups, largest), dtype=wp.float32, device=device),
        pivot=wp.zeros((groups, largest), dtype=wp.int32, device=device),
        peak=wp.zeros((groups, largest), dtype=wp.float32, device=device),
        want=wp.zeros(groups, dtype=wp.int32, device=device),
        bad=wp.zeros(groups, dtype=wp.int32, device=device),
        groups=groups,
        largest=largest,
    )


def launch_block_inverse(
    arrays: BlockInverse,
    matrix: wp.array,
    dry: wp.array,
    preconditioner: wp.array,
    out: wp.array,
    slot: int,
    device: Any,
) -> None:
    """One launch of `invert_blocks`: G blocks of `PRECOND_BLOCK` threads. `out[slot + g]` is
    0.0 (block g not made), 1.0 (made) or 2.0 (made as the identity). `matrix` and
    `preconditioner` are (R, R) fp32, `dry` is (R,) int32. `ValueError` on a shape that does
    not fit, and on a device that is not a CUDA device (the barrier is CUDA only)."""
    if not wp.get_device(device).is_cuda:
        raise ValueError(f"launch_block_inverse: the device {device!r} is not a CUDA device")
    rings = arrays.index.shape[0]
    for name, array in (("matrix", matrix), ("preconditioner", preconditioner)):
        if array.shape != (rings, rings):
            raise ValueError(
                f"launch_block_inverse: {name} has the shape {array.shape}, not {(rings, rings)}"
            )
    if dry.shape != (rings,):
        raise ValueError(f"launch_block_inverse: dry has the shape {dry.shape}, not {(rings,)}")
    if out.shape[0] < slot + arrays.groups:
        raise ValueError(
            f"launch_block_inverse: out has {out.shape[0]} entries, "
            f"{slot + arrays.groups} needed"
        )
    wp.launch(
        invert_blocks,
        dim=arrays.groups * int(PRECOND_BLOCK),
        block_dim=int(PRECOND_BLOCK),
        device=device,
        inputs=[
            matrix, dry, arrays.index, arrays.offsets, arrays.sizes, arrays.force, int(slot),
            arrays.work, arrays.column, arrays.pivot, arrays.peak, arrays.want, arrays.bad,
        ],
        outputs=[arrays.made_dry, preconditioner, out],
    )
