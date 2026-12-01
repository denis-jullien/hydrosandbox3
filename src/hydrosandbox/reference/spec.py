"""`ReferenceSpec`: the record of one reference file of a craft, and `numbered`: the rule of
the names of the groups that `match` gives."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from hydrosandbox.cad import AxesMap

__all__ = ["ReferenceSpec", "numbered"]


@dataclass(frozen=True)
class ReferenceSpec:
    """One reference file of a craft.

    - `name`: the name of the reference. In one call of `hs.reference.distances`, each reference
      has its own name.
    - `file`: the path of the file. The file is not copied.
    - `unit`: the length unit of the file (`mm`, `m` or `inch`).
    - `axes`: how the axes of the file map to body axes. As for a STEP source, its origin is in
      the unit of the file (`AxesMap.to_body(points_m, unit=unit)`).
    - `measure`: the built parts are measured against this reference.
    - `match`: for a part (its name in the vessel), the names of the groups of the file that it is
      measured against. An empty tuple: the part is not measured against this reference. A part
      that is not in `match` is measured against all groups. Read-only.
    - `deflection_m`: the largest distance of the triangles from the surface of a CAD file, in
      metres; None: the reader chooses it from the size of the model.
    """

    name: str
    file: Path
    unit: str
    axes: AxesMap
    measure: bool
    match: Mapping[str, tuple[str, ...]]
    deflection_m: float | None

    def __post_init__(self) -> None:  # the record cannot change
        groups: Mapping[str, Iterable[str]] = self.match
        object.__setattr__(self, "match", MappingProxyType(
            {part: tuple(names) for part, names in groups.items()}))


def numbered(names: Sequence[str]) -> list[str]:
    """The names with `#2`, `#3`, ... on the second, third, ... use of one name, in the order of
    `names` (the order of the groups of a reference: for a STEP file the order of the kernel):
    the names of the groups of a reference, as `match` gives them."""
    seen: dict[str, int] = {}
    out: list[str] = []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        out.append(name if seen[name] == 1 else f"{name}#{seen[name]}")
    return out
