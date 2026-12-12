"""The guide page `docs/make-a-sea.md`: each Python block runs, in order, in one scope.

The block of the march in a sea uses the reference engine (`engine="reference"`) and a march of
4 steps: the default tier needs no GPU, and each test of the blocks stays below 0.5 s. The page
shows the Warp engine (the default) only in the text, not in a block that runs."""

import re
import runpy
import tempfile
from pathlib import Path

import hydrosandbox as hs
from hydrosandbox.sim.engines import WarpEngine
from hydrosandbox.sim.simulator import SEA_HOST_LOADS

PAGE = Path(__file__).resolve().parents[2] / "docs" / "make-a-sea.md"
ROOT = PAGE.parents[1]
FENCE = "`" * 3
# The files that the blocks of the page write (checked against the page below).
WRITTEN = {"two.csv", "simar.txt", "own.csv", "periods.csv"}


def _blocks():
    return re.findall(FENCE + r"python\n(.*?)" + FENCE, PAGE.read_text(), flags=re.DOTALL)


def _in_root():
    return {name for name in WRITTEN if (ROOT / name).exists()}


def test_each_python_block_of_the_page_runs(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))  # the folder of the page goes here
    blocks = _blocks()
    assert len(blocks) >= 5
    names = set(re.findall(r"""["']([\w.-]+\.(?:csv|txt))["']""", "\n".join(blocks)))
    assert names == WRITTEN, "a block writes a file that WRITTEN does not name"
    scope = {"hs": hs}
    for block in blocks:
        exec(block, scope)  # noqa: S102 - the blocks share one scope, in order
    printed = capsys.readouterr().out
    # the block of the refusal prints the refusal: a record with a swell with no period
    assert re.search(r"refused:.*swell 1.*period", printed)
    # the block of the march in a sea prints the health of the result; its record of the sea
    # has one value for each of the 4 steps
    assert SEA_HOST_LOADS in printed
    record = scope["run"].sea
    assert record is not None
    assert record.height_m.shape == record.plane_miss_m.shape == (4,)
    # the block of the captive case prints the refusal of a sea
    assert re.search(r"refused:.*a sea changes with time", printed)


def test_the_page_as_one_script_file_runs_from_another_folder(tmp_path, monkeypatch, capsys):
    """A user copies the page into a file in folder A and runs it from folder B."""
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    monkeypatch.chdir(b)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))  # the folder of the page goes here
    script = a / "guide.py"
    script.write_text("import hydrosandbox as hs\n" + "\n".join(_blocks()), encoding="utf-8")
    before = _in_root()
    runpy.run_path(str(script))
    assert re.search(r"refused:.*swell 1.*period", capsys.readouterr().out)
    assert list(b.iterdir()) == []
    assert _in_root() == before  # no file of the page in the root of the repository


def test_the_page_names_its_limits_and_sources():
    text = PAGE.read_text()
    for word in (
        "deep water",
        "linear",
        "dnv2010",
        "goda1978",
        "seed",
        "Puertos del Estado",
        "outside the repository",
        "A march in a sea",
        "heading_deg",
        "sea_surface",
        "plane_miss_m",
        "walree1999",
        "calm water",
        # the row limit of the Warp engine (a class value: no Warp import)
        f"at most {WarpEngine.SEA_ROW_LIMIT} components",
        "free flight",
        "docs/validation/sea.md",
    ):
        assert word in text
