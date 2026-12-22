"""A small controller for the loop tests: it answers each controller instant of the plant with one
command on `/fcs/actuators/command`, as the controller node of the direct loop does.

It answers a true state (`/fcs/plant/truth`) only when the actuator state (`/fcs/actuators/state`)
of the same epoch and stamp arrived too, as the plant link of the FS2 node does. So a loop test
stops when the plant does not send one of the two, or sends another epoch or stamp. The answer
depends on the true state only: a record that the plant sends again gets the same answer again, and
a reset or a new plant process needs no action.

    python ros/tests/direct_controller.py --ros-args -p period_steps:=10

As a process it sends back the command of the true state (`command_values`: at step 0 the command
of the trim), so the plant holds the command of the trim. The node has no timer: a stop by one
signal then depends on `hs_plant.entry.run_node` only.
"""

import sys
from collections import deque
from collections.abc import Callable, Sequence
from typing import Any

from hs_interfaces.msg import ActuatorCommand, ActuatorState, PlantTruth
from hs_plant.entry import run_node
from hs_plant.plant_node import COMMAND_QOS
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy

NAME = "hs_test_controller"
_RECORDS = QoSProfile(depth=1000, reliability=ReliabilityPolicy.RELIABLE)
"""Deep enough for the steps of many controller periods (no source: a test setting)."""


_WAITING = 100
"""The longest count of messages of one topic that wait for their pair (no source: a test
setting)."""


def _key(message: PlantTruth | ActuatorState) -> tuple[int, int, int]:
    return message.epoch, message.stamp.sec, message.stamp.nanosec


def held(truth: PlantTruth) -> Sequence[float]:
    """The command of the step that made the true state: the plant holds its command."""
    return truth.command_values


class DirectController(Node):
    """The controller node `hs_test_controller` (module docstring). `values` gives the values of
    the command that answers a true state, in the order of its `command_names`. The parameter
    `period_steps` (necessary): the count of plant steps of one controller period."""

    def __init__(self, values: Callable[[PlantTruth], Sequence[float]] = held,
                 **node_options: Any) -> None:
        super().__init__(NAME, **node_options)
        self._period_steps = int(self.declare_parameter("period_steps", 0).value)
        if self._period_steps < 1:
            self.destroy_node()
            raise ValueError("give the parameter period_steps: 1 or more")
        self._values = values
        self._commands = self.create_publisher(ActuatorCommand, "/fcs/actuators/command",
                                               COMMAND_QOS)
        self._truths: deque[PlantTruth] = deque(maxlen=_WAITING)
        self._states: deque[tuple[int, int, int]] = deque(maxlen=_WAITING)
        self.create_subscription(PlantTruth, "/fcs/plant/truth", self._on_truth, _RECORDS)
        self.create_subscription(ActuatorState, "/fcs/actuators/state", self._on_state, _RECORDS)

    def _on_truth(self, truth: PlantTruth) -> None:
        self._truths.append(truth)
        self._answer_pairs()

    def _on_state(self, state: ActuatorState) -> None:
        self._states.append(_key(state))
        self._answer_pairs()

    def _answer_pairs(self) -> None:
        for _ in range(len(self._truths)):  # each waiting true state one time, in order
            truth = self._truths.popleft()
            if _key(truth) not in self._states:
                self._truths.append(truth)
                continue
            self._states.remove(_key(truth))
            if truth.step % self._period_steps == 0:
                self._answer(truth)

    def _answer(self, truth: PlantTruth) -> None:
        self._commands.publish(ActuatorCommand(
            stamp=truth.stamp, epoch=truth.epoch, answers_step=truth.step,
            names=truth.command_names, values=[float(v) for v in self._values(truth)]))


if __name__ == "__main__":
    sys.exit(run_node(DirectController, NAME, "the test controller", (ValueError,)))
