# tests/project/test_document.py
import copy

import pytest

import hydrosandbox as hs
from hydrosandbox.errors import MissingKeys, UnknownKeys
from hydrosandbox.project.document import from_document, identity, to_document


def test_round_trip_keeps_the_vessel():
    v = hs.reference_boat()
    doc = to_document(v)
    back = from_document(doc)
    assert to_document(back) == doc and back.id == v.id
    assert back.parts.front_foil.flaps[1].angle == v.parts.flap_stbd.angle
    assert back.fields() == v.fields()

def test_identity_rounds_numbers_and_ignores_the_declaration_site():
    doc = to_document(hs.reference_boat())
    same, other = copy.deepcopy(doc), copy.deepcopy(doc)
    body = next(p for p in same["parts"] if p["name"] == "body")
    body["mass_kg"] = 70                     # integer in place of 70.0
    body["declared_at"] = "elsewhere.py:1"
    assert identity(same) == identity(doc) and len(identity(doc)) == 16
    body["mass_kg"] = 70.000000001
    assert identity(same) == identity(doc)
    next(p for p in other["parts"] if p["name"] == "body")["mass_kg"] = 70.1
    assert identity(other) != identity(doc)

def test_compare_lists_the_differences_by_path():
    from hydrosandbox.project.document import compare
    doc = to_document(hs.reference_boat())
    new = copy.deepcopy(doc)
    next(p for p in new["parts"] if p["name"] == "body")["mass_kg"] = 73.0
    assert compare(doc, doc) == []
    assert compare(doc, new) == ["parts[body].mass_kg: 70 -> 73"]

def test_bad_documents_are_refused_with_data():
    doc = to_document(hs.reference_boat())
    wrong = copy.deepcopy(doc); wrong["parts"][1]["type"] = "Foyl"
    with pytest.raises(UnknownKeys, match=r"Foyl; did you mean Foil\?"):
        from_document(wrong)
    short = copy.deepcopy(doc); del short["parts"][0]["mass_kg"]
    with pytest.raises(MissingKeys, match="mass_kg"):
        from_document(short)


# Tests added after the brief: each ruling of task 11.

import json
from typing import NamedTuple

import numpy as np

from hydrosandbox.errors import InvalidDefinition, LooksLikeDegrees
from hydrosandbox.project.document import FORMAT_VERSION, compare


class WithPod(NamedTuple):
    body: hs.RigidBody
    foil: hs.Foil
    flap: hs.Servo
    pod: hs.Pod


def _pod_vessel():
    loop = hs.Airfoil.naca4("2412")
    xy = [*loop.upper[::-1], *loop.lower[1:]]
    own = hs.Airfoil.from_points("own 2412", [(2.0 * x + 1.0, 2.0 * y - 0.5) for x, y in xy])
    flap = hs.Servo("flap", time_constant_s=0.05, limits_rad=(-0.35, 0.35))
    frames = hs.FrameTree()
    turn = ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    keel = frames.fixed("keel", at_m=(0.1, 0.0, 0.3), rotation=turn)
    foil = hs.Foil("foil", sections=(hs.Section((0.0, -0.4, 0.45), 0.1, own, twist_rad=0.02),
                                     hs.Section((0.0, 0.4, 0.45), 0.1, own)),
                   flaps=(hs.Flap(flap.angle, hinge_x_over_c=0.7, eta_from=0.2, eta_to=0.8),))
    body = hs.RigidBody("body", mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                        inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
    pod = hs.Pod("pod", nose_m=(0.2, 0.0, 0.0), stations=((0.0, 0.0), (0.05, 0.02), (0.3, 0.0)),
                 frame=keel)
    return hs.Vessel("with_pod", WithPod(body, foil, flap, pod), frames=frames)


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


def test_round_trip_of_a_pod_an_own_airfoil_and_a_fixed_turned_joint():
    v = _pod_vessel()
    doc = to_document(v)
    back = from_document(json.loads(json.dumps(doc)))
    assert to_document(back) == doc and back.id == v.id
    assert back.parts.pod == v.parts.pod and back.parts.pod.frame == hs.Frame("keel")
    assert back.parts.foil.sections[0].airfoil == v.parts.foil.sections[0].airfoil
    assert back.parts.foil.sections[0].airfoil.name == "own 2412"
    keel = back.frames.joint(hs.Frame("keel"))
    assert keel.kind == "fixed" and keel.rotation == ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    assert np.allclose(back.frames.pose(hs.Frame("keel")).rotation, v.frames.pose(hs.Frame("keel")).rotation)
    assert back.frames.frozen and back.name == "with_pod" and type(back.parts).__name__ == "Parts"
    joints = {j["frame"]["name"]: j for j in doc["frames"]["joints"]}
    assert joints["keel"]["kind"] == "fixed" and "axis" not in joints["keel"]


def test_round_trip_of_each_record_and_of_a_changed_mesh_plan():
    v = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    changed = plan.with_(v.parts.elevator, chordwise=5, max_ring_aspect=3.0, tip_inset=0.1,
                         least_strips=8)
    doc = to_document(changed)
    back = from_document(json.loads(json.dumps(doc)))
    assert back == changed and to_document(back) == doc and back.id == changed.id != plan.id
    assert back.of(v.parts.elevator) == hs.PartPlan(5, 3.0, 0.1, 8)
    assert dict(doc["plans"])["elevator"]["least_strips"] == 8
    assert back.declared_at == changed.declared_at and isinstance(back.plans, tuple)
    records = [v.parts.body, v.parts.front_foil.sections[1], v.parts.front_foil.flaps[0],
               v.parts.flap_port, v.parts.motor, v.parts.prop, v.parts.rudder,
               hs.PointMass("ballast", mass_kg=3.0, position_m=(0.1, 0.0, 0.0)),
               hs.HeightRadar("radar", position_m=(0.5, 0.0, 0.0)), hs.Airfoil.naca4("0012"),
               hs.Signal("flap", "angle", "rad"), hs.Control("flap_cmd", "rad"),
               hs.Quantity("surge", 1, "m/s"), hs.Frame("aft_yaw"), changed.of(v.parts.elevator)]
    for record in records:
        doc = to_document(record)
        assert doc["type"] == type(record).__name__
        back = from_document(doc)
        assert back == record and type(back) is type(record) and to_document(back) == doc
    assert to_document(hs.Signal("flap", "angle", "rad")) == {
        "type": "Signal", "part": "flap", "name": "angle", "unit": "rad"}


def test_restored_records_keep_the_declaration_site_of_the_document():
    doc = to_document(hs.reference_boat())
    assert "test_document.py:" in doc["parts"][0]["declared_at"]
    doc["parts"][0]["declared_at"] = "boat.json:3"
    del doc["parts"][1]["declared_at"]
    doc["frames"]["joints"][0]["declared_at"] = "boat.json:9"
    del doc["frames"]["joints"][1]["declared_at"]
    back = from_document(doc)
    assert back.parts.body.declared_at == "boat.json:3"
    assert back.parts.front_foil.declared_at == "document"
    assert back.frames.declared_at(hs.Frame("aft_rake")) == "boat.json:9"
    assert back.frames.declared_at(hs.Frame("aft_yaw")) == "document"


def test_documents_hold_plain_python_values_only():
    v = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    # NumPy values on purpose: the document must hold Python values all the same.
    with_numpy = hs.MeshPlan(
        dt_s=np.float64(0.005),
        reference_speed_ms=np.float32(6.0),  # pyright: ignore[reportArgumentType]
        speed_range_ms=np.array([4.0, 10.0]),  # pyright: ignore[reportArgumentType]
        plans=(("front_foil", hs.PartPlan(np.int64(4), np.float64(4.0))),),  # pyright: ignore[reportArgumentType]
    )
    mass = hs.PointMass("ballast", mass_kg=np.float64(3.0),
                        position_m=np.array([0.1, 0.0, 0.0]))  # pyright: ignore[reportArgumentType]
    size = hs.Quantity("surge", np.int64(1))  # pyright: ignore[reportArgumentType]
    for obj in (v, _pod_vessel(), plan, with_numpy, mass, v.frames, size):
        doc = to_document(obj)
        _plain_only(doc)
        assert json.loads(json.dumps(doc)) == doc


def test_to_document_refuses_an_object_with_no_document_form():
    with pytest.raises(InvalidDefinition, match="Pose has no document form") as caught:
        to_document(hs.Pose.identity())
    assert caught.value.data["type"] == "Pose" and "Vessel" in str(caught.value.data["known"])


def test_identity_ignores_key_order_every_declaration_site_and_the_format():
    v = hs.reference_boat()
    doc = to_document(v)
    assert v.id == identity(doc) and len(v.id) == 16 and int(v.id, 16) >= 0
    moved = copy.deepcopy(doc)
    moved["parts"][1]["sections"][0]["declared_at"] = "elsewhere.py:2"
    moved["frames"]["joints"][1]["declared_at"] = "elsewhere.py:3"
    moved["format"] = 99
    turned = dict(reversed(list(moved.items())))
    assert identity(turned) == identity(doc)
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert plan.id == identity(to_document(plan)) != v.id
    other = copy.deepcopy(doc)
    other["parts"][1]["sections"][0]["chord_m"] = 0.1001
    assert identity(other) != identity(doc)
    assert identity({"x": -0.0}) == identity({"x": 0}) and identity({"x": 1e-12}) != identity({"x": 0})


def test_a_plan_document_with_tip_cosine_is_refused_by_name():
    v = hs.reference_boat()
    plan = to_document(hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))
    old = copy.deepcopy(plan)
    for _, part_plan in old["plans"]:
        part_plan["tip_cosine"] = part_plan.pop("tip_inset")
    with pytest.raises(UnknownKeys, match="tip_cosine") as caught:
        from_document(old)
    assert "tip_inset" in str(caught.value)                    # the nearest name


def test_from_document_errors_name_the_path():
    doc = to_document(hs.reference_boat())
    wrong = copy.deepcopy(doc); wrong["parts"][1]["type"] = "Foyl"
    with pytest.raises(UnknownKeys) as caught:
        from_document(wrong)
    assert str(caught.value).startswith("parts[front_foil]: unknown type Foyl")
    assert caught.value.data["path"] == "parts[front_foil]" and caught.value.data["nearest"] == ["Foil"]
    extra = copy.deepcopy(doc); extra["parts"][0]["mass_kgg"] = 70.0
    with pytest.raises(UnknownKeys, match=r"^parts\[body\]: unknown field mass_kgg; did you mean mass_kg\?"):
        from_document(extra)
    short = copy.deepcopy(doc); del short["parts"][0]["mass_kg"]
    with pytest.raises(MissingKeys, match=r"^parts\[body\]: missing field\(s\) mass_kg") as missed:
        from_document(short)
    assert missed.value.data == {"path": "parts[body]", "missing": ["mass_kg"]}
    untyped = copy.deepcopy(doc); del untyped["parts"][1]["sections"][1]["type"]
    with pytest.raises(MissingKeys, match=r"^parts\[front_foil\]\.sections\[1\]: missing field\(s\) type"):
        from_document(untyped)
    joint = copy.deepcopy(doc); joint["frames"]["joints"][0]["kind"] = "revolut"
    with pytest.raises(UnknownKeys, match=r"^frames\.joints\[aft_rake\]: unknown joint kind revolut; did you mean revolute\?"):
        from_document(joint)
    with pytest.raises(UnknownKeys, match=r"^document: unknown type Vesel; did you mean Vessel\?"):
        from_document({**doc, "type": "Vesel"})
    with pytest.raises(InvalidDefinition, match="read only in the joints"):
        from_document(doc["frames"]["joints"][0])


def test_a_vessel_document_of_another_format_is_refused():
    doc = to_document(hs.reference_boat())
    with pytest.raises(InvalidDefinition, match=r"format 2; this version of hydrosandbox reads format 1") as caught:
        from_document({**doc, "format": 2, "new_field": 0})
    assert caught.value.data["format"] == 2 and caught.value.data["expected"] == FORMAT_VERSION == 1
    with pytest.raises(MissingKeys, match="format"):
        from_document({key: value for key, value in doc.items() if key != "format"})


def test_a_check_that_fails_while_a_record_is_rebuilt_keeps_its_kind():
    doc = to_document(hs.reference_boat())
    light = copy.deepcopy(doc); light["parts"][0]["mass_kg"] = -1.0
    with pytest.raises(InvalidDefinition, match=r"^parts\[body\]: rigid body 'body': mass_kg=-1 must be > 0") as caught:
        from_document(light)
    assert caught.value.data["path"] == "parts[body]" and caught.value.data["value"] == -1.0
    degrees = copy.deepcopy(doc); degrees["parts"][5]["limits_rad"] = [-20.0, 20.0]
    with pytest.raises(LooksLikeDegrees, match=r"^parts\[flap_port\]: "):
        from_document(degrees)
    narrow = copy.deepcopy(doc); narrow["parts"][1]["sections"][1]["chord_m"] = 0.0
    with pytest.raises(InvalidDefinition, match=r"^parts\[front_foil\]\.sections\[1\]: section: chord_m=0") as caught:
        from_document(narrow)
    assert caught.value.data["path"] == "parts[front_foil].sections[1]"
    dotted = copy.deepcopy(doc); dotted["parts"][1]["flaps"][0]["angle"]["part"] = "flap.port"
    with pytest.raises(InvalidDefinition, match=r"^parts\[front_foil\]\.flaps\[0\]\.angle: part name"):
        from_document(dotted)


def test_compare_names_parts_frames_plans_and_list_positions():
    v = hs.reference_boat()
    doc = to_document(v)
    new = copy.deepcopy(doc)
    foil = next(p for p in new["parts"] if p["name"] == "front_foil")
    foil["sections"][1]["chord_m"] = 0.15
    foil["sections"][1]["airfoil"]["name"] = "NACA 4415"
    foil["declared_at"] = "elsewhere.py:1"
    next(p for p in new["parts"] if p["name"] == "body")["mass_kg"] = 70  # equal number
    new["frames"]["joints"][0]["at_m"][0] = -0.8
    new["parts"] = [p for p in new["parts"] if p["name"] != "prop"] + [
        to_document(hs.Pod("pod", nose_m=(0.0, 0.0, 0.4), stations=((0.0, 0.0), (0.2, 0.0))))]
    assert compare(doc, new) == [
        "frames.joints[aft_rake].at_m[0]: -0.83 -> -0.8",
        'parts[front_foil].sections[1].airfoil.name: "NACA 4412" -> "NACA 4415"',
        "parts[front_foil].sections[1].chord_m: 0.14 -> 0.15",
        "parts[prop]: removed",
        "parts[pod]: added",
    ]
    assert compare(new, doc)[-2:] == ["parts[pod]: removed", "parts[prop]: added"]
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    changed = plan.with_(v.parts.front_foil, chordwise=5)
    assert compare(to_document(plan), to_document(changed)) == ["plans[front_foil].chordwise: 4 -> 5"]
    assert compare({"a": [1, 2]}, {"a": [1, 2, 3], "b": None}) == ["a[2]: added", "b: added"]
    assert compare({"a": 1.0000000001}, {"a": 1}) == []


def test_round_trip_of_an_oblique_revolute_axis_is_exact():
    rake = hs.Servo("rake", time_constant_s=0.05, limits_rad=(-0.26, 0.26))
    frames = hs.FrameTree()
    frames.revolute("tilted", at_m=(-0.8, 0.1, 0.0), axis=(0.1, 0.1, 0.1), angle=rake.angle)

    class Parts(NamedTuple):
        body: hs.RigidBody
        rake: hs.Servo

    body = hs.RigidBody("body", mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                        inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
    doc = to_document(hs.Vessel("tilted", Parts(body, rake), frames=frames))
    assert to_document(from_document(json.loads(json.dumps(doc)))) == doc


def test_a_mesh_plan_document_has_the_format_at_the_top_level():
    v = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    doc = to_document(plan)
    assert doc["format"] == FORMAT_VERSION == 1 and from_document(doc) == plan
    assert identity({**doc, "format": 7}) == identity(doc) == plan.id
    with pytest.raises(InvalidDefinition, match=r"^document: mesh plan document format 2; this version of hydrosandbox reads format 1") as caught:
        from_document({**doc, "format": 2})
    assert caught.value.data == {"path": "", "format": 2, "expected": 1}
    with pytest.raises(MissingKeys, match=r"^document: missing field\(s\) format"):
        from_document({key: value for key, value in doc.items() if key != "format"})
    nested = {key: value for key, value in doc.items() if key != "format"}
    assert _plain_nested(nested) == plan
    with pytest.raises(InvalidDefinition, match=r"^inner: mesh plan document format 2"):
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
    framed = [part for part in short["parts"] if part.pop("frame", None) is not None]  # the elevator and the rudder lose aft_yaw
    back = from_document(short)
    assert back.parts.elevator.frame == hs.BODY and back.parts.front_foil.sections[0].twist_rad == 0.0
    assert identity(short) != v.id                         # the frame of the elevator is not its default
    removed = identity(short)
    for part in framed:
        part["frame"] = {"type": "Frame", "name": "body"}  # the default, written out
    assert identity(short) == removed and from_document(short).parts.elevator.frame == hs.BODY
    no_twist = copy.deepcopy(doc)
    for section in _sections(no_twist):
        del section["twist_rad"]
    assert identity(no_twist) == v.id == from_document(no_twist).id
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    plan_doc = to_document(plan)
    del plan_doc["step_ratio_limits"]
    for _, part_plan in plan_doc["plans"]:
        del part_plan["max_ring_aspect"]
        if part_plan["tip_inset"] == 0.25:                      # a foil; for_vessel gives a strut 0
            del part_plan["tip_inset"]
        if part_plan["least_strips"] == 16:                     # a foil; for_vessel gives a strut 1
            del part_plan["least_strips"]
    assert from_document(plan_doc) == plan and identity(plan_doc) == plan.id
    no_inset = copy.deepcopy(plan_doc)
    for _, part_plan in no_inset["plans"]:
        part_plan.pop("tip_inset", None)
    assert {p.tip_inset for p in from_document(no_inset).part_plans().values()} == {0.25}
    no_least = copy.deepcopy(plan_doc)
    for _, part_plan in no_least["plans"]:
        part_plan.pop("least_strips", None)
    assert {p.least_strips for p in from_document(no_least).part_plans().values()} == {16}
    required = copy.deepcopy(doc); del required["parts"][1]["sections"][0]["chord_m"]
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
    assert isinstance(from_document(doc).parts.front_foil.sections[0], Section)   # an old file loads
    moved = copy.deepcopy(written); moved["parts"][1]["sections"][0]["grip_m"] = 0.3
    assert identity(moved) != before
    twisted = copy.deepcopy(doc); twisted["parts"][1]["sections"][0]["twist_rad"] = 0.01
    assert identity(twisted) != before


@pytest.mark.parametrize("value", [True, "70", None, [70.0]])
def test_a_number_field_refuses_a_bool_and_a_text(value):
    from hydrosandbox.errors import InvalidDefinition
    doc = to_document(hs.reference_boat())
    doc["parts"][0]["mass_kg"] = value
    with pytest.raises(InvalidDefinition, match=r"^parts\[body\]: rigid body 'body': mass_kg=") as caught:
        from_document(doc)
    assert caught.value.data["path"] == "parts[body]"
    doc["parts"][0]["mass_kg"] = 70
    assert from_document(doc).parts.body.mass_kg == 70.0


# Added in the fix wave: compare takes documents or definition objects (review issue 11).

def test_compare_takes_two_objects_or_two_documents_and_refuses_a_mix():
    from hydrosandbox.errors import InvalidDefinition
    v, w = hs.reference_boat(), hs.reference_boat()
    assert hs.compare(v, w) == [] == hs.compare(to_document(v), to_document(w))
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert hs.compare(plan, plan.with_(v.parts.rudder, chordwise=2)) == ["plans[rudder].chordwise: 3 -> 2"]
    with pytest.raises(InvalidDefinition, match="compare: a document and a Vessel; give two documents or two"):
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
    for part in written["parts"]:
        if "frame" in part:
            part["frame"] = {"type": "Frame", "name": "body"}   # the default, written out
    for part in removed["parts"]:
        part.pop("frame", None)
    assert identity(written) == identity(removed)
    assert compare(written, removed) == [] == compare(removed, written)
    assert compare(doc, removed) == ["parts[elevator].frame: removed", "parts[rudder].frame: removed"]
    assert identity(doc) != identity(removed)                  # aft_yaw is not the default
    plan = to_document(hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))
    short_plan = copy.deepcopy(plan)
    del short_plan["step_ratio_limits"]
    for _, part_plan in short_plan["plans"]:
        if part_plan["tip_inset"] == 0.25:                      # the default (a foil)
            del part_plan["tip_inset"]
        if part_plan["least_strips"] == 16:                     # the default (a foil)
            del part_plan["least_strips"]
    assert identity(short_plan) == identity(plan) and compare(plan, short_plan) == []
    other_format = {**doc, "format": FORMAT_VERSION + 1}         # the top-level format is not in the identity
    assert identity(other_format) == identity(doc) and compare(doc, other_format) == []
