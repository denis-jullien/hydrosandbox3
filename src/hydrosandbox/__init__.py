"""hydrosandbox: definition side of a real-time hydrofoil-craft simulator."""

from hydrosandbox import export
from hydrosandbox._version import __version__
from hydrosandbox.conventions import CONVENTIONS, Conventions
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.frames import FrameTree, Pose
from hydrosandbox.definition.parts import (
    Flap,
    Foil,
    HeightRadar,
    Pod,
    PointMass,
    Propeller,
    RigidBody,
    Section,
    Servo,
    Shaft,
    Strut,
)
from hydrosandbox.definition.reference import ReferenceParts, reference_boat
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.describe import describe
from hydrosandbox.errors import (
    DuplicateName,
    GateFailed,
    HsError,
    InvalidDefinition,
    InvalidGeometry,
    LooksLikeDegrees,
    MissingKeys,
    UnitMismatch,
    UnknownKeys,
)
from hydrosandbox.flight import FlightQuantities, flight
from hydrosandbox.handles import BODY, Control, Frame, Handle, Quantity, Signal
from hydrosandbox.mesh.lattice import LatticeMesh
from hydrosandbox.mesh.mesh import Mesh, mesh, mesh_unchecked
from hydrosandbox.mesh.plan import MeshPlan, PartPlan
from hydrosandbox.project.document import compare
from hydrosandbox.project.project import Project

__all__ = [
    "BODY",
    "CONVENTIONS",
    "Airfoil",
    "Control",
    "Conventions",
    "DuplicateName",
    "Flap",
    "FlightQuantities",
    "Foil",
    "Frame",
    "FrameTree",
    "GateFailed",
    "Handle",
    "HeightRadar",
    "HsError",
    "InvalidDefinition",
    "InvalidGeometry",
    "LatticeMesh",
    "LooksLikeDegrees",
    "Mesh",
    "MeshPlan",
    "MissingKeys",
    "PartPlan",
    "Pod",
    "PointMass",
    "Pose",
    "Project",
    "Propeller",
    "Quantity",
    "ReferenceParts",
    "RigidBody",
    "Section",
    "Servo",
    "Shaft",
    "Signal",
    "Strut",
    "UnitMismatch",
    "UnknownKeys",
    "Vessel",
    "__version__",
    "compare",
    "describe",
    "export",
    "flight",
    "mesh",
    "mesh_unchecked",
    "reference_boat",
]
