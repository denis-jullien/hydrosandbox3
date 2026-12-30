"""The hull forces of `/fcs/view/loads` between two messages (desk hull waves design, check 3)."""

import numpy as np
import pytest
from hs_plant.hull_waves import HullWaves

from hydrosandbox import HullContact


def _hull(lift, *, wet=True):
    x = np.linspace(0.0, 1.5, 4)
    place = np.stack([x, 0 * x + 0.4, 0 * x, 0 * x + 0.2], axis=1) * wet
    return HullContact(np.zeros(6), np.zeros(4), 0.0, place, np.asarray(lift, float) * wet)


@pytest.mark.parametrize("dt_s, steps", [(0.005, 4), (0.0125, 2), (0.02, 1), (0.05, 1)])
def test_the_page_gets_the_full_impulse(dt_s, steps):
    """The force of a message times its time is the sum of force times step, also for a touch that
    ends between two messages."""
    waves, given, shown = HullWaves(dt_s), 0.0, 0.0
    assert waves.period_s == pytest.approx(steps * dt_s) and not waves.active
    since, now = 99, np.zeros(0)
    for k in range(60):
        wet = 7 <= k < 7 + 11
        lift = [100.0 + k, 50.0, -20.0, 5.0]
        waves.add({"port": _hull(lift, wet=wet)})
        given += wet * sum(lift) * dt_s
        since += 1
        if waves.active and since >= steps:
            now, place = waves.take()
            since = 0
            assert place.shape == (len(now), 4)
        shown += now.sum() * dt_s
    assert shown == pytest.approx(given, rel=1e-12) and not waves.active


def test_two_stations_are_one_value_with_their_place_and_width():
    waves = HullWaves(0.02)
    waves.add({"stbd": _hull([0] * 4, wet=False), "port": _hull([10.0, 30.0, 0.0, 0.0])})
    lift, place = waves.take()
    assert lift.tolist() == [40.0]  # a value with no force is left out
    assert place[0].tolist() == pytest.approx([0.25, 0.4, 0.0, 2.0])  # 4 stations of 0.5 m
    waves.clear()
    assert not waves.active
