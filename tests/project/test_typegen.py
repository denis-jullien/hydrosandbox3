# tests/project/test_typegen.py
import hydrosandbox as hs
from hydrosandbox.project.typegen import typed_module


def test_generated_module_loads_a_typed_vessel(tmp_path):
    v = hs.reference_boat()
    project = hs.Project(v, hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))
    project.save(tmp_path)
    source = typed_module(project, folder=str(tmp_path))
    assert "class ReferenceParts(NamedTuple):" in source
    assert "    front_foil: hs.Foil" in source and "    motor: hs.Shaft" in source
    scope: dict[str, object] = {}
    exec(compile(source, "generated.py", "exec"), scope)  # noqa: S102
    loaded = scope["load"]()                      # type: ignore[operator]
    assert isinstance(loaded.parts.front_foil, hs.Foil) and loaded.id == v.id


# Tests added after the brief: each ruling of task 12.

import json
import subprocess
import sys
from collections import namedtuple
from pathlib import Path
from typing import Any, NamedTuple, cast, get_args

import pytest

from hydrosandbox.definition.parts import Part
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.project.typegen import class_name, load_typed


def _project(vessel=None):
    v = hs.reference_boat() if vessel is None else vessel
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    return hs.Project(v, plan)


def _module(source: str) -> dict[str, Any]:
    scope: dict[str, Any] = {}
    exec(compile(source, "generated.py", "exec"), scope)  # noqa: S102
    return scope


def _every_part_vessel():
    """A vessel with one part of each of the 9 part types."""
    ref = hs.reference_boat()
    p = ref.parts
    pod = hs.Pod("pod", nose_m=(0.2, 0.0, 0.0), stations=((0.0, 0.0), (0.05, 0.02), (0.3, 0.0)))
    ballast = hs.PointMass("ballast", mass_kg=3.0, position_m=(0.1, 0.0, 0.0))
    radar = hs.HeightRadar("radar", position_m=(0.5, 0.0, 0.0))
    shape = namedtuple("EveryPart", [*ref.fields(), "pod", "ballast", "radar"])
    return hs.Vessel("every part", shape(*p, pod, ballast, radar), frames=ref.frames)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("reference", "ReferenceParts"),
        ("mini_poc 2", "MiniPoc2Parts"),
        ("MiniPoc", "MiniPocParts"),
        ("fast-boat v3", "FastBoatV3Parts"),
        ("2boat", "Vessel2boatParts"),
        ("9", "Vessel9Parts"),
        ("__", "VesselParts"),
        ("bateau à foil", "BateauÀFoilParts"),
    ],
)
def test_class_name_is_the_vessel_name_in_camel_case(name, expected):
    assert class_name(name) == expected
    assert expected.isidentifier()


def test_class_name_in_the_source_follows_the_vessel_name(tmp_path):
    ref = hs.reference_boat()
    v = hs.Vessel("mini_poc 2", ref.parts, frames=ref.frames)
    source = typed_module(_project(v), folder=str(tmp_path))
    assert "class MiniPoc2Parts(NamedTuple):" in source
    assert "def load(folder: str | Path = " in source and ") -> hs.Vessel[MiniPoc2Parts]:" in source


def test_vessel_accepts_a_frozen_tree():
    ref = hs.reference_boat()
    assert ref.frames.frozen
    again = hs.Vessel(ref.name, ref.parts, frames=ref.frames)
    assert again.frames is ref.frames and again.id == ref.id


def test_source_has_the_docstring_imports_class_and_load(tmp_path):
    project = _project()
    source = typed_module(project, folder=str(tmp_path))
    first = source.splitlines()[0]
    assert first.startswith('"""') and "generated" in first.lower()
    head = source.split('"""')[1]
    assert project.vessel.id in head and "hs project types" in head
    for line in (
        "from pathlib import Path",
        "from typing import NamedTuple",
        "import hydrosandbox as hs",
        "from hydrosandbox.project.typegen import load_typed",
        f"def load(folder: str | Path = {str(tmp_path)!r}) -> hs.Vessel[ReferenceParts]:",
        "    return load_typed(folder, ReferenceParts)",
    ):
        assert line in source.splitlines()
    fields = [line.split(":")[0].strip() for line in source.splitlines() if line.startswith("    ")
              and ": hs." in line and not line.startswith("    return")]
    assert fields == list(project.vessel.fields())


def test_default_folder_is_the_current_folder():
    source = typed_module(_project())
    assert "def load(folder: str | Path = '.') -> hs.Vessel[ReferenceParts]:" in source


def test_every_part_type_has_its_hs_name_in_the_source(tmp_path):
    v = _every_part_vessel()
    project = _project(v)
    project.save(tmp_path)
    source = typed_module(project, folder=str(tmp_path))
    for kind in get_args(Part):
        assert getattr(hs, kind.__name__) is kind
    for field, part in zip(v.fields(), v.parts, strict=True):
        assert f"    {field}: hs.{type(part).__name__}" in source
    assert {type(part) for part in v.parts} == set(get_args(Part))
    loaded = _module(source)["load"]()
    assert [type(part) for part in loaded.parts] == [type(part) for part in v.parts]
    assert loaded.id == v.id


def test_load_gives_an_instance_of_the_generated_class(tmp_path):
    project = _project()
    project.save(tmp_path)
    scope = _module(typed_module(project, folder=str(tmp_path)))
    loaded = scope["load"]()
    assert type(loaded.parts) is scope["ReferenceParts"]
    assert loaded.fields() == project.vessel.fields()
    assert loaded.frames.frozen and loaded.id == project.vessel.id
    by_path = scope["load"](Path(tmp_path))
    assert by_path.id == project.vessel.id


def test_folder_with_a_quote_and_a_backslash(tmp_path):
    folder = tmp_path / "it's a \\ \"folder\""
    project = _project()
    project.save(folder)
    source = typed_module(project, folder=str(folder))
    loaded = _module(source)["load"]()
    assert loaded.id == project.vessel.id


# Mismatch between the document and the class


class _Missing(NamedTuple):  # no field prop
    body: hs.RigidBody
    front_foil: hs.Foil
    front_strut: hs.Strut
    elevator: hs.Foil
    rudder: hs.Strut
    flap_port: hs.Servo
    flap_stbd: hs.Servo
    rake: hs.Servo
    yaw: hs.Servo
    motor: hs.Shaft


class _Extra(NamedTuple):  # a field ballast in addition
    body: hs.RigidBody
    front_foil: hs.Foil
    front_strut: hs.Strut
    elevator: hs.Foil
    rudder: hs.Strut
    flap_port: hs.Servo
    flap_stbd: hs.Servo
    rake: hs.Servo
    yaw: hs.Servo
    motor: hs.Shaft
    prop: hs.Propeller
    ballast: hs.PointMass


class _Renamed(NamedTuple):  # front_foil is main_foil
    body: hs.RigidBody
    main_foil: hs.Foil
    front_strut: hs.Strut
    elevator: hs.Foil
    rudder: hs.Strut
    flap_port: hs.Servo
    flap_stbd: hs.Servo
    rake: hs.Servo
    yaw: hs.Servo
    motor: hs.Shaft
    prop: hs.Propeller


class _Reordered(NamedTuple):  # elevator before front_strut
    body: hs.RigidBody
    front_foil: hs.Foil
    elevator: hs.Foil
    front_strut: hs.Strut
    rudder: hs.Strut
    flap_port: hs.Servo
    flap_stbd: hs.Servo
    rake: hs.Servo
    yaw: hs.Servo
    motor: hs.Shaft
    prop: hs.Propeller


class _OtherType(NamedTuple):  # rudder is a Foil
    body: hs.RigidBody
    front_foil: hs.Foil
    front_strut: hs.Strut
    elevator: hs.Foil
    rudder: hs.Foil
    flap_port: hs.Servo
    flap_stbd: hs.Servo
    rake: hs.Servo
    yaw: hs.Servo
    motor: hs.Shaft
    prop: hs.Propeller


@pytest.mark.parametrize(
    ("parts_class", "key", "value", "text"),
    [
        (_Missing, "added", ["prop"], "prop"),
        (_Extra, "removed", ["ballast"], "ballast"),
        (_Renamed, "added", ["front_foil"], "front_foil"),
        (_Renamed, "removed", ["main_foil"], "main_foil"),
        (_Reordered, "reordered", True, "order"),
        (_OtherType, "types", {"rudder": {"class": "Foil", "document": "Strut"}}, "rudder"),
    ],
)
def test_load_refuses_a_class_that_does_not_match(tmp_path, parts_class, key, value, text):
    project = _project()
    project.save(tmp_path)
    with pytest.raises(InvalidDefinition) as caught:
        load_typed(tmp_path, parts_class)
    error = caught.value
    assert error.data[key] == value
    assert error.data["class"] == parts_class.__name__ and error.data["vessel"] == "reference"
    assert error.data["folder"] == str(tmp_path)
    assert error.data["document_fields"] == list(project.vessel.fields())
    assert error.data["class_fields"] == list(parts_class._fields)
    assert text in error.message and parts_class.__name__ in error.message
    assert f"hs project types {tmp_path}" in error.message
    assert error.data["command"] == f"hs project types {tmp_path}"


def test_load_of_an_old_generated_module_after_a_change_of_the_vessel(tmp_path):
    project = _project()
    project.save(tmp_path)
    scope = _module(typed_module(project, folder=str(tmp_path)))
    doc = json.loads((tmp_path / "vessel.json").read_text())
    doc["fields"][1] = "main_foil"
    (tmp_path / "vessel.json").write_text(json.dumps(doc))
    with pytest.raises(InvalidDefinition, match="hs project types") as caught:
        scope["load"]()
    assert caught.value.data["added"] == ["main_foil"]
    assert caught.value.data["removed"] == ["front_foil"]


def test_load_refuses_a_class_that_is_not_a_named_tuple(tmp_path):
    _project().save(tmp_path)
    with pytest.raises(InvalidDefinition, match="NamedTuple") as caught:
        load_typed(tmp_path, tuple)
    assert caught.value.data["class"] == "tuple"


def test_load_refuses_a_field_that_is_not_annotated_with_a_part_type(tmp_path):
    project = _project()
    project.save(tmp_path)
    shape = namedtuple("Untyped", project.vessel.fields())
    with pytest.raises(InvalidDefinition, match="body") as caught:
        load_typed(tmp_path, shape)
    types = caught.value.data["types"]
    assert isinstance(types, dict) and types["body"] == {"class": None, "document": "RigidBody"}


def test_load_refuses_annotations_that_do_not_evaluate(tmp_path):
    project = _project()
    project.save(tmp_path)
    fields = [(field, "NoSuchPart") for field in project.vessel.fields()]
    shape = cast(Any, NamedTuple)("Broken", fields)  # a forward name that does not exist
    with pytest.raises(InvalidDefinition, match="do not evaluate.*hs project types") as caught:
        load_typed(tmp_path, shape)
    assert caught.value.data["class"] == "Broken"


# The generated file passes the lint and the strict type check on its own


def _write_generated(tmp_path: Path) -> Path:
    project = _project()
    project.save(tmp_path / "boat")
    source = typed_module(project, folder=str(tmp_path / "boat"))
    path = tmp_path / "check" / "reference_parts.py"
    path.parent.mkdir()
    path.write_text(source)
    return path


def test_generated_file_passes_ruff(tmp_path):
    path = _write_generated(tmp_path)
    # The default rules of ruff, then more rules (no line length: the folder can be long).
    for rules in ([], ["--extend-select", "E,F,W,I,UP,B,N", "--ignore", "E501"]):
        out = subprocess.run(
            [sys.executable, "-m", "ruff", "check", "--isolated", *rules, str(path)],
            capture_output=True, text=True, check=False,
        )
        assert out.returncode == 0, out.stdout + out.stderr


def test_generated_file_passes_basedpyright_strict(tmp_path):
    path = _write_generated(tmp_path)
    path.with_name("use.py").write_text(
        "import hydrosandbox as hs\n"
        "from reference_parts import load\n\n"
        "foil: hs.Foil = load().parts.front_foil\n"
        "shaft: hs.Shaft = load().parts.motor\n"
        "wrong: hs.Strut = load().parts.front_foil\n"
    )
    config = {"typeCheckingMode": "strict", "pythonVersion": "3.14"}
    (path.parent / "pyrightconfig.json").write_text(json.dumps(config))
    out = subprocess.run(
        [sys.executable, "-m", "basedpyright", "--outputjson", "--pythonpath", sys.executable,
         "-p", str(path.parent / "pyrightconfig.json")],
        capture_output=True, text=True, check=False, cwd=path.parent, timeout=60,
    )
    report = json.loads(out.stdout)
    assert report["summary"]["filesAnalyzed"] == 2, report
    # One error only: the checker knows front_foil as hs.Foil, so the line `wrong` fails.
    found = [(Path(d["file"]).name, d["range"]["start"]["line"], d.get("rule"))
             for d in report["generalDiagnostics"]]
    assert found == [("use.py", 5, "reportAssignmentType")], report["generalDiagnostics"]


# Added in the fix wave: an annotation that names a missing attribute (review minor 20).

def test_load_refuses_an_annotation_with_a_missing_attribute(tmp_path):
    project = _project()
    project.save(tmp_path)
    fields = [(field, "hs.NoSuchPart") for field in project.vessel.fields()]
    shape = cast(Any, NamedTuple)("Stale", fields)
    shape.__module__ = __name__                          # `hs` is a name of this module
    with pytest.raises(InvalidDefinition, match="do not evaluate.*hs project types"):
        load_typed(tmp_path, shape)
