"""CAD: read a STEP file, cut a solid with a plane, measure a distance.

`open_step` opens a file in the CAD kernel (gmsh with OpenCASCADE, an optional dependency) and
gives a `CadSession`. Only `hydrosandbox.cad.kernel` imports gmsh, inside its functions: this
package imports without it.
"""

from hydrosandbox.cad.session import AxesMap, CadSession, SectionCut, SolidInfo, open_step

__all__ = ["AxesMap", "CadSession", "SectionCut", "SolidInfo", "open_step"]
