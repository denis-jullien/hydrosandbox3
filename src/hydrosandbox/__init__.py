"""hydrosandbox: definition side of a real-time hydrofoil-craft simulator."""

from hydrosandbox.conventions import CONVENTIONS, Conventions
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

__version__ = "0.1.0"

__all__ = [
    "BODY",
    "CONVENTIONS",
    "Control",
    "Conventions",
    "DuplicateName",
    "FlightQuantities",
    "Frame",
    "GateFailed",
    "Handle",
    "HsError",
    "InvalidDefinition",
    "InvalidGeometry",
    "LooksLikeDegrees",
    "MissingKeys",
    "Quantity",
    "Signal",
    "UnitMismatch",
    "UnknownKeys",
    "__version__",
    "flight",
]
