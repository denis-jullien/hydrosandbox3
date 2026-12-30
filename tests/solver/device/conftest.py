"""Fixtures of the device solver tests."""
import numpy as np
import pytest


@pytest.fixture
def no_early_blocks(monkeypatch):
    """No block is made before the band is missed (trigger 3 of the `step` module docstring is
    off): the tests of the second run of a step need a step that misses."""
    from hydrosandbox.solver.device import step
    monkeypatch.setattr(step, "EARLY_BAND", np.inf)
