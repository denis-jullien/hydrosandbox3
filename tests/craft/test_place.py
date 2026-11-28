# tests/craft/test_place.py
"""Placed pieces, the mirror and a variant (design 12).

The mirror tests check physical facts with the core (the upper side, the loft, the motion of a
joint, the eta of a flap), not only the result of the reflection functions of the loader.
"""

import math
import shutil
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.craft.geometry import Rows, point, upper_side
from hydrosandbox.craft.place import reflect, reflected_axis
from hydrosandbox.errors import InvalidCraft, InvalidGeometry
from hydrosandbox.mesh.loft import Loft, loft
from hydrosandbox.mesh.plan import station_eta
from hydrosandbox.mesh.stations import station_frames

DATA = Path(__file__).resolve().parent / "data" / "twin"
TWIN = DATA / "twin.yaml"
TWIN_NARROW = DATA / "twin_narrow.yaml"
PIECE = DATA / "aft.yaml"
MIRROR = np.diag([1.0, -1.0, 1.0])

HEAD = "header:\n  format: 1\n"
BODY = "body:\n  mass_kg: 70\n  cg_m: [0.0, 0.0, 0.0]\n  gyration_m: [0.5, 0.7, 0.7]\n"
COLUMNS = "le_x_m,le_y_m,le_z_m,chord_m,twist_deg,section\n"
STRUT_ROWS = COLUMNS + "0.0,0.0,0.0,0.08,0,naca:0012\n0.0,0.0,0.4,0.08,0,naca:0012\n"


def _write(folder: Path, **files: str) -> None:
    """Write files: `name_yaml="..."` gives `name.yaml`, `name_csv` gives `name.stations.csv`."""
    for name, text in files.items():
        stem, kind = name.rsplit("_", 1)
        (folder / (f"{stem}.yaml" if kind == "yaml" else f"{stem}.stations.csv")).write_text(text)


def _errors(error: pytest.ExceptionInfo[InvalidCraft]) -> list[dict[str, object]]:
    errors = error.value.data["errors"]
    assert isinstance(errors, list)
    return errors


def _line(path: Path, text: str) -> int:
    """The line (from 1) of the first line of the file that is `text` after its indent."""
    lines = [line.split("#")[0].strip() for line in path.read_text().splitlines()]
    return lines.index(text) + 1


def _edges(part: hs.Foil | hs.Strut) -> np.ndarray:
    return np.array([s.le_m for s in part.sections])


def _origin(frames: hs.FrameTree, name: str) -> np.ndarray:
    """The origin of a frame in body axes at zero joint angles."""
    return frames.pose(hs.Frame(name)).apply([0.0, 0.0, 0.0])


def _te(part: hs.Foil | hs.Strut) -> np.ndarray:
    """The trailing edge of each section of the built part, by the station rule of the core."""
    count = len(part.sections)
    return np.array([point({"p": Rows(part, k, 1)}, "p.first.te") for k in range(count)])


def _same_surface(port: Loft, stbd: Loft) -> bool:
    """The loft `port` is the mirror image of the loft `stbd`: the same points after y -> -y,
    and the same faces (each quad and each triangle as a set of points)."""
    image = stbd.points @ MIRROR
    if port.points.shape != image.shape:
        return False
    gap = np.linalg.norm(port.points[:, None, :] - image[None, :, :], axis=2)
    if not (np.all(gap.min(axis=1) < 1e-12) and np.all(gap.min(axis=0) < 1e-12)):
        return False
    index = gap.argmin(axis=1)  # the starboard point of each port point
    return all({frozenset(index[f]) for f in getattr(port, kind)}
               == {frozenset(f) for f in getattr(stbd, kind)} for kind in ("quads", "tris"))


# The mirrored pair of the twin craft


def test_a_mirrored_piece_gives_two_copies_with_the_side_in_each_name():
    vessel = hs.craft.load(TWIN).vessel
    parts = vessel.parts
    assert {"rudder_stbd", "rudder_port", "elevator_stbd", "elevator_port", "rake_stbd",
            "rake_port"} <= set(parts._fields)
    assert parts._fields == (
        "body", "front_foil", "rudder_stbd", "elevator_stbd", "rudder_port", "elevator_port",
        "rake_stbd", "yaw_stbd", "flap_stbd", "rake_port", "yaw_port", "flap_port")
    assert {str(f) for f in vessel.frames.frames()} == {
        "body", "rake_stbd", "yaw_stbd", "rake_port", "yaw_port"}
    # Each copy has its own servos: the flap of each elevator and the joints of each copy.
    assert parts.elevator_stbd.flaps[0].angle == parts.flap_stbd.angle
    assert parts.elevator_port.flaps[0].angle == parts.flap_port.angle
    rake = vessel.frames.joint(hs.Frame("rake_port"))
    assert rake is not None and rake.angle == parts.rake_port.angle
    assert parts.rudder_port.frame == hs.Frame("yaw_port")
    assert vessel.frames.parent(hs.Frame("yaw_port")) == hs.Frame("rake_port")


def test_the_port_copy_is_the_mirror_image():
    parts = hs.craft.load(TWIN).vessel.parts
    for name in ("rudder", "elevator"):
        stbd, port = getattr(parts, f"{name}_stbd"), getattr(parts, f"{name}_port")
        # Each leading edge of the port copy is that of the starboard copy with y -> -y, in
        # the reverse order.
        assert np.array_equal(_edges(port), (_edges(stbd) @ MIRROR)[::-1])
        # The loft of the core: the port surface is the mirror image of the starboard surface,
        # and its faces point out of the part (a positive volume).
        assert _same_surface(loft(port), loft(stbd))
        assert loft(port).volume_m3() > 0.0 and loft(stbd).volume_m3() > 0.0
    assert upper_side(parts.elevator_stbd) == "up"
    assert upper_side(parts.elevator_port) == "up"
    # The rudder: the upper side of the port copy is the mirror of that of the starboard copy.
    assert (upper_side(parts.rudder_stbd), upper_side(parts.rudder_port)) == ("starboard", "port")
    # The airfoil of each section and the chord do not change.
    assert [s.chord_m for s in parts.elevator_port.sections] == [0.07, 0.08, 0.06]
    assert {s.airfoil.name for s in parts.elevator_port.sections} == {"NACA 4412"}


def test_a_positive_twist_and_a_positive_flap_keep_their_sense_on_the_port_copy():
    parts = hs.craft.load(TWIN).vessel.parts
    stbd, port = parts.elevator_stbd, parts.elevator_port
    # The twist of each port section equals that of its starboard image.
    assert [s.twist_rad for s in stbd.sections] == [math.radians(t) for t in (1, 2, 3)]
    assert [s.twist_rad for s in port.sections] == [math.radians(t) for t in (3, 2, 1)]
    # A positive twist moves the trailing edge down (toward the lower side) on both copies,
    # by the same amount at a station and at its image.
    drop_stbd = (_te(stbd) - _edges(stbd))[:, 2]
    drop_port = (_te(port) - _edges(port))[:, 2]
    assert np.all(drop_stbd > 0.0) and np.all(drop_port > 0.0)
    assert np.allclose(drop_port, drop_stbd[::-1], rtol=0.0, atol=1e-15)
    # The upper direction c x m is up at each station of both copies: a positive flap angle
    # (right-hand about m) moves the trailing edge down on both.
    assert np.all(station_frames(stbd).u()[:, 2] < 0.0)
    assert np.all(station_frames(port).u()[:, 2] < 0.0)
    # The flap: eta [0.0, 0.4] of the file is counted from the first row as written. On the port
    # copy the rows are reversed: the flap covers the mirror image of the starboard region.
    flap_stbd, flap_port = stbd.flaps[0], port.flaps[0]
    assert (flap_stbd.eta_from, flap_stbd.eta_to) == (0.0, 0.4)
    assert (flap_port.eta_from, flap_port.eta_to) == pytest.approx((0.6, 1.0), abs=1e-15)
    assert flap_port.hinge_x_over_c == flap_stbd.hinge_x_over_c == 0.75

    def span_y(part: hs.Foil, low: float, high: float) -> list[float]:
        eta, y = station_eta(part), _edges(part)[:, 1]
        return sorted(float(np.interp(e, eta, y)) for e in (low, high))

    region_stbd = span_y(stbd, flap_stbd.eta_from, flap_stbd.eta_to)
    region_port = span_y(port, flap_port.eta_from, flap_port.eta_to)
    assert region_port == pytest.approx(sorted(-y for y in region_stbd), abs=1e-12)
    assert region_stbd[0] == pytest.approx(0.6 - 0.20)  # the port end of the starboard elevator


def _motion(vessel: hs.Vessel, frame: str, angles: dict[str, float]) -> hs.Pose:
    parts = vessel.parts
    return vessel.frames.motion(hs.Frame(frame), {
        getattr(parts, name).angle: value for name, value in angles.items()})


def test_equal_rake_commands_lift_both_noses():
    vessel = hs.craft.load(TWIN).vessel
    for side in ("stbd", "port"):
        joint = vessel.frames.joint(hs.Frame(f"rake_{side}"))
        assert joint is not None and joint.axis == (0.0, 1.0, 0.0)
    # A small positive rake on each copy: the leading edge of each elevator goes up, its
    # trailing edge goes down, by the same amounts on the two copies.
    moves = {}
    for side in ("stbd", "port"):
        part = getattr(vessel.parts, f"elevator_{side}")
        motion = _motion(vessel, f"yaw_{side}", {f"rake_{side}": 0.01, f"yaw_{side}": 0.0})
        le, te = _edges(part), _te(part)
        moves[side] = (motion.apply(le) - le)[:, 2], (motion.apply(te) - te)[:, 2]
        assert np.all(moves[side][0] < 0.0) and np.all(moves[side][1] > 0.0)
    assert np.allclose(moves["port"][0], moves["stbd"][0][::-1], rtol=0.0, atol=1e-15)
    assert np.allclose(moves["port"][1], moves["stbd"][1][::-1], rtol=0.0, atol=1e-15)


def test_antisymmetric_rudders_turn_the_craft_the_same_way():
    vessel = hs.craft.load(TWIN).vessel
    for side in ("stbd", "port"):
        joint = vessel.frames.joint(hs.Frame(f"yaw_{side}"))
        assert joint is not None and joint.axis == (0.0, 0.0, 1.0)
    # A positive yaw angle moves the trailing edge of both rudders to port (-y), by the same
    # amount: the two rudders turn the craft one way.
    moves = {}
    for side in ("stbd", "port"):
        part = getattr(vessel.parts, f"rudder_{side}")
        motion = _motion(vessel, f"yaw_{side}", {f"rake_{side}": 0.0, f"yaw_{side}": 0.01})
        te = _te(part)
        moves[side] = (motion.apply(te) - te)[:, 1]
        assert np.all(moves[side] < 0.0)
    assert np.allclose(moves["port"], moves["stbd"][::-1], rtol=0.0, atol=1e-15)


def test_a_joint_with_no_mirror_command_gives_mirror_motions(tmp_path):
    shutil.copytree(DATA, tmp_path, dirs_exist_ok=True)
    piece = tmp_path / "aft.yaml"
    piece.write_text(piece.read_text().replace(", mirror_command: antisymmetric", ""))
    vessel = hs.craft.load(tmp_path / "twin.yaml").vessel
    joint = vessel.frames.joint(hs.Frame("yaw_port"))
    assert joint is not None and joint.axis == (0.0, 0.0, -1.0)
    moves = {}
    for side in ("stbd", "port"):
        part = getattr(vessel.parts, f"rudder_{side}")
        motion = _motion(vessel, f"yaw_{side}", {f"rake_{side}": 0.0, f"yaw_{side}": 0.01})
        te = _te(part)
        moves[side] = (motion.apply(te) - te)[:, 1]
    assert np.all(moves["stbd"] < 0.0) and np.all(moves["port"] > 0.0)  # mirror images


def test_symmetric_written_is_the_default(tmp_path):
    shutil.copytree(DATA, tmp_path, dirs_exist_ok=True)
    piece = tmp_path / "aft.yaml"
    text = piece.read_text()
    piece.write_text(text.replace(", mirror_command: antisymmetric", ""))
    default = hs.craft.load(tmp_path / "twin.yaml").vessel
    piece.write_text(text.replace("mirror_command: antisymmetric", "mirror_command: symmetric"))
    written = hs.craft.load(tmp_path / "twin.yaml").vessel
    assert written.id == default.id


def test_antisymmetric_on_a_rake_axis_pitches_the_two_copies_in_opposite_directions(tmp_path):
    # The trap of ruling V21: on an axis along y, `antisymmetric` gives the port joint the axis
    # (0, -1, 0); equal commands then lift the nose of one elevator and drop the other.
    shutil.copytree(DATA, tmp_path, dirs_exist_ok=True)
    piece = tmp_path / "aft.yaml"
    piece.write_text(piece.read_text().replace(
        "joint: {axis: [0, 1, 0], servo: rake}",
        "joint: {axis: [0, 1, 0], servo: rake, mirror_command: antisymmetric}"))
    vessel = hs.craft.load(tmp_path / "twin.yaml").vessel
    joint = vessel.frames.joint(hs.Frame("rake_port"))
    assert joint is not None and joint.axis == (0.0, -1.0, 0.0)
    pitch = {}  # the change of z(leading edge) - z(trailing edge): < 0 is nose up
    for side in ("stbd", "port"):
        part = getattr(vessel.parts, f"elevator_{side}")
        motion = _motion(vessel, f"yaw_{side}", {f"rake_{side}": 0.01, f"yaw_{side}": 0.0})
        le, te = _edges(part), _te(part)
        pitch[side] = (motion.apply(le) - le)[:, 2] - (motion.apply(te) - te)[:, 2]
    assert np.all(pitch["stbd"] < 0.0) and np.all(pitch["port"] > 0.0)  # nose up, nose down
    # Opposite to first order in the angle (the terms in angle**2 keep their sign).
    assert np.allclose(pitch["port"], -pitch["stbd"][::-1], rtol=0.0, atol=0.01 ** 2 * 0.08)


def test_a_canted_axis_with_each_rule():
    assert reflected_axis((0.1, 0.2, 0.9), antisymmetric=True) == (0.1, -0.2, 0.9)
    assert reflected_axis((0.1, 0.2, 0.9), antisymmetric=False) == (-0.1, 0.2, -0.9)


def test_reflect_gives_the_mirror_image_in_the_reverse_order():
    rows = (hs.Section((0.1, 0.2, 0.3), 0.1, hs.Airfoil.naca4("0012"), 0.01, declared_at="a:2"),
            hs.Section((0.0, 0.5, 0.3), 0.2, hs.Airfoil.naca4("4412"), 0.02, declared_at="a:3"))
    image = reflect(rows)
    assert [s.le_m for s in image] == [(0.0, -0.5, 0.3), (0.1, -0.2, 0.3)]
    assert [(s.chord_m, s.twist_rad, s.declared_at) for s in image] == [
        (0.2, 0.02, "a:3"), (0.1, 0.01, "a:2")]
    assert image[0].airfoil is rows[1].airfoil
    assert reflect(image) == rows


def test_first_names_the_reflected_station_on_the_port_copy():
    vessel = hs.craft.load(TWIN).vessel
    parts, frames = vessel.parts, vessel.frames
    # The rake frame is at `rudder.first.le` inside the piece: the top of the rudder.
    stbd, port = _origin(frames, "rake_stbd"), _origin(frames, "rake_port")
    assert np.array_equal(port, stbd @ MIRROR)
    assert np.array_equal(stbd, parts.rudder_stbd.sections[0].le_m)
    # On the port copy the first row as written is the last section of the reversed part.
    assert np.array_equal(port, parts.rudder_port.sections[-1].le_m)


def test_the_top_file_names_a_point_of_a_copy_by_its_final_name(tmp_path):
    shutil.copytree(DATA, tmp_path, dirs_exist_ok=True)
    top = tmp_path / "twin.yaml"
    top.write_text(top.read_text().replace("use:", (
        "  tip:\n    kind: radar\n    position_m: elevator_port.first.le\n"
        "  mid:\n    kind: radar\n    position_m: [elevator_port.at(0.25).te.x, "
        "elevator_port.at(0.25).te.y, elevator_stbd.at(0.25).te.z]\n"
        "\nuse:")))
    parts = hs.craft.load(top).vessel.parts
    # `first` of the port copy is the image of the first row as written: its last section.
    assert parts.tip.position_m == parts.elevator_port.sections[-1].le_m
    assert np.array_equal(np.array(parts.tip.position_m),
                          np.array(parts.elevator_stbd.sections[0].le_m) @ MIRROR)
    # at(0.25) of the port copy is the image of at(0.25) of the starboard copy.
    stbd = point({"e": parts.elevator_stbd}, "e.at(0.25).te")
    assert np.allclose(parts.mid.position_m, stbd @ MIRROR, rtol=0.0, atol=1e-15)
    eta = station_eta(parts.elevator_port)  # and it is at eta 0.75 of the built port part
    assert np.allclose(parts.mid.position_m, point({"e": parts.elevator_port}, "e.at(0.75).te"),
                       rtol=0.0, atol=1e-15)
    assert eta[0] == 0.0


def test_a_point_inside_a_piece_is_moved_one_time():
    vessel = hs.craft.load(TWIN).vessel
    parts, frames = vessel.parts, vessel.frames
    at = np.array([-0.9, 0.6, 0.0])  # use.at_m of twin.yaml
    # The frame at `rudder.first.le` of the piece: the place of the row in the piece, moved.
    assert np.allclose(_origin(frames, "rake_stbd"), at + [-0.02, 0.0, 0.05], rtol=0, atol=1e-15)
    joint = frames.joint(hs.Frame("rake_stbd"))
    assert joint is not None and np.allclose(joint.at_m, at + [-0.02, 0.0, 0.05])
    # The cells `rudder.last.le.z` of the elevator: the foot of the rudder in the piece, moved.
    assert [s.le_m[2] for s in parts.elevator_stbd.sections] == [0.45, 0.45, 0.45]
    assert [s.le_m[1] for s in parts.elevator_stbd.sections] == pytest.approx(
        [0.6 - 0.20, 0.6, 0.6 + 0.25])


PIECE_PARTS = (
    "header:\n  format: 1\n"
    "shafts:\n  motor: {time_constant_s: 0.1, limits_revps: [0, 50]}\n"
    "parts:\n"
    "  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n"
    "  ballast:\n    kind: point_mass\n    mass_kg: 2\n    position_m: rudder.last.qc\n"
    "  lamp:\n    kind: radar\n    position_m: {in: body, at_m: [0.1, 0.2, 0.3]}\n"
    "    boresight: [0, 0.6, 0.8]\n"
    "  prop:\n    kind: propeller\n    shaft: motor\n    diameter_m: 0.1\n"
    "    position_m: [rudder.last.le.x - 0.1, 0.05, rudder.last.le.z]\n"
    "    axis: [1, 0.1, 0]\n")


def test_positions_and_directions_of_a_piece(tmp_path):
    _write(tmp_path, top_yaml=HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n"
           "    at_m: [-1.0, 0.5, 0.1]\n    mirror: true\n", aft_yaml=PIECE_PARTS,
           rudder_csv=STRUT_ROWS)
    parts = hs.craft.load(tmp_path / "top.yaml").vessel.parts
    at = np.array([-1.0, 0.5, 0.1])
    assert np.allclose(parts.ballast_stbd.position_m, at + [-0.02, 0.0, 0.4], rtol=0, atol=1e-15)
    assert np.allclose(parts.lamp_stbd.position_m, at + [0.1, 0.2, 0.3], rtol=0, atol=1e-15)
    assert np.allclose(parts.prop_stbd.position_m, at + [-0.1, 0.05, 0.4], rtol=0, atol=1e-15)
    for name in ("ballast", "lamp", "prop"):
        stbd = np.array(getattr(parts, f"{name}_stbd").position_m)
        assert np.array_equal(getattr(parts, f"{name}_port").position_m, tuple(stbd @ MIRROR))
    # A direction of the reflected copy is the mirror image.
    assert parts.lamp_port.boresight == (0.0, -0.6, 0.8)
    assert parts.prop_port.axis == (1.0, -0.1, 0.0)
    assert parts.prop_port.shaft_speed == parts.motor_port.speed


def test_body_inside_a_piece_means_the_frame_of_the_placement(tmp_path):
    piece = (HEAD + "servos:\n  rake: {time_constant_s: 0.05, limits_deg: [-5, 5]}\n"
             "frames:\n  rake:\n    at_m: [0.1, 0.0, 0.2]\n"
             "    joint: {axis: [0, 1, 0], servo: rake}\n"
             "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n"
             "  fin:\n    kind: strut\n    frame: rake\n    stations: rudder.stations.csv\n")
    top = (HEAD + BODY + "frames:\n  mount:\n    at_m: [-0.5, 0.25, 0.0]\n"
           "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, 0.1]\n    frame: mount\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    vessel = hs.craft.load(tmp_path / "top.yaml").vessel
    frames, parts = vessel.frames, vessel.parts
    assert parts.rudder.frame == hs.Frame("mount")  # no frame: `body` of the piece
    assert parts.fin.frame == hs.Frame("rake")
    assert frames.parent(hs.Frame("rake")) == hs.Frame("mount")
    # The frame is at use.at_m + at_m in body axes; FrameTree takes it in its parent `mount`.
    assert np.allclose(_origin(frames, "rake"), [-0.9, 0.5, 0.3], rtol=0, atol=1e-15)
    joint = frames.joint(hs.Frame("rake"))
    assert joint is not None
    assert np.allclose(joint.at_m, [-0.9 + 0.5, 0.5 - 0.25, 0.3], rtol=0, atol=1e-15)
    # A piece with no mirror keeps the names of its things.
    assert {"rudder", "fin", "rake"} <= set(parts._fields)
    assert parts.rudder.sections[0].le_m == (-1.0, 0.5, 0.1)


def test_a_frame_of_the_piece_under_another_frame_keeps_its_numbers_and_is_mirrored(tmp_path):
    piece = (HEAD + "frames:\n  base:\n    at_m: [0.1, 0.2, 0.0]\n"
             "  arm:\n    parent: base\n    at_m: [0.0, 0.3, 0.1]\n"
             "parts:\n  rudder:\n    kind: strut\n    frame: arm\n"
             "    stations: rudder.stations.csv\n")
    top = HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, 0.1]\n" \
        "    mirror: true\n"
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    frames = hs.craft.load(tmp_path / "top.yaml").vessel.frames
    arm_stbd, arm_port = frames.joint(hs.Frame("arm_stbd")), frames.joint(hs.Frame("arm_port"))
    assert arm_stbd is not None and arm_port is not None
    assert arm_stbd.at_m == (0.0, 0.3, 0.1)
    assert arm_port.at_m == (0.0, -0.3, 0.1)
    assert np.allclose(_origin(frames, "arm_port"), [-0.9, -1.0, 0.2], rtol=0, atol=1e-15)


def test_a_symmetric_foil_of_a_piece_has_its_centre_plane_in_the_piece(tmp_path):
    piece = (HEAD + "parts:\n  wing:\n    kind: foil\n    symmetric: true\n"
             "    stations: wing.stations.csv\n")
    rows = COLUMNS + "0.0,0.0,0.4,0.1,0,naca:4412\n0.0,0.2,0.4,0.08,0,naca:4412\n"
    top = HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, 0.0]\n" \
        "    mirror: true\n"
    _write(tmp_path, top_yaml=top, aft_yaml=piece, wing_csv=rows)
    parts = hs.craft.load(tmp_path / "top.yaml").vessel.parts
    assert [s.le_m[1] for s in parts.wing_stbd.sections] == pytest.approx([0.3, 0.5, 0.7])
    assert [s.le_m[1] for s in parts.wing_port.sections] == pytest.approx([-0.7, -0.5, -0.3])
    assert upper_side(parts.wing_port) == upper_side(parts.wing_stbd) == "up"


def test_declared_at_of_both_copies_is_the_line_in_the_piece():
    craft = hs.craft.load(TWIN)
    parts = craft.vessel.parts
    for side in ("stbd", "port"):
        assert getattr(parts, f"rudder_{side}").declared_at == f"{PIECE}:{_line(PIECE, 'rudder:')}"
        assert getattr(parts, f"rake_{side}").declared_at == (
            f"{PIECE}:{_line(PIECE, 'rake: {time_constant_s: 0.05, limits_deg: [-10, 10]}')}")
        assert craft.vessel.frames.declared_at(hs.Frame(f"yaw_{side}")) == (
            f"{PIECE}:{_line(PIECE, 'yaw:')}")
        flap = getattr(parts, f"elevator_{side}").flaps[0]
        assert flap.declared_at == (
            f"{PIECE}:{_line(PIECE, 'flap: {servo: flap, hinge_x_over_c: 0.75, eta: [0.0, 0.4]}')}")
    table = DATA / "elevator.stations.csv"
    assert [s.declared_at for s in parts.elevator_port.sections] == [
        f"{table}:4", f"{table}:3", f"{table}:2"]


# The checks of the names and of the side


def test_a_name_clash_names_both_places(tmp_path):
    piece = HEAD + "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n"
    top = (HEAD + BODY + "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n"
           "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.0, 0.0]\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    with pytest.raises(InvalidCraft, match="rudder") as error:
        hs.craft.load(tmp_path / "top.yaml")
    (entry,) = _errors(error)
    top_file, piece_file = tmp_path / "top.yaml", tmp_path / "aft.yaml"
    assert entry["kind"] == "DuplicateName"
    assert (entry["file"], entry["line"]) == (str(piece_file), 4)
    assert f"{top_file}:{_line(top_file, 'rudder:')}" in str(entry["message"])
    assert f"{piece_file}:4" in str(entry["message"])


def test_a_servo_and_a_part_of_one_name_in_a_piece_give_one_error(tmp_path):
    # The two things are in one piece placed one time: the error is the error of the piece,
    # with no second line that speaks of two `use` entries.
    piece = (HEAD + "servos:\n  rudder: {time_constant_s: 0.05, limits_deg: [-10, 10]}\n"
             "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n")
    top = HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.0, 0.0]\n"
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    with pytest.raises(InvalidCraft, match="rudder") as error:
        hs.craft.load(tmp_path / "top.yaml")
    (entry,) = _errors(error)
    piece_file = tmp_path / "aft.yaml"
    assert (entry["kind"], entry["file"], entry["path"]) == (
        "DuplicateName", str(piece_file), ["parts", "rudder"])
    assert "a servo" in str(entry["message"])
    assert "placed by the `use` entries" not in str(error.value)


def test_two_mirrored_pieces_with_one_name_clash(tmp_path):
    piece = HEAD + "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n"
    top = (HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, 0.0]\n"
           "    mirror: true\n  mid:\n    file: aft.yaml\n    at_m: [0.0, 0.5, 0.0]\n"
           "    mirror: true\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    with pytest.raises(InvalidCraft, match="placed one time, or as a mirrored pair") as error:
        hs.craft.load(tmp_path / "top.yaml")
    # One error for the two `use` entries, at the second, with the line of each entry.
    (entry,) = _errors(error)
    top_file = tmp_path / "top.yaml"
    assert (entry["kind"], entry["file"], entry["path"]) == (
        "DuplicateName", str(top_file), ["use", "mid", "file"])
    assert f"`aft` ({top_file}:{_line(top_file, 'aft:')})" in str(entry["message"])
    assert f"`mid` ({top_file}:{_line(top_file, 'mid:')})" in str(entry["message"])


def test_one_piece_file_placed_two_times_with_no_mirror(tmp_path):
    piece = HEAD + "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n"
    top = (HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, 0.0]\n"
           "  mid:\n    file: aft.yaml\n    at_m: [0.0, 0.5, 0.0]\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    with pytest.raises(InvalidCraft, match="placed one time, or as a mirrored pair with "
                       "`mirror: true`") as error:
        hs.craft.load(tmp_path / "top.yaml")
    (entry,) = _errors(error)
    assert (entry["line"], entry["path"]) == (12, ["use", "mid", "file"])
    assert "`aft`" in str(entry["message"]) and "`rudder`" in str(entry["message"])


def test_a_piece_placed_two_times_gives_its_errors_one_time(tmp_path):
    piece = HEAD + "parts:\n  rudder:\n    kind: strut\n    frame: nowhere\n" \
        "    stations: rudder.stations.csv\n"
    top = (HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, 0.0]\n"
           "    mirror: true\n  mid:\n    file: aft.yaml\n    at_m: [0.0, 0.5, 0.0]\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(tmp_path / "top.yaml")
    assert [(e["kind"], e["line"]) for e in _errors(error)] == [("UnknownName", 6)]


def test_a_servo_of_the_top_file_in_a_mirrored_piece_is_refused(tmp_path):
    piece = (HEAD + "frames:\n  rake:\n    at_m: [0, 0, 0]\n"
             "    joint: {axis: [0, 1, 0], servo: rake}\n"
             "parts:\n  rudder:\n    kind: strut\n    frame: rake\n"
             "    stations: rudder.stations.csv\n")
    top = (HEAD + BODY + "servos:\n  rake: {time_constant_s: 0.05, limits_deg: [-5, 5]}\n"
           "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, 0.0]\n    mirror: true\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    with pytest.raises(InvalidCraft, match="share one servo") as error:
        hs.craft.load(tmp_path / "top.yaml")
    (entry,) = _errors(error)
    assert entry["kind"] == "SharedServo"
    assert (entry["file"], entry["line"]) == (str(tmp_path / "aft.yaml"), 6)
    assert entry["path"] == ["frames", "rake", "joint", "servo"]
    # With no mirror, the piece can use a servo of the top file: one copy, one servo.
    (tmp_path / "top.yaml").write_text(top.replace("    mirror: true\n", ""))
    vessel = hs.craft.load(tmp_path / "top.yaml").vessel
    joint = vessel.frames.joint(hs.Frame("rake"))
    assert joint is not None and joint.angle == vessel.parts.rake.angle


@pytest.mark.parametrize("y", ["0.0", "-0.3"])
def test_a_mirrored_piece_must_be_on_the_starboard_side(tmp_path, y):
    piece = HEAD + "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n"
    top = (HEAD + BODY + f"use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, {y}, 0.0]\n"
           "    mirror: true\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    with pytest.raises(InvalidGeometry, match="starboard side") as error:
        hs.craft.load(tmp_path / "top.yaml")
    assert error.value.data["kind"] == "MirrorSide"
    assert (error.value.data["file"], error.value.data["line"]) == (str(tmp_path / "top.yaml"), 10)


def test_a_part_of_a_mirrored_piece_that_crosses_the_centre_plane_is_refused(tmp_path):
    shutil.copytree(DATA, tmp_path, dirs_exist_ok=True)
    top = tmp_path / "twin.yaml"
    top.write_text(top.read_text().replace("beam_m: 1.2", "beam_m: 0.3"))  # elevator y -0.05
    with pytest.raises(InvalidGeometry, match="elevator") as error:
        hs.craft.load(top)
    data = error.value.data
    assert data["kind"] == "MirrorSide"
    assert (data["file"], data["line"]) == (str(tmp_path / "aft.yaml"),
                                            _line(tmp_path / "aft.yaml", "elevator:"))
    assert "y = -0.05" in error.value.message and "elevator_stbd" in error.value.message


def test_mirror_command_in_the_top_file_is_refused(tmp_path):
    top = (HEAD + BODY + "servos:\n  yaw: {time_constant_s: 0.05, limits_deg: [-5, 5]}\n"
           "frames:\n  yaw:\n    at_m: [0, 0, 0]\n"
           "    joint: {axis: [0, 0, 1], servo: yaw, mirror_command: antisymmetric}\n")
    _write(tmp_path, top_yaml=top)
    with pytest.raises(InvalidCraft, match="mirrored piece") as error:
        hs.craft.load(tmp_path / "top.yaml")
    (entry,) = _errors(error)
    assert entry["kind"] == "TopFileKey"
    assert entry["path"] == ["frames", "yaw", "joint", "mirror_command"]
    assert entry["line"] == 12


def test_mirror_command_in_a_piece_with_no_mirror_has_no_effect(tmp_path):
    shutil.copytree(DATA, tmp_path, dirs_exist_ok=True)
    top = tmp_path / "twin.yaml"
    top.write_text(top.read_text().replace("    mirror: true\n", ""))
    vessel = hs.craft.load(top).vessel
    joint = vessel.frames.joint(hs.Frame("yaw"))
    assert joint is not None and joint.axis == (0.0, 0.0, 1.0)
    assert "rudder" in vessel.parts._fields and "rudder_port" not in vessel.parts._fields


def test_errors_of_the_top_file_and_of_a_piece_come_in_one_pass(tmp_path):
    piece = (HEAD + "parts:\n  rudder:\n    kind: strut\n    frame: nowhere\n"
             "    stations: rudder.stations.csv\n  wing:\n    kind: foil\n"
             "    stations: wing.stations.csv\n")
    top = (HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, 0.0]\n"
           "    mirror: yes please\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(tmp_path / "top.yaml")
    found = [(Path(str(e["file"])).name, e["line"], e["kind"]) for e in _errors(error)]
    assert found == [("aft.yaml", 6, "UnknownName"), ("aft.yaml", 10, "TableNotFound"),
                     ("top.yaml", 11, "WrongKind")]


def test_a_piece_cannot_hold_body_use_name_or_mesh(tmp_path):
    piece = (HEAD + BODY + "name: aft\nmesh:\n  dt_s: 0.005\n  reference_speed_ms: 6\n"
             "  speed_range_ms: [4, 10]\n")
    top = HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, 0.0]\n"
    _write(tmp_path, top_yaml=top, aft_yaml=piece)
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(tmp_path / "top.yaml")
    assert [(e["kind"], e["path"]) for e in _errors(error)] == [
        ("UnknownKey", ["body"]), ("UnknownKey", ["name"]), ("UnknownKey", ["mesh"])]


def test_a_piece_file_that_does_not_exist(tmp_path):
    top = HEAD + BODY + "use:\n  aft:\n    file: nowhere.yaml\n    at_m: [-1.0, 0.5, 0.0]\n"
    _write(tmp_path, top_yaml=top)
    with pytest.raises(InvalidCraft, match="nowhere.yaml") as error:
        hs.craft.load(tmp_path / "top.yaml")
    (entry,) = _errors(error)
    assert (entry["kind"], entry["line"], entry["path"]) == (
        "PieceNotFound", 9, ["use", "aft", "file"])


def test_a_piece_placed_on_a_frame_of_itself_is_a_loop(tmp_path):
    piece = (HEAD + "frames:\n  arm:\n    at_m: [0, 0, 0]\n"
             "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n")
    top = (HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, 0.0]\n"
           "    frame: arm\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    with pytest.raises(InvalidCraft, match="arm -> arm") as error:
        hs.craft.load(tmp_path / "top.yaml")
    assert [e["kind"] for e in _errors(error)] == ["Loop"]


def test_a_piece_placed_by_a_point_of_itself_is_a_loop(tmp_path):
    piece = HEAD + "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n"
    top = HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: rudder.last.le\n"
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    with pytest.raises(InvalidCraft, match="placed by a point of itself") as error:
        hs.craft.load(tmp_path / "top.yaml")
    (entry,) = _errors(error)
    assert (entry["kind"], entry["path"]) == ("Loop", ["use", "aft", "at_m"])


# Values


def test_the_values_of_a_piece_are_merged_below_the_top_file(tmp_path):
    piece = (HEAD + "values:\n  chord_m: 0.2\n  depth_m: 0.4\n"
             "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n")
    rows = COLUMNS + "0.0,0.0,0.0,chord_m,0,naca:0012\n0.0,0.0,depth_m,chord_m,0,naca:0012\n"
    top = (HEAD + "values:\n  chord_m: 0.1\n" + BODY
           + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.0, depth_m]\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=rows)
    craft = hs.craft.load(tmp_path / "top.yaml")
    rudder = craft.vessel.parts.rudder
    assert [s.chord_m for s in rudder.sections] == [0.1, 0.1]  # the top file wins
    assert [s.le_m[2] for s in rudder.sections] == pytest.approx([0.4, 0.8])  # a value of the piece
    assert craft.description["values"] == {"chord_m": 0.1, "depth_m": 0.4}
    assert craft.origin(("values", "depth_m")).file == str(tmp_path / "aft.yaml")
    (override,) = craft.overrides
    assert override.path == ("values", "chord_m")
    assert (override.winner.file, override.winner.line) == (str(tmp_path / "top.yaml"), 4)
    assert (override.loser.file, override.loser.line) == (str(tmp_path / "aft.yaml"), 4)


def test_a_piece_can_include_files(tmp_path):
    base = (HEAD + "values:\n  depth_m: 0.4\n"
            "shafts:\n  motor: {time_constant_s: 0.1, limits_revps: [0, 50]}\n")
    piece = ("header:\n  format: 1\n  includes: [aft_base.yaml]\n"
             "values:\n  depth_m: 0.3\n"
             "parts:\n  prop:\n    kind: propeller\n    shaft: motor\n    diameter_m: 0.1\n"
             "    position_m: [0, 0, depth_m]\n")
    top = HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, 0.0]\n" \
        "    mirror: true\n"
    _write(tmp_path, top_yaml=top, aft_yaml=piece, aft_base_yaml=base)
    craft = hs.craft.load(tmp_path / "top.yaml")
    parts = craft.vessel.parts
    assert parts.prop_port.position_m == (-1.0, -0.5, 0.3)
    assert parts.prop_port.shaft_speed == parts.motor_port.speed
    assert parts.motor_stbd.declared_at == f"{tmp_path / 'aft_base.yaml'}:6"
    assert craft.origin(("values", "depth_m")).file == str(tmp_path / "aft.yaml")


def test_a_value_of_a_piece_cannot_read_a_point(tmp_path):
    piece = (HEAD + "values:\n  foot_m: rudder.last.le.z\n"
             "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n")
    top = HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.0, 0.0]\n"
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=STRUT_ROWS)
    with pytest.raises(InvalidCraft, match="cannot read a point") as error:
        hs.craft.load(tmp_path / "top.yaml")
    (entry,) = _errors(error)
    assert (entry["file"], entry["line"], entry["path"]) == (
        str(tmp_path / "aft.yaml"), 4, ["values", "foot_m"])


def test_a_variant_moves_only_what_uses_the_value():
    base, narrow = hs.craft.load(TWIN), hs.craft.load(TWIN_NARROW)
    beam = base.description["values"]["beam_m"]
    assert (beam, narrow.description["values"]["beam_m"]) == (1.2, 1.0)
    shift = (1.0 - beam) / 2
    for name in ("rudder", "elevator"):
        for side, sign in (("stbd", 1.0), ("port", -1.0)):
            old = _edges(getattr(base.vessel.parts, f"{name}_{side}"))
            new = _edges(getattr(narrow.vessel.parts, f"{name}_{side}"))
            assert np.allclose(new[:, 1] - old[:, 1], sign * shift, rtol=0, atol=1e-15)
            assert np.array_equal(new[:, [0, 2]], old[:, [0, 2]])
    assert narrow.vessel.parts.front_foil == base.vessel.parts.front_foil
    (override,) = narrow.overrides
    assert override.path == ("values", "beam_m")
    assert Path(override.winner.file) == TWIN_NARROW and Path(override.loser.file) == TWIN


def test_a_variant_can_swap_the_file_of_a_piece(tmp_path):
    shutil.copytree(DATA, tmp_path, dirs_exist_ok=True)
    short = tmp_path / "aft_short.yaml"
    short.write_text(PIECE.read_text().replace("rudder.stations.csv", "short.stations.csv"))
    (tmp_path / "short.stations.csv").write_text(
        (DATA / "rudder.stations.csv").read_text().replace("0.45", "0.30"))
    variant = tmp_path / "twin_short.yaml"
    variant.write_text("header:\n  format: 1\n  includes: [twin.yaml]\n\n"
                       "use:\n  aft:\n    file: aft_short.yaml\n")
    craft = hs.craft.load(variant)
    parts = craft.vessel.parts
    assert parts.rudder_stbd.sections[-1].le_m[2] == 0.30
    assert [s.le_m[2] for s in parts.elevator_port.sections] == [0.30, 0.30, 0.30]
    assert parts.rudder_port.declared_at == f"{short}:{_line(short, 'rudder:')}"
    (override,) = craft.overrides
    assert override.path == ("use", "aft", "file")


# Fix 1 of the review


TAB = (HEAD + "frames:\n  hinge:\n    at_m: [0.0, 0.0, 0.0]\n"
       "parts:\n  weight: {kind: point_mass, mass_kg: 1, position_m: [0.0, 0.0, 0.1]}\n")


def _with_tab(tmp_path: Path, frame: str) -> Path:
    """The twin craft with a mirrored piece `tab` placed on `frame`. `tab` comes before `aft` in
    `use`: the order of `use` does not matter."""
    shutil.copytree(DATA, tmp_path, dirs_exist_ok=True)
    (tmp_path / "tab.yaml").write_text(TAB)
    top = tmp_path / "twin.yaml"
    top.write_text(top.read_text().replace("use:\n", (
        f"use:\n  tab:\n    file: tab.yaml\n    at_m: [-0.9, 0.7, 0.2]\n    frame: {frame}\n"
        "    mirror: true\n")))
    return top


def test_a_mirrored_piece_on_a_stbd_frame_puts_its_port_copy_on_the_twin(tmp_path):
    vessel = hs.craft.load(_with_tab(tmp_path, "rake_stbd")).vessel
    parts, frames = vessel.parts, vessel.frames
    assert frames.parent(hs.Frame("hinge_stbd")) == hs.Frame("rake_stbd")
    assert frames.parent(hs.Frame("hinge_port")) == hs.Frame("rake_port")
    assert parts.weight_stbd.frame == hs.Frame("rake_stbd")
    assert parts.weight_port.frame == hs.Frame("rake_port")
    assert np.allclose(_origin(frames, "hinge_port"), _origin(frames, "hinge_stbd") @ MIRROR,
                       rtol=0, atol=1e-15)
    # A rake of each side moves only the copy of that side, and the two motions are mirror
    # images (the rake joints give mirror-image motions).
    stbd, port = np.array(parts.weight_stbd.position_m), np.array(parts.weight_port.position_m)
    rake_stbd, rake_port = parts.rake_stbd.angle, parts.rake_port.angle
    moved_stbd = frames.motion(hs.Frame("rake_stbd"), {rake_stbd: 0.01, rake_port: 0.0})
    still_port = frames.motion(hs.Frame("rake_port"), {rake_stbd: 0.01, rake_port: 0.0})
    moved_port = frames.motion(hs.Frame("rake_port"), {rake_stbd: 0.0, rake_port: 0.01})
    assert not np.allclose(moved_stbd.apply(stbd), stbd)
    assert np.array_equal(still_port.apply(port), port)
    assert np.allclose(moved_port.apply(port) - port, (moved_stbd.apply(stbd) - stbd) @ MIRROR,
                       rtol=0, atol=1e-15)


def test_a_mirrored_piece_cannot_name_a_port_frame(tmp_path):
    with pytest.raises(InvalidCraft, match="frame: rake_stbd") as error:
        hs.craft.load(_with_tab(tmp_path, "rake_port"))
    (entry,) = _errors(error)
    assert (entry["kind"], entry["path"]) == ("MirrorFrame", ["use", "tab", "frame"])


def test_a_centre_frame_carries_both_copies(tmp_path):
    top = _with_tab(tmp_path, "mount")
    top.write_text(top.read_text().replace("use:\n", "frames:\n  mount:\n    at_m: [-0.5, 0, 0]\n"
                                           "\nuse:\n"))
    vessel = hs.craft.load(top).vessel
    assert vessel.parts.weight_stbd.frame == vessel.parts.weight_port.frame == hs.Frame("mount")
    assert vessel.frames.parent(hs.Frame("hinge_port")) == hs.Frame("mount")


def test_a_piece_with_no_mirror_on_a_stbd_frame_has_one_copy_there(tmp_path):
    top = _with_tab(tmp_path, "rake_stbd")
    top.write_text(top.read_text().replace("    frame: rake_stbd\n    mirror: true\n",
                                           "    frame: rake_stbd\n"))
    parts = hs.craft.load(top).vessel.parts
    assert parts.weight.frame == hs.Frame("rake_stbd")


def test_a_top_point_of_a_part_of_a_piece_that_has_no_points(tmp_path):
    top = (HEAD + BODY + "parts:\n  lamp:\n    kind: radar\n    position_m: prop_stbd.first.le\n"
           "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, 0.1]\n    mirror: true\n")
    _write(tmp_path, top_yaml=top, aft_yaml=PIECE_PARTS, rudder_csv=STRUT_ROWS)
    with pytest.raises(InvalidCraft, match="prop_stbd") as error:
        hs.craft.load(tmp_path / "top.yaml")
    (entry,) = _errors(error)
    assert "'prop'" not in str(entry["message"])
    assert entry["path"] == ["parts", "lamp", "position_m"]


def test_a_pod_of_a_mirrored_piece_that_crosses_the_centre_plane_is_refused(tmp_path):
    piece = HEAD + "parts:\n  pod:\n    kind: pod\n    nose_m: [0.0, 0.0, 0.3]\n" \
        "    stations: pod.stations.csv\n"
    top = (HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.01, 0.0]\n"
           "    mirror: true\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece)
    (tmp_path / "pod.stations.csv").write_text("x_m,radius_m\n0.0,0.0\n0.1,0.03\n0.4,0.02\n")
    with pytest.raises(InvalidGeometry, match="y = -0.02") as error:
        hs.craft.load(tmp_path / "top.yaml")
    assert error.value.data["kind"] == "MirrorSide"


def test_a_rudder_whose_trailing_edge_crosses_the_centre_plane_is_refused(tmp_path):
    rows = COLUMNS + "0.0,0.0,0.0,0.2,20,naca:0012\n0.0,0.0,0.4,0.2,20,naca:0012\n"
    piece = HEAD + "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n"
    top = (HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.05, 0.0]\n"
           "    mirror: true\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece, rudder_csv=rows)
    te_y = 0.05 - 0.2 * math.sin(math.radians(20))  # a positive twist: the TE goes to port
    with pytest.raises(InvalidGeometry, match=f"y = {te_y:g}") as error:
        hs.craft.load(tmp_path / "top.yaml")
    assert error.value.data["kind"] == "MirrorSide"
    (tmp_path / "rudder.stations.csv").write_text(rows.replace(",20,", ",0,"))
    assert hs.craft.load(tmp_path / "top.yaml").vessel.parts.rudder_port is not None


def test_a_piece_placed_two_times_records_no_override_of_its_values(tmp_path):
    piece = HEAD + "values:\n  depth_m: 0.4\n"
    top = (HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [-1.0, 0.5, depth_m]\n"
           "  mid:\n    file: aft.yaml\n    at_m: [0.0, 0.5, depth_m]\n")
    _write(tmp_path, top_yaml=top, aft_yaml=piece)
    craft = hs.craft.load(tmp_path / "top.yaml")
    assert craft.overrides == ()
    assert craft.description["values"] == {"depth_m": 0.4}


# Fix wave of the final review


def test_a_cell_of_the_top_file_reads_a_point_of_a_part_of_a_piece(tmp_path):
    shutil.copytree(DATA, tmp_path, dirs_exist_ok=True)
    table = tmp_path / "front_foil.stations.csv"
    table.write_text(table.read_text().replace("0.05,0.5,0.45,", "0.05,0.5,rudder_stbd.last.le.z,"))
    parts = hs.craft.load(tmp_path / "twin.yaml").vessel.parts
    foot = parts.rudder_stbd.sections[-1].le_m[2]  # the last row as written, in body axes
    assert foot == 0.0 + 0.45  # use.aft.at_m z + le_z_m of the last row of rudder.stations.csv
    assert parts.front_foil.sections[-1].le_m == (0.05, 0.5, foot)
    assert parts.front_foil == hs.craft.load(TWIN).vessel.parts.front_foil


def test_a_missing_table_of_a_piece_is_placed_at_its_key(tmp_path):
    shutil.copytree(DATA, tmp_path, dirs_exist_ok=True)
    (tmp_path / "rudder.stations.csv").unlink()
    with pytest.raises(InvalidCraft, match="'rudder.stations.csv' does not exist") as error:
        hs.craft.load(tmp_path / "twin.yaml")
    (entry,) = _errors(error)
    assert (entry["kind"], entry["file"], entry["path"]) == (
        "TableNotFound", str(tmp_path / "aft.yaml"), ["parts", "rudder", "stations"])
    assert entry["line"] == _line(tmp_path / "aft.yaml", "stations: rudder.stations.csv")


def _point_value(tmp_path: Path, values: str) -> Path:
    """The twin craft with `values` added to the values of the top file, and the cells of the
    elevator (a piece) that read `z_foot_m` in place of the point `rudder.last.le.z`."""
    shutil.copytree(DATA, tmp_path, dirs_exist_ok=True)
    top = tmp_path / "twin.yaml"
    top.write_text(top.read_text().replace("  x_aft_m: -0.9\n", f"  x_aft_m: -0.9\n{values}"))
    table = tmp_path / "elevator.stations.csv"
    table.write_text(table.read_text().replace("rudder.last.le.z", "z_foot_m"))
    return top


@pytest.mark.parametrize(("values", "through"), [
    ("  z_foot_m: rudder_stbd.last.le.z\n", ""),
    ("  z_rudder_m: rudder_stbd.last.le.z\n  z_foot_m: z_rudder_m + 0.0\n", " through `z_rudder_m`"),
], ids=["direct", "through a value"])
def test_a_value_that_reads_a_point_is_refused_in_a_cell_of_a_piece(tmp_path, values, through):
    top = _point_value(tmp_path, values)
    with pytest.raises(InvalidCraft, match="A value that reads a point is in body axes") as error:
        hs.craft.load(top)
    found = [(e["kind"], e["file"], e["row"], e["column_name"]) for e in _errors(error)]
    table = str(tmp_path / "elevator.stations.csv")
    assert found == [("PointValueInPiece", table, row, "le_z_m") for row in (1, 2, 3)]
    message = str(_errors(error)[0]["message"])
    assert f"`z_foot_m` reads the point `rudder_stbd.last.le.z`{through}." in message
    assert "write the point itself" in message


def test_a_value_that_reads_a_point_is_refused_in_a_key_of_a_piece(tmp_path):
    top = _point_value(tmp_path, "  z_foot_m: rudder_stbd.last.le.z\n")
    (tmp_path / "elevator.stations.csv").write_text((DATA / "elevator.stations.csv").read_text())
    piece = tmp_path / "aft.yaml"
    piece.write_text(piece.read_text().replace("at_m: [0.0, 0.0, 0.0]", "at_m: [0.0, 0.0, z_foot_m]"))
    with pytest.raises(InvalidCraft, match="`z_foot_m` reads the point") as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert (entry["kind"], entry["file"], entry["path"]) == (
        "PointValueInPiece", str(piece), ["frames", "yaw", "at_m", 2])


def test_a_value_that_reads_a_point_stays_valid_in_the_top_file(tmp_path):
    top = _point_value(tmp_path, "  z_foot_m: rudder_stbd.last.le.z\n")
    (tmp_path / "elevator.stations.csv").write_text((DATA / "elevator.stations.csv").read_text())
    top.write_text(top.read_text().replace("use:\n", "  ballast:\n    kind: point_mass\n"
                                           "    mass_kg: 1\n    position_m: [0.0, 0.0, z_foot_m]\n"
                                           "\nuse:\n"))
    parts = hs.craft.load(top).vessel.parts
    assert parts.ballast.position_m == (0.0, 0.0, parts.rudder_stbd.sections[-1].le_m[2])
