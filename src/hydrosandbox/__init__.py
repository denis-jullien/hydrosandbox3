"""hydrosandbox: definition side of a real-time hydrofoil-craft simulator."""

from hydrosandbox import cad, export, importers, reference, store
from hydrosandbox._version import __version__, code_id
from hydrosandbox.case.cases import Captive, Prescribed, SineGust
from hydrosandbox.case.laws import Hold, Samples, Sine, Step
from hydrosandbox.case.result import Result
from hydrosandbox.conventions import CONVENTIONS, Conventions
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.frames import FrameTree, Joint, Pose
from hydrosandbox.definition.parts import (
    Flap,
    Foil,
    HeightRadar,
    LiftingPart,
    Mat3,
    OpenWater,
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
from hydrosandbox.definition.section_table import (
    SectionTable,
    read_section_tables,
    section_id,
)
from hydrosandbox.definition.shape import Corner, Shape, Station
from hydrosandbox.definition.typed_shape import StationFrames, TypedShape
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.describe import Description, describe
from hydrosandbox.errors import (
    DuplicateName,
    GateFailed,
    HsError,
    IllPosedTrim,
    InvalidDefinition,
    InvalidGeometry,
    LooksLikeDegrees,
    MissingKeys,
    NoDevice,
    OverBudget,
    RankDeficient,
    TrimFailed,
    UnitMismatch,
    UnknownKeys,
)
from hydrosandbox.flight import FlightQuantities, flight
from hydrosandbox.handles import BODY, Control, Frame, Handle, Quantity, Signal
from hydrosandbox.mesh.gates import GateReport, GateResult
from hydrosandbox.mesh.import_report import ImportReport, PartDeviation, SourceFile
from hydrosandbox.mesh.junctions import Junction
from hydrosandbox.mesh.lattice import LatticeMesh
from hydrosandbox.mesh.loft import Loft
from hydrosandbox.mesh.mesh import Mesh, mesh, mesh_unchecked
from hydrosandbox.mesh.plan import MeshPlan, PartPlan
from hydrosandbox.project.document import compare, from_document, identity, to_document
from hydrosandbox.project.project import Project
from hydrosandbox.sim.actuators import Command
from hydrosandbox.sim.advance import JointLoad, Outputs, State, WrenchMatrix
from hydrosandbox.sim.config import Config, Lattice, Viscous
from hydrosandbox.sim.linear import LinearModel
from hydrosandbox.sim.linearize import Jacobian
from hydrosandbox.sim.simulator import Simulator, build
from hydrosandbox.sim.trim import STRAIGHT, Motion, Trim, TrimProblem, rows
from hydrosandbox.wrench import Wrench

__all__ = [
    "BODY",
    "CONVENTIONS",
    "STRAIGHT",
    "Airfoil",
    "Captive",
    "Command",
    "Config",
    "Control",
    "Conventions",
    "Corner",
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
    "Hold",
    "HsError",
    "IllPosedTrim",
    "ImportReport",
    "InvalidDefinition",
    "InvalidGeometry",
    "Jacobian",
    "Joint",
    "JointLoad",
    "Junction",
    "Lattice",
    "LatticeMesh",
    "LiftingPart",
    "LinearModel",
    "Loft",
    "LooksLikeDegrees",
    "Mat3",
    "Mesh",
    "MeshPlan",
    "MissingKeys",
    "Motion",
    "NoDevice",
    "OpenWater",
    "Outputs",
    "OverBudget",
    "Part",
    "PartDeviation",
    "PartPlan",
    "Pod",
    "PointMass",
    "Pose",
    "Prescribed",
    "Project",
    "Propeller",
    "Quantity",
    "RankDeficient",
    "ReferenceParts",
    "Result",
    "RigidBody",
    "Samples",
    "Section",
    "SectionTable",
    "Servo",
    "Shaft",
    "Shape",
    "Signal",
    "Simulator",
    "Sine",
    "SineGust",
    "SourceFile",
    "State",
    "Station",
    "StationFrames",
    "Step",
    "Strut",
    "Trim",
    "TrimFailed",
    "TrimProblem",
    "TypedShape",
    "UnitMismatch",
    "UnknownKeys",
    "Vec3",
    "Vessel",
    "Viscous",
    "Wrench",
    "WrenchMatrix",
    "__version__",
    "build",
    "cad",
    "code_id",
    "compare",
    "describe",
    "export",
    "flight",
    "from_document",
    "identity",
    "importers",
    "mesh",
    "mesh_unchecked",
    "read_section_tables",
    "reference",
    "reference_boat",
    "rows",
    "section_id",
    "store",
    "to_document",
]
