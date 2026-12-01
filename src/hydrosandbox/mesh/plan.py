"""Mesh plan: the ring counts of the vortex lattice of each lifting part.

`MeshPlan.for_vessel` ties the chordwise ring count to the time step. `walree1999` §5.2 ties
the time step to the chordwise panel: Δt = c / (N·U). So N = c / (U·Δt), rounded and kept in
2 to 12, with c the mean chord of the part.

`eta` is the fraction of the span length. The span length is the sum of the distances between
the leading edges of successive sections. The mean chord is the mean over the span length, with
the chord linear between two sections.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, cast

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import (
    check_items,
    check_positive,
    check_range,
    check_real,
    check_type,
    owner_text,
    refused,
)
from hydrosandbox._site import caller_site
from hydrosandbox.definition.parts import Foil, LiftingPart, Strut
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.errors import DuplicateName, InvalidGeometry, UnknownKeys, nearest

_CHORDWISE_LIMITS = (2, 12)
"""Smallest and largest chordwise count that `MeshPlan.for_vessel` gives. A first setting of a
mesh guard, not physics, with no source in the corpus: 2 is the least count for a hinge on a
ring edge (and the `chordwise_min` gate), 12 keeps a real-time mesh small. Stage 2 sets them."""

TIP_INSET = 0.25
"""The default free tip width over the strip width (`PartPlan.tip_inset`). `walree1999` §2.5,
after Hough 1976: "the optimum free tip width is a quarter of the vortex element width when the
vortex elements have a constant width". Design 19.11, item 1a. The lattice puts it at the free
ends only, not at a junction end (design 19.17, rule A; `hydrosandbox.mesh.lattice`)."""

LEAST_STRIPS = 16
"""The default least strip count of a part (`PartPlan.least_strips`). `walree1999` §3.2
conclusions: "For all uncambered planform cases considered in this Section, N=4 and M=16 are
required for errors less than 1% in lift and 2% in induced drag" (one rectangular foil and one
swept, tapered foil, each alone); the same conclusions ask for "at least 32 chordwise vortex
elements and 16 spanwise vortex elements" for cambered or flapped sections. Design 19.13, item 3.
`MeshPlan.for_vessel` gives 16 to a foil and `STRUT_LEAST_STRIPS` to a strut."""

STRUT_LEAST_STRIPS = 8
"""The least strip count that `MeshPlan.for_vessel` gives to a strut (design 19.17, rule B; design
19.18, correction 9). `walree1999` §3.2 conclusions: "If 4 chordwise (N) vortex elements are
selected, 8 spanwise vortex elements are required for the same accuracy" (1 % in lift and 2 % in
induced drag, for rectangular planforms with uncambered sections); §3.4: "Per foil part, 4
chordwise (N=4) and 8 spanwise (M=8) vortex elements were used". Two limits: a strut can have
fewer than 4 chordwise rings (2 and 3 on the struts of the MiniPOC and of the reference boat),
and then the source does not cover it fully; and a strut with two free ends (rule A) also gets
8. The reading of this design for a strut that stands on a foil: one half of a foil with its
image in that foil."""


# Span geometry of a lifting part


def part_owner(part: LiftingPart) -> str:
    """The text that names a lifting part in an error: `foil 'name'` or `strut 'name'`."""
    return owner_text("foil" if isinstance(part, Foil) else "strut", part.name)


def segment_lengths_m(part: LiftingPart) -> NDArray[np.float64]:
    """The distance between the leading edges of successive sections. Each one is > 0."""
    edges = np.array([section.le_m for section in part.sections], dtype=np.float64)
    lengths = np.linalg.norm(np.diff(edges, axis=0), axis=1)
    if not np.all(lengths > 0.0):
        index = int(np.argmin(lengths))
        owner = part_owner(part)
        raise InvalidGeometry(
            f"{owner}: sections {index} and {index + 1} have the same leading edge, "
            f"declared at {part.declared_at}",
            data={"owner": owner, "segment": index, "site": part.declared_at},
        )
    return lengths


def station_eta(part: LiftingPart) -> NDArray[np.float64]:
    """`eta` of each section: 0 at the first section, 1 at the last."""
    lengths = segment_lengths_m(part)
    eta = np.concatenate(([0.0], np.cumsum(lengths) / np.sum(lengths)))
    eta[-1] = 1.0
    return eta


def mean_chord_m(part: LiftingPart) -> float:
    """The mean chord over the span length. The chord is linear between two sections."""
    lengths = segment_lengths_m(part)
    chords = np.array([section.chord_m for section in part.sections], dtype=np.float64)
    return float(np.sum(lengths * 0.5 * (chords[:-1] + chords[1:])) / np.sum(lengths))


# Plans


def _lifting(value: object) -> LiftingPart:
    if not isinstance(value, Foil | Strut):
        raise TypeError(f"mesh plan: the part is {type(value).__name__}, give a Foil or a Strut")
    return value


@dataclass(frozen=True)
class PartPlan:
    """The lattice counts of one lifting part.

    - `chordwise`: the number of rings along the chord, 1 or more.
    - `max_ring_aspect`: the widest ring of a span segment is not wider than this times the
      mean ring chord of the part (the mean chord over `chordwise`). The default 4.0 is a first
      setting of a mesh guard, not physics, with no source in the corpus; stage 2 sets it.
    - `tip_inset`: the free tip width over the strip width, from 0 to below 1. At each free tip
      (an end section that is not a junction end) the outermost ring edge is `tip_inset` strip
      widths inside the tip (`hydrosandbox.mesh.lattice`). The default `TIP_INSET` (0.25) is from
      `walree1999` §2.5; 0 gives no inset. The source changes the free tip width to put the
      trailing vortex lines of two foils in line; only 0.25 has a source as a value.
    - `least_strips`: 1 or more. It sets the strip limit `span length / least_strips`: no
      strip is wider than this (with the limit of `max_ring_aspect`). The count rule is
      `L / (n + t * tip_inset) <= limit` for a segment of length `L` with `t` free tips, so with
      a `tip_inset` of 0.5 or more a part can get one strip less than `least_strips`; the default
      inset gives the count. The default `LEAST_STRIPS` (16) is from `walree1999` §3.2; 1 gives
      the count of `max_ring_aspect` only. Design 19.13, item 3.
    """

    chordwise: int
    max_ring_aspect: float = 4.0
    tip_inset: float = TIP_INSET
    least_strips: int = LEAST_STRIPS
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        owner = "part plan"
        count = self.chordwise
        if isinstance(count, bool) or not isinstance(count, int | np.integer) or count < 1:
            raise refused(
                owner, f"chordwise={count!r} must be an integer >= 1", site, field="chordwise"
            )
        object.__setattr__(self, "chordwise", int(count))
        least = self.least_strips
        if isinstance(least, bool) or not isinstance(least, int | np.integer) or least < 1:
            raise refused(
                owner,
                f"least_strips={least!r} must be an integer >= 1 (16 from walree1999 §3.2, 1 for "
                "no least count)",
                site,
                field="least_strips",
            )
        object.__setattr__(self, "least_strips", int(least))
        aspect = check_positive(owner, "max_ring_aspect", self.max_ring_aspect, site)
        object.__setattr__(self, "max_ring_aspect", aspect)
        inset = check_real(owner, "tip_inset", self.tip_inset, site)
        if not 0.0 <= inset < 1.0:
            raise refused(
                owner,
                f"tip_inset={inset:g}: tip_inset is the free tip width over the strip width: 0 "
                "for no inset, 0.25 from walree1999 §2.5, below 1",
                site,
                field="tip_inset",
                value=inset,
            )
        object.__setattr__(self, "tip_inset", inset)


@dataclass(frozen=True)
class MeshPlan:
    """The mesh plan of a vessel: the time step, the speeds and one `PartPlan` per lifting part.

    Make a plan with `MeshPlan.for_vessel(vessel, dt_s=..., ...)` and change it with
    `with_(part, ...)`. `plans` is the stored form, the form of the document: `(part name,
    PartPlan)` pairs. The constructor takes this stored form; it is not the way to make a plan
    in user code. A name-keyed record matches its parts by name, by design: `of(part)` and
    `with_(part, ...)` take the part object. `step_ratio_limits` bounds U·Δt over the trailing
    ring chord; the gates use it.
    """

    dt_s: float
    reference_speed_ms: float
    speed_range_ms: tuple[float, float]
    plans: tuple[tuple[str, PartPlan], ...]
    step_ratio_limits: tuple[float, float] = (0.5, 2.0)
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        owner = "mesh plan"
        object.__setattr__(self, "dt_s", check_positive(owner, "dt_s", self.dt_s, site))
        speed = check_positive(owner, "reference_speed_ms", self.reference_speed_ms, site)
        object.__setattr__(self, "reference_speed_ms", speed)
        for label in ("speed_range_ms", "step_ratio_limits"):
            items = check_items(owner, label, getattr(self, label), 2, site)
            pair = (
                check_positive(owner, label, items[0], site),
                check_positive(owner, label, items[1], site),
            )
            check_range(owner, label, pair, site)
            object.__setattr__(self, label, pair)
        plans: list[tuple[str, PartPlan]] = []
        for item in check_items(owner, "plans", self.plans, None, site):
            pair = check_items(owner, "plans", item, 2, site)
            name, plan = pair
            if not isinstance(name, str):
                raise refused(owner, f"plan key {name!r} is not a part name", site, field="plans")
            check_type(owner, f"the plan of {name}", plan, PartPlan, site)
            if any(name == known for known, _ in plans):
                raise DuplicateName(
                    f"{owner}: two plans for the part {name!r}, declared at {site}",
                    data={"owner": owner, "names": [name], "site": site},
                )
            plans.append((name, cast(PartPlan, plan)))
        object.__setattr__(self, "plans", tuple(plans))

    @classmethod
    def for_vessel(
        cls,
        vessel: Vessel[Any],
        *,
        dt_s: float,
        reference_speed_ms: float,
        speed_range_ms: tuple[float, float],
    ) -> MeshPlan:
        """One `PartPlan` per lifting part of `vessel`, in field order.

        `chordwise = min(12, max(2, round(mean_chord_m / (reference_speed_ms * dt_s))))`, with
        the mean chord of the shape (`Shape.mean_chord_m`): the time step is tied to the
        chordwise panel (`walree1999` §5.2).

        `tip_inset` is `TIP_INSET` (0.25) for each lifting part, strut or foil. The lattice puts
        the free tip width at the free ends only: a junction end (a strut foot on a foil) gets
        none, so the gate `junction_clearance` sees a strut foot (design 19.17, rule A).

        `least_strips` is `LEAST_STRIPS` (16) for a foil (`walree1999` §3.2) and
        `STRUT_LEAST_STRIPS` (8) for a strut: a strut that stands on a foil is one half of a foil
        with its image in that foil, a reading of design 19.17 (rule B). A plan document keeps
        the values that it has.
        """
        site = caller_site()
        owner = "mesh plan"
        check_type(owner, "vessel", vessel, Vessel, site)
        speed = check_positive(owner, "reference_speed_ms", reference_speed_ms, site)
        step_m = speed * check_positive(owner, "dt_s", dt_s, site)
        low, high = _CHORDWISE_LIMITS
        plans = tuple(
            (
                part.name,
                PartPlan(
                    chordwise=min(high, max(low, round(part.shape.mean_chord_m / step_m))),
                    tip_inset=TIP_INSET,
                    # A strut is one half of a foil with its image (design 19.17, rule B).
                    least_strips=LEAST_STRIPS if isinstance(part, Foil) else STRUT_LEAST_STRIPS,
                    declared_at=site,
                ),
            )
            for part in vessel.lifting_parts()
        )
        return cls(
            dt_s=dt_s,
            reference_speed_ms=reference_speed_ms,
            speed_range_ms=speed_range_ms,
            plans=plans,
            declared_at=site,
        )

    @property
    def id(self) -> str:
        """The identity of the plan document: 16 hex digits (`hydrosandbox.project.document`)."""
        # Imported here: the document module imports this module.
        from hydrosandbox.project.document import identity, to_document

        return identity(to_document(self))

    def part_plans(self) -> Mapping[str, PartPlan]:
        """The plans by part name, read-only."""
        return MappingProxyType(dict(self.plans))

    def of(self, part: LiftingPart) -> PartPlan:
        """The plan of `part`. Raise `UnknownKeys` with the nearest name if there is none."""
        name = _lifting(part).name
        for known, plan in self.plans:
            if known == name:
                return plan
        raise self._unknown(name)

    def with_(
        self,
        part: LiftingPart,
        *,
        chordwise: int | None = None,
        max_ring_aspect: float | None = None,
        tip_inset: float | None = None,
        least_strips: int | None = None,
    ) -> MeshPlan:
        """A copy of this plan with the given values changed in the plan of `part`."""
        site = caller_site()
        old = self.of(part)
        new = PartPlan(
            chordwise=old.chordwise if chordwise is None else chordwise,
            max_ring_aspect=old.max_ring_aspect if max_ring_aspect is None else max_ring_aspect,
            tip_inset=old.tip_inset if tip_inset is None else tip_inset,
            least_strips=old.least_strips if least_strips is None else least_strips,
            declared_at=site,
        )
        plans = tuple(
            (name, new if name == part.name else plan) for name, plan in self.plans
        )
        return dataclasses.replace(self, plans=plans, declared_at=site)

    def __str__(self) -> str:
        head = (
            f"mesh plan: dt_s={self.dt_s:g}, reference_speed_ms={self.reference_speed_ms:g}, "
            f"speed_range_ms=({self.speed_range_ms[0]:g}, {self.speed_range_ms[1]:g}), "
            f"step_ratio_limits=({self.step_ratio_limits[0]:g}, {self.step_ratio_limits[1]:g})"
        )
        rows = [("part", "chordwise", "max_ring_aspect", "tip_inset", "least_strips")] + [
            (
                name,
                str(plan.chordwise),
                f"{plan.max_ring_aspect:g}",
                f"{plan.tip_inset:g}",
                str(plan.least_strips),
            )
            for name, plan in self.plans
        ]
        widths = [max(len(row[k]) for row in rows) for k in range(5)]
        lines = [
            "  ".join([row[0].ljust(widths[0]), *(v.rjust(w) for v, w in zip(row[1:], widths[1:]))])
            for row in rows
        ]
        return "\n".join([head, *lines])

    def _unknown(self, name: str) -> UnknownKeys:
        known = tuple(known for known, _ in self.plans)
        near = nearest(name, known)
        hint = f"; did you mean {near}?" if near is not None else ""
        return UnknownKeys(
            f"mesh plan has no plan for the part {name}{hint} (plan declared at "
            f"{self.declared_at})",
            data={
                "owner": "mesh plan",
                "unknown": [name],
                "nearest": near,
                "known": list(known),
                "site": self.declared_at,
            },
        )
