"""A CFD case of a section (a frozen value with a key), its OpenFOAM files and its result record.

The files are those of the 2-D RANS spike (`scripts/case.py`, `notes.md` section 3), with the
settings of spec 5.3: `simpleFoam` SIMPLEC, `kOmegaSST` with decay control (or another of
`MODELS`), `bounded Gauss linearUpwind`, wall functions that accept any y+, a free-stream far
field. foamlib writes every file. The URANS continuation (spec 5.4) is a copy of the case in the
subfolder `urans/`: its time starts at 0, so its times never mix with the iterations of the steady
run.
"""

import dataclasses
import hashlib
import json
import math
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self

import numpy as np

import hydrosandbox as hs
import hydrosandbox_cfd
from hydrosandbox_cfd import foam
from hydrosandbox_cfd.mesh import MeshPlan, MeshRefused, plan_mesh
from hydrosandbox_cfd.post import Coefficients
from hydrosandbox_cfd.shape import hinge_point, section_points

TU = 0.001
"""Turbulence intensity of the free stream (spec 5.3: 0.1 %)."""
NUT_RATIO = 1.0
"""nut / nu of the free stream (spec 5.3)."""
STEADY_MAX_ITER = 20000
"""The iteration limit of the steady run (the spike value; the watcher stops the run before)."""
URANS_LIMIT = 2.0
"""The URANS time limit, in c / U (Global Constraints)."""
URANS_DT = 2e-4
"""The largest URANS time step, in c / U (spec 5.4)."""
URANS_COURANT = 2.0
"""The largest Courant number of the URANS run; the step goes down to keep it. A choice: 2.4 ran,
and the start from the steady fields blew up from 3.1 (measured 2027-01-02, NACA 4415)."""
URANS_START = 0.1
"""The first URANS step over the largest step (a choice); it then goes up to the Courant limit."""
STEADY_CHECK = 100
"""The steady run writes its fields every this many iterations. The watcher judges the stop rule
at these points only, so the stop is a function of the case, not of the machine speed."""
URANS_CHECK = 0.01
"""The URANS run writes its fields every this time (c / U). The watcher judges the
window rule at these points only."""
SAMPLE_DIGITS = 10
"""The significant digits of the raw wall samples."""
WALLS = ("foil_main", "foil_flap")
SST = "kOmegaSST"
MODELS: dict[str, tuple[str, ...]] = {
    SST: ("k", "omega"),
    "kOmegaSSTLM": ("k", "omega", "gammaInt", "ReThetat"),
    "SpalartAllmaras": ("nuTilda",),
}
"""The turbulence models of a section case (names of OpenFOAM) and the fields that each solves.
Each is for a mesh that resolves the wall, as ours does (y+ about 1 to 2). `kOmegaSSTLM` is SST
with the transition model of Langtry and Menter; the two others are turbulent from the nose. A
k-epsilon model is not here: it needs wall functions and a first cell far from the wall."""
NUT_START = 3.0
"""nuTilda / nu of the free stream for `SpalartAllmaras`, turbulent from the nose. A value of 3 to 5
is the usual advice for that model (no source in our corpus)."""
LATER: dict[str, Any] = {"model": SST, "wall_cell": 1.0}
"""The fields of `SectionCase` that came later, with their defaults. At its default, such a field
is not in the key, the folder name or the task file, so older results and tasks stay valid."""


def re_theta_t(tu_percent: float) -> float:
    """The transition Reynolds number of the free stream for a turbulence intensity of 1.3 % or
    less, with no pressure gradient: the correlation of Langtry and Menter that `kOmegaSSTLM` of
    OpenFOAM uses."""
    return 1173.51 - 589.428 * tu_percent + 0.2196 / tu_percent**2


def _points_digest(airfoil: hs.Airfoil) -> str:
    data = json.dumps([np.asarray(airfoil.upper, float).tolist(),
                       np.asarray(airfoil.lower, float).tolist()])
    return hashlib.sha256(data.encode()).hexdigest()


CASE_HOURS = 1.4
"""The time of one case on one core: 63 core-hours for the 46 runs of 2026-12-07 (Ryzen 9
5900X)."""


@dataclass(frozen=True)
class SectionCase:
    """One CFD case: the section, the hinge (x / c), the flap and the incidence (degrees), the
    Reynolds number, the grid factor `f` (1 = medium), the far-field radius (chords), a name and
    the URANS time limit (c / U; 0 runs no URANS).

    An empty name means the name of the airfoil. `model` is the turbulence model, a name of
    `MODELS`. `wall_cell` scales the first cell height normal to the wall: `kOmegaSSTLM` needs a
    y+ below 1 on the whole wall, and the usual height gives a maximum of 2 to 3."""

    airfoil: hs.Airfoil
    hinge: float
    flap_deg: float
    alpha_deg: float
    re: float
    f: float = 1.0
    radius_c: float = 30.0
    name: str = ""
    urans_limit: float = URANS_LIMIT
    model: str = SST
    wall_cell: float = 1.0

    def __post_init__(self) -> None:
        if self.model not in MODELS:
            raise ValueError(f"SectionCase: the turbulence model {self.model!r} is not known; "
                             f"known: {', '.join(MODELS)}")

    @property
    def label(self) -> str:
        """The name of the case in messages: `name`, or the name of the airfoil."""
        return self.name or self.airfoil.name

    @property
    def tag(self) -> str:
        """The values in the name of the case folder."""
        tag = f"a{self.alpha_deg:+g}_d{self.flap_deg:+g}_re{self.re:.4g}_f{self.f:.3g}"
        if self.wall_cell != 1.0:
            tag += f"_w{self.wall_cell:.3g}"
        return tag if self.model == SST else f"{tag}_{self.model}"

    @property
    def urans_step(self) -> float:
        """The largest URANS time step, c/U: smaller for a thinner wall cell, or the run fails."""
        return URANS_DT * min(1.0, self.wall_cell)

    @property
    def hours(self) -> float:
        """The estimate of the time on one core, before any case of the task is finished."""
        return CASE_HOURS

    def as_dict(self) -> dict[str, Any]:
        """The values of the case for the result record. The airfoil is its name and the
        SHA-256 of its points. A field of `LATER` is there only when it is not at its
        default, so a result from before that field keeps its key."""
        values: dict[str, Any] = {
            "name": self.label,
            "airfoil": self.airfoil.name,
            "airfoil_sha256": _points_digest(self.airfoil),
            "hinge": float(self.hinge),
            "flap_deg": float(self.flap_deg),
            "alpha_deg": float(self.alpha_deg),
            "re": float(self.re),
            "f": float(self.f),
            "radius_c": float(self.radius_c),
            "urans_limit": float(self.urans_limit),
        }
        return values | {name: getattr(self, name) for name, default in LATER.items()
                         if getattr(self, name) != default}

    def key_of(self, *, maker: int, openfoam: str) -> str:
        """The key of the case for a maker version and an OpenFOAM version."""
        # The numbers are floats, so f = 1 and f = 1.0 give one key. The name is the field
        # itself, not the label.
        values = {**self.as_dict(), "name": self.name, "maker": maker, "openfoam": openfoam}
        text = json.dumps(values, sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    @property
    def key(self) -> str:
        """The key: a hash of the values, `MAKER_VERSION` and the OpenFOAM version. A result
        with another key is old."""
        return self.key_of(maker=hydrosandbox_cfd.MAKER_VERSION,
                           openfoam=foam.openfoam_version())


@dataclass(frozen=True)
class CaseResult:
    """The result record of one case (`result.json` in the case folder).

    `steady["class"]` is the convergence class of spec 5.4: "converged", "settled by URANS" or
    "not settled". `value` is `None` when the case is not settled. `steady` always keeps the
    cycle means and the half amplitudes of the steady run."""

    key: str
    case: dict[str, Any]
    mesh: dict[str, Any]
    steady: dict[str, Any]
    urans: dict[str, Any] | None
    value: Coefficients | None
    health: dict[str, Any]
    wall_s: float
    openfoam: str
    views: dict[str, str] = field(default_factory=dict)

    @property
    def convergence(self) -> str:
        return self.steady["class"]

    def to_json(self) -> str:
        data = dataclasses.asdict(self)
        data["value"] = None if self.value is None else self.value._asdict()
        return json.dumps(data, indent=1)

    @classmethod
    def from_json(cls, text: str) -> Self:
        data = json.loads(text)
        value = data.pop("value")
        return cls(**data, value=None if value is None else Coefficients(**value))


# ---------------------------------------------------------------- the case files


def _words(text: str) -> tuple[str | int, ...]:
    """'cellLimited Gauss linear 1' -> ('cellLimited', 'Gauss', 'linear', 1) for foamlib."""
    return tuple(int(w) if w.isdigit() else w for w in text.split())


def _header(name: str, cls: str = "dictionary") -> dict[str, Any]:
    return {"version": 2.0, "format": "ascii", "class": cls, "object": name}


def write_case(case: SectionCase, folder: Path) -> MeshPlan:
    """Write the OpenFOAM files of `case` into `folder` (absent or empty) and give the mesh plan.

    Raises `MeshRefused` with the name of the section when the mesher cannot mesh it (before any
    file is written), and `FileExistsError` when `folder` is not empty."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError(f"the case folder {folder} is not empty")
    points = section_points(case.airfoil, case.hinge, math.radians(case.flap_deg))
    xh, yh = hinge_point(case.airfoil, case.hinge)
    try:
        plan = plan_mesh(points, (xh, yh), case.re, f=case.f, radius_c=case.radius_c,
                         wall_cell=case.wall_cell)
    except MeshRefused as exc:
        raise MeshRefused(
            f"section {case.label!r} (hinge {case.hinge:g}, flap {case.flap_deg:g} deg): {exc}"
        ) from exc

    def outer(u: Any, k: float, omega: float) -> dict[str, dict[str, dict[str, Any]]]:
        far: dict[str, dict[str, Any]] = {
            "U": {"type": "freestreamVelocity", "freestreamValue": u},
            "p": {"type": "freestreamPressure", "freestreamValue": 0.0},
            "k": {"type": "inletOutlet", "inletValue": k, "value": k},
            "omega": {"type": "inletOutlet", "inletValue": omega, "value": omega},
            "nut": {"type": "calculated", "value": 0.0},
        }
        for name, value in (("gammaInt", 1.0), ("ReThetat", re_theta_t(100.0 * TU)),
                            ("nuTilda", NUT_START / case.re)):
            far[name] = {"type": "inletOutlet", "inletValue": value, "value": value}
        return {name: {"farfield": values} for name, values in far.items()}

    write_steady(folder, plan, case.alpha_deg, case.re, (xh, yh), outer, case.model)
    return plan


Outer = Callable[[Any, float, float], dict[str, dict[str, dict[str, Any]]]]
"""The conditions at the outer patches for each field of the model (field, patch, entries), from
the velocity vector, `k` and `omega` of the free stream."""


def write_steady(folder: Path, plan: MeshPlan, alpha_deg: float, re: float,
                 hinge_xy: tuple[float, float], outer: Outer, model: str = SST) -> None:
    """Write the files of the steady `simpleFoam` run on the mesh `plan`, in chords and with
    U = 1 at the incidence `alpha_deg`. The conditions at the outer patches come from `outer`.
    `model` is a name of `MODELS`."""
    from foamlib import FoamFile  # pyright: ignore[reportMissingImports]

    xh, yh = hinge_xy
    solved = MODELS[model]
    for sub in ("0", "constant", "system"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    (folder / "case.foam").touch()  # the marker file of the PyVista reader
    nu = 1.0 / re
    a = math.radians(alpha_deg)
    u_inf = np.array([math.cos(a), math.sin(a), 0.0])
    k = 1.5 * TU**2
    omega = k / (NUT_RATIO * nu)
    outside = outer(u_inf, k, omega)

    with FoamFile(folder / "system/blockMeshDict") as f:
        f["FoamFile"] = _header("blockMeshDict")
        for name, value in plan.block_mesh_dict.items():
            f[name] = value

    def forces(patches: list[str], cofr: list[float]) -> dict[str, Any]:
        return {"type": "forces", "libs": ["forces"], "patches": patches, "rho": "rhoInf",
                "rhoInf": 1.0, "CofR": cofr, "writeControl": "timeStep", "writeInterval": 1,
                "log": False}

    with FoamFile(folder / "system/controlDict") as f:
        f["FoamFile"] = _header("controlDict")
        f.update({
            "application": "simpleFoam", "startFrom": "latestTime", "startTime": 0,
            "stopAt": "endTime", "endTime": STEADY_MAX_ITER, "deltaT": 1,
            "writeControl": "timeStep", "writeInterval": STEADY_CHECK, "purgeWrite": 0,
            "writeFormat": "binary", "writePrecision": 10, "writeCompression": False,
            "timeFormat": "general", "timePrecision": 8, "runTimeModifiable": True,
        })
        f["functions"] = {
            "forcesAll": forces(list(WALLS), [0.25, 0.0, 0.0]),
            "forcesFlap": forces(["foil_flap"], [xh, yh, 0.0]),
            "residuals": {"type": "solverInfo", "libs": ["utilityFunctionObjects"],
                          "fields": ["U", "p", *solved], "writeControl": "timeStep",
                          "writeInterval": 1},
            "yPlus": {"type": "yPlus", "libs": ["fieldFunctionObjects"],
                      "writeControl": "writeTime"},
            "wallShearStress": {"type": "wallShearStress", "libs": ["fieldFunctionObjects"],
                                "patches": list(WALLS), "writeControl": "writeTime"},
        }

    with FoamFile(folder / "system/fvSchemes") as f:
        f["FoamFile"] = _header("fvSchemes")
        f["ddtSchemes"] = {"default": "steadyState"}
        grad: dict[str, Any] = {"default": _words("Gauss linear")}
        div: dict[str, Any] = {"default": "none",
                               "div((nuEff*dev2(T(grad(U)))))": _words("Gauss linear")}
        for name in ("U", *solved):
            grad[f"grad({name})"] = _words("cellLimited Gauss linear 1")
            div[f"div(phi,{name})"] = _words(f"bounded Gauss linearUpwind grad({name})")
        f["gradSchemes"] = grad
        f["divSchemes"] = div
        f["laplacianSchemes"] = {"default": _words("Gauss linear corrected")}
        f["interpolationSchemes"] = {"default": "linear"}
        f["snGradSchemes"] = {"default": "corrected"}
        f["wallDist"] = {"method": "meshWave", "correctWalls": True}

    with FoamFile(folder / "system/fvSolution") as f:
        f["FoamFile"] = _header("fvSolution")
        solvers: dict[str, Any] = {
            "p": {"solver": "GAMG", "smoother": "GaussSeidel", "tolerance": 1e-9, "relTol": 0.01}
        }
        for name in ("U", *solved):
            solvers[name] = {"solver": "smoothSolver", "smoother": "symGaussSeidel",
                             "tolerance": 1e-12, "relTol": 0.05}
        f["solvers"] = solvers
        f["SIMPLE"] = {"consistent": True, "nNonOrthogonalCorrectors": 0}
        f["relaxationFactors"] = {"fields": {},
                                  "equations": {"U": 0.9} | dict.fromkeys(solved, 0.7)}

    with FoamFile(folder / "system/wallSample") as f:
        f["FoamFile"] = _header("wallSample")
        f["functions"] = {"wallSample": {
            "type": "surfaces", "libs": ["sampling"], "surfaceFormat": "raw", "interpolate": False,
            # 10 digits: `post` makes the face lengths and normals from the face centres, and the
            # default 6 digits give about 0.5 % on a 1e-4 c face at x = 1.
            "formatOptions": {"raw": {"precision": SAMPLE_DIGITS}},
            "fields": ["p", "wallShearStress", "yPlus"],
            "surfaces": {"walls": {"type": "patch", "patches": list(WALLS), "interpolate": False,
                                   "triangulate": False}},
        }}

    with FoamFile(folder / "constant/transportProperties") as f:
        f["FoamFile"] = _header("transportProperties")
        f["transportModel"] = "Newtonian"
        f["nu"] = nu

    with FoamFile(folder / "constant/turbulenceProperties") as f:
        f["FoamFile"] = _header("turbulenceProperties")
        f["simulationType"] = "RAS"
        f["RAS"] = {"model": model, "turbulence": True, "printCoeffs": True}
        if "omega" in solved:
            f["RAS"][f"{model}Coeffs"] = {"decayControl": True, "kInf": k, "omegaInf": omega}

    def field(name: str, cls: str, dims: Any, internal: Any,
              wall: dict[str, Any]) -> None:
        boundary: dict[str, Any] = {w: dict(wall) for w in WALLS}
        boundary.update(outside[name])
        boundary["frontAndBack"] = {"type": "empty"}
        with FoamFile(folder / "0" / name) as f:
            f["FoamFile"] = _header(name, cls)
            f["dimensions"] = dims
            f["internalField"] = internal
            f["boundaryField"] = boundary

    dim = FoamFile.DimensionSet
    field("U", "volVectorField", dim(length=1, time=-1), u_inf,
          {"type": "noSlip"})
    field("p", "volScalarField", dim(length=2, time=-2), 0.0,
          {"type": "zeroGradient"})
    if "k" in solved:
        field("k", "volScalarField", dim(length=2, time=-2), k,
              {"type": "kqRWallFunction", "value": k})
    if "omega" in solved:
        field("omega", "volScalarField", dim(time=-1), omega,
              {"type": "omegaWallFunction", "blended": True, "value": omega})
    for name in ("gammaInt", "ReThetat"):
        if name in solved:
            field(name, "volScalarField", dim(), outside[name]["farfield"]["inletValue"],
                  {"type": "zeroGradient"})
    if "nuTilda" in solved:
        field("nuTilda", "volScalarField", dim(length=2, time=-1), NUT_START * nu,
              {"type": "fixedValue", "value": 0.0})
    field("nut", "volScalarField", dim(length=2, time=-1), 0.0,
          {"type": "nutUSpaldingWallFunction", "value": 0.0})


def time_folders(folder: Path) -> list[Path]:
    """The time folders of a case after 0, oldest first."""
    out = []
    for d in Path(folder).iterdir():
        try:
            t = float(d.name)
        except ValueError:
            continue
        if d.is_dir() and t > 0.0:
            out.append(d)
    return sorted(out, key=lambda d: float(d.name))


def write_urans(folder: Path, limit: float, step: float = URANS_DT) -> Path:
    """Write the URANS continuation of the steady case in `folder` into `folder/urans` and give
    that path (the spike's `urans()`, spec 5.4).

    The mesh and the files are copies; the start fields are the fields of the last steady time.
    `pimpleFoam`, `backward`, to the time `limit` (c/U); the time step keeps the Courant number at
    `URANS_COURANT` or less and is not more than `step` (c/U); 2 outer correctors and 2 pressure
    correctors; PCG/DIC for p (GAMG took about 1 000 iterations for each final p
    solve in the spike); no relaxation."""
    from foamlib import FoamFile  # pyright: ignore[reportMissingImports]

    folder = Path(folder)
    last = time_folders(folder)[-1]
    urans = folder / "urans"
    if urans.exists():
        shutil.rmtree(urans)
    urans.mkdir()
    shutil.copytree(folder / "constant", urans / "constant")
    shutil.copytree(folder / "system", urans / "system")
    (urans / "0").mkdir()
    (urans / "case.foam").touch()
    start = [path.name for path in (folder / "0").iterdir()]
    for name in start:
        shutil.copy(last / name, urans / "0" / name)

    with FoamFile(urans / "system/controlDict") as f:
        f.update({"application": "pimpleFoam", "startFrom": "startTime", "startTime": 0,
                  "stopAt": "endTime", "endTime": float(limit),
                  "deltaT": URANS_START * float(step), "adjustTimeStep": True,
                  "maxCo": URANS_COURANT, "maxDeltaT": float(step),
                  "writeControl": "adjustableRunTime", "writeInterval": URANS_CHECK})
    with FoamFile(urans / "system/fvSchemes") as f:
        f["ddtSchemes"] = {"default": "backward"}
    with FoamFile(urans / "system/fvSolution") as f:
        solvers: dict[str, Any] = {
            "p": {"solver": "PCG", "preconditioner": "DIC", "tolerance": 1e-8, "relTol": 0.05},
            "pFinal": {"solver": "PCG", "preconditioner": "DIC", "tolerance": 1e-7, "relTol": 0},
        }
        for name in sorted(set(start) - {"p", "nut"}):
            steady = {"solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": 1e-12,
                      "relTol": 0.05}
            solvers[name] = steady
            solvers[f"{name}Final"] = {**steady, "tolerance": 1e-9, "relTol": 0}
        f["solvers"] = solvers
        f["PIMPLE"] = {"nOuterCorrectors": 2, "nCorrectors": 2, "nNonOrthogonalCorrectors": 0,
                       "consistent": True}
        f["relaxationFactors"] = {"equations": {'".*"': 1}}
        del f["SIMPLE"]
    return urans
