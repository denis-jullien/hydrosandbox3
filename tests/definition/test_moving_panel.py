"""`hs.MovingPanel` in the definition (SiFly design 8.1, 8.2, T-9): a span range of a typed foil
that turns as one piece about a pivot line. Only the definition surface: the thing, its
refusals, the document, the reflection and the description. The lattice of a panel is tested in
`tests/mesh/test_panel_lattice.py`."""

from __future__ import annotations

import dataclasses
import json
import math
from collections.abc import Callable
from pathlib import Path

import pytest
from built_crafts import typed_minipoc
from made_source import MadeSource
from panel_wing import AF, BODY, CHORD_M, LIMITS_DEG, panel_craft, panel_solve

import hydrosandbox as hs
from hydrosandbox.definition.parts import travel_of, unit_of
from hydrosandbox.solver.layout import layout

ROOT = Path(__file__).parents[2]


def _sections(count: int = 4) -> tuple[hs.Section, ...]:
    return tuple(hs.Section((0.05, -1.0 + 2.0 * k / (count - 1), 0.0), CHORD_M, AF)
                 for k in range(count))


def _panel(name: str = "wing_p", sections: tuple[int, int] = (0, 1), **given: object
           ) -> hs.MovingPanel:
    values: dict[str, object] = {"limits_deg": LIMITS_DEG, **given}
    return hs.MovingPanel(name, sections=sections, **values)  # pyright: ignore[reportArgumentType]


def test_a_panel_owns_angle_rate_and_command():
    craft = panel_craft()
    panel = craft.part("wing", hs.Foil).panels[0]
    assert panel.name == "panel_p" and panel.pivot_x_over_c == 0.25
    assert panel.sections == (0, 1)
    assert panel.angle == hs.Signal("panel_p", "angle", "rad")
    assert panel.rate == hs.Signal("panel_p", "rate", "rad/s")
    assert panel.command.name == "panel_p_cmd" and panel.command.unit == "rad"
    assert craft.thing("panel_p", hs.MovingPanel) is panel
    assert craft.own(panel) is panel
    controls = [c.name for c in craft.controls()]
    assert "panel_p_cmd" in controls and "panel_s_cmd" in controls
    assert panel.angle in craft.signals() and panel.rate in craft.signals()
    assert unit_of(panel) == "rad"
    assert travel_of(panel) == (-math.radians(20), math.radians(20))
    assert hs.MovingPanel("x", sections=(0, 1), limits_rad=(-0.1, 0.2)).limits_rad == (-0.1, 0.2)


def test_a_first_order_drives_a_panel():
    craft = panel_craft()
    servo = next(act for act in craft.actuators if act.name == "servo_p")
    panel = craft.thing("panel_p", hs.MovingPanel)
    assert servo.drives == (panel,) and servo.unit == "rad"
    assert servo.command == panel.command
    # One actuator for both panels gives one command for the two.
    both = hs.FirstOrder("servos", [_panel("a"), _panel("b", (2, 3))], 0.02)
    assert both.command.name == "servos_cmd"


def _foil(panels: object = (), **given: object) -> hs.Foil:
    values: dict[str, object] = {"sections": _sections(), "panels": panels, **given}
    return hs.Foil("wing", **values)  # pyright: ignore[reportArgumentType]


def _craft_with(panel_name: str) -> hs.Craft:
    tilt = hs.Joint("tilt", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.3, 0.3))
    flap = hs.Flap("tail_flap", 0.7, limits_rad=(-0.3, 0.3))
    tail = hs.Foil("tail", sections=(hs.Section((-1.0, -0.5, 0.0), CHORD_M, AF),
                                     hs.Section((-1.0, 0.5, 0.0), CHORD_M, AF)), flaps=(flap,))
    return hs.Craft("c", [_foil((_panel(panel_name),), on=tilt), tail], body=BODY)


REFUSALS: dict[str, tuple[Callable[[], object], str]] = {
    "sections (1, 1)": (lambda: _panel(sections=(1, 1)), r"give 0 <= i < j"),
    "sections (2, 1)": (lambda: _panel(sections=(2, 1)), r"give 0 <= i < j"),
    "sections (-1, 1)": (lambda: _panel(sections=(-1, 1)), r"give 0 <= i < j"),
    "sections of floats": (lambda: _panel(sections=(0.0, 1.0)),  # pyright: ignore[reportArgumentType]
                           r"a float; give two section indices"),
    "sections of three": (lambda: _panel(sections=(0, 1, 2)),  # pyright: ignore[reportArgumentType]
                          r"has 3 items, give 2"),
    "sections (0, 4) on 4 sections": (lambda: _foil((_panel(sections=(0, 4)),)),
                                      r"the foil has 4 sections, give j <= 3"),
    "overlap (0, 2) and (1, 3)": (lambda: _foil((_panel("a", (0, 2)), _panel("b", (1, 3)))),
                                  r"overlap"),
    "flaps and panels": (lambda: _foil(
        (_panel(),), flaps=(hs.Flap("wing_f", 0.7, limits_rad=(-0.3, 0.3)),)),
        r"has flaps and moving panels"),
    "a source and a panel": (lambda: hs.Foil(
        "wing", source=MadeSource(_sections()), panels=(_panel(),)),
        r"a shape source takes no moving panel"),
    "a panel that is not a MovingPanel": (lambda: _foil(
        (hs.Flap("wing_f", 0.7, limits_rad=(-0.3, 0.3)),)), r"a panel is Flap, give MovingPanel"),
    "pivot -0.01": (lambda: _panel(pivot_x_over_c=-0.01), r"must be in \[0, 1\]"),
    "pivot 1.01": (lambda: _panel(pivot_x_over_c=1.01), r"must be in \[0, 1\]"),
    "both limits": (lambda: _panel(limits_rad=(-0.3, 0.3)), r"\(both given\)"),
    "no limits": (lambda: hs.MovingPanel("wing_p", sections=(0, 1)), r"\(none given\)"),
    "a name with a dot": (lambda: _panel("wing.p"), r"must not contain '\.'"),
}
"""Each refused panel or foil and a short part of the text of its refusal (a regular
expression)."""


@pytest.mark.parametrize("case", list(REFUSALS))
def test_refusals(case):
    call, text = REFUSALS[case]
    with pytest.raises(hs.InvalidDefinition, match=text):
        call()


@pytest.mark.parametrize("name", ["tilt", "tail_flap"])
def test_a_panel_name_equal_to_a_frame_or_a_thing_is_refused(name):
    # One name space for the frames and the things: the walk of the craft refuses the name as it
    # refuses a flap with the name of a joint (`DuplicateName`, not `InvalidDefinition`).
    with pytest.raises(hs.DuplicateName, match=repr(name)):
        _craft_with(name)


def test_one_panel_on_two_foils_is_refused():
    panel = _panel("p")
    other = hs.Foil("other", sections=tuple(dataclasses.replace(s, le_m=(-1.0, *s.le_m[1:]))
                                            for s in _sections()), panels=(panel,))
    with pytest.raises(hs.DuplicateName, match="belongs to one foil"):
        hs.Craft("c", [_foil((panel,)), other], body=BODY)


def test_two_panels_may_share_a_section():
    foil = _foil((_panel("a", (0, 1)), _panel("b", (1, 3))))
    assert [p.sections for p in foil.panels] == [(0, 1), (1, 3)]
    assert _foil((_panel("a", (2, 3)), _panel("b", (0, 2)))).panels[0].name == "a"


def test_pivot_at_the_ends_is_accepted():
    assert _panel(pivot_x_over_c=0.0).pivot_x_over_c == 0.0
    assert _panel(pivot_x_over_c=1).pivot_x_over_c == 1.0


def _foil_documents(craft: hs.Craft) -> list[dict[str, object]]:
    return [hs.to_document(part) for part in craft.parts if isinstance(part, hs.Foil)]


def test_document_round_trip():
    craft = panel_craft(flapped_tail=True, on_joint=True)
    doc = hs.to_document(craft)
    assert json.loads(json.dumps(doc)) == doc
    back = hs.from_document(doc)  # a craft has no `==`: its parts, its actuators and its id
    assert back.parts == craft.parts and back.actuators == craft.actuators
    assert back.id == craft.id and hs.to_document(back) == doc
    assert back.thing("panel_s", hs.MovingPanel) == craft.thing("panel_s", hs.MovingPanel)
    wing = next(part for part in doc["parts"] if part["name"] == "wing")
    assert wing["panels"][0] == {
        "type": "MovingPanel", "name": "panel_p", "pivot_x_over_c": 0.25, "sections": [0, 1],
        "limits_rad": [-math.radians(20), math.radians(20)],
        "declared_at": craft.thing("panel_p").declared_at}
    tail = next(part for part in doc["parts"] if part["name"] == "tail")
    assert "panels" not in tail  # PR2: written only when the foil has a panel
    # No foil of the crafts of before holds the key (ruling L1: their saved files and their
    # digests do not move; tests/vessels/test_projects.py checks the bytes).
    for before in (hs.load(ROOT / "vessels/minipoc/minipoc.py").craft, typed_minipoc()[0]):
        for foil in _foil_documents(before):
            assert "panels" not in foil, foil["name"]


def test_the_panels_are_in_the_shape_and_the_mechanism_layers():
    craft = panel_craft()
    bare = hs.Craft("panel_wing", [hs.Foil("wing", sections=craft.part("wing", hs.Foil).sections)],
                    body=BODY, axes=hs.Axes.BODY)
    assert craft.ids.shape != bare.ids.shape
    assert craft.ids.mechanism != bare.ids.mechanism
    # The travel is in the mechanism only; the pivot and the sections are in the shape.
    wider = dataclasses.replace(craft.part("wing", hs.Foil), panels=tuple(
        dataclasses.replace(p, limits_rad=(-0.5, 0.5)) for p in craft.part("wing", hs.Foil).panels))
    turned = hs.Craft("panel_wing", [wider], body=BODY, axes=hs.Axes.BODY)
    assert turned.ids.shape == craft.ids.shape and turned.ids.mechanism != craft.ids.mechanism


def test_a_mirrored_foil_mirrors_its_panels():
    panel = _panel("wing_p", (0, 1), pivot_x_over_c=0.3)
    foil = _foil((panel,))
    image = hs.reflected(foil, name="mirror")
    assert len(image.panels) == 1
    mirrored = image.panels[0]
    assert mirrored.name == "mirror_p" and mirrored.sections == (2, 3)
    assert mirrored.pivot_x_over_c == 0.3 and mirrored.limits_rad == panel.limits_rad
    wide = hs.reflected(_foil((_panel("wing_a", (0, 2)), _panel("wing_b", (2, 3)))), name="m")
    assert [(p.name, p.sections) for p in wide.panels] == [("m_a", (1, 3)), ("m_b", (0, 1))]
    with pytest.raises(hs.InvalidDefinition, match="panel"):
        hs.reflected(_foil((_panel("other", (0, 1)),)), name="mirror")


def test_a_craft_in_other_axes_owns_its_panel():
    panel = _panel("wing_p")
    foil = hs.Foil("wing", sections=_sections(), panels=(panel,))
    craft = hs.Craft("c", [foil], body=BODY, axes=hs.Axes("+x", "-y", "-z"))
    assert craft.own(panel) is craft.thing("wing_p", hs.MovingPanel)


def test_describe_lists_the_panels():
    craft = panel_craft()
    text = hs.describe(craft).text()
    lines = [line for line in text.splitlines() if "panel_p" in line and "wing" in line]
    assert len(lines) == 1, text
    assert "0.25" in lines[0] and "0 to 1" in lines[0] and "-20 to 20" in lines[0]
    doc = hs.describe(craft).document()
    wing = next(part for part in doc["parts"] if part["name"] == "wing")
    assert wing["panels"] == [
        {"name": "panel_p", "pivot_x_over_c": 0.25, "sections": [0, 1],
         "limits_rad": [-math.radians(20), math.radians(20)]},
        {"name": "panel_s", "pivot_x_over_c": 0.25, "sections": [2, 3],
         "limits_rad": [-math.radians(20), math.radians(20)]}]
    # A craft with no panel has no panel key and no panel lines (its document of before).
    plain = hs.describe(hs.reference_boat())
    assert all("panels" not in part for part in plain.document()["parts"])
    assert "panels" not in plain.text()


@pytest.mark.parametrize("given", [{}, {"flapped_tail": True}, {"on_joint": True}])
def test_the_mesh_and_the_layout_of_a_panel_wing_run(given):
    # The lattice marks the panel rings (SiFly plan, Task 2); the layout gives each panel a row
    # of the flap arrays after the flaps of its part, in part order (Task 3). The later tasks
    # call both on each form of the panel wing.
    craft = panel_craft(**given)
    mesh = hs.mesh_unchecked(craft, panel_solve())
    assert mesh.of(craft.part("wing", hs.Foil)).flap.shape[1] == 4
    lay = layout(craft, mesh)
    panels = [craft.thing(name, hs.MovingPanel).angle for name in ("panel_p", "panel_s")]
    tail = [craft.thing("tail_flap", hs.Flap).angle] if given.get("flapped_tail") else []
    assert list(lay.flap_signals) == panels + tail
    wing = lay.part_names.index("wing")
    assert set(lay.ring_flap[lay.ring_part == wing].tolist()) == {-1, 0, 1}
