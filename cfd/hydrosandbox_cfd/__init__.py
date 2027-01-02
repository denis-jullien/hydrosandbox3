"""2-D OpenFOAM RANS of a flapped foil section (hydrosandbox-cfd).

This import must stay light: it does not import foamlib or PyVista, and it does not start
OpenFOAM.
"""

# The version of the maker. A result key holds it. Change it when a change of the code can change
# a result.
MAKER_VERSION: int = 3  # 3: the URANS time step keeps the Courant number (2: fixed stop points)

# The public names. They come after MAKER_VERSION: `case` reads it.
from hydrosandbox_cfd.case import CaseResult, SectionCase
from hydrosandbox_cfd.cavitation import CavitatingCase, CavitatingResult
from hydrosandbox_cfd.cloud import Cloud
from hydrosandbox_cfd.foam import Scope
from hydrosandbox_cfd.run import run_case
from hydrosandbox_cfd.task import (
    CaseFailed,
    Local,
    Slopes,
    Task,
    attach,
    hinge_points,
    hinge_slopes,
    submit,
)

__all__ = [
    "MAKER_VERSION",
    "CaseFailed",
    "CaseResult",
    "CavitatingCase",
    "CavitatingResult",
    "Cloud",
    "Local",
    "Scope",
    "SectionCase",
    "Slopes",
    "Task",
    "attach",
    "hinge_points",
    "hinge_slopes",
    "run_case",
    "submit",
]
