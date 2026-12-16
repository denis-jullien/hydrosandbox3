"""The M7 stand-in node (ROS node design 5.4): a thin layer on the stand-in rule of the core
(`hydrosandbox.plant.StandIn`). It stands for the M7 processor of the boat between the plant node
and the controller. The module docstring of `hydrosandbox.plant.standin` gives the rules of the
M7 (the state, the fresh setpoint, the stale limit, the fallback, the command). The node adds
the rules of the transport: it pairs the two messages of one plant step and drops a truth that
lost its actuator state, it sends the same state again (ruling P14), and it starts again for a
new plant process (ruling P15). The steps below give them.

    ros2 run hs_plant standin --ros-args -p run:=<run file>

Parameter: `run` (the path of the run file; the same file as the plant node; necessary). The run
file is loaded in the constructor: a run file that is not valid stops the node at start with the
reason (`main` writes it and gives the exit code 1).

Steps:

- The node pairs the `PlantTruth` and the `ActuatorState` of one plant step (the same epoch and
  the same stamp) and makes the record of that step. For each record, in the order of the steps:
  the `MpcState` when the record is at a controller instant that has no state yet, then one
  `ActuatorCommand`. So the plant has a new command after each step. A truth whose actuator
  state did not come (a later actuator state is there) is dropped, with a warning in the log (at
  most one each second).
- A new plant process (ruling P15): the key (epoch, stamp) of the messages of one plant process
  does not go back (one publisher keeps its order, a reset makes the epoch larger, a repeat of
  step 0 has the same key). So a truth or an actuator state with a key below that of the last
  record used comes from a new plant process (it starts at epoch 0, time 0). Then the node
  starts again: a new `StandIn` (no state sent, no setpoint, fallback, command sequence from 0),
  and it forgets the messages and the last state of the old process. It writes a warning in the
  log. A restart of the stand-in or of the controller is not found by this rule: then call
  `/fcs/plant/reset` (`ros/README.md`).
- For each `MpcSetpoint`: `StandIn.setpoint`, then one `ActuatorCommand` for the last record. So
  in lockstep the plant gets the command that answers its controller instant as soon as the
  controller answers.
- The time of the stand-in is the sim time of the last record (the `now_s` of a setpoint).
- With no controller the node also sends a command after each record: the fallback command (the
  trim), so a plant in real time flies on it.
- The same state again (ruling P14): `StandIn` gives one state for each controller instant. A
  controller that starts after the stand-in can lose the first state, and a plant in lockstep then
  waits for its answer. While the plant waits it sends the record of that step again (the repeat
  of step 0). For each record of the step of the last state, when no setpoint for that state has
  arrived, the node publishes the last state message again (the same `t_ns` and `x`). It needs no
  knowledge of who listens. A controller answers the same `t_ns` with the same `state_seq`
  (`hs_plant.trim_controller`); `StandIn` does not count a second setpoint of one state.
- `/diagnostics`: the status `hs_m7_standin: mode` (WARN "fallback ..." or OK "setpoints used
  ..."), and the status `hs_m7_standin: periods` with the warning of `StandIn.warning` when it
  has one. When the mode or the epoch changes, at most 10 messages per second
  (`hs_plant.diagnostics.DiagnosticsPace`, ruling P20): a change inside 0.1 s of the message
  before goes out with the newest state of the stand-in when the 0.1 s are done. With no change,
  one time per second of wall time. The stand-in has no ERROR status.

Topics: `/fcs/plant/truth`, `/fcs/actuators/state` and `/fcs/mpc/setpoint` (in);
`/fcs/mpc/state`, `/fcs/actuators/command` and `/diagnostics` (out). The command publisher has the
QoS of the command subscription of the plant node (`COMMAND_QOS`).
"""

from collections import deque
from typing import Any

import rclpy
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from hs_interfaces.msg import ActuatorCommand, ActuatorState, PlantTruth
from product_interfaces.msg import MpcSetpoint, MpcState
from rclpy.clock import Clock as SteadyClock
from rclpy.clock_type import ClockType
from rclpy.executors import ExternalShutdownException
from rclpy.logging import get_logger
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy

from hs_plant.convert import command_msg, mpc_state_msg, nanoseconds, record_of, stamp
from hs_plant.diagnostics import DiagnosticsPace
from hs_plant.plant_node import COMMAND_QOS, RELIABLE_QOS, StartFailure
from hydrosandbox.errors import HsError
from hydrosandbox.plant import StandIn, StepRecord, load_run

__all__ = ["StandInNode", "main"]

_RECORDS = QoSProfile(depth=50, reliability=ReliabilityPolicy.RELIABLE)
"""The QoS of the subscriptions to the truth and the actuator state. In lockstep the plant sends
the records of one controller period at once (with steps of 5 ms: 4 steps at the default period
20 ms, 10 steps at 50 ms); a depth of 50 holds five periods of 50 ms (no source: a setting of
this node)."""
_KEPT_ACTUATORS = 50
"""The count of actuator states that wait for their truth (no source: as `_RECORDS`)."""
_HARDWARE_ID = "hs_m7_standin"
_TICK_S = 0.010
"""The period of the timer that checks the pace of `/diagnostics` (no source: a tenth of
`DIAGNOSTICS_MIN_INTERVAL_NS`, so a held change goes out at most 10 ms after the interval)."""


class StandInNode(Node):
    """The M7 stand-in node `hs_m7_standin` (module docstring). `node_options`: the keywords of
    `Node` (for example `parameter_overrides`). Refused at start: `StartFailure` for a
    parameter, the `HsError` of `load_run` for the run."""

    def __init__(self, **node_options: Any) -> None:
        super().__init__("hs_m7_standin", **node_options)
        try:
            self._start()
        except BaseException:
            self.destroy_node()
            raise

    def _start(self) -> None:
        path = str(self.declare_parameter("run", "").value)
        if not path:
            raise StartFailure("give the parameter run: the path of a run file")
        self._run = load_run(path)
        self._standin = StandIn(self._run)
        if self._standin.warning is not None:
            self.get_logger().warning(self._standin.warning)
        self._truths: deque[PlantTruth] = deque()
        self._actuators: dict[tuple[int, int], ActuatorState] = {}
        self._record: StepRecord | None = None
        self._used_key: tuple[int, int] | None = None  # (epoch, ns) of the last record used
        self._last_state: tuple[int, int, int, MpcState] | None = None  # epoch, step, seq, message
        self._last_state_answered = False
        self._diagnostics_key: object = None
        self._pace = DiagnosticsPace()
        self._steady = SteadyClock(clock_type=ClockType.STEADY_TIME)

        self._states = self.create_publisher(MpcState, "/fcs/mpc/state", RELIABLE_QOS)
        self._commands = self.create_publisher(ActuatorCommand, "/fcs/actuators/command",
                                               COMMAND_QOS)
        self._diagnostics = self.create_publisher(DiagnosticArray, "/diagnostics", RELIABLE_QOS)
        self.create_subscription(PlantTruth, "/fcs/plant/truth", self._on_truth, _RECORDS)
        self.create_subscription(ActuatorState, "/fcs/actuators/state", self._on_actuators,
                                 _RECORDS)
        self.create_subscription(MpcSetpoint, "/fcs/mpc/setpoint", self._on_setpoint,
                                 RELIABLE_QOS)
        self.create_timer(_TICK_S, self._on_tick, clock=self._steady)

    @property
    def standin(self) -> StandIn:
        """The stand-in rule of the node."""
        return self._standin

    # inputs ------------------------------------------------------------------------------------

    def _on_truth(self, message: PlantTruth) -> None:
        self._start_again_if_back((message.epoch, nanoseconds(message.stamp)))
        self._truths.append(message)
        self._pair()

    def _on_actuators(self, message: ActuatorState) -> None:
        key = (message.epoch, nanoseconds(message.stamp))
        self._start_again_if_back(key)
        self._actuators[key] = message
        while len(self._actuators) > _KEPT_ACTUATORS:
            del self._actuators[next(iter(self._actuators))]
        self._pair()

    def _pair(self) -> None:
        """Use each truth, in order, that has its actuator state. A truth whose actuator state
        is not there when a later one is there lost its actuator state: it is dropped."""
        while self._truths:
            truth = self._truths[0]
            key = (truth.epoch, nanoseconds(truth.stamp))
            actuators = self._actuators.get(key)
            if actuators is None:
                if not any(other > key for other in self._actuators):
                    return
                self._truths.popleft()
                self.get_logger().warning(
                    f"truth of epoch {truth.epoch}, step {truth.step} dropped: its actuator "
                    "state did not come", throttle_duration_sec=1.0)
                continue
            self._truths.popleft()
            for old in [other for other in self._actuators if other < key]:
                del self._actuators[old]
            self._used_key = key
            self._use(record_of(truth, actuators))

    def _start_again_if_back(self, key: tuple[int, int]) -> None:
        """Start again for a new plant process when `key` is below the key of the last record
        used (module docstring, ruling P15)."""
        used = self._used_key
        if used is None or key >= used:
            return
        self.get_logger().warning(
            f"a plant message of epoch {key[0]} at {key[1] / 1e9:.3f} s came after the record of "
            f"epoch {used[0]} at {used[1] / 1e9:.3f} s: a new plant process; the stand-in starts "
            "again (fallback, command sequence from 0)")
        self._standin = StandIn(self._run)
        self._truths = deque(t for t in self._truths
                             if (t.epoch, nanoseconds(t.stamp)) <= key)
        self._actuators = {k: v for k, v in self._actuators.items() if k <= key}
        self._record = None
        self._used_key = None
        self._last_state = None
        self._last_state_answered = False

    def _use(self, record: StepRecord) -> None:
        self._record = record
        state = self._standin.state_due(record)
        last = self._last_state
        if state is not None:
            message = mpc_state_msg(state)
            self._last_state = (record.epoch, record.step, state.seq, message)
            self._last_state_answered = False
            self._states.publish(message)
        elif (last is not None and not self._last_state_answered
              and (last[0], last[1]) == (record.epoch, record.step)):
            self._states.publish(last[3])
        self._publish_command(record)

    def _on_setpoint(self, message: MpcSetpoint) -> None:
        record = self._record
        if record is None:
            return
        last = self._last_state
        if last is not None and int(message.state_seq) == last[2]:
            self._last_state_answered = True
        self._standin.setpoint(state_seq=int(message.state_seq),
                               u=[float(value) for value in message.u], n_u=int(message.n_u),
                               status=int(message.status), now_s=record.time_s)
        self._publish_command(record)

    # outputs -----------------------------------------------------------------------------------

    def _publish_command(self, record: StepRecord) -> None:
        self._commands.publish(command_msg(self._standin.command(record)))
        if (self._key(record) != self._diagnostics_key
                and self._pace.change(self._now_ns(), fault=False)):
            self._publish_diagnostics(record)

    def _on_tick(self) -> None:
        if self._pace.due(self._now_ns()):
            self._publish_diagnostics(self._record)

    def _key(self, record: StepRecord | None) -> object:
        return self._standin.in_fallback, None if record is None else record.epoch

    def _publish_diagnostics(self, record: StepRecord | None) -> None:
        standin = self._standin
        if standin.in_fallback:
            mode = DiagnosticStatus(level=DiagnosticStatus.WARN, name=f"{_HARDWARE_ID}: mode",
                                    message="fallback: the command of the trim")
        else:
            mode = DiagnosticStatus(level=DiagnosticStatus.OK, name=f"{_HARDWARE_ID}: mode",
                                    message="setpoints used: the command of the controller")
        mode.hardware_id = _HARDWARE_ID
        mode.values = [KeyValue(key="epoch", value="" if record is None else str(record.epoch)),
                       KeyValue(key="step", value="" if record is None else str(record.step))]
        statuses = [mode]
        if standin.warning is not None:
            statuses.append(DiagnosticStatus(
                level=DiagnosticStatus.WARN, name=f"{_HARDWARE_ID}: periods",
                message=standin.warning, hardware_id=_HARDWARE_ID))
        message = DiagnosticArray(status=statuses)
        message.header.stamp = stamp(0.0 if record is None else record.time_s)
        self._diagnostics.publish(message)
        self._diagnostics_key = self._key(record)
        self._pace.sent(self._now_ns())

    def _now_ns(self) -> int:
        return self._steady.now().nanoseconds


def main(args: list[str] | None = None) -> int:
    """The entry point `standin`: 0 after a normal stop, 1 when the node stops at start."""
    rclpy.init(args=args)
    try:
        try:
            node = StandInNode()
        except (HsError, StartFailure) as error:
            get_logger("hs_m7_standin").fatal(f"the stand-in node stops at start: {error}")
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
