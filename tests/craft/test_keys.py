# tests/craft/test_keys.py
import json
import re
from pathlib import Path
from typing import Any

import pytest

import hydrosandbox as hs
from hydrosandbox.craft import keys
from hydrosandbox.craft.files import load_description, read_table, read_yaml
from hydrosandbox.craft.keys import (
    COLUMNS,
    KEYS,
    check,
    check_table,
    json_schema,
    piece_schema,
    table_kind,
)

ROOT = Path(__file__).resolve().parents[2]

# Line numbers of BASE: 4 beam_m, 5 y_m, 11 rake, 14 at_m, 17 rudder, 18 kind, 19 frame.
BASE = """\
header:
  format: 1
values:
  beam_m: 2.0
  y_m: beam_m / 2
body:
  mass_kg: 70
  cg_m: [0.0, 0.0, 0.0]
  gyration_m: [0.5, 0.7, 0.7]
servos:
  rake: {time_constant_s: 0.05, limits_deg: [-4, 6]}
frames:
  aft_rake:
    at_m: [-0.8, 0.0, 0.0]
    joint: {axis: [0, 1, 0], servo: rake}
parts:
  rudder:
    kind: strut
    frame: aft_rake
    stations: rudder.stations.csv
"""

# Each key of the format, used one time or more (design 9, the example of the design).
FULL = """\
header:
  format: 1
  includes: []
name: poc
values:
  beam_m: 6.057625
  mass_kg: 30000
  y_rudder_m: beam_m / 2 - 0.167312
  y_prop_m: y_rudder_m
  x_rudder_m: -5.0
  z_rudder_m: 0.4
axes:
  poc_sim: {forward: +x, starboard: -y, down: -z, origin_m: [6.495, 0.0, 1.72875]}
sources:
  aft: {file: sources/aft_260706.foil, at_m: [0.0, 0.0, 0.0]}
  kite: {file: sources/kitefoil.step, axes: poc_sim, unit: mm}
body:
  mass_kg: mass_kg
  cg_m: {in: poc_sim, at_m: [6.495, 0.0, 1.72875]}
  inertia_cg_kgm2: [[1, 0, 0], [0, 2, 0], [0, 0, 2]]
servos:
  rake: {time_constant_s: 0.05, limits_deg: [-4, 6]}
  flap: {time_constant_s: 0.05, limits_rad: [-0.3, 0.3]}
shafts:
  shaft: {time_constant_s: 0.5, limits_revps: [0, 120]}
frames:
  aft_rake:
    parent: body
    at_m: rudder.first.le
    joint: {axis: [0, 1, 0], servo: rake, mirror_command: symmetric}
  aft_fixed:
    parent: aft_rake
    at_m: [rudder.at(0.5).qc.x, y_rudder_m, 0.0]
parts:
  rudder:
    kind: strut
    stations: rudder.stations.csv
    upper: port
  elevator:
    kind: foil
    frame: aft_rake
    from: {source: aft}
    stations: elevator.stations.csv
    symmetric: false
    upper: up
    flaps:
      elevator_flap: {servo: flap, hinge_x_over_c: 0.75, eta: [0.0, 1.0]}
  wing:
    kind: foil
    from:
      source: kite
      solid: {bbox_min_m: [0, -1, 0], bbox_max_m: [1, 1, 0.1], volume_m3: 0.01, faces: 12}
    stations: wing.stations.csv
    lateral: +y
    upper: up
  torpedo:
    kind: pod
    nose_m: [1.2, y_prop_m, 0.4]
    stations: torpedo.stations.csv
  propeller:
    kind: propeller
    shaft: shaft
    diameter_m: 0.9
    position_m: [-0.5, y_prop_m, 0.4]
    axis: [1, 0, 0]
    curve: sources/propCFD.csv
    wake_fraction: 0.0
  ballast: {kind: point_mass, mass_kg: 10, position_m: [0, 0, 0], frame: aft_rake}
  radar: {kind: radar, position_m: [1, 0, -0.5], boresight: [0, 0, 1]}
use:
  aft:
    file: aft_foil.yaml
    at_m: [x_rudder_m, y_rudder_m, z_rudder_m]
    frame: body
    mirror: true
mesh:
  dt_s: 0.005
  reference_speed_ms: 6.0
  speed_range_ms: [4.0, 10.0]
  parts:
    elevator: {chordwise: 4, max_ring_aspect: 4.0, tip_inset: 0.25, least_strips: 16}
"""


def _top(tmp_path: Path, text: str, name: str = "top.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


def _check(tmp_path: Path, text: str, **options: Any) -> list[dict[str, Any]]:
    return check(load_description(_top(tmp_path, text)), **options)


def _one(errors: list[dict[str, Any]]) -> dict[str, Any]:
    assert len(errors) == 1, errors
    return errors[0]


# The check of a description


def test_a_valid_file_has_no_error(tmp_path):
    assert _check(tmp_path, BASE) == []


def test_a_file_with_each_key_has_no_error(tmp_path):
    assert _check(tmp_path, FULL) == []


def test_a_wrong_key_names_the_nearest_key_and_the_line(tmp_path):
    error = _one(_check(tmp_path, BASE.replace("    frame: aft_rake", "    frme: aft_rake")))
    assert (error["kind"], error["nearest"], error["line"]) == ("UnknownKey", "frame", 19)
    assert error["column"] == 5
    assert error["path"] == ["parts", "rudder", "frme"]
    assert str(error["file"]).endswith("top.yaml")
    assert "frame" in error["message"]


def test_a_wrong_key_far_from_all_keys_has_no_nearest(tmp_path):
    error = _one(_check(tmp_path, BASE + "    zzzzzz: 1\n"))
    assert error["kind"] == "UnknownKey"
    assert "nearest" not in error


def test_all_errors_of_the_text_in_one_pass(tmp_path):
    text = (BASE.replace("    frame: aft_rake", "    frme: aft_rake")
            + "  aft:\n    stations: a.csv\n"
            + "  nose:\n    kind: strut\n    frame: front_rake\n    stations: n.csv\n")
    errors = _check(tmp_path, text)
    found = sorted((e["kind"], tuple(e["path"]), e["line"]) for e in errors)
    assert found == [
        ("MissingKey", ("parts", "aft"), 21),
        ("UnknownKey", ("parts", "rudder", "frme"), 19),
        ("UnknownName", ("parts", "nose", "frame"), 25),
    ]
    unknown = next(e for e in errors if e["kind"] == "UnknownName")
    assert unknown["nearest"] == "aft_rake"


def test_an_indentation_slip_to_the_level_of_parts_is_a_wrong_key(tmp_path):
    # `frame:` is typed with no indentation: it is a top key, not a key of the rudder.
    text = BASE.replace("    frame: aft_rake\n", "") + "frame: aft_rake\n"
    error = _one(_check(tmp_path, text))
    assert (error["kind"], error["path"], error["nearest"]) == ("UnknownKey", ["frame"], "frames")
    assert error["line"] == 20


def test_an_indentation_slip_into_parts_is_a_wrong_key(tmp_path):
    # `frame:` is two spaces to the left: it is now a part named `frame`, with a text as value.
    text = BASE.replace("    frame: aft_rake\n", "") + "  frame: aft_rake\n"
    error = _one(_check(tmp_path, text))
    assert (error["kind"], error["path"], error["line"]) == ("UnknownKey", ["parts", "frame"], 20)
    assert "indent" in error["message"]


def test_a_block_slip_under_frames_is_one_error(tmp_path):
    # `joint:` is two spaces to the left: it is now an entry of `frames`, with a map as value.
    text = BASE.replace("    joint: {axis: [0, 1, 0], servo: rake}\n",
                        "  joint:\n    axis: [0, 1, 0]\n    servo: rake\n")
    error = _one(_check(tmp_path, text))
    assert (error["kind"], error["path"], error["line"]) == ("UnknownKey", ["frames", "joint"], 15)
    assert "indent it under the frame" in error["message"]


def test_a_block_slip_of_flaps_to_the_level_of_the_parts_is_one_error(tmp_path):
    text = (BASE + "  wing:\n    kind: foil\n    stations: w.csv\n"
            "  flaps:\n    wing_flap: {servo: rake, hinge_x_over_c: 0.75}\n")
    error = _one(_check(tmp_path, text))
    assert (error["kind"], error["path"], error["line"]) == ("UnknownKey", ["parts", "flaps"], 24)
    assert "indent it under the part" in error["message"]


def test_a_typo_of_a_required_key_is_one_error(tmp_path):
    text = BASE + "  prop: {kind: propeller, shaft: s, diamter_m: 1, position_m: [0, 0, 0]}\n"
    text += "shafts:\n  s: {time_constant_s: 0.1, limits_revps: [0, 10]}\n"
    error = _one(_check(tmp_path, text))
    assert (error["kind"], error["nearest"]) == ("UnknownKey", "diameter_m")
    error = _one(_check(tmp_path, BASE.replace("time_constant_s: 0.05, limits_deg",
                                               "time_constant_s: 0.05, limits_dg")))
    assert (error["kind"], error["nearest"]) == ("UnknownKey", "limits_deg")
    error = _one(_check(tmp_path, BASE.replace("gyration_m:", "gyraton_m:")))
    assert (error["kind"], error["nearest"]) == ("UnknownKey", "gyration_m")


def test_a_typo_of_a_kind_is_one_error(tmp_path):
    text = BASE.replace("kind: strut", "kind: strutt").replace("at_m: [-0.8, 0.0, 0.0]",
                                                               "at_m: rudder.first.le")
    error = _one(_check(tmp_path, text))
    assert (error["kind"], error["path"], error["nearest"]) == (
        "WrongKind", ["parts", "rudder", "kind"], "strut")


def test_a_missing_kind_lists_the_kinds(tmp_path):
    error = _one(_check(tmp_path, BASE.replace("    kind: strut\n", "")))
    assert error["message"].startswith("parts.rudder: a part needs `kind`")
    assert "foil, strut, pod, propeller, point_mass, radar" in error["message"]


def test_a_key_of_another_kind_says_which_kind_has_it(tmp_path):
    error = _one(_check(tmp_path, BASE + "    nose_m: [0, 0, 0]\n"))
    assert error["kind"] == "UnknownKey"
    assert "`nose_m` is a key of a pod, not of a strut" in error["message"]


def test_the_errors_are_in_the_order_of_the_lines(tmp_path):
    text = (BASE.replace("mass_kg: 70", "mass_kg: -70").replace("frame: aft_rake", "frame: x")
            .replace("y_m: beam_m / 2", "y_m: bean_m"))
    lines = [e["line"] for e in _check(tmp_path, text)]
    assert lines == [5, 7, 19]


def test_a_key_of_another_kind_of_part_is_a_wrong_key(tmp_path):
    text = BASE + "    flaps: {f: {servo: rake, hinge_x_over_c: 0.7}}\n"
    error = _one(_check(tmp_path, text))
    assert (error["kind"], error["path"]) == ("UnknownKey", ["parts", "rudder", "flaps"])
    assert "strut" in error["message"]


def test_an_angle_needs_exactly_one_unit(tmp_path):
    both = BASE.replace("limits_deg: [-4, 6]", "limits_deg: [-4, 6], limits_rad: [-0.1, 0.1]")
    error = _one(_check(tmp_path, both))
    assert (error["kind"], error["path"], error["line"]) == ("Unit", ["servos", "rake"], 11)
    bare = BASE.replace("limits_deg: [-4, 6]", "limits: [-4, 6]")
    error = _one(_check(tmp_path, bare))
    assert (error["kind"], error["path"]) == ("Unit", ["servos", "rake", "limits"])
    assert "limits_deg" in error["message"] and "limits_rad" in error["message"]
    none = BASE.replace(", limits_deg: [-4, 6]", "")
    error = _one(_check(tmp_path, none))
    assert (error["kind"], error["path"]) == ("MissingKey", ["servos", "rake"])
    assert "limits_deg" in error["message"]


def test_a_wrong_kind_is_an_error(tmp_path):
    error = _one(_check(tmp_path, BASE.replace("mass_kg: 70", "mass_kg: [1, 2]")))
    assert (error["kind"], error["path"], error["line"]) == ("WrongKind", ["body", "mass_kg"], 7)
    assert "number" in error["message"]


@pytest.mark.parametrize(("old", "new", "path"), [
    ("gyration_m: [0.5, 0.7, 0.7]", "gyration_m: [0.5, 0.7]", ["body", "gyration_m"]),
    ("gyration_m: [0.5, 0.7, 0.7]", "gyration_m: [0.5, true, 0.7]", ["body", "gyration_m", 1]),
    ("servos:\n  rake:", "servos:\n  rake: 5\n  old:", ["servos", "rake"]),
    ("kind: strut", "kind: 5", ["parts", "rudder", "kind"]),
    ("stations: rudder.stations.csv", "stations: [a.csv]", ["parts", "rudder", "stations"]),
    ("cg_m: [0.0, 0.0, 0.0]", "cg_m: 5", ["body", "cg_m"]),
    ("cg_m: [0.0, 0.0, 0.0]", "cg_m: middle", ["body", "cg_m"]),
    ("beam_m: 2.0", "beam_m: [2.0]", ["values", "beam_m"]),
    ("beam_m: 2.0", "beam_m: .inf", ["values", "beam_m"]),
    ("beam_m: 2.0", "beam_m: 1" + "0" * 400, ["values", "beam_m"]),
    ("frame: aft_rake", "frame: [aft_rake]", ["parts", "rudder", "frame"]),
])
def test_wrong_kinds_of_each_form(tmp_path, old, new, path):
    error = _one(_check(tmp_path, BASE.replace(old, new, 1)))
    assert (error["kind"], error["path"]) == ("WrongKind", path)


def test_a_wrong_choice_names_the_nearest_choice(tmp_path):
    error = _one(_check(tmp_path, BASE.replace("kind: strut", "kind: strutt")))
    assert (error["kind"], error["nearest"]) == ("WrongKind", "strut")
    assert "point_mass" in error["message"]


def test_a_number_out_of_its_limits(tmp_path):
    error = _one(_check(tmp_path, BASE.replace("mass_kg: 70", "mass_kg: -70")))
    assert (error["kind"], error["path"]) == ("OutOfRange", ["body", "mass_kg"])
    assert "> 0" in error["message"]


def test_a_formula_that_does_not_parse_has_its_line(tmp_path):
    error = _one(_check(tmp_path, BASE.replace("y_m: beam_m / 2", "y_m: beam_m / ")))
    assert (error["kind"], error["path"], error["line"]) == ("Formula", ["values", "y_m"], 5)
    text = BASE.replace("at_m: [-0.8, 0.0, 0.0]", "at_m: [-0.8, beam_m *, 0.0]")
    error = _one(_check(tmp_path, text))
    assert (error["kind"], error["path"], error["line"]) == ("Formula", ["frames", "aft_rake",
                                                                          "at_m", 1], 14)


def test_a_formula_that_reads_a_name_with_no_value(tmp_path):
    error = _one(_check(tmp_path, BASE.replace("y_m: beam_m / 2", "y_m: bean_m / 2")))
    assert (error["kind"], error["path"], error["nearest"]) == ("UnknownName", ["values", "y_m"],
                                                                "beam_m")


def test_a_value_with_the_name_of_a_part_is_refused(tmp_path):
    error = _one(_check(tmp_path, BASE.replace("  beam_m: 2.0", "  beam_m: 2.0\n  rudder: 1")))
    assert (error["kind"], error["path"], error["line"]) == ("ReservedName", ["values", "rudder"],
                                                             5)
    assert "part" in error["message"]


@pytest.mark.parametrize("name", ["sin", "pi", "Beam", "2beam", "body", "rake"])
def test_names_that_a_value_cannot_have(tmp_path, name):
    error = _one(_check(tmp_path, BASE.replace("  beam_m: 2.0", f"  beam_m: 2.0\n  {name}: 1")))
    assert (error["kind"], error["path"]) == ("ReservedName", ["values", name])


@pytest.mark.parametrize(("block", "name"), [("frames", "body"), ("parts", "Rudder"),
                                             ("servos", "max")])
def test_names_that_a_thing_cannot_have(tmp_path, block, name):
    text = BASE.replace(f"{block}:\n", f"{block}:\n  {name}: {{}}\n", 1)
    errors = _check(tmp_path, text)
    assert ("ReservedName", [block, name]) in [(e["kind"], e["path"]) for e in errors]


def test_a_piece_may_not_have_use_or_body(tmp_path):
    text = BASE + "use:\n  aft: {file: aft.yaml, at_m: [0, 1, 0]}\nname: boat\n"
    errors = _check(tmp_path, text, piece=True)
    found = sorted((e["kind"], tuple(e["path"])) for e in errors)
    assert found == [("UnknownKey", ("body",)), ("UnknownKey", ("name",)),
                     ("UnknownKey", ("use",))]
    assert all("piece" in e["message"] for e in errors)
    assert _check(tmp_path, BASE.replace("body:", "bodyx:", 1), piece=False)  # body is required
    piece = BASE.split("body:")[0] + "servos:" + BASE.split("servos:")[1]
    assert _check(tmp_path, piece, piece=True) == []


def test_names_from_outside_the_file_are_known(tmp_path):
    text = (BASE.replace("frame: aft_rake", "frame: front_rake")
            .replace("y_m: beam_m / 2", "y_m: craft_beam_m / 2"))
    assert len(_check(tmp_path, text)) == 2
    known = {"frames": ["front_rake"], "values": ["craft_beam_m"]}
    assert _check(tmp_path, text, known=known) == []


def test_a_value_may_not_have_the_name_of_a_known_thing(tmp_path):
    error = _one(_check(tmp_path, BASE, known={"parts": ["beam_m"]}))
    assert (error["kind"], error["path"]) == ("ReservedName", ["values", "beam_m"])


def test_body_is_a_frame_and_an_axes_map(tmp_path):
    text = (BASE.replace("    at_m: [-0.8", "    parent: body\n    at_m: [-0.8")
            .replace("cg_m: [0.0, 0.0, 0.0]", "cg_m: {in: body, at_m: [0, 0, 0]}"))
    assert _check(tmp_path, text) == []


@pytest.mark.parametrize(("at", "kind", "nearest"), [
    ("rudder.first.le", None, None),
    ("rudder.last.te", None, None),
    ("rudder.at(0.25).qc", None, None),
    ("ruder.first.le", "UnknownName", "rudder"),
    ("rudder.middle.le", "WrongKind", None),
    ("rudder.first.le.x", "WrongKind", None),
    ("rudder.at(1.5).le", "OutOfRange", None),
    ("{in: sim, at_m: [0, 0, 0]}", "UnknownName", None),
    ("{in: body, at: [0, 0, 0]}", "UnknownKey", "at_m"),
    ("[rudder.first.le.x, y_m, 0]", None, None),
    ("[rudder.first.le, y_m, 0]", "Formula", None),
    ("[rudder.at(2).le.x, y_m, 0]", "OutOfRange", None),
    ("[ruder.first.le.z, y_m, 0]", "UnknownName", "rudder"),
])
def test_positions_and_points(tmp_path, at, kind, nearest):
    errors = _check(tmp_path, BASE.replace("at_m: [-0.8, 0.0, 0.0]", f"at_m: {at}"))
    kinds = [e["kind"] for e in errors if e["kind"] != "MissingKey"]
    assert kinds == ([kind] if kind else [])
    if nearest:
        assert errors[0]["nearest"] == nearest
    assert all(e["path"][:3] == ["frames", "aft_rake", "at_m"] for e in errors)


def test_a_point_of_a_pod_is_refused(tmp_path):
    text = (BASE.replace("at_m: [-0.8, 0.0, 0.0]", "at_m: torpedo.first.le")
            + "  torpedo: {kind: pod, nose_m: [0, 0, 0], stations: t.csv}\n")
    error = _one(_check(tmp_path, text))
    assert error["kind"] == "WrongKind"
    assert "pod" in error["message"]


def test_rules_that_depend_on_the_source_and_on_from(tmp_path):
    head = BASE.split("parts:")[0]
    text = head + """\
sources:
  aft: {file: aft.foil, unit: mm}
  kite: {file: kite.step}
  pic: {file: kite.png}
parts:
  a: {kind: foil}
  b: {kind: foil, from: {source: kite}, lateral: +y}
  c: {kind: strut, from: {source: aft, solid: {bbox_min_m: [0, 0, 0], bbox_max_m: [1, 1, 1], volume_m3: 1, faces: 6}}}
  d: {kind: pod, from: {source: aft}}
  e: {kind: pod, stations: e.csv}
  f: {kind: propeller, shaft: s, diameter_m: 1, position_m: [0, 0, 0], wake_fraction: 0.1}
shafts:
  s: {time_constant_s: 0.1, limits_revps: [0, 10]}
"""
    errors = _check(tmp_path, text)
    found = sorted((e["kind"], tuple(e["path"])) for e in errors)
    assert found == sorted([
        ("UnknownKey", ("sources", "aft", "unit")),        # a .foil file has its own unit
        ("MissingKey", ("sources", "kite")),               # a STEP file needs unit
        ("MissingKey", ("sources", "kite")),               # ... and axes
        ("WrongKind", ("sources", "pic", "file")),         # a source is a .foil or a STEP file
        ("MissingKey", ("parts", "a")),                    # no from: stations needed
        ("WrongKind", ("parts", "b", "from", "source")),   # no solid: a .foil source needed
        ("UnknownKey", ("parts", "b", "lateral")),         # lateral is for a solid only
        ("WrongKind", ("parts", "c", "from", "source")),   # a solid: a STEP source needed
        ("MissingKey", ("parts", "c")),                    # a solid: lateral needed
        ("MissingKey", ("parts", "c")),                    # ... and upper
        ("MissingKey", ("parts", "c")),                    # ... and stations
        ("MissingKey", ("parts", "d", "from")),            # a pod from a source needs a solid
        ("MissingKey", ("parts", "e")),                    # a typed pod needs nose_m
        ("MissingKey", ("parts", "f")),                    # wake_fraction needs curve
    ])


def test_a_source_name_that_is_not_text_is_a_wrong_kind(tmp_path):
    text = BASE.replace("kind: strut", "kind: strut\n    from: {source: [aft]}")
    error = _one(_check(tmp_path, text))
    assert (error["kind"], error["path"]) == ("WrongKind", ["parts", "rudder", "from", "source"])


def test_the_axes_of_sources(tmp_path):
    head = BASE.split("parts:")[0]
    text = head + """\
sources:
  aft: {file: aft.foil, axes: {origin_m: [0, 0, 0]}}
  front: {file: front.foil, at_m: [1, 0, 0.2]}
  kite: {file: kite.STEP, unit: inch, axes: {forward: +x, starboard: +y, origin_m: [0, 0, 0]},
         at_m: [0, 0, 0]}
  cad: {file: kite.stp, unit: m, axes: nope}
"""
    errors = _check(tmp_path, text)
    found = sorted((e["kind"], tuple(e["path"])) for e in errors)
    assert found == [
        ("MissingKey", ("sources", "kite", "axes")),         # down
        ("UnknownKey", ("sources", "aft", "axes")),          # a .foil source takes at_m
        ("UnknownKey", ("sources", "kite", "at_m")),         # a STEP source takes axes
        ("UnknownName", ("sources", "cad", "axes")),
    ]
    messages = {tuple(e["path"]): e["message"] for e in errors}
    assert "takes `at_m" in messages[("sources", "aft", "axes")]
    assert "takes `axes`" in messages[("sources", "kite", "at_m")]


def test_an_incidence_is_for_a_part_from_a_foil_source(tmp_path):
    head = BASE.split("parts:")[0]
    text = head + """\
sources:
  aft: {file: aft.foil}
  kite: {file: kite.step, unit: mm, axes: {forward: +x, starboard: +y, down: +z,
                                         origin_m: [0, 0, 0]}}
parts:
  both:
    kind: foil
    from: {source: aft, incidence_deg: 2, incidence_rad: 0.03}
    stations: both.stations.csv
  turned:
    kind: foil
    from: {source: aft, incidence_rad: 0.03}
    stations: turned.stations.csv
  cut:
    kind: foil
    from:
      source: kite
      incidence_deg: 2
      solid: {bbox_min_m: [0, -1, 0], bbox_max_m: [1, 1, 0.1], volume_m3: 0.01, faces: 12}
    stations: cut.stations.csv
    lateral: +y
    upper: up
  typed:
    kind: foil
    incidence_deg: 2
    stations: typed.stations.csv
"""
    errors = _check(tmp_path, text)
    found = sorted((e["kind"], tuple(e["path"])) for e in errors)
    assert found == [
        ("Unit", ("parts", "both", "from")),                  # one of the two keys
        ("UnknownKey", ("parts", "cut", "from", "incidence_deg")),  # not on a solid
        ("UnknownKey", ("parts", "typed", "incidence_deg")),  # not on a typed part
    ]


def test_mirror_command_takes_symmetric_or_antisymmetric(tmp_path):
    # Ruling V21: `same` is not a value (the word misled: with an axis along y it does not keep
    # the rotation); the check names the two words.
    for word in ("same", "other"):
        text = BASE.replace("servo: rake}", f"servo: rake, mirror_command: {word}}}")
        error = _one(_check(tmp_path, text))
        assert (error["kind"], error["path"]) == ("WrongKind", ["frames", "aft_rake", "joint",
                                                                "mirror_command"])
        assert "symmetric, antisymmetric" in error["message"]
    for word in ("symmetric", "antisymmetric"):
        text = BASE.replace("servo: rake}", f"servo: rake, mirror_command: {word}}}")
        assert _check(tmp_path, text) == []


def test_mesh_parts_name_parts(tmp_path):
    text = BASE + ("mesh:\n  dt_s: 0.005\n  reference_speed_ms: 6\n  speed_range_ms: [4, 10]\n"
                   "  parts:\n    ruder: {chordwise: 4.5}\n")
    errors = _check(tmp_path, text)
    found = sorted((e["kind"], tuple(e["path"])) for e in errors)
    assert found == [("UnknownName", ("mesh", "parts", "ruder")),
                     ("WrongKind", ("mesh", "parts", "ruder", "chordwise"))]


def test_body_needs_one_form_of_inertia(tmp_path):
    both = BASE.replace("  gyration_m:", "  inertia_cg_kgm2: [[1, 0, 0], [0, 1, 0], [0, 0, 1]]\n"
                        "  gyration_m:")
    error = _one(_check(tmp_path, both))
    assert (error["kind"], error["path"]) == ("Conflict", ["body"])
    error = _one(_check(tmp_path, BASE.replace("  gyration_m: [0.5, 0.7, 0.7]\n", "")))
    assert (error["kind"], error["path"]) == ("MissingKey", ["body"])
    assert "gyration_m" in error["message"] and "inertia_cg_kgm2" in error["message"]


def test_a_missing_top_key_has_the_first_line_of_the_top_file(tmp_path):
    text = BASE.split("body:")[0] + "servos:" + BASE.split("servos:")[1]
    error = _one(_check(tmp_path, text))
    assert (error["kind"], error["path"], error["line"], error["column"]) == (
        "MissingKey", [], 1, 1)


def test_table_kind_follows_the_part():
    sources = {"aft": {"file": "a.foil"}, "kite": {"file": "k.step"}}
    assert table_kind({"kind": "foil"}, sources) == "stations"
    assert table_kind({"kind": "strut", "from": {"source": "aft"}}, sources) == "stations_gomboc"
    assert table_kind({"kind": "foil", "from": {"source": "kite", "solid": {}}}, sources) == (
        "stations_cad")
    assert table_kind({"kind": "pod"}, sources) == "pod"
    assert table_kind({"kind": "pod", "from": {"source": "kite", "solid": {}}}, sources) == (
        "stations_cad")
    assert table_kind({"kind": "propeller"}, sources) is None


def test_the_choices_of_the_table_are_those_of_the_core():
    from hydrosandbox.cad.binding import LATERAL_AXES
    from hydrosandbox.cad.session import AXES, UNITS

    axes = KEYS.keys["axes"].item
    assert axes is not None and axes.fields is not None
    for word in ("forward", "starboard", "down"):
        assert set(axes.fields.keys[word].choices) == set(AXES)
    sources = KEYS.keys["sources"].item
    assert sources is not None and sources.fields is not None
    assert set(sources.fields.keys["unit"].choices) == set(UNITS)
    parts = KEYS.keys["parts"].item
    assert parts is not None and parts.fields is not None
    assert set(parts.fields.keys["lateral"].choices) == set(LATERAL_AXES)


# The check of a table


def _table(tmp_path: Path, text: str):
    path = tmp_path / "t.csv"
    path.write_text(text)
    return read_table(path)


def test_a_typed_table_with_twist_is_valid(tmp_path):
    table = _table(tmp_path, "le_x_m,le_y_m,le_z_m,chord_m,twist_deg,section\n"
                             "0,0,0,0.1,2,naca:0012\n0,1,0,0.1,,naca:0012\n")
    assert check_table(table, "stations") == []


def test_a_typo_of_a_required_column_is_one_error(tmp_path):
    table = _table(tmp_path, "le_x_m,le_y,le_z_m,chord_m,section\n0,0,0,0.1,naca:0012\n")
    error = _one(check_table(table, "stations"))
    assert (error["kind"], error["column_name"], error["nearest"]) == ("UnknownKey", "le_y",
                                                                       "le_y_m")
    assert error["line"] == 1 and str(error["file"]).endswith("t.csv")
    gomboc = _table(tmp_path, "element,at_y\nfoil_1,0.5\n")
    error = _one(check_table(gomboc, "stations_gomboc"))
    assert (error["kind"], error["nearest"]) == ("UnknownKey", "at_y_m")


def test_a_missing_column_with_no_typo_is_missing(tmp_path):
    table = _table(tmp_path, "le_x_m,le_z_m,chord_m,section\n0,0,0.1,naca:0012\n")
    error = _one(check_table(table, "stations"))
    assert (error["kind"], error["column_name"]) == ("MissingKey", "le_y_m")


def test_twist_with_both_units_or_none(tmp_path):
    head = "le_x_m,le_y_m,le_z_m,chord_m,section,"
    table = _table(tmp_path, head + "twist_deg,twist_rad\n0,0,0,0.1,a.dat,1,0.1\n")
    assert [e["kind"] for e in check_table(table, "stations")] == ["Unit"]
    table = _table(tmp_path, head + "twist\n0,0,0,0.1,a.dat,1\n")
    error = _one(check_table(table, "stations"))
    assert (error["kind"], error["column_name"]) == ("Unit", "twist")


def test_an_empty_required_cell_names_the_row_and_the_column(tmp_path):
    table = _table(tmp_path, "le_x_m,le_y_m,le_z_m,chord_m,section\n"
                             "0,0,0,0.1,naca:0012\n0,1,0,,naca:0012\n")
    error = _one(check_table(table, "stations"))
    assert (error["kind"], error["row"], error["column_name"]) == ("MissingKey", 2, "chord_m")
    assert (error["line"], error["column"]) == (3, 7)


def test_a_gomboc_table_has_one_place_column(tmp_path):
    good = _table(tmp_path, "element,at_y_m,chord_m,twist_rad,section\nfoil_1,0.5,,,\n")
    assert check_table(good, "stations_gomboc") == []
    two = _table(tmp_path, "element,t,at_y_m\nfoil_1,0.5,0.2\n")
    assert [e["kind"] for e in check_table(two, "stations_gomboc")] == ["Conflict"]
    none = _table(tmp_path, "element\nfoil_1\n")
    assert [e["kind"] for e in check_table(none, "stations_gomboc")] == ["MissingKey"]
    empty = _table(tmp_path, "element,t\nfoil_1,\n")
    error = _one(check_table(empty, "stations_gomboc"))
    assert (error["kind"], error["row"], error["column_name"]) == ("MissingKey", 1, "t")


def test_a_curve_allows_other_columns_and_needs_kq(tmp_path):
    curve = _table(tmp_path, "J,KT,10KQ,EtaO\n0.2,0.4,0.8,0.16\n")
    assert check_table(curve, "curve") == []
    no_kq = _table(tmp_path, "J,KT,EtaO\n0.2,0.4,0.16\n")
    error = _one(check_table(no_kq, "curve"))
    assert error["kind"] == "MissingKey"
    assert "KQ" in error["message"] and "10KQ" in error["message"]


def test_pod_and_cad_tables(tmp_path):
    assert check_table(_table(tmp_path, "x_m,radius_m\n0,0\n1,0.1\n"), "pod") == []
    assert check_table(_table(tmp_path, "station_m\n0.1\n"), "stations_cad") == []
    error = _one(check_table(_table(tmp_path, "station\n0.1\n"), "stations_cad"))
    assert (error["kind"], error["column_name"], error["nearest"]) == ("UnknownKey", "station",
                                                                       "station_m")


def test_an_unknown_kind_of_table_is_a_program_error(tmp_path):
    with pytest.raises(KeyError):
        check_table(_table(tmp_path, "x_m\n0\n"), "stationz")


# The JSON Schema


def _validate(value: Any, schema: dict[str, Any], path: str = "") -> list[str]:
    """A small validator of the JSON Schema words that the schema uses."""
    problems: list[str] = []
    types = {"object": dict, "array": list, "string": str, "boolean": bool}
    if "type" in schema:
        wanted = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]

        def fits(kind: str) -> bool:
            if kind == "number":
                return isinstance(value, int | float) and not isinstance(value, bool)
            if kind == "integer":
                return isinstance(value, int) and not isinstance(value, bool)
            return isinstance(value, types[kind])

        if not any(fits(kind) for kind in wanted):
            return [f"{path}: not {wanted}"]
    if "const" in schema and value != schema["const"]:
        problems.append(f"{path}: not {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        problems.append(f"{path}: not in {schema['enum']}")
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        problems.append(f"{path}: does not match {schema['pattern']}")
    if isinstance(value, str) and len(value) < schema.get("minLength", 0):
        problems.append(f"{path}: too short")
    if isinstance(value, int | float) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            problems.append(f"{path}: below")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            problems.append(f"{path}: not above")
        if "maximum" in schema and value > schema["maximum"]:
            problems.append(f"{path}: above")
        if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
            problems.append(f"{path}: not below")
    if isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            problems.append(f"{path}: length {len(value)}")
        for index, item in enumerate(value):
            if "items" in schema:
                problems += _validate(item, schema["items"], f"{path}/{index}")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key, item in value.items():
            if "propertyNames" in schema:
                problems += _validate(key, schema["propertyNames"], f"{path}/{key}(name)")
            if key in properties:
                problems += _validate(item, properties[key], f"{path}/{key}")
            elif schema.get("additionalProperties") is False:
                problems.append(f"{path}/{key}: not allowed")
            elif isinstance(schema.get("additionalProperties"), dict):
                problems += _validate(item, schema["additionalProperties"], f"{path}/{key}")
        problems += [f"{path}/{key}: missing" for key in schema.get("required", [])
                     if key not in value]
        for key, needed in schema.get("dependentRequired", {}).items():
            if key in value:
                problems += [f"{path}/{k}: needed by {key}" for k in needed if k not in value]
    for sub in schema.get("allOf", []):
        problems += _validate(value, sub, path)
    if "if" in schema and not _validate(value, schema["if"], path):
        problems += _validate(value, schema["then"], path)
    if "anyOf" in schema and all(_validate(value, s, path) for s in schema["anyOf"]):
        problems.append(f"{path}: fits no form of anyOf")
    if "oneOf" in schema:
        fitting = [s for s in schema["oneOf"] if not _validate(value, s, path)]
        if len(fitting) != 1:
            problems.append(f"{path}: fits {len(fitting)} forms of oneOf")
    if "not" in schema and not _validate(value, schema["not"], path):
        problems.append(f"{path}: fits the 'not' form")
    return problems


def _yaml(tmp_path: Path, text: str) -> dict[str, Any]:
    return read_yaml(_top(tmp_path, text, "raw.yaml"))[0]


def test_the_schema_accepts_a_valid_file_and_refuses_a_wrong_key(tmp_path):
    schema = json_schema()
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert _validate(_yaml(tmp_path, FULL), schema) == []
    assert _validate(_yaml(tmp_path, BASE), schema) == []
    wrong = _validate(_yaml(tmp_path, BASE.replace("    frame: aft_rake", "    frme: aft_rake")),
                      schema)
    assert wrong
    slip = _validate(_yaml(tmp_path, BASE + "frame: aft_rake\n"), schema)
    assert "/frame: not allowed" in slip


@pytest.mark.parametrize(("old", "new"), [
    ("limits_deg: [-4, 6]", "limits_deg: [-4, 6], limits_rad: [-1, 1]"),
    ("limits_deg: [-4, 6]", "limits: [-4, 6]"),
    ("mass_kg: 70", "mass_kg: -70"),
    ("kind: strut", "kind: strutt"),
    ("  beam_m: 2.0", "  Beam: 2.0"),
    ("format: 1", "format: 2"),
    ("cg_m: [0.0, 0.0, 0.0]", "cg_m: middle"),
    ("gyration_m: [0.5, 0.7, 0.7]", ("gyration_m: [1, 1, 1]\n  inertia_cg_kgm2: [[1, 0, 0], "
                                     "[0, 1, 0], [0, 0, 1]]")),
    ("kind: strut", "kind: pod\n    upper: up"),
])
def test_the_schema_refuses_what_the_check_refuses(tmp_path, old, new):
    assert _validate(_yaml(tmp_path, BASE.replace(old, new)), json_schema())


def test_the_schema_accepts_a_partial_file(tmp_path):
    # A variant: it includes a top file and changes one value and the table of one part.
    variant = ("header: {format: 1, includes: [poc.yaml]}\nvalues: {beam_m: 7.0}\n"
               "parts:\n  rudder: {stations: rudder_b.csv}\n")
    assert _validate(_yaml(tmp_path, variant), json_schema()) == []
    assert _validate(_yaml(tmp_path, variant + "  pod: {nose_m: [0, 0, 0], upper: up}\n"),
                     json_schema()) == []  # no kind in this file: the keys of all kinds
    assert _validate(_yaml(tmp_path, variant.replace("stations:", "statons:")), json_schema())
    angle = variant + "servos:\n  rake: {limits_deg: [-4, 6], limits_rad: [-1, 1]}\n"
    assert _validate(_yaml(tmp_path, angle), json_schema())
    pod = variant + "  pod: {kind: pod, upper: up}\n"
    assert _validate(_yaml(tmp_path, pod), json_schema())
    assert _validate(_yaml(tmp_path, "values: {a: 1}\n"), json_schema())  # a header is needed


def test_the_schema_is_json_and_closed_at_each_map():
    schema = json_schema()
    json.dumps(schema)

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            if "properties" in node and not path.endswith("/if"):
                assert node.get("additionalProperties") is False, path
            # One file can be partial: only the header is required, and `if` and `not` forms.
            assert "required" not in node or path in ("", "/properties/header") or path.endswith(
                ("/if", "/not")), path
            for key, item in node.items():
                walk(item, f"{path}/{key}")
        elif isinstance(node, list):
            for index, item in enumerate(node):
                walk(item, f"{path}/{index}")

    walk(schema, "")
    assert schema["properties"]["header"]["properties"]["format"] == {"const": 1}
    angle = schema["properties"]["servos"]["additionalProperties"]["allOf"]
    assert angle == [{"not": {"required": ["limits_deg", "limits_rad"]}}]
    assert schema["properties"]["values"]["propertyNames"] == {"pattern": "^[a-z][a-z0-9_]*$"}
    mass = schema["properties"]["body"]["properties"]["mass_kg"]
    assert mass["type"] == ["number", "string"]


def _table_paths(fields: keys.Fields, path: str) -> set[str]:
    """All key paths of the table, read from the data of the table."""
    found: set[str] = set()
    for name, key in fields.keys.items():
        names = [f"{name}_deg", f"{name}_rad"] if key.angle else [name]
        for each in names:
            here = f"{path}/{each}"
            found.add(here)
            if key.fields is not None:
                found |= _table_paths(key.fields, here)
            if key.item is not None:
                found |= _table_paths_of_key(key.item, f"{here}/*")
    return found


def _table_paths_of_key(key: keys.Key, path: str) -> set[str]:
    return _table_paths(key.fields, path) if key.fields is not None else set()


def _schema_paths(node: dict[str, Any], path: str) -> set[str]:
    """All key paths of the schema: `properties`, at each depth, in each form."""
    found: set[str] = set()
    for name, sub in node.get("properties", {}).items():
        found.add(f"{path}/{name}")
        found |= _schema_paths(sub, f"{path}/{name}")
    if isinstance(node.get("additionalProperties"), dict):
        found |= _schema_paths(node["additionalProperties"], f"{path}/*")
    for word in ("oneOf", "anyOf", "allOf"):
        for sub in node.get(word, []):
            found |= _schema_paths(sub, path)
    if isinstance(node.get("items"), dict):
        found |= _schema_paths(node["items"], path)
    return found


def test_the_schema_has_exactly_the_keys_of_the_table():
    header = {"/header", "/header/format", "/header/includes"}
    assert _schema_paths(json_schema(), "") == _table_paths(KEYS, "") | header
    piece = _schema_paths(piece_schema(), "")
    assert piece == {p for p in _table_paths(KEYS, "") | header
                     if p.split("/")[1] not in ("use", "body", "name", "mesh", "references")}


def test_the_piece_schema_refuses_use_and_accepts_a_piece(tmp_path):
    schema = piece_schema()
    assert "use" not in schema["properties"] and "body" not in schema.get("required", [])
    piece = BASE.split("body:")[0] + "servos:" + BASE.split("servos:")[1]
    assert _validate(_yaml(tmp_path, piece), schema) == []
    assert _validate(_yaml(tmp_path, piece + "use: {}\n"), schema)


REFERENCES = """\
references:
  surfaces:
    file: cad/boat.stp
    unit: mm
    axes: body
    measure: true
    deflection_mm: 0.5
    match:
      rudder: [AftStrut, AftStrut#2]
      pod: []
"""


def test_the_schema_accepts_references_in_a_top_file_and_refuses_them_in_a_piece(tmp_path):
    top = _yaml(tmp_path, BASE + REFERENCES)
    assert _validate(top, json_schema()) == []
    assert "/references: not allowed" in _validate(top, piece_schema())
    reference = json_schema()["properties"]["references"]["additionalProperties"]
    assert set(reference["properties"]) == {"file", "unit", "axes", "measure", "match",
                                            "deflection_mm"}
    match = reference["properties"]["match"]["additionalProperties"]
    assert match["type"] == "array" and match["items"]["type"] == "string"
    for old, new in [("measure: true", "measure: 1"), ("deflection_mm: 0.5", "deflection_mm: 0"),
                     ("pod: []", "pod: [3]"), ("pod: []", "pod: hull"),
                     ("unit: mm", "unit: cm"), ("surfaces:", "Surfaces:")]:
        assert _validate(_yaml(tmp_path, BASE + REFERENCES.replace(old, new)), json_schema()), new


def test_references_are_checked_in_a_top_file_and_refused_in_a_piece(tmp_path):
    text = BASE + REFERENCES.replace("      pod: []\n", "")  # BASE has no pod
    assert _check(tmp_path, text) == []
    error = _one(_check(tmp_path, text.replace("rudder: [", "ruder: [")))
    assert (error["kind"], error["path"], error["nearest"]) == (
        "UnknownName", ["references", "surfaces", "match", "ruder"], "rudder")
    error = _one(_check(tmp_path, text.replace("boat.stp", "boat.igs")))
    assert (error["kind"], error["path"]) == ("WrongKind", ["references", "surfaces", "file"])
    piece = BASE.split("body:")[0] + "servos:" + BASE.split("servos:")[1] + REFERENCES
    error = _one(_check(tmp_path, piece.replace("      pod: []\n", ""), piece=True))
    assert (error["kind"], error["path"], error["line"]) == ("UnknownKey", ["references"],
                                                            piece.splitlines().index(
                                                                "references:") + 1)
    assert "top file" in error["message"]


def test_each_column_kind_is_in_the_table():
    assert set(COLUMNS) == {"stations", "stations_gomboc", "stations_cad", "pod", "curve"}


# The defaults under a key (the panel of a thing in the studio)


def test_the_defaults_under_a_thing_are_the_keys_that_the_text_does_not_give():
    data = {"parts": {
        "wing": {"kind": "foil", "stations": "w.csv", "from": {"source": "front"},
                 "flaps": {"f": {"servo": "s", "hinge_x_over_c": 0.7}}},
        "prop": {"kind": "propeller", "shaft": "s", "diameter_m": 0.1,
                 "position_m": [0, 0, 0], "axis": [1, 0, 0]}},
        "frames": {"rake": {"at_m": [0, 0, 0], "joint": {"axis": [0, 1, 0], "servo": "r"}},
                   "fixed": {"at_m": [0, 0, 0], "parent": "rake"}}}
    assert keys.defaults_under(("parts", "wing"), data) == (
        ("parts", "wing", "frame"), ("parts", "wing", "from", "incidence_deg"),
        ("parts", "wing", "flaps", "f", "eta", 0), ("parts", "wing", "flaps", "f", "eta", 1))
    # a key of another kind (axis of a propeller) is not a default of a foil; a given key is not
    assert keys.defaults_under(("parts", "prop"), data) == (
        ("parts", "prop", "frame"), ("parts", "prop", "wake_fraction"))
    assert keys.defaults_under(("frames", "rake"), data) == (
        ("frames", "rake", "parent"), ("frames", "rake", "joint", "mirror_command"))
    assert keys.defaults_under(("frames", "fixed"), data) == ()
    # an angle key given in the other unit has no default
    data["parts"]["wing"]["from"]["incidence_rad"] = 0.01
    assert ("parts", "wing", "from", "incidence_deg") not in keys.defaults_under(
        ("parts", "wing"), data)
    assert keys.defaults_under(("parts", "none"), data) == ()
    assert keys.defaults_under(("parts", "wing", "kind"), data) == ()


def test_each_default_under_a_thing_has_its_origin_in_the_text():
    text = hs.craft.read(ROOT / "vessels" / "minipoc" / "minipoc.yaml")
    found = keys.defaults_under(("parts", "front_foil"), text.description.data)
    assert ("parts", "front_foil", "frame") in found
    for path in found:
        assert text.origin_of(path).kind == "default"
    aft = text.pieces["aft"]
    for path in keys.defaults_under(("frames", "aft_rake"), aft.data):
        assert text.origin_of(path, "aft").kind == "default"
