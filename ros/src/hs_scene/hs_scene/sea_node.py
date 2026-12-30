"""The sea node `hs_sea` (live desk design 7.4): its parameters are the sea that the desk asks for.

    ros2 run hs_scene sea [--ros-args -p sea:=spectrum -p waves.height:=0.5]

The parameters are those of `hs_scene.sea.SPECS`; the descriptor of each has its range and its unit
or its choices, so the side bar of the desk draws the controls with no more knowledge of the node.
A value that the core refuses is not set, and the answer has the reason.

Topics:

- `/fcs/sea` (out; reliable, transient local, depth 1): the sea, `DEBOUNCE_S` after the last
  change. With `sea` = `unchanged` (the default) nothing goes out: the plant keeps the sea of its
  run file.
- `/fcs/plant/sea` (in; reliable, transient local, depth 1): the sea in use and its fade. A sea is
  sent only when the plant can take it, because a refused sea would leave the page and the
  parameters different from the flight:
  - The waves of the fade in progress and those of the new sea must be at most `SEA_ROWS` together.
    If they are more, the node waits for the end of the fade (sim time).
  - The new sea takes the water depth of the sea in use. The plant refuses a fade between two
    depths.
  - One sea at a time: the node waits up to `ANSWER_S` for the answer to the last one.
- `/clock` (in; best effort, depth 1): read only during the wait for the end of a fade.
- `/diagnostics` (out): one status `hs_sea`. It says if the sea is in use, waits, or has no plant,
  and it has the report of the sea. WARN when the sea is too steep or not in deep water (`_WARN`),
  or when the plant gave no answer. A period outside the range of the JONSWAP rule is in the text
  only: almost each swell has it. The pace is that of the plant (`DiagnosticsPace`).

A sea of another sender stays: after the plant has taken the sea of this node, the node sends again
only at the next change of a parameter. The status then says that the sea in use is of another
sender. A plant that starts later gets the last sea of this node (transient local), and a reset of
the plant keeps it.
"""

from __future__ import annotations

import json
from typing import Any

from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus
from hs_interfaces.msg import PlantSea, SeaTable
from hs_plant.convert import sea_of, sea_table_msg
from hs_plant.diagnostics import DiagnosticsPace
from hs_plant.entry import run_node
from rcl_interfaces.msg import (
    FloatingPointRange,
    IntegerRange,
    ParameterDescriptor,
    SetParametersResult,
)
from rclpy.clock import Clock as SteadyClock
from rclpy.clock_type import ClockType
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rosgraph_msgs.msg import Clock

import hydrosandbox as hs
from hs_scene.sea import SPECS, UNCHANGED, Spec, make_sea
from hydrosandbox.errors import HsError
from hydrosandbox.sea.report import SEA_NOT_DEEP_KIND, SEA_STEEP_KIND
from hydrosandbox.solver.sea_step import SEA_ROWS

__all__ = ["ANSWER_S", "DEBOUNCE_S", "STATUS_NAME", "SeaNode", "main"]

STATUS_NAME = "hs_sea"
"""The name of the status of the node on `/diagnostics`."""
DEBOUNCE_S = 0.5
"""The wall time after the last change of a parameter before the sea goes out: a button that is held
gives one sea (no source)."""
ANSWER_S = 2.0
"""The longest wall time that the node waits for the answer of the plant (no source)."""
_TICK_S = 0.05
"""The period of the timer of the node (no source: a tenth of `DEBOUNCE_S`)."""
_WARN = (SEA_STEEP_KIND, SEA_NOT_DEEP_KIND)
"""The kinds of the report of a sea that make the status WARN."""
_LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                      durability=DurabilityPolicy.TRANSIENT_LOCAL)
_CLOCK = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
_DIAGNOSTICS_QOS = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)


def _descriptor(spec: Spec) -> ParameterDescriptor:
    given = {"enum": list(spec.choices)} if spec.choices else {"unit": spec.unit}
    out = ParameterDescriptor(description=spec.text, additional_constraints=json.dumps(given)
                              if spec.choices or spec.unit else "")
    if isinstance(spec.default, float):
        out.floating_point_range = [FloatingPointRange(from_value=float(spec.low),
                                                       to_value=float(spec.high), step=0.0)]
    elif isinstance(spec.default, int):
        out.integer_range = [IntegerRange(from_value=int(spec.low), to_value=int(spec.high),
                                          step=1)]
    return out


def _same(a: hs.Sea | None, b: hs.Sea | None) -> bool:
    """The same waves in the same depth (`Sea.__eq__` does not read the depth)."""
    return a == b and (a is None or b is None or a.depth_m == b.depth_m)


class _Plant:
    """The last `/fcs/plant/sea`: the sea after the fade, its depth, and the fade."""

    def __init__(self, message: PlantSea) -> None:
        self.after = sea_of(message.after)
        before = sea_of(message.before)
        # The plant gives depth to a fade by the seas that take part in it.
        self.depth_m = next((sea.depth_m for sea in (self.after, before) if sea is not None), None)
        self.end_s = message.fade_start_s + message.fade_length_s
        self._rows_after = 0 if self.after is None else len(self.after)
        self._rows_before = 0 if before is None else len(before)
        self.time_s = message.stamp.sec + 1e-9 * message.stamp.nanosec

    def takes(self, sea: hs.Sea | None) -> bool:
        """True when a fade to `sea` at `time_s` has at most `SEA_ROWS` waves."""
        rows = self._rows_after + (self._rows_before if self.time_s < self.end_s else 0)
        return rows + (0 if sea is None else len(sea)) <= SEA_ROWS


class SeaNode(Node):
    """The sea node `hs_sea` (module docstring). `node_options`: the keywords of `Node`."""

    def __init__(self, **node_options: Any) -> None:
        super().__init__(STATUS_NAME, **node_options)
        try:
            self._start()
        except BaseException:
            self.destroy_node()
            raise

    def _start(self) -> None:
        for name, spec in SPECS.items():
            self.declare_parameter(name, spec.default, _descriptor(spec))
        result = self._check([])
        if not result.successful:
            raise StartFailure(result.reason)
        self._plant: _Plant | None = None
        self._steady = SteadyClock(clock_type=ClockType.STEADY_TIME)
        self._wanted = self._values()["sea"] != UNCHANGED  # a sea waits to go out
        self._due_ns = 0  # the steady time from which it can go out
        self._sent: hs.Sea | None = None  # the last sea that went out
        self._sent_ns: int | None = None  # when; None: none went out
        self._answered = False  # the plant took it
        self._line = ""
        self._lines: tuple[str, ...] = ()
        self._warns = False  # the report of the last sea
        self._clock_sub: Any = None
        self._pace = DiagnosticsPace()
        self._status_key: object = None
        self._out = self.create_publisher(SeaTable, "/fcs/sea", _LATCHED)
        self._diagnostics = self.create_publisher(DiagnosticArray, "/diagnostics",
                                                  _DIAGNOSTICS_QOS)
        self.create_subscription(PlantSea, "/fcs/plant/sea", self._on_plant, _LATCHED)
        self.add_on_set_parameters_callback(self._check)
        self.add_post_set_parameters_callback(self._on_set)
        self.create_timer(_TICK_S, self._on_tick, clock=self._steady)

    # parameters --------------------------------------------------------------------------------

    def _values(self) -> dict[str, Any]:
        return {name: self.get_parameter(name).value for name in SPECS}

    def _check(self, parameters: list[Parameter]) -> SetParametersResult:
        values = self._values() | {p.name: p.value for p in parameters if p.name in SPECS}
        choices = SPECS["sea"].choices
        if values["sea"] not in choices:
            return SetParametersResult(successful=False,
                                       reason=f"sea must be one of {', '.join(choices)}")
        try:
            make_sea(values, None)
        except HsError as error:
            return SetParametersResult(successful=False, reason=error.message)
        return SetParametersResult(successful=True)

    def _on_set(self, parameters: list[Parameter]) -> None:
        if not any(p.name in SPECS for p in parameters):
            return
        self._wanted = self._values()["sea"] != UNCHANGED
        self._due_ns = self._now_ns() + round(DEBOUNCE_S * 1e9)

    # the sea -----------------------------------------------------------------------------------

    def _on_plant(self, message: PlantSea) -> None:
        try:
            self._plant = _Plant(message)
        except HsError as error:
            self.get_logger().warning(f"/fcs/plant/sea is not used: {error.message}",
                                      throttle_duration_sec=1.0)
            return
        if self._sent_ns is None:
            return
        if _same(self._plant.after, self._sent):
            self._answered = True
        elif not self._answered and self._sent is not None and (
                self._plant.depth_m != self._sent.depth_m):
            self._wanted = True  # a plant that came later, with another depth: make the sea again

    def _on_clock(self, message: Clock) -> None:
        if self._plant is not None:
            self._plant.time_s = message.clock.sec + 1e-9 * message.clock.nanosec

    def _on_tick(self) -> None:
        waits = self._wanted and self._now_ns() >= self._due_ns and self._send()
        if waits and self._clock_sub is None:
            self._clock_sub = self.create_subscription(Clock, "/clock", self._on_clock, _CLOCK)
        elif not waits and self._clock_sub is not None:
            self.destroy_subscription(self._clock_sub)
            self._clock_sub = None
        self._report(waits)

    def _send(self) -> bool:
        """Send the sea of the parameters when the plant can take it. True: it waits for the end of
        a fade."""
        if self._waits_for_answer():
            return False
        plant = self._plant
        sea = make_sea(self._values(), None if plant is None else plant.depth_m)
        if plant is not None and not plant.takes(sea):
            return True
        self._wanted = False
        self._sent, self._sent_ns = sea, self._now_ns()
        self._line, self._lines, self._warns = _report_of(sea)
        self._answered = plant is not None and _same(plant.after, sea)
        if not self._answered:
            self._out.publish(sea_table_msg(sea))
            self.get_logger().info(self._line)
        return False

    def _waits_for_answer(self) -> bool:
        return (self._sent_ns is not None and not self._answered and self._has_plant()
                and self._now_ns() - self._sent_ns < round(ANSWER_S * 1e9))

    def _has_plant(self) -> bool:
        return self.count_subscribers("/fcs/sea") > 0

    # diagnostics -------------------------------------------------------------------------------

    def _status(self, waits: bool) -> DiagnosticStatus:
        lines = self._lines
        level = DiagnosticStatus.WARN if self._warns else DiagnosticStatus.OK
        if waits:
            head = "the new sea waits for the end of the fade in progress"
        elif self._sent_ns is None:
            head = "sea unchanged: this node sent no sea"
        elif not self._has_plant():
            head = "no plant reads /fcs/sea: the next plant that starts gets the sea"
        elif not self._answered and not self._waits_for_answer():
            head, level = "the plant did not take the sea of this node", DiagnosticStatus.WARN
        elif not self._answered:
            head = "the sea of this node goes to the plant"
        elif self._plant is not None and not _same(self._plant.after, self._sent):
            head, lines, level = ("the sea in use is of another sender", (), DiagnosticStatus.OK)
        else:
            head = "the sea of this node is in use"
        words = [head] if self._sent_ns is None else [head, self._line, *lines]
        return DiagnosticStatus(level=level, name=STATUS_NAME, hardware_id=STATUS_NAME,
                                message="; ".join(words))

    def _report(self, waits: bool) -> None:
        status = self._status(waits)
        key = (status.level, status.message)
        now = self._now_ns()
        changed = key != self._status_key and self._pace.change(now, fault=False)
        if not changed and not self._pace.due(now):
            return
        message = DiagnosticArray(status=[status])
        message.header.stamp = self.get_clock().now().to_msg()
        self._diagnostics.publish(message)
        self._status_key = key
        self._pace.sent(now)

    def _now_ns(self) -> int:
        return self._steady.now().nanoseconds


class StartFailure(Exception):
    """A parameter of the node that is not valid: the node stops at start with this reason."""


def _report_of(sea: hs.Sea | None) -> tuple[str, tuple[str, ...], bool]:
    """The first line of the report of the sea, its health lines, and True for a line of `_WARN`."""
    if sea is None:
        return "calm water", (), False
    report = sea.describe()
    warns = any(line.kind in _WARN for line in report.health_lines)
    return str(report).splitlines()[0], report.lines, warns


def main(args: list[str] | None = None) -> int:
    """The entry point `sea`: 0 after a normal stop, 1 when the node stops at start
    (`hs_plant.entry.run_node`)."""
    return run_node(SeaNode, STATUS_NAME, "the sea node", (HsError, StartFailure), args)
