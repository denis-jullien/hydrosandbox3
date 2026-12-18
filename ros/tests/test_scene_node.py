"""The scene node (`hs_scene.scene_node`; live desk design 6.1): `/fcs/scene` latched, `/tf` of
each frame and moving surface from `/joint_states` (thinned by sim time), `/tf_static` from
`base_link` to `base_link_fsd`, and the id check against `/fcs/plant/run` on `/diagnostics`.

One process: `rclpy` with the zenoh router of the session (conftest), the scene node and a test
node (the fake plant: it publishes `/joint_states` and `PlantRun`) on one
`SingleThreadedExecutor`. The craft is the small craft of `data/small/small.py` (the joint
`rake` with the foil `wing` and its flap `flap`): no store and no GPU. Only the MiniPOC id check
(`test_the_minipoc_plant_run_passes_the_id_check`) makes the simulator of the real run file.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from builtin_interfaces.msg import Time
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus
from hs_interfaces.msg import CraftScene, PlantRun
from hs_plant.convert import _FRD_FROM_FLU  # pyright: ignore[reportPrivateUsage]
from hs_scene.build import NOT_A_THING, SceneData, build, frame_poses
from hs_scene.scene_node import REPEAT_S, STATUS_NAME, SceneNode, StartFailure, id_mismatches
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import JointState
from tf2_msgs.msg import TFMessage

pytestmark = [pytest.mark.usefixtures("ros_context"),
              pytest.mark.filterwarnings("ignore::hydrosandbox.errors.JunctionWarning")]

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SMALL = HERE / "data" / "small" / "small.py"
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.py"

TIMEOUT_S = 10.0
"""The longest wait for a condition (no source: a test setting)."""
RELIABLE = QoSProfile(depth=100, reliability=ReliabilityPolicy.RELIABLE)
JOINTS = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
"""The QoS of the publisher of `/joint_states` of the plant node (`RELIABLE_QOS`)."""
LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                     durability=DurabilityPolicy.TRANSIENT_LOCAL)


def _time(seconds: float) -> Time:
    ns = round(seconds * 1e9)
    return Time(sec=ns // 1_000_000_000, nanosec=ns % 1_000_000_000)


def _seconds(stamp: Time) -> float:
    return stamp.sec + stamp.nanosec * 1e-9


class Desk:
    """The scene node, the fake plant and the executor."""

    def __init__(self, craft: Path = SMALL, params: str = "") -> None:
        self.scene = SceneNode(parameter_overrides=[
            Parameter("craft", value=str(craft)), Parameter("params", value=params)])
        self.node = Node("hs_scene_test")
        self.executor = SingleThreadedExecutor()
        self.executor.add_node(self.scene)
        self.executor.add_node(self.node)
        self.tf: list[TFMessage] = []
        self.diagnostics: list[DiagnosticArray] = []
        self.node.create_subscription(TFMessage, "/tf", self.tf.append, RELIABLE)
        self.node.create_subscription(DiagnosticArray, "/diagnostics", self.diagnostics.append,
                                      RELIABLE)
        self.joints = self.node.create_publisher(JointState, "/joint_states", JOINTS)
        self.runs = self.node.create_publisher(PlantRun, "/fcs/plant/run", LATCHED)

    @property
    def data(self) -> SceneData:
        return self.scene.data

    def statuses(self) -> list[DiagnosticStatus]:
        """Each status `hs_scene` received, in order."""
        return [s for a in self.diagnostics for s in a.status if s.name == STATUS_NAME]

    def spin_until(self, condition: Callable[[], bool], timeout_s: float = TIMEOUT_S) -> None:
        end = time.monotonic() + timeout_s
        while not condition():
            assert time.monotonic() < end, "the condition did not come in time"
            self.executor.spin_once(timeout_sec=0.01)

    def spin_for(self, wall_s: float) -> None:
        end = time.monotonic() + wall_s
        while time.monotonic() < end:
            self.executor.spin_once(timeout_sec=0.01)

    def joint_state(self, stamp_s: float, angles: dict[str, float]) -> None:
        message = JointState(name=list(angles), position=list(angles.values()))
        message.header.stamp = _time(stamp_s)
        self.joints.publish(message)

    def wait_for_reader(self) -> None:
        """Wait until the scene node reads `/joint_states` (a message before is lost)."""
        self.spin_until(lambda: self.joints.get_subscription_count() > 0)

    def run(self, **changes: Any) -> PlantRun:
        """A `PlantRun` with the ids of the scene, then `changes`."""
        data = self.data
        fields: dict[str, Any] = {
            "run_file": "/runs/small_plant.py", "craft_name": data.craft_name,
            "shape_id": data.shape_id, "mechanism_id": data.mechanism_id,
            "mesh_id": data.mesh_id, "mode": "realtime", "realtime_factor": 1.0, "dt_s": 0.005,
            "controller_period_s": 0.02, "epoch": 0, "paused": False}
        fields.update(changes)
        return PlantRun(**fields)

    def sets(self) -> list[float]:
        """The stamp of each `/tf` set of the scene node, in order."""
        return [_seconds(m.transforms[0].header.stamp) for m in self.tf
                if m.transforms and m.transforms[0].child_frame_id.startswith("hs/")]

    def close(self) -> None:
        self.executor.shutdown()
        self.scene.destroy_node()
        self.node.destroy_node()


@pytest.fixture
def desk() -> Iterator[Callable[..., Desk]]:
    made: list[Desk] = []

    def make(**options: Any) -> Desk:
        made.append(Desk(**options))
        return made[-1]

    yield make
    for each in made:
        each.close()


def test_scene_is_latched_for_a_late_reader(desk):
    d = desk()
    d.spin_for(0.5)
    got: list[CraftScene] = []
    d.node.create_subscription(CraftScene, "/fcs/scene", got.append, LATCHED)
    d.spin_until(lambda: len(got) > 0)
    scene = got[0]
    assert (scene.craft_name, scene.craft_file) == ("small", str(SMALL))
    assert (scene.shape_id, scene.mechanism_id, scene.mesh_id) == (
        d.data.shape_id, d.data.mechanism_id, d.data.mesh_id)
    assert [f.name for f in scene.frames] == [f.name for f in d.data.frames]
    assert len(scene.meshes) == len(d.data.meshes)
    assert _seconds(scene.stamp) > 0.0  # the node gives the stamp when it sends
    d.spin_for(0.3)
    assert len(got) == 1  # one time only


def test_tf_static_turns_base_link_to_base_link_fsd(desk):
    d = desk()
    got: list[TFMessage] = []
    d.node.create_subscription(TFMessage, "/tf_static", got.append, LATCHED)
    d.spin_until(lambda: len(got) > 0)
    (transform,) = got[0].transforms
    assert (transform.header.frame_id, transform.child_frame_id) == ("base_link",
                                                                     "base_link_fsd")
    t, q = transform.transform.translation, transform.transform.rotation
    assert (t.x, t.y, t.z) == (0.0, 0.0, 0.0)
    # 180 deg about x (FLU to FSD): the turn that the plant uses for base_link (hs_plant.convert)
    assert (q.w, q.x, q.y, q.z) == _FRD_FROM_FLU == (0.0, 1.0, 0.0, 0.0)


def test_tf_has_every_frame_and_surface_for_a_joint_state(desk):
    d = desk()
    d.wait_for_reader()
    angles = {"rake": 0.03, "flap": 0.05}
    d.joint_state(1.25, angles)
    d.spin_until(lambda: len(d.sets()) > 0)
    (message,) = [m for m in d.tf if m.transforms[0].child_frame_id.startswith("hs/")]
    poses = frame_poses(d.data, d.data.scene, angles)
    assert [t.child_frame_id for t in message.transforms] == [f"hs/{f.name}"
                                                             for f in d.data.frames]
    assert {f.kind for f in d.data.frames} >= {"body", "joint", "surface"}
    for transform, (name, (rotation, position)) in zip(message.transforms, poses.items(),
                                                       strict=True):
        assert transform.header.frame_id == "base_link_fsd"
        assert _seconds(transform.header.stamp) == pytest.approx(1.25, abs=1e-9)
        t = transform.transform.translation
        np.testing.assert_allclose([t.x, t.y, t.z], position, atol=1e-12, rtol=0, err_msg=name)
        q = transform.transform.rotation
        w, x, y, z = q.w, q.x, q.y, q.z
        turned = np.array([
            [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
            [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
            [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])
        np.testing.assert_allclose(turned, rotation, atol=1e-12, rtol=0, err_msg=name)
    # the flap surface turns: its pose is not that of its part
    assert not np.allclose(poses["wing.flaps[0]"][0], poses["rake"][0])


def test_tf_rate_is_thinned_to_20_ms_of_sim_time(desk):
    d = desk()
    d.wait_for_reader()
    for k in range(200):  # 1 s of sim time at 5 ms steps: 200 joint states
        d.joint_state(k * 0.005, {"rake": 0.0, "flap": 0.0})
        d.spin_for(0.005)  # the step period of the plant in real time: no joint state is lost
    d.spin_until(lambda: any(s == pytest.approx(0.98, abs=1e-9) for s in d.sets()))
    d.spin_for(0.3)
    sets = d.sets()
    assert len(sets) == 50
    np.testing.assert_allclose(sets, np.arange(50) * 0.020, atol=1e-9, rtol=0)


def _status(d: Desk, level: bytes, *words: str) -> Callable[[], bool]:
    def found() -> bool:
        return any(s.level == level and all(w in s.message for w in words)
                   for s in d.statuses())
    return found


def test_status_is_ok_with_no_plant_run_and_with_equal_ids(desk):
    d = desk()
    d.spin_until(_status(d, DiagnosticStatus.OK, "no /fcs/plant/run"))
    d.runs.publish(d.run())
    d.spin_until(_status(d, DiagnosticStatus.OK, "agree"))


def test_mesh_id_mismatch_gives_error_status(desk):
    d = desk()
    d.runs.publish(d.run(mesh_id="0123456789abcdef"))
    d.spin_until(_status(d, DiagnosticStatus.ERROR, "mesh id", d.data.mesh_id,
                         "0123456789abcdef"))
    # the status clears when the plant run agrees (a new plant)
    d.runs.publish(d.run(epoch=1))
    d.spin_until(lambda: d.statuses()[-1].level == DiagnosticStatus.OK)


@pytest.mark.parametrize("field", ["shape_id", "mechanism_id"])
def test_shape_or_mechanism_mismatch_gives_error_status(desk, field):
    d = desk()
    d.runs.publish(d.run(**{field: "fedcba9876543210"}))
    words = field.replace("_", " ")
    d.spin_until(_status(d, DiagnosticStatus.ERROR, words, getattr(d.data, field),
                         "fedcba9876543210"))


def test_a_params_set_other_than_that_of_the_plant_gives_error_status(desk, tmp_path):
    # The plant runs load the craft file with params={} (the written values, vessels/*/plant.py).
    # A scene of another set of values: here twist_deg moves the shape id only (measured
    # 2026-12-18: the mechanism id and the mesh id stay; the mesh id is of the solve only).
    craft = tmp_path / "small.py"
    shutil.copy(SMALL, craft)
    shutil.copy(SMALL.parent / "hull.stl", tmp_path / "hull.stl")
    (tmp_path / "small.params.json").write_text(
        '{"use": null, "sets": {"twisted": {"twist_deg": 2.0}}}\n')
    plant = build(craft, None)  # no set in use: the written values, as params={}
    d = desk(craft=craft, params="twisted")
    assert d.data.shape_id != plant.shape_id
    assert (d.data.mechanism_id, d.data.mesh_id) == (plant.mechanism_id, plant.mesh_id)
    d.runs.publish(d.run(shape_id=plant.shape_id))
    d.spin_until(_status(d, DiagnosticStatus.ERROR, "shape id", d.data.shape_id,
                         plant.shape_id))


def test_unknown_joint_names_warn_and_do_not_stop(desk):
    d = desk()
    d.wait_for_reader()
    d.joint_state(1.0, {"rake": 0.02, "ghost": 0.1})  # "flap" is missing: it is 0
    d.spin_until(lambda: len(d.sets()) == 1)
    d.spin_until(_status(d, DiagnosticStatus.WARN, "ghost", NOT_A_THING))
    message = d.tf[-1]
    poses = frame_poses(d.data, d.data.scene, {"rake": 0.02, "flap": 0.0})
    assert [t.child_frame_id for t in message.transforms] == [f"hs/{n}" for n in poses]
    t = message.transforms[-1].transform.translation
    np.testing.assert_allclose([t.x, t.y, t.z], list(poses.values())[-1][1], atol=1e-12)
    # a joint state with more names than positions: not used, a WARN, the node goes on
    bad = JointState(name=["rake", "flap"], position=[0.01])
    bad.header.stamp = _time(1.1)
    d.joints.publish(bad)
    d.spin_until(_status(d, DiagnosticStatus.WARN, "2 names and 1 position"))
    d.joint_state(1.2, {"rake": 0.01, "flap": 0.02})
    d.spin_until(lambda: len(d.sets()) == 2)
    assert d.sets()[-1] == pytest.approx(1.2, abs=1e-9)
    assert d.scene.context.ok()


def test_stamp_that_goes_back_restarts_the_thinning(desk):
    d = desk()
    d.runs.publish(d.run(epoch=0))  # the first plant run
    d.wait_for_reader()
    d.spin_for(0.2)
    d.joint_state(2.000, {"rake": 0.0})
    d.spin_until(lambda: len(d.sets()) == 1)
    d.joint_state(2.005, {"rake": 0.0})  # thinned: 5 ms after the last set
    d.spin_for(0.2)
    assert len(d.sets()) == 1
    d.joint_state(0.010, {"rake": 0.0})  # a reset or a new plant: the stamp goes back
    d.spin_until(lambda: len(d.sets()) == 2)
    assert d.sets()[-1] == pytest.approx(0.010, abs=1e-9)
    # a change of the pause in the same epoch: no restart, so the same stamp is not a set again
    d.runs.publish(d.run(epoch=0, paused=True))
    d.spin_for(0.2)
    d.joint_state(0.010, {"rake": 0.0})
    d.spin_for(0.2)
    assert len(d.sets()) == 2
    # a new epoch on /fcs/plant/run restarts it: the same stamp is a set again
    d.runs.publish(d.run(epoch=1, paused=True))
    d.spin_for(0.2)
    d.joint_state(0.010, {"rake": 0.0})
    d.spin_until(lambda: len(d.sets()) == 3)


def test_a_repeated_stamp_gives_one_set(desk):
    # The plant that waits at step 0 sends the joint state of step 0 again at each step period.
    # The thinning sends it one time only: /tf is not latched, so a reader that starts later gets
    # no frame of the craft until the sim time moves (a stated limit, task 8 report).
    d = desk()
    d.wait_for_reader()
    for _ in range(3):
        d.joint_state(0.0, {"rake": 0.0})
        d.spin_for(0.05)
    d.spin_for(0.2)
    assert d.sets() == [0.0]


def test_newest_set_is_repeated_after_one_wall_second_with_no_new_stamp(desk):
    # Ruling R-T8: a plant that waits at step 0 or is paused sends no new stamp; the newest set
    # goes out again after REPEAT_S of wall time with its stamp unchanged, for a late reader.
    d = desk()
    d.wait_for_reader()
    d.joint_state(3.000, {"rake": 0.01})
    d.spin_until(lambda: len(d.sets()) == 1)
    late: list[TFMessage] = []
    d.node.create_subscription(TFMessage, "/tf", late.append, RELIABLE)
    start = time.monotonic()
    d.spin_until(lambda: len(late) > 0, timeout_s=REPEAT_S + 2.0)
    assert time.monotonic() - start <= REPEAT_S + 0.5
    (repeat,) = late
    assert repeat.transforms[0].header.stamp == _time(3.000)
    assert [t.child_frame_id for t in repeat.transforms] == [f"hs/{f.name}"
                                                            for f in d.data.frames]
    assert [t.transform for t in repeat.transforms] == [t.transform for t in d.tf[0].transforms]
    # a new stamp goes out as before; the repeat then gives that one, never the older stamp
    d.joint_state(3.020, {"rake": 0.03})
    d.spin_until(lambda: any(s == pytest.approx(3.02, abs=1e-9) for s in d.sets()))
    d.spin_for(REPEAT_S + 0.3)
    stamps = d.sets()
    assert stamps[-1] == pytest.approx(3.02, abs=1e-9)
    assert stamps == sorted(stamps)


def test_after_a_pause_the_frames_reach_the_last_joint_state_in_the_repeat_time(desk):
    # Review of task 8, minor 1: the last joint state before a pause was thinned out; the repeat
    # poses it and sends it, so the flaps do not stay on the older set.
    d = desk()
    d.wait_for_reader()
    d.joint_state(4.000, {"rake": 0.01, "flap": 0.0})
    d.spin_until(lambda: len(d.sets()) == 1)
    last = {"rake": 0.02, "flap": 0.1}
    d.joint_state(4.005, last)  # thinned out; then the plant pauses
    start = time.monotonic()
    d.spin_until(lambda: len(d.sets()) == 2, timeout_s=REPEAT_S + 2.0)
    assert time.monotonic() - start <= REPEAT_S + 0.5
    message = d.tf[-1]
    assert message.transforms[0].header.stamp == _time(4.005)
    poses = frame_poses(d.data, d.data.scene, last)
    surface = next(i for i, f in enumerate(d.data.frames) if f.kind == "surface")
    t = message.transforms[surface].transform.translation
    np.testing.assert_allclose([t.x, t.y, t.z], list(poses.values())[surface][1], atol=1e-12)
    # the next repeat sends the same newest set again, not the older one
    d.spin_until(lambda: len(d.sets()) == 3, timeout_s=REPEAT_S + 2.0)
    assert d.sets()[-1] == pytest.approx(4.005, abs=1e-9)


def test_thinning_is_exact_with_wall_clock_stamps(desk):
    # A real boat stamps with the wall clock (about 1.8e9 s): 5 ms steps give a set each 20 ms.
    d = desk()
    d.wait_for_reader()
    start_ns = 1_797_619_389_263_028_622
    for k in range(20):
        message = JointState(name=["rake"], position=[0.0])
        ns = start_ns + k * 5_000_000
        message.header.stamp = Time(sec=ns // 1_000_000_000, nanosec=ns % 1_000_000_000)
        d.joints.publish(message)
        d.spin_for(0.005)
    d.spin_for(0.2)
    got = [m.transforms[0].header.stamp for m in d.tf]
    assert [(t.sec * 1_000_000_000 + t.nanosec - start_ns) // 1_000_000 for t in got] == [
        0, 20, 40, 60, 80]


def test_an_empty_craft_parameter_stops_at_start():
    with pytest.raises(StartFailure, match="give the parameter craft"):
        SceneNode(parameter_overrides=[Parameter("craft", value="")])


def test_a_craft_file_that_build_refuses_stops_with_exit_code_1(tmp_path):
    # A craft file with no solve: `build` raises InvalidDefinition (an HsError); `main` logs it
    # and gives 1. In its own process, because `main` calls rclpy.init.
    craft = tmp_path / "small.py"
    craft.write_text(SMALL.read_text().split("def solve(")[0])
    shutil.copy(SMALL.parent / "hull.stl", tmp_path / "hull.stl")
    done = subprocess.run(["ros2", "run", "hs_scene", "scene", "--ros-args", "-p",
                           f"craft:={craft}"], capture_output=True, text=True, timeout=120,
                          check=False)
    assert done.returncode == 1
    out = done.stdout + done.stderr
    assert "the scene node stops at start" in out and "has no solve settings" in out


def test_scene_node_imports_no_warp():
    code = (f"import sys, warnings; warnings.simplefilter('ignore'); "
            f"import hs_scene.scene_node; from hs_scene.build import build; "
            f"build({str(MINIPOC)!r}); "
            f"print(sorted(n for n in ('warp', 'hydrosandbox.solver.device') "
            f"if n in sys.modules))")
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           check=True, timeout=300)
    assert found.stdout.strip() == "[]"


@pytest.mark.skipif(
    "HS_STORE" not in os.environ,
    reason="needs HS_STORE: the folder of a store with the kept drag tables of the MiniPOC")
def test_the_minipoc_plant_run_passes_the_id_check():
    # The run file adds a VN-300 part to the craft (craft.with_parts): the ids do not move.
    from hs_plant.convert import plant_run_msg

    from hydrosandbox.plant import load_run

    run_file = ROOT / "vessels" / "minipoc" / "plant.py"
    message = plant_run_msg(load_run(run_file), run_file, "realtime", 1.0, 0, False)
    assert id_mismatches(build(MINIPOC), message) == []
