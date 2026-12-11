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
import struct
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_positive, check_real, is_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.sea import synthesis
from hydrosandbox.sea.spectrum import G_MS2
from hydrosandbox.sea.systems import Resolved, Swell, WindSea

_ARRAY_NAMES = ("amplitude_m", "omega_rads", "toward_rad", "phase_rad")


def _table(owner: str, label: str, value: ArrayLike, site: str) -> NDArray[np.float64]:
    """`value` as a read-only fp64 array (N,). It must be 1-D, real and finite."""
    try:
        array = np.array(value, dtype=np.float64)
    except (TypeError, ValueError):
        raise refused(
            owner, f"{label} must be an array of real numbers", site, field=label
        ) from None
    if array.ndim != 1:
        raise refused(
            owner, f"{label} must be 1-D, it has {array.ndim} dimension(s)", site, field=label
        )
    if not np.all(np.isfinite(array)):
        raise refused(owner, f"{label} must be finite", site, field=label)
    array.flags.writeable = False
    return array


@dataclass(frozen=True, eq=False)
class Sea:
    """The table of the components of a sea. `a == b` compares the digests.

    `systems` holds the systems that made the table (empty for a table that is not made from
    systems). `factor` is the product of the `scaled` factors. `depth_m` is the water depth, or
    None. `note` is free text.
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
        for name, array in zip(_ARRAY_NAMES, arrays, strict=True):
            put(self, name, array)
        put(self, "systems", tuple(self.systems))
        if self.seed is not None and (
            isinstance(self.seed, bool) or not isinstance(self.seed, int) or self.seed < 0
        ):
            raise refused(owner, f"seed={self.seed!r} must be an int >= 0", site, field="seed")
        factor = check_real(owner, "factor", self.factor, site)
        if factor < 0.0:
            raise refused(owner, f"factor={factor:g} must be >= 0", site, field="factor")
        put(self, "factor", factor)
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
        origin = check_real(owner, "from_deg", from_deg, site)
        if not -360.0 <= origin <= 360.0:
            raise refused(
                owner, f"from_deg={origin:g} must be in [-360, 360]", site, field="from_deg"
            )
        phase = check_real(owner, "phase_rad", phase_rad, site)
        toward = math.radians(origin + 180.0) % (2.0 * math.pi)
        return cls(
            np.array([0.5 * height]),
            np.array([2.0 * math.pi / period]),
            np.array([0.0 if toward >= 2.0 * math.pi else toward]),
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
        if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
            raise refused(owner, f"seed={seed!r} must be an int >= 0", site, field="seed")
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
        sea = cls.of(system, seed=seed, depth_m=depth_m)
        return replace(sea, declared_at=site)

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
        """4 sqrt(sum(a^2) / 2): four times the standard deviation of the height."""
        return float(4.0 * math.sqrt(float(np.sum(self.amplitude_m**2)) / 2.0))

    def scaled(self, factor: float) -> Sea:
        """The same sea with the amplitudes times `factor` (>= 0). `factor` multiplies."""
        site = caller_site()
        number = check_real("Sea.scaled", "factor", factor, site)
        if number < 0.0:
            raise refused("Sea.scaled", f"factor={number:g} must be >= 0", site, field="factor")
        return replace(
            self,
            amplitude_m=self.amplitude_m * number,
            factor=self.factor * number,
            declared_at=site,
        )

    # evaluation ------------------------------------------------------------------------------

    def _points(self, owner: str, points_ne: ArrayLike, site: str) -> NDArray[np.float64]:
        points = np.asarray(points_ne, dtype=np.float64)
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

    def _phase(self, points: NDArray[np.float64], time_s: float) -> NDArray[np.float64]:
        """psi = k (x cos chi + y sin chi) - w t + phase, shape (P, N). walree1999 eq. 4.23 to
        4.25; k = w^2 / g (deep water)."""
        k = self.omega_rads**2 / G_MS2
        along = (
            points[:, 0:1] * np.cos(self.toward_rad)[None, :]
            + points[:, 1:2] * np.sin(self.toward_rad)[None, :]
        )
        return k[None, :] * along - self.omega_rads[None, :] * time_s + self.phase_rad[None, :]

    def height_m(self, points_ne: ArrayLike, time_s: float) -> NDArray[np.float64]:
        """The height of the surface (P,), positive up, at the points (P, 2) (north, east)."""
        points = self._points("Sea.height_m", points_ne, caller_site())
        psi = self._phase(points, float(time_s))
        return np.sum(self.amplitude_m[None, :] * np.cos(psi), axis=1)

    def velocity_ms(
        self, points_ne: ArrayLike, depth_m: ArrayLike, time_s: float
    ) -> NDArray[np.float64]:
        """The water velocity (P, 3) in NED at the points (P, 2) and at the depths `depth_m`
        below the calm surface (a number or (P,)). A depth below 0 is read as 0."""
        site, owner = caller_site(), "Sea.velocity_ms"
        points = self._points(owner, points_ne, site)
        if is_real(depth_m):
            depth = np.full(len(points), float(depth_m))  # type: ignore[arg-type]
        else:
            depth = np.asarray(depth_m, dtype=np.float64)
            if depth.shape != (len(points),):
                raise refused(
                    owner,
                    f"depth_m has shape {depth.shape}, give a number or ({len(points)},)",
                    site,
                    field="depth_m",
                )
        depth = np.maximum(depth, 0.0)
        k = self.omega_rads**2 / G_MS2
        psi = self._phase(points, float(time_s))
        speed = self.amplitude_m[None, :] * self.omega_rads[None, :] * np.exp(
            -k[None, :] * depth[:, None]
        )
        horizontal = speed * np.cos(psi)
        return np.column_stack(
            (
                np.sum(horizontal * np.cos(self.toward_rad)[None, :], axis=1),
                np.sum(horizontal * np.sin(self.toward_rad)[None, :], axis=1),
                -np.sum(speed * np.sin(psi), axis=1),
            )
        )
