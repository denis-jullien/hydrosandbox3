# tests/project/test_document.py
import copy
import dataclasses

import pytest

import hydrosandbox as hs
from hydrosandbox.errors import MissingKeys, UnknownKeys
from hydrosandbox.mesh.solve import PartChange
from hydrosandbox.project.document import from_document, identity, to_document


def test_round_trip_keeps_the_craft():
    v = hs.reference_boat()
    doc = to_document(v)
    back = from_document(doc)
    assert to_document(back) == doc and back.id == v.id
    assert back.part("front_foil", hs.Foil).flaps[1].angle == v.thing("flap_stbd", hs.Flap).angle
    assert back.part_names() == v.part_names() and back.body == v.body

def test_identity_rounds_numbers_and_ignores_the_declaration_site():
    doc = to_document(hs.reference_boat())
    same, other = copy.deepcopy(doc), copy.deepcopy(doc)
    body = same["body"]
    body["mass_kg"] = 70                     # integer in place of 70.0
    body["declared_at"] = "elsewhere.py:1"
    assert identity(same) == identity(doc) and len(identity(doc)) == 16
    body["mass_kg"] = 70.000000001
    assert identity(same) == identity(doc)
    other["body"]["mass_kg"] = 70.1
    assert identity(other) != identity(doc)

def test_compare_lists_the_differences_by_path():
    from hydrosandbox.project.document import compare
    doc = to_document(hs.reference_boat())
    new = copy.deepcopy(doc)
    new["body"]["mass_kg"] = 73.0
    assert compare(doc, doc) == []
    assert compare(doc, new) == ["body.mass_kg: 70 -> 73"]

def test_bad_documents_are_refused_with_data():
    doc = to_document(hs.reference_boat())
    wrong = copy.deepcopy(doc); wrong["parts"][0]["type"] = "Foyl"
    with pytest.raises(UnknownKeys, match=r"Foyl; did you mean Foil\?"):
        from_document(wrong)
    short = copy.deepcopy(doc); del short["body"]["mass_kg"]
    with pytest.raises(MissingKeys, match="mass_kg"):
        from_document(short)


# Tests added after the brief: each ruling of task 11.

import json

import numpy as np

from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.definition.frames import Pose
from hydrosandbox.definition.parts import frame_of
from hydrosandbox.errors import InvalidDefinition, LooksLikeDegrees
from hydrosandbox.handles import Frame
from hydrosandbox.project.document import FORMAT_VERSION, compare


def _pod_vessel():
    loop = hs.Airfoil.naca4("2412")
    xy = [*loop.upper[::-1], *loop.lower[1:]]
    own = hs.Airfoil.from_points("own 2412", [(2.0 * x + 1.0, 2.0 * y - 0.5) for x, y in xy])
    flap = hs.Flap("flap", 0.7, limits_rad=(-0.35, 0.35), eta=(0.2, 0.8))
    turn = ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    keel = hs.Mount("keel", (0.1, 0.0, 0.3), turn)
    foil = hs.Foil("foil", sections=(hs.Section((0.0, -0.4, 0.45), 0.1, own, twist_rad=0.02),
                                     hs.Section((0.0, 0.4, 0.45), 0.1, own)),
                   flaps=(flap,))
    body = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                   inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
    pod = hs.Pod("pod", nose_m=(0.2, 0.0, 0.0), stations=((0.0, 0.0), (0.05, 0.02), (0.3, 0.0)),
                 on=keel)
    return hs.Craft("with_pod", [foil, pod], body=body,
                    actuators=[hs.FirstOrder("flap", flap, 0.05)])


def _plain_only(value, path="doc"):
    if isinstance(value, dict):
        for key, item in value.items():
            assert type(key) is str, path
            _plain_only(item, f"{path}.{key}")
    elif isinstance(value, list):
        for k, item in enumerate(value):
            _plain_only(item, f"{path}[{k}]")
    else:
        assert type(value) in (str, int, float, bool, type(None)), f"{path}: {type(value)}"


def test_round_trip_of_a_pod_an_own_airfoil_and_a_turned_mount():
    v = _pod_vessel()
    doc = to_document(v)
    back = from_document(json.loads(json.dumps(doc)))
    assert to_document(back) == doc and back.id == v.id
    assert back.part("pod", hs.Pod) == v.part("pod", hs.Pod) and frame_of(back.part("pod", hs.Pod)) == Frame("keel")
    assert back.part("foil", hs.Foil).sections[0].airfoil == v.part("foil", hs.Foil).sections[0].airfoil
    assert back.part("foil", hs.Foil).sections[0].airfoil.name == "own 2412"
    keel = frame_tree_of(back).joint(Frame("keel"))
    assert keel is not None
    assert keel.kind == "mount" and keel.rotation == ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    assert np.allclose(frame_tree_of(back).pose(Frame("keel")).rotation, frame_tree_of(v).pose(Frame("keel")).rotation)
    assert back.name == "with_pod" and back.part_names() == ("foil", "pod")
    on = doc["parts"][1]["on"]
    assert on["type"] == "Mount" and on["rotation"] == [list(row) for row in keel.rotation]
    assert "axis" not in on and doc["actuators"][0]["drives"] == ["flap"]


def _explicit(v):
    """The solve of dt 5 ms, 6 m/s, 4 to 10 m/s with the counts of the rule of each lifting part
    of `v` given in `parts`: a document with a part mesh of each part."""
    rule = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    parts={p.name: rule.part(v, p.name) for p in v.lifting_parts()})


def test_round_trip_of_each_record_and_of_a_changed_solve():
    v = hs.reference_boat()
    plan = _explicit(v)
    changed = plan.with_part("elevator", chordwise=5, max_ring_aspect=3.0, tip_inset=0.1,
                             least_strips=8)
    doc = to_document(changed)
    back = from_document(json.loads(json.dumps(doc)))
    assert back == changed and to_document(back) == doc
    assert back.mesh_id == changed.mesh_id != plan.mesh_id
    assert back.part(v, "elevator") == hs.PartMesh(5, 3.0, 0.1, 8)
    assert dict(doc["parts"])["elevator"]["least_strips"] == 8
    assert back.declared_at == changed.declared_at and dict(back.parts or {}) == dict(changed.parts or {})
    records = [v.body, v.part("front_foil", hs.Foil).sections[1], v.part("front_foil", hs.Foil).flaps[0],
               v.thing("flap_port", hs.Flap), v.part("prop", hs.Propeller), v.thing("rake", hs.Joint),
               dataclasses.replace(v.part("rudder", hs.Strut), ends_on=None),  # ends_on: in a craft only
               hs.PointMass("ballast", mass_kg=3.0, position_m=(0.1, 0.0, 0.0)),
               hs.HeightRadar("radar", position_m=(0.5, 0.0, 0.0)), hs.Airfoil.naca4("0012"),
               hs.Signal("flap", "angle", "rad"), hs.Control("flap_cmd", "rad"),
               hs.Quantity("surge", 1, "m/s"), v.thing("yaw", hs.Joint), changed.part(v, "elevator"),
               hs.Mount("keel", (0.1, 0.0, 0.3), ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))),
               PartChange(least_strips=4)]
    for record in records:
        doc = to_document(record)
        assert doc["type"] == type(record).__name__
        back = from_document(doc)
        assert back == record and type(back) is type(record) and to_document(back) == doc
    assert to_document(hs.Signal("flap", "angle", "rad")) == {
        "type": "Signal", "part": "flap", "name": "angle", "unit": "rad"}


def test_restored_records_keep_the_declaration_site_of_the_document():
    doc = to_document(hs.reference_boat())
    assert "test_document.py:" in doc["body"]["declared_at"]
    doc["body"]["declared_at"] = "boat.json:3"
    del doc["parts"][0]["declared_at"]
    doc["parts"][2]["on"]["parent"]["declared_at"] = "boat.json:9"   # the joint rake
    del doc["parts"][2]["on"]["declared_at"]                         # the joint yaw
    doc["actuators"][0]["declared_at"] = "boat.json:12"
    back = from_document(doc)
    assert back.body.declared_at == "boat.json:3"
    assert back.part("front_foil", hs.Foil).declared_at == "document"
    assert frame_tree_of(back).declared_at(Frame("rake")) == "boat.json:9"
    assert frame_tree_of(back).declared_at(Frame("yaw")) == "document"
    assert back.actuators[0].declared_at == "boat.json:12"


def test_documents_hold_plain_python_values_only():
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    # NumPy values on purpose: the document must hold Python values all the same.
    with_numpy = hs.Solve(
        dt_s=np.float64(0.005),
        reference_speed_ms=np.float32(6.0),  # pyright: ignore[reportArgumentType]
        speed_range_ms=np.array([4.0, 10.0]),  # pyright: ignore[reportArgumentType]
        parts={"front_foil": hs.PartMesh(np.int64(4), np.float64(4.0))},  # pyright: ignore[reportArgumentType]
    )
    mass = hs.PointMass("ballast", mass_kg=np.float64(3.0),
                        position_m=np.array([0.1, 0.0, 0.0]))  # pyright: ignore[reportArgumentType]
    size = hs.Quantity("surge", np.int64(1))  # pyright: ignore[reportArgumentType]
    for obj in (v, _pod_vessel(), plan, with_numpy, mass, v.thing("yaw", hs.Joint), v.actuators[0], size):
        doc = to_document(obj)
        _plain_only(doc)
        assert json.loads(json.dumps(doc)) == doc


def test_to_document_refuses_an_object_with_no_document_form():
    with pytest.raises(InvalidDefinition, match="Pose has no document form") as caught:
        to_document(Pose.identity())
    assert caught.value.data["type"] == "Pose" and "Craft" in str(caught.value.data["known"])


def test_identity_ignores_key_order_every_declaration_site_and_the_format():
    v = hs.reference_boat()
    doc = to_document(v)
    assert v.id == identity(doc) and len(v.id) == 16 and int(v.id, 16) >= 0
    moved = copy.deepcopy(doc)
    moved["parts"][0]["sections"][0]["declared_at"] = "elsewhere.py:2"
    moved["parts"][2]["on"]["declared_at"] = "elsewhere.py:3"
    moved["actuators"][1]["declared_at"] = "elsewhere.py:4"
    moved["format"] = 99
    turned = dict(reversed(list(moved.items())))
    assert identity(turned) == identity(doc)
    plan = _explicit(v)
    assert identity(to_document(plan)) != v.id and len(plan.mesh_id) == 16
    other = copy.deepcopy(doc)
    other["parts"][0]["sections"][0]["chord_m"] = 0.1001
    assert identity(other) != identity(doc)
    assert identity({"x": -0.0}) == identity({"x": 0}) and identity({"x": 1e-12}) != identity({"x": 0})


def test_a_solve_document_with_tip_cosine_is_refused_by_name():
    v = hs.reference_boat()
    plan = to_document(_explicit(v))
    old = copy.deepcopy(plan)
    for _, part_plan in old["parts"]:
        part_plan["tip_cosine"] = part_plan.pop("tip_inset")
    with pytest.raises(UnknownKeys, match="tip_cosine") as caught:
        from_document(old)
    assert "tip_inset" in str(caught.value)                    # the nearest name


def test_from_document_errors_name_the_path():
    doc = to_document(hs.reference_boat())
    wrong = copy.deepcopy(doc); wrong["parts"][0]["type"] = "Foyl"
    with pytest.raises(UnknownKeys) as caught:
        from_document(wrong)
    assert str(caught.value).startswith("parts[front_foil]: unknown type Foyl")
    assert caught.value.data["path"] == "parts[front_foil]" and caught.value.data["nearest"] == ["Foil"]
    extra = copy.deepcopy(doc); extra["body"]["mass_kgg"] = 70.0
    with pytest.raises(UnknownKeys, match=r"^body: unknown field mass_kgg; did you mean mass_kg\?"):
        from_document(extra)
    short = copy.deepcopy(doc); del short["body"]["mass_kg"]
    with pytest.raises(MissingKeys, match=r"^body: missing field\(s\) mass_kg") as missed:
        from_document(short)
    assert missed.value.data == {"path": "body", "missing": ["mass_kg"]}
    untyped = copy.deepcopy(doc); del untyped["parts"][0]["sections"][1]["type"]
    with pytest.raises(MissingKeys, match=r"^parts\[front_foil\]\.sections\[1\]: missing field\(s\) type"):
        from_document(untyped)
    joint = copy.deepcopy(doc); joint["parts"][2]["on"]["axiss"] = joint["parts"][2]["on"].pop("axis")
    with pytest.raises(UnknownKeys, match=r"^parts\[elevator\]\.on: unknown field axiss; did you mean axis\?"):
        from_document(joint)
    thing = copy.deepcopy(doc); thing["actuators"][2]["drives"] = ["rak"]
    with pytest.raises(UnknownKeys, match=r"^actuators\[rake\]\.drives: unknown thing rak; did you mean rake\?"):
        from_document(thing)
    with pytest.raises(UnknownKeys, match=r"^document: unknown type Craftt; did you mean Craft\?"):
        from_document({**doc, "type": "Craftt"})
    with pytest.raises(InvalidDefinition, match="read only in the actuators of a Craft"):
        from_document(doc["actuators"][0])


def test_a_craft_document_of_another_format_is_refused():
    doc = to_document(hs.reference_boat())
    with pytest.raises(InvalidDefinition, match=r"format 2; this version of hydrosandbox reads format 1") as caught:
        from_document({**doc, "format": 2, "new_field": 0})
    assert caught.value.data["format"] == 2 and caught.value.data["expected"] == FORMAT_VERSION == 1
    with pytest.raises(MissingKeys, match="format"):
        from_document({key: value for key, value in doc.items() if key != "format"})


def test_a_check_that_fails_while_a_record_is_rebuilt_keeps_its_kind():
    doc = to_document(hs.reference_boat())
    light = copy.deepcopy(doc); light["body"]["mass_kg"] = -1.0
    with pytest.raises(InvalidDefinition, match=r"^body: body: mass_kg=-1 must be > 0") as caught:
        from_document(light)
    assert caught.value.data["path"] == "body" and caught.value.data["value"] == -1.0
    degrees = copy.deepcopy(doc); degrees["parts"][0]["flaps"][0]["limits_rad"] = [-20.0, 20.0]
    with pytest.raises(LooksLikeDegrees, match=r"^parts\[front_foil\]\.flaps\[flap_port\]: "):
        from_document(degrees)
    narrow = copy.deepcopy(doc); narrow["parts"][0]["sections"][1]["chord_m"] = 0.0
    with pytest.raises(InvalidDefinition, match=r"^parts\[front_foil\]\.sections\[1\]: section: chord_m=0") as caught:
        from_document(narrow)
    assert caught.value.data["path"] == "parts[front_foil].sections[1]"
    dotted = copy.deepcopy(doc); dotted["parts"][0]["flaps"][0]["name"] = "flap.port"
    with pytest.raises(InvalidDefinition, match=r"^parts\[front_foil\]\.flaps\[flap\.port\]: flap: name"):
        from_document(dotted)


def test_compare_names_parts_frames_plans_and_list_positions():
    v = hs.reference_boat()
    doc = to_document(v)
    new = copy.deepcopy(doc)
    foil = next(p for p in new["parts"] if p["name"] == "front_foil")
    foil["sections"][1]["chord_m"] = 0.15
    foil["sections"][1]["airfoil"]["name"] = "NACA 4415"
    foil["declared_at"] = "elsewhere.py:1"
    new["body"]["mass_kg"] = 70  # equal number
    new["parts"][2]["on"]["parent"]["at_m"][0] = -0.8
    new["parts"] = [p for p in new["parts"] if p["name"] != "prop"] + [
        to_document(hs.Pod("pod", nose_m=(0.0, 0.0, 0.4), stations=((0.0, 0.0), (0.2, 0.0))))]
    assert compare(doc, new) == [
        'parts[front_foil].sections[1].airfoil.name: "NACA 4412" -> "NACA 4415"',
        "parts[front_foil].sections[1].chord_m: 0.14 -> 0.15",
        "parts[elevator].on.parent.at_m[0]: -0.83 -> -0.8",
        "parts[prop]: removed",
        "parts[pod]: added",
    ]
    assert compare(new, doc)[-2:] == ["parts[pod]: removed", "parts[prop]: added"]
    plan = _explicit(v)
    changed = plan.with_part("front_foil", chordwise=5)
    assert compare(to_document(plan), to_document(changed)) == ["parts[front_foil].chordwise: 4 -> 5"]
    assert compare({"a": [1, 2]}, {"a": [1, 2, 3], "b": None}) == ["a[2]: added", "b: added"]
    assert compare({"a": 1.0000000001}, {"a": 1}) == []


def test_round_trip_of_an_oblique_revolute_axis_is_exact():
    tilted = hs.Joint("tilted", (-0.8, 0.1, 0.0), (0.1, 0.1, 0.1), limits_rad=(-0.26, 0.26))

    body = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                   inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
    weight = hs.PointMass("weight", 1.0, (-0.8, 0.1, 0.0), on=tilted)
    craft = hs.Craft("tilted", [weight], body=body, actuators=[hs.FirstOrder("rake", tilted, 0.05)])
    doc = to_document(craft)
    back = from_document(json.loads(json.dumps(doc)))
    assert to_document(back) == doc
    tilted_back, tilted_made = frame_tree_of(back).joint(Frame("tilted")), frame_tree_of(craft).joint(Frame("tilted"))
    assert tilted_back is not None and tilted_made is not None and tilted_back.axis == tilted_made.axis


def test_a_solve_document_has_the_format_at_the_top_level():
    v = hs.reference_boat()
    plan = _explicit(v)
    doc = to_document(plan)
    assert doc["format"] == FORMAT_VERSION == 1 and from_document(doc) == plan
    assert identity({**doc, "format": 7}) == identity(doc)
    with pytest.raises(InvalidDefinition, match=r"^document: solve document format 2; this version of hydrosandbox reads format 1") as caught:
        from_document({**doc, "format": 2})
    assert caught.value.data == {"path": "", "format": 2, "expected": 1}
    with pytest.raises(MissingKeys, match=r"^document: missing field\(s\) format"):
        from_document({key: value for key, value in doc.items() if key != "format"})
    nested = {key: value for key, value in doc.items() if key != "format"}
    assert _plain_nested(nested) == plan
    with pytest.raises(InvalidDefinition, match=r"^inner: solve document format 2"):
        _plain_nested({**doc, "format": 2})


def _plain_nested(doc):
    from hydrosandbox.project.document import _plain  # pyright: ignore[reportPrivateUsage]

    return _plain(doc, "inner")


# Added in the fix wave: the document rule (review issue 7) and the number check (issue 8).

def _sections(doc):
    for part in doc["parts"]:
        yield from part.get("sections", [])


def test_a_document_without_its_optional_fields_loads_with_the_same_identity():
    v = hs.reference_boat()
    doc = to_document(v)
    short = copy.deepcopy(doc)
    for section in _sections(short):
        del section["twist_rad"]
    elevator = short["parts"][2]
    del elevator["on"]                                     # the elevator is on the body; the rudder keeps yaw
    back = from_document(short)
    assert back.part("elevator", hs.Foil).on is None and back.part("front_foil", hs.Foil).sections[0].twist_rad == 0.0
    assert identity(short) != v.id                         # the joint of the elevator is not its default
    removed = identity(short)
    elevator["on"] = None                                  # the default, written out
    assert identity(short) == removed and from_document(short).part("elevator", hs.Foil).on is None
    no_twist = copy.deepcopy(doc)
    for section in _sections(no_twist):
        del section["twist_rad"]
    assert identity(no_twist) == v.id == from_document(no_twist).id
    plan = _explicit(v)
    plan_doc = to_document(plan)
    del plan_doc["step_ratio_limits"]
    for _, part_plan in plan_doc["parts"]:
        del part_plan["max_ring_aspect"]
        if part_plan["tip_inset"] == 0.25:                      # each part (design 19.17, rule A)
            del part_plan["tip_inset"]
        if part_plan["least_strips"] == 16:                     # a foil; a strut gets 8 (rule B)
            del part_plan["least_strips"]
    assert from_document(plan_doc) == plan and identity(plan_doc) == identity(to_document(plan))
    assert from_document(plan_doc).mesh_id == plan.mesh_id
    no_inset = copy.deepcopy(plan_doc)
    for _, part_plan in no_inset["parts"]:
        part_plan.pop("tip_inset", None)
    assert {p.tip_inset for p in from_document(no_inset).parts.values()} == {0.25}
    no_least = copy.deepcopy(plan_doc)
    for _, part_plan in no_least["parts"]:
        part_plan.pop("least_strips", None)
    assert {p.least_strips for p in from_document(no_least).parts.values()} == {16}
    required = copy.deepcopy(doc); del required["parts"][0]["sections"][0]["chord_m"]
    with pytest.raises(MissingKeys, match=r"sections\[0\]: missing field\(s\) chord_m"):
        from_document(required)


def test_a_new_field_with_a_default_changes_no_identity(monkeypatch):
    import dataclasses
    from types import MappingProxyType

    from hydrosandbox.project import document
    v = hs.reference_boat()
    doc = to_document(v)
    before = identity(doc)

    @dataclasses.dataclass(frozen=True)
    class Section(hs.Section):                           # a later Section with one field more
        grip_m: float = 0.25

    # The table of records is read-only (fix wave of 1b): put a new table in its place.
    later = MappingProxyType({**document._RECORDS, "Section": Section})
    monkeypatch.setattr(document, "_RECORDS", later)
    written = copy.deepcopy(doc)
    for section in _sections(written):
        section["grip_m"] = 0.25                         # the new to_document writes the default
    assert identity(written) == before == identity(doc)
    assert isinstance(from_document(doc).part("front_foil", hs.Foil).sections[0], Section)   # an old file loads
    moved = copy.deepcopy(written); moved["parts"][0]["sections"][0]["grip_m"] = 0.3
    assert identity(moved) != before
    twisted = copy.deepcopy(doc); twisted["parts"][0]["sections"][0]["twist_rad"] = 0.01
    assert identity(twisted) != before


@pytest.mark.parametrize("value", [True, "70", None, [70.0]])
def test_a_number_field_refuses_a_bool_and_a_text(value):
    from hydrosandbox.errors import InvalidDefinition
    doc = to_document(hs.reference_boat())
    doc["body"]["mass_kg"] = value
    with pytest.raises(InvalidDefinition, match=r"^body: body: mass_kg=") as caught:
        from_document(doc)
    assert caught.value.data["path"] == "body"
    doc["body"]["mass_kg"] = 70
    assert from_document(doc).body.mass_kg == 70.0


# Added in the fix wave: compare takes documents or definition objects (review issue 11).

def test_compare_takes_two_objects_or_two_documents_and_refuses_a_mix():
    from hydrosandbox.errors import InvalidDefinition
    v, w = hs.reference_boat(), hs.reference_boat()
    assert hs.compare(v, w) == [] == hs.compare(to_document(v), to_document(w))
    plan = _explicit(v)
    assert hs.compare(plan, plan.with_part("rudder", chordwise=2)) == ["parts[rudder].chordwise: 3 -> 2"]
    with pytest.raises(InvalidDefinition, match="compare: a document and a Craft; give two documents or two"):
        hs.compare(to_document(v), w)
    with pytest.raises(InvalidDefinition, match="int has no document form"):
        hs.compare(1, 2)


# Added in plan 1b, task 2: compare follows the document rule (a field at its default is not a
# difference), so two documents with one identity give no line.

def test_compare_gives_no_line_for_a_missing_field_at_its_default():
    v = hs.reference_boat()
    doc = to_document(v)
    no_twist = copy.deepcopy(doc)
    for section in _sections(no_twist):
        del section["twist_rad"]
    assert identity(no_twist) == identity(doc)
    assert compare(no_twist, doc) == [] == compare(doc, no_twist)
    written, removed = copy.deepcopy(doc), copy.deepcopy(doc)
    for index in (2, 3):                                        # the elevator and the rudder
        written["parts"][index]["on"] = None                    # the default, written out
        del removed["parts"][index]["on"]
    for short in (written, removed):                            # no part on rake or yaw now
        short["actuators"] = [a for a in short["actuators"] if a["name"] not in ("rake", "yaw")]
    assert identity(written) == identity(removed) == from_document(removed).id
    assert compare(written, removed) == [] == compare(removed, written)
    assert compare(doc, removed) == ["actuators[rake]: removed", "actuators[yaw]: removed",
                                     "parts[elevator].on: removed", "parts[rudder].on: removed"]
    assert identity(doc) != identity(removed)                  # yaw is not the default
    plan = to_document(_explicit(v))
    short_plan = copy.deepcopy(plan)
    del short_plan["step_ratio_limits"]
    for _, part_plan in short_plan["parts"]:
        if part_plan["tip_inset"] == 0.25:                      # the default (a foil)
            del part_plan["tip_inset"]
        if part_plan["least_strips"] == 16:                     # the default (a foil)
            del part_plan["least_strips"]
    assert identity(short_plan) == identity(plan) and compare(plan, short_plan) == []
    other_format = {**doc, "format": FORMAT_VERSION + 1}         # the top-level format is not in the identity
    assert identity(other_format) == identity(doc) and compare(doc, other_format) == []


def test_a_flap_with_no_elements_has_the_document_of_before():
    assert "elements" not in to_document(hs.Flap("flap", 0.7, limits_deg=(-9, 15)))
    assert "elements" not in to_document(hs.Flap("flap", 0.7, limits_deg=(-9, 15), eta=(0.2, 0.8)))


def test_the_lift_effect_of_a_flap_is_in_its_document_only_when_it_is_not_one():
    assert "lift_effect" not in to_document(hs.Flap("flap", 0.7, limits_deg=(-9, 15)))
    flap = hs.Flap("flap", 0.7, limits_deg=(-9, 15), lift_effect=0.8)
    doc = to_document(flap)
    assert doc["lift_effect"] == 0.8 and from_document(doc) == flap


def test_a_flap_by_elements_goes_through_the_document():
    flap = hs.Flap("flap", 0.7, limits_deg=(-9, 15), elements=("Inner", "Outer"))
    doc = to_document(flap)
    assert doc["eta"] is None and doc["elements"] == ["Inner", "Outer"]
    assert from_document(doc) == flap
    assert to_document(from_document(doc)) == doc
    # `elements` is a field of the shape layer, as `span_m` is.
    from hydrosandbox.project import document
    assert document._FLAP_LAYERS["elements"] == document._FLAP_LAYERS["span_m"]
    # a null eta needs span_m or elements
    bare = {key: value for key, value in doc.items() if key != "elements"}
    with pytest.raises(hs.InvalidDefinition, match="eta is null and the flap has no span_m or"):
        from_document(bare)
