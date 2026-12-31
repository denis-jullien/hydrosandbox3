"""The conversions of the nodes of `hs_plant` (ROS node design 5.2 to 5.4): from the records of
the plant core and from the run to messages, and from messages to the inputs of the core. Pure
functions: no node, no clock.

The loop topics keep the axes of the simulator: body forward, starboard, down and world NED.
Only `/tf` uses the axes of ROS (REP 103): the frame `map` is east, north, up (ENU) and the frame
`base_link` is forward, left, up (FLU).

The None values of the models go on the wire as the comments of the messages of `hs_interfaces`
tell: NaN for `RadarSample.temperature_c` and for the numbers of a radar sample with no value; an
empty array for a raw IMU vector of the VN-300.
"""

import math
from array import array
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from builtin_interfaces.msg import Time
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from geometry_msgs.msg import TransformStamped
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
    RadarSample,
    SeaTable,
    SurfaceSample,
    ViewFlow,
    ViewLoads,
    Vn300Sample,
)
from numpy.typing import NDArray
from sensor_msgs.msg import JointState

import hydrosandbox as hs
from hydrosandbox.health import HealthLine
from hydrosandbox.plant import CommandMessage, Failure, Run, StepRecord, load_of
from hydrosandbox.plant.fade import Fade
from hydrosandbox.sea import Sea
from hydrosandbox.sensors.a121 import A121Model, A121Value
from hydrosandbox.sensors.a212 import A212Model, A212Value
from hydrosandbox.sensors.element import Sample
from hydrosandbox.sensors.vn300 import Vn300Model, Vn300Value
from hydrosandbox.sim.engines import FlowFields

SampleMessage = RadarSample | SurfaceSample | Vn300Sample
"""The messages of the sensor topics."""

__all__ = [
    "FAULTED_NOTE",
    "SampleMessage",
    "Timing",
    "actuator_state_msg",
    "command_of",
    "diagnostics_of",
    "drive_state_msg",
    "hinge_loads_msg",
    "joint_state_msg",
    "part_loads_msg",
    "plant_run_msg",
    "plant_ventilation_msg",
    "sample_msg",
    "sea_of",
    "seconds",
    "sensor_publication",
    "stamp",
    "tf_of",
    "truth_msg",
    "view_flow_msg",
]

FAULTED_NOTE = "faulted"
"""The note that the core puts in each record of a plant that a fault stopped (`Plant`). A health
line of a fault kind does not say that: the plant can go on to step (a radar locked on the hull
echo)."""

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


def view_loads_msg(record: StepRecord, hull_lift_n: NDArray[np.float64],
                   hull_place: NDArray[np.float64]) -> ViewLoads:
    """The strip forces and the loads by frame of the record (live desk design 6.3); a record with
    none gives empty arrays. `hull_lift_n` (V,) and `hull_place` (V, 4): those of
    `HullWaves.take`."""
    force = record.strip_force_n
    values = array("f") if force is None else array("f", force.astype(np.float32).tobytes())
    pose = part = strip = np.empty((0, 12))
    cl = None
    if record.outputs is not None:
        loads = record.outputs.frame_loads()
        pose = np.concatenate((loads.rotation.reshape(-1, 9), loads.origin_m), axis=1)
        part, strip = loads.part_wrench, loads.strip_wrench
        cl = record.outputs.strip_cl
    lift, point, width = (array("f", a.astype(np.float32).tobytes()) for a in (
        hull_lift_n, hull_place[:, :3], hull_place[:, 3]))
    return ViewLoads(stamp=stamp(record.time_s), epoch=record.epoch, strip_force_n=values,
                     part_pose=array("d", pose.tobytes()),
                     part_wrench=array("f", part.astype(np.float32).tobytes()),
                     strip_wrench=array("f", strip.astype(np.float32).tobytes()),
                     strip_cl=array("f", b"" if cl is None else cl.astype(np.float32).tobytes()),
                     hull_lift_n=lift, hull_point_m=point, hull_width_m=width)


def _floats(values: NDArray[np.float64]) -> array[float]:
    return array("f", values.astype(np.float32).tobytes())


def view_flow_msg(flow: FlowFields, strip_part: NDArray[np.int64], time_s: float, epoch: int
                  ) -> ViewFlow:
    """The rings of the craft and of its wake (`hs_interfaces/ViewFlow`) of the step at `time_s` of
    `epoch`. `strip_part`: `Layout.strip_part`. Two rings side by side have two corners in common,
    so a node is in the message one time."""
    message = ViewFlow(stamp=stamp(time_s), epoch=epoch, ring_gamma=_floats(flow.gamma),
                       ring_corners=_floats(flow.corners), wake_gamma=_floats(flow.wake_gamma))
    if len(flow.wake_gamma) == 0:
        return message
    # the place of each node in a row of (first corners, second corners): the first corner of each
    # strip, and after the last strip of a part its second corner
    strips = len(strip_part)
    ends = np.append(np.flatnonzero(np.diff(strip_part)), strips - 1) + 1
    nodes = np.insert(np.arange(strips), ends, strips + ends - 1)
    corners = flow.wake_corners
    front = np.concatenate((corners[:, :, 0], corners[:, :, 1]), axis=1)[:, nodes]
    back = np.concatenate((corners[-1, :, 3], corners[-1, :, 2]))[nodes]
    message.wake_nodes = _floats(np.concatenate((front, back[None])))
    return message


def plant_ventilation_msg(record: StepRecord, *, on: bool, units: Sequence[str],
                          sides: Sequence[tuple[str, str]], strip_unit: NDArray[np.int64]
                          ) -> PlantVentilation:
    """The ventilation of the record (near-surface and tip ventilation design 5.2). `on`,
    `units`, `sides` and `strip_unit` are those of the plant (`Plant.ventilation_on`,
    `air_units`, `air_sides`, `strip_unit`). Each array of the units has the order of `units`. A
    record with no ventilation (step 0, a fault) and a record of a stopped plant (`FAULTED_NOTE`;
    it can keep the values of the step before) give zeros, "" and false."""
    faulted = FAULTED_NOTE in record.notes
    found = [None if faulted else record.ventilation.get(name) for name in units]
    since = {} if faulted else record.air_since_s
    return PlantVentilation(
        stamp=stamp(record.time_s), epoch=record.epoch, on=on, units=list(units),
        upper_side=[upper for upper, _ in sides], lower_side=[lower for _, lower in sides],
        air=[0.0 if unit is None else float(unit.air) for unit in found],
        reach=[0.0 if unit is None else float(unit.reach) for unit in found],
        start_ratio=[0.0 if unit is None else float(unit.start_ratio) for unit in found],
        stay_ratio=[0.0 if unit is None else float(unit.stay_ratio) for unit in found],
        path=["" if unit is None or unit.path is None else unit.path for unit in found],
        by_user=[unit is not None and bool(unit.by_user) for unit in found],
        air_age_s=[float(record.time_s - since.get(name, record.time_s)) for name in units],
        strip_unit=strip_unit.tolist())


def plant_failures_msg(record: StepRecord, modes: Mapping[str, Sequence[str]],
                       active: Sequence[Failure]) -> PlantFailures:
    """What can fail (`Plant.failure_modes`) and the failures of now (`Plant.failures`: also one
    that acts from the next step), with the time and the epoch of `record`."""
    return PlantFailures(
        stamp=stamp(record.time_s), epoch=record.epoch, names=list(modes),
        modes=[" ".join(words) for words in modes.values()],
        active_names=[failure.name for failure in active],
        active_modes=[failure.mode for failure in active])


def actuator_state_msg(record: StepRecord) -> ActuatorState:
    """The angle (rad) of each joint and flap and the speed (rev/s) of each propeller."""
    return ActuatorState(stamp=stamp(record.time_s), epoch=record.epoch,
                         names=list(record.actuators),
                         values=[float(v) for v in record.actuators.values()])


def drive_state_msg(record: StepRecord) -> DriveState:
    """The signals of the drive of the step (`StepRecord.drive`), in the order of the record. The
    stamp and the epoch are those of `truth_msg` of the same record."""
    return DriveState(stamp=stamp(record.time_s), epoch=record.epoch,
                      names=list(record.drive),
                      values=[float(v) for v in record.drive.values()])


def hinge_loads_msg(record: StepRecord, craft: hs.Craft) -> HingeLoads:
    """The load of each joint, flap and moving panel of `craft` about its axis in the step of the
    record, in the order of the things (`hs_interfaces/HingeLoads`). A record with no step gives
    empty arrays."""
    message = HingeLoads(stamp=stamp(record.time_s), epoch=record.epoch)
    out = record.outputs
    if out is None:
        return message
    things = [t for t in craft.things() if not isinstance(t, hs.Propeller)]
    load = [load_of(t, out) for t in things]
    message.names = [t.name for t in things]
    message.load_nm = [math.nan if v is None else v for v in load]
    message.lattice_nm = [math.nan if isinstance(t, hs.Joint) else out.flap_load_of(t).lattice_nm
                          for t in things]
    return message


def part_loads_msg(record: StepRecord, craft: hs.Craft) -> PartLoads:
    """The force of each lifting part of `craft` in body axes in the step of the record
    (`hs_interfaces/PartLoads`). A record with no step gives empty arrays."""
    message = PartLoads(stamp=stamp(record.time_s), epoch=record.epoch)
    if record.outputs is None:
        return message
    loads = [record.outputs.loads.of(part) for part in craft.lifting_parts()]
    force = np.array([p.wrench_body[:3] + p.viscous_wrench_body[:3] for p in loads])
    message.names = [p.part.name for p in loads]
    message.force_x_n, message.force_y_n, message.force_z_n = force.T.tolist()
    return message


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


def sample_msg(sample: Sample, kind: type[SampleMessage]) -> SampleMessage:
    """The message of one sample, stamped with its `t_sample_s`, of the type `kind` that the
    topic of its sensor has (`sensor_publication`). A sample with no value (a radar: INVALID, and
    ACQUIRING of an A212) has NaN in its numbers. A value of another sensor than `kind`:
    `TypeError`."""
    reason = sample.reason.name if sample.reason is not None else ""
    value, status = sample.value, sample.status.value
    if kind is Vn300Sample and isinstance(value, Vn300Value):
        return Vn300Sample(
            stamp=stamp(sample.t_sample_s), quaternion_xyzw=value.quaternion_xyzw,
            omega_rad=value.omega_rad, vel_ned_ms=value.vel_ned_ms, vel_body_ms=value.vel_body_ms,
            linear_accel_ned_ms2=value.linear_accel_ned_ms2,
            linear_accel_body_ms2=value.linear_accel_body_ms2, ins_status=value.ins_status,
            acceleration_valid=value.acceleration_valid,
            imu_accel_body_ms2=_optional(value.imu_accel_body_ms2),
            imu_gyro_rad=_optional(value.imu_gyro_rad), status=status, reason=reason)
    if kind is SurfaceSample and (value is None or isinstance(value, A212Value)):
        value = value or A212Value(math.nan, math.nan, math.nan, math.nan)
        return SurfaceSample(
            stamp=stamp(sample.t_sample_s), range_m=value.range_m,
            normal_along=value.normal_along, normal_across=value.normal_across,
            closing_ms=value.closing_ms, status=status, reason=reason)
    if kind is RadarSample and (value is None or isinstance(value, A121Value)):
        value = value or A121Value(math.nan, math.nan, False)
        temperature = math.nan if value.temperature_c is None else value.temperature_c
        return RadarSample(stamp=stamp(sample.t_sample_s), distance_m=value.distance_m,
                           amplitude=value.amplitude, status=status,
                           saturated=value.saturated, reason=reason, temperature_c=temperature)
    raise TypeError(f"sample_msg: the sample of {sample.sensor!r} has a value of type "
                    f"{type(value).__name__}, which is not a value of {kind.__name__}")


def _optional(vector: tuple[float, float, float] | None) -> list[float]:
    return [] if vector is None else [float(v) for v in vector]


def sensor_publication(model: object) -> tuple[type[SampleMessage], float]:
    """The message type and the period (s) of the samples of a sensor model. A model that is not
    an `A121Model`, an `A212Model` or a `Vn300Model`: `TypeError`."""
    if isinstance(model, A121Model):
        return RadarSample, model.frame_period_s
    if isinstance(model, A212Model):
        return SurfaceSample, model.frame_period_s
    if isinstance(model, Vn300Model):
        return Vn300Sample, 1.0 / model.rate_hz
    raise TypeError(f"the sensor model {type(model).__name__} has no message; the plant node "
                    "publishes the samples of A121Model, A212Model and Vn300Model")


def plant_run_msg(run: Run, run_file: Path, mode: str, realtime_factor: float, epoch: int,
                  paused: bool) -> PlantRun:
    """The identity of the run and the pause state (studio live design 7.1): the run file, the
    name and the shape and mechanism ids of the craft, the pacing, the epoch, the pause, each
    sensor of the suite with its period (`sensor_publication`), and the names of the commands
    of the plant in the order of the craft (the names that the gate of the core takes), the
    mesh id and the water density of the solve, and the name and the half angle of the beam
    cone of each A121 model. A sensor model with no message: `TypeError`."""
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
        mesh_id=simulator.solve.mesh_id, density_kgm3=float(simulator.solve.density_kgm3),
        radar_names=[model.name for model in radars],
        radar_half_angle_rad=[math.radians(model.footprint.half_angle_deg) for model in radars])


def command_of(message: ActuatorCommand) -> CommandMessage:
    """The command for the gate of the core from an `ActuatorCommand`."""
    return CommandMessage(
        stamp_s=seconds(message.stamp), epoch=int(message.epoch),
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


def sea_table_msg(sea: Sea | None) -> SeaTable:
    """The `SeaTable` of a sea (the inverse of `sea_of`); None gives empty arrays."""
    if sea is None:
        return SeaTable(depth_m=math.nan)
    return SeaTable(
        amplitude_m=sea.amplitude_m.tolist(), omega_rads=sea.omega_rads.tolist(),
        toward_rad=sea.toward_rad.tolist(), phase_rad=sea.phase_rad.tolist(),
        depth_m=math.nan if sea.depth_m is None else float(sea.depth_m))


def plant_sea_msg(fade: Fade, time_s: float, epoch: int) -> PlantSea:
    """The sea of the plant and its fade (live desk design 7.4) at the sim time `time_s`."""
    return PlantSea(
        stamp=stamp(time_s), epoch=int(epoch), before=sea_table_msg(fade.old),
        after=sea_table_msg(fade.new), fade_start_s=float(fade.start_s),
        fade_length_s=float(fade.length_s))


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
