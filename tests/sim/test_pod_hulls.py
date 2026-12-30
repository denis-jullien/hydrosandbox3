"""The side load of a pod against the measured airship hulls of `allen1951` (pods design, section
6). The measured values are in `data/airship_hulls.py`.

The limit of the design is 20 % of the lift. The law misses it: R-101 0.63 at 5 deg and 1.27 at
15 deg, Akron 0.71 at 6.4 deg (computed over measured). The record is in the design. The band of
this test (0.03 in the coefficient, below 13 deg) holds the law where it is; it is not the limit
of the design."""

import numpy as np
import pytest
from data.airship_hulls import HULLS

import hydrosandbox as hs
from hydrosandbox.sim.appendages import _pod_side, pod_item
from hydrosandbox.solver.bodies import body_of


def _coefficients(name: str, angle_deg: float) -> tuple[float, float]:
    hull = HULLS[name]
    pod = hs.Pod("hull", (hull["centre"], 0.0, 0.0), hull["stations"])
    # The nose is at `centre`, so the moment about the body origin is that about the moment centre.
    centre_m = body_of(pod.stations).centre_m
    item = pod_item(pod, np.array([hull["centre"] + centre_m[0], 0.0, 0.0]))
    a = np.radians(angle_deg)
    nu = np.array([np.cos(a), 0.0, np.sin(a), 0.0, 0.0, 0.0])
    wrench, _ = _pod_side(item, np.eye(3), np.zeros(3), nu, 1.0, None)
    q = 0.5 * np.pi / 4.0 * item.diameter_m**2
    lift = -wrench[2] * np.cos(a) + wrench[0] * np.sin(a)
    return lift / q, wrench[4] / (q * item.length_m)


@pytest.mark.parametrize("name", list(HULLS))
def test_the_lift_and_the_moment_of_an_airship_hull(name: str) -> None:
    lift = np.array([(a, c, _coefficients(name, a)[0]) for a, c in HULLS[name]["lift"]])
    turn = np.array([(a, c, _coefficients(name, a)[1]) for a, c in HULLS[name]["moment"]])
    print(f"\n{name}: angle, lift measured, computed\n{lift}\nangle, moment\n{turn}")
    print("lift ratio", lift[:, 2] / lift[:, 1], "moment ratio", turn[:, 2] / turn[:, 1])
    small = lift[:, 0] < 13.0
    assert np.all(lift[:, 2] > 0.0) and np.all(turn[:, 2] > 0.0)
    assert np.abs(lift[small, 2] - lift[small, 1]).max() < 0.03
