"""The pure functions of the identification record `scripts/identification_record.py` (MiniPOC
loop design 5.3): the change of the point of a force system (`lever`, `moved_mass`,
`moved_jacobian`) and the height of a body point (`point_height_m`). Analytic tests: no GPU, no
store. The script is loaded as a module, as `tests/solver/test_make_tables.py` does.

The record run itself (three trims and three linearizations on the GPU) is not a test: its
facts are in the ledger of the plan."""

import importlib.util
import math
import os
import sys
from pathlib import Path

import numpy as np
import pytest

from hydrosandbox.flight import flight
from hydrosandbox.sim import body
from hydrosandbox.sim.linear import D_STEP, rotating_axes_derivative
from hydrosandbox.sim.linearize import SPREAD_FLAG
from hydrosandbox.sim.statics import PointLoad
from hydrosandbox.sim.trim import STEP_DEG
from hydrosandbox.solver.device.step import WAKE_BUFFER_FULL_KIND

ROOT = Path(__file__).parents[2]
SCRIPT = ROOT / "scripts" / "identification_record.py"
POINT = np.array([0.85, 0.0, -0.135])
POINTS = (POINT, np.array([0.3, -0.2, 0.1]))  # the second point has r_y not 0 (the roll term)
COLUMNS = (flight.surge, flight.sway, flight.heave, flight.roll_rate, flight.pitch_rate,
           flight.yaw_rate, flight.roll, flight.pitch, flight.height)


@pytest.fixture(scope="module")
def record():
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("identification_record", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _cross(r):
    return np.array([[0.0, -r[2], r[1]], [r[2], 0.0, -r[0]], [-r[1], r[0], 0.0]])


def _damper(k, at):
    """The Jacobian over (v, w) of a damper at the point `at`: F = -k (v + w x at), and the
    moment about the point of reduction, at x F. Here `at` is from the point of reduction."""
    s = _cross(at)
    out = np.zeros((6, 6))
    out[:3, :3] = -k * np.eye(3)
    out[:3, 3:] = k * s
    out[3:, :3] = -k * s
    out[3:, 3:] = k * s @ s
    return out


def _with_attitude_columns(velocity_part):
    out = np.zeros((6, len(COLUMNS)))
    out[:, :6] = velocity_part
    return out


@pytest.mark.parametrize("r", POINTS)
def test_a_damper_at_a_point_moves_exactly(record, r):
    q = np.array([1.2, 0.3, 0.4])  # the place of the damper, from the body origin
    j_origin = _with_attitude_columns(_damper(7.0, q))
    moved = record.moved_jacobian(j_origin, COLUMNS, np.zeros((6, 6)), r, 0.0)
    assert np.allclose(moved[:, :6], _damper(7.0, q - r), atol=1e-12)


@pytest.mark.parametrize("r", POINTS)
def test_the_rotating_axes_term_moves_with_the_point(record, r):
    loads = [PointLoad("b", 55.0, np.array([0.2, 0.01, -0.1]))]
    mass = body.mass_matrix_of(np.diag([9.0, 40.0, 38.0]), loads)
    nu = np.array([6.0, 0.1, -0.2, 0.05, -0.03, 0.02])
    h, _ = record.lever(r)
    d_origin = rotating_axes_derivative(mass, nu)
    d_point = rotating_axes_derivative(record.moved_mass(mass, r), h @ nu)
    j_origin = _with_attitude_columns(_damper(7.0, np.array([1.2, 0.3, 0.4])))
    no_d = record.moved_jacobian(j_origin, COLUMNS, np.zeros((6, 6)), r, 0.0)
    with_d = record.moved_jacobian(j_origin, COLUMNS, d_origin, r, 0.0)
    assert np.allclose(no_d[:, :6] - with_d[:, :6], d_point, rtol=1e-7, atol=1e-7)


@pytest.mark.parametrize("r", POINTS)
@pytest.mark.parametrize("pitch", [0.0, 0.05])
def test_the_pitch_column_holds_the_point_height(record, r, pitch):
    # A spring at q: F_z = -k depth(q), depth(q) = -h + down . q, down = (-sin p, cos p sin
    # roll, cos p cos roll). At the origin: d/d(pitch) at a fixed origin height, d/d(roll) at
    # roll 0, d/dh. At the point: the same with q - r and the height of the point fixed.
    k = 900.0
    q = np.array([1.1, 0.25, 0.3])
    cp, sp = math.cos(pitch), math.sin(pitch)

    def column(force_z, arm):
        force = np.array([0.0, 0.0, force_z])
        return np.concatenate([force, np.cross(arm, force)])

    j_origin = np.zeros((6, len(COLUMNS)))
    j_origin[:, 6] = column(-k * cp * q[1], q)
    j_origin[:, 7] = column(k * (cp * q[0] + sp * q[2]), q)
    j_origin[:, 8] = column(k, q)
    moved = record.moved_jacobian(j_origin, COLUMNS, np.zeros((6, 6)), r, pitch)
    e = q - r
    assert np.allclose(moved[:, 7], column(k * (cp * e[0] + sp * e[2]), e), atol=1e-12)
    assert np.allclose(moved[:, 6], column(-k * cp * e[1], e), atol=1e-12)
    assert np.allclose(moved[:, 8], column(k, e), atol=1e-12)


@pytest.mark.parametrize("r", POINTS)
def test_the_mass_matrix_moves_by_congruence(record, r):
    inertia = np.array([[9.3, 0.0, 0.4], [0.0, 45.0, 0.0], [0.4, 0.0, 43.0]])
    c = np.array([0.185, 0.0, -0.79])
    origin = body.mass_matrix_of(inertia, [PointLoad("b", 55.54, c)])
    expected = body.mass_matrix_of(inertia, [PointLoad("b", 55.54, c - r)])
    assert np.allclose(record.moved_mass(origin, r), expected, atol=1e-12)


def test_an_added_mass_that_is_not_symmetric_stays_so(record):
    added = np.random.default_rng(3).normal(size=(6, 6))
    moved = record.moved_mass(added, POINT)
    assert not np.allclose(moved, moved.T)
    assert np.allclose(moved.T, record.moved_mass(added.T, POINT), atol=1e-12)
    assert np.allclose(record.moved_mass(moved, -POINT), added, atol=1e-12)


def test_the_lever_pair_keeps_the_power(record):
    h, t = record.lever(POINT)
    assert np.allclose(t, np.linalg.inv(h).T, atol=1e-15)
    nu, tau = np.arange(1.0, 7.0), np.arange(-3.0, 3.0)
    assert (t @ tau) @ (h @ nu) == pytest.approx(tau @ nu, abs=1e-12)


def test_the_point_height_at_level_trim(record):
    assert record.point_height_m(0.065, 0.0, 0.0, POINT) == pytest.approx(0.20, abs=1e-15)


def test_the_point_height_at_a_pitch_and_a_roll(record):
    roll, pitch = 0.02, -0.03
    down = np.array([-math.sin(pitch), math.cos(pitch) * math.sin(roll),
                     math.cos(pitch) * math.cos(roll)])
    assert record.point_height_m(0.1, roll, pitch, POINT) == pytest.approx(
        0.1 - down @ POINT, abs=1e-15)


def test_the_notes_definitions_name_the_hs_body_origin(record):
    # The lines under notes and jacobian_notes carry the values of HS (at the HS body origin, HS
    # names); the definition block is the product, so it must say so.
    for key in ("notes", "jacobian_notes"):
        text = record.DEFINITION[key]
        assert "HS body origin" in text
        assert "residual" in text and "jacobian" in text


def test_the_definition_takes_the_step_and_the_flag_from_hs(record):
    assert f"{STEP_DEG:g} deg" in record.DEFINITION["steps"]
    assert "norm of the first three components of nu_o" in record.DEFINITION["steps"]
    assert f"{SPREAD_FLAG:g} times" in record.DEFINITION["jacobian_spread"]
    assert "omega" in record.DEFINITION["nu"]


def test_the_steps_note_states_only_what_the_run_measured(record):
    full = WAKE_BUFFER_FULL_KIND.line("wake buffer full (130 rows), the oldest row is dropped")
    with_line = record._steps_note(4.5, 0.007854, 4.5, 8.0, [full])
    assert "4.4843 and 4.4921 m/s are below the low end" in with_line
    assert "has a wake_buffer_full line" in with_line
    assert "2026" not in with_line and "measured" not in with_line
    inside = record._steps_note(6.0, 0.010472, 4.5, 8.0, [])
    assert "below" not in inside and "above" not in inside
    assert "has no wake_buffer_full line" in inside


def test_linear_model_bits_unchanged_by_the_extracted_d():
    loads = [PointLoad("b", 55.54, np.array([0.185, 0.003, -0.79]))]
    mass = body.mass_matrix_of(np.array([[9.3, 0.1, 0.4], [0.1, 45.0, 0.2], [0.4, 0.2, 43.0]]),
                               loads)
    nu = np.array([6.0, 0.13, -0.21, 0.05, -0.031, 0.022])
    old = np.zeros((6, 6))  # the loop of `linear_model` before the extraction
    for j in range(6):
        step = np.zeros(6)
        step[j] = D_STEP
        old[:, j] = (
            body.rotating_axes_term(mass @ (nu + step), nu + step)
            - body.rotating_axes_term(mass @ (nu - step), nu - step)
        ) / (2.0 * D_STEP)
    assert np.array_equal(rotating_axes_derivative(mass, nu), old)


def _good_doc():
    columns = ["u", "v", "w", "p", "q", "r", "roll", "pitch", "height", "flap_port_cmd"]
    n = len(columns)
    trim = {
        "speed_ms": 6.0, "roll_rad": 0.0, "pitch_rad": 0.0, "origin_height_m": 0.065,
        "point_height_m": 0.2, "conditioning": 0.15, "commands": {"flap_port_cmd": -0.07},
        "nu": [6.0, 0, 0, 0, 0, 0], "residual": [0.0] * 6, "row_tolerance": [0.005] * 6,
        "jacobian": [[1.0] * n] * 6, "jacobian_spread": [[0.0] * n] * 6,
        "rigid_mass": np.eye(6).tolist(), "added_mass": np.eye(6).tolist(),
        "rotating_axes_derivative": np.zeros((6, 6)).tolist(),
        "buoyancy": {"parts": {"foil": {"volume_m3": [1e-3] * 3, "centroid_m": [[0.0] * 3] * 3}},
                     "point_height_offsets_m": [-1e-3, 0.0, 1e-3]},
        "health": [], "jacobian_health": [], "steps": {"h": dict.fromkeys(columns, 1e-3)},
    }
    return {"point_m": [0.85, 0.0, -0.135], "columns": columns, "trims": [trim]}


def test_shape_errors_find_a_wrong_shape_and_a_nan(record):
    assert record.shape_errors(_good_doc()) == []
    doc = _good_doc()
    doc["trims"][0]["rigid_mass"] = np.eye(5).tolist()
    doc["trims"][0]["residual"][2] = float("nan")
    errors = record.shape_errors(doc)
    assert len(errors) == 2
    assert any("rigid_mass" in e for e in errors) and any("residual" in e for e in errors)


def test_no_height_gives_the_pins_of_the_case(record):
    pins = {flight.speed: 6.0, flight.height: 0.065, flight.pitch: 0.0}
    made = record.trim_pins(pins, 8.0, None)
    assert made == {**pins, flight.speed: 8.0}
    assert list(made) == list(pins)


def test_a_height_replaces_the_height_pin_only(record):
    pins = {flight.speed: 6.0, flight.height: 0.065, flight.pitch: 0.0}
    made = record.trim_pins(pins, 8.0, 0.6)
    assert made == {flight.speed: 8.0, flight.height: 0.6, flight.pitch: 0.0}
    assert list(made) == list(pins)
    assert pins[flight.height] == 0.065  # the pins of the case do not change


def test_the_file_of_a_height_is_named_in_millimetres(record):
    assert record.height_file(Path("a/rec.json"), 0.6) == Path("a/rec_h0600.json")
    assert record.height_file(Path("a/rec.json"), 1.4) == Path("a/rec_h1400.json")
    assert record.height_file(Path("a/rec.json"), 0.065) == Path("a/rec_h0065.json")


@pytest.mark.parametrize("heights", [["1.0", "1.0"], ["1.0", "1.0004"]])
def test_two_heights_with_one_file_name_are_refused(record, heights):
    with pytest.raises(SystemExit):
        record.main(["--run", "x.py", "--speeds", "6", "--out", "a/rec.json",
                     "--heights", *heights])


def test_a_height_that_is_not_positive_is_refused(record):
    with pytest.raises(SystemExit):
        record.main(["--run", "x.py", "--speeds", "6", "--out", "a/rec.json",
                     "--heights", "0.8", "-0.2"])


@pytest.mark.reference_slow
@pytest.mark.plant_run
@pytest.mark.skipif(
    "HS_STORE_POC" not in os.environ,
    reason="needs HS_STORE_POC: the folder of a store with the kept section tables of the POC")
def test_the_poc_record_at_a_height_has_that_point_height(record):
    from hydrosandbox.plant import load_run
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HS_STORE", os.environ["HS_STORE_POC"])
        run = load_run(ROOT / "vessels" / "poc" / "plant.py")
    doc = record.record(run, [12.8611], height_m=0.8)
    assert len(doc["trims"]) == 1
    trim = doc["trims"][0]
    assert trim["origin_height_m"] == 0.8
    assert trim["point_height_m"] == pytest.approx(2.52875, abs=1e-12)
    assert doc["pins"]["point_height_m"] == pytest.approx(2.52875, abs=1e-12)
    assert record.shape_errors(doc) == []
