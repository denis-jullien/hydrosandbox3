"""References: a CAD or mesh file of the whole craft, to measure the built parts against.

A reference is a file (`.stp`, `.step`, `.stl` or `.3dm`) that a person gives with a craft.
`distances` measures the distance of the built parts to it. No part is made from it, and it does
not change the shape of the craft: only the references layer of the craft holds it
(`hs.Craft.ids`). `hs.Reference` (`hydrosandbox.definition.reference_file`) is the record of one
reference: the file and its placement (`hs.Placement`). `read(reference)` gives a
`ReferenceMesh`: the triangles of the file in body axes and metres, with their `Group`s
(`hydrosandbox.reference.reader`). With a store,
`key(reference, budget)` names the result of a read (`BUDGET` is the default budget) and
`kept(name, key, store)` gives it back with no read of the file.
`distance(points_body_m, reference, cap_m=...)` gives the distance of points to its triangles
and `summary` the numbers of one part (the module `hydrosandbox.reference.measure`).
`distances(references, mesh, tolerance_m=...)` measures each foil, strut and pod of a mesh
against `references`, a craft (its references) or a list of `hs.Reference` (the module
`hydrosandbox.reference.distances`).

`hs.reference.distances` is the function: it hides the module of the same name as an attribute
of the package, so `import hydrosandbox.reference.distances as m` also gives the function. Import
a name of the module by its full path: `from hydrosandbox.reference.distances import
CAP_OF_SIZE`.
"""

from hydrosandbox.reference.distances import distances
from hydrosandbox.reference.measure import Distance, PartSummary, distance, summary
from hydrosandbox.reference.reader import BUDGET, Group, ReferenceMesh, kept, key, read

__all__ = ["BUDGET", "Distance", "Group", "PartSummary", "ReferenceMesh", "distance",
           "distances", "kept", "key", "read", "summary"]
