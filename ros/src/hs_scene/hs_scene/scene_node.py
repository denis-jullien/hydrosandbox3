"""The scene node `hs_scene` (live desk design 6.1): the core and one craft file, no simulator and
no GPU.

    ros2 run hs_scene scene --ros-args -p craft:=<craft file> [-p params:=<set name>]

Parameters: `craft` (the path of the craft file; necessary) and `params` (the name of a set of
the params file beside the craft file; empty: the set in use of that file, or the written values
when there is no file or no set in use; `hs_scene.build.build`). The plant run files load their
craft file with the written values (`params={}`, `vessels/*/plant.py`): a set that changes the
shape gives another shape id, and the id check below says so. A craft file that `build` refuses
stops the node at start with the reason (`main` writes it and gives the exit code 1).

Topics:

- `/fcs/scene` (out; reliable, transient local, depth 1): `CraftScene` one time, at the start, with
  the stamp of the node clock. A reader that starts later gets it.
- `/tf_static` (out; `tf2_ros.StaticTransformBroadcaster`): `base_link` (FLU) to `base_link_fsd`
  (FSD), a turn of 180 deg about x. The plant node does not publish it (it gives only `map` to
  `base_link` on `/tf`), so this node is its one publisher.
- `/tf` (out; reliable, depth 10, as the plant): for a joint state that is due, one message with
  the transform from `base_link_fsd` to `hs/<name>` of each frame and each moving surface
  (`hs_scene.convert.transforms`), each the whole pose from `base_link_fsd`, with the stamp of the
  joint state. A joint state is due when its stamp is 20 ms or more of sim time after the stamp of
  the last set (`thin.PoseGate` with no wall time limit: design 6.1 gives the sim time only), so
  at most one set each 20 ms of sim time for new stamps. A stamp below that of the last joint
  state (a reset, a new plant process) and a new epoch on `/fcs/plant/run` start the thinning
  again: the next joint state is due. The repeat (ruling R-T8): when no set went out for
  `REPEAT_S` of wall time, the newest set goes out again with its stamp unchanged, so a reader
  that starts while the plant waits at step 0 or is paused gets each `hs/<name>` frame. When the
  newest joint state was thinned out and its stamp is newer than that of the newest set, the
  repeat poses it and sends it as the new newest set, so after a pause the frames reach the last
  joint state in `REPEAT_S`. A repeat never sends a stamp older than the newest set; a restart
  forgets the newest set and the thinned joint state.

  A new epoch comes on two topics, and their order is not fixed. If the new `PlantRun` comes
  first, a joint state of the old epoch that comes after it is sent one time; the first joint
  state of the new epoch has a lower stamp, so it restarts the thinning and is sent: the frames
  are correct again. If the first joint state of the new epoch comes first, it is sent, and then
  the `PlantRun` restart forgets it. The next joint state is sent (a plant that waits at step 0
  sends step 0 again at each step period), but if the plant sends none (paused after the reset),
  the repeat has no set and a reader that starts later gets no `hs/<name>` frame until the plant
  sends a joint state (a stated limit, review of task 8, minor 2).
- `/joint_states` (in; reliable, depth `_JOINT_DEPTH`): the angle of each joint, flap and moving
  panel by its thing name (`hs_plant.convert.joint_state_msg`). A name that the craft does not
  have, a value that is not finite and a value that the core refuses are left out (`Posed`); a
  thing that is not given is at 0. A message whose count of names and of positions differ is not
  used. Neither stops the node: each goes on `/diagnostics` as a WARN.
- `/fcs/plant/run` (in; reliable, transient local, depth 1): the ids of the plant run. The node
  compares the shape id, the mechanism id and the mesh id of each `PlantRun` with those of the
  scene (`id_mismatches`). A scene of another solve or of other values draws wrong strips with no
  other sign.
- `/diagnostics` (out): one status `hs_scene` (`STATUS_NAME`). ERROR when an id differs (the
  message names the two ids of each), else WARN when a joint state was not used or names were
  left out, else OK. With no `PlantRun` yet the status is OK and says that the ids are not
  checked (a real boat has no plant run, design G5). The pace is that of the plant
  (`hs_plant.diagnostics.DiagnosticsPace`, ruling P20): a change goes out at once when it is an
  ERROR or 0.1 s after the last message, and with no change one message each second.
"""

from __future__ import annotations

import time
from typing import Any

import rclpy
from builtin_interfaces.msg import Time
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from geometry_msgs.msg import TransformStamped
from hs_interfaces.msg import CraftScene, PlantRun
from hs_plant.diagnostics import DiagnosticsPace
from rclpy.clock import Clock as SteadyClock
from rclpy.clock_type import ClockType
from rclpy.executors import ExternalShutdownException
from rclpy.logging import get_logger
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import JointState
from tf2_msgs.msg import TFMessage
from tf2_ros import StaticTransformBroadcaster

from hs_scene.build import Posed, SceneData, build
from hs_scene.convert import BODY_FRAME, scene_msg, transforms
from hs_scene.thin import PoseGate
from hydrosandbox.errors import HsError

__all__ = ["STATUS_NAME", "SceneNode", "StartFailure", "id_mismatches", "main"]

STATUS_NAME = "hs_scene"
"""The name of the status of the node on `/diagnostics`."""
ROS_BODY_FRAME = "base_link"
"""The body frame of ROS (FLU), the child of `map` on the `/tf` of the plant."""

_LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                      durability=DurabilityPolicy.TRANSIENT_LOCAL)
"""The QoS of `/fcs/scene` (out) and `/fcs/plant/run` (in): a reader that starts later gets the
last message."""
_TF_QOS = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
"""The QoS of `/tf`: that of the `/tf` publisher of the plant node (`RELIABLE_QOS`)."""
_DIAGNOSTICS_QOS = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
"""The QoS of `/diagnostics`: that of the nodes of `hs_plant` (`RELIABLE_QOS`)."""
_JOINT_DEPTH = 50
"""The depth of the subscription to `/joint_states` (reliable, as the publisher of the plant).
In lockstep the plant sends the joint states of one controller period at once (no source: the
depth of the record subscriptions of the M7 stand-in, `standin_node._RECORDS`). A joint state
that is lost only makes a set later: the history drops the oldest, and a pose needs only the
newest."""
REPEAT_S = 1.0
"""The wall time with no set after which the newest set goes out again (ruling R-T8; no
source)."""
_TICK_S = 0.010
"""The period of the timer that checks the pace of `/diagnostics` (no source: as the M7 stand-in,
a tenth of `DIAGNOSTICS_MIN_INTERVAL_NS`)."""
_IDS = (("shape id", "shape_id"), ("mechanism id", "mechanism_id"), ("mesh id", "mesh_id"))
"""The ids that the node compares: the words of the message and the field of the two sides."""


class StartFailure(Exception):
    """A parameter of the node that is not valid: the node stops at start with this reason."""


def id_mismatches(data: SceneData, run: PlantRun) -> list[str]:
    """One text for each id of `data` that differs from the id of the plant run `run` (shape,
    mechanism, mesh): it names the id of the scene and the id of the plant. Empty when the three
    agree."""
    return [f"{words} differs: scene {getattr(data, field)} ({data.craft_file}), plant "
            f"{getattr(run, field)} ({run.run_file})"
            for words, field in _IDS if getattr(data, field) != getattr(run, field)]


def _ns(stamp: Time) -> int:
    return stamp.sec * 1_000_000_000 + stamp.nanosec


class SceneNode(Node):
    """The scene node `hs_scene` (module docstring). `node_options`: the keywords of `Node` (for
    example `parameter_overrides`). Refused at start: `StartFailure` for a parameter, the
    `HsError` of `build` for the craft file."""

    def __init__(self, **node_options: Any) -> None:
        super().__init__("hs_scene", **node_options)
        try:
            self._start()
        except BaseException:
            self.destroy_node()
            raise

    def _start(self) -> None:
        craft = str(self.declare_parameter("craft", "").value)
        params = str(self.declare_parameter("params", "").value)
        if not craft:
            raise StartFailure("give the parameter craft: the path of a craft file")
        start_s = time.monotonic()
        self._data = build(craft, params or None)
        self.get_logger().info(f"scene of {self._data.craft_file}: "
                               f"{time.monotonic() - start_s:.2f} s")
        self._posed = Posed(self._data)
        self._gate = PoseGate(wall_s=0.0)
        self._last_ns: int | None = None  # the stamp of the last joint state
        # The gate gets the time from the first joint state after a reset, so a stamp of the wall
        # clock (a real boat, about 1.8e9 s) keeps the resolution of 1 ns in a float.
        self._base_ns: int | None = None
        self._run: PlantRun | None = None
        self._epoch: int | None = None
        self._bad_joint_state = ""  # the reason why the last joint state was not used
        self._pace = DiagnosticsPace()
        self._status_key: object = None
        self._steady = SteadyClock(clock_type=ClockType.STEADY_TIME)
        self._newest: TFMessage | None = None  # the newest set, for the repeat
        self._newest_ns = 0  # the stamp of the newest set
        # the newest joint state that the thinning left out: names, positions, stamp
        self._held: tuple[list[str], list[float], Time] | None = None
        self._sent_ns = 0  # the steady time of the last set or repeat

        self._tf = self.create_publisher(TFMessage, "/tf", _TF_QOS)
        self._diagnostics = self.create_publisher(DiagnosticArray, "/diagnostics",
                                                  _DIAGNOSTICS_QOS)
        self._static = StaticTransformBroadcaster(self)
        self._static.sendTransform(_flu_to_fsd(self.get_clock().now().to_msg()))
        scene = self.create_publisher(CraftScene, "/fcs/scene", _LATCHED)
        message = scene_msg(self._data)
        message.stamp = self.get_clock().now().to_msg()
        scene.publish(message)
        self.create_subscription(
            JointState, "/joint_states", self._on_joints,
            QoSProfile(depth=_JOINT_DEPTH, reliability=ReliabilityPolicy.RELIABLE))
        self.create_subscription(PlantRun, "/fcs/plant/run", self._on_run, _LATCHED)
        self.create_timer(_TICK_S, self._on_tick, clock=self._steady)
        self._on_change()

    @property
    def data(self) -> SceneData:
        """The scene of the craft file of the node."""
        return self._data

    # inputs ------------------------------------------------------------------------------------

    def _on_joints(self, message: JointState) -> None:
        names, positions = list(message.name), list(message.position)
        if len(names) != len(positions):
            self._bad_joint_state = (f"a joint state with {len(names)} names and "
                                     f"{len(positions)} positions is not used")
            self._on_change()
            return
        stamp_ns = _ns(message.header.stamp)
        if self._last_ns is not None and stamp_ns < self._last_ns:
            self._restart()  # a reset or a new plant process: the stamp goes back
        self._last_ns = stamp_ns
        if self._base_ns is None:
            self._base_ns = stamp_ns
        if not self._gate.due((stamp_ns - self._base_ns) * 1e-9, time.monotonic()):
            self._held = (names, positions, message.header.stamp)
            return
        self._held = None
        if self._pose(names, positions, message.header.stamp):
            self._send_newest()

    def _pose(self, names: list[str], positions: list[float], stamp: Time) -> bool:
        """Pose the joint state and keep it as the newest set; False when it is not used."""
        try:
            poses, _ = self._posed.pose(dict(zip(names, (float(p) for p in positions),
                                                 strict=True)))
        except HsError as error:
            self._bad_joint_state = f"a joint state is not used: {error.message}"
            self._on_change()
            return False
        self._bad_joint_state = ""
        self._newest = TFMessage(transforms=transforms(poses, stamp))
        self._newest_ns = _ns(stamp)
        self._on_change()
        return True

    def _on_run(self, run: PlantRun) -> None:
        if run.epoch != self._epoch:  # a new epoch, or the first plant run
            self._restart()
        self._epoch = int(run.epoch)
        self._run = run
        self._on_change()

    def _restart(self) -> None:
        """Start the thinning again: the next joint state is due."""
        self._gate.reset()
        self._last_ns = self._base_ns = None
        self._newest = None
        self._held = None

    def _send_newest(self) -> None:
        if self._newest is not None:
            self._tf.publish(self._newest)
            self._sent_ns = self._now_ns()

    def _on_tick(self) -> None:
        if self._now_ns() - self._sent_ns >= round(REPEAT_S * 1e9):
            held, self._held = self._held, None
            if held is not None and (self._newest is None or _ns(held[2]) > self._newest_ns):
                self._pose(*held)
            self._send_newest()
        if self._pace.due(self._now_ns()):
            self._publish_diagnostics()

    # diagnostics -------------------------------------------------------------------------------

    def _status(self) -> DiagnosticStatus:
        data, run = self._data, self._run
        errors = [] if run is None else id_mismatches(data, run)
        warnings = [f"{name}: {why}" for name, why in sorted(self._posed.dropped.items())]
        if warnings:
            warnings = ["names of /joint_states left out: " + ", ".join(warnings)]
        if self._bad_joint_state:
            warnings.append(self._bad_joint_state)
        if errors:
            level = DiagnosticStatus.ERROR
        elif warnings:
            level = DiagnosticStatus.WARN
        else:
            level = DiagnosticStatus.OK
        if run is None:
            head = ["no /fcs/plant/run: the ids are not checked"]
        elif not errors:
            head = ["the ids of the scene and of the plant run agree"]
        else:
            head = []
        status = DiagnosticStatus(level=level, name=STATUS_NAME, hardware_id=STATUS_NAME,
                                  message="; ".join([*errors, *head, *warnings]))
        values = [("craft_file", data.craft_file), ("scene_shape_id", data.shape_id),
                  ("scene_mechanism_id", data.mechanism_id), ("scene_mesh_id", data.mesh_id)]
        if run is not None:
            values += [("run_file", run.run_file), ("plant_shape_id", run.shape_id),
                       ("plant_mechanism_id", run.mechanism_id), ("plant_mesh_id", run.mesh_id),
                       ("epoch", str(run.epoch))]
        status.values = [KeyValue(key=key, value=value) for key, value in values]
        return status

    def _on_change(self) -> None:
        status = self._status()
        key = (status.level, status.message)
        if key != self._status_key and self._pace.change(
                self._now_ns(), fault=status.level == DiagnosticStatus.ERROR):
            self._publish_diagnostics(status)

    def _publish_diagnostics(self, status: DiagnosticStatus | None = None) -> None:
        status = self._status() if status is None else status
        message = DiagnosticArray(status=[status])
        message.header.stamp = self.get_clock().now().to_msg()
        self._diagnostics.publish(message)
        self._status_key = (status.level, status.message)
        self._pace.sent(self._now_ns())

    def _now_ns(self) -> int:
        return self._steady.now().nanoseconds


def _flu_to_fsd(stamp: Time) -> TransformStamped:
    """The static transform from `base_link` (FLU) to `base_link_fsd` (FSD): 180 deg about x."""
    message = TransformStamped()
    message.header.stamp = stamp
    message.header.frame_id = ROS_BODY_FRAME
    message.child_frame_id = BODY_FRAME
    q = message.transform.rotation
    q.w, q.x, q.y, q.z = 0.0, 1.0, 0.0, 0.0
    return message


def main(args: list[str] | None = None) -> int:
    """The entry point `scene`: 0 after a normal stop, 1 when the node stops at start."""
    rclpy.init(args=args)
    try:
        try:
            node = SceneNode()
        except (HsError, StartFailure) as error:
            get_logger(STATUS_NAME).fatal(f"the scene node stops at start: {error}")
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
