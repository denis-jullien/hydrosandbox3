# ros/tests/test_messages.py
"""The fields of the messages of `hs_interfaces`. Run with `pixi run -e ros test-ros` (it builds
the packages first)."""

import dataclasses

import pytest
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
from hs_interfaces.srv import Fail, StartAir, Step

from hydrosandbox.sensors.a121 import A121Value
from hydrosandbox.sensors.a212 import A212Value
from hydrosandbox.sensors.vn300 import Vn300Value

TIME = "builtin_interfaces/Time"
VEC3 = "double[3]"
OPTIONAL_VEC3 = "sequence<double, 3>"  # empty: the value is None

EXPECTED = {
    ActuatorCommand: {
        "stamp": TIME, "epoch": "uint32", "answers_step": "int64",
        "names": "sequence<string>", "values": "sequence<double>",
    },
    ActuatorState: {
        "stamp": TIME, "epoch": "uint32", "names": "sequence<string>",
        "values": "sequence<double>",
    },
    DriveState: {
        "stamp": TIME, "epoch": "uint32", "names": "sequence<string>",
        "values": "sequence<double>",
    },
    RadarSample: {
        "stamp": TIME, "distance_m": "double", "amplitude": "double", "status": "uint8",
        "saturated": "boolean", "reason": "string", "temperature_c": "double",
    },
    SurfaceSample: {
        "stamp": TIME, "range_m": "double", "normal_along": "double", "normal_across": "double",
        "closing_ms": "double", "status": "uint8", "reason": "string",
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
        "mesh_id": "string", "density_kgm3": "double", "radar_names": "sequence<string>",
        "radar_half_angle_rad": "sequence<double>",
    },
    PlantSea: {
        "stamp": TIME, "epoch": "uint32", "before": "hs_interfaces/SeaTable",
        "after": "hs_interfaces/SeaTable", "fade_start_s": "double", "fade_length_s": "double",
    },
    PlantVentilation: {
        "stamp": TIME, "epoch": "uint32", "on": "boolean", "units": "sequence<string>",
        "upper_side": "sequence<string>", "lower_side": "sequence<string>",
        "air": "sequence<float>", "reach": "sequence<float>", "start_ratio": "sequence<float>",
        "stay_ratio": "sequence<float>", "path": "sequence<string>",
        "by_user": "sequence<boolean>", "air_age_s": "sequence<float>",
        "strip_unit": "sequence<int32>",
    },
    PlantFailures: {
        "stamp": TIME, "epoch": "uint32", "names": "sequence<string>",
        "modes": "sequence<string>", "active_names": "sequence<string>",
        "active_modes": "sequence<string>",
    },
    HingeLoads: {"stamp": TIME, "epoch": "uint32", "names": "sequence<string>",
                 "load_nm": "sequence<double>", "lattice_nm": "sequence<double>"},
    PartLoads: {"stamp": TIME, "epoch": "uint32", "names": "sequence<string>",
                "force_x_n": "sequence<double>", "force_y_n": "sequence<double>",
                "force_z_n": "sequence<double>"},
    ViewFlow: {"stamp": TIME, "epoch": "uint32", "ring_gamma": "sequence<float>",
               "ring_corners": "sequence<float>", "wake_gamma": "sequence<float>",
               "wake_nodes": "sequence<float>"},
    ViewLoads: {"stamp": TIME, "epoch": "uint32", "strip_force_n": "sequence<float>",
                "part_pose": "sequence<double>", "part_wrench": "sequence<float>",
                "strip_wrench": "sequence<float>", "strip_cl": "sequence<float>",
                "hull_lift_n": "sequence<float>", "hull_point_m": "sequence<float>",
                "hull_width_m": "sequence<float>"},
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


def test_the_fields_of_the_start_air_service():
    assert StartAir.Request.get_fields_and_field_types() == {"unit": "string", "side": "string"}
    assert StartAir.Response.get_fields_and_field_types() == {"success": "boolean",
                                                              "message": "string"}


def test_the_fields_of_the_fail_service():
    assert Fail.Request.get_fields_and_field_types() == {"name": "string", "mode": "string"}
    assert Fail.Response.get_fields_and_field_types() == {"success": "boolean",
                                                          "message": "string"}


def test_each_field_of_the_vn300_value_is_a_field_of_the_vn300_sample():
    fields = Vn300Sample.get_fields_and_field_types()
    missing = [f.name for f in dataclasses.fields(Vn300Value) if f.name not in fields]
    assert not missing


def test_each_field_of_the_a121_value_is_a_field_of_the_radar_sample():
    fields = RadarSample.get_fields_and_field_types()
    missing = [f.name for f in dataclasses.fields(A121Value) if f.name not in fields]
    assert not missing


def test_each_field_of_the_a212_value_is_a_field_of_the_surface_sample():
    fields = SurfaceSample.get_fields_and_field_types()
    missing = [f.name for f in dataclasses.fields(A212Value) if f.name not in fields]
    assert not missing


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
