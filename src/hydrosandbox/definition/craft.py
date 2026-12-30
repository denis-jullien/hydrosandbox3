"""Craft: the parts of a craft, its body, its mechanism and its actuators (design 7.1, 7.2).

`hs.Craft(name, parts, *, body, axes=None, actuators=(), references=())`:

- `parts` is a list or a tuple of parts, in the order of the craft file. The craft keeps this
  order: the order of `part_names()` and `lifting_parts()` is the order of the list.
- `body` is the rigid body (`hs.Body`). It is not a part.
- `axes` says in which axes the file is written (`hs.Axes`; None, the default, is the body
  axes, +x forward, +y starboard, +z down). The parts, the body, the joints and the mounts are
  given in these axes. A craft file must give `axes` (ruling W9 of stage 3): `hs.load` refuses a
  craft made with the default. The craft records whether `axes` was given (`axes_given`); this
  record is not in an id, a document or the equality of an object.
- `actuators` is a list of actuators (`hs.FirstOrder`), each of which names the things that it
  drives.
- `references` is a list of references (`hs.Reference`, design 7.3): outside files to measure
  the built parts against. Each has its own name (the stem of its path). No part is made from a
  reference. The placement of a reference (`hs.Placement`) is written against the axes of this
  craft file (ruling X11 of stage 3): its `axes` are the axes of the file against the axes of
  the craft file (the default: the same axes), and its `at_m` is in the axes of the craft file.
- `hulls` is a list of hull bodies (`hs.Hull`): the closed meshes that the water can touch. The
  placement of a hull is written and turned as that of a reference.

The axes of the file (design 7.1). For axes that are not the body axes the craft turns each
place, direction, axis and inertia of the parts, the body, the joints and the mounts to body
axes (`hydrosandbox.definition.axes`), and it holds the turned objects: `craft.part(name)`,
`craft.parts`, `craft.body`, `craft.thing(name)`, `craft.mechanism` and the things of
`craft.actuators` are in body axes, as each reader of the package expects. The placement of
each reference is turned too (`hs.Placement.turned`): the craft composes the axes of the file
(against the craft file) with the axes of the craft file (against the body), by index and sign,
and turns `at_m`. So the placement of each item of `craft.references` is against the body axes:
its axes are the axes of the file against the body axes, and its `at_m` is in body axes. The
origin does not move.
`craft.axes` keeps the axes of the file. With the body axes the craft holds the objects that it
got, with no copy. What a person must know:

- A twist and a flap angle keep their meaning: right-hand about the lateral direction of the
  section, after the turn. A joint angle is right-hand about the joint axis as written: the axis
  is turned with the rest, so the motion is the same.
- The rules of a lifting part are checked in body axes after the turn: the order of the sections
  for "upper side up" (a foil listed from port to starboard), and the refusal of a segment along
  body x (at the first use of the station rule: the frames, the mesh, the named points; as for a
  craft in body axes).
- A default direction (a propeller with no `axis`: forward; a radar with no `boresight`: down;
  a `Vn300` with no `x_axis` and `z_axis`: forward and down) is a body direction in each file. A
  given direction is in the axes of the file.
- The objects that the person made are not the objects of the craft. `craft.own(item)` gives the
  object of the craft for a part or a thing: the object itself, an equal object, or the object
  of the file (its turn by `craft.axes` is equal to the object of the craft). `result.loads.of`,
  `result.wrench`, `out.loads.of`, `out.joint_load_of` and `trim.buoyancy_of` use it, so they
  take the objects of the file too. `mesh.of` and `mesh.loft_of` do not: a mesh is good for each
  craft with its shape and does not know the axes of a file. Give them `craft.part(name)`.
- A second turn. `craft.part(name)`, `craft.parts`, `craft.thing(name)` and `craft.body` are in
  body axes. The turn writes a mark after the declaration site of each object that it makes (a
  part, a section, a joint, a mount, the body: `hydrosandbox.axes.TURNED_MARK`), and
  the reader of a craft document in other axes writes it too. A craft with axes that are not the
  body axes refuses a given object with the mark (`InvalidDefinition`, field `axes`, with each
  object and its site). These routes keep the mark, so they are refused:
  - a craft made from `craft.parts` (or from `craft.part(name)`) with `axes=craft.axes`;
  - `dataclasses.replace(craft.part(name), ...)` put into a new craft in other axes;
  - `hydrosandbox.definition.reflection` applied to the sections of `craft.part(name)`, put
    into a craft in other axes;
  - the parts of a loaded project (`hs.Project.load(...).craft.parts`), put into a craft in
    other axes.
  A craft made from these objects takes `axes=hs.Axes.BODY`. One route stays open: an object
  made again field by field (a new `hs.Joint(...)` from the fields of a turned joint) has a new
  site and no mark. For a map that is its own inverse (`hs.Axes("+x", "-y", "-z")`) a second
  turn of it gives the numbers of the file as body numbers, with no error. The mark is in no
  identity and in no equality: it changes no id.
- A wrench of a result is in body axes; `wrench.in_axes(craft.axes)` gives it in the axes of the
  file (`result.wrench(part, about=...).in_axes(craft.axes)`).
- `hydrosandbox.definition.reflection` mirrors in a plane y = constant of the numbers that it
  gets (`hs.reflected(..., plane_y_m=0.0)`): that plane must be the plane of symmetry of the
  craft (the kitefoil file: y = 0.088 m), and it can be one only when the file has starboard
  along +y or -y. `hs.reflected` writes a
  mark after the site of the part, the joints and the mounts that it makes
  (`hydrosandbox.axes.REFLECTED_MARK`), and a craft whose `axes` have starboard along x or z
  refuses an object with this mark (`InvalidDefinition`, field `axes`): write the part of the
  other side by its numbers.
- A mirror is not a set of axes: `hs.Axes` refuses it, and the craft checks the axes again.

The document of a craft holds the parts and the body as the craft holds them (in body axes) and
the axes of the file (`hydrosandbox.project.document`).

The mechanism comes from the parts. A walk of the parts (each part in list order: the chain of
its `on`, root first; then the flaps of a foil; then the moving panels of a foil; then the part
itself if it is a propeller) finds the frames (the joints and the mounts) and the things that
move (the joints, the flaps, the moving panels, the propellers), each one time.

The command map (`command_map_of(craft)`, inside the package; ruling T5 and T9): one entry for
each actuator, in the order of the list (its command and the things that it drives), then one
entry for each thing with no actuator, in the order of the walk (its own command). The commands
(`controls()`) follow this order. The trim unknowns and the columns of a Jacobian put the
commands of angles first, then the commands of speeds, each in the order of the command map: with
a speed actuator before an angle actuator in the list, the two orders differ.

The frames have one order (ruling T9): for each command in order, the chain of each joint that
it drives, root first, each frame one time; then each frame that is left, in the order of the
walk. The craft makes its frame tree in this order. The tree is internal: the package reads it
with `frame_tree_of(craft)`; a user reads the joints and the mounts (`mechanism`).

The craft checks its values at construction:

- each item of `parts` is a part; no two parts have the same name; no part has the name of the
  body (`"body"`; ruling T18);
- each part in the `ends_on` of a foil or a strut is a part of the craft (design 6.3; the mesh
  finds the place of each declared end and refuses an end that is too far);
- the joints, the mounts, the flaps, the moving panels and the propellers have one name space:
  two different ones with one name, a flap or a panel on two foils and a joint or a mount named
  `"body"` are refused (`DuplicateName`; `walk`);
- each item of `actuators` is an `hs.FirstOrder` with a name of its own (`DuplicateName`); a
  thing that it drives must be in the walk
  (`UnknownKeys`), and no thing has two actuators (`InvalidDefinition`); no two commands have
  one name (`DuplicateName`);
- each item of `references` is an `hs.Reference` with a name of its own (`DuplicateName`);
- each item of `hulls` is an `hs.Hull` with a name of its own (`DuplicateName`).

After construction nothing changes: the attributes are read-only. `craft.part(name)` gives a
part by its name and `craft.thing(name)` a thing; with a kind (`hs.Foil`, `hs.Joint`, ...) the
result has that kind. `resolve` is the one place where a text becomes a handle.

`craft.ids` gives the id of each layer of the craft (`CraftIds`, design 6.6) and `craft.id` the id
of the whole craft. The craft makes them at the first ask and keeps them.
"""

from __future__ import annotations

import difflib
from collections.abc import Sequence
from typing import NamedTuple, cast, get_args, overload

from hydrosandbox._checks import check_name, check_type, owner_text, refused
from hydrosandbox._site import caller_site
from hydrosandbox.axes import REFLECTED_MARK, Axes, has_mark, marked, turn_of
from hydrosandbox.definition.axes import marked_objects, turned, turned_item
from hydrosandbox.definition.display_mesh import DisplayMesh
from hydrosandbox.definition.frames import FrameTree, frame_tree
from hydrosandbox.definition.hull import Hull
from hydrosandbox.definition.parts import (
    BODY_NAME,
    Body,
    FirstOrder,
    Flap,
    Foil,
    Joint,
    LiftingPart,
    Mount,
    MovingPanel,
    Part,
    Propeller,
    Strut,
    Thing,
    travel_of,
    unit_of,
)
from hydrosandbox.definition.reference_file import Reference
from hydrosandbox.errors import DuplicateName, InvalidDefinition, UnknownKeys, nearest
from hydrosandbox.flight import flight
from hydrosandbox.handles import Control, Handle, Signal


class CommandEntry(NamedTuple):
    """One entry of the command map (`command_map_of`): a command, the things that it drives
    (in the order of the actuator, or the one thing with no actuator) and the travel of each
    thing (rad or rev/s). No law of an actuator is here: the command map is the mechanism."""

    command: Control
    things: tuple[Thing, ...]
    travels: tuple[tuple[float, float], ...]

    @property
    def unit(self) -> str:
        """The unit of the command and of its things: `"rad"` or `"rev/s"`."""
        return unit_of(self.things[0])


class CraftIds(NamedTuple):
    """The identity of each layer of a craft (design 6.6): 16 hex digits each.

    - `shape`: the shapes of the foils, the struts and the pods, the place and the hinge of
      each flap, the pivot and the sections of each moving panel, the junction declarations
      (`ends_on`) and the name of the joint or mount of each foil, strut and pod, in body axes.
      The mesh reads this layer only. The axes of the craft file are not in it: one boat
      written in two axes has one shape.
    - `mechanism`: each joint and each mount, the travel of each flap, of each moving panel and
      of each propeller speed, the joint or mount of each part, and which command drives which
      thing (the actuators by name and the things that they drive; ruling T5).
    - `mass`: the body and the point masses.
    - `propulsion`: the propellers and their open-water records.
    - `sensors`: the height radars and VN-300.
    - `actuation`: the law of each actuator (its time constant and its limits).
    - `hull`: the hull bodies (`hs.Hull`): the name, the SHA-256 of the file and the placement
      against the body axes of each (not the path).
    - `references`: the references (`hs.Reference`): the SHA-256 of each file, its placement
      against the body axes, `measure`, `match` and `deflection_m` (not the path: a file that
      moves to another folder with the same bytes keeps the id). Nothing reads it yet. The keys
      of the kept results are made apart and do not hold the same values: the key of a kept
      read (`hydrosandbox.reference.reader.key`) holds the SHA-256, the placement, the
      deflection, the budget and the kernel settings, and `match` only as its group names (a
      Rhino file), not `measure`; the key of a kept distance holds the points of the part, the
      key of each read with its groups, and the cap.
    - `whole`: the whole craft document (`Craft.id`; the craft id that the id of a saved project
      holds: `Project.id` is made from `craft.id` and the three ids of the solve), with the axes
      of the craft file.

    Each layer is made from the parts and the body in body axes (as the craft holds them).

    `hydrosandbox.project.document.layer_documents` gives the document of each layer, and the
    table of each field."""

    shape: str
    mechanism: str
    mass: str
    propulsion: str
    sensors: str
    actuation: str
    hull: str
    references: str
    whole: str


class Craft:
    """A craft: a name, a list of parts, a body, its mechanism and its actuators (module
    docstring).

    `declared_at` is the declaration site: None takes the line of user code that makes the
    craft; a document gives the site that it holds.
    """

    __slots__ = (
        "_actuators",
        "_axes",
        "_axes_given",
        "_body",
        "_controls",
        "_declared_at",
        "_display",
        "_frames",
        "_hulls",
        "_id",
        "_ids",
        "_laws",
        "_map",
        "_mechanism",
        "_name",
        "_parts",
        "_references",
        "_signals",
        "_things",
    )

    def __init__(
        self,
        name: str,
        parts: Sequence[Part],
        *,
        body: Body,
        axes: Axes | None = None,
        actuators: Sequence[FirstOrder] = (),
        references: Sequence[Reference] = (),
        hulls: Sequence[Hull] = (),
        display: Sequence[DisplayMesh] = (),
        declared_at: str | None = None,
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        if not isinstance(site, str):
            raise refused(
                "craft", f"declared_at={site!r} must be a text", caller_site(), field="declared_at"
            )
        check_name("craft", name, site)
        owner = owner_text("craft", name)
        items = _parts(owner, parts, site)
        _unique(owner, items, site)
        check_type(owner, "body", body, Body, site)
        given_axes = _file_axes(owner, Axes.BODY if axes is None else axes, site)
        refs = _references(owner, references, site)
        bodies = _hulls(owner, hulls, site)
        shown = _display(owner, display, site)
        if given_axes != Axes.BODY:
            _refuse_marked(owner, given_axes, items, body, actuators, refs, bodies, site)
            _refuse_reflected(owner, given_axes, items, body, actuators, site)
            items, body, acts_given = turned(given_axes, items, body, actuators)
            actuators = cast(Sequence[FirstOrder], acts_given)  # `_actuators` checks the value
            refs = tuple(ref.turned(given_axes, marked(ref.declared_at)) for ref in refs)
            bodies = tuple(h.turned(given_axes, marked(h.declared_at)) for h in bodies)
            shown = tuple(m.turned(given_axes, marked(m.declared_at)) for m in shown)
        _ends_on_parts(owner, items, site)
        frames, things = walk(owner, items, site)
        acts = _actuators(owner, actuators, things, site)
        entries = _command_map(owner, acts, things, site)
        mechanism = _frame_order(entries, frames)
        _display_frames(owner, shown, frames, site)
        self._name: str = name
        self._parts: tuple[Part, ...] = items
        self._body: Body = body
        self._axes: Axes = given_axes
        self._axes_given: bool = axes is not None
        self._actuators: tuple[FirstOrder, ...] = acts
        self._references: tuple[Reference, ...] = refs
        self._hulls: tuple[Hull, ...] = bodies
        self._display: tuple[DisplayMesh, ...] = shown
        self._map: tuple[CommandEntry, ...] = entries
        by_command = {str(act.command): act for act in acts}
        self._laws: tuple[FirstOrder | None, ...] = tuple(
            by_command.get(str(entry.command)) for entry in entries
        )
        self._mechanism: tuple[Joint | Mount, ...] = mechanism
        self._frames: FrameTree = frame_tree(mechanism)
        self._declared_at: str = site
        self._things: tuple[Thing, ...] = tuple(t for entry in entries for t in entry.things)
        self._controls: tuple[Control, ...] = tuple(entry.command for entry in entries)
        signals: list[Signal] = []
        for thing in self._things:
            if isinstance(thing, Propeller):
                signals.append(thing.speed)
            else:
                signals += [thing.angle, thing.rate]
        self._signals: tuple[Signal, ...] = tuple(signals)
        self._id: str | None = None
        self._ids: CraftIds | None = None

    def __getstate__(self) -> tuple[None, dict[str, object]]:
        """The state for `pickle` and `copy`: each slot, with no kept ids (a copy makes them
        again at its first ask)."""
        state: dict[str, object] = {name: getattr(self, name) for name in self.__slots__}
        state["_id"] = None
        state["_ids"] = None
        return None, state

    @property
    def name(self) -> str:
        """The craft name."""
        return self._name

    @property
    def parts(self) -> tuple[Part, ...]:
        """The parts, in the order of the list given at construction."""
        return self._parts

    @property
    def body(self) -> Body:
        """The rigid body."""
        return self._body

    @property
    def axes(self) -> Axes:
        """The axes of the craft file. The parts, the body and the mechanism of the craft are in
        body axes (module docstring)."""
        return self._axes

    @property
    def actuators(self) -> tuple[FirstOrder, ...]:
        """The actuators, in the order of the list given at construction."""
        return self._actuators

    @property
    def references(self) -> tuple[Reference, ...]:
        """The references, in the order of the list given at construction, each placement
        against the body axes (module docstring)."""
        return self._references

    @property
    def hulls(self) -> tuple[Hull, ...]:
        """The hull bodies, in the order of the list given at construction, each placement
        against the body axes (module docstring)."""
        return self._hulls

    @property
    def display(self) -> tuple[DisplayMesh, ...]:
        """The display meshes for the web desk, each placement against the body axes. Not in
        the document, not in `ids`: no physics reads them."""
        return self._display

    @property
    def mechanism(self) -> tuple[Joint | Mount, ...]:
        """The joints and the mounts, in the order of the frames (module docstring)."""
        return self._mechanism

    @property
    def declared_at(self) -> str:
        """The declaration site: the line of user code that made the craft, or the site that its
        document holds."""
        return self._declared_at

    @property
    def id(self) -> str:
        """The identity of the craft document: 16 hex digits (`hydrosandbox.project.document`).
        It is `ids.whole`, the craft id that the id of a saved project holds (ruling T17;
        `Project.id` is made from `craft.id` and the three ids of the solve). The craft makes it
        at the first ask and keeps it; it does not make the ids of the layers (`ids`)."""
        if self._id is None:
            # Imported here: the document module imports this module.
            from hydrosandbox.project.document import identity, to_document

            self._id = identity(to_document(self))
        return self._id

    @property
    def ids(self) -> CraftIds:
        """The identity of each layer of the craft (`CraftIds`, design 6.6). The craft makes
        them at the first ask and keeps them: a craft does not change. `whole` is `id` (made one
        time too). The kept values are not in the document and not in a pickle."""
        if self._ids is None:
            # Imported here: the document module imports this module.
            from hydrosandbox.project.document import craft_ids, identity, to_document

            doc = to_document(self)
            if self._id is None:
                self._id = identity(doc)
            self._ids = craft_ids(doc, self._id)
        return self._ids

    def part_names(self) -> tuple[str, ...]:
        """The part names, in the order of the parts."""
        return tuple(part.name for part in self._parts)

    def controls(self) -> tuple[Control, ...]:
        """The commands, in the order of the command map (module docstring): the actuators in
        the order of their list, then each thing with no actuator in the order of the walk."""
        return self._controls

    def things(self) -> tuple[Thing, ...]:
        """The things that move (joints, flaps, moving panels, propellers), in the order of the
        command map."""
        return self._things

    def signals(self) -> tuple[Signal, ...]:
        """The signals of the things, in the order of `things()`: `angle` and `rate` of a joint,
        a flap or a moving panel, `speed` of a propeller."""
        return self._signals

    def lifting_parts(self) -> tuple[LiftingPart, ...]:
        """The foils and struts, in the order of the parts."""
        return tuple(part for part in self._parts if isinstance(part, Foil | Strut))

    @overload
    def part(self, name: str) -> Part: ...

    @overload
    def part[K: Part](self, name: str, kind: type[K]) -> K: ...

    def part(self, name: str, kind: type[Part] | None = None) -> Part:
        """The part with the part name `name`. With `kind` (`hs.Foil`, `hs.Strut`, ...), the part
        must be of that kind (`InvalidDefinition` if not), and a type checker knows the kind.
        A name that is not a part: `UnknownKeys`, with the nearest names. A kind that is not a
        class of a part: `InvalidDefinition`."""
        if kind is not None and kind not in _PART_TYPES:
            raise _not_a_kind(self, "part", kind, _PART_TYPES)
        for part in self._parts:
            if part.name == name:
                if kind is not None and not isinstance(part, kind):
                    raise refused(
                        owner_text("craft", self._name),
                        f"part {name!r} is a {type(part).__name__}, not a {kind.__name__}",
                        self._declared_at,
                        part=name,
                        kind=type(part).__name__,
                        expected=kind.__name__,
                    )
                return part
        raise self._unknown("part", name, self.part_names(), close=3)

    @overload
    def thing(self, name: str) -> Thing: ...

    @overload
    def thing[K: Thing](self, name: str, kind: type[K]) -> K: ...

    def thing(self, name: str, kind: type[Thing] | None = None) -> Thing:
        """The thing (a joint, a flap, a moving panel or a propeller) with the name `name`. With
        `kind`, the thing must be of that kind (`InvalidDefinition` if not). A name that is not a
        thing: `UnknownKeys`, with the nearest names. A kind that is not a class of a thing:
        `InvalidDefinition`."""
        if kind is not None and kind not in _THING_TYPES:
            raise _not_a_kind(self, "thing", kind, _THING_TYPES)
        for thing in self._things:
            if thing.name == name:
                if kind is not None and not isinstance(thing, kind):
                    raise refused(
                        owner_text("craft", self._name),
                        f"thing {name!r} is a {type(thing).__name__}, not a {kind.__name__}",
                        self._declared_at,
                        thing=name,
                        kind=type(thing).__name__,
                        expected=kind.__name__,
                    )
                return thing
        raise self._unknown("thing", name, tuple(t.name for t in self._things), close=3)

    def own[K: Part | Thing](self, item: K) -> K:
        """The object of the craft for `item`, a part or a thing (a joint, a flap, a moving panel,
        a propeller) of the craft (module docstring):

        - `item` itself, when it is the object of the craft (no copy, no turn: a fast path);
        - the object of the craft with the name of `item`, when `item` is equal to it;
        - for a craft in other axes, the object of the craft with the name of `item`, when the
          turn of `item` by `craft.axes` is equal to it (`item` is the object as the file
          writes it).

        Refuse another value (`UnknownKeys`): not a part or a thing, no part or thing with that
        name, or the name of an object of the craft with another definition ("same name, other
        definition")."""
        held: Part | Thing | None = None
        if isinstance(item, _NOT_A_PART):
            name, kind = item.name, "thing"
            for thing in self._things:
                if thing.name == name:
                    held = thing
                    break
        elif isinstance(item, _PART_TYPES):
            name, kind = item.name, "part"
            for part in self._parts:
                if part.name == name:
                    held = part
                    break
        else:
            owner = owner_text("craft", self._name)
            raise UnknownKeys(
                f"{owner}: own takes a part or a thing (a joint, a flap, a moving panel, a "
                f"propeller), not a {type(item).__name__}",
                data={"owner": owner, "unknown": [repr(item)], "site": self._declared_at},
            )
        if held is item:
            return item
        if held is None:
            known = self.part_names() if kind == "part" else tuple(t.name for t in self._things)
            raise self._unknown(kind, item.name, known, close=3)
        if held == item:
            return cast(K, held)
        if self._axes != Axes.BODY and type(held) is type(item):
            try:
                if turned_item(self._axes, item) == held:
                    return cast(K, held)
            except InvalidDefinition:
                pass  # a turn that a check refuses: not the object of the file
        owner = owner_text("craft", self._name)
        raise UnknownKeys(
            f"{owner}: the given {type(item).__name__.lower()} {item.name!r} is not the {kind} "
            f"{item.name!r} of the craft (same name, other definition): give craft.{kind}"
            f"({item.name!r}), or the object as the file writes it (craft declared at "
            f"{self._declared_at})",
            data={"owner": owner, "unknown": [item.name], "site": self._declared_at},
        )

    def with_parts(self, *added: Part) -> Craft:
        """A new craft: the parts of this craft, then `added`; the same name, body, axes,
        references, hulls and record of the given axes (a craft made with the default axes stays
        one, so `hs.load` still refuses it: ruling W9); the actuators made again on the things of
        the new part list (a part that `added` gives has to be in body axes, as `craft.parts` are,
        so give a sensor part, which has no turn). Refused (`InvalidDefinition`, field `parts`): no
        part given, or a part name that this craft has."""
        site = caller_site()
        if not added:
            raise refused(
                owner_text("craft", self._name), "give at least one part to add", site,
                field="parts",
            )
        taken = sorted({part.name for part in added} & set(self.part_names()))
        if taken:
            raise refused(
                owner_text("craft", self._name),
                f"the craft has the part name {', '.join(map(repr, taken))} already; give "
                "each added part a new name",
                site,
                field="parts",
                names=taken,
            )
        parts = (*self._parts, *added)
        return self._with(parts, rebound_actuators(self, parts))

    def without_actuators(self, *things: str) -> Craft:
        """A new craft: this craft without the actuators of the things with the names `things`,
        and nothing else changed (the parts, the other actuators, the body, the axes, the
        references and the display meshes stay). Each of these things then takes its command at
        once in a time march, so a model outside the march can move it
        (`hydrosandbox.plant.drive`). The mechanism id changes: a trim of this craft is not a trim
        of the new one. Refused (`InvalidDefinition`, field `actuators`): no name given, a name of
        no thing with an actuator, and an actuator that drives a thing of `things` and another
        thing too."""
        site, owner = caller_site(), owner_text("craft", self._name)
        if not things:
            raise refused(owner, "give the name of at least one thing with an actuator", site,
                          field="actuators")
        named = set(things)
        driven = {thing.name for act in self._actuators for thing in act.drives}
        free = sorted(named - driven)
        if free:
            raise refused(
                owner,
                f"no actuator drives {', '.join(map(repr, free))}; the things with an actuator "
                f"are {', '.join(sorted(driven)) or 'none'}",
                site,
                field="actuators",
                names=free,
            )
        kept: list[FirstOrder] = []
        for act in self._actuators:
            others = [thing.name for thing in act.drives if thing.name not in named]
            if len(others) == len(act.drives):
                kept.append(act)
            elif others:
                raise refused(
                    owner,
                    f"the actuator {act.name!r} also drives {', '.join(others)}; give all the "
                    "things of the actuator",
                    site,
                    field="actuators",
                    names=others,
                )
        return self._with(self._parts, tuple(kept))

    def _with(self, parts: Sequence[Part], actuators: Sequence[FirstOrder]) -> Craft:
        """This craft with other parts and actuators, in body axes."""
        made = craft_of_document(
            self._name, parts, body=self._body, axes=self._axes, actuators=actuators,
            references=self._references, hulls=self._hulls,
            declared_at=self._declared_at,
        )
        made._display = self._display
        made._axes_given = self._axes_given
        return made

    def resolve(self, text: str) -> Handle:
        """The handle with the text `text`: a control, then a signal, then a flight quantity."""
        for control in self._controls:
            if str(control) == text:
                return control
        for signal in self._signals:
            if str(signal) == text:
                return signal
        for quantity in flight:
            if quantity.name == text:
                return quantity
        known = (
            *(str(control) for control in self._controls),
            *(str(signal) for signal in self._signals),
            *(quantity.name for quantity in flight),
        )
        raise self._unknown("control, signal or flight quantity", text, known)

    def __repr__(self) -> str:
        return f"Craft({self._name!r}, parts={self.part_names()})"

    def _unknown(
        self, kind: str, text: str, known: tuple[str, ...], close: int = 1
    ) -> UnknownKeys:
        """The refusal of `text`, with the `close` nearest names of `known` (a part: three)."""
        near = difflib.get_close_matches(text, list(known), n=close, cutoff=0.6)
        hint = f"; did you mean {' or '.join(near)}?" if near else ""
        owner = owner_text("craft", self._name)
        return UnknownKeys(
            f"{owner} has no {kind} {text}{hint} (craft declared at {self._declared_at})",
            data={
                "owner": owner,
                "unknown": [text],
                "nearest": near[0] if near else None,
                "close": near,
                "known": list(known),
                "site": self._declared_at,
            },
        )


def command_map_of(craft: Craft) -> tuple[CommandEntry, ...]:
    """Which command drives which things of `craft`, and the travel of each thing (inside the
    package only): one entry for each actuator in the order of the list, then one for each thing
    with no actuator in the order of the walk of the parts (ruling T5, T9). The trim, the
    linearization and the simulator read this; the time march reads the actuators for their
    laws (`laws_of`)."""
    return craft._map


def laws_of(craft: Craft) -> tuple[FirstOrder | None, ...]:
    """The actuator of each entry of `command_map_of(craft)`, in its order; None for a thing with
    no actuator (inside the package only). The time march reads it for the law of each command;
    the craft makes it one time."""
    return craft._laws


def frame_tree_of(craft: Craft) -> FrameTree:
    """The frame tree of `craft` (inside the package only; the tree is not public): made from
    the joints and the mounts in the order of `craft.mechanism`. It does not change."""
    return craft._frames


# Checks


_PART_TYPES: tuple[type, ...] = get_args(Part)
_THING_TYPES: tuple[type, ...] = get_args(Thing)
_NOT_A_PART: tuple[type, ...] = (Joint, Flap, MovingPanel)
"""The things that are not parts: `Craft.own` finds them among the things."""


def _not_a_kind(
    craft: Craft, what: str, kind: object, kinds: tuple[type, ...]
) -> InvalidDefinition:
    """The refusal of a `kind` of `craft.part` or `craft.thing` that is not one of `kinds`
    (for example a union of classes, or a text)."""
    names = ", ".join(f"hs.{known.__name__}" for known in kinds)
    return refused(
        owner_text("craft", craft.name),
        f"kind={getattr(kind, '__name__', repr(kind))} is not a class of a {what}; give one of "
        f"{names}",
        craft.declared_at,
        field="kind",
    )


def _parts(owner: str, parts: object, site: str) -> tuple[Part, ...]:
    if not isinstance(parts, list | tuple):
        raise refused(
            owner,
            f"parts is {type(parts).__name__}, give a list or a tuple of parts",
            site,
            field="parts",
        )
    items: list[Part] = []
    for index, item in enumerate(cast(Sequence[object], parts)):
        if isinstance(item, Body):
            raise refused(
                owner,
                f"parts[{index}] is the body; the body is not a part, give it as body=",
                site,
                field="parts",
                index=index,
            )
        if not isinstance(item, _PART_TYPES):
            kinds = ", ".join(kind.__name__ for kind in _PART_TYPES)
            raise refused(
                owner,
                f"parts[{index}] is {type(item).__name__}, give a part ({kinds})",
                site,
                field="parts",
                index=index,
            )
        items.append(cast(Part, item))
    return tuple(items)


def _unique(owner: str, items: tuple[Part, ...], site: str) -> None:
    claims: dict[str, list[int]] = {}
    sites: dict[str, list[str]] = {}
    for index, part in enumerate(items):
        claims.setdefault(part.name, []).append(index)
        sites.setdefault(part.name, []).append(part.declared_at)
    if BODY_NAME in claims:
        raise DuplicateName(
            f"{owner}: the part name {BODY_NAME!r} is the name of the body; give the part "
            f"another name, declared at {', '.join(sites[BODY_NAME])}",
            data={
                "owner": owner,
                "names": {BODY_NAME: claims[BODY_NAME]},
                "sites": {BODY_NAME: sites[BODY_NAME]},
                "site": site,
            },
        )
    names = {name: claim for name, claim in claims.items() if len(claim) > 1}
    if not names:
        return
    lines = (
        f"{len(claim)} parts claim the part name {name!r} (parts "
        f"{', '.join(str(index) for index in claim)}), declared at {', '.join(sites[name])}"
        for name, claim in names.items()
    )
    raise DuplicateName(
        f"{owner}: {'; '.join(lines)}",
        data={
            "owner": owner,
            "names": names,
            "sites": {name: sites[name] for name in names},
            "site": site,
        },
    )


def _ends_on_parts(owner: str, items: tuple[Part, ...], site: str) -> None:
    """Refuse an end (`ends_on` of a foil or a strut) on a part that is not a part of the craft:
    no part with that name, or a part with that name and another definition."""
    by_name = {part.name: part for part in items}
    for part in items:
        if not isinstance(part, Foil | Strut) or part.ends_on is None:
            continue
        for end, other in part.ends_on.items():
            if by_name.get(other.name) == other:
                continue
            reason = (
                "is not a part of the craft"
                if other.name not in by_name
                else "has the name of a part of the craft and another definition"
            )
            raise refused(
                owner,
                f"{owner_text(type(part).__name__.lower(), part.name)}: ends_on[{end!r}] is the "
                f"part {other.name!r}, which {reason}; give the part object of the craft "
                f"(part declared at {part.declared_at})",
                site,
                part=part.name,
                end=end,
                other=other.name,
            )


def _file_axes(owner: str, axes: object, site: str) -> Axes:
    """`axes`. Refuse axes that are not an `hs.Axes`, and check the words again: axes that are
    not a rotation (a mirror made past the constructor of `hs.Axes`) are refused."""
    if not isinstance(axes, Axes):
        raise refused(
            owner, f"axes is {type(axes).__name__}, give hs.Axes", site, field="axes"
        )
    try:
        turn_of(tuple(axes))
    except InvalidDefinition as error:
        raise refused(owner, error.message, site, field="axes", axes=list(axes)) from None
    return axes


def _refuse_marked(
    owner: str,
    axes: Axes,
    items: Sequence[Part],
    body: Body,
    actuators: object,
    references: Sequence[Reference],
    hulls: Sequence[Hull],
    site: str,
) -> None:
    """Refuse (`InvalidDefinition`) a craft in the axes `axes` (not the body axes) with a given
    object that is in body axes already: its site carries the mark of the turn
    (`hydrosandbox.axes.TURNED_MARK`). A second turn would give the numbers of the
    file as body numbers. A reference of `craft.references`, a hull of
    `craft.hulls` and their placements have the mark too."""
    found = marked_objects(items, body, actuators)
    for what, item in (*(("reference", r) for r in references), *(("hull", h) for h in hulls)):
        if has_mark(item.declared_at):
            found.append(f"the {what} {item.name!r} (declared at {item.declared_at})")
        elif has_mark(item.placement.declared_at):
            found.append(f"the placement of the {what} {item.name!r} (declared at "
                         f"{item.placement.declared_at})")
    if not found:
        return
    raise refused(
        owner,
        f"{'; '.join(found)}: already in body axes (it came from craft.part, craft.parts, "
        f"craft.thing, craft.body, craft.references or a loaded project), and "
        f"axes={tuple(axes)} would turn it a second time; give the objects as the file writes "
        "them, or give axes=hs.Axes.BODY",
        site,
        field="axes",
        axes=list(axes),
        turned=found,
    )


def _refuse_reflected(
    owner: str,
    axes: Axes,
    items: Sequence[Part],
    body: Body,
    actuators: object,
    site: str,
) -> None:
    """Refuse (`InvalidDefinition`) a craft in the axes `axes` with starboard along x or z and a
    given object that `hs.reflected` made (its site carries `REFLECTED_MARK`). The reflection is
    about the plane y = 0 of the numbers of the file. With such axes that plane is not the
    centre plane, and the mirror is not the other side of the boat."""
    if axes.starboard in ("+y", "-y"):
        return
    found = marked_objects(items, body, actuators, mark=REFLECTED_MARK)
    if not found:
        return
    raise refused(
        owner,
        f"{'; '.join(found)}: made by hs.reflected, which mirrors the numbers of the file about "
        f"its plane y = 0; with axes={tuple(axes)} the starboard axis of the file is "
        f"{axes.starboard!r}, not '+y' or '-y', so that plane is not the centre plane and the "
        "mirror is not the other side of the boat; write the part of the other side (and its "
        "joints and mounts) by its numbers",
        site,
        field="axes",
        axes=list(axes),
        reflected=found,
    )


def craft_of_document(
    name: str,
    parts: Sequence[Part],
    *,
    body: Body,
    axes: Axes,
    actuators: Sequence[FirstOrder],
    references: Sequence[Reference],
    hulls: Sequence[Hull],
    declared_at: str,
) -> Craft:
    """The craft of a craft document (inside the package; `hydrosandbox.project.document`): the
    parts, the body, the actuators, the references and the hulls are in body axes already, as
    the craft held them. The craft turns nothing and keeps `axes` as the axes of its file."""
    craft = Craft(name, parts, body=body, actuators=actuators, references=references,
                  hulls=hulls, declared_at=declared_at)
    craft._axes = _file_axes(owner_text("craft", name), axes, declared_at)
    craft._axes_given = True  # a document holds the axes of its file
    return craft


def rebound_actuators(craft: Craft, parts: Sequence[Part]) -> tuple[FirstOrder, ...]:
    """The actuators of `craft`, each made again on the things of `parts` that have the same
    names as the things that it drives (a changed propeller or flap keeps its actuator)."""
    _, things = walk(craft.name, parts, craft.declared_at)
    return tuple(
        FirstOrder(a.name, tuple(things.get(t.name, t) for t in a.drives), a.time_constant_s,
                   limits=a.limits, rate_limit=a.rate_limit, declared_at=a.declared_at)
        for a in craft.actuators
    )


def axes_given(craft: Craft) -> bool:
    """True when the person gave `axes` to `hs.Craft` (also `axes=hs.Axes.BODY`), or when the
    craft comes from a document; False for a craft made with the default (`hs.load` refuses it,
    ruling W9 of stage 3)."""
    return craft._axes_given


def walk(
    owner: str, items: Sequence[Part], site: str
) -> tuple[dict[str, Joint | Mount], dict[str, Thing]]:
    """The frames and the things of the parts `items`, in the order of the walk: for each part
    in order, the chain of its `on` (root first), then the flaps of a foil, then the moving
    panels of a foil, then the part itself if it is a propeller. Each one time.

    The frames and the things have one name space (`DuplicateName` for each fault, in one
    error):

    - two different items (joints, mounts, flaps, moving panels, propellers) with one name are
      refused; a joint is a frame and a thing, so it can come again on the chain of another part;
    - a flap or a moving panel belongs to one foil: its name on a second foil is refused, also
      for an equal one (one actuator of several things drives the flaps of several foils);
    - a joint or a mount with the name of the body (`"body"`, ruling T18) is refused."""
    frames: dict[str, Joint | Mount] = {}
    things: dict[str, Thing] = {}
    named: dict[str, Joint | Mount | Thing] = {}
    foils: dict[str, str] = {}
    clashes: list[str] = []

    def add(item: Joint | Mount | Thing) -> None:
        first = named.setdefault(item.name, item)
        if first != item:
            clashes.append(
                f"two different frames or things have the name {item.name!r} (a "
                f"{type(first).__name__.lower()} declared at {first.declared_at} and a "
                f"{type(item).__name__.lower()} declared at {item.declared_at})"
            )

    for part in items:
        if part.on is not None:
            chain: list[Joint | Mount] = []
            node: Joint | Mount | None = part.on
            while node is not None:
                chain.append(node)
                node = node.parent
            for node in reversed(chain):
                # One line for a frame named body, also when it is on the chains of several parts.
                if node.name == BODY_NAME and BODY_NAME not in named:
                    clashes.append(
                        f"the {type(node).__name__.lower()} {BODY_NAME!r} has the name of the "
                        f"body; give it another name (declared at {node.declared_at}, on the "
                        f"chain of the part {part.name!r})"
                    )
                add(node)
                frames.setdefault(node.name, node)
                if isinstance(node, Joint):
                    things.setdefault(node.name, node)
        if isinstance(part, Foil):
            for item in (*part.flaps, *part.panels):
                what = "flap" if isinstance(item, Flap) else "panel"
                other = foils.setdefault(item.name, part.name)
                if other != part.name:
                    clashes.append(
                        f"the {what} {item.name!r} is on the foils {other!r} and {part.name!r}; "
                        f"a {what} belongs to one foil: give each foil its own {what} and one "
                        f"hs.FirstOrder that drives them (declared at {item.declared_at})"
                    )
                add(item)
                things.setdefault(item.name, item)
        if isinstance(part, Propeller):
            add(part)
            things.setdefault(part.name, part)
    if clashes:
        unique = list(dict.fromkeys(clashes))
        raise DuplicateName(
            f"{owner}: " + "; ".join(unique) + f", craft declared at {site}",
            data={"owner": owner, "clashes": unique, "site": site},
        )
    return frames, things


def _references(owner: str, references: object, site: str) -> tuple[Reference, ...]:
    """The references: a list or a tuple of `hs.Reference`, each with a name of its own
    (`DuplicateName`)."""
    if not isinstance(references, list | tuple):
        raise refused(
            owner,
            f"references is {type(references).__name__}, give a list or a tuple of hs.Reference",
            site,
            field="references",
        )
    items = cast(Sequence[object], references)
    for index, item in enumerate(items):
        if not isinstance(item, Reference):
            raise refused(owner, f"references[{index}] is {type(item).__name__}, give "
                          "hs.Reference", site, field="references")
    refs = cast(tuple[Reference, ...], tuple(items))
    names = [ref.name for ref in refs]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise DuplicateName(
            f"{owner}: two references have the name {twice[0]!r} (the stem of the path: "
            f"{', '.join(ref.path for ref in refs if ref.name == twice[0])}), declared at "
            f"{site}; give each reference a file with its own name",
            data={"owner": owner, "duplicates": twice, "site": site},
        )
    return refs


def _hulls(owner: str, hulls: object, site: str) -> tuple[Hull, ...]:
    """The hull bodies: a list or a tuple of `hs.Hull`, each with a name of its own
    (`DuplicateName`)."""
    if not isinstance(hulls, list | tuple):
        raise refused(owner, f"hulls is {type(hulls).__name__}, give a list or a tuple of "
                      "hs.Hull", site, field="hulls")
    items = cast(Sequence[object], hulls)
    for index, item in enumerate(items):
        if not isinstance(item, Hull):
            raise refused(owner, f"hulls[{index}] is {type(item).__name__}, give hs.Hull", site,
                          field="hulls")
    bodies = cast(tuple[Hull, ...], tuple(items))
    names = [hull.name for hull in bodies]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise DuplicateName(
            f"{owner}: two hulls have the name {twice[0]!r}, declared at {site}; give each hull "
            "its own name", data={"owner": owner, "duplicates": twice, "site": site})
    return bodies


def _display(owner: str, display: object, site: str) -> tuple[DisplayMesh, ...]:
    """The display meshes: a list or a tuple of `hs.DisplayMesh`."""
    if not isinstance(display, list | tuple):
        raise refused(owner, f"display is {type(display).__name__}, give a list or a tuple of "
                      "hs.DisplayMesh", site, field="display")
    items = cast(Sequence[object], display)
    for index, item in enumerate(items):
        if not isinstance(item, DisplayMesh):
            raise refused(owner, f"display[{index}] is {type(item).__name__}, give "
                          "hs.DisplayMesh", site, field="display")
    return cast(tuple[DisplayMesh, ...], tuple(items))


def _display_frames(owner: str, shown: tuple[DisplayMesh, ...],
                    frames: dict[str, Joint | Mount], site: str) -> None:
    """Each display mesh has the frame "body" or the name of a joint or a mount
    (`UnknownKeys`, with the nearest name)."""
    known = ("body", *frames)
    for mesh in shown:
        if mesh.frame in known:
            continue
        near = difflib.get_close_matches(mesh.frame, list(known), n=1, cutoff=0.6)
        hint = f"; did you mean {near[0]}?" if near else ""
        raise UnknownKeys(
            f"{owner} has no frame {mesh.frame}{hint} for the display mesh {mesh.file!r} "
            f"(craft declared at {site})",
            data={"owner": owner, "unknown": [mesh.frame],
                  "nearest": near[0] if near else None, "close": near,
                  "known": list(known), "site": site},
        )


def _actuators(
    owner: str, actuators: object, things: dict[str, Thing], site: str
) -> tuple[FirstOrder, ...]:
    """The actuators. No two actuators have one name (`DuplicateName`). Each thing that one
    drives must be a thing of the walk of the parts, and no thing has two actuators. All the
    faults of the things come in one error: `InvalidDefinition` when a driven thing is not the
    thing of the craft with its name or has two actuators (with the missing things in the same
    text), else `UnknownKeys` for the missing things."""
    if not isinstance(actuators, list | tuple):
        raise refused(
            owner,
            f"actuators is {type(actuators).__name__}, give a list or a tuple of hs.FirstOrder",
            site,
            field="actuators",
        )
    items = cast(Sequence[object], actuators)
    for index, item in enumerate(items):
        if not isinstance(item, FirstOrder):
            raise refused(
                owner,
                f"actuators[{index}] is {type(item).__name__}, give hs.FirstOrder",
                site,
                field="actuators",
                index=index,
            )
    acts = cast(tuple[FirstOrder, ...], tuple(items))
    names = [act.name for act in acts]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        sites = [act.declared_at for act in acts if act.name == twice[0]]
        raise DuplicateName(
            f"{owner}: two actuators have the name {twice[0]!r} (declared at "
            f"{' and '.join(sites)}); give each actuator its own name, declared at {site}",
            data={"owner": owner, "names": twice, "sites": sites, "site": site},
        )
    known = tuple(things)
    missing: list[str] = []
    faults: list[str] = []
    bad: list[str] = []
    owners: dict[str, FirstOrder] = {}
    for actuator in acts:
        for thing in actuator.drives:
            known_thing = things.get(thing.name)
            if known_thing is None:
                missing.append(thing.name)
                continue
            if known_thing != thing:
                faults.append(
                    f"the actuator {actuator.name!r} drives {thing.name} (declared at "
                    f"{thing.declared_at}), but another thing with this name is in the craft "
                    f"(declared at {known_thing.declared_at}); give the thing of the craft"
                )
                bad.append(thing.name)
                continue
            first = owners.setdefault(thing.name, actuator)
            if first is not actuator:
                faults.append(
                    f"the actuators {first.name!r} and {actuator.name!r} both drive "
                    f"{thing.name}; give one actuator to a thing"
                )
                bad.append(thing.name)
    near = [nearest(name, known) for name in missing]
    lines = ", ".join(
        f"{name}{f' (did you mean {hint}?)' if hint is not None else ''}"
        for name, hint in zip(missing, near, strict=True)
    )
    not_found = (
        f"an actuator drives {lines}, which is in no part of the craft and on no on= chain"
    )
    if faults:
        raise refused(
            owner,
            "; ".join([*faults, *([not_found] if missing else [])]),
            site,
            field="actuators",
            thing=bad[0],
            things=bad,
            unknown=missing,
            nearest=near,
        )
    if missing:
        raise UnknownKeys(
            f"{owner}: {not_found}, declared at {site}",
            data={"owner": owner, "unknown": missing, "nearest": near, "known": list(known),
                  "site": site},
        )
    return acts


def _command_map(
    owner: str, acts: tuple[FirstOrder, ...], things: dict[str, Thing], site: str
) -> tuple[CommandEntry, ...]:
    """The command map (`command_map_of`). Two commands with one name are refused."""
    entries = [
        CommandEntry(act.command, act.drives, tuple(travel_of(t) for t in act.drives))
        for act in acts
    ]
    driven = {thing.name for act in acts for thing in act.drives}
    entries += [
        CommandEntry(thing.command, (thing,), (travel_of(thing),))
        for name, thing in things.items()
        if name not in driven
    ]
    names = [str(entry.command) for entry in entries]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise DuplicateName(
            f"{owner}: the command(s) {', '.join(twice)} come two times (an actuator of several "
            f"things gives <actuator>_cmd, a thing <thing>_cmd), declared at {site}",
            data={"owner": owner, "names": twice, "site": site},
        )
    return tuple(entries)


def _frame_order(
    entries: tuple[CommandEntry, ...], frames: dict[str, Joint | Mount]
) -> tuple[Joint | Mount, ...]:
    """The one order of the frames (ruling T9): for each command in order, the chain of each
    joint that it drives, root first; then each frame that is left, in the order of the walk."""
    order: dict[str, Joint | Mount] = {}
    for entry in entries:
        for thing in entry.things:
            if not isinstance(thing, Joint):
                continue
            chain: list[Joint | Mount] = []
            node: Joint | Mount | None = thing
            while node is not None:
                chain.append(node)
                node = node.parent
            for node in reversed(chain):
                order.setdefault(node.name, node)
    for name, frame in frames.items():
        order.setdefault(name, frame)
    return tuple(order.values())
