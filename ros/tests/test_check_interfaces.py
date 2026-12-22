"""The check that `build-ros` runs first (`ros/scripts/check_interfaces.py`)."""

import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_interfaces.py"


def _check(folder: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT)], check=False, capture_output=True,
                          text=True, env={**os.environ, "FCS_APPS_INTERFACES_SRC": str(folder)})


def test_a_folder_with_a_package_file_is_accepted(tmp_path):
    (tmp_path / "package.xml").write_text("<package/>")
    done = _check(tmp_path)
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_a_wrong_folder_stops_with_the_variable_the_repository_and_the_path(tmp_path):
    for folder, why in ((tmp_path / "none", "does not exist"), (tmp_path, "has no package.xml")):
        done = _check(folder)
        assert done.returncode == 1
        for text in (why, str(folder), "FCS_APPS_INTERFACES_SRC", "FCS_SANDBOX2",
                     "fcs-sandbox2, branch hs3-contract"):
            assert text in done.stderr
