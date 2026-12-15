"""The A121 tracker: a Python copy of the TRACK mode of the firmware (sensors design 6.4 and 7).

Origin: `fcs-radar-firmware-a121-ethernet`, branch `a121-ethernet`, commit a6ea2a5,
`drivers/a121/a121_distance.c` (`a121_distance_process`, `a121_tracker_at_period`,
`a121_tracker_rescale`) and `drivers/a121/peak_select.h` (`peak_tracker_update`,
`peak_select_nearest`, `peak_select_refine`). The order of the operations follows the C code.
All values are float32 as in the C code.

What is in: the choice of the peak of an amplitude sweep (global argmax while acquiring, then the
local maximum nearest to the alpha-beta prediction), the gate, the coast, the median acquisition,
the parabolic interpolation, and the change of the constants and of the state to another frame
period. What is out: the IQ sweep, the depth filter (`a121_distance_process` of the C code runs it
before the tracker) and the modes ARGMAX and NEAREST. The reduced model of the sensor makes the
filtered amplitude sweep directly.

The constants are per frame at the reference period `A121_TRACKER_REF_PERIOD_S`. Use
`tracker_at_period` to change them to the real frame period, and `tracker_rescale` to carry a
running state to a new period.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Final, NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.sensors.element import Status

__all__ = [
    "A121_TRACKER_REF_PERIOD_S",
    "MAX_ACQ",
    "TrackerConfig",
    "TrackerResult",
    "TrackerState",
    "a121_distance_process",
    "tracker_at_period",
    "tracker_rescale",
]

A121_TRACKER_REF_PERIOD_S: Final = 1.0 / 329.0
"""The frame period that the constants of `TrackerConfig` are given at, s. Origin: firmware,
`a121_distance.h`, `A121_TRACKER_REF_PERIOD_S`; `Kconfig` line 160 ("329 Hz reference rate")."""

MAX_ACQ: Final = 64
"""The size of the acquisition store. Origin: firmware, `peak_select.h`, `PEAK_TRACKER_MAX_ACQ`."""

_F32 = np.float32


@dataclass(frozen=True)
class TrackerConfig:
    """The constants of the tracker, per frame at `A121_TRACKER_REF_PERIOD_S`.

    - `level`: the fraction of the global maximum that a candidate must reach. Origin: firmware,
      `Kconfig` `A121_PEAK_SELECT_LEVEL_PERCENT` default 30 (line 150).
    - `gate_m`: the largest distance between a candidate and the prediction, m. Origin: firmware,
      `Kconfig` `A121_PEAK_TRACK_GATE_MM` default 60.
    - `max_coast`: the frames without a candidate before a new acquisition. Origin: firmware,
      `Kconfig` `A121_PEAK_TRACK_COAST_FRAMES` default 20.
    - `n_acq`: the acquisition frames, odd, 1 to 63. Origin: firmware, `Kconfig`
      `A121_PEAK_TRACK_ACQ_FRAMES` default 33.
    - `alpha`, `beta`: the alpha-beta gains (the speed is in m per frame). Origin: firmware,
      `a121_production.c` lines 43 and 44 (0.5 and 0.1); they are not in `Kconfig`.
    - `skip`: the edge points that are not searched. Origin: firmware, `peak_tracker_update`
      calls `peak_select_nearest` with `skip` 1 and the loop of the candidates runs 1 to len - 2.

    Refused (`InvalidDefinition`): a value that is not finite, `level` outside (0, 1], `gate_m`
    not positive, `max_coast` below 1, `n_acq` even or outside 1 to 63, `alpha` or `beta`
    outside [0, 1], `skip` below 1."""

    level: float = 0.30
    gate_m: float = 0.060
    max_coast: int = 20
    n_acq: int = 33
    alpha: float = 0.5
    beta: float = 0.1
    skip: int = 1

    def __post_init__(self) -> None:
        for name in ("level", "gate_m", "alpha", "beta"):
            if not math.isfinite(getattr(self, name)):
                raise InvalidDefinition(f"TrackerConfig.{name} must be a finite number")
        if not 0.0 < self.level <= 1.0:
            raise InvalidDefinition("TrackerConfig.level must be in (0, 1]")
        if self.gate_m <= 0.0:
            raise InvalidDefinition("TrackerConfig.gate_m must be positive")
        if not 0.0 <= self.alpha <= 1.0 or not 0.0 <= self.beta <= 1.0:
            raise InvalidDefinition("TrackerConfig.alpha and beta must be in [0, 1]")
        if not 1 <= self.max_coast <= 65535:
            raise InvalidDefinition("TrackerConfig.max_coast must be 1 to 65535")
        if not (1 <= self.n_acq < MAX_ACQ and self.n_acq % 2 == 1):
            raise InvalidDefinition("TrackerConfig.n_acq must be odd, 1 to 63")
        if self.skip < 1:
            raise InvalidDefinition("TrackerConfig.skip must be 1 or more")


@dataclass
class TrackerState:
    """The state of the tracker (`struct peak_tracker`): `x` the tracked range (m), `v` the range
    change per frame (m), `coast` the frames without a candidate, `locked`, and `acq` the ranges
    that the acquisition has taken so far. `copy()` gives an independent state."""

    x: float = 0.0
    v: float = 0.0
    coast: int = 0
    locked: bool = False
    acq: list[float] = field(default_factory=list)

    def copy(self) -> TrackerState:
        return TrackerState(self.x, self.v, self.coast, self.locked, list(self.acq))


class TrackerResult(NamedTuple):
    """The result of one frame. `distance_m` is the range (the prediction while coasting),
    `amplitude` the filtered amplitude at the selected point (0 while coasting), `status` the
    firmware status, and `index` the point of the sweep that was selected (None while coasting)."""

    distance_m: float
    amplitude: float
    status: Status
    index: int | None  # pyright: ignore[reportIncompatibleMethodOverride]


def _refine(amp: NDArray[np.float32], i: NDArray[np.intp]) -> NDArray[np.float32]:
    """`peak_select_refine` for the points `i`: the offset of the 3-point parabola, in (-1, 1)."""
    a0, a1, a2 = amp[i - 1], amp[i], amp[i + 1]
    den = _F32(2.0) * a0 - _F32(4.0) * a1 + _F32(2.0) * a2
    safe = np.where(den != 0.0, den, _F32(1.0))
    return np.where(den != 0.0, (a0 - a2) / safe, _F32(0.0)).astype(np.float32)


def _range_of(
    amp: NDArray[np.float32], i: NDArray[np.intp], start: np.float32, step: np.float32
) -> NDArray[np.float32]:
    """`start + (i + offset) * step`, in float32 as the C code."""
    return (start + (i.astype(np.float32) + _refine(amp, i)) * step).astype(np.float32)


def a121_distance_process(
    state: TrackerState,
    cfg: TrackerConfig,
    start_m: float,
    step_m: float,
    amp: NDArray[np.floating],
) -> TrackerResult:
    """One frame of the TRACK mode (`peak_tracker_update`) on a filtered amplitude sweep.

    `amp` is the amplitude after the depth filter, one value for each point of the range grid
    `start_m + i * step_m`. The depth filter and the IQ step of the C code are not in this
    function. `state` changes in place. Status `ACQUIRING` while the tracker collects the global
    argmax ranges (the median of `n_acq` of them gives the start of the lock), `MEASURED` when a
    candidate is inside the gate, `COASTING` when none is (the range is the prediction)."""
    a = np.ascontiguousarray(amp, dtype=np.float32)
    if a.ndim != 1 or a.size < 2 * cfg.skip + 1:
        raise ValueError("amp must be a 1-D sweep with at least 2 * skip + 1 points")
    start, step = _F32(start_m), _F32(step_m)
    skip = cfg.skip
    n = a.size
    imax = skip + int(np.argmax(a[skip : n - skip]))  # first maximum, as `>` in the C loop

    if not state.locked:
        z = float(_range_of(a, np.array([imax]), start, step)[0])
        state.acq.append(z)
        if len(state.acq) >= cfg.n_acq:
            state.acq.sort()
            state.x = state.acq[len(state.acq) // 2]
            state.v = 0.0
            state.coast = 0
            state.acq = []
            state.locked = True
        return TrackerResult(z, float(a[imax]), Status.ACQUIRING, imax)

    thr = _F32(cfg.level) * a[imax]
    pred = _F32(state.x) + _F32(state.v)
    # the candidates: local maxima at or above the threshold, points 1 to len - 2 as in the C code
    mid = a[1 : n - 1]
    ok = (mid >= thr) & (mid >= a[0 : n - 2]) & (mid >= a[2:n])
    cand = np.flatnonzero(ok) + 1
    if cand.size:
        zs = _range_of(a, cand, start, step)
        d = np.abs(zs - pred)
        k = int(np.argmin(d))  # the first nearest, as `<` in the C loop
        if d[k] <= _F32(cfg.gate_m):
            res = zs[k] - pred
            state.x = float(pred + _F32(cfg.alpha) * res)
            state.v = float(_F32(state.v) + _F32(cfg.beta) * res)
            state.coast = 0
            i = int(cand[k])
            return TrackerResult(float(zs[k]), float(a[i]), Status.MEASURED, i)

    state.x = float(pred)
    state.coast += 1
    if state.coast >= cfg.max_coast:
        state.locked = False
        state.acq = []
    return TrackerResult(float(pred), 0.0, Status.COASTING, None)


def tracker_at_period(cfg: TrackerConfig, ref_period_s: float, period_s: float) -> TrackerConfig:
    """The constants at frame period `period_s` from per-frame constants at `ref_period_s`
    (`a121_tracker_at_period`).

    `n_acq` and `max_coast` keep the same duration (`n_acq` stays odd, 1 to 63, `max_coast` at
    least 1). The poles z of the alpha-beta error dynamics go to z**k, with `k = period_s /
    ref_period_s`: the same poles in continuous time. So `alpha' = 1 - (1 - alpha)**k` and
    `beta' = 2 - alpha' - (z1**k + z2**k)`. A negative real pole with a fractional `k` gives
    `beta' = 1 - (1 - beta)**k`. Both gains are limited to [0, 1]. `gate_m`, `level` and `skip`
    do not change. When a period is not finite and positive, or the two periods are equal, the
    result has the values of `cfg`."""
    f = _F32
    ref_f, per_f = f(ref_period_s), f(period_s)  # the C arguments are float
    if (
        not (np.isfinite(ref_f) and np.isfinite(per_f))
        or ref_f <= 0.0
        or per_f <= 0.0
        or per_f == ref_f
    ):
        return cfg
    with np.errstate(all="ignore"):
        return _at_period(cfg, float(ref_f), float(per_f))


def _at_period(cfg: TrackerConfig, ref_period_s: float, period_s: float) -> TrackerConfig:
    """The body of `tracker_at_period` for valid periods, in float32 as the C code."""
    f = _F32
    k = f(period_s) / f(ref_period_s)
    n = np.floor(f(cfg.n_acq) / k / f(2.0))
    c0 = f(cfg.max_coast) / k
    coast = np.floor(c0) + (f(1.0) if c0 - np.floor(c0) >= f(0.5) else f(0.0))  # `roundf`
    n = min(max(n, f(0.0)), f((MAX_ACQ - 2) / 2.0))
    coast = min(max(coast, f(1.0)), f(65535.0))

    alpha0, beta0 = f(cfg.alpha), f(cfg.beta)
    p = f(1.0) - alpha0
    total = f(2.0) - alpha0 - beta0
    disc = total * total - f(4.0) * p
    alpha = f(1.0) - np.power(p, k)
    fallback = False
    sum_k = f(0.0)
    if disc <= 0.0:
        r = np.sqrt(p)
        theta = np.arctan2(np.sqrt(-disc) / f(2.0), total / f(2.0))
        sum_k = f(2.0) * np.power(r, k) * np.cos(k * theta)
    else:
        z1 = (total + np.sqrt(disc)) / f(2.0)
        z2 = (total - np.sqrt(disc)) / f(2.0)
        if (z1 < 0.0 or z2 < 0.0) and k != np.floor(k):
            fallback = True
        else:
            sum_k = np.power(z1, k) + np.power(z2, k)
    beta = f(2.0) - alpha - sum_k
    if fallback or not np.isfinite(beta):
        beta = f(1.0) - np.power(f(1.0) - beta0, k)
    alpha = float(alpha)
    beta = float(beta)
    alpha = min(max(alpha if math.isfinite(alpha) else 0.0, 0.0), 1.0)
    beta = min(max(beta if math.isfinite(beta) else 0.0, 0.0), 1.0)
    return TrackerConfig(
        level=cfg.level,
        gate_m=cfg.gate_m,
        max_coast=int(coast),
        n_acq=int(f(2.0) * n + f(1.0)),
        alpha=float(_F32(alpha)),
        beta=float(_F32(beta)),
        skip=cfg.skip,
    )


def tracker_rescale(state: TrackerState, cfg: TrackerConfig, from_s: float, to_s: float) -> None:
    """Carry a running state from frames at period `from_s` to frames at period `to_s`
    (`a121_tracker_rescale`); `cfg` is the configuration at `to_s`. `x` and the acquisition
    samples do not change. `v` (m per frame) is multiplied by `to_s / from_s`. The coast (frames)
    is multiplied by `from_s / to_s` and rounded; a coast that reaches `cfg.max_coast` starts a
    new acquisition. No change when the periods are equal or one is not finite and positive."""
    fr, to = _F32(from_s), _F32(to_s)  # the C arguments are float
    if not (np.isfinite(fr) and np.isfinite(to)) or fr <= 0.0 or to <= 0.0 or fr == to:
        return
    state.v = float(_F32(state.v) * (to / fr))
    if not state.locked:
        return
    c0 = _F32(state.coast) * fr / to
    coast = float(np.floor(c0) + (1.0 if c0 - np.floor(c0) >= _F32(0.5) else 0.0))
    state.coast = int(min(coast, 65535.0))
    if state.coast >= cfg.max_coast:
        state.locked = False
        state.acq = []
