"""Axis, sign and unit conventions of hydrosandbox.

All code in the package uses these conventions. Units are SI.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Conventions:
    """The conventions that every part, frame and mesh obeys."""

    body_axes: str = "forward-starboard-down"
    """Body axes: +x forward, +y starboard, +z down."""
    world_axes: str = "north-east-down"
    """World axes: +x north, +y east, +z down."""
    angle_unit: str = "rad"
    """Unit of every angle. No field holds degrees."""
    joint_sign: str = "right-hand rule about the declared axis"
    """Sign of a joint angle."""
    height: str = "positive up, of the body origin above calm water"
    """Sign and datum of the craft height."""
    wave_elevation: str = "positive up"
    """Sign of the wave elevation."""
    quaternion: str = "scalar first"
    """Order of quaternion components: (w, x, y, z)."""
    part_coordinates: str = (
        "axes of the craft file at zero joint angles (body axes by default; the craft turns "
        "them to body axes); the frame of a part moves it and does not place it"
    )
    """Coordinates of each located part as the craft file writes it (`hs.Craft(axes=...)`). The
    parts that a craft holds (`craft.part(name)`) are in body axes. `FrameTree.motion(frame,
    angles)` moves a point."""
    section_order: str = (
        "along the span from the first section to the last; section plane holds x and is normal "
        "to the lateral direction m; upper side = chord direction x m"
    )
    """Section order, section plane and upper side. The lateral direction `l` of a segment is
    the direction from one leading edge to the next with its x component removed; `m` of a
    section is `l` at an end section and the bisector of the two segments at a middle section
    (`hydrosandbox.definition.typed_shape`). A foil listed from port to starboard has its upper
    side up (-z)."""
    twist: str = (
        "in the section plane, right-hand about m through the leading edge; positive moves the "
        "trailing edge to the lower side"
    )
    """Plane, axis and sign of `Section.twist_rad`."""
    flap_sign: str = "right-hand about m; positive moves the trailing edge to the lower side"
    """Sign of a flap angle. `hydrosandbox.solver.layout` uses it for the hinge axis."""
    ring_winding: str = "[i, j] -> [i, j+1] -> [i+1, j+1] -> [i+1, j]: right-hand normal = normals"
    """Corner order of a vortex ring of `LatticeMesh` (i along the span, j along the chord) whose
    right-hand normal is `normals`. The katz1991 §12.3 order is the reverse."""
    gamma_sign: str = (
        "positive when the leading segment, right-hand in the katz1991 §12.3 order, gives lift "
        "toward the upper side of a part that moves forward"
    )
    """Sign of the circulation `gamma` of a ring. The circulation `gamma` of a ring is positive
    when its leading segment, by the right-hand rule in the order of `katz1991` §12.3
    (Eq. 12.16), gives lift toward the upper side of a part that moves forward. This is the
    opposite of the ring winding of `hs.LatticeMesh` (its docstring says so). The corners of
    `hydrosandbox.solver.layout.Layout` are in the katz1991 order."""


CONVENTIONS: Conventions = Conventions()
"""The one conventions record of the package. It is frozen."""
