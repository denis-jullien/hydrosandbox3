"""The failures of the plant (`hydrosandbox.plant.failures`; failure events design, section 5,
`docs/superpowers/specs/2026-12-31-failure-events-design.md`).

The craft is the frozen typed MiniPOC with one VN-300, with its actuators (`lagged`) and with a
drive for the six angles (`driven`: `LagDrive`, with the section tables that a drive needs)."""

import dataclasses
import math
from types import MappingProxyType
from typing import Any

import pytest
from built_crafts import typed_project, typed_tables
from lag_drive import DriveMaker, FailingDrive, LagDrive
from trim_craft import TrimSetup, solve

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.plant import FAILURE_KIND, CommandMessage, Failure, Plant, Run, StepRecord

pytestmark = pytest.mark.gpu

SIX = ("flap_port", "flap_stbd", "rake_port", "rake_stbd", "yaw_port", "yaw_stbd")
type Made = tuple[hs.Simulator, hs.Trim]


def _made(craft: hs.Craft, tables: bool) -> Made:
    plan = typed_project("minipoc").solve
    if tables:
        plan = dataclasses.replace(plan, tables=typed_tables("minipoc"), transition="tripped")
    craft = craft.with_parts(hs.Vn300("imu", (1.0, 0.0, -0.3)), hs.Vn300("aft", (0.0, 0.0, -0.3)))
    suite = hs.SensorSuite((hs.Vn300Model("imu", "imu"), hs.Vn300Model("aft", "aft")), seed=1)
    sim = hs.build(craft, hs.mesh(craft, plan), plan, sensors=suite)
    flap, yaw = craft.thing("flap_port", hs.Flap), craft.thing("yaw_port", hs.Joint)
    rake = craft.thing("rake_port", hs.Joint).command
    pins = {hs.flight.speed: plan.reference_speed_ms, flap.command: 0.0, yaw.command: 0.0}
    ties = {
        craft.thing("flap_stbd", hs.Flap).command: flap.command,
        craft.thing("yaw_stbd", hs.Joint).command: yaw.command,
        craft.thing("rake_stbd", hs.Joint).command: rake,
        craft.thing("prop_stbd", hs.Propeller).command:
            craft.thing("prop_port", hs.Propeller).command,
    }
    return sim, solve(TrimSetup(sim, craft, pins, ties, rake)).trim


@pytest.fixture(scope="module")
def lagged() -> Made:
    return _made(typed_project("minipoc").craft, tables=False)


@pytest.fixture(scope="module")
def driven() -> Made:
    return _made(typed_project("minipoc").craft.without_actuators(*SIX), tables=True)


def _offer(plant: Plant, made: Made, **changed: float) -> dict[str, float]:
    """Give the command of the trim with the values `changed` to the plant."""
    sim, trim = made
    values = {c.name: v for c, v in sim.command(trim).values.items()} | changed
    record = plant.record
    assert plant.offer(CommandMessage(record.time_s, record.epoch, -1, tuple(values),
                                      tuple(values.values()))) is None
    return values


def _lines(record: StepRecord) -> list[tuple[str, ...]]:
    return [line.subject for line in record.health_lines if line.kind == FAILURE_KIND]


def test_a_held_flap_keeps_its_angle_bit_for_bit_and_the_others_move(lagged):
    plant = Plant(Run(*lagged))
    _offer(plant, lagged, flap_port_cmd=0.03, flap_stbd_cmd=0.03)
    moving = [plant.step() for _ in range(3)][-1].actuators["flap_port.angle"]
    assert 0.0 < moving < 0.03  # on its way
    assert plant.fail("flap_port", "hold") is None
    assert plant.failures == (Failure("flap_port", "hold"),)
    values = _offer(plant, lagged, flap_port_cmd=-0.05, flap_stbd_cmd=-0.05)
    record = plant.record
    for _ in range(20):
        record = plant.step()
        assert record.actuators["flap_port.angle"] == moving
        assert dict(record.command) == values  # that of the controller
        assert record.failures == (Failure("flap_port", "hold"),)
        assert _lines(record) == [("flap_port", "hold")]
    assert record.actuators["flap_stbd.angle"] < 0.0


@pytest.mark.parametrize(("name", "mode", "end"), [
    ("yaw_port", "low", 0), ("yaw_port", "high", 1), ("rake_stbd", "high", 1),
    ("prop_port", "high", 1)])
def test_a_full_failure_goes_to_the_limit_with_the_lag(lagged, name, mode, end):
    sim, _ = lagged
    thing = sim.craft.thing(name)
    propeller = isinstance(thing, hs.Propeller)
    limit = (thing.limits_revps if propeller else thing.limits_rad)[end]
    key = f"{name}.speed" if propeller else f"{name}.angle"
    plant = Plant(Run(*lagged))
    before = plant.record.actuators[key]
    _offer(plant, lagged)
    assert plant.fail(name, mode) is None
    record = plant.step()
    first = record.actuators[key]
    assert min(before, limit) < first < max(before, limit)  # not a jump
    for _ in range(4):
        record = plant.step()
        assert abs(limit - record.actuators[key]) < abs(limit - first)
        assert not [line for line in record.health_lines if line.kind.name == "command_limited"]


def test_a_propeller_that_is_off_stops_and_the_craft_yaws_to_its_side(lagged):
    yaw = {}
    for name in ("prop_port", "prop_stbd"):
        plant = Plant(Run(*lagged))
        before = plant.record.actuators[f"{name}.speed"]
        _offer(plant, lagged)
        assert plant.fail(name, "off") is None
        record = [plant.step() for _ in range(20)][-1]
        assert record.actuators[f"{name}.speed"] < before
        yaw[name] = record.truth.rate_body_rads[2]
    assert yaw["prop_port"] < 0.0 < yaw["prop_stbd"]


def test_a_silent_sensor_gives_nothing_and_the_others_are_the_same(lagged):
    whole, failed = Plant(Run(*lagged)), Plant(Run(*lagged))
    for plant in (whole, failed):
        _offer(plant, lagged)
    assert failed.fail("imu", "silent") is None
    for _ in range(10):
        a, b = whole.step(), failed.step()
        assert b.samples == tuple(s for s in a.samples if s.sensor != "imu")
        assert a.truth == b.truth
        assert len(b.samples) < len(a.samples)


def test_a_frozen_sensor_repeats_its_last_value_with_new_times(lagged):
    whole, failed = Plant(Run(*lagged)), Plant(Run(*lagged))
    for plant in (whole, failed):
        _offer(plant, lagged)
    reason = failed.fail("imu", "frozen")
    assert reason == "imu has given no sample yet, so there is no value to repeat"
    last: Any = None
    for _ in range(5):
        whole.step()
        last = next((s for s in reversed(failed.step().samples) if s.sensor == "imu"), last)
    assert failed.fail("imu", "frozen") is None
    for _ in range(10):
        a, b = whole.step(), failed.step()
        assert [(s.sensor, s.t_sample_s, s.t_available_s) for s in a.samples] == [
            (s.sensor, s.t_sample_s, s.t_available_s) for s in b.samples]
        for sample, true in zip(b.samples, a.samples, strict=True):
            if sample.sensor == "imu":
                assert (sample.value, sample.status, sample.reason) == (
                    last.value, last.status, last.reason)
            else:
                assert sample == true


def test_a_failure_of_the_run_starts_at_its_time_and_comes_back_after_a_reset(lagged):
    dt_s = lagged[0].solve.dt_s
    planned = Failure("flap_port", "hold")
    plant = Plant(Run(*lagged, failures=((4 * dt_s, planned),)))
    for _ in range(2):
        _offer(plant, lagged, flap_port_cmd=0.03)
        assert plant.fail("yaw_port", "hold") is None  # of the user
        records = [plant.step() for _ in range(6)]
        assert [planned in r.failures for r in records] == [False] * 4 + [True] * 2
        angles = [r.actuators["flap_port.angle"] for r in records]
        assert angles[2] < angles[3] == angles[4] == angles[5]
        assert plant.reset().failures == () == plant.failures


def test_a_planned_failure_that_cannot_start_is_a_note_of_one_step(lagged):
    plant = Plant(Run(*lagged, failures=((0.0, Failure("imu", "frozen")),)))
    _offer(plant, lagged)
    assert any(note.startswith("failure refused: imu frozen: ") for note in plant.step().notes)
    assert plant.step().notes == () == plant.failures


def test_the_refusals(lagged):
    plant = Plant(Run(*lagged))
    assert plant.fail("x", "hold") == (
        "there is no thing and no sensor 'x'; the names are " + ", ".join(plant.failure_modes))
    assert plant.fail("flap_port", "off") == "flap_port has no mode 'off'; give hold, low or high"
    assert plant.fail("prop_port", "low") == "prop_port has no mode 'low'; give hold, off or high"
    assert plant.fail("imu", "hold") == "imu has no mode 'hold'; give silent or frozen"
    assert plant.fail("flap_port", "low") is None
    assert plant.fail("flap_port", "hold") == "flap_port has a failure already (low)"
    assert plant.failure_modes["yaw_port"] == ("hold", "low", "high")


@pytest.mark.parametrize("failures", [
    ((1.0, Failure("x", "hold")),), ((1.0, Failure("flap_port", "off")),),
    ((-1.0, Failure("flap_port", "low")),), ((math.nan, Failure("flap_port", "low")),),
    ((1.0, "flap_port"),),
    ((1.0, Failure("flap_port", "low")), (2.0, Failure("flap_port", "hold")))])
def test_a_run_refuses_a_failure_that_cannot_be(lagged, failures):
    with pytest.raises(InvalidDefinition) as error:
        Run(*lagged, failures=failures)
    assert error.value.data["field"] == "failures"


def test_with_a_drive_the_held_angle_and_its_reference_are_the_angle_of_the_start(driven):
    maker = DriveMaker(lambda: LagDrive(SIX))
    plant = Plant(Run(*driven, drive=maker))
    _offer(plant, driven, flap_port_cmd=0.03, yaw_stbd_cmd=0.02)
    held = [plant.step() for _ in range(3)][-1].actuators["flap_port.angle"]
    assert 0.0 < held < 0.03
    assert plant.fail("flap_port", "hold") is None
    assert plant.fail("rake_port", "high") is None
    high = driven[0].craft.thing("rake_port", hs.Joint).limits_rad[1]
    drive = maker.made[-1]
    # The model of the drive can be off its reference: the craft still has the held angle.
    drive.angles["flap_port"] += 0.01
    for _ in range(5):
        record = plant.step()
        assert record.actuators["flap_port.angle"] == held
        assert drive.steps[-1][0]["flap_port"] == held
        assert drive.steps[-1][0]["rake_port"] == high
        assert record.actuators["rake_port.angle"] == drive.angles["rake_port"]
        assert drive.steps[-1][0]["yaw_stbd"] == 0.02


def test_a_plant_that_makes_no_step_refuses_a_failure(driven):
    plant = Plant(Run(*driven, drive=DriveMaker(lambda: LagDrive(SIX))))
    plant.close()
    assert plant.fail("flap_port", "hold") == "the drive is closed: reset the plant"


def test_the_failures_of_a_drive_go_to_the_drive_and_not_to_the_commands(driven):
    maker = DriveMaker(lambda: FailingDrive(SIX))
    plant = Plant(Run(*driven, drive=maker, failures=((0.0, Failure("pump", "off")),)))
    assert plant.failure_modes["pump"] == ("off",)
    assert plant.failure_modes["flap_port"] == ("hold", "low", "high", "valve_high")
    drive = maker.made[-1]
    _offer(plant, driven, flap_port_cmd=0.03)
    record = plant.step()
    assert drive.failed == [("pump", "off", 0)]
    assert _lines(record) == [("pump", "off")]
    assert plant.fail("flap_port", "valve_high") is None
    record = plant.step()
    assert drive.failed[1:] == [("flap_port", "valve_high", 1)]
    assert drive.steps[-1][0]["flap_port"] == 0.03   # the command is not changed
    assert _lines(record) == [("pump", "off"), ("flap_port", "valve_high")]
    assert [line.text for line in record.health_lines if line.kind == FAILURE_KIND] == [
        "failure: pump gives no flow", "failure: flap_port has its valve open to its upper limit"]
    # one failure for each thing, in the two orders
    assert plant.fail("flap_port", "hold") == "flap_port has a failure already (valve_high)"
    assert plant.fail("flap_stbd", "hold") is None
    assert plant.fail("pump", "off") == "pump has a failure already (off)"
    assert plant.fail("pump", "hold") == "pump has no mode 'hold'; give off"
    assert plant.fail("rake_port", "valve_high") == (
        "rake_port has no mode 'valve_high'; give hold, low or high")
    plant.reset()
    assert plant.failures == ()
    assert maker.made[-1].failed == []


def test_a_run_refuses_a_drive_that_takes_a_mode_of_the_plant(driven):
    class Clash(LagDrive):
        failures = MappingProxyType({"flap_port": {"hold": "x"}})

    with pytest.raises(InvalidDefinition, match="flap_port hold") as error:
        Run(*driven, drive=lambda: Clash(SIX))
    assert error.value.data["field"] == "drive"
