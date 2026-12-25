"""The board of the SiFly: the display mesh `vessels/sifly/hull.glb` and the hull of the craft.

The glb is the board mesh of fcs-sandbox2 (`assets/sifly/board_hull.stl`, a rough model, not
measured) with the same points: body axes (+x forward, +y starboard, +z down), metres, the
origin at the SiFly datum. So the placement in the craft file is the identity. The numbers below
are the facts of `vessels/sifly/assets/SOURCES.md`.
"""

import json
import struct

import numpy as np
from built_crafts import ROOT

import hydrosandbox as hs
from hydrosandbox.hull.kept import triangles

VESSEL = ROOT / "vessels" / "sifly"


def _glb_points() -> np.ndarray:
    """The POSITION points of the glb; no node of this file has a transform."""
    data = (VESSEL / "hull.glb").read_bytes()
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


def test_the_sifly_has_one_display_mesh_at_the_identity():
    craft = hs.load(VESSEL / "sifly.py", params={}).craft
    (mesh,) = craft.display
    assert mesh.file == "hull.glb"
    assert mesh.frame == "body"
    assert mesh.placement == hs.Placement()


def test_the_board_is_above_the_datum_and_on_the_centreline():
    points = _glb_points()
    low, high = points.min(axis=0), points.max(axis=0)
    # +z down: the underside of the board is the datum plane z = 0, the deck is above it.
    assert abs(high[2]) < 1e-6
    assert -0.1271 - 1e-4 < low[2] < -0.1271 + 1e-4
    # The mirrored model: the beam 568.55 mm, the same on each side.
    assert abs(high[1] + low[1]) < 1e-6
    assert abs((high[1] - low[1]) - 0.56855) < 1e-4
    # The length: -0.7738 to 0.8314 m (the main root leading edge is x = 0).
    assert abs(low[0] + 0.7738) < 1e-4 and abs(high[0] - 0.8314) < 1e-4


def test_the_hull_is_the_displayed_board_and_ends_at_the_flat_bottom():
    (hull,) = hs.load(VESSEL / "sifly.py", params={}).craft.hulls
    assert hull.stern_edge_x_m is not None
    assert hull.placement.at_m == (0.0, 0.0, 0.0)
    assert hull.sha256 == "3e914b36b4b2a77390b1531abac0cbf8df4704653dc6030a808aafdb7fbabf88"
    points = triangles(hull).reshape(-1, 3)
    shown = _glb_points()
    np.testing.assert_allclose(points.min(axis=0), shown.min(axis=0), atol=1e-6)
    np.testing.assert_allclose(points.max(axis=0), shown.max(axis=0), atol=1e-6)
    centre = points[np.abs(points[:, 1]) < 0.02]
    flat = centre[centre[:, 2] > -1e-4]
    assert -0.005 < flat[:, 0].min() - hull.stern_edge_x_m < 0.0
    assert centre[centre[:, 0] < hull.stern_edge_x_m - 0.01][:, 2].max() < -1e-3
