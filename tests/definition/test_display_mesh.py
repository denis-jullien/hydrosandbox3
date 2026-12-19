"""`hs.DisplayMesh` and `hs.Craft(display=...)` (live desk design D6, 7.5).

A display mesh is a `.glb` file that the web desk shows. The core never reads it, and it is in
no id of the craft.
"""

import pickle

import pytest
from helpers import BODY_PART, SEC

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition, UnknownKeys

AF = hs.Airfoil.naca4("0012")


def _glb(folder, name="hull.glb"):
    path = folder / name
    path.write_bytes(b"glTF")  # the core never reads the file: any bytes
    return path


def _craft(*display, mount=False):
    parts: list[hs.Part] = [hs.Foil("foil", sections=SEC)]
    if mount:
        parts.append(
            hs.Strut(
                "mast",
                sections=(
                    hs.Section((0.0, 0.0, 0.0), 0.08, AF),
                    hs.Section((0.0, 0.0, 0.4), 0.08, AF),
                ),
                on=hs.Mount("mast_mount", (0.0, 0.0, -0.5)),
            )
        )
    return hs.Craft("small", parts, body=BODY_PART, axes=hs.Axes.BODY, display=display)


def test_display_mesh_path_is_from_the_calling_file(tmp_path):
    folder = tmp_path / "boat"
    folder.mkdir()
    glb = _glb(folder, "probe.glb")
    # The record reads the folder of the file that calls it: run a craft file of the folder.
    source = (
        "import hydrosandbox as hs\n"
        "mesh = hs.DisplayMesh('probe.glb', hs.Placement((-1.0, 0.0, 0.1)))\n"
        "up = hs.DisplayMesh('../boat/probe.glb')\n"
    )
    scope = {}
    exec(compile(source, str(folder / "craft.py"), "exec"), scope)  # noqa: S102
    mesh = scope["mesh"]
    assert mesh.file == "probe.glb" and mesh.located == str(glb.resolve())
    assert scope["up"].located == str(glb.resolve())
    assert mesh.frame == "body" and mesh.placement.at_m == (-1.0, 0.0, 0.1)
    assert pickle.loads(pickle.dumps(mesh)) == mesh
    assert _craft(mesh).display == (mesh,)
    with pytest.raises(InvalidDefinition, match="no file"):
        hs.DisplayMesh(folder / "missing.glb")


def test_display_mesh_is_not_in_the_ids(tmp_path):
    mesh = hs.DisplayMesh(_glb(tmp_path), hs.Placement((-1.0, 0.0, 0.1)))
    plain, shown = _craft(), _craft(mesh)
    assert plain.display == () and shown.display == (mesh,)
    assert shown.ids == plain.ids and shown.id == plain.id
    assert shown.with_parts(hs.Foil("tail", sections=SEC)).display == (mesh,)
    assert pickle.loads(pickle.dumps(shown)).display == (mesh,)


def test_display_mesh_frame_must_exist(tmp_path):
    glb = _glb(tmp_path)
    assert _craft(hs.DisplayMesh(glb, frame="mast_mount"), mount=True).display[0].frame == (
        "mast_mount"
    )
    with pytest.raises(UnknownKeys, match="did you mean mast_mount") as caught:
        _craft(hs.DisplayMesh(glb, frame="mast_mnt"), mount=True)
    assert caught.value.data["nearest"] == "mast_mount"
    with pytest.raises(UnknownKeys) as caught:
        _craft(hs.DisplayMesh(glb, frame="nowhere"))
    assert caught.value.data["known"] == ["body"]


def test_display_mesh_file_must_end_with_glb(tmp_path):
    (tmp_path / "hull.stl").write_bytes(b"x")
    with pytest.raises(InvalidDefinition, match=r"\.glb"):
        hs.DisplayMesh(tmp_path / "hull.stl")


def test_display_mesh_placement_is_turned_with_the_craft_axes(tmp_path):
    mesh = hs.DisplayMesh(_glb(tmp_path), hs.Placement((-1.0, 0.0, 0.1)))
    file_axes = hs.Axes("+x", "-y", "-z")  # x forward, y to port, z up
    foil = hs.Foil(
        "foil",
        sections=(hs.Section((0.0, 0.4, -0.45), 0.1, AF), hs.Section((0.0, -0.4, -0.45), 0.1, AF)),
    )
    craft = hs.Craft("small", [foil], body=BODY_PART, axes=file_axes, display=[mesh])
    assert craft.display[0].placement.at_m == (-1.0, -0.0, -0.1)
    assert craft.display[0].placement != mesh.placement
