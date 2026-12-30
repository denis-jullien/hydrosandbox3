"""One id for each layer of a craft (design 6.6; stage 2 of the craft in Python, Task 7).

`craft.ids` gives the id of each layer: shape, mechanism, mass, propulsion, sensors, actuation,
references (stage 3, Task 7), and the whole craft. An edit of one layer changes the id of that
layer and the whole id only. No field of a craft document is in no layer.
"""

import fnmatch
import pickle
from typing import Any

import pytest
from built_crafts import ROOT, typed_kitefoil, typed_minipoc
from helpers import BODY_PART, user_boat
from made_source import source_craft, spanned_craft

import hydrosandbox as hs
from hydrosandbox.project import document
from hydrosandbox.project.document import (
    LAYERS,
    identity,
    layer_documents,
    layer_ids,
    to_document,
)

AF = hs.Airfoil.naca4("0012")
FULL_TAU_S = 0.05


HULL_STL = ROOT / "vessels" / "minipoc" / "assets" / "MINIPOC_2m_cut.stl"
"""A file for the references of `full` (the file is not read as triangles here)."""


def full(*, chord_m=0.1, rake_limits=(-0.2, 0.2), battery_kg=4.0, kt=(0.5, -0.3, 0.0, 0.0),
         radar_z_m=-0.3, tau_s=FULL_TAU_S, one_flap_actuator=True, radar=True,
         fuselage_rotation=((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
         reference_at_m=None):
    """A craft with each kind of part and each optional record: two flaps, a declared foot
    (`ends_on`), a joint, a turned mount, a pod, a point mass on the joint, a propeller with an
    open-water record and a radar on the mount, an actuator with limits; with `reference_at_m`,
    a reference placed there with a `match` and a deflection. The keywords edit one value
    each."""
    rake = hs.Joint("rake", (-0.8, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=rake_limits)
    fuselage = hs.Mount("fuselage", (0.0, 0.0, 0.6), fuselage_rotation)
    flap_port = hs.Flap("flap_port", 0.75, limits_rad=(-0.3, 0.3), eta=(0.0, 0.5))
    flap_stbd = hs.Flap("flap_stbd", 0.75, limits_rad=(-0.3, 0.3), eta=(0.5, 1.0))
    foil = hs.Foil("foil", sections=(hs.Section((0.0, -0.4, 0.6), chord_m, AF),
                                     hs.Section((0.0, 0.4, 0.6), chord_m, AF)),
                   flaps=(flap_port, flap_stbd))
    mast = hs.Strut("mast", sections=(hs.Section((0.0, 0.0, 0.0), 0.1, AF),
                                      hs.Section((0.0, 0.0, 0.59), 0.1, AF)),
                    ends_on={"last": foil})
    elevator = hs.Foil("elevator", sections=(hs.Section((-0.8, -0.2, 0.6), 0.07, AF),
                                             hs.Section((-0.8, 0.2, 0.6), 0.07, AF)), on=rake)
    pod = hs.Pod("pod", nose_m=(0.12, 0.0, 0.62),
                 stations=((0.0, 0.0), (0.04, 0.025), (0.25, 0.025), (0.32, 0.0)), on=fuselage)
    battery = hs.PointMass("battery", mass_kg=battery_kg, position_m=(-0.8, 0.0, 0.3), on=rake)
    prop = hs.Propeller("prop", (-0.3, 0.0, 0.62), 0.1, limits_revps=(0.0, 50.0), on=fuselage,
                        open_water=hs.OpenWater(kt=kt, kq=(0.05, -0.03, 0.0, 0.0),
                                                j_range=(0.2, 1.2)), power_limit_w=900.0,
                        torque_limit_nm=5.0)
    parts = [foil, mast, elevator, pod, battery, prop]
    if radar:
        parts.append(hs.HeightRadar("radar", (0.5, 0.0, radar_z_m), on=fuselage))
    if one_flap_actuator:
        flaps = [hs.FirstOrder("flaps", [flap_port, flap_stbd], tau_s, limits=(-0.2, 0.2))]
    else:
        flaps = [hs.FirstOrder("flap_port", flap_port, tau_s),
                 hs.FirstOrder("flap_stbd", flap_stbd, tau_s)]
    actuators = [*flaps, hs.FirstOrder("rake", rake, tau_s), hs.FirstOrder("prop", prop, 0.1, rate_limit=40.0)]
    references = () if reference_at_m is None else (hs.Reference(
        HULL_STL, hs.Placement(reference_at_m, hs.Axes("+x", "-y", "-z"), "m"),
        match={"foil": ("wing",), "pod": ()}, deflection_m=1e-3),)
    return hs.Craft("full", parts, body=BODY_PART, actuators=actuators, references=references)


def _changed(a, b):
    """The fields of `CraftIds` that differ between `a` and `b`."""
    return {name for name in a._fields if getattr(a, name) != getattr(b, name)}


def test_craft_ids_has_a_field_for_each_layer_and_the_whole_id_is_the_craft_id():
    craft = full()
    ids = craft.ids
    assert isinstance(ids, hs.CraftIds)
    assert ids._fields == (*LAYERS, "whole")
    assert all(len(value) == 16 and int(value, 16) >= 0 for value in ids)
    assert len(set(ids)) == len(ids)  # an empty layer has its own id (the "layer" key)
    assert craft.id == ids.whole == identity(to_document(craft))
    # The whole id of today does not move (baseline key ids/vessel of the reference boat).
    assert hs.reference_boat().ids.whole == "6188a161a53bdef4"


@pytest.mark.parametrize(("layer", "edit"), [
    ("shape", {"chord_m": 0.11}),               # a section
    ("mechanism", {"rake_limits": (-0.25, 0.2)}),  # a joint travel
    # A mount rotation (review M2): another proper rotation (determinant +1) of the mount of the
    # pod, the propeller and the radar.
    ("mechanism", {"fuselage_rotation": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0))}),
    ("mass", {"battery_kg": 4.5}),              # a point mass
    ("propulsion", {"kt": (0.55, -0.3, 0.0, 0.0)}),  # an open-water curve
    ("sensors", {"radar_z_m": -0.35}),          # a radar
    ("actuation", {"tau_s": 0.06}),             # a time constant
    # a reference (Task 7): its placement, with a reference on both crafts
    ("references", {"reference_at_m": (-0.85, 0.0, 0.14)}),
])
def test_an_edit_of_one_layer_changes_its_id_and_the_whole_id_only(layer, edit):
    base: dict[str, Any] = (
        {"reference_at_m": (-0.85, 0.0, 0.135)} if layer == "references" else {})
    assert _changed(full(**base).ids, full(**edit).ids) == {layer, "whole"}


def test_a_reference_is_in_the_references_layer_and_the_whole_id_only():
    # Task 7: a craft with no reference has no "references" key in its document, so its ids are
    # those of before; a reference changes the references layer and the whole id only.
    plain, placed = full(), full(reference_at_m=(-0.85, 0.0, 0.135))
    assert "references" not in to_document(plain)
    assert _changed(plain.ids, placed.ids) == {"references", "whole"}
    # The path of the file is in the whole id only (as the path of a shape source).
    doc = to_document(placed)
    moved = {**doc, "references": [{**doc["references"][0], "path": "elsewhere/hull.stl"}]}
    ids, whole = layer_ids(moved)
    assert ids == layer_ids(doc)[0] and whole != placed.id


def test_a_mass_of_the_body_is_in_the_mass_layer():
    craft = full()
    heavier = hs.Craft(craft.name, craft.parts,
                       body=hs.Body(71.0, BODY_PART.cg_m, inertia_cg_kgm2=BODY_PART.inertia_cg_kgm2),
                       actuators=craft.actuators)
    assert _changed(craft.ids, heavier.ids) == {"mass", "whole"}


def test_the_command_map_is_in_the_mechanism_id():
    # Ruling T5: which command drives which thing is in the mechanism; the law is in the
    # actuation. One actuator on the two flaps (one command `flaps_cmd`) against one actuator on
    # each flap (two commands), with the same time constant.
    one, two = full(one_flap_actuator=True), full(one_flap_actuator=False)
    assert [str(c) for c in one.controls()] != [str(c) for c in two.controls()]
    changed = _changed(one.ids, two.ids)
    assert "mechanism" in changed
    assert not changed & {"shape", "mass", "propulsion", "sensors"}


def test_a_craft_name_is_in_the_whole_id_only():
    craft = full()
    renamed = hs.Craft("other", craft.parts, body=craft.body, actuators=craft.actuators)
    assert _changed(craft.ids, renamed.ids) == {"whole"}


def test_a_radar_on_the_body_is_in_the_sensors_layer_only():
    with_radar, without = full(radar=False), full(radar=False)
    on_body = hs.Craft(with_radar.name, [*with_radar.parts, hs.HeightRadar("aft", (-1.0, 0.0, -0.3))],
                       body=with_radar.body, actuators=with_radar.actuators)
    assert _changed(without.ids, on_body.ids) == {"sensors", "whole"}


def test_the_ids_are_made_one_time_for_a_craft(monkeypatch):
    calls = []
    real = document.identity

    def counted(doc):
        calls.append(doc.get("layer", "whole"))
        return real(doc)

    monkeypatch.setattr(document, "identity", counted)
    craft = full()
    first = craft.ids
    assert sorted(calls) == sorted((*LAYERS, "whole"))
    assert craft.ids is first and craft.id == first.whole and craft.ids.shape == first.shape
    assert len(calls) == len(LAYERS) + 1  # no identity at the second ask


def test_the_whole_id_alone_does_not_make_the_ids_of_the_layers(monkeypatch):
    # Review M5: `craft.id` makes the whole id only (one identity); `craft.ids` then makes the
    # seven layer ids and reads the kept whole id. Each is made one time for a craft object.
    calls = []
    real = document.identity

    def counted(doc):
        calls.append(doc.get("layer", "whole"))
        return real(doc)

    monkeypatch.setattr(document, "identity", counted)
    craft = full()
    whole = craft.id
    assert calls == ["whole"]
    assert craft.id is whole and calls == ["whole"]
    ids = craft.ids
    assert ids.whole is whole
    assert sorted(calls) == sorted((*LAYERS, "whole"))  # the seven layers, no second whole
    assert craft.ids is ids and craft.id is whole and len(calls) == len(LAYERS) + 1


def test_the_kept_ids_are_not_in_a_pickle_and_a_copy_makes_them_again():
    craft = full()
    ids = craft.ids
    data = pickle.dumps(craft)
    assert ids.whole.encode() not in data and ids.shape.encode() not in data
    back = pickle.loads(data)
    assert back.ids == ids


def test_a_field_with_no_layer_is_refused():
    doc = to_document(full())
    doc["parts"][0]["later"] = 1.0
    with pytest.raises(hs.InvalidDefinition, match="'later' of a Foil document is in no layer"):
        layer_documents(doc)
    doc = to_document(full())
    doc["parts"][0]["flaps"][0]["later"] = 1.0
    with pytest.raises(hs.InvalidDefinition, match="of a Flap document"):
        layer_documents(doc)
    doc = to_document(full())
    doc["actuators"][0]["later"] = 1.0
    with pytest.raises(hs.InvalidDefinition, match="of a FirstOrder document"):
        layer_documents(doc)
    doc = to_document(full())
    doc["later"] = 1.0
    with pytest.raises(hs.InvalidDefinition, match="of a Craft document"):
        layer_documents(doc)


# The walk: no field of a craft document is in no layer.


_NOT_FIELDS = ("type", "format", "declared_at")
"""Keys that are not fields of a layer: `identity` reads no `format` and no `declared_at`, and a
`type` changes with its record only."""


def _leaves(value, path, kinds):
    """(path, kinds) of each leaf of `value`, with the types of the records on its path: each
    item of a list of records, the first item of any other list (the points of an airfoil, a
    vector)."""
    if isinstance(value, dict):
        if "type" in value:
            kinds = (*kinds, value["type"])
        for key, item in value.items():
            if key not in _NOT_FIELDS:
                yield from _leaves(item, (*path, key), kinds)
    elif isinstance(value, list):
        items = value if value and isinstance(value[0], dict) else value[:1]
        for index, item in enumerate(items):
            yield from _leaves(item, (*path, index), kinds)
    else:
        yield path, kinds


def _signature(path, kinds):
    """The field of a leaf with no list index, and the types of the records on its path: one
    edit for each field of each kind of record in each kind of part."""
    return kinds, tuple(key for key in path if isinstance(key, str))


def _get(doc, path):
    for key in path[:-1]:
        doc = doc[key]
    return doc, path[-1]


def _other(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, int | float):
        return value + 1.0
    return value + "_x"


_ON_FRAME = "mechanism?"
"""In `_FIELD_LAYERS`: the mechanism layer when the part is on a joint or a mount, or has a flap.
The name of a part is the key of its entry in each layer where the part has an entry, and the
mechanism has an entry for each part on a frame and each flap (design 6.6)."""

_FIELD_LAYERS: dict[str, frozenset[str]] = {
    # The craft. The name and the axes of the craft file are in the whole id only (Task 8: the
    # parts of a document are in body axes, so one boat written in two axes has one id for each
    # layer).
    "name": frozenset(),
    "axes": frozenset(),
    "body.*": frozenset({"mass"}),
    # The references (Task 7): each field but the path is in the references layer; the path is in
    # the whole id only.
    "references.path": frozenset(),
    "references.*": frozenset({"references"}),
    "hulls.path": frozenset(),  # the hulls by the same rule
    "hulls.*": frozenset({"hull"}),
    # Shape: each shape, each pod, each flap place and hinge, each junction.
    "Foil.name": frozenset({"shape", _ON_FRAME}),
    "Foil.sections.*": frozenset({"shape"}),
    "Foil.flaps.eta": frozenset({"shape"}),
    "Foil.flaps.hinge_x_over_c": frozenset({"shape"}),
    "Foil.flaps.span_m": frozenset({"shape"}),
    "Foil.ends_on.*": frozenset({"shape"}),
    "Strut.name": frozenset({"shape", _ON_FRAME}),
    "Strut.sections.*": frozenset({"shape"}),
    # A part with a shape source (stage 3, ruling W6): the shape id is made from the hash of the
    # file and the values of the craft file; the path is in the whole id only, as the name of
    # the craft.
    "Foil.source.path": frozenset(),
    "Foil.source.*": frozenset({"shape"}),
    "Strut.source.path": frozenset(),
    "Strut.source.*": frozenset({"shape"}),
    "Strut.ends_on.*": frozenset({"shape"}),
    "Pod.name": frozenset({"shape", _ON_FRAME}),
    "Pod.nose_m": frozenset({"shape"}),
    "Pod.stations": frozenset({"shape"}),
    # Mechanism: the limits of each flap (the flap is a thing: its name names it) and of each
    # propeller speed.
    "Foil.flaps.name": frozenset({"mechanism"}),
    "Foil.flaps.limits_rad": frozenset({"mechanism"}),
    "Propeller.limits_revps": frozenset({"mechanism"}),
    # Propulsion: each propeller and its curve.
    "Propeller.name": frozenset({"propulsion", "mechanism"}),
    "Propeller.position_m": frozenset({"propulsion"}),
    "Propeller.diameter_m": frozenset({"propulsion"}),
    "Propeller.axis": frozenset({"propulsion"}),
    "Propeller.open_water.*": frozenset({"propulsion"}),
    "Propeller.power_limit_w": frozenset({"propulsion"}),
    "Propeller.torque_limit_nm": frozenset({"propulsion"}),
    "Propeller.torque_curve.*": frozenset({"propulsion"}),
    # Mass: the body (above), the point masses.
    "PointMass.name": frozenset({"mass", _ON_FRAME}),
    "PointMass.mass_kg": frozenset({"mass"}),
    "PointMass.position_m": frozenset({"mass"}),
    # Sensors: each radar.
    "HeightRadar.name": frozenset({"sensors", _ON_FRAME}),
    "HeightRadar.position_m": frozenset({"sensors"}),
    "HeightRadar.boresight": frozenset({"sensors"}),
    "Vn300.name": frozenset({"sensors", _ON_FRAME}),
    "Vn300.position_m": frozenset({"sensors"}),
    "Vn300.x_axis": frozenset({"sensors"}),
    "Vn300.z_axis": frozenset({"sensors"}),
    # The joint or mount of a part: its name in the layer of the part (the foot snap of the mesh
    # reads it for a foil, a strut or a pod), the whole record in the mechanism (pivot, axis,
    # limits, rotation, the parent chain).
    "Foil.on.name": frozenset({"shape", "mechanism"}),
    "Strut.on.name": frozenset({"shape", "mechanism"}),
    "Pod.on.name": frozenset({"shape", "mechanism"}),
    "Propeller.on.name": frozenset({"propulsion", "mechanism"}),
    "PointMass.on.name": frozenset({"mass", "mechanism"}),
    "HeightRadar.on.name": frozenset({"sensors", "mechanism"}),
    "Vn300.on.name": frozenset({"sensors", "mechanism"}),
    "*.on.*": frozenset({"mechanism"}),
    # Actuation: each actuator. Which command drives which thing is in the mechanism (T5).
    "FirstOrder.name": frozenset({"mechanism", "actuation"}),
    "FirstOrder.drives": frozenset({"mechanism"}),
    "FirstOrder.time_constant_s": frozenset({"actuation"}),
    "FirstOrder.limits": frozenset({"actuation"}),
    "FirstOrder.rate_limit": frozenset({"actuation"}),
}
"""The layers of each field of a craft document, written here from design 6.6 (and the rulings
T5 and the Task 8 axes), not from the tables of `hydrosandbox.project.document`. A key is the
kind of the record below the craft (a part kind, `FirstOrder`) and the field path, or the field
path of the craft. An exact key comes first, then the first pattern (`fnmatch`) in this order."""


def _field_key(path, kinds):
    """The key of a leaf in `_FIELD_LAYERS`: the kind of its part or actuator and its field path
    with no list index; the field path for a field of the craft."""
    keys = [key for key in path if isinstance(key, str)]
    if keys[0] in ("parts", "actuators"):
        return ".".join((kinds[1], *keys[1:]))
    return ".".join(keys)


def _expected_layers(key, record):
    """The layers of the field `key` (`_FIELD_LAYERS`) of `record` (its part or actuator, None
    for a field of the craft). A field that the table does not know fails the test."""
    layers = _FIELD_LAYERS.get(key)
    if layers is None:
        layers = next((value for pattern, value in _FIELD_LAYERS.items()
                       if "*" in pattern and fnmatch.fnmatchcase(key, pattern)), None)
    if layers is None:
        pytest.fail(f"the field {key} is not in the table of the layers of this test: add it to "
                    "the table _FIELD_LAYERS (design 6.6)")
    on_frame = record is not None and (record.get("on") is not None or bool(record.get("flaps")))
    return {layer for layer in layers if layer != _ON_FRAME} | (
        {"mechanism"} if _ON_FRAME in layers and on_frame else set())


@pytest.mark.parametrize("make", [
    hs.reference_boat,
    lambda: typed_minipoc()[0],
    user_boat,
    full,
    lambda: full(reference_at_m=(-0.85, 0.0, 0.135)),
    source_craft,
    spanned_craft,
], ids=["reference_boat", "minipoc", "user_boat", "full", "full_with_reference", "source_craft",
        "spanned_craft"])
def test_each_field_of_a_craft_document_is_in_its_layers(make):
    # For each field of each record of the document (each part, flap, joint, mount, section,
    # airfoil, open-water record, body, actuator), a change of its value changes the whole id and
    # the ids of the layers of `_FIELD_LAYERS`, and no other id (review M2: a field in a wrong
    # layer fails, not only a field in no layer). A field that comes later is walked too, and
    # fails until the table has it. A null value is not changed (`full` gives each optional
    # record a value).
    doc = to_document(make())
    before, whole = layer_ids(doc)
    seen = set()
    walked = 0
    for path, kinds in list(_leaves(doc, (), ())):
        signature = _signature(path, kinds)
        holder, key = _get(doc, path)
        value = holder[key]
        if value is None or signature in seen:
            continue
        seen.add(signature)
        record = doc[path[0]][path[1]] if path[0] in ("parts", "actuators") else None
        expected = _expected_layers(_field_key(path, kinds), record)
        holder[key] = _other(value)
        after, changed_whole = layer_ids(doc)
        holder[key] = value
        moved = {name for name in LAYERS if after[name] != before[name]}
        assert changed_whole != whole, path
        assert moved == expected, (
            f"the field {'.'.join(map(str, path))} ({' > '.join(kinds)}) moved the layers "
            f"{sorted(moved)}, design 6.6 gives {sorted(expected)}")
        walked += 1
    assert layer_ids(doc) == (before, whole)  # each value is back
    assert walked > 20


# The shape id of one part: the key of an import report (Task 7 fix round 1, ruling U9).


@pytest.mark.parametrize("make", [
    hs.reference_boat,
    lambda: typed_minipoc()[0],
    lambda: typed_kitefoil()[0],
    full,
    spanned_craft,
], ids=["reference_boat", "minipoc", "kitefoil", "full", "spanned_craft"])
def test_the_shape_id_of_a_part_is_its_entry_in_the_shape_layer_of_the_craft(make):
    craft = make()
    entries = {entry["name"]: entry
               for entry in layer_documents(to_document(craft))["shape"]["parts"]}
    for part in craft.lifting_parts():
        assert hs.part_shape_id(part) == identity(entries[part.name]), part.name


def _foil(*, chord_m=0.1, flap_limits=(-0.3, 0.3), flap_eta=(0.0, 0.5), hinge=0.75,
          joint="rake", joint_at=(-0.8, 0.0, 0.0), ends_on=None):
    """A foil on a joint, with one flap. The keywords edit one value each."""
    rake = hs.Joint(joint, joint_at, (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))
    flap = hs.Flap("flap", hinge, limits_rad=flap_limits, eta=flap_eta)
    sections = (hs.Section((-0.8, -0.2, 0.6), chord_m, AF), hs.Section((-0.8, 0.2, 0.6), 0.07, AF))
    return hs.Foil("elevator", sections=sections, flaps=(flap,), on=rake, ends_on=ends_on)


def test_the_shape_id_of_a_part_holds_its_shape_only():
    base = hs.part_shape_id(_foil())
    # The mechanism: the travel of a flap, the place of the joint. The whole part document moves.
    same: list[dict[str, Any]] = [{"flap_limits": (-0.25, 0.3)}, {"joint_at": (-0.85, 0.0, 0.01)}]
    for edit in same:
        assert hs.part_shape_id(_foil(**edit)) == base, edit
        assert identity(to_document(_foil(**edit))) != identity(to_document(_foil())), edit
    # The shape: a section, the place and the hinge of a flap, the name of the joint, a junction.
    other = hs.Strut("strut", sections=(hs.Section((-0.8, 0.0, 0.0), 0.1, AF),
                                        hs.Section((-0.8, 0.0, 0.59), 0.1, AF)))
    edits: list[dict[str, Any]] = [{"chord_m": 0.11}, {"flap_eta": (0.0, 0.6)}, {"hinge": 0.7},
                                   {"joint": "tilt"}, {"ends_on": {"first": other}}]
    for edit in edits:
        assert hs.part_shape_id(_foil(**edit)) != base, edit
