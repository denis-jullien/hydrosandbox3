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
  `HeightRadar.position_m`, `Joint.at_m`, `Mount.at_m`, `Body.cg_m`;
- a direction: `Joint.axis`, a given `Propeller.axis`, a given `HeightRadar.boresight`;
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

A second turn. The turn keeps a weak record of the parts, the joints, the mounts and the bodies
that it made (by identity; it keeps no object alive, and it is not in an object, so it is not in
an equality, a hash, a document or a pickle). The turn of a craft refuses an object of this
record: the object is in body axes already. A copy (`dataclasses.replace`, a document, a pickle)
is a new object, so this detection is partial (`hs.Craft` docstring).
"""

from __future__ import annotations

import dataclasses
import weakref
from collections.abc import Sequence
from typing import cast

from hydrosandbox._checks import refused
from hydrosandbox.axes import Axes, turn_of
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
    Part,
    Pod,
    PointMass,
    Propeller,
    Section,
    Strut,
    Thing,
    Vec3,
)

type Turn = tuple[tuple[int, bool], ...]

_MADE: weakref.WeakValueDictionary[int, object] = weakref.WeakValueDictionary()
"""The parts, the joints, the mounts and the bodies that the turn of a craft made, by their
`id()`. An entry goes when its object goes, so an `id()` here is the id of a live object of the
record. `_made(item)` compares by identity."""


def _made(item: object) -> bool:
    """True when `item` is an object that the turn of a craft made (module docstring)."""
    return _MADE.get(id(item)) is item


def turned(
    axes: Axes, parts: tuple[Part, ...], body: Body, actuators: object, owner: str, site: str
) -> tuple[tuple[Part, ...], Body, object]:
    """The parts, the body and the actuators of a craft file in the axes `axes`, turned to body
    axes (module docstring). The axes are a rotation (the caller checks them) and not the body
    axes. `actuators` is the value that the craft got: a list or a tuple gives a tuple with each
    `hs.FirstOrder` made again on the turned things; another value comes back as it is (the craft
    refuses it).

    A part, a joint, a mount or a body that a turn made before is refused (`InvalidDefinition`,
    with `owner` and `site`): it is in body axes already."""
    turn = _Turn(turn_of(tuple(axes)), (owner, site))
    items = tuple(turn.part(part) for part in parts)
    acts: object = actuators
    if isinstance(actuators, list | tuple):
        acts = tuple(turn.actuator(item) for item in cast(Sequence[object], actuators))
    made_body = turn.body(body)
    for made in (*turn.made(), made_body):
        _MADE[id(made)] = made
    return items, made_body, acts


def turned_item[K: Part | Thing](axes: Axes, item: K) -> K:
    """`item` (a part or a thing) written in the axes `axes`, turned to body axes as the craft
    turns it (inside the package: `Craft.own`). A flap has no place: it comes back as it is. The
    turn records nothing and refuses nothing."""
    if isinstance(item, Flap):
        return item
    turn = _Turn(turn_of(tuple(axes)), None)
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
    """The turn of the objects of one craft, each object one time (by its identity).

    `check` is the owner and the site of the craft: with it, an object that a turn made before is
    refused. None (the turn of `turned_item`) refuses nothing."""

    def __init__(self, turn: Turn, check: tuple[str, str] | None) -> None:
        self._turn = turn
        self._check = check
        self._done: dict[int, object] = {}

    def made(self) -> tuple[object, ...]:
        """The objects that this turn made: the parts, the joints and the mounts."""
        return tuple(self._done.values())

    def _refuse_made(self, item: Part | Joint | Mount | Body) -> None:
        """Refuse `item` when a turn made it: it is in body axes already."""
        if self._check is None or not _made(item):
            return
        owner, site = self._check
        kind = type(item).__name__.lower()
        name = "" if isinstance(item, Body) else f" {item.name!r}"
        raise refused(
            owner,
            f"the {kind}{name} is in body axes already: it came from craft.part, craft.parts, "
            f"craft.thing or craft.body of a craft in other axes, and a second turn moves it "
            f"again; give the objects as the file writes them, or give axes=hs.Axes.BODY",
            site,
            field="axes",
            item=kind if isinstance(item, Body) else item.name,
        )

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
        self._refuse_made(item)
        parent = self.frame(item.parent)
        made: Joint | Mount
        if isinstance(item, Joint):
            made = dataclasses.replace(
                item, at_m=self._vector(item.at_m), axis=self._vector(item.axis), parent=parent
            )
        else:
            rotation = None if item.rotation is None else turn_matrix(self._turn, item.rotation)
            made = dataclasses.replace(
                item, at_m=self._vector(item.at_m), rotation=rotation, parent=parent
            )
        self._done[id(item)] = made
        return made

    def _section(self, section: Section) -> Section:
        return dataclasses.replace(section, le_m=self._vector(section.le_m))

    def part(self, part: Part) -> Part:
        """The turned part: its places and its directions, its `on` chain and the parts of its
        `ends_on` (each made before the part that stands on it). A kind of part that the turn
        does not know is refused (`TypeError`)."""
        done = self._done.get(id(part))
        if done is not None:
            return cast(Part, done)
        self._refuse_made(part)
        on = self.frame(part.on)
        made: Part
        if isinstance(part, Foil | Strut):
            ends = None
            if part.ends_on is not None:
                ends = {end: cast(Foil | Strut, self.part(other))
                        for end, other in part.ends_on.items()}
            sections = tuple(self._section(section) for section in part.sections)
            made = dataclasses.replace(part, sections=sections, on=on, ends_on=ends)
        elif isinstance(part, Pod):
            made = dataclasses.replace(part, nose_m=self._vector(part.nose_m), on=on)
        elif isinstance(part, Propeller):
            made = dataclasses.replace(
                part, position_m=self._vector(part.position_m), axis=self._direction(part.axis),
                on=on,
            )
        elif isinstance(part, PointMass):
            made = dataclasses.replace(part, position_m=self._vector(part.position_m), on=on)
        elif isinstance(part, HeightRadar):
            made = dataclasses.replace(
                part, position_m=self._vector(part.position_m),
                boresight=self._direction(part.boresight), on=on,
            )
        else:
            raise TypeError(
                f"the turn of a craft does not know the part kind {type(part).__name__}; add it "
                "to hydrosandbox.definition.axes"
            )
        self._done[id(part)] = made
        return made

    def _thing(self, thing: object) -> object:
        """The turned thing: a joint or a propeller is turned; a flap has no place, it stays.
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
        self._refuse_made(body)
        return Body(body.mass_kg, self._vector(body.cg_m),
                    inertia_cg_kgm2=turn_matrix(self._turn, body.inertia_cg_kgm2),
                    declared_at=body.declared_at)
