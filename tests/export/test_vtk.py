# tests/export/test_vtk.py
import xml.etree.ElementTree as ET

import numpy as np
import pytest
from helpers import read_vtp

from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.export.vtk import to_display, write_vtp


def test_display_axes():
    assert np.allclose(to_display([[1.0, 2.0, 3.0]]), [[1.0, -2.0, -3.0]])

def test_vtp_file(tmp_path):
    path = tmp_path / "a.vtp"
    write_vtp(path, [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], [[0, 1, 2, 3]],
              cell_data={"flap": [1], "normal": [[0.0, 0.0, 1.0]]})
    piece = ET.parse(path).getroot().find("PolyData/Piece")
    assert piece is not None and piece.get("NumberOfPoints") == "4" and piece.get("NumberOfPolys") == "1"
    names = {a.get("Name"): a for a in piece.find("CellData")}  # pyright: ignore[reportOptionalIterable]
    assert set(names) == {"flap", "normal"} and names["normal"].get("NumberOfComponents") == "3"


# Tests added after the brief: the behaviours that the brief mandates and its tests do not cover.


SQUARE = [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]]


def test_display_axes_turn_vectors_and_keep_the_shape():
    body = np.arange(24.0).reshape(2, 4, 3) - 7.0
    shown = to_display(body)
    assert shown.shape == body.shape
    assert np.allclose(shown[..., 0], body[..., 0])
    assert np.allclose(shown[..., 1:], -body[..., 1:])
    assert np.allclose(to_display([0.0, 0.0, 1.0]), [0.0, 0.0, -1.0])  # body down is display down
    with pytest.raises(InvalidDefinition, match="shape"):
        to_display([[1.0, 2.0]])


def test_vtp_values_read_back_within_1e_9(tmp_path):
    rng = np.random.default_rng(3)
    points = rng.normal(size=(5, 3)) * np.array([1e-7, 1.0, 1e5])
    speed = rng.normal(size=5) * 1e3
    path = tmp_path / "b.vtp"
    write_vtp(path, points, [[0, 1, 2], [1, 2, 3, 4]],
              cell_data={"flap": np.array([-1, 2]), "normal": [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]]},
              point_data={"speed": speed, "wet": np.array([True, False, True, True, False])})
    back = read_vtp(path)
    assert np.allclose(back["points"], points, rtol=1e-9, atol=0.0)
    assert np.allclose(back["point"]["speed"], speed, rtol=1e-9, atol=0.0)
    assert back["point"]["wet"].tolist() == [1, 0, 1, 1, 0]
    assert back["cells"]["flap"].tolist() == [-1, 2]
    assert np.allclose(back["cells"]["normal"], [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]], rtol=1e-12)
    assert back["polys"] == [[0, 1, 2], [1, 2, 3, 4]]
    assert back["types"]["flap"] == "Int64" and back["types"]["speed"] == "Float64"
    assert back["types"]["wet"] == "Int64"


def test_vtp_vertex_cells(tmp_path):
    path = tmp_path / "c.vtp"
    write_vtp(path, SQUARE, [], point_data={"normal": [[0.0, 0.0, 1.0]] * 4}, verts=True)
    back = read_vtp(path)
    assert back["piece"]["NumberOfVerts"] == "4" and back["piece"]["NumberOfPolys"] == "0"
    assert back["verts"] == [[0], [1], [2], [3]] and back["polys"] == []
    assert back["point"]["normal"].shape == (4, 3)


def test_vtp_refuses_a_data_array_of_the_wrong_length(tmp_path):
    path = tmp_path / "d.vtp"
    with pytest.raises(InvalidDefinition, match="'flap'") as cell:
        write_vtp(path, SQUARE, [[0, 1, 2, 3]], cell_data={"flap": [1, 0]})
    assert cell.value.data["field"] == "flap"
    with pytest.raises(InvalidDefinition, match="'normal'") as point:
        write_vtp(path, SQUARE, [[0, 1, 2, 3]], point_data={"normal": [[0.0, 0.0, 1.0]] * 3})
    assert point.value.data["field"] == "normal"
    with pytest.raises(InvalidDefinition, match="'size'"):  # vertex cells: one per point
        write_vtp(path, SQUARE, [], cell_data={"size": [1.0, 2.0]}, verts=True)
    assert not path.exists()


def test_vtp_refuses_what_the_file_cannot_hold(tmp_path):
    path = tmp_path / "e.vtp"
    with pytest.raises(InvalidDefinition, match="points"):
        write_vtp(path, [[0.0, 0.0]], [])
    with pytest.raises(InvalidDefinition, match="points"):
        write_vtp(path, [[0.0, 0.0, np.nan]], [])
    with pytest.raises(InvalidDefinition, match="polygon 0"):
        write_vtp(path, SQUARE, [[0, 1, 4]])
    with pytest.raises(InvalidDefinition, match="polygon 1"):
        write_vtp(path, SQUARE, [[0, 1, 2], [0, 1]])
    with pytest.raises(InvalidDefinition, match="verts"):
        write_vtp(path, SQUARE, [[0, 1, 2]], verts=True)
    with pytest.raises(InvalidDefinition, match="'speed'"):
        write_vtp(path, SQUARE, [], point_data={"speed": [1.0, np.inf, 0.0, 0.0]})
    assert not path.exists()
