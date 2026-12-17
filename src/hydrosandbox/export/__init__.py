"""Export of a mesh and of a result: ParaView files and PNG pictures; the picture and the motion
of a craft as arrays, for display; the built craft as a Rhino file.

`hs.export.paraview`, `hs.export.pictures`, `hs.export.points`, `hs.export.result` and
`hs.export.scene` are functions; they hide the modules of the same name. `hs.export.shape_scene`
is the picture with no mesh, for the eye only. Import the modules by
their full path: `from hydrosandbox.export.vtk import write_vtp`. `hs.export.rhino` is the
module: its function `write` writes the built craft as a Rhino file (`hs.export.rhino.write`).
"""

from hydrosandbox.export import rhino
from hydrosandbox.export.paraview import paraview
from hydrosandbox.export.pictures import pictures
from hydrosandbox.export.points import points
from hydrosandbox.export.result import result
from hydrosandbox.export.scene import (
    BodyScene,
    FlapPose,
    FlapScene,
    FrameScene,
    PartScene,
    PointMassScene,
    Poses,
    PropellerScene,
    RadarScene,
    Scene,
    ShapeScene,
    display_solve,
    frame_motion,
    mass_totals,
    outside,
    pose,
    scene,
    shape_scene,
)
from hydrosandbox.sim.body import MassTotals

__all__ = [
    "BodyScene",
    "FlapPose",
    "FlapScene",
    "FrameScene",
    "MassTotals",
    "PartScene",
    "PointMassScene",
    "Poses",
    "PropellerScene",
    "RadarScene",
    "Scene",
    "ShapeScene",
    "display_solve",
    "frame_motion",
    "mass_totals",
    "outside",
    "paraview",
    "pictures",
    "points",
    "pose",
    "result",
    "rhino",
    "scene",
    "shape_scene",
]
