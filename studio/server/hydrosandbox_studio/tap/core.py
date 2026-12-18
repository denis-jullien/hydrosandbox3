"""The class `Tap`: plain records of the plant in, protocol messages to the server out (design
6.2, 6.3, 8.2, 8.3 and 12.4 of the live desk); and `PlantSource`: the topics, their QoS and
the services that the ROS node of the tap uses.

A record is a dict in the shape that `rosidl_runtime_py.message_to_ordereddict` gives
(`hs_interfaces/PlantTruth`, `ActuatorState`, `PlantRun`, `diagnostic_msgs/DiagnosticArray`);
a `builtin_interfaces/Time` is `{"sec", "nanosec"}`; an array field can be a list or an array.
`Tap` reads no clock: each call gets the wall time `now_s` from the caller (a monotonic clock in
s), and the sim time is in the records. Each message goes out through `send(message, frames)`
in the form that `protocol.tap_message` reads: the tap never sends the state "no tap" and
never sends `t_s`, `since_s` or `dropped` (the server adds them).

The epoch: the tap keeps one epoch and puts it in each message. A truth of a higher epoch, a
`PlantRun` of another epoch or of another run file, and a truth of a lower step in the same
epoch (a new plant process) start a new epoch: the channels, the pose gate, the count of lost
steps and the real-time measure start again. At a reset the plant sends the truth of the new
epoch before its `PlantRun`, so the `live_run` of the tap has the epoch of the tap also while
the `PlantRun` record is still the old one. A late truth of a lower epoch is dropped.

The craft: after the first `craft` message of the server (design 6.2: the worker loaded that
code first), the tap loads the craft file (`session` gives its folder and name) with `load`, and
loads it again when the `code` of `craft` or the `digest` of `params` changes. The load runs
in `tick`, outside the lock. From the change to the end of that load the match is `unknown`
(`LOADING`, no frame): the frames of the old craft do not go as `same`. A load that raised gives
`unknown` (`LOAD_ERROR`, no frame). A `picture` with the state `failed` (an error of the craft
file, a cut that the person stopped, or a worker that ended) makes the match `unknown`
(`PICTURE_FAILED`, no frame) until a `picture` of the state `shape` or `complete`; the tap then
loads again.

Threads: each public method can be called from any thread. A lock keeps the state and the
order of the sends; `send` is called with the lock held, so `send` must not call the tap.
`call` (a command) and `load` are called with no lock held.
"""

from __future__ import annotations

import math
import threading
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

import hydrosandbox as hs
from hydrosandbox.sim.body import roll_pitch, rotation
from hydrosandbox_studio.protocol import ACTIONS, BODY_ROTATION, POSE_ARRAYS, SAMPLE_ARRAYS
from hydrosandbox_studio.tap.posing import Posed, match, water
from hydrosandbox_studio.tap.state import RUNNING_S, LinkState
from hydrosandbox_studio.tap.thin import Batch, Batches, Lost, PoseGate

Send = Callable[[dict[str, Any], list[bytes]], None]
"""Send one message and its binary frames to the server."""
Load = Callable[[Path], hs.Craft]
"""Load the craft of a craft file (the node gives `lambda file: hs.load(file).craft`)."""
Reply = Callable[[bool, str], None]
"""The reply of the plant to a command: `success` and `message` of the service response."""
Call = Callable[[str, int | None, Reply], None]
"""Call the service of an action (`PlantSource.request`) and give its reply to `reply` one time,
from any thread."""

SOURCE = "plant"
"""The source of the tap (`live_link.source`, design 12.1)."""
REALTIME_S = 1.0
"""The wall time of the measured real-time factor: the sim time made in the last 1 s of wall
time / 1 s (design 12.4)."""
LOAD_ERROR = "the tap could not load the craft file"
"""The reason of the match `unknown` (design 12.4) when the load of the tap raised (no design
text; the node logs the error, `Tap.load_error`)."""
PICTURE_FAILED = "the last picture of the craft failed"
"""The reason of the match `unknown` when the newest `picture` of the server has the state
`failed`, until a `picture` of `GOOD`. A failed picture has three causes: an error of the craft
file, a cut that the person stopped, a worker that ended; the words are true for each (no design
text; design 12.4 gives "the craft file has an error")."""
LOADING = "the tap loads the changed craft file"
"""The reason of the match `unknown` from a change of the craft code or of the params digest to
the end of the load of the tap (no design text)."""
NO_CALL = "the tap cannot call a service of the plant"
"""The reply of a command when the node gave no `call` (no design text)."""
GOOD = ("shape", "complete")
"""The states of a `picture` of the server whose load passed (`maker.py`)."""
EPOCH_TYPES = ("live_run", "live_pose", "live_samples")
"""The messages that give the server the epoch of the tap (`live.Live.take`)."""
NOTES = "hs_plant: notes"
"""The status of `/diagnostics` that holds the notes of the plant (`hs_plant.convert`)."""
NO_NOTE = "no note"
"""The message of the status `NOTES` when the plant has no note."""
TIMING = "hs_plant: timing"
"""The status of `/diagnostics` that holds the step times of the plant."""
PLANT = "hs_plant: "
"""The start of the name of each status of the plant; a health kind is `hs_plant: <kind>`."""
LEVELS = ("ok", "warn", "error", "stale")
"""The level words of `DiagnosticStatus` 0, 1, 2, 3 (design 12.4)."""


def _position_down(record: Mapping[str, Any], roll: float, pitch: float) -> float:
    return float(record["position_ned_m"][2])


def _forward_speed(record: Mapping[str, Any], roll: float, pitch: float) -> float:
    return float(record["velocity_body_ms"][0])


def _roll(record: Mapping[str, Any], roll: float, pitch: float) -> float:
    return roll


def _pitch(record: Mapping[str, Any], roll: float, pitch: float) -> float:
    return pitch


FLIGHT: tuple[tuple[str, str, Callable[[Mapping[str, Any], float, float], float]], ...] = (
    ("/fcs/plant/truth:position_ned_m[2]", "m", _position_down),
    ("/fcs/plant/truth:velocity_body_ms[0]", "m/s", _forward_speed),
    ("/fcs/plant/truth:roll_rad", "rad", _roll),
    ("/fcs/plant/truth:pitch_rad", "rad", _pitch),
)
"""The four channels of the Flight card (design 8.3, fixed in the tap in slice 1): the name, the
unit, and the value from a truth record and its roll and pitch (`hydrosandbox.sim.body`)."""
_UNITS = {name: unit for name, unit, _ in FLIGHT}


@dataclass(frozen=True)
class Topic:
    """A topic that the tap reads: its name, its message type, its QoS (`reliability`
    "best_effort" or "reliable", `durability` "volatile" or "transient_local", keep last
    `depth`), and the method of `Tap` that takes its records (`record`)."""

    name: str
    type: str
    reliability: str
    durability: str
    depth: int
    record: str


@dataclass(frozen=True)
class Service:
    """A service of the plant: the action of the page that uses it (`pause` also for `resume`),
    its name and its type."""

    action: str
    name: str
    type: str


class PlantSource:
    """The topics and the services of the plant that the tap uses (design 6.3, 7.1, 8.4).

    The node reads the publishers of `PLANT_TOPIC` and the service names of the graph each
    `GRAPH_S` (`Tap.on_graph`), subscribes to each topic of `TOPICS` with its QoS and gives each
    record to the method `record` of `Tap`, and calls the services of `SERVICES` for `Tap.call`.
    """

    TOPICS = (
        # best effort: a reader that is slow never makes the plant wait; depth 100 for the
        # 200 Hz topics (design 6.3, no source)
        Topic("/fcs/plant/truth", "hs_interfaces/msg/PlantTruth", "best_effort", "volatile", 100,
              "on_truth"),
        Topic("/fcs/actuators/state", "hs_interfaces/msg/ActuatorState", "best_effort",
              "volatile", 100, "on_actuators"),
        # latched (design 7.1)
        Topic("/fcs/plant/run", "hs_interfaces/msg/PlantRun", "reliable", "transient_local", 1,
              "on_run"),
        # reliable, depth 10: at most 10 messages each second of each node (design 6.3)
        Topic("/diagnostics", "diagnostic_msgs/msg/DiagnosticArray", "reliable", "volatile", 10,
              "on_diagnostics"),
    )
    SERVICES = (
        Service("reset", "/fcs/plant/reset", "std_srvs/srv/Trigger"),
        Service("pause", "/fcs/plant/pause", "std_srvs/srv/SetBool"),
        Service("step", "/fcs/plant/step", "hs_interfaces/srv/Step"),
    )
    PLANT_TOPIC = "/fcs/plant/truth"
    """No publisher of this topic: the state "no plant" (design 8.2)."""
    GRAPH_S = 1.0
    """The period of the reads of the graph: the publishers and the services (design 8.2 and
    8.4, no source)."""

    @staticmethod
    def service(action: str) -> Service:
        """The service of the action `action` of a `live_command`."""
        wanted = "pause" if action == "resume" else action
        return next(service for service in PlantSource.SERVICES if service.action == wanted)

    @staticmethod
    def request(action: str, steps: int | None) -> tuple[str, dict[str, Any]]:
        """The service name and the fields of the request of the action `action` (design 8.4):
        reset `{}`, pause `{"data": True}`, resume `{"data": False}`, step `{"steps": N}`."""
        fields: dict[str, Any] = {"reset": {}, "pause": {"data": True}, "resume": {"data": False},
                                  "step": {"steps": steps}}[action]
        return PlantSource.service(action).name, fields


class Tap:
    """The tap: give it the records of the plant (`on_truth`, `on_actuators`, `on_run`,
    `on_diagnostics`), the graph (`on_graph`), the messages of the server (`on_server`), and
    a `tick` often (each `thin.POSE_WALL_S` or less): it sends the protocol messages with
    `send`. `call` (set by the node) calls a service of the plant for a `live_command`."""

    def __init__(self, send: Send, load: Load, *, call: Call | None = None) -> None:
        self._out, self._load = send, load
        self.call: Call | None = call
        self._lock = threading.RLock()
        self._link = LinkState()
        self._gate, self._batches, self._lost = PoseGate(), Batches(), Lost()
        # the server and the craft
        self._file: Path | None = None
        self._code: object = None
        self._params: object = None
        self._crafted = False
        self._due: tuple[Path, object, object] | None = None
        self._loaded: tuple[Path, object, object] | None = None
        self._posed: Posed | None = None
        self._ids: hs.CraftIds | None = None
        self._load_error: str | None = None
        self._file_error = False  # the newest picture of the server failed
        # the plant
        self._publishers = 0
        self._services = {service.action: False for service in PlantSource.SERVICES}
        self._run: Mapping[str, Any] | None = None
        self._run_file_known = False
        self._epoch: int | None = None
        self._step: int | None = None
        self._newest: Mapping[str, Any] | None = None  # the newest truth record
        self._newest_s: float | None = None  # its wall time
        self._truth: Mapping[str, Any] | None = None  # the newest truth with finite numbers
        self._pending = False  # `_truth` is not sent as a pose yet
        self._actuators: Mapping[str, Any] | None = None
        self._notes: list[str] = []
        self._fault: str | None = None
        self._statuses: dict[str, dict[str, Any]] = {}
        self._sent_statuses: dict[str, tuple[Any, ...]] = {}
        self._epoch_sent = False
        self._pose_lost = self._batch_lost = self._lost_total = 0
        self._realtime: deque[tuple[float, float]] = deque()
        self._state: str | None = None
        self._sent_link: tuple[str, str | None] | None = None
        self._sent_run: dict[str, Any] | None = None

    @property
    def load_error(self) -> str | None:
        """The text of the error of the last load of the craft file (None: it passed, or no
        load yet), for the log of the node."""
        with self._lock:
            return self._load_error

    # The records of the plant

    def on_truth(self, record: Mapping[str, Any], now_s: float) -> None:
        """A `PlantTruth` record that came at the wall time `now_s`."""
        with self._lock:
            epoch, step = int(record["epoch"]), int(record["step"])
            if self._epoch is not None and epoch < self._epoch:
                self._update(now_s, True)  # a late record of an old epoch
                return
            if self._epoch is None or epoch > self._epoch:
                self._start(epoch)
            elif self._step is not None and step < self._step:
                # a new plant process (its `PlantRun` comes later), or a record out of order: the
                # samples that wait are dropped, and counted as lost
                dropped = self._batches.clear()
                self._start(epoch)
                self._run_file_known = False
                self._batch_lost = self._lost_total = dropped
            moved = self._step is None or step > self._step
            gap = self._lost.count(step)
            self._pose_lost += gap
            self._batch_lost += gap
            self._lost_total += gap
            self._newest, self._newest_s = record, now_s
            if moved:
                self._step = step
                time_s = _seconds(record["stamp"])
                roll, pitch = roll_pitch(np.asarray(record["quaternion_wxyz"], dtype=np.float64))
                for name, _, value in FLIGHT:
                    self._batches.add(name, time_s, value(record, roll, pitch))
                self._realtime_add(now_s, time_s)
                if _finite_truth(record):
                    self._truth, self._pending = record, True
            self._update(now_s, True)

    def on_actuators(self, record: Mapping[str, Any], now_s: float) -> None:
        """An `ActuatorState` record that came at the wall time `now_s`. The pose of the newest
        truth goes with the newest actuator state of the same epoch."""
        with self._lock:
            if self._epoch is None or int(record["epoch"]) == self._epoch:
                self._actuators = record
            self._update(now_s, True)
            self._pose(now_s)

    def on_run(self, record: Mapping[str, Any], now_s: float) -> None:
        """A `PlantRun` record that came at the wall time `now_s`."""
        with self._lock:
            epoch = int(record["epoch"])
            other_file = (self._run_file_known and self._run is not None
                          and record["run_file"] != self._run["run_file"])
            if self._epoch is None or epoch != self._epoch or other_file:
                self._start(epoch)
            self._run, self._run_file_known = record, True
            self._update(now_s, True)
            self._send_run()
            self._pose(now_s)

    def on_diagnostics(self, record: Mapping[str, Any], now_s: float) -> None:
        """A `DiagnosticArray` record that came at the wall time `now_s`. Each status that
        changed (not its stamp) goes to the server, as it comes (design 6.3). The status
        `hs_plant: notes` gives the notes of the plant; the first health kind of level error of
        the same message gives the note of the state faulted."""
        with self._lock:
            stamp_s = _seconds(record["header"]["stamp"])
            here = []
            for raw in record["status"]:
                status = _status(raw, stamp_s)
                if status is None:
                    continue
                here.append(status)
                self._statuses[status["name"]] = status
            notes = next((status["message"] for status in here if status["name"] == NOTES), None)
            if notes is not None:
                self._notes = [] if notes == NO_NOTE else notes.split("; ")
                self._fault = next(
                    (status["message"] for status in here
                     if status["level"] == "error" and status["name"].startswith(PLANT)
                     and status["name"] not in (NOTES, TIMING)), None)
            self._send_statuses()
            # only a status of the plant is a message of the plant (8.2): the status of another
            # node does not keep a silent plant from the state stale
            self._update(now_s, any(status["name"].startswith(PLANT) for status in here))

    def on_graph(self, publishers: int, services: Mapping[str, bool], now_s: float) -> None:
        """The graph at the wall time `now_s`: the publishers of `PlantSource.PLANT_TOPIC`, and
        for each service name of `PlantSource.SERVICES` whether it is on the graph (a name that
        is not given is not)."""
        with self._lock:
            self._publishers = int(publishers)
            found = {service.action: bool(services.get(service.name, False))
                     for service in PlantSource.SERVICES}
            changed, self._services = found != self._services, found
            self._update(now_s, False)
            if changed:
                self._send_run()

    # The server

    def on_server(self, message: Mapping[str, Any]) -> None:
        """A message of the server: `session`, `picture`, `craft`, `params` (design 12.3) or a
        `live_command` (with the id of the server). A `session` is a new link: the tap sends
        its link, run, statuses and pose again."""
        kind = message.get("type")
        if kind == "live_command":
            self._command(message)
            return
        with self._lock:
            if kind == "session":
                self._file = Path(str(message["folder"])) / str(message["file"])
                self._again()
            elif kind == "craft":
                self._code, self._crafted = message.get("code"), True
            elif kind == "params":
                self._params = message.get("digest")
            elif kind == "picture" and message.get("state") == "failed":
                self._file_error, self._loaded = True, None  # load again after a good picture
                self._send_run()
            elif kind == "picture" and message.get("state") in GOOD and self._file_error:
                self._file_error = False
                self._send_run()
            if self._crafted and self._file is not None and not self._file_error:
                key = (self._file, self._code, self._params)
                self._due = None if key == self._loaded else key
            elif self._file_error:
                self._due = None  # no load of a craft file that the worker could not load
            self._send_run()  # a load that is due makes the match unknown at once

    def tick(self, now_s: float) -> None:
        """The work of the wall time `now_s`: a load that is due, the state (stale), a pose that
        waits, the batch of samples and the rows (each `thin.BATCH_S`)."""
        with self._lock:
            due = self._due
        if due is not None:
            self._load_now(due)
        with self._lock:
            self._update(now_s, False)
            self._pose(now_s)
            batches = self._batches.flush(now_s)
            if batches is not None:
                if batches:
                    self._send_samples(batches)
                self._send_run()

    # Inside the lock

    def _send(self, message: dict[str, Any], frames: list[bytes]) -> None:
        self._out(message, frames)
        if message["type"] in EPOCH_TYPES and not self._epoch_sent:
            self._epoch_sent = True  # the server has the epoch of the tap now
            self._send_statuses()

    def _send_statuses(self) -> None:
        """Send each held status that the server does not hold as it is now. At a new epoch
        the server drops its statuses (`live.Live._new_epoch`), so no status goes before the
        first message of `EPOCH_TYPES` of the epoch of the tap."""
        if self._epoch is not None and not self._epoch_sent:
            return
        changed = [status for name, status in self._statuses.items()
                   if self._sent_statuses.get(name) != _key(status)]
        if not changed:
            return
        self._sent_statuses.update({status["name"]: _key(status) for status in changed})
        self._send({"type": "live_diagnostics", "statuses": changed}, [])

    def _start(self, epoch: int) -> None:
        """A new epoch: the channels, the gate, the counts and the measure start again."""
        self._epoch, self._step = epoch, None
        self._lost.reset()
        self._gate.reset()
        self._batches.clear()
        self._pose_lost = self._batch_lost = self._lost_total = 0
        self._realtime.clear()
        self._newest = self._newest_s = self._truth = self._actuators = None
        self._pending = False
        # the server drops its statuses at the first message of this epoch: each status goes
        # again at its next repeat, after that message
        self._statuses, self._sent_statuses, self._epoch_sent = {}, {}, False

    def _again(self) -> None:
        """A new link to a server: send the link, the run and each status again; the pose goes
        again at the next tick."""
        if self._sent_link is not None:
            self._send_link(*self._sent_link)
        self._sent_run, self._sent_statuses = None, {}
        self._send_run()
        self._send_statuses()
        self._gate.reset()
        self._pending = self._truth is not None

    def _update(self, now_s: float, any_message: bool) -> None:
        state = self._link.update(now_s, publishers=self._publishers, run=self._run,
                                  truth=self._newest, notes=self._notes,
                                  any_message=any_message, fault=self._fault)
        self._state = state[0]
        if state != self._sent_link:
            self._send_link(*state)

    def _send_link(self, state: str, note: str | None) -> None:
        self._sent_link = (state, note)
        self._send({"type": "live_link", "state": state, "note": note, "source": SOURCE}, [])

    def _match(self) -> tuple[str, str | None]:
        if self._file_error:
            return "unknown", PICTURE_FAILED
        if self._due is not None and (self._ids is not None or self._load_error is not None):
            return "unknown", LOADING  # a load again; before the first load `match` gives NO_CRAFT
        if self._load_error is not None:
            return "unknown", LOAD_ERROR
        assert self._run is not None
        return match(self._run, self._ids)

    def _send_run(self) -> None:
        """Send the `live_run` when it changed. At a new run file the server drops the statuses
        of the old plant, so each status goes again. At a new match word the held truth is
        posed again (with or with no frames), also when the plant does not move."""
        if self._run is None or self._epoch is None:
            return
        message = self._run_message()
        if message == self._sent_run:
            return
        if self._sent_run is not None and message["run_file"] != self._sent_run["run_file"]:
            self._statuses, self._sent_statuses = {}, {}
        if self._sent_run is None or message["match"] != self._sent_run["match"]:
            self._gate.reset()
            self._pending = self._truth is not None
        self._sent_run = message
        self._send(message, [])

    def _run_message(self) -> dict[str, Any]:
        run = self._run
        assert run is not None and self._epoch is not None
        word, reason = self._match()
        return {
            "type": "live_run", "run_file": str(run["run_file"]),
            "craft_name": str(run["craft_name"]), "match": word, "match_reason": reason,
            "mode": str(run["mode"]), "realtime_factor": float(run["realtime_factor"]),
            "dt_s": float(run["dt_s"]), "controller_period_s": float(run["controller_period_s"]),
            "epoch": self._epoch, "paused": bool(run["paused"]),
            "sensors": [{"name": str(name), "period_s": float(period)} for name, period in
                        zip(run["sensor_names"], run["sensor_periods_s"], strict=True)],
            "controls": [str(name) for name in run["control_names"]],
            "services": dict(self._services),
            "rows": [{"label": label, "text": text} for label, text in self._rows(word, reason)],
        }

    def _rows(self, word: str, reason: str | None) -> list[tuple[str, str]]:
        """The rows of the Plant panel (design 8.3): text with units."""
        run = self._run
        assert run is not None
        mode = (f"realtime x {float(run['realtime_factor']):g}" if run["mode"] == "realtime"
                else str(run["mode"]))
        rows = [("run file", str(run["run_file"])), ("mode", mode),
                ("step", f"{1000.0 * float(run['dt_s']):g} ms"),
                ("controller period", f"{1000.0 * float(run['controller_period_s']):g} ms"),
                ("epoch", str(self._epoch))]
        truth = self._newest
        if truth is not None:
            roll, pitch = roll_pitch(np.asarray(truth["quaternion_wxyz"], dtype=np.float64))
            rows += [("step count", str(int(truth["step"]))),
                     ("sim time", f"{_seconds(truth['stamp']):.3f} s"),
                     ("position NED", f"{_three(truth['position_ned_m'], 3)} m"),
                     ("body velocity", f"{_three(truth['velocity_body_ms'], 2)} m/s"),
                     ("body rates", f"{_three(truth['rate_body_rads'], 3)} rad/s"),
                     ("roll", f"{roll:.4f} rad"), ("pitch", f"{pitch:.4f} rad")]
        angles, speeds = self._signals()
        rows += [(name, f"{value:.4f} rad") for name, value in angles.items()]
        rows += [(name, f"{value:.2f} rev/s") for name, value in speeds.items()]
        rows.append(("lost records", str(self._lost_total)))
        rows.append(("craft", "same shape and mechanism" if word == "same"
                     else f"{word}: {reason}"))
        if self._posed is not None and self._posed.dropped:
            rows.append(("not posed", "; ".join(f"{name}: {why}" for name, why
                                                in self._posed.dropped.items())))
        return rows

    def _signals(self) -> tuple[dict[str, float], dict[str, float]]:
        """The finite angles ("<thing>.angle", rad) and propeller speeds ("<thing>.speed",
        rev/s) of the newest actuator state."""
        angles: dict[str, float] = {}
        speeds: dict[str, float] = {}
        record = self._actuators
        if record is None:
            return angles, speeds
        for name, value in zip(record["names"], record["values"], strict=True):
            number = float(value)
            if not math.isfinite(number):
                continue
            if str(name).endswith(".angle"):
                angles[str(name)] = number
            elif str(name).endswith(".speed"):
                speeds[str(name)] = number
        return angles, speeds

    def _pose(self, now_s: float) -> None:
        """Send the newest truth as a pose when the gate lets it go (design 6.3). The plant
        stopped (not running, or no truth for `RUNNING_S`): its last record goes at the wall
        period, so the view shows where it stopped."""
        if not self._pending or self._truth is None:
            return
        # no truth for RUNNING_S: the 0.5 s of "running" of design 8.2 used again for the end of
        # a stream (no source)
        stopped = self._state != "running" or (
            self._newest_s is not None and now_s - self._newest_s >= RUNNING_S)
        if not self._gate.due(_seconds(self._truth["stamp"]), now_s, stopped=stopped):
            return
        self._pending = False
        message, frames = self._pose_message(now_s)
        self._pose_lost = 0
        self._send(message, frames)

    def _pose_message(self, now_s: float) -> tuple[dict[str, Any], list[bytes]]:
        truth = self._truth
        assert truth is not None
        q = np.asarray(truth["quaternion_wxyz"], dtype=np.float64)
        roll, pitch = roll_pitch(q)
        normal, offset = water(q, truth["position_ned_m"])
        angles, speeds = self._signals()
        names: list[str] = []
        rotations = np.zeros((0, 3, 3), dtype=np.float32)
        positions = np.zeros((0, 3), dtype=np.float32)
        outside: list[str] = []
        if self._posed is not None and self._run is not None and self._match()[0] == "same":
            record = self._actuators
            raw = ({} if record is None else
                   {str(n): float(v) for n, v in zip(record["names"], record["values"],
                                                     strict=True)
                    if str(n).endswith(".angle")})
            rotations, positions, outside = self._posed.pose(raw)
            names = self._posed.frames
        n = len(names)
        message = {
            "type": "live_pose", "epoch": self._epoch, "step": int(truth["step"]),
            "time_s": _seconds(truth["stamp"]), "frames": names,
            "water": {"normal": list(normal), "offset_m": offset},
            "truth": {"position_ned_m": _floats(truth["position_ned_m"]),
                      "quaternion_wxyz": _floats(truth["quaternion_wxyz"]),
                      "velocity_body_ms": _floats(truth["velocity_body_ms"]),
                      "rate_body_rads": _floats(truth["rate_body_rads"]),
                      "roll_rad": roll, "pitch_rad": pitch},
            "angles": angles, "speeds": speeds, "outside": outside, "lost": self._pose_lost,
            "realtime_measured": self._realtime_now(now_s),
            "arrays": [*({"name": name, "dtype": dtype, "shape": [n, *shape]}
                         for name, dtype, shape in POSE_ARRAYS),
                       {"name": BODY_ROTATION[0], "dtype": BODY_ROTATION[1],
                        "shape": list(BODY_ROTATION[2])}],
        }
        frames = [rotations.astype("<f4").tobytes(), positions.astype("<f4").tobytes(),
                  rotation(q).astype("<f4").tobytes()]
        return message, frames

    def _send_samples(self, batches: list[Batch]) -> None:
        channels, first = [], 0
        for batch in batches:
            channels.append({"name": batch.channel, "unit": _UNITS.get(batch.channel),
                             "first": first, "count": int(batch.times.size),
                             "thinned_by": batch.thinned_by, "lost": self._batch_lost})
            first += int(batch.times.size)
        self._batch_lost = 0
        (times_name, times_dtype, _), (values_name, values_dtype, _) = SAMPLE_ARRAYS
        message = {"type": "live_samples", "epoch": self._epoch, "channels": channels,
                   "arrays": [{"name": times_name, "dtype": times_dtype, "shape": [first]},
                              {"name": values_name, "dtype": values_dtype, "shape": [first]}]}
        times = np.concatenate([batch.times for batch in batches]).astype("<f8")
        values = np.concatenate([batch.values for batch in batches]).astype("<f4")
        self._send(message, [times.tobytes(), values.tobytes()])

    def _realtime_add(self, now_s: float, time_s: float) -> None:
        self._realtime.append((now_s, time_s))
        self._realtime_cut(now_s)

    def _realtime_cut(self, now_s: float) -> None:
        """Keep the newest entry at least `REALTIME_S` old and each newer one."""
        while len(self._realtime) > 1 and self._realtime[1][0] <= now_s - REALTIME_S:
            self._realtime.popleft()

    def _realtime_now(self, now_s: float) -> float | None:
        """The sim time made in the last `REALTIME_S` of wall time / `REALTIME_S` (design 12.4):
        the newest sim time less the sim time of the newest entry at least `REALTIME_S` old (the
        sim time at `now_s - REALTIME_S`); None before `REALTIME_S` of data of this epoch."""
        self._realtime_cut(now_s)
        if not self._realtime or self._realtime[0][0] > now_s - REALTIME_S:
            return None
        sim = self._realtime[0][1]
        return (self._realtime[-1][1] - sim) / REALTIME_S

    # The load and the commands (no lock held while they run)

    def _load_now(self, key: tuple[Path, object, object]) -> None:
        try:
            craft = self._load(key[0])
            posed, ids, error = Posed(craft), craft.ids, None
        except Exception as fault:  # noqa: BLE001 (the code of the craft file can raise anything)
            posed, ids, error = None, None, f"{type(fault).__name__}: {fault}"
        with self._lock:
            if self._due != key:
                return  # a newer load is due
            self._due, self._loaded = None, key
            self._posed, self._ids, self._load_error = posed, ids, error
            self._gate.reset()
            self._pending = self._truth is not None
            self._send_run()

    def _command(self, message: Mapping[str, Any]) -> None:
        number, action, steps = message["id"], str(message["action"]), message.get("steps")
        replied = threading.Event()

        def reply(success: bool, text: str) -> None:
            with self._lock:
                if replied.is_set():
                    return
                replied.set()
                self._send({"type": "live_reply", "id": number, "action": action,
                            "success": bool(success), "message": str(text)}, [])

        if action not in ACTIONS:  # the server checks the action: a guard only
            reply(False, f"the action {action!r} is not known")
            return
        service = PlantSource.service(action)
        with self._lock:
            there, call = self._services.get(service.action, False), self.call
        if not there:
            reply(False, f"the plant has no service {service.name}")
        elif call is None:
            reply(False, NO_CALL)
        else:
            try:
                call(action, steps, reply)
            except Exception as fault:  # noqa: BLE001 (each fault of a call is a reply that failed)
                reply(False, f"the call of {service.name} failed: {fault}")


def _seconds(stamp: Mapping[str, Any]) -> float:
    """The seconds of a `builtin_interfaces/Time` record."""
    return int(stamp["sec"]) + int(stamp["nanosec"]) * 1e-9


def _floats(values: Sequence[float]) -> list[float]:
    return [float(value) for value in values]


def _three(values: Sequence[float], digits: int) -> str:
    return " ".join(f"{float(value):.{digits}f}" for value in values)


def _finite_truth(record: Mapping[str, Any]) -> bool:
    """True when each number of the pose of the truth record is finite: a message with a
    number that is not finite is not whole for the server (`protocol.tap_message`)."""
    return all(math.isfinite(float(value)) for key in
               ("position_ned_m", "quaternion_wxyz", "velocity_body_ms", "rate_body_rads")
               for value in record[key])


def _status(raw: Mapping[str, Any], stamp_s: float) -> dict[str, Any] | None:
    """A status of `live_diagnostics` from a `DiagnosticStatus` record; None for a level that is
    not 0 to 3, or for a status with no name (the server refuses it, `protocol.tap_message`). The
    level is a whole number, a byte (`bytes` of length 1) or a text of one
    character: `message_to_ordereddict` gives a `byte` field as a text ("\\x01")."""
    level = raw["level"]
    if isinstance(level, bytes | bytearray | str):
        if len(level) != 1:
            return None
        number = level[0] if isinstance(level, bytes | bytearray) else ord(level)
    else:
        number = int(level)
    if not 0 <= number < len(LEVELS) or not str(raw["name"]):
        return None
    return {"name": str(raw["name"]), "hardware_id": str(raw["hardware_id"]),
            "level": LEVELS[number], "message": str(raw["message"]),
            "values": [{"key": str(pair["key"]), "value": str(pair["value"])}
                       for pair in raw["values"]],
            "stamp_s": stamp_s}


def _key(status: Mapping[str, Any]) -> tuple[Any, ...]:
    """What makes a change of a status: all but its stamp."""
    return (status["hardware_id"], status["level"], status["message"],
            tuple((pair["key"], pair["value"]) for pair in status["values"]))
