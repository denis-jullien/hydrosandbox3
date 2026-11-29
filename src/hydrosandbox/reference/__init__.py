"""References: a CAD or mesh file of the whole craft to show and to measure against.

A reference is a file (`.stp`, `.step`, `.stl` or `.3dm`) that a person gives under the top key
`references` of a craft file. A workbench shows it under the built craft and measures the
distance of the built parts to it. No part is made from it, and it does not change the vessel:
the identity of the vessel does not depend on it. `ReferenceSpec` is the record of one entry.
`read(spec)` gives a `Reference`: the triangles of the file in body axes and metres, with their
`Group`s (`hydrosandbox.reference.reader`). `distance(points_body_m, reference, cap_m=...)`
gives the distance of points to its triangles and `summary` the numbers of one part
(`hydrosandbox.reference.distance`; `hydrosandbox.craft.distances` measures the parts of a
craft).
"""

from hydrosandbox.reference.distance import Distance, PartSummary, distance, summary
from hydrosandbox.reference.reader import Group, Reference, read
from hydrosandbox.reference.spec import ReferenceSpec

__all__ = ["Distance", "Group", "PartSummary", "Reference", "ReferenceSpec", "distance", "read",
           "summary"]
