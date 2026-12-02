"""One id for each layer of a craft (design 6.6; stage 2 of the craft in Python, Task 7).

`craft.ids` gives the id of each layer: shape, mechanism, mass, propulsion, sensors, actuation,
and the whole craft. An edit of one layer changes the id of that layer and the whole id only. No
field of a craft document is in no layer.
"""

import pickle
from pathlib import Path
from typing import Any

import pytest
from helpers import BODY_PART, user_boat

import hydrosandbox as hs
from hydrosandbox.project import document
from hydrosandbox.project.document import (
    LAYERS,
    identity,
    layer_documents,
    layer_ids,
    to_document,
)

ROOT = Path(__file__).resolve().parents[2]
AF = hs.Airfoil.naca4("0012")
FULL_TAU_S = 0.05


def full(*, chord_m=0.1, rake_limits=(-0.2, 0.2), battery_kg=4.0, kt=(0.5, -0.3, 0.0, 0.0),
         radar_z_m=-0.3, tau_s=FULL_TAU_S, one_flap_actuator=True, radar=True):
    """A craft with each kind of part and each optional record: two flaps, a declared foot
    (`ends_on`), a joint, a turned mount, a pod, a point mass on the joint, a propeller with an
    open-water record and a radar on the mount, an actuator with limits. The keywords edit one
    value each."""
    rake = hs.Joint("rake", (-0.8, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=rake_limits)
    fuselage = hs.Mount("fuselage", (0.0, 0.0, 0.6),
                        ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)))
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
                                                j_range=(0.2, 1.2)))
    parts = [foil, mast, elevator, pod, battery, prop]
    if radar:
        parts.append(hs.HeightRadar("radar", (0.5, 0.0, radar_z_m), on=fuselage))
    if one_flap_actuator:
        flaps = [hs.FirstOrder("flaps", [flap_port, flap_stbd], tau_s, limits=(-0.2, 0.2))]
    else:
        flaps = [hs.FirstOrder("flap_port", flap_port, tau_s),
                 hs.FirstOrder("flap_stbd", flap_stbd, tau_s)]
    actuators = [*flaps, hs.FirstOrder("rake", rake, tau_s), hs.FirstOrder("prop", prop, 0.1)]
    return hs.Craft("full", parts, body=BODY_PART, actuators=actuators)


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
    ("mass", {"battery_kg": 4.5}),              # a point mass
    ("propulsion", {"kt": (0.55, -0.3, 0.0, 0.0)}),  # an open-water curve
    ("sensors", {"radar_z_m": -0.35}),          # a radar
    ("actuation", {"tau_s": 0.06}),             # a time constant
])
def test_an_edit_of_one_layer_changes_its_id_and_the_whole_id_only(layer, edit):
    assert _changed(full().ids, full(**edit).ids) == {layer, "whole"}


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


@pytest.mark.parametrize("make", [
    hs.reference_boat,
    lambda: hs.Project.load(ROOT / "vessels" / "minipoc" / "project").craft,
    user_boat,
    full,
], ids=["reference_boat", "minipoc", "user_boat", "full"])
def test_each_field_of_a_craft_document_is_in_a_layer(make):
    # For each field of each record of the document (each part, flap, joint, mount, section,
    # airfoil, open-water record, body, actuator), a change of its value changes the id of one
    # layer or more. A field that comes later is walked too. Only the name of the craft and the
    # axes of the craft file are in the whole id alone (Task 8: the parts of a document are in
    # body axes, so one boat written in two axes has one id for each layer). A null value is not
    # changed (`full` gives each optional record a value).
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
        holder[key] = _other(value)
        after, changed_whole = layer_ids(doc)
        holder[key] = value
        moved = {name for name in LAYERS if after[name] != before[name]}
        assert changed_whole != whole, path
        if path == ("name",) or path[0] == "axes":
            assert not moved, "the craft name and the axes of the file are in the whole id only"
        else:
            assert moved, f"the field {'.'.join(map(str, path))} ({' > '.join(kinds)}) is in no layer"
        walked += 1
    assert layer_ids(doc) == (before, whole)  # each value is back
    assert walked > 20


# The shape id of one part: the key of an import report (Task 7 fix round 1, ruling U9).


@pytest.mark.parametrize("make", [
    hs.reference_boat,
    lambda: hs.Project.load(ROOT / "vessels" / "minipoc" / "project").craft,
    lambda: hs.Project.load(ROOT / "vessels" / "kitefoil" / "project").craft,
    full,
], ids=["reference_boat", "minipoc", "kitefoil", "full"])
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
