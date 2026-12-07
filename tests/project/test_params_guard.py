"""The guard against personal params files (decision C1, ruling R6).

A params file of a person in a guarded folder changes the values of a craft in each test. The
guard stops the session when git does not track such a file. The params files of the guide
(`examples/guide`) are tracked on purpose: they pass."""

import shutil
import subprocess
from pathlib import Path

import pytest
from params_guard import untracked, untracked_params_files

from hydrosandbox.project.params import GUARDED, params_files_in

ROOT = Path(__file__).resolve().parents[2]


def _git(folder: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True)


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    return path


def test_params_files_in_guarded_folders_only(tmp_path: Path) -> None:
    wanted = [_touch(tmp_path / folder / "x.params.json") for folder in GUARDED]
    _touch(tmp_path / "other" / "x.params.json")
    _touch(tmp_path / "vessels" / "y.json")
    assert params_files_in(tmp_path) == sorted(wanted)


def test_gitignore_ignores_personal_params_not_the_guide() -> None:
    if shutil.which("git") is None:
        pytest.skip("no git")
    def ignored(name: str) -> int:
        return subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", name],
                              check=False, capture_output=True).returncode
    assert ignored("vessels/minipoc/minipoc.params.json") == 0
    assert ignored("examples/guide/boat/boat.params.json") == 1


@pytest.mark.skipif(shutil.which("git") is None, reason="no git")
def test_only_untracked_files_are_listed(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    kept = _touch(tmp_path / "examples" / "guide" / "boat.params.json")
    mine = _touch(tmp_path / "vessels" / "mine.params.json")
    _git(tmp_path, "add", "-f", "examples/guide/boat.params.json")
    _git(tmp_path, "commit", "-q", "-m", "x")
    assert params_files_in(tmp_path) == sorted([kept, mine])
    assert untracked_params_files(tmp_path) == [mine]


def test_no_git_lists_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    files = [_touch(tmp_path / "vessels" / "mine.params.json")]
    monkeypatch.setenv("PATH", "")
    assert untracked(tmp_path, files) == []


@pytest.mark.skipif(shutil.which("git") is None, reason="no git")
def test_not_a_work_tree_lists_nothing(tmp_path: Path) -> None:
    files = [_touch(tmp_path / "vessels" / "mine.params.json")]
    assert untracked(tmp_path, files) == []
