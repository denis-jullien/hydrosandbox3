"""Axes: a set of axes as three signed axis words (design 7.1).

`hs.Axes(forward, starboard, down)` says which axis of a set of axes is each body axis: word `i`
names the axis of these axes that is body axis `i` (as `cad.AxesMap`). The words are `"+x"`,
`"-x"`, `"+y"`, `"-y"`, `"+z"` and `"-z"`. `hs.Axes.BODY` is `("+x", "+y", "+z")`: the body axes,
+x forward, +y starboard, +z down.

Only a rotation is a set of axes: three words that use each axis one time, with an even count
of swaps and minus signs (determinant +1). A reflection is refused: a moment does not change as
a vector under a reflection, and a craft file in mirror axes would turn the craft inside out.

A turn by a set of axes is done by index and sign, never by a matrix product (a product turns
-0.0 into 0.0): `turn_of` gives the index and the sign of each body axis.

The CAD module has its own rotation check for its axes map (`cad.session.rotation_problem`,
`AxesMap`). Stage 3 removes `AxesMap`; until then the two checks stay apart.
"""

from __future__ import annotations

import functools
from collections.abc import Iterable
from typing import ClassVar, Self, cast

from hydrosandbox._site import caller_site
from hydrosandbox.errors import InvalidDefinition

AXIS_WORDS = ("+x", "-x", "+y", "-y", "+z", "-z")
"""The signed axis words of a set of axes."""


class Axes(tuple[str, str, str]):
    """A set of axes: the three signed axis words `(forward, starboard, down)` (module
    docstring). It is a frozen tuple of three texts, equal to the plain tuple of its words. A set
    of axes that is not a rotation is refused (`InvalidDefinition`, with the site of the call).

    The check is in the constructor, and the class has no other way to make a set of axes (it is
    not a named tuple: the `_make` and `_replace` of a named tuple do not call `__new__`)."""

    __slots__ = ()

    BODY: ClassVar[Axes]
    """The body axes: `("+x", "+y", "+z")`."""

    def __new__(cls, forward: str, starboard: str, down: str) -> Self:
        words = (forward, starboard, down)
        rotation(words, "made")
        return cls._checked(words)

    @classmethod
    def _checked(cls, words: tuple[str, ...]) -> Self:
        """Inside the package only: the axes of `words` that `rotation` accepted, with no
        second check."""
        return cast(Self, tuple.__new__(cls, words))

    def __getnewargs__(self) -> tuple[str, str, str]:
        """The arguments of `__new__` for a copy or a pickle: the three words."""
        return (self[0], self[1], self[2])

    @property
    def forward(self) -> str:
        """The axis of these axes that is body x (forward)."""
        return self[0]

    @property
    def starboard(self) -> str:
        """The axis of these axes that is body y (starboard)."""
        return self[1]

    @property
    def down(self) -> str:
        """The axis of these axes that is body z (down)."""
        return self[2]

    def __repr__(self) -> str:
        return f"Axes(forward={self[0]!r}, starboard={self[1]!r}, down={self[2]!r})"


def axes_of(words: Iterable[str]) -> Axes:
    """The `Axes` of the three words of `words`, with the check of the constructor (a refusal
    is `InvalidDefinition` also for a count that is not 3)."""
    given = tuple(words)
    rotation(given, "made")
    return Axes._checked(given)


def rotation(axes: tuple[str, ...], verb: str) -> tuple[tuple[int, bool], ...]:
    """`turn_of(axes)`. A refusal names the site of the call (`caller_site`) after `verb`:
    `turn_of` is cached and cannot name it."""
    try:
        return turn_of(axes)
    except InvalidDefinition as error:
        site = caller_site()
        raise InvalidDefinition(
            f"{error.message}; {verb} at {site}", data={**error.data, "site": site}
        ) from None


@functools.cache
def turn_of(axes: tuple[str, ...]) -> tuple[tuple[int, bool], ...]:
    """For each body axis `i`: the index `j` of the axis of `axes` that it is, and true if the
    sign is minus. Refuse axes that are not three words of `AXIS_WORDS`, or that use an axis
    two times, or that are a reflection."""
    if len(axes) != 3:
        raise InvalidDefinition(
            f"axes {axes!r} must be three signed axis words (forward, starboard, down)",
            data={"axes": list(axes)},
        )
    wrong = [word for word in axes if word not in AXIS_WORDS]
    if wrong:
        raise InvalidDefinition(
            f"axes {axes!r}: {', '.join(map(repr, wrong))} is not one of "
            f"{', '.join(AXIS_WORDS)}",
            data={"axes": list(axes)},
        )
    turn = tuple(("xyz".index(word[1]), word[0] == "-") for word in axes)
    order = [index for index, _ in turn]
    if len(set(order)) != 3:
        raise InvalidDefinition(
            f"axes {axes!r} use an axis two times: not a rotation",
            data={"axes": list(axes)},
        )
    swaps = sum(1 for i in range(3) for k in range(i + 1, 3) if order[i] > order[k])
    minus = sum(1 for _, negative in turn if negative)
    if (swaps + minus) % 2 == 1:
        raise InvalidDefinition(
            f"axes {axes!r} are a reflection, not a rotation (determinant -1, give +1)",
            data={"axes": list(axes)},
        )
    return turn


Axes.BODY = Axes("+x", "+y", "+z")
