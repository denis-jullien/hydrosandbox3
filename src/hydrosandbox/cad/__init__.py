"""CAD: read a STEP file, cut a solid with a plane, measure a distance.

`open_step(path, placement)` opens a file in the CAD kernel (OpenCascade through the package OCP,
an optional dependency), placed by an `hs.Placement`, and gives a `CadSession`. `hs.SolidFile`
gives the parts of the solid kind (`hydrosandbox.cad.solid_file`). Only
`hydrosandbox.cad.kernel` imports OCP, inside its functions: this package imports without it.
"""

from hydrosandbox.cad.session import (
    CadSession,
    SectionCut,
    SectionLoop,
    SolidInfo,
    open_step,
    section_of,
)

__all__ = [
    "CadSession",
    "SectionCut",
    "SectionLoop",
    "SolidInfo",
    "open_step",
    "section_of",
]
