"""Section tables: 2-D coefficients of one airfoil, made offline (design 19.36).

A `SectionTable` holds the lift, drag and moment coefficients of one airfoil section, for two
settings of the boundary layer (`SETTINGS`), on a grid of incidence, Reynolds number and flap
angle. A tool made it (for example NeuralFoil); the simulator only reads the file. No file of
`src/` imports that tool.

A table is a file `<section>.npz`. `<section>` is `section_id(airfoil)`: it comes from the
coordinates of the airfoil, not from its name, so a renamed airfoil keeps its table.

Axes of the arrays `cl`, `cd`, `cm` and `confidence`, in this order: setting (`SETTINGS`), flap
(`flap_rad`), Reynolds number (`re`), incidence (`alpha_deg`). A table of an airfoil with no
flap has one flap value, 0.0.
"""

from __future__ import annotations

import hashlib
import math
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.errors import InvalidDefinition

SETTINGS: Final = ("free", "tripped")
"""The two settings of the first axis of the arrays: free transition, and transition forced
near the leading edge (design 19.36)."""

# The rules of the table maker (`scripts/make_tables.py`, design 6.5). The maker reads them from
# here, so that the package and the maker have one copy. Raise `TABLE_MAKER_VERSION` by hand
# when a change can change a table that the maker makes (the rule is in its docstring): the
# version is in the key of each kept table.

TABLE_MAKER_VERSION: Final = 1
"""The version of the table maker, a number raised by hand (design 6.5, 6.6). It is in the key
of each kept table (`hydrosandbox.solver.table_jobs`).

Raise it by 1 when a change can change a table that the maker makes: a change of the code of
`scripts/make_tables.py` that gives other values or another order, a grid (`TABLE_ALPHA_DEG`,
`TABLE_RE_RATIO`, `TABLE_FLAP_STEP_DEG`, `table_re_axis`, `table_flap_axis`), `TABLE_N_CRIT`,
`TABLE_TRIP`, `TABLE_FREE_XTR`, `TABLE_MODEL`, the tool (`TABLE_TOOL`), or the Reynolds grid of
the key (`RE_GRID_STEPS` of `hydrosandbox.solver.table_jobs`: the key holds the grid lines `k`
and not the step, so a new step keeps the keys and changes their ranges; the read of an old
table then refuses it). Do not raise it for an edit of the maker that gives the same values in the same order: the test
`tests/solver/test_make_tables.py::test_the_maker_makes_the_minipoc_table_of_today` (in the
environment `tables`) compares a made table with the table of today bit for bit. A raise for no
change drops each kept table.

When you update NeuralFoil or aerosandbox: change the pin of NeuralFoil in `pixi.toml`, make the
lock again (`pixi.lock`; aerosandbox comes with NeuralFoil), write the two versions of the lock
in `TABLE_TOOL`, and raise this version by 1. The maker refuses to start when the installed
versions are not those of `TABLE_TOOL`. A kept table of an older version is not read: its key
is another key."""

TABLE_TOOL: Final = "scripts/make_tables.py, neuralfoil 0.3.3 xlarge, aerosandbox 4.2.10"
"""The tool text of a made table (`SectionTable.tool`): the maker, the NeuralFoil version and
model, and the aerosandbox version (the two versions of `pixi.lock`). The maker writes it in each
table and refuses to start when the installed versions are not these. A kept table with another
tool text is refused when it is read and when it is kept (`hydrosandbox.solver.table_jobs`)."""

TABLE_ALPHA_DEG: Final = np.arange(-16.0, 20.0 + 0.25, 0.5)
"""The incidence axis of a made table: -16 to +20 deg in steps of 0.5 (a call of the plan
`2026-11-27-force-balance`). Read-only."""
TABLE_ALPHA_DEG.setflags(write=False)

TABLE_RE_RATIO: Final = 1.5
"""The largest ratio between two neighbour nodes of the Reynolds axis (a call of the plan
`2026-11-27-force-balance`)."""

TABLE_FLAP_STEP_DEG: Final = 5.0
"""The largest step of the flap axis, deg (a call of the plan `2026-11-27-force-balance`)."""

TABLE_N_CRIT: Final = 9.0
"""The amplification factor of the free setting of a made table (design 19.36)."""

TABLE_TRIP: Final = 0.05
"""The place of the forced transition of the tripped setting, on the two sides (design
19.36)."""

TABLE_FREE_XTR: Final = 1.0
"""The place of the transition of the free setting given to the maker, on the two sides: the
trailing edge, so the transition is free (design 19.36). A table has no field for it."""

TABLE_MODEL: Final = "xlarge"
"""The NeuralFoil model of the maker (design 19.36)."""


def table_re_axis(low: float, high: float) -> NDArray[np.float64]:
    """The Reynolds axis of a made table from `low` to `high`: uniform in `log10`, with a ratio
    of `TABLE_RE_RATIO` at most between two nodes, 2 nodes or more."""
    count = max(2, math.ceil(math.log(high / low) / math.log(TABLE_RE_RATIO) - 1e-9) + 1)
    return np.logspace(math.log10(low), math.log10(high), count)


def table_flap_axis(limits_rad: tuple[float, float]) -> NDArray[np.float64]:
    """The flap axis of a made table over the travel `limits_rad`: uniform, with a step of
    `TABLE_FLAP_STEP_DEG` at most, 2 nodes or more. The ends are the ends of the travel."""
    span_deg = math.degrees(limits_rad[1] - limits_rad[0])
    count = max(2, math.ceil(span_deg / TABLE_FLAP_STEP_DEG - 1e-9) + 1)
    return np.linspace(limits_rad[0], limits_rad[1], count)

_AXIS_TOL = 1e-6
"""A relative tolerance on the step of an axis that must be uniform."""

_ARRAYS = ("alpha_deg", "re", "flap_rad", "cl", "cd", "cm", "confidence")


def section_id(airfoil: Airfoil) -> str:
    """16 hex digits that name the shape of `airfoil`.

    They come from the coordinates `upper` and `lower` only, not from the name. The numbers
    have 9 significant digits, as in `hydrosandbox.project.document.identity`.
    """
    # Imported here: the document module imports the definition package.
    from hydrosandbox.project.document import identity

    return identity(
        {
            "upper": [list(point) for point in airfoil.upper],
            "lower": [list(point) for point in airfoil.lower],
        }
    )


HINGE_TOLERANCE = 1e-9
"""Two hinge places are one place when they differ by less than this (a call of the plan
`2026-11-27-force-balance`)."""


def same_hinge(first: float | None, second: float | None) -> bool:
    """True when two hinge places are the same: both None, or both numbers within
    `HINGE_TOLERANCE`."""
    if first is None or second is None:
        return first is None and second is None
    return abs(first - second) < HINGE_TOLERANCE


def uniform_step(axis: NDArray[np.float64]) -> float | None:
    """The step of `axis` when it is increasing and uniform, or None when it is not.

    A relative tolerance of `1e-6` on the steps. An axis of one value has the step 1.0. One rule
    for the file reader and for the drag branch (a branch reads an axis by index).
    """
    if axis.size <= 1:
        return 1.0
    steps = np.diff(axis)
    if np.any(steps <= 0) or np.ptp(steps) > _AXIS_TOL * steps.max():
        return None
    return float(steps.mean())


def _frozen(value: ArrayLike, shape: tuple[int, ...] | None = None) -> NDArray[np.float64]:
    array = np.array(value, dtype=np.float64)
    if shape is not None and array.shape != shape:
        raise InvalidDefinition(
            f"section table: an array has shape {array.shape}, the axes need {shape}",
            data={"shape": array.shape, "need": shape},
        )
    array.setflags(write=False)
    return array


@dataclass(frozen=True, eq=False)
class SectionTable:
    """The 2-D coefficients of one airfoil section.

    - `section`: `section_id` of the airfoil. `name`: the name of the airfoil when it was made.
    - `hinge_x_over_c`: the hinge of the flap of the table, None when the table has no flap.
    - `tool`: the text that names the tool and its version, and the model.
    - `n_crit`: the amplification factor of the free setting. `trip_x_over_c`: the place of the
      forced transition of the tripped setting, on the two sides.
    - `alpha_deg (A,)`, `re (R,)`, `flap_rad (F,)`: the axes. `F` is 1 (value 0.0) when the
      hinge is None. A positive flap angle moves the trailing edge toward the lower side.
    - `cl`, `cd`, `cm`, `confidence`: each `(2, F, R, A)`, the first axis in the order of
      `SETTINGS`. The arrays are read-only.

    `digest` is a short fingerprint of all the fields.
    """

    section: str
    name: str
    hinge_x_over_c: float | None
    tool: str
    n_crit: float
    trip_x_over_c: float
    alpha_deg: NDArray[np.float64]
    re: NDArray[np.float64]
    flap_rad: NDArray[np.float64]
    cl: NDArray[np.float64]
    cd: NDArray[np.float64]
    cm: NDArray[np.float64]
    confidence: NDArray[np.float64]

    def __post_init__(self) -> None:
        for name in ("alpha_deg", "re", "flap_rad"):
            axis = _frozen(getattr(self, name))
            if axis.ndim != 1 or axis.size == 0:
                raise InvalidDefinition(
                    f"section table: {name} must hold one value or more in one dimension",
                    data={"axis": name},
                )
            object.__setattr__(self, name, axis)
        if self.hinge_x_over_c is None and self.flap_rad.shape != (1,):
            raise InvalidDefinition(
                "section table: a table with no hinge has one flap value, 0.0",
                data={"flap_count": int(self.flap_rad.size)},
            )
        shape = (len(SETTINGS), self.flap_rad.size, self.re.size, self.alpha_deg.size)
        for name in ("cl", "cd", "cm", "confidence"):
            object.__setattr__(self, name, _frozen(getattr(self, name), shape))

    @property
    def digest(self) -> str:
        """16 hex digits of the SHA-256 of all the fields. Arrays enter as little-endian fp64
        with their shape; a text enters as UTF-8 with its length."""
        sha = hashlib.sha256()

        def text(value: str) -> None:
            raw = value.encode()
            sha.update(struct.pack("<q", len(raw)) + raw)

        def number(value: float | None) -> None:
            sha.update(b"N" if value is None else b"F" + struct.pack("<d", value))

        text(self.section)
        text(self.name)
        number(self.hinge_x_over_c)
        text(self.tool)
        number(self.n_crit)
        number(self.trip_x_over_c)
        for name in _ARRAYS:
            array: NDArray[np.float64] = getattr(self, name)
            sha.update(struct.pack(f"<q{array.ndim}q", array.ndim, *array.shape))
            sha.update(np.ascontiguousarray(array, dtype="<f8").tobytes())
        return sha.hexdigest()[:16]

    def file_arrays(self) -> dict[str, Any]:
        """The arrays of the file of the table, by name: `read` reads them. A text is a 0-d
        array of text; a hinge of None is NaN."""
        hinge = np.nan if self.hinge_x_over_c is None else self.hinge_x_over_c
        return {
            "section": np.asarray(self.section),
            "name": np.asarray(self.name),
            "hinge_x_over_c": np.asarray(hinge),
            "tool": np.asarray(self.tool),
            "n_crit": np.asarray(self.n_crit),
            "trip_x_over_c": np.asarray(self.trip_x_over_c),
            **{name: getattr(self, name) for name in _ARRAYS},
        }

    def write(self, path: Path) -> None:
        """Write the table to the file `path` (`<section>.npz`)."""
        np.savez_compressed(path, **self.file_arrays())

    @classmethod
    def from_arrays(cls, arrays: Mapping[str, Any], where: str) -> SectionTable:
        """The table of the arrays of a table file (`file_arrays`). Raise `InvalidDefinition`
        when the axis `re` is not uniform in `log10` or the axis `flap_rad` is not uniform (a
        branch reads them by index); the message names `where`."""
        hinge = float(arrays["hinge_x_over_c"])
        table = cls(
            section=str(arrays["section"]),
            name=str(arrays["name"]),
            hinge_x_over_c=None if np.isnan(hinge) else hinge,
            tool=str(arrays["tool"]),
            n_crit=float(arrays["n_crit"]),
            trip_x_over_c=float(arrays["trip_x_over_c"]),
            **{name: arrays[name] for name in _ARRAYS},
        )
        for name, axis in (("re", np.log10(table.re)), ("flap_rad", table.flap_rad)):
            if uniform_step(axis) is None:
                raise InvalidDefinition(
                    f"section table {where}: the axis {name} is not uniform and increasing",
                    data={"axis": name, "path": where},
                )
        return table

    @classmethod
    def read(cls, path: Path) -> SectionTable:
        """Read a table from `path`. Raise `InvalidDefinition` when the axis `re` is not uniform
        in `log10` or the axis `flap_rad` is not uniform (a branch reads them by index)."""
        with np.load(path, allow_pickle=False) as file:
            return cls.from_arrays({name: file[name] for name in file.files}, str(path))


def read_section_tables(folder: Path) -> tuple[SectionTable, ...]:
    """Each `*.npz` file of `folder` as a `SectionTable`, in the order of the file names."""
    files: Sequence[Path] = sorted(Path(folder).glob("*.npz"), key=lambda path: path.name)
    return tuple(SectionTable.read(path) for path in files)
