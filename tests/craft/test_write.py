# tests/craft/test_write.py
"""The build folder, the mesh key, the merged description, the changed sources (design 6, 7, 9
and 10).

Each test copies the craft into `tmp_path`: a write goes to `build/` next to the top file. The
checks compare with the Python way of the same craft (`hs.MeshPlan.for_vessel`,
`hs.Project.save`) or with values typed in the test.
"""

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.cli.project import REFERENCE_DT_S, REFERENCE_SPEED_MS, REFERENCE_SPEED_RANGE_MS
from hydrosandbox.craft.files import read_yaml
from hydrosandbox.craft.output import kept_folder, merged, merged_yaml, overrides
from hydrosandbox.errors import InvalidCraft, InvalidDefinition, MissingKeys

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / "vessels" / "reference"
TWIN = Path(__file__).resolve().parent / "data" / "twin"

HEAD = "header:\n  format: 1\n"
BODY = "body:\n  mass_kg: 70\n  cg_m: [0.0, 0.0, 0.0]\n  gyration_m: [0.5, 0.7, 0.7]\n"
MESH = "mesh:\n  dt_s: 0.005\n  reference_speed_ms: 6\n  speed_range_ms: [4, 10]\n"


def _copy(source: Path, tmp_path: Path) -> Path:
    folder = tmp_path / source.name
    shutil.copytree(source, folder)
    return folder


def _errors(error: pytest.ExceptionInfo[InvalidCraft]) -> list[dict[str, object]]:
    errors = error.value.data["errors"]
    assert isinstance(errors, list)
    return errors


def _files(folder: Path) -> set[str]:
    return {str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()}


# The mesh key


def test_the_mesh_key_of_the_reference_boat_gives_the_reference_plan():
    craft = hs.craft.load(REFERENCE / "reference.yaml")
    theirs = hs.MeshPlan.for_vessel(hs.reference_boat(), dt_s=REFERENCE_DT_S,
                                    reference_speed_ms=REFERENCE_SPEED_MS,
                                    speed_range_ms=REFERENCE_SPEED_RANGE_MS)
    assert craft.plan is not None and craft.plan.id == theirs.id
    assert craft.vessel.id == hs.reference_boat().id
    lines = (REFERENCE / "reference.yaml").read_text().splitlines()
    line = next(n for n, text in enumerate(lines, 1) if text.startswith("mesh:"))
    assert craft.plan.declared_at == f"{REFERENCE / 'reference.yaml'}:{line}"
    assert {plan.declared_at for _, plan in craft.plan.plans} == {craft.plan.declared_at}


def test_mesh_parts_replace_fields_of_the_plan_of_a_part(tmp_path):
    folder = _copy(TWIN, tmp_path)
    top = folder / "twin.yaml"
    top.write_text(top.read_text() + "\n" + MESH + "  parts:\n    elevator_port: {chordwise: 3, "
                   "tip_inset: 0.0}\n    front_foil: {least_strips: 20, max_ring_aspect: 3}\n")
    craft = hs.craft.load(top)
    theirs = hs.MeshPlan.for_vessel(craft.vessel, dt_s=0.005, reference_speed_ms=6.0,
                                    speed_range_ms=(4.0, 10.0))
    parts = craft.vessel.parts
    theirs = theirs.with_(parts.elevator_port, chordwise=3, tip_inset=0.0)
    theirs = theirs.with_(parts.front_foil, least_strips=20, max_ring_aspect=3.0)
    assert craft.plan is not None and craft.plan.id == theirs.id
    assert craft.plan.of(parts.elevator_stbd) == theirs.of(parts.elevator_stbd)
    site = craft.plan.of(parts.elevator_port).declared_at
    assert site == f"{top}:{len(top.read_text().splitlines()) - 1}"


def test_a_mesh_part_that_does_not_exist_names_the_nearest_part(tmp_path):
    folder = _copy(TWIN, tmp_path)
    top = folder / "twin.yaml"
    top.write_text(top.read_text() + "\n" + MESH + "  parts:\n    elevator_stb: {chordwise: 3}\n")
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert (entry["kind"], entry["nearest"]) == ("UnknownName", "elevator_stbd")


def test_a_mesh_part_that_is_not_a_foil_or_a_strut_is_refused(tmp_path):
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + "shafts:\n  motor: {time_constant_s: 0.1, limits_revps: [0, 100]}\n"
                   "parts:\n  prop:\n    kind: propeller\n    shaft: motor\n    diameter_m: 0.1\n"
                   "    position_m: [0, 0, 0]\n" + MESH + "  parts:\n    prop: {chordwise: 3}\n")
    with pytest.raises(InvalidCraft, match="foil or a strut") as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert (entry["path"], entry["line"]) == (["mesh", "parts", "prop"], 20)


def test_a_formula_in_the_mesh_key_and_a_count_that_is_not_whole(tmp_path):
    folder = _copy(TWIN, tmp_path)
    top = folder / "twin.yaml"
    text = top.read_text() + "\n" + MESH.replace("0.005", "1 / 200") + "  parts:\n"
    top.write_text(text + "    front_foil: {chordwise: 6 / 2}\n")
    craft = hs.craft.load(top)
    assert craft.plan is not None and craft.plan.dt_s == 1 / 200
    assert craft.plan.of(craft.vessel.parts.front_foil).chordwise == 3
    top.write_text(text + "    front_foil: {chordwise: 7 / 2}\n")
    with pytest.raises(InvalidCraft, match="whole number") as error:
        hs.craft.load(top)
    assert [e["path"] for e in _errors(error)] == [["mesh", "parts", "front_foil", "chordwise"]]
    top.write_text(text + "    front_foil: {tip_inset: 2 / 2}\n")
    with pytest.raises(InvalidDefinition, match="tip_inset") as geometry:
        hs.craft.load(top)
    assert geometry.value.data["path"] == ["mesh", "parts", "front_foil"]


# The build folder


def test_write_makes_a_project_folder_with_a_mesh_key(tmp_path):
    folder = _copy(REFERENCE, tmp_path)
    before = _files(folder)
    craft = hs.craft.load(folder / "reference.yaml")
    build = craft.write()
    assert build == folder / "build" / "reference"
    assert _files(folder) - before == {"build/.gitignore", *(f"build/reference/{name}" for name in (
        "vessel.json", "mesh_plan.json", "merged.yaml"))}
    project = hs.Project.load(build)
    assert project.vessel.id == craft.vessel.id
    assert craft.plan is not None and project.plan.id == craft.plan.id
    assert project.import_report is None and project.binding is None


def test_write_with_no_mesh_key_has_no_plan_file(tmp_path):
    folder = _copy(TWIN, tmp_path)
    craft = hs.craft.load(folder / "twin.yaml")
    assert craft.plan is None
    build = craft.write()
    assert sorted(p.name for p in build.iterdir()) == ["merged.yaml", "vessel.json"]
    with pytest.raises(MissingKeys, match="mesh_plan.json"):
        hs.Project.load(build)
    # The same document as `hs.Project.save` writes.
    plan = hs.MeshPlan.for_vessel(craft.vessel, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    hs.Project(craft.vessel, plan).save(tmp_path / "saved")
    assert (build / "vessel.json").read_text() == (tmp_path / "saved" / "vessel.json").read_text()


def test_write_removes_the_files_of_an_earlier_write_that_no_longer_apply(tmp_path):
    folder = _copy(REFERENCE, tmp_path)
    top = folder / "reference.yaml"
    (folder / "prop.csv").write_text("J,KT,KQ\n0.2,0.42,0.084\n0.4,0.35,0.07\n0.6,0.27,0.055\n"
                                     "0.8,0.18,0.04\n")
    text = top.read_text()
    top.write_text(text.replace("    position_m: [0.0, 0.0, 0.0]\n",
                                "    position_m: [0.0, 0.0, 0.0]\n    curve: prop.csv\n"))
    build = hs.craft.load(top).write()
    assert {"mesh_plan.json", "import_report.json"} <= {p.name for p in build.iterdir()}
    top.write_text(text[: text.index("\nmesh:")] + "\n")
    craft = hs.craft.load(top)
    assert craft.plan is None and craft.import_report is None
    assert sorted(p.name for p in craft.write().iterdir()) == ["merged.yaml", "vessel.json"]


def test_two_top_files_write_two_folders(tmp_path):
    folder = _copy(TWIN, tmp_path)
    twin = hs.craft.load(folder / "twin.yaml")
    narrow = hs.craft.load(folder / "twin_narrow.yaml")
    assert twin.write() == folder / "build" / "twin"
    assert narrow.write() == folder / "build" / "twin_narrow"
    assert twin.vessel.id != narrow.vessel.id
    for craft, name in ((twin, "twin"), (narrow, "twin_narrow")):
        document = json.loads((folder / "build" / name / "vessel.json").read_text())
        assert hs.from_document(document).id == craft.vessel.id
    assert {p.parts[1] for p in (q.relative_to(folder) for q in folder.rglob("*"))
            if p.parts[0] == "build" and len(p.parts) > 1} == {".gitignore", "twin", "twin_narrow"}


def test_the_build_folder_does_not_show_in_git_status(tmp_path):
    folder = _copy(TWIN, tmp_path)
    git = ["git", "-C", str(folder)]
    subprocess.run([*git, "init", "-q"], check=True)
    def untracked() -> set[str]:
        out = subprocess.run([*git, "status", "--porcelain", "--untracked-files=all"],
                             check=True, capture_output=True, text=True).stdout
        return {line[3:] for line in out.splitlines()}
    before = untracked()
    hs.craft.load(folder / "twin.yaml").write()
    hs.craft.load(folder / "twin_narrow.yaml").write()
    assert (folder / "build" / ".gitignore").read_text() == "*\n"
    assert (folder / "build" / "twin" / "vessel.json").is_file()
    assert untracked() == before and "twin.yaml" in before



def test_the_kept_folder_is_in_the_build_folder_and_git_ignores_it(tmp_path):
    top = tmp_path / "craft.yaml"
    assert kept_folder(top) == tmp_path / "build" / "craft" / "kept"
    assert (tmp_path / "build" / ".gitignore").read_text() == "*\n"
    assert not (tmp_path / "build" / "craft" / "kept").exists()  # the store makes it
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "build").write_text("a file")
    with pytest.raises(InvalidDefinition, match="is not a folder"):
        kept_folder(tmp_path / "other" / "craft.yaml")

# The merged description


_COMMENT = re.compile(r"^(\s*)(\S[^:]*):.*  # (?:.* )?(\S+):(\d+)$")


def test_merged_yaml_names_the_origin_of_each_value(tmp_path):
    folder = _copy(TWIN, tmp_path)
    craft = hs.craft.load(folder / "twin_narrow.yaml")
    text = (craft.write() / "merged.yaml").read_text()
    # It is YAML: it reads back as the merged top file and each placed piece.
    data, _ = read_yaml(craft.write() / "merged.yaml")
    piece, _ = read_yaml(folder / "aft.yaml")
    del piece["header"]
    assert data == {"craft": craft.description, "pieces": {"aft": piece}}
    lines = text.splitlines()
    assert "    beam_m: 1.0  # twin_narrow.yaml:7" in lines
    assert "    x_aft_m: -0.9  # twin.yaml:8" in lines
    # Each line of a key under `craft:` and `pieces:` names its origin, and that line of that
    # file has the key.
    body = lines[lines.index(next(x for x in lines if x.startswith("craft:"))) + 1:]
    keyed = [line for line in body if not line.startswith("pieces:")]
    assert keyed and all(_COMMENT.match(line) for line in keyed), [
        line for line in keyed if not _COMMENT.match(line)]
    for line in keyed:
        match = _COMMENT.match(line)
        assert match is not None
        key, file, number = match.group(2), match.group(3), int(match.group(4))
        assert key.strip('"') in (folder / file).read_text().splitlines()[number - 1], line


def test_merged_json_and_the_list_of_overrides(tmp_path):
    folder = _copy(TWIN, tmp_path)
    narrow = folder / "twin_narrow.yaml"
    narrow.write_text(narrow.read_text() + "body:\n  gyration_m: null\n  inertia_cg_kgm2: "
                      "[[1, 0, 0], [0, 2, 0], [0, 0, 2]]\n")
    craft = hs.craft.load(narrow)
    found = merged(craft)
    assert found["merged"]["craft"] == craft.description
    assert found["origins"]["craft"]["values.beam_m"] == "twin_narrow.yaml:7"
    assert found["origins"]["pieces"]["aft"]["parts.rudder.kind"].startswith("aft.yaml:")
    assert json.loads(json.dumps(found)) == found
    assert overrides(craft) == [
        {"path": "values.beam_m", "piece": None, "removed": False,
         "winner": {"at": "twin_narrow.yaml:7", "value": 1.0}, "losers": ["twin.yaml:7"]},
        {"path": "body.gyration_m", "piece": None, "removed": True,
         "winner": {"at": "twin_narrow.yaml:9", "value": None}, "losers": ["twin.yaml:13"]},
    ]


# The changed sources


def test_changed_sources_after_a_source_file_changes(tmp_path):
    folder = _copy(REFERENCE, tmp_path)
    top = folder / "reference.yaml"
    curve = folder / "prop.csv"
    curve.write_text("J,KT,KQ\n0.2,0.42,0.084\n0.4,0.35,0.07\n0.6,0.27,0.055\n0.8,0.18,0.04\n")
    top.write_text(top.read_text().replace("    position_m: [0.0, 0.0, 0.0]\n",
                                           "    position_m: [0.0, 0.0, 0.0]\n    curve: prop.csv\n"))
    craft = hs.craft.load(top)
    assert craft.changed_sources() == ()  # no build folder yet
    build = craft.write()
    assert hs.craft.load(top).changed_sources() == ()
    curve.write_text(curve.read_text() + "1.0,0.08,0.02\n")
    changed = hs.craft.load(top)
    assert changed.changed_sources() == ("prop.csv",)
    report = json.loads((build / "import_report.json").read_text())
    assert report["sources"][0]["sha256"] != hashlib.sha256(curve.read_bytes()).hexdigest()
    changed.write()
    assert hs.craft.load(top).changed_sources() == ()


def test_merged_yaml_says_that_the_values_of_a_piece_are_in_the_craft_block(tmp_path):
    folder = _copy(TWIN, tmp_path)
    piece = folder / "aft.yaml"
    piece.write_text(piece.read_text().replace("servos:", "values:\n  beam_m: 2.0\n\nservos:", 1))
    text = merged_yaml(hs.craft.load(folder / "twin.yaml"))
    values = [line for line in text.splitlines() if line.strip().startswith("values:")]
    assert values[0] == "  values:  # twin.yaml:6"
    line = piece.read_text().splitlines().index("values:") + 1
    assert values[1] == ("    values:  # the values of the whole craft are in the craft block; a "
                         f"value of the top file wins; aft.yaml:{line}")
    assert "    beam_m: 1.2  # twin.yaml:7" in text.splitlines()  # the top file wins
