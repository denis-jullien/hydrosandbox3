"""The Hopsan model of the POC hydraulics is in the repository, and its FMU is that of the sheets."""

import hashlib
import re
from pathlib import Path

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


def test_no_tool_names_a_scratch_folder():
    for path in (HYDRAULICS / "tools").rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            assert b"claude-scratch" not in path.read_bytes(), path
