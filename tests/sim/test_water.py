"""The water of a step (`sim.water`, design 19.45): the value and its solver arguments."""

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.sea.frame import SeaFrame
from hydrosandbox.sim.water import Calm, GustStep, solver_arguments
from hydrosandbox.solver.sea_step import SeaStep
from hydrosandbox.solver.surface import pose_of

POSE = pose_of(0.4, 0.0, 0.0)
GUST = hs.SineGust(amplitude_ms=(0.0, 0.0, 0.1), wavelength_m=2.0, along=(2.0, 0.0, 0.0),
                   phase_rad=0.5)
SHIFT = np.array([0.03, 0.0, 0.0])
SEA_STEP = SeaStep(hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=30.0, frequencies=4, directions=4),
                             seed=3),
                   SeaFrame(np.zeros(3), np.eye(3), 0.0), POSE)


def test_calm_water_gives_its_plane_and_nothing_else():
    assert solver_arguments(Calm(None)) == (None, None, None, None)
    gust, shift, pose, sea = solver_arguments(Calm(POSE))
    assert (gust, shift, sea) == (None, None, None) and pose is POSE


def test_a_gust_step_gives_the_gust_its_origin_and_its_plane():
    gust, shift, pose, sea = solver_arguments(GustStep(GUST, SHIFT, POSE))
    assert gust is GUST and shift is not None and np.array_equal(shift, SHIFT)
    assert pose is POSE and sea is None
    assert solver_arguments(GustStep(GUST, SHIFT, None))[2] is None


def test_a_sea_step_gives_its_own_plane_as_the_pose():
    gust, shift, pose, sea = solver_arguments(SEA_STEP)
    assert (gust, shift) == (None, None) and pose is SEA_STEP.plane and sea is SEA_STEP


def test_a_gust_step_refuses_an_origin_that_is_not_three_values():
    with pytest.raises(ValueError, match=r"shift_m"):
        GustStep(GUST, np.zeros((2, 3)), None)


@pytest.mark.parametrize("given", [None, POSE])
def test_a_value_that_is_not_a_water_is_a_fault_of_the_code(given):
    with pytest.raises(TypeError, match="Calm"):
        solver_arguments(given)  # pyright: ignore[reportArgumentType]
