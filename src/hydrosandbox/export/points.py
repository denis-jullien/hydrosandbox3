"""`points`: the named points of the lifting parts of a vessel, from the geometry."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.mesh.stations import CHORD_POINTS, station_points

__all__ = ["points"]


def points(vessel: Vessel[Any]) -> Mapping[str, NDArray[np.float64]]:
    """The named points of each lifting part (foil or strut) of `vessel`, in the order of the
    parts: `<part>.first.le`, `.first.te`, `.first.qc`, `.last.le`, `.last.te` and `.last.qc`.
    Body axes, metres, at zero joint angles. The mapping and its arrays are read-only.

    `first` is section 0 of the part and `last` is its last section: the two ends of the span
    (ruling Z3 of stage 0). For a symmetric foil, listed from port to starboard, `first` is the
    port tip. `le` is the leading edge, `te` the trailing edge and `qc` the point at a quarter
    of the chord, on the chord line of the built part
    (`hydrosandbox.mesh.stations.station_points`): the points are on the loft.
    """
    found: dict[str, NDArray[np.float64]] = {}
    for part in vessel.lifting_parts():
        edges = {edge: station_points(part, CHORD_POINTS[edge]) for edge in ("le", "te", "qc")}
        for place, station in (("first", 0), ("last", -1)):
            for edge, stations in edges.items():
                point = np.array(stations[station], dtype=np.float64)
                point.setflags(write=False)
                found[f"{part.name}.{place}.{edge}"] = point
    return MappingProxyType(found)
