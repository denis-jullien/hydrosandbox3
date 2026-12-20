"""The pure functions of the identification record `scripts/identification_record.py` (MiniPOC
loop design 5.3): the change of the point of a force system (`lever`, `moved_mass`,
`moved_jacobian`) and the height of a body point (`point_height_m`). Analytic tests: no GPU, no
store. The script is loaded as a module, as `tests/solver/test_make_tables.py` does.

The record run itself (three trims and three linearizations on the GPU) is not a test: its
facts are in the ledger of the plan."""

import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest

from hydrosandbox.flight import flight
from hydrosandbox.sim import body
from hydrosandbox.sim.linear import rotating_axes_derivative
from hydrosandbox.sim.statics import PointLoad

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
