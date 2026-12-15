"""The code of `README.md` runs, and `docs/interface.md` is current."""

import re
import tempfile
from pathlib import Path

import pytest

import hydrosandbox as hs

ROOT = Path(__file__).parents[1]
BLOCK = re.compile(r"^```python\n(.*?)^```", re.DOTALL | re.MULTILINE)


def python_blocks(text: str) -> list[str]:
    """The code of each fenced `python` block of a Markdown text, in order."""
    return BLOCK.findall(text)


@pytest.mark.gpu  # the README builds on the default engine, the GPU (design 19.27, decision 1)
def test_readme_python_blocks_run(tmp_path, monkeypatch, capsys):
    blocks = python_blocks((ROOT / "README.md").read_text())
    assert blocks, "README.md has no python block"
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))  # the folder of TemporaryDirectory
    vessels = tmp_path / "vessels"
    vessels.symlink_to(ROOT / "vessels")  # a block loads "vessels/..." as from the repository root
    tests = tmp_path / "tests"
    tests.symlink_to(ROOT / "tests")  # a block loads the frozen typed MiniPOC of tests/data/crafts
    monkeypatch.chdir(tmp_path)
    for block in blocks:
        exec(compile(block, str(ROOT / "README.md"), "exec"), {"__name__": "__readme__"})  # noqa: S102
    out = capsys.readouterr().out
    assert out.startswith("gate ") and "step_ratio" in out  # the gate report table
    assert "files written" in out
    # A step_ratio row for each lifting part of the gate tables: the saved MiniPOC (7) and the
    # reference boat (4) (measured). The gate source_position went with the import report.
    assert out.count("\nstep_ratio ") == 11 and "source_position" not in out
    # the code writes no file but a temporary one
    assert sorted(tmp_path.iterdir()) == sorted([temporary, vessels, tests])
    assert list(temporary.iterdir()) == []  # and cleans up after itself


def test_python_blocks_finds_only_python_blocks():
    text = "# T\n\n```bash\npixi run test\n```\n\n```python\nx = 1\ny = 2\n```\n\n```\nz\n```\n"
    assert python_blocks(text) == ["x = 1\ny = 2\n"]
    assert python_blocks("# T\n\n```bash\npixi run test\n```\n") == []


def test_interface_summary_is_current():
    from scripts.interface_summary import summary
    assert (ROOT / "docs/interface.md").read_text() == summary()


def test_interface_summary_is_one_stable_line_per_public_name():
    from scripts.interface_summary import summary
    text = summary()
    assert text == summary()
    # The names of hydrosandbox, then a section for each public subpackage or module (fix wave
    # of 1b; `hydrosandbox.health`, design 19.46; `hydrosandbox.plant`, ROS node design 5.1).
    from hydrosandbox.importers import gomboc
    parts = text.split("\n## ")
    assert [part.splitlines()[0] for part in parts[1:]] == [
        "`hydrosandbox.cad`", "`hydrosandbox.export`", "`hydrosandbox.health`",
        "`hydrosandbox.importers.gomboc`", "`hydrosandbox.plant`", "`hydrosandbox.reference`",
        "`hydrosandbox.sea`"]
    modules = (hs, hs.cad, hs.export, hs.health, gomboc, hs.plant, hs.reference, hs.sea)
    for part, module in zip(parts, modules, strict=True):
        lines = [line for line in part.splitlines() if line.startswith("- ")]
        assert len(lines) == len(module.__all__)
        for line, name in zip(lines, module.__all__, strict=True):
            assert re.match(rf"- `(class |def )?{re.escape(name)}\b", line), (line, name)
    assert "- `def read_foil(path: str | Path) -> GombocFoil`" in text
    assert "- `def open_step(path: str | Path, placement: Placement, *, declared_at: str | None = None) -> CadSession`" in text
    assert re.search(r"0x[0-9a-fA-F]{4,}", text) is None  # no memory address
    assert str(ROOT) not in text and "/home/" not in text  # no absolute path
    assert "- `class Solve(dt_s: float, reference_speed_ms: float, " in text
    assert (
        "- `def mesh(craft: Craft, solve: Solve, *, store: Store | None = None) -> Mesh`" in text
    )
    assert "- `class Joint(name: str, at_m: Vec3, axis: Vec3, *, limits_deg: " in text
    assert "`BODY`" not in text and "class FrameTree" not in text and "Servo" not in text
    assert "- `export`: module, `hydrosandbox.export`" in text


# Added in the fix wave: the public surface holds together (review issue 11).

def test_the_public_surface_exports_the_types_and_lists_the_verbs():
    import hydrosandbox as hs
    for name in ("LatticeMesh", "Loft", "GateReport", "GateResult", "Description", "Joint", "Part",
                 "Mount", "FirstOrder", "Thing", "LiftingPart", "Vec3", "Mat3", "to_document", "from_document", "identity",
                 "Shape", "TypedShape", "Corner", "Station", "StationFrames"):
        assert name in hs.__all__ and hasattr(hs, name), name
    text = (Path(__file__).parents[1] / "docs" / "interface.md").read_text()
    for verb in ("def part(self, craft: Craft, name: str, *, store: Store | None = None) -> PartMesh", "def with_part(",
                 "def thing(", "def joint_load_of(self, joint: Joint)",
                 "def resolve(",
                 "def of(self, part: LiftingPart) -> LatticeMesh"):
        assert verb in text, verb
