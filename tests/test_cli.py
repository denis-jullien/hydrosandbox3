# tests/test_cli.py
import json
import os
import re
import sys
from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.cli import main


def run(capsys, *args):
    code = main(list(args))
    return code, capsys.readouterr().out


def test_cli_flow(tmp_path, capsys):
    boat = tmp_path / "boat"
    assert run(capsys, "new-reference", str(boat))[0] == 0
    code, out = run(capsys, "--json", "describe", str(boat))
    assert code == 0 and json.loads(out)["craft"]["name"] == "reference"
    code, out = run(capsys, "--json", "check", str(boat))
    assert code == 0 and json.loads(out)["passed"] is True
    code, out = run(capsys, "mesh", str(boat), "--out", str(tmp_path / "vtk"))
    assert code == 0 and (tmp_path / "vtk" / "lattice_front_foil.vtp").exists()


def test_cli_reports_a_failed_gate_and_a_bad_document(tmp_path, capsys):
    boat = tmp_path / "boat"
    assert run(capsys, "new-reference", str(boat))[0] == 0
    plan = json.loads((boat / "solve.json").read_text()); plan["dt_s"] = 0.02
    (boat / "solve.json").write_text(json.dumps(plan))
    code, out = run(capsys, "--json", "check", str(boat))
    assert code == 1 and json.loads(out)["passed"] is False
    vessel = json.loads((boat / "craft.json").read_text()); vessel["parts"][0]["type"] = "Foyl"
    (boat / "craft.json").write_text(json.dumps(vessel))
    code, out = run(capsys, "--json", "describe", str(boat))
    assert code == 2 and json.loads(out)["error"]["kind"] == "UnknownKeys"


# Tests added after the brief's tests: the behaviours that the brief and the rulings mandate.

def without_kept_line(err):
    """`err` without the line that each command with kept results prints (decision A2)."""
    return "".join(line for line in err.splitlines(keepends=True)
                   if not line.startswith("hs: kept results "))


def run_all(capsys, *args):
    code = main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, without_kept_line(captured.err)


def _new(tmp_path, capsys):
    boat = tmp_path / "boat"
    assert run(capsys, "new-reference", str(boat))[0] == 0
    return boat


def _set_dt(boat, dt_s):
    plan = json.loads((boat / "solve.json").read_text())
    plan["dt_s"] = dt_s
    (boat / "solve.json").write_text(json.dumps(plan))


def test_new_reference_writes_the_reference_plan(tmp_path, capsys):
    boat = tmp_path / "boat"
    code, out, err = run_all(capsys, "--json", "new-reference", str(boat))
    doc = json.loads(out)
    assert code == 0 and err == ""
    assert doc["files"] == [str(boat / "craft.json"), str(boat / "solve.json")]
    project = hs.Project.load(boat)
    assert doc["craft"] == project.craft.id and doc["mesh"] == project.solve.mesh_id
    plan = project.solve
    assert plan.dt_s == 0.005 and plan.reference_speed_ms == 6.0
    assert plan.speed_range_ms == (4.0, 10.0)


def test_new_reference_refuses_an_existing_project(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    _set_dt(boat, 0.0025)
    before = (boat / "solve.json").read_text()
    code, out, err = run_all(capsys, "new-reference", str(boat))
    assert code == 2 and out == ""
    assert err.startswith("InvalidDefinition: ") and "already" in err and err.count("\n") == 1
    assert (boat / "solve.json").read_text() == before
    code, out, _ = run_all(capsys, "--json", "new-reference", str(boat))
    assert code == 2 and json.loads(out)["error"]["data"]["present"] == ["craft.json", "solve.json"]


def test_new_reference_refuses_a_folder_of_the_old_form(tmp_path, capsys):
    """A folder that holds only a `vessel.json` (the form of before hs.Craft) is a project too."""
    boat = tmp_path / "boat"
    boat.mkdir()
    (boat / "vessel.json").write_text("{}")
    code, out, _ = run_all(capsys, "--json", "new-reference", str(boat))
    assert code == 2 and json.loads(out)["error"]["data"]["present"] == ["vessel.json"]
    assert not (boat / "craft.json").exists()


def test_new_reference_in_a_folder_that_cannot_be_made(tmp_path, capsys):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    code, out, err = run_all(capsys, "new-reference", str(blocker / "boat"))
    assert code == 2 and out == "" and err.count("\n") == 1


def test_describe_text_and_json_after_the_command(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    code, out, err = run_all(capsys, "describe", str(boat))
    assert code == 0 and err == ""
    assert "parts (5):" in out and "yaw: joint" in out and "front_foil   4" in out
    code, out, _ = run_all(capsys, "describe", str(boat), "--json")
    doc = json.loads(out)
    assert code == 0 and doc["craft"]["name"] == "reference"
    assert [r["part"] for r in doc["part_mesh"]] == ["front_foil", "front_strut", "elevator", "rudder"]


def test_missing_folder(tmp_path, capsys):
    none = str(tmp_path / "none")
    for command in (["describe", none], ["check", none],
                    ["mesh", none, "--out", str(tmp_path / "out")]):
        code, out, err = run_all(capsys, *command)
        assert code == 2 and out == "" and err.startswith("MissingKeys: ") and err.count("\n") == 1
    code, out, err = run_all(capsys, "check", str(tmp_path / "none"), "--json")
    assert code == 2 and err == "" and json.loads(out)["error"]["kind"] == "MissingKeys"
    assert not (tmp_path / "out").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file with mode 000")
def test_a_file_that_cannot_be_read(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    (boat / "craft.json").chmod(0)
    try:
        code, out, err = run_all(capsys, "describe", str(boat))
        assert code == 2 and out == "" and err.startswith("PermissionError: ")
        code, out, err = run_all(capsys, "--json", "describe", str(boat))
        assert code == 2 and json.loads(out)["error"]["data"]["file"] == str(boat / "craft.json")
    finally:
        (boat / "craft.json").chmod(0o644)


def test_an_error_without_json_is_one_line_on_stderr(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    vessel = json.loads((boat / "craft.json").read_text())
    vessel["parts"][0]["type"] = "Foyl"
    (boat / "craft.json").write_text(json.dumps(vessel))
    code, out, err = run_all(capsys, "describe", str(boat))
    assert code == 2 and out == ""
    assert err.startswith("UnknownKeys: ") and "Foyl" in err and err.count("\n") == 1


def test_check_text_and_a_failed_gate(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    code, out, _ = run_all(capsys, "check", str(boat))
    first, second = out.splitlines()[:2]
    assert code == 0 and first == f"{boat} (project)" and second.startswith("gate ")
    assert out.endswith("all gates passed\n")
    _set_dt(boat, 0.02)
    code, out, _ = run_all(capsys, "check", str(boat))
    assert code == 1 and "FAIL" in out and "gate result(s) failed" in out
    code, out, _ = run_all(capsys, "check", str(boat), "--json")
    assert code == 1 and json.loads(out)["passed"] is False
    assert json.loads(out)["set"] is None  # a project has no params file


def test_mesh_with_a_failed_gate_writes_no_file(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    _set_dt(boat, 0.02)
    out_dir = tmp_path / "vtk"
    code, out, err = run_all(capsys, "mesh", str(boat), "--out", str(out_dir))
    assert code == 1 and "FAIL" in out and err.startswith("GateFailed: ") and err.count("\n") == 1
    assert out.splitlines()[0] == f"{boat} (project)"
    assert not out_dir.exists()
    code, out, err = run_all(capsys, "--json", "mesh", str(boat), "--out", str(out_dir))
    error = json.loads(out)["error"]
    assert code == 1 and err == "" and error["kind"] == "GateFailed"
    assert error["data"]["passed"] is False and not out_dir.exists()


def test_mesh_json_lists_the_files_and_made_by(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    out_dir = tmp_path / "vtk"
    code, out, _ = run_all(capsys, "mesh", str(boat), "--out", str(out_dir), "--json")
    doc = json.loads(out)
    project = hs.Project.load(boat)
    assert code == 0 and doc["made_by"]["shape"] == project.craft.ids.shape
    assert doc["made_by"]["mesh"] == project.solve.mesh_id
    assert doc["files"][-1] == str(out_dir / "index.json")
    assert all(Path(name).is_file() for name in doc["files"])
    assert doc["set"] is None  # a project has no params file
    code, out, _ = run_all(capsys, "mesh", str(boat), "--out", str(out_dir))
    assert code == 0 and out.splitlines() == [f"{boat} (project)", *doc["files"]]


def test_mesh_pictures_adds_the_png_files(tmp_path, capsys, monkeypatch):
    boat = _new(tmp_path, capsys)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    fake = bin_ / "pvpython"                             # writes each picture; $4 is the folder
    fake.write_text('#!/bin/sh\nfor v in iso top side front; do echo x > "$4/mesh_$v.png"; done\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_))
    out_dir = tmp_path / "vtk"
    code, out, _ = run_all(capsys, "--json", "mesh", str(boat), "--out", str(out_dir), "--pictures")
    files = [Path(name).name for name in json.loads(out)["files"]]
    assert code == 0 and files[-4:] == ["mesh_iso.png", "mesh_top.png", "mesh_side.png", "mesh_front.png"]
    assert "lattice_front_foil.vtp" in files


def test_usage_errors(tmp_path, capsys):
    for args in (["bogus"], [], ["describe"], ["mesh", str(tmp_path)], ["project"]):
        code, out, err = run_all(capsys, *args)
        assert code == 2 and out == "" and "usage: hs" in err and "hs: error: " in err
    code, out, err = run_all(capsys, "--json", "describe")
    error = json.loads(out)["error"]
    assert code == 2 and err == "" and error["kind"] == "UsageError"
    assert "path" in error["message"] and error["data"]["usage"].startswith("usage: hs describe")


def test_help_exits_with_zero(capsys):
    code, out, _ = run_all(capsys, "--help")
    assert code == 0 and "new-reference" in out


def test_entry_point_is_main():
    import tomllib
    scripts = tomllib.loads(Path("pyproject.toml").read_text())["project"]["scripts"]
    assert scripts == {"hs": "hydrosandbox.cli:main"}


def test_a_file_that_is_not_utf8(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    (boat / "craft.json").write_bytes(b"\xff\xfe")
    code, out, err = run_all(capsys, "describe", str(boat))
    assert code == 2 and out == ""
    assert err.startswith("InvalidDefinition: ") and "not UTF-8" in err and err.count("\n") == 1
    code, out, err = run_all(capsys, "--json", "describe", str(boat))
    error = json.loads(out)["error"]
    assert code == 2 and err == "" and error["kind"] == "InvalidDefinition"
    assert error["data"]["file"] == str(boat / "craft.json")


# Added in the fix wave: a record in place of point data, and the site of hs new-reference.

@pytest.mark.parametrize("where", ["surface", "point"])
def test_a_record_in_place_of_airfoil_points_is_an_error_not_a_traceback(tmp_path, capsys, where):
    boat = _new(tmp_path, capsys)
    vessel = json.loads((boat / "craft.json").read_text())
    airfoil = vessel["parts"][0]["sections"][0]["airfoil"]
    record = {"type": "Control", "name": "body"}
    if where == "surface":
        airfoil["upper"] = record
    else:
        airfoil["upper"][3] = record
    (boat / "craft.json").write_text(json.dumps(vessel))
    code, out, _ = run_all(capsys, "--json", "check", str(boat))
    error = json.loads(out)["error"]
    assert code == 2 and error["kind"] == "InvalidDefinition"
    assert error["data"]["path"] == "parts[front_foil].sections[0].airfoil"


def test_new_reference_writes_a_site_with_a_meaning(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    for name in ("craft.json", "solve.json"):
        text = (boat / name).read_text()
        sites = [line for line in text.splitlines() if '"declared_at"' in line]
        assert sites and all(line.strip().rstrip(",") == '"declared_at": "hs new-reference"' for line in sites)
    project = hs.Project.load(boat)
    assert project.craft.id == hs.reference_boat().id and project.craft.body.declared_at == "hs new-reference"


# Added in the fix wave: a fault that is not an HsError is a bug and is not caught.

def test_a_fault_that_is_not_an_hs_error_raises_out_of_main(tmp_path, capsys, monkeypatch):
    from hydrosandbox.cli import project
    boat = _new(tmp_path, capsys)

    def broken(*args, **kwargs):
        raise RuntimeError("a bug")
    monkeypatch.setattr(project, "describe", broken)
    with pytest.raises(RuntimeError, match="a bug"):
        main(["describe", str(boat)])


# Added in the fix wave of stage 1b: no path of this machine in what a command prints.

ROOT = Path(__file__).resolve().parents[1]


def test_a_loaded_vessel_keeps_the_site_of_its_document(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    doc = json.loads((boat / "craft.json").read_text())
    assert doc["declared_at"] == "hs new-reference"
    assert hs.Project.load(boat).craft.declared_at == "hs new-reference"
    code, out, err = run_all(capsys, "describe", str(boat))
    assert code == 0 and err == ""
    assert "declared at: hs new-reference" in out
    assert str(ROOT) not in out and "test_cli.py" not in out and "/home/" not in out
    del doc["declared_at"]  # a document of before this field: optional on read
    (boat / "craft.json").write_text(json.dumps(doc))
    loaded = hs.Project.load(boat).craft
    assert loaded.declared_at == "document" and loaded.id == hs.reference_boat().id


@pytest.mark.parametrize("craft", ["minipoc", pytest.param("kitefoil", marks=pytest.mark.cad_slow)])
def test_describe_json_of_a_saved_craft_holds_no_path_of_this_machine(capsys, craft, tmp_path,
                                                                      monkeypatch):
    # The kitefoil cuts its STEP file for the mesh rows (about 75 s, `cad_slow`). The command
    # runs in another folder: the project reads its files from the parent of its folder.
    monkeypatch.chdir(tmp_path)
    code, out, _ = run_all(capsys, "--json", "describe", str(ROOT / "vessels" / craft / "project"),
                           "--kept", str(tmp_path / "kept"))
    assert code == 0 and json.loads(out)["craft"]["name"] == craft
    assert "/home/" not in out and str(ROOT) not in out and "test_cli.py" not in out


@pytest.mark.cad_slow
def test_check_keeps_the_cuts_of_a_solid_craft_in_the_kept_folder(capsys, tmp_path):
    # Stage 3, Task 9 (E): `--kept` gives the store of `hs.mesh` (as `hs studio --kept`). A
    # second process with the same folder opens no file: here the memory of the process is
    # emptied (`forget`) and the second check makes no kernel work.
    from hydrosandbox.cad import solid_file

    folder, kept = str(ROOT / "vessels" / "kitefoil" / "project"), tmp_path / "kept"
    solid_file.forget()
    code, out, _ = run_all(capsys, "check", folder, "--kept", str(kept))
    assert code == 0 and "all gates passed" in out and "source_distance" in out
    assert sorted(path.name for path in kept.iterdir()) == ["solid_blend", "solid_cut",
                                                             "solid_read"]
    solid_file.forget()
    before = solid_file.kernel_counts()
    code, again, _ = run_all(capsys, "check", folder, "--kept", str(kept))
    assert code == 0 and again == out and solid_file.kernel_counts() == before


def test_the_error_of_hs_cad_solids_names_the_command_not_a_file_of_this_machine(
    tmp_path, capsys, monkeypatch
):
    # The unit is checked from the text of the file, before the CAD kernel opens.
    (tmp_path / "part.step").write_text(
        "ISO-10303-21;\nDATA;\n#1 = ( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) );\n"
        "#2 = ( GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNIT_ASSIGNED_CONTEXT((#1)) "
        "REPRESENTATION_CONTEXT('','') );\nENDSEC;\nEND-ISO-10303-21;\n"
    )
    monkeypatch.chdir(tmp_path)
    code, out, err = run_all(capsys, "cad", "solids", "part.step", "--unit", "m")
    assert code == 2 and out == "" and "declared at hs cad solids" in err
    assert "'mm'" in err and str(ROOT) not in err and "/home/" not in err
    code, out, _ = run_all(capsys, "--json", "cad", "solids", "part.step", "--unit", "m")
    error = json.loads(out)["error"]
    assert code == 2 and error["data"]["site"] == "hs cad solids" and "/home/" not in out


# The commands on a craft file or a project folder: the help names the two

@pytest.mark.parametrize("command", [["check"], ["describe"], ["mesh"], ["status"],
                                     ["references"], ["distance"], ["pose"],
                                     ["export", "rhino"]])
def test_the_help_names_a_craft_file_or_a_project_folder(command, capsys):
    from hydrosandbox.cli.target import TARGET
    assert main([*command, "--help"]) == 0
    out = capsys.readouterr().out
    usage = out.split("\n\n")[0]  # a long usage line is cut in two
    assert out.startswith(f"usage: hs {' '.join(command)} ") and " path" in usage
    assert TARGET in " ".join(out.split())
    assert "a craft file (.py) or a project folder (it holds craft.json and solve.json)" in TARGET


# The commands on a craft file (`hydrosandbox.cli.target`). The MiniPOC craft file is copied
# beside its assets in tmp_path, so that a params file of `vessels/minipoc` plays no part, and
# it is given by a relative path. Each command gives what it gives on the saved project of the
# same file (`vessels/minipoc/project`, the written values) but for the sites.

SMALL = """\
import hydrosandbox as hs

AF = hs.Airfoil.naca4("0012")


def craft(p):
    mass_kg = p.number("mass_kg", 55.0, low=45, high=75)
    wing = hs.Foil("wing", sections=(hs.Section((0.0, -0.4, 0.45), 0.10, AF),
                                     hs.Section((0.0, 0.4, 0.45), 0.10, AF)))
    body = hs.Body(mass_kg=mass_kg, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.6, 0.7))
    return hs.Craft("small", [wing], body=body, axes=hs.Axes.BODY)
"""
"""A craft file with one parameter and no `solve(p)`."""

MINIPOC_PROJECT = ROOT / "vessels" / "minipoc" / "project"


def _minipoc_here(tmp_path, monkeypatch):
    """`minipoc/minipoc.py` in tmp_path, the current folder, with its assets linked beside it."""
    folder = tmp_path / "minipoc"
    folder.mkdir()
    (folder / "minipoc.py").write_text((ROOT / "vessels" / "minipoc" / "minipoc.py").read_text())
    (folder / "assets").symlink_to(ROOT / "vessels" / "minipoc" / "assets")
    (folder / "hull.glb").symlink_to(ROOT / "vessels" / "minipoc" / "hull.glb")
    monkeypatch.chdir(tmp_path)
    return "minipoc/minipoc.py"


def _no_sites(value):
    """`value` with no `declared_at` and no `params`, at each depth."""
    if isinstance(value, dict):
        return {key: _no_sites(item) for key, item in value.items()
                if key not in ("declared_at", "params")}
    if isinstance(value, list):
        return [_no_sites(item) for item in value]
    return value


def test_describe_of_the_minipoc_craft_file_is_that_of_its_project(tmp_path, capsys, monkeypatch):
    path = _minipoc_here(tmp_path, monkeypatch)
    code, out, err = run_all(capsys, "--json", "describe", path)
    _, saved, _ = run_all(capsys, "--json", "describe", str(MINIPOC_PROJECT))
    doc, project = json.loads(out), json.loads(saved)
    assert code == 0 and err == ""
    assert _no_sites(doc) == _no_sites(project) and "params" not in project
    assert doc["craft"]["id"] == project["craft"]["id"]  # the id of the craft holds no site
    assert doc["craft"]["declared_at"].startswith("minipoc/minipoc.py:")
    assert {part["declared_at"].split(":")[0] for part in doc["parts"]} == {"minipoc/minipoc.py"}
    assert "/home/" not in out and str(ROOT) not in out and str(tmp_path) not in out
    assert doc["params"] == {"set": None, "parameters": [
        {"name": "mass_kg", "value": 55.54, "low": 45.0, "high": 75.0, "written": 55.54},
        {"name": "incidence_deg", "value": 2.0, "low": -5.0, "high": 5.0, "written": 2.0},
        {"name": "full_band", "value": 0.0, "low": 0.0, "high": 1.0, "written": 0.0}]}
    code, text, _ = run_all(capsys, "describe", path)
    _, saved_text, _ = run_all(capsys, "describe", str(MINIPOC_PROJECT))
    body, params = text.split("\n\nparameters (3), ")
    # The sites are in the last column of their table: no other column moves.
    assert code == 0 and re.sub(r"minipoc/minipoc\.py:\d+", "SITE", body) + "\n" == (
        saved_text.replace("vessels/minipoc/minipoc.py", "SITE"))
    assert params.splitlines() == [
        "from the values written in the craft file:",
        "  parameter      value  range     written",
        "  mass_kg        55.54  45 to 75  55.54",
        "  incidence_deg  2      -5 to 5   2",
        "  full_band      0      0 to 1    0"]


def test_check_of_the_minipoc_craft_file_is_that_of_its_project(tmp_path, capsys, monkeypatch):
    path = _minipoc_here(tmp_path, monkeypatch)
    code, out, err = run_all(capsys, "check", path)
    assert code == 0 and err == "" and out.endswith("all gates passed\n")
    head, rest = out.split("\n", 1)
    assert head == f"{path} (craft file, the values written in the craft file)"
    code_p, out_p, err_p = run_all(capsys, "check", str(MINIPOC_PROJECT))
    assert (code_p, out_p, err_p) == (code, f"{MINIPOC_PROJECT} (project)\n{rest}", err)


def test_mesh_of_the_minipoc_craft_file_is_that_of_its_project(tmp_path, capsys, monkeypatch):
    path = _minipoc_here(tmp_path, monkeypatch)
    code, out, _ = run_all(capsys, "--json", "mesh", path, "--out", "file")
    _, saved, _ = run_all(capsys, "--json", "mesh", str(MINIPOC_PROJECT), "--out", "project")
    doc, project = json.loads(out), json.loads(saved)
    assert code == 0 and doc["made_by"] == project["made_by"]
    names = [Path(name).name for name in doc["files"]]
    assert names == [Path(name).name for name in project["files"]] and "index.json" in names
    for name in names:
        assert (tmp_path / "file" / name).read_bytes() == (tmp_path / "project" / name).read_bytes()


def test_a_path_that_is_not_a_craft_file_or_a_project_folder_is_refused(tmp_path, capsys,
                                                                        monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("foo.yaml").write_text("craft: old\n")
    words = "a craft file (.py) or a project folder"
    for command in (["describe"], ["check"], ["mesh", "--out", "out"]):
        code, out, err = run_all(capsys, command[0], "foo.yaml", *command[1:])
        assert code == 2 and out == "" and err.count("\n") == 1
        assert err.startswith("InvalidDefinition: foo.yaml is not a craft file") and words in err
    code, out, _ = run_all(capsys, "--json", "check", "foo.yaml")
    assert code == 2 and json.loads(out)["error"]["data"] == {"path": "foo.yaml"}
    for missing in ("bar.yaml", "bar.py"):
        code, out, err = run_all(capsys, "describe", missing)
        assert code == 2 and out == "" and err.startswith("MissingKeys: there is no craft file")
        assert f"at {missing};" in err and words in err
    assert not Path("out").exists()


def test_a_craft_file_with_no_solve_is_described_and_not_meshed(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("small.py").write_text(SMALL)
    code, out, err = run_all(capsys, "--json", "describe", "small.py")
    doc = json.loads(out)
    assert code == 0 and err == "" and doc["solve"] is None and doc["part_mesh"] is None
    assert doc["params"] == {"set": None, "parameters": [
        {"name": "mass_kg", "value": 55.0, "low": 45.0, "high": 75.0, "written": 55.0}]}
    code, out, _ = run_all(capsys, "describe", "small.py")
    assert code == 0 and "\nsolve: none\n" in out and "declared at: small.py:11" in out
    for command in (["check"], ["mesh", "--out", "out"]):
        code, out, err = run_all(capsys, command[0], "small.py", *command[1:])
        assert code == 2 and out == "" and err.count("\n") == 1
        assert err.startswith(f"InvalidDefinition: hs {command[0]}: the craft file has no "
                              "solve(p)") and "small.py" in err
    assert not Path("out").exists()


def test_a_craft_file_takes_the_set_in_use_of_its_params_file(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("small.py").write_text(SMALL)
    hs.write_params("small.py", hs.ParamSets({"light": {"mass_kg": 50.0},
                                              "ballast": {"mass_kg": 70.0}}, use="ballast"))
    code, out, _ = run_all(capsys, "--json", "describe", "small.py")
    doc = json.loads(out)
    assert code == 0 and doc["craft"]["body"]["mass_kg"] == 70.0
    assert doc["params"] == {"set": "ballast", "parameters": [
        {"name": "mass_kg", "value": 70.0, "low": 45.0, "high": 75.0, "written": 55.0}]}
    code, out, _ = run_all(capsys, "describe", "small.py")
    assert code == 0 and out.endswith(
        "parameters (1), from the set 'ballast' of the params file:\n"
        "  parameter  value  range     written\n"
        "  mass_kg    70     45 to 75  55\n")
    # The other commands on a craft name the set: the first line of the text, "set" in JSON.
    code, out, _ = run_all(capsys, "references", "small.py")
    assert code == 0 and out.splitlines()[0] == (
        "small.py (craft file, the set 'ballast' of the params file)")
    code, out, _ = run_all(capsys, "--json", "pose", "small.py")
    assert code == 0 and json.loads(out)["set"] == "ballast"


def test_an_error_of_a_craft_file_names_its_line(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("broken.py").write_text(SMALL.replace('"0012"', '"00x2"'))
    code, out, err = run_all(capsys, "check", "broken.py")
    assert code == 2 and out == "" and err.count("\n") == 1
    assert err.startswith("InvalidDefinition: craft file ") and "broken.py, line 3:" in err


# hs status: the kept results of a craft file or a project folder (`hs.status`). The entries are
# made by hand with the ids of now (tests/project/test_status.py makes real ones).

SMALL_SOLVED = SMALL + """

def solve(p):
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    engine="reference")
"""
"""`SMALL` with a `solve(p)` on the reference engine (no GPU)."""


def _trim_made_by(loaded):
    """The `made_by` of a trim of the craft and the solve of `loaded` (`TRIM_IDS`)."""
    from hydrosandbox.mesh.solve import ENGINES
    from hydrosandbox.sim.engines import platform_of
    ids, solve = loaded.craft.ids, loaded.solve
    return {"shape": ids.shape, "mechanism": ids.mechanism, "mass": ids.mass,
            "propulsion": ids.propulsion, "mesh": solve.mesh_id, "flow": solve.flow_id,
            "viscous": solve.viscous_id, "engine": ENGINES[solve.engine],
            "platform": platform_of(solve.engine), "code": hs.code_id()}


def test_hs_status_lists_the_kept_results_of_a_craft_file(tmp_path, capsys, monkeypatch):
    import hydrosandbox.store
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(hydrosandbox.store, "_now", lambda: "2026-12-04T10:00:00Z")
    Path("small.py").write_text(SMALL_SOLVED)
    hs.write_params("small.py", hs.ParamSets({"ballast": {"mass_kg": 70.0}}, use="ballast"))
    store = hs.Store(Path("kept"))
    written = _trim_made_by(hs.load("small.py", params={}))
    store.put("trim", "a" * 16, {}, {}, craft="small", label="straight: speed=6",
              made_by=_trim_made_by(hs.load("small.py")))
    store.put("trim", "b" * 16, {}, {}, craft="small", label="straight: speed=5",
              made_by=written)
    code, out, err = run_all(capsys, "status", "small.py", "--kept", "kept")
    assert code == 0 and err == "" and out.splitlines() == [
        "small.py (craft file, the set 'ballast' of the params file)",
        "kept results of the craft 'small' in the store kept: 2 (current 1, out of date 1)",
        "  state              kind  made (UTC)           label",
        "  current            trim  2026-12-04 10:00:00  straight: speed=6",
        "  out of date: mass  trim  2026-12-04 10:00:00  straight: speed=5"]
    code, out, _ = run_all(capsys, "--json", "status", "small.py", "--kept", "kept")
    doc = json.loads(out)
    assert code == 0 and "/home/" not in out and str(tmp_path) not in out
    assert {key: doc[key] for key in ("path", "target", "set", "craft", "store", "code")} == {
        "path": "small.py", "target": "craft file", "set": "ballast", "craft": "small",
        "store": "kept", "code": hs.code_id()}
    assert [(line["key"], line["state"], line["changed"]) for line in doc["lines"]] == [
        ("a" * 16, "current", []), ("b" * 16, "out of date", ["mass"])]
    assert doc["tables_missing"] == []
    assert sorted(path.name for path in Path("kept").iterdir()) == ["trim"]  # nothing written


def test_hs_status_with_no_kept_folder_says_that_there_is_no_store(tmp_path, capsys,
                                                                   monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("small.py").write_text(SMALL_SOLVED)
    code, out, err = run_all(capsys, "status", "small.py", "--no-kept")
    assert code == 0 and err == "" and out.splitlines() == [
        "small.py (craft file, the values written in the craft file)",
        ("there is no store: --no-kept keeps no result from one command to the next; "
        "leave it out, or give --kept FOLDER")]
    code, out, _ = run_all(capsys, "--json", "status", "small.py", "--no-kept")
    doc = json.loads(out)
    assert code == 0 and doc["store"] is None
    # The JSON form has the keys of a status with no line (review of Task 8, M8), also
    # no_device (the keys of Status.document), and a message.
    assert (doc["lines"], doc["tables_missing"], doc["code"]) == ([], [], hs.code_id())
    assert doc["no_device"] is None and set(doc) == {
        "path", "target", "set", "craft", "store", "code", "no_device", "lines",
        "tables_missing", "message"}
    assert sorted(path.name for path in tmp_path.iterdir()) == ["small.py"]
    # A --kept folder that does not exist: said, exit 0, no folder made (review of Task 8, M11).
    code, out, err = run_all(capsys, "status", "small.py", "--kept", "missing")
    assert code == 0 and err == "" and out.splitlines()[-1] == (
        "the folder missing does not exist: no result is kept there")
    code, out, _ = run_all(capsys, "--json", "status", "small.py", "--kept", "missing")
    doc = json.loads(out)
    assert (doc["store"], doc["lines"], doc["code"]) == ("missing", [], hs.code_id())
    assert sorted(path.name for path in tmp_path.iterdir()) == ["small.py"]
    # A --kept path that is a file: said so, not "does not exist" (review of Task 12, m4).
    code, out, err = run_all(capsys, "status", "small.py", "--kept", "small.py")
    assert code == 0 and err == "" and out.splitlines()[-1] == (
        "small.py is not a folder: no result is kept there")
    # A craft file with no solve(p) is refused; a project folder works the same.
    Path("bare.py").write_text(SMALL)
    code, out, err = run_all(capsys, "status", "bare.py", "--kept", "kept")
    assert code == 2 and out == "" and err.startswith(
        "InvalidDefinition: hs status: the craft file has no solve(p)")
    boat = _new(tmp_path, capsys)
    Path("kept").mkdir()
    code, out, _ = run_all(capsys, "status", str(boat), "--kept", "kept")
    assert code == 0 and out.splitlines() == [
        f"{boat} (project)",
        "kept results of the craft 'reference' in the store kept: none"]


# hs references and hs distance on a craft file or a project folder. The craft file `boat.py`
# in tmp_path has the parts of the reference boat and one reference: the text STL `plate.stl`,
# a plate in millimetres on the plane of the front foil. No command writes into the tree with
# no --kept.

BOAT = """\
import hydrosandbox as hs

PLATE = hs.Placement((0.0, 0.0, 0.0), hs.Axes("+x", "-y", "-z"), "mm")


def craft(p):
    boat = hs.reference_boat()
    things = {thing.name: thing for thing in boat.things()}
    flaps = hs.FirstOrder("flaps", [things["flap_port"], things["flap_stbd"]], 0.05)
    others = [act for act in boat.actuators if act.name not in ("flap_port", "flap_stbd")]
    plate = hs.Reference("plate.stl", PLATE, match={"front_foil": ["plate"]})
    return hs.Craft("boat", list(boat.parts), body=boat.body, actuators=[flaps, *others],
                    references=[plate], axes=hs.Axes.BODY)
"""
"""A craft file with no `solve(p)`: the parts of the reference boat, one actuator `flaps` that
drives the two flaps (its command is `flaps_cmd`), and the reference `plate`."""

BOAT_SOLVE = """

def solve(p):
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    engine="reference")
"""
"""The `solve(p)` of `boat.py`: the values of the display solve, on the reference engine."""

PLATE_STL = """solid plate
  facet normal 0 0 1
    outer loop
      vertex 0 -450 -450
      vertex -200 -450 -450
      vertex 0 450 -450
    endloop
  endfacet
  facet normal 0 0 1
    outer loop
      vertex -200 -450 -450
      vertex -200 450 -450
      vertex 0 450 -450
    endloop
  endfacet
endsolid plate
"""
"""A plate 200 by 900 mm, in the axes x forward, y to port, z up: z = -450 mm is the plane of the
front foil (body z 0.45 m)."""


def _boat(tmp_path, monkeypatch, text=BOAT + BOAT_SOLVE):
    """`boat.py` and `plate.stl` in tmp_path, the current folder. Give the relative path."""
    monkeypatch.chdir(tmp_path)
    Path("boat.py").write_text(text)
    Path("plate.stl").write_text(PLATE_STL)
    return "boat.py"


def _files(folder):
    return sorted(path.name for path in Path(folder).iterdir())


WRITTEN = "(craft file, the values written in the craft file)"
"""The end of the first line of the text of a command on a craft file with no params file."""


def test_references_prints_each_reference_and_keeps_its_triangles_in_kept(tmp_path, capsys,
                                                                           monkeypatch):
    from hydrosandbox.reference import reader
    path = _boat(tmp_path, monkeypatch)
    Path("small.py").write_text(SMALL)
    note = "the craft has no reference (hs.Craft(references=...) is empty)\n"
    assert run_all(capsys, "references", "small.py") == (0, f"small.py {WRITTEN}\n{note}", "")
    code, out, _ = run_all(capsys, "--json", "references", "small.py")
    assert code == 0 and json.loads(out)["set"] is None
    expected = [
        f"boat.py {WRITTEN}", "reference plate", "  file: plate.stl", "  unit: mm",
        "  axes: file x forward, y port, z up; file origin at body (0, 0, 0) m",
        "  measure: yes", "  deflection: none (a mesh file)", "  triangles: 2",
        "  box min (m): (-0.2000, -0.4500, 0.4500)", "  box max (m): (0.0000, 0.4500, 0.4500)",
        "  groups: 1", "    plate  2"]
    code, out, err = run_all(capsys, "references", path)
    assert (code, err, out.splitlines()) == (0, "", expected)
    assert _files(tmp_path) == ["boat.py", "plate.stl", "small.py"]  # nothing written into the tree
    code, out, _ = run_all(capsys, "references", path, "--kept", "kept")
    assert code == 0 and out.splitlines() == expected
    assert len(list(Path("kept", "reference").glob("*.npz"))) == 1

    def no_read(*args, **kwargs):
        raise AssertionError("the file was read again")

    monkeypatch.setattr(reader, "read_stl", no_read)
    code, out, _ = run_all(capsys, "--json", "references", path, "--kept", "kept")
    document = json.loads(out)
    found = document["references"]
    assert code == 0 and [(r["name"], r["triangles"], r["points"]) for r in found] == [
        ("plate", 2, 4)]
    assert found[0]["groups"] == [{"name": "plate", "first": 0, "count": 2, "faces": 0,
                                   "faces_with_no_triangles": 0, "faces_evaluated": 0}]
    assert found[0]["box_min_m"] == pytest.approx([-0.2, -0.45, 0.45])
    assert (found[0]["file"], found[0]["unit"], found[0]["measure"]) == ("plate.stl", "mm", True)
    assert document["craft"] == {"name": "boat", "id": hs.load(path).craft.id}
    assert document["set"] is None
    assert str(tmp_path) not in out


def test_references_of_a_wrong_file_is_an_error(tmp_path, capsys, monkeypatch):
    path = _boat(tmp_path, monkeypatch)
    Path("plate.stl").write_text(PLATE_STL.replace("endsolid plate\n", ""))
    code, out, err = run_all(capsys, "references", path)
    assert code == 2 and out == "" and err.count("\n") == 1
    assert err.startswith("InvalidDefinition: reference 'plate': STL file ")
    assert "plate.stl: the file is cut short" in err
    code, out, _ = run_all(capsys, "--json", "references", path)
    data = json.loads(out)["error"]["data"]
    assert code == 2 and data["reference"] == "plate" and data["line"] == 15
    assert data["file"] == str(tmp_path / "plate.stl")
    code, _, err = run_all(capsys, "references", str(tmp_path))
    assert code == 2 and err.startswith("MissingKeys: project folder ")


def _mm(value_m):
    return f"{value_m * 1000.0:.3f}"


def test_distance_prints_a_row_for_each_part(tmp_path, capsys, monkeypatch):
    from hydrosandbox.reference import reader
    path = _boat(tmp_path, monkeypatch)
    loaded = hs.load(path)
    craft = loaded.craft
    assert loaded.solve is not None
    found = hs.reference.distances(craft, hs.mesh(craft, loaded.solve), tolerance_m=1e-3)
    hashed = []
    original = reader.file_hash

    def counted(path):
        hashed.append(path)
        return original(path)

    monkeypatch.setattr(reader, "file_hash", counted)
    code, out, err = run_all(capsys, "distance", path, "--no-kept")
    assert len(hashed) == 1                                    # one hash of the reference
    assert code == 0 and err == ""
    lines = out.splitlines()
    assert lines[:2] == [f"boat.py {WRITTEN}", f"craft boat ({craft.id})"]
    assert "tolerance 1 mm (the default; --tolerance-mm)" in lines
    rows = {line.split()[0]: line.split() for line in lines
            if line.split() and line.split()[0] in found}
    assert set(rows) == set(found) == {"front_foil", "front_strut", "elevator", "rudder"}
    _, s = found["front_foil"]
    assert s.measured and s.p95_m is not None and s.max_m is not None and s.within is not None
    assert rows["front_foil"][1:6] == [str(s.points), _mm(s.mean_m), _mm(s.p95_m),
                                       _mm(s.max_m), f"{s.within * 100.0:.1f}"]
    assert "  plate: a mesh file (STL): its triangles are the surface" in lines
    assert "references (a difference under this value can come from the triangles):" in lines
    code, out, _ = run_all(capsys, "--json", "distance", path, "--tolerance-mm", "0.5")
    document = json.loads(out)
    assert code == 0 and document["tolerance_m"] == 0.5e-3
    strut = found["front_strut"][0]
    assert strut is not None and document["cap_m"] == pytest.approx(strut.cap_m)
    assert document["solve"] == {"display": False, "dt_s": 0.005, "reference_speed_ms": 6.0,
                                 "speed_range_ms": [4.0, 10.0]}
    assert document["craft"] == {"name": "boat", "id": craft.id} and document["set"] is None
    assert document["gates"] == {"passed": True, "failed": []}
    parts = {row["part"]: row for row in document["parts"]}
    assert set(parts) == set(found)
    assert parts["front_foil"]["against"] == ["plate: plate"]
    assert parts["front_foil"]["nearest"] == [{"group": "plate", "share": 1.0}]
    # Ruling W26: the cap does not apply to a part whose groups match names.
    code, out, _ = run_all(capsys, "--json", "distance", path, "--tolerance-mm", "0.5",
                           "--cap-mm", "1")
    capped = {row["part"]: row for row in json.loads(out)["parts"]}
    assert code == 0 and capped["front_foil"] == parts["front_foil"]
    assert capped["front_foil"]["no_counterpart"] == 0
    assert capped["front_strut"]["no_counterpart"] == 400  # each point is over 1 mm
    assert document["references"] == [{"name": "plate", "file": "plate.stl",
                                       "deflection_m": None}]
    assert _files(tmp_path) == ["boat.py", "plate.stl"]  # nothing written into the tree


def test_distance_of_a_part_that_is_not_measured_and_of_no_measured_reference(tmp_path, capsys,
                                                                             monkeypatch):
    text = BOAT + BOAT_SOLVE
    assert 'match={"front_foil": ["plate"]}' in text
    path = _boat(tmp_path, monkeypatch, text.replace('match={"front_foil": ["plate"]}',
                                                     'match={"front_foil": []}'))
    code, out, err = run_all(capsys, "distance", path)
    assert code == 0 and err == ""
    (row,) = [line for line in out.splitlines() if line.startswith("front_foil ")]
    assert row.split()[1:] == ["not", "measured:", "an", "empty", "match", "list", "in",
                               "references.plate"]
    code, out, _ = run_all(capsys, "--json", "distance", path)
    (part,) = [row for row in json.loads(out)["parts"] if row["part"] == "front_foil"]
    assert part["measured"] is False and part["p95_m"] is None
    assert part["notes"] == ["an empty match list in references.plate"]
    _boat(tmp_path, monkeypatch, text.replace('match={"front_foil": ["plate"]}',
                                              "measure=False"))
    note = "the craft has no reference with measure=True: nothing is measured\n"
    assert run_all(capsys, "distance", path) == (0, f"boat.py {WRITTEN}\n{note}", "")
    code, out, _ = run_all(capsys, "--json", "distance", path)
    assert code == 0 and json.loads(out) == {
        "craft": {"name": "boat", "id": hs.load(path).craft.id}, "set": None, "parts": [],
        "note": note.strip()}
    code, _, err = run_all(capsys, "distance", str(tmp_path))
    assert code == 2 and err.startswith("MissingKeys: project folder ")
    code, _, err = run_all(capsys, "distance", path, "--tolerance-mm", "0")
    assert code == 2 and err.startswith("InvalidDefinition: --tolerance-mm 0: ")
    code, _, err = run_all(capsys, "distance", path, "--cap-mm", "-1")
    assert code == 2 and err.startswith("InvalidDefinition: --cap-mm -1: ")
    # match names the groups of each part: no cap applies, and the text says so.
    each = ", ".join(f'"{name}": ["plate"]'
                     for name in ("front_foil", "front_strut", "elevator", "rudder"))
    _boat(tmp_path, monkeypatch, text.replace('match={"front_foil": ["plate"]}',
                                              f"match={{{each}}}"))
    code, out, _ = run_all(capsys, "distance", path)
    assert code == 0 and ("no cap: match names the groups of each part measured, so each point "
                          "is in the numbers") in out
    code, out, _ = run_all(capsys, "--json", "distance", path)
    assert code == 0 and json.loads(out)["cap_m"] is None


def test_distance_of_a_part_that_match_does_not_limit_names_its_nearest_groups(tmp_path, capsys,
                                                                              monkeypatch):
    # Ruling W25: the strut is not a key of match, so it is measured against all groups of the
    # plate; its row names the group that holds its nearest triangles, and the cap applies to
    # it: only its foot is near the plate.
    path = _boat(tmp_path, monkeypatch)
    code, out, err = run_all(capsys, "distance", path)
    assert code == 0 and err == ""
    (row,) = [line for line in out.splitlines() if line.startswith("front_strut ")]
    assert row.endswith("  plate: plate 100 %")
    assert row.split()[1] == "40" and row.split()[6] == "360"  # the foot only: 360 over the cap
    assert ("no counterpart (a part that match does not limit): farther than 46.5 mm (5 % of the "
            "longest side of the box of the lofts; --cap-mm); not in the numbers") in out


def test_distance_of_a_craft_that_fails_a_gate(tmp_path, capsys, monkeypatch):
    text = BOAT + BOAT_SOLVE
    assert "dt_s=0.005" in text
    path = _boat(tmp_path, monkeypatch, text.replace("dt_s=0.005", "dt_s=0.02"))
    code, out, err = run_all(capsys, "distance", path)
    assert code == 0 and err == ""
    assert any(line.startswith("gate failed: ") for line in out.splitlines())
    assert any(line.startswith("front_foil ") and "plate" in line for line in out.splitlines())
    code, out, _ = run_all(capsys, "--json", "distance", path)
    document = json.loads(out)
    assert code == 0 and document["gates"]["passed"] is False and document["gates"]["failed"]


def test_the_help_of_distance_says_it_is_a_measure(capsys):
    assert main(["distance", "--help"]) == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "exit code is 0" in out and "a measure, not a gate" in out


def test_distance_of_a_craft_file_with_no_solve_uses_the_display_solve(tmp_path, capsys,
                                                                       monkeypatch):
    path = _boat(tmp_path, monkeypatch)
    _, solved, _ = run_all(capsys, "--json", "distance", path)
    _boat(tmp_path, monkeypatch, BOAT)
    code, out, err = run_all(capsys, "distance", path)
    assert code == 0 and err == "" and out.splitlines()[2] == (
        "solve: display solve: the craft file has no solve(p) (step 5 ms, reference speed 6 m/s, "
        "range 4 to 10 m/s)")
    code, out, _ = run_all(capsys, "--json", "distance", path)
    document = json.loads(out)
    assert code == 0 and document["solve"] == {
        "display": True, "dt_s": 0.005, "reference_speed_ms": 6.0, "speed_range_ms": [4.0, 10.0]}
    assert document["parts"] == json.loads(solved)["parts"]  # the same mesh settings


def test_references_and_distance_of_a_project_folder(tmp_path, capsys, monkeypatch):
    path = _boat(tmp_path, monkeypatch)
    loaded = hs.load(path)
    assert loaded.solve is not None
    hs.Project(loaded.craft, loaded.solve).save(tmp_path / "boat")  # beside plate.stl
    for command in ("references", "distance"):
        _, from_file, _ = run_all(capsys, "--json", command, path)
        code, from_folder, err = run_all(capsys, "--json", command, "boat")
        assert code == 0 and err == ""
        assert json.loads(from_folder) == json.loads(from_file), command


def test_a_reference_beside_a_craft_file_in_another_folder_is_found_as_written(
        tmp_path, capsys, monkeypatch):
    # The path of a reference is relative to the craft file, also when the current folder is
    # not its folder; the command prints it as the craft writes it.
    monkeypatch.chdir(tmp_path)
    folder = Path("boat")
    (folder / "assets").mkdir(parents=True)
    (folder / "boat.py").write_text((BOAT + BOAT_SOLVE).replace('"plate.stl"',
                                                                '"assets/plate.stl"'))
    (folder / "assets" / "plate.stl").write_text(PLATE_STL)
    code, out, err = run_all(capsys, "references", "boat/boat.py")
    assert (code, err) == (0, "") and "  file: assets/plate.stl" in out.splitlines()
    assert str(tmp_path) not in out and "/home/" not in out  # no path of this machine (m-3)
    code, out, _ = run_all(capsys, "distance", "boat/boat.py")
    assert code == 0 and str(tmp_path) not in out and "/home/" not in out
    code, out, _ = run_all(capsys, "--json", "distance", "boat/boat.py")
    assert code == 0 and json.loads(out)["references"] == [
        {"name": "plate", "file": "assets/plate.stl", "deflection_m": None}]
    assert str(tmp_path) not in out and "/home/" not in out


def test_a_second_distance_with_kept_reads_the_kept_triangles_and_distances(tmp_path, capsys,
                                                                           monkeypatch):
    import sys

    from hydrosandbox.reference import reader
    distances = sys.modules["hydrosandbox.reference.distances"]  # the name of hs is a function
    path = _boat(tmp_path, monkeypatch)
    code, first, _ = run_all(capsys, "--json", "distance", path, "--kept", "kept")
    assert code == 0 and _files("kept") == ["reference", "reference_distance"]

    def no_work(*args, **kwargs):
        raise AssertionError("the second run read or measured again")

    monkeypatch.setattr(reader, "read_stl", no_work)
    monkeypatch.setattr(distances, "point_distance", no_work)
    code, second, err = run_all(capsys, "--json", "distance", path, "--kept", "kept")
    assert (code, err) == (0, "") and json.loads(second) == json.loads(first)


# hs pose: the motion of the joints and the flaps as text (design 7.5), on `boat.py`. Its
# actuator `flaps` drives the two flaps of the front foil: its command is `flaps_cmd`, and
# `flap_port_cmd` does not exist.

def _pose(capsys, path, *sets):
    args = ["--json", "pose", path]
    for item in sets:
        args += ["--set", item]
    code, out, err = run_all(capsys, *args)
    return code, json.loads(out), err


def _axis(doc, frame, name):
    return doc["frames"][frame]["axes"][name]


def _signals(craft):
    return {thing.name: thing.angle for thing in craft.things()
            if isinstance(thing, hs.Joint | hs.Flap)}


def test_pose_moves_one_joint_and_the_things_of_its_frames(tmp_path, capsys, monkeypatch):
    import math

    from hydrosandbox.definition.craft import frame_tree_of
    from hydrosandbox.handles import Frame
    path = _boat(tmp_path, monkeypatch)
    code, doc, err = _pose(capsys, path, "yaw=5deg")
    assert code == 0 and err == ""
    assert doc["angles"] == {"flap_port.angle": 0.0, "flap_stbd.angle": 0.0, "rake.angle": 0.0,
                             "yaw.angle": round(math.radians(5.0), 6)}
    assert doc["outside"] == [] and doc["gates"] == {"passed": True, "failed": []}
    craft = hs.load(path).craft
    assert doc["solve"]["display"] is False and doc["craft"]["id"] == craft.id
    assert doc["set"] is None
    signals = _signals(craft)
    angles = {signals["rake"]: 0.0, signals["yaw"]: math.radians(5.0)}
    tree = frame_tree_of(craft)
    placed = tree.pose(Frame("yaw"), angles)
    assert doc["frames"]["yaw"]["position_m"] == pytest.approx(placed.position_m, abs=1e-12)
    for k, name in enumerate("xyz"):
        assert _axis(doc, "yaw", name) == pytest.approx(placed.rotation[:, k], abs=5e-5)
    assert _axis(doc, "rake", "x") == [1.0, 0.0, 0.0]
    te = tree.motion(Frame("yaw"), angles).apply(hs.export.points(craft)["rudder.last.te"])
    assert doc["points"]["rudder.last.te"] == pytest.approx(te, abs=5e-5)
    assert doc["points"]["rudder.last.te"][1] < -0.006                             # it moved
    assert sorted(doc["points"]) == sorted(
        f"{p}.{w}.{e}" for p in ("front_foil", "front_strut", "elevator", "rudder")
        for w in ("first", "last") for e in ("le", "te"))
    code, out, err = run_all(capsys, "pose", path, "--set", "yaw=0.08726646rad")
    lines = out.splitlines()
    assert code == 0 and err == ""
    assert lines[:4] == [f"boat.py {WRITTEN}", f"craft boat ({craft.id})",
                         "solve: the solve(p) of the craft file", "gates: all passed"]
    assert "  yaw.angle         0.087266 rad    5.000 deg" in lines
    row = next(line for line in lines if line.startswith("  yaw "))
    x = _axis(doc, "yaw", "x")
    assert row.split()[1:4] == ["(-0.8300,", "0.0000,", "0.0000)"]
    assert f"({x[0]:.4f}, {x[1]:.4f}, {x[2]:.4f})" in row
    assert _files(tmp_path) == ["boat.py", "plate.stl"]  # nothing written into the tree


def test_pose_with_no_set_is_the_pose_at_zero(tmp_path, capsys, monkeypatch):
    path = _boat(tmp_path, monkeypatch)
    code, doc, _ = _pose(capsys, path)
    assert code == 0 and set(doc["angles"].values()) == {0.0}
    assert all(doc["frames"][f]["axes"] == {"x": [1.0, 0.0, 0.0], "y": [0.0, 1.0, 0.0],
                                            "z": [0.0, 0.0, 1.0]} for f in doc["frames"])
    assert doc["points"]["rudder.first.le"] == [-0.85, 0.0, 0.0]
    assert doc["flaps"] == {}


def test_pose_of_a_command_sets_each_thing_that_it_drives_and_a_later_set_wins(tmp_path, capsys,
                                                                             monkeypatch):
    import math
    path = _boat(tmp_path, monkeypatch)
    code, doc, err = _pose(capsys, path, "flaps_cmd=3deg")
    assert code == 0 and err == ""
    rad = round(math.radians(3.0), 6)
    assert doc["angles"]["flap_port.angle"] == doc["angles"]["flap_stbd.angle"] == rad
    assert {k for k, v in doc["angles"].items() if v != 0.0} == {"flap_port.angle",
                                                                 "flap_stbd.angle"}
    code, doc, _ = _pose(capsys, path, "flaps_cmd=3deg", "flap_port=-1deg")  # a later --set wins
    assert doc["angles"]["flap_port.angle"] == round(math.radians(-1.0), 6)
    assert doc["angles"]["flap_stbd.angle"] == rad
    code, doc, _ = _pose(capsys, path, "flap_port=-1deg", "flaps_cmd=3deg")
    assert doc["angles"]["flap_port.angle"] == doc["angles"]["flap_stbd.angle"] == rad
    code, doc, _ = _pose(capsys, path, "rake_cmd=2deg", "rake=1deg", "rake.angle=-1deg")
    assert doc["angles"]["rake.angle"] == round(math.radians(-1.0), 6)


def test_pose_of_a_craft_file_with_no_solve_uses_the_display_solve(tmp_path, capsys,
                                                                   monkeypatch):
    path = _boat(tmp_path, monkeypatch, BOAT)
    code, doc, _ = _pose(capsys, path, "rake=20deg")
    assert code == 0
    assert doc["solve"] == {"display": True, "dt_s": 0.005, "reference_speed_ms": 6.0,
                            "speed_range_ms": [4.0, 10.0]}
    assert doc["outside"] == ["rake.angle"]   # travel -15 to 15 deg
    code, out, _ = run_all(capsys, "pose", path, "--set", "rake=20deg")
    assert code == 0
    assert out.splitlines()[2] == (
        "solve: display solve: the craft file has no solve(p) (step 5 ms, reference speed 6 m/s, "
        "range 4 to 10 m/s)")
    assert "outside the travel (shown all the same): rake.angle" in out.splitlines()


def test_pose_of_a_craft_that_fails_a_gate_shows_it_and_names_the_gate(tmp_path, capsys,
                                                                     monkeypatch):
    path = _boat(tmp_path, monkeypatch, (BOAT + BOAT_SOLVE).replace("dt_s=0.005", "dt_s=0.02"))
    loaded = hs.load(path)
    assert loaded.solve is not None
    failed = [f"{r.name} on {r.part}"
              for r in hs.mesh_unchecked(loaded.craft, loaded.solve).report.failed()]
    assert failed
    code, doc, _ = _pose(capsys, path, "yaw=5deg")
    assert code == 0 and doc["gates"] == {"passed": False, "failed": failed}
    assert doc["frames"]["yaw"]["axes"]["x"][1] > 0.08
    code, out, _ = run_all(capsys, "pose", path)
    assert code == 0 and all(f"gate failed: {item}" in out.splitlines() for item in failed)


def test_pose_errors(tmp_path, capsys, monkeypatch):
    path = _boat(tmp_path, monkeypatch)
    code, out, err = run_all(capsys, "pose", path, "--set", "rake=5")
    assert code == 2 and out == "" and err == (
        "InvalidDefinition: --set rake=5: the number has no unit; give rake=5deg or rake=5rad\n")
    code, _, err = run_all(capsys, "pose", path, "--set", "rake=1e400deg")
    assert code == 2 and err == (
        "InvalidDefinition: --set rake=1e400deg: the number is not finite; give "
        "NAME=<number>deg or NAME=<number>rad with a finite number, as rake=2deg\n")
    for bad in ("rake", "rake=fivedeg", "=5deg", "rake=5grad"):
        code, _, err = run_all(capsys, "pose", path, "--set", bad)
        assert code == 2 and err.startswith(f"InvalidDefinition: --set {bad}: give "
                                            "NAME=<number>deg or NAME=<number>rad"), bad
    code, doc, _ = _pose(capsys, path, "rak=5deg")
    assert code == 2 and doc["error"]["kind"] == "UnknownKeys"
    assert "did you mean rake?" in doc["error"]["message"]
    assert doc["error"]["data"]["known"] == ["flaps_cmd", "rake_cmd", "yaw_cmd", "flap_port",
                                             "flap_stbd", "rake", "yaw"]
    for name in ("rudder", "flap_port_cmd"):  # a part, not a thing; no actuator of one flap
        code, _, err = run_all(capsys, "pose", path, "--set", f"{name}=5deg")
        assert code == 2 and err.startswith(f"UnknownKeys: --set {name}=5deg: {name} is not a "
                                            "command, a joint, a flap or a moving panel of the "
                                            "craft 'boat'")
    code, _, err = run_all(capsys, "pose", path, "--set", "prop_cmd=5deg")
    assert code == 2 and err == (
        "InvalidDefinition: --set prop_cmd=5deg: prop_cmd is the command of a propeller (a speed "
        "in rev/s); a pose moves the joints, the flaps and the moving panels only\n")
    code, _, err = run_all(capsys, "pose", path, "--set", "prop=5deg")
    assert code == 2 and err == (
        "InvalidDefinition: --set prop=5deg: prop is a propeller; a pose moves the joints, the "
        "flaps and the moving panels only\n")
    code, _, err = run_all(capsys, "pose", str(tmp_path))
    assert code == 2 and err.startswith("MissingKeys: project folder ")


def test_pose_prints_the_points_of_hs_export_points(tmp_path, capsys, monkeypatch):
    path = _boat(tmp_path, monkeypatch)
    code, doc, _ = _pose(capsys, path)
    assert code == 0
    named = hs.export.points(hs.load(path).craft)
    for key, value in doc["points"].items():
        assert value == pytest.approx(named[key], abs=5e-5), key
    assert doc["points"]["front_foil.first.le"] == [-0.05, -0.4, 0.45]  # section 0: the port tip
    code, out, _ = run_all(capsys, "pose", path)
    row = next(line for line in out.splitlines() if line.startswith("  front_foil.first.le "))
    assert row.endswith("(-0.0500, -0.4000, 0.4500)")
    assert "frames after the motion (body axes; position in m, the axes are unit vectors):" in out
    header = next(line for line in out.splitlines() if line.startswith("  frame "))
    assert header.startswith("  frame  position (m)                x axis")  # the names align


def test_pose_of_a_flap_moves_its_trailing_edge_down(tmp_path, capsys, monkeypatch):
    import math

    import numpy as np
    path = _boat(tmp_path, monkeypatch)
    code, doc, _ = _pose(capsys, path, "flaps_cmd=10deg")
    assert code == 0
    assert sorted(doc["flaps"]) == ["front_foil.flaps[0]", "front_foil.flaps[1]"]
    port, stbd = (doc["flaps"][f"front_foil.flaps[{k}]"] for k in (0, 1))
    assert (port["signal"], stbd["signal"]) == ("flap_port.angle", "flap_stbd.angle")
    moved = stbd["trailing_edge_moved_m"]
    assert moved[2] > 0.0025 and port["trailing_edge_moved_m"] == moved          # down (+z)
    # The move of the mean of the trailing-edge nodes of the flap, turned about the hinge line
    # by hand.
    loaded = hs.load(path)
    assert loaded.solve is not None
    picture = hs.export.scene(loaded.craft, hs.mesh_unchecked(loaded.craft, loaded.solve))
    flap = next(p for p in picture.parts if p.name == "front_foil").flaps[1]
    axis = (flap.hinge_b - flap.hinge_a) / np.linalg.norm(flap.hinge_b - flap.hinge_a)
    k = np.array([[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]])
    turn = (np.eye(3) + math.sin(math.radians(10)) * k
            + (1.0 - math.cos(math.radians(10))) * (k @ k))
    expected = ((flap.trailing_edge - flap.hinge_a) @ turn.T + flap.hinge_a
                - flap.trailing_edge).mean(axis=0)
    assert moved == pytest.approx(expected, abs=5e-5)                     # 4 decimals of a metre
    code, doc, _ = _pose(capsys, path, "flap_port.angle=-10deg")          # the angle signal
    assert list(doc["flaps"]) == ["front_foil.flaps[0]"]
    assert doc["flaps"]["front_foil.flaps[0]"]["trailing_edge_moved_m"][2] < -0.0025
    code, out, _ = run_all(capsys, "pose", path, "--set", "flap_stbd=10deg")
    line = next(line for line in out.splitlines() if line.startswith("flap "))
    assert line.startswith("flap front_foil.flaps[1] (flap_stbd.angle 10.000 deg): the mean of "
                           "its trailing-edge nodes moved (")
    assert len([line for line in out.splitlines() if line.startswith("flap ")]) == 1


PANEL_WING = """\
import hydrosandbox as hs

AF = hs.Airfoil.naca4("0012")


def craft(p):
    panel_p = hs.MovingPanel("panel_p", 0.25, sections=(0, 1), limits_deg=(-20.0, 20.0))
    panel_s = hs.MovingPanel("panel_s", 0.25, sections=(2, 3), limits_deg=(-20.0, 20.0))
    wing = hs.Foil("wing", sections=tuple(hs.Section((0.05, y, 0.0), 0.2, AF)
                                          for y in (-1.0, -0.4, 0.4, 1.0)),
                   panels=(panel_p, panel_s))
    body = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.6, 0.7))
    return hs.Craft("panel_wing", [wing], body=body, axes=hs.Axes.BODY,
                    actuators=[hs.FirstOrder("servo_p", panel_p, 0.02),
                               hs.FirstOrder("servo_s", panel_s, 0.02)])


def solve(p):
    part = hs.PartMesh(chordwise=4, max_ring_aspect=2.0 * (1.0 + 1e-9), tip_inset=0.0,
                       least_strips=1)
    return hs.Solve(dt_s=0.2 / 24.0, reference_speed_ms=6.0,
                    speed_range_ms=(6.0 * (1.0 - 1e-6), 6.0 * (1.0 + 1e-6)),
                    parts={"wing": part}, engine="reference")
"""
"""The panel wing of `tests/panel_wing.py` (`panel_craft()`, `panel_solve()`) as a craft file."""


def test_pose_of_a_moving_panel_moves_its_trailing_edge(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("wing.py").write_text(PANEL_WING)
    code, doc, err = _pose(capsys, "wing.py", "panel_p=5deg", "panel_s_cmd=-5deg")
    assert (code, err) == (0, "")
    assert doc["angles"] == {"panel_p.angle": 0.087266, "panel_s.angle": -0.087266}
    assert list(doc["flaps"]) == ["wing.flaps[0]", "wing.flaps[1]"]
    port, stbd = (doc["flaps"][f"wing.flaps[{k}]"] for k in (0, 1))
    assert (port["signal"], stbd["signal"]) == ("panel_p.angle", "panel_s.angle")
    # Down (+z) for a positive angle; the panel turns about its quarter chord, so the trailing
    # edge moves 0.75 * 0.2 m * sin(5 deg) = 0.0131 m.
    assert port["trailing_edge_moved_m"][2] == pytest.approx(0.0131, abs=1e-4)
    assert stbd["trailing_edge_moved_m"][2] == pytest.approx(-0.0131, abs=1e-4)


def test_pose_help_says_that_a_failed_gate_gives_0(capsys):
    assert main(["pose", "--help"]) == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "exit code is 0" in out and "hs check` is the gate" in out
    assert "flap_stbd.angle" in out and "<number>deg or <number>rad" in out


PAIR = """\
import hydrosandbox as hs
from hydrosandbox.definition.reflection import reflected_axis

AF = hs.Airfoil.naca4("0012")


def craft(p):
    yaw = hs.Joint("rudder_stbd_yaw", (-0.8, 0.3, 0.0), (0.0, 0.0, 1.0), limits_deg=(-20, 20))
    rudder = hs.Strut("rudder_stbd", (hs.Section((-0.8, 0.3, 0.05), 0.08, AF),
                                      hs.Section((-0.8, 0.3, 0.35), 0.06, AF)), on=yaw)
    image = hs.reflected(rudder, name="rudder_port")
    # The README recipe: two rudders that steer one way on one command.
    yaw_port = hs.Joint("rudder_port_yaw", image.on.at_m, reflected_axis(yaw.axis, True),
                        limits_deg=(-20, 20))
    rudder_port = hs.Strut("rudder_port", image.sections, on=yaw_port)
    rake = hs.Joint("elevator_stbd_rake", (-0.4, 0.25, 0.0), (0.0, 1.0, 0.0),
                    limits_deg=(-10, 10))
    flap = hs.Flap("elevator_stbd_flap", 0.75, limits_deg=(-15, 15), eta=(0.2, 0.8))
    elevator = hs.Foil("elevator_stbd", (hs.Section((-0.4, 0.05, 0.45), 0.10, AF),
                                         hs.Section((-0.38, 0.45, 0.40), 0.08, AF)),
                       flaps=(flap,), on=rake)
    elevator_port = hs.reflected(elevator, name="elevator_port")
    actuators = [hs.FirstOrder("yaw", [yaw, yaw_port], 0.05),
                 hs.FirstOrder("rake", [rake, elevator_port.on], 0.05),
                 hs.FirstOrder("flaps", [flap, elevator_port.flaps[0]], 0.05)]
    body = hs.reference_boat().body
    return hs.Craft("pair", [rudder, rudder_port, elevator, elevator_port], body=body,
                    actuators=actuators, axes=hs.Axes.BODY)
"""
"""A craft file with no `solve(p)`: a starboard rudder on its yaw joint and its reflection with
the yaw joint of the README recipe (`reflected_axis(axis, True)`), one actuator `yaw` for both;
a starboard elevator with a flap on a rake joint and its reflection (`hs.reflected`), one
actuator `rake` for both rake joints and one `flaps` for both flaps."""


def test_pose_of_a_mirrored_pair_moves_both_sides_one_way(tmp_path, capsys, monkeypatch):
    # The checks of the mirrored pairs of the command of before: a pair of rudders on one
    # command turns both bows to starboard; one joint by its name moves only its frame; a rake
    # pair pitches one way; first.le of a reflected copy names its first section (the mirror of
    # the last section of the part); a flap pair moves its trailing edges as mirror images.
    monkeypatch.chdir(tmp_path)
    Path("pair.py").write_text(PAIR)
    code, doc, err = _pose(capsys, "pair.py", "yaw_cmd=5deg")
    assert code == 0 and err == ""
    stbd, port = _axis(doc, "rudder_stbd_yaw", "x"), _axis(doc, "rudder_port_yaw", "x")
    assert stbd == port and stbd[1] > 0.08                        # both bows to starboard
    code, doc, _ = _pose(capsys, "pair.py", "rudder_stbd_yaw=5deg")
    assert _axis(doc, "rudder_stbd_yaw", "x") == stbd             # as much as the command
    assert _axis(doc, "rudder_port_yaw", "x") == [1.0, 0.0, 0.0]  # only its frame moves
    code, doc, _ = _pose(capsys, "pair.py", "rake_cmd=5deg")
    rake = _axis(doc, "elevator_stbd_rake", "x")
    assert rake == _axis(doc, "elevator_port_rake", "x") != [1.0, 0.0, 0.0]  # one pitch
    code, doc, _ = _pose(capsys, "pair.py")
    named = hs.export.points(hs.load("pair.py").craft)
    assert doc["points"]["rudder_port.first.le"] == [-0.8, -0.3, 0.35]
    assert doc["points"]["rudder_port.first.le"] == pytest.approx(named["rudder_port.first.le"])
    assert doc["points"]["rudder_stbd.last.le"] == [-0.8, 0.3, 0.35]
    code, doc, _ = _pose(capsys, "pair.py", "flaps_cmd=10deg")
    stbd = doc["flaps"]["elevator_stbd.flaps[0]"]["trailing_edge_moved_m"]
    port = doc["flaps"]["elevator_port.flaps[0]"]["trailing_edge_moved_m"]
    assert port[1] == -stbd[1] and stbd[1] != 0.0                 # a mirror image
    assert port[0] == stbd[0] and port[2] == stbd[2] > 0.0025     # both down, more than 2.5 mm


# hs export rhino: the built craft as a Rhino file (design 7.9). --out is required (Y8).

PLATE_AXES = "file x forward, y port, z up; file origin at body (0, 0, 0) m"
BODY_AXES = "body axes: x forward, y starboard, z down"


def _rhino_file(path):
    from hydrosandbox import rhino
    opened = rhino.open_file(path, "test")
    return opened, list(opened.objects())


def _point(objects, name):
    found = next(item for item in objects if item.name == name).points()
    assert found is not None, name
    return found[0]


def test_export_rhino_writes_the_built_craft_in_the_placement_of_the_first_reference(
        tmp_path, capsys, monkeypatch):
    import numpy as np
    path = _boat(tmp_path, monkeypatch)
    craft = hs.load(path).craft
    code, out, err = run_all(capsys, "export", "rhino", path, "--out", "boat.3dm")
    assert code == 0 and err == ""
    opened, objects = _rhino_file(tmp_path / "boat.3dm")
    assert out.splitlines() == [
        f"boat.py {WRITTEN}",
        f"craft boat ({craft.id})",
        "file boat.3dm",
        f"axes: {PLATE_AXES} (reference plate)",
        "unit: mm (reference plate)",
        f"layers {len(opened.layers)}, objects {len(objects)}",
    ]
    assert opened.unit == "mm" and len(opened.layers) == 1 + 4 + 1 + 1  # built, parts, prop, frames
    assert opened.texts["craft_file"] == "boat.py" and opened.texts["shape_id"] == craft.ids.shape
    # body (-0.05, -0.4, 0.45) m in the axes of the plate (x, -y, -z), in mm
    np.testing.assert_allclose(_point(objects, "front_foil.first.le"), [-50.0, 400.0, -450.0],
                               atol=1e-9)
    code, out, _ = run_all(capsys, "--json", "export", "rhino", path, "--out", "boat.3dm")
    document = json.loads(out)
    assert code == 0 and document["file"] == "boat.3dm"
    assert document["unit"] == "mm" and document["axes"] == PLATE_AXES
    assert (document["layers"], document["objects"]) == (len(opened.layers), len(objects))
    assert document["gates"] == {"passed": True, "failed": []}
    assert document["craft"] == {"name": "boat", "id": craft.id} and document["set"] is None
    assert document["solve"]["display"] is False
    assert _files(tmp_path) == ["boat.3dm", "boat.py", "plate.stl"]


def test_export_rhino_out_reference_and_unit(tmp_path, capsys, monkeypatch):
    import numpy as np
    path = _boat(tmp_path, monkeypatch)
    out_file = Path("new", "boat_in_m.3dm")
    code, out, err = run_all(capsys, "export", "rhino", path, "--out", str(out_file),
                             "--reference", "plate", "--unit", "m")
    assert code == 0 and err == ""
    assert f"file {out_file}" in out.splitlines()
    assert f"axes: {PLATE_AXES} (--reference plate)" in out.splitlines()
    assert "unit: m (--unit)" in out.splitlines()
    opened, objects = _rhino_file(out_file)
    assert opened.unit == "m"
    np.testing.assert_allclose(_point(objects, "front_foil.first.le"), [-0.05, 0.4, -0.45],
                               atol=1e-12)
    code, out, err = run_all(capsys, "export", "rhino", path, "--out", "a.3dm",
                             "--reference", "plat")
    assert code == 2 and out == "" and not Path("a.3dm").exists()
    assert err.startswith("UnknownKeys: --reference plat: the craft 'boat' has no reference plat "
                          "(its references: plate)") and "did you mean plate?" in err
    code, out, _ = run_all(capsys, "--json", "export", "rhino", path, "--out", "a.3dm",
                           "--reference", "plat")
    data = json.loads(out)["error"]["data"]
    assert code == 2 and (data["field"], data["nearest"], data["known"]) == (
        "--reference", "plate", ["plate"])
    code, out, err = run_all(capsys, "export", "rhino", path, "--out", "a.txt")
    assert code == 2 and out == "" and not Path("a.txt").exists()
    assert err.startswith("InvalidDefinition: --out a.txt: a Rhino file ends with .3dm")
    code, _, err = run_all(capsys, "export", "rhino", path, "--out", "a.3dm", "--unit", "cm")
    assert code == 2 and "invalid choice: 'cm'" in err
    code, _, err = run_all(capsys, "export", "rhino", path)  # no file is written by default
    assert code == 2 and "--out" in err and "required" in err
    code, _, err = run_all(capsys, "export", "rhino", path, "--out", "a.3dm", "--body",
                           "--reference", "plate")
    assert code == 2 and "not allowed with argument" in err
    code, _, err = run_all(capsys, "export", "rhino", str(tmp_path), "--out", "a.3dm")
    assert code == 2 and err.startswith("MissingKeys: project folder ")
    code, _, err = run_all(capsys, "export")
    assert code == 2 and "tool" in err
    assert _files(tmp_path) == ["boat.py", "new", "plate.stl"]


def test_export_rhino_does_not_replace_a_file_that_the_craft_reads(tmp_path, capsys,
                                                                    monkeypatch):
    # A Rhino reference beside the craft file: --out on it (by another spelling of the path) is
    # refused before any write, and the error names the reference that reads the file.
    import hashlib
    path = _boat(tmp_path, monkeypatch)
    code, _, _ = run_all(capsys, "export", "rhino", path, "--out", "model.3dm", "--body")
    assert code == 0
    text = (BOAT + BOAT_SOLVE).replace(
        "references=[plate]", 'references=[plate, hs.Reference("model.3dm", measure=False)]')
    _boat(tmp_path, monkeypatch, text)
    before = hashlib.sha256(Path("model.3dm").read_bytes()).hexdigest()
    other = Path("new", "..", "model.3dm")
    code, out, err = run_all(capsys, "export", "rhino", path, "--out", str(other))
    assert code == 2 and out == ""
    assert err == (f"InvalidDefinition: --out {other}: the craft reads this file (reference "
                   "'model'); give another file\n")
    assert hashlib.sha256(Path("model.3dm").read_bytes()).hexdigest() == before
    code, out, _ = run_all(capsys, "--json", "export", "rhino", path, "--out", "model.3dm")
    data = json.loads(out)["error"]["data"]
    assert code == 2 and (data["field"], data["read_by"]) == ("--out", "reference 'model'")
    assert hashlib.sha256(Path("model.3dm").read_bytes()).hexdigest() == before


def test_export_rhino_of_a_craft_with_no_reference_is_in_body_axes_and_metres(tmp_path, capsys,
                                                                             monkeypatch):
    import numpy as np
    text = BOAT.replace("references=[plate], ", "")
    assert text != BOAT
    path = _boat(tmp_path, monkeypatch, text)
    code, out, err = run_all(capsys, "export", "rhino", path, "--out", "boat.3dm")
    assert code == 0 and err == ""
    lines = out.splitlines()
    assert lines[2] == ("solve: display solve: the craft file has no solve(p) (step 5 ms, "
                        "reference speed 6 m/s, range 4 to 10 m/s)")
    assert lines[-4:-1] == [
        f"axes: {BODY_AXES} (the craft has no reference)",
        "unit: m (the craft has no reference)",
        ("note: to lay the file on a CAD model, give the craft a reference with its placement "
         "(hs.Craft(references=[hs.Reference(path, hs.Placement(...))])), then the file takes "
         "its axes and its unit")]
    opened, objects = _rhino_file("boat.3dm")
    assert opened.unit == "m" and opened.texts["axes"] == BODY_AXES
    named = hs.export.points(hs.load(path).craft)
    np.testing.assert_array_equal(_point(objects, "rudder.first.le"), named["rudder.first.le"])
    code, out, _ = run_all(capsys, "export", "rhino", path, "--out", "boat.3dm", "--unit", "mm")
    assert code == 0 and "unit: mm (--unit)" in out.splitlines()
    opened, objects = _rhino_file("boat.3dm")
    assert opened.unit == "mm"
    np.testing.assert_allclose(_point(objects, "rudder.first.le"),
                               named["rudder.first.le"] * 1000.0, rtol=1e-15)


def test_export_rhino_of_a_craft_that_fails_a_gate_names_the_gate(tmp_path, capsys,
                                                                   monkeypatch):
    path = _boat(tmp_path, monkeypatch, (BOAT + BOAT_SOLVE).replace("dt_s=0.005", "dt_s=0.02"))
    loaded = hs.load(path)
    assert loaded.solve is not None
    failed = [f"{r.name} on {r.part}"
              for r in hs.mesh_unchecked(loaded.craft, loaded.solve).report.failed()]
    assert failed
    code, out, err = run_all(capsys, "export", "rhino", path, "--out", "boat.3dm")
    assert code == 0 and err == ""
    assert out.splitlines()[2:2 + len(failed)] == [f"gate failed: {item}" for item in failed]
    assert Path("boat.3dm").is_file()


HULL_STL = PLATE_STL.replace("solid plate", "solid hull")
"""A second STL reference, in metres, with its own placement."""


def test_export_rhino_reference_takes_the_placement_and_the_unit_of_that_reference(
        tmp_path, capsys, monkeypatch):
    text = (BOAT + BOAT_SOLVE).replace(
        "references=[plate]",
        "references=[plate, hs.Reference(\"hull.stl\", hs.Placement((0.85, 0.0, -0.135), "
        "hs.Axes(\"+x\", \"-y\", \"-z\"), \"m\"), measure=False)]")
    path = _boat(tmp_path, monkeypatch, text)
    Path("hull.stl").write_text(HULL_STL)
    cases = [
        ((), "mm", f"axes: {PLATE_AXES} (reference plate)", "unit: mm (reference plate)"),
        (("--reference", "hull"), "m",
         ("axes: file x forward, y port, z up; file origin at body (0.85, 0, -0.135) m "
          "(--reference hull)"), "unit: m (--reference hull)"),
        (("--body",), "m", f"axes: {BODY_AXES} (--body)", "unit: m (--body)"),
        (("--reference", "hull", "--unit", "mm"), "mm",
         ("axes: file x forward, y port, z up; file origin at body (0.85, 0, -0.135) m "
          "(--reference hull)"), "unit: mm (--unit)"),
    ]
    for options, unit, axes_line, unit_line in cases:
        code, out, err = run_all(capsys, "export", "rhino", path, "--out", "boat.3dm", *options)
        assert (code, err) == (0, ""), options
        assert out.splitlines()[-3:-1] == [axes_line, unit_line], options
        assert _rhino_file("boat.3dm")[0].unit == unit


def test_export_rhino_and_pose_of_a_craft_file_in_other_axes(tmp_path, capsys, monkeypatch):
    # The craft file writes the parts of the reference boat in the axes x forward, y to port,
    # z up (`hs.Axes("+x", "-y", "-z")`): a file point (a, b, c) is the body point (a, -b, -c).
    # The plate is in the same axes, at (0.1, 0.2, 0.3) m of the file: (0.1, -0.2, -0.3) m in
    # body axes. The composed turn of the plate is the identity: a written point is the body
    # point less the origin, in mm. The numbers here are worked by hand.
    import numpy as np
    text = (BOAT + BOAT_SOLVE).replace("axes=hs.Axes.BODY", 'axes=hs.Axes("+x", "-y", "-z")')
    text = text.replace("hs.Placement((0.0, 0.0, 0.0),", "hs.Placement((0.1, 0.2, 0.3),")
    assert text.count("(0.1, 0.2, 0.3)") == 1 and "-y\", \"-z\")" in text
    path = _boat(tmp_path, monkeypatch, text)
    le = np.array([-0.05, 0.4, -0.45])   # front_foil.first.le: file (-0.05, -0.4, 0.45) m
    code, out, err = run_all(capsys, "export", "rhino", path, "--out", "body.3dm", "--body",
                             "--unit", "mm")
    assert code == 0 and err == ""
    opened, objects = _rhino_file("body.3dm")
    body_mm = "file x forward, y starboard, z down; file origin at body (0, 0, 0) m"
    assert opened.unit == "mm" and opened.texts["axes"] == body_mm
    assert f"axes: {body_mm} (--body)" in out.splitlines()  # the words of the file
    np.testing.assert_allclose(_point(objects, "front_foil.first.le"), le * 1000.0, rtol=1e-15)
    code, out, _ = run_all(capsys, "export", "rhino", path, "--out", "plate.3dm")
    assert code == 0
    assert ("axes: file x forward, y starboard, z down; file origin at body (0.1, -0.2, -0.3) m "
            "(reference plate)") in out.splitlines()
    np.testing.assert_allclose(_point(_rhino_file("plate.3dm")[1], "front_foil.first.le"),
                               [-150.0, 600.0, -150.0], atol=1e-9)
    # A flap of the turned craft moves as the flap of the body-axes craft turned by hand: the
    # turn (x, y, z) -> (x, -y, -z).
    code, turned, _ = _pose(capsys, path, "flaps_cmd=10deg")
    assert code == 0
    _boat(tmp_path, monkeypatch)
    code, body, _ = _pose(capsys, "boat.py", "flaps_cmd=10deg")
    assert code == 0
    for name in ("front_foil.flaps[0]", "front_foil.flaps[1]"):
        x, y, z = body["flaps"][name]["trailing_edge_moved_m"]
        assert body["flaps"][name]["trailing_edge_moved_m"][2] > 0.0025
        assert turned["flaps"][name]["trailing_edge_moved_m"] == pytest.approx(
            [x, -y, -z], abs=1e-12), name


# An option after the path (ruling W27): a person types `hs distance boat.py --cap-mm 1`.

AFTER_THE_FILE = {
    "references": (["references"], ["--json"]),
    "distance": (["distance"], ["--tolerance-mm", "0.5", "--cap-mm", "1", "--json"]),
    "pose": (["pose"], ["--set", "rake=-2deg", "--set", "flaps_cmd=5deg", "--json"]),
    "export rhino": (["export", "rhino"], ["--out", "boat_mm.3dm", "--reference", "plate",
                                           "--unit", "mm", "--json"]),
    "check": (["check"], ["--json"]),
}


@pytest.mark.parametrize("command", AFTER_THE_FILE)
def test_each_option_after_the_path_does_what_it_does_before_it(command, tmp_path, capsys,
                                                                monkeypatch):
    path = _boat(tmp_path, monkeypatch)
    words, options = AFTER_THE_FILE[command]
    before = run_all(capsys, *words, *options, path)
    after = run_all(capsys, *words, path, *options)
    assert before[0] == 0 and before[2] == "" and json.loads(before[1])
    assert after == before


# hs studio passes the path to its server as text: it reads no file and starts no server here


def _children(monkeypatch, *, installed=True):
    """Put a fake server process in place of `subprocess.Popen`: it ends at once. Give the list
    of the commands of the started children."""
    commands = []

    class Child:
        def __init__(self, command):
            commands.append(command)

        def wait(self):
            return 0

        def poll(self):
            return 0

    monkeypatch.setattr("hydrosandbox.cli.studio.find_spec",
                        lambda name: object() if installed else None)
    monkeypatch.setattr("hydrosandbox.cli.studio.subprocess.Popen", Child)
    return commands


def test_hs_studio_gives_the_craft_file_and_each_option_to_the_server(monkeypatch):
    commands = _children(monkeypatch)
    assert main(["studio", "craft.py", "--port", "8791", "--no-open", "--kept", "kept",
                 "--memory-gb", "16", "--load-limit-s", "20"]) == 0
    assert commands[0][1:] == ["-m", "hydrosandbox_studio", "craft.py", "--port", "8791",
                               "--no-open", "--kept", "kept", "--memory-gb", "16",
                               "--load-limit-s", "20"]
    assert main(["studio", "craft.py", "--no-kept"]) == 0
    assert commands[1][1:] == ["-m", "hydrosandbox_studio", "craft.py", "--port", "0",
                               "--no-kept"]
    # With no option the server gets the default folder as a default, not as `--kept`: a server
    # of the craft that runs already is used (ruling R3).
    assert main(["studio", "craft.py", "--no-open"]) == 0
    assert "--kept" not in commands[2] and "--no-kept" not in commands[2]
    assert commands[2][commands[2].index("--kept-default") + 1] == os.environ["HYDROSANDBOX_KEPT"]
    assert len(commands) == 3


def test_hs_studio_refuses_a_path_that_is_not_a_craft_file(capsys, monkeypatch):
    commands = _children(monkeypatch)
    assert main(["studio", "cat.yaml", "--no-open"]) == 2
    err = capsys.readouterr().err
    assert commands == []
    assert "is not a craft file" in err and ".py" in err


def test_hs_studio_names_the_environment_when_the_server_is_not_installed(capsys, monkeypatch):
    commands = _children(monkeypatch, installed=False)
    assert main(["studio", "craft.py", "--no-open"]) == 2
    assert commands == []
    assert "pixi run -e studio hs studio <craft file>" in capsys.readouterr().err


# hs lsp replaces its process with the language server of the studio package


class _Replaced(Exception):
    """`os.execv` of the test: it does not return, as the true one."""


def _replaced(monkeypatch, *, installed=True):
    """Put a fake `os.execv` in place: it keeps its arguments and raises `_Replaced`. Give the
    list of the calls."""
    calls = []

    def execv(path, args):
        calls.append((path, args))
        raise _Replaced

    monkeypatch.setattr("hydrosandbox.cli.studio.find_spec",
                        lambda name: object() if installed else None)
    monkeypatch.setattr("hydrosandbox.cli.studio.os.execv", execv)
    return calls


def test_hs_lsp_replaces_its_process_with_the_language_server_and_its_options(monkeypatch):
    calls = _replaced(monkeypatch)
    with pytest.raises(_Replaced):
        main(["lsp", "--kept", "k", "--editor", "zed -e", "--alone-s", "30"])
    assert calls == [(sys.executable, [sys.executable, "-m", "hydrosandbox_studio.lsp",
                                       "--kept", "k", "--editor", "zed -e", "--alone-s", "30"])]
    with pytest.raises(_Replaced):
        main(["lsp", "--no-kept"])
    assert calls[1] == (sys.executable, [sys.executable, "-m", "hydrosandbox_studio.lsp"])


def test_hs_lsp_names_the_environment_when_the_studio_is_not_installed(capsys, monkeypatch):
    calls = _replaced(monkeypatch, installed=False)
    assert main(["lsp"]) == 2
    assert calls == []
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1 and "pixi run -e studio hs lsp" in err


# hs desk loads the craft file, then replaces its process with the desk of the studio package


def _desk(monkeypatch, *, installed=True):
    """Put a fake `os.execv` in place for `hs desk` (`_replaced`), with the server package
    found or not. Give the list of the calls."""
    calls = []

    def execv(path, args):
        calls.append((path, args))
        raise _Replaced

    monkeypatch.setattr("hydrosandbox.cli.desk.find_spec",
                        lambda name: object() if installed else None)
    monkeypatch.setattr("hydrosandbox.cli.desk.os.execv", execv)
    return calls


def test_hs_desk_replaces_its_process_with_the_desk_and_its_options(monkeypatch):
    calls = _desk(monkeypatch)
    craft = (Path(__file__).parents[1] / "vessels" / "minipoc" / "minipoc.py").resolve()
    with pytest.raises(_Replaced):
        main(["desk", str(craft), "--port", "8790", "--bridge-port", "8866", "--no-open"])
    assert calls == [(sys.executable, [sys.executable, "-m", "hydrosandbox_studio.desk",
                                       str(craft), "--port", "8790", "--bridge-port", "8866",
                                       "--bridge-address", "127.0.0.1", "--no-open"])]
    with pytest.raises(_Replaced):
        main(["desk", str(craft)])
    assert calls[1][1][3:] == [str(craft), "--port", "0", "--bridge-port", "8865",
                                "--bridge-address", "127.0.0.1"]


def test_hs_desk_passes_the_bridge_address_and_the_help_names_it(monkeypatch, capsys):
    calls = _desk(monkeypatch)
    craft = (Path(__file__).parents[1] / "vessels" / "minipoc" / "minipoc.py").resolve()
    with pytest.raises(_Replaced):
        main(["desk", str(craft), "--bridge-address", "0.0.0.0", "--no-open"])
    assert calls[0][1][-3:] == ["--bridge-address", "0.0.0.0", "--no-open"]
    assert main(["desk", "--help"]) == 0
    assert "--bridge-address" in capsys.readouterr().out


def test_hs_desk_gives_the_absolute_craft_file(monkeypatch):
    calls = _desk(monkeypatch)
    monkeypatch.chdir(Path(__file__).parents[1] / "vessels")
    with pytest.raises(_Replaced):
        main(["desk", "minipoc/minipoc.py", "--no-open"])
    assert calls[0][1][3] == str((Path.cwd() / "minipoc" / "minipoc.py").resolve())


def test_hs_desk_refuses_a_broken_craft_file_before_any_child(tmp_path, capsys, monkeypatch):
    calls = _desk(monkeypatch)
    broken = tmp_path / "broken.py"
    broken.write_text("def craft(p:\n")
    assert main(["desk", str(broken), "--no-open"]) == 2
    assert main(["desk", str(tmp_path / "gone.py"), "--no-open"]) == 2
    assert main(["desk", str(tmp_path / "cat.yaml"), "--no-open"]) == 2
    err = capsys.readouterr().err.splitlines()
    assert calls == []
    assert len(err) == 3 and all(line.startswith("hs desk: ") for line in err)
    assert "SyntaxError" in err[0] and "there is no file" in err[1]
    assert "is not a craft file" in err[2]


def test_hs_desk_names_the_environment_when_the_desk_is_not_installed(capsys, monkeypatch):
    calls = _desk(monkeypatch, installed=False)
    craft = Path(__file__).parents[1] / "vessels" / "minipoc" / "minipoc.py"
    assert main(["desk", str(craft), "--no-open"]) == 2
    assert calls == []
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1 and "pixi run -e studio hs desk <craft file>" in err
