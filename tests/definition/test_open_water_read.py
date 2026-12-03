"""`hs.OpenWater.read(path, *, wake_fraction=0.0)`: the open-water record of a curve file (stage 3,
Task 9). The reader is the code of the MiniPOC `define.py` of before (the header, `numpy.loadtxt`,
`K_Q = 10KQ / 10`, then `OpenWater.fit`), with the column rule of the YAML reader of 6f546ba (`KQ`
or `10KQ`). No new fit."""

import json
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[2]
CURVES = ROOT / "vessels" / "minipoc" / "assets" / "minipoc_propeller_cfd_curves.csv"
FROZEN = ROOT / "tests" / "data" / "crafts" / "minipoc_typed" / "craft.json"


def _frozen_open_water() -> dict[str, object]:
    """The open-water record of the propellers of the frozen typed MiniPOC (ruling W1): the
    record that `vessels/minipoc/define.py` gave from this curve file (`hs.compare` of the
    fixture and of `define.minipoc()` was empty on the tree after 339ca2f, where no reader
    of define.py changed)."""
    found = []

    def walk(item: object) -> None:
        if isinstance(item, dict):
            if item.get("type") == "OpenWater":
                found.append(item)
            for value in item.values():
                walk(value)
        elif isinstance(item, list):
            for value in item:
                walk(value)

    walk(json.loads(FROZEN.read_text()))
    assert len(found) == 2 and found[0] == found[1]
    return found[0]


def test_the_minipoc_curve_gives_the_record_of_before_bit_for_bit():
    record = hs.OpenWater.read(CURVES)
    frozen = _frozen_open_water()
    assert record.kt == tuple(frozen["kt"]) and record.kq == tuple(frozen["kq"])  # type: ignore[arg-type]
    assert record.j_range == (0.2, 1.6) and record.wake_fraction == 0.0
    # The same bits written by hand, so that a change of the fixture cannot hide a change here.
    assert [value.hex() for value in record.kt] == [
        "0x1.01d274187e1dcp-1", "-0x1.b27e357b6b37cp-2", "0x1.0086df343ba2ap-3",
        "-0x1.3fb00da9b4724p-5"]
    assert [value.hex() for value in record.kq] == [
        "0x1.972a3e5843a4ep-4", "-0x1.6cb4c02b4c609p-4", "0x1.a30a47b62bbe2p-5",
        "-0x1.573a86ec88be0p-6"]


def test_the_record_is_the_fit_of_the_columns():
    rows = np.loadtxt(CURVES, delimiter=",", skiprows=1)
    fitted, _ = hs.OpenWater.fit(rows[:, 0], rows[:, 1], rows[:, 2] / 10.0, wake_fraction=0.1)
    assert hs.OpenWater.read(CURVES, wake_fraction=0.1) == fitted


def test_a_kq_column_is_read_as_it_is_and_other_columns_are_not_read(tmp_path):
    rows = np.loadtxt(CURVES, delimiter=",", skiprows=1)
    path = tmp_path / "curves.csv"
    lines = ["EtaO,KQ,J,KT"] + [",".join(repr(float(v)) for v in (r[3], r[2] / 10.0, r[0], r[1]))
                                for r in rows]
    path.write_text("\n".join(lines) + "\n")
    assert hs.OpenWater.read(path) == hs.OpenWater.read(CURVES)


def test_a_relative_path_is_from_the_folder_of_the_calling_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    relative = Path("..") / ".." / CURVES.relative_to(ROOT)  # from tests/definition/
    assert hs.OpenWater.read(relative) == hs.OpenWater.read(CURVES)


def test_the_reader_refuses_a_missing_file_a_missing_column_and_a_bad_row(tmp_path):
    with pytest.raises(hs.InvalidDefinition, match="there is no file at '.*none.csv'"):
        hs.OpenWater.read(tmp_path / "none.csv")
    path = tmp_path / "curves.csv"
    path.write_text("J,KT,EtaO\n0.2,0.4,0.1\n")
    with pytest.raises(hs.InvalidDefinition, match="no column 10KQ"):
        hs.OpenWater.read(path)
    path.write_text("J,KT,KQ\n0.2,0.4,x\n")
    with pytest.raises(hs.InvalidDefinition, match="a row is not a list of numbers"):
        hs.OpenWater.read(path)
    path.write_text("J,KT,KQ\n0.2,0.4,0.1\n0.4,0.3,0.1\n")
    with pytest.raises(hs.InvalidDefinition, match="4 or more points"):
        hs.OpenWater.read(path)
