"""The loads of the elements of the MiniPOC made from its two `.foil` files (design 6.4; ruling
W7 of the stage 3 plan): the front foil has four elements (`WingOBPort`, `WingIBPort`,
`WingIBStbd`, `WingOBStbd`), each strut one. On the two engines.

The sum of the four element loads of the front foil is the load of the front foil: within
round-off on the reference engine (fp64), within `RUN_BAND` on the GPU engine (fp32;
`solver.device.compare.RUN_BAND`, the band of a load of the two engines in
`tests/sim/test_engine.py`: a force (moment) component over the largest force (moment) size of a
part in that run)."""

from functools import cache
from typing import Any, Literal

import numpy as np
import pytest
from foil_files import WING, minipoc_craft

import hydrosandbox as hs
from hydrosandbox.solver.device.compare import RUN_BAND

FL = hs.flight
# "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
SOLVE = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.5, 8.0), free_surface="none")
ROUND_OFF = 1e-12
"""The sum of the element loads against the part load on the reference engine: the same fp64
terms added in another order."""
CAPTIVE = hs.Captive({FL.surge: 6.0, FL.heave: 0.2})
ROLL_RATE = 0.5
"""rad/s: the roll rate of the march of `test_a_roll_rate_puts_more_lift_on_the_side_that_goes_down`."""
STEPS = 5


@cache
def _craft() -> tuple[hs.Craft, hs.Mesh]:
    craft = minipoc_craft()
    return craft, hs.mesh(craft, SOLVE)


@cache
def _sim(engine: Literal["reference", "warp"]) -> hs.Simulator:
    craft, mesh = _craft()
    return hs.build(craft, mesh, SOLVE.with_(engine=engine))


@cache
def _march(engine: Literal["reference", "warp"], roll_rate: float) -> hs.Result:
    case = hs.Prescribed({FL.surge: 6.0, FL.heave: 0.2, FL.roll_rate: roll_rate},
                         duration_s=(STEPS - 1) * SOLVE.dt_s)
    return _sim(engine).prescribed(case)


def _band(result: hs.Result, engine: str) -> tuple[float, float]:
    """The largest force (N) and moment (N m) difference that the element sum may have: the
    round-off of the reference, or `RUN_BAND` of the largest force (moment) size of a part."""
    craft, _ = _craft()
    if engine == "reference":
        front = result.loads.of(craft.part("front_foil", hs.Foil)).wrench_body
        return (ROUND_OFF * float(np.linalg.norm(front[..., :3], axis=-1).max()),
                ROUND_OFF * float(np.linalg.norm(front[..., 3:], axis=-1).max()))
    wrenches = [result.loads.of(part).wrench_body for part in craft.lifting_parts()]
    return (RUN_BAND * max(float(np.linalg.norm(w[..., :3], axis=-1).max()) for w in wrenches),
            RUN_BAND * max(float(np.linalg.norm(w[..., 3:], axis=-1).max()) for w in wrenches))


def _sums_to_the_part(result: hs.Result, engine: str) -> list[Any]:
    """The four element loads of the front foil; their sum is the part load in the band."""
    craft, _ = _craft()
    front = craft.part("front_foil", hs.Foil)
    part = result.loads.of(front)
    elements = [result.loads.element(front, name) for name in WING]
    total = np.sum([item.wrench_body for item in elements], axis=0)
    force, moment = _band(result, engine)
    assert float(np.abs(total[..., :3] - part.wrench_body[..., :3]).max()) <= force
    assert float(np.abs(total[..., 3:] - part.wrench_body[..., 3:]).max()) <= moment
    strips = np.concatenate([item.strip_force_n for item in elements], axis=-2)
    assert strips.tobytes() == part.strip_force_n.tobytes()   # the strips in the order of the part
    for item in elements:
        assert float(np.linalg.norm(item.wrench_body[..., :3], axis=-1).min()) > 1.0
    return elements


def _one_element_parts(result: hs.Result) -> None:
    """A part with one element: its element gives the record of the part (bit for bit)."""
    craft, _ = _craft()
    for name, element in (("front_strut_port", "StrutPort"), ("front_strut_stbd", "StrutStbd"),
                          ("rudder_port", "AftStrut")):
        part = craft.part(name, hs.Strut)
        assert result.loads.element(part, element) is result.loads.of(part)


def test_the_four_elements_of_the_front_foil_add_up_to_the_front_foil_on_the_reference():
    result = _sim("reference").captive(CAPTIVE)
    _sums_to_the_part(result, "reference")
    _one_element_parts(result)


@pytest.mark.gpu
def test_the_four_elements_of_the_front_foil_add_up_to_the_front_foil_on_the_gpu(gpu):
    result = _sim("warp").captive(CAPTIVE)
    device = _sums_to_the_part(result, "warp")
    _one_element_parts(result)
    # The element loads of the two engines are in the run band of each other.
    reference = _sums_to_the_part(_sim("reference").captive(CAPTIVE), "reference")
    force, moment = (value / ROUND_OFF * RUN_BAND for value in _band(
        _sim("reference").captive(CAPTIVE), "reference"))
    for a, b in zip(device, reference, strict=True):
        assert float(np.abs(a.wrench_body[:3] - b.wrench_body[:3]).max()) <= force
        assert float(np.abs(a.wrench_body[3:] - b.wrench_body[3:]).max()) <= moment


def _side(name: str) -> float:
    """The body y (starboard positive) of the middle of the strips of the element `name` of the
    front foil: from the node eta of the lattice and the strip points of the layout."""
    craft, mesh = _craft()
    front = craft.part("front_foil", hs.Foil)
    (element,) = [item for item in mesh.shape_of(front).elements if item.name == name]
    eta = mesh.of(front).eta
    inside = (eta[:-1] >= element.eta_from) & (eta[1:] <= element.eta_to)
    lay = _sim("reference").layout
    points = lay.strip_point[lay.strip_part == lay.part_names.index("front_foil")]
    return float(points[inside, 1].mean())


@pytest.mark.parametrize("engine", ["reference", pytest.param("warp", marks=pytest.mark.gpu)])
def test_a_roll_rate_puts_more_lift_on_the_side_that_goes_down(engine, request):
    if engine == "warp":
        request.getfixturevalue("gpu")
    # Body axes: x forward, y starboard, z down. A positive roll rate turns about +x: a point at
    # +y moves toward +z (down). So the outboard element at +y meets the water from below, its
    # angle of attack grows and its lift (toward -z) grows: its Fz is more negative than that of
    # the outboard element at -y. A negative roll rate gives the opposite. The file is not
    # symmetric (ruling W2), so the test compares the two signs of the rate.
    craft, _ = _craft()
    front = craft.part("front_foil", hs.Foil)
    starboard, port = sorted(("WingOBPort", "WingOBStbd"), key=_side, reverse=True)
    assert _side(starboard) > 0.2 and _side(port) < -0.2
    difference = {}
    for rate in (ROLL_RATE, -ROLL_RATE):
        result = _march(engine, rate)
        assert result.time_s is not None and len(result.time_s) == STEPS
        _sums_to_the_part(result, engine)                         # at each step
        down = result.loads.element(front, starboard).wrench_body[:, 2]
        up = result.loads.element(front, port).wrench_body[:, 2]
        difference[rate] = down - up
    assert np.all(difference[ROLL_RATE] < 0.0), difference
    assert np.all(difference[-ROLL_RATE] > 0.0), difference
