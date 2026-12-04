"""The march check of the wake core (design 19.15): the case of record item 9. A march of the
reference (78 s on one process): marker `reference_slow`, `pixi run test-reference`."""

import pytest

from scripts import validate_stage2a as script

pytestmark = [pytest.mark.validation_slow, pytest.mark.reference_slow]


def test_from_half_a_second_no_one_step_difference_of_the_elevator_load_is_above_2_percent():
    """Record item 9 with the core, measured from 0.5 s (`CROSSING_FROM_S`): no one-step
    difference of the elevator Fz is above 2 % of its amplitude, and the largest is below 1 N.
    The steps before 0.5 s, when the first wake rows reach the elevator, are not checked."""
    # The reference boat in heave Sine(0.1, 0.3, 2 Hz) at 6 m/s, 1.5 s, the default
    # configuration (the core of walree1999 §5.2, delta_v 1.0). With no core the largest
    # one-step difference of the elevator Fz is 57.8 N, at 12 steps above 2 % of the amplitude
    # (record item 9). The limit of 2 % is the record measure of design 19.10; it has no source.
    # The limit of 1 N is a limit of the plan with no source, above the prototype value 0.38 N
    # (design 19.15).
    elevator = script.wake_crossing("default")["elevator_fz"]
    assert elevator["steps_above_2_percent"] == 0
    assert elevator["largest_one_step_difference_n"] < 1.0
