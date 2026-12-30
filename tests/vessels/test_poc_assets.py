"""The POC foil assets are byte copies of the Gomboc files (clone head 4be11b2)."""

import hashlib
import json
import struct
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[2]

HASHES = {
    "260723_elliptic_front_C.foil": "b350d716dd1f5dfa34d8f558bb243c3f242cf7a400d7f2aa7dbef5742c2c30d1",
    "poc_propeller_cfd_curves.csv": "378148fc5dfdb7b5caa45e3cb3abbc3a96c0956ad8ea06a912cfbd7fdb8198f3",
    "poc_engine_max_torque.csv": "9a6f57901a369d3d01023926196fdf5c9c1d2f6ebd3f648d6fe251260e903493",
    "aft_260706.foil": "994ee930c8299ed8905d6b5c97426790e717c7473e34328daeb44c3329bdc964",
}


@pytest.mark.parametrize("name", HASHES)
def test_the_foil_assets_are_the_gomboc_files(name):
    data = (ROOT / "vessels/poc/assets" / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == HASHES[name]


ASSETS = ROOT / "vessels/poc/assets"
TORPEDO_SHA256 = "0607011b6fe5772aa87f321d3c070612e982c03f7c05e1d608599ac3b23d180d"
# The Gomboc source `propCFD.pz.csv` (SHA-256 38160dbe...): first and last row after the sort.
KT_AT_J_0_5 = 0.44615926748607904
KT_AT_J_1_35 = -0.004202936780540153
# Residuals of `hs.OpenWater.fit` on the 13 points, measured 2026-12-21: K_T 0.004792 and K_Q
# 0.005070 (the largest distance, divided by the largest absolute value of the points). The
# limits are the next round values.
FIT_LIMIT_KT = 0.006
FIT_LIMIT_KQ = 0.0065
# Made from `hull.glb` (`assets/SOURCES.md`, the section of 2026-12-24).
DEMIHULL_SHA256 = "13ef3de949fde59345631e39a450cca9c1cc683155c1071a25a055c8e09eba76"


def test_the_torpedo_stl_is_the_gomboc_file():
    data = (ASSETS / "torpedo_260513_hydrostatics.stl").read_bytes()
    assert hashlib.sha256(data).hexdigest() == TORPEDO_SHA256


def _curve() -> np.ndarray:
    lines = (ASSETS / "poc_propeller_cfd_curves.csv").read_text().splitlines()
    assert lines[0] == "J,KT,10KQ"
    return np.array([[float(item) for item in line.split(",")] for line in lines[1:]])


def test_the_propeller_curve_has_13_rows_in_increasing_j():
    rows = _curve()
    assert rows.shape == (13, 3)
    assert rows[0, 0] == 0.5 and abs(rows[-1, 0] - 1.35) < 1e-12
    assert (np.diff(rows[:, 0]) > 0).all()
    assert rows[0, 1] == KT_AT_J_0_5
    assert rows[-1, 1] == KT_AT_J_1_35


def test_the_open_water_record_reads_and_fits_within_the_stated_residuals():
    path = ASSETS / "poc_propeller_cfd_curves.csv"
    record = hs.OpenWater.read(path, wake_fraction=0.02)
    assert record.j_range == (0.5, pytest.approx(1.35))
    rows = _curve()
    _, (residual_kt, residual_kq) = hs.OpenWater.fit(
        rows[:, 0], rows[:, 1], rows[:, 2] / 10.0, wake_fraction=0.02
    )
    assert residual_kt < FIT_LIMIT_KT
    assert residual_kq < FIT_LIMIT_KQ


def _glb_points() -> np.ndarray:
    """The POSITION points of `hull.glb`, as `test_sifly_hull_display.py` reads them."""
    data = (ROOT / "vessels/poc/hull.glb").read_bytes()
    assert data[:4] == b"glTF"
    length = struct.unpack("<I", data[12:16])[0]
    doc = json.loads(data[20 : 20 + length])
    binary = 20 + length + 8
    points = []
    for node in doc["nodes"]:
        assert set(node) <= {"mesh", "name", "children"}, "a transform that this test ignores"
        if "mesh" not in node:
            continue
        for primitive in doc["meshes"][node["mesh"]]["primitives"]:
            access = doc["accessors"][primitive["attributes"]["POSITION"]]
            view = doc["bufferViews"][access["bufferView"]]
            start = binary + view.get("byteOffset", 0) + access.get("byteOffset", 0)
            stride = view.get("byteStride", 12)
            raw = np.frombuffer(
                data, dtype=np.uint8, count=access["count"] * stride, offset=start
            ).reshape(-1, stride)[:, :12]
            points.append(np.ascontiguousarray(raw).view("<f4").reshape(-1, 3))
    return np.vstack(points).astype(float)


def test_the_hull_glb_is_two_hulls_symmetric_about_the_centre_plane():
    points = _glb_points()
    low, high = points.min(axis=0), points.max(axis=0)
    assert abs(high[1] + low[1]) < 1e-6
    # Each hull is 2 m wide (y +-0.999134) and its centre is at y +-3.0288125.
    assert abs(high[1] - (3.0288125 + 0.999134)) < 1e-4
    # The hull STL: x 0 to 15.04377 m, z 0 to 2.14731 m (Gomboc axes, no turn).
    assert abs(low[0]) < 1e-4 and abs(high[0] - 15.04377) < 1e-4
    assert abs(low[2]) < 1e-4 and abs(high[2] - 2.14731) < 1e-4


def test_the_demihull_is_the_port_half_of_the_display_hulls():
    data = (ASSETS / "poc_demihull.stl").read_bytes()
    assert hashlib.sha256(data).hexdigest() == DEMIHULL_SHA256
    rows = np.frombuffer(data[84:], dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    assert len(rows) == 5352
    shown = _glb_points()
    port = shown[shown[:, 1] > 0] - [0.0, 3.0288125, 0.0]
    points = rows["v"].reshape(-1, 3).astype(float)
    assert np.abs(points.min(axis=0) - port.min(axis=0)).max() < 1e-6
    assert np.abs(points.max(axis=0) - port.max(axis=0)).max() < 1e-6


def test_the_craft_has_the_hulls_where_the_desk_shows_them():
    craft = hs.load(ROOT / "vessels/poc/poc.py").craft
    assert {h.name: h.placement.at_m for h in craft.hulls} == {
        "hull_stbd": (0.0, 3.0288125, 0.0), "hull_port": (0.0, -3.0288125, 0.0)}


def test_the_engine_limits_the_poc_at_full_command_and_not_in_level_flight():
    """Design 2026-12-30 (engine limit): the torque of each propeller is on the curve of the engine
    (gear ratio 2.0, efficiency 0.83) from rest to 35 kt, and its thrust is that of the design."""
    from hydrosandbox.definition.craft import frame_tree_of
    from hydrosandbox.sim.propulsion import propeller_items, propeller_loads

    craft = hs.load(ROOT / "vessels/poc/poc.py").craft
    items, frames = propeller_items(craft), frame_tree_of(craft)
    rpm, torque = np.loadtxt(ASSETS / "poc_engine_max_torque.csv", delimiter=",", skiprows=1).T

    def at(knots, speed_revps):
        nu = np.array([knots * 1852 / 3600, 0, 0, 0, 0, 0])
        loads, _ = propeller_loads(items, frames, nu, {}, {i.prop.speed: speed_revps for i in items},
                                   1025.0)
        return loads

    for knots, thrust_kn in ((0, 37.1), (14, 35.8), (18, 33.5), (25, 28.5), (30, 25.1), (35, 20.7)):
        loads = at(knots, 29.17)
        assert sum(load.thrust_n for load in loads) / 1e3 == pytest.approx(thrust_kn, rel=0.02)
        for load in loads:
            assert load.speed_revps < 29.17
            engine = np.interp(load.speed_revps * 120.0, rpm, torque)
            assert load.torque_nm == pytest.approx(2.0 * 0.83 * engine, rel=1e-6)
    # The speeds of the level trims at 1.0 m (18, 25 and 30 kt): the engine holds them.
    for knots, revps in ((18, 21.47), (25, 23.30), (30, 26.33)):
        assert all(load.speed_revps == revps for load in at(knots, revps))
    # From rest the propeller needs less than the engine gives below 2000 rpm: 1.4 times or more.
    low = rpm <= 2000.0
    asked = [at(0, n / 120.0)[0].torque_nm for n in rpm[low]]
    assert np.min(2.0 * 0.83 * torque[low] / asked) > 1.4
