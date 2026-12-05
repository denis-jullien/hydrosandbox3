"""Axes: a set of axes as three signed axis words (design 7.1).

`hs.Axes(forward, starboard, down)` says which axis of a set of axes is each body axis: word `i`
names the axis of these axes that is body axis `i`. The words are `"+x"`,
`"-x"`, `"+y"`, `"-y"`, `"+z"` and `"-z"`. `hs.Axes.BODY` is `("+x", "+y", "+z")`: the body axes,
+x forward, +y starboard, +z down.

On a placement (`hs.Placement.axes`) the reference axes are the axes of the CRAFT FILE, not the
body axes (ruling X11 of stage 3): slot `i` (`forward`, `starboard`, `down`) names the signed
axis of the outside file that is axis `i` (x, y, z) of the craft file. The slot names tell a body
direction only when the craft file is in body axes. For a craft (`hs.Craft(axes=...)`) the slots
are the body axes.

Only a rotation is a set of axes: three words that use each axis one time, with an even count
of swaps and minus signs (determinant +1). A reflection is refused: a moment does not change as
a vector under a reflection, and a craft file in mirror axes would turn the craft inside out.

A turn by a set of axes is done by index and sign, never by a matrix product (a product turns
-0.0 into 0.0): `turn_of` gives the index and the sign of each body axis.

This is the one rotation check of the package: the axes of a craft file (`hs.Craft`) and the
axes of an outside file (`hs.Placement`, `hydrosandbox.placement`) are both `hs.Axes`.

The mark of a turn. A turn to body axes writes the fixed text `TURNED_MARK` after the
declaration site of each object that it makes (`marked`; `has_mark` reads it). An object with
the mark is in body axes already: a second turn of it is refused. The turn of a craft
(`hydrosandbox.definition.axes`) and the turn of a placement (`hs.Placement.turned`) use the
same mark.

`site_line(site, file)` gives the line of a file in a declaration site, with each mark removed.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Iterable
from typing import ClassVar, Final, Self, cast

from hydrosandbox._site import caller_site
from hydrosandbox.errors import InvalidDefinition

AXIS_WORDS = ("+x", "-x", "+y", "-y", "+z", "-z")
"""The signed axis words of a set of axes."""

TURNED_MARK: Final = ", turned to body axes"
"""The text that a turn to body axes writes after the declaration site of each object that it
makes (module docstring). It reads well in an error that gives the site."""


def marked(site: str) -> str:
    """`site` with `TURNED_MARK` after it, one time: a site that has the mark stays."""
    return site if TURNED_MARK in site else site + TURNED_MARK


def has_mark(site: object) -> bool:
    """True when the declaration site `site` carries `TURNED_MARK`."""
    return isinstance(site, str) and TURNED_MARK in site


REFLECTED_MARK: Final = ", reflected about y = 0 of its file"
"""The text that `hs.reflected` writes after the declaration site of the part, and of each joint
and mount, that it makes (`hydrosandbox.definition.reflection`). The reflection is about the
plane y = 0 of the numbers of the craft file. That plane is the centre plane only when the file
has starboard along +y or -y, so a craft with other axes refuses an object with this mark. As
`TURNED_MARK`, it is in no identity and in no equality. A document does not hold it
(`without_reflected_mark`)."""


def without_reflected_mark(site: str) -> str:
    """`site` with no `REFLECTED_MARK` (the site that a document holds)."""
    return site.replace(REFLECTED_MARK, "")


def site_line(site: str, file: str | os.PathLike[str]) -> int | None:
    """The line of `file` in the declaration site `site` (`path:line`), or None.

    Each mark is removed first (`TURNED_MARK`, `REFLECTED_MARK`, in any order). The text after
    the last `:` is the line: a whole number of 1 or more. The path before it must be `file`:
    the two paths are compared after the links are followed (`os.path.realpath`). A site of
    another file, a site with no line (`"<unknown>"`, `"hs new-reference"`) and a line that is
    not a number give None."""
    text = site.replace(TURNED_MARK, "").replace(REFLECTED_MARK, "")
    path, colon, line = text.rpartition(":")
    if not colon or not path or not (line.isascii() and line.isdigit()) or int(line) < 1:
        return None
    if os.path.realpath(path) != os.path.realpath(os.fspath(file)):
        return None
    return int(line)


class Axes(tuple[str, str, str]):
    """A set of axes: the three signed axis words `(forward, starboard, down)` (module
    docstring). It is a frozen tuple of three texts, equal to the plain tuple of its words. A set
    of axes that is not a rotation is refused (`InvalidDefinition`, with the site of the call).

    The slots say which axis of these axes is each axis of the reference axes: the body axes for
    a craft, the axes of the craft file for a placement (`hs.Placement.axes`; module docstring).
    So on a placement `forward`, `starboard` and `down` are the x, y and z of the craft file.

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
        """The axis of these axes that is body x (forward); on a placement, the axis that is
        x of the craft file (class docstring)."""
        return self[0]

    @property
    def starboard(self) -> str:
        """The axis of these axes that is body y (starboard); on a placement, the axis that is
        y of the craft file (class docstring)."""
        return self[1]

    @property
    def down(self) -> str:
        """The axis of these axes that is body z (down); on a placement, the axis that is
        z of the craft file (class docstring)."""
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
