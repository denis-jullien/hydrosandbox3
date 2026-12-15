"""The trim controller (ROS node design 5.5): a test and demo aid that holds the trim. It is the
part of the loop that a real controller replaces, and the example of the contract:

- subscribe `/fcs/mpc/state` (`MpcState`);
- publish one `/fcs/mpc/setpoint` (`MpcSetpoint`) for each state, with the `state_seq` of that
  state.

    ros2 run hs_plant trim_controller --ros-args -p run:=<run file>

Parameter: `run` (the path of the run file; the same file as the plant node; necessary). A run
file that is not valid stops the node at start with the reason (exit code 1).

The setpoint: `u[i] = value of the control / scale` of each entry of `run.controls`, in that order,
with the values of the command of the trim (then zeros to 8 values, float32); `n_u` = the count
of `run.controls`; `status = 0`; `solve_time_us = 0`; `t_ns` = the `t_ns` of the state (this
node has no clock of its own).

The sequence: the ROS `MpcState` has no sequence and no epoch (design 5.3). The node counts the
states: 0 for the first, + 1 for a state whose `t_ns` is larger than that of the state before it.
A state with the same `t_ns` is the same state sent again (the stand-in does that while the plant
waits for an answer): the node answers it again with the same `state_seq`. A state whose `t_ns`
is smaller starts the count at 0 again: the M7 stand-in starts its sequence at 0 in each epoch,
and the time of the plant starts at 0 at a reset. This is a rule of this node until the firmware
message has a `seq` (the proposal of design 9).

The restart rules (`ros/README.md`):

- A controller that is up before the first answer of an epoch counts right: the plant sends the
  record of step 0 again while it waits for that answer, and the stand-in sends the state of
  step 0 again (ruling P14).
- A controller that starts, or starts again, after step 0 of an epoch counts from 0 while the
  stand-in is at a later sequence: its `state_seq` names old states, which the stand-in does not
  take. In real time the stand-in stays in the fallback. In lockstep the plant sends again only
  the record of step 0, so the new controller gets no state and the plant waits with no end. In
  the two modes, call `/fcs/plant/reset` after the controller is up: the time of the plant goes
  back to 0 and this node starts its count again.
- A new plant process gives a `t_ns` that goes back, so this node starts its count again; the
  stand-in starts again by itself (ruling P15).
"""

from typing import Any

import numpy as np
import rclpy
from product_interfaces.msg import MpcSetpoint, MpcState
from rclpy.executors import ExternalShutdownException
from rclpy.logging import get_logger
from rclpy.node import Node

from hs_plant.plant_node import RELIABLE_QOS, StartFailure
from hydrosandbox.errors import HsError
from hydrosandbox.plant import MAX_CONTROLS, Run, load_run

__all__ = ["TrimController", "main", "trim_u"]

def trim_u(run: Run) -> tuple[float, ...]:
    """The `n_u` values of `u` that give the command of the trim: `value / scale` for each entry
    of `run.controls`, in that order."""
    command = run.simulator.command(run.trim)
    values = {control.name: float(value) for control, value in command.values.items()}
    return tuple(values[entry.control] / entry.scale for entry in run.controls)


class TrimController(Node):
    """The trim controller node `hs_trim_controller` (module docstring). `node_options`: the
    keywords of `Node`. Refused at start: `StartFailure` for a parameter, the `HsError` of
    `load_run` for the run."""

    def __init__(self, **node_options: Any) -> None:
        super().__init__("hs_trim_controller", **node_options)
        try:
            path = str(self.declare_parameter("run", "").value)
            if not path:
                raise StartFailure("give the parameter run: the path of a run file")
            u = trim_u(load_run(path))
        except BaseException:
            self.destroy_node()
            raise
        self._n_u = len(u)
        self._u = np.zeros(MAX_CONTROLS, dtype=np.float32)  # the length of MpcSetpoint.u
        self._u[: self._n_u] = u
        self._seq = 0  # the sequence of the last state
        self._last_t_ns: int | None = None
        self._setpoints = self.create_publisher(MpcSetpoint, "/fcs/mpc/setpoint", RELIABLE_QOS)
        self.create_subscription(MpcState, "/fcs/mpc/state", self._on_state, RELIABLE_QOS)

    def _on_state(self, state: MpcState) -> None:
        t_ns = int(state.t_ns)
        last = self._last_t_ns
        if last is None or t_ns < last:
            self._seq = 0
        elif t_ns > last:
            self._seq += 1
        self._last_t_ns = t_ns
        self._setpoints.publish(MpcSetpoint(status=0, state_seq=self._seq, solve_time_us=0,
                                            n_u=self._n_u, t_ns=t_ns, u=self._u))


def main(args: list[str] | None = None) -> int:
    """The entry point `trim_controller`: 0 after a normal stop, 1 when the node stops at start."""
    rclpy.init(args=args)
    try:
        try:
            node = TrimController()
        except (HsError, StartFailure) as error:
            get_logger("hs_trim_controller").fatal(f"the trim controller stops at start: {error}")
            return 1
        try:
            rclpy.spin(node)
        except (KeyboardInterrupt, ExternalShutdownException):
            pass
        finally:
            node.destroy_node()
        return 0
    finally:
        rclpy.try_shutdown()
