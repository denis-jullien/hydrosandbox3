"""The guard of the test sessions against personal params files (decision C1, ruling R6).

A params file (`*.params.json`) in a guarded folder changes the values of a craft in each test.
Git ignores them, but the guide has two on purpose (`examples/guide`, tracked). So the guard
lists the files that git does not track. It lives in `tests/`, not in `src/`: git is a policy of
the tests, not of the package. With no `git` on PATH, or with a root that is not a work tree (an
archive of the source), the guard does nothing; `tests/baseline/test_frozen_keys.py` skips in
the same cases."""

import shutil
import subprocess
from pathlib import Path

import pytest

from hydrosandbox.project.params import params_files_in

MESSAGE = ("move it out of the repository or delete it: it changes the values of the craft in "
           "each test")


def untracked(root: Path, files: list[Path]) -> list[Path]:
    """The files of `files` that git of `root` does not track. Empty when `git` is not on PATH
    or `root` is not a work tree: then nothing is known."""
    git = shutil.which("git")
    if git is None or not files:
        return []
    found = subprocess.run([git, "-C", str(root), "ls-files", "-z", "--", "*.params.json"],
                           capture_output=True, check=False)
    if found.returncode != 0:
        return []
    tracked = {(root / name.decode()).resolve() for name in found.stdout.split(b"\0") if name}
    return [path for path in files if path.resolve() not in tracked]


def untracked_params_files(root: Path) -> list[Path]:
    """The params files of the guarded folders of `root` that git does not track."""
    return untracked(root, params_files_in(root))


def stop_on_params_files(root: Path) -> None:
    """Stop the session (exit code 2) when `untracked_params_files(root)` is not empty."""
    files = untracked_params_files(root)
    if files:
        lines = "\n".join(f"  {path}" for path in files)
        pytest.exit(f"params files in the repository:\n{lines}\n{MESSAGE}", returncode=2)
