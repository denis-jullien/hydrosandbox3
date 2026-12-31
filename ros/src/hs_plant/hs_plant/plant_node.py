"""The plant node (ROS node design 5.2): a thin layer on the plant core (`hydrosandbox.plant`).
It turns messages into calls of the core and records of the core into messages, and it paces the
core.

    ros2 run hs_plant plant --ros-args -p run:=<run file> [-p mode:=lockstep]

Parameters: `run` (the path of the run file; necessary), `mode` (`"realtime"` or `"lockstep"`),
`realtime_factor` (1.0), `command_timeout_s` (0.2) and `sea_fade_s` (5.0) of `Plant`,
`ventilation` (`""`, the default: the run file decides; `"on"` or `"off"`:
`plant.with_ventilation`; a bool is taken as `"on"` or `"off"`, because `-p ventilation:=on` of
a command line is a bool), `cavitation` (the same values: `plant.with_cavitation`, the
cavitation warning on `/diagnostics`), and `cavitation_loss` (`""`: the run file decides; `"off"`,
`"64A309"` or `"16-309"`: the "what if" loss of lift of `sim.cavitation_loss`, which also turns the
warning on when `cavitation` has no value). The run file is loaded in the constructor: a run file
or a parameter that is not valid stops the node at start with the reason (`main` writes it and
gives the exit code 1). At the end of the start the node makes the warm step of the core
(`Plant.warm`, ruling P19): one throwaway step, so that the first real step of the process is in
time; its wall time goes to the log.

Pacing:

- `realtime`: a timer on the steady clock with the period `dt_s / realtime_factor` makes one step
  of the core and publishes its record. A step that ends after its period is late: it is counted
  and goes on `/diagnostics`. No step is skipped and no step is added to catch up, so the sim time
  falls behind the wall time.
- `lockstep`: no timer makes steps. After each accepted command (and after the pause ends) the
  node makes steps while `Plant.ready()`, and publishes each record. Then the core waits for the
  answer of the next controller instant.
- In the two modes, while the plant waits at step 0, the timer publishes the record of step 0
  again at the step period (with no sensor sample), so a controller that starts later gets a
  state. The node publishes the record that `Plant.step()` gives only when `Plant.ready()` was
  True before the call: the record of a fault keeps the step number of the record before it.
- While the plant is paused, a wall timer sends the newest `map` to `base_link` again on `/tf`
  about each `POSE_REPEAT_S` (same stamp as the newest record), so a page that connects during a
  pause draws the boat. After a reset while paused, it is the pose of the new record. A plant
  that is not paused gets no pose from the timer.
- A plant in lockstep that waits for the answer of a step above 0 sends the record of that step
  again (no sensor sample), so a controller node that starts then gets it (command order design 6
  item 4). The repeat comes from the same wall timer, when the plant waited at that step at the
  call before too: a run with a controller that answers has no repeat, and a new node gets the
  record in at most two periods of the timer. At step 0 the repeat is at each tick, as before.
- `/diagnostics`: when the health kinds or the notes of the record change, at most 10 messages
  per second (`DiagnosticsPace`, ruling P20): a change inside 0.1 s of the message before is
  held and goes out with the newest record when the 0.1 s are done (a change that lasts less
  can thus not be seen); a fault (an ERROR status) goes out at once. The notes "sea refused",
  "start of air refused" and "failure refused" are for one event: the core has each in the record of
  one step only, so the node keeps it for the next message, and it goes out exactly one time. The
  same is true for the note "air did not stay: <end line>" of the node: the air of
  `/fcs/plant/start_air` that ended in its own step, thus with no air on `/fcs/plant/ventilation`.
  With no change, one time per second of wall time. The status "timing" has the counts and the sums
  of the wall times of the steps from the start, and the largest wall time of one step since the
  message before.

Topics: `/clock`; `/fcs/sensors/<sensor name>` (a sample in the step that gives it, stamped with
its `t_sample_s`); `/fcs/plant/truth`; `/fcs/actuators/state`; `/fcs/plant/run` (transient
local: the identity of the run and the pause state, at the end of the start, after each reset
and after each change of the pause; not for each step); `/fcs/plant/sea` (transient local: the sea
in use with its fade, at the end of the start, after each accepted `/fcs/sea` and after each
reset); `/fcs/plant/ventilation` (transient local: the air of each unit, at the end of the start,
after each reset, when the set of units with air changes, with the record of a fault, when a
pause starts, after each `/fcs/plant/step` and about each `POSE_REPEAT_S` of wall time while the
plant is paused or makes no step (it waits or is faulted); while it has a reader,
also at most each `VIEW_PERIOD_S` of sim time);
`/fcs/plant/failures` (transient local: what can fail and the failures of now, at the end of the
start, after each reset and when the failures change);
`/fcs/view/loads`
(the loads of the strips and the parts, at most each `VIEW_PERIOD_S` of sim time and only while it
has a reader); `/fcs/view/hinges` (the load of each joint and flap about its axis, by the same
rule); `/fcs/view/parts` (the force of each foil and strut in body axes, by the same rule);
`/fcs/view/flow` (the vortex rings of the craft and the wake, by the same rule, one step late);
`/fcs/plant/drive` (only for a run with a drive: the signals of the drive, same stamp and epoch
as the truth of the step);
`/fcs/actuators/command` (in);
`/fcs/sea` (in, transient local); `/diagnostics`; `/tf` (`map` ENU to `base_link` FLU);
`/joint_states`. Services: `/fcs/plant/reset`, `/fcs/plant/pause`, `/fcs/plant/step` (only while
paused), `/fcs/plant/start_air` (`Plant.start_air`: the air starts at the next step that is made;
the response has the reason of a refusal), `/fcs/plant/fail` (`Plant.fail`: the failure starts at
the next step; the same response).
"""

import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from diagnostic_msgs.msg import DiagnosticArray
from hs_interfaces.msg import (
    ActuatorCommand,
    ActuatorState,
    DriveState,
    HingeLoads,
    PartLoads,
    PlantFailures,
    PlantRun,
    PlantSea,
    PlantTruth,
    PlantVentilation,
    SeaTable,
    ViewFlow,
    ViewLoads,
)
from hs_interfaces.srv import Fail, StartAir, Step
from rcl_interfaces.msg import ParameterDescriptor
from rclpy.clock import Clock as SteadyClock
from rclpy.clock_type import ClockType
from rclpy.node import Node
from rclpy.publisher import Publisher
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rclpy.timer import TimerInfo
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import JointState
from std_srvs.srv import SetBool, Trigger
from tf2_msgs.msg import TFMessage

from hs_plant.convert import (
    FAULTED_NOTE,
    SampleMessage,
    Timing,
    actuator_state_msg,
    command_of,
    diagnostics_of,
    drive_state_msg,
    hinge_loads_msg,
    joint_state_msg,
    part_loads_msg,
    plant_failures_msg,
    plant_run_msg,
    plant_sea_msg,
    plant_ventilation_msg,
    sample_msg,
    sea_of,
    sensor_publication,
    stamp,
    tf_of,
    truth_msg,
    view_flow_msg,
    view_loads_msg,
)
from hs_plant.diagnostics import DiagnosticsPace
from hs_plant.entry import run_node
from hs_plant.hull_waves import HullWaves
from hydrosandbox.errors import HsError
from hydrosandbox.plant import (
    Failure,
    Plant,
    StepRecord,
    load_run,
    with_cavitation,
    with_ventilation,
)
from hydrosandbox.sim.cavitation_loss import CURVES
from hydrosandbox.sim.engines import FlowFields
from hydrosandbox.sim.ventilation import VENTILATION_ENDED_KIND

__all__ = [
    "COMMAND_QOS",
    "MAX_STEPS_PER_CALL",
    "RELIABLE_QOS",
    "PlantNode",
    "StartFailure",
    "main",
]

FAST_PERIOD_S = 0.010
"""A sensor with a period below this value is published best effort with depth 10 (the brief of
task 8 of the plan: a 400 Hz sensor; no source for the limit). A step of 12.5 ms has 5 samples of
it: with depth 1 about half of them were lost."""

VIEW_PERIOD_S = 0.050
"""The least sim time between two messages of `/fcs/view/loads`, `/fcs/view/hinges`,
`/fcs/view/parts` and `/fcs/view/flow` (live desk design 6.3), and between two periodic messages of
`/fcs/plant/ventilation`."""

MAX_STEPS_PER_CALL = 2000
"""The largest count of steps of one call of `/fcs/plant/step` (ruling P16): 10 s of sim time at
5 ms (no source). The steps of one call run in one callback, so the node reads no pause, reset or
command until the call ends; a call with more steps is refused and makes no step."""

_FAST = QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT)
RELIABLE_QOS = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
_CLOCK = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
"""The QoS of the subscription of `rclpy` to `/clock` (rclpy/time_source.py)."""
COMMAND_QOS = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE)
"""The QoS of `/fcs/actuators/command`: the subscription of the plant. Depth 1: only the newest
command counts."""
_LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                      durability=DurabilityPolicy.TRANSIENT_LOCAL)
"""The QoS of `/fcs/sea` (in), `/fcs/plant/run`, `/fcs/plant/sea` and `/fcs/plant/ventilation`
(out): a reader that starts later gets the last message."""
_VIEW = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE)
"""The QoS of the topics `/fcs/view/*`: a slow page gets the newest message only."""
_MODES = ("realtime", "lockstep")
_SEA_REFUSED = "sea refused: "
"""The start of the note of a refused sea, of the core (`Plant.set_sea`) and of the node."""
_AIR_REFUSED = "start of air refused: "
"""The start of the note of the core for a start of air that became impossible before its step."""
_AIR_NOT_KEPT = "air did not stay: "
"""The start of the note of the node for air of the user that ended in its own step. The desk
reads it with the text after it, "<unit>: ..." (`desk/web/src/lib/vessel/startAir.ts`)."""
_FAILURE_REFUSED = "failure refused: "
"""The start of the note of the core for a failure of the run that could not start at its time."""
_EVENT_NOTES = (_SEA_REFUSED, _AIR_REFUSED, _FAILURE_REFUSED)
"""The notes of one event: the node sends each one time (`_note_once`)."""
POSE_REPEAT_S = 1.0
"""The wall time between two repeats of the pose on `/tf` while the plant is paused (no source;
the value of R-T8 of `hs_scene`). Also the wall time between two repeats of the record of a
lockstep plant that waits at a step above 0 (command order design, section 9 ruling 1), and of
`/fcs/plant/ventilation` while the plant is paused or makes no step."""


class StartFailure(Exception):
    """A parameter of the node that is not valid: the node stops at start with this reason."""


class PlantNode(Node):
    """The plant node `hs_plant` (module docstring). `node_options`: the keywords of `Node`
    (for example `parameter_overrides`). Refused at start: `StartFailure` for a parameter, the
    `HsError` of `load_run` or `Plant` for the run."""

    def __init__(self, **node_options: Any) -> None:
        super().__init__("hs_plant", **node_options)
        try:
            self._start()
        except BaseException:
            self.destroy_node()
            raise

    def _start(self) -> None:
        path = str(self.declare_parameter("run", "").value)
        mode = str(self.declare_parameter("mode", "realtime").value)
        factor = float(self.declare_parameter("realtime_factor", 1.0).value)
        timeout_s = float(self.declare_parameter("command_timeout_s", 0.2).value)
        fade_s = float(self.declare_parameter("sea_fade_s", 5.0).value)
        if not path:
            raise StartFailure("give the parameter run: the path of a run file")
        if mode not in _MODES:
            raise StartFailure(f"mode={mode!r}; give one of {', '.join(_MODES)}")
        if not (math.isfinite(factor) and factor > 0.0):
            raise StartFailure(f"realtime_factor={factor!r}; give a finite value above 0")
        ventilation = self._switch("ventilation")
        cavitation = self._switch("cavitation")
        loss = self.declare_parameter(
            "cavitation_loss", "", ParameterDescriptor(dynamic_typing=True)).value
        loss = "off" if loss is False else loss
        if loss not in ("", "off", *CURVES):
            raise StartFailure(f"cavitation_loss={loss!r}; give off, {' or '.join(CURVES)}, or no "
                               "value (the run file decides)")
        run = load_run(path)
        if ventilation:
            run = with_ventilation(run, ventilation)
        if cavitation or loss:
            run = with_cavitation(run, cavitation == "on" if cavitation else None, str(loss))
        self._run = run
        self._run_file = Path(path).expanduser().resolve()  # the file that load_run loads
        self._mode = mode
        self._factor = factor
        self._lockstep = mode == "lockstep"
        self._plant = Plant(run, command_timeout_s=timeout_s, sea_fade_s=fade_s,
                            lockstep=self._lockstep)

        self._sensors: dict[str, tuple[Publisher[Any], type[SampleMessage]]] = {}
        suite = run.simulator.sensors
        for model in suite.models if suite is not None else ():
            try:
                kind, period_s = sensor_publication(model)
            except TypeError as error:
                raise StartFailure(str(error)) from error
            qos = _FAST if period_s < FAST_PERIOD_S else RELIABLE_QOS
            self._sensors[model.name] = (self.create_publisher(
                kind, f"/fcs/sensors/{model.name}", qos), kind)
        self._clock = self.create_publisher(Clock, "/clock", _CLOCK)
        self._truth = self.create_publisher(PlantTruth, "/fcs/plant/truth", RELIABLE_QOS)
        self._actuators = self.create_publisher(ActuatorState, "/fcs/actuators/state",
                                                RELIABLE_QOS)
        self._drive_state: Publisher[Any] | None = None  # only for a run with a drive
        if run.drive is not None:
            self._drive_state = self.create_publisher(DriveState, "/fcs/plant/drive",
                                                      RELIABLE_QOS)
        self._identity = self.create_publisher(PlantRun, "/fcs/plant/run", _LATCHED)
        self._sea = self.create_publisher(PlantSea, "/fcs/plant/sea", _LATCHED)
        self._ventilation = self.create_publisher(PlantVentilation, "/fcs/plant/ventilation",
                                                  _LATCHED)
        self._failures = self.create_publisher(PlantFailures, "/fcs/plant/failures", _LATCHED)
        self._failed: tuple[int, tuple[Failure, ...]] = (0, ())  # of its last message
        # (epoch, time, units with air) of its last message
        self._aired: tuple[int, float, frozenset[str]] = (0, 0.0, frozenset())
        self._view_loads = self.create_publisher(ViewLoads, "/fcs/view/loads", _VIEW)
        self._viewed: tuple[int, float] | None = None  # (epoch, time) of its last message
        self._hinge_loads = self.create_publisher(HingeLoads, "/fcs/view/hinges", _VIEW)
        self._part_loads = self.create_publisher(PartLoads, "/fcs/view/parts", _VIEW)
        craft = run.simulator.craft
        self._small_views: tuple[tuple[Publisher, Callable[[StepRecord], Any]], ...] = (
            (self._hinge_loads, lambda record: hinge_loads_msg(record, craft)),
            (self._part_loads, lambda record: part_loads_msg(record, craft)))
        self._view_flow = self.create_publisher(ViewFlow, "/fcs/view/flow", _VIEW)
        self._strip_part = run.simulator.layout.strip_part
        # the copy of the flow of a step that the device makes, with the time and the epoch of it
        self._flow: tuple[Callable[[], FlowFields], float, int] | None = None
        self._small_viewed: dict[Publisher, tuple[int, float]] = {}  # (epoch, time) of the last
        self._hull_waves = HullWaves(self._plant.dt_s)  # the hull forces of its next message
        self._diagnostics = self.create_publisher(DiagnosticArray, "/diagnostics", RELIABLE_QOS)
        self._tf = self.create_publisher(TFMessage, "/tf", RELIABLE_QOS)
        self._joints = self.create_publisher(JointState, "/joint_states", RELIABLE_QOS)
        self.create_subscription(ActuatorCommand, "/fcs/actuators/command", self._on_command,
                                 COMMAND_QOS)
        self.create_subscription(SeaTable, "/fcs/sea", self._on_sea, _LATCHED)
        self.create_service(Trigger, "/fcs/plant/reset", self._on_reset)
        self.create_service(SetBool, "/fcs/plant/pause", self._on_pause)
        self.create_service(Step, "/fcs/plant/step", self._on_step)
        self.create_service(StartAir, "/fcs/plant/start_air", self._on_start_air)
        self.create_service(Fail, "/fcs/plant/fail", self._on_fail)

        self._paused = False
        self._waited: tuple[int, int] | None = None  # by `_on_pose_repeat`
        self._stood: tuple[int, int] | None = None  # by `_on_pose_repeat`
        self._asked_air: str | None = None  # the unit of an accepted start, until its step
        self._steps = 0
        self._late_steps = 0
        self._step_ns = 0
        self._publish_ns = 0
        self._worst_step_ns: int | None = None  # since the last /diagnostics
        self._worst_publish_ns: int | None = None
        self._late_since_publish = False
        self._diagnostics_key: object = None
        self._pace = DiagnosticsPace()
        self._node_notes: tuple[str, ...] = ()  # notes of the node for the next message
        self._steady = SteadyClock(clock_type=ClockType.STEADY_TIME)
        # The warm step (ruling P19): the costly work of the first step of a process (about
        # 150 to 165 ms) is done here, before the timer, so the first real step is in time.
        start_ns = self._now_ns()
        self._plant.warm()
        self.get_logger().info(f"warm step: {(self._now_ns() - start_ns) / 1e6:.1f} ms")
        self._period_ns = round(self._plant.dt_s / factor * 1e9)
        self.create_timer(self._period_ns / 1e9, self._on_tick, clock=self._steady)
        self.create_timer(POSE_REPEAT_S, self._on_pose_repeat, clock=self._steady)
        self._publish_diagnostics(self._plant.record)
        self._publish_run()
        self._publish_sea()
        self._publish_ventilation(self._plant.record)
        self._publish_failures()

    def _switch(self, name: str) -> str:
        """The parameter `name` (`ventilation`, `cavitation`): "", "on" or "off" (module
        docstring)."""
        given = self.declare_parameter(name, "", ParameterDescriptor(dynamic_typing=True)).value
        if isinstance(given, bool):
            return "on" if given else "off"
        if given not in ("", "on", "off"):
            raise StartFailure(f"{name}={given!r}; give on or off, or no value (the run "
                               "file decides)")
        return str(given)

    def destroy_node(self) -> None:
        """Close the drive of the plant, then destroy the node. It closes the drive also after an
        error of the drive or of a start that did not end; a second call does no harm."""
        plant = getattr(self, "_plant", None)  # not set when the start failed early
        try:
            if plant is not None:
                plant.close()
        finally:
            super().destroy_node()

    @property
    def plant(self) -> Plant:
        """The plant core of the node."""
        return self._plant

    # pacing ------------------------------------------------------------------------------------

    def _on_tick(self, info: TimerInfo) -> None:
        plant = self._plant
        if not self._lockstep and not self._paused and plant.ready():
            self._step_and_publish(info.expected_call_time.nanoseconds + self._period_ns)
        elif _waits_at_step_0(plant):
            self._publish(plant.record, samples=False)
        if self._pace.due(self._now_ns()):
            self._publish_diagnostics(plant.record)

    def _on_pose_repeat(self) -> None:
        plant = self._plant
        waited, self._waited = self._waited, _waits_above_step_0(plant)
        repeats = self._waited is not None and self._waited == waited
        if repeats:
            self._publish(plant.record, samples=False)  # the pose on `/tf` is a part of it
        elif self._paused:
            self._tf.publish(TFMessage(transforms=[tf_of(plant.record)]))
        # A plant that makes no step: it waits or is faulted. A health line does not say that.
        record = plant.record
        stood, self._stood = self._stood, None if plant.ready() else (record.epoch, record.step)
        if self._paused or (self._stood is not None and self._stood == stood):
            # Also with no reader: the latched message is then that of a reader that starts.
            self._publish_ventilation(record)

    def _step_and_publish(self, deadline_ns: int | None = None) -> bool:
        """One step and its publication when `Plant.ready()`; False when the plant makes no step.
        `deadline_ns`: the steady time at which the step must end (realtime), else None."""
        if not self._plant.ready():
            return False
        start_ns = self._now_ns()
        record = self._plant.step()
        stepped_ns = self._now_ns()
        self._publish(record, samples=True)
        end_ns = self._now_ns()
        late = deadline_ns is not None and end_ns > deadline_ns
        self._steps += 1
        self._late_steps += late
        self._step_ns += stepped_ns - start_ns
        self._publish_ns += end_ns - stepped_ns
        self._worst_step_ns = max(self._worst_step_ns or 0, stepped_ns - start_ns)
        self._worst_publish_ns = max(self._worst_publish_ns or 0, end_ns - stepped_ns)
        self._late_since_publish = self._late_since_publish or late
        events = (*(note for note in record.notes
                    if note.startswith((_AIR_REFUSED, _FAILURE_REFUSED))),
                  *self._air_not_kept(record))
        if events:
            self._note_once(*events)
        self._diagnostics_on_change(record)
        return True

    def _air_not_kept(self, record: StepRecord) -> tuple[str, ...]:
        """The note of the air that the user started in the step of `record`, when it ended in that
        step; else empty."""
        unit, self._asked_air = self._asked_air, None
        if unit is None or unit in record.air_since_s:
            return ()
        return tuple(f"{_AIR_NOT_KEPT}{line.text}" for line in record.health_lines
                     if line.kind is VENTILATION_ENDED_KIND and line.subject == (unit,))

    def _run_lockstep(self) -> None:
        while self._step_and_publish():
            pass

    def _now_ns(self) -> int:
        return self._steady.now().nanoseconds

    # publication -------------------------------------------------------------------------------

    def _publish(self, record: StepRecord, *, samples: bool) -> None:
        self._clock.publish(Clock(clock=stamp(record.time_s)))
        if samples:  # before the truth: a controller that flies from the sensors ticks on it
            for sample in record.samples:
                publisher, kind = self._sensors[sample.sensor]
                publisher.publish(sample_msg(sample, kind))
        self._truth.publish(truth_msg(record))
        self._actuators.publish(actuator_state_msg(record))
        if self._drive_state is not None:
            self._drive_state.publish(drive_state_msg(record))
        self._tf.publish(TFMessage(transforms=[tf_of(record)]))
        self._joints.publish(joint_state_msg(record))
        if (record.epoch, self._plant.failures) != self._failed:
            self._publish_failures()
        if self._ventilation_is_due(record):
            self._publish_ventilation(record)
        if self._view_is_due(record):
            self._view_loads.publish(view_loads_msg(record, *self._hull_waves.take()))
            self._viewed = (record.epoch, record.time_s)
        for publisher, make in self._small_views:
            if self._small_view_is_due(record, publisher):
                publisher.publish(make(record))
                self._small_viewed[publisher] = (record.epoch, record.time_s)
        self._publish_flow(record)

    def _publish_flow(self, record: StepRecord) -> None:
        """`/fcs/view/flow`: at a step where it is due the device starts a copy of the flow, and the
        next step sends it. So no step waits for the copy. With a straight wake there is no flow,
        and the message is empty."""
        if self._flow is not None:
            (read, time_s, epoch), self._flow = self._flow, None
            if epoch == record.epoch:
                self._view_flow.publish(view_flow_msg(read(), self._strip_part, time_s, epoch))
        elif self._small_view_is_due(record, self._view_flow):
            read = self._plant.start_flow()
            self._small_viewed[self._view_flow] = (record.epoch, record.time_s)
            if read is None:
                self._view_flow.publish(ViewFlow(stamp=stamp(record.time_s), epoch=record.epoch))
            else:
                self._flow = (read, record.time_s, record.epoch)

    def _small_view_is_due(self, record: StepRecord, publisher: Publisher) -> bool:
        """True when the topic of `publisher` has a reader and its last message is of another epoch
        or `VIEW_PERIOD_S` old (less half a step, as `_view_is_due`)."""
        if record.outputs is None or publisher.get_subscription_count() == 0:
            return False
        last = self._small_viewed.get(publisher)
        if last is None or last[0] != record.epoch:
            return True
        return record.time_s - last[1] >= VIEW_PERIOD_S - 0.5 * self._plant.dt_s

    def _view_is_due(self, record: StepRecord) -> bool:
        """True when `/fcs/view/loads` has a reader and its last message is of another epoch or
        `VIEW_PERIOD_S` old, or `HullWaves.period_s` with a hull in the water (less half a step: the
        times are sums of steps). It adds the hull forces of the record to those that wait."""
        if record.strip_force_n is None or self._view_loads.get_subscription_count() == 0:
            self._hull_waves.clear()
            return False
        if self._viewed is None or self._viewed[0] != record.epoch:
            self._hull_waves.clear()
            self._hull_waves.add(record.hulls)
            return True
        self._hull_waves.add(record.hulls)
        period = self._hull_waves.period_s if self._hull_waves.active else VIEW_PERIOD_S
        return record.time_s - self._viewed[1] >= period - 0.5 * self._plant.dt_s

    def _ventilation_is_due(self, record: StepRecord) -> bool:
        """True when the last message of `/fcs/plant/ventilation` is of another epoch or of other
        units with air, when `record` is that of a plant that a fault stopped (`FAULTED_NOTE`: it
        keeps the time of the step before, and each unit has zeros), or when the topic has a
        reader and the message is `VIEW_PERIOD_S` old (less half a step, as `_view_is_due`)."""
        epoch, time_s, units = self._aired
        if (record.epoch != epoch or record.air_since_s.keys() != units
                or FAULTED_NOTE in record.notes):
            return True
        if self._ventilation.get_subscription_count() == 0:
            return False
        return record.time_s - time_s >= VIEW_PERIOD_S - 0.5 * self._plant.dt_s

    def _publish_ventilation(self, record: StepRecord) -> None:
        """The air of each unit in `record` on `/fcs/plant/ventilation`."""
        plant = self._plant
        self._ventilation.publish(plant_ventilation_msg(
            record, on=plant.ventilation_on, units=plant.air_units, sides=plant.air_sides,
            strip_unit=plant.strip_unit))
        self._aired = (record.epoch, record.time_s, frozenset(record.air_since_s))

    def _publish_failures(self) -> None:
        """What can fail and the failures of now on `/fcs/plant/failures`."""
        plant = self._plant
        self._failures.publish(plant_failures_msg(plant.record, plant.failure_modes,
                                                  plant.failures))
        self._failed = (plant.record.epoch, plant.failures)

    def _publish_run(self) -> None:
        """The identity of the run and the pause state on `/fcs/plant/run` (studio live design
        7.1)."""
        self._identity.publish(plant_run_msg(self._run, self._run_file, self._mode, self._factor,
                                             self._plant.record.epoch, self._paused))

    def _publish_sea(self) -> None:
        """The sea in use and its fade on `/fcs/plant/sea` (live desk design 7.4)."""
        record = self._plant.record
        self._sea.publish(plant_sea_msg(self._plant.sea_fade, record.time_s, record.epoch))

    def _diagnostics_on_change(self, record: StepRecord) -> None:
        if (_diagnostics_key(record) != self._diagnostics_key
                and self._pace.change(self._now_ns(), fault=_has_fault(record))):
            self._publish_diagnostics(record)

    def _publish_diagnostics(self, record: StepRecord) -> None:
        record = replace(record, notes=(*_state_notes(record), *self._node_notes))
        self._node_notes = ()
        timing = Timing(self._steps, self._late_steps, self._step_ns / 1e9,
                        self._publish_ns / 1e9, _seconds(self._worst_step_ns),
                        _seconds(self._worst_publish_ns))
        self._diagnostics.publish(diagnostics_of(record, self._late_since_publish, timing))
        self._diagnostics_key = _diagnostics_key(record)
        self._pace.sent(self._now_ns())
        self._late_since_publish = False
        self._worst_step_ns = self._worst_publish_ns = None

    # inputs ------------------------------------------------------------------------------------

    def _on_command(self, message: ActuatorCommand) -> None:
        refusal = self._plant.offer(command_of(message))
        if refusal is not None:
            self.get_logger().warning(
                f"command refused ({refusal.value}): epoch {message.epoch}, answers step "
                f"{message.answers_step}", throttle_duration_sec=1.0)
        self._diagnostics_on_change(self._plant.record)
        if self._lockstep and not self._paused:
            self._run_lockstep()

    def _on_sea(self, message: SeaTable) -> None:
        try:
            sea = sea_of(message)
        except HsError as error:  # a table that is not a sea: the core does not see it
            reason = error.message
        else:
            reason = self._plant.set_sea(sea)
        if reason is None:
            self._publish_sea()
            return
        self._note_once(f"{_SEA_REFUSED}{reason}")

    def _note_once(self, *notes: str) -> None:
        """Put the notes of an event in the next `/diagnostics` message, one time (at once when
        the pace allows it). The core has such an event in the record of one step only."""
        self._node_notes = (*self._node_notes, *notes)
        if self._pace.change(self._now_ns(), fault=False):
            self._publish_diagnostics(self._plant.record)

    def _on_reset(self, request: Trigger.Request, response: Trigger.Response
                  ) -> Trigger.Response:
        record = self._plant.reset()
        self._asked_air = None
        self._publish(record, samples=False)
        self._diagnostics_on_change(record)
        self._publish_run()
        self._publish_sea()
        response.success = True
        response.message = f"epoch {record.epoch}: the plant waits at step 0 for a command"
        return response

    def _on_pause(self, request: SetBool.Request, response: SetBool.Response
                  ) -> SetBool.Response:
        changed = bool(request.data) != self._paused
        self._paused = bool(request.data)
        response.success = True
        response.message = "paused" if self._paused else "running"
        if changed:  # before the steps of lockstep, so the reader knows the pause ended
            self._publish_run()
            if self._paused:  # the latched message is now that of the paused record
                self._publish_ventilation(self._plant.record)
        if self._lockstep and not self._paused:
            self._run_lockstep()
        return response

    def _on_start_air(self, request: StartAir.Request, response: StartAir.Response
                      ) -> StartAir.Response:
        # The texts of the core for these two are for a user of Python.
        if not self._plant.ventilation_on:
            reason = "ventilation is off: start the plant with ventilation:=on"
        elif request.side not in ("", "upper", "lower"):
            reason = (f'side={request.side!r}, give "upper", "lower" or "" '
                      "(the low-pressure side)")
        else:
            reason = self._plant.start_air(request.unit, request.side or None)
        if reason is None:
            self._asked_air = request.unit
        response.success = reason is None
        response.message = (f"air starts on {request.unit} at the next step" if reason is None
                            else reason)
        return response

    def _on_fail(self, request: Fail.Request, response: Fail.Response) -> Fail.Response:
        reason = self._plant.fail(request.name, request.mode)
        response.success = reason is None
        response.message = (f"{request.name} {request.mode} from the next step to the reset"
                            if reason is None else reason)
        if reason is None:  # a paused plant makes its next step later
            self._publish_failures()
        return response

    def _on_step(self, request: Step.Request, response: Step.Response) -> Step.Response:
        if not self._paused:
            response.success = False
            response.message = "the plant is not paused: pause it first (/fcs/plant/pause)"
            return response
        if request.steps > MAX_STEPS_PER_CALL:
            response.success = False
            response.message = (f"{request.steps} steps is more than {MAX_STEPS_PER_CALL}, the "
                                f"largest count of one call; give {MAX_STEPS_PER_CALL} or less")
            return response
        made = 0
        while made < request.steps and self._step_and_publish():
            made += 1
        response.success = made == request.steps
        response.message = f"{made} of {request.steps} steps"
        self._publish_ventilation(self._plant.record)  # the latched message, also with no reader
        if not response.success:
            response.message += f"; {'; '.join(self._plant.record.notes)}"
        return response


def _seconds(nanoseconds: int | None) -> float:
    """A wall time in ns as s; None (no step) as NaN."""
    return math.nan if nanoseconds is None else nanoseconds / 1e9


def _has_fault(record: StepRecord) -> bool:
    """True when a health line of `record` is of a fault kind (an ERROR status)."""
    return any(line.kind.fault for line in record.health_lines)


def _waits_at_step_0(plant: Plant) -> bool:
    """True while the plant waits at step 0 with no fault (the record of step 0 is repeated)."""
    record = plant.record
    return record.step == 0 and not plant.ready() and not _has_fault(record)


def _waits_above_step_0(plant: Plant) -> tuple[int, int] | None:
    """The (epoch, step) of the record whose answer a lockstep plant waits for, when the step is
    above 0 and the record has no fault; else None (step 0 has the repeat of `_waits_at_step_0`)."""
    record = plant.record
    step = plant.waits_for()
    if step is None or step == 0 or _has_fault(record):
        return None
    return record.epoch, step


def _state_notes(record: StepRecord) -> tuple[str, ...]:
    """The notes of a record without those of one event (`_EVENT_NOTES`), which the node sends
    itself."""
    return tuple(note for note in record.notes if not note.startswith(_EVENT_NOTES))


def _diagnostics_key(record: StepRecord) -> object:
    """The health kinds and the state notes of a record: a change of them sends `/diagnostics` at
    once."""
    kinds = tuple(dict.fromkeys((line.kind.name, line.kind.fault) for line in record.health_lines))
    return kinds, _state_notes(record)


def main(args: list[str] | None = None) -> int:
    """The entry point `plant`: 0 after a normal stop, 1 when the node stops at start
    (`hs_plant.entry.run_node`)."""
    return run_node(PlantNode, "hs_plant", "the plant node", (HsError, StartFailure), args)
