"""The report of a sea: its numbers set against the limits of its sources."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.sea import spectrum, synthesis
from hydrosandbox.sea.systems import Resolved

if TYPE_CHECKING:
    from hydrosandbox.sea.sea import Sea


def _g3(value: float) -> str:
    return f"{value:.3g}"


SEA_STEEP_KIND = Kind("sea_steep")
"""The kind of the line of a system steeper than the limit of dnv2010 3.5.4. Its subject: the
kind of the system (the word of the text) and the place of the system in `Sea.systems` (as text,
from 0), so two systems of one kind are two conditions. Its number: the distance of `Sp` past
the limit."""
SEA_PERIOD_RANGE_KIND = Kind("sea_period_range")
"""The kind of the line of a system whose `Tp/sqrt(Hs)` is outside the JONSWAP range of dnv2010
3.5.5.3. Its subject: as `SEA_STEEP_KIND`. Its number: the distance past the end of the
range."""
SEA_NOT_DEEP_KIND = Kind("sea_not_deep")
"""The kind of the line of a sea with energy in components that are not in deep water. No
subject. Its number: the share of that energy (above the limit 0), as a fraction."""


@dataclass(frozen=True)
class SystemReport:
    """The numbers of one system as it is in the table.

    `significant_height_m` is the height in the table: `recipe_height_m` (the height as the system
    was made) times `factor` (the factor of the sea, see `Sea.scaled`). `steepness`,
    `period_over_root_height` and the limit lines use the height in the table. The peak factor,
    the band and the record length are those of the recipe: the factor does not change them.
    """

    kind: str
    significant_height_m: float
    recipe_height_m: float
    factor: float
    peak_period_s: float
    from_deg: float
    peak_factor: float
    peak_factor_source: str  # "given" or "dnv2010 3.5.5.5"
    s_max: float | None
    steepness: float
    steepness_limit: float
    period_over_root_height: float
    components: int
    band_rads: tuple[float, float]
    record_length_s: float

    def text(self) -> str:
        """One line for the system. With a factor that is not 1 it gives the height of the recipe
        and the factor."""
        spread = "long-crested" if self.s_max is None else f"s_max {_g3(self.s_max)}"
        height = f"Hs {_g3(self.significant_height_m)} m"
        if self.factor != 1.0:
            height += f" (made at {_g3(self.recipe_height_m)} m, factor {_g3(self.factor)})"
        lo, hi = self.band_rads
        return (
            f"{self.kind}: {height}, Tp {_g3(self.peak_period_s)} s, "
            f"from {_g3(self.from_deg)} deg, gamma {_g3(self.peak_factor)} "
            f"({self.peak_factor_source}), {spread}, "
            f"Sp {_g3(self.steepness)} (limit {_g3(self.steepness_limit)}), "
            f"Tp/sqrt(Hs) {_g3(self.period_over_root_height)}, "
            f"{self.components} components, band {_g3(lo)} to {_g3(hi)} rad/s, "
            f"record length {_g3(self.record_length_s / 60.0)} min"
        )


@dataclass(frozen=True)
class SeaReport:
    """The report of a sea. `significant_height_m` is the height of the table (after the
    factor). `health_lines` are the facts that put the sea outside the limits of its sources, as
    health lines (`hydrosandbox.health`), and `lines` their texts."""

    significant_height_m: float
    components: int
    digest: str
    seed: int | None
    factor: float
    depth_m: float | None
    shallow_energy_share: float | None
    note: str
    systems: tuple[SystemReport, ...]
    health_lines: tuple[HealthLine, ...]

    @property
    def lines(self) -> tuple[str, ...]:
        """The text of each line of `health_lines`, in its order."""
        return tuple(line.text for line in self.health_lines)

    def __str__(self) -> str:
        factor = f"factor {_g3(self.factor)}"
        if self.factor != 1.0:
            factor += " (the table is scaled)"
        first = (
            f"sea: Hs {_g3(self.significant_height_m)} m, {self.components} components, "
            f"digest {self.digest}, seed {self.seed}, {factor}"
        )
        if self.depth_m is not None:
            first += f", depth {_g3(self.depth_m)} m"
        out = [first]
        if self.note:
            out.append(f"note: {' '.join(self.note.split())}")
        out.extend(system.text() for system in self.systems)
        out.extend(self.lines)
        return "\n".join(out)


def _system_report(item: Resolved, factor: float) -> SystemReport:
    lo, hi = synthesis.band(item)
    components = item.frequencies * item.directions
    period = item.peak_period_s
    # The height in the table: the amplitudes are times `factor` (Sea.scaled), so Hs is too.
    height = item.significant_height_m * factor
    return SystemReport(
        kind=item.kind,
        significant_height_m=height,
        recipe_height_m=item.significant_height_m,
        factor=factor,
        peak_period_s=period,
        # toward_rad = radians(from_deg + 180) (see systems.toward_from_deg)
        from_deg=(math.degrees(item.toward_rad) - 180.0) % 360.0,
        peak_factor=item.peak_factor,
        peak_factor_source="given" if item.peak_factor_given else "dnv2010 3.5.5.5",
        s_max=item.s_max,
        steepness=spectrum.steepness(height, period),
        steepness_limit=spectrum.steepness_limit(period),
        # A height of 0 (factor 0) gives inf, and no limit line (see _system_lines).
        period_over_root_height=period / math.sqrt(height) if height > 0.0 else math.inf,
        components=components,
        band_rads=(lo, hi),
        # dw = 2 pi / t (dnv2010 3.3.2.2) with the mean spacing (hi - lo) / components (spec 5.4)
        record_length_s=2.0 * math.pi * components / (hi - lo),
    )


def _system_lines(report: SystemReport, place: int) -> list[HealthLine]:
    """The limit lines of a system, the system number `place` of the sea (from 0). A system of
    height 0 (factor 0) is calm water: no line."""
    lines: list[HealthLine] = []
    subject = (report.kind, str(place))
    if report.significant_height_m == 0.0:
        return lines
    if report.steepness > report.steepness_limit:
        lines.append(SEA_STEEP_KIND.line(
            f"{report.kind}: Sp {_g3(report.steepness)} is steeper than the limit of "
            f"dnv2010 3.5.4 ({_g3(report.steepness_limit)})",
            subject=subject, number=abs(report.steepness - report.steepness_limit),
        ))
    low, high = spectrum.JONSWAP_RANGE
    ratio = report.period_over_root_height
    if not low <= ratio <= high:
        lines.append(SEA_PERIOD_RANGE_KIND.line(
            f"{report.kind}: Tp/sqrt(Hs) {_g3(ratio)} is outside the JONSWAP range of "
            f"dnv2010 3.5.5.3 ({_g3(low)} to {_g3(high)})",
            subject=subject, number=abs(ratio - (high if ratio > high else low)),
        ))
    return lines


def describe(sea: Sea) -> SeaReport:
    """The report of `sea`. See `Sea.describe`."""
    systems = tuple(_system_report(item, sea.factor) for item in sea.systems)
    lines: list[HealthLine] = []
    for place, item in enumerate(systems):
        lines.extend(_system_lines(item, place))
    share: float | None = None
    if sea.depth_m is not None:
        # Not in deep water: depth < half the length = pi g / w^2 (dnv2010 3.2.2.6)
        shallow = sea.depth_m < np.pi * spectrum.G_MS2 / sea.omega_rads**2
        energy = sea.amplitude_m**2
        total = float(np.sum(energy))
        share = float(np.sum(energy[shallow]) / total) if total > 0.0 else 0.0
        if share > 0.0:
            lines.append(SEA_NOT_DEEP_KIND.line(
                f"{_g3(100.0 * share)} % of the energy is in components that are not in deep "
                f"water (depth < half the length, dnv2010 3.2.2.6); the model is for deep water",
                number=share,
            ))
    return SeaReport(
        significant_height_m=sea.significant_height_m,
        components=len(sea),
        digest=sea.digest,
        seed=sea.seed,
        factor=sea.factor,
        depth_m=sea.depth_m,
        shallow_energy_share=share,
        note=sea.note,
        systems=systems,
        health_lines=tuple(lines),
    )
