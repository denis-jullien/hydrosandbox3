"""Cavitation tables from a formula, for the tests (no XFOIL)."""

from __future__ import annotations

from typing import Any

import numpy as np

from hydrosandbox.definition.section_table import TABLE_ALPHA_DEG
from hydrosandbox.solver.cavitation_tables import (
    LIMITS,
    CavitationTable,
    cavitation_axes,
    keep_cavitation,
)
from hydrosandbox.solver.table_jobs import TableJob, table_jobs

CL_RANGE = (-1.0, 1.5)


def formula_table(job: TableJob, **limits: float) -> CavitationTable:
    """The table of `job` with a lift from -1 to 1.5 in each cell. Each limit of `LIMITS` is its
    value in `limits` (0 with no value), the same in each cell."""
    flaps, re = cavitation_axes(job)
    shape = (flaps.size, re.size, TABLE_ALPHA_DEG.size)
    lift = np.broadcast_to(np.linspace(*CL_RANGE, shape[-1]), shape).copy()
    rows = np.array([np.full(shape, limits.get(name, 0.0)) for name in LIMITS])
    return CavitationTable(job.section, job.airfoil.name, job.hinge_x_over_c, "formula", re, flaps,
                           lift, rows)


def keep_formula_tables(store: Any, craft: Any, lay: Any, solve: Any, **limits: float) -> None:
    """Keep the `formula_table` of each section of `craft` in `store`."""
    for job in table_jobs(craft, lay, solve):
        keep_cavitation(store, job, formula_table(job, **limits))
