"""The section table record: its identity, its file and its axes (design 19.36)."""

import dataclasses

import numpy as np
import pytest
from table_fixture import make_table

import hydrosandbox as hs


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
