"""The import report: where the parts of a craft came from, and how far each is from its source.

An importer writes the report. The `source_position` gate (`hydrosandbox.mesh.position`) reads
it. The report keeps the distance between each imported lifting part and the surface of its
source, in the two directions. The part is the surface that the station rule gives at its
section stations (`loft(part)` with no `eta`); the number of points around a loop is the choice
of the importer. What the gate does not see is in `hydrosandbox.mesh.position`.

- `on_surface`: from points of the loft to the source surface. A large value: the part is not
  on its source (a wrong position, a wrong axis, a wrong unit).
- `coverage`: from points of the source surface to the loft. A large value: a region of the
  source has no part (a mirrored or a missing piece).

The source points outside the two end section planes of a part are not in `coverage`: the tips
beyond the end stations, a strut cut short. `uncovered_max_m` gives the largest distance of
these points to the loft. No gate judges it.

`part_id` is the shape id of the part when it was measured: `part_shape_id(part)`
(`hydrosandbox.project.document`), the identity of the entry of the part in the shape layer of a
craft. A part whose shape changed after the measurement makes the report stale. An edit of
another layer (a joint, the travel of a flap) does not: the measure is of the loft at zero joint
angles, and the mesh reads the shape layer only (design 6.6).

The report is a name-keyed record: `of(part)` takes the part object. In a project folder it is
`import_report.json` (`hydrosandbox.project.project`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from hydrosandbox._checks import check_items, check_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.parts import LiftingPart
from hydrosandbox.errors import DuplicateName

_SHA256 = re.compile(r"[0-9a-f]{64}")
_IDENTITY = re.compile(r"[0-9a-f]{16}")


def _text(owner: str, label: str, value: object, site: str) -> str:
    """`value` as a text that is not empty."""
    if not isinstance(value, str) or not value:
        raise refused(
            owner, f"{label}={value!r} must be a text that is not empty", site, field=label
        )
    return value


@dataclass(frozen=True)
class SourceFile:
    """A file that an importer read: its path as the importer was given it, and the SHA-256 of
    its bytes (64 lowercase hex digits)."""

    path: str
    sha256: str
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        owner, site = "source file", self.declared_at
        _text(owner, "path", self.path, site)
        if not isinstance(self.sha256, str) or not _SHA256.fullmatch(self.sha256):
            raise refused(
                owner,
                f"sha256={self.sha256!r} must be 64 lowercase hex digits",
                site,
                field="sha256",
            )


@dataclass(frozen=True)
class PartDeviation:
    """The distance between the loft of one part and the surface of its source, in metres.

    - `part`: the name of the part.
    - `part_id`: `part_shape_id(part)` at the time of the measurement (the module docstring).
    - `on_surface_max_m`: the largest distance from a point of the loft to the source surface.
    - `coverage_max_m`: the largest distance from a point of the source surface to the loft.
    - `mean_m`, `p95_m`: the mean and the 95th percentile of the `on_surface` distances (from the
      loft to the source surface).
    - `points`: the number of distances, both directions.
    - `reference`: how the importer evaluated the source surface (a text for a person).
    - `uncovered_max_m`: the largest distance to the loft of the source points that are outside
      the two end section planes of the part (the tips beyond the end stations, a strut cut
      short); 0 when there are none. No gate judges it. A report written before this field
      loads with 0.
    """

    part: str
    part_id: str
    on_surface_max_m: float
    coverage_max_m: float
    mean_m: float
    p95_m: float
    points: int
    reference: str
    uncovered_max_m: float = 0.0
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        owner = f"part deviation {self.part!r}"
        _text(owner, "part", self.part, site)
        if not isinstance(self.part_id, str) or not _IDENTITY.fullmatch(self.part_id):
            raise refused(
                owner,
                f"part_id={self.part_id!r} must be an identity: 16 lowercase hex digits",
                site,
                field="part_id",
            )
        for label in ("on_surface_max_m", "coverage_max_m", "mean_m", "p95_m", "uncovered_max_m"):
            value = check_real(owner, label, getattr(self, label), site)
            if value < 0.0:
                raise refused(owner, f"{label}={value:g} must be >= 0", site, field=label)
            object.__setattr__(self, label, value)
        count = self.points
        if isinstance(count, bool) or not isinstance(count, int | np.integer) or count < 1:
            raise refused(owner, f"points={count!r} must be an integer >= 1", site, field="points")
        object.__setattr__(self, "points", int(count))
        _text(owner, "reference", self.reference, site)


@dataclass(frozen=True)
class ImportReport:
    """What an importer read and did, and the deviation of each part that it measured.

    - `kind`: the importer, as a free text that it sets (`"cad"`, `"gomboc"`).
    - `sources`: the files that it read.
    - `deviations`: one `PartDeviation` per measured part, each part one time.
    - `notes`: what the importer did not import or changed, one text per item.
    """

    kind: str
    sources: tuple[SourceFile, ...]
    deviations: tuple[PartDeviation, ...]
    notes: tuple[str, ...] = ()
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        owner, site = "import report", self.declared_at
        _text(owner, "kind", self.kind, site)
        for label, kind in (
            ("sources", SourceFile),
            ("deviations", PartDeviation),
            ("notes", str),
        ):
            items = check_items(owner, label, getattr(self, label), None, site)
            wrong = [type(item).__name__ for item in items if not isinstance(item, kind)]
            if wrong:
                raise refused(
                    owner,
                    f"{label} holds {', '.join(wrong)}; give {kind.__name__} items",
                    site,
                    field=label,
                )
            object.__setattr__(self, label, items)
        names = [deviation.part for deviation in self.deviations]
        twice = sorted({name for name in names if names.count(name) > 1})
        if twice:
            raise DuplicateName(
                f"{owner}: two deviations for the part(s) {', '.join(twice)}, declared at {site}",
                data={"owner": owner, "duplicates": twice, "site": site},
            )

    def of(self, part: LiftingPart) -> PartDeviation | None:
        """The deviation of `part` (matched by its name), or None if the report has none."""
        for deviation in self.deviations:
            if deviation.part == part.name:
                return deviation
        return None
