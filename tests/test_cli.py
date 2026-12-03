# tests/test_cli.py
import json
import os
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


# The commands on a project folder: the help names the folder

@pytest.mark.parametrize("command", [["check"], ["describe"], ["mesh"]])
def test_the_help_names_a_project_folder(command, capsys):
    assert main([*command, "--help"]) == 0
    out = capsys.readouterr().out
    assert "folder" in out and "folder_or_top" not in out
    assert "a project folder (it holds craft.json and solve.json)" in " ".join(out.split())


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
