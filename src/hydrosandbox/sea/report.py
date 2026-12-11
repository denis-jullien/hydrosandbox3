"""The report of a sea: its numbers set against the limits of its sources."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from hydrosandbox.sea import spectrum, synthesis
from hydrosandbox.sea.systems import Resolved

if TYPE_CHECKING:
    from hydrosandbox.sea.sea import Sea


def _g3(value: float) -> str:
    return f"{value:.3g}"


@dataclass(frozen=True)
class SystemReport:
    """The numbers of one system. `significant_height_m` is the height as the system was made,
    before the factor of the sea."""

    kind: str
    significant_height_m: float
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

    def text(self, factor: float = 1.0) -> str:
        """One line for the system. With `factor != 1` it says that the height is the height
        before the factor."""
        spread = "long-crested" if self.s_max is None else f"s_max {_g3(self.s_max)}"
        height = f"Hs {_g3(self.significant_height_m)} m"
        if factor != 1.0:
            height += " (before the factor)"
        return (
            f"{self.kind}: {height}, Tp {_g3(self.peak_period_s)} s, "
            f"from {_g3(self.from_deg)} deg, gamma {_g3(self.peak_factor)} "
            f"({self.peak_factor_source}), {spread}, "
            f"Sp {_g3(self.steepness)} (limit {_g3(self.steepness_limit)}), "
            f"Tp/sqrt(Hs) {_g3(self.period_over_root_height)}, "
            f"{self.components} components, "
            f"record length {_g3(self.record_length_s / 60.0)} min"
        )


@dataclass(frozen=True)
class SeaReport:
    """The report of a sea. `significant_height_m` is the height of the table (after the
    factor). `lines` are the facts that put the sea outside the limits of its sources."""

    significant_height_m: float
    components: int
    digest: str
    seed: int | None
    factor: float
    depth_m: float | None
    shallow_energy_share: float | None
    note: str
    systems: tuple[SystemReport, ...]
    lines: tuple[str, ...]

    def __str__(self) -> str:
        factor = f"factor {_g3(self.factor)}"
        if self.factor != 1.0:
            factor += " (the table is scaled)"
        first = (
            f"sea: Hs {_g3(self.significant_height_m)} m, {self.components} components, "
            f"digest {self.digest}, seed {self.seed}, {factor}"
        )
        out = [first]
        if self.note:
            out.append(f"note: {' '.join(self.note.split())}")
        out.extend(system.text(self.factor) for system in self.systems)
        out.extend(self.lines)
        return "\n".join(out)


def _system_report(item: Resolved) -> SystemReport:
    lo, hi = synthesis.band(item)
    components = item.frequencies * item.directions
    height, period = item.significant_height_m, item.peak_period_s
    return SystemReport(
        kind=item.kind,
        significant_height_m=height,
        peak_period_s=period,
        # toward_rad = radians(from_deg + 180) (see systems.toward_from_deg)
        from_deg=(math.degrees(item.toward_rad) - 180.0) % 360.0,
        peak_factor=item.peak_factor,
        peak_factor_source="given" if item.peak_factor_given else "dnv2010 3.5.5.5",
        s_max=item.s_max,
        steepness=spectrum.steepness(height, period),
        steepness_limit=spectrum.steepness_limit(period),
        period_over_root_height=period / math.sqrt(height),
        components=components,
        band_rads=(lo, hi),
        # dw = 2 pi / t (dnv2010 3.3.2.2) with the mean spacing (hi - lo) / components (spec 5.4)
        record_length_s=2.0 * math.pi * components / (hi - lo),
    )


def _system_lines(report: SystemReport) -> list[str]:
    lines = []
    if report.steepness > report.steepness_limit:
        lines.append(
            f"{report.kind}: Sp {_g3(report.steepness)} is steeper than the limit of "
            f"dnv2010 3.5.4 ({_g3(report.steepness_limit)})"
        )
    low, high = spectrum.JONSWAP_RANGE
    ratio = report.period_over_root_height
    if not low <= ratio <= high:
        lines.append(
            f"{report.kind}: Tp/sqrt(Hs) {_g3(ratio)} is outside the JONSWAP range of "
            f"dnv2010 3.5.5.3 ({_g3(low)} to {_g3(high)})"
        )
    return lines


def describe(sea: Sea) -> SeaReport:
    """The report of `sea`. See `Sea.describe`."""
    systems = tuple(_system_report(item) for item in sea.systems)
    lines: list[str] = []
    for item in systems:
        lines.extend(_system_lines(item))
    share: float | None = None
    if sea.depth_m is not None:
        # Not in deep water: depth < half the length = pi g / w^2 (dnv2010 3.2.2.6)
        shallow = sea.depth_m < np.pi * spectrum.G_MS2 / sea.omega_rads**2
        energy = sea.amplitude_m**2
        total = float(np.sum(energy))
        share = float(np.sum(energy[shallow]) / total) if total > 0.0 else 0.0
        if share > 0.0:
            lines.append(
                f"{_g3(100.0 * share)} % of the energy is in components that are not in deep "
                f"water (depth < half the length, dnv2010 3.2.2.6); the model is for deep water"
            )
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
        lines=tuple(lines),
    )
