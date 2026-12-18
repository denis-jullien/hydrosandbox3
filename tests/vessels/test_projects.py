"""The saved projects of `vessels/` (`vessels/<craft>/project/`), written from the craft files by
`vessels/projects.py` (stage 3, Task 9; design 7.5: a saved project is the written form of a
craft). These tests open no STEP file and cut nothing: they read the craft and its documents."""

import json
import shutil
from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.cad.solid_file import SolidSource
from hydrosandbox.importers import foil_file
from hydrosandbox.importers.foil_file import FoilSource
from hydrosandbox.reference.reader import read as read_reference
from vessels import projects

ROOT = Path(__file__).resolve().parents[2]
CRAFTS = ("minipoc", "kitefoil", "poc", "sifly")
FILE_CRAFTS = ("minipoc", "kitefoil", "poc")
"""The crafts whose lifting parts read an outside shape file. The SiFly has typed sections and
no reference: its saved project reads no outside file."""


@pytest.mark.parametrize("name", CRAFTS)
def test_the_saved_project_is_the_craft_file(name):
    # The successor of `test_the_saved_project_is_current` of the deleted tests of the two
    # define.py: the saved project is the project that `vessels/projects.py` writes now.
    saved = hs.Project.load(ROOT / "vessels" / name / "project")
    loaded = hs.load(ROOT / "vessels" / name / f"{name}.py", params={})
    assert loaded.solve is not None
    assert hs.compare(saved.craft, loaded.craft) == []
    assert hs.compare(saved.solve, loaded.solve) == []
    assert saved.craft.id == loaded.craft.id and saved.craft.ids == loaded.craft.ids
    folder = ROOT / "vessels" / name / "project"
    assert sorted(path.name for path in folder.iterdir()) == ["craft.json", "solve.json"]
    made = projects.project(name)
    for file, obj in (("craft.json", made.craft), ("solve.json", made.solve)):
        text = json.dumps(hs.to_document(obj), indent=1, sort_keys=True) + "\n"
        assert (folder / file).read_text() == text, file


@pytest.mark.parametrize("name", CRAFTS)
def test_the_saved_documents_hold_no_path_of_this_machine(name):
    folder = ROOT / "vessels" / name / "project"
    for path in sorted(folder.glob("*.json")):
        text = path.read_text()
        assert str(ROOT) not in text and "/home/" not in text, path.name
        assert f'"declared_at": "vessels/{name}/{name}.py"' in text, path.name


@pytest.mark.parametrize("name", FILE_CRAFTS)
def test_a_saved_project_read_from_another_folder_finds_its_files(name, tmp_path, monkeypatch):
    # The paths of the documents are as the craft file wrote them (`assets/...`, from the folder
    # of the craft file). `hs.Project.load` reads them from the parent of the project folder,
    # whatever the current folder is.
    monkeypatch.chdir(tmp_path)
    saved = hs.Project.load(ROOT / "vessels" / name / "project")
    assets = ROOT / "vessels" / name / "assets"
    files = [part.source for part in saved.craft.lifting_parts()]
    assert files and all(source is not None for source in files)
    for source in files:
        assert isinstance(source, FoilSource | SolidSource) and source.path.startswith("assets/")
        assert Path(source.located) == assets / Path(source.path).name
    for reference in saved.craft.references:
        assert reference.file == assets / Path(reference.path).name and reference.file.is_file()


@pytest.mark.parametrize("name", [name for name in CRAFTS if name not in FILE_CRAFTS])
def test_a_craft_out_of_file_crafts_reads_no_outside_file(name):
    # A new craft with an outside shape file or a reference must be in FILE_CRAFTS, so that it
    # does not leave out the test above with no word.
    saved = hs.Project.load(ROOT / "vessels" / name / "project")
    assert [part.name for part in saved.craft.lifting_parts() if part.source is not None] == []
    assert list(saved.craft.references) == []


def test_a_saved_project_elsewhere_reads_its_files_from_the_folder_it_is_given(tmp_path,
                                                                               monkeypatch):
    # A project folder that is not beside its craft file: `files_from` gives the folder of the
    # craft file. The MiniPOC meshes from there (its parts read the `.foil` files).
    # (A mesh of the copy with no `files_from` can still pass: the read of a `.foil` file is kept
    # in the memory of the process by the SHA-256 of its bytes, `hs.FoilFile`.)
    copy = tmp_path / "copy"
    shutil.copytree(ROOT / "vessels" / "minipoc" / "project", copy)
    monkeypatch.chdir(tmp_path)
    for part in hs.Project.load(copy).craft.lifting_parts():
        assert isinstance(part.source, FoilSource)
        assert Path(part.source.located).parent == tmp_path / "assets"  # not there
    project = hs.Project.load(copy, files_from=ROOT / "vessels" / "minipoc")
    for part in project.craft.lifting_parts():
        assert isinstance(part.source, FoilSource)
        assert Path(part.source.located).parent == ROOT / "vessels" / "minipoc" / "assets"
    made = hs.mesh(*_plain(project))
    assert made.report.passed
    assert project.craft.id == hs.load(ROOT / "vessels" / "minipoc" / "minipoc.py",
                                       params={}).craft.id


def _beside(tmp_path: Path, name: str) -> Path:
    """A copy of the craft file `vessels/<name>/<name>.py` in `tmp_path/<name>`, with its assets
    linked beside it. The path of the copy."""
    folder = tmp_path / name
    folder.mkdir()
    shutil.copy(ROOT / "vessels" / name / f"{name}.py", folder)
    (folder / "assets").symlink_to(ROOT / "vessels" / name / "assets")
    for glb in (ROOT / "vessels" / name).glob("*.glb"):  # the display mesh is beside the file
        (folder / glb.name).symlink_to(glb)
    return folder / f"{name}.py"


def test_a_save_into_a_folder_elsewhere_is_refused(tmp_path):
    # Ruling X27: the parent of the project folder is the one default of the relative paths of
    # a saved project, and the save checks it. Here the parent is tmp_path, which has no assets.
    loaded = hs.load(ROOT / "vessels" / "minipoc" / "minipoc.py", params={})
    assert loaded.solve is not None
    with pytest.raises(hs.InvalidDefinition, match="a load would not find the file") as caught:
        hs.Project(loaded.craft, loaded.solve).save(tmp_path / "project")
    text = caught.value.message
    assert "'assets/front_251017_v4.foil' of the part 'front_foil'" in text
    assert f"from the parent of the project folder, {tmp_path}," in text
    assert "files_from=" in text
    assert caught.value.data["files_from"] == str(tmp_path)
    assert not (tmp_path / "project").exists()  # a refused save writes nothing


def test_a_save_beside_the_craft_file_loads_from_another_working_folder(tmp_path, monkeypatch):
    craft_file = _beside(tmp_path, "minipoc")
    loaded = hs.load(craft_file)
    assert loaded.solve is not None
    hs.Project(loaded.craft, loaded.solve).save(craft_file.parent / "project")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    saved = hs.Project.load(craft_file.parent / "project")
    assert saved.craft.id == loaded.craft.id
    for part in saved.craft.lifting_parts():
        assert isinstance(part.source, FoilSource)
        # the link of the assets is resolved, as each path of an outside file
        assert Path(part.source.located).parent == (craft_file.parent / "assets").resolve()
    assert saved.craft.references
    assert all(reference.file.is_file() for reference in saved.craft.references)


def test_a_load_with_no_files_from_names_the_folder_that_it_tried(tmp_path):
    # A project folder copied to another place: with no `files_from` the late refusal of a read
    # names the folder that it tried and `files_from=`. The memory of the `.foil` reads is
    # emptied first: a read kept by its SHA-256 needs no file (`hs.FoilFile`).
    copy = tmp_path / "copy"
    shutil.copytree(ROOT / "vessels" / "minipoc" / "project", copy)
    craft = hs.Project.load(copy).craft
    source = craft.part("front_foil", hs.Foil).source
    assert isinstance(source, FoilSource)
    foil_file._parsed.cache_clear()  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(hs.InvalidDefinition, match="there is no file") as caught:
        source.read()
    text = caught.value.message
    assert f"'assets/front_251017_v4.foil' of the craft was read from {tmp_path}." in text
    assert "hs.Project.load(folder, files_from=...)" in text
    (stl,) = [ref for ref in craft.references if ref.path.endswith(".stl")]
    with pytest.raises(hs.InvalidDefinition, match="there is no file") as caught:
        read_reference(stl)
    assert f"read from {tmp_path}." in caught.value.message
    # With files_from, the same read finds the file.
    found = hs.Project.load(copy, files_from=ROOT / "vessels" / "minipoc").craft
    front = found.part("front_foil", hs.Foil).source
    assert isinstance(front, FoilSource) and front.read().elements


def _plain(project: hs.Project) -> tuple[hs.Craft, hs.Solve]:
    return project.craft, project.solve.with_(tables=None)
