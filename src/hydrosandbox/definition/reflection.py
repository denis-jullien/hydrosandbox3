"""The reflection rules: the sections of a mirrored part and the axis of a mirrored joint."""

from collections.abc import Sequence

from hydrosandbox.definition.parts import Section, Vec3
from hydrosandbox.errors import InvalidDefinition

__all__ = ["reflect", "reflected_axis"]


def reflect(sections: Sequence[Section]) -> tuple[Section, ...]:
    """The mirror image of the stations of a lifting part in the plane `y = 0`.

    Each leading edge gets `y -> -y`; the chord, the twist, the airfoil and `declared_at` do not
    change. The order is reversed: the upper side `c x m` of the image is the mirror image of
    the upper side, and a positive twist or flap moves the trailing edge toward the lower side,
    as on the part (`hydrosandbox.definition.parts`).

    No sections is refused: a part with a shape source (ruling W6) has no sections, and the
    reflection is for a typed part only (design 7.2).
    """
    if not sections:
        raise InvalidDefinition(
            "reflect: no sections; a part with a shape source has no sections, and the "
            "reflection is for a typed part only (a part with 2 or more sections)",
            data={"count": 0},
        )
    return tuple(Section((s.le_m[0], -s.le_m[1], s.le_m[2]), s.chord_m, s.airfoil, s.twist_rad,
                         declared_at=s.declared_at) for s in reversed(sections))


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
