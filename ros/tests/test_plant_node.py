"""The plant node (`hs_plant.plant_node`; ROS node design 5.2): the start, the step 0 wait, the
real time and lockstep pacing, reset, pause and step, the sea, the sensor topics, the identity
of the run (`/fcs/plant/run`).

One process: `rclpy` with the zenoh router of the session (conftest), the plant node and a test
node on one `SingleThreadedExecutor`. The run is the typed MiniPOC of `ros_minipoc.py` through a
run file in `tmp_path`; its simulator and trim are made one time for the session. Each test
spins until a condition, with a time limit; a `realtime_factor` above 1 keeps the tests short.
"""

import dataclasses
import math
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus
from hs_interfaces.msg import (
    ActuatorCommand,
    DriveState,
    HingeLoads,
    PlantFailures,
    PlantRun,
    PlantSea,
    PlantTruth,
    PlantVentilation,
    RadarSample,
    SeaTable,
    ViewFlow,
    ViewLoads,
    Vn300Sample,
)
from hs_interfaces.srv import Fail, StartAir, Step
from hs_plant import plant_node
from hs_plant.convert import (
    part_loads_msg,
    plant_ventilation_msg,
    sea_of,
    seconds,
    stamp,
    view_flow_msg,
)
from hs_plant.diagnostics import DIAGNOSTICS_MIN_INTERVAL_NS, DIAGNOSTICS_PERIOD_NS, DiagnosticsPace
from hs_plant.plant_node import MAX_STEPS_PER_CALL, POSE_REPEAT_S, PlantNode, StartFailure
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from ros_minipoc import (
    DRIVES,
    TEST_PERIOD_S,
    CountDrive,
    boat_command,
    boat_run_file,
    made,
    run_file,
    trim_command,
)
from rosgraph_msgs.msg import Clock
from std_srvs.srv import SetBool, Trigger
from tf2_msgs.msg import TFMessage

import hydrosandbox as hs
from hydrosandbox.errors import HsError
from hydrosandbox.plant import DriveFault, Failure
from hydrosandbox.sensors.kinds import LOCKED_ON_HULL_ECHO_KIND
from hydrosandbox.sim.engines import FlowFields
from hydrosandbox.sim.ventilation import VENTILATION_ENDED_KIND
from hydrosandbox.solver.sea_step import SEA_ROWS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gate_parts

pytestmark = pytest.mark.usefixtures("ros_context")

TIMEOUT_S = 30.0
"""The longest wait for a condition (no source: a test setting; the first node of a session also
waits for the trim, some seconds)."""

BEST_EFFORT = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
"""The QoS of the subscription of `rclpy` to `/clock` (rclpy/time_source.py)."""
SENSOR = QoSProfile(depth=50, reliability=ReliabilityPolicy.BEST_EFFORT)
"""Best effort, as the publisher of a fast sensor; a depth above 1, because a step gives two
samples of the VN-300 (400 Hz, 5 ms steps)."""
RELIABLE = QoSProfile(depth=100, reliability=ReliabilityPolicy.RELIABLE)
LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                     durability=DurabilityPolicy.TRANSIENT_LOCAL)


class Loop:
    """The plant node, a test node with its subscriptions and publishers, and the executor."""

    def __init__(self, plant: PlantNode) -> None:
        self.plant = plant
        self.node = Node("hs_plant_test")
        self.executor = SingleThreadedExecutor()
        self.executor.add_node(plant)
        self.executor.add_node(self.node)
        self.got: dict[str, list[Any]] = {}
        self._listen(PlantTruth, "/fcs/plant/truth", RELIABLE)
        self._listen(Clock, "/clock", BEST_EFFORT)
        self._listen(DiagnosticArray, "/diagnostics", RELIABLE)
        self._listen(DriveState, "/fcs/plant/drive", RELIABLE)
        self._listen(RadarSample, "/fcs/sensors/radar_port", SENSOR)
        self._listen(Vn300Sample, "/fcs/sensors/imu", SENSOR)
        self.commands = self.node.create_publisher(ActuatorCommand, "/fcs/actuators/command",
                                                   QoSProfile(depth=10))
        self.seas = self.node.create_publisher(SeaTable, "/fcs/sea", LATCHED)

    def _listen(self, kind: type, topic: str, qos: QoSProfile) -> None:
        self.got[topic] = []
        self.node.create_subscription(kind, topic, self.got[topic].append, qos)

    @property
    def truths(self) -> list[PlantTruth]:
        return self.got["/fcs/plant/truth"]

    def statuses(self) -> list[Any]:
        """Each status of each diagnostics array received."""
        return [status for array in self.got["/diagnostics"] for status in array.status]

    def notes(self) -> list[str]:
        """The messages of the status "notes" of each diagnostics array received."""
        return [status.message for array in self.got["/diagnostics"] for status in array.status
                if status.name == "hs_plant: notes"]

    def spin_until(self, condition: Callable[[], bool], timeout_s: float = TIMEOUT_S) -> None:
        end = time.monotonic() + timeout_s
        while not condition():
            assert time.monotonic() < end, "the condition did not come in time"
            self.executor.spin_once(timeout_sec=0.01)

    def spin_for(self, wall_s: float) -> None:
        end = time.monotonic() + wall_s
        while time.monotonic() < end:
            self.executor.spin_once(timeout_sec=0.01)

    def command(self, *, epoch: int = 0, answers_step: int = -1,
                values: tuple[float, ...] | None = None,
                command: tuple[tuple[str, ...], tuple[float, ...]] | None = None) -> None:
        """Send the command of the trim (or `values`, or the names and values `command` of
        another run), stamped with the time of the last true state."""
        names, trim_values = trim_command() if command is None else command
        values = trim_values if values is None else values
        stamp_s = seconds(self.truths[-1].stamp) if self.truths else 0.0
        self.commands.publish(ActuatorCommand(
            stamp=stamp(stamp_s), epoch=epoch, answers_step=answers_step,
            names=list(names), values=list(values)))

    def call(self, kind: type, name: str, request: Any) -> Any:
        client = self.node.create_client(kind, name)
        assert client.wait_for_service(timeout_sec=TIMEOUT_S)
        future = client.call_async(request)
        self.spin_until(future.done)
        return future.result()

    def close(self) -> None:
        self.executor.shutdown()
        self.plant.destroy_node()
        self.node.destroy_node()


@pytest.fixture(scope="module", autouse=True)
def simulator() -> None:
    """Make the simulator and its trim before the first test (some seconds on the GPU)."""
    made()


@pytest.fixture
def loop(tmp_path) -> Iterator[Callable[..., Loop]]:
    made_loops: list[Loop] = []

    def make(*, drive: bool = False, **parameters: Any) -> Loop:
        given = {"run": str(run_file(tmp_path, drive=drive)), **parameters}
        plant = PlantNode(parameter_overrides=[Parameter(k, value=v) for k, v in given.items()])
        made_loops.append(Loop(plant))
        return made_loops[-1]

    yield make
    for each in made_loops:
        each.close()


def test_the_node_stops_at_start_with_the_reason_when_the_run_file_is_wrong(tmp_path):
    wrong = tmp_path / "wrong.py"
    wrong.write_text("run = 3\n")
    done = subprocess.run(["ros2", "run", "hs_plant", "plant", "--ros-args", "-p",
                           f"run:={wrong}"], check=False, capture_output=True, text=True,
                          timeout=120, env=os.environ)
    assert done.returncode != 0
    assert "the plant node stops at start" in done.stderr
    assert str(wrong) in done.stderr  # the reason of load_run names the file
    with pytest.raises(StartFailure, match="give the parameter run"):
        PlantNode()
    with pytest.raises(HsError, match="there is no file"):
        PlantNode(parameter_overrides=[Parameter("run", value=str(tmp_path / "none.py"))])
    with pytest.raises(StartFailure, match="mode"):
        PlantNode(parameter_overrides=[Parameter("run", value=str(run_file(tmp_path))),
                                       Parameter("mode", value="fast")])


def test_it_publishes_step_0_until_a_command_arrives_then_the_clock_runs(loop):
    lp = loop(realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 3)
    assert {(t.epoch, t.step, seconds(t.stamp), t.command_active) for t in lp.truths} == {
        (0, 0, 0.0, False)}
    assert {seconds(c.clock) for c in lp.got["/clock"]} <= {0.0}
    assert lp.got["/fcs/sensors/imu"] == [] and lp.got["/fcs/sensors/radar_port"] == []
    lp.spin_until(lambda: "waits for the first command" in lp.notes())
    waiting = len(lp.truths)
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 20)
    steps = [t.step for t in lp.truths[waiting:] if t.step > 0]
    assert steps == list(range(1, steps[-1] + 1))  # no step skipped, none added
    assert all(t.command_active for t in lp.truths[waiting:] if t.step > 0)
    lp.spin_until(lambda: seconds(lp.got["/clock"][-1].clock) > 0.0)
    clocks = [seconds(c.clock) for c in lp.got["/clock"]]
    assert clocks == sorted(clocks)


def test_a_lockstep_plant_repeats_the_record_it_waits_on_at_a_later_step(loop):
    # Command order design 6 item 4: a controller node that starts while the plant waits at a
    # step above 0 gets the record of that step. The repeat comes on the wall timer of the pose
    # repeat, after the plant waited for one whole period of it, so a run with a controller that
    # answers has no repeat.
    lp = loop(mode="lockstep", realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command(answers_step=0)
    lp.spin_until(lambda: "waits for the answer of step 10" in lp.notes())
    lp.spin_for(0.2)
    assert sum(t.step == 10 for t in lp.truths) == 1  # no repeat in a short wait
    lp.spin_until(lambda: sum(t.step == 10 for t in lp.truths) >= 2, 3 * POSE_REPEAT_S)
    first, *repeats = [t for t in lp.truths if t.step == 10]
    def fields(t: PlantTruth) -> tuple[Any, ...]:
        return (t.epoch, t.stamp, list(t.position_ned_m), list(t.quaternion_wxyz),
                list(t.command_values))

    assert repeats and all(fields(t) == fields(first) for t in repeats)
    count = len(lp.got["/fcs/sensors/imu"])
    lp.spin_for(1.5 * POSE_REPEAT_S)
    assert len(lp.got["/fcs/sensors/imu"]) == count  # a repeat sends no sensor sample
    lp.command(answers_step=10)  # the answer of the repeated step: the plant goes on
    lp.spin_until(lambda: lp.truths[-1].step == 20)


def test_a_paused_real_time_plant_at_a_later_step_repeats_no_record(loop):
    lp = loop(realtime_factor=2.0)
    lp.spin_until(lambda: "waits for the first command" in lp.notes())
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 5)
    _pause(lp, True)
    lp.spin_for(0.1)
    count = len(lp.truths)
    lp.spin_for(2.5 * POSE_REPEAT_S)
    assert len(lp.truths) == count


def _steps_once(truths) -> list[int]:
    """The steps of `truths` in order, with the repeats of one step left out: a lockstep plant
    that waits sends the record of its step again (step 0 at each tick, a later step each
    `POSE_REPEAT_S`), so the count of the copies depends on the wall time."""
    steps: list[int] = []
    for truth in truths:
        if not steps or truth.step != steps[-1]:
            steps.append(truth.step)
    return steps


def test_lockstep_publishes_exactly_one_controller_period_per_answer(loop):
    lp = loop(mode="lockstep", realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 2)
    assert {t.step for t in lp.truths} == {0}
    waiting = len(lp.truths)
    lp.command(answers_step=0)  # the plant waits at step 0 for the answer of step 0
    lp.spin_until(lambda: lp.truths[-1].step == 10)  # TEST_PERIOD_S 0.05 s / 5 ms
    lp.spin_until(lambda: "waits for the answer of step 10" in lp.notes())
    lp.spin_for(0.2)
    # The repeats of step 0 that were on the way when the command came are left out.
    assert _steps_once(t for t in lp.truths[waiting:] if t.step > 0) == list(range(1, 11))

    first = len(lp.truths)
    lp.command(answers_step=10)
    lp.spin_until(lambda: lp.truths[-1].step == 20)
    lp.spin_until(lambda: "waits for the answer of step 20" in lp.notes())
    lp.spin_for(2.5 * POSE_REPEAT_S)  # long enough for a repeat of step 20
    assert _steps_once(t for t in lp.truths[first:] if t.step > 10) == list(range(11, 21))
    # Review Focus 4: an answer that never comes. The plant waits, says so one time per second
    # of wall time, and reset still works.
    before = lp.notes().count("waits for the answer of step 20")
    lp.spin_for(1.5)
    assert lp.notes().count("waits for the answer of step 20") >= before + 1
    assert lp.truths[-1].step == 20
    reply = lp.call(Trigger, "/fcs/plant/reset", Trigger.Request())
    assert reply.success
    lp.spin_until(lambda: (lp.truths[-1].epoch, lp.truths[-1].step) == (1, 0))


def test_reset_raises_the_epoch_and_pause_then_step_makes_n_steps(loop):
    lp = loop(realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 5)
    reply = lp.call(Trigger, "/fcs/plant/reset", Trigger.Request())
    assert reply.success and "epoch 1" in reply.message
    lp.spin_until(lambda: (lp.truths[-1].epoch, lp.truths[-1].step) == (1, 0))
    lp.command(epoch=0)  # Review Focus 1: the old epoch is refused, the plant keeps waiting
    lp.spin_for(0.2)
    assert {(t.epoch, t.step) for t in lp.truths[-3:]} == {(1, 0)}
    reply = lp.call(Step, "/fcs/plant/step", Step.Request(steps=3))
    assert not reply.success and "not paused" in reply.message
    lp.command(epoch=1)
    lp.spin_until(lambda: lp.truths[-1].step >= 5)
    assert lp.call(SetBool, "/fcs/plant/pause", SetBool.Request(data=True)).success
    lp.spin_for(0.1)
    paused_at = lp.truths[-1].step
    lp.spin_for(0.2)
    assert lp.truths[-1].step == paused_at
    seen = len(lp.truths)
    reply = lp.call(Step, "/fcs/plant/step", Step.Request(steps=4))
    assert reply.success
    lp.spin_until(lambda: len(lp.truths) >= seen + 4)
    lp.spin_for(0.1)
    assert [t.step for t in lp.truths[seen:]] == [paused_at + i for i in range(1, 5)]
    assert {t.epoch for t in lp.truths[seen:]} == {1}
    assert lp.call(SetBool, "/fcs/plant/pause", SetBool.Request(data=False)).success
    lp.spin_until(lambda: lp.truths[-1].step > paused_at + 4)


def test_one_command_of_the_trim_flies_a_real_time_plant_with_no_controller(loop):
    # The plant alone of the gate scripts (ros/scripts/gate_parts.py): the true state of step 0
    # holds the command of the trim. A plant with no command waits (the test of step 0 above);
    # one command that is sent back flies it, and the plant holds that command.
    lp = loop(realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    zero = lp.truths[0]
    assert tuple(zero.command_values) == trim_command()[1]
    lp.commands.publish(gate_parts.trim_answer(zero))
    lp.spin_until(lambda: lp.truths[-1].step >= 100)  # 0.5 s: more than the timeout of 0.2 s
    assert "command stale" in lp.notes()
    assert not lp.truths[-1].command_active
    flown = [t for t in lp.truths if t.step > 0]
    assert {tuple(t.command_values) for t in flown} == {trim_command()[1]}


def test_a_late_command_is_refused_and_the_plant_keeps_its_command(loop):
    # Realtime: a command whose stamp is more than the timeout (0.2 s) old does not fly.
    lp = loop(realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 60)  # 0.3 s
    names, values = trim_command()
    moved = tuple(v + 0.01 if name == "flap_port_cmd" else v
                  for name, v in zip(names, values, strict=True))
    late = ActuatorCommand(stamp=stamp(0.0), epoch=0, answers_step=0, names=list(names),
                           values=list(moved))
    lp.commands.publish(late)
    after = lp.truths[-1].step + 20
    lp.spin_until(lambda: lp.truths[-1].step >= after)
    assert {tuple(t.command_values) for t in lp.truths} == {values}
    lp.command(values=moved)  # the same values with a new stamp fly
    lp.spin_until(lambda: tuple(lp.truths[-1].command_values) == moved)


def test_step_refuses_more_steps_than_the_largest_count_of_one_call(loop):
    # Ruling P16: one call of /fcs/plant/step runs in one callback, so a large count blocks the
    # node (no pause, reset or command is read). Above MAX_STEPS_PER_CALL it makes no step.
    assert MAX_STEPS_PER_CALL == 2000
    lp = loop(realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 5)
    assert lp.call(SetBool, "/fcs/plant/pause", SetBool.Request(data=True)).success
    lp.spin_for(0.1)
    paused_at = lp.plant.plant.record.step
    reply = lp.call(Step, "/fcs/plant/step", Step.Request(steps=MAX_STEPS_PER_CALL + 1))
    assert not reply.success
    assert reply.message == ("2001 steps is more than 2000, the largest count of one call; give "
                             "2000 or less")
    assert lp.plant.plant.record.step == paused_at
    reply = lp.call(Step, "/fcs/plant/step", Step.Request(steps=2))
    assert reply.success and lp.plant.plant.record.step == paused_at + 2


def test_the_identity_of_the_run_is_latched_at_the_start_and_after_a_pause_or_reset(loop,
                                                                                    tmp_path):
    # Design 7.1 of the studio live design: one message at the end of the start, after each
    # change of the pause and after each reset; none for a step.
    lp = loop(realtime_factor=2.0)
    runs: list[PlantRun] = []
    # The reader starts after the node: the message of the start comes through the latch.
    lp.node.create_subscription(PlantRun, "/fcs/plant/run", runs.append, LATCHED)
    lp.spin_until(lambda: len(runs) >= 1)
    lp.spin_for(0.2)
    assert len(runs) == 1
    first = runs[0]
    assert first.run_file == str(run_file(tmp_path).resolve())
    assert (first.mode, first.realtime_factor) == ("realtime", 2.0)
    assert (first.epoch, first.paused) == (0, False)
    assert (first.dt_s, first.controller_period_s) == (lp.plant.plant.dt_s, TEST_PERIOD_S)
    assert tuple(first.control_names) == lp.plant.plant.control_names
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 50)  # no message per step
    assert len(runs) == 1
    assert lp.call(SetBool, "/fcs/plant/pause", SetBool.Request(data=True)).success
    lp.spin_until(lambda: len(runs) >= 2)
    assert (runs[-1].epoch, runs[-1].paused) == (0, True)
    assert lp.call(SetBool, "/fcs/plant/pause", SetBool.Request(data=True)).success
    lp.spin_for(0.2)
    assert len(runs) == 2  # a pause of a paused plant is no change: no message
    assert lp.call(SetBool, "/fcs/plant/pause", SetBool.Request(data=False)).success
    lp.spin_until(lambda: len(runs) >= 3)
    assert (runs[-1].epoch, runs[-1].paused) == (0, False)
    assert lp.call(Trigger, "/fcs/plant/reset", Trigger.Request()).success
    lp.spin_until(lambda: len(runs) >= 4)
    assert (runs[-1].epoch, runs[-1].paused) == (1, False)
    lp.spin_for(0.2)
    assert len(runs) == 4
    assert {(r.run_file, r.shape_id, r.mechanism_id) for r in runs} == {
        (first.run_file, first.shape_id, first.mechanism_id)}


def test_a_sea_message_is_applied_and_a_too_large_one_is_on_diagnostics(loop, monkeypatch):
    lp = loop(realtime_factor=2.0)
    given: list[tuple[Any, Any]] = []
    real = lp.plant.plant.set_sea

    def set_sea(sea: Any) -> Any:
        reason = real(sea)
        given.append((sea, reason))
        return reason

    monkeypatch.setattr(lp.plant.plant, "set_sea", set_sea)
    lp.seas.publish(SeaTable(amplitude_m=[0.05], omega_rads=[3.0], toward_rad=[0.0],
                             phase_rad=[0.0], depth_m=math.nan))
    lp.spin_until(lambda: len(given) == 1)
    assert given[0] == (hs.Sea.from_table([0.05], [3.0], [0.0], [0.0]), None)
    n = SEA_ROWS + 1
    lp.seas.publish(SeaTable(amplitude_m=[0.001] * n, omega_rads=[2.0] * n, toward_rad=[0.0] * n,
                             phase_rad=[0.0] * n, depth_m=math.nan))
    lp.spin_until(lambda: len(given) == 2)
    assert given[1][1] is not None and str(SEA_ROWS) in given[1][1]
    lp.spin_until(lambda: any("sea refused: " in note for note in lp.notes()))
    bad = SeaTable(amplitude_m=[0.05, 0.01], omega_rads=[3.0], toward_rad=[0.0], phase_rad=[0.0],
                   depth_m=math.nan)  # arrays of different lengths: Sea.from_table refuses it
    lp.seas.publish(bad)
    lp.spin_until(lambda: any("one same length" in note for note in lp.notes()))
    assert len(given) == 2  # the core does not see a table that is not a sea


def test_the_sea_in_use_is_latched_at_the_start_after_a_change_and_after_a_reset(loop):
    # Live desk design 7.4: the page draws the sea of the plant from this topic only.
    lp = loop(realtime_factor=2.0, sea_fade_s=1.0)
    got: list[PlantSea] = []
    lp.node.create_subscription(PlantSea, "/fcs/plant/sea", got.append, LATCHED)
    lp.spin_until(lambda: len(got) == 1)  # with no /fcs/sea: the sea of the run
    core = lp.plant.plant
    assert sea_of(got[0].before) is None and sea_of(got[0].after) == core.sea_fade.new
    assert (got[0].fade_start_s, got[0].fade_length_s) == (-1.0, 1.0)
    lp.command()
    lp.spin_until(lambda: any(t.step >= 20 for t in lp.truths))
    assert len(got) == 1  # no message for a step

    def table(amplitude_m: float, n: int = 1) -> SeaTable:
        return SeaTable(amplitude_m=[amplitude_m] * n, omega_rads=[3.0] * n,
                        toward_rad=[0.5] * n, phase_rad=[0.2] * n, depth_m=math.nan)

    lp.seas.publish(table(0.05))
    lp.spin_until(lambda: len(got) == 2)
    assert sea_of(got[1].after) == sea_of(table(0.05))
    assert got[1].fade_start_s == pytest.approx(seconds(got[1].stamp), abs=1e-9)
    assert got[1].fade_start_s > 0.0
    lp.spin_until(lambda: lp.truths[-1].step >= 80)  # in the fade
    lp.seas.publish(table(0.02))
    lp.spin_until(lambda: len(got) == 3)
    assert sea_of(got[2].before) == core.sea_fade.old  # the sea of that instant, not 0.05 m
    assert sea_of(got[2].before).amplitude_m[0] < 0.05
    lp.seas.publish(table(0.001, SEA_ROWS + 1))
    lp.spin_until(lambda: any("sea refused: " in note for note in lp.notes()))
    assert len(got) == 3  # a refused sea is not in use
    assert lp.call(Trigger, "/fcs/plant/reset", Trigger.Request()).success
    lp.spin_until(lambda: len(got) == 4)
    assert (got[3].epoch, got[3].fade_start_s, sea_of(got[3].before)) == (1, -1.0, None)
    assert sea_of(got[3].after) == sea_of(table(0.02))


def test_the_strip_forces_go_out_each_50_ms_and_only_with_a_reader(loop, monkeypatch):
    lp = loop(realtime_factor=2.0)
    core, forces, outputs, sent = lp.plant.plant, {}, {}, []
    real_step, real_send = core.step, lp.plant._view_loads.publish

    def step() -> Any:
        record = real_step()
        forces[record.step] = record.strip_force_n
        outputs[record.step] = record.outputs
        return record

    monkeypatch.setattr(core, "step", step)
    monkeypatch.setattr(lp.plant._view_loads, "publish", lambda m: (sent.append(m), real_send(m)))
    lp.command()
    lp.spin_until(lambda: any(t.step >= 40 for t in lp.truths))
    assert sent == []  # no reader, no message
    got: list[ViewLoads] = []
    lp.node.create_subscription(ViewLoads, "/fcs/view/loads", got.append, RELIABLE)
    lp.spin_until(lambda: len(got) >= 4)
    times = [seconds(m.stamp) for m in got]
    assert np.diff(times) == pytest.approx(0.05, abs=1e-6)
    want = forces[round(times[0] / core.dt_s)]
    assert np.asarray(got[0].strip_force_n).reshape(-1, 3) == pytest.approx(want, rel=1e-6)
    loads = outputs[round(times[0] / core.dt_s)].frame_loads()
    pose = np.asarray(got[0].part_pose).reshape(-1, 12)
    assert np.array_equal(pose[:, :9].reshape(-1, 3, 3), loads.rotation)
    assert np.array_equal(pose[:, 9:], loads.origin_m)
    assert list(got[0].strip_cl) == []  # the test craft has no section tables
    cl = np.linspace(-0.5, 1.0, len(want))
    monkeypatch.setattr(hs.Outputs, "strip_cl", property(lambda _: cl))
    lp.spin_until(lambda: len(got[-1].strip_cl) > 0)
    assert np.asarray(got[-1].strip_cl) == pytest.approx(cl, rel=1e-6)
    for name in ("part_wrench", "strip_wrench"):
        values = np.asarray(getattr(got[0], name)).reshape(-1, 6)
        assert values == pytest.approx(getattr(loads, name), rel=1e-6)


def test_the_hinge_and_part_loads_go_out_each_50_ms_and_only_with_a_reader(loop, monkeypatch):
    lp = loop(realtime_factor=2.0)
    core, outputs, sent = lp.plant.plant, {}, []
    real_step, real_send = core.step, lp.plant._hinge_loads.publish

    def step() -> Any:
        record = real_step()
        outputs[record.step] = record.outputs
        return record

    monkeypatch.setattr(core, "step", step)
    monkeypatch.setattr(lp.plant._hinge_loads, "publish", lambda m: (sent.append(m), real_send(m)))
    monkeypatch.setattr(lp.plant._part_loads, "publish", sent.append)
    lp.command()
    lp.spin_until(lambda: any(t.step >= 40 for t in lp.truths))
    assert sent == []  # no reader, no message
    got: list[HingeLoads] = []
    lp.node.create_subscription(HingeLoads, "/fcs/view/hinges", got.append, RELIABLE)
    lp.spin_until(lambda: len(got) >= 4)
    times = [seconds(m.stamp) for m in got]
    assert np.diff(times) == pytest.approx(0.05, abs=1e-6)
    assert all(isinstance(m, HingeLoads) for m in sent)  # the other topic has no reader
    craft, out = made()[0].craft, outputs[round(times[0] / core.dt_s)]
    assert set(got[0].names) == {
        n.removesuffix(".angle") for n in core.record.actuators if n.endswith(".angle")}
    for name, load, lattice in zip(got[0].names, got[0].load_nm, got[0].lattice_nm, strict=True):
        thing = craft.thing(name)
        if isinstance(thing, hs.Joint):
            assert load == out.joint_load_of(thing).total_nm != 0.0
            assert math.isnan(lattice)
        else:
            want = out.flap_load_of(thing)
            assert lattice == want.lattice_nm != 0.0
            assert math.isnan(load) if want.section_nm is None else load == want.section_nm


def test_the_flow_goes_out_each_50_ms_and_only_with_a_reader(loop, monkeypatch):
    lp = loop(realtime_factor=2.0)
    core, flows = lp.plant.plant, {}
    real_start = core.start_flow

    def start():
        read, time_s = real_start(), core.record.time_s

        def kept():
            flows[round(time_s / core.dt_s)] = value = read()
            return value
        return kept

    monkeypatch.setattr(core, "start_flow", start)
    lp.command()
    lp.spin_until(lambda: any(t.step >= 30 for t in lp.truths))
    assert flows == {}  # no reader, no copy
    got: list[ViewFlow] = []
    lp.node.create_subscription(ViewFlow, "/fcs/view/flow", got.append, RELIABLE)
    lp.spin_until(lambda: len(got) >= 4)
    times = [seconds(m.stamp) for m in got]
    assert np.diff(times) == pytest.approx(0.05, abs=1e-6)
    message, lay = got[0], made()[0].layout
    flow = flows[round(times[0] / core.dt_s)]
    assert np.asarray(message.ring_gamma) == pytest.approx(flow.gamma, rel=1e-6)
    assert np.asarray(message.ring_corners) == pytest.approx(flow.corners.ravel(), rel=1e-6)
    assert np.asarray(message.wake_gamma) == pytest.approx(flow.wake_gamma.ravel(), rel=1e-6)
    # each ring from the nodes, as the message says
    rows, strips, parts = len(flow.wake_gamma), len(lay.strip_part), len(lay.part_names)
    nodes = np.asarray(message.wake_nodes).reshape(rows + 1, strips + parts, 3)
    at = np.arange(strips) + lay.strip_part  # one node more for each part before
    rings = np.stack((nodes[:-1, at], nodes[:-1, at + 1], nodes[1:, at + 1], nodes[1:, at]), axis=2)
    assert rings == pytest.approx(flow.wake_corners, abs=1e-5)


def test_the_flow_of_a_straight_wake_is_an_empty_message(loop, monkeypatch):
    lp = loop(realtime_factor=2.0)
    monkeypatch.setattr(lp.plant.plant, "start_flow", lambda: None)
    got: list[ViewFlow] = []
    lp.node.create_subscription(ViewFlow, "/fcs/view/flow", got.append, RELIABLE)
    lp.command()
    lp.spin_until(lambda: len(got) >= 3)
    assert np.diff([seconds(m.stamp) for m in got]) == pytest.approx(0.05, abs=1e-6)
    assert not any(len(m.ring_gamma) or len(m.ring_corners) or len(m.wake_nodes) for m in got)


def test_a_flow_with_no_wake_has_no_nodes():
    lay = made()[0].layout
    strips, rings = len(lay.strip_part), len(lay.ring_part)
    flow = FlowFields(np.zeros((rings, 4, 3)), np.ones(rings), np.zeros((0, strips, 4, 3)),
                      np.zeros((0, strips)))
    message = view_flow_msg(flow, lay.strip_part, 1.0, 2)
    sizes = [len(v) for v in (message.ring_gamma, message.wake_gamma, message.wake_nodes)]
    assert sizes == [rings, 0, 0]


def test_the_force_of_each_part_is_in_body_axes(loop):
    lp = loop(realtime_factor=2.0)
    lp.command()
    lp.spin_until(lambda: any(t.step >= 10 for t in lp.truths))
    record = lp.plant.plant.record
    message = part_loads_msg(record, made()[0].craft)
    assert tuple(message.names) == tuple(made()[0].layout.part_names)
    loads = record.outputs.frame_loads()
    want = np.einsum("pij,pj->pi", loads.rotation, loads.part_wrench[:, :3])
    got = np.transpose((message.force_x_n, message.force_y_n, message.force_z_n))
    assert got == pytest.approx(want, abs=1e-9)
    foil = message.names.index("front_foil")
    assert message.force_z_n[foil] < 0.0 < abs(message.force_x_n[foil])  # lift is up


def test_each_sensor_of_the_suite_has_its_topic_and_the_stamp_is_the_sample_time(loop,
                                                                                monkeypatch):
    lp = loop(realtime_factor=2.0)
    for topic in ("/fcs/sensors/radar_port", "/fcs/sensors/imu"):
        (info,) = lp.node.get_publishers_info_by_topic(topic)
        assert info.node_name == "hs_plant"
        assert info.qos_profile.reliability == ReliabilityPolicy.BEST_EFFORT  # period < 10 ms
    records: list[Any] = []
    real = lp.plant.plant.step

    def step() -> Any:
        record = real()
        records.append(record)
        return record

    monkeypatch.setattr(lp.plant.plant, "step", step)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    lp.spin_until(lambda: len(lp.got["/fcs/sensors/imu"]) >= 20
                  and len(lp.got["/fcs/sensors/radar_port"]) >= 20)
    lp.spin_for(0.1)
    for name in ("radar_port", "imu"):
        sampled = {_ns(stamp(s.t_sample_s)) for r in records for s in r.samples
                   if s.sensor == name}
        got = [_ns(m.stamp) for m in lp.got[f"/fcs/sensors/{name}"]]
        assert set(got) <= sampled
        assert got == sorted(got)
    step_times = {_ns(stamp(r.time_s)) for r in records}
    radar = {_ns(m.stamp) for m in lp.got["/fcs/sensors/radar_port"]}
    assert radar - step_times  # the stamp is the sample time, not the time of the step


def _ns(time_stamp: Any) -> int:
    return time_stamp.sec * 10**9 + time_stamp.nanosec


def test_a_clipped_command_value_is_a_health_line_on_diagnostics(loop):
    lp = loop(realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    names, values = trim_command()
    rake = made()[0].craft.thing("rake_port", hs.Joint).command
    clipped = list(values)
    # 3 rad: outside the limits of each joint (a limit is below 1.6 rad, sim/actuators.py).
    clipped[names.index(rake.name)] = 3.0
    lp.command(values=tuple(clipped))
    lp.spin_until(lambda: any(s.name == "hs_plant: command_limited" for s in lp.statuses()))
    (first, *_) = [s for s in lp.statuses() if s.name == "hs_plant: command_limited"]
    assert first.level == DiagnosticStatus.WARN


def test_the_node_makes_its_warm_steps_at_its_start_and_publishes_no_value_of_them(loop,
                                                                                    monkeypatch):
    # Ruling P19 (Denis, 2026-12-16): `Plant.warm()` at the end of the start of the node, so the
    # first real step of the process is in time (in calm water two steps: the second is in a
    # small sea). A warm step is on a copy of the state: the plant still waits at step 0, and no
    # sample of it goes out.
    sim, _ = made()
    real = sim.advance
    calls: list[int] = []

    def advance(state: Any, command: hs.Command, **kwargs: Any) -> Any:
        calls.append(state.steps)
        return real(state, command, **kwargs)

    monkeypatch.setattr(sim, "advance", advance)
    lp = loop(realtime_factor=2.0)
    assert calls == [0, 0]  # in the constructor, before the first command
    lp.spin_until(lambda: len(lp.truths) >= 3)
    assert {(t.epoch, t.step) for t in lp.truths} == {(0, 0)}
    assert lp.plant.plant.record.step == 0 and not lp.plant.plant.ready()
    assert lp.got["/fcs/sensors/imu"] == [] and lp.got["/fcs/sensors/radar_port"] == []
    assert calls == [0, 0]


def test_a_fault_record_goes_out_one_time_and_the_steps_stop(loop, monkeypatch):
    sim, _ = made()
    real = sim.advance
    rake = sim.craft.thing("rake_port", hs.Joint).command
    calls: list[int] = []

    def advance(state: Any, command: hs.Command, **kwargs: Any) -> Any:
        calls.append(len(calls) + 1)
        # Calls 1 and 2 are the warm steps of the start of the node (ruling P19); calls 3 and 4
        # are the real steps 1 and 2. A value that is not finite in call 5 (the gate cannot let it
        # through): no step 3.
        if len(calls) == 5:
            command = command.with_(rake, math.nan)
        return real(state, command, **kwargs)

    monkeypatch.setattr(sim, "advance", advance)
    lp = loop(realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    lp.spin_until(lambda: "faulted" in lp.notes())
    lp.spin_until(lambda: any(s.level == DiagnosticStatus.ERROR for s in lp.statuses()))
    lp.spin_for(0.2)
    assert len(calls) == 5
    # P6: the record of the fault keeps step 2 and goes out one time, with its health lines.
    assert [t.step for t in lp.truths if t.step > 0] == [1, 2, 2]
    assert not lp.truths[-1].command_active


def test_the_pace_of_diagnostics_holds_a_change_inside_the_interval_and_not_a_fault():
    # Ruling P20 (Denis, 2026-12-16): at most 10 messages per second; a held change goes out when
    # the interval allows (the node sends the newest record then); a fault goes out at once; the
    # repeat of 1 s stays.
    assert DIAGNOSTICS_MIN_INTERVAL_NS == 100_000_000
    pace = DiagnosticsPace()
    assert pace.due(0)  # nothing sent yet
    pace.sent(0)
    assert not pace.due(50_000_000)
    assert not pace.change(50_000_000, fault=False)  # held: 50 ms after the last message
    assert not pace.change(80_000_000, fault=False)
    assert not pace.due(99_999_999)
    assert pace.due(100_000_000)  # the held change goes out at the end of the interval
    pace.sent(100_000_000)
    assert not pace.due(150_000_000)  # nothing held
    assert pace.change(150_000_000, fault=True)  # a fault goes out at once
    pace.sent(150_000_000)
    assert pace.change(250_000_000, fault=False)  # a change after the interval goes out at once
    pace.sent(250_000_000)
    assert not pace.due(250_000_000 + DIAGNOSTICS_PERIOD_NS - 1)
    assert pace.due(250_000_000 + DIAGNOSTICS_PERIOD_NS)  # the repeat of 1 s


def test_diagnostics_go_out_at_most_10_times_per_second_and_the_newest_change_is_not_lost(loop):
    # Lockstep: each answer gives 10 steps and the note "waits for the answer of step N", so with
    # a fast answer the notes change some hundred times per second.
    lp = loop(mode="lockstep", realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 2)
    arrivals: list[float] = []
    lp.node.create_subscription(DiagnosticArray, "/diagnostics",
                                lambda _: arrivals.append(time.monotonic()), RELIABLE)
    answered = -1
    start = time.monotonic()
    while answered < 300:
        step = lp.truths[-1].step if lp.truths else 0
        if step % 10 == 0 and step > answered:
            lp.command(answers_step=step)
            answered = step
        lp.executor.spin_once(timeout_sec=0.001)
        assert time.monotonic() - start < TIMEOUT_S
    last_change = time.monotonic()
    lp.spin_until(lambda: lp.truths[-1].step == 310)
    final = "waits for the answer of step 310"
    lp.spin_until(lambda: final in lp.notes(), 0.5)  # the held change, not the repeat of 1 s
    burst = [t for t in arrivals if start <= t <= last_change]
    # The messages of the plant (the arrival can bunch them; a margin of 2 messages).
    assert len(burst) <= 10 * (last_change - start) + 2, (len(burst), last_change - start)


@pytest.mark.parametrize("then", ["step", "reset", "pause"])
def test_a_refused_sea_just_after_a_message_is_on_diagnostics_exactly_one_time(loop, monkeypatch,
                                                                               then):
    # The core keeps its note for one step, and a reset drops it: the pace must not lose it. In a
    # pause the core keeps it, and the repeat of 1 s must not send it again. The clock of the
    # pace stands still here, so the test does not depend on the speed of the computer.
    lp = loop(realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 5)
    _pause(lp, True)
    now_ns = lp.plant._now_ns()
    monkeypatch.setattr(lp.plant, "_now_ns", lambda: now_ns)
    lp.plant._publish_diagnostics(lp.plant.plant.record)
    reasons: list[Any] = []
    real = lp.plant.plant.set_sea
    monkeypatch.setattr(lp.plant.plant, "set_sea",
                        lambda sea: (reasons.append(real(sea)), reasons[-1])[1])
    n = SEA_ROWS + 1
    lp.plant._on_sea(SeaTable(amplitude_m=[0.001] * n, omega_rads=[2.0] * n, toward_rad=[0.0] * n,
                              phase_rad=[0.0] * n, depth_m=math.nan))
    if then == "step":
        assert lp.call(Step, "/fcs/plant/step", Step.Request(steps=1)).success
    elif then == "reset":
        assert lp.call(Trigger, "/fcs/plant/reset", Trigger.Request()).success
    lp.spin_for(0.1)

    def refusals() -> int:  # by the reason: it also finds a note of the core with another start
        return sum(note.count(reasons[0]) for note in lp.notes())

    assert refusals() == 0  # held: the last message is 0 ms old
    now_ns += DIAGNOSTICS_MIN_INTERVAL_NS
    lp.spin_until(lambda: refusals() > 0, 5.0)
    for _ in range(2):
        count = len(lp.notes())
        now_ns += DIAGNOSTICS_PERIOD_NS
        lp.spin_until(lambda count=count: len(lp.notes()) > count, 5.0)
    assert refusals() == 1


def _listen_tf(lp: Loop) -> list[Any]:
    """A subscriber of `/tf` that starts now; the list gets each `map` to `base_link`."""
    got: list[Any] = []

    def keep(message: TFMessage) -> None:
        got.extend(t for t in message.transforms if t.child_frame_id == "base_link")

    lp.node.create_subscription(TFMessage, "/tf", keep, RELIABLE)
    return got


def _pause(lp: Loop, paused: bool) -> None:
    assert lp.call(SetBool, "/fcs/plant/pause", SetBool.Request(data=paused)).success


def test_paused_plant_repeats_its_pose(loop):
    lp = loop(realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 5)
    _pause(lp, True)
    lp.spin_for(0.1)
    last = lp.truths[-1]
    late = _listen_tf(lp)  # a page that connects during the pause
    lp.spin_for(2.5)
    assert lp.truths[-1].step == last.step
    assert late and {_ns(t.header.stamp) for t in late} == {_ns(last.stamp)}


def test_paused_reset_repeats_the_new_pose(loop):
    """The pose is the one of the new record, not of the old one. A reset also sends the pose at
    the step-0 tick, so this test does not see the timer alone (the next test does)."""
    lp = loop(realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 5)
    _pause(lp, True)
    assert lp.call(Trigger, "/fcs/plant/reset", Trigger.Request()).success
    lp.spin_until(lambda: (lp.truths[-1].epoch, lp.truths[-1].step) == (1, 0))
    lp.spin_for(0.1)
    late = _listen_tf(lp)
    lp.spin_for(2.5)
    new = lp.plant.plant.record
    assert late and {_ns(t.header.stamp) for t in late} == {_ns(stamp(new.time_s))}


def test_repeat_stops_when_the_pause_ends(loop):
    lp = loop(mode="lockstep", realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command(answers_step=0)
    lp.spin_until(lambda: "waits for the answer of step 10" in lp.notes())
    _pause(lp, True)
    lp.spin_for(0.1)
    _pause(lp, False)  # the plant waits for the answer of step 10: no step follows
    lp.spin_for(0.1)
    seen = _listen_tf(lp)
    steps = len(lp.truths)
    lp.spin_for(2.5)
    # The pose repeat of the pause stopped. The plant waits in lockstep at a step above 0, so it
    # sends that record again (command order design 6 item 4): one `/tf` for each, no new step.
    assert {t.step for t in lp.truths[steps:]} <= {10}
    assert len(seen) == len(lp.truths) - steps


# the drive (POC hydraulics design 5.4 and 5.5) --------------------------------------------------


@pytest.fixture
def drives(monkeypatch):
    """`DRIVES` of `ros_minipoc` with no drive made yet; the test can set another `_make`."""
    DRIVES.made.clear()
    yield DRIVES
    DRIVES.made.clear()


def _drive_names(lp: Loop) -> bool:
    return lp.node.count_publishers("/fcs/plant/drive") > 0


def test_a_run_with_no_drive_has_no_drive_topic_and_publishes_none(loop):
    lp = loop(realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 3)
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 5)
    lp.spin_for(0.1)
    assert not _drive_names(lp)
    assert lp.got["/fcs/plant/drive"] == []


def test_a_run_with_a_drive_publishes_one_drive_state_for_each_truth(loop, drives):
    lp = loop(drive=True, realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 8)
    _pause(lp, True)  # no new step: the last messages of the two topics can come
    last = lp.plant.plant.record.step
    drives_got = lp.got["/fcs/plant/drive"]
    lp.spin_until(lambda: lp.truths[-1].step == last and len(drives_got) >= len(lp.truths))
    assert _drive_names(lp)
    key = [(t.epoch, t.stamp.sec, t.stamp.nanosec) for t in lp.truths]
    got = [(d.epoch, d.stamp.sec, d.stamp.nanosec) for d in drives_got]
    assert got == key  # the epoch and the stamp of the truth of the step, in the same order
    for truth, drive in zip(lp.truths, drives_got, strict=True):
        assert list(drive.names) == ["p", "n"]
        assert drive.values[0] == 1.0
        assert drive.values[1] == float(truth.step)  # the signals of this step, not of another


def test_a_drive_state_of_a_new_epoch_has_the_new_epoch_and_the_start_signals(loop, drives):
    lp = loop(drive=True, realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 5)
    assert lp.call(Trigger, "/fcs/plant/reset", Trigger.Request()).success
    lp.spin_until(lambda: lp.truths[-1].epoch == 1)
    lp.spin_for(0.2)
    last = lp.got["/fcs/plant/drive"][-1]
    assert (last.epoch, list(last.values)) == (1, [1.0, 0.0])  # step 0: n = 0, a new drive


def test_destroy_node_closes_the_drive_and_a_second_call_does_not_fail(loop, drives):
    lp = loop(drive=True, realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    (flown,) = [d for d in drives.made if d.starts]  # the drive of the plant; a check starts none
    assert flown.closed == 0
    lp.plant.destroy_node()
    assert flown.closed == 1
    lp.plant.destroy_node()  # the fixture does it again
    assert all(d.closed == 1 for d in drives.made)


class _Fails(CountDrive):
    """A drive that raises `error` in its second step (a `DriveFault`) or a plain error."""

    error: Exception = RuntimeError("the drive broke")

    def step(self, references, loads, dt_s):
        if len(self.steps) == 1:
            raise self.error
        return super().step(references, loads, dt_s)


def test_a_drive_fault_gives_an_error_status_that_names_the_drive(loop, drives, monkeypatch):
    class Fault(_Fails):
        error = DriveFault("the pump stopped")

    monkeypatch.setattr(drives, "_make", lambda: Fault(()))
    lp = loop(drive=True, realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    lp.spin_until(lambda: any(s.level == DiagnosticStatus.ERROR for s in lp.statuses()))
    errors = [s for s in lp.statuses() if s.level == DiagnosticStatus.ERROR]
    assert {s.name for s in errors} == {"hs_plant: drive_fault"}
    assert all("the pump stopped" in s.message for s in errors)
    assert lp.notes()[-1] == "faulted"  # the status "notes" of the same message


def test_a_plain_drive_error_stops_as_before_and_destroy_node_still_closes_the_drive(
        loop, drives, monkeypatch):
    monkeypatch.setattr(drives, "_make", lambda: _Fails(()))
    lp = loop(drive=True, realtime_factor=2.0)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    with pytest.raises(RuntimeError, match="the drive broke"):  # out of the timer, as any error
        lp.spin_until(lambda: False, timeout_s=10.0)
    assert lp.plant.plant.record.notes[0] == "faulted"
    plants = drives.made[1:]
    lp.plant.destroy_node()
    assert plants and all(d.closed >= 1 for d in plants)
    assert plants[-1].closed == 1


# ventilation (near-surface and tip ventilation design 5.2) -------------------------------------

STRUT = "front_strut"
"""A strut of the reference boat that keeps air with a sway of `SWAY_MS`."""
SWAY_MS = 1.5
"""As `_slip` of tests/plant/test_core.py: no strut starts by the rule, air that the user starts
stays."""


@pytest.fixture
def boat(tmp_path) -> Iterator[Callable[..., Loop]]:
    """As `loop`, with the run of the ventilation tests (`ros_minipoc.boat_run`)."""
    made_loops: list[Loop] = []

    def make(**parameters: Any) -> Loop:
        given = {"run": str(boat_run_file(tmp_path)), "realtime_factor": 2.0, **parameters}
        plant = PlantNode(parameter_overrides=[Parameter(k, value=v) for k, v in given.items()])
        made_loops.append(Loop(plant))
        return made_loops[-1]

    yield make
    for each in made_loops:
        each.close()


def _listen_air(lp: Loop) -> list[PlantVentilation]:
    """A reader of `/fcs/plant/ventilation` that starts now."""
    got: list[PlantVentilation] = []
    lp.node.create_subscription(PlantVentilation, "/fcs/plant/ventilation", got.append, LATCHED)
    return got


def _fly(lp: Loop, step: int = 5) -> None:
    """Send the command of the trim of the boat and fly to `step`."""
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command(command=boat_command())
    lp.spin_until(lambda: lp.truths[-1].step >= step)


def _slip(lp: Loop, monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Give each step of the plant a sway of `SWAY_MS` from now and, when the plant is not
    paused, fly 3 such steps: the start of air uses the angle of the step before. The list gets
    the record of each step from now."""
    core = lp.plant.plant
    real = core.step
    records: list[Any] = []

    def step() -> Any:
        core._state[hs.flight.sway] = SWAY_MS
        records.append(real())
        return records[-1]

    monkeypatch.setattr(core, "step", step)
    if not lp.plant._paused:
        lp.spin_until(lambda: len(records) >= 3)
    return records


def _start_air(lp: Loop, unit: str, side: str = "") -> Any:
    return lp.call(StartAir, "/fcs/plant/start_air", StartAir.Request(unit=unit, side=side))


def _message_of_now(lp: Loop) -> PlantVentilation:
    """The message of the present record of the plant."""
    core = lp.plant.plant
    return plant_ventilation_msg(core.record, on=core.ventilation_on, units=core.air_units,
                                 sides=core.air_sides, strip_unit=core.strip_unit)


def _first_of_a_late_reader(lp: Loop) -> PlantVentilation:
    got = _listen_air(lp)
    lp.spin_until(lambda: len(got) >= 1)
    return got[0]


def _step_once(lp: Loop) -> None:
    assert lp.call(Step, "/fcs/plant/step", Step.Request(steps=1)).success


def test_the_ventilation_message_has_the_units_and_the_strips(boat, monkeypatch):
    lp = boat(ventilation="on")
    got = _listen_air(lp)
    lp.spin_until(lambda: len(got) >= 1)
    core = lp.plant.plant
    first = got[0]
    n = len(core.air_units)
    assert (first.on, first.epoch, seconds(first.stamp)) == (True, 0, 0.0)
    assert tuple(first.units) == core.air_units and STRUT in first.units
    assert tuple(zip(first.upper_side, first.lower_side, strict=True)) == core.air_sides
    assert [list(v) for v in (first.air, first.reach, first.start_ratio, first.stay_ratio,
                              first.air_age_s)] == [[0.0] * n] * 5
    assert list(first.path) == [""] * n and list(first.by_user) == [False] * n
    assert list(first.strip_unit) == core.strip_unit.tolist()
    forces: list[Any] = []
    real = core.step
    monkeypatch.setattr(core, "step", lambda: (forces.append(real()), forces[-1])[1])
    _fly(lp)
    assert len(first.strip_unit) == len(forces[-1].strip_force_n)  # one for each strip
    _slip(lp, monkeypatch)
    assert _start_air(lp, STRUT).success
    k = list(first.units).index(STRUT)
    lp.spin_until(lambda: got[-1].air_age_s[k] > 0.2)
    last = got[-1]
    record = next(r for r in forces if stamp(r.time_s) == last.stamp)
    assert last.air_age_s[k] == pytest.approx(record.time_s - record.air_since_s[STRUT], abs=1e-6)
    air = record.ventilation[STRUT]
    assert air.air != 0.0 and last.air[k] == pytest.approx(air.air, rel=1e-6)
    assert (last.path[k], last.by_user[k]) == (air.path or "", True)
    assert last.start_ratio[k] == pytest.approx(air.start_ratio, rel=1e-6)
    assert last.stay_ratio[k] == pytest.approx(air.stay_ratio, rel=1e-6)


def test_the_ventilation_goes_out_each_50_ms_with_a_reader_and_only_on_a_change_without(
        boat, monkeypatch):
    lp = boat(ventilation="on")
    sent: list[PlantVentilation] = []
    real = lp.plant._ventilation.publish
    _fly(lp)  # past step 0: the slow repeat of a plant that waits is over
    monkeypatch.setattr(lp.plant._ventilation, "publish",
                        lambda m: (sent.append(m), real(m)))
    lp.spin_until(lambda: lp.truths[-1].step >= 40)
    assert sent == []  # no reader, no periodic message
    k = lp.plant.plant.air_units.index(STRUT)
    records = _slip(lp, monkeypatch)
    assert sent == []
    assert _start_air(lp, STRUT).success
    lp.spin_until(lambda: lp.truths[-1].step >= 80)
    # One message for each change of the units with air, and no other.
    sets = [frozenset(), *(frozenset(r.air_since_s) for r in records)]
    changed = [r for r, a, b in zip(records, sets, sets[1:], strict=False) if a != b]
    assert changed and [m.stamp for m in sent] == [stamp(r.time_s) for r in changed]
    assert sent[0].air[k] != 0.0 and len(sent) < 4 < len(records) // 5  # not each 50 ms
    _listen_air(lp)
    lp.spin_until(lambda: lp.plant._ventilation.get_subscription_count() > 0)
    before = len(sent)
    lp.spin_until(lambda: len(sent) >= before + 4)
    times = [seconds(m.stamp) for m in sent[before:]]
    gaps = np.diff(times)
    assert np.all((gaps > 0.05 - 0.0025) & (gaps < 0.055 + 0.0025)), gaps


def test_a_late_reader_and_a_paused_plant_have_the_ventilation(boat):
    lp = boat(ventilation="on")
    _fly(lp)
    _pause(lp, True)
    lp.spin_for(0.1)
    last = lp.truths[-1]
    got = _listen_air(lp)  # a desk that connects during the pause; no reader before it
    lp.spin_until(lambda: len(got) >= 1, 0.5 * POSE_REPEAT_S)  # the latched message
    assert got[0] == _message_of_now(lp) and got[0].stamp == last.stamp
    assert any(got[0].start_ratio)  # not the zeros of step 0
    count = len(got)
    lp.spin_until(lambda: len(got) >= count + 2, 3.5 * POSE_REPEAT_S)
    assert got[-1].stamp == last.stamp and tuple(got[-1].units) == lp.plant.plant.air_units
    count = len(got)
    lp.spin_for(2.5 * POSE_REPEAT_S)
    assert 1 <= len(got) - count <= 3  # about one for each period


def test_a_plant_that_waits_has_the_ventilation(boat):
    lp = boat(mode="lockstep")
    got = _listen_air(lp)
    lp.spin_until(lambda: len(got) >= 3, 4.0 * POSE_REPEAT_S)  # at step 0
    lp.command(answers_step=0, command=boat_command())
    lp.spin_until(lambda: "waits for the answer of step 10" in lp.notes())
    lp.spin_for(0.1)
    count = len(got)
    lp.spin_until(lambda: len(got) >= count + 2, 4.0 * POSE_REPEAT_S)
    assert lp.truths[-1].step == 10


def test_a_pause_and_a_step_renew_the_latched_ventilation_at_once(boat, monkeypatch):
    # No slow repeat in this test: the pause and the step send the message themselves.
    monkeypatch.setattr(plant_node, "POSE_REPEAT_S", 30.0)
    lp = boat(ventilation="on")
    _fly(lp)
    _pause(lp, True)
    paused = _first_of_a_late_reader(lp)
    assert paused == _message_of_now(lp) and any(paused.start_ratio)

    other = boat(ventilation="on")
    lp.close()  # else a reader of `other` gets the latched message of this node too
    _fly(other)
    _pause(other, True)
    before = other.plant.plant.record.step
    _step_once(other)  # no reader
    assert other.plant.plant.record.step == before + 1
    assert _first_of_a_late_reader(other) == _message_of_now(other)


def test_a_late_reader_of_a_waiting_lockstep_plant_gets_the_present_record(boat):
    lp = boat(mode="lockstep", ventilation="on")
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command(answers_step=0, command=boat_command())
    lp.spin_until(lambda: "waits for the answer of step 10" in lp.notes())  # no reader
    lp.spin_for(2.5 * POSE_REPEAT_S)  # the repeat of a wait starts at its second call
    first = _first_of_a_late_reader(lp)
    assert first == _message_of_now(lp) and any(first.start_ratio)


def test_the_record_of_a_fault_sends_the_zeros(boat, monkeypatch):
    # The record of a fault keeps the time of the step before, and here no unit has air.
    lp = boat(ventilation="on")
    got = _listen_air(lp)
    _fly(lp)
    lp.spin_until(lambda: len(got) >= 1 and any(got[-1].start_ratio))
    sim = lp.plant.plant._sim  # with "on", the node builds its own simulator
    control = sim.craft.controls()[0]
    real = sim.advance
    monkeypatch.setattr(sim, "advance", lambda state, command, **kwargs: real(
        state, command.with_(control, math.nan), **kwargs))
    lp.spin_until(lambda: "faulted" in lp.notes())
    lp.spin_for(0.2)
    assert lp.plant.plant.record.ventilation == {}
    assert got[-1] == _message_of_now(lp) and not any(got[-1].start_ratio)


def test_a_faulted_plant_that_is_not_paused_repeats_its_ventilation(boat, monkeypatch):
    # The desk drops data that is 3 s old, and then it cannot show why a start is refused.
    lp = boat(ventilation="on")
    got = _listen_air(lp)
    _fly(lp)
    sim = lp.plant.plant._sim
    control = sim.craft.controls()[0]
    real = sim.advance
    monkeypatch.setattr(sim, "advance", lambda state, command, **kwargs: real(
        state, command.with_(control, math.nan), **kwargs))
    lp.spin_until(lambda: "faulted" in lp.notes())
    lp.spin_for(0.2)
    count = len(got)
    lp.spin_until(lambda: len(got) >= count + 2, 3.5 * POSE_REPEAT_S)
    assert not lp.plant._paused and got[-1] == _message_of_now(lp)
    refused = _start_air(lp, STRUT)
    assert (refused.success, refused.message) == (False, "the plant is faulted: reset it")


def test_a_waiting_plant_with_a_hull_echo_line_repeats_its_ventilation(boat, monkeypatch):
    # A line of a fault kind is not a fault of the plant.
    lp = boat(mode="lockstep", ventilation="on")
    got = _listen_air(lp)
    lp.spin_until(lambda: len(lp.truths) >= 1)
    core = lp.plant.plant
    real = core.step

    def step() -> Any:
        record = real()
        line = LOCKED_ON_HULL_ECHO_KIND.line("locked on the hull echo")
        core._record = dataclasses.replace(record, health_lines=(*record.health_lines, line))
        return core._record

    monkeypatch.setattr(core, "step", step)
    lp.command(answers_step=0, command=boat_command())
    lp.spin_until(lambda: "waits for the answer of step 10" in lp.notes())
    lp.spin_for(0.1)
    assert any(line.kind.fault for line in core.record.health_lines)
    count = len(got)
    lp.spin_until(lambda: len(got) >= count + 2, 3.5 * POSE_REPEAT_S)
    assert got[-1] == _message_of_now(lp)


def test_a_health_line_of_a_fault_kind_on_a_step_that_was_made_sends_no_ventilation(
        boat, monkeypatch):
    # A radar locked on the hull echo is a fault kind, and the plant goes on to step.
    lp = boat(ventilation="on")
    _fly(lp)  # past step 0: the slow repeat of a plant that waits is over
    core = lp.plant.plant
    real_step, real_send = core.step, lp.plant._ventilation.publish
    records: list[Any] = []
    sent: list[PlantVentilation] = []

    def step() -> Any:
        record = real_step()
        line = LOCKED_ON_HULL_ECHO_KIND.line("locked on the hull echo")
        records.append(dataclasses.replace(record, health_lines=(*record.health_lines, line)))
        return records[-1]

    monkeypatch.setattr(core, "step", step)
    monkeypatch.setattr(lp.plant._ventilation, "publish",
                        lambda m: (sent.append(m), real_send(m)))
    lp.spin_until(lambda: len(records) >= 20)
    assert LOCKED_ON_HULL_ECHO_KIND.fault and "faulted" not in records[-1].notes
    assert sent == []  # no reader


def test_the_service_starts_air_and_gives_the_reason_of_a_refusal(boat, monkeypatch):
    lp = boat(ventilation="on")
    got = _listen_air(lp)
    early = _start_air(lp, STRUT)
    assert not early.success and "no step" in early.message
    _fly(lp)
    _pause(lp, True)
    unknown, side = _start_air(lp, "x"), _start_air(lp, STRUT, "port")
    assert not unknown.success and "there is no unit 'x'" in unknown.message
    assert not side.success
    assert side.message == """side='port', give "upper", "lower" or "" (the low-pressure side)"""
    _slip(lp, monkeypatch)
    _step_once(lp)  # the start of air uses the angle of the step before
    started = _start_air(lp, STRUT, "lower")
    assert started.success and STRUT in started.message
    _step_once(lp)
    k = lp.plant.plant.air_units.index(STRUT)
    lp.spin_until(lambda: got[-1].by_user[k])
    assert got[-1].air[k] < 0.0  # the lower side
    assert lp.call(Trigger, "/fcs/plant/reset", Trigger.Request()).success
    lp.spin_until(lambda: got[-1].epoch == 1)
    assert not any(got[-1].air) and not any(got[-1].by_user)


def test_a_refused_start_of_air_just_after_a_message_is_on_diagnostics_exactly_one_time(
        boat, monkeypatch):
    # The note of the core is in the record of one step only, as for a refused sea.
    lp = boat(ventilation="on")
    _fly(lp)
    _pause(lp, True)
    now_ns = lp.plant._now_ns()
    monkeypatch.setattr(lp.plant, "_now_ns", lambda: now_ns)
    lp.plant._publish_diagnostics(lp.plant.plant.record)
    assert _start_air(lp, STRUT).success
    monkeypatch.setattr(lp.plant.plant._sim, "air_refusal", lambda state, start: "a reason")
    _step_once(lp)
    _step_once(lp)  # the record of this step does not have the note
    assert lp.plant.plant.record.notes == ()

    def refusals() -> int:
        return sum(note.count("start of air refused: a reason") for note in lp.notes())

    lp.spin_for(0.1)
    assert refusals() == 0  # held: the last message is 0 ms old
    now_ns += DIAGNOSTICS_MIN_INTERVAL_NS
    lp.spin_until(lambda: refusals() > 0, 5.0)
    for _ in range(2):
        count = len(lp.notes())
        now_ns += DIAGNOSTICS_PERIOD_NS
        lp.spin_until(lambda count=count: len(lp.notes()) > count, 5.0)
    assert refusals() == 1


def test_air_of_the_user_that_ends_in_its_own_step_is_on_diagnostics_exactly_one_time(
        boat, monkeypatch):
    # The end line is in the record of one step only, so the pace of /diagnostics can lose it.
    lp = boat(ventilation="on")
    _fly(lp)
    _pause(lp, True)
    now_ns = lp.plant._now_ns()
    monkeypatch.setattr(lp.plant, "_now_ns", lambda: now_ns)
    lp.plant._publish_diagnostics(lp.plant.plant.record)
    assert _start_air(lp, STRUT).success  # with no sway the strut cannot keep the air
    _step_once(lp)
    ended = [line.text for line in lp.plant.plant.record.health_lines
             if line.kind is VENTILATION_ENDED_KIND]
    assert len(ended) == 1 and ended[0].startswith(f"{STRUT}: the ventilation ends: ")
    _step_once(lp)  # the record of this step does not have the line

    def ends() -> int:
        return sum(note.count(f"air did not stay: {ended[0]}") for note in lp.notes())

    lp.spin_for(0.1)
    assert ends() == 0  # held: the last message is 0 ms old
    now_ns += DIAGNOSTICS_MIN_INTERVAL_NS
    lp.spin_until(lambda: ends() > 0, 5.0)
    for _ in range(2):
        count = len(lp.notes())
        now_ns += DIAGNOSTICS_PERIOD_NS
        lp.spin_until(lambda count=count: len(lp.notes()) > count, 5.0)
    assert ends() == 1


@pytest.mark.parametrize("then", ["air stays", "reset"])
def test_no_note_says_that_the_air_did_not_stay(boat, monkeypatch, then):
    lp = boat(ventilation="on")
    _fly(lp)
    _pause(lp, True)
    if then == "air stays":
        _slip(lp, monkeypatch)
        _step_once(lp)  # the start of air uses the angle of the step before
    assert _start_air(lp, STRUT).success
    if then == "reset":  # it takes the start away
        assert lp.call(Trigger, "/fcs/plant/reset", Trigger.Request()).success
        lp.command(epoch=1, command=boat_command())
        lp.spin_until(lambda: lp.plant.plant.ready())
    _step_once(lp)
    assert (STRUT in lp.plant.plant.record.air_since_s) == (then == "air stays")
    lp.spin_for(2.0 * DIAGNOSTICS_MIN_INTERVAL_NS / 1e9)
    assert not any("air did not stay" in note for note in lp.notes())


def test_a_refusal_with_ventilation_off_names_the_launch_argument(boat):
    lp = boat()
    refused = _start_air(lp, STRUT)
    assert not refused.success
    assert refused.message == "ventilation is off: start the plant with ventilation:=on"


def test_the_parameter_cavitation_turns_the_warning_on_and_off(boat, monkeypatch):
    calls: list[tuple[bool | None, str]] = []

    def spy(run: Any, on: bool | None, loss: str) -> Any:
        calls.append((on, loss))
        return run

    monkeypatch.setattr("hs_plant.plant_node.with_cavitation", spy)
    for value in (None, "", "on", True, "off", False):
        boat(**({} if value is None else {"cavitation": value})).close()
    assert calls == [(True, ""), (True, ""), (False, ""), (False, "")]
    calls.clear()
    for given in ({"cavitation_loss": "64A309"}, {"cavitation_loss": False},
                  {"cavitation": "on", "cavitation_loss": "16-309"}):
        boat(**given).close()
    assert calls == [(None, "64A309"), (None, "off"), (True, "16-309")]
    with pytest.raises(StartFailure, match="cavitation_loss='4412'; give off, 64A309 or 16-309"):
        boat(cavitation_loss="4412")
    with pytest.raises(StartFailure, match="cavitation='maybe'; give on or off"):
        boat(cavitation="maybe")


def test_the_parameter_ventilation_wins_over_the_run_file(boat, tmp_path):
    def message(**parameters: Any) -> PlantVentilation:
        lp = boat(**parameters)
        got = _listen_air(lp)
        lp.spin_until(lambda: len(got) >= 1)
        lp.close()  # else a later reader gets the latched message of this node too
        return got[0]

    for parameters in ({}, {"ventilation": ""}, {"ventilation": "off"}, {"ventilation": False}):
        off = message(**parameters)
        assert not off.on and list(off.units) == [] and list(off.strip_unit) == []
        assert list(off.air) == [] and list(off.upper_side) == []
    # `-p ventilation:=on` of a command line is a YAML bool.
    for value in ("on", True):
        on = message(ventilation=value)
        assert on.on and STRUT in on.units
    for value in ("yes", 1):
        with pytest.raises(StartFailure, match=f"ventilation={value!r}"):
            PlantNode(parameter_overrides=[
                Parameter("run", value=str(boat_run_file(tmp_path))),
                Parameter("ventilation", value=value)])
    # The run of the other tests has no table, so it cannot have the rule.
    with pytest.raises(HsError, match="needs section tables"):
        PlantNode(parameter_overrides=[Parameter("run", value=str(run_file(tmp_path))),
                                       Parameter("ventilation", value="on")])


# the failures ----------------------------------------------------------------------------------


def _listen_failures(lp: Loop) -> list[PlantFailures]:
    got: list[PlantFailures] = []
    lp.node.create_subscription(PlantFailures, "/fcs/plant/failures", got.append, LATCHED)
    lp.spin_until(lambda: len(got) >= 1)
    return got


def _fail(lp: Loop, name: str, mode: str) -> Any:
    return lp.call(Fail, "/fcs/plant/fail", Fail.Request(name=name, mode=mode))


def _active(message: PlantFailures) -> list[tuple[str, str]]:
    return list(zip(message.active_names, message.active_modes, strict=True))


def test_the_failure_service_the_topic_and_the_reset(loop):
    lp = loop(realtime_factor=2.0)
    got = _listen_failures(lp)
    modes = lp.plant.plant.failure_modes
    assert (list(got[0].names), list(got[0].modes)) == (
        list(modes), [" ".join(words) for words in modes.values()])
    assert _active(got[0]) == [] and got[0].epoch == 0
    _fly_trim(lp)
    accepted = _fail(lp, "imu", "silent")
    assert accepted.success and accepted.message == "imu silent from the next step to the reset"
    lp.spin_until(lambda: _active(got[-1]) == [("imu", "silent")])
    step = lp.truths[-1].step
    lp.spin_until(lambda: lp.truths[-1].step >= step + 2)  # what was on its way has come
    samples = len(lp.got["/fcs/sensors/imu"])
    step = lp.truths[-1].step
    lp.spin_until(lambda: lp.truths[-1].step >= step + 10)
    assert len(lp.got["/fcs/sensors/imu"]) == samples
    lp.spin_until(lambda: any(s.name == "hs_plant: failure" and s.level == DiagnosticStatus.WARN
                              for s in lp.statuses()))
    refused = _fail(lp, "imu", "silent")
    assert not refused.success and refused.message == "imu has a failure already (silent)"
    assert lp.call(Trigger, "/fcs/plant/reset", Trigger.Request()).success
    lp.spin_until(lambda: got[-1].epoch == 1)
    assert _active(got[-1]) == []


def test_a_failure_of_the_run_is_on_the_topic_from_its_step(loop, monkeypatch):
    real = plant_node.load_run
    at_s = 0.1
    monkeypatch.setattr(plant_node, "load_run", lambda path: dataclasses.replace(
        real(path), failures=((at_s, Failure("yaw_port", "high")),
                              (0.0, Failure("imu", "frozen")))))
    lp = loop(realtime_factor=2.0)
    got = _listen_failures(lp)
    _fly_trim(lp)
    lp.spin_until(lambda: _active(got[-1]) == [("yaw_port", "high")])
    dt_s = lp.plant.plant.dt_s
    assert at_s <= seconds(got[-1].stamp) <= at_s + 1.5 * dt_s
    # The sensor has no value to repeat at step 0: a note, one time.
    lp.spin_until(lambda: any("failure refused: imu frozen: " in note for note in lp.notes()))
    lp.spin_for(1.2)
    assert sum("failure refused: " in note for note in lp.notes()) == 1


def _fly_trim(lp: Loop) -> None:
    lp.spin_until(lambda: len(lp.truths) >= 1)
    lp.command()
    lp.spin_until(lambda: lp.truths[-1].step >= 5)
