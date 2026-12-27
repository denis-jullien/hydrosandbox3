"""A cavitating section in the channel of a water tunnel (cavitation trial, design of 2026-12-27).

One case has two runs. The wet run is the steady run of the package (chord 1, U = 1) in the
channel; it gives the wet forces and the start fields. The cavitating run is in the subfolder
`cavitating/`, in SI units and in the real size, because the nuclei are counted for 1 m3. It uses
`interPhaseChangeFoam` with the Schnerr-Sauer model and `kOmegaSST`.

The cavitation number is `K = (p - p_v) / (rho U^2 / 2)`. The pressure at the outlet sets it: K
stays at `K_WET` first, then goes down to the value of the case on a straight line. The record keeps
the K that the pressure at the inlet gives, because the test measured the pressure ahead of the
foil.

`viscosity_power` is n of `akcabay2014` eq. 3: less eddy viscosity where there is vapour. The
function object `exprField` changes `nut` after each time step, and the next step uses it. `None`
leaves the turbulence model as it is.
"""

import dataclasses
import hashlib
import json
import math
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox_cfd import foam, post
from hydrosandbox_cfd.case import (
    WALLS,
    _header,
    _points_digest,
    _words,
    time_folders,
    write_steady,
)
from hydrosandbox_cfd.mesh import SPAN, Channel, MeshPlan, plan_mesh
from hydrosandbox_cfd.run import POLL_S, read_check_mesh, run_steady
from hydrosandbox_cfd.shape import hinge_point, section_points

CAVITATION_VERSION = 1
"""Part of the key of a cavitating case: a change of the files that changes a result raises it."""
RHO = 997.0
"""The density of the water, kg / m3 (`akcabay2014`, 25 deg C; the test had 25 deg C)."""
P_VAPOUR = 3158.0
"""The vapour pressure, Pa: 0.458 psia at 77.0 deg F (`kermeen1956`, Table IC)."""
RHO_VAPOUR = 0.02308
"""The density of the vapour, kg / m3 (`akcabay2014`; `ji2013` uses 0.023)."""
NU_VAPOUR = 4.273e-4
"""The viscosity of the vapour, m2 / s (`akcabay2014`: 9.8626e-6 kg / (m s))."""
SURFACE_TENSION = 0.07
"""N / m (OpenFOAM tutorial `cavitatingBullet`)."""
NUCLEI = {"n": 1.6e13, "dNuc": 2.0e-6, "Cc": 1, "Cv": 1}
"""The Schnerr-Sauer values: nuclei for 1 m3 and their size in m (`kasi2021`, OpenFOAM tutorial)."""
K_WET = 5.0
"""The cavitation number at the start: the wet value of the test is at 5.0 to 5.2."""
STEP = 5e-4
"""The time step, in c / U (`kasi2021`)."""
COURANT_MAX = 5.0
"""The time step gets smaller above this Courant number (OpenFOAM tutorial)."""
HOLD, RAMP = 2.0, 5.0
"""The time at `K_WET` and the time of the way down, in c / U. A choice."""
MEAN_FROM = 20.0
"""The means start at this time, in c / U. A choice."""
FORCES_EVERY = 10
"""The time steps between two rows of the force output."""
RUN = "cavitating"
HOURS = 27.0
"""The time of one case with `f` = 1 and `end` = 50 on one core, with 7 cases at the same time
(Ryzen 9 5900X, 2026-12-27): 0.96, 0.29 and 0.11 s for one step at `f` = 1, 1.41 and 2. So the time
goes with 1 / f^3."""
LONGEST = 3.0
"""A run is ended at this times its estimate. A choice."""
HISTORY = "views/history.csv"
"""The rows of the cavitating run (`cavitating_history`). A copy from a rented machine and `clean`
keep the folder `views`."""


@dataclass(frozen=True)
class CavitatingCase:
    """One cavitating case: the section, the incidence (degrees), the cavitation number, the
    height of the channel (chords), the Reynolds number, the chord (m), the speed (m / s), the grid
    factor (1 = medium), n of the viscosity correction (`None`: no correction) and the end time
    (c / U). `hinge` only names the cut between the two wall patches: there is no flap.
    `downstream` is the distance from the quarter chord to the outlet (chords): a cavity that grows
    must push all the water up to there, so this length has an effect on the pressure swings."""

    airfoil: hs.Airfoil
    alpha_deg: float
    k: float
    height: float
    re: float
    chord: float
    speed: float
    f: float = 1.0
    viscosity_power: float | None = 3.0
    end: float = 50.0
    hinge: float = 0.75
    downstream: float = 10.0

    def as_dict(self) -> dict[str, Any]:
        n = self.viscosity_power
        return {
            "airfoil": self.airfoil.name, "airfoil_sha256": _points_digest(self.airfoil),
            "alpha_deg": float(self.alpha_deg), "k": float(self.k), "height": float(self.height),
            "re": float(self.re), "chord": float(self.chord), "speed": float(self.speed),
            "f": float(self.f), "viscosity_power": None if n is None else float(n),
            "end": float(self.end), "hinge": float(self.hinge),
            "downstream": float(self.downstream),
        }

    @property
    def label(self) -> str:
        """The name of the case in messages."""
        return self.airfoil.name

    @property
    def tag(self) -> str:
        """The values in the name of the case folder."""
        n = self.viscosity_power
        return (f"a{self.alpha_deg:+g}_K{self.k:.4g}_re{self.re:.4g}_f{self.f:.3g}"
                f"_{'plain' if n is None else f'n{n:g}'}")

    @property
    def hours(self) -> float:
        """The estimate of the time on one core, before any case of the task is finished."""
        return HOURS * (self.end / 50.0) / self.f**3

    @property
    def key(self) -> str:
        values = {**self.as_dict(), "cavitation": CAVITATION_VERSION,
                  "openfoam": foam.openfoam_version()}
        return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()[:16]

    @property
    def channel(self) -> Channel:
        return Channel(self.height, self.alpha_deg, downstream=self.downstream)

    @property
    def head(self) -> float:
        """The dynamic pressure, Pa."""
        return 0.5 * RHO * self.speed**2

    @property
    def second(self) -> float:
        """The time for one chord at the speed, c / U, in s."""
        return self.chord / self.speed


@dataclass(frozen=True)
class CavitatingResult:
    """The result record of one case (`result.json` in the case folder).

    `value` has the means from `MEAN_FROM` to `t_end` (c / U) and `halves` those of the two halves
    of this time; both are `None` when the run ended before. `wet` is the steady run, and
    `wet_two_phase` has the means of the cavitating solver at `K_WET`: the change by cavitation is
    `value` less `wet_two_phase`. `timed_out`: the run was ended at its time limit."""

    key: str
    case: dict[str, Any]
    openfoam: str
    mesh: dict[str, Any]
    wet: dict[str, Any]
    wet_two_phase: dict[str, float] | None
    t_end: float
    timed_out: bool
    steps: int
    seconds_per_step: float
    value: dict[str, float] | None
    halves: list[dict[str, float]] | None
    wall_s: float

    def to_json(self) -> str:
        return json.dumps(dataclasses.asdict(self), indent=1)

    @classmethod
    def from_json(cls, text: str) -> Self:
        return cls(**json.loads(text))


def viscosity_factor(n: float) -> str:
    """The expression that multiplies `nut`: `akcabay2014` eq. 3, with `alpha.water` = 1 - phi.
    `nut` is the eddy viscosity divided by the density of the mixture, as in the source."""
    span = f"({RHO} - {RHO_VAPOUR})"
    return (f"({RHO_VAPOUR} + pow(max(alpha.water, 0), {n})*{span})"
            f"/({RHO_VAPOUR} + max(alpha.water, 0)*{span})")


def write_wet(case: CavitatingCase, folder: Path) -> MeshPlan:
    """Write the steady wet run of the case into `folder` (absent or empty)."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError(f"the case folder {folder} is not empty")
    plan = plan_mesh(section_points(case.airfoil, case.hinge, 0.0),
                     hinge_point(case.airfoil, case.hinge), case.re, f=case.f,
                     channel=case.channel)

    def outer(u: Any, k: float, omega: float) -> dict[str, dict[str, dict[str, Any]]]:
        zero = {"type": "zeroGradient"}

        def turbulence(v: float) -> dict[str, dict[str, Any]]:
            return {"inlet": {"type": "fixedValue", "value": v},
                    "outlet": {"type": "inletOutlet", "inletValue": v, "value": v},
                    "channel": zero}

        return {
            "U": {"inlet": {"type": "fixedValue", "value": u},
                  "outlet": {"type": "inletOutlet", "inletValue": np.zeros(3), "value": u},
                  "channel": {"type": "slip"}},
            "p": {"inlet": zero, "outlet": {"type": "fixedValue", "value": 0.0},
                  "channel": zero},
            "k": turbulence(k),
            "omega": turbulence(omega),
            "nut": {name: {"type": "calculated", "value": 0.0}
                    for name in ("inlet", "outlet", "channel")},
        }

    write_steady(folder, plan, case.alpha_deg, case.re,
                 hinge_point(case.airfoil, case.hinge), outer)
    return plan


def write_cavitating(case: CavitatingCase, folder: Path) -> Path:
    """Write the cavitating run into `folder/cavitating` from the last wet time of `folder` and give
    its path. The mesh is still in chords: `transformPoints` makes it real (`run_cavitating`)."""
    from foamlib import FoamFile  # pyright: ignore[reportMissingImports]

    folder = Path(folder)
    last = time_folders(folder)[-1]
    out = folder / RUN
    for sub in ("0", "constant", "system"):
        (out / sub).mkdir(parents=True)
    (out / "case.foam").touch()
    shutil.copytree(folder / "constant/polyMesh", out / "constant/polyMesh")
    c, u, t = case.chord, case.speed, case.second
    outlet = [[0.0, K_WET], [HOLD, K_WET], [HOLD + RAMP, case.k]]
    table = [[s * t, P_VAPOUR + k * case.head] for s, k in outlet]

    def every(kind: str, **entries: Any) -> dict[str, Any]:
        return {"type": kind, "writeControl": "timeStep", "writeInterval": FORCES_EVERY,
                "log": False, **entries}

    functions: dict[str, Any] = {
        "forcesAll": every("forces", libs=["forces"], patches=list(WALLS), rho="rho",
                           CofR=[0.25 * c, 0.0, 0.0]),
        "inlet": every("surfaceFieldValue", libs=["fieldFunctionObjects"], writeFields=False,
                       regionType="patch", name="inlet", operation="areaAverage", fields=["p"]),
        "water": every("volFieldValue", libs=["fieldFunctionObjects"], writeFields=False,
                       regionType="all", operation="volIntegrate", fields=["alpha.water"]),
    }
    if case.viscosity_power is not None:
        functions["viscosity"] = {
            "type": "exprField", "libs": ["fieldFunctionObjects"], "field": "nut",
            "action": "modify", "expression": f'"nut*{viscosity_factor(case.viscosity_power)}"',
            "executeControl": "timeStep", "executeInterval": 1, "writeControl": "none"}
    with FoamFile(out / "system/controlDict") as f:
        f["FoamFile"] = _header("controlDict")
        f.update({
            "application": "interPhaseChangeFoam", "startFrom": "startTime", "startTime": 0,
            "stopAt": "endTime", "endTime": case.end * t, "deltaT": STEP * t,
            "writeControl": "adjustable", "writeInterval": t, "purgeWrite": 12,
            "writeFormat": "binary", "writePrecision": 10, "writeCompression": False,
            "timeFormat": "general", "timePrecision": 10, "runTimeModifiable": True,
            "adjustTimeStep": True, "maxCo": COURANT_MAX, "maxAlphaCo": COURANT_MAX,
            "maxDeltaT": STEP * t, "functions": functions,
        })
    with FoamFile(out / "system/fvSchemes") as f:
        f["FoamFile"] = _header("fvSchemes")
        f["ddtSchemes"] = {"default": "Euler"}
        f["gradSchemes"] = {"default": _words("Gauss linear"),
                            **{f"grad({n})": _words("cellLimited Gauss linear 1")
                               for n in ("U", "k", "omega")}}
        f["divSchemes"] = {
            "default": "none",
            "div(rhoPhi,U)": _words("Gauss linearUpwind grad(U)"),
            "div(phi,k)": _words("Gauss linearUpwind grad(k)"),
            "div(phi,omega)": _words("Gauss linearUpwind grad(omega)"),
            "div(phi,alpha)": _words("Gauss vanLeer"),
            "div(phirb,alpha)": _words("Gauss linear"),
            "div(((rho*nuEff)*dev2(T(grad(U)))))": _words("Gauss linear"),
        }
        f["laplacianSchemes"] = {"default": ("Gauss", "linear", "limited", "corrected", 0.5)}
        f["interpolationSchemes"] = {"default": "linear"}
        f["snGradSchemes"] = {"default": ("limited", "corrected", 0.5)}
        f["wallDist"] = {"method": "meshWave", "correctWalls": True}
    with FoamFile(out / "system/fvSolution") as f:
        f["FoamFile"] = _header("fvSolution")
        pressure = {"solver": "GAMG", "smoother": "DICGaussSeidel", "tolerance": 1e-8,
                    "relTol": 0.1, "maxIter": 50}
        final = {"solver": "PCG", "tolerance": 1e-7, "relTol": 0, "maxIter": 50,
                 "preconditioner": {"preconditioner": "GAMG", "tolerance": 1e-6, "relTol": 0,
                                    "nVcycles": 2, "smoother": "DICGaussSeidel"}}
        f["solvers"] = {
            '"alpha.water.*"': {
                "cAlpha": 0, "nAlphaCorr": 2, "nAlphaSubCycles": 1, "MULESCorr": True,
                "nLimiterIter": 5, "solver": "smoothSolver", "smoother": "symGaussSeidel",
                "tolerance": 1e-8, "relTol": 0, "maxIter": 10},
            # One small time step changes k and omega very little: with the tolerance of the
            # tutorial (1e-6, no turbulence model there) they get no iteration and stay frozen.
            '"(U|k|omega).*"': {"solver": "smoothSolver", "smoother": "symGaussSeidel",
                                "tolerance": 1e-12, "relTol": 0.01, "minIter": 1},
            "p_rgh": pressure, "p_rghFinal": final, '"pcorr.*"': {**pressure, "relTol": 0},
        }
        f["PIMPLE"] = {"momentumPredictor": False, "nOuterCorrectors": 1, "nCorrectors": 3,
                       "nNonOrthogonalCorrectors": 0}
        f["relaxationFactors"] = {"equations": {'".*"': 1}}

    dim = FoamFile.DimensionSet
    with FoamFile(out / "constant/g") as f:
        f["FoamFile"] = _header("g", "uniformDimensionedVectorField")
        f["dimensions"] = dim(length=1, time=-2)
        f["value"] = np.zeros(3)
    with FoamFile(out / "constant/transportProperties") as f:
        f["FoamFile"] = _header("transportProperties")
        f["phases"] = ["water", "vapour"]
        f["phaseChangeTwoPhaseMixture"] = "SchnerrSauer"
        f["pSat"] = P_VAPOUR
        f["sigma"] = SURFACE_TENSION
        f["water"] = {"transportModel": "Newtonian", "nu": u * c / case.re, "rho": RHO}
        f["vapour"] = {"transportModel": "Newtonian", "nu": NU_VAPOUR, "rho": RHO_VAPOUR}
        f["SchnerrSauerCoeffs"] = dict(NUCLEI)
    with FoamFile(folder / "constant/turbulenceProperties") as f:
        ras: Any = _values(f["RAS"])
    unit = {"U": u, "k": u**2, "omega": u / c, "nut": u * c}
    ras["kOmegaSSTCoeffs"] = {"decayControl": True,
                              "kInf": ras["kOmegaSSTCoeffs"]["kInf"] * unit["k"],
                              "omegaInf": ras["kOmegaSSTCoeffs"]["omegaInf"] * unit["omega"]}
    with FoamFile(out / "constant/turbulenceProperties") as f:
        f["FoamFile"] = _header("turbulenceProperties")
        f["simulationType"] = "RAS"
        f["RAS"] = ras

    wet: dict[str, Any] = {}
    for name in (*unit, "p"):
        with FoamFile(last / name) as f:
            wet[name] = f["internalField"]
    boundary: dict[str, Any] = {}
    for name, scale in unit.items():
        with FoamFile(folder / "0" / name) as f:
            patches = _values(f["boundaryField"])
            dims = f["dimensions"]
        # Every number of a patch (value, inletValue) has the unit of its field.
        boundary[name] = {patch: {k: v if isinstance(v, str | bool) else np.asarray(v) * scale
                                  for k, v in entries.items()}
                          for patch, entries in patches.items()}
        with FoamFile(out / "0" / name) as f:
            f["FoamFile"] = _header(name, "volVectorField" if name == "U" else "volScalarField")
            f["dimensions"] = dims
            f["internalField"] = np.asarray(wet[name]) * scale
            f["boundaryField"] = {p: {k: _plain(v) for k, v in e.items()}
                                  for p, e in boundary[name].items()}
    start = table[0][1]
    walls = {w: {"type": "fixedFluxPressure", "value": start} for w in WALLS}
    with FoamFile(out / "0/p_rgh") as f:
        f["FoamFile"] = _header("p_rgh", "volScalarField")
        f["dimensions"] = dim(mass=1, length=-1, time=-2)
        f["internalField"] = start + RHO * u**2 * np.asarray(wet["p"])
        f["boundaryField"] = {
            **walls, "inlet": {"type": "zeroGradient"}, "channel": {"type": "zeroGradient"},
            "outlet": {"type": "uniformFixedValue", "uniformValue": ("table", table),
                       "value": start},
            "frontAndBack": {"type": "empty"}}
    with FoamFile(out / "0/alpha.water") as f:
        f["FoamFile"] = _header("alpha.water", "volScalarField")
        f["dimensions"] = dim()
        f["internalField"] = 1.0
        f["boundaryField"] = {
            **{w: {"type": "zeroGradient"} for w in (*WALLS, "channel")},
            "inlet": {"type": "fixedValue", "value": 1.0},
            "outlet": {"type": "inletOutlet", "inletValue": 1.0, "value": 1.0},
            "frontAndBack": {"type": "empty"}}
    return out


def _values(data: Any) -> Any:
    """A sub-dictionary of a foamlib file as a `dict` (foamlib types it as any entry)."""
    return data.as_dict()


def _plain(v: Any) -> Any:
    """A number of a patch entry in the form that foamlib writes."""
    return float(v) if isinstance(v, np.ndarray) and v.ndim == 0 else v


# ---------------------------------------------------------------- the record


def cavitating_history(case: CavitatingCase, run: Path) -> dict[str, NDArray[np.float64]]:
    """The rows of the cavitating run: `t` (c / U), `cl`, `cd`, `cm` (quarter chord, nose up), `k`
    (from the mean pressure at the inlet) and `vapour` (its volume for 1 m of span, in c^2)."""
    pp = Path(run) / "postProcessing"
    force = post._merged(pp / "forcesAll", "force.dat")
    moment = post._merged(pp / "forcesAll", "moment.dat")
    inlet = post._merged(pp / "inlet", "surfaceFieldValue.dat")
    water = post._merged(pp / "water", "volFieldValue.dat")
    n = min(len(force), len(moment), len(inlet), len(water))
    if n == 0:
        raise FileNotFoundError(f"no force output in {pp}")
    force, moment, inlet, water = force[:n], moment[:n], inlet[:n], water[:n]
    a = math.radians(case.alpha_deg)
    area = case.head * case.chord**2 * SPAN
    fx, fy = force[:, 1], force[:, 2]
    return {
        "t": force[:, 0] / case.second,
        "cl": (-fx * math.sin(a) + fy * math.cos(a)) / area,
        "cd": (fx * math.cos(a) + fy * math.sin(a)) / area,
        "cm": -moment[:, 3] / (area * case.chord),
        "k": (inlet[:, 1] - P_VAPOUR) / case.head,
        "vapour": (water[0, 1] - water[:, 1]) / (case.chord**3 * SPAN),
    }


def means(h: dict[str, NDArray[np.float64]], start: float, end: float) -> dict[str, float]:
    """The time means of each column between two times (c / U). The steps can have different
    lengths, so the mean is an integral over time."""
    keep = (h["t"] >= start) & (h["t"] <= end)
    t = h["t"][keep]
    if len(t) < 2:
        raise ValueError(f"no output between {start:g} and {end:g} c / U")
    return {k: float(np.trapezoid(v[keep], t) / (t[-1] - t[0])) for k, v in h.items() if k != "t"}


def run_cavitating(case: CavitatingCase, folder: Path, scope: foam.Scope, *,
                   limit_s: float | None = None, poll_s: float = POLL_S) -> CavitatingResult:
    """Run the wet and the cavitating run of the case in `folder` (absent or empty) and give the
    record, also as `folder/result.json`. After `limit_s` seconds of the cavitating run (default:
    `LONGEST` times the estimate) its process is ended, and the record has the time that it
    reached."""
    t0 = time.monotonic()
    if limit_s is None:
        limit_s = LONGEST * 3600.0 * case.hours
    folder = Path(folder)
    key = case.key
    plan = write_wet(case, folder)
    scope.run(["blockMesh"], folder, "blockMesh")
    scope.run(["checkMesh", "-constant"], folder, "checkMesh")
    numbers, flags = read_check_mesh((folder / "log.checkMesh").read_text())
    _, steady = run_steady(case, folder, scope, poll_s)
    run = write_cavitating(case, folder)
    scope.run(["transformPoints", "-scale", f"{case.chord:.12g}"], run, "transformPoints")
    t1 = time.monotonic()
    proc = scope.start(["interPhaseChangeFoam"], run, "interPhaseChangeFoam")
    timed_out = False
    try:
        proc.wait(timeout=limit_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        foam.stop(proc)
    except BaseException:
        foam.stop(proc)
        raise
    if not timed_out and proc.returncode != 0:
        raise foam.OpenFoamFailed(f"interPhaseChangeFoam failed with code {proc.returncode} in "
                                  f"{run} (see log.interPhaseChangeFoam)")
    h = cavitating_history(case, run)
    (folder / HISTORY).parent.mkdir()
    np.savetxt(folder / HISTORY, np.column_stack(list(h.values())), fmt="%.7g", delimiter=",",
               header=",".join(h), comments="")
    wall = time.monotonic() - t1
    steps = (run / "log.interPhaseChangeFoam").read_text().count("\nTime = ")
    reached = float(h["t"][-1])
    middle = 0.5 * (MEAN_FROM + reached)
    result = CavitatingResult(
        key=key, case=case.as_dict(), openfoam=foam.openfoam_version(),
        mesh={"n_cells": plan.n_cells, "check_mesh": numbers, "flags": flags}, wet=steady,
        wet_two_phase=means(h, 0.5 * HOLD, HOLD) if reached > HOLD else None,
        t_end=reached, timed_out=timed_out, steps=steps, seconds_per_step=wall / max(steps, 1),
        value=means(h, MEAN_FROM, reached) if reached > MEAN_FROM else None,
        halves=[means(h, MEAN_FROM, middle), means(h, middle, reached)]
        if reached > MEAN_FROM else None,
        wall_s=time.monotonic() - t0)
    (folder / "result.json").write_text(result.to_json())
    return result
