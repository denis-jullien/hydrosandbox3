"""The section table record: its identity, its file and its axes (design 19.36)."""

import dataclasses
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from table_fixture import make_table

import hydrosandbox as hs

DATA = Path(__file__).parents[1] / "data"
FOLDERS = ("crafts/kitefoil_typed/tables", "crafts/minipoc_typed/tables", "tables/boat",
           "tables/user")


def test_section_id_ignores_the_name():
    a = hs.Airfoil.naca4("0012")
    b = hs.Airfoil(name="other", upper=a.upper, lower=a.lower)
    assert hs.section_id(a) == hs.section_id(b)
    assert len(hs.section_id(a)) == 16
    assert hs.section_id(a) != hs.section_id(hs.Airfoil.naca4("0015"))


def test_a_table_round_trips(tmp_path):
    table = make_table()
    path = tmp_path / f"{table.section}.npz"
    table.write(path)
    again = hs.SectionTable.read(path)
    for name in ("alpha_deg", "re", "flap_rad", "cl", "cd", "cm", "confidence"):
        assert np.array_equal(getattr(again, name), getattr(table, name))
    assert (again.section, again.name, again.hinge_x_over_c) == (
        table.section, table.name, table.hinge_x_over_c)
    assert again.digest == table.digest
    assert not again.cl.flags.writeable
    cd = table.cd.copy()
    cd[0, 0, 0, 0] += 1e-9
    assert dataclasses.replace(table, cd=cd).digest != table.digest


def test_a_table_with_no_hinge_has_no_flap_value(tmp_path):
    table = make_table(hinge=None)
    table.write(tmp_path / "t.npz")
    again = hs.SectionTable.read(tmp_path / "t.npz")
    assert again.hinge_x_over_c is None and again.flap_rad.shape == (1,)


def test_read_refuses_an_axis_that_is_not_uniform(tmp_path):
    table = make_table(re=np.array([1e5, 2e5, 1e6]))
    table.write(tmp_path / "t.npz")
    with pytest.raises(hs.InvalidDefinition, match="re"):
        hs.SectionTable.read(tmp_path / "t.npz")
    flap = dataclasses.replace(make_table(), flap_rad=np.array([-0.2, 0.1, 0.2]))
    flap.write(tmp_path / "f.npz")
    with pytest.raises(hs.InvalidDefinition, match="flap_rad"):
        hs.SectionTable.read(tmp_path / "f.npz")


def test_read_section_tables_takes_the_files_in_order(tmp_path):
    table = make_table()
    table.write(tmp_path / "b.npz")
    dataclasses.replace(table, section="a").write(tmp_path / "a.npz")
    (tmp_path / "note.txt").write_text("not a table")
    assert [t.section for t in hs.read_section_tables(tmp_path)] == ["a", table.section]


# The digest of each tracked table with no hinge, read from the tree before the hinge value was
# added (the digest of a table with no hinge must not change).
NO_HINGE_DIGESTS = {
    "crafts/kitefoil_typed/tables/07c04a286fb9dea5": "a6aaafce4b353ec6",
    "crafts/kitefoil_typed/tables/0f036f3352f3aac3": "ecedfff99d441e72",
    "crafts/kitefoil_typed/tables/13ddb4fc67f83a84": "f80d87a266a88534",
    "crafts/kitefoil_typed/tables/358f329689070306": "56efc7c7a6f932dc",
    "crafts/kitefoil_typed/tables/404a17c78d650749": "5bff8ae538201e94",
    "crafts/kitefoil_typed/tables/44db724b3e81678e": "69014018abcd0eb9",
    "crafts/kitefoil_typed/tables/483aa74036361a67": "07371051690052e7",
    "crafts/kitefoil_typed/tables/5583ad5b77d13d63": "5c68574fd16b15dc",
    "crafts/kitefoil_typed/tables/68d9874ca6b29eed": "e16c4dfe96307205",
    "crafts/kitefoil_typed/tables/698c9b4410fbfc55": "dfad6317b8c11ca3",
    "crafts/kitefoil_typed/tables/6e65eac1920e957d": "ce63b342be31e42e",
    "crafts/kitefoil_typed/tables/86bfe8d539367993": "a21aa956434addad",
    "crafts/kitefoil_typed/tables/988cd28496259b9a": "2031cc8f7d6284c2",
    "crafts/kitefoil_typed/tables/99bb518fe505217c": "d7e203e303b4211e",
    "crafts/kitefoil_typed/tables/9fccdbb2a8ff4aa3": "bc1000ff169bbf7b",
    "crafts/kitefoil_typed/tables/a46b751ae1e8859d": "03872677fd2a4cb2",
    "crafts/kitefoil_typed/tables/b227219e1c391373": "29db321fe7a73b08",
    "crafts/kitefoil_typed/tables/c91a8b3cf74ca780": "3caf1327b0ba41c3",
    "crafts/kitefoil_typed/tables/cbef47b1c709cbc3": "1fb6105b90369498",
    "crafts/kitefoil_typed/tables/cd281772e10552a3": "6782bae0724d63b4",
    "crafts/kitefoil_typed/tables/edbc03ca9dcdafe3": "7615092b7344ea8e",
    "crafts/kitefoil_typed/tables/fdae2a96c25c995d": "841ddfcb7037d81e",
    "crafts/kitefoil_typed/tables/ff0fad0b1a7cc771": "e382e9ca4c345d2b",
    "crafts/minipoc_typed/tables/39bf66c5503591e8": "97ebec4ffc709b79",
    "crafts/minipoc_typed/tables/b5998af923752f40": "5469bb9d702ee36a",
    "crafts/minipoc_typed/tables/eb5eb909e850eaae": "872c15052ae2c7f4",
    "tables/boat/07e3669a71a18890": "0e1e47be84db0219",
    "tables/user/07e3669a71a18890": "ea33ff987165a0f3",
}


def test_a_table_with_no_hinge_keeps_its_digest_and_its_file(tmp_path):
    found = {}
    for folder in FOLDERS:
        for path in sorted((DATA / folder).glob("*.npz")):
            with np.load(path) as file:
                if not np.isnan(file["hinge_x_over_c"]):
                    continue
            table = hs.SectionTable.read(path)
            found[f"{folder}/{path.stem}"] = table.digest
            again = tmp_path / path.name
            table.write(again)
            assert not {"ch", "ch_cl", "hinge_tool"} & set(table.file_arrays())
            read = hs.SectionTable.read(again)
            assert read.digest == table.digest
            for name in ("cl", "cd", "cm", "confidence"):
                assert np.array_equal(getattr(read, name), getattr(table, name))
    assert found == NO_HINGE_DIGESTS


def test_a_table_with_a_hinge_needs_the_hinge_value():
    table = make_table(hinge=0.7)
    fields: dict[str, Any] = {f.name: getattr(table, f.name) for f in dataclasses.fields(table)}
    for dropped in (("ch",), ("ch_cl",), ("hinge_tool",), ("ch_filled",), ("ch_empty",),
                    ("ch_cl_gap",),
                    ("ch", "ch_cl", "hinge_tool", "ch_filled", "ch_empty", "ch_cl_gap")):
        with pytest.raises(hs.InvalidDefinition, match="make_tables"):
            kwargs: dict[str, Any] = {k: (None if k in dropped else v) for k, v in fields.items()}
            hs.SectionTable(**kwargs)
    # A hinge value with no hinge is refused too.
    with pytest.raises(hs.InvalidDefinition, match="no hinge"):
        hs.SectionTable(**{**fields, "hinge_x_over_c": None, "flap_rad": np.zeros(1),
                           "cl": table.cl[:, :1], "cd": table.cd[:, :1], "cm": table.cm[:, :1],
                           "confidence": table.confidence[:, :1],
                           "ch": table.cl[:, :1], "ch_cl": table.cl[:, :1]})
    for name in ("ch", "ch_cl"):
        with pytest.raises(hs.InvalidDefinition, match="shape"):
            hs.SectionTable(**{**fields, name: np.zeros((2, 3, 3, 5))})


def test_the_hinge_value_is_in_the_digest_and_the_file(tmp_path):
    table = make_table(hinge=0.7)
    assert table.ch is not None and table.ch_cl is not None
    ch = table.ch.copy()
    ch[0, 1, 1, 3] = np.nan
    ch_cl = table.ch_cl.copy()
    ch_cl[1, 0, 2, 7] = np.nan
    holed = dataclasses.replace(table, ch=ch, ch_cl=ch_cl, ch_filled=3, ch_empty=2,
                                ch_cl_gap=0.04)
    other = ch.copy()
    other[0, 1, 1, 4] += 1e-9
    assert dataclasses.replace(holed, ch=other).digest != holed.digest
    assert dataclasses.replace(holed, ch_filled=4).digest != holed.digest
    assert dataclasses.replace(holed, ch_empty=3).digest != holed.digest
    assert dataclasses.replace(holed, ch_empty=3).digest != holed.digest
    assert dataclasses.replace(holed, ch_cl_gap=0.05).digest != holed.digest
    assert dataclasses.replace(holed, hinge_tool="other").digest != holed.digest
    assert holed.digest != table.digest
    # Another NaN bit pattern hashes the same.
    odd = ch.copy()
    odd.view(np.uint64)[0, 1, 1, 3] = 0xFFF8000000000001
    assert np.isnan(odd[0, 1, 1, 3])
    assert dataclasses.replace(holed, ch=odd).digest == holed.digest
    path = tmp_path / "t.npz"
    holed.write(path)
    again = hs.SectionTable.read(path)
    assert again.digest == holed.digest
    assert again.ch is not None and again.ch_cl is not None
    assert np.array_equal(again.ch, ch, equal_nan=True)
    assert np.array_equal(again.ch_cl, ch_cl, equal_nan=True)
    assert (again.hinge_tool, again.ch_filled, again.ch_cl_gap) == ("formula", 3, 0.04)
    assert again.ch_empty == 2
    assert again.ch_empty == 2
    assert not again.ch.flags.writeable


def test_an_old_file_with_a_hinge_is_refused(tmp_path):
    arrays = make_table(hinge=0.7).file_arrays()
    old = {k: v for k, v in arrays.items()
           if k not in ("ch", "ch_cl", "hinge_tool", "ch_filled", "ch_empty", "ch_cl_gap")}
    path = tmp_path / "old.npz"
    np.savez_compressed(path, **old)
    with pytest.raises(hs.InvalidDefinition, match="pixi run -e tables make-tables"):
        hs.SectionTable.read(path)
