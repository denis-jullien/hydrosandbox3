"""The fixtures of each test of the server tier."""

import os
import shutil
import tempfile
from pathlib import Path

import pytest
from hydrosandbox_studio.registry import RUN_VARIABLE
from params_guard import stop_on_params_files

# The default folder of the kept results of `hs lsp` and `hs studio` (decision A2): one temporary
# folder for the session. The controller (or a run with no xdist) makes it and assigns the
# variable (an exported value does not reach the tests); a worker inherits it. Not
# XDG_CACHE_HOME: Warp keeps its kernels there.
REPO_ROOT = Path(__file__).resolve().parents[3]
KEPT_FOLDER = None
"""The folder of the kept results of this session, made by this process (None in a worker)."""

if "PYTEST_XDIST_WORKER" not in os.environ:
    KEPT_FOLDER = tempfile.mkdtemp(prefix="hs-test-kept-")
    os.environ["HYDROSANDBOX_KEPT"] = KEPT_FOLDER


def pytest_sessionstart(session):
    """Stop the session when git does not track a params file in a guarded folder (C1, R6).
    On a worker of pytest-xdist this runs too: the stop is the same."""
    stop_on_params_files(REPO_ROOT)


def pytest_unconfigure(config):
    """Remove the folder of the kept results at the end of the session."""
    if KEPT_FOLDER is not None:
        shutil.rmtree(KEPT_FOLDER, ignore_errors=True)



@pytest.fixture(autouse=True)
def run_folder(tmp_path, monkeypatch):
    """The run folder of the studio servers of each test: a folder of `tmp_path`. So no test
    writes into the run folder of the user, and a child process of a test gets the same
    folder. The folder is made at its first use."""
    folder = tmp_path / "run"
    monkeypatch.setenv(RUN_VARIABLE, str(folder))
    return folder
