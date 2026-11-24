# tests/solver/device/conftest.py
"""The fixture of the device tests: the CUDA device of Warp. With no CUDA device the tests that
take it fail with `hs.NoDevice`; they do not skip (design 19.27, decision 13)."""

from typing import Any

import pytest

from hydrosandbox.solver.device import runtime


@pytest.fixture(scope="session")
def gpu() -> Any:
    """The device `"cuda:0"` of Warp (`runtime.start(None)`)."""
    return runtime.start(None)
