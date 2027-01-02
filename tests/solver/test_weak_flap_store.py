"""The store with a weaker flap (`scripts/weak_flap_store.py`): the lift of the flap in the section
tables, the refusals, and the force on the front foil of the two boats.

The tests of the tool use a made-up store. The test on a craft needs the kept section tables of the
craft (mark `plant_run`): the MiniPOC test is skipped when `HS_STORE` is not set, the POC test when
`HS_STORE_POC` is not set."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.section_table import SETTINGS, TABLE_ALPHA_DEG, SectionTable
from scripts.weak_flap_store import RECORD, main, weaker

ROOT = Path(__file__).resolve().parents[2]
RE = np.logspace(5.0, 6.0, 3)
FLAPS = {"minipoc": np.radians(np.linspace(-7.0, 15.0, 6)),   # 0 is between -2.6 and 1.8 deg
         "poc": np.radians(np.linspace(-10.0, 15.0, 6))}      # 0 is a node (-1.6e-15 deg)


def table(flap_rad=None) -> SectionTable:
    """A made-up table: random coefficients; with no `flap_rad` a table with no hinge."""
    rng = np.random.default_rng(3)
    flaps = np.zeros(1) if flap_rad is None else flap_rad
    shape = (len(SETTINGS), flaps.size, RE.size, TABLE_ALPHA_DEG.size)
    hinge = {} if flap_rad is None else {
        "hinge_x_over_c": 0.6, "ch": rng.normal(size=shape[1:]), "ch_cl": rng.normal(size=shape[1:]),
        "hinge_tool": "a tool", "ch_filled": 1, "ch_empty": 0, "ch_cl_gap": 0.1}
    return SectionTable(**{
        "section": "0" * 16, "name": "made up", "hinge_x_over_c": None, "tool": "a tool",
        "n_crit": 9.0, "trip_x_over_c": 0.05, "alpha_deg": TABLE_ALPHA_DEG, "re": RE,
        "flap_rad": flaps,
        **{name: rng.normal(size=shape) for name in ("cl", "cd", "cm", "confidence")}, **hinge})


@pytest.fixture
def store(tmp_path) -> Path:
    """A store with a flapped table, a table with no flap, a kept trim and a jobs folder."""
    folder = tmp_path / "store"
    for name in ("drag_table", "trim", "jobs"):
        (folder / name).mkdir(parents=True)
    for key, made in (("a" * 16, table(FLAPS["minipoc"])), ("b" * 16, table())):
        np.savez(folder / "drag_table" / f"{key}.npz", **made.file_arrays())
        (folder / "drag_table" / f"{key}.json").write_text(json.dumps({"key": key}))
    (folder / "trim" / "c.json").write_text("{}")
    return folder


def run(store: Path, out: Path, factor: float) -> int:
    return main(["--store", str(store), "--out", str(out), "--factor", str(factor)])


def cl_at_zero(made: SectionTable) -> np.ndarray:
    """`cl` at flap 0, `(setting, Re, alpha)`, by `np.interp`: not the arithmetic of the tool."""
    s, _, r, a = made.cl.shape
    return np.array([[[np.interp(0.0, made.flap_rad, made.cl[i, :, j, k]) for k in range(a)]
                      for j in range(r)] for i in range(s)])


def test_the_highest_lift_of_each_section_is_copied(store, tmp_path):
    """The highest lift at 9 million is that of flap 0, so a weaker flap does not change it. With no
    copy the solver refuses the tables of the new folder."""
    (store / "section_ends").mkdir()
    np.savez(store / "section_ends" / ("d" * 16 + ".npz"), lift_ends=np.array([[[1.8, -1.0]] * 3] * 2))
    (store / "section_ends" / ("d" * 16 + ".json")).write_text(json.dumps({"key": "d" * 16}))
    run(store, tmp_path / "out", 0.8)
    for old in (store / "section_ends").iterdir():
        assert (tmp_path / "out" / "section_ends" / old.name).read_bytes() == old.read_bytes()


def test_factor_1_gives_the_same_bits(store, tmp_path):
    run(store, tmp_path / "out", 1.0)
    for old in sorted((store / "drag_table").glob("*.npz")):
        new = np.load(tmp_path / "out" / "drag_table" / old.name)
        was = np.load(old)
        assert new.files == was.files
        for name in was.files:
            assert new[name].dtype == was[name].dtype and new[name].shape == was[name].shape
            assert new[name].tobytes() == was[name].tobytes(), name


@pytest.mark.parametrize("flaps", list(FLAPS))
@pytest.mark.parametrize("factor", [0.8, 0.65, 0.0])
def test_the_flap_part_of_the_lift_has_the_factor_at_each_node(flaps, factor):
    old = table(FLAPS[flaps])
    new = weaker(old, factor)
    zero = cl_at_zero(old)[:, None]
    np.testing.assert_allclose(new.cl - zero, factor * (old.cl - zero), rtol=0, atol=1e-13)
    np.testing.assert_allclose(cl_at_zero(new), cl_at_zero(old), rtol=0, atol=1e-13)


def test_a_flap_with_one_node_is_refused():
    """With one flap angle there is no flap lift to change (it gave NaN with no error)."""
    with pytest.raises(ValueError, match="one flap angle"):
        weaker(table(np.zeros(1)), 0.8)


def test_only_the_lift_of_a_table_with_a_flap_changes(store, tmp_path):
    run(store, tmp_path / "out", 0.8)
    for key, changed in (("a" * 16, {"cl"}), ("b" * 16, set())):
        was, new = (np.load(f / "drag_table" / f"{key}.npz") for f in (store, tmp_path / "out"))
        assert {n for n in was.files if was[n].tobytes() != new[n].tobytes()} == changed
        assert ((tmp_path / "out" / "drag_table" / f"{key}.json").read_bytes()
                == (store / "drag_table" / f"{key}.json").read_bytes())


def test_the_trim_is_not_copied_and_the_record_names_the_factor(store, tmp_path):
    before = {p: p.read_bytes() for p in store.rglob("*") if p.is_file()}
    out = tmp_path / "out"
    run(store, out, 0.8)
    assert not (out / "trim").exists()
    record = json.loads((out / RECORD).read_text())
    assert record["factor"] == 0.8 and record["store"] == str(store)
    assert set(record["tables"]) == {"a" * 16, "b" * 16}
    flapped, plain = record["tables"]["a" * 16], record["tables"]["b" * 16]
    assert flapped["digest_before"] != flapped["digest"]
    assert flapped["digest"] == SectionTable.read(out / "drag_table" / f"{'a' * 16}.npz").digest
    assert plain["digest_before"] == plain["digest"]
    assert {p: p.read_bytes() for p in store.rglob("*") if p.is_file()} == before


def test_a_table_that_is_refused_leaves_no_folder(store, tmp_path):
    """The refused table comes after a good one: no weakened table may stay behind."""
    np.savez(store / "drag_table" / f"{'c' * 16}.npz", **table(np.zeros(1)).file_arrays())
    (store / "drag_table" / f"{'c' * 16}.json").write_text("{}")
    with pytest.raises(ValueError, match="one flap angle"):
        run(store, tmp_path / "out", 0.8)
    assert not (tmp_path / "out").exists()


def test_a_stop_while_the_tables_are_written_leaves_the_mark(store, tmp_path, monkeypatch):
    save = np.savez

    def stopped(file, **arrays):
        save(file, **arrays)
        raise KeyboardInterrupt

    monkeypatch.setattr(np, "savez", stopped)
    with pytest.raises(KeyboardInterrupt):
        run(store, tmp_path / "out", 0.8)
    assert list((tmp_path / "out" / "drag_table").glob("*.npz"))
    assert json.loads((tmp_path / "out" / RECORD).read_text())["factor"] == 0.8


@pytest.mark.parametrize("factor", [-0.01, 1.01, math.nan])
def test_it_refuses_a_factor_outside_0_to_1(store, tmp_path, capsys, factor):
    with pytest.raises(SystemExit):
        run(store, tmp_path / "out", factor)
    assert "0 to 1" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_it_refuses_a_folder_that_exists(store, tmp_path, capsys):
    (tmp_path / "out").mkdir()
    with pytest.raises(SystemExit):
        run(store, tmp_path / "out", 0.8)
    assert "exists" in capsys.readouterr().err
    assert not list((tmp_path / "out").iterdir())


def test_it_refuses_a_folder_inside_the_repository(store, capsys):
    out = ROOT / "weak_flap_store_of_a_test"
    with pytest.raises(SystemExit):
        run(store, out, 0.8)
    assert "outside the repository" in capsys.readouterr().err
    assert not out.exists()


def test_it_refuses_a_store_with_no_section_tables(tmp_path, capsys):
    (tmp_path / "empty").mkdir()
    with pytest.raises(SystemExit):
        run(tmp_path / "empty", tmp_path / "out", 0.8)
    assert "no section tables" in capsys.readouterr().err


CRAFTS = {"minipoc": ("HS_STORE", 6.0, 0.065), "poc": ("HS_STORE_POC", 25 * 1852 / 3600, 1.0)}
"""The variable of the store, the speed (m/s) and the height of the body origin (m) of the run file
(`vessels/<name>/plant.py`)."""


def flap_lift_slope(name: str, folder: Path) -> float:
    """The lift of the front foil for each rad of the two flaps together (N/rad), a central
    difference of 1 deg about flap 0, at pitch 0 and the speed and height of the run file."""
    _, speed, height = CRAFTS[name]
    loaded = hs.load(ROOT / "vessels" / name / f"{name}.py", params={})
    craft, solve = loaded.craft, loaded.solve
    assert solve is not None
    sim = hs.build(craft, hs.mesh(craft, solve), solve, store=hs.Store(folder))
    front = craft.part("front_foil", hs.Foil)
    assert len(front.flaps) == 2
    step = math.radians(1.0)

    def lift(angle: float) -> float:
        result = sim.captive(hs.Captive(
            {hs.flight.surge: speed}, {flap.angle: angle for flap in front.flaps},
            pose={hs.flight.height: height}))
        return -float(result.loads.of(front).wrench_body[2])

    return (lift(step) - lift(-step)) / (2 * step)


@pytest.mark.gpu
@pytest.mark.plant_run
@pytest.mark.parametrize("name", list(CRAFTS))
def test_the_weaker_table_reaches_the_force_of_the_front_foil(name, tmp_path):
    variable = CRAFTS[name][0]
    if variable not in os.environ:
        pytest.skip(f"needs {variable}: the folder of a store with the section tables of the {name}")
    store = Path(os.environ[variable])
    run(store, tmp_path / "out", 0.8)
    full, weak = flap_lift_slope(name, store), flap_lift_slope(name, tmp_path / "out")
    print(f"{name}: flap lift slope of the front foil {full:.6g} and {weak:.6g} N/rad, "
          f"ratio {weak / full:.4f}")
    assert full > 0
    assert 0.75 <= weak / full <= 0.85
