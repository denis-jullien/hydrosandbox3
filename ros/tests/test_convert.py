"""The conversions of the plant node (`hs_plant.convert`): the time stamps, the axes of `/tf`,
the command, the sea, the samples, the diagnostics and the identity of the run. No node and no
router: pure functions. The test of the identity of the run uses the typed MiniPOC run of
`ros_minipoc.py` (its simulator and trim are made on the GPU, some seconds)."""

import dataclasses
import functools
import math
import os
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pytest
from builtin_interfaces.msg import Time
from diagnostic_msgs.msg import DiagnosticStatus
from hs_interfaces.msg import ActuatorCommand, RadarSample, SeaTable, SurfaceSample, Vn300Sample
from hs_plant.convert import (
    Timing,
    actuator_state_msg,
    command_of,
    diagnostics_of,
    drive_state_msg,
    joint_state_msg,
    plant_run_msg,
    plant_ventilation_msg,
    sample_msg,
    sea_of,
    seconds,
    sensor_publication,
    stamp,
    tf_of,
    truth_msg,
)
from ros_minipoc import TEST_PERIOD_S, a121, made, run, trim_command

import hydrosandbox as hs
from hydrosandbox.health import Kind
from hydrosandbox.plant import CommandMessage, StepRecord, Truth, load_run
from hydrosandbox.sensors.a121 import A121Value
from hydrosandbox.sensors.a212 import A212Value
from hydrosandbox.sensors.element import Sample, Status
from hydrosandbox.sensors.vn300 import Vn300Value
from hydrosandbox.sim.ventilation import UnitAir

S = math.sqrt(0.5)


def _record(*, position=(0.0, 0.0, 0.0), quaternion=(1.0, 0.0, 0.0, 0.0), health=(),
            notes=(), step=7, time_s=0.035) -> StepRecord:
    return StepRecord(
        epoch=2, step=step, time_s=time_s,
        truth=Truth(position, quaternion, (6.0, 0.1, -0.2), (0.01, 0.02, 0.03)),
        actuators=MappingProxyType({"flap_port.angle": 0.05, "prop_port.speed": 40.0}),
        # The command differs from the actuator state, and is not in the order of the names.
        command=MappingProxyType({"prop_port_cmd": 41.5, "flap_port_cmd": 0.07}),
        drive=MappingProxyType({}),
        samples=(), health_lines=health, command_active=True, notes=notes)


def test_drive_state_msg_keeps_the_order_the_bits_the_epoch_and_the_stamp():
    signals = {"p_pump": 2.1e7, "load.flap_port": -3.5, "q_pump": 1.0e-4 / 3.0, "shaft_power": 0.0}
    record = dataclasses.replace(_record(), drive=MappingProxyType(signals))
    message = drive_state_msg(record)
    assert (message.stamp.sec, message.stamp.nanosec) == (0, 35_000_000)
    assert message.epoch == 2
    assert list(message.names) == list(signals)  # the order of the record, not sorted
    assert [v.hex() for v in message.values] == [v.hex() for v in signals.values()]
    other = drive_state_msg(dataclasses.replace(record, time_s=1.25, epoch=5))
    assert (other.stamp.sec, other.stamp.nanosec, other.epoch) == (1, 250_000_000, 5)
    assert drive_state_msg(_record()).names == []  # no drive: no signal


def _yaw(deg: float) -> tuple[float, float, float, float]:
    """The quaternion (w, x, y, z) of a turn of `deg` about the z axis."""
    half = math.radians(deg) / 2.0
    return (math.cos(half), 0.0, 0.0, math.sin(half))


def _xyzw(rotation) -> np.ndarray:
    return np.array([rotation.x, rotation.y, rotation.z, rotation.w])


def _turn(q_wxyz, v) -> np.ndarray:
    """The vector `v` turned by the unit quaternion (w, x, y, z)."""
    w, x, y, z = q_wxyz
    m = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
    ])
    return m @ np.asarray(v, dtype=float)


def test_stamp_is_whole_nanoseconds_and_seconds_gives_the_time_back():
    assert (stamp(1.5).sec, stamp(1.5).nanosec) == (1, 500_000_000)
    assert (stamp(0.005).sec, stamp(0.005).nanosec) == (0, 5_000_000)
    assert (stamp(0.9999999999).sec, stamp(0.9999999999).nanosec) == (1, 0)
    assert seconds(Time(sec=2, nanosec=250_000_000)) == 2.25
    assert abs(seconds(stamp(12.345)) - 12.345) < 1e-12


@pytest.mark.parametrize(("ned", "enu"), [
    ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),   # north 1 m: map y = 1
    ((0.0, 1.0, 0.0), (1.0, 0.0, 0.0)),   # east 1 m: map x = 1
    ((0.0, 0.0, 1.0), (0.0, 0.0, -1.0)),  # down 1 m: map z = -1
])
def test_tf_position_is_ned_to_enu(ned, enu):
    tf = tf_of(_record(position=ned))
    t = tf.transform.translation
    assert (t.x, t.y, t.z) == enu
    assert (tf.header.frame_id, tf.child_frame_id) == ("map", "base_link")
    assert (tf.header.stamp.sec, tf.header.stamp.nanosec) == (0, 35_000_000)


@pytest.mark.parametrize(("ned_yaw_deg", "enu_yaw_deg"), [
    # Heading east (yaw +90 deg in NED): forward is map x (east), left is map y (north): the
    # rotation of /tf is the identity (yaw 0 deg in ENU).
    (90.0, 0.0),
    # Heading north (yaw 0 deg in NED): forward is map y, left is map -x: yaw +90 deg in ENU.
    (0.0, 90.0),
    # Heading west (yaw -90 deg in NED): forward is map -x: yaw 180 deg in ENU.
    (-90.0, 180.0),
])
def test_tf_rotation_of_three_headings(ned_yaw_deg, enu_yaw_deg):
    got = _xyzw(tf_of(_record(quaternion=_yaw(ned_yaw_deg))).transform.rotation)
    w, x, y, z = _yaw(enu_yaw_deg)
    want = np.array([x, y, z, w])
    assert min(np.abs(got - want).max(), np.abs(got + want).max()) < 1e-12


def test_tf_rotation_turns_flu_axes_as_the_attitude_turns_frd_axes():
    rng = np.random.default_rng(3)  # any attitude; the seed has no meaning
    q = rng.normal(size=4)
    q /= np.linalg.norm(q)
    got = _xyzw(tf_of(_record(quaternion=tuple(q))).transform.rotation)
    enu_flu = (got[3], got[0], got[1], got[2])
    for v_flu in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)):
        v_frd = (v_flu[0], -v_flu[1], -v_flu[2])
        n, e, d = _turn(q, v_frd)
        assert np.allclose(_turn(enu_flu, v_flu), (e, n, -d), atol=1e-12)


def test_the_round_trip_of_a_command():
    msg = ActuatorCommand(stamp=Time(sec=1, nanosec=500_000_000), epoch=3,
                          answers_step=40, names=["flap_port_cmd", "prop_port_cmd"],
                          values=[0.05, 40.0])
    assert command_of(msg) == CommandMessage(1.5, 3, 40, ("flap_port_cmd", "prop_port_cmd"),
                                             (0.05, 40.0))


def test_the_command_of_a_record_goes_through_the_truth_with_its_names_values_and_order():
    # Controller design 6.1 item 3: `PlantTruth.command_names` and `command_values`.
    record = _record()
    truth = truth_msg(record)
    assert (list(truth.command_names), list(truth.command_values)) == (
        ["prop_port_cmd", "flap_port_cmd"], [41.5, 0.07])


def test_sea_of_empty_arrays_is_none_and_a_table_is_a_sea():
    assert sea_of(SeaTable(depth_m=math.nan)) is None
    table = SeaTable(amplitude_m=[0.1, 0.05], omega_rads=[3.0, 2.0], toward_rad=[0.0, 1.0],
                     phase_rad=[0.0, 0.5], depth_m=math.nan)
    sea = sea_of(table)
    assert sea == hs.Sea.from_table([0.1, 0.05], [3.0, 2.0], [0.0, 1.0], [0.0, 0.5])
    assert sea is not None and sea.depth_m is None
    deep = sea_of(SeaTable(amplitude_m=[0.1], omega_rads=[3.0], toward_rad=[0.0],
                           phase_rad=[0.0], depth_m=20.0))
    assert deep is not None and deep.depth_m == 20.0


def test_a_radar_sample_keeps_its_status_code_and_reason():
    coasting = Kind("radar_coasting")
    msg = sample_msg(Sample("radar_port", 0.1234, 0.125, A121Value(0.26, 0.0, False),
                            Status.COASTING, coasting), RadarSample)
    assert isinstance(msg, RadarSample)
    assert (msg.status, msg.reason) == (Status.COASTING.value, "radar_coasting")
    assert (msg.distance_m, msg.amplitude, msg.saturated) == (0.26, 0.0, False)
    assert math.isnan(msg.temperature_c)
    assert (msg.stamp.sec, msg.stamp.nanosec) == (0, 123_400_000)
    invalid = sample_msg(Sample("radar_port", 0.2, 0.2, None, Status.INVALID, Kind("no_echo")),
                         RadarSample)
    assert isinstance(invalid, RadarSample)
    assert (invalid.status, invalid.reason, invalid.saturated) == (4, "no_echo", False)
    assert math.isnan(invalid.distance_m) and math.isnan(invalid.amplitude)
    good = sample_msg(Sample("radar_port", 0.2, 0.2, A121Value(0.3, 1.0, True, 25.0),
                             Status.MEASURED), RadarSample)
    assert isinstance(good, RadarSample)
    assert (good.status, good.reason, good.saturated, good.temperature_c) == (0, "", True, 25.0)


def test_a_surface_sample_has_the_value_of_an_a212_and_nan_with_none():
    msg = sample_msg(Sample("radar", 0.1, 0.105, A212Value(1.1, 0.02, -0.01, 0.3),
                            Status.MEASURED), SurfaceSample)
    assert isinstance(msg, SurfaceSample)
    assert (msg.range_m, msg.normal_along, msg.normal_across, msg.closing_ms) == (
        1.1, 0.02, -0.01, 0.3)
    assert (msg.stamp.nanosec, msg.status, msg.reason) == (100_000_000, 0, "")
    none = sample_msg(Sample("radar", 0.1, 0.105, None, Status.ACQUIRING,
                             Kind("radar_acquiring")), SurfaceSample)
    assert isinstance(none, SurfaceSample)
    assert (none.status, none.reason) == (2, "radar_acquiring")
    assert all(math.isnan(v) for v in (none.range_m, none.normal_along, none.normal_across,
                                       none.closing_ms))


def test_a_value_of_another_sensor_is_refused():
    with pytest.raises(TypeError, match="A121Value"):
        sample_msg(Sample("radar", 0.1, 0.1, A121Value(1.0, 1.0, False), Status.MEASURED),
                   SurfaceSample)


def test_an_a212_goes_out_as_surface_samples_at_its_frame_rate():
    model = hs.A212Model("radar", "radar", frame_period_s=0.01, frame_measure_s=0.009,
                         range_noise_m=0.002, closing_noise_ms=0.05, slope_spread=0.09,
                         slope_floor=0.02, slope_noise_across=0.02, min_m=0.3, max_m=2.4,
                         max_angle_deg=30.0)
    assert sensor_publication(model) == (SurfaceSample, 0.01)


def test_a_vn300_sample_keeps_the_order_of_its_fields():
    value = Vn300Value((0.1, 0.2, 0.3, 0.9), (1.0, 2.0, 3.0), (4.0, 5.0, 6.0), (7.0, 8.0, 9.0),
                       (0.1, 0.2, 0.3), (0.4, 0.5, 0.6), 2, True)
    msg = sample_msg(Sample("imu", 0.0025, 0.0025, value, Status.OK), Vn300Sample)
    assert isinstance(msg, Vn300Sample)
    assert list(msg.quaternion_xyzw) == [0.1, 0.2, 0.3, 0.9]  # scalar last, as the value
    assert list(msg.omega_rad) == [1.0, 2.0, 3.0]
    assert list(msg.vel_body_ms) == [7.0, 8.0, 9.0]
    assert (msg.ins_status, msg.acceleration_valid, msg.status, msg.reason) == (2, True, 3, "")
    assert list(msg.imu_accel_body_ms2) == [] and list(msg.imu_gyro_rad) == []  # None
    raw = Vn300Value(value.quaternion_xyzw, value.omega_rad, value.vel_ned_ms, value.vel_body_ms,
                     value.linear_accel_ned_ms2, value.linear_accel_body_ms2, 2, True,
                     (0.0, 0.0, -9.8), (0.1, 0.0, 0.0))
    with_raw = sample_msg(Sample("imu", 0.0025, 0.0025, raw, Status.OK), Vn300Sample)
    assert isinstance(with_raw, Vn300Sample)
    assert list(with_raw.imu_accel_body_ms2) == [0.0, 0.0, -9.8]
    assert list(with_raw.imu_gyro_rad) == [0.1, 0.0, 0.0]


def test_truth_and_actuator_state_carry_the_record():
    record = _record(position=(1.0, 2.0, -0.5), quaternion=(1.0, 0.0, 0.0, 0.0))
    truth = truth_msg(record)
    assert (truth.epoch, truth.step, truth.command_active) == (2, 7, True)
    assert list(truth.position_ned_m) == [1.0, 2.0, -0.5]
    assert list(truth.quaternion_wxyz) == [1.0, 0.0, 0.0, 0.0]  # scalar first
    assert list(truth.velocity_body_ms) == [6.0, 0.1, -0.2]
    assert list(truth.rate_body_rads) == [0.01, 0.02, 0.03]
    assert (truth.stamp.sec, truth.stamp.nanosec) == (0, 35_000_000)
    state = actuator_state_msg(record)
    assert (state.epoch, list(state.names), list(state.values)) == (
        2, ["flap_port.angle", "prop_port.speed"], [0.05, 40.0])
    assert state.stamp == truth.stamp  # a controller pairs the two by epoch and stamp
    joints = joint_state_msg(record)
    assert (list(joints.name), list(joints.position)) == (["flap_port"], [0.05])


def test_plant_ventilation_has_the_units_in_order_and_zeros_with_no_record_of_them():
    units = ("strut", "half")
    sides = (("starboard", "port"), ("up", "down"))
    strip_unit = np.array([1, 0, 0])
    air = {"strut": UnitAir(air=-0.5, load=-0.7, start_ratio=0.6, stay_ratio=3.0, path="surface",
                            reach=0.0, by_user=True),
           "half": UnitAir(air=0.0, load=0.4, start_ratio=1.25, stay_ratio=2.0, path=None,
                           reach=math.inf, by_user=False)}
    record = dataclasses.replace(_record(time_s=2.0), ventilation=air,
                                 air_since_s={"strut": 1.5})
    message = plant_ventilation_msg(record, on=True, units=units, sides=sides,
                                    strip_unit=strip_unit)
    assert (message.stamp, message.epoch, message.on) == (stamp(2.0), 2, True)
    assert list(message.units) == ["strut", "half"]
    assert list(message.upper_side) == ["starboard", "up"]
    assert list(message.lower_side) == ["port", "down"]
    assert list(message.air) == [-0.5, 0.0]
    assert list(message.reach) == [0.0, math.inf]
    assert list(message.start_ratio) == pytest.approx([0.6, 1.25])
    assert list(message.stay_ratio) == [3.0, 2.0]
    assert list(message.path) == ["surface", ""]
    assert list(message.by_user) == [True, False]
    assert list(message.air_age_s) == [0.5, 0.0]
    assert list(message.strip_unit) == [1, 0, 0]
    # Step 0 and a fault: the record has no ventilation, the message still has each unit.
    empty = plant_ventilation_msg(_record(), on=True, units=units, sides=sides,
                                  strip_unit=strip_unit)
    assert list(empty.units) == ["strut", "half"] and list(empty.strip_unit) == [1, 0, 0]
    assert [list(v) for v in (empty.air, empty.reach, empty.start_ratio, empty.stay_ratio,
                              empty.air_age_s)] == [[0.0, 0.0]] * 5
    assert list(empty.path) == ["", ""] and list(empty.by_user) == [False, False]
    # A plant that an error of its drive stopped keeps the values of the step before in its
    # record: the message has the zeros.
    faulted = plant_ventilation_msg(dataclasses.replace(record, notes=("faulted",)), on=True,
                                    units=units, sides=sides, strip_unit=strip_unit)
    assert faulted == plant_ventilation_msg(_record(time_s=2.0), on=True, units=units,
                                            sides=sides, strip_unit=strip_unit)
    off = plant_ventilation_msg(_record(), on=False, units=(), sides=(),
                                strip_unit=np.zeros(0, dtype=np.int64))
    assert not off.on and list(off.units) == [] == list(off.strip_unit) == list(off.air)


def test_diagnostics_have_one_status_per_health_kind_one_for_the_notes_and_the_timing():
    limited, failed = Kind("command_limited"), Kind("step_failed", fault=True)
    record = _record(health=(limited.line("flap clipped"), limited.line("rake clipped"),
                             failed.line("no step")), notes=("command stale",))
    timing = Timing(steps=10, late_steps=2, step_total_s=0.030, publish_total_s=0.002,
                    worst_step_s=0.0045, worst_publish_s=0.00025)
    array = diagnostics_of(record, True, timing)
    by_name = {status.name: status for status in array.status}
    assert set(by_name) == {"hs_plant: command_limited", "hs_plant: step_failed",
                            "hs_plant: notes", "hs_plant: timing"}
    assert by_name["hs_plant: command_limited"].level == DiagnosticStatus.WARN
    assert by_name["hs_plant: command_limited"].message == "flap clipped; rake clipped"
    assert by_name["hs_plant: step_failed"].level == DiagnosticStatus.ERROR
    assert by_name["hs_plant: notes"].level == DiagnosticStatus.WARN
    assert by_name["hs_plant: notes"].message == "command stale"
    timing_status = by_name["hs_plant: timing"]
    assert timing_status.level == DiagnosticStatus.WARN  # a step was late since the last report
    assert timing_status.message == "a step was late since the last report"
    values = {kv.key: kv.value for kv in timing_status.values}
    assert values == {"steps": "10", "late_steps": "2", "mean_step_ms": "3.000",
                      "mean_publish_ms": "0.200", "step_total_s": "0.030000000",
                      "publish_total_s": "0.002000000", "worst_step_ms": "4.500",
                      "worst_publish_ms": "0.250"}
    calm = diagnostics_of(_record(), False, Timing(0, 0, 0.0, 0.0))
    calm_timing = {kv.key: kv.value for status in calm.status for kv in status.values
                   if status.name == "hs_plant: timing"}
    assert (calm_timing["mean_step_ms"], calm_timing["worst_step_ms"]) == ("nan", "nan")
    levels = {status.name: status.level for status in calm.status}
    assert levels == {"hs_plant: notes": DiagnosticStatus.OK,
                      "hs_plant: timing": DiagnosticStatus.OK}


def test_plant_run_msg_has_the_ids_and_the_names():
    given = run()
    craft = given.simulator.craft
    message = plant_run_msg(given, Path("/runs/run_minipoc.py"), "lockstep", 2.0, 3, True)
    assert message.run_file == "/runs/run_minipoc.py"
    assert message.craft_name == craft.name
    assert (message.shape_id, message.mechanism_id) == (craft.ids.shape, craft.ids.mechanism)
    assert len(message.shape_id) == 16 and len(message.mechanism_id) == 16
    assert (message.mode, message.realtime_factor) == ("lockstep", 2.0)
    assert (message.dt_s, message.controller_period_s) == (given.simulator.solve.dt_s,
                                                           TEST_PERIOD_S)
    assert (message.epoch, message.paused) == (3, True)
    # The sensors of the suite with the periods of `sensor_publication`: A121 380 Hz, VN-300
    # 400 Hz.
    assert list(message.sensor_names) == ["radar_port", "imu"]
    assert list(message.sensor_periods_s) == [1.0 / 380.0, 1.0 / 400.0]
    # The names that the plant takes as commands, in the order of the craft.
    assert tuple(message.control_names) == trim_command()[0]


def _run_with(sensors):
    """A `Run` of the typed MiniPOC of `made()` with the sensor suite `sensors` (None: no suite)."""
    sim, _ = made()
    built = hs.build(sim.craft, hs.mesh(sim.craft, sim.solve), sim.solve, sensors=sensors)
    return dataclasses.replace(run(), simulator=built)


def _run_message(given):
    return plant_run_msg(given, Path("/runs/run_x.py"), "lockstep", 1.0, 0, False)


@functools.cache
def _two_radars():
    """A run with two A121 on `radar_port` with other half angles, in the order (b, a): a wrong
    pairing or a wrong order of the names and the angles fails the test."""
    def radar(name, half_angle_deg):
        return dataclasses.replace(a121("radar_port"), name=name,
                                   footprint=hs.Footprint(half_angle_deg=half_angle_deg))
    suite = hs.SensorSuite((radar("b", 20.0), hs.Vn300Model("imu", "imu"), radar("a", 31.0)),
                           seed=1)
    return _run_with(suite)


def test_plant_run_has_the_mesh_id_of_the_solve():
    given = run()
    message = _run_message(given)
    assert message.mesh_id == given.simulator.solve.mesh_id
    assert message.mesh_id != ""


def test_plant_run_has_the_radar_half_angles_in_suite_order():
    message = _run_message(_two_radars())
    # The VN-300 between the radars is not a radar; the order is the order of the suite.
    assert list(message.radar_names) == ["b", "a"]
    assert list(message.radar_half_angle_rad) == [math.radians(20.0), math.radians(31.0)]


def test_plant_run_has_no_radar_when_the_run_has_no_a121():
    message = _run_message(_run_with(None))
    assert list(message.radar_names) == [] and list(message.radar_half_angle_rad) == []


@pytest.mark.skipif(
    "HS_STORE_SIFLY" not in os.environ,
    reason="needs HS_STORE_SIFLY: the folder of a store with the kept drag tables of the SiFly")
def test_plant_run_of_the_sifly_run_file_has_its_two_radars(monkeypatch):
    monkeypatch.setenv("HS_STORE", os.environ["HS_STORE_SIFLY"])
    given = load_run(Path(__file__).resolve().parents[2] / "vessels" / "sifly" / "plant.py")
    suite = given.simulator.sensors
    assert suite is not None
    models = [m for m in suite.models if isinstance(m, hs.A121Model)]
    message = _run_message(given)
    assert list(message.radar_names) == ["a121_left", "a121_right"]
    assert list(message.radar_half_angle_rad) == [math.radians(m.footprint.half_angle_deg)
                                                  for m in models]
    assert message.mesh_id == given.simulator.solve.mesh_id
