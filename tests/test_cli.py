# tests/test_cli.py
import json
import os
import shutil
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox import rhino
from hydrosandbox.cli import main
from hydrosandbox.craft.keys import json_schema, piece_schema
from hydrosandbox.craft.sources import first_rows
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.importers.gomboc import read_foil
from hydrosandbox.reference import reader, stl


def run(capsys, *args):
    code = main(list(args))
    return code, capsys.readouterr().out


def test_cli_flow(tmp_path, capsys):
    boat = tmp_path / "boat"
    assert run(capsys, "new-reference", str(boat))[0] == 0
    code, out = run(capsys, "--json", "describe", str(boat))
    assert code == 0 and json.loads(out)["vessel"]["name"] == "reference"
    code, out = run(capsys, "--json", "check", str(boat))
    assert code == 0 and json.loads(out)["passed"] is True
    code, out = run(capsys, "mesh", str(boat), "--out", str(tmp_path / "vtk"))
    assert code == 0 and (tmp_path / "vtk" / "lattice_front_foil.vtp").exists()
    code, out = run(capsys, "project", "types", str(boat))
    assert code == 0 and "class ReferenceParts(NamedTuple):" in out


def test_cli_reports_a_failed_gate_and_a_bad_document(tmp_path, capsys):
    boat = tmp_path / "boat"
    assert run(capsys, "new-reference", str(boat))[0] == 0
    plan = json.loads((boat / "mesh_plan.json").read_text()); plan["dt_s"] = 0.02
    (boat / "mesh_plan.json").write_text(json.dumps(plan))
    code, out = run(capsys, "--json", "check", str(boat))
    assert code == 1 and json.loads(out)["passed"] is False
    vessel = json.loads((boat / "vessel.json").read_text()); vessel["parts"][1]["type"] = "Foyl"
    (boat / "vessel.json").write_text(json.dumps(vessel))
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
    plan = json.loads((boat / "mesh_plan.json").read_text())
    plan["dt_s"] = dt_s
    (boat / "mesh_plan.json").write_text(json.dumps(plan))


def test_new_reference_writes_the_reference_plan(tmp_path, capsys):
    boat = tmp_path / "boat"
    code, out, err = run_all(capsys, "--json", "new-reference", str(boat))
    doc = json.loads(out)
    assert code == 0 and err == ""
    assert doc["files"] == [str(boat / "vessel.json"), str(boat / "mesh_plan.json")]
    project = hs.Project.load(boat)
    assert doc["vessel"] == project.vessel.id and doc["plan"] == project.plan.id
    plan = project.plan
    assert plan.dt_s == 0.005 and plan.reference_speed_ms == 6.0
    assert plan.speed_range_ms == (4.0, 10.0)


def test_new_reference_refuses_an_existing_project(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    _set_dt(boat, 0.0025)
    before = (boat / "mesh_plan.json").read_text()
    code, out, err = run_all(capsys, "new-reference", str(boat))
    assert code == 2 and out == ""
    assert err.startswith("InvalidDefinition: ") and "already" in err and err.count("\n") == 1
    assert (boat / "mesh_plan.json").read_text() == before
    code, out, _ = run_all(capsys, "--json", "new-reference", str(boat))
    assert code == 2 and json.loads(out)["error"]["data"]["present"] == ["vessel.json", "mesh_plan.json"]


def test_new_reference_in_a_folder_that_cannot_be_made(tmp_path, capsys):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    code, out, err = run_all(capsys, "new-reference", str(blocker / "boat"))
    assert code == 2 and out == "" and err.count("\n") == 1


def test_describe_text_and_json_after_the_command(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    code, out, err = run_all(capsys, "describe", str(boat))
    assert code == 0 and err == ""
    assert "parts (11):" in out and "aft_yaw: revolute" in out and "front_foil   4" in out
    code, out, _ = run_all(capsys, "describe", str(boat), "--json")
    doc = json.loads(out)
    assert code == 0 and doc["vessel"]["name"] == "reference"
    assert [r["part"] for r in doc["plan"]] == ["front_foil", "front_strut", "elevator", "rudder"]


def test_missing_folder(tmp_path, capsys):
    none = str(tmp_path / "none")
    for command in (["describe", none], ["check", none],
                    ["mesh", none, "--out", str(tmp_path / "out")], ["project", "types", none]):
        code, out, err = run_all(capsys, *command)
        assert code == 2 and out == "" and err.startswith("MissingKeys: ") and err.count("\n") == 1
    code, out, err = run_all(capsys, "check", str(tmp_path / "none"), "--json")
    assert code == 2 and err == "" and json.loads(out)["error"]["kind"] == "MissingKeys"
    assert not (tmp_path / "out").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file with mode 000")
def test_a_file_that_cannot_be_read(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    (boat / "vessel.json").chmod(0)
    try:
        code, out, err = run_all(capsys, "describe", str(boat))
        assert code == 2 and out == "" and err.startswith("PermissionError: ")
        code, out, err = run_all(capsys, "--json", "describe", str(boat))
        assert code == 2 and json.loads(out)["error"]["data"]["file"] == str(boat / "vessel.json")
    finally:
        (boat / "vessel.json").chmod(0o644)


def test_an_error_without_json_is_one_line_on_stderr(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    vessel = json.loads((boat / "vessel.json").read_text())
    vessel["parts"][1]["type"] = "Foyl"
    (boat / "vessel.json").write_text(json.dumps(vessel))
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
    assert code == 0 and doc["made_by"]["vessel"] == project.vessel.id
    assert doc["made_by"]["plan"] == project.plan.id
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


def test_project_types_json(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    code, out, _ = run_all(capsys, "project", "types", str(boat), "--json")
    module = json.loads(out)["module"]
    assert code == 0 and "class ReferenceParts(NamedTuple):" in module
    assert f"def load(folder: str | Path = {str(boat)!r})" in module


def test_usage_errors(tmp_path, capsys):
    for args in (["bogus"], [], ["describe"], ["mesh", str(tmp_path)], ["project"]):
        code, out, err = run_all(capsys, *args)
        assert code == 2 and out == "" and "usage: hs" in err and "hs: error: " in err
    code, out, err = run_all(capsys, "--json", "describe")
    error = json.loads(out)["error"]
    assert code == 2 and err == "" and error["kind"] == "UsageError"
    assert "folder" in error["message"] and error["data"]["usage"].startswith("usage: hs describe")


def test_help_exits_with_zero(capsys):
    code, out, _ = run_all(capsys, "--help")
    assert code == 0 and "new-reference" in out


def test_entry_point_is_main():
    import tomllib
    scripts = tomllib.loads(Path("pyproject.toml").read_text())["project"]["scripts"]
    assert scripts == {"hs": "hydrosandbox.cli:main"}


def test_a_file_that_is_not_utf8(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    (boat / "vessel.json").write_bytes(b"\xff\xfe")
    code, out, err = run_all(capsys, "describe", str(boat))
    assert code == 2 and out == ""
    assert err.startswith("InvalidDefinition: ") and "not UTF-8" in err and err.count("\n") == 1
    code, out, err = run_all(capsys, "--json", "describe", str(boat))
    error = json.loads(out)["error"]
    assert code == 2 and err == "" and error["kind"] == "InvalidDefinition"
    assert error["data"]["file"] == str(boat / "vessel.json")


# Added in the fix wave: a record in place of point data, and the site of hs new-reference.

@pytest.mark.parametrize("where", ["surface", "point"])
def test_a_record_in_place_of_airfoil_points_is_an_error_not_a_traceback(tmp_path, capsys, where):
    boat = _new(tmp_path, capsys)
    vessel = json.loads((boat / "vessel.json").read_text())
    airfoil = vessel["parts"][1]["sections"][0]["airfoil"]
    record = {"type": "Frame", "name": "body"}
    if where == "surface":
        airfoil["upper"] = record
    else:
        airfoil["upper"][3] = record
    (boat / "vessel.json").write_text(json.dumps(vessel))
    code, out, _ = run_all(capsys, "--json", "check", str(boat))
    error = json.loads(out)["error"]
    assert code == 2 and error["kind"] == "InvalidDefinition"
    assert error["data"]["path"] == "parts[front_foil].sections[0].airfoil"


def test_new_reference_writes_a_site_with_a_meaning(tmp_path, capsys):
    boat = _new(tmp_path, capsys)
    for name in ("vessel.json", "mesh_plan.json"):
        text = (boat / name).read_text()
        sites = [line for line in text.splitlines() if '"declared_at"' in line]
        assert sites and all(line.strip().rstrip(",") == '"declared_at": "hs new-reference"' for line in sites)
    project = hs.Project.load(boat)
    assert project.vessel.id == hs.reference_boat().id and project.vessel.parts.body.declared_at == "hs new-reference"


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
    doc = json.loads((boat / "vessel.json").read_text())
    assert doc["declared_at"] == "hs new-reference"
    assert hs.Project.load(boat).vessel.declared_at == "hs new-reference"
    code, out, err = run_all(capsys, "describe", str(boat))
    assert code == 0 and err == ""
    assert "declared at: hs new-reference" in out
    assert str(ROOT) not in out and "test_cli.py" not in out and "/home/" not in out
    del doc["declared_at"]  # a document of before this field: optional on read
    (boat / "vessel.json").write_text(json.dumps(doc))
    loaded = hs.Project.load(boat).vessel
    assert loaded.declared_at == "document" and loaded.id == hs.reference_boat().id


@pytest.mark.parametrize("craft", ["minipoc", "kitefoil"])
def test_describe_json_of_a_saved_craft_holds_no_path_of_this_machine(capsys, craft):
    code, out, _ = run_all(capsys, "--json", "describe", str(ROOT / "vessels" / craft / "project"))
    assert code == 0 and json.loads(out)["vessel"]["name"] == craft
    assert "/home/" not in out and str(ROOT) not in out and "test_cli.py" not in out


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


# A craft of files: a top file in place of a project folder (design 13)

REFERENCE = ROOT / "vessels" / "reference"
TWIN = ROOT / "tests" / "craft" / "data" / "twin"
AFT = ROOT / "vessels" / "minipoc" / "assets" / "aft_251017_v5_5cm.foil"
HEAD = "header:\n  format: 1\n"
BODY = "body:\n  mass_kg: 70\n  cg_m: [0.0, 0.0, 0.0]\n  gyration_m: [0.5, 0.7, 0.7]\n"


def _copy(source, tmp_path):
    folder = tmp_path / source.name
    shutil.copytree(source, folder, ignore=shutil.ignore_patterns("build", "__pycache__"))
    return folder


def test_check_of_the_reference_top_file(tmp_path, capsys):
    top = _copy(REFERENCE, tmp_path) / "reference.yaml"
    code, out, err = run_all(capsys, "--json", "check", str(top))
    doc = json.loads(out)
    assert code == 0 and err == ""
    assert doc["vessel"] == {"name": "reference", "id": hs.reference_boat().id}
    assert doc["gates"]["passed"] is True and doc["note"] is None
    assert doc["changed_sources"] == [] and doc["overrides"] == 0 and "build" not in doc
    code, out, err = run_all(capsys, "check", str(top))
    assert code == 0 and err == "" and "all gates passed" in out and "reference" in out
    assert sorted(p.name for p in top.parent.iterdir()) == sorted(
        p.name for p in REFERENCE.iterdir() if p.name not in ("__pycache__", "build"))  # V20
    assert "no earlier hs build: no source file to compare" in out.splitlines()
    assert run_all(capsys, "build", str(top))[0] == 0
    code, out, _ = run_all(capsys, "check", str(top))
    assert code == 0 and "no source file changed since the last hs build" in out.splitlines()


def test_build_of_the_reference_top_file(tmp_path, capsys):
    top = _copy(REFERENCE, tmp_path) / "reference.yaml"
    _, checked, _ = run_all(capsys, "--json", "check", str(top))
    code, out, err = run_all(capsys, "--json", "build", str(top))
    doc = json.loads(out)
    build = top.parent / "build" / "reference"
    assert code == 0 and err == "" and doc == {**json.loads(checked), "build": str(build)}
    assert hs.Project.load(build).vessel.id == hs.reference_boat().id
    assert (top.parent / "build" / ".gitignore").read_text() == "*\n"
    code, out, _ = run_all(capsys, "build", str(top))
    assert code == 0 and f"build folder {build}" in out and "all gates passed" in out
    code, _, err = run_all(capsys, "build", str(top.parent))
    assert code == 2 and "takes a top file" in err


def test_build_writes_the_folder_when_a_gate_fails_and_nothing_when_the_craft_fails(
        tmp_path, capsys):
    top = _copy(REFERENCE, tmp_path) / "reference.yaml"
    top.write_text(top.read_text().replace("dt_s: 0.005", "dt_s: 0.02"))
    code, out, _ = run_all(capsys, "--json", "build", str(top))
    assert code == 1 and json.loads(out)["gates"]["passed"] is False
    assert hs.Project.load(top.parent / "build" / "reference").plan.dt_s == 0.02
    bad = tmp_path / "bad.yaml"
    bad.write_text(HEAD + BODY.replace("mass_kg", "mass_kgg"))
    code, _, err = run_all(capsys, "build", str(bad))
    assert code == 2 and "mass_kgg" in err and not (tmp_path / "build").exists()


def test_project_types_of_a_top_file(tmp_path, capsys):
    top = _copy(TWIN, tmp_path) / "twin.yaml"
    code, out, _ = run_all(capsys, "project", "types", str(top))
    assert code == 0 and "class TwinParts(NamedTuple):" in out
    assert "    elevator_port: hs.Foil" in out and "hs project types <top>" in out
    scope: dict[str, object] = {}
    exec(compile(out, "generated.py", "exec"), scope)  # noqa: S102
    vessel = scope["load"]()  # type: ignore[operator]
    craft = hs.craft.load(top)
    assert type(vessel.parts).__name__ == "TwinParts" and vessel.id == craft.vessel.id
    assert isinstance(vessel.parts.elevator_port, hs.Foil)
    top.write_text(top.read_text().replace("  front_foil:", "  front_wing:"))
    with pytest.raises(InvalidDefinition, match="front_wing") as error:
        scope["load"]()  # type: ignore[operator]
    assert error.value.data["file"] == str(top)
    assert error.value.data["command"] == f"hs project types {top}"
    assert not (top.parent / "build").exists()


def test_check_of_a_top_file_with_no_mesh_key_and_a_failed_gate(tmp_path, capsys):
    folder = _copy(TWIN, tmp_path)
    code, out, err = run_all(capsys, "--json", "check", str(folder / "twin_narrow.yaml"))
    doc = json.loads(out)
    assert code == 0 and err == "" and doc["gates"] is None
    assert doc["note"] == "no mesh key: the mesh gates did not run"
    assert doc["overrides"] == 1  # values.beam_m
    code, out, _ = run_all(capsys, "check", str(folder / "twin.yaml"))
    assert code == 0 and "no mesh key: the mesh gates did not run" in out
    top = _copy(REFERENCE, tmp_path) / "reference.yaml"
    top.write_text(top.read_text().replace("dt_s: 0.005", "dt_s: 0.02"))
    code, out, _ = run_all(capsys, "--json", "check", str(top))
    assert code == 1 and json.loads(out)["gates"]["passed"] is False


def test_check_reports_all_text_errors_as_json(tmp_path, capsys):
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY.replace("mass_kg", "mass_kgg") + "shafts:\n  motor: "
                   "{time_constant_s: 0.1, limits_revps: [0, 100], speed: 3}\n")
    code, out, err = run_all(capsys, "--json", "check", str(top))
    error = json.loads(out)["error"]
    assert code == 2 and err == "" and error["kind"] == "InvalidCraft"
    found = [(e["kind"], e["file"], e["line"]) for e in error["data"]["errors"]]
    assert found == [("UnknownKey", str(top), 4), ("UnknownKey", str(top), 8)]
    code, out, err = run_all(capsys, "check", str(top))
    lines = err.splitlines()
    assert code == 2 and out == "" and len(lines) == 2
    assert lines[0].startswith(f"{top}:4: body.mass_kgg: ") and lines[1].startswith(f"{top}:8: ")
    assert not (tmp_path / "build").exists()


def test_describe_of_a_top_file(tmp_path, capsys):
    top = _copy(REFERENCE, tmp_path) / "reference.yaml"
    craft = hs.craft.load(top)
    code, out, _ = run_all(capsys, "--json", "describe", str(top))
    assert code == 0 and json.loads(out) == json.loads(json.dumps(
        hs.describe(craft.vessel, craft.plan, craft.import_report).document()))
    code, out, _ = run_all(capsys, "describe", str(top))
    assert code == 0 and out == hs.describe(craft.vessel, craft.plan).text() + "\n"
    assert not (top.parent / "build").exists()
    code, _, err = run_all(capsys, "describe", str(top.parent), "--merged")
    assert code == 2 and "take a top file" in err


def test_describe_merged(tmp_path, capsys):
    folder = _copy(TWIN, tmp_path)
    top = folder / "twin_narrow.yaml"
    code, out, _ = run_all(capsys, "describe", str(top), "--merged")
    assert code == 0 and "    beam_m: 1.0  # twin_narrow.yaml:7" in out.splitlines()
    assert out == (hs.craft.load(top).write() / "merged.yaml").read_text()
    code, out, _ = run_all(capsys, "--json", "describe", str(top), "--merged")
    doc = json.loads(out)
    assert code == 0 and doc["merged"]["craft"]["values"]["beam_m"] == 1.0
    assert doc["origins"]["craft"]["values.beam_m"] == "twin_narrow.yaml:7"
    assert list(doc["merged"]["pieces"]) == ["aft"]


def test_describe_overrides_lists_both_sides(tmp_path, capsys):
    folder = _copy(TWIN, tmp_path)
    top = folder / "twin_narrow.yaml"
    code, out, _ = run_all(capsys, "--json", "describe", str(top), "--overrides")
    assert code == 0 and json.loads(out) == {"overrides": [
        {"path": "values.beam_m", "piece": None, "removed": False,
         "winner": {"at": "twin_narrow.yaml:7", "value": 1.0}, "losers": ["twin.yaml:7"]}]}
    code, out, _ = run_all(capsys, "describe", str(top), "--overrides")
    assert code == 0 and out.splitlines() == [
        "values.beam_m = 1.0 at twin_narrow.yaml:7", "  replaces twin.yaml:7"]
    code, out, _ = run_all(capsys, "describe", str(folder / "twin.yaml"), "--overrides")
    assert code == 0 and out == "no value is overridden\n"
    code, _, err = run_all(capsys, "describe", str(top), "--merged", "--overrides")
    assert code == 2 and "not allowed with" in err


STATIONS_CRAFT = (HEAD + BODY + f"sources:\n  aft: {{file: {AFT}}}\n"
                  "parts:\n  elevator:\n    kind: foil\n    from: {source: aft}\n"
                  "    stations: elevator.stations.csv\n")


def _rows(path):
    lines = path.read_text().splitlines()
    assert lines[0] == "element,t"
    return [(name, float(t)) for name, t in (line.split(",") for line in lines[1:])]


def test_stations_writes_a_table_and_refuses_to_replace_one(tmp_path, capsys):
    top = tmp_path / "craft.yaml"
    top.write_text(STATIONS_CRAFT)
    table = tmp_path / "elevator.stations.csv"
    code, out, _ = run_all(capsys, "--json", "check", str(top))  # the loader names the command
    (entry,) = json.loads(out)["error"]["data"]["errors"]
    assert code == 2 and (entry["kind"], entry["line"]) == ("TableNotFound", 13)
    assert ("`hs stations <top file> elevator --count 7 --spacing cosine --elements "
            "<name>,<name>` (the elements of the part in the order of the span; the source file "
            "has AftStrut, AftElevatorStbd, AftElevatorPort (the mirror of AftElevatorStbd))"
            ) in entry["message"]
    code, out, err = run_all(capsys, "stations", str(top), "elevator", "--count", "4",
                             "--spacing", "cosine", "--elements", "AftElevatorPort,AftElevatorStbd")
    assert code == 0 and err == "" and out == f"{table}\n"
    expected = first_rows(read_foil(AFT), ["AftElevatorPort", "AftElevatorStbd"], 4, "cosine")
    rows = _rows(table)
    assert [name for name, _ in rows] == [name for name, _ in expected]
    assert all(abs(t - u) < 1e-6 for (_, t), (_, u) in zip(rows, expected, strict=True))
    vessel = hs.craft.load(top).vessel  # the craft loads with the table
    assert len(vessel.parts.elevator.sections) == len(expected)
    before = table.read_text()
    code, out, err = run_all(capsys, "--json", "stations", str(top), "elevator", "--count", "7",
                             "--spacing", "uniform", "--elements", "AftElevatorStbd")
    error = json.loads(out)["error"]
    assert code == 2 and error["kind"] == "InvalidCraft" and "does not replace" in error["message"]
    assert error["data"]["errors"][0]["line"] == 13 and table.read_text() == before


def test_stations_takes_the_one_element_of_a_file_or_lists_the_elements(tmp_path, capsys):
    top = tmp_path / "craft.yaml"
    top.write_text(STATIONS_CRAFT)
    code, _, err = run_all(capsys, "stations", str(top), "elevator", "--count", "3",
                           "--spacing", "uniform")
    assert code == 2 and err == (
        f"{top}:8: sources.aft.file: the source file has 3 element names: AftStrut, "
        "AftElevatorStbd, AftElevatorPort (the mirror of AftElevatorStbd). Give the elements of "
        "the part with --elements <name>,<name>, in the order of the span.\n")
    assert not (tmp_path / "elevator.stations.csv").exists()
    document = json.loads(AFT.read_text())
    document["Elements"] = [e for e in document["Elements"] if e["Name"] == "AftElevatorStbd"]
    document["iBearingElement"] = 0
    (tmp_path / "one.foil").write_text(json.dumps(document))
    top.write_text(STATIONS_CRAFT.replace(str(AFT), "one.foil"))
    code, out, _ = run_all(capsys, "--json", "check", str(top))
    message = json.loads(out)["error"]["data"]["errors"][0]["message"]
    assert code == 2 and "`hs stations <top file> elevator --count 7 --spacing cosine` " in message
    assert "--elements" not in message
    code, out, _ = run_all(capsys, "--json", "stations", str(top), "elevator", "--count", "3",
                           "--spacing", "uniform")
    table = tmp_path / "elevator.stations.csv"
    assert code == 0 and json.loads(out) == {"file": str(table), "rows": 3}
    assert _rows(table) == [("AftElevatorStbd", 0.0), ("AftElevatorStbd", 0.5),
                            ("AftElevatorStbd", 1.0)]


def test_stations_names_an_element_that_the_file_does_not_have(tmp_path, capsys):
    top = tmp_path / "craft.yaml"
    top.write_text(STATIONS_CRAFT)
    code, out, _ = run_all(capsys, "--json", "stations", str(top), "elevator", "--count", "3",
                           "--spacing", "uniform", "--elements", "AftElevatorPort,AftElevatorStbb")
    (entry,) = json.loads(out)["error"]["data"]["errors"]
    assert code == 2 and (entry["file"], entry["line"]) == (str(top), 8)
    assert entry["nearest"] == "AftElevatorStbd"
    assert entry["message"] == (
        "sources.aft.file: --elements: the source file has no element 'AftElevatorStbb'. Did you "
        "mean AftElevatorStbd? Its element names are AftStrut, AftElevatorStbd, AftElevatorPort "
        "(the mirror of AftElevatorStbd).")
    code, _, err = run_all(capsys, "stations", str(top), "elevator", "--count", "1",
                           "--spacing", "uniform", "--elements", "AftElevatorStbd")
    assert code == 2 and "--count 1: give 2 or more" in err
    assert not (tmp_path / "elevator.stations.csv").exists()


def test_stations_of_two_parts_with_no_table(tmp_path, capsys):
    top = tmp_path / "craft.yaml"
    second = ("  outer:\n    kind: foil\n    from: {source: aft}\n"
              "    stations: outer.stations.csv\n")
    top.write_text(STATIONS_CRAFT + second.replace("kind:", "kindd:"))
    code, _, err = run_all(capsys, "stations", str(top), "elevator", "--count", "3",
                           "--spacing", "uniform", "--elements", "AftElevatorStbd")
    assert code == 2 and err.startswith(f"{top}:15: parts.outer.kindd: ")  # a wrong key stops it
    top.write_text(STATIONS_CRAFT + second)
    for part in ("elevator", "outer"):
        code, out, _ = run_all(capsys, "stations", str(top), part, "--count", "3",
                               "--spacing", "uniform", "--elements", "AftElevatorStbd")
        assert code == 0 and out == f"{tmp_path / f'{part}.stations.csv'}\n"
    vessel = hs.craft.load(top).vessel
    assert len(vessel.parts.elevator.sections) == len(vessel.parts.outer.sections) == 3


def test_stations_stops_at_a_missing_table_of_a_typed_part(tmp_path, capsys):
    top = tmp_path / "craft.yaml"
    top.write_text(STATIONS_CRAFT + "  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n")
    code, out, _ = run_all(capsys, "--json", "stations", str(top), "elevator", "--count", "3",
                           "--spacing", "uniform", "--elements", "AftElevatorStbd")
    (entry,) = json.loads(out)["error"]["data"]["errors"]
    assert code == 2 and (entry["kind"], entry["path"]) == (
        "TableNotFound", ["parts", "rudder", "stations"])
    assert not (tmp_path / "elevator.stations.csv").exists()


def test_stations_help_says_what_the_count_is(capsys):
    code, out, _ = run_all(capsys, "stations", "--help")
    assert code == 0 and "on each element" in out and "listed one time" in " ".join(out.split())


def test_stations_refuses_a_part_with_no_source_and_a_step_part(tmp_path, capsys):
    top = _copy(REFERENCE, tmp_path) / "reference.yaml"
    code, _, err = run_all(capsys, "stations", str(top), "rudder", "--count", "3",
                           "--spacing", "uniform")
    assert code == 2 and "rudder" in err and "from" in err
    code, _, err = run_all(capsys, "stations", str(top), "ruder", "--count", "3",
                           "--spacing", "uniform")
    assert code == 2 and "rudder" in err
    craft = tmp_path / "step.yaml"
    craft.write_text(HEAD + BODY + "sources:\n  cad: {file: wing.step, unit: mm}\nparts:\n"
                     "  wing:\n    kind: foil\n    from: {source: cad, solid: {volume_m3: 1}}\n"
                     "    stations: wing.stations.csv\n")
    code, _, err = run_all(capsys, "stations", str(craft), "wing", "--count", "3",
                           "--spacing", "uniform")
    assert code == 2 and "station_m" in err and "hs cad solids" in err
    assert not (tmp_path / "wing.stations.csv").exists()


def test_stations_of_a_part_of_a_mirrored_piece_writes_the_table_of_the_piece(tmp_path, capsys):
    (tmp_path / "piece.yaml").write_text(HEAD + f"sources:\n  aft: {{file: {AFT}}}\n"
                                         "parts:\n  elevator:\n    kind: foil\n"
                                         "    from: {source: aft}\n"
                                         "    stations: tables/elevator.csv\n")
    (tmp_path / "tables").mkdir()
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + "use:\n  aft:\n    file: piece.yaml\n    at_m: [0, 1, 0]\n"
                   "    mirror: true\n")
    code, out, _ = run_all(capsys, "stations", str(top), "elevator_port", "--count", "3",
                           "--spacing", "uniform", "--elements", "AftElevatorStbd")
    assert code == 0 and out == f"{tmp_path / 'tables' / 'elevator.csv'}\n"


def test_schema_is_valid_json(capsys):
    code, out, _ = run_all(capsys, "schema")
    assert code == 0 and json.loads(out) == json_schema()
    code, out, _ = run_all(capsys, "--json", "schema", "--piece")
    assert code == 0 and json.loads(out) == piece_schema()
    assert "use" in json.loads(run_all(capsys, "schema")[1])["properties"]
    assert "use" not in json.loads(out)["properties"]


def test_mesh_of_a_top_file_writes_the_paraview_files(tmp_path, capsys):
    top = _copy(REFERENCE, tmp_path) / "reference.yaml"
    code, out, _ = run_all(capsys, "--json", "mesh", str(top), "--out", str(tmp_path / "vtk"))
    assert code == 0 and (tmp_path / "vtk" / "lattice_front_foil.vtp").exists()
    assert str(tmp_path / "vtk" / "lattice_front_foil.vtp") in json.loads(out)["files"]
    twin = _copy(TWIN, tmp_path) / "twin.yaml"
    code, _, err = run_all(capsys, "mesh", str(twin), "--out", str(tmp_path / "none"))
    assert code == 2 and "mesh:" in err and "dt_s" in err and "reference_speed_ms" in err
    assert "speed_range_ms" in err and not (tmp_path / "none").exists()


@pytest.mark.parametrize("command", [["check"], ["describe"], ["mesh"], ["project", "types"]])
def test_the_help_names_a_folder_or_a_top_file(command, capsys):
    assert main([*command, "--help"]) == 0
    out = capsys.readouterr().out
    assert "folder_or_top" in out and "a project folder, or the top file of a craft" in out


REFERENCE_KEYS = """
axes:
  cad:                              # x forward, y to port, z up
    forward: +x
    starboard: -y
    down: -z
    origin_m: [0.85, 0.0, 0.0]

references:
  plate:
    file: plate.stl
    unit: mm
    axes: cad
"""
PLATE = """solid plate
  facet normal 0 0 1
    outer loop
      vertex 850 -100 -200
      vertex 860 -100 -200
      vertex 850 -110 -200
    endloop
  endfacet
  facet normal 0 0 1
    outer loop
      vertex 860 -100 -200
      vertex 860 -110 -200
      vertex 850 -110 -200
    endloop
  endfacet
endsolid plate
"""


def test_references_prints_each_reference_and_keeps_its_triangles(tmp_path, capsys, monkeypatch):
    folder = _copy(TWIN, tmp_path)
    top = folder / "twin.yaml"
    code, out, err = run_all(capsys, "references", str(top))
    note = "the craft has no reference (no references key in the top file)\n"
    assert (code, out, err) == (0, note, "")
    assert not (folder / "build").exists()
    top.write_text(top.read_text() + REFERENCE_KEYS)
    (folder / "plate.stl").write_text(PLATE)
    code, out, err = run_all(capsys, "references", str(top))
    assert code == 0 and err == ""
    assert out.splitlines() == [
        "reference plate", f"  file: {folder / 'plate.stl'}", "  unit: mm",
        "  deflection: none (a mesh file)", "  triangles: 2",
        "  box min (m): (0.0000, 0.1000, 0.2000)", "  box max (m): (0.0100, 0.1100, 0.2000)",
        "  groups: 1", "    plate  2"]
    assert (folder / "build" / ".gitignore").read_text() == "*\n"
    assert len(list((folder / "build" / "twin" / "kept" / "reference").glob("*.npz"))) == 1

    def no_read(*args, **kwargs):
        raise AssertionError("the file was read again")

    monkeypatch.setattr(stl, "read", no_read)
    code, out, _ = run_all(capsys, "--json", "references", str(top))
    found = json.loads(out)["references"]
    assert code == 0 and [(r["name"], r["triangles"], r["points"]) for r in found] == [
        ("plate", 2, 4)]
    assert found[0]["groups"] == [{"name": "plate", "first": 0, "count": 2, "faces": 0,
                                   "faces_with_no_triangles": 0, "faces_evaluated": 0}]
    assert found[0]["box_min_m"] == pytest.approx([0.0, 0.1, 0.2])


def test_references_of_a_wrong_file_is_an_error(tmp_path, capsys):
    folder = _copy(TWIN, tmp_path)
    top = folder / "twin.yaml"
    top.write_text(top.read_text() + REFERENCE_KEYS)
    (folder / "plate.stl").write_text(PLATE.replace("endsolid plate\n", ""))
    line = top.read_text().splitlines().index("    file: plate.stl") + 1
    code, out, err = run_all(capsys, "references", str(top))
    assert code == 2 and out == ""
    assert err.startswith(f"InvalidDefinition: {top}:{line}: references.plate.file: STL file "
                          f"{folder / 'plate.stl'}: the file is cut short")
    code, out, _ = run_all(capsys, "--json", "references", str(top))
    data = json.loads(out)["error"]["data"]
    assert code == 2 and (data["file"], data["line"]) == (str(top), line)
    assert data["path"] == ["references", "plate", "file"]
    assert data["reference_file"] == str(folder / "plate.stl")
    code, _, err = run_all(capsys, "references", str(folder))
    assert code == 2 and "takes a top file" in err


# hs distance: the built parts against the references (design 7.4)

GUIDE_CRAFT = ROOT / "tests" / "craft" / "data" / "guide"


def _cat(tmp_path):
    """A copy of the catamaran of the guide at its place under `tmp_path`, with a link to
    `vessels/` (its aft piece reads a .foil file there)."""
    folder = tmp_path / GUIDE_CRAFT.relative_to(ROOT)
    shutil.copytree(GUIDE_CRAFT, folder, ignore=shutil.ignore_patterns("build", "__pycache__"))
    (tmp_path / "vessels").symlink_to(ROOT / "vessels")
    return folder / "cat.yaml"


def _mm(value_m):
    return f"{value_m * 1000.0:.3f}"


def test_distance_prints_a_row_for_each_part(tmp_path, capsys, monkeypatch):
    top = _cat(tmp_path)
    craft = hs.craft.load(top)
    assert craft.plan is not None
    found = hs.craft.distances(craft, hs.mesh(craft.vessel, craft.plan), tolerance_m=1e-3)
    hashed = []
    original = reader.file_hash

    def counted(path):
        hashed.append(path)
        return original(path)

    monkeypatch.setattr(reader, "file_hash", counted)
    code, out, err = run_all(capsys, "distance", str(top))
    assert len(hashed) == 1                                    # one hash of the reference
    assert code == 0 and err == ""
    lines = out.splitlines()
    assert lines[0] == f"vessel {craft.vessel.name} ({craft.vessel.id})"
    assert "tolerance 1 mm (the default; --tolerance-mm)" in out
    rows = {line.split()[0]: line.split() for line in lines
            if line.split() and line.split()[0] in found}
    assert set(rows) == set(found)
    _, s = found["front_foil"]
    assert s.measured and s.p95_m is not None and s.max_m is not None and s.within is not None
    assert rows["front_foil"][1:6] == [str(s.points), _mm(s.mean_m), _mm(s.p95_m),
                                       _mm(s.max_m), f"{s.within * 100.0:.1f}"]
    assert "planform: a mesh file (STL): its triangles are the surface" in out
    assert "references (a difference under this value can come from the triangles):" in out
    assert ("no cap: match names the groups of each part measured, so each point is in the "
            "numbers") in out
    code, out, _ = run_all(capsys, "--json", "distance", str(top), "--tolerance-mm", "0.5")
    document = json.loads(out)
    assert code == 0 and document["tolerance_m"] == 0.5e-3 and document["cap_m"] is None
    parts = {row["part"]: row for row in document["parts"]}
    assert set(parts) == set(found)
    assert parts["front_foil"]["against"] == ["planform: front_foil_planform"]
    assert parts["front_foil"]["nearest"] == [{"group": "front_foil_planform", "share": 1.0}]
    assert parts["rudder_stbd"]["measured"] is False
    # Ruling W26: the cap does not apply to a part whose groups match names.
    code, out, _ = run_all(capsys, "--json", "distance", str(top), "--tolerance-mm", "0.5",
                           "--cap-mm", "1")
    capped = {row["part"]: row for row in json.loads(out)["parts"]}
    assert code == 0 and capped["front_foil"] == parts["front_foil"]
    assert capped["front_foil"]["no_counterpart"] == 0
    assert document["references"] == [{"name": "planform", "file": str(top.parent / "planform.stl"),
                                       "deflection_m": None}]


def test_distance_of_a_part_that_is_not_measured_and_of_no_measured_reference(tmp_path, capsys):
    top = _cat(tmp_path)
    text = top.read_text()
    assert "      front_foil: [front_foil_planform]\n" in text
    top.write_text(text.replace("      front_foil: [front_foil_planform]\n",
                                "      front_foil: []\n"))
    code, out, err = run_all(capsys, "distance", str(top))
    assert code == 0 and err == ""
    (row,) = [line for line in out.splitlines() if line.startswith("front_foil ")]
    assert row.split()[1:] == ["not", "measured:", "an", "empty", "match", "list", "in",
                               "references.planform"]
    code, out, _ = run_all(capsys, "--json", "distance", str(top))
    (part,) = [row for row in json.loads(out)["parts"] if row["part"] == "front_foil"]
    assert part["measured"] is False and part["p95_m"] is None
    assert part["notes"] == ["an empty match list in references.planform"]
    top.write_text(text.replace("    axes: planform_cad\n",
                                "    axes: planform_cad\n    measure: false\n"))
    note = "the craft has no reference with measure: true: nothing is measured\n"
    assert run_all(capsys, "distance", str(top)) == (0, note, "")
    code, out, _ = run_all(capsys, "--json", "distance", str(top))
    assert code == 0 and json.loads(out) == {"parts": [], "note": note.strip()}
    code, _, err = run_all(capsys, "distance", str(top.parent))
    assert code == 2 and "takes a top file" in err
    code, _, err = run_all(capsys, "distance", str(top), "--tolerance-mm", "0")
    assert code == 2 and "--tolerance-mm" in err


def test_distance_of_a_part_that_match_does_not_limit_names_its_nearest_groups(tmp_path,
                                                                              capsys):
    # Ruling W25 (the pod case of the review): the strut is not a key of match, so it is
    # measured against all groups of the planform; its row names the group of the front foil
    # that holds its nearest triangles, and the cap applies to it.
    top = _cat(tmp_path)
    text = top.read_text()
    assert "      front_strut_stbd: []\n" in text
    top.write_text(text.replace("      front_strut_stbd: []\n", ""))
    code, out, err = run_all(capsys, "distance", str(top))
    assert code == 0 and err == ""
    (row,) = [line for line in out.splitlines() if line.startswith("front_strut_stbd ")]
    assert row.endswith("  planform: front_foil_planform 100 %")
    assert row.split()[1] == "80" and row.split()[6] == "320"  # the foot only: 320 over the cap
    assert ("no counterpart (a part that match does not limit): farther than 53.0 mm (5 % of the "
            "longest side of the box of the lofts; --cap-mm); not in the numbers") in out


def test_distance_of_a_craft_that_fails_a_gate(tmp_path, capsys):
    top = _cat(tmp_path)
    text = top.read_text()
    assert "  dt_s: 0.005\n" in text
    top.write_text(text.replace("  dt_s: 0.005\n", "  dt_s: 0.02\n"))
    code, out, err = run_all(capsys, "distance", str(top))
    assert code == 0 and err == ""
    assert any(line.startswith("gate failed: ") for line in out.splitlines())
    assert any(line.startswith("front_foil ") and "planform" in line for line in out.splitlines())
    code, out, _ = run_all(capsys, "--json", "distance", str(top))
    document = json.loads(out)
    assert code == 0 and document["gates"]["passed"] is False and document["gates"]["failed"]


def test_the_help_of_distance_says_it_is_a_measure(capsys):
    assert main(["distance", "--help"]) == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "exit code is 0" in out and "a measure, not a gate" in out


# hs pose: the motion of the joints as text (design 7.5)

def _pose(capsys, top, *sets):
    args = ["--json", "pose", str(top)]
    for item in sets:
        args += ["--set", item]
    code, out, err = run_all(capsys, *args)
    return code, json.loads(out), err


def _axis(doc, frame, name):
    return doc["frames"][frame]["axes"][name]


def test_pose_moves_one_servo_and_the_things_of_its_frames(tmp_path, capsys):
    import math

    from hydrosandbox.handles import Frame
    top = _copy(REFERENCE, tmp_path) / "reference.yaml"
    code, doc, err = _pose(capsys, top, "yaw=5deg")
    assert code == 0 and err == ""
    assert doc["angles"] == {"flap_port.angle": 0.0, "flap_stbd.angle": 0.0, "rake.angle": 0.0,
                             "yaw.angle": round(math.radians(5.0), 6)}
    assert doc["outside"] == [] and doc["gates"] == {"passed": True, "failed": []}
    assert doc["plan"]["display"] is False and doc["vessel"]["id"] == hs.reference_boat().id
    vessel = hs.craft.load(top).vessel
    angles = {vessel.parts.rake.angle: 0.0, vessel.parts.yaw.angle: math.radians(5.0)}
    placed = vessel.frames.pose(Frame("aft_yaw"), angles)
    assert doc["frames"]["aft_yaw"]["position_m"] == pytest.approx(placed.position_m, abs=1e-12)
    for k, name in enumerate("xyz"):
        assert _axis(doc, "aft_yaw", name) == pytest.approx(placed.rotation[:, k], abs=5e-5)
    assert _axis(doc, "aft_rake", "x") == [1.0, 0.0, 0.0]
    te = vessel.frames.motion(Frame("aft_yaw"), angles).apply([-0.93, 0.0, 0.45])   # rudder.last.te
    assert doc["points"]["rudder.last.te"] == pytest.approx(te, abs=5e-5)
    assert doc["points"]["rudder.last.te"][1] < -0.006                             # it moved
    assert sorted(doc["points"]) == sorted(
        f"{p}.{w}.{e}" for p in ("front_foil", "front_strut", "elevator", "rudder")
        for w in ("first", "last") for e in ("le", "te"))
    code, out, err = run_all(capsys, "pose", str(top), "--set", "yaw=0.08726646rad")
    lines = out.splitlines()
    assert code == 0 and err == ""
    assert "  yaw.angle         0.087266 rad    5.000 deg" in lines
    row = next(line for line in lines if line.startswith("  aft_yaw "))
    x = _axis(doc, "aft_yaw", "x")
    assert row.split()[1:4] == ["(-0.8300,", "0.0000,", "0.0000)"]
    assert f"({x[0]:.4f}, {x[1]:.4f}, {x[2]:.4f})" in row


def test_pose_with_no_set_is_the_pose_at_zero(tmp_path, capsys):
    top = _copy(REFERENCE, tmp_path) / "reference.yaml"
    code, doc, _ = _pose(capsys, top)
    assert code == 0 and set(doc["angles"].values()) == {0.0}
    assert all(doc["frames"][f]["axes"] == {"x": [1.0, 0.0, 0.0], "y": [0.0, 1.0, 0.0], "z": [0.0, 0.0, 1.0]}
               for f in doc["frames"])
    assert doc["points"]["rudder.first.le"] == [-0.85, 0.0, 0.0]


def test_pose_of_the_name_of_a_mirrored_servo_sets_both_copies(tmp_path, capsys):
    import math
    top = _copy(TWIN, tmp_path) / "twin.yaml"
    code, doc, err = _pose(capsys, top, "rake=3deg")
    assert code == 0 and err == ""
    rad = round(math.radians(3.0), 6)
    assert doc["angles"]["rake_stbd.angle"] == doc["angles"]["rake_port.angle"] == rad
    assert {k for k, v in doc["angles"].items() if v != 0.0} == {"rake_stbd.angle", "rake_port.angle"}
    # The rake axis +y gives (0, 1, 0) on the reflected copy (mirror_command symmetric): both
    # foil sets pitch the same way.
    assert _axis(doc, "rake_stbd", "x") == _axis(doc, "rake_port", "x") != [1.0, 0.0, 0.0]
    code, doc, _ = _pose(capsys, top, "rake=3deg", "rake_port=-1deg")         # a later --set wins
    assert doc["angles"]["rake_port.angle"] == round(math.radians(-1.0), 6)
    assert doc["angles"]["rake_stbd.angle"] == rad


def test_pose_of_an_antisymmetric_pair_turns_both_frames_one_way(tmp_path, capsys):
    top = _copy(TWIN, tmp_path) / "twin.yaml"
    code, doc, _ = _pose(capsys, top, "yaw=5deg")
    assert code == 0
    stbd, port = _axis(doc, "yaw_stbd", "x"), _axis(doc, "yaw_port", "x")
    assert stbd == port and stbd[1] > 0.08                          # both bows turn to starboard
    code, doc, _ = _pose(capsys, top, "yaw_stbd=5deg")
    assert _axis(doc, "yaw_port", "x") == [1.0, 0.0, 0.0] and _axis(doc, "yaw_stbd", "x") == stbd


def test_pose_of_a_craft_with_no_mesh_key_uses_the_display_plan(tmp_path, capsys):
    top = _copy(TWIN, tmp_path) / "twin.yaml"
    code, doc, _ = _pose(capsys, top, "rake=12deg")
    assert code == 0
    assert doc["plan"] == {"display": True, "dt_s": 0.005, "reference_speed_ms": 6.0, "speed_range_ms": [4.0, 10.0]}
    assert doc["outside"] == ["rake_stbd.angle", "rake_port.angle"]   # limits -10 to 10 deg
    code, out, _ = run_all(capsys, "pose", str(top), "--set", "rake=12deg")
    assert code == 0
    assert ("plan: display plan: the file has no mesh key (step 5 ms, reference speed 6 m/s, range 4 to 10 m/s)"
            in out.splitlines())
    assert "outside the servo limits (shown all the same): rake_stbd.angle, rake_port.angle" in out.splitlines()


def test_pose_of_a_craft_that_fails_a_gate_shows_it_and_names_the_gate(tmp_path, capsys):
    top = _copy(REFERENCE, tmp_path) / "reference.yaml"
    top.write_text(top.read_text().replace("dt_s: 0.005", "dt_s: 0.02"))
    craft = hs.craft.load(top)
    assert craft.plan is not None
    failed = [f"{r.name} on {r.part}" for r in hs.mesh_unchecked(craft.vessel, craft.plan).report.failed()]
    assert failed
    code, doc, _ = _pose(capsys, top, "yaw=5deg")
    assert code == 0 and doc["gates"] == {"passed": False, "failed": failed}
    assert doc["frames"]["aft_yaw"]["axes"]["x"][1] > 0.08
    code, out, _ = run_all(capsys, "pose", str(top))
    assert code == 0 and all(f"gate failed: {item}" in out.splitlines() for item in failed)


def test_pose_errors(tmp_path, capsys):
    top = _copy(TWIN, tmp_path) / "twin.yaml"
    code, out, err = run_all(capsys, "pose", str(top), "--set", "rake=5")
    assert code == 2 and out == "" and "rake=5" in err and "write deg or rad" in err
    for bad in ("rake", "rake=fivedeg", "=5deg"):
        code, _, err = run_all(capsys, "pose", str(top), "--set", bad)
        assert code == 2 and bad in err
    code, doc, _ = _pose(capsys, top, "rak=5deg")
    assert code == 2 and doc["error"]["kind"] == "UnknownKeys"
    assert "did you mean rake?" in doc["error"]["message"]
    code, _, err = run_all(capsys, "pose", str(top), "--set", "rudder_stbd=5deg")   # a part, not a servo
    assert code == 2 and "rudder_stbd" in err
    code, _, err = run_all(capsys, "pose", str(top.parent))
    assert code == 2 and "takes a top file" in err


def test_pose_prints_the_points_as_their_formulas_name_them(tmp_path, capsys):
    # Ruling W22: the reflected copy has its sections in reverse order; `rudder_port.first.le`
    # names the top of the port rudder (z 0.05), as a formula does, not its foot (z 0.45).
    top = _copy(TWIN, tmp_path) / "twin.yaml"
    code, doc, _ = _pose(capsys, top)
    assert code == 0
    assert doc["points"]["rudder_port.first.le"] == [-0.92, -0.6, 0.05]
    assert doc["points"]["rudder_stbd.first.le"] == [-0.92, 0.6, 0.05]
    assert doc["points"]["front_foil.first.le"][1] == 0.0               # symmetric: the centre row
    craft = hs.craft.load(top)
    assert doc["points"]["elevator_port.last.te"] == pytest.approx(
        hs.craft.points(craft)["elevator_port.last.te"], abs=5e-5)
    code, out, _ = run_all(capsys, "pose", str(top))
    row = next(line for line in out.splitlines() if line.startswith("  rudder_port.first.le "))
    assert row.endswith("(-0.9200, -0.6000, 0.0500)")
    assert "frames after the motion (body axes; position in m, the axes are unit vectors):" in out


def test_pose_of_a_flap_moves_its_trailing_edge_down_on_both_copies(tmp_path, capsys):
    import math
    top = _copy(TWIN, tmp_path) / "twin.yaml"
    code, doc, _ = _pose(capsys, top, "flap=10deg")
    assert code == 0 and doc["angles"]["flap_stbd.angle"] == doc["angles"]["flap_port.angle"] == round(math.radians(10), 6)
    assert sorted(doc["flaps"]) == ["elevator_port.flaps[0]", "elevator_stbd.flaps[0]"]
    stbd = doc["flaps"]["elevator_stbd.flaps[0]"]["trailing_edge_moved_m"]
    port = doc["flaps"]["elevator_port.flaps[0]"]["trailing_edge_moved_m"]
    assert stbd[2] > 0.0025 and port[2] == stbd[2] and port[1] == -stbd[1]   # down (+z), mirrored
    # The move of the mean of the trailing-edge nodes of the flap (on the trailing edge, not the
    # aft ring corners a quarter of a ring chord behind it), turned about the hinge line by hand.
    vessel = hs.craft.load(top).vessel
    picture = hs.export.scene(vessel, hs.mesh_unchecked(vessel, hs.export.display_plan(vessel)))
    flap = next(p for p in picture.parts if p.name == "elevator_stbd").flaps[0]
    axis = (flap.hinge_b - flap.hinge_a) / np.linalg.norm(flap.hinge_b - flap.hinge_a)
    k = np.array([[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]])
    turn = np.eye(3) + math.sin(math.radians(10)) * k + (1.0 - math.cos(math.radians(10))) * (k @ k)
    expected = ((flap.trailing_edge - flap.hinge_a) @ turn.T + flap.hinge_a - flap.trailing_edge).mean(axis=0)
    assert stbd == pytest.approx(expected, abs=5e-5)                      # 4 decimals of a metre
    assert doc["flaps"]["elevator_stbd.flaps[0]"]["signal"] == "flap_stbd.angle"
    code, doc, _ = _pose(capsys, top, "flap_port.angle=-10deg")          # the name of the signal
    assert list(doc["flaps"]) == ["elevator_port.flaps[0]"]
    assert doc["flaps"]["elevator_port.flaps[0]"]["trailing_edge_moved_m"][2] < -0.0025
    code, out, _ = run_all(capsys, "pose", str(top), "--set", "flap_stbd=10deg")
    line = next(line for line in out.splitlines() if line.startswith("flap "))
    assert line.startswith("flap elevator_stbd.flaps[0] (flap_stbd.angle 10.000 deg): the mean of its "
                           "trailing-edge nodes moved (")
    assert len([line for line in out.splitlines() if line.startswith("flap ")]) == 1


def test_pose_help_says_that_a_failed_gate_gives_0(capsys):
    assert main(["pose", "--help"]) == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "exit code is 0" in out and "hs check` is the gate" in out
    assert "flap_stbd.angle" in out


# hs export rhino: the built craft as a Rhino file (design 7.9)

PLANFORM_AXES = "file x forward, y port, z up; body origin at file (0, 0, 0) mm"
BODY_AXES = "body axes: x forward, y starboard, z down"


def _points(item):
    found = item.points()
    assert found is not None, item.name
    return found


def _rhino_file(path):
    opened = rhino.open_file(path, "test")
    return opened, list(opened.objects())


def test_export_rhino_writes_the_built_craft_in_the_axes_of_the_first_reference(tmp_path, capsys):
    top = _cat(tmp_path)
    folder = top.parent
    craft = hs.craft.load(top)
    code, out, err = run_all(capsys, "export", "rhino", str(top))
    file = folder / "build" / "cat" / "cat.3dm"
    assert code == 0 and err == ""
    opened, objects = _rhino_file(file)
    assert (folder / "build" / ".gitignore").read_text() == "*\n"
    assert out.splitlines() == [
        f"vessel cat ({craft.vessel.id})",
        f"file {file}",
        f"axes: {PLANFORM_AXES} (reference planform)",
        "unit: mm (reference planform)",
        f"layers {len(opened.layers)}, objects {len(objects)}",
    ]
    assert opened.unit == "mm" and len(opened.layers) == 1 + 7 + 1   # built, 7 parts, frames
    assert opened.texts["top_file"] == "cat.yaml" and opened.texts["vessel_id"] == craft.vessel.id
    le = _points(next(item for item in objects if item.name == "front_foil.first.le"))[0]
    np.testing.assert_allclose(le, [20.0, 0.0, -400.0], atol=1e-9)    # x_foil_m, z_foil_m in mm
    code, out, _ = run_all(capsys, "--json", "export", "rhino", str(top))
    document = json.loads(out)
    assert code == 0 and document["file"] == str(file)
    assert document["unit"] == "mm" and document["axes"] == PLANFORM_AXES
    assert (document["layers"], document["objects"]) == (len(opened.layers), len(objects))
    assert document["gates"] == {"passed": True, "failed": []}
    assert document["vessel"] == {"name": "cat", "id": craft.vessel.id}


def test_export_rhino_out_axes_and_unit(tmp_path, capsys):
    top = _cat(tmp_path)
    out_file = tmp_path / "new" / "cat_in_m.3dm"
    code, out, err = run_all(capsys, "export", "rhino", str(top), "--out", str(out_file),
                             "--axes", "planform_cad", "--unit", "m")
    assert code == 0 and err == ""
    assert f"file {out_file}" in out.splitlines()
    assert ("axes: file x forward, y port, z up; body origin at file (0, 0, 0) m (--axes "
            "planform_cad)") in out.splitlines()
    assert "unit: m (--unit)" in out.splitlines()
    opened, objects = _rhino_file(out_file)
    assert opened.unit == "m"
    le = _points(next(item for item in objects if item.name == "front_foil.first.le"))[0]
    np.testing.assert_allclose(le, [0.02, 0.0, -0.4], atol=1e-12)
    assert not (top.parent / "build").exists()
    code, out, err = run_all(capsys, "export", "rhino", str(top), "--axes", "planfrom_cad")
    assert code == 2 and out == ""
    assert err.startswith("UnknownKeys: --axes planfrom_cad: ") and "did you mean planform_cad?" in err
    code, out, _ = run_all(capsys, "--json", "export", "rhino", str(top), "--axes", "planfrom_cad")
    data = json.loads(out)["error"]["data"]
    assert code == 2 and (data["field"], data["nearest"], data["file"]) == (
        "--axes", "planform_cad", str(top))
    code, out, err = run_all(capsys, "export", "rhino", str(top), "--out", str(tmp_path / "a.txt"))
    assert code == 2 and out == "" and not (tmp_path / "a.txt").exists()
    assert err.startswith("InvalidDefinition: --out ") and "a Rhino file ends with .3dm" in err
    code, _, err = run_all(capsys, "export", "rhino", str(top), "--unit", "cm")
    assert code == 2 and "invalid choice: 'cm'" in err
    code, _, err = run_all(capsys, "export", "rhino", str(top.parent))
    assert code == 2 and "takes a top file" in err
    code, _, err = run_all(capsys, "export")
    assert code == 2 and "tool" in err


def test_export_rhino_does_not_replace_a_file_that_the_craft_reads(tmp_path, capsys):
    # A Rhino reference beside the top file: --out on it (by another spelling of the path) is
    # refused before any write, and the error names the key that reads the file.
    import hashlib
    top = _cat(tmp_path)
    model = top.parent / "model.3dm"
    code, _, _ = run_all(capsys, "export", "rhino", str(top), "--out", str(model))
    assert code == 0
    top.write_text(top.read_text() + "  model:\n    file: model.3dm\n    unit: m\n"
                   "    axes: planform_cad\n    measure: false\n")
    before = hashlib.sha256(model.read_bytes()).hexdigest()
    other = top.parent / "build" / ".." / "model.3dm"
    code, out, err = run_all(capsys, "export", "rhino", str(top), "--out", str(other))
    assert code == 2 and out == ""
    assert err.startswith(f"InvalidDefinition: --out {other}: the craft reads this file "
                          "(references.model.file")
    assert hashlib.sha256(model.read_bytes()).hexdigest() == before
    code, out, _ = run_all(capsys, "--json", "export", "rhino", str(top), "--out", str(model))
    data = json.loads(out)["error"]["data"]
    assert code == 2 and (data["field"], data["key"]) == ("--out", "references.model.file")
    assert hashlib.sha256(model.read_bytes()).hexdigest() == before


def test_export_rhino_of_a_craft_with_no_reference_is_in_body_axes_and_metres(tmp_path, capsys):
    top = _copy(TWIN, tmp_path) / "twin.yaml"
    code, out, err = run_all(capsys, "export", "rhino", str(top))
    assert code == 0 and err == ""
    lines = out.splitlines()
    assert lines[1] == ("plan: display plan: the file has no mesh key (step 5 ms, reference "
                        "speed 6 m/s, range 4 to 10 m/s)")
    assert lines[-4:-1] == [
        f"axes: {BODY_AXES} (the craft has no reference)",
        "unit: m (the craft has no reference)",
        ("note: to lay the file on a CAD model, add an axes map and a references entry to the "
        "top file")]
    opened, objects = _rhino_file(top.parent / "build" / "twin" / "twin.3dm")
    assert opened.unit == "m" and opened.texts["axes"] == BODY_AXES
    craft = hs.craft.load(top)
    le = _points(next(item for item in objects if item.name == "rudder_port.first.le"))[0]
    np.testing.assert_array_equal(le, hs.craft.points(craft)["rudder_port.first.le"])
    code, out, _ = run_all(capsys, "export", "rhino", str(top), "--unit", "mm")
    assert code == 0 and "unit: mm (--unit)" in out.splitlines()
    opened, objects = _rhino_file(top.parent / "build" / "twin" / "twin.3dm")
    assert opened.unit == "mm"
    le = _points(next(item for item in objects if item.name == "rudder_port.first.le"))[0]
    np.testing.assert_allclose(le, hs.craft.points(craft)["rudder_port.first.le"] * 1000.0,
                               rtol=1e-15)


def test_export_rhino_of_a_craft_that_fails_a_gate_names_the_gate(tmp_path, capsys):
    top = _copy(REFERENCE, tmp_path) / "reference.yaml"
    top.write_text(top.read_text().replace("dt_s: 0.005", "dt_s: 0.02"))
    craft = hs.craft.load(top)
    assert craft.plan is not None
    failed = [f"{r.name} on {r.part}" for r in
              hs.mesh_unchecked(craft.vessel, craft.plan).report.failed()]
    assert failed
    code, out, err = run_all(capsys, "export", "rhino", str(top))
    assert code == 0 and err == ""
    assert out.splitlines()[1:1 + len(failed)] == [f"gate failed: {item}" for item in failed]
    assert (top.parent / "build" / "reference" / "reference.3dm").is_file()


# An option after the top file (ruling W27): a person types `hs distance cat.yaml --cap-mm 1`.

AFTER_THE_FILE = {
    "references": (["references"], ["--json"]),
    "distance": (["distance"], ["--tolerance-mm", "0.5", "--cap-mm", "1", "--json"]),
    "pose": (["pose"], ["--set", "rake=-2deg", "--set", "front_flap_stbd=5deg", "--json"]),
    "export rhino": (["export", "rhino"], ["--out", "OUT", "--axes", "planform_cad",
                                           "--unit", "mm", "--json"]),
    "check": (["check"], ["--json"]),
}


@pytest.mark.parametrize("command", AFTER_THE_FILE)
def test_each_option_after_the_top_file_does_what_it_does_before_it(command, tmp_path, capsys):
    top = _cat(tmp_path)
    words, options = AFTER_THE_FILE[command]
    options = [str(tmp_path / "cat_mm.3dm") if each == "OUT" else each for each in options]
    before = run_all(capsys, *words, *options, str(top))
    after = run_all(capsys, *words, str(top), *options)
    assert before[0] == 0 and before[2] == "" and json.loads(before[1])
    assert after == before


TWO_MAPS = """
axes:
  cad:                              # the CAD model in mm
    forward: +x
    starboard: -y
    down: -z
    origin_m: [0.85, 0.0, 0.0]
  hull_frame:                       # the hull STL in m
    forward: +x
    starboard: -y
    down: -z
    origin_m: [0.85, 0.0, 0.135]
  spare:                            # no reference uses it
    forward: +x
    starboard: +y
    down: +z
    origin_m: [0.0, 0.0, 0.0]

references:
  plate:
    file: plate.stl
    unit: mm
    axes: cad
  hull:
    file: hull.stl
    unit: m
    axes: hull_frame
"""


def test_export_rhino_axes_takes_the_unit_of_the_reference_that_uses_the_map(tmp_path, capsys):
    top = _copy(TWIN, tmp_path) / "twin.yaml"
    top.write_text(top.read_text() + TWO_MAPS)
    (top.parent / "plate.stl").write_text(PLATE)
    (top.parent / "hull.stl").write_text(PLATE)
    out_file = top.parent / "build" / "twin" / "twin.3dm"
    cases = [
        ((), "mm", ("axes: file x forward, y port, z up; body origin at file (850, 0, 0) mm "
                   "(reference plate)"), "unit: mm (reference plate)"),
        (("--axes", "hull_frame"), "m",
         ("axes: file x forward, y port, z up; body origin at file (0.85, 0, 0.135) m "
         "(--axes hull_frame)"), "unit: m (reference hull, which uses the axes map hull_frame)"),
        (("--axes", "spare"), "m",
         ("axes: file x forward, y starboard, z down; body origin at file (0, 0, 0) m "
         "(--axes spare)"), "unit: m (no reference uses the axes map spare)"),
        (("--axes", "hull_frame", "--unit", "mm"), "mm",
         ("axes: file x forward, y port, z up; body origin at file (850, 0, 135) mm "
         "(--axes hull_frame)"), "unit: mm (--unit)"),
    ]
    for options, unit, axes_line, unit_line in cases:
        code, out, err = run_all(capsys, "export", "rhino", str(top), *options)
        assert (code, err) == (0, ""), options
        lines = out.splitlines()
        assert lines[-3:-1] == [axes_line, unit_line], options
        assert rhino.open_file(out_file, "test").unit == unit
    code, out, _ = run_all(capsys, "export", "rhino", str(top), "--axes", "body")
    assert ("axes: body axes: x forward, y starboard, z down (--axes body)" in out.splitlines()
            and "unit: m (no reference uses the axes map body)" in out.splitlines())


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
