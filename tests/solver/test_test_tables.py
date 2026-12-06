"""The stored section tables of the test craft belong to the craft (design 19.36)."""

import hashlib
from pathlib import Path

import numpy as np
import pytest
from helpers import user_boat

import hydrosandbox as hs
from hydrosandbox.solver.drag_tables import branch_of

TABLES = Path(__file__).parents[1] / "data" / "tables"
PINNED_NEAR_ZERO = 0.751
"""The smallest confidence of the tripped branch of the tables of the boat, in the cells of the
flap node nearest 0 (NACA 4412, Reynolds node 5). A confidence is the number of the tool, not an
error bound; the corners of the table (flap at its limit, incidence at an end of the sweep) are
not part of this value."""
TOLERANCE = 0.02
"""A regenerated table may move the value by this much."""

DATA = Path(__file__).parents[1] / "data"
FOLDERS = ("crafts/kitefoil_typed/tables", "crafts/minipoc_typed/tables", "tables/boat",
           "tables/user")

# The SHA-256 of `cl`, `cd`, `cm` and `confidence` of each tracked table with a hinge (the four
# arrays as little-endian fp64 one after the other), read from the tree before the hinge value was
# made. The hinge value is added to these tables; the four arrays must not change.
ARRAYS_SHA = {
    "crafts/kitefoil_typed/tables/05ce9e83e9692ed2": "7f0ba71366d0b4f1fb7ef445b3bac30c4efa006cbff90431bd06feb386d8cda1",
    "crafts/kitefoil_typed/tables/118aee7674c19622": "06a6a4a8c90abbf7da4cd5982c4b7d56b91392069c6d76d38e02654bf30bee23",
    "crafts/kitefoil_typed/tables/22b7b7cb8389adff": "ae0194998606de868e82e612ffe347881765ab3ee049d05ed3d5ac48887890fc",
    "crafts/kitefoil_typed/tables/3908ed928623c066": "a9306d7061b2a771bc2a06db218da707555cc7446398b1a6fb9d06dd6f22ac53",
    "crafts/kitefoil_typed/tables/3d9fc3808641802a": "1642513d40702d2c80da7dcdbb27563e166d0e1ca297192129984e57ec9b1774",
    "crafts/kitefoil_typed/tables/49fc3e2131ded12a": "fa8a340544fdc2d07cbdcb82e9d286acebda3c09ce96a7f2d575567273311f43",
    "crafts/kitefoil_typed/tables/616c381b3240db93": "6d80e143b947e14fc366aa66c11c7ea3f899f00052f9c08a691ff75f39441478",
    "crafts/kitefoil_typed/tables/68ac85904b8c2c1a": "6c538a82b0842ffe770e061b87d529700a04f6a0b3a2b31669184908518c643f",
    "crafts/kitefoil_typed/tables/6db3a07aadd07fd5": "836355edcf1934312e6874f3a9f3e363b5f3d6f2f84df676a04c094c91b1e380",
    "crafts/kitefoil_typed/tables/786e12ce28a2f2b6": "8a2d4434844e5da63625317a9db1e6ff11c6c7290257fafc8898508a832420c8",
    "crafts/kitefoil_typed/tables/80c4dbdf84562208": "67ad93814549959138572ec1eaa28fc95fc7d1df6d0034de639bce980e874423",
    "crafts/kitefoil_typed/tables/80fbf56a7af12a2a": "451e4d98b091aaa48e896aeff18e6943d6638d83f0514d08aec3056cb632f65a",
    "crafts/kitefoil_typed/tables/82e0faf7c9eddea7": "69f542a1606bf71dc724c8bd6c6f083b5ec6a8bc07688ebf8a82fb6b6d4331cf",
    "crafts/kitefoil_typed/tables/b0252b50701d6a92": "25aac5e6e1fb618fc7f4f7b520e9668bff94b0e1dd6f207cced5f1b50432d4b9",
    "crafts/kitefoil_typed/tables/d6c4ff7eaa34d081": "a120ab88de6a6879bac972005e77698c76d2802730837dea803c8510a25580f8",
    "crafts/kitefoil_typed/tables/ee8f6910ab31f200": "589092efef7f54a11773d46795a390b99e5ee9bab10eda79e01b3ecdd9f3ff42",
    "crafts/kitefoil_typed/tables/f74f5365a63f58cc": "1b30fc3d8b284194a9a8515c6641942267eb1dbb3fab1ffa899c6e6591b5e8b2",
    "crafts/minipoc_typed/tables/8a77d3465f72688d": "2895c29fd8a03cc34d51f99c5d1ddda6bbf18b2bf56f2dfc6a5c17f75abe3f73",
    "tables/boat/9176bd5aee4b66a2": "89c50ae358a8fa9edcca18bd086e62a0eb479630794622d4741ec6f85ec1a341",
    "tables/user/9176bd5aee4b66a2": "89dc211cba10139144bf8b04075776cf9c8a4879026f7ffa5a3215e4ffa58a63",
}


def _tables(folder: str) -> dict[str, hs.SectionTable]:
    return {table.section: table for table in hs.read_section_tables(TABLES / folder)}


@pytest.mark.parametrize(
    ("folder", "vessel"), [("boat", hs.reference_boat()), ("user", user_boat())]
)
def test_the_test_tables_belong_to_the_test_craft(folder, vessel):
    tables = _tables(folder)
    for part in vessel.lifting_parts():
        for section in part.sections:
            assert hs.section_id(section.airfoil) in tables, (part.name, section.airfoil.name)
    assert {t.section for t in tables.values()} == {
        hs.section_id(s.airfoil) for p in vessel.lifting_parts() for s in p.sections
    }


def test_the_tripped_branches_of_the_boat_are_confident_near_zero_flap():
    near_zero = []
    for table in _tables("boat").values():
        branch = branch_of(table, "tripped")
        near_zero.append(branch.confidence[int(np.argmin(abs(table.flap_rad)))].min())
    assert min(near_zero) == pytest.approx(PINNED_NEAR_ZERO, abs=TOLERANCE)
    assert min(near_zero) > 0.5


def _hinge_files() -> list[Path]:
    """The tracked table files that have a hinge, read with no record (the arrays only)."""
    files = []
    for folder in FOLDERS:
        for path in sorted((DATA / folder).glob("*.npz")):
            with np.load(path) as file:
                if not np.isnan(file["hinge_x_over_c"]):
                    files.append(path)
    return files


def test_each_test_table_with_a_hinge_has_a_hinge_value():
    # The hinge value is of the tripped setting: `ch` is `(F, R, A)`. An empty cell (a sweep with
    # fewer than 5 converged points) is all NaN and is counted. Each other cell has a value within
    # 1 deg of zero incidence, and the flap node nearest 0 has a value at zero incidence for at
    # least one Reynolds node (the job fails else).
    files = _hinge_files()
    assert len(files) == 20
    for path in files:
        table = hs.SectionTable.read(path)
        assert table.ch is not None and table.ch_cl is not None, path
        assert table.hinge_tool is not None and table.hinge_tool.startswith("scripts/xfoil_hinge.py")
        empty = np.isnan(table.ch).all(axis=-1)
        assert int(empty.sum()) == table.ch_empty, path
        assert np.array_equal(np.isnan(table.ch_cl).all(axis=-1), empty), path
        near = np.abs(table.alpha_deg) <= 1.0
        assert (np.isfinite(table.ch[..., near]).any(axis=-1) | empty).all(), path
        zero = int(np.argmin(abs(table.alpha_deg)))
        node = int(np.argmin(abs(table.flap_rad)))
        assert np.isfinite(table.ch[node, :, zero]).any(), path


def test_the_lift_and_the_drag_of_the_test_tables_did_not_change():
    found = {}
    for path in _hinge_files():
        with np.load(path) as file:
            sha = hashlib.sha256()
            for name in ("cl", "cd", "cm", "confidence"):
                sha.update(np.ascontiguousarray(file[name], dtype="<f8").tobytes())
        found[f"{path.parent.relative_to(DATA)}/{path.stem}"] = sha.hexdigest()
    assert found == ARRAYS_SHA
