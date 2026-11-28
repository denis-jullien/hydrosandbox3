"""References: a CAD or mesh file of the whole craft to show and to measure against.

A reference is a file (`.stp`, `.step`, `.stl` or `.3dm`) that a person gives under the top key
`references` of a craft file. A workbench shows it under the built craft and measures the
distance of the built parts to it. No part is made from it, and it does not change the vessel:
the identity of the vessel does not depend on it. `ReferenceSpec` is the record of one entry.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from hydrosandbox.cad import AxesMap

__all__ = ["ReferenceSpec"]


@dataclass(frozen=True)
class ReferenceSpec:
    """One reference of a craft (the key `references.<name>`).

    - `name`: the name of the entry.
    - `file`: the path of the file, resolved. The file is not copied.
    - `unit`: the length unit of the file (`mm`, `m` or `inch`).
    - `axes`: how the axes of the file map to body axes. As for a STEP source, its origin is in
      the unit of the file (`AxesMap.to_body(points_m, unit=unit)`).
    - `measure`: the built parts are measured against this reference.
    - `match`: for a part (its final name), the names of the groups of the file that it is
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
