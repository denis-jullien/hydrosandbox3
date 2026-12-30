"""The closed loop (ROS node design 5.2 and 7): the plant node and a controller that writes
`/fcs/actuators/command` itself.

The controller is the small test controller of `direct_controller.py`. The most tests: one
process, the plant node, the controller and a test node on one `SingleThreadedExecutor`, with the
zenoh router of the session (conftest). The run is the typed MiniPOC of `ros_minipoc.py` through a
run file in `tmp_path`. The other tests start the controller or the launch file `loop.launch.py`
in processes of their own. Each test spins until a condition, with a time limit.
"""

import gc
import importlib.util
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import hs_plant.plant_node
import hs_scene.scene_node
import pytest
import rclpy
from diagnostic_msgs.msg import DiagnosticArray
from direct_controller import NAME as CONTROLLER_NAME
from direct_controller import DirectController, held
from hs_interfaces.msg import ActuatorCommand, ActuatorState, PlantTruth, RadarSample, Vn300Sample
from hs_plant.convert import seconds, stamp
from hs_plant.entry import run_node
from hs_plant.plant_node import COMMAND_QOS, PlantNode
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import QoSProfile, ReliabilityPolicy
from rclpy.serialization import serialize_message
from ros_minipoc import TEST_PERIOD_S, made, run, run_file, trim_command
from std_srvs.srv import Trigger

import hydrosandbox as hs
from hydrosandbox.plant import CommandMessage, Plant

pytestmark = pytest.mark.usefixtures("ros_context")

TIMEOUT_S = 60.0
"""The longest wait for a condition in one process (no source: a test setting)."""
LAUNCH_TIMEOUT_S = 300.0
"""The longest wait for the start of a new process: the plant makes its own simulator and trim
(no source: a test setting)."""
RESTART_TIMEOUT_S = 30.0
"""The longest wait for 30 steps of a new plant node: its simulator is made again from the run
file (some seconds; no source: a test setting)."""
STOP_S = 20.0
"""The longest wait for a process after SIGINT (no source)."""
PERIOD_STEPS = 10
"""The plant steps of one controller period of the test run (`TEST_PERIOD_S` 50 ms / 5 ms;
`test_the_controller_period_of_the_tests` checks it)."""
CONTROLLER_FILE = Path(__file__).resolve().parent / "direct_controller.py"
LAUNCH_FILE = (Path(__file__).resolve().parents[1] / "src" / "hs_plant" / "launch"
               / "loop.launch.py")

RELIABLE = QoSProfile(depth=1000, reliability=ReliabilityPolicy.RELIABLE)
SENSOR = QoSProfile(depth=10000, reliability=ReliabilityPolicy.BEST_EFFORT)
"""Deep enough for all samples of a test: with depth 1000 the queue of the test node was full in
lockstep (7 of the 20 VN-300 samples of each controller period were lost)."""
SENSORS = (("/fcs/sensors/radar_port", RadarSample), ("/fcs/sensors/imu", Vn300Sample))
SENSORS_HZ = (("/fcs/sensors/radar_port", 380.0), ("/fcs/sensors/imu", 400.0))
"""The rates of the sensors of the test run (ros_minipoc.py: frame period 1/380 s; the default
rate of `hs.Vn300Model`, 400 Hz)."""


def wanted(step: int) -> tuple[float, ...]:
    """The command that answers the controller instant `step`: the command of the trim with the
    two flaps moved by 0, 2, 4, 6 and 8 mrad in turn (test values, no source). So two instants
    one after the other have different commands, and a command on the wrong step shows."""
    names, values = trim_command()
    moved = 0.002 * (step // PERIOD_STEPS % 5)
    return tuple(value + moved if name.startswith("flap_") else value
                 for name, value in zip(names, values, strict=True))


def _wanted(truth: PlantTruth) -> Sequence[float]:
    return wanted(truth.step)


class Loop:
    """The plant node, the controller node (or None, until `add_controller`), a test node with
    its subscriptions, and the executor."""

    def __init__(self, make_plant: Callable[[], PlantNode],
                 make_controller: Callable[[], DirectController], controller: bool) -> None:
        self.plant = make_plant()
        self._make_plant = make_plant
        self._make_controller = make_controller
        self.controller: DirectController | None = None
        self.node = Node("hs_loop_test")
        self.executor = SingleThreadedExecutor()
        for node in (self.plant, self.node):
            self.executor.add_node(node)
        if controller:
            self.add_controller()
        self.got: dict[str, list[Any]] = {}
        self._listen(PlantTruth, "/fcs/plant/truth", RELIABLE)
        self._listen(ActuatorState, "/fcs/actuators/state", RELIABLE)
        self._listen(ActuatorCommand, "/fcs/actuators/command", RELIABLE)
        self._listen(DiagnosticArray, "/diagnostics", RELIABLE)
        for topic, kind in SENSORS:
            self._listen(kind, topic, SENSOR)

    def restart_plant(self) -> None:
        """Stop the plant node and start a new one (a new plant process: epoch 0, time 0)."""
        self.executor.remove_node(self.plant)
        self.plant.destroy_node()
        self.plant = self._make_plant()
        self.executor.add_node(self.plant)

    def add_controller(self) -> None:
        self.controller = self._make_controller()
        self.executor.add_node(self.controller)

    def stop_controller(self) -> None:
        assert self.controller is not None
        self.executor.remove_node(self.controller)
        self.controller.destroy_node()
        self.controller = None

    def _listen(self, kind: type, topic: str, qos: QoSProfile) -> None:
        self.got[topic] = []
        self.node.create_subscription(kind, topic, self.got[topic].append, qos)

    @property
    def truths(self) -> list[PlantTruth]:
        return self.got["/fcs/plant/truth"]

    @property
    def commands(self) -> list[ActuatorCommand]:
        return self.got["/fcs/actuators/command"]

    def at(self, epoch: int, step: int) -> bool:
        """True when a true state of `epoch` with `step` or more has arrived."""
        return any(t.epoch == epoch and t.step >= step for t in self.truths)

    def notes(self) -> list[str]:
        """The messages of the status "notes" of the plant, in order."""
        return [status.message for array in self.got["/diagnostics"] for status in array.status
                if status.name == "hs_plant: notes"]

    def spin_until(self, condition: Callable[[], bool], timeout_s: float = TIMEOUT_S) -> None:
        end = time.monotonic() + timeout_s
        while not condition():
            assert time.monotonic() < end, "the condition did not come in time"
            self.executor.spin_once(timeout_sec=0.01)

    def call_reset(self) -> Trigger.Response:
        client = self.node.create_client(Trigger, "/fcs/plant/reset")
        assert client.wait_for_service(timeout_sec=TIMEOUT_S)
        future = client.call_async(Trigger.Request())
        self.spin_until(future.done)
        result = future.result()
        assert result is not None
        return result

    def close(self) -> None:
        self.executor.shutdown()
        for node in (self.plant, self.controller, self.node):
            if node is not None and node.handle is not None:
                node.destroy_node()


@pytest.fixture(scope="module", autouse=True)
def simulator() -> None:
    """Make the simulator and its trim before the first test (some seconds on the GPU)."""
    made()


@pytest.fixture
def loop(tmp_path) -> Iterator[Callable[..., Loop]]:
    made_loops: list[Loop] = []

    def make(controller: bool = True, values: Callable[[PlantTruth], Sequence[float]] = _wanted,
             **plant_parameters: Any) -> Loop:
        given = {"run": str(run_file(tmp_path)), **plant_parameters}
        made_loops.append(Loop(
            lambda: PlantNode(parameter_overrides=[Parameter(k, value=v)
                                                   for k, v in given.items()]),
            lambda: DirectController(values, parameter_overrides=[
                Parameter("period_steps", value=PERIOD_STEPS)]), controller))
        return made_loops[-1]

    yield make
    for each in made_loops:
        each.close()


def _truth_key(truth: PlantTruth) -> tuple[Any, ...]:
    """The true state of a message, with no stamp, epoch or step."""
    return (tuple(truth.position_ned_m), tuple(truth.quaternion_wxyz),
            tuple(truth.velocity_body_ms), tuple(truth.rate_body_rads))


def _steps(truths: list[PlantTruth], epoch: int, last: int) -> list[PlantTruth]:
    """The true states of `epoch` of steps 1 to `last`, one for each step (the repeats of step 0
    are left out: their count depends on the wall time)."""
    got = [t for t in truths if t.epoch == epoch and 1 <= t.step <= last]
    assert [t.step for t in got] == list(range(1, last + 1))
    return got


def _by_epoch(messages: list[Any]) -> list[list[Any]]:
    """The messages of one sensor topic in groups of one epoch: the stamp goes back at a reset."""
    groups: list[list[Any]] = []
    last = None
    for message in messages:
        now = seconds(message.stamp)
        if last is None or now < last:
            groups.append([])
        groups[-1].append(message)
        last = now
    return groups


def test_the_controller_period_of_the_tests():
    assert round(run().controller_period_s / made()[0].solve.dt_s) == PERIOD_STEPS
    assert run().controller_period_s == TEST_PERIOD_S
    assert wanted(0) == trim_command()[1] != wanted(PERIOD_STEPS)


def test_lockstep_loop_flies_2_s_and_two_runs_give_the_same_truth_and_samples(loop):
    lp = loop(mode="lockstep")
    steps = 400  # 2.0 s of sim time at dt 5 ms
    cut_s = steps * 0.005 - 0.005  # the samples to compare: up to one step before the end

    def samples_to_the_end(runs: int) -> bool:
        """The samples of a sensor come in order and after the true state of their step: when
        one later than `cut_s` is there, each one up to `cut_s` is there."""
        return all(len(g := _by_epoch(lp.got[topic])) == runs
                   and seconds(g[-1][-1].stamp) > cut_s for topic, _ in SENSORS)

    lp.spin_until(lambda: lp.at(0, steps) and samples_to_the_end(1))
    assert lp.call_reset().success
    lp.spin_until(lambda: lp.at(1, steps) and samples_to_the_end(2))
    first, second = _steps(lp.truths, 0, steps), _steps(lp.truths, 1, steps)
    assert [serialize_message(_no_epoch(t)) for t in first] == [
        serialize_message(_no_epoch(t)) for t in second]
    # In lockstep the record of a controller instant waits for its answer: not active.
    assert [t.step for t in first if not t.command_active] == list(range(10, steps + 1, 10))
    for topic, rate_hz in SENSORS_HZ:
        a, b = ([serialize_message(m) for m in group if seconds(m.stamp) <= cut_s]
                for group in _by_epoch(lp.got[topic]))
        assert len(a) >= int(cut_s * rate_hz) - 1, topic  # one sample per period: none lost
        assert a == b, topic


def _no_epoch(truth: PlantTruth) -> PlantTruth:
    copy = PlantTruth()
    for name in truth.get_fields_and_field_types():
        setattr(copy, name, getattr(truth, name))
    copy.epoch = 0
    return copy


def test_a_flight_through_the_nodes_equals_the_core_alone(loop):
    lp = loop(mode="lockstep")
    steps = 200  # 1.0 s of sim time
    lp.spin_until(lambda: lp.at(0, steps))
    through_nodes = [_truth_key(t) for t in _steps(lp.truths, 0, steps)]

    # The same loop with no ROS: the core and the commands of the controller.
    plant = Plant(run(), lockstep=True)
    names = trim_command()[0]
    record = plant.record
    alone = []
    while record.step < steps:
        if record.step % PERIOD_STEPS == 0:
            assert not plant.ready()
            assert plant.offer(CommandMessage(record.time_s, 0, record.step, names,
                                              wanted(record.step))) is None
        assert plant.ready()
        record = plant.step()
        truth = record.truth
        alone.append((truth.position_ned_m, truth.quaternion_wxyz, truth.velocity_body_ms,
                      truth.rate_body_rads))
    assert through_nodes == alone  # float64 on the wire: bit for bit
    # The command subscription of the plant node has the stated QoS.
    (subscription,) = [info for info in lp.node.get_subscriptions_info_by_topic(
        "/fcs/actuators/command") if info.node_name == "hs_plant"]
    qos = subscription.qos_profile
    assert (qos.reliability, qos.depth) == (COMMAND_QOS.reliability, COMMAND_QOS.depth)


def test_in_lockstep_the_steps_after_an_instant_fly_the_command_that_answers_it(loop):
    # Controller design 6.1 item 3: the true state has the command of the step that made it
    # (`command_values`). The steps 10 n + 1 to 10 n + 10 fly the answer of step 10 n, and the
    # true state of step 0 has the command of the trim.
    lp = loop(mode="lockstep")
    steps = 100  # 10 instants: each value of `wanted` two times
    lp.spin_until(lambda: lp.at(0, steps))
    names, trim = trim_command()
    zero = next(t for t in lp.truths if t.step == 0)
    assert (tuple(zero.command_names), tuple(zero.command_values)) == (names, trim)
    for truth in _steps(lp.truths, 0, steps):
        instant = (truth.step - 1) // PERIOD_STEPS * PERIOD_STEPS
        assert tuple(truth.command_names) == names
        assert tuple(truth.command_values) == wanted(instant), truth.step


def test_each_true_state_has_an_actuator_state_with_its_epoch_and_stamp(loop):
    # The FS2 node pairs the two messages of a step by epoch and stamp (`PlantLink`), and gives no
    # command with no pair. The first copy of each step counts, in two epochs.
    lp = loop(mode="lockstep")
    lp.spin_until(lambda: lp.at(0, 30))
    assert lp.call_reset().success
    last = seconds(stamp(30 * 0.005))

    def pairs(messages: list[Any]) -> list[tuple[int, float]]:
        keys = [(m.epoch, seconds(m.stamp)) for m in messages]
        return list(dict.fromkeys(k for k in keys if k[1] <= last))

    states = lp.got["/fcs/actuators/state"]
    lp.spin_until(lambda: lp.at(1, 30) and (1, last) in pairs(states))
    assert pairs(states) == pairs(lp.truths)
    assert pairs(states) == [(epoch, seconds(stamp(step * 0.005)))
                             for epoch in (0, 1) for step in range(31)]
    things = {str(t.speed if isinstance(t, hs.Propeller) else t.angle)
              for t in made()[0].craft.things()}
    assert all(set(m.names) == things and len(m.values) == len(m.names) for m in states)


def test_a_reset_in_the_closed_loop_starts_a_new_epoch_and_the_loop_goes_on(loop):
    lp = loop(mode="lockstep")
    lp.spin_until(lambda: lp.at(0, 30))
    before = len(lp.truths)
    assert lp.call_reset().success
    lp.spin_until(lambda: lp.at(1, 30))
    # The new epoch starts at step 0 and time 0 with the command of the trim, and each step of
    # it comes one time.
    new = [t for t in lp.truths[before:] if t.epoch == 1]
    assert (new[0].step, seconds(new[0].stamp)) == (0, 0.0)
    assert tuple(new[0].command_values) == trim_command()[1]
    _steps(lp.truths, 1, 30)
    answers = [c.answers_step for c in lp.commands if c.epoch == 1]
    assert _no_repeats(answers)[:3] == [0, 10, 20]
    assert all(t.command_active for t in lp.truths if t.epoch == 1 and t.step % PERIOD_STEPS)


def _no_repeats(values: list[int]) -> list[int]:
    """`values` with each value that is equal to the value before it left out."""
    return [v for i, v in enumerate(values) if i == 0 or v != values[i - 1]]


def test_a_new_plant_process_flies_with_the_same_controller(loop):
    # A new plant process starts again at epoch 0 and time 0, so the key (epoch, stamp) of its
    # records goes back. The controller answers its step 0 and the lockstep loop goes on.
    lp = loop(mode="lockstep")
    lp.spin_until(lambda: lp.at(0, 30))
    lp.restart_plant()
    restarted = len(lp.truths)

    def new_plant() -> list[PlantTruth]:
        """The true states of the new plant: from its first step 0 (a true state of the old
        plant that was on the way can arrive after the restart; the old plant was past step
        0)."""
        got = lp.truths[restarted:]
        first = next((i for i, t in enumerate(got) if t.step == 0), len(got))
        return got[first:]

    lp.spin_until(lambda: any(t.step >= 30 for t in new_plant()), RESTART_TIMEOUT_S)
    steps = [t.step for t in new_plant() if t.step > 0]
    assert steps == list(range(1, steps[-1] + 1))
    assert {t.epoch for t in new_plant()} == {0}


def test_a_lockstep_controller_that_starts_late_answers_the_record_that_the_plant_waits_on(loop):
    lp = loop(mode="lockstep", controller=False)
    lp.spin_until(lambda: len(lp.truths) >= 5)
    assert {t.step for t in lp.truths} == {0}  # the plant waits for the answer of step 0
    assert lp.commands == []
    lp.add_controller()
    lp.spin_until(lambda: lp.at(0, 30))
    assert lp.commands[0].answers_step == 0
    # A new controller in place of the first one, while the plant waits at a later step.
    lp.stop_controller()
    waits = "waits for the answer of step "
    lp.spin_until(lambda: lp.notes()[-1:] == [f"{waits}{lp.truths[-1].step}"])
    at = lp.truths[-1].step
    assert at >= 30 and at % PERIOD_STEPS == 0
    lp.add_controller()
    lp.spin_until(lambda: lp.at(0, at + 30))
    flown = _no_repeats([t.step for t in lp.truths if t.step > 0])
    assert flown == list(range(1, flown[-1] + 1))  # no step two times, none left out
    assert {t.epoch for t in lp.truths} == {0}  # no reset


def _stop(process: subprocess.Popen[bytes]) -> None:
    """SIGINT to `process`, then SIGKILL to its group after `STOP_S`."""
    process.send_signal(signal.SIGINT)
    try:
        process.wait(timeout=STOP_S)
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(process.pid, signal.SIGKILL)  # a process of the group that is still there
    except ProcessLookupError:
        pass
    process.wait()


@contextmanager
def _controller_process(log: Path) -> Iterator[subprocess.Popen[bytes]]:
    """The test controller in its own process group, with the zenoh router of the session."""
    with log.open("w") as out:
        process = subprocess.Popen(
            [sys.executable, str(CONTROLLER_FILE), "--ros-args", "-p",
             f"period_steps:={PERIOD_STEPS}"],
            env=os.environ, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        yield process
    finally:
        _stop(process)


def test_a_realtime_plant_waits_for_a_late_controller_and_holds_its_last_command(loop, tmp_path):
    # The plant in real time waits at step 0 until the first command: a controller in its own
    # process that starts late flies it from step 0 with no reset. When the controller stops, the
    # plant goes on with the last command and gives the note "command stale".
    lp = loop(controller=False, realtime_factor=2.0)
    lp.spin_until(lambda: "waits for the first command" in lp.notes())
    log = tmp_path / "controller.log"
    with _controller_process(log) as process:

        def controller_up() -> bool:
            assert process.poll() is None, log.read_text()
            return CONTROLLER_NAME in lp.node.get_node_names()

        lp.spin_until(controller_up, LAUNCH_TIMEOUT_S)
        lp.spin_until(lambda: lp.at(0, 50))
    stopped_at = lp.truths[-1].step
    lp.spin_until(lambda: "command stale" in lp.notes())
    lp.spin_until(lambda: lp.at(0, stopped_at + 100))
    flown = [t for t in lp.truths if t.step > 0]
    assert [t.step for t in flown] == list(range(1, flown[-1].step + 1))
    assert {t.epoch for t in lp.truths} == {0}  # no reset
    assert not flown[-1].command_active
    assert {tuple(t.command_values) for t in flown} == {trim_command()[1]}


def _pgrep(pattern: str) -> set[int]:
    done = subprocess.run(["pgrep", "-f", pattern], check=False, capture_output=True, text=True)
    return {int(pid) for pid in done.stdout.split()}


def _started(text: str) -> list[str]:
    """The names of the processes that the launch log says it started (`[name-N]`)."""
    return re.findall(r"\[(\w+)-\d+\]: process started with pid", text)


class Flight:
    """The launch file in a new process group and a test node with the test controller. `fly`
    spins until the plant made `step` steps."""

    def __init__(self, log: Path, *arguments: str) -> None:
        self.log = log
        self.node = Node("hs_launch_test")
        self.truths: list[PlantTruth] = []
        self.node.create_subscription(PlantTruth, "/fcs/plant/truth", self.truths.append,
                                      RELIABLE)
        self.controller = DirectController(held, parameter_overrides=[
            Parameter("period_steps", value=PERIOD_STEPS)])
        self.executor = SingleThreadedExecutor()
        for node in (self.node, self.controller):
            self.executor.add_node(node)
        with log.open("w") as out:
            self.launch = subprocess.Popen(
                ["ros2", "launch", "hs_plant", "loop.launch.py", *arguments], env=os.environ,
                stdout=out, stderr=subprocess.STDOUT, start_new_session=True)

    def fly(self, step: int) -> None:
        end = time.monotonic() + LAUNCH_TIMEOUT_S
        while not any(t.step >= step for t in self.truths):
            assert self.launch.poll() is None, self.log.read_text()
            assert time.monotonic() < end, self.log.read_text()
            self.executor.spin_once(timeout_sec=0.05)

    def close(self) -> None:
        _stop(self.launch)
        self.executor.shutdown()
        for node in (self.node, self.controller):
            node.destroy_node()


@contextmanager
def _flight(log: Path, *arguments: str) -> Iterator[Flight]:
    flight = Flight(log, *arguments)
    try:
        yield flight
    finally:
        flight.close()


def test_the_launch_file_starts_the_plant_only_and_the_loop_flies(tmp_path):
    plants_before, routers_before = _pgrep("lib/hs_plant/"), _pgrep("rmw_zenohd")
    log = tmp_path / "launch.log"
    with _flight(log, f"run:={run_file(tmp_path)}", "mode:=lockstep") as flight:
        flight.fly(30)  # three answered controller instants
        assert _started(log.read_text()) == ["plant"]
        assert len(_pgrep("lib/hs_plant/") - plants_before) == 1
    steps = [t.step for t in flight.truths if t.step > 0]
    assert steps == list(range(1, steps[-1] + 1))
    text = log.read_text()
    assert text.count("process has finished cleanly") == 1, text
    assert _pgrep("lib/hs_plant/") <= plants_before
    assert _pgrep("rmw_zenohd") == routers_before  # the launch file starts no router


def test_the_launch_file_makes_the_plant_node_only():
    from launch.actions import DeclareLaunchArgument
    from launch_ros.actions import Node as LaunchNode

    spec = importlib.util.spec_from_file_location("loop_launch", LAUNCH_FILE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    entities = module.generate_launch_description().entities
    assert [e.node_executable for e in entities if isinstance(e, LaunchNode)] == ["plant"]
    assert [e.name for e in entities if isinstance(e, DeclareLaunchArgument)] == [
        "run", "mode", "realtime_factor", "ventilation", "cavitation",
        "cavitation_loss"]


GROUP_END_S = 5.0
"""The longest wait for each process of the loop after one signal (desk follow-ups design, item 7:
"one SIGTERM ends every process of the loop group in 5 s")."""


def _group(pgid: int) -> list[str]:
    """The processes of the process group `pgid` (`ps` lines), the zombies too."""
    done = subprocess.run(["ps", "-o", "pid=,stat=,args=", "-g", str(pgid)], check=False,
                          capture_output=True, text=True)
    return done.stdout.splitlines()


def _ends_after(process: subprocess.Popen[bytes], signum: int, log: Path) -> None:
    """One `signum` to the group of `process`: no process of it stays after `GROUP_END_S`."""
    os.killpg(process.pid, signum)
    gone_by = time.monotonic() + GROUP_END_S
    try:
        process.wait(timeout=GROUP_END_S)  # reap the leader: its zombie is not a process left
    except subprocess.TimeoutExpired:
        pass
    while _group(process.pid) and time.monotonic() < gone_by:
        time.sleep(0.1)
    left = _group(process.pid)
    assert not left, "\n".join(left) + "\n" + log.read_text()


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT], ids=["SIGTERM", "SIGINT"])
def test_one_signal_ends_the_loop(tmp_path, signum):
    with _flight(tmp_path / "launch.log", f"run:={run_file(tmp_path)}",
                 "mode:=lockstep") as flight:
        flight.fly(30)
        _ends_after(flight.launch, signum, flight.log)


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT], ids=["SIGTERM", "SIGINT"])
def test_one_signal_ends_a_node_with_no_timer(tmp_path, signum):
    # `hs_plant.entry.sigterm_as_interrupt`: a node with no timer and no message stayed until a
    # second SIGTERM. The test controller has no timer, and no plant runs here.
    log = tmp_path / "controller.log"
    node = Node("hs_signal_test")
    try:
        with _controller_process(log) as process:
            end = time.monotonic() + LAUNCH_TIMEOUT_S
            while node.count_publishers("/fcs/actuators/command") < 1:
                assert process.poll() is None and time.monotonic() < end, log.read_text()
                time.sleep(0.05)
            time.sleep(0.5)  # the node is in its spin (no source: a test setting)
            _ends_after(process, signum, log)
            assert process.returncode == 0, log.read_text()
    finally:
        node.destroy_node()


class _Stop(Exception):
    """Raised by the replacement of `rclpy.init` in the tests of the entry points."""


@pytest.fixture
def sigterm_kept() -> Iterator[None]:
    """The SIGTERM handler of the test process, set again at the end."""
    before = signal.getsignal(signal.SIGTERM)
    yield
    signal.signal(signal.SIGTERM, before)


@pytest.mark.parametrize("main", [hs_plant.plant_node.main, hs_scene.scene_node.main],
                         ids=["plant", "scene"])
def test_each_node_main_makes_sigterm_an_interrupt_before_rclpy_init(main, monkeypatch,
                                                                     sigterm_kept):
    # Desk follow-ups item 7: the rclpy SIGTERM handler calls the handler that was set before
    # `rclpy.init` (hs_plant.entry.sigterm_as_interrupt).
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    at_init: list[Any] = []

    def init(args: Any = None) -> None:
        at_init.append(signal.getsignal(signal.SIGTERM))
        raise _Stop

    monkeypatch.setattr(rclpy, "init", init)
    with pytest.raises(_Stop):
        main([])
    assert at_init == [signal.default_int_handler]


def test_run_node_gives_0_with_no_traceback_for_an_interrupt_while_the_node_is_made(
        monkeypatch, sigterm_kept):
    shutdowns: list[bool] = []
    monkeypatch.setattr(rclpy, "init", lambda args=None: None)
    monkeypatch.setattr(rclpy, "try_shutdown", lambda: shutdowns.append(True))

    def interrupted() -> Node:
        raise KeyboardInterrupt

    def refused() -> Node:
        raise ValueError("no run")

    assert run_node(interrupted, "hs_test", "the test node", (ValueError,)) == 0
    assert run_node(refused, "hs_test", "the test node", (ValueError,)) == 1
    assert shutdowns == [True, True]


def test_run_node_spins_with_the_objects_of_the_start_out_of_the_garbage_collector(
        monkeypatch, sigterm_kept):
    # A full pass over the objects of a plant takes 64 to 146 ms (docs/validation/step_time.md).
    at_spin: list[tuple[bool, int]] = []

    class Made:
        def destroy_node(self) -> None:
            pass

    made: Any = Made()
    monkeypatch.setattr(rclpy, "init", lambda args=None: None)
    monkeypatch.setattr(rclpy, "try_shutdown", lambda: None)
    monkeypatch.setattr(rclpy, "spin", lambda node: at_spin.append(
        (any(item is node for item in gc.get_objects()), gc.get_freeze_count())))
    assert run_node(lambda: made, "hs_test", "the test node", (ValueError,)) == 0
    [(collected, frozen)] = at_spin
    assert not collected and frozen > 0
    assert gc.get_freeze_count() == 0  # after the spin the collector has them again
