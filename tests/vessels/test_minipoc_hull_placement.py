"""The placement of `vessels/minipoc/hull.glb` on the MiniPOC (the display mesh of `minipoc.py`).

The placement is a measured fit, not a stated placement in a source. The glb is read with the
standard library and numpy only (GLB header, JSON chunk, the POSITION accessor, the node
rotation). The glb scene is then x forward, y to port, z up, metres, as the craft file (the
placement is the identity). This test checks two things:

- the lowest point of the glb at 10 stations along x (0.1 to 1.9 m) is within 1.5 mm of the lowest
  point of the STL hull reference (`MINIPOC_2m_cut.stl`), which is at the identity in the craft
  file; this fixes x and z. The largest measured difference is 1.23 mm; 1.5 mm is that plus a
  margin (no source);
- the y bounds of the glb are symmetric about 0 (within 5 mm); this fixes y (the keel line does
  not).

The glb hull is fuller than the STL (top 0.463 m against 0.409 m, beam 1.077 m against 0.27 m),
so the match does not prove the whole hull. Denis looks at it once.
"""

import json
import struct

import numpy as np
import pytest
from built_crafts import ROOT

VESSEL = ROOT / "vessels" / "minipoc"
STATIONS_M = np.arange(0.1, 2.0, 0.2)
HALF_WIDTH_M = 0.03


def _quaternion_matrix(q):
    x, y, z, w = q
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def _glb_points():
    """The POSITION points of each mesh primitive of the first scene node, with the rotation
    of its node (the nodes have no other transform here)."""
    data = (VESSEL / "hull.glb").read_bytes()
    assert data[:4] == b"glTF"
    length = struct.unpack("<I", data[12:16])[0]
    doc = json.loads(data[20 : 20 + length])
    binary = 20 + length + 8
    points = []
    for node in doc["nodes"]:
        assert set(node) <= {"mesh", "name", "rotation"}, "a transform that this test ignores"
        rotation = _quaternion_matrix(node.get("rotation", (0, 0, 0, 1)))
        for primitive in doc["meshes"][node["mesh"]]["primitives"]:
            access = doc["accessors"][primitive["attributes"]["POSITION"]]
            view = doc["bufferViews"][access["bufferView"]]
            start = binary + view.get("byteOffset", 0) + access.get("byteOffset", 0)
            stride = view.get("byteStride", 12)
            raw = np.frombuffer(
                data, dtype=np.uint8, count=access["count"] * stride, offset=start
            ).reshape(-1, stride)[:, :12]
            points.append(np.ascontiguousarray(raw).view("<f4").reshape(-1, 3) @ rotation.T)
    return np.vstack(points).astype(float)


def _stl_points():
    """The vertices of the ASCII STL file."""
    text = (VESSEL / "assets" / "MINIPOC_2m_cut.stl").read_text()
    rows = [line.split()[1:4] for line in text.splitlines() if line.strip().startswith("vertex")]
    return np.array(rows, dtype=float)


def _lowest(points, station):
    near = points[np.abs(points[:, 0] - station) < HALF_WIDTH_M]
    assert len(near), station
    return near[:, 2].min()


def test_the_glb_keel_line_is_the_keel_line_of_the_stl_within_1_5_millimetres():
    glb, stl = _glb_points(), _stl_points()
    keel = np.array([[_lowest(glb, s), _lowest(stl, s)] for s in STATIONS_M])
    np.testing.assert_allclose(keel[:, 0], keel[:, 1], atol=1.5e-3)
    assert len(keel) == 10


def test_the_two_hulls_of_the_craft_file_are_at_the_hulls_of_the_glb():
    # The middle of the port hull of the glb below 0.2 m is at y = 0.401 to 0.404 m at five
    # stations; the STL file is one demihull about y = 0, and the craft file puts it at 0.400 m.
    glb = _glb_points()
    for station in (0.1, 0.5, 0.9, 1.3, 1.7):
        near = glb[(np.abs(glb[:, 0] - station) < HALF_WIDTH_M) & (glb[:, 2] < 0.2)]
        for side in (1.0, -1.0):
            y = side * near[side * near[:, 1] > 0.0, 1]
            assert 0.5 * (y.min() + y.max()) == pytest.approx(0.400, abs=5e-3)


def test_the_glb_is_centred_in_y_and_starts_at_the_stern():
    glb = _glb_points()
    assert glb[:, 1].min() == pytest.approx(-glb[:, 1].max(), abs=5e-3)
    assert glb[:, 0].min() == pytest.approx(0.0, abs=0.01)
    assert glb[:, 0].max() == pytest.approx(2.0, abs=0.01)
