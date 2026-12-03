"""A shape source made for the tests of the holder (stage 3, Task 2): `MadeSource` holds the
sections of a typed part and gives their typed shape. So a part with this source must mesh and
solve as the typed part with the same sections, bit for bit. Its path and its hash are fake.

`source_craft()` is the reference boat with each lifting part made from a `MadeSource` of its
sections; the flaps, the joints and the actuators are the same objects.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Self

import hydrosandbox as hs
from hydrosandbox.axes import Axes, turn_of
from hydrosandbox.definition.axes import turn_vector
from hydrosandbox.definition.shape import Shape
from hydrosandbox.definition.source import ShapeSource
from hydrosandbox.definition.typed_shape import TypedShape
from hydrosandbox.project.document import from_document, to_document

FAKE_SHA = "0" * 64
TURNS: list[Axes] = []
"""The axes of each call of `MadeSource.turned`, in order."""


@dataclass(frozen=True)
class MadeSource(ShapeSource, kind="made_for_tests"):
    """The typed shape of `sections`, given as a source. The hinge of a flap with no hinge is
    `hinge`. `span_m` of a flap is read on the one element (the part name): metres from `eta` 0
    along the leading-edge line."""

    sections: tuple[hs.Section, ...]
    hinge: float = 0.75
    path: str = "made/wing.made"
    sha256: str = FAKE_SHA

    def values(self) -> Mapping[str, Any]:
        return {"sections": [to_document(section) for section in self.sections],
                "hinge": self.hinge}

    @classmethod
    def from_document(cls, path: str, sha256: str, values: Mapping[str, Any]) -> Self:
        sections = tuple(from_document(item) for item in values["sections"])
        return cls(sections, values["hinge"], path, sha256)

    def shape(self, owner: str, name: str, declared_at: str) -> Shape:
        return TypedShape(self.sections, owner, declared_at, name=name)

    def turned(self, axes: Axes) -> MadeSource:
        TURNS.append(axes)
        turn = turn_of(tuple(axes))
        sections = tuple(dataclasses.replace(section, le_m=turn_vector(turn, section.le_m))
                         for section in self.sections)
        return dataclasses.replace(self, sections=sections)

    def flap_hinge(self, shape: Shape, eta: tuple[float, float]) -> float:
        return self.hinge

    def flap_range(
        self, shape: Shape, span_m: tuple[tuple[str, tuple[float, float]], ...]
    ) -> tuple[float, float]:
        (_, (start_m, end_m)), = span_m
        return (start_m / shape.length_m, end_m / shape.length_m)


def made(part: hs.Foil | hs.Strut, **fields: Any) -> hs.Foil | hs.Strut:
    """`part` with a `MadeSource` of its sections in the place of its sections. `fields` go to
    the source."""
    source = MadeSource(part.sections, **fields)
    return dataclasses.replace(part, sections=(), source=source)


def source_craft(craft: hs.Craft | None = None) -> hs.Craft:
    """`craft` (the reference boat by default) with each lifting part made from a `MadeSource`;
    the parts that stand on a lifting part stand on its new part."""
    craft = hs.reference_boat() if craft is None else craft
    done: dict[str, Any] = {}
    parts = []
    for part in craft.parts:
        if isinstance(part, hs.Foil | hs.Strut):
            ends = None if part.ends_on is None else {
                end: done[other.name] for end, other in part.ends_on.items()}
            part = dataclasses.replace(made(part), ends_on=ends)
            done[part.name] = part
        parts.append(part)
    return hs.Craft(craft.name, parts, body=craft.body, axes=craft.axes,
                    actuators=craft.actuators)


def spanned_craft(*, sha256: str = FAKE_SHA) -> hs.Craft:
    """A craft with two source parts: a foil with a flap given by `span_m` and no hinge and a
    flap with a hinge and `eta`, and a strut that stands on the foil; one actuator for each
    flap."""
    af = hs.Airfoil.naca4("0012")
    wing = (hs.Section((0.0, -0.4, 0.5), 0.1, af), hs.Section((0.0, 0.4, 0.5), 0.1, af))
    mast = (hs.Section((0.0, 0.0, 0.0), 0.1, af), hs.Section((0.0, 0.0, 0.5), 0.1, af))
    spans = hs.Flap("flap_span", limits_rad=(-0.3, 0.3), span_m={"wing": (0.0, 0.2)})
    given = hs.Flap("flap_eta", 0.75, limits_rad=(-0.3, 0.3), eta=(0.5, 1.0))
    foil = hs.Foil("wing", source=MadeSource(wing, sha256=sha256), flaps=(spans, given))
    strut = hs.Strut("mast", source=MadeSource(mast, path="made/mast.made"),
                     ends_on={"last": foil})
    body = hs.Body(70.0, (0.0, 0.0, 0.3),
                   inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
    actuators = [hs.FirstOrder("flap_span", spans, 0.05), hs.FirstOrder("flap_eta", given, 0.05)]
    return hs.Craft("spanned", [foil, strut], body=body, actuators=actuators)
