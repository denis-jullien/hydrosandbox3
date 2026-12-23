# tests/test_outside_files.py
"""The outside files of a craft (`hs.outside_files`): the source file of each lifting part and
the file of each reference, one entry for each path, with the SHA-256 that the craft holds."""

import hashlib
from pathlib import Path

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[1]
MINIPOC = ROOT / "vessels" / "minipoc"
KITEFOIL = ROOT / "vessels" / "kitefoil" / "kitefoil.py"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_the_minipoc_gives_its_two_foil_files_then_its_two_references():
    files = hs.outside_files(hs.load(MINIPOC / "minipoc.py", params={}).craft)
    assets = MINIPOC / "assets"
    assert [(f.path, f.kind) for f in files] == [
        (assets / "front_251017_v4.foil", "foil_file"),
        (assets / "aft_251017_v5_5cm.foil", "foil_file"),
        (assets / "minipoc_surfaces_and_points.stp", "reference"),
        (assets / "MINIPOC_2m_cut.stl", "reference"),
    ]
    assert files[0].parts == ("front_foil", "front_strut_port", "front_strut_stbd")
    assert files[1].parts == ("elevator_stbd", "rudder_stbd", "elevator_port", "rudder_port")
    assert files[0].references == files[1].references == ()
    assert files[2].parts == files[3].parts == ()
    assert files[2].references == ("minipoc_surfaces_and_points",)
    assert files[3].references == ("MINIPOC_2m_cut",)
    assert [f.hulls for f in files] == [(), (), (), ("hull_stbd", "hull_port")]
    for item in files:
        assert isinstance(item, hs.OutsideFile) and item.path.is_absolute()
        assert item.sha256 == _sha256(item.path)


def test_a_typed_craft_has_no_outside_file():
    assert hs.outside_files(hs.reference_boat()) == ()


def test_the_kitefoil_gives_its_step_file_as_a_solid_file():
    # `hs.load` of this file takes 0.01 s (no cut is made): no mark.
    craft = hs.load(KITEFOIL, params={}).craft
    (item,) = hs.outside_files(craft)
    assert item.kind == "solid_file" and item.references == ()
    assert item.parts == tuple(part.name for part in craft.lifting_parts())
    assert item.path == KITEFOIL.parent / "assets" / "V05_final_view_003_clean2.STEP"
    assert item.sha256 == _sha256(item.path)


def test_a_path_that_is_a_source_and_a_reference_has_the_kind_of_the_source():
    loaded = hs.load(MINIPOC / "minipoc.py", params={})
    craft = loaded.craft
    front = MINIPOC / "assets" / "front_251017_v4.foil"
    again = hs.Craft(craft.name, craft.parts, body=craft.body, actuators=craft.actuators,
                     references=[hs.Reference(front, measure=False)])
    files = hs.outside_files(again)
    assert [(f.path.name, f.kind) for f in files] == [
        ("front_251017_v4.foil", "foil_file"), ("aft_251017_v5_5cm.foil", "foil_file")]
    assert files[0].references == ("front_251017_v4",)
