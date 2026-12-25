"""The Hopsan model of the POC hydraulics is in the repository, and its FMU is that of the sheets."""

import hashlib
import re
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HYDRAULICS = ROOT / "vessels/poc/hydraulics"
SHEETS = ("flap_actuator", "rake_actuator", "yaw_actuator", "supply", "poc_fmu", "poc_replay")


def sources(path: Path) -> dict[str, str]:
    """Read the table rows `| <path> | <sha256> |` of SOURCES.md."""
    rows = re.findall(r"^\|\s*(\S+)\s*\|\s*([0-9a-f]{64})\s*\|\s*$", path.read_text(), re.MULTILINE)
    return dict(rows)


def test_the_fmu_is_that_of_the_sheets():
    # SOURCES.md is written by export_fmu.py with the FMU: an edited sheet or FMU differs from it
    rows = sources(HYDRAULICS / "SOURCES.md")
    assert set(rows) == {"poc_fmu.fmu", *(f"models/{n}.hmf" for n in SHEETS)}
    for name, sha in rows.items():
        assert hashlib.sha256((HYDRAULICS / name).read_bytes()).hexdigest() == sha, name


def test_another_sheet_needs_another_output(tmp_path):
    # With the default output, `SOURCES.md` would give the hash of a sheet that is not the source.
    # The sheet of this test does not exist, so a tool without the check cannot write the FMU.
    done = subprocess.run(
        [sys.executable, str(HYDRAULICS / "tools/export_fmu.py"), str(tmp_path / "other.hmf")],
        capture_output=True, text=True, check=False)
    assert done.returncode != 0
    assert "give another output file" in done.stderr and "Traceback" not in done.stderr


@pytest.mark.parametrize("missing", ["POC_INPUT_START_PATCH", "POC_FREE_MODEL_PATCH"])
def test_an_export_without_a_patch_of_the_wrapper_is_refused(missing, monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))   # the tool adds its folder
    check = runpy.run_path(str(HYDRAULICS / "tools/export_fmu.py"))["check_patches"]
    both = "/* POC_INPUT_START_PATCH */ /* POC_FREE_MODEL_PATCH */"
    check(both)
    with pytest.raises(RuntimeError, match=missing):
        check(both.replace(missing, ""))


def test_no_tool_names_a_scratch_folder():
    for path in (HYDRAULICS / "tools").rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            assert b"claude-scratch" not in path.read_bytes(), path
