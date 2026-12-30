"""The tables of the flow of the pods (form B of the pods design) against the full panel solve
(form C): the MiniPOC. The limit of the design is 0.5 % of the foil loads."""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest
from helpers import wing_layout
from trim_craft import minipoc_craft

import hydrosandbox as hs
from hydrosandbox.handles import BODY
from hydrosandbox.sim.simulator import STRAIGHT_WAKE_SPANS, captive_solve, largest_span_m
from hydrosandbox.solver.bodies import Slices, body_of
from hydrosandbox.solver.pod_flow import PodPlace, pod_flow, solved
from hydrosandbox.solver.reference.step import FlowSettings, FlowState, StepInput, StepOutput, step

LIMIT = 0.005


@pytest.fixture(scope="module")
def boat():
    sim = minipoc_craft(transition="tripped", open_water=False).sim
    lay, solve = sim.layout, dataclasses.replace(sim.solve, free_surface="none")
    items = sim._appendages
    assert items is not None
    return lay, solve, items.places(), largest_span_m(lay)


@pytest.mark.parametrize("name", ["level", "pitch", "leeway", "yaw rate", "joints"])
def test_the_tables_give_the_loads_of_the_full_panel_solve(boat, name: str) -> None:
    lay, solve, places, span = boat
    tilt, angles = 6.0 * math.tan(math.radians(3.0)), {}
    nu = np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    if name == "pitch":
        nu[2] = tilt
    elif name == "leeway":
        nu[1] = tilt
    elif name == "yaw rate":
        nu[5] = 0.3
    elif name == "joints":
        angles = dict.fromkeys((*lay.joint_signals, *lay.flap_signals), math.radians(5.0))
    length = STRAIGHT_WAKE_SPANS * span
    table = pod_flow(lay, places, length, solve.wake_core)
    full = solved(lay, places, angles, nu, length, solve.wake_core)
    bare, got, want = (captive_solve(lay, solve, nu, angles, span, pods=pods).loads.part_wrench
                       for pods in (None, table, full))
    size = np.linalg.norm(want[:, :3], axis=1).sum()
    off = np.abs(got - want)[:, :3].max() / size
    print(f"\n{name}: worst part {100 * off:.3f} %, no pods "
          f"{100 * np.abs(bare - want)[:, :3].max() / size:.2f} % of {size:.0f} N")
    assert off < LIMIT < np.abs(bare - want)[:, :3].max() / size


def test_the_wake_read_at_a_few_points_gives_the_loads_of_a_moving_foil(boat) -> None:
    """Heave that goes up and down at 4 Hz, 4 degrees of incidence: the wake read at `STATIONS` x
    `ROUND` points against the wake read at each panel centre."""
    lay, solve, places, span = boat
    length = STRAIGHT_WAKE_SPANS * span

    def every(place: PodPlace):
        centres = place.body.centres + place.nose_m
        return centres, np.eye(len(centres))

    runs = []
    for pods in (pod_flow(lay, places, length, solve.wake_core),
                 pod_flow(lay, places, length, solve.wake_core, reading=every), None):
        settings = FlowSettings(dt_s=0.01, te_fraction=0.2, wake_length_m=2.0, density_kgm3=1025.0,
                                wake_core=solve.wake_core, free_wake_m=None, pods=pods)
        state, out = FlowState.start(lay), []
        for i in range(14):
            heave = 6.0 * math.tan(math.radians(4.0)) * math.sin(2.0 * math.pi * 4.0 * 0.01 * i)
            nu = np.array([6.0, 0.0, heave, 0.0, 0.0, 0.0])
            found = step(lay, settings, state, StepInput(nu=nu, angles={}))
            assert isinstance(found, StepOutput)
            out.append(found.loads.part_wrench)
        runs.append(np.array(out)[1:, :, :3])
    got, want, bare = runs
    size = np.linalg.norm(want, axis=2).sum(axis=1).max()
    off, none = np.abs(got - want).max() / size, np.abs(bare - want).max() / size
    print(f"\nheave: worst part {100 * off:.3f} %, no pods {100 * none:.2f} % of {size:.0f} N")
    assert off < LIMIT < none


def test_a_body_in_the_middle_of_a_wing_makes_a_little_more_lift() -> None:
    """A flat wing (aspect ratio 6) with a body of 1/10 of its span in the middle: 2 to 7 % more
    lift slope than the wing alone. `hoerner1965` chapter VII section 6: tests give about 4 %."""
    chord, half = 0.1, 0.03
    lay = wing_layout(6.0, chord, 4, 40)  # a node line on each side of the body
    length = 16.0 * half
    x = np.linspace(0.0, length, 41)
    around = np.linspace(0.0, math.pi, 41)
    stations = tuple(zip(x.tolist(), (half * np.minimum(
        1.0, (1.6 * np.sin(around)) ** 0.7)).tolist(), strict=True))
    slices = Slices(np.zeros((1, 3)), np.array([half]), length, np.ones(1))
    place = PodPlace(body_of(stations), np.array([0.4 * length, 0.0, 0.0]), BODY, slices)
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     free_surface="none")
    angle = math.radians(2.0)
    nu = 6.0 * np.array([math.cos(angle), 0.0, math.sin(angle), 0.0, 0.0, 0.0])
    pods = pod_flow(lay, (place,), 100.0, solve.wake_core)
    bare, got = (float(captive_solve(lay, solve, nu, {}, 1.0, pods=one).loads.part_wrench[0, 2])
                 for one in (None, pods))
    print(f"\nwing with a body: lift {100 * (got / bare - 1):+.2f} %")
    assert bare < 0.0 and 1.02 < got / bare < 1.07
