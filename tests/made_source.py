"""A shape source made for the tests of the holder (stage 3, Task 2): `MadeSource` holds the
sections of a typed part and gives their typed shape. So a part with this source must mesh and
solve as the typed part with the same sections, bit for bit. Its path and its hash are fake.

`source_craft()` is the reference boat with each lifting part made from a `MadeSource` of its
sections; the flaps, the joints and the actuators are the same objects.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, NoReturn, Self

import numpy as np
from numpy.typing import ArrayLike, NDArray

import hydrosandbox as hs
from hydrosandbox._site import caller_site
from hydrosandbox.axes import Axes, turn_of
from hydrosandbox.definition.axes import turn_vector
from hydrosandbox.definition.shape import (
    AirfoilRun,
    Break,
    Corner,
    Element,
    Sampling,
    Shape,
    Station,
)
from hydrosandbox.definition.source import ShapeSource
from hydrosandbox.definition.typed_shape import TypedShape
from hydrosandbox.project.document import from_document, to_document

FAKE_SHA = "0" * 64
TURNS: list[Axes] = []
"""The axes of each call of `MadeSource.to_body_axes`, in order."""


@dataclass(frozen=True)
class MadeSource(ShapeSource, kind="made_for_tests"):
    """The typed shape of `sections`, given as a source. The hinge of a flap with no hinge is
    `hinge`. `span_m` of a flap is read on the one element (the part name): metres from `eta` 0
    along the leading-edge line."""

    sections: tuple[hs.Section, ...]
    hinge: float = 0.75
    path: str = "made/wing.made"
    sha256: str = FAKE_SHA
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False,
                             kw_only=True)

    def values(self) -> Mapping[str, Any]:
        return {"sections": [to_document(section) for section in self.sections],
                "hinge": self.hinge}

    @classmethod
    def from_document(cls, path: str, sha256: str, values: Mapping[str, Any]) -> Self:
        sections = tuple(from_document(item) for item in values["sections"])
        return cls(sections, values["hinge"], path, sha256)

    def shape(self, owner: str, name: str, declared_at: str) -> Shape:
        return TypedShape(self.sections, owner, declared_at, name=name)

    def to_body_axes(self, axes: Axes) -> MadeSource:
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


SAMPLED: list[tuple[str, Sampling]] = []
"""The owner and the sampling of each call of `ExactOnly.sampled`, in order."""


class ExactOnly(Shape):
    """An exact shape that a reader must not read (ruling W13): each geometry call raises
    `AssertionError`. `sampled` gives the typed shape of the sections and records the call in
    `SAMPLED`. So a mesh of a part with this shape is the mesh of the typed part only when each
    reader reads the shape that the mesh keeps (`Mesh.shape_of`)."""

    def __init__(self, sections: tuple[hs.Section, ...], owner: str, declared_at: str,
                 name: str) -> None:
        super().__init__(owner, declared_at)
        self._sections = sections
        self._name = name

    def sampled(self, sampling: Sampling, *, store: object | None = None) -> Shape:
        SAMPLED.append((self.owner, sampling))
        return TypedShape(self._sections, self.owner, self.declared_at, name=self._name)

    def _read(self, what: str) -> NoReturn:
        raise AssertionError(f"{self.owner}: the exact shape was read ({what})")

    @property
    def length_m(self) -> float:
        self._read("length_m")

    @property
    def mean_chord_m(self) -> float:
        self._read("mean_chord_m")

    @property
    def stations(self) -> NDArray[np.float64]:
        self._read("stations")

    @property
    def corners(self) -> tuple[Corner, ...]:
        self._read("corners")

    @property
    def airfoils(self) -> tuple[AirfoilRun, ...]:
        self._read("airfoils")

    @property
    def elements(self) -> tuple[Element, ...]:
        self._read("elements")

    @property
    def breaks(self) -> tuple[Break, ...]:
        self._read("breaks")

    def mean_surface(self, eta: ArrayLike, x_over_c: ArrayLike
                     ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        self._read("mean_surface")

    def surface(self, eta: ArrayLike, s: ArrayLike
                ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        self._read("surface")

    def chord_line(self, eta: ArrayLike, fraction: float) -> NDArray[np.float64]:
        self._read("chord_line")

    def station(self, eta: float) -> Station:
        self._read("station")

    def airfoil(self, eta: float) -> hs.Airfoil:
        self._read("airfoil")


@dataclass(frozen=True)
class SampledSource(MadeSource, kind="made_sampled_for_tests"):
    """A `MadeSource` whose shape is `ExactOnly`: the mesh must read the sampled shape."""

    def shape(self, owner: str, name: str, declared_at: str) -> Shape:
        return ExactOnly(self.sections, owner, declared_at, name)


RUN_EDITS: dict[str, Callable[[tuple[AirfoilRun, ...]], tuple[AirfoilRun, ...]]] = {
    "step": lambda runs: tuple(dataclasses.replace(run, step=True) for run in runs),
    "gap": lambda runs: (dataclasses.replace(runs[0], eta_to=runs[0].eta_to / 2), *runs[1:]),
    "late": lambda runs: (dataclasses.replace(runs[0], eta_from=1e-9), *runs[1:]),
    "short": lambda runs: (*runs[:-1], dataclasses.replace(runs[-1], eta_to=0.999)),
    "none": lambda runs: (),
}
"""The edits of `RunsSource`: each run a step (ruling W14), or a fault of the runs (a gap after
the first run, a first run that starts after 0, a last run that ends before 1, no run)."""


class RunsShape(TypedShape):
    """The typed shape of the sections with its airfoil runs changed by an edit of
    `RUN_EDITS`."""

    def __init__(self, sections: tuple[hs.Section, ...], owner: str, declared_at: str, *,
                 name: str, edit: str) -> None:
        super().__init__(sections, owner, declared_at, name=name)
        self._edit = edit

    @property
    def airfoils(self) -> tuple[AirfoilRun, ...]:
        return RUN_EDITS[self._edit](super().airfoils)


@dataclass(frozen=True)
class RunsSource(MadeSource, kind="made_runs_for_tests"):
    """A `MadeSource` whose shape gives the airfoil runs changed by the edit `edit` (`RUN_EDITS`)."""

    edit: str = "step"

    def shape(self, owner: str, name: str, declared_at: str) -> Shape:
        return RunsShape(self.sections, owner, declared_at, name=name, edit=self.edit)


def made(part: hs.Foil | hs.Strut, source_class: type[MadeSource] = MadeSource,
         **fields: Any) -> hs.Foil | hs.Strut:
    """`part` with a `source_class` source of its sections in the place of its sections.
    `fields` go to the source."""
    source = source_class(part.sections, **fields)
    return dataclasses.replace(part, sections=(), source=source)


def source_craft(craft: hs.Craft | None = None, *,
                 source_class: type[MadeSource] = MadeSource, **fields: Any) -> hs.Craft:
    """`craft` (the reference boat by default) with each lifting part made from a
    `source_class` source (`fields` go to each source); the parts that stand on a lifting part
    stand on its new part."""
    craft = hs.reference_boat() if craft is None else craft
    done: dict[str, Any] = {}
    parts = []
    for part in craft.parts:
        if isinstance(part, hs.Foil | hs.Strut):
            ends = None if part.ends_on is None else {
                end: done[other.name] for end, other in part.ends_on.items()}
            part = dataclasses.replace(made(part, source_class, **fields), ends_on=ends)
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
