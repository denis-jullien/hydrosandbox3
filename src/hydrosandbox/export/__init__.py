"""Export of a mesh and of a result: ParaView files and PNG pictures; the picture and the motion
of a craft as arrays, for display; the built craft as a Rhino file.

`hs.export.paraview`, `hs.export.pictures`, `hs.export.points`, `hs.export.result` and
`hs.export.scene` are functions; they hide the modules of the same name. `hs.export.shape_scene`
is the picture with no mesh, for the eye only. `hs.export.moving_faces`, `surface_motion` and
`face_cells` give the loft faces that turn with each flap and moving panel, their turn, and the
strip and the ring of each loft face (`hydrosandbox.export.surfaces`). Import the modules by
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
from hydrosandbox.export.surfaces import (
    FaceCells,
    MovingFaces,
    face_cells,
    moving_faces,
    surface_motion,
)
from hydrosandbox.sim.body import MassTotals

__all__ = [
    "BodyScene",
    "FaceCells",
    "FlapPose",
    "FlapScene",
    "FrameScene",
    "MassTotals",
    "MovingFaces",
    "PartScene",
    "PointMassScene",
    "Poses",
    "PropellerScene",
    "RadarScene",
    "Scene",
    "ShapeScene",
    "display_solve",
    "face_cells",
    "frame_motion",
    "mass_totals",
    "moving_faces",
    "outside",
    "paraview",
    "pictures",
    "points",
    "pose",
    "result",
    "rhino",
    "scene",
    "shape_scene",
    "surface_motion",
]
