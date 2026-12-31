"""The merged rows of the far wake: the wake that the sums of a step read (far-wake design,
2026-12-31).

Far behind the craft a few wake rows act as one row. The state keeps each row. Each step makes
from the rows of the step a second wake with fewer rows, and the right side, the loads, the free
wake nodes and the pods read this second wake.

Sources: `leishman2006` section 10.5 (lumping of the induced effects of far elements),
`willis2006` section 5.2.3 (lumping of the far wake), `marten2015` ("Vortex concentration": the
trailing circulation is kept, the shed lines between the lumped rows go away).

The rule (`row_groups`). `behind[k]`: the distance along the body x axis from the aftmost
trailing-edge node of the craft back to the foremost leading corner of row k. `size[k]`: the
largest length of a ring of row k. From the newest row aft, a group starts at the first row that
is not in a group and takes the next rows while the sum of their sizes is not more than
`share * behind` of its first row. A row that is not behind the craft is a group of one. The
share is a choice with no source: 0.2 changes the height of a flight in waves by 0.01 mm in 2 s
(`docs/validation/step_time.md`).

A merged ring (`merged_wake`) has the leading corners of its first row and the aft corners of its
last row, so the wake stays closed. Its circulation is the mean of its rows, weighted with the
length of their rings: the trailing lines keep the integral of circulation times length. Its core
radii are those of its first row, and of its last row for the aft segment. A group of one keeps
the bits of its row."""

from __future__ import annotations

import dataclasses

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.solver.reference.wake import StepWake

_Array = NDArray[np.float64]


def _lengths(rows: _Array) -> _Array:
    """The length of each ring (K, S): between the middles of its leading and its aft side."""
    return np.linalg.norm(
        0.5 * (rows[:, :, 2] + rows[:, :, 3]) - 0.5 * (rows[:, :, 0] + rows[:, :, 1]), axis=-1)


def row_groups(rows: _Array, te_nodes: _Array, share: float) -> NDArray[np.int64]:
    """The first row of each group and, last, the count K of the rows (module docstring).

    `rows` (K, S, 4, 3): the wake rows of the step, the newest first. `te_nodes` (S, 2, 3): the
    trailing-edge nodes. `share` 0: each row is a group."""
    count = len(rows)
    if count == 0:
        return np.zeros(1, dtype=np.int64)
    behind = te_nodes[..., 0].min() - rows[:, :, :2, 0].max(axis=(1, 2))
    size = _lengths(rows).max(axis=1)
    first, row = [0], 1
    total = size[0]
    while row < count:
        total += size[row]
        if total > share * behind[first[-1]]:
            first.append(row)
            total = size[row]
        row += 1
    return np.array([*first, count], dtype=np.int64)


def merged_wake(wake: StepWake, rows: _Array, row_gamma: _Array, te_nodes: _Array,
                share: float) -> tuple[StepWake, _Array]:
    """The wake that the sums of the step read and its circulation (W',) (module docstring).

    `wake`: the wake of the step, with the rings of `rows` (K, S, 4, 3) and their radii;
    `row_gamma` (K, S). The patch of a junction stays. With `share` 0, or when no two rows are
    in one group, the result is `wake` itself."""
    first = row_groups(rows, te_nodes, share) if share > 0.0 else np.arange(len(rows) + 1)
    if len(first) - 1 == len(rows):
        return wake, row_gamma.reshape(-1)
    start, last = first[:-1], first[1:] - 1
    strips = rows.shape[1]
    corners = np.concatenate((rows[start, :, :2], rows[last, :, 2:]), axis=2)
    length = _lengths(rows)
    gamma = np.add.reduceat(length * row_gamma, start) / np.add.reduceat(length, start)
    gamma[start == last] = row_gamma[start[start == last]]
    core = part = None
    if wake.core_m is not None and wake.part is not None:
        radii = wake.core_m.reshape(-1, strips, 4)
        core = radii[start].copy()
        core[:, :, 2] = radii[last, :, 2]
        core, part = core.reshape(-1, 4), wake.part[:len(start) * strips]
    return (dataclasses.replace(wake, corners=corners.reshape(-1, 4, 3), core_m=core, part=part),
            gamma.reshape(-1))
