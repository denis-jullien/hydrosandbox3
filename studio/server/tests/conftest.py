"""The fixtures of each test of the server tier."""

import pytest
from hydrosandbox_studio.registry import RUN_VARIABLE


@pytest.fixture(autouse=True)
def run_folder(tmp_path, monkeypatch):
    """The run folder of the studio servers of each test: a folder of `tmp_path`. So no test
    writes into the run folder of the user, and a child process of a test gets the same
    folder. The folder is made at its first use."""
    folder = tmp_path / "run"
    monkeypatch.setenv(RUN_VARIABLE, str(folder))
    return folder
