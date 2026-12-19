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

The sequence (ROS controller design 6.1 item 2): the ROS `MpcState` has no sequence and no epoch
(ROS node design 5.3). The node gives the state of `t_ns` the sequence `round(t_ns / period_ns)`,
with `period_ns` the controller period of the run file in ns. The M7 stand-in gives each state
the index of its controller instant in the epoch, which is the same number. The node keeps no
count, so:

- a state that is lost makes a gap in the sequence, not an offset;
- a state sent again (the same `t_ns`; the stand-in does that while the plant waits at step 0)
  gets the same `state_seq` again;
- after a reset or in a new plant process the time of the plant starts at 0 again, and so does
  the sequence.

The restart rules (`ros/README.md`):

- A controller that starts, or starts again, after step 0 of an epoch names the right states.
  In real time the stand-in leaves the fallback after 5 answers with no reset. But until then the
  plant flies the command of the trim with no feedback, so the craft can be far from the trim:
  call `/fcs/plant/reset` after the controller is up (ROS controller design 5.6).
- In lockstep the plant sends again only the record of step 0. A controller that is up before
  the first answer of an epoch gets the state of step 0 (ruling P14). A controller that starts
  after step 0 gets no state, and the plant waits with no end: call `/fcs/plant/reset` after the
  controller is up.
"""

import signal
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
            run = load_run(path)
            u = trim_u(run)
        except BaseException:
            self.destroy_node()
            raise
        self._period_ns = round(run.controller_period_s * 1e9)
        self._n_u = len(u)
        self._u = np.zeros(MAX_CONTROLS, dtype=np.float32)  # the length of MpcSetpoint.u
        self._u[: self._n_u] = u
        self._setpoints = self.create_publisher(MpcSetpoint, "/fcs/mpc/setpoint", RELIABLE_QOS)
        self.create_subscription(MpcState, "/fcs/mpc/state", self._on_state, RELIABLE_QOS)

    def _on_state(self, state: MpcState) -> None:
        t_ns = int(state.t_ns)
        self._setpoints.publish(MpcSetpoint(status=0, state_seq=round(t_ns / self._period_ns),
                                            solve_time_us=0, n_u=self._n_u, t_ns=t_ns,
                                            u=self._u))


def main(args: list[str] | None = None) -> int:
    """The entry point `trim_controller`: 0 after a normal stop, 1 when the node stops at start.

    SIGTERM stops the node as SIGINT does. The rclpy signal handler (rclpy 10.0,
    `signal_handler.cpp`) first triggers the guard condition of the executor, then shuts the
    context down, in a second thread. The wait can wake between the two, see a context that is
    still ok and wait again. After that, only a timer or a new message wakes it, and this node has
    no timer. For SIGINT, the rclpy handler also calls the Python handler, so the wait that wakes
    raises KeyboardInterrupt. For SIGTERM there is no Python handler (SIG_DFL), so the node stayed
    until a second SIGTERM. The Python handler is set before `rclpy.init`; the rclpy handler
    calls it before it triggers the guard condition."""
    signal.signal(signal.SIGTERM, signal.default_int_handler)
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
