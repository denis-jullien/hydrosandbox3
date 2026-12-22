"""A small controller for the loop tests: it answers each controller instant of the plant with one
command on `/fcs/actuators/command`, as the controller node of the direct loop does.

It keeps no state between two answers. The answer of a true state depends on that message only:
a record that the plant sends again gets the same answer again, and a reset or a new plant process
needs no action.

    python ros/tests/direct_controller.py --ros-args -p period_steps:=10

As a process it sends back the command of the true state (`command_values`: at step 0 the command
of the trim), so the plant holds the command of the trim. The node has no timer: a stop by one
signal then depends on `hs_plant.entry.run_node` only.
"""

import sys
from collections.abc import Callable, Sequence
from typing import Any

from hs_interfaces.msg import ActuatorCommand, PlantTruth
from hs_plant.entry import run_node
from hs_plant.plant_node import COMMAND_QOS
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy

NAME = "hs_test_controller"
_TRUTH = QoSProfile(depth=1000, reliability=ReliabilityPolicy.RELIABLE)
"""Deep enough for the steps of many controller periods (no source: a test setting)."""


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
        self.create_subscription(PlantTruth, "/fcs/plant/truth", self._on_truth, _TRUTH)

    def _on_truth(self, truth: PlantTruth) -> None:
        if truth.step % self._period_steps:
            return
        self._commands.publish(ActuatorCommand(
            stamp=truth.stamp, epoch=truth.epoch, answers_step=truth.step,
            names=truth.command_names, values=[float(v) for v in self._values(truth)]))


if __name__ == "__main__":
    sys.exit(run_node(DirectController, NAME, "the test controller", (ValueError,)))
