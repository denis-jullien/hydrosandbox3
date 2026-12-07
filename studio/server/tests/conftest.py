"""The fixtures of each test of the server tier."""

import os
import tempfile

import pytest
from hydrosandbox_studio.registry import RUN_VARIABLE

# The default folder of the kept results of `hs lsp` and `hs studio` (decision A2): one temporary
# folder for the session, shared by the workers. Not XDG_CACHE_HOME: Warp keeps its kernels there.
os.environ.setdefault("HYDROSANDBOX_KEPT", tempfile.mkdtemp(prefix="hs-test-kept-"))


@pytest.fixture(autouse=True)
def run_folder(tmp_path, monkeypatch):
    """The run folder of the studio servers of each test: a folder of `tmp_path`. So no test
    writes into the run folder of the user, and a child process of a test gets the same
    folder. The folder is made at its first use."""
    folder = tmp_path / "run"
    monkeypatch.setenv(RUN_VARIABLE, str(folder))
    return folder
