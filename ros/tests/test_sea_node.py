"""The sea node `hs_sea` (`hs_scene.sea_node`; live desk design 7.4): its parameters make a sea of
the core, a change goes out on `/fcs/sea` after a short wait, and a sea that the plant would refuse
(too many waves during a fade, another water depth) is not sent as it is.

One process, the zenoh router of the session (conftest): the sea node and a fake plant. The fake
plant holds the `Fade` of the real plant (`hydrosandbox.plant.fade`), so it refuses what the real
plant refuses. Its clock moves only when the test moves it. No GPU.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus
from hs_interfaces.msg import PlantSea, SeaTable
from hs_plant.convert import plant_sea_msg, sea_of, stamp
from hs_scene.sea import SPECS, make_sea
from hs_scene.sea_node import DEBOUNCE_S, STATUS_NAME, SeaNode
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rosgraph_msgs.msg import Clock

import hydrosandbox as hs
from hydrosandbox.plant.fade import Fade

pytestmark = pytest.mark.usefixtures("ros_context")

LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                     durability=DurabilityPolicy.TRANSIENT_LOCAL)
VALUES = {name: spec.default for name, spec in SPECS.items()}


# the sea of the parameters --------------------------------------------------------------------


def test_the_parameters_make_the_sea_of_the_core():
    values = VALUES | {"sea": "spectrum", "waves.height": 0.2, "waves.period": 2.5, "seed": 1,
                       "swell.height": 0.1, "swell.period": 4.0, "swell.from": 40.0}
    made = make_sea(values, None)
    asked = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0), hs.Swell(0.1, 4.0, from_deg=40.0), seed=1)
    assert made == asked and len(asked) == 450  # the gate sea of scripts/plant_gate.py
    alone = make_sea(values | {"swell.height": 0.0}, 12.0)
    assert alone == hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0), seed=1)
    assert alone is not None and alone.depth_m == 12.0
    long_crested = make_sea(values | {"swell.height": 0.0, "waves.s_max": 0.0}, None)
    assert long_crested == hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0, s_max=None), seed=1)


def test_a_regular_sea_a_calm_sea_and_no_height():
    values = VALUES | {"sea": "regular", "waves.height": 0.4, "waves.period": 3.0,
                       "waves.from": 90.0, "swell.height": 0.5}
    assert make_sea(values, None) == hs.Sea.regular(height_m=0.4, period_s=3.0, from_deg=90.0)
    assert make_sea(values | {"sea": "calm"}, None) is None
    assert make_sea(values | {"waves.height": 0.0}, None) is None
    assert make_sea(values | {"sea": "spectrum", "waves.height": 0.0, "swell.height": 0.0},
                    None) is None


# the node -------------------------------------------------------------------------------------


class Rig:
    """The sea node, the fake plant and the executor."""

    def __init__(self, run_sea: hs.Sea | None = None, *, plant: bool = True, **values: Any) -> None:
        self.sea = SeaNode(parameter_overrides=[
            Parameter(name.replace("__", "."), value=value) for name, value in values.items()])
        self.node = Node("hs_sea_test")
        self.executor = SingleThreadedExecutor()
        self.executor.add_node(self.sea)
        self.executor.add_node(self.node)
        self.fade = Fade(run_sea, run_sea, -5.0, 5.0)
        self.time_s = 0.0
        self.tables: list[hs.Sea | None] = []
        self.refused: list[str] = []
        self.statuses: list[DiagnosticStatus] = []
        self.clock = self.node.create_publisher(Clock, "/clock", 1)
        self.out = self.node.create_publisher(PlantSea, "/fcs/plant/sea", LATCHED)
        self.node.create_subscription(DiagnosticArray, "/diagnostics", self._on_diagnostics, 10)
        if plant:
            self.start_plant()

    def start_plant(self) -> None:
        self.publish()
        self.node.create_subscription(SeaTable, "/fcs/sea", self._on_sea, LATCHED)

    def publish(self) -> None:
        self.out.publish(plant_sea_msg(self.fade, self.time_s, 0))

    def _on_sea(self, message: SeaTable) -> None:
        self.tables.append(sea_of(message))
        try:
            self.fade = self.fade.changed(self.tables[-1], self.time_s)
        except hs.InvalidDefinition as error:
            self.refused.append(error.message)
        else:
            self.publish()

    def _on_diagnostics(self, message: DiagnosticArray) -> None:
        self.statuses += [s for s in message.status if s.name == STATUS_NAME]

    def set(self, **values: Any) -> bool:
        return self.sea.set_parameters_atomically([
            Parameter(name.replace("__", "."), value=value) for name, value in values.items()
        ]).successful

    def spin_until(self, condition: Callable[[], bool], timeout_s: float = 10.0) -> None:
        end = time.monotonic() + timeout_s
        while not condition():
            assert time.monotonic() < end, "the condition did not come in time"
            self.executor.spin_once(timeout_sec=0.01)

    def spin_for(self, wall_s: float) -> None:
        end = time.monotonic() + wall_s
        while time.monotonic() < end:
            self.executor.spin_once(timeout_sec=0.01)

    def move_to(self, time_s: float) -> None:
        self.time_s = time_s
        self.clock.publish(Clock(clock=stamp(time_s)))

    def says(self, words: str) -> Callable[[], bool]:
        return lambda: bool(self.statuses) and words in self.statuses[-1].message

    def close(self) -> None:
        self.executor.shutdown()
        self.sea.destroy_node()
        self.node.destroy_node()


@pytest.fixture
def rig() -> Iterator[Callable[..., Rig]]:
    made: list[Rig] = []

    def make(*args: Any, **options: Any) -> Rig:
        made.append(Rig(*args, **options))
        return made[-1]

    yield make
    for each in made:
        each.close()


def test_each_parameter_has_its_range_unit_and_choices(rig):
    node = rig(plant=False).sea
    for name, spec in SPECS.items():
        descriptor = node.describe_parameter(name)
        assert descriptor.description == spec.text
        given = json.loads(descriptor.additional_constraints or "{}")
        if spec.choices:
            assert given == {"enum": list(spec.choices)}
            continue
        assert given == ({"unit": spec.unit} if spec.unit else {})
        [span] = (descriptor.floating_point_range if isinstance(spec.default, float)
                  else descriptor.integer_range)
        assert (span.from_value, span.to_value) == (spec.low, spec.high)


def test_the_node_sends_nothing_until_a_sea_is_chosen(rig):
    run_sea = hs.Sea.regular(height_m=0.2, period_s=3.0, from_deg=0.0)
    r = rig(run_sea)
    assert r.set(waves__height=0.5)  # the shape alone: the sea of the run stays
    r.spin_for(2.0 * DEBOUNCE_S)
    assert r.tables == [] and r.says("unchanged")()


def test_quick_changes_go_out_as_one_sea(rig):
    r = rig()
    r.spin_until(lambda: r.sea.count_subscribers("/fcs/sea") > 0)
    assert r.set(sea="regular", waves__height=0.2)
    r.spin_for(0.3 * DEBOUNCE_S)
    assert r.set(waves__height=0.3)
    r.spin_until(lambda: len(r.tables) > 0)
    r.spin_for(2.0 * DEBOUNCE_S)
    [sea] = r.tables
    assert sea is not None and sea.amplitude_m.tolist() == [0.15]
    r.spin_until(r.says("in use"))


def test_a_change_during_a_fade_waits_when_the_plant_would_refuse_it(rig):
    r = rig()
    assert r.set(sea="spectrum", swell__height=0.1)  # 450 waves
    r.spin_until(lambda: len(r.tables) == 1)
    r.move_to(1.0)
    assert r.set(seed=2)  # 450 more: 900 in the fade, below 1024
    r.spin_until(lambda: len(r.tables) == 2)
    r.move_to(2.0)
    assert r.set(seed=3)  # 1350 in the fade: it must wait
    r.spin_until(r.says("waits for the end of the fade"))
    r.spin_for(0.5)
    assert len(r.tables) == 2
    end = r.fade.start_s + r.fade.length_s
    r.time_s = end + 0.01
    for _ in range(20):
        r.move_to(end + 0.01)
        r.spin_for(0.05)
    assert len(r.tables) == 3 and r.refused == []
    asked = VALUES | {"sea": "spectrum", "swell.height": 0.1, "seed": 3}
    assert r.fade.new == make_sea(asked, None)


def test_the_sea_takes_the_water_depth_of_the_plant(rig):
    r = rig(hs.Sea.regular(height_m=0.2, period_s=3.0, from_deg=0.0, depth_m=20.0))
    r.spin_for(0.5)
    assert r.set(sea="regular")
    r.spin_until(lambda: len(r.tables) > 0)
    assert r.refused == [] and r.tables[-1] is not None and r.tables[-1].depth_m == 20.0


def test_a_plant_that_starts_later_gets_the_sea(rig):
    r = rig(plant=False, sea="regular", waves__height=0.4)
    r.spin_until(r.says("no plant"))
    r.start_plant()
    r.spin_until(lambda: r.fade.new is not None)
    r.spin_until(r.says("in use"))
    assert r.refused == [] and r.fade.new is not None
    assert r.fade.new.amplitude_m.tolist() == [0.2]


def test_the_sea_of_another_sender_stays(rig):
    r = rig()
    assert r.set(sea="regular")
    r.spin_until(r.says("in use"))
    count = len(r.tables)
    r.fade = r.fade.changed(None, r.time_s)  # a gate or a test sent calm water
    r.publish()
    r.spin_until(r.says("another sender"))
    r.spin_for(2.0 * DEBOUNCE_S)
    assert len(r.tables) == count and r.fade.new is None


def test_a_sea_that_the_core_refuses_is_not_set(rig):
    r = rig(sea="spectrum")
    before = r.sea.get_parameter("waves.period").value
    result = r.sea.set_parameters_atomically([
        Parameter("waves.height", value=3.0), Parameter("waves.period", value=1.0)])
    assert not result.successful and "too short" in result.reason
    assert r.sea.get_parameter("waves.period").value == before
    assert not r.set(sea="storm") and not r.set(waves__height=50.0)


def test_a_sea_that_is_too_steep_gives_a_warning(rig):
    r = rig(sea="spectrum", waves__height=1.0, waves__period=2.0)
    r.spin_until(lambda: r.says("in use")() and r.statuses[-1].level == DiagnosticStatus.WARN)
    assert "steep" in r.statuses[-1].message


def test_a_swell_outside_the_jonswap_range_gives_no_warning(rig):
    r = rig(sea="spectrum", swell__height=0.1)  # Tp/sqrt(Hs) 19
    r.spin_until(r.says("in use"))
    assert r.statuses[-1].level == DiagnosticStatus.OK
    assert "outside the JONSWAP range" in r.statuses[-1].message
