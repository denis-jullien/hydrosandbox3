"""The turn of a craft definition from the axes of its file to body axes (design 7.1).

`hs.Craft(name, parts, body=..., axes=hs.Axes(forward, starboard, down))` says in which axes the
numbers of the craft are written (`hydrosandbox.axes`). The craft turns each place, direction,
axis and inertia of its parts, its body, its joints and its mounts to body axes with `turned`.
The origin does not move: the body origin is the origin of the file. The package reads the
turned objects only.

The turn is by index and sign (`hydrosandbox.axes.turn_of`): the body component `i` of a vector
is its component `j` in the file, the axis that `axes` names for body axis `i`, with the sign of
that word. A matrix gets the same turn on its rows and on its columns: `R M R^T`, the term
`(i, k)` is the file term `(j_i, j_k)`, with a minus sign when the two signs are different. No
matrix product is done: a product adds zeros. A sign change is `0.0 - v`: the same bits as `-v`
for each value that is not zero (and for an infinity), and +0.0 for +0.0 and for -0.0. So a zero
of the file is +0.0 in body axes, as a zero that a person writes in body axes.
`hs.Wrench.in_axes` (`hydrosandbox.wrench`) is another turn: it keeps `-v`, and a zero can come
out as -0.0 there.

What is turned:

- a place: `Section.le_m`, `Pod.nose_m`, `Propeller.position_m`, `PointMass.position_m`,
  `HeightRadar.position_m`, `Vn300.position_m`, `Joint.at_m`, `Mount.at_m`, `Body.cg_m`;
- the shape source of a part that is not typed: the source turns itself
  (`ShapeSource.turned(axes)`, for example the place `at_m` of a `.foil` file). The turned
  source has `TURNED_MARK` after its declaration site (`hydrosandbox.definition.source.is_turned`),
  as a part; `turned` and `marked_objects` read it;
- a direction: `Joint.axis`, a given `Propeller.axis`, a given `HeightRadar.boresight`, a given
  `Vn300.x_axis` and `Vn300.z_axis`;
- a rotation: `Mount.rotation` (`R Q R^T`);
- an inertia: `Body.inertia_cg_kgm2` (`R I R^T`). The inertia of a body made from radii of
  gyration is diagonal: its turn is the inertia of the body made from the radii in the order of
  the body axes, bit for bit (a term of the diagonal keeps its sign, and a zero stays +0.0).

What is not turned: a chord, a twist, a flap (its hinge, its `eta`, its travel), the travel of a
joint, the limits of a propeller speed, the stations of a pod (a distance from the nose and a
radius), an airfoil, an open-water record, a mass, an actuator law. The axis of a pod is -x of
the body (aft) in each file. A default direction (a propeller with no `axis`, a radar with no
`boresight`) is a body direction (`hydrosandbox.definition.parts.BodyDirection`): it is not
turned.

The joints and the mounts on the chain of `on` and `parent`, the parts in `ends_on` and the
things of each actuator are turned too: the turned parts stand on turned parts, and each
actuator drives the turned things. An object is turned one time (by its identity), so two parts
on one joint stay on one joint.

A second turn. The turn writes a fixed mark, `TURNED_MARK` (`hydrosandbox.axes`), after the
declaration site of each object that it makes: a part, a section, a joint, a mount and the body
(`"file.py:12, turned to body axes"`). The reader of a craft document in other axes writes the
same mark (`hydrosandbox.project.document`). `declared_at` is in no identity and in no equality, and
`dataclasses.replace`, the reflection, `pickle` and `copy` keep it. So an object of
`craft.part`, `craft.parts`, `craft.thing`, `craft.body` or of a loaded project carries the
mark, and `hs.Craft` with axes other than the body axes refuses it (`marked_objects`): a second
turn would put the numbers of the file in the place of body numbers. The package keeps no
record of the turned objects. A route stays open: an object that a person makes again field by
field (a new `hs.Joint(...)` from the fields of a turned joint) has a new site and no mark.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from typing import Final, cast

from hydrosandbox.axes import TURNED_MARK, Axes, marked, turn_of
from hydrosandbox.definition.parts import (
    Body,
    BodyDirection,
    FirstOrder,
    Flap,
    Foil,
    HeightRadar,
    Joint,
    Mat3,
    Mount,
    MovingPanel,
    Part,
    Pod,
    PointMass,
    Propeller,
    Section,
    Strut,
    Thing,
    Vec3,
    Vn300,
)

type Turn = tuple[tuple[int, bool], ...]

TURNED_TYPES: Final = frozenset(
    {"Foil", "Strut", "Pod", "Propeller", "PointMass", "HeightRadar", "Vn300", "Section", "Joint",
     "Mount", "Body", "Reference", "Hull", "Placement"}
)
"""The record types that the turn makes again, so that their site carries `TURNED_MARK`. A flap,
a moving panel, an airfoil, an open-water record and an actuator are not turned. The craft turns
a reference and its placement itself (`hs.Reference.turned`, `hs.Placement.turned`),
and a hull the same way; the reader of a craft document in other axes marks them. A reference
and a source of a STEP solid (`hydrosandbox.cad.solid_file.SolidSource`) hold a
placement in a craft document: the source holds it as values, and its placement has the site, and
so the mark, of the source."""


def marked_objects(
    parts: Sequence[object], body: object, actuators: object, *, mark: str = TURNED_MARK
) -> list[str]:
    """A text for each given object whose site carries the text `mark`: `TURNED_MARK` (an object
    in body axes already; the default) or `REFLECTED_MARK` (an object that `hs.reflected` made).
    The objects: the parts, their sections, the joints and the mounts of their `on` chains, the
    parts of their `ends_on`, the body and the things of the actuators. A section, and a shape
    source with the mark (`hydrosandbox.definition.source.is_turned` for the turn), is named
    only when its part has no mark. Each object one time, in the order of the parts."""
    found: list[str] = []
    seen: set[int] = set()

    def has_mark(site: object) -> bool:
        return isinstance(site, str) and mark in site

    def frame(item: object) -> None:
        if not isinstance(item, Joint | Mount) or id(item) in seen:
            return
        seen.add(id(item))
        frame(item.parent)
        if has_mark(item.declared_at):
            kind = "joint" if isinstance(item, Joint) else "mount"
            found.append(f"the {kind} {item.name!r} (declared at {item.declared_at})")

    def part(item: object) -> None:
        if not isinstance(item, Foil | Strut | Pod | Propeller | PointMass | HeightRadar | Vn300):
            return
        if id(item) in seen:
            return
        seen.add(id(item))
        frame(item.on)
        if isinstance(item, Foil | Strut) and item.ends_on is not None:
            for other in item.ends_on.values():
                part(other)
        kind = type(item).__name__.lower()
        if has_mark(item.declared_at):
            found.append(f"the {kind} {item.name!r} (declared at {item.declared_at})")
        elif isinstance(item, Foil | Strut) and item.source is not None:
            if has_mark(getattr(item.source, "declared_at", None)):
                found.append(
                    f"the shape source {item.source.kind!r} ({item.source.path}) of the {kind} "
                    f"{item.name!r} (declared at {item.declared_at})"
                )
        elif isinstance(item, Foil | Strut):
            for index, section in enumerate(item.sections):
                if has_mark(section.declared_at):
                    found.append(
                        f"section {index} of the {kind} {item.name!r} (declared at "
                        f"{section.declared_at})"
                    )

    for item in parts:
        part(item)
    if isinstance(body, Body) and has_mark(body.declared_at):
        found.append(f"the body (declared at {body.declared_at})")
    if isinstance(actuators, list | tuple):
        for actuator in cast(Sequence[object], actuators):
            if isinstance(actuator, FirstOrder):
                for thing in actuator.drives:
                    frame(thing)
                    part(thing)
    return found


def turned(
    axes: Axes, parts: tuple[Part, ...], body: Body, actuators: object
) -> tuple[tuple[Part, ...], Body, object]:
    """The parts, the body and the actuators of a craft file in the axes `axes`, turned to body
    axes (module docstring). The axes are a rotation (the caller checks them) and not the body
    axes. `actuators` is the value that the craft got: a list or a tuple gives a tuple with each
    `hs.FirstOrder` made again on the turned things; another value comes back as it is (the craft
    refuses it)."""
    turn = _Turn(axes)
    items = tuple(turn.part(part) for part in parts)
    acts: object = actuators
    if isinstance(actuators, list | tuple):
        acts = tuple(turn.actuator(item) for item in cast(Sequence[object], actuators))
    return items, turn.body(body), acts


def turned_item[K: Part | Thing](axes: Axes, item: K) -> K:
    """`item` (a part or a thing) written in the axes `axes`, turned to body axes as the craft
    turns it (inside the package: `Craft.own`). A flap and a moving panel have no place: they
    come back as they are."""
    if isinstance(item, Flap | MovingPanel):
        return item
    turn = _Turn(axes)
    if isinstance(item, Joint):
        return cast(K, turn.frame(item))
    return cast(K, turn.part(cast(Part, item)))


def turn_vector(turn: Turn, vector: Vec3) -> Vec3:
    """`vector` in the file axes of `turn`, in body axes: body component `i` is the file
    component `j` of body axis `i`, with its sign (`0.0 - v`: a zero is +0.0)."""
    (j0, n0), (j1, n1), (j2, n2) = turn
    return (
        0.0 - vector[j0] if n0 else vector[j0],
        0.0 - vector[j1] if n1 else vector[j1],
        0.0 - vector[j2] if n2 else vector[j2],
    )


def turn_matrix(turn: Turn, matrix: Mat3) -> Mat3:
    """`R M R^T` of the matrix `matrix` (by rows) in the file axes of `turn`: the term `(i, k)`
    is the file term `(j_i, j_k)`, with a minus sign (`0.0 - v`) when the signs of `i` and `k`
    differ. A term of the diagonal keeps its sign."""

    def row(i: int) -> Vec3:
        j, negative = turn[i]
        source = matrix[j]
        (k0, n0), (k1, n1), (k2, n2) = turn
        return (
            0.0 - source[k0] if negative != n0 else source[k0],
            0.0 - source[k1] if negative != n1 else source[k1],
            0.0 - source[k2] if negative != n2 else source[k2],
        )

    return (row(0), row(1), row(2))


class _Turn:
    """The turn of the objects of one craft, each object one time (by its identity)."""

    def __init__(self, axes: Axes) -> None:
        self._axes = axes
        self._turn: Turn = turn_of(tuple(axes))
        self._done: dict[int, object] = {}

    def _vector(self, vector: Vec3) -> Vec3:
        return turn_vector(self._turn, vector)

    def _direction(self, vector: Vec3) -> Vec3:
        """A given direction is turned; a default direction (`BodyDirection`) is a body
        direction and stays."""
        return vector if isinstance(vector, BodyDirection) else self._vector(vector)

    def frame(self, item: Joint | Mount | None) -> Joint | Mount | None:
        """The turned joint or mount, with its turned parent; None stays None."""
        if item is None:
            return None
        done = self._done.get(id(item))
        if done is not None:
            return cast(Joint | Mount, done)
        parent = self.frame(item.parent)
        made: Joint | Mount
        site = marked(item.declared_at)
        if isinstance(item, Joint):
            made = dataclasses.replace(
                item, at_m=self._vector(item.at_m), axis=self._vector(item.axis), parent=parent,
                declared_at=site,
            )
        else:
            rotation = None if item.rotation is None else turn_matrix(self._turn, item.rotation)
            made = dataclasses.replace(
                item, at_m=self._vector(item.at_m), rotation=rotation, parent=parent,
                declared_at=site,
            )
        self._done[id(item)] = made
        return made

    def _section(self, section: Section) -> Section:
        return dataclasses.replace(
            section, le_m=self._vector(section.le_m), declared_at=marked(section.declared_at)
        )

    def part(self, part: Part) -> Part:
        """The turned part: its places and its directions, its `on` chain and the parts of its
        `ends_on` (each made before the part that stands on it). A kind of part that the turn
        does not know is refused (`TypeError`)."""
        done = self._done.get(id(part))
        if done is not None:
            return cast(Part, done)
        on = self.frame(part.on)
        site = marked(part.declared_at)
        made: Part
        if isinstance(part, Foil | Strut):
            ends = None
            if part.ends_on is not None:
                ends = {end: cast(Foil | Strut, self.part(other))
                        for end, other in part.ends_on.items()}
            if part.source is not None:
                made = dataclasses.replace(
                    part, source=part.source.turned(self._axes), on=on, ends_on=ends,
                    declared_at=site,
                )
            else:
                sections = tuple(self._section(section) for section in part.sections)
                made = dataclasses.replace(
                    part, sections=sections, on=on, ends_on=ends, declared_at=site
                )
        elif isinstance(part, Pod):
            made = dataclasses.replace(
                part, nose_m=self._vector(part.nose_m), on=on, declared_at=site
            )
        elif isinstance(part, Propeller):
            made = dataclasses.replace(
                part, position_m=self._vector(part.position_m), axis=self._direction(part.axis),
                on=on, declared_at=site,
            )
        elif isinstance(part, PointMass):
            made = dataclasses.replace(
                part, position_m=self._vector(part.position_m), on=on, declared_at=site
            )
        elif isinstance(part, HeightRadar):
            made = dataclasses.replace(
                part, position_m=self._vector(part.position_m),
                boresight=self._direction(part.boresight), on=on, declared_at=site,
            )
        elif isinstance(part, Vn300):
            made = dataclasses.replace(
                part, position_m=self._vector(part.position_m),
                x_axis=self._direction(part.x_axis), z_axis=self._direction(part.z_axis),
                on=on, declared_at=site,
            )
        else:
            raise TypeError(
                f"the turn of a craft does not know the part kind {type(part).__name__}; add it "
                "to hydrosandbox.definition.axes"
            )
        self._done[id(part)] = made
        return made

    def _thing(self, thing: object) -> object:
        """The turned thing: a joint or a propeller is turned; a flap or a moving panel has no
        place, it stays.
        Another value stays (the actuator refuses it)."""
        if isinstance(thing, Joint):
            return self.frame(thing)
        if isinstance(thing, Propeller):
            return self.part(thing)
        return thing

    def actuator(self, item: object) -> object:
        """The actuator made again on the turned things, with its name, its time constant, its
        limits and its site. A value that is not an `hs.FirstOrder` stays (the craft refuses
        it)."""
        if not isinstance(item, FirstOrder):
            return item
        drives = tuple(self._thing(thing) for thing in item.drives)
        if all(a is b for a, b in zip(drives, item.drives, strict=True)):
            return item
        return dataclasses.replace(item, drives=cast(tuple[Thing, ...], drives))

    def body(self, body: Body) -> Body:
        """The turned body: its centre of gravity and its inertia (`R I R^T`)."""
        return Body(body.mass_kg, self._vector(body.cg_m),
                    inertia_cg_kgm2=turn_matrix(self._turn, body.inertia_cg_kgm2),
                    declared_at=marked(body.declared_at))
