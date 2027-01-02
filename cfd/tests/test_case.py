"""The case files, the result key, the result record, the run rules and the scope. No test here
runs OpenFOAM."""

import dataclasses
import math
import subprocess
from pathlib import Path
from typing import Any

import hydrosandbox_cfd
import numpy as np
import pytest
from foamlib import FoamFile  # pyright: ignore[reportMissingImports]
from hydrosandbox_cfd import foam, post, run, task
from hydrosandbox_cfd.case import CaseResult, SectionCase, time_folders, write_case, write_urans
from hydrosandbox_cfd.mesh import MeshRefused
from hydrosandbox_cfd.shape import hinge_point

import hydrosandbox as hs

DATA = Path(__file__).parent / "data"


@pytest.fixture
def case(naca0009) -> SectionCase:
    """The coarse NACA 0009 case of the slow test."""
    return SectionCase(naca0009, hinge=0.8, flap_deg=0.0, alpha_deg=2.0, re=1.43e6, f=1.41421356)


def _read(path: Path) -> Any:
    """A foamlib file as plain Python values."""
    return FoamFile(path).as_dict()


def _words(value) -> str:
    """A foamlib value as the words of the file."""
    if isinstance(value, (tuple, list)):
        return " ".join(_words(v) for v in value)
    return str(value)


def test_the_case_files_have_the_settings_of_the_spec(case, tmp_path):
    folder = tmp_path / "c"
    plan = write_case(case, folder)
    assert plan.n_cells == 33434
    assert (folder / "case.foam").is_file()  # the marker of the PyVista reader

    schemes = _read(folder / "system/fvSchemes")
    for name in ("U", "k", "omega"):
        assert _words(schemes["divSchemes"][f"div(phi,{name})"]) == (
            f"bounded Gauss linearUpwind grad({name})"
        )
        assert _words(schemes["gradSchemes"][f"grad({name})"]) == "cellLimited Gauss linear 1"

    ras = _read(folder / "constant/turbulenceProperties")["RAS"]
    assert ras["model"] == "kOmegaSST"
    assert ras["kOmegaSSTCoeffs"]["decayControl"] is True

    u = _read(folder / "0/U")["boundaryField"]
    assert u["farfield"]["type"] == "freestreamVelocity"
    a = math.radians(2.0)
    np.testing.assert_allclose(
        np.asarray(u["farfield"]["freestreamValue"], float), [math.cos(a), math.sin(a), 0.0],
        atol=1e-15,
    )
    assert u["foil_main"]["type"] == "noSlip"
    assert _read(folder / "0/p")["boundaryField"]["farfield"]["type"] == "freestreamPressure"
    nut = _read(folder / "0/nut")["boundaryField"]
    for wall in ("foil_main", "foil_flap"):
        assert nut[wall]["type"] == "nutUSpaldingWallFunction"
    assert _read(folder / "0/omega")["boundaryField"]["foil_flap"]["blended"] is True

    functions = _read(folder / "system/controlDict")["functions"]
    forces = {k: v for k, v in functions.items() if v["type"] == "forces"}
    assert len(forces) == 2
    xh, yh = hinge_point(case.airfoil, 0.8)
    np.testing.assert_allclose(np.asarray(forces["forcesAll"]["CofR"], float), [0.25, 0, 0])
    np.testing.assert_allclose(np.asarray(forces["forcesFlap"]["CofR"], float), [xh, yh, 0])
    assert list(forces["forcesFlap"]["patches"]) == ["foil_flap"]

    solution = _read(folder / "system/fvSolution")
    assert solution["SIMPLE"]["consistent"] is True
    assert dict(solution["relaxationFactors"]["equations"]) == {"U": 0.9, "k": 0.7, "omega": 0.7}
    assert (folder / "system/blockMeshDict").is_file()
    assert (folder / "system/wallSample").is_file()


def test_a_full_case_folder_is_refused(case, tmp_path):
    (tmp_path / "old.txt").write_text("x")
    with pytest.raises(FileExistsError, match="not empty"):
        write_case(case, tmp_path)


def test_the_urans_files_have_the_settings_of_the_spec(case, tmp_path):
    folder = tmp_path / "c"
    write_case(case, folder)
    # A steady run that stopped at iteration 4164: its fields are the start of the URANS run.
    (folder / "4164").mkdir()
    for name in ("U", "p", "k", "omega", "nut"):
        (folder / "4164" / name).write_bytes((folder / "0" / name).read_bytes())

    urans = write_urans(folder, limit=2.0)
    assert urans == folder / "urans"
    control = _read(urans / "system/controlDict")
    assert control["application"] == "pimpleFoam"
    # The step follows the Courant number (measured 2027-01-02: with the fixed step of 2e-4 the
    # start from the steady fields blew up, NACA 4415 at 14 and 17 deg).
    assert control["adjustTimeStep"] is True
    assert control["maxCo"] == 2
    assert control["maxDeltaT"] == pytest.approx(2e-4)
    assert control["deltaT"] == pytest.approx(2e-5)
    # The fields come at the exact times that the watcher reads.
    assert control["writeControl"] == "adjustableRunTime"
    assert control["writeInterval"] == pytest.approx(0.01)
    assert control["endTime"] == pytest.approx(2.0)
    assert control["startTime"] == 0
    assert _read(urans / "system/fvSchemes")["ddtSchemes"]["default"] == "backward"
    solution = _read(urans / "system/fvSolution")
    for p in ("p", "pFinal"):
        assert solution["solvers"][p]["solver"] == "PCG"
        assert solution["solvers"][p]["preconditioner"] == "DIC"
    assert solution["PIMPLE"]["nOuterCorrectors"] == 2
    assert solution["PIMPLE"]["nCorrectors"] == 2
    assert "SIMPLE" not in solution
    for name in ("U", "p", "k", "omega", "nut"):
        assert (urans / "0" / name).read_bytes() == (folder / "4164" / name).read_bytes()


def test_the_key_changes_with_each_value(case, monkeypatch):
    monkeypatch.setattr(foam, "openfoam_version", lambda: "OpenFOAM-v2412 (2412), build v2412")
    lower = case.airfoil.lower
    moved = (*lower[:-1], (lower[-1][0], lower[-1][1] - 1e-6))  # one point moves by 1e-6 c
    key = case.key
    assert key == dataclasses.replace(case).key  # equal values, equal key
    assert key == dataclasses.replace(case, hinge=4 / 5, re=1430000).key  # int and float
    changed = {
        "hinge": 0.75, "flap_deg": 2.0, "alpha_deg": 0.0, "re": 1e6, "f": 1.0, "radius_c": 60.0,
        "name": "front foil",
        "urans_limit": 0.0,
        "airfoil": hs.Airfoil(case.airfoil.name, case.airfoil.upper, moved),
    }
    keys = {key}
    for field_name, value in changed.items():
        keys.add(dataclasses.replace(case, **{field_name: value}).key)
    assert len(keys) == 1 + len(changed)

    maker = hydrosandbox_cfd.MAKER_VERSION
    monkeypatch.setattr(hydrosandbox_cfd, "MAKER_VERSION", maker + 1)
    assert case.key not in keys
    monkeypatch.setattr(hydrosandbox_cfd, "MAKER_VERSION", maker)
    assert case.key == key
    monkeypatch.setattr(foam, "openfoam_version", lambda: "OpenFOAM-v2506 (2506), build v2506")
    assert case.key not in keys


def test_openfoam_missing_is_a_clear_error(tmp_path, monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    with pytest.raises(foam.OpenFoamMissing, match="pixi run -e cfd"):
        foam.openfoam_version()


def test_no_systemd_session_is_refused(monkeypatch):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    with pytest.raises(foam.NoSystemdSession, match="systemd user session"):
        foam.Scope()


def test_a_closed_trailing_edge_is_refused_with_the_section_name(tmp_path):
    sharp = hs.Airfoil.naca4("0009")
    closed = SectionCase(sharp, hinge=0.8, flap_deg=0.0, alpha_deg=0.0, re=1e6)
    with pytest.raises(MeshRefused, match="NACA 0009.*blunt trailing edge"):
        write_case(closed, tmp_path / "a")
    named = dataclasses.replace(closed, name="front foil")
    with pytest.raises(MeshRefused, match="front foil"):
        write_case(named, tmp_path / "b")


def test_the_steady_watcher_stops_a_converged_run_and_a_limit_cycle():
    converged = post.history(DATA / "n0_a2_f1", 2.0, 0.8)
    assert run.steady_stop(converged) == "converged"

    # A limit cycle of the coarse case: period 12.5 iterations, cl half amplitude 2.5e-4.
    it = np.arange(1.0, 4201.0)
    wave = np.sin(2.0 * math.pi * it / 12.5)
    cycle = {"it": it, "cl": 0.2177 + 2.5e-4 * wave, "cd": 0.0095 + 1e-5 * wave,
             "cm": 5e-4 + 1.5e-4 * wave, "ch": -3.6e-4 + 2.8e-5 * wave}
    cycle["ch_f"] = cycle["ch"] / 0.04
    for name in post.RESIDUAL_FIELDS:
        cycle[name] = np.geomspace(1.0, 1e-5, len(it))
    assert run.steady_stop(cycle) == "limit cycle"
    # Before 4000 iterations a cycle does not stop the run.
    short = {k: v[:3900] for k, v in cycle.items()}
    assert run.steady_stop(short) is None
    # A span that falls fast is not a limit cycle.
    decay = dict(cycle)
    for k in ("cl", "cd", "cm", "ch", "ch_f"):
        decay[k] = 0.2 + 0.1 * np.exp(-it / 600.0) * wave
    assert run.steady_stop(decay) is None


CHECK_MESH_LOG = """\
Checking geometry...
    Overall domain bounding box (-29 -30 0) (31 30 1)
    Boundary openness (4.203623189e-18 6.506780249e-18 -1.396497366e-17) OK.
 ***High aspect ratio cells found, Max aspect ratio: 1715.693017, number of cells 208
  <<Writing 208 cells with high aspect ratio to set highAspectRatioCells
    Min volume = 4.498297849e-09. Max volume = 18.26692624.  Cell volumes OK.
    Mesh non-orthogonality Max: 86.80748535 average: 9.027050768
   *Number of severely non-orthogonal (> 70 degrees) faces: 22.
    Non-orthogonality check OK.
    Max skewness = 0.7770539269 OK.

Failed 1 mesh checks.
"""


def test_check_mesh_failures_are_flags():
    numbers, flags = run.read_check_mesh("    cells:            33434\n" + CHECK_MESH_LOG)
    assert numbers["cells"] == 33434
    assert numbers["max_non_orthogonality"] == pytest.approx(86.80748535)
    assert numbers["max_skewness"] == pytest.approx(0.7770539269)
    assert numbers["max_aspect_ratio"] == pytest.approx(1715.693017)
    assert numbers["ok"] is False
    assert flags == ["checkMesh: high aspect ratio 1716 (208 cells)"]


def test_the_health_flags_follow_the_spec_limits():
    good = post.WallCheck(ch_own=-1e-3, yplus_mean=0.7, yplus_max_away=1.5, yplus_base_max=6.0,
                          reversed_x=None, near_separation_x=None)
    assert run.health_flags(good, ch_forces=-1.0002e-3) == ["cd not verified"]
    bad = post.WallCheck(ch_own=-1e-3, yplus_mean=1.04, yplus_max_away=2.2, yplus_base_max=6.0,
                         reversed_x=0.97, near_separation_x=0.95)
    flags = run.health_flags(bad, ch_forces=-1.002e-3)
    assert len(flags) == 6
    assert flags[-1] == "cd not verified"
    joined = "\n".join(flags)
    for text in ("y+ mean 1.04", "y+ max 2.2", "second hinge moment", "reversed wall shear",
                 "x = 0.97", "near separation", "x = 0.95"):
        assert text in joined


def test_the_result_record_reads_back(case, monkeypatch):
    monkeypatch.setattr(foam, "openfoam_version", lambda: "OpenFOAM-v2412 (2412), build v2412")
    result = CaseResult(
        key=case.key,
        case=case.as_dict(),
        mesh={"n_cells": 33434, "hte": 9.45e-5},
        steady={"class": "converged", "iterations": 1607},
        urans=None,
        value=post.Coefficients(0.2172, 0.0094, 5e-4, -3.6e-4, -0.009),
        health={"flags": ["cd not verified"]},
        wall_s=340.0,
        openfoam="OpenFOAM-v2412 (2412), build v2412",
        views={"field": "views/field.vtp"},
    )
    back = CaseResult.from_json(result.to_json())
    assert back == result
    assert back.views == {"field": "views/field.vtp"}
    assert isinstance(back.value, post.Coefficients)
    assert back.convergence == "converged"
    empty = dataclasses.replace(result, value=None, urans={"t_end": 2.0})
    assert CaseResult.from_json(empty.to_json()) == empty


def test_the_stop_write_replaces_the_control_dict_in_one_step(case, tmp_path):
    folder = tmp_path / "c"
    write_case(case, folder)
    before = sorted(p.name for p in (folder / "system").iterdir())
    run._write_stop(folder)
    control = _read(folder / "system/controlDict")
    assert control["stopAt"] == "noWriteNow"
    assert control["application"] == "simpleFoam"
    assert len(control["functions"]) == 5
    assert sorted(p.name for p in (folder / "system").iterdir()) == before  # no temporary file


def test_the_wall_samples_have_ten_digits(case, tmp_path):
    folder = tmp_path / "c"
    write_case(case, folder)
    sample = _read(folder / "system/wallSample")["functions"]["wallSample"]
    assert sample["surfaceFormat"] == "raw"
    assert sample["formatOptions"]["raw"]["precision"] == 10


class FakeSolver:
    """A solver that writes `rows` steps of force and residual output for each `wait`, and a time
    folder every `write_every` steps, as OpenFOAM does. It stops one step after it reads
    `stopAt noWriteNow`, or at `end` steps. The speed (`rows`) stands for the machine speed and
    the time between two reads of the watcher."""

    def __init__(self, folder: Path, series, dt: float, write_every: int, end: int, rows: int):
        self.folder, self.series, self.dt = folder, series, dt
        self.write_every, self.end, self.rows = write_every, end, rows
        self.step = 0
        self.returncode: int | None = None
        pp = folder / "postProcessing"
        self.files = {}
        for name, head in (("forcesAll/0/force.dat", "total_x total_y total_z"),
                           ("forcesAll/0/moment.dat", "total_x total_y total_z"),
                           ("forcesFlap/0/moment.dat", "total_x total_y total_z"),
                           ("residuals/0/solverInfo.dat",
                            "Ux_initial Uy_initial p_initial k_initial omega_initial")):
            (pp / name).parent.mkdir(parents=True, exist_ok=True)
            (pp / name).write_text(f"# Time {head}\n")
            self.files[name] = pp / name

    def _time(self, step: int) -> str:
        return f"{step * self.dt:.8g}"

    def _advance(self) -> None:
        self.step += 1
        t = self._time(self.step)
        v = self.series(self.step * self.dt)
        rows = {
            "forcesAll/0/force.dat": (post.Q * v["cd"], post.Q * v["cl"], 0.0),
            "forcesAll/0/moment.dat": (0.0, 0.0, -post.Q * v["cm"]),
            "forcesFlap/0/moment.dat": (0.0, 0.0, -post.Q * v["ch"]),
            "residuals/0/solverInfo.dat": (v["res"],) * 5,
        }
        for name, values in rows.items():
            with open(self.files[name], "a") as out:
                out.write(t + " " + " ".join(f"{x:.12e}" for x in values) + "\n")
        if self.step % self.write_every == 0 or self.step == self.end:  # OpenFOAM writes at the end
            (self.folder / t).mkdir()
            (self.folder / t / "U").write_text(t)

    def wait(self, timeout=None):
        if self.returncode is not None:
            return self.returncode
        if "noWriteNow" in (self.folder / "system/controlDict").read_text():
            self._advance()  # the step that runs while the solver reads the stop
            self.returncode = 0
            return 0
        for _ in range(self.rows):
            self._advance()
            if self.step >= self.end:
                self.returncode = 0
                return 0
        raise subprocess.TimeoutExpired("fake", timeout or 0.0)

    def poll(self):
        return self.returncode


def _steady_series(t: float) -> dict[str, float]:
    """A limit cycle of period 12.5 iterations, residuals falling 5 orders."""
    wave = math.sin(2.0 * math.pi * t / 12.5)
    return {"cl": 0.2177 + 2.5e-4 * wave, "cd": 0.0095 + 1e-5 * wave,
            "cm": 5e-4 + 1.5e-4 * wave, "ch": -3.6e-4 + 2.8e-5 * wave,
            "res": 10.0 ** (-5.0 * min(t, 3000.0) / 3000.0)}


def _urans_series(t: float) -> dict[str, float]:
    """An oscillation of period 0.025 c/U that decays: it settles near t = 0.3."""
    wave = math.exp(-t / 0.04) * math.sin(2.0 * math.pi * t / 0.025)
    return {"cl": 0.2 + 0.05 * wave, "cd": 0.0095 + 1e-3 * wave, "cm": 5e-4 + 1e-3 * wave,
            "ch": -3.6e-4 + 1e-4 * wave, "res": 1e-6}


def _fake_run(case, folder: Path, series, dt: float, write_every: int, end: int, rows: int,
              grid: list[float], rule):
    write_case(case, folder)
    proc = FakeSolver(folder, series, dt, write_every, end, rows)

    def read():
        return post.history(folder, 0.0, 0.8)

    judge = run._Judge(folder, grid, rule)
    run._watch(proc, "fake", folder, read, judge, 0.0)  # pyright: ignore[reportArgumentType]
    times = [d.name for d in time_folders(folder)]
    return judge.reason, judge.stop, read(), times, proc.step


@pytest.mark.parametrize("kind", ["steady", "urans"])
def test_the_stop_does_not_depend_on_the_speed(case, tmp_path, kind):
    if kind == "steady":
        series, dt, write_every, end, rule = _steady_series, 1.0, 100, 20000, run.steady_stop
        grid, speeds = run.checkpoints(100, 20000), (157, 1013)
    else:
        series, dt, write_every, end, rule = _urans_series, 2e-4, 50, 10000, run.urans_stop
        grid, speeds = run.checkpoints(0.01, 2.0), (61, 487)
    out = [_fake_run(case, tmp_path / f"{kind}{rows}", series, dt, write_every, end, rows, grid,
                     rule) for rows in speeds]
    (reason_a, stop_a, h_a, times_a, steps_a), (reason_b, stop_b, h_b, times_b, steps_b) = out
    assert steps_a != steps_b  # the solvers ran to different steps before they stopped
    assert reason_a == reason_b == ("limit cycle" if kind == "steady" else "settled")
    assert stop_a == stop_b
    assert h_a["it"][-1] == pytest.approx(stop_a)
    for k in ("it", "cl", "cd", "cm", "ch_f"):
        np.testing.assert_array_equal(h_a[k], h_b[k])
    assert times_a == times_b == [f"{stop_a:.8g}"]  # only the fields of the stop point are kept
    if kind == "steady":
        assert stop_a == 4000.0
        assert run.steady_stop(h_a) == "limit cycle"
        assert post.classify_steady(h_a) == post.classify_steady(h_b)
    else:
        value = post.settled_urans(h_a["it"], h_a)
        assert value is not None and value == post.settled_urans(h_b["it"], h_b)


def test_a_run_that_ends_alone_stops_at_its_last_checkpoint(case, tmp_path):
    def flat(t: float) -> dict[str, float]:
        return {"cl": 0.2 + 1e-3 * math.sin(t), "cd": 0.01, "cm": 0.0, "ch": -1e-4, "res": 1.0}

    reason, stop, h, times, _ = _fake_run(
        case, tmp_path / "c", flat, dt=1.0, write_every=100, end=1050, rows=300,
        grid=run.checkpoints(100, 1050), rule=run.steady_stop)
    assert reason is None
    assert stop is None
    assert h["it"][-1] == 1050.0
    assert times == ["1050"]
    assert run.checkpoints(100, 1050)[-2:] == [1000.0, 1050.0]


@pytest.mark.parametrize(("model", "fields"), [
    ("SpalartAllmaras", ("nuTilda",)),
    ("kOmegaSSTLM", ("k", "omega", "gammaInt", "ReThetat")),
])
def test_another_turbulence_model_has_its_own_fields(case, tmp_path, model, fields):
    """Each field that the model solves has a start file, a scheme, a solver and a relaxation,
    steady and URANS, and no other turbulence field is there."""
    other = dataclasses.replace(case, model=model)
    folder = tmp_path / "c"
    write_case(other, folder)
    assert _read(folder / "constant/turbulenceProperties")["RAS"]["model"] == model
    assert {p.name for p in (folder / "0").iterdir()} == {"U", "p", "nut", *fields}
    schemes = _read(folder / "system/fvSchemes")["divSchemes"]
    solution = _read(folder / "system/fvSolution")
    (folder / "4164").mkdir()
    for p in (folder / "0").iterdir():
        (folder / "4164" / p.name).write_bytes(p.read_bytes())
    later = _read(write_urans(folder, limit=2.0) / "system/fvSolution")["solvers"]
    for name in fields:
        assert _words(schemes[f"div(phi,{name})"]).startswith("bounded Gauss")
        assert name in solution["solvers"] and name in later and f"{name}Final" in later
        assert solution["relaxationFactors"]["equations"][name] == 0.7
        assert (folder / "urans/0" / name).is_file()
    assert "omega" in fields or "omega" not in solution["solvers"]


def test_the_model_is_in_the_key_the_folder_and_the_manifest_only_when_it_is_not_sst(
        case, monkeypatch):
    """So each result of the time before this field keeps its key and its folder."""
    monkeypatch.setattr(foam, "openfoam_version", lambda: "OpenFOAM-v2412 (2412), build v2412")
    other = dataclasses.replace(case, model="SpalartAllmaras")
    assert "model" not in case.as_dict() and "model" not in task._case_document(case, "x")
    assert other.key != case.key and other.tag != case.tag
    assert task._case_of(task._case_document(other, "x")) == other
    assert task._case_of(task._case_document(case, "x")) == case


def test_a_model_that_the_tool_does_not_know_is_refused(case):
    with pytest.raises(ValueError, match="realizableKE"):
        dataclasses.replace(case, model="realizableKE")


def test_the_wall_cell_is_in_the_key_the_folder_and_the_manifest_only_when_it_is_not_1(
        case, tmp_path, monkeypatch):
    monkeypatch.setattr(foam, "openfoam_version", lambda: "OpenFOAM-v2412 (2412), build v2412")
    thin = dataclasses.replace(case, wall_cell=0.4)
    assert "wall_cell" not in case.as_dict() and "wall_cell" not in task._case_document(case, "x")
    assert thin.key != case.key and thin.tag != case.tag
    assert task._case_of(task._case_document(thin, "x")) == thin
    first = write_case(case, tmp_path / "a").layer["first_cell"]
    assert write_case(thin, tmp_path / "b").layer["first_cell"] == pytest.approx(
        0.4 * first, rel=0.01)


def test_the_urans_time_step_goes_down_with_the_wall_cell(case, tmp_path):
    """With the step of the usual mesh, a wall cell of 0.25 made `pimpleFoam` blow up in 0.02 c/U
    (measured 2027-01-02, NACA 2412 at 15.8 deg, two turbulence models)."""
    thin = dataclasses.replace(case, wall_cell=0.25)
    write_case(thin, tmp_path / "c")
    (tmp_path / "c/4164").mkdir()
    for p in (tmp_path / "c/0").iterdir():
        (tmp_path / "c/4164" / p.name).write_bytes(p.read_bytes())
    control = _read(write_urans(tmp_path / "c", limit=2.0, step=thin.urans_step)
                    / "system/controlDict")
    assert control["maxDeltaT"] == pytest.approx(0.25 * 2e-4)
    assert control["deltaT"] == pytest.approx(0.25 * 2e-5)
    assert case.urans_step == 2e-4
    assert dataclasses.replace(case, wall_cell=2.0).urans_step == 2e-4  # never a larger step
