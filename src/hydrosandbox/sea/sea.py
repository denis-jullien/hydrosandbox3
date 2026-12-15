"""The sea: a table of regular waves (components) and the height and water velocity it gives.

One component is a regular wave with an amplitude, a frequency, a direction and a phase. The sea
is the sum of its components (linear sea). Sources of the formulas: walree1999 eq. 4.23 to 4.25
(height and velocity of a regular wave in deep water), and the dispersion relation k = w^2 / g
for deep water.

World axes: NED. `toward_rad` is where a component goes, from north, positive to the east. The
height is positive up. The velocity is NED, so a positive z-component goes down.
"""

from __future__ import annotations

import hashlib
import math
import operator
import struct
from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, SupportsIndex

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_positive, check_real, is_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.sea import synthesis
from hydrosandbox.sea.spectrum import G_MS2
from hydrosandbox.sea.systems import (
    Resolved,
    Swell,
    WindSea,
    check_from_deg,
    toward_from_deg,
)

if TYPE_CHECKING:
    from hydrosandbox.sea.report import SeaReport

_BLOCK = 4096  # most points in one block of the private evaluators
_ARRAY_NAMES = ("amplitude_m", "omega_rads", "toward_rad", "phase_rad")
_KEPT_HALF_BASES = 8  # most slope weights that one sea keeps (one per half base)


class _Wave(NamedTuple):
    """The constants of the components that each evaluation uses, kept per sea (read-only, (N,)):
    the wavenumber k = w^2 / g (deep water; walree1999 eq. 4.23 to 4.25) and the cosine and sine
    of the direction `toward_rad`."""

    k: NDArray[np.float64]
    cos_chi: NDArray[np.float64]
    sin_chi: NDArray[np.float64]


def _read_only(array: NDArray[np.float64]) -> NDArray[np.float64]:
    array.flags.writeable = False
    return array


def _check_seed(owner: str, seed: object, site: str) -> int:
    """`seed` as a plain int >= 0. A NumPy integer is taken (`operator.index`); a bool, a float
    and a text are refused."""
    number = -1
    if isinstance(seed, SupportsIndex) and not isinstance(seed, bool | np.bool_):
        try:
            number = operator.index(seed)
        except TypeError:  # an array has `__index__` and raises for each value that is not one int
            pass
    if number < 0:
        raise refused(owner, f"seed={seed!r} must be an int >= 0", site, field="seed")
    return number


def _check_factor(owner: str, factor: object, site: str) -> float:
    """`factor` as a finite float >= 0."""
    number = check_real(owner, "factor", factor, site)
    if number < 0.0:
        raise refused(owner, f"factor={number:g} must be >= 0", site, field="factor")
    return number


def _check_finite(owner: str, label: str, value: object, site: str) -> NDArray[np.float64]:
    try:
        array = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError):
        raise refused(owner, f"{label} must be real numbers", site, field=label) from None
    if not np.all(np.isfinite(array)):
        raise refused(owner, f"{label} must be finite", site, field=label)
    return array


def _table(owner: str, label: str, value: ArrayLike, site: str) -> NDArray[np.float64]:
    """`value` as a read-only fp64 array (N,). It must be 1-D, real and finite."""
    raw = np.asarray(value)
    if raw.dtype.kind not in "iuf":  # refuses text, bool, complex and object arrays
        raise refused(
            owner,
            f"{label} must be an array of real numbers (int or float), not {raw.dtype}",
            site,
            field=label,
        )
    array = np.array(raw, dtype=np.float64)
    if array.ndim != 1:
        raise refused(
            owner, f"{label} must be 1-D, it has {array.ndim} dimension(s)", site, field=label
        )
    if not np.all(np.isfinite(array)):
        raise refused(owner, f"{label} must be finite", site, field=label)
    array.flags.writeable = False
    return array


def _reduced(toward: NDArray[np.float64]) -> NDArray[np.float64]:
    """`toward` reduced to [0, 2 pi), read-only. A value already in the range does not change
    (`np.mod` is exact), so a second reduction changes no bit. A very small negative value gives
    2 pi after `np.mod`: it becomes 0. `-0.0` becomes `0.0`. Decision of Denis 2026-12-12."""
    two_pi = 2.0 * math.pi
    out = np.mod(toward, two_pi)
    out[out >= two_pi] = 0.0
    out += 0.0  # -0.0 + 0.0 is 0.0
    out.flags.writeable = False
    return out


@dataclass(frozen=True, eq=False)
class Sea:
    """The table of the components of a sea. `a == b` compares the digests.

    The digest is of the four arrays only. `depth_m`, `systems`, `seed`, `factor` and `note` are
    not in it. `systems` holds the systems that made the table (empty for a table that is not made
    from systems). `scaled()` keeps `systems` and `seed`: they are the recipe of the sea before
    the factor. `factor` is the product of the `scaled` factors and says that the table is
    scaled. `depth_m` is the water depth, or None. `note` is free text.

    The directions `toward_rad` of the components are reduced to [0, 2 pi) when the sea is made
    (each maker, `from_table` and `read`). So two tables that differ by 2 pi in a direction are
    one sea, with one digest. A shift that you compute in fp64 (`t + 2 pi`) can differ from it by
    one fp64 step, and then the digest differs. The phases are not reduced.

    The sea keeps the constants of its components after the first evaluation (`_wave`, and the
    slope weights of each half base). They are made from the four arrays with the same
    arithmetic as before, so a value does not change. They are not in the digest, and
    `scaled()` makes a new sea that keeps its own.
    """

    amplitude_m: NDArray[np.float64]
    omega_rads: NDArray[np.float64]
    toward_rad: NDArray[np.float64]
    phase_rad: NDArray[np.float64]
    systems: tuple[Resolved, ...] = ()
    seed: int | None = None
    factor: float = 1.0
    depth_m: float | None = None
    note: str = ""
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site, owner = self.declared_at, "Sea"
        put = object.__setattr__
        arrays = [
            _table(owner, name, getattr(self, name), site) for name in _ARRAY_NAMES
        ]
        lengths = {len(array) for array in arrays}
        if len(lengths) != 1:
            sizes = {name: len(array) for name, array in zip(_ARRAY_NAMES, arrays, strict=True)}
            raise refused(owner, f"the arrays must have one same length, not {sizes}", site)
        if lengths == {0}:
            raise refused(owner, "the sea needs at least one component", site)
        amplitude, omega = arrays[0], arrays[1]
        if np.any(amplitude < 0.0):
            raise refused(owner, "amplitude_m must be >= 0", site, field="amplitude_m")
        if np.any(omega <= 0.0):
            raise refused(owner, "omega_rads must be > 0", site, field="omega_rads")
        arrays[2] = _reduced(arrays[2])
        for name, array in zip(_ARRAY_NAMES, arrays, strict=True):
            put(self, name, array)
        put(self, "systems", tuple(self.systems))
        if self.seed is not None:
            put(self, "seed", _check_seed(owner, self.seed, site))
        put(self, "factor", _check_factor(owner, self.factor, site))
        if self.depth_m is not None:
            put(self, "depth_m", check_positive(owner, "depth_m", self.depth_m, site))
        if not isinstance(self.note, str):
            raise refused(owner, f"note={self.note!r} must be a text", site, field="note")

    # makers ----------------------------------------------------------------------------------

    @classmethod
    def regular(
        cls,
        *,
        height_m: float,
        period_s: float,
        from_deg: float,
        phase_rad: float = 0.0,
        depth_m: float | None = None,
    ) -> Sea:
        """One regular wave. The amplitude is height_m / 2. `from_deg` is the compass direction
        that the wave comes from."""
        site, owner = caller_site(), "Sea.regular"
        height = check_positive(owner, "height_m", height_m, site)
        period = check_positive(owner, "period_s", period_s, site)
        origin = check_from_deg(owner, from_deg, site)
        phase = check_real(owner, "phase_rad", phase_rad, site)
        return cls(
            np.array([0.5 * height]),
            np.array([2.0 * math.pi / period]),
            np.array([toward_from_deg(origin)]),
            np.array([phase]),
            depth_m=depth_m,
            declared_at=site,
        )

    @classmethod
    def of(
        cls,
        *systems: WindSea | Swell,
        seed: int,
        depth_m: float | None = None,
        note: str = "",
    ) -> Sea:
        """The sea of the given systems, in the given order, from one seed."""
        site, owner = caller_site(), "Sea.of"
        if not systems:
            raise refused(
                owner, "give at least one system (WindSea or Swell)", site, field="systems"
            )
        for system in systems:
            if not isinstance(system, WindSea | Swell):
                raise refused(
                    owner, f"{system!r} is not a WindSea or a Swell", site, field="systems"
                )
        seed = _check_seed(owner, seed, site)
        rng = np.random.Generator(np.random.PCG64(seed))
        resolved = tuple(system.resolved() for system in systems)
        parts = [synthesis.components(item, rng) for item in resolved]
        arrays = [np.concatenate([part[i] for part in parts]) for i in range(4)]
        return cls(
            *arrays,
            systems=resolved,
            seed=seed,
            depth_m=depth_m,
            note=note,
            declared_at=site,
        )

    @classmethod
    def jonswap(
        cls,
        *,
        significant_height_m: float,
        peak_period_s: float,
        from_deg: float,
        seed: int,
        depth_m: float | None = None,
        **system_fields: Any,
    ) -> Sea:
        """A wind sea of one JONSWAP system: `Sea.of(WindSea(...), seed=seed)`."""
        site = caller_site()
        system = WindSea(
            significant_height_m,
            peak_period_s,
            from_deg=from_deg,
            declared_at=site,
            **system_fields,
        )
        return cls.of(system, seed=seed, depth_m=depth_m)

    @classmethod
    def from_table(
        cls,
        amplitude_m: ArrayLike,
        omega_rads: ArrayLike,
        toward_rad: ArrayLike,
        phase_rad: ArrayLike,
        *,
        note: str = "",
        depth_m: float | None = None,
    ) -> Sea:
        """A sea from the four arrays of its components."""
        return cls(
            amplitude_m,  # type: ignore[arg-type]
            omega_rads,  # type: ignore[arg-type]
            toward_rad,  # type: ignore[arg-type]
            phase_rad,  # type: ignore[arg-type]
            note=note,
            depth_m=depth_m,
            declared_at=caller_site(),
        )

    # identity --------------------------------------------------------------------------------

    @property
    def digest(self) -> str:
        """16 hex digits of the SHA-256 of the four arrays as little-endian fp64, each after its
        length as `struct.pack("<q", n)`."""
        sha = hashlib.sha256()
        for name in _ARRAY_NAMES:
            array: NDArray[np.float64] = getattr(self, name)
            sha.update(struct.pack("<q", len(array)))
            sha.update(np.ascontiguousarray(array, dtype="<f8").tobytes())
        return sha.hexdigest()[:16]

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Sea):
            return NotImplemented
        return self.digest == other.digest

    def __hash__(self) -> int:
        return hash(self.digest)

    def __len__(self) -> int:
        return len(self.amplitude_m)

    def __repr__(self) -> str:
        return f"Sea(components={len(self)}, digest={self.digest!r})"

    @property
    def significant_height_m(self) -> float:
        """Hm0 = 4 sqrt(m0), with m0 = sum(a^2) / 2 over the components. Source: dnv2010 3.5.3
        (design 5.4)."""
        return float(4.0 * math.sqrt(float(np.sum(self.amplitude_m**2)) / 2.0))

    def scaled(self, factor: float) -> Sea:
        """The same sea with the amplitudes times `factor` (>= 0). `factor` multiplies."""
        site = caller_site()
        number = _check_factor("Sea.scaled", factor, site)
        return replace(
            self,
            amplitude_m=self.amplitude_m * number,
            factor=self.factor * number,
            declared_at=site,
        )

    # report and file -------------------------------------------------------------------------

    def describe(self) -> SeaReport:
        """The report of the sea: its numbers against the limits of its sources."""
        from hydrosandbox.sea import report

        return report.describe(self)

    def write(self, path: str | Path) -> None:
        """Write the table as a CSV file, after the report as `# ` lines.

        A relative path is from the folder of the calling file (the current folder when the
        caller has no file).
        """
        from hydrosandbox.sea import table_file

        table_file.write_table(self, path)

    @classmethod
    def read(cls, path: str | Path) -> Sea:
        """The sea of a table file. It has no systems and no seed; `note` is the file name.

        A relative path is from the folder of the calling file (the current folder when the
        caller has no file). A path with no file is refused with the resolved path.
        """
        from hydrosandbox.sea import table_file

        return table_file.read_table(path)

    # evaluation ------------------------------------------------------------------------------

    def _points(self, owner: str, points_ne: ArrayLike, site: str) -> NDArray[np.float64]:
        points = _check_finite(owner, "points_ne", points_ne, site)
        if points.shape == (2,):
            points = points[None, :]
        if points.ndim != 2 or points.shape[1] != 2:
            raise refused(
                owner,
                f"points_ne has shape {points.shape}, give (P, 2) in metres (north, east)",
                site,
                field="points_ne",
            )
        return points

    @cached_property
    def _wave(self) -> _Wave:
        """The kept constants of the components (`_Wave`). `_phase`, `_velocity`, the slope
        weights and `frame.rows` use them. Kept, so that a call does not compute them again
        (the time of each call: sensors design 10.2)."""
        return _Wave(
            _read_only(self.omega_rads**2 / G_MS2),
            _read_only(np.cos(self.toward_rad)),
            _read_only(np.sin(self.toward_rad)),
        )

    @cached_property
    def _slope_weights(self) -> dict[float, NDArray[np.float64]]:
        """The kept slope weights (N, 2) by half base (`_slope_weight`)."""
        return {}

    def _slope_weight(self, half_base_m: float) -> NDArray[np.float64]:
        """The weights (N, 2) of the slope of `height_and_slope` for the half base d (>= 0):
        `-a k_i` (d = 0) or `-a sin(k_i d) / d` (d > 0), with `k_i` the wavenumber times
        `cos chi` (north) or `sin chi` (east). Kept per half base (at most `_KEPT_HALF_BASES`,
        then the store starts again)."""
        kept = self._slope_weights
        weight = kept.get(half_base_m)
        if weight is None:
            wave = self._wave
            along = wave.k[:, None] * np.column_stack((wave.cos_chi, wave.sin_chi))  # (N, 2)
            if half_base_m > 0.0:
                along = np.sin(along * half_base_m) / half_base_m
            weight = _read_only(-self.amplitude_m[:, None] * along)
            if len(kept) >= _KEPT_HALF_BASES:
                kept.clear()
            kept[half_base_m] = weight
        return weight

    def _phase(self, points: NDArray[np.float64], time_s: float) -> NDArray[np.float64]:
        """psi = k (x cos chi + y sin chi) - w t + phase, shape (P, N). walree1999 eq. 4.23 to
        4.25; k = w^2 / g (deep water, `_wave`)."""
        wave = self._wave
        along = points[:, 0:1] * wave.cos_chi[None, :] + points[:, 1:2] * wave.sin_chi[None, :]
        return wave.k[None, :] * along - self.omega_rads[None, :] * time_s + self.phase_rad[None, :]

    def _height(self, points: NDArray[np.float64], time_s: float) -> NDArray[np.float64]:
        """The height (P,) at the points (P, 2), with no check. Blocks of at most `_BLOCK` points
        bound the (P, N) arrays; each sum is per row, so a value does not depend on the block."""
        out = np.empty(len(points))
        for start in range(0, len(points), _BLOCK):
            psi = self._phase(points[start : start + _BLOCK], time_s)
            out[start : start + _BLOCK] = np.sum(self.amplitude_m[None, :] * np.cos(psi), axis=1)
        return out

    def _velocity(
        self, points: NDArray[np.float64], depth_m: ArrayLike, time_s: float
    ) -> NDArray[np.float64]:
        """The NED water velocity (P, 3), with no check. `depth_m` is a number or (P,); a depth
        below 0 is read as 0 (designer, design 5.3: the decay depth is not less than 0)."""
        depth = np.asarray(depth_m, dtype=np.float64)
        depth = np.maximum(np.broadcast_to(depth, (len(points),)), 0.0)
        wave = self._wave
        k = wave.k
        out = np.empty((len(points), 3))
        for start in range(0, len(points), _BLOCK):
            block = slice(start, start + _BLOCK)
            psi = self._phase(points[block], time_s)
            speed = self.amplitude_m[None, :] * self.omega_rads[None, :] * np.exp(
                -k[None, :] * depth[block, None]
            )
            horizontal = speed * np.cos(psi)
            out[block, 0] = np.sum(horizontal * wave.cos_chi[None, :], axis=1)
            out[block, 1] = np.sum(horizontal * wave.sin_chi[None, :], axis=1)
            out[block, 2] = -np.sum(speed * np.sin(psi), axis=1)
        return out

    def height_m(self, points_ne: ArrayLike, time_s: float) -> NDArray[np.float64]:
        """The height of the surface (P,), positive up, at the points (P, 2) (north, east)."""
        site, owner = caller_site(), "Sea.height_m"
        points = self._points(owner, points_ne, site)
        return self._height(points, float(check_real(owner, "time_s", time_s, site)))

    def height_and_slope(
        self, points_ne: ArrayLike, time_s: float, half_base_m: float = 0.0
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The height of the surface (P,) in m, positive up, and its slope (P, 2) (d eta / d
        north, d eta / d east, no unit) at the points (P, 2) (north, east), in one call.

        The height is that of `height_m` (bit equal). The slope with `half_base_m` d > 0 is the
        central difference `(eta(x + d) - eta(x - d)) / (2 d)` along north and along east, in its
        closed form: `-sum a sin(psi) sin(k_i d) / d`, with `k_i` the wavenumber times `cos chi`
        (north) or `sin chi` (east). It is equal to the difference of four `height_m` points to
        the rounding of the difference. With d = 0 (the default) the slope is the gradient
        `-sum a k_i sin(psi)` (the derivative of walree1999 eq. 4.23). The two differ by about
        `(k_i d)^2 / 6` of each component. `half_base_m` must be finite and >= 0
        (`InvalidDefinition`)."""
        site, owner = caller_site(), "Sea.height_and_slope"
        points = self._points(owner, points_ne, site)
        time = float(check_real(owner, "time_s", time_s, site))
        half = check_real(owner, "half_base_m", half_base_m, site)
        if half < 0.0:
            raise refused(owner, f"half_base_m={half:g} must be >= 0", site, field="half_base_m")
        weight = self._slope_weight(half)
        height = np.empty(len(points))
        slope = np.empty((len(points), 2))
        for start in range(0, len(points), _BLOCK):
            block = slice(start, start + _BLOCK)
            psi = self._phase(points[block], time)
            height[block] = np.sum(self.amplitude_m[None, :] * np.cos(psi), axis=1)
            slope[block] = np.sin(psi) @ weight
        return height, slope

    # the matrix path of a reader (no check) ----------------------------------------------------
    #
    # The same sums with the phase as one matrix product, `points @ (k cos chi, k sin chi) +
    # (phase - w t)`, and the height as `cos(psi) @ a`. The operations are in another order, so a
    # value differs from that of `_height` and `height_and_slope` by the rounding, which grows
    # with the phase (225-component sea of Hs 0.3 m, measured: largest height difference
    # 1.4e-16 m at 0.5 m from the origin, 1.6e-15 m at 30 m, 6e-14 m at 1000 m and 170 s;
    # sensors design 10.2). Only a reader whose
    # value does not go back into the step uses it (the sensors): the engines and `frame` use
    # the order of `_phase`, so a flight does not change.

    @cached_property
    def _wave_vectors(self) -> NDArray[np.float64]:
        """The wave vectors (2, N), rad/m: k cos chi (north) and k sin chi (east). Kept."""
        wave = self._wave
        return _read_only(np.vstack((wave.k * wave.cos_chi, wave.k * wave.sin_chi)))

    def _matrix_phase(self, points: NDArray[np.float64], time_s: float) -> NDArray[np.float64]:
        """psi (P, N) of `_phase` as one matrix product (the comment above)."""
        psi = points @ self._wave_vectors
        psi += self.phase_rad - self.omega_rads * time_s
        return psi

    def _matrix_height(self, points: NDArray[np.float64], time_s: float) -> NDArray[np.float64]:
        """The height (P,) at the points (P, 2) fp64 by the matrix path, with no check."""
        out = np.empty(len(points))
        for start in range(0, len(points), _BLOCK):
            block = slice(start, start + _BLOCK)
            out[block] = np.cos(self._matrix_phase(points[block], time_s)) @ self.amplitude_m
        return out

    def _matrix_height_and_slope(
        self, points: NDArray[np.float64], time_s: float, half_base_m: float
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The height (P,) and the slope (P, 2) of `height_and_slope` at the points (P, 2) fp64
        by the matrix path, with no check (a half base >= 0)."""
        weight = self._slope_weight(half_base_m)
        height = np.empty(len(points))
        slope = np.empty((len(points), 2))
        for start in range(0, len(points), _BLOCK):
            block = slice(start, start + _BLOCK)
            psi = self._matrix_phase(points[block], time_s)
            height[block] = np.cos(psi) @ self.amplitude_m
            slope[block] = np.sin(psi) @ weight
        return height, slope

    def velocity_ms(
        self, points_ne: ArrayLike, depth_m: ArrayLike, time_s: float
    ) -> NDArray[np.float64]:
        """The water velocity (P, 3) in NED at the points (P, 2) and at the depths `depth_m`
        below the calm surface (a number or (P,)). A depth below 0 is read as 0 (designer,
        design 5.3: the decay depth is not less than 0)."""
        site, owner = caller_site(), "Sea.velocity_ms"
        points = self._points(owner, points_ne, site)
        if is_real(depth_m):
            depth = np.full(len(points), check_real(owner, "depth_m", depth_m, site))
        else:
            depth = _check_finite(owner, "depth_m", depth_m, site)
            if depth.shape != (len(points),):
                raise refused(
                    owner,
                    f"depth_m has shape {depth.shape}, give a number or ({len(points)},)",
                    site,
                    field="depth_m",
                )
        return self._velocity(points, depth, check_real(owner, "time_s", time_s, site))
