"""The conversions of the nodes of `hs_plant` (ROS node design 5.2 to 5.4): from the records of
the plant core and from the run to messages, and from messages to the inputs of the core; for the
M7 stand-in, from the two messages of a step back to a record, and from its states and commands
to messages. Pure functions: no node, no clock.

The loop topics keep the axes of the simulator: body forward, starboard, down and world NED.
Only `/tf` uses the axes of ROS (REP 103): the frame `map` is east, north, up (ENU) and the frame
`base_link` is forward, left, up (FLU).

The None values of the models go on the wire as the comments of the messages of `hs_interfaces`
tell: NaN for `RadarSample.temperature_c` and for the distance and the amplitude of a radar sample
with no value; an empty array for a raw IMU vector of the VN-300.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from builtin_interfaces.msg import Time
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from geometry_msgs.msg import TransformStamped
from hs_interfaces.msg import (
    ActuatorCommand,
    ActuatorState,
    PlantRun,
    PlantTruth,
    RadarSample,
    SeaTable,
    Vn300Sample,
)
from product_interfaces.msg import MpcState
from sensor_msgs.msg import JointState

from hydrosandbox.health import HealthLine
from hydrosandbox.plant import MAX_STATES, CommandMessage, Run, StateOut, StepRecord, Truth
from hydrosandbox.sea import Sea
from hydrosandbox.sensors.a121 import A121Model, A121Value
from hydrosandbox.sensors.element import Sample
from hydrosandbox.sensors.vn300 import Vn300Model, Vn300Value

__all__ = [
    "Timing",
    "actuator_state_msg",
    "command_msg",
    "command_of",
    "diagnostics_of",
    "joint_state_msg",
    "mpc_state_msg",
    "nanoseconds",
    "plant_run_msg",
    "record_of",
    "sample_msg",
    "sea_of",
    "seconds",
    "sensor_publication",
    "stamp",
    "tf_of",
    "truth_msg",
]

_NS_PER_S = 1_000_000_000
_HARDWARE_ID = "hs_plant"
_ANGLE = ".angle"

_HALF = math.sqrt(0.5)
_ENU_FROM_NED = (0.0, _HALF, _HALF, 0.0)
"""The quaternion (w, x, y, z) that turns NED axes into ENU axes: a half turn about the axis
(north + east) / sqrt(2). It changes north and east, and it turns down into up."""
_FRD_FROM_FLU = (0.0, 1.0, 0.0, 0.0)
"""The quaternion (w, x, y, z) that turns FLU axes into FRD axes: a half turn about forward."""


@dataclass(frozen=True)
class Timing:
    """The wall times of the steps of the node: the count of steps, the count of late steps, the
    sums of the wall time of `Plant.step` and of the publication of its record (s), and the
    largest wall time of one `Plant.step` and of one publication since the last `/diagnostics`
    of the node (s; NaN when no step was made since then)."""

    steps: int
    late_steps: int
    step_total_s: float
    publish_total_s: float
    worst_step_s: float = math.nan
    worst_publish_s: float = math.nan


def stamp(time_s: float) -> Time:
    """The stamp of the sim time `time_s` (s), in whole nanoseconds."""
    sec, nanosec = divmod(round(time_s * _NS_PER_S), _NS_PER_S)
    return Time(sec=sec, nanosec=nanosec)


def seconds(time: Time) -> float:
    """The time of a stamp in s."""
    return time.sec + time.nanosec / _NS_PER_S


def nanoseconds(time: Time) -> int:
    """The time of a stamp in whole nanoseconds."""
    return time.sec * _NS_PER_S + time.nanosec


def truth_msg(record: StepRecord) -> PlantTruth:
    """The true state of the record (world NED; body forward, starboard, down) and the command
    of the step that made it (`command_names`, `command_values`: rad or rev/s)."""
    truth = record.truth
    return PlantTruth(
        stamp=stamp(record.time_s), epoch=record.epoch, step=record.step,
        command_active=record.command_active, position_ned_m=truth.position_ned_m,
        quaternion_wxyz=truth.quaternion_wxyz, velocity_body_ms=truth.velocity_body_ms,
        rate_body_rads=truth.rate_body_rads, command_names=list(record.command),
        command_values=[float(v) for v in record.command.values()])


def actuator_state_msg(record: StepRecord) -> ActuatorState:
    """The angle (rad) of each joint and flap and the speed (rev/s) of each propeller."""
    return ActuatorState(stamp=stamp(record.time_s), epoch=record.epoch,
                         names=list(record.actuators),
                         values=[float(v) for v in record.actuators.values()])


def record_of(truth: PlantTruth, actuators: ActuatorState) -> StepRecord:
    """The record of one plant step from its `PlantTruth` and its `ActuatorState` (the M7
    stand-in). The record has no samples, no health lines and no notes; `time_s` is the time of
    the stamp; `command` comes from `command_names` and `command_values` of the truth. Two
    messages of different epochs or stamps, or a different count of names and values (of the
    actuator state or of the command): `ValueError`."""
    if truth.epoch != actuators.epoch:
        raise ValueError(f"record_of: the epoch of the truth ({truth.epoch}) is not the epoch of "
                         f"the actuator state ({actuators.epoch})")
    if nanoseconds(truth.stamp) != nanoseconds(actuators.stamp):
        raise ValueError(f"record_of: the stamp of the truth ({seconds(truth.stamp)} s) is not "
                         f"the stamp of the actuator state ({seconds(actuators.stamp)} s)")
    if len(truth.command_names) != len(truth.command_values):
        raise ValueError(f"record_of: the truth has {len(truth.command_names)} command names and "
                         f"{len(truth.command_values)} command values")
    return StepRecord(
        epoch=int(truth.epoch), step=int(truth.step), time_s=seconds(truth.stamp),
        truth=Truth(_three(truth.position_ned_m), _four(truth.quaternion_wxyz),
                    _three(truth.velocity_body_ms), _three(truth.rate_body_rads)),
        actuators=MappingProxyType(dict(zip(actuators.names,
                                            (float(v) for v in actuators.values), strict=True))),
        command=MappingProxyType(dict(zip(truth.command_names,
                                          (float(v) for v in truth.command_values), strict=True))),
        samples=(), health_lines=(), command_active=bool(truth.command_active), notes=())


def _three(values: Iterable[float]) -> tuple[float, float, float]:
    x, y, z = (float(v) for v in values)
    return x, y, z


def _four(values: Iterable[float]) -> tuple[float, float, float, float]:
    w, x, y, z = (float(v) for v in values)
    return w, x, y, z


def mpc_state_msg(state: StateOut) -> MpcState:
    """The `MpcState` of a state of the stand-in: `n_x` values of `x`, then zeros (float32)."""
    x = [*state.x, *(0.0,) * (MAX_STATES - len(state.x))]  # MpcState.x is float32[MAX_STATES]
    return MpcState(n_x=len(state.x), t_ns=state.t_ns, x=x)


def command_msg(command: CommandMessage) -> ActuatorCommand:
    """The `ActuatorCommand` of a command of the stand-in (the inverse of `command_of`)."""
    return ActuatorCommand(
        stamp=stamp(command.stamp_s), epoch=command.epoch, sequence=command.sequence,
        answers_step=command.answers_step, names=list(command.names),
        values=list(command.values))


def joint_state_msg(record: StepRecord) -> JointState:
    """The angle (rad) of each joint and flap, by the name of its thing. A propeller is not in
    it: its speed is on `/fcs/actuators/state`."""
    angles = [(name.removesuffix(_ANGLE), float(value))
              for name, value in record.actuators.items() if name.endswith(_ANGLE)]
    message = JointState(name=[name for name, _ in angles],
                         position=[value for _, value in angles])
    message.header.stamp = stamp(record.time_s)
    return message


def tf_of(record: StepRecord) -> TransformStamped:
    """The transform from `map` (ENU) to `base_link` (FLU) of the body origin of the record."""
    north, east, down = record.truth.position_ned_m
    w, x, y, z = _product(_product(_ENU_FROM_NED, record.truth.quaternion_wxyz), _FRD_FROM_FLU)
    message = TransformStamped()
    message.header.stamp = stamp(record.time_s)
    message.header.frame_id = "map"
    message.child_frame_id = "base_link"
    t = message.transform.translation
    t.x, t.y, t.z = float(east), float(north), -float(down)
    r = message.transform.rotation
    r.x, r.y, r.z, r.w = x, y, z, w
    return message


def _product(a: tuple[float, float, float, float], b: tuple[float, float, float, float]
             ) -> tuple[float, float, float, float]:
    """The Hamilton product of two quaternions (w, x, y, z)."""
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw)


def sample_msg(sample: Sample) -> RadarSample | Vn300Sample:
    """The message of one sample, stamped with its `t_sample_s`. A `Vn300Value` gives a
    `Vn300Sample`. An `A121Value`, or no value, gives a `RadarSample` (only a radar sample with
    the status INVALID has no value: the VN-300 always gives one). Another value: `TypeError`."""
    reason = sample.reason.name if sample.reason is not None else ""
    value = sample.value
    if isinstance(value, Vn300Value):
        return Vn300Sample(
            stamp=stamp(sample.t_sample_s), quaternion_xyzw=value.quaternion_xyzw,
            omega_rad=value.omega_rad, vel_ned_ms=value.vel_ned_ms, vel_body_ms=value.vel_body_ms,
            linear_accel_ned_ms2=value.linear_accel_ned_ms2,
            linear_accel_body_ms2=value.linear_accel_body_ms2, ins_status=value.ins_status,
            acceleration_valid=value.acceleration_valid,
            imu_accel_body_ms2=_optional(value.imu_accel_body_ms2),
            imu_gyro_rad=_optional(value.imu_gyro_rad),
            status=sample.status.value, reason=reason)
    if value is None:
        return RadarSample(stamp=stamp(sample.t_sample_s), distance_m=math.nan,
                           amplitude=math.nan, status=sample.status.value, saturated=False,
                           reason=reason, temperature_c=math.nan)
    if isinstance(value, A121Value):
        temperature = math.nan if value.temperature_c is None else value.temperature_c
        return RadarSample(stamp=stamp(sample.t_sample_s), distance_m=value.distance_m,
                           amplitude=value.amplitude, status=sample.status.value,
                           saturated=value.saturated, reason=reason, temperature_c=temperature)
    raise TypeError(f"sample_msg: the sample of {sample.sensor!r} has a value of type "
                    f"{type(value).__name__}; the plant node publishes A121 and VN-300 samples")


def _optional(vector: tuple[float, float, float] | None) -> list[float]:
    return [] if vector is None else [float(v) for v in vector]


def sensor_publication(model: object) -> tuple[type[RadarSample | Vn300Sample], float]:
    """The message type and the period (s) of the samples of a sensor model. A model that is not
    an `A121Model` or a `Vn300Model`: `TypeError`."""
    if isinstance(model, A121Model):
        return RadarSample, model.frame_period_s
    if isinstance(model, Vn300Model):
        return Vn300Sample, 1.0 / model.rate_hz
    raise TypeError(f"the sensor model {type(model).__name__} has no message; the plant node "
                    "publishes the samples of A121Model and Vn300Model")


def plant_run_msg(run: Run, run_file: Path, mode: str, realtime_factor: float, epoch: int,
                  paused: bool) -> PlantRun:
    """The identity of the run and the pause state (studio live design 7.1): the run file, the
    name and the shape and mechanism ids of the craft, the pacing, the epoch, the pause, each
    sensor of the suite with its period (`sensor_publication`), and the names of the commands
    of the plant in the order of the craft (the names that the gate of the core takes; not the
    controls of the controller table of the run), the mesh id of the solve, and the name and
    the half angle of the beam cone of each A121 model. A sensor model with no message:
    `TypeError`."""
    simulator = run.simulator
    craft = simulator.craft
    models = simulator.sensors.models if simulator.sensors is not None else ()
    radars = [model for model in models if isinstance(model, A121Model)]
    return PlantRun(
        run_file=str(run_file), craft_name=craft.name, shape_id=craft.ids.shape,
        mechanism_id=craft.ids.mechanism, mode=mode, realtime_factor=float(realtime_factor),
        dt_s=float(simulator.solve.dt_s), controller_period_s=float(run.controller_period_s),
        epoch=int(epoch), paused=bool(paused), sensor_names=[model.name for model in models],
        sensor_periods_s=[float(sensor_publication(model)[1]) for model in models],
        control_names=[control.name for control in craft.controls()],
        mesh_id=simulator.solve.mesh_id,
        radar_names=[model.name for model in radars],
        radar_half_angle_rad=[math.radians(model.footprint.half_angle_deg) for model in radars])


def command_of(message: ActuatorCommand) -> CommandMessage:
    """The command for the gate of the core from an `ActuatorCommand`."""
    return CommandMessage(
        stamp_s=seconds(message.stamp), epoch=int(message.epoch), sequence=int(message.sequence),
        answers_step=int(message.answers_step), names=tuple(message.names),
        values=tuple(float(v) for v in message.values))


def sea_of(message: SeaTable) -> Sea | None:
    """The sea of a `SeaTable` (`Sea.from_table`; `depth_m` NaN: deep water), or None (calm water)
    when the four arrays are empty. `Sea.from_table` refuses a table that is not valid
    (`InvalidDefinition`)."""
    arrays = (message.amplitude_m, message.omega_rads, message.toward_rad, message.phase_rad)
    if all(len(array) == 0 for array in arrays):
        return None
    depth = None if math.isnan(message.depth_m) else float(message.depth_m)
    return Sea.from_table(*(list(array) for array in arrays), depth_m=depth)


def diagnostics_of(record: StepRecord, late: bool, timing: Timing) -> DiagnosticArray:
    """The diagnostics of a record: one status for each health kind of its lines (ERROR for a
    fault kind, else WARN; the message is the texts of the lines), one for its notes (WARN when
    it has notes, else OK), and one "timing" (WARN when `late`: a step was late since the last
    report; the counts, the
    mean wall times, the sums in s with 9 decimals, so that a reader can make the mean of an
    interval from two messages, and the largest wall times since the last message, of
    `timing`)."""
    statuses = [_kind_status(lines) for lines in _by_kind(record.health_lines)]
    statuses.append(DiagnosticStatus(
        level=DiagnosticStatus.WARN if record.notes else DiagnosticStatus.OK,
        name="hs_plant: notes", message="; ".join(record.notes) or "no note",
        hardware_id=_HARDWARE_ID))
    statuses.append(DiagnosticStatus(
        level=DiagnosticStatus.WARN if late else DiagnosticStatus.OK, name="hs_plant: timing",
        message="a step was late since the last report" if late else "in time",
        hardware_id=_HARDWARE_ID,
        values=[KeyValue(key="steps", value=str(timing.steps)),
                KeyValue(key="late_steps", value=str(timing.late_steps)),
                KeyValue(key="mean_step_ms", value=_mean_ms(timing.step_total_s, timing.steps)),
                KeyValue(key="mean_publish_ms",
                         value=_mean_ms(timing.publish_total_s, timing.steps)),
                KeyValue(key="step_total_s", value=f"{timing.step_total_s:.9f}"),
                KeyValue(key="publish_total_s", value=f"{timing.publish_total_s:.9f}"),
                KeyValue(key="worst_step_ms", value=f"{1000.0 * timing.worst_step_s:.3f}"),
                KeyValue(key="worst_publish_ms",
                         value=f"{1000.0 * timing.worst_publish_s:.3f}")]))
    message = DiagnosticArray(status=statuses)
    message.header.stamp = stamp(record.time_s)
    return message


def _by_kind(lines: Iterable[HealthLine]) -> tuple[tuple[HealthLine, ...], ...]:
    """The lines in groups of one kind name, in the order of the first line of each kind."""
    groups: dict[str, list[HealthLine]] = {}
    for line in lines:
        groups.setdefault(line.kind.name, []).append(line)
    return tuple(tuple(group) for group in groups.values())


def _kind_status(lines: tuple[HealthLine, ...]) -> DiagnosticStatus:
    fault = any(line.kind.fault for line in lines)
    return DiagnosticStatus(
        level=DiagnosticStatus.ERROR if fault else DiagnosticStatus.WARN,
        name=f"hs_plant: {lines[0].kind.name}", message="; ".join(line.text for line in lines),
        hardware_id=_HARDWARE_ID)


def _mean_ms(total_s: float, count: int) -> str:
    return f"{1000.0 * total_s / count:.3f}" if count else "nan"
