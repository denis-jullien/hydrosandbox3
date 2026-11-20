# tests/export/test_pictures.py
import importlib
import json
import shutil
import struct

import pytest

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition


@pytest.mark.skipif(shutil.which("pvpython") is None, reason="ParaView is not installed")
def test_pictures_are_written(tmp_path):
    v = hs.reference_boat()
    m = hs.mesh(v, hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))
    hs.export.paraview(m, tmp_path)
    files = hs.export.pictures(tmp_path, views=("iso", "top"))
    assert [f.name for f in files] == ["mesh_iso.png", "mesh_top.png"]
    assert all(f.stat().st_size > 10_000 for f in files)


# Tests added after the brief: the behaviours that the brief mandates and its tests do not cover.

# `hs.export.pictures` is the function; this is the module of the same name.
PICTURES = importlib.import_module("hydrosandbox.export.pictures")
SLEEP = shutil.which("sleep")


def _exported(folder):
    v = hs.reference_boat()
    m = hs.mesh(v, hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))
    hs.export.paraview(m, folder)
    return folder


def _fake_pvpython(tmp_path, monkeypatch, body):
    """Put a `pvpython` shell script, and nothing else, on the PATH."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    fake = bin_ / "pvpython"
    fake.write_text("#!/bin/sh\n" + body + "\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_))
    return fake


@pytest.mark.skipif(shutil.which("pvpython") is None, reason="ParaView is not installed")
def test_pictures_side_and_front_are_1600_by_1000(tmp_path):
    folder = _exported(tmp_path)
    files = hs.export.pictures(folder, views=("side", "front"))
    assert [f.name for f in files] == ["mesh_side.png", "mesh_front.png"]
    for f in files:
        head = f.read_bytes()[:24]
        assert head[:8] == b"\x89PNG\r\n\x1a\n"
        assert struct.unpack(">II", head[16:24]) == (1600, 1000)


def test_pictures_without_pvpython(tmp_path, monkeypatch):
    folder = _exported(tmp_path / "run")
    monkeypatch.setattr(shutil, "which", lambda name, *args, **kwargs: None)
    with pytest.raises(InvalidDefinition, match="pvpython is not on the PATH"):
        hs.export.pictures(folder)


def test_pictures_runs_pvpython_off_screen_with_the_folder_and_the_views(tmp_path, monkeypatch):
    folder = _exported(tmp_path / "run")
    record = tmp_path / "argv.txt"
    # The fake writes its arguments, one on each line, then the two pictures. $4 is the folder.
    _fake_pvpython(tmp_path, monkeypatch, (
        f'printf "%s\\n" "$@" > {record}\n'
        f'echo x > "$4/mesh_top.png"\n'
        f'echo x > "$4/mesh_iso.png"'
    ))
    files = hs.export.pictures(folder, views=("top", "iso"))
    assert [f.name for f in files] == ["mesh_top.png", "mesh_iso.png"]
    lines = record.read_text()
    assert lines.startswith("--force-offscreen-rendering\n-c\n")
    request = json.loads(lines.rstrip("\n").rsplit("\n", 1)[-1])
    assert [view[0] for view in request["views"]] == ["top", "iso"]
    assert request["size_px"] == [1600, 1000]
    assert str(folder.resolve()) + "\n" in lines


def test_pictures_reports_the_error_text_of_pvpython(tmp_path, monkeypatch):
    folder = _exported(tmp_path / "run")
    _fake_pvpython(tmp_path, monkeypatch, 'echo "no display found" >&2\nexit 3')
    with pytest.raises(InvalidDefinition, match="no display found") as error:
        hs.export.pictures(folder, views=("top",))
    assert error.value.data["returncode"] == 3


def test_pictures_reports_a_missing_picture_and_a_timeout(tmp_path, monkeypatch):
    folder = _exported(tmp_path / "run")
    (folder / "mesh_top.png").write_text("old")  # an old picture does not count
    _fake_pvpython(tmp_path, monkeypatch, "exit 0")
    with pytest.raises(InvalidDefinition, match="did not write mesh_top.png"):
        hs.export.pictures(folder, views=("top",))
    (tmp_path / "bin" / "pvpython").write_text(f"#!/bin/sh\nexec {SLEEP} 5\n")
    monkeypatch.setattr(PICTURES, "_TIMEOUT_S", 0.2)
    with pytest.raises(InvalidDefinition, match="longer than 0.2 s"):
        hs.export.pictures(folder, views=("top",))


def test_pictures_refuses_bad_views_and_a_folder_with_no_index(tmp_path):
    folder = _exported(tmp_path / "run")
    with pytest.raises(InvalidDefinition, match="unknown view 'back', give one of iso, top, side, front"):
        hs.export.pictures(folder, views=("iso", "back"))
    with pytest.raises(InvalidDefinition, match="is a str"):
        hs.export.pictures(folder, views="iso")
    with pytest.raises(InvalidDefinition, match="two times"):
        hs.export.pictures(folder, views=("top", "top"))
    with pytest.raises(InvalidDefinition, match="no index.json"):
        hs.export.pictures(tmp_path / "empty")
