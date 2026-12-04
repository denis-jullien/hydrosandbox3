# tests/test_cli.py
import json
import os
import re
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

def run_all(capsys, *args):
    code = main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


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
    assert code == 0 and out.startswith("gate ") and out.endswith("all gates passed\n")
    _set_dt(boat, 0.02)
    code, out, _ = run_all(capsys, "check", str(boat))
    assert code == 1 and "FAIL" in out and "gate result(s) failed" in out
    code, out, _ = run_all(capsys, "check", str(boat), "--json")
    assert code == 1 and json.loads(out)["passed"] is False


def test_mesh_with_a_failed_gate_writes_no_file(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    _set_dt(boat, 0.02)
    out_dir = tmp_path / "vtk"
    code, out, err = run_all(capsys, "mesh", str(boat), "--out", str(out_dir))
    assert code == 1 and "FAIL" in out and err.startswith("GateFailed: ") and err.count("\n") == 1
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
    code, out, _ = run_all(capsys, "mesh", str(boat), "--out", str(out_dir))
    assert code == 0 and out.splitlines() == doc["files"]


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
                                     ["references"], ["distance"]])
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
        {"name": "incidence_deg", "value": 2.0, "low": -5.0, "high": 5.0, "written": 2.0}]}
    code, text, _ = run_all(capsys, "describe", path)
    _, saved_text, _ = run_all(capsys, "describe", str(MINIPOC_PROJECT))
    body, params = text.split("\n\nparameters (2), ")
    # The sites are in the last column of their table: no other column moves.
    assert code == 0 and re.sub(r"minipoc/minipoc\.py:\d+", "SITE", body) + "\n" == (
        saved_text.replace("vessels/minipoc/minipoc.py", "SITE"))
    assert params.splitlines() == [
        "from the values written in the craft file:",
        "  parameter      value  range     written",
        "  mass_kg        55.54  45 to 75  55.54",
        "  incidence_deg  2      -5 to 5   2"]


def test_check_of_the_minipoc_craft_file_is_that_of_its_project(tmp_path, capsys, monkeypatch):
    path = _minipoc_here(tmp_path, monkeypatch)
    code, out, err = run_all(capsys, "check", path)
    assert code == 0 and err == "" and out.endswith("all gates passed\n")
    assert run_all(capsys, "check", str(MINIPOC_PROJECT)) == (code, out, err)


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
    code, out, err = run_all(capsys, "status", "small.py")
    assert code == 0 and err == "" and out.splitlines() == [
        "small.py (craft file, the values written in the craft file)",
        ("there is no store: give --kept FOLDER, the folder of the kept results; with no store, "
        "no result is kept from one command to the next")]
    code, out, _ = run_all(capsys, "--json", "status", "small.py")
    assert code == 0 and json.loads(out)["store"] is None
    assert sorted(path.name for path in tmp_path.iterdir()) == ["small.py"]
    # A craft file with no solve(p) is refused; a project folder works the same.
    Path("bare.py").write_text(SMALL)
    code, out, err = run_all(capsys, "status", "bare.py", "--kept", "kept")
    assert code == 2 and out == "" and err.startswith(
        "InvalidDefinition: hs status: the craft file has no solve(p)")
    boat = _new(tmp_path, capsys)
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


def test_references_prints_each_reference_and_keeps_its_triangles_in_kept(tmp_path, capsys,
                                                                           monkeypatch):
    from hydrosandbox.reference import stl
    path = _boat(tmp_path, monkeypatch)
    Path("small.py").write_text(SMALL)
    note = "the craft has no reference (hs.Craft(references=...) is empty)\n"
    assert run_all(capsys, "references", "small.py") == (0, note, "")
    expected = [
        "reference plate", "  file: plate.stl", "  unit: mm",
        "  axes: file x forward, y port, z up; file origin at body (0, 0, 0) m",
        "  measure: yes", "  deflection: none (a mesh file)", "  triangles: 2",
        "  box min (m): (-0.2000, -0.4500, 0.4500)", "  box max (m): (0.0000, 0.4500, 0.4500)",
        "  groups: 1", "    plate  2"]
    code, out, err = run_all(capsys, "references", path)
    assert (code, err, out.splitlines()) == (0, "", expected)
    assert _files(tmp_path) == ["boat.py", "plate.stl", "small.py"]  # no folder made
    code, out, _ = run_all(capsys, "references", path, "--kept", "kept")
    assert code == 0 and out.splitlines() == expected
    assert len(list(Path("kept", "reference").glob("*.npz"))) == 1

    def no_read(*args, **kwargs):
        raise AssertionError("the file was read again")

    monkeypatch.setattr(stl, "read", no_read)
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
    code, out, err = run_all(capsys, "distance", path)
    assert len(hashed) == 1                                    # one hash of the reference
    assert code == 0 and err == ""
    lines = out.splitlines()
    assert lines[0] == f"craft boat ({craft.id})"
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
    assert document["craft"] == {"name": "boat", "id": craft.id}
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
    assert _files(tmp_path) == ["boat.py", "plate.stl"]  # no folder made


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
    assert run_all(capsys, "distance", path) == (0, note, "")
    code, out, _ = run_all(capsys, "--json", "distance", path)
    assert code == 0 and json.loads(out) == {
        "craft": {"name": "boat", "id": hs.load(path).craft.id}, "parts": [],
        "note": note.strip()}
    code, _, err = run_all(capsys, "distance", str(tmp_path))
    assert code == 2 and err.startswith("MissingKeys: project folder ")
    code, _, err = run_all(capsys, "distance", path, "--tolerance-mm", "0")
    assert code == 2 and err.startswith("InvalidDefinition: --tolerance-mm 0: ")
    code, _, err = run_all(capsys, "distance", path, "--cap-mm", "-1")
    assert code == 2 and err.startswith("InvalidDefinition: --cap-mm -1: ")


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
    assert code == 0 and err == "" and out.splitlines()[1] == (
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


def test_distance_and_references_of_the_minipoc_craft_file(tmp_path, capsys, monkeypatch):
    # The STEP reference is read one time (about 5 s): `distance` keeps the triangles and the
    # distances in --kept, and the library and `references` read them back from it.
    import dataclasses
    path = _minipoc_here(tmp_path, monkeypatch)
    code, out, err = run_all(capsys, "--json", "distance", path, "--kept", "kept")
    assert code == 0 and err == "" and "/home/" not in out and str(tmp_path) not in out
    document = json.loads(out)
    assert document["gates"] == {"passed": True, "failed": []} and document["cap_m"] is None
    loaded = hs.load(path)
    assert loaded.solve is not None
    store = hs.Store(Path("kept"))
    found = hs.reference.distances(loaded.craft, hs.mesh_unchecked(loaded.craft, loaded.solve),
                                   tolerance_m=1e-3, store=store)
    rows = {row["part"]: row for row in document["parts"]}
    assert list(rows) == list(found)
    for name, (_, summary) in found.items():
        expected = dataclasses.asdict(summary)
        expected["nearest"] = [{"group": g, "share": s} for g, s in summary.nearest]
        assert rows[name] == json.loads(json.dumps(expected)), name
    assert rows["front_strut_port"]["against"] == ["minipoc_surfaces_and_points: StrutPort"]
    assert rows["pod_port"]["measured"] is False
    code, out, _ = run_all(capsys, "--json", "references", path, "--kept", "kept")
    references = json.loads(out)["references"]
    assert code == 0 and [(r["name"], r["file"], r["measure"]) for r in references] == [
        ("minipoc_surfaces_and_points", "assets/minipoc_surfaces_and_points.stp", True),
        ("MINIPOC_2m_cut", "assets/MINIPOC_2m_cut.stl", False)]
    assert references[0]["triangles"] == len(
        hs.reference.read(loaded.craft.references[0], store=store).triangles)


# An option after the path (ruling W27): a person types `hs distance boat.py --cap-mm 1`.

AFTER_THE_FILE = {
    "references": (["references"], ["--json"]),
    "distance": (["distance"], ["--tolerance-mm", "0.5", "--cap-mm", "1", "--json"]),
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


# hs studio passes the path to its server as text: it reads no file

def test_hs_studio_names_the_environment_when_the_server_is_not_installed(capsys, monkeypatch):
    monkeypatch.setattr("hydrosandbox.cli.studio.find_spec", lambda name: None)
    assert main(["studio", "tests/craft/data/guide/cat.yaml", "--no-open"]) == 2
    assert "pixi run -e studio hs studio" in capsys.readouterr().err


def test_hs_studio_gives_the_port_and_the_options_to_the_server(monkeypatch):
    commands = []

    class Child:  # the server process, which ends at once here
        def __init__(self, command):
            commands.append(command)

        def wait(self):
            return 0

        def poll(self):
            return 0

    monkeypatch.setattr("hydrosandbox.cli.studio.find_spec", lambda name: object())
    monkeypatch.setattr("hydrosandbox.cli.studio.subprocess.Popen", Child)
    assert main(["studio", "cat.yaml", "--port", "8791", "--no-open", "--kept", "kept"]) == 0
    assert commands[0][1:] == ["-m", "hydrosandbox_studio", "cat.yaml", "--port", "8791",
                               "--no-open", "--kept", "kept"]
    assert main(["studio", "cat.yaml"]) == 0
    assert commands[1][1:] == ["-m", "hydrosandbox_studio", "cat.yaml", "--port", "0"]
    assert main(["studio", "cat.yaml", "--memory-gb", "16"]) == 0
    assert commands[2][1:] == ["-m", "hydrosandbox_studio", "cat.yaml", "--port", "0",
                               "--memory-gb", "16"]
