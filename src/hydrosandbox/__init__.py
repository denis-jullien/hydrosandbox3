"""hydrosandbox: definition side of a real-time hydrofoil-craft simulator."""

from hydrosandbox import cad, export, health, importers, plant, reference, sea, store
from hydrosandbox._version import __version__, code_id
from hydrosandbox.axes import Axes, site_line
from hydrosandbox.cad.solid_file import SolidFile
from hydrosandbox.case.cases import Captive, Prescribed, SineGust
from hydrosandbox.case.laws import Hold, Samples, Sine, Step
from hydrosandbox.case.result import Result
from hydrosandbox.conventions import CONVENTIONS, Conventions
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.craft import Craft, CraftIds
from hydrosandbox.definition.display_mesh import DisplayMesh
from hydrosandbox.definition.hull import Hull
from hydrosandbox.definition.parts import (
    Body,
    FirstOrder,
    Flap,
    Foil,
    HeightRadar,
    Joint,
    LiftingPart,
    Mat3,
    Mount,
    MovingPanel,
    OpenWater,
    Part,
    Pod,
    PointMass,
    Propeller,
    Section,
    Strut,
    Thing,
    TorqueCurve,
    Vec3,
    Vn300,
)
from hydrosandbox.definition.reference import reference_boat
from hydrosandbox.definition.reference_file import Reference
from hydrosandbox.definition.reflection import reflected
from hydrosandbox.definition.section_table import (
    SectionTable,
    read_section_tables,
    section_id,
)
from hydrosandbox.definition.shape import (
    AirfoilRun,
    Break,
    Corner,
    Element,
    Sampling,
    Shape,
    Station,
)
from hydrosandbox.definition.source import ShapeSource
from hydrosandbox.definition.typed_shape import StationFrames, TypedShape
from hydrosandbox.describe import Description, OutsideFile, describe, outside_files
from hydrosandbox.errors import (
    DuplicateName,
    GateFailed,
    HsError,
    IllPosedTrim,
    InvalidDefinition,
    InvalidGeometry,
    JunctionWarning,
    LooksLikeDegrees,
    MissingHullTables,
    MissingKeys,
    MissingWaveTable,
    NoDevice,
    OverBudget,
    RankDeficient,
    TrimFailed,
    UnitMismatch,
    UnknownKeys,
)
from hydrosandbox.flight import FlightQuantities, flight
from hydrosandbox.handles import Control, Handle, Quantity, Signal
from hydrosandbox.health import HealthLine
from hydrosandbox.importers.foil_file import FoilFile
from hydrosandbox.mesh.gates import GateReport, GateResult
from hydrosandbox.mesh.junctions import Junction
from hydrosandbox.mesh.lattice import LatticeMesh
from hydrosandbox.mesh.loft import Loft
from hydrosandbox.mesh.mesh import Mesh, mesh, mesh_unchecked
from hydrosandbox.mesh.solve import PartMesh, Solve
from hydrosandbox.placement import Placement
from hydrosandbox.project.document import (
    compare,
    from_document,
    identity,
    part_shape_id,
    to_document,
)
from hydrosandbox.project.load import Loaded, Parameter, Params, load
from hydrosandbox.project.params import ParamSets, read_params, write_params
from hydrosandbox.project.project import Project
from hydrosandbox.project.sensitivity import Sensitivity, sensitivity
from hydrosandbox.project.status import Status, StatusLine, status
from hydrosandbox.sea import Sea, Swell, WindSea
from hydrosandbox.sensors.a121 import A121Model
from hydrosandbox.sensors.a212 import A212Model
from hydrosandbox.sensors.radar_echoes import Footprint
from hydrosandbox.sensors.suite import SensorSuite
from hydrosandbox.sensors.vn300 import Vn300Model
from hydrosandbox.sim.actuators import Command
from hydrosandbox.sim.advance import FlapLoad, FrameLoads, JointLoad, Outputs, State, WrenchMatrix
from hydrosandbox.sim.hulls import HullContact
from hydrosandbox.sim.linear import LinearModel
from hydrosandbox.sim.linearize import Jacobian
from hydrosandbox.sim.simulator import Simulator, build
from hydrosandbox.sim.trim import STRAIGHT, Motion, Trim, TrimCase, TrimProblem, rows
from hydrosandbox.sim.ventilation import StartAir, UnitAir
from hydrosandbox.solver.table_jobs import TableJob, tables_needed
from hydrosandbox.store import SourceFile, Store
from hydrosandbox.wrench import Wrench

__all__ = [
    "CONVENTIONS",
    "STRAIGHT",
    "A121Model",
    "A212Model",
    "Airfoil",
    "AirfoilRun",
    "Axes",
    "Body",
    "Break",
    "Captive",
    "Command",
    "Control",
    "Conventions",
    "Corner",
    "Craft",
    "CraftIds",
    "Description",
    "DisplayMesh",
    "DuplicateName",
    "Element",
    "FirstOrder",
    "Flap",
    "FlapLoad",
    "FlightQuantities",
    "Foil",
    "FoilFile",
    "Footprint",
    "FrameLoads",
    "GateFailed",
    "GateReport",
    "GateResult",
    "Handle",
    "HealthLine",
    "HeightRadar",
    "Hold",
    "HsError",
    "Hull",
    "HullContact",
    "IllPosedTrim",
    "InvalidDefinition",
    "InvalidGeometry",
    "Jacobian",
    "Joint",
    "JointLoad",
    "Junction",
    "JunctionWarning",
    "LatticeMesh",
    "LiftingPart",
    "LinearModel",
    "Loaded",
    "Loft",
    "LooksLikeDegrees",
    "Mat3",
    "Mesh",
    "MissingHullTables",
    "MissingKeys",
    "MissingWaveTable",
    "Motion",
    "Mount",
    "MovingPanel",
    "NoDevice",
    "OpenWater",
    "Outputs",
    "OutsideFile",
    "OverBudget",
    "ParamSets",
    "Parameter",
    "Params",
    "Part",
    "PartMesh",
    "Placement",
    "Pod",
    "PointMass",
    "Prescribed",
    "Project",
    "Propeller",
    "Quantity",
    "RankDeficient",
    "Reference",
    "Result",
    "Samples",
    "Sampling",
    "Sea",
    "Section",
    "SectionTable",
    "Sensitivity",
    "SensorSuite",
    "Shape",
    "ShapeSource",
    "Signal",
    "Simulator",
    "Sine",
    "SineGust",
    "SolidFile",
    "Solve",
    "SourceFile",
    "StartAir",
    "State",
    "Station",
    "StationFrames",
    "Status",
    "StatusLine",
    "Step",
    "Store",
    "Strut",
    "Swell",
    "TableJob",
    "Thing",
    "TorqueCurve",
    "Trim",
    "TrimCase",
    "TrimFailed",
    "TrimProblem",
    "TypedShape",
    "UnitAir",
    "UnitMismatch",
    "UnknownKeys",
    "Vec3",
    "Vn300",
    "Vn300Model",
    "WindSea",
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
    "health",
    "identity",
    "importers",
    "load",
    "mesh",
    "mesh_unchecked",
    "outside_files",
    "part_shape_id",
    "plant",
    "read_params",
    "read_section_tables",
    "reference",
    "reference_boat",
    "reflected",
    "rows",
    "sea",
    "section_id",
    "sensitivity",
    "site_line",
    "status",
    "store",
    "tables_needed",
    "to_document",
    "write_params",
]
