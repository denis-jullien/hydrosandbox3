"""hydrosandbox: definition side of a real-time hydrofoil-craft simulator."""

from hydrosandbox import cad, export, importers
from hydrosandbox._version import __version__
from hydrosandbox.conventions import CONVENTIONS, Conventions
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.frames import FrameTree, Joint, Pose
from hydrosandbox.definition.parts import (
    Flap,
    Foil,
    HeightRadar,
    LiftingPart,
    Mat3,
    Part,
    Pod,
    PointMass,
    Propeller,
    RigidBody,
    Section,
    Servo,
    Shaft,
    Strut,
    Vec3,
)
from hydrosandbox.definition.reference import ReferenceParts, reference_boat
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.describe import Description, describe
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
from hydrosandbox.mesh.gates import GateReport, GateResult
from hydrosandbox.mesh.import_report import ImportReport, PartDeviation, SourceFile
from hydrosandbox.mesh.lattice import LatticeMesh
from hydrosandbox.mesh.loft import Loft
from hydrosandbox.mesh.mesh import Mesh, mesh, mesh_unchecked
from hydrosandbox.mesh.plan import MeshPlan, PartPlan
from hydrosandbox.project.document import compare, from_document, identity, to_document
from hydrosandbox.project.project import Project

__all__ = [
    "BODY",
    "CONVENTIONS",
    "Airfoil",
    "Control",
    "Conventions",
    "Description",
    "DuplicateName",
    "Flap",
    "FlightQuantities",
    "Foil",
    "Frame",
    "FrameTree",
    "GateFailed",
    "GateReport",
    "GateResult",
    "Handle",
    "HeightRadar",
    "HsError",
    "ImportReport",
    "InvalidDefinition",
    "InvalidGeometry",
    "Joint",
    "LatticeMesh",
    "LiftingPart",
    "Loft",
    "LooksLikeDegrees",
    "Mat3",
    "Mesh",
    "MeshPlan",
    "MissingKeys",
    "Part",
    "PartDeviation",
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
    "SourceFile",
    "Strut",
    "UnitMismatch",
    "UnknownKeys",
    "Vec3",
    "Vessel",
    "__version__",
    "cad",
    "compare",
    "describe",
    "export",
    "flight",
    "from_document",
    "identity",
    "importers",
    "mesh",
    "mesh_unchecked",
    "reference_boat",
    "to_document",
]
