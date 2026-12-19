# ros/tests/test_messages.py
"""The fields of the messages of `hs_interfaces` and of the two firmware messages that the loop
uses. Run with `pixi run -e ros test-ros` (it builds the packages first)."""

import dataclasses

import pytest
from hs_interfaces.msg import (
    ActuatorCommand,
    ActuatorState,
    PlantRun,
    PlantTruth,
    RadarSample,
    SeaTable,
    TrackingSetpoint,
    Vn300Sample,
)
from hs_interfaces.srv import Step
from product_interfaces.msg import MpcSetpoint, MpcState

from hydrosandbox.sensors.a121 import A121Value
from hydrosandbox.sensors.vn300 import Vn300Value

TIME = "builtin_interfaces/Time"
VEC3 = "double[3]"
OPTIONAL_VEC3 = "sequence<double, 3>"  # empty: the value is None

EXPECTED = {
    ActuatorCommand: {
        "stamp": TIME, "epoch": "uint32", "sequence": "uint32", "answers_step": "int64",
        "names": "sequence<string>", "values": "sequence<double>",
    },
    ActuatorState: {
        "stamp": TIME, "epoch": "uint32", "names": "sequence<string>",
        "values": "sequence<double>",
    },
    RadarSample: {
        "stamp": TIME, "distance_m": "double", "amplitude": "double", "status": "uint8",
        "saturated": "boolean", "reason": "string", "temperature_c": "double",
    },
    Vn300Sample: {
        "stamp": TIME, "quaternion_xyzw": "double[4]", "omega_rad": VEC3, "vel_ned_ms": VEC3,
        "vel_body_ms": VEC3, "linear_accel_ned_ms2": VEC3, "linear_accel_body_ms2": VEC3,
        "ins_status": "uint16", "acceleration_valid": "boolean",
        "imu_accel_body_ms2": OPTIONAL_VEC3, "imu_gyro_rad": OPTIONAL_VEC3,
        "status": "uint8", "reason": "string",
    },
    PlantTruth: {
        "stamp": TIME, "epoch": "uint32", "step": "uint64", "command_active": "boolean",
        "position_ned_m": VEC3, "quaternion_wxyz": "double[4]", "velocity_body_ms": VEC3,
        "rate_body_rads": VEC3, "command_names": "sequence<string>",
        "command_values": "sequence<double>",
    },
    PlantRun: {
        "run_file": "string", "craft_name": "string", "shape_id": "string",
        "mechanism_id": "string", "mode": "string", "realtime_factor": "double",
        "dt_s": "double", "controller_period_s": "double", "epoch": "uint32",
        "paused": "boolean", "sensor_names": "sequence<string>",
        "sensor_periods_s": "sequence<double>", "control_names": "sequence<string>",
        "mesh_id": "string", "radar_names": "sequence<string>",
        "radar_half_angle_rad": "sequence<double>",
    },
    TrackingSetpoint: {
        "height_m": "double", "turn_rate_rads": "double", "surge_ms": "double",
    },
    SeaTable: {
        "amplitude_m": "sequence<double>", "omega_rads": "sequence<double>",
        "toward_rad": "sequence<double>", "phase_rad": "sequence<double>", "depth_m": "double",
    },
}


@pytest.mark.parametrize("message", list(EXPECTED), ids=lambda m: m.__name__)
def test_the_fields_of_each_message_of_hs_interfaces(message):
    assert message.get_fields_and_field_types() == EXPECTED[message]


def test_the_fields_of_the_step_service():
    assert Step.Request.get_fields_and_field_types() == {"steps": "uint32"}
    assert Step.Response.get_fields_and_field_types() == {"success": "boolean",
                                                          "message": "string"}


def test_each_field_of_the_vn300_value_is_a_field_of_the_vn300_sample():
    fields = Vn300Sample.get_fields_and_field_types()
    missing = [f.name for f in dataclasses.fields(Vn300Value) if f.name not in fields]
    assert not missing


def test_each_field_of_the_a121_value_is_a_field_of_the_radar_sample():
    fields = RadarSample.get_fields_and_field_types()
    missing = [f.name for f in dataclasses.fields(A121Value) if f.name not in fields]
    assert not missing


def test_the_firmware_messages_build_from_the_firmware_checkout():
    # The firmware defines them (interfaces/product_interfaces/msg); the plant uses them as they
    # are (spec 5.3).
    assert MpcState.get_fields_and_field_types() == {
        "n_x": "uint32", "reserved": "uint32", "t_ns": "uint64", "x": "float[32]"}
    assert MpcSetpoint.get_fields_and_field_types() == {
        "status": "uint32", "state_seq": "uint32", "solve_time_us": "uint32", "n_u": "uint32",
        "t_ns": "uint64", "u": "float[8]"}


def test_an_empty_optional_vector_and_a_full_one_are_accepted():
    sample = Vn300Sample()
    assert len(sample.imu_accel_body_ms2) == 0
    sample.imu_gyro_rad = [0.1, 0.2, 0.3]
    assert list(sample.imu_gyro_rad) == [0.1, 0.2, 0.3]


def test_controller_step_is_in_the_environment():
    # fcs-sandbox2 defines the package `fcs_interfaces`; the HS build takes it from
    # FCS_APPS_INTERFACES_SRC (pixi.toml) for the desk bridge.
    from fcs_interfaces.msg import ControllerStep

    fields = ControllerStep.get_fields_and_field_types()
    assert fields["reason"] == "string"
    assert fields["timing_names"] == "sequence<string>"
    assert fields["timings"] == "sequence<double>"
