"""CAD: read a STEP file, cut a solid with a plane, measure a distance, bind solids to parts.

`open_step(path, placement)` opens a file in the CAD kernel (OpenCascade through the package OCP,
an optional dependency), placed by an `hs.Placement`, and gives a `CadSession`. `hs.SolidFile`
gives the parts of the solid kind (`hydrosandbox.cad.solid_file`). A `Binding` says
which solid makes which part; `apply` makes the parts and `deviation` measures the distance of a
part to the CAD surface
(`hydrosandbox.cad.binding`). Only `hydrosandbox.cad.kernel` imports OCP, inside its functions:
this package imports without it.
"""

from hydrosandbox.cad.binding import (
    Binding,
    BoundParts,
    LiftingBinding,
    PodBinding,
    apply,
    deviation,
    find_solid,
)
from hydrosandbox.cad.session import (
    CadSession,
    SectionCut,
    SectionLoop,
    SolidInfo,
    open_step,
    section_of,
)

__all__ = [
    "Binding",
    "BoundParts",
    "CadSession",
    "LiftingBinding",
    "PodBinding",
    "SectionCut",
    "SectionLoop",
    "SolidInfo",
    "apply",
    "deviation",
    "find_solid",
    "open_step",
    "section_of",
]
