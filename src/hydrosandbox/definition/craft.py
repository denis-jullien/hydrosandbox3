"""Craft: the parts of a craft, its body and its frame tree (design 7.1).

`hs.Craft(name, parts, *, body, axes=hs.Axes.BODY, actuators=(), frames=None)`:

- `parts` is a list or a tuple of parts, in the order of the craft file. The craft keeps this
  order: the order of `part_names()`, `lifting_parts()`, `controls()` and `signals()` is the
  order of the list.
- `body` is the rigid body (`hs.Body`). It is not a part.
- `axes` says in which axes the file is written. In this stage only the body axes
  (`hs.Axes.BODY`) are accepted: a craft file in other axes comes in a later task. The body
  axes change nothing: the craft keeps each part as it is given.
- `actuators` must be empty in this stage. Until a later task, the servos and the shafts are
  parts.
- `frames` is the frame tree (`FrameTree`); None gives the tree with only the body frame.

The craft checks its values at construction:

- each item of `parts` is a part, and no two parts have the same name; no part has the name of
  the body (`"body"`);
- each signal that a flap, a propeller or a revolute joint reads comes from a part of the craft,
  and each frame of a part is in the tree. One `UnknownKeys` error lists all of these faults.

After construction nothing changes: the attributes are read-only and the craft freezes its tree.
`craft.part(name)` gives a part by its name; `craft.part(name, hs.Foil)` also checks its kind,
and a type checker then knows the kind. `resolve` is the one place where a text becomes a handle.
"""

from __future__ import annotations

import difflib
from collections.abc import Sequence
from typing import cast, get_args, overload

from hydrosandbox._checks import check_name, check_type, owner_text, refused
from hydrosandbox._site import caller_site
from hydrosandbox.axes import Axes
from hydrosandbox.definition.frames import FrameTree
from hydrosandbox.definition.parts import (
    BODY_NAME,
    Body,
    Foil,
    HeightRadar,
    LiftingPart,
    Part,
    Pod,
    PointMass,
    Propeller,
    Servo,
    Shaft,
    Strut,
)
from hydrosandbox.errors import DuplicateName, UnknownKeys, nearest
from hydrosandbox.flight import flight
from hydrosandbox.handles import Control, Handle, Signal


class Craft:
    """A craft: a name, a list of parts, a body and a frame tree (module docstring).

    `declared_at` is the declaration site: None takes the line of user code that makes the
    craft; a document gives the site that it holds.
    """

    __slots__ = (
        "_axes",
        "_body",
        "_controls",
        "_declared_at",
        "_frames",
        "_name",
        "_parts",
        "_signals",
    )

    def __init__(
        self,
        name: str,
        parts: Sequence[Part],
        *,
        body: Body,
        axes: Axes = Axes.BODY,
        actuators: Sequence[object] = (),
        frames: FrameTree | None = None,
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
        given_axes = _body_axes(owner, axes, site)
        _no_actuators(owner, actuators, site)
        tree = FrameTree() if frames is None else frames
        check_type(owner, "frames", tree, FrameTree, site)
        signals = _produced(items)
        _wiring(owner, items, signals, tree, site)
        tree.freeze()
        self._name: str = name
        self._parts: tuple[Part, ...] = items
        self._body: Body = body
        self._axes: Axes = given_axes
        self._frames: FrameTree = tree
        self._declared_at: str = site
        self._signals: tuple[Signal, ...] = signals
        self._controls: tuple[Control, ...] = tuple(
            part.command for part in items if isinstance(part, Servo | Shaft)
        )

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
        """The axes of the craft file: `hs.Axes.BODY` in this stage."""
        return self._axes

    @property
    def frames(self) -> FrameTree:
        """The frame tree. It is frozen."""
        return self._frames

    @property
    def declared_at(self) -> str:
        """The declaration site: the line of user code that made the craft, or the site that its
        document holds."""
        return self._declared_at

    @property
    def id(self) -> str:
        """The identity of the craft document: 16 hex digits (`hydrosandbox.project.document`)."""
        # Imported here: the document module imports this module.
        from hydrosandbox.project.document import identity, to_document

        return identity(to_document(self))

    def part_names(self) -> tuple[str, ...]:
        """The part names, in the order of the parts."""
        return tuple(part.name for part in self._parts)

    def controls(self) -> tuple[Control, ...]:
        """The controls of the servos and shafts, in the order of the parts."""
        return self._controls

    def signals(self) -> tuple[Signal, ...]:
        """The signals that the parts produce, in the order of the parts."""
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
        A name that is not a part: `UnknownKeys`, with the nearest names."""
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
                "nearest": nearest(text, known),
                "close": near,
                "known": list(known),
                "site": self._declared_at,
            },
        )


# Checks


_PART_TYPES: tuple[type, ...] = get_args(Part)
_LOCATED = Foil | Strut | Pod | Propeller | PointMass | HeightRadar
"""The parts that attach to a frame."""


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


def _body_axes(owner: str, axes: object, site: str) -> Axes:
    """`axes`. Refuse axes that are not an `hs.Axes`, and axes that are not the body axes: a
    craft file in other axes comes in a later task."""
    if not isinstance(axes, Axes):
        raise refused(
            owner, f"axes is {type(axes).__name__}, give hs.Axes", site, field="axes"
        )
    if axes != Axes.BODY:
        raise refused(
            owner,
            f"axes={tuple(axes)!r}: this version takes a craft file in body axes only "
            f"({tuple(Axes.BODY)!r}); a craft file in other axes comes in a later task",
            site,
            field="axes",
        )
    return axes


def _no_actuators(owner: str, actuators: object, site: str) -> None:
    """Refuse actuators: in this stage the servos and the shafts are parts."""
    if not isinstance(actuators, list | tuple) or actuators:
        raise refused(
            owner,
            f"actuators={actuators!r}: give no actuator in this version; the servos and the "
            "shafts are parts until a later task",
            site,
            field="actuators",
        )


def _produced(items: tuple[Part, ...]) -> tuple[Signal, ...]:
    signals: list[Signal] = []
    for part in items:
        if isinstance(part, Servo):
            signals += [part.angle, part.rate]
        elif isinstance(part, Shaft):
            signals.append(part.speed)
    return tuple(signals)


def _wiring(
    owner: str, items: tuple[Part, ...], signals: tuple[Signal, ...], tree: FrameTree, site: str
) -> None:
    """Raise one `UnknownKeys` that lists each signal read and not produced, and each frame of a
    part that is not in the tree."""
    signal_texts = tuple(str(signal) for signal in signals)
    frames = tree.frames()
    frame_texts = tuple(str(frame) for frame in frames)
    faults: list[tuple[str, tuple[str, ...], str]] = []  # key, known keys of its kind, site
    for part in items:
        if isinstance(part, Foil):
            for flap in part.flaps:
                if flap.angle not in signals:
                    faults.append((str(flap.angle), signal_texts, flap.declared_at))
        if isinstance(part, Propeller) and part.shaft_speed not in signals:
            faults.append((str(part.shaft_speed), signal_texts, part.declared_at))
        if isinstance(part, _LOCATED) and part.frame not in frames:
            faults.append((str(part.frame), frame_texts, part.declared_at))
    for frame in frames:
        angle = tree.joint_signal(frame)
        if angle is not None and angle not in signals:
            faults.append((str(angle), signal_texts, str(tree.declared_at(frame))))
    if not faults:
        return
    unknown = [key for key, _, _ in faults]
    near = [nearest(key, known) for key, known, _ in faults]
    sites = [where for _, _, where in faults]
    lines = [
        f"  {key}{f'; did you mean {hint}?' if hint is not None else ''} (declared at {where})"
        for key, hint, where in zip(unknown, near, sites, strict=True)
    ]
    raise UnknownKeys(
        f"{owner}: {len(faults)} unknown key(s) (a signal that no part produces, or a frame "
        f"not in the tree), declared at {site}:\n" + "\n".join(lines),
        data={
            "owner": owner,
            "unknown": unknown,
            "nearest": near,
            "sites": sites,
            "signals": list(signal_texts),
            "frames": list(frame_texts),
            "site": site,
        },
    )
