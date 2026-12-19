"""The closed loop (ROS node design 5.3 to 5.5 and 7): the plant node, the M7 stand-in node
(`hs_plant.standin_node`) and the trim controller (`hs_plant.trim_controller`).

The most tests: one process, the three nodes and a test node on one `SingleThreadedExecutor`,
with the zenoh router of the session (conftest). The run is the typed MiniPOC of `ros_minipoc.py`
(controls in the reverse order of the craft, scale 2) through a run file in `tmp_path`. The test
of a late realtime controller starts the trim controller in a second process. The last tests
start the launch file `loop.launch.py`: each node in its own process. Each test spins until a
condition, with a time limit.
"""

import os
import re
import signal
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import hs_plant.plant_node
import hs_plant.standin_node
import hs_plant.trim_controller
import hs_scene.scene_node
import numpy as np
import pytest
import rclpy
from diagnostic_msgs.msg import DiagnosticArray
from hs_interfaces.msg import ActuatorCommand, PlantTruth, RadarSample, Vn300Sample
from hs_plant.convert import seconds
from hs_plant.entry import run_node
from hs_plant.plant_node import COMMAND_QOS, PlantNode
from hs_plant.standin_node import StandInNode
from hs_plant.trim_controller import TrimController
from product_interfaces.msg import MpcSetpoint, MpcState
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import QoSProfile, ReliabilityPolicy
from rclpy.serialization import serialize_message
from ros_minipoc import TEST_PERIOD_S, made, run, run_file, trim_command
from std_srvs.srv import SetBool, Trigger

from hydrosandbox.plant import RECOVER_COUNT, Plant, StandIn

pytestmark = pytest.mark.usefixtures("ros_context")

TIMEOUT_S = 60.0
"""The longest wait for a condition in one process (no source: a test setting)."""
LAUNCH_TIMEOUT_S = 300.0
"""The longest wait for the first steps of the launch file: each of its three processes makes its
own simulator and trim (no source: a test setting)."""
RESTART_TIMEOUT_S = 30.0
"""The longest wait for 30 steps of a new plant node: its simulator is made again from the run
file (some seconds; no source: a test setting)."""
STOP_S = 20.0
"""The longest wait for the processes of the launch file after SIGINT (no source)."""
PERIOD_NS = round(TEST_PERIOD_S * 1e9)
"""The controller period of the test run in ns: a controller gives the state of `t_ns` the
sequence `round(t_ns / PERIOD_NS)` (ROS controller design 6.1 item 2)."""

RELIABLE = QoSProfile(depth=1000, reliability=ReliabilityPolicy.RELIABLE)
SENSOR = QoSProfile(depth=10000, reliability=ReliabilityPolicy.BEST_EFFORT)
"""Deep enough for all samples of a test: with depth 1000 the queue of the test node was full in
lockstep (7 of the 20 VN-300 samples of each controller period were lost)."""
SENSORS = (("/fcs/sensors/radar_port", RadarSample), ("/fcs/sensors/imu", Vn300Sample))
SENSORS_HZ = (("/fcs/sensors/radar_port", 380.0), ("/fcs/sensors/imu", 400.0))
"""The rates of the sensors of the test run (ros_minipoc.py: frame period 1/380 s; the default
rate of `hs.Vn300Model`, 400 Hz)."""


class Loop:
    """The plant node, the stand-in node, the controller node (or None, until `add_controller`),
    a test node with its subscriptions, and the executor."""

    def __init__(self, make_plant: Callable[[], PlantNode], standin: StandInNode,
                 make_controller: Callable[[], TrimController], controller: bool,
                 listen_states: bool) -> None:
        plant = make_plant()
        self.plant, self.standin = plant, standin
        self._make_plant = make_plant
        self._make_controller = make_controller
        self.controller: TrimController | None = None
        self.node = Node("hs_loop_test")
        self.executor = SingleThreadedExecutor()
        for node in (plant, standin, self.node):
            self.executor.add_node(node)
        if controller:
            self.add_controller()
        self.got: dict[str, list[Any]] = {}
        self._listen(PlantTruth, "/fcs/plant/truth", RELIABLE)
        self._listen(ActuatorCommand, "/fcs/actuators/command", RELIABLE)
        self.got["/fcs/mpc/state"] = []
        if listen_states:
            self._listen(MpcState, "/fcs/mpc/state", RELIABLE)
        self._listen(MpcSetpoint, "/fcs/mpc/setpoint", RELIABLE)
        self._listen(DiagnosticArray, "/diagnostics", RELIABLE)
        for topic, kind in SENSORS:
            self._listen(kind, topic, SENSOR)

    def restart_plant(self) -> PlantNode:
        """Stop the plant node and start a new one (a new plant process: epoch 0, time 0)."""
        self.executor.remove_node(self.plant)
        self.plant.destroy_node()
        self.plant = self._make_plant()
        self.executor.add_node(self.plant)
        return self.plant

    def add_controller(self) -> TrimController:
        self.controller = self._make_controller()
        self.executor.add_node(self.controller)
        return self.controller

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

    def standin_modes(self) -> list[str]:
        """The messages of the status "mode" of the stand-in, in order."""
        return self.standin_status("hs_m7_standin: mode")

    def standin_status(self, name: str) -> list[str]:
        """The messages of the status `name` of the stand-in, in order."""
        return [status.message for array in self.got["/diagnostics"] for status in array.status
                if status.name == name]

    def spin_until(self, condition: Callable[[], bool], timeout_s: float = TIMEOUT_S) -> None:
        end = time.monotonic() + timeout_s
        while not condition():
            assert time.monotonic() < end, "the condition did not come in time"
            self.executor.spin_once(timeout_sec=0.01)

    def call_reset(self) -> Trigger.Response:
        return self.call(Trigger, "/fcs/plant/reset", Trigger.Request())

    def call(self, kind: Any, name: str, request: Any) -> Any:
        client = self.node.create_client(kind, name)
        assert client.wait_for_service(timeout_sec=TIMEOUT_S)
        future = client.call_async(request)
        self.spin_until(future.done)
        result = future.result()
        assert result is not None
        return result

    def close(self) -> None:
        self.executor.shutdown()
        for node in (self.plant, self.standin, self.controller, self.node):
            if node is not None and node.handle is not None:
                node.destroy_node()


@pytest.fixture(scope="module", autouse=True)
def simulator() -> None:
    """Make the simulator and its trim before the first test (some seconds on the GPU)."""
    made()


@pytest.fixture
def loop(tmp_path) -> Iterator[Callable[..., Loop]]:
    made_loops: list[Loop] = []

    def make(controller_period_s: float = TEST_PERIOD_S, controller: bool = True,
             listen_states: bool = True, applied: bool = False, **plant_parameters: Any) -> Loop:
        path = str(run_file(tmp_path, controller_period_s, applied))

        def overrides(**given: Any) -> list[Parameter]:
            return [Parameter(k, value=v) for k, v in {"run": path, **given}.items()]

        made_loops.append(Loop(
            lambda: PlantNode(parameter_overrides=overrides(**plant_parameters)),
            StandInNode(parameter_overrides=overrides()),
            lambda: TrimController(parameter_overrides=overrides()), controller, listen_states))
        return made_loops[-1]

    yield make
    for each in made_loops:
        each.close()


def _trim_values() -> tuple[float, ...]:
    """The values of the command of the trim, in the order of the craft (float64)."""
    return trim_command()[1]


def _answered_values() -> tuple[float, ...]:
    """The values of the command that a setpoint of the trim controller gives, in the order of the
    craft: `scale * float32(value / scale)` (the float32 of `MpcSetpoint.u`)."""
    names, values = trim_command()
    scales = {entry.control: entry.scale for entry in run().controls}
    return tuple(scales[name] * float(np.float32(value / scales[name]))
                 for name, value in zip(names, values, strict=True))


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


def test_the_stand_in_leaves_the_fallback_after_5_setpoints_and_returns_to_it_when_the_controller_stops(loop):  # noqa: E501 (the name of the brief)
    # A controller period of 25 ms: the stale limit is `stale_periods` 2 = 50 ms (stated here
    # again: the default test period 50 ms has 100 ms). One late answer in real time does not
    # break the row of 5. Measured in one process at one period of 50 ms (the old limit): the
    # stand-in left the fallback one time and stayed out for 3 s of wall time (factor 1 and 2).
    lp = loop(controller_period_s=0.025)
    period = 5  # steps of 5 ms
    lp.spin_until(lambda: any(c.answers_step >= 12 * period for c in lp.commands))
    trim, answered = _trim_values(), _answered_values()
    assert trim != answered  # the float32 of u changes at least one value
    for command in lp.commands:
        names = tuple(command.names)
        assert names == trim_command()[0]
        if 0 <= command.answers_step < 4 * period:  # the answers of states 0 to 3
            assert tuple(command.values) == trim
        elif command.answers_step >= 4 * period:  # from the 5th setpoint
            assert tuple(command.values) == answered
    assert lp.standin_modes()[-1].startswith("setpoints used")

    lp.executor.remove_node(lp.controller)
    lp.controller.destroy_node()
    last_state_s = lp.got["/fcs/mpc/setpoint"][-1].t_ns / 1e9
    stopped = len(lp.commands)
    lp.spin_until(lambda: any(tuple(c.values) == trim for c in lp.commands[stopped:]))
    (fallback, *_) = [c for c in lp.commands[stopped:] if tuple(c.values) == trim]
    gap_s = seconds(fallback.stamp) - last_state_s
    assert 0.05 < gap_s <= 0.1  # stale after 50 ms of sim time from the last fresh setpoint
    # In real time the plant goes on, with the fallback command of the stand-in.
    lp.spin_until(lambda: lp.truths[-1].step * 0.005 > seconds(fallback.stamp) + 0.1)
    assert all(t.command_active for t in lp.truths[-10:])
    lp.spin_until(lambda: lp.standin_modes()[-1].startswith("fallback"))


def test_a_flight_through_the_three_nodes_equals_the_core_alone(loop):
    lp = loop(mode="lockstep")
    steps = 200  # 1.0 s of sim time
    lp.spin_until(lambda: lp.at(0, steps))
    through_nodes = [_truth_key(t) for t in _steps(lp.truths, 0, steps)]

    # The same loop with no ROS: the calls of the stand-in node in the same order, and the trim
    # controller in float32. The values of u are found here from the run, not from the node.
    the_run = run()
    plant, standin = Plant(the_run, lockstep=True), StandIn(the_run)
    names, values = trim_command()
    trim = dict(zip(names, values, strict=True))
    u = [float(np.float32(trim[entry.control] / entry.scale)) for entry in the_run.controls]
    u += [0.0] * (8 - len(u))
    record = plant.record
    alone = []
    while record.step < steps:
        state = standin.state_due(record)
        plant.offer(standin.command(record))
        if state is not None:
            standin.setpoint(state_seq=state.seq, u=u, n_u=len(the_run.controls), status=0,
                             now_s=record.time_s)
            plant.offer(standin.command(record))
        assert plant.ready()
        record = plant.step()
        truth = record.truth
        alone.append((truth.position_ned_m, truth.quaternion_wxyz, truth.velocity_body_ms,
                      truth.rate_body_rads))
    assert through_nodes == alone  # float64 on the wire: bit for bit
    # So the commands of the stand-in reach the plant (from step 41 they have the float32 values
    # of u): its publisher has the QoS of the command subscription of the plant node.
    (publisher,) = lp.node.get_publishers_info_by_topic("/fcs/actuators/command")
    (subscription,) = [info for info in lp.node.get_subscriptions_info_by_topic(
        "/fcs/actuators/command") if info.node_name == "hs_plant"]
    assert publisher.node_name == "hs_m7_standin"
    for info in (publisher, subscription):
        qos = info.qos_profile
        assert (qos.reliability, qos.depth) == (COMMAND_QOS.reliability, COMMAND_QOS.depth)


def test_in_lockstep_the_applied_entries_of_state_n_plus_1_are_the_answer_to_state_n(loop):
    # Controller design 6.1 item 3 and 10. The run has the applied command of each control as
    # its states 21 to 28 (scale 1). A test controller answers state n with the test values
    # u = (0.01 n, -0.01 n, 30 + n) of the design (no source): here on `flap_port_cmd`,
    # `flap_stbd_cmd` and on the two propellers (the MiniPOC has 8 controls, not the 3 of the
    # SiFly); the other controls keep the trim. In lockstep the plant flies the whole interval
    # after instant n with the command that answers state n, so the state of instant n + 1 has
    # it. But the stand-in uses the setpoints only from the 5th fresh one (`RECOVER_COUNT`): the
    # states of instants 0 to 4 have the command of the trim (the fallback command).
    lp = loop(controller=False, mode="lockstep", applied=True)
    the_run = run(applied=True)
    names, values = trim_command()
    trim = dict(zip(names, values, strict=True))
    applied = [i for i, entry in enumerate(the_run.states) if entry.source.endswith(".applied")]
    assert [the_run.states[i].source for i in applied] == [f"{name}.applied" for name in names]

    def wanted(n: int) -> dict[str, float]:
        return {**trim, "flap_port_cmd": 0.01 * n, "flap_stbd_cmd": -0.01 * n,
                "prop_port_cmd": 30.0 + n, "prop_stbd_cmd": 30.0 + n}

    def u_of(n: int) -> list[float]:
        u = [float(np.float32(wanted(n)[entry.control] / entry.scale))
             for entry in the_run.controls]
        return u + [0.0] * (8 - len(u))

    setpoints = lp.node.create_publisher(MpcSetpoint, "/fcs/mpc/setpoint", RELIABLE)
    last = 8  # instants 0 to 8 (no source: a test length)
    states: dict[int, list[np.float32]] = {}  # the first state of each instant
    end = time.monotonic() + TIMEOUT_S
    while len(states) <= last:
        for state in lp.got["/fcs/mpc/state"]:
            seq = round(state.t_ns / PERIOD_NS)  # the sequence from `t_ns`
            if seq not in states:
                assert state.n_x == len(the_run.states) == 29
                states[seq] = [state.x[i] for i in applied]
                setpoints.publish(MpcSetpoint(status=0, state_seq=seq, n_u=len(the_run.controls),
                                              t_ns=state.t_ns, u=u_of(seq)))
        lp.executor.spin_once(timeout_sec=0.001)
        assert time.monotonic() < end, f"states of {sorted(states)} only"
    float32 = {n: [np.float32(wanted(n)[name]) for name in names] for n in range(last + 1)}
    trim32 = [np.float32(trim[name]) for name in names]
    assert sorted(states) == list(range(last + 1))
    for n in range(RECOVER_COUNT):
        assert states[n] == trim32, n  # instant 0 and the fallback
    for n in range(RECOVER_COUNT, last + 1):
        assert states[n] == float32[n - 1], n  # the answer to state n - 1
    assert float32[RECOVER_COUNT - 1] != trim32
    period_steps = round(the_run.controller_period_s / the_run.simulator.solve.dt_s)
    assert all(t.epoch == 0 for t in lp.truths) and lp.at(0, period_steps * last)


def test_a_reset_in_the_closed_loop_starts_a_new_epoch_and_the_loop_goes_on(loop):
    lp = loop(mode="lockstep")
    lp.spin_until(lambda: lp.at(0, 30))
    states_before = len(lp.got["/fcs/mpc/state"])
    setpoints_before = len(lp.got["/fcs/mpc/setpoint"])
    assert lp.call_reset().success

    def new_epoch() -> tuple[list[int], list[int]]:
        """The `t_ns` of the states and the `state_seq` of the setpoints after the reset, with
        each repeat of one state (and of its answer) one after another left out."""
        t_ns = _no_repeats([s.t_ns for s in lp.got["/fcs/mpc/state"][states_before:]])
        seqs = _no_repeats([s.state_seq for s in lp.got["/fcs/mpc/setpoint"][setpoints_before:]])
        return t_ns, seqs

    def new_epoch_answered(count: int) -> bool:
        t_ns, seqs = new_epoch()
        return (0 in t_ns and len(t_ns) - t_ns.index(0) >= count
                and 0 in seqs and len(seqs) - seqs.index(0) >= count)

    lp.spin_until(lambda: lp.at(1, 30) and new_epoch_answered(4))
    new_commands = [c for c in lp.commands if c.epoch == 1]
    assert new_commands[0].sequence == 0
    assert [c.sequence for c in new_commands] == list(range(len(new_commands)))
    # The stand-in starts its states again (t_ns 0 is step 0 of the new epoch, sequence 0), and
    # the controller gives the sequence from `t_ns`: its first setpoint of the new epoch answers
    # state 0.
    # (A state or a setpoint of the old epoch can arrive after the reset.)
    t_ns, seqs = new_epoch()
    assert t_ns[t_ns.index(0):t_ns.index(0) + 4] == [0, 50_000_000, 100_000_000, 150_000_000]
    assert seqs[seqs.index(0):seqs.index(0) + 4] == [0, 1, 2, 3]
    assert all(t.command_active for t in lp.truths if t.epoch == 1 and t.step % 10)


def _no_repeats(values: list[int]) -> list[int]:
    """`values` with each value that is equal to the value before it left out."""
    return [v for i, v in enumerate(values) if i == 0 or v != values[i - 1]]


def test_a_new_plant_process_clears_the_stand_in_and_the_loop_goes_on(loop, capfd):
    # Ruling P15 (final review I4): a new plant process starts again at epoch 0 and time 0, so the
    # key (epoch, stamp) of its records goes back. The stand-in clears itself (a new state of the
    # rule, the command sequence from 0) and the lockstep loop goes on. Before, the stand-in kept
    # the answer of the old run and the new plant waited at step 0 with no end.
    lp = loop(mode="lockstep")
    lp.spin_until(lambda: lp.at(0, 30))
    lp.restart_plant()
    restarted, commands = len(lp.truths), len(lp.commands)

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
    # The commands of the new state of the stand-in: the sequence from 0, and the first answer
    # is step 0 of the new plant.
    after = lp.commands[commands:]
    start = next((i for i, c in enumerate(after) if c.sequence == 0), None)
    assert start is not None, "no command of sequence 0 after the restart of the plant"
    new = after[start:]
    assert [c.sequence for c in new] == list(range(len(new)))
    assert min(c.answers_step for c in new if c.answers_step >= 0) == 0
    assert "a new plant process; the stand-in starts again" in capfd.readouterr().err


def test_a_controller_that_starts_after_the_plant_and_the_stand_in_still_gets_the_first_state(
        loop):
    # The test node subscribes to /fcs/mpc/state from the start (as an echo or a bag recorder),
    # so the first state of the stand-in goes to it only. The controller node comes later.
    lp = loop(mode="lockstep", controller=False)
    lp.spin_until(lambda: len(lp.got["/fcs/mpc/state"]) >= 1 and len(lp.truths) >= 5)
    assert {t.step for t in lp.truths} == {0}  # lockstep: the plant waits for the answer of 0
    lp.add_controller()
    lp.spin_until(lambda: lp.at(0, 30))
    # The stand-in sends the same state again while the plant repeats step 0 with no answer.
    states = lp.got["/fcs/mpc/state"]
    assert len({(s.t_ns, bytes(s.x)) for s in states if s.t_ns == 0}) == 1
    assert sum(s.t_ns == 0 for s in states) >= 2
    seqs = [s.state_seq for s in lp.got["/fcs/mpc/setpoint"]]
    assert seqs[0] == 0 and sorted(set(seqs)) == list(range(max(seqs) + 1))


def test_the_trim_controller_gives_the_sequence_from_t_ns_and_the_period(tmp_path):
    # Design 6.1 item 2: `state_seq = round(t_ns / period_ns)`, the period of its run file (50 ms).
    # A gap (a lost state), the same state again and a `t_ns` that goes back (a reset or a new
    # plant process) need no count.
    controller = TrimController(
        parameter_overrides=[Parameter("run", value=str(run_file(tmp_path)))])
    node = Node("hs_trim_test")
    setpoints: list[MpcSetpoint] = []
    node.create_subscription(MpcSetpoint, "/fcs/mpc/setpoint", setpoints.append, RELIABLE)
    states = node.create_publisher(MpcState, "/fcs/mpc/state", RELIABLE)
    executor = SingleThreadedExecutor()
    for each in (controller, node):
        executor.add_node(each)
    t_ns = [0, 150_000_000, 150_000_000, 400_000_000, 50_000_000]
    try:
        end = time.monotonic() + TIMEOUT_S
        while (node.count_subscribers("/fcs/mpc/state") < 1  # the controller is in the graph
               or node.count_publishers("/fcs/mpc/setpoint") < 1):
            assert time.monotonic() < end
            executor.spin_once(timeout_sec=0.01)
        for value in t_ns:
            states.publish(MpcState(n_x=0, t_ns=value))
            got = len(setpoints)
            while len(setpoints) == got:
                assert time.monotonic() < end, "no setpoint for the state"
                executor.spin_once(timeout_sec=0.01)
    finally:
        executor.shutdown()
        for each in (controller, node):
            each.destroy_node()
    assert [s.state_seq for s in setpoints] == [0, 3, 3, 8, 1]
    assert [s.t_ns for s in setpoints] == t_ns


@contextmanager
def _controller_process(path: Path, log: Path) -> Iterator[subprocess.Popen[bytes]]:
    """The trim controller in its own process (`ros2 run hs_plant trim_controller`), with the
    zenoh router of the session. At the end: SIGINT, then SIGKILL to its group after `STOP_S`."""
    with log.open("w") as out:
        process = subprocess.Popen(
            ["ros2", "run", "hs_plant", "trim_controller", "--ros-args", "-p", f"run:={path}"],
            env=os.environ, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        yield process
    finally:
        process.send_signal(signal.SIGINT)
        try:
            process.wait(timeout=STOP_S)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def test_a_realtime_controller_that_starts_after_step_0_leaves_the_fallback_with_no_reset(
        loop, tmp_path):
    # Design 5.6 and 6.1 item 2 (plan Review Focus 4). The plant flies in real time with no
    # controller, then pauses after step 30 (states 0 to 3 were sent and not answered). The
    # trim controller starts in its own process; when it is in the graph the pause ends. With the
    # sequence from `t_ns` its answers name the right states: no reset, the stand-in leaves the
    # fallback after 5 answers. (The pause takes the start time of the process out of the sim
    # time; it does not change the rule.)
    period_steps = round(TEST_PERIOD_S / made()[0].solve.dt_s)  # 10 steps of 5 ms
    lp = loop(controller=False, realtime_factor=2.0)
    lp.spin_until(lambda: lp.at(0, 30) and lp.standin_modes() != [])
    assert lp.call(SetBool, "/fcs/plant/pause", SetBool.Request(data=True)).success
    paused_at = max(t.step for t in lp.truths)
    assert paused_at // period_steps >= 3  # the states 0 to 3 went out with no controller
    with _controller_process(run_file(tmp_path), tmp_path / "controller.log") as process:

        def controller_up() -> bool:
            """The controller publishes setpoints and subscribes to the states."""
            assert process.poll() is None, (tmp_path / "controller.log").read_text()
            graph = (lp.node.get_publishers_info_by_topic("/fcs/mpc/setpoint"),
                     lp.node.get_subscriptions_info_by_topic("/fcs/mpc/state"))
            return all(any(info.node_name == "hs_trim_controller" for info in infos)
                       for infos in graph)

        lp.spin_until(controller_up, LAUNCH_TIMEOUT_S)
        modes_before = list(lp.standin_modes())
        assert lp.call(SetBool, "/fcs/plant/pause", SetBool.Request(data=False)).success
        lp.spin_until(lambda: lp.standin_modes()[-1].startswith("setpoints used"))

        def answers_seen() -> bool:
            """Each state that a command answers has its setpoint at the test node too (the
            command of the stand-in can arrive before the setpoint of the other process)."""
            seqs = {s.state_seq for s in lp.got["/fcs/mpc/setpoint"]}
            return all(c.answers_step // period_steps in seqs for c in list(lp.commands)
                       if c.answers_step >= 0)

        lp.spin_until(answers_seen)
        commands = [c for c in lp.commands if c.answers_step >= 0]
        setpoints = list(lp.got["/fcs/mpc/setpoint"])
    assert all(mode.startswith("fallback") for mode in modes_before)
    assert setpoints[0].state_seq >= paused_at // period_steps  # a later state, not state 0
    assert all(s.state_seq == round(s.t_ns / PERIOD_NS) for s in setpoints)
    assert {t.epoch for t in lp.truths} == {0}  # no reset
    assert {c.epoch for c in lp.commands} == {0}
    # The answers that the stand-in took: `answers_step` is the step of the named state.
    answered = {c.answers_step for c in commands}
    assert answered and answered <= {period_steps * s.state_seq for s in setpoints}


def test_with_no_controller_a_realtime_plant_flies_on_the_trim_fallback(loop):
    lp = loop(controller=False, listen_states=False, realtime_factor=2.0)
    lp.spin_until(lambda: lp.at(0, 40))
    flown = [t for t in lp.truths if t.step > 0]
    assert [t.step for t in flown] == list(range(1, flown[-1].step + 1))
    assert all(t.command_active for t in flown)
    assert all(tuple(c.values) == _trim_values() for c in lp.commands)
    notes = [status.message for array in lp.got["/diagnostics"] for status in array.status
             if status.name == "hs_plant: notes"]
    assert not any("command stale" in note for note in notes)
    lp.spin_until(lambda: lp.standin_modes() != [])
    assert all(mode.startswith("fallback") for mode in lp.standin_modes())


def test_the_diagnostics_of_the_stand_in_go_out_at_most_10_times_per_second(loop):
    # Ruling P20 (Denis, 2026-12-16): the limit is for /diagnostics, so also for the stand-in. A
    # test controller answers each state with `status` 1 and 0 in turn: after the first 5 fresh
    # setpoints the mode of the stand-in changes at each setpoint (a setpoint with `status` not 0
    # gives the fallback), and in lockstep with a period of one step that is some hundred changes
    # per second.
    lp = loop(controller_period_s=0.005, controller=False, mode="lockstep")
    the_run = run(0.005)
    names, values = trim_command()
    trim = dict(zip(names, values, strict=True))
    u = [float(np.float32(trim[entry.control] / entry.scale)) for entry in the_run.controls]
    u += [0.0] * (8 - len(u))
    setpoints = lp.node.create_publisher(MpcSetpoint, "/fcs/mpc/setpoint", RELIABLE)
    arrivals: list[float] = []

    def standin_message(array: DiagnosticArray) -> None:
        if any(status.name.startswith("hs_m7_standin") for status in array.status):
            arrivals.append(time.monotonic())

    lp.node.create_subscription(DiagnosticArray, "/diagnostics", standin_message, RELIABLE)
    lp.spin_until(lambda: len(lp.got["/fcs/mpc/state"]) >= 1)
    answered: set[int] = set()
    start = time.monotonic()
    while len(answered) < 300:
        for state in lp.got["/fcs/mpc/state"]:
            seq = round(state.t_ns / 5_000_000)  # the sequence from `t_ns`, period 5 ms
            if seq not in answered:
                answered.add(seq)
                setpoints.publish(MpcSetpoint(status=seq % 2, state_seq=seq,
                                              n_u=len(the_run.controls), t_ns=state.t_ns, u=u))
        lp.executor.spin_once(timeout_sec=0.001)
        assert time.monotonic() - start < TIMEOUT_S
    last_change = time.monotonic()
    burst = [t for t in arrivals if start <= t <= last_change]
    assert len(burst) <= 10 * (last_change - start) + 2, (len(burst), last_change - start)
    # The newest mode goes out when the limit allows: the last setpoint (an odd `status`, 1, or
    # an even one, 0) gives the fallback or "setpoints used".
    final = "fallback" if (len(answered) - 1) % 2 else "setpoints used"
    lp.spin_until(lambda: lp.standin_modes()[-1].startswith(final), 0.5)


def _pgrep(pattern: str) -> set[int]:
    done = subprocess.run(["pgrep", "-f", pattern], check=False, capture_output=True, text=True)
    return {int(pid) for pid in done.stdout.split()}


@pytest.fixture
def launched(tmp_path) -> Iterator[tuple[Callable[..., subprocess.Popen[bytes]], Path]]:
    """A function that starts `ros2 launch hs_plant loop.launch.py <arguments>` in a new process
    group (one launch for each test: the log file is written again), and its log file. At the
    end, also when the test fails: SIGINT to `ros2 launch` (it sends SIGINT to each of its
    processes), SIGKILL to the group after `STOP_S` in each case, then the checks that no node
    process and no new router stays and that each node process (the `nodes` of `start`) ended
    cleanly."""
    nodes_before = _pgrep("lib/hs_plant/")
    routers_before = _pgrep("rmw_zenohd")
    log = tmp_path / "launch.log"
    started: list[subprocess.Popen[bytes]] = []
    expected: list[int] = []

    def start(*arguments: str, nodes: int = 3) -> subprocess.Popen[bytes]:
        """Start the launch file; `nodes`: the count of its node processes."""
        with log.open("w") as out:
            started.append(subprocess.Popen(
                ["ros2", "launch", "hs_plant", "loop.launch.py", *arguments], env=os.environ,
                stdout=out, stderr=subprocess.STDOUT, start_new_session=True))
        expected.append(nodes)
        return started[-1]

    yield start, log
    for launch in started:
        launch.send_signal(signal.SIGINT)
        try:
            launch.wait(timeout=STOP_S)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(launch.pid, signal.SIGKILL)  # a process of the group that is still there
        except ProcessLookupError:
            pass
        launch.wait()
    text = log.read_text() if log.exists() else ""
    pids = {int(pid) for pid in re.findall(r"process started with pid \[(\d+)\]", text)}
    gone_by = time.monotonic() + STOP_S
    while pids & _pgrep("lib/hs_plant/") and time.monotonic() < gone_by:
        time.sleep(0.1)
    assert not pids & _pgrep("lib/hs_plant/"), text
    assert _pgrep("lib/hs_plant/") <= nodes_before
    assert _pgrep("rmw_zenohd") == routers_before  # the launch file starts no router
    assert text.count("process has finished cleanly") == len(pids) == sum(expected), text


def test_the_launch_file_starts_the_three_nodes_in_three_processes_and_the_loop_flies(
        tmp_path, launched):
    start_launch, log = launched
    path = run_file(tmp_path)
    node = Node("hs_launch_test")
    truths: list[PlantTruth] = []
    node.create_subscription(PlantTruth, "/fcs/plant/truth", truths.append, RELIABLE)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    start = time.monotonic()
    launch = start_launch(f"run:={path}", "mode:=lockstep")
    try:
        end = start + LAUNCH_TIMEOUT_S
        while not any(t.step > 0 for t in truths):
            assert launch.poll() is None, log.read_text()
            assert time.monotonic() < end, log.read_text()
            executor.spin_once(timeout_sec=0.05)
        first_step_s = time.monotonic() - start
        while not any(t.step >= 30 for t in truths):  # three answered controller instants
            assert time.monotonic() < end, log.read_text()
            executor.spin_once(timeout_sec=0.05)
        gpu = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader"],
            check=False, capture_output=True, text=True).stdout
    finally:
        executor.shutdown()
        node.destroy_node()
    steps = [t.step for t in truths if t.step > 0]
    assert steps == list(range(1, steps[-1] + 1))
    print(f"launch: first step after {first_step_s:.1f} s; GPU (pid, MiB):\n{gpu}")  # pytest -s


def _started(text: str) -> list[str]:
    """The names of the processes that the launch log says it started (`[name-N]`)."""
    return re.findall(r"\[(\w+)-\d+\]: process started with pid", text)


def test_with_controller_none_the_launch_file_starts_the_plant_and_the_stand_in_only(
        tmp_path, launched):
    # Design 5.6: `controller:=none` starts no controller node (an outside controller takes its
    # place). In real time the plant flies on the fallback of the stand-in.
    start_launch, log = launched
    node = Node("hs_launch_test")
    truths: list[PlantTruth] = []
    node.create_subscription(PlantTruth, "/fcs/plant/truth", truths.append, RELIABLE)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    launch = start_launch(f"run:={run_file(tmp_path)}", "controller:=none", nodes=2)
    try:
        end = time.monotonic() + LAUNCH_TIMEOUT_S
        while not any(t.step >= 30 for t in truths):
            assert launch.poll() is None, log.read_text()
            assert time.monotonic() < end, log.read_text()
            executor.spin_once(timeout_sec=0.05)
        names = set(node.get_node_names())
    finally:
        executor.shutdown()
        node.destroy_node()
    assert sorted(_started(log.read_text())) == ["plant", "standin"]
    assert {"hs_plant", "hs_m7_standin"} <= names and "hs_trim_controller" not in names


def test_a_controller_value_that_is_not_trim_or_none_stops_the_launch_with_the_reason(
        tmp_path, launched):
    start_launch, log = launched
    launch = start_launch(f"run:={run_file(tmp_path)}", "controller:=nope", nodes=0)
    assert launch.wait(timeout=LAUNCH_TIMEOUT_S) != 0
    text = log.read_text()
    assert "controller='nope'" in text and "trim" in text and "none" in text, text
    assert _started(text) == []


GROUP_END_S = 5.0
"""The longest wait for each process of the loop group after one signal (desk follow-ups design,
item 7: "one SIGTERM ends every process of the loop group in 5 s")."""


def _group(pgid: int) -> list[str]:
    """The processes of the process group `pgid` (`ps` lines), the zombies too."""
    done = subprocess.run(["ps", "-o", "pid=,stat=,args=", "-g", str(pgid)], check=False,
                          capture_output=True, text=True)
    return done.stdout.splitlines()


def _one_signal_ends_the_loop_group(tmp_path: Path, signum: int) -> None:
    """Start the launch file in a new process group, wait until the loop flies in lockstep (the
    trim controller answers, so its signal handlers are set), send one `signum` to the group, then
    no process of the group stays after `GROUP_END_S`. At the end: SIGKILL to the group in each
    case."""
    log = tmp_path / "launch.log"
    node = Node("hs_launch_test")
    truths: list[PlantTruth] = []
    node.create_subscription(PlantTruth, "/fcs/plant/truth", truths.append, RELIABLE)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    with log.open("w") as out:
        launch = subprocess.Popen(
            ["ros2", "launch", "hs_plant", "loop.launch.py", f"run:={run_file(tmp_path)}",
             "mode:=lockstep"], env=os.environ, stdout=out, stderr=subprocess.STDOUT,
            start_new_session=True)
    try:
        end = time.monotonic() + LAUNCH_TIMEOUT_S
        while not any(t.step >= 30 for t in truths):  # three answered controller instants
            assert launch.poll() is None, log.read_text()
            assert time.monotonic() < end, log.read_text()
            executor.spin_once(timeout_sec=0.05)
        assert sorted(_started(log.read_text())) == ["plant", "standin", "trim_controller"]
        os.killpg(launch.pid, signum)
        gone_by = time.monotonic() + GROUP_END_S
        try:
            launch.wait(timeout=GROUP_END_S)  # reap the leader: its zombie is not a process left
        except subprocess.TimeoutExpired:
            pass
        while _group(launch.pid) and time.monotonic() < gone_by:
            time.sleep(0.1)
        left = _group(launch.pid)
        assert not left, "\n".join(left) + "\n" + log.read_text()
    finally:
        executor.shutdown()
        node.destroy_node()
        try:
            os.killpg(launch.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        launch.wait()


def test_one_sigterm_ends_the_loop_group(tmp_path):
    _one_signal_ends_the_loop_group(tmp_path, signal.SIGTERM)


def test_one_sigint_ends_the_loop_group(tmp_path):
    _one_signal_ends_the_loop_group(tmp_path, signal.SIGINT)


class _Stop(Exception):
    """Raised by the stand-in of `rclpy.init` of the tests of the entry points."""


@pytest.fixture
def sigterm_kept() -> Iterator[None]:
    """The SIGTERM handler of the test process, set again at the end."""
    before = signal.getsignal(signal.SIGTERM)
    yield
    signal.signal(signal.SIGTERM, before)


@pytest.mark.parametrize("main", [hs_plant.plant_node.main, hs_plant.standin_node.main,
                                  hs_plant.trim_controller.main, hs_scene.scene_node.main],
                         ids=["plant", "standin", "trim_controller", "scene"])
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


def _launch_node_names(controller: str) -> list[str]:
    """The executables of the nodes `loop.launch.py` makes for `controller` (no process is
    started)."""
    import importlib.util

    from launch import LaunchContext

    path = Path(__file__).resolve().parents[1] / "src" / "hs_plant" / "launch" / "loop.launch.py"
    spec = importlib.util.spec_from_file_location("loop_launch", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    context = LaunchContext()
    context.launch_configurations.update({
        "run": "/w/plant.py", "mode": "lockstep", "realtime_factor": "1.0",
        "controller": controller})
    return [node.node_executable for node in module._nodes(context)]


def test_direct_starts_the_plant_only():
    assert _launch_node_names("direct") == ["plant"]
    assert _launch_node_names("none") == ["plant", "standin"]
    assert _launch_node_names("trim") == ["plant", "standin", "trim_controller"]
    with pytest.raises(ValueError, match="trim.*none.*direct"):
        _launch_node_names("other")
