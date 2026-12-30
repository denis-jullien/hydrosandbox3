"""One wrench type (design 6.9): a force and a moment about a point, in named axes.

A wrench is `hs.Wrench(force_n, moment_nm, about_m, axes)`:

- `force_n` (N) and `moment_nm` (N m), shape (3,) or (..., 3) for a batch (for example one row
  for each part or each step). The moment is about the point `about_m` (m), shape (3,) or a
  shape that broadcasts with the force.
- `axes`: the axes of the arrays, an `hs.Axes` (`hydrosandbox.axes`) or its three signed axis
  words `(forward, starboard, down)`. The wrench keeps an `hs.Axes`. `hs.Axes.BODY` is
  `("+x", "+y", "+z")`. Only a rotation is a set of axes: a reflection is refused, because a
  moment does not change as a vector under a reflection.

`about(point_m)` gives the same wrench about another point: the force stays and the moment is
`M - (p - a) x F` (the moment of a force at `r` is `r x F`: `fossen2011` Eq. 4.5, as in
`sim.statics`).
`of_force(force_n, at_m)` gives the wrench of a force at a point. `in_axes(axes)` turns the
three arrays by index and sign, never by a matrix product (a product turns -0.0 into 0.0). Two
wrenches add only in one set of axes and about one point.

The order of the operations is fixed: the sites of `sim/` that use this type give the same bits
as the inline expressions before it (`tests/baseline`). Do not change an expression here
without that check.

The sites of `sim/` use the fast path of the package (`Wrench._made`, `Wrench._at`,
`Wrench._moved`): float64 arrays that the package made, no check and no copy, so that a hot site
costs what its inline expression did. The public `of_force` and `about` use the same operations
and then make the wrench with its checks and its copies.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._cross import cross
from hydrosandbox._site import caller_site
from hydrosandbox.axes import Axes, axes_of, rotation, turn_of
from hydrosandbox.errors import InvalidDefinition

ORIGIN = np.zeros(3)
"""The body origin. Read-only."""
ORIGIN.flags.writeable = False


@dataclass(frozen=True, eq=False, init=False)
class Wrench:
    """A force `force_n` and a moment `moment_nm` about the point `about_m`, in the axes `axes`
    (module docstring). The arrays are read-only float64 copies: a later change of an array of
    the caller does not change the wrench. `about_m` must broadcast to the shape of the force.

    - `about(point_m)`: the same wrench about another point.
    - `in_axes(axes)`: the same wrench in other axes.
    - `of_force(force_n, at_m, *, about_m=None, axes=hs.Axes.BODY)` (class method, public):
      the wrench of a force at a point.
    - `as_array()` (public): the force and the moment in one array (6,) or (..., 6).
    - `a + b`: the sum of two wrenches in one set of axes about one point.
    """

    force_n: NDArray[np.float64]
    moment_nm: NDArray[np.float64]
    about_m: NDArray[np.float64]
    axes: Axes

    def __init__(
        self, force_n: ArrayLike, moment_nm: ArrayLike, about_m: ArrayLike,
        axes: Sequence[str] = Axes.BODY,
    ) -> None:
        force = _read_only(force_n)
        moment = _read_only(moment_nm)
        about = _read_only(about_m)
        if (force.shape != moment.shape or force.shape[-1:] != (3,) or about.shape[-1:] != (3,)
                or not _broadcasts_to(about.shape, force.shape)):
            raise InvalidDefinition(
                f"wrench: the shape of force_n {force.shape}, moment_nm {moment.shape} and "
                f"about_m {about.shape} must be (..., 3), with one shape for the force and the "
                f"moment and an about_m that broadcasts to it; made at {caller_site()}",
                data={"force_n": list(force.shape), "moment_nm": list(moment.shape),
                      "about_m": list(about.shape)},
            )
        object.__setattr__(self, "force_n", force)
        object.__setattr__(self, "moment_nm", moment)
        object.__setattr__(self, "about_m", about)
        # The error of axes that are not a rotation names the site of the call.
        words = axes if isinstance(axes, Axes) else axes_of(axes)
        object.__setattr__(self, "axes", words)

    @classmethod
    def _made(
        cls, force_n: NDArray[np.float64], moment_nm: NDArray[np.float64],
        about_m: NDArray[np.float64], axes: Axes = Axes.BODY,
    ) -> Wrench:
        """Inside the package only: the wrench of float64 arrays that the package made, with no
        check and no copy (the arrays stay as they are, also writeable). The caller does not
        change the arrays after this call and gives the wrench to no user."""
        made = object.__new__(cls)
        fields = made.__dict__  # a frozen dataclass: the fields go in its dict directly
        fields["force_n"] = force_n
        fields["moment_nm"] = moment_nm
        fields["about_m"] = about_m
        fields["axes"] = axes
        return made

    @classmethod
    def _at(
        cls, force_n: ArrayLike, at_m: ArrayLike, about_m: ArrayLike | None = None,
    ) -> Wrench:
        """Inside the package only: `of_force` in body axes, with the same operations, made
        with `_made` (no check and no copy)."""
        force = np.asarray(force_n, dtype=np.float64)
        at = np.asarray(at_m, dtype=np.float64)
        if about_m is None:
            return cls._made(force, cross(at, force), ORIGIN)
        about = np.asarray(about_m, dtype=np.float64)
        return cls._made(force, cross(at - about, force), about)

    def _moved(self, point_m: ArrayLike) -> Wrench:
        """Inside the package only: `about`, with the same operations, made with `_made` (no
        check and no copy)."""
        point = np.asarray(point_m, dtype=np.float64)
        moment = self.moment_nm - cross(point - self.about_m, self.force_n)
        return Wrench._made(self.force_n, moment, point, self.axes)

    @classmethod
    def of_force(
        cls, force_n: ArrayLike, at_m: ArrayLike, *, about_m: ArrayLike | None = None,
        axes: Sequence[str] = Axes.BODY,
    ) -> Wrench:
        """The wrench of the force `force_n` at the point `at_m`. With no `about_m`: about the
        origin of `axes`, the moment `at_m x force_n`. Else about `about_m`, the moment
        `(at_m - about_m) x force_n`."""
        made = cls._at(force_n, at_m, about_m)
        return cls(made.force_n, made.moment_nm, made.about_m, axes)

    def about(self, point_m: ArrayLike) -> Wrench:
        """The same wrench about `point_m` (in the axes of the wrench): the force stays, the
        moment is `moment_nm - (point_m - about_m) x force_n`."""
        moved = self._moved(point_m)
        return Wrench(moved.force_n, moved.moment_nm, moved.about_m, self.axes)

    def in_axes(self, axes: Sequence[str]) -> Wrench:
        """The same wrench in the axes `axes`: each array turned by index and sign. The same
        axes give this wrench back."""
        target = tuple(axes)
        if target == self.axes:
            return self
        turn = rotation(target, "turned")  # the error of axes that are not a rotation first
        source = turn_of(self.axes)
        arrays = [self.force_n, self.moment_nm, self.about_m]
        if self.axes != Axes.BODY:
            arrays = [_to_body(array, source) for array in arrays]
        if target != Axes.BODY:
            arrays = [_from_body(array, turn) for array in arrays]
        return Wrench(arrays[0], arrays[1], arrays[2], target)

    def as_array(self) -> NDArray[np.float64]:
        """The force and the moment in one array, shape (6,) or (..., 6): a new array."""
        return np.concatenate((self.force_n, self.moment_nm), axis=-1)

    def __add__(self, other: Wrench) -> Wrench:
        """The sum of two wrenches in one set of axes about one point. Another set of axes or
        another point: `InvalidDefinition`."""
        if not isinstance(other, Wrench):
            return NotImplemented
        if other.axes != self.axes:
            raise InvalidDefinition(
                f"wrench: cannot add a wrench in the axes {other.axes} to a wrench in the axes "
                f"{self.axes}; turn one with in_axes first; added at {caller_site()}",
                data={"axes": [list(self.axes), list(other.axes)]},
            )
        if not _same_point(self.about_m, other.about_m):
            raise InvalidDefinition(
                f"wrench: cannot add a wrench about {other.about_m.tolist()} to a wrench about "
                f"{self.about_m.tolist()}; move one with about first; added at {caller_site()}",
                data={"about_m": [self.about_m.tolist(), other.about_m.tolist()]},
            )
        return Wrench(
            self.force_n + other.force_n, self.moment_nm + other.moment_nm, self.about_m,
            self.axes,
        )


def _read_only(values: ArrayLike) -> NDArray[np.float64]:
    """A read-only float64 copy of `values` (the values and the bits stay, also -0.0). The
    array of the caller stays writeable, and a later change of it does not change the copy."""
    array = np.array(values, dtype=np.float64)
    array.setflags(write=False)
    return array


def _broadcasts_to(shape: tuple[int, ...], target: tuple[int, ...]) -> bool:
    """True if an array of `shape` broadcasts to `target` with no change of `target`."""
    try:
        return np.broadcast_shapes(shape, target) == target
    except ValueError:
        return False


def _same_point(a: NDArray[np.float64], b: NDArray[np.float64]) -> bool:
    """True if the points `a` and `b` are equal after a broadcast (a (3,) point and a (K, 3)
    batch with the same row in each row are the same point). Shapes that do not broadcast are
    not the same point."""
    try:
        shape = np.broadcast_shapes(a.shape, b.shape)
    except ValueError:
        return False
    return bool(np.array_equal(np.broadcast_to(a, shape), np.broadcast_to(b, shape)))


def _from_body(values: NDArray[np.float64], turn: tuple[tuple[int, bool], ...]
               ) -> NDArray[np.float64]:
    """`values` (..., 3) in body axes, in the axes of `turn`: component `j` of axis `i` is the
    body component `i`, with its sign."""
    out = np.empty_like(values)
    for i, (j, negative) in enumerate(turn):
        out[..., j] = -values[..., i] if negative else values[..., i]
    return out


def _to_body(values: NDArray[np.float64], turn: tuple[tuple[int, bool], ...]
             ) -> NDArray[np.float64]:
    """`values` (..., 3) in the axes of `turn`, in body axes (the inverse of `_from_body`)."""
    out = np.empty_like(values)
    for i, (j, negative) in enumerate(turn):
        out[..., i] = -values[..., j] if negative else values[..., j]
    return out
