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


CONVENTIONS: Conventions = Conventions()
"""The one conventions record of the package. It is frozen."""
