"""The solve settings (design 6.8): one object for the mesh, the flow and the viscous drag.

`Solve` holds the time step one time, the reference speed and the speed range, the counts of
the lattice of each lifting part (`PartMesh`), the settings of the ring wake, the water density,
the section tables with the transition setting and the viscosity, and the engine. It gives
three ids (design 6.6; craft-in-Python design: the time step and the speeds are in the mesh id
and in the flow id):

- `mesh_id`: `dt_s`, `reference_speed_ms`, `speed_range_ms`, `step_ratio_limits`, the given
  part counts (`parts`) and the sampling settings (`loft_tolerance`, `solid_cuts`,
  `solid_tolerance`). The mesh reads them: the gate `step_ratio` reads the step and the speed
  range, the rule of `Solve.part` reads the step and the reference speed, and the shape that the
  mesh reads is `Shape.sampled(solve.sampling)`. A sampling setting at its default is not in the
  id and not in the document: so the mesh id of a solve from before these settings does not
  move.
- `flow_id`: `dt_s`, `reference_speed_ms`, `speed_range_ms`, `te_fraction`, `wake_length_m`,
  `wake_core`, `free_wake_m`, `density_kgm3`, `engine` and the free-surface settings
  (`free_surface`, `wave_table`, `wave_min_speed_ms`). The engine reads them. `wave_table` and
  `wave_min_speed_ms` at their default (None) are not in the id and not in the document.
  `free_surface` at `"none"` (unbounded water, the behaviour of before these settings) is not in
  the id and not in the document, and a document with no `free_surface` field reads as `"none"`
  (`_ABSENT` of `hydrosandbox.project.document`), not as the default `"wave"`: so the flow id of
  a solve from before these settings does not move. With `free_surface="wave"` the id holds the
  key of the table (`wave_table.stored_key` of the file of `wave_table`, or of
  `wave_table.DEFAULT_FILE` when it is None) in place of the path (plan ruling P3, carry C3):
  two paths to one table give one id, and a result of one table never stands for a result of
  another. The key is read when the id is first asked (the id and `Solve.wave_table_key` are
  kept); with no table file the id holds the text `"no table at <path>"` (the build then stops
  with `MissingWaveTable`). A build whose table has another key than the kept one is
  refused (`simulator.wave_setup`). With `"none"` and `"image"` the table is not read and the
  path text stays in the id as given.
- `viscous_id`: the digest of each table, `transition`, `viscosity_m2s`, and with tables `lift`
  and `lift_passes` (always in the id, also at their defaults). With no tables
  nothing reads `transition` and `viscosity_m2s`, but a change of them still changes this id
  (design 6.8 puts them in it). With `tables="kept"` it holds the text `"kept"` and the version
  of the table maker (`TABLE_MAKER_VERSION`) in place of the digests. The simulator replaces
  `"kept"` with the kept tables when it is built (`hydrosandbox.solver.table_jobs`): the id of
  its solve then holds their digests, as for the same tables given by hand. With
  `lift="coupled"` and a table of our maker it holds `STALL_RULE_VERSION` too: the lift of that
  table is corrected when it is read (`hydrosandbox.definition.section_stall`).

The name of a device is in no id. The mesh id is an id of the settings, not of the counts that
the rule gives: a given count equal to the value of the rule makes another mesh id. The given
part counts go into the id in the order of their part names, so the order in which they are
given does not change it.

The rule of `Solve.part` ties the chordwise ring count to the time step. `walree1999` §5.2 ties
the time step to the chordwise panel: Δt = c / (N·U). So N = c / (U·Δt), rounded and kept in
2 to 12, with c the mean chord of the shape of the part (`Shape.mean_chord_m`). The span length
of a part is the length of the leading-edge line of its shape (`Shape.length_m`).
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field
from functools import cached_property
from types import MappingProxyType
from typing import Any, Final, Literal, cast

import numpy as np

from hydrosandbox._checks import (
    check_items,
    check_positive,
    check_range,
    check_real,
    check_type,
    is_real,
    refused,
)
from hydrosandbox._site import caller_site
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import Foil, LiftingPart
from hydrosandbox.definition.section_stall import STALL_RULE_VERSION, corrected
from hydrosandbox.definition.section_table import (
    SETTINGS,
    TABLE_MAKER_VERSION,
    SectionTable,
    same_hinge,
)
from hydrosandbox.definition.shape import SOLID_CUTS, Sampling, Shape
from hydrosandbox.errors import DuplicateName, UnknownKeys, nearest
from hydrosandbox.store import Store

_CHORDWISE_LIMITS = (2, 12)
"""Smallest and largest chordwise count that the rule of `Solve.part` gives. A first setting of
a mesh guard, not physics, with no source in the corpus: 2 is the least count for a hinge on a
ring edge (and the `chordwise_min` gate), 12 keeps a real-time mesh small."""

TIP_INSET = 0.25
"""The default free tip width over the strip width (`PartMesh.tip_inset`). `walree1999` §2.5,
after Hough 1976: "the optimum free tip width is a quarter of the vortex element width when the
vortex elements have a constant width". Design 19.11, item 1a. The lattice puts it at the free
ends only, not at a junction end (design 19.17, rule A; `hydrosandbox.mesh.lattice`)."""

LEAST_STRIPS = 16
"""The default least strip count of a part (`PartMesh.least_strips`). `walree1999` §3.2
conclusions: "For all uncambered planform cases considered in this Section, N=4 and M=16 are
required for errors less than 1% in lift and 2% in induced drag" (one rectangular foil and one
swept, tapered foil, each alone); the same conclusions ask for "at least 32 chordwise vortex
elements and 16 spanwise vortex elements" for cambered or flapped sections. Design 19.13, item 3.
The rule of `Solve.part` gives 16 to a foil and `STRUT_LEAST_STRIPS` to a strut."""

STRUT_LEAST_STRIPS = 8
"""The least strip count that the rule of `Solve.part` gives to a strut (design 19.17, rule B;
design 19.18, correction 9). `walree1999` §3.2 conclusions: "If 4 chordwise (N) vortex elements
are selected, 8 spanwise vortex elements are required for the same accuracy" (1 % in lift and
2 % in induced drag, for rectangular planforms with uncambered sections); §3.4: "Per foil part,
4 chordwise (N=4) and 8 spanwise (M=8) vortex elements were used". Two limits: a strut can have
fewer than 4 chordwise rings (2 and 3 on the struts of the MiniPOC and of the reference boat),
and then the source does not cover it fully; and a strut with two free ends (rule A) also gets
8. The reading of this design for a strut that stands on a foil: one half of a foil with its
image in that foil."""

WAKE_CORE = 1.0
"""The core diameter of a wake segment over the size of its wake element, `delta_v` of
`walree1999` §5.2: "a practical value for the vortex core diameter or desingularization
parameter is delta_v = 1.0" (the practical value of the source)."""

TE_FRACTION_RANGE = (0.2, 0.3)
"""`katz1991` §13.12: the aft edge of each trailing-edge ring is at 0.2 to 0.3 of the path that
the trailing edge covered in the last step. `FlowSettings` and `Solve` refuse a value
outside."""

ENGINES: Final = MappingProxyType({"warp": "warp-fp32", "reference": "reference-numpy"})
"""The engines of `Solve.engine`, the one list of engine names: `"warp"`, the GPU engine in fp32
(the default), and `"reference"`, the fp64 NumPy reference on the host (design 19.27, decision 1).
The value is the name of the engine in `Simulator.document()` and in the `made_by` of a result
and of a trim."""

LOFT_TOLERANCE = 1e-3
"""The default `Solve.loft_tolerance`: a fraction of the mean chord of the part. A setting of the
sampling of a shape that is not typed (design 6.2; `hydrosandbox.mesh.loft.tolerance_eta`), not
physics, with no source in the corpus. Its source is a measure on the MiniPOC from its two files
(stage 3, Task 4 report): at 1e-3 the spanwise distance of the loft from the shape is below the
chordwise distance of the loop of the loft (40 points: 1.7e-3 to 3.6e-3 of the mean chord) on
each part; the loft volume of the elevator is then 7e-4 below the volume at 1e-6, against 4e-3
for the 40 points of the loop. At 1e-2 the elevator volume is 2.2e-3 below; 1e-4 needs 125
stations on the elevator in place of 43 for a change of 6e-4.

The limit is in metres: the tolerance times the mean chord of the part, the same at each station.
On a tapered part a small tip chord so gets a larger spanwise error as a fraction of its own
chord (the mean chord over the tip chord times the tolerance), while the chordwise error of the
loop scales with the local chord. The comparison above holds for the part as a whole, not at
each station."""

SOLID_TOLERANCE = 0.01
"""The default `Solve.solid_tolerance`: a fraction of the mean chord of the part (ruling W5 of
the stage 3 plan: what the 40 stations by hand of the kitefoil meet)."""

KEPT: Final = "kept"
"""The value of `Solve.tables` that asks for the kept drag tables (design 6.5)."""

SAMPLING_FIELDS = ("loft_tolerance", "solid_cuts", "solid_tolerance")
"""The sampling settings of a `Solve` (design 6.8). The document of a solve leaves out each one
at its default (`hydrosandbox.project.document`)."""

FREE_SURFACES = ("none", "image", "wave")
"""The values of `Solve.free_surface` (free-surface design section 6): `"none"`, unbounded water;
`"image"`, the negative image of all vorticity about the calm-water plane; `"wave"`, the image
and the steady wave part. `hydrosandbox.solver.surface` gives the same tuple."""

SURFACE_FIELDS = ("free_surface", "wave_table", "wave_min_speed_ms")
"""The free-surface settings of a `Solve` (free-surface design section 6; plan rulings P3, P4).
The document of a solve leaves out `wave_table` and `wave_min_speed_ms` at their default, and
`free_surface` at `"none"`, the value that a document with no field means
(`hydrosandbox.project.document`, `_ABSENT`; the default is `"wave"`, decision D1). So a saved
solve of before stays byte-equal and keeps its flow id, and the flow id does not hold one of
these values."""

SEA_SURFACES = ("plane", "calm")
"""The values of `Solve.sea_surface` (sea design 6.3): `"plane"`, the wave plane of the sea in
the wave part; `"calm"`, the calm plane (the sea acts on the flow with no plane)."""

SEA_FIELDS = ("sea_surface",)
"""The sea settings of a `Solve`. The document leaves out `sea_surface` at its default, and
`flow_id` holds it only when it is not the default, so a solve of before keeps its flow id
(the pattern of `solid_cuts`)."""

LOW_SPEED_FIELDS = ("straight_wake_below_ms",)
"""The low-speed setting of a `Solve` (SiFly take-off design, section 3). The document and the
flow id hold it only when it is not None (the pattern of `SEA_FIELDS`)."""

VENTILATIONS = ("off", "on")
"""The values of `Solve.ventilation` (ventilation design, 2026-12-26)."""

VENTILATION_FIELDS = ("ventilation",)
"""The ventilation setting of a `Solve`. The document and the flow id hold it only when it is not
`"off"` (the pattern of `SEA_FIELDS`)."""

FAR_WAKE_FIELDS = ("wake_merge",)
"""The setting of the merged rows of the far wake. A document with no field means 0 (each row, the
behaviour of before it; `hydrosandbox.project.document`, `_ABSENT`), and the default is 0.2: the
document and the flow id hold it when it is not 0 (the pattern of `free_surface`)."""

_MESH_FIELDS = (
    "dt_s", "reference_speed_ms", "speed_range_ms", "parts", "step_ratio_limits", *SAMPLING_FIELDS
)
_FLOW_FIELDS = (
    "dt_s",
    "reference_speed_ms",
    "speed_range_ms",
    "te_fraction",
    "wake_length_m",
    "wake_core",
    "free_wake_m",
    "density_kgm3",
    "engine",
    *SURFACE_FIELDS,
    *SEA_FIELDS,
    *LOW_SPEED_FIELDS,
    *FAR_WAKE_FIELDS,
    *VENTILATION_FIELDS,
)
LIFT_FIELDS = ("lift", "lift_passes")
"""The lift settings of a `Solve` (lift-corrections design 6.5). The document leaves out each one
at the value that a document with no field means (`"factors"` and 2,
`hydrosandbox.project.document`), so a saved solve of before stays byte-equal. The
viscous id holds them only with tables (`Solve._layer_id`)."""

LIFT_MODES = ("lattice", "factors", "coupled")
"""The values of `Solve.lift`."""

_VISCOUS_FIELDS = ("tables", "transition", "viscosity_m2s", *LIFT_FIELDS)
"""The fields of the document of a `Solve` in each of its three ids."""
_KEPT_IDS = ("mesh_id", "flow_id", "viscous_id", "wave_table_key")
"""The values that a `Solve` keeps after their first ask (`functools.cached_property`): its three
ids and the wave table key that the flow id reads with `free_surface="wave"`. A pickle or a copy
holds none of them (`Solve.__getstate__`)."""


def check_wake_core(owner: str, value: object, site: str) -> float:
    """`value` as the core factor `delta_v` of design 19.15: a finite real number, 0 or more. A
    value below 0 is refused (`InvalidDefinition`, with the field, the value and the site)."""
    factor = check_real(owner, "wake_core", value, site)
    if factor < 0.0:
        raise refused(
            owner,
            f"wake_core={factor:g} is below 0; give 0 (no core) or more (walree1999 §5.2: "
            "delta_v = 1.0)",
            site,
            field="wake_core",
            value=factor,
        )
    return factor


def check_free_wake(owner: str, value: object, site: str) -> float | None:
    """`value` as the free-wake length of design 19.31, rule 3: None, or a real number of 0 or
    more that is finite or `math.inf`. Each other value is refused (`InvalidDefinition`, with the
    field, the value and the site)."""
    if value is None:
        return None
    number = float(value) if is_real(value) else math.nan  # type: ignore[arg-type]
    if math.isnan(number) or number < 0.0:
        raise refused(
            owner,
            f"free_wake_m={value!r} is not None, 0 or a length in m, or math.inf",
            site,
            field="free_wake_m",
            value=value,
        )
    return number


def check_wake_merge(owner: str, value: object, site: str) -> float:
    """`value` as the share of the merged far wake: a real number from 0 to 1. Each other value
    is refused (`InvalidDefinition`, with the field, the value and the site)."""
    share = check_real(owner, "wake_merge", value, site)
    if not 0.0 <= share <= 1.0:
        raise refused(
            owner,
            f"wake_merge={share:g} is not a share from 0 (each wake row) to 1",
            site,
            field="wake_merge",
            value=share,
        )
    return share


def _check_counts(owner: str, counts: PartMesh | PartChange) -> None:
    """Check each count of `counts` (a `PartMesh` or a `PartChange`) that is not None, and set
    it to its plain type: `int` for `chordwise` and `least_strips`, `float` for the others."""
    site = counts.declared_at
    count = counts.chordwise
    if count is not None:
        if isinstance(count, bool) or not isinstance(count, int | np.integer) or count < 1:
            raise refused(
                owner, f"chordwise={count!r} must be an integer >= 1", site, field="chordwise"
            )
        object.__setattr__(counts, "chordwise", int(count))
    least = counts.least_strips
    if least is not None:
        if isinstance(least, bool) or not isinstance(least, int | np.integer) or least < 1:
            raise refused(
                owner,
                f"least_strips={least!r} must be an integer >= 1 (16 from walree1999 §3.2, 1 for "
                "no least count)",
                site,
                field="least_strips",
            )
        object.__setattr__(counts, "least_strips", int(least))
    aspect = counts.max_ring_aspect
    if aspect is not None:
        aspect = check_positive(owner, "max_ring_aspect", aspect, site)
        object.__setattr__(counts, "max_ring_aspect", aspect)
    inset = counts.tip_inset
    if inset is not None:
        inset = check_real(owner, "tip_inset", inset, site)
        if not 0.0 <= inset < 1.0:
            raise refused(
                owner,
                f"tip_inset={inset:g}: tip_inset is the free tip width over the strip width: 0 "
                "for no inset, 0.25 from walree1999 §2.5, below 1",
                site,
                field="tip_inset",
                value=inset,
            )
        object.__setattr__(counts, "tip_inset", inset)


@dataclass(frozen=True)
class PartMesh:
    """The lattice counts of one lifting part.

    - `chordwise`: the number of rings along the chord, 1 or more.
    - `max_ring_aspect`: the widest ring of a span segment is not wider than this times the
      mean ring chord of the part (the mean chord over `chordwise`). The default 4.0 is a first
      setting of a mesh guard, not physics, with no source in the corpus.
    - `tip_inset`: the free tip width over the strip width, from 0 to below 1. At each free tip
      (an end station that is not a junction end) the outermost ring edge is `tip_inset` strip
      widths inside the tip (`hydrosandbox.mesh.lattice`). The default `TIP_INSET` (0.25) is from
      `walree1999` §2.5; 0 gives no inset. The source changes the free tip width to put the
      trailing vortex lines of two foils in line; only 0.25 has a source as a value.
    - `least_strips`: 1 or more. It sets the strip limit `Shape.length_m / least_strips` (the
      span length over `least_strips`): no strip is wider than this (with the limit of
      `max_ring_aspect`). The count rule is `L / (n + t * tip_inset) <= limit` for a segment of
      length `L` with `t` free tips, so with a `tip_inset` of 0.5 or more a part can get one
      strip less than `least_strips`; the default inset gives the count. The default
      `LEAST_STRIPS` (16) is from `walree1999` §3.2; 1 gives the count of `max_ring_aspect`
      only. Design 19.13, item 3.
    """

    chordwise: int
    max_ring_aspect: float = 4.0
    tip_inset: float = TIP_INSET
    least_strips: int = LEAST_STRIPS
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        _check_counts("part mesh", self)


@dataclass(frozen=True)
class PartChange:
    """Some of the counts of one lifting part: the store of `Solve.with_part` for a part that
    `Solve.parts` gives no `PartMesh` for. A count that is None takes the value of the rule of
    `Solve.part`. The fields and their checks are those of `PartMesh`. Internal: a solve keeps
    it in a private field, not in `Solve.parts`."""

    chordwise: int | None = None
    max_ring_aspect: float | None = None
    tip_inset: float | None = None
    least_strips: int | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        _check_counts("part mesh", self)


@dataclass(frozen=True)
class Solve:
    """The solve settings of a craft: the mesh, the flow and the viscous drag (design 6.8).

    The mesh:

    - `dt_s`: the time step, s. The rule of `part` sets the chordwise ring count for it, and the
      engine steps with it.
    - `reference_speed_ms`: the speed of the rule of `part` and of the test solve of a GPU build
      (`Simulator.fp32_difference`).
    - `speed_range_ms`: the speeds of use, low < high. The gate `step_ratio` reads it, a step of
      `advance` outside it gets a health line, and its low end sets the wake buffer of the GPU
      engine.
    - `parts`: the counts of a lifting part by part name (`PartMesh`), or None. A part that is
      not in it gets the counts of the rule of `part`. It holds `PartMesh` records only: the
      counts that `with_part` gives for a part with no `PartMesh` (some counts, the others from
      the rule) are in a private field, and `part` reads them.
    - `step_ratio_limits`: the limits of U·Δt over the trailing ring chord; the gates use them.

    The flow (the ring wake of `katz1991` §13.12):

    - `te_fraction`: the part of the path of the trailing edge in one step at which the aft
      corners of the trailing-edge rings are put, inside 0.2 to 0.3, on the node line (design
      19.23 rule D): the size is `katz1991` §13.12, the direction has no source.
    - `wake_length_m`: the length of the wake of a march behind each trailing edge, or None:
      the distance along body x from the foremost to the aftmost trailing edge of the lifting
      parts (at zero joint angles), plus 2 times the largest span of the lattice of a lifting
      part. So the wake of each part reaches 2 lattice spans behind the last surface (design
      9.3: "a resolved wake of 1.5 to 2 spans behind the last surface"; `alvarez2024a` §IV.A:
      the lift converged after about two span-distances). A free tip width makes a lattice
      shorter than its part, so this is less than 2 spans of the part: 1.94 on the reference
      boat (lattice 0.776 m, part 0.8 m), 1.78 for a part of four strips, 1.60 for two strips
      and 1.33 for one strip (two free tips at 0.25). A captive case uses a straight wake of
      100 lattice spans in its place. A march cuts its last wake row at this length: the wake
      ends exactly at `wake_length_m` on its nearest line (design 19.33; the place of the cut
      inside a row, the nearest line and the one fraction for the row have no source).
    - `wake_core`: `delta_v` of `walree1999` §5.2, one setting for the wake core and the
      junction core. The wake core (design 19.15): the core diameter of a wake segment over the
      size of its wake element; the wake segments have a solid-body core at the collocation
      points of the other lifting parts (the control points of the source) and at the middles
      of their bound segments (the loads; a choice of this design with no source, design
      19.16). The junction core (design 19.17, rule C; no source, the reference is the flat T
      of design 19.17): at the middles of the chordwise bound segments only (the loads; design
      19.19, decision 1, no source), a bound segment of another lifting part has the same core
      law, with the smaller radius of the two segments (`kernels.bound_core`); the circulation
      does not change. Default 1.0, the practical value of the source (`WAKE_CORE`); the source
      also says: "For a larger delta_v value the induced velocity reduces too much". 0 gives
      neither core; a value below 0 is refused. No upper limit is set.
    - `free_wake_m`: the free wake of design 19.31. In a march, after the loads of each step, a
      free wake node moves by `dt * v`, with `v` the velocity at the node that the bound rings,
      the wake rings and the patch triangles induce (`katz1991` §13.12, "each vortex must move
      with the local stream velocity"). The limit is the x of the aftmost trailing-edge node of
      the lifting parts minus `free_wake_m` (design 19.31, rule 3). A node moves by `weight *
      dt * v`: the weight is 0 at and behind the limit, 1 two wake rows or more ahead of it, and
      linear between (design 19.31, amendment 2; the ramp has no source).
      The values: 0 (the default), a length in m, `math.inf` (each node is free), or
      None (no node moves: the wake of design 19.25). With 0 the wake of a front part is free
      up to the trailing edge of the aftmost part, so an aft foil gets the full effect of the
      sheet that sinks ahead of it (record item 15 of stage 2a, the GPU engine, a settled
      march at 6 m/s: the elevator Fz of the reference boat is 72.991 N with 0, 72.821 N with
      0.4, 72.794 N with `math.inf` and 75.77 N with None). A limit on the free length has a
      source (`godo2023` §2.5.2, `willis2006` §5.2.3); the place of the limit at the aftmost
      trailing edge has no source. With 0 a node moves only when it is ahead of the
      aftmost trailing-edge node of the craft (one x for the whole craft): in forward motion
      a craft with each trailing-edge node at one body x has no free node, but the inner span
      of a swept wing alone has free nodes. When its trailing edge is at one body x, the wake of
      the aftmost part does not move.
      On a step with `nu[0] <= 0` no node is free, with
      each value (rule 9 of design 19.31, amendment 1; no source: a fall back to the wake of
      design 19.25). Limit: after a reverse that leaves wake nodes ahead of the aftmost
      trailing edge, the first forward steps have free nodes, also on a lone wing (1.611 N of
      229 N after 10 steps at -1 m/s; 87.644 N after 3 steps at -6 m/s, on each engine).
      Reverse is not valid with either wake; a rule here has no source. A captive case keeps a
      straight wake for each value. A value that is not None, a number of 0 or more, or
      `math.inf` is refused.
    - `wake_merge`: the merged rows of the far wake (`solver.reference.far_wake`; `leishman2006`
      section 10.5, `willis2006` section 5.2.3). In a march, the sums over the wake read a few
      rows far behind the craft as one row. A merged row is not longer than this share of its
      distance behind the aftmost trailing edge. The default 0.2 is a choice with no source,
      set by the measured error (`docs/validation/step_time.md`). 0: the sums read each row.
      A captive case does not read it.
    - `density_kgm3`: the water density. It moves to the sea record when the sea arrives
      (stage 6, with the waves).
    - `free_surface`: the calm-water plane (free-surface design, stage 5). `"wave"` (the
      default, decision D1): the image and the steady wave part of `morch1992`
      (`solver.reference.waves`, `solver.device.surface`). `"image"`: the negative image of
      all vorticity about the plane (`young2003` eq. 19-21: the limit of an infinite Froude
      number). `"none"`: unbounded water (the validation wings and the checks of stages 2 and 3
      use it). With `"image"` and `"wave"` a trim needs the height pin `flight.height`, and a
      captive or a prescribed case needs `pose=` with the height and the attitude; a captive
      case takes its incidence as pitch, not as a vertical velocity (decision D3). Both engines
      have the image, the cut of the lifting parts at the plane and the wave part. A saved solve
      document with no `free_surface` field reads as `"none"`.
    - `wave_table`: the path of the wave table file (a text), or None (the default full table
      of `wave_table.DEFAULT_FILE`; plan ruling P3). Read with `free_surface="wave"` only: a
      missing table stops the build with the command that makes it
      (`scripts/make_wave_table.py`).
    - `wave_min_speed_ms`: the lowest speed of the wave part, a number above 0, or None (the
      build computes it from the range of the table; plan ruling P4). Read with
      `free_surface="wave"` only.
    - `engine`: `"warp"` (the default: the GPU, fp32 flow) or `"reference"` (the fp64 NumPy
      reference on the host, the test oracle; no GPU). The device is an argument of `hs.build`.

    The viscous drag (design 19.36):

    - `tables`: the section tables (`SectionTable`) given by hand, the text `"kept"`, or None:
      no section drag, no junction drag and no pod drag. Two tables may not have one `section`
      and one `hinge_x_over_c`. The simulator takes, for each strip, the tables of the sections
      around it when it is built. With `"kept"` the tables are the kept results of the step of
      design 6.5 (`hs.tables_needed`, `scripts/make_tables.py`): the build reads the table of
      each airfoil of the craft from the store that it gets (`hs.build(..., store=...)`) and
      refuses with the list of the missing tables and the command that makes them.
    - `transition`: the setting that the simulator reads: `"tripped"` (the default; the
      transition is forced at `trip_x_over_c` on the two sides) or `"free"` (`n_crit` of the
      table).
    - `viscosity_m2s`: the kinematic viscosity of the water, 1.189e-6 m2/s (design 19.36). The
      Reynolds number of a strip is `U c / viscosity_m2s`.
    - `lift`: the lift of the strips when `tables` is given (lift-corrections design 6.5).
      `"lattice"`: the lift of the vortex lattice, no correction. `"factors"`: part A, one
      pass, the slope, the flap efficiency and the zero-lift angle of each strip from its
      section table, with no stall. `"coupled"` (the default): part A, then part B, the lift of
      the table read at the induced incidence, so the lift stalls with the table. A table of our
      maker stalls too high, so part B reads it with its highest lift brought to a rule from
      tests (`hydrosandbox.definition.section_stall`). The lift tables use `transition`. With `tables=None` the field has
      no effect and is not in the viscous id.
    - `lift_passes`: the `K` of part B, an int of 1 or more (the default is 2). Read for
      `lift="coupled"` only.

    The sampling of a shape that is not typed (design 6.2, 6.8; rulings W5 and W13 of the stage
    3 plan). `sampling` gives the three settings as one record (`Sampling`); the mesh asks
    `part.shape.sampled(solve.sampling)` one time for each lifting part (`Shape.sampled`). A
    typed shape gives itself, so these settings change no number of a typed part:

    - `loft_tolerance`: the tolerance of the loft stations that the mesh adds on a shape that is
      not typed, a fraction of the mean chord of the part (`LOFT_TOLERANCE`, 1e-3). A typed part
      adds no station by it.
    - `sea_surface`: the plane that a sea acts on in the wave part: `"plane"` (the default) or
      `"calm"` (sea design 6.3). It is a flow setting. At the default it is not in the document.
    - `straight_wake_below_ms`: a flight has a straight wake, new at each step, below this
      forward speed, and the wake of a march above it (`hydrosandbox.sim.low_speed`; it can then
      start at rest, `Simulator.rest_state`). None (the default): the wake of a march at each
      speed. The value has no source. A captive or a prescribed case and a trim do not read it.
      It is a flow setting. At the default it is not in the document.
    - `ventilation`: the air on the struts and the foils of a flight
      (`hydrosandbox.sim.ventilation`). `"off"` (the default): no air. `"on"`: air starts and
      returns at limits that are fitted to measured starts and returns. It needs section tables,
      `lift` not `"lattice"` and `free_surface` not `"none"`; else the build is refused. The start
      of a strut is a best estimate for a clean, smooth surface, not a safe limit: a rough one
      starts at half the angle or less, a start in waves was measured 2 to 7 degrees earlier, and
      smooth struts have a scatter of a factor 1.24. So read `stay_ratio` of
      `Outputs.ventilation` too: above 1, air can stay if something starts it. The other limits:
      `docs/validation/ventilation.md`. A captive or a prescribed case and a trim have no air. It
      is a flow setting. At the default it is not in the document.
    - `solid_cuts`: the rule that chooses the cuts of a solid shape
      (`hydrosandbox.cad.solid_file`). `"lattice"`: the mesh reads the exact shape, which cuts
      the solid at each place that a reader asks: the lattice lines, and also the places of the
      junction search (about 656 on a shape that is not ruled) and of the loft (ruling X3).
      `"tolerance"` (the default): a set of cuts chosen so that the straight blend between two
      cuts is within `solid_tolerance` of the solid (a fraction of the mean chord), measured by
      the kernel at three places of each interval and at the two chord ends of its middle cut,
      each within 0.75 of the tolerance (a promise at these places only: a chord of the solid
      longer than the blend's at the trailing edge, with its kink near a cut, can pass with an
      edge miss up to 1.5 x the tolerance, and the gate does not see it); the mesh reports the
      distance at other places as the gate `source_distance`. Use `"lattice"` only for a solid
      that cuts in less than about 50 ms (design 6.1): a cut of the kitefoil file takes 57 to
      133 ms and an open of it 2.1 s (stage 3 inventory C.2), so `"lattice"` there costs minutes
      for each mesh with no kept cuts; `"tolerance"` makes its three parts in about 70 s with
      no kept cuts (217 cuts: the rule, the gate and the strip sections; the first build of
      `docs/validation/stage3.md`) and in about 0.3 s with them. A
      stated limit of `"lattice"`: the drag tables read the airfoils of the first set of cuts
      (`Shape.airfoils` of the exact shape: 9 cuts normal to the span axis, slanted at a tip
      that bends), not the cuts at the lattice lines and not the strip sections of the blend.
      The choice is a setting and not a measure of time, because a clock read cannot be an input
      of a kept result (rule K0). Another text is refused.
    - `solid_tolerance`: the largest distance of the straight blend between two cuts of a solid
      from the solid, a fraction of the mean chord of the part (ruling W5; `SOLID_TOLERANCE`,
      0.01). Above 0.

    The document of a `Solve` with tables holds, for each table, its keys and its `digest` and
    no array: a table is a file, and the digest tells which one was used. `from_document` does
    not read such a document back.

    `parts` is a read-only mapping, in the order of the part names. Give it as a mapping of part
    name to `PartMesh`. An empty mapping is None. A name given two times raises `DuplicateName`.
    Read the counts of a part with `part`. Change the counts of one part with `with_part`, and
    other fields with `with_`. Each of the two gives a copy with the line of its call as the
    declaration site, so that an error of a changed setting names that line. `with_(parts=...)`
    gives the counts of all the parts again: the counts of an earlier `with_part` go.
    `dataclasses.replace(solve, parts=...)` is not the same: it keeps the counts of an earlier
    `with_part` for each part name that the new `parts` does not give (a name in both raises
    `DuplicateName`). Use `with_` to change `parts`.

    The document of a solve and its mesh id hold the given counts of `parts` and of `with_part`
    in one list of `(name, record)` pairs, in the order of the part names (a `PartMesh` or the
    internal record of `with_part`).
    """

    dt_s: float
    reference_speed_ms: float
    speed_range_ms: tuple[float, float]
    _: KW_ONLY
    parts: Mapping[str, PartMesh] | None = None
    step_ratio_limits: tuple[float, float] = (0.5, 2.0)
    # 0.2: the lower end of the range of `katz1991` §13.12, chosen from the Wagner case of stage
    # 2a (2-D stand-in, 8 rings; bisplinghoff1955 eq. 5-369): at U t / c = 0.5 the lift is
    # 4.76 % above the Wagner function with 0.2, 7.09 % with 0.25 and 9.07 % with 0.3. The trend
    # of these three values suggests a smaller difference below 0.2, but no run below 0.2 exists
    # and a value below 0.2 is outside the source.
    te_fraction: float = 0.2
    wake_length_m: float | None = None
    wake_core: float = WAKE_CORE
    free_wake_m: float | None = 0.0
    wake_merge: float = 0.2
    density_kgm3: float = 1025.0
    free_surface: Literal["none", "image", "wave"] = "wave"
    wave_table: str | None = None
    wave_min_speed_ms: float | None = None
    tables: tuple[SectionTable, ...] | Literal["kept"] | None = None
    transition: Literal["tripped", "free"] = "tripped"
    viscosity_m2s: float = 1.189e-6
    lift: Literal["lattice", "factors", "coupled"] = "coupled"
    lift_passes: int = 2
    engine: Literal["warp", "reference"] = "warp"
    loft_tolerance: float = LOFT_TOLERANCE
    solid_cuts: Literal["tolerance", "lattice"] = "tolerance"
    solid_tolerance: float = SOLID_TOLERANCE
    sea_surface: Literal["plane", "calm"] = "plane"
    straight_wake_below_ms: float | None = None
    ventilation: Literal["off", "on"] = "off"
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)
    _changes: Mapping[str, PartChange] | None = field(default=None, repr=False)
    """The counts of `with_part` for the parts that `parts` gives no `PartMesh` for, by part
    name, in the order of the names, or None. Internal: `part`, the document and the mesh id
    read it."""

    def __post_init__(self) -> None:
        site = self.declared_at
        owner = "Solve"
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
        object.__setattr__(self, "parts", _parts(owner, self.parts, site))
        object.__setattr__(self, "_changes", _change_records(owner, self._changes, site))
        both = sorted(set(self.parts or ()) & set(self._changes or ()))
        if both:
            raise DuplicateName(
                f"{owner}: two part meshes for the part {both[0]!r}, declared at {site}",
                data={"owner": owner, "names": both, "site": site},
            )
        fraction = check_real(owner, "te_fraction", self.te_fraction, site)
        low, high = TE_FRACTION_RANGE
        if not low <= fraction <= high:
            raise refused(
                owner,
                f"te_fraction={fraction:g} is outside the range of `katz1991` §13.12 ({low:g} to "
                f"{high:g})",
                site,
                field="te_fraction",
                value=fraction,
            )
        object.__setattr__(self, "te_fraction", fraction)
        if self.wake_length_m is not None:
            length = check_positive(owner, "wake_length_m", self.wake_length_m, site)
            object.__setattr__(self, "wake_length_m", length)
        object.__setattr__(self, "wake_core", check_wake_core(owner, self.wake_core, site))
        object.__setattr__(self, "free_wake_m", check_free_wake(owner, self.free_wake_m, site))
        object.__setattr__(self, "wake_merge", check_wake_merge(owner, self.wake_merge, site))
        density = check_positive(owner, "density_kgm3", self.density_kgm3, site)
        object.__setattr__(self, "density_kgm3", density)
        if not isinstance(self.free_surface, str) or self.free_surface not in FREE_SURFACES:
            raise refused(
                owner,
                f"free_surface={self.free_surface!r} is not a setting; give one of "
                f"{FREE_SURFACES}",
                site,
                field="free_surface",
                value=self.free_surface,
            )
        if self.wave_table is not None and (
            not isinstance(self.wave_table, str) or not self.wave_table
        ):
            raise refused(
                owner,
                f"wave_table={self.wave_table!r} is not the path of a wave table file; give a "
                "path as a text, or None (the default full table)",
                site,
                field="wave_table",
                value=repr(self.wave_table),
            )
        if self.wave_min_speed_ms is not None:
            speed = check_positive(owner, "wave_min_speed_ms", self.wave_min_speed_ms, site)
            object.__setattr__(self, "wave_min_speed_ms", speed)
        if self.tables is not None and self.tables != KEPT:
            object.__setattr__(self, "tables", _tables(owner, self.tables, site))
        if not isinstance(self.transition, str) or self.transition not in SETTINGS:
            raise refused(
                owner,
                f"transition={self.transition!r} is not a setting; give one of {SETTINGS}",
                site,
                field="transition",
                value=self.transition,
            )
        viscosity = check_positive(owner, "viscosity_m2s", self.viscosity_m2s, site)
        object.__setattr__(self, "viscosity_m2s", viscosity)
        if not isinstance(self.lift, str) or self.lift not in LIFT_MODES:
            raise refused(
                owner,
                f"lift={self.lift!r} is not a lift setting; give one of {LIFT_MODES}",
                site,
                field="lift",
                value=self.lift,
            )
        passes = self.lift_passes
        if isinstance(passes, bool) or not isinstance(passes, int) or passes < 1:
            raise refused(
                owner,
                f"lift_passes={passes!r} is not an int of 1 or more",
                site,
                field="lift_passes",
                value=passes,
            )
        if not isinstance(self.engine, str) or self.engine not in ENGINES:
            raise refused(
                owner,
                f'engine={self.engine!r} is not an engine; give "warp" (the GPU, the default) or '
                '"reference" (the fp64 NumPy reference on the host)',
                site,
                field="engine",
                value=self.engine,
            )
        for label in ("loft_tolerance", "solid_tolerance"):
            value = check_positive(owner, label, getattr(self, label), site)
            object.__setattr__(self, label, value)
        if not isinstance(self.sea_surface, str) or self.sea_surface not in SEA_SURFACES:
            raise refused(
                owner,
                f"sea_surface={self.sea_surface!r} is not a setting; give \"plane\" (the wave "
                "plane of the sea, the default) or \"calm\" (the calm plane)",
                site,
                field="sea_surface",
                value=self.sea_surface,
            )
        if not isinstance(self.ventilation, str) or self.ventilation not in VENTILATIONS:
            raise refused(
                owner,
                f"ventilation={self.ventilation!r} is not a setting; give "
                "\"off\" (no ventilation, the default) or \"on\"",
                site,
                field="ventilation",
                value=self.ventilation,
            )
        if self.straight_wake_below_ms is not None:
            speed = check_positive(owner, "straight_wake_below_ms", self.straight_wake_below_ms,
                                   site)
            object.__setattr__(self, "straight_wake_below_ms", speed)
        if not isinstance(self.solid_cuts, str) or self.solid_cuts not in SOLID_CUTS:
            raise refused(
                owner,
                f"solid_cuts={self.solid_cuts!r} is not a rule; give \"tolerance\" (the cuts that "
                "the solid_tolerance needs, the default) or \"lattice\" (the cuts at the lattice "
                "lines)",
                site,
                field="solid_cuts",
                value=self.solid_cuts,
            )

    def __hash__(self) -> int:
        return hash((self.mesh_id, self.flow_id, self.viscous_id))

    @property
    def sampling(self) -> Sampling:
        """The sampling settings (`loft_tolerance`, `solid_cuts`, `solid_tolerance`) as one
        record: what `Shape.sampled` takes (ruling W13 of the stage 3 plan)."""
        return Sampling(self.loft_tolerance, self.solid_cuts, self.solid_tolerance)

    def __getstate__(self) -> dict[str, object]:
        # `pickle` and `copy` cannot copy a read-only mapping: the state holds a plain dict. The
        # kept ids are not in the state: a copy makes them again at its first ask, so a pickle
        # that other code loads gives the ids of that code.
        state = dict(self.__dict__)
        for name in _KEPT_IDS:
            state.pop(name, None)
        for name in ("parts", "_changes"):
            value = state.get(name)
            if value is not None:
                state[name] = dict(cast(Mapping[str, object], value))
        return state

    def __setstate__(self, state: dict[str, object]) -> None:
        for name, value in state.items():
            object.__setattr__(self, name, value)
        for name in ("parts", "_changes"):
            value = getattr(self, name, None)
            if value is not None:
                object.__setattr__(self, name, MappingProxyType(dict(value)))

    def __str__(self) -> str:
        """The solve as text for a person: the time step, the speeds and the engine on the first
        line; then one line for each other setting that is not at its default, and one line for
        each part with given counts (the counts of `with_part` with the words "the others from
        the rule"). The text of `repr` is the full record."""
        low, high = self.speed_range_ms
        head = (
            f"solve: dt_s {self.dt_s:g} s, reference speed {self.reference_speed_ms:g} m/s, "
            f"speed range {low:g} to {high:g} m/s, engine {self.engine}"
        )
        lines = [head]
        shown = ("dt_s", "reference_speed_ms", "speed_range_ms", "engine", "parts", "tables",
                 *LIFT_FIELDS)
        for item in dataclasses.fields(self):
            if item.name in shown or item.name.startswith("_") or not item.compare:
                continue
            value = getattr(self, item.name)
            if value != item.default:
                lines.append(f"  {item.name}: {_text(value)}")
        if self.tables == KEPT:
            lines.append("  tables: kept (the drag tables of the store)")
        elif self.tables is not None:
            names = ", ".join(table.name for table in self.tables)
            lines.append(f"  tables: {len(self.tables)} ({names})")
        if self.tables is not None:
            unit = "pass" if self.lift_passes == 1 else "passes"
            passes = f", {self.lift_passes} {unit}" if self.lift == "coupled" else ""
            lines.append(f"  lift: {self.lift}{passes}")
        given = given_parts(self)
        if not given:
            lines.append("  part counts: the rule of Solve.part for each lifting part")
        for name, counts in given.items():
            values = [
                f"{label} {_text(getattr(counts, label))}"
                for label in ("chordwise", "max_ring_aspect", "tip_inset", "least_strips")
                if getattr(counts, label) is not None
            ]
            rest = "" if isinstance(counts, PartMesh) else " (the others from the rule)"
            lines.append(f"  part {name}: {', '.join(values)}{rest}")
        return "\n".join(lines)

    def with_(self, **fields: Any) -> Solve:
        """A copy of this solve with the given fields changed (keywords: the names of the
        fields of `Solve`). The copy has the line of this call as its declaration site, so an
        error of a setting of the copy names this line. The fields are checked as in
        `hs.Solve(...)`. Use `with_part` to change the counts of one part. A name that is not a
        field (also `declared_at`, which this call sets) raises `UnknownKeys` with the nearest
        name."""
        site = caller_site()
        known = tuple(item.name for item in dataclasses.fields(self) if item.init)
        known = tuple(name for name in known if name != "declared_at" and name[0] != "_")
        for name in fields:
            if name not in known:
                near = nearest(name, known)
                hint = f"; did you mean {near}?" if near is not None else ""
                raise UnknownKeys(
                    f"solve: with_ has no field {name}{hint} (the declaration site is the line "
                    f"of the call); called at {site}",
                    data={"owner": "Solve", "unknown": [name], "nearest": near,
                          "known": list(known), "site": site},
                )
        if "parts" in fields:
            fields["_changes"] = None  # the given parts are all the counts
        return dataclasses.replace(self, **fields, declared_at=site)

    @cached_property
    def mesh_id(self) -> str:
        """The identity of the mesh settings: 16 hex digits (module docstring)."""
        return self._layer_id("mesh", _MESH_FIELDS)

    @cached_property
    def flow_id(self) -> str:
        """The identity of the flow settings: 16 hex digits (module docstring)."""
        return self._layer_id("flow", _FLOW_FIELDS)

    @cached_property
    def viscous_id(self) -> str:
        """The identity of the viscous settings: 16 hex digits (module docstring)."""
        return self._layer_id("viscous", _VISCOUS_FIELDS)

    def _layer_id(self, layer: str, names: tuple[str, ...]) -> str:
        # Imported here: the document module imports this module.
        from hydrosandbox.project.document import identity, to_document

        doc = to_document(self)
        # A sampling setting at its default is not in the document (and so not in the id). Each
        # other field must be in the document: a missing one is a fault of the code (KeyError).
        # The lift fields are in the viscous id only with tables (nothing reads them without).
        # `identity` leaves a field out of a record at the value of a document with no field, so
        # the lift fields would not move the id there, and a result of the lattice lift
        # (`lift="lattice"` before this setting) would have the id of `"factors"`. So the id
        # holds the pair under the key `lift_setting`, which is not a field.
        wanted = [n for n in names if n not in LIFT_FIELDS]
        optional = (*SAMPLING_FIELDS, *SURFACE_FIELDS, *SEA_FIELDS, *LOW_SPEED_FIELDS,
                    *VENTILATION_FIELDS, *FAR_WAKE_FIELDS)
        given = {name: doc[name] for name in wanted if name in doc or name not in optional}
        if layer == "flow" and self.free_surface == "wave":
            given["wave_table"] = self.wave_table_key
        if layer == "viscous" and self.tables is not None:
            given["lift_setting"] = [self.lift, self.lift_passes]
        if layer == "viscous" and self.lift == "coupled" and self.tables is not None and (
            self.tables == KEPT or any(corrected(table.tool) for table in self.tables)
        ):
            given["stall_rule_version"] = STALL_RULE_VERSION
        if layer == "viscous" and self.tables == KEPT:
            given["table_maker_version"] = TABLE_MAKER_VERSION
        return identity({"type": "Solve", "layer": layer, **given})

    @cached_property
    def wave_table_key(self) -> str:
        """The key of the wave table of this solve that the flow id holds with
        `free_surface="wave"` (module docstring), or `"no table at <path>"`. Kept after the first
        ask, as the flow id: `hs.build` checks it against the key of the table that it loads
        (`simulator.wave_setup`), so a solve whose id was made with another table, or with no
        table, does not run."""
        from pathlib import Path

        # Imported here, the one module by name: the solver layer imports this module
        # (`solver.surface`); an exception of `tests/test_import_boundary.py`.
        # The default file is read at each call: the tests set it (`tests/wave_fixture.py`).
        from hydrosandbox.solver.wave_table import DEFAULT_FILE, stored_key

        path = DEFAULT_FILE if self.wave_table is None else Path(self.wave_table)
        key = stored_key(path)
        return key if key is not None else f"no table at {path}"

    def part(self, craft: Craft, name: str, *, store: Store | None = None) -> PartMesh:
        """The counts of the lifting part `name` of `craft`: the `PartMesh` of `parts`, or the
        rule with the counts of a `PartChange` of `parts` in place of its values.

        The rule: `chordwise = min(12, max(2, round(mean_chord_m / (reference_speed_ms *
        dt_s))))`, with the mean chord (`Shape.mean_chord_m`) of the shape that the mesh reads
        (`part.shape.sampled(self.sampling)`): the time step is tied to the chordwise panel
        (`walree1999` §5.2). `max_ring_aspect` 4.0. `tip_inset` is
        `TIP_INSET` (0.25) for each lifting part, strut or foil: the lattice puts the free tip
        width at the free ends only, so a junction end (a strut foot on a foil) gets none and the
        gate `junction_clearance` sees a strut foot (design 19.17, rule A). `least_strips` is
        `LEAST_STRIPS` (16) for a foil (`walree1999` §3.2) and `STRUT_LEAST_STRIPS` (8) for a
        strut: a strut that stands on a foil is one half of a foil with its image in that foil,
        a reading of design 19.17 (rule B).

        A `craft` that is not a `Craft`, or a `name` that is not a text, raises
        `InvalidDefinition` (with the site of this call). A name that is not a lifting part of
        `craft` raises `UnknownKeys` with the nearest name.

        `store`: the store of the kept results (`hs.store.Store(folder)`), or None, as for
        `hs.mesh`: the rule asks the sampled shape, and a solid part cuts its file for it
        (`hydrosandbox.cad.solid_file`)."""
        call = caller_site()
        check_type("Solve", "craft", craft, Craft, call)
        if not isinstance(name, str):
            raise refused("Solve", f"part name {name!r} is not a text", call, field="name")
        lifting = {part.name: part for part in craft.lifting_parts()}
        if name not in lifting:
            raise _unknown(self, name, tuple(lifting))
        part = lifting[name]
        return part_counts(self, part, lambda: part.shape.sampled(self.sampling, store=store))

    def with_part(
        self,
        name: str,
        *,
        chordwise: int | None = None,
        max_ring_aspect: float | None = None,
        tip_inset: float | None = None,
        least_strips: int | None = None,
    ) -> Solve:
        """A copy of this solve with the given counts of the part `name` changed. A count that is
        not given (None) keeps its value: the value of the `PartMesh` of `parts`, else the
        value of the rule of `part` (the copy then holds an internal record of the given counts
        for `name`). The copy has the line of this call as its declaration site. A call with no
        count raises `InvalidDefinition`. The name is checked when the solve meets a craft
        (`part`, `check_parts`).

        The mesh id is an id of the settings: a given count equal to the value of the rule
        gives another mesh id, also when the mesh is the same."""
        site = caller_site()
        if chordwise is None and max_ring_aspect is None and tip_inset is None and (
                least_strips is None):
            raise refused(
                "Solve",
                f"with_part({name!r}) gives no count; give chordwise, max_ring_aspect, tip_inset "
                "or least_strips",
                site,
                field="parts",
            )
        old = self._given(name)
        given = PartChange(chordwise, max_ring_aspect, tip_inset, least_strips, declared_at=site)
        parts = {} if self.parts is None else dict(self.parts)
        changes = {} if self._changes is None else dict(self._changes)
        if isinstance(old, PartMesh):
            parts[name] = _changed(old, given, site)
        else:
            changes[name] = given if old is None else _merged(old, given, site)
        return dataclasses.replace(
            self, parts=parts or None, _changes=changes or None, declared_at=site
        )

    def _given(self, name: str) -> PartMesh | PartChange | None:
        """The given counts of the part `name`: the `PartMesh` of `parts`, the internal
        `PartChange` of `with_part`, or None."""
        if self.parts is not None and name in self.parts:
            return self.parts[name]
        return None if self._changes is None else self._changes.get(name)



def part_counts(solve: Solve, part: LiftingPart, shape: Callable[[], Shape]) -> PartMesh:
    """The counts of the lifting part `part` (`Solve.part`), with the rule on the shape that
    `shape()` gives: the shape that the mesh reads (`Shape.sampled`). `shape` is called only when
    the rule is needed (no `PartMesh` of `parts` for the part). The mesh gives the shape that it
    keeps, so it asks `Shape.sampled` one time for each part."""
    given = given_parts(solve).get(part.name)
    if isinstance(given, PartMesh):
        return given
    site = solve.declared_at if given is None else given.declared_at
    owner = "Solve"
    speed = check_positive(owner, "reference_speed_ms", solve.reference_speed_ms, site)
    step_m = speed * check_positive(owner, "dt_s", solve.dt_s, site)
    low, high = _CHORDWISE_LIMITS
    rule = PartMesh(
        chordwise=min(high, max(low, round(shape().mean_chord_m / step_m))),
        tip_inset=TIP_INSET,
        # A strut is one half of a foil with its image (design 19.17, rule B).
        least_strips=LEAST_STRIPS if isinstance(part, Foil) else STRUT_LEAST_STRIPS,
        declared_at=site,
    )
    if given is None:
        return rule
    return _changed(rule, given, site)


def given_parts(solve: Solve) -> dict[str, PartMesh | PartChange]:
    """The given counts of `solve` by part name, in the order of the names: the `PartMesh`
    records of `parts` and the internal records of `with_part`. The document and the mesh id
    hold them in this order."""
    found: dict[str, PartMesh | PartChange] = dict(solve.parts or {})
    found.update(solve._changes or {})
    return dict(sorted(found.items()))


def _text(value: object) -> str:
    """A setting as text: a number with `:g`, a pair as "a to b", another value as `str`."""
    if isinstance(value, tuple):
        pair = cast(tuple[object, ...], value)
        return " to ".join(_text(item) for item in pair)
    if isinstance(value, float | int) and not isinstance(value, bool):
        return f"{value:g}"
    return str(value)


def _unknown(solve: Solve, name: str, known: tuple[str, ...]) -> UnknownKeys:
    """The error of the name `name` of a part that is not in `known` (the lifting parts)."""
    near = nearest(name, known)
    hint = f"; did you mean {near}?" if near is not None else ""
    return UnknownKeys(
        f"solve: the craft has no lifting part {name}{hint} (solve declared at "
        f"{solve.declared_at})",
        data={
            "owner": "Solve",
            "unknown": [name],
            "nearest": near,
            "known": list(known),
            "site": solve.declared_at,
        },
    )


def check_parts(solve: Solve, craft: Craft) -> None:
    """Refuse (`UnknownKeys`, with the nearest name) a name of `solve.parts` or of
    `solve.with_part` that is not a lifting part of `craft`: the mesh would not read its
    counts."""
    lifting = tuple(part.name for part in craft.lifting_parts())
    for name in given_parts(solve):
        if name not in lifting:
            raise _unknown(solve, name, lifting)


def _changed(base: PartMesh, change: PartChange, site: str) -> PartMesh:
    """`base` with each count of `change` that is not None in place of its value."""
    return PartMesh(
        chordwise=base.chordwise if change.chordwise is None else change.chordwise,
        max_ring_aspect=(
            base.max_ring_aspect if change.max_ring_aspect is None else change.max_ring_aspect
        ),
        tip_inset=base.tip_inset if change.tip_inset is None else change.tip_inset,
        least_strips=base.least_strips if change.least_strips is None else change.least_strips,
        declared_at=site,
    )


def _merged(base: PartChange, change: PartChange, site: str) -> PartChange:
    """`base` with each count of `change` that is not None in place of its value."""
    return PartChange(
        chordwise=base.chordwise if change.chordwise is None else change.chordwise,
        max_ring_aspect=(
            base.max_ring_aspect if change.max_ring_aspect is None else change.max_ring_aspect
        ),
        tip_inset=base.tip_inset if change.tip_inset is None else change.tip_inset,
        least_strips=base.least_strips if change.least_strips is None else change.least_strips,
        declared_at=site,
    )


def _parts(owner: str, value: object, site: str) -> Mapping[str, PartMesh] | None:
    """`value` (None, a mapping of part name to `PartMesh`, or `(name, PartMesh)` pairs) as a
    read-only mapping in the order of the part names (so the mesh id does not depend on the
    order of the given parts), or None when it is empty. A name given two times raises
    `DuplicateName`."""
    return cast(Mapping[str, PartMesh] | None, _records(owner, value, site, PartMesh))


def _change_records(
    owner: str, value: object, site: str
) -> Mapping[str, PartChange] | None:
    """`value` (None or a mapping of part name to `PartChange`) as `_parts` makes `parts`."""
    return cast(Mapping[str, PartChange] | None, _records(owner, value, site, PartChange))


def _records(
    owner: str, value: object, site: str, kind: type[PartMesh | PartChange]
) -> Mapping[str, object] | None:
    """The common part of `_parts` and `_changes`: each record must be a `kind`."""
    if value is None:
        return None
    if isinstance(value, Mapping):
        pairs = list(cast(Mapping[object, object], value).items())
    else:
        pairs = [
            tuple(check_items(owner, "parts", item, 2, site))
            for item in check_items(owner, "parts", value, None, site)
        ]
    found: dict[str, object] = {}
    for name, mesh in pairs:
        if not isinstance(name, str):
            raise refused(owner, f"parts key {name!r} is not a part name", site, field="parts")
        if not isinstance(mesh, kind):
            raise refused(
                owner,
                f"the counts of {name} are {type(mesh).__name__}, give a PartMesh",
                site,
                field="parts",
            )
        if name in found:
            raise DuplicateName(
                f"{owner}: two part meshes for the part {name!r}, declared at {site}",
                data={"owner": owner, "names": [name], "site": site},
            )
        found[name] = mesh
    ordered = dict(sorted(found.items()))
    return MappingProxyType(ordered) if ordered else None


def _tables(owner: str, value: object, site: str) -> tuple[SectionTable, ...]:
    """`value` as a tuple of section tables, with no two of one section and one hinge."""
    items = tuple(cast(Sequence[object], value)) if isinstance(value, list | tuple) else None
    if items is None or not all(isinstance(item, SectionTable) for item in items):
        raise refused(owner, 'tables must be a tuple of SectionTable, "kept" or None', site,
                      field="tables")
    tables = cast(tuple[SectionTable, ...], items)
    for number, item in enumerate(tables):
        for earlier in tables[:number]:
            if earlier.section == item.section and same_hinge(
                earlier.hinge_x_over_c, item.hinge_x_over_c
            ):
                raise refused(
                    owner,
                    f"two tables ({earlier.name!r} and {item.name!r}) have one section and "
                    f"one hinge: section {item.section}, hinge {item.hinge_x_over_c}",
                    site,
                    field="tables",
                    section=item.section,
                )
    return tables
