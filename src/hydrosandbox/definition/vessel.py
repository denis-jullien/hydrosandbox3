"""Vessel: the parts of a craft and its frame tree.

The parts are a NamedTuple, so that a type checker knows `vessel.parts.foil`. The vessel checks
them at construction:

- each item is a part, and no two parts have the same name;
- there is one `RigidBody`;
- the flaps of one foil share one `hinge_x_over_c` and do not overlap in `eta`;
- each signal that a flap, a propeller or a revolute joint reads comes from a part of the
  vessel, and each frame of a part is in the tree. One `UnknownKeys` error lists all of these
  faults.

After construction nothing changes: the attributes are read-only and the vessel freezes its tree.
`resolve` is the one place where a text becomes a handle.
"""

from __future__ import annotations

from itertools import pairwise
from typing import Any, get_args

from hydrosandbox._site import caller_site
from hydrosandbox.definition._checks import (
    _name,  # pyright: ignore[reportPrivateUsage]
    _of_type,  # pyright: ignore[reportPrivateUsage]
    _owner,  # pyright: ignore[reportPrivateUsage]
    _refused,  # pyright: ignore[reportPrivateUsage]
)
from hydrosandbox.definition.frames import FrameTree
from hydrosandbox.definition.parts import (
    Foil,
    HeightRadar,
    LiftingPart,
    Part,
    Pod,
    PointMass,
    Propeller,
    RigidBody,
    Servo,
    Shaft,
    Strut,
)
from hydrosandbox.errors import DuplicateName, UnknownKeys, nearest
from hydrosandbox.flight import flight
from hydrosandbox.handles import Control, Handle, Signal


class Vessel[P: tuple[Any, ...]]:
    """A craft: a name, a NamedTuple of parts and a frame tree.

    With `frames` None, the vessel has only the body frame. The vessel freezes the tree when
    all checks pass.
    """

    __slots__ = (
        "_body",
        "_controls",
        "_declared_at",
        "_fields",
        "_frames",
        "_items",
        "_name",
        "_parts",
        "_signals",
    )

    def __init__(self, name: str, parts: P, *, frames: FrameTree | None = None) -> None:
        site = caller_site()
        _name("vessel", name, site)
        owner = _owner("vessel", name)
        fields = _named_fields(owner, parts, site)
        items = _parts(owner, fields, parts, site)
        _unique(owner, fields, items, site)
        body = _one_body(owner, items, site)
        tree = FrameTree() if frames is None else frames
        _of_type(owner, "frames", tree, FrameTree, site)
        for part in items:
            if isinstance(part, Foil):
                _flaps(part)
        signals = _produced(items)
        _wiring(owner, items, signals, tree, site)
        tree.freeze()
        self._name: str = name
        self._parts: P = parts
        self._frames: FrameTree = tree
        self._declared_at: str = site
        self._fields: tuple[str, ...] = fields
        self._items: tuple[Part, ...] = items
        self._body: RigidBody = body
        self._signals: tuple[Signal, ...] = signals
        self._controls: tuple[Control, ...] = tuple(
            part.command for part in items if isinstance(part, Servo | Shaft)
        )

    @property
    def name(self) -> str:
        """The vessel name."""
        return self._name

    @property
    def parts(self) -> P:
        """The parts, as the NamedTuple given at construction."""
        return self._parts

    @property
    def frames(self) -> FrameTree:
        """The frame tree. It is frozen."""
        return self._frames

    @property
    def declared_at(self) -> str:
        """The line of user code that made the vessel."""
        return self._declared_at

    @property
    def id(self) -> str:
        """The identity of the vessel document: 16 hex digits (`hydrosandbox.project.document`)."""
        # Imported here: the document module imports this module.
        from hydrosandbox.project.document import identity, to_document

        return identity(to_document(self))

    def part_names(self) -> tuple[str, ...]:
        """The part names, in field order."""
        return tuple(part.name for part in self._items)

    def fields(self) -> tuple[str, ...]:
        """The field names of the NamedTuple of parts."""
        return self._fields

    def controls(self) -> tuple[Control, ...]:
        """The controls of the servos and shafts, in field order."""
        return self._controls

    def signals(self) -> tuple[Signal, ...]:
        """The signals that the parts produce, in field order."""
        return self._signals

    def lifting_parts(self) -> tuple[LiftingPart, ...]:
        """The foils and struts, in field order."""
        return tuple(part for part in self._items if isinstance(part, Foil | Strut))

    def rigid_body(self) -> RigidBody:
        """The one rigid body."""
        return self._body

    def part(self, name: str) -> Part:
        """The part with the part name `name`."""
        for part in self._items:
            if part.name == name:
                return part
        raise self._unknown("part", name, self.part_names())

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
        return f"Vessel({self._name!r}, fields={self._fields})"

    def _unknown(self, kind: str, text: str, known: tuple[str, ...]) -> UnknownKeys:
        near = nearest(text, known)
        hint = f"; did you mean {near}?" if near is not None else ""
        owner = _owner("vessel", self._name)
        return UnknownKeys(
            f"{owner} has no {kind} {text}{hint} (vessel declared at {self._declared_at})",
            data={
                "owner": owner,
                "unknown": [text],
                "nearest": near,
                "known": list(known),
                "site": self._declared_at,
            },
        )


# Checks


_PART_TYPES: tuple[type, ...] = get_args(Part)
_LOCATED = Foil | Strut | Pod | Propeller | PointMass | HeightRadar
"""The parts that attach to a frame."""


def _named_fields(owner: str, parts: object, site: str) -> tuple[str, ...]:
    fields = getattr(type(parts), "_fields", None)
    if not isinstance(parts, tuple) or not isinstance(fields, tuple):
        raise TypeError(
            f"{owner}: parts is {type(parts).__name__}, give a NamedTuple of parts, "
            f"declared at {site}"
        )
    names: tuple[object, ...] = fields  # pyright: ignore[reportUnknownVariableType]
    return tuple(str(name) for name in names)


def _parts(
    owner: str, fields: tuple[str, ...], parts: tuple[Any, ...], site: str
) -> tuple[Part, ...]:
    items: list[Part] = []
    for field, item in zip(fields, parts, strict=True):
        if not isinstance(item, _PART_TYPES):
            kinds = ", ".join(kind.__name__ for kind in _PART_TYPES)
            raise _refused(
                owner,
                f"field {field} is {type(item).__name__}, give a part ({kinds})",
                site,
                field=field,
            )
        items.append(item)  # pyright: ignore[reportArgumentType]
    return tuple(items)


def _unique(owner: str, fields: tuple[str, ...], items: tuple[Part, ...], site: str) -> None:
    claims: dict[str, list[str]] = {}
    sites: dict[str, list[str]] = {}
    for field, part in zip(fields, items, strict=True):
        claims.setdefault(part.name, []).append(field)
        sites.setdefault(part.name, []).append(part.declared_at)
    names = {name: claim for name, claim in claims.items() if len(claim) > 1}
    if not names:
        return
    lines = (
        f"{len(claim)} parts claim the part name {name!r} (fields {', '.join(claim)}), "
        f"declared at {', '.join(sites[name])}"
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


def _one_body(owner: str, items: tuple[Part, ...], site: str) -> RigidBody:
    bodies = [part for part in items if isinstance(part, RigidBody)]
    if len(bodies) != 1:
        raise _refused(
            owner, f"{len(bodies)} RigidBody parts, give one RigidBody", site, count=len(bodies)
        )
    return bodies[0]


def _flaps(foil: Foil) -> None:
    owner = _owner("foil", foil.name)
    site = foil.declared_at
    hinges = list(dict.fromkeys(flap.hinge_x_over_c for flap in foil.flaps))
    if len(hinges) > 1:
        shown = ", ".join(f"{hinge:g}" for hinge in hinges)
        raise _refused(
            owner,
            f"the flaps have hinge_x_over_c {shown}; the flaps of a foil share one hinge_x_over_c",
            site,
            hinges=hinges,
        )
    ordered = sorted(foil.flaps, key=lambda flap: flap.eta_from)
    for first, second in pairwise(ordered):
        if second.eta_from < first.eta_to:
            raise _refused(
                owner,
                f"the flaps at eta ({first.eta_from:g}, {first.eta_to:g}) and "
                f"({second.eta_from:g}, {second.eta_to:g}) overlap",
                site,
                eta=[(first.eta_from, first.eta_to), (second.eta_from, second.eta_to)],
                flap_sites=[first.declared_at, second.declared_at],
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
