# tests/definition/test_ends_on.py
"""`ends_on` of a foil and a strut (design 6.3, Task 6 of stage 2): the declaration, its checks,
its document; the elements and the breaks of a typed shape (design 6.4); ruling T15 (a typed
shape refuses two stations with one eta). The place rule is in `tests/mesh/test_junctions.py`."""

import pickle
from copy import deepcopy

import pytest
from helpers import BODY_PART

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition, InvalidGeometry, UnknownKeys
from hydrosandbox.project.document import from_document, identity, to_document

AF = hs.Airfoil.naca4("0012")


def foil(name="f", y=(-0.4, 0.0, 0.4)):
    return hs.Foil(name, sections=tuple(hs.Section((0.0, y_m, 0.45), 0.12, AF) for y_m in y))


def strut(name="s", ends_on=None):
    return hs.Strut(name, sections=(hs.Section((0.0, 0.0, 0.0), 0.12, AF),
                                    hs.Section((0.0, 0.0, 0.45), 0.12, AF)), ends_on=ends_on)


def test_ends_on_is_a_read_only_mapping_by_end_that_compares_hashes_and_pickles():
    base = foil()
    part = strut(ends_on={"last": base})
    assert part.ends_on is not None
    assert dict(part.ends_on) == {"last": base}
    assert part.ends_on["last"] is base and list(part.ends_on) == ["last"]
    assert part == strut(ends_on={"last": foil()})                 # by value
    assert part != strut() and part != strut(ends_on={"first": base})
    assert hash(part) == hash(strut(ends_on={"last": foil()}))
    for copy in (pickle.loads(pickle.dumps(part)), deepcopy(part)):
        assert copy == part and copy.ends_on is not None and copy.ends_on["last"] == base
    assert repr(part.ends_on) == "{'last': 'f'}"
    with pytest.raises(TypeError):
        part.ends_on["first"] = base                              # pyright: ignore[reportIndexIssue]
    both = strut(ends_on={"last": base, "first": foil("g")})
    assert list(both.ends_on or {}) == ["first", "last"]                # the order of END_NAMES
    assert strut(ends_on={}).ends_on is None and strut().ends_on is None
    assert foil().ends_on is None


@pytest.mark.parametrize(("ends_on", "text"), [
    ([("last", "f")], "ends_on is list, give a mapping from an end ('first' or 'last') to a Foil or a Strut, or None"),
    ({"foot": foil()}, ("ends_on has the end(s) 'foot'; an end is 'first' (eta 0, the first section) or "
                        "'last' (eta 1, the last section)")),
    ({"last": "f"}, "ends_on['last'] is str, give the Foil or the Strut that the end stands on"),
    ({"last": hs.Pod("pod", nose_m=(0.0, 0.0, 0.5), stations=((0.0, 0.0), (0.1, 0.02), (0.2, 0.0)))},
     "ends_on['last'] is Pod, give the Foil or the Strut that the end stands on"),
    ({"last": foil("s")}, "ends_on['last'] is a part with the name of this part; an end stands on another part"),
])
def test_a_wrong_ends_on_is_refused(ends_on, text):
    with pytest.raises(InvalidDefinition) as caught:
        strut(ends_on=ends_on)
    assert str(caught.value).startswith(f"strut 's': {text}, declared at ")
    assert caught.value.data["field"] == "ends_on"


def test_the_craft_refuses_an_end_on_a_part_that_is_not_one_of_its_parts():
    base = foil()
    with pytest.raises(InvalidDefinition, match=r"strut 's': ends_on\['last'\] is the part 'f', which is "
                                                r"not a part of the craft"):
        hs.Craft("c", [strut(ends_on={"last": base})], body=BODY_PART)
    other = foil(y=(-0.3, 0.0, 0.3))                               # same name, other definition
    with pytest.raises(InvalidDefinition, match="has the name of a part of the craft and another definition"):
        hs.Craft("c", [base, strut(ends_on={"last": other})], body=BODY_PART)
    craft = hs.Craft("c", [strut(ends_on={"last": base}), base], body=BODY_PART)   # any order
    assert craft.part("s", hs.Strut).ends_on == {"last": base}


def test_the_document_gives_the_name_of_each_other_part_and_reads_it_back():
    plates = [hs.Strut(name, sections=tuple(hs.Section((0.0, y_m, z_m), 0.1, AF) for z_m in (0.35, 0.55)))
              for name, y_m in (("plate_port", -0.3), ("plate_stbd", 0.3))]
    wing = hs.Foil("wing", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.1, AF) for y_m in (-0.3, 0.3)),
                   ends_on={"first": plates[0], "last": plates[1]})
    craft = hs.Craft("plates", [wing, *plates], body=BODY_PART)    # the wing before its plates
    doc = to_document(craft)
    assert doc["parts"][0]["ends_on"] == {"first": "plate_port", "last": "plate_stbd"}
    assert doc["parts"][1]["ends_on"] is None
    back = from_document(doc)
    assert back.parts == craft.parts and back.id == craft.id
    assert back.part("wing", hs.Foil).ends_on["first"] is back.part("plate_port")


def test_a_part_with_no_ends_on_keeps_its_identity():
    # `ends_on` None is the default: it is not in the identity, so a part with no junction has
    # the id of before Task 6.
    doc = to_document(foil())
    assert doc["ends_on"] is None
    assert identity(doc) == identity({key: value for key, value in doc.items() if key != "ends_on"})
    assert identity(to_document(strut(ends_on={"last": foil()}))) != identity(to_document(strut()))


def test_the_document_refuses_a_lone_part_with_ends_on_an_unknown_name_and_a_loop():
    with pytest.raises(InvalidDefinition, match="read only in the parts of a Craft"):
        from_document(to_document(strut(ends_on={"last": foil()})))
    craft = hs.Craft("c", [foil(), strut(ends_on={"last": foil()})], body=BODY_PART)
    doc = to_document(craft)
    doc["parts"][1]["ends_on"] = {"last": "g"}
    with pytest.raises(UnknownKeys, match=r"^parts\[s\]\.ends_on\.last: unknown part g$"):
        from_document(doc)
    doc["parts"][0]["ends_on"] = {"first": "s"}                    # f on s and s on f
    doc["parts"][1]["ends_on"] = {"last": "f"}
    with pytest.raises(InvalidDefinition, match="stand on each other in a loop"):
        from_document(doc)


def test_a_typed_shape_has_one_element_with_the_name_of_its_part_and_no_break():
    assert foil("wing").shape.elements == (hs.Element("wing", 0.0, 1.0),)
    assert foil("wing").shape.breaks == ()
    assert strut("mast").shape.elements == (hs.Element("mast", 0.0, 1.0),)


def test_two_sections_with_one_eta_are_refused_where_the_stations_are_asked():
    # Ruling T15: the segment from section 1 to section 2 is 1e-17 m long, the span 1 m: the eta
    # of section 2 rounds to the eta of section 1 (0.5).
    part = hs.Foil("f", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.12, AF)
                                       for y_m in (-0.5, 0.0, 1e-17, 0.5)))
    with pytest.raises(InvalidGeometry) as caught:
        part.shape.stations                                       # noqa: B018
    assert str(caught.value) == (
        "foil 'f': sections 1 and 2 have one eta (0.5): the segment between them (1e-17 m) is "
        f"too short for the span (1 m); merge the two sections, declared at {part.declared_at}")
    assert caught.value.data["sections"] == [1, 2]
