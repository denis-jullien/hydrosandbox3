"""The reflection rules: the sections of a mirrored part, the axis of a mirrored joint, and the
reflection of a typed part (`hs.reflected`, design 7.2).

A reflection is about a plane y = constant of the numbers that it gets: the axes of the craft
file. The plane must be the plane of symmetry of the craft. `hs.reflected(part, *, name,
plane_y_m=0.0)` takes the y of the plane in the file: 0 when the file has its origin on the centre
plane; else the y of that plane (the kitefoil file: 0.088 m). A plane y = constant is a plane of
symmetry only when the file has starboard along +y or -y (the body axes; a CAD model with y to
port). For a file with starboard along x or z, `reflected` gives no mirror of the boat: write the
other side.
`reflected` writes `REFLECTED_MARK` (`hydrosandbox.axes`) after the site of the part, the joints
and the mounts that it makes, and `hs.Craft` refuses them when its axes have starboard along x or
z.
"""

from collections.abc import Sequence
from typing import overload

from hydrosandbox._checks import check_name, check_real, owner_text, refused
from hydrosandbox._site import caller_site
from hydrosandbox.axes import REFLECTED_MARK, has_mark, marked
from hydrosandbox.definition.parts import (
    END_NAMES,
    Flap,
    Foil,
    Joint,
    Mount,
    MovingPanel,
    Pod,
    Section,
    Strut,
    Vec3,
)
from hydrosandbox.errors import InvalidDefinition

__all__ = ["reflect", "reflected", "reflected_axis"]


def _mirrored_y(y: float, plane_y_m: float) -> float:
    """The mirror of `y` in the plane y = `plane_y_m`: `2 plane_y_m - y`; for the plane 0, `-y`
    (so a 0 gives -0.0, and a mirror in the plane 0 has the bits of a change of sign)."""
    return -y if plane_y_m == 0.0 else 2.0 * plane_y_m - y


def reflect(sections: Sequence[Section], plane_y_m: float = 0.0) -> tuple[Section, ...]:
    """The mirror image of the stations of a lifting part in the plane `y = plane_y_m`.

    Each leading edge gets `y -> 2 plane_y_m - y` (with the plane 0, `-y`); the chord, the
    twist, the airfoil and `declared_at` do not change. The order is reversed: the upper side
    `c x m` of the image is the mirror image of the upper side, and a positive twist or flap
    moves the trailing edge toward the lower side, as on the part
    (`hydrosandbox.definition.parts`).

    No sections is refused: a part with a shape source (ruling W6) has no sections, and the
    reflection is for a typed part only (design 7.2).
    """
    if not sections:
        raise InvalidDefinition(
            "reflect: no sections; a part with a shape source has no sections, and the "
            "reflection is for a typed part only (a part with 2 or more sections)",
            data={"count": 0},
        )
    return tuple(Section((s.le_m[0], _mirrored_y(s.le_m[1], plane_y_m), s.le_m[2]), s.chord_m,
                         s.airfoil, s.twist_rad, declared_at=s.declared_at)
                 for s in reversed(sections))


def reflected_axis(axis: Vec3, antisymmetric: bool) -> Vec3:
    """The axis of a joint of the reflected copy (ruling V21).

    `antisymmetric=False`: `(-ax, ay, -az)`, equal commands give mirror-image motions. Two
    rake joints (axis y) both lift the nose; two rudders (axis z) turn in opposite directions
    (both toe in or both toe out).

    `antisymmetric=True`: `(ax, -ay, az)`, equal commands give the opposite of the mirror image.
    Two rudders (axis z) both turn the craft the same way. Two rake joints (axis y) would pitch
    in opposite directions: it is not for a rake or an elevator joint.

    The hinge line is the mirror image in both cases; only its direction differs (the sign flag
    `SgnDup` of AVL).
    """
    ax, ay, az = axis
    return (ax, -ay, az) if antisymmetric else (-ax, ay, -az)


@overload
def reflected(part: Foil, *, name: str, plane_y_m: float = 0.0) -> Foil: ...
@overload
def reflected(part: Strut, *, name: str, plane_y_m: float = 0.0) -> Strut: ...
def reflected(part: Foil | Strut, *, name: str, plane_y_m: float = 0.0) -> Foil | Strut:
    """The reflection of the typed part `part` about the plane y = `plane_y_m` of the axes of
    the craft file, with the name `name` (design 7.2).

    The plane must be the plane of symmetry of the craft: `plane_y_m` is its y in the file (0
    when the origin of the file is on the centre plane; the kitefoil file: 0.088 m). The numbers
    of a part are in the axes of the craft file, so the reflection takes each y of the file to
    `2 plane_y_m - y` (with the plane 0, `-y`). For a file with starboard along +y
    or -y (the body axes; `hs.Axes("+x", "-y", "-z")`) a plane y = constant is normal to the
    starboard axis, and with the plane 0 a reflection in the file followed by the turn of the
    craft is the turn followed by a reflection about body y = 0 (the sign of a zero can differ).
    For a file with starboard along x or z it is NOT a plane of symmetry: a craft with such axes
    refuses the reflected part, joints and mounts (the mark below).

    The reflected part holds:

    - `sections`: `reflect(part.sections, plane_y_m)`: the reverse order, y mirrored, the chord,
      the twist
      and the airfoil kept. So the first end of the reflection is the mirror of the last end of
      the part.
    - `flaps`: each flap in the same order, with a new name, its hinge and its travel kept, and
      its `eta` `(a, b)` mirrored to `(1.0 - b, 1.0 - a)`. A flap on `(0.0, 1.0)` keeps exact
      ends. A second reflection gives `1.0 - (1.0 - a)`: that is `a` for `a` in [0.5, 1] and
      for some other values (0.0, 0.25, 0.4), not for each value (0.1 gives
      0.09999999999999998).
    - `panels`: each moving panel in the same order, with a new name, its pivot and its travel
      kept, and its `sections` `(i, j)` mirrored to `(n - 1 - j, n - 1 - i)` for a part of `n`
      sections (the reverse order of the sections). A second reflection gives `(i, j)` again.
    - `on`: each joint and each mount of the chain of `on` (the frame of the part and its
      parents) reflected, with a new name: the place `at_m` with y mirrored; the axis of a joint
      by `reflected_axis(axis, False)` (equal commands give mirror-image motions: two rake
      joints both lift the nose, two yaw joints turn in opposite directions); the travel kept.
      A mount with a rotation is refused: there is no reflection rule for it. For two rudders
      that turn the craft the same way on one command, give that joint yourself
      (`dataclasses.replace(image, on=...)` with `reflected_axis(axis, True)`).
    - `ends_on`: the ends swapped (`"first"` is the old `"last"`), each end on the same part
      object. That is correct for a part on the centre plane (a front foil that two struts
      stand on). An end on a side part must stand on the part of the other side: give it with
      `dataclasses.replace(image, ends_on={...})`.
    - `end_gap_m`: the ends swapped as for `ends_on`, each length kept (a length does not
      mirror). `faired_ends` of a strut: the ends swapped.

    The names. `name` is the name of the reflected part: give it (the design gives no rule for
    a default name), and it must not be the name of `part`. The name of each flap, of each
    moving panel, and of each joint and mount of the chain, must be the name of `part` or start
    with the name of `part` and `_`; the reflection puts `name` in its place
    (`"elevator_stbd_flap"` of the part `"elevator_stbd"` becomes `"elevator_port_flap"` with
    `name="elevator_port"`; the flap `"wing_flap"` of the part `"w"` is refused). Another name is
    refused, with a way around it: reflect the part with `flaps=()`, `panels=()` or `on=None`
    (`dataclasses.replace`) and give the flaps, the panels or the joint yourself. So a joint
    that two parts share is reflected through the part that it is named after; the other part
    takes that reflected joint by `dataclasses.replace(image, on=...)`.

    The declaration site of each new part, flap, moving panel, joint and mount is the line that
    calls `reflected`. The site of the part, of each joint and of each mount has the mark of the
    reflection after it (`hydrosandbox.axes.REFLECTED_MARK`): `hs.Craft` refuses an object with
    this mark when the starboard axis of its `axes` is not `"+y"` or `"-y"`. The mark is in no
    identity, in no equality and in no document. The site also gets the mark of the turn
    (`hydrosandbox.axes.TURNED_MARK`) when the object that it reflects has the mark. So the
    reflection of `craft.part(name)` of a craft in other axes is in body axes, and a craft in
    other axes refuses it, as it refuses the part.

    Refused: a part that is not a `Foil` or a `Strut`; a `Foil` or a `Strut` with a shape source
    (a `.foil` file is not symmetric by rule, and a solid is cut from its file: place the other
    side from its file); a `Pod` (no reflection rule: write the pod of the other side).
    """
    site = caller_site()
    if isinstance(part, Pod):
        raise refused(
            owner_text("pod", part.name),
            "no reflection rule for a pod; write the pod of the other side, hs.Pod(name, "
            "nose_m=(x, -y, z), stations=...)",
            site,
            field="part",
        )
    if not isinstance(part, Foil | Strut):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise refused(
            "reflected",
            f"the part is a {type(part).__name__}; give a typed hs.Foil or hs.Strut (a part "
            "with sections)",
            site,
            field="part",
        )
    kind = "foil" if isinstance(part, Foil) else "strut"
    owner = owner_text(kind, part.name)
    if part.source is not None:
        raise refused(
            owner,
            f"the part has a shape source ({part.source.kind!r}), not sections: a .foil file "
            "is not symmetric by rule and a solid is cut from its file; place the other side "
            "from its file (the reflected element of the .foil file, or the solid of the other "
            "side)",
            site,
            field="source",
        )
    check_name(kind, name, site)
    plane = check_real(owner, "plane_y_m", plane_y_m, site)
    if name == part.name:
        raise refused(owner, f"name={name!r} is the name of the part; give a new name", site,
                      field="name")
    new: str = name

    made_at = site + REFLECTED_MARK

    def new_site(old: str) -> str:
        return marked(made_at) if has_mark(old) else made_at

    def renamed(what: str, old: str, route: str) -> str:
        if not (old == part.name or old.startswith(part.name + "_")):
            raise refused(
                owner,
                f"the {what} {old!r}: the reflection gives a new name only to a {what} whose "
                f"name is the part name {part.name!r} or starts with it and '_' (it puts "
                f"{new!r} in its place); give the {what} a name that starts with "
                f"{part.name + '_'!r}, or reflect dataclasses.replace(part, {route}) and give "
                f"the {what} of the reflection yourself",
                site,
                field="name",
                name=old,
            )
        return new + old[len(part.name):]

    def frame(item: Joint | Mount) -> Joint | Mount:
        parent = None if item.parent is None else frame(item.parent)
        x, y, z = item.at_m
        if isinstance(item, Joint):
            return Joint(
                renamed("joint", item.name, "on=None"), (x, _mirrored_y(y, plane), z),
                reflected_axis(item.axis, False), limits_rad=item.limits_rad, parent=parent,
                declared_at=new_site(item.declared_at),
            )
        if item.rotation is not None:
            raise refused(
                owner,
                f"the mount {item.name!r} has a rotation: no reflection rule for a turned "
                "mount; reflect dataclasses.replace(part, on=None) and give the mount of the "
                "reflection yourself",
                site,
                field="on",
                mount=item.name,
            )
        return Mount(renamed("mount", item.name, "on=None"), (x, _mirrored_y(y, plane), z),
                     parent=parent,
                     declared_at=new_site(item.declared_at))

    on = None if part.on is None else frame(part.on)
    ends_on = None
    if part.ends_on is not None:
        given = part.ends_on
        ends_on = {end: given[other]
                   for end, other in zip(END_NAMES, reversed(END_NAMES), strict=True)
                   if other in given}
    end_gap_m = None
    if part.end_gap_m is not None:
        lengths = dict(part.end_gap_m)
        end_gap_m = {end: lengths[other]
                     for end, other in zip(END_NAMES, reversed(END_NAMES), strict=True)
                     if other in lengths}
    sections = reflect(part.sections, plane)
    declared_at = new_site(part.declared_at)
    if isinstance(part, Strut):
        faired = tuple(end for end, other in zip(END_NAMES, reversed(END_NAMES), strict=True)
                       if other in part.faired_ends)
        return Strut(new, sections, on=on, ends_on=ends_on, end_gap_m=end_gap_m,
                     faired_ends=faired, declared_at=declared_at)
    flaps = tuple(_reflected_flap(flap, renamed("flap", flap.name, "flaps=()"), site)
                  for flap in part.flaps)
    last = len(part.sections) - 1
    panels = tuple(
        MovingPanel(renamed("panel", panel.name, "panels=()"), panel.pivot_x_over_c,
                    sections=(last - panel.sections[1], last - panel.sections[0]),
                    limits_rad=panel.limits_rad, declared_at=site)
        for panel in part.panels
    )
    return Foil(new, sections, flaps=flaps, panels=panels, on=on, ends_on=ends_on,
                end_gap_m=end_gap_m, declared_at=declared_at)


def _reflected_flap(flap: Flap, name: str, site: str) -> Flap:
    """`flap` with the name `name` and its `eta` `(a, b)` mirrored to `(1.0 - b, 1.0 - a)`; the
    hinge, the travel in radians and the lift effect kept. A typed foil refuses a flap with no
    hinge and a flap given by `span_m` or `elements`, so a flap of a typed foil has both."""
    assert flap.eta is not None and flap.hinge_x_over_c is not None  # a typed foil
    start, end = flap.eta
    return Flap(name, flap.hinge_x_over_c, limits_rad=flap.limits_rad,
                eta=(1.0 - end, 1.0 - start), lift_effect=flap.lift_effect,
                declared_at=site)
