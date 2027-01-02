"""The health line of a part that moves trailing edge first (design 19.29).

The lattice sheds its wake from the trailing edge, with the steady Kutta condition there.
`walree1999` (wake model) takes the criteria of `katz1991` for that condition; two of them:
the angle of attack does not exceed the stall angle, and the velocity normal to the surface at
the trailing edge is small against the speed of advance. When the trailing edge of a strip goes
ahead of its leading edge, the flow at the strip is more than 90 degrees from its chord: the
wake would leave an edge that is not the downstream edge, so the model does not hold. This is a
statement about the model, with no threshold from a measurement. The stall angle, which comes
far before 90 degrees, needs the section tables of stage 3 (design section 11.2 and stage 3).

Measured on the reference boat with the aft yaw joint at +0.35 rad (design 19.28, "Limits"):
at 90.1 and 91.1 degrees the loads are still the normal ones; at 95 to 105 degrees a captive
case gives loads 16 to 2,200 times those of a normal case on the reference, and with
`free_wake_m=None` from about 93 degrees the loads of a march grow step by step (with the
default free wake this was not seen; README, the limits of the free wake). The run goes on
(design section 6, rule 13); the line says that the result is outside the model.

The check is on the host, in fp64, the same for the two engines. For each strip: the chord from
the middle of the leading corners of its first ring (a quarter of a panel aft of the leading
edge, `Layout.corners`) to the middle of its trailing-edge nodes, moved by the joint angles of
the step, and the velocity of the middle of its trailing edge from the body velocities. The
rate of a joint, a flap angle and a gust are not counted. There is no tolerance: with no
forward speed each strip is near 90 degrees, and the parts in the line then follow the sign of
a small angle (design 19.29).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import ClassVar, Literal, NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._cross import cross
from hydrosandbox.handles import Signal
from hydrosandbox.health import HealthLine, Kind, at_step
from hydrosandbox.solver.drag_tables import StripDrag, StripTables, read_strip_drag
from hydrosandbox.solver.hinge import HINGE_CAUSES, FlapMoments
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.lift_tables import (
    StripLift,
    StripStall,
    effective_incidence,
    read_factors,
    strip_attached_incidence,
)

FLOW_FROM_TRAILING_EDGE = "flow from the trailing edge of {parts}: outside the lattice model"
FLOW_FROM_TRAILING_EDGE_KIND = Kind("flow_from_trailing_edge")
"""The kind of `FLOW_FROM_TRAILING_EDGE`. Its subject: the names of the parts, in the order of
the text. No number."""

SECTION_STALL_KIND = Kind("section_stall")
"""The kind of a `DragCheck` line of the event `"stall"` (three forms of words, one for each lift
setting of the solve). Its subject: the part and the strips (text), in the order of the text. Its
number: the distance of the worst strip past its limit (`DragEvent`: in rad for the effective
incidence, else in units of the lift coefficient)."""
SECTION_REYNOLDS_KIND = Kind("section_reynolds")
"""The kind of a `DragCheck` line of the event `"reynolds"` (two forms of words). Subject: as
`SECTION_STALL_KIND`. Number: the distance past the limit of the axis, in log10 of the Reynolds
number (the values of `DragEvent`)."""
SECTION_FLAP_KIND = Kind("section_flap")
"""The kind of a `DragCheck` line of the event `"flap"` (two forms of words). Subject: as
`SECTION_STALL_KIND`. Number: the distance past the limit of the flap axis, in rad."""

_SECTION_KINDS: Mapping[str, Kind] = MappingProxyType({
    "stall": SECTION_STALL_KIND, "reynolds": SECTION_REYNOLDS_KIND, "flap": SECTION_FLAP_KIND})
"""The kind of each event of `DragEvent.kind`."""

HINGE_LIFT_OUTSIDE_KIND = Kind("hinge_lift_outside")
"""The kind of a `HingeCheck` line of the cause `"lift"`. Its subject: the part, the flap (the
name of its thing) and the strips (text), in the order of the text. No number."""
HINGE_BORROWED_CELL_KIND = Kind("hinge_borrowed_cell")
"""The kind of a `HingeCheck` line of the cause `"borrowed"`. Subject: as
`HINGE_LIFT_OUTSIDE_KIND`. No number."""
HINGE_FLAP_OUTSIDE_KIND = Kind("hinge_flap_outside")
"""The kind of a `HingeCheck` line of the cause `"flap"`. Subject: as `HINGE_LIFT_OUTSIDE_KIND`.
No number."""
HINGE_REYNOLDS_OUTSIDE_KIND = Kind("hinge_reynolds_outside")
"""The kind of a `HingeCheck` line of the cause `"reynolds"`. Subject: as
`HINGE_LIFT_OUTSIDE_KIND`. No number."""

_HINGE_KINDS: Mapping[str, Kind] = MappingProxyType({
    "lift": HINGE_LIFT_OUTSIDE_KIND, "borrowed": HINGE_BORROWED_CELL_KIND,
    "flap": HINGE_FLAP_OUTSIDE_KIND, "reynolds": HINGE_REYNOLDS_OUTSIDE_KIND})
"""The kind of each cause of `HingeEvent.cause` (`solver.hinge.HINGE_CAUSES`)."""

type Moved = tuple[NDArray[np.float64], NDArray[np.float64]]
"""The chord (S, 3) and the middle of the trailing edge (S, 3) of each strip, body axes."""


class ChordCheck:
    """The strips of a layout that move trailing edge first (module docstring)."""

    def __init__(self, lay: Layout) -> None:
        strips = len(lay.te_ring)
        first = np.empty(strips, dtype=np.int64)
        leading = np.flatnonzero(lay.ring_chord_index == 0)
        first[lay.ring_strip[leading]] = leading
        # The corners 0 and 1 of a ring are its leading corners (`Layout.corners`).
        self._trailing = lay.te_nodes.mean(axis=1)
        self._chord = self._trailing - lay.corners[first, :2].mean(axis=1)
        self._group = lay.ring_group[lay.te_ring]
        self._strip_part = lay.strip_part
        self._names = lay.part_names
        self._layout = lay

    def _moved(self, angles: Mapping[Signal, float], cache: dict[tuple[float, ...], Moved]
               ) -> Moved:
        """The chord and the middle of the trailing edge of each strip at the joint angles of
        `angles`. One frame tree for each set of joint angles; `cache` keeps them for one
        call (a cache on the object would grow with each march)."""
        lay = self._layout
        joints = {signal: float(angles.get(signal, 0.0)) for signal in lay.joint_signals}
        key = tuple(joints.values())
        if key not in cache:
            poses = [lay.frames.motion(frame, joints) for frame in lay.group_frames]
            rotation = np.array([pose.rotation for pose in poses]).reshape(-1, 3, 3)
            position = np.array([pose.position_m for pose in poses]).reshape(-1, 3)
            turn = rotation[self._group]
            chord = np.einsum("sij,sj->si", turn, self._chord)
            trailing = np.einsum("sij,sj->si", turn, self._trailing) + position[self._group]
            cache[key] = (chord, trailing)
        return cache[key]

    def strips(self, nu: NDArray[np.float64], angles: Mapping[Signal, float],
               cache: dict[tuple[float, ...], Moved] | None = None) -> NDArray[np.bool_]:
        """(S,): True for a strip whose trailing edge goes ahead of its leading edge, at the
        body velocities `nu` (6,) and the joint angles `angles` (a missing angle is 0)."""
        chord, trailing = self._moved(angles, {} if cache is None else cache)
        velocity = nu[:3] + cross(nu[3:], trailing)
        return np.einsum("si,si->s", velocity, chord) > 0.0

    def parts(self, nu: NDArray[np.float64], angles: Mapping[Signal, float],
              cache: dict[tuple[float, ...], Moved] | None = None) -> tuple[str, ...]:
        """The names of the lifting parts with a strip of `strips`, in the order of the layout.
        No part at rest."""
        found = np.unique(self._strip_part[self.strips(nu, angles, cache)])
        return tuple(self._names[index] for index in found)

    def steps(self, nu: NDArray[np.float64], angles: Sequence[Mapping[Signal, float]]
              ) -> tuple[tuple[str, ...], ...]:
        """`parts` of each step of a march: `nu` (N, 6) and the N mappings `angles`. The poses
        of a set of joint angles are made one time for the march and are not kept after it."""
        cache: dict[tuple[float, ...], Moved] = {}
        return tuple(self.parts(row, step, cache) for row, step in zip(nu, angles, strict=True))


def captive_line(parts: Sequence[str]) -> tuple[HealthLine, ...]:
    """The health line of one step or of a captive case (`FLOW_FROM_TRAILING_EDGE_KIND`, the
    parts as its subject): none when `parts` is empty. A march gives it the step of each step
    (`health.at_step`)."""
    if not parts:
        return ()
    return (FLOW_FROM_TRAILING_EDGE_KIND.line(
        FLOW_FROM_TRAILING_EDGE.format(parts=", ".join(parts)), subject=tuple(parts)),)


class DragEvent(NamedTuple):
    """One health event of the section drag at one step: `kind` (`"stall"`, `"reynolds"` or
    `"flap"`), the part, its strips (the index in the part, in the order of the lattice), the
    worst `value` and the `limit` that it passes."""

    kind: str
    part: str
    strips: tuple[int, ...]
    value: float
    limit: float


class DragCheck:
    """The health lines of the section drag (design 19.36, "Health lines").

    A table has a range of the lift coefficient (the incidence sweep), an axis of the Reynolds
    number and an axis of the flap angle. The drag takes the end value outside each of them
    (`read_strip_drag`). This check says where that happens, for each part:

    - `"stall"`: the lift coefficient of a strip is outside the range of its table. The lift
      of the lattice has no stall: the lattice lift goes on, and only the drag is limited.
      With the lift factors (part A, `lift` `"factors"`) the line says that the lift
      factors have no stall.
      With the table coupling (part B, `lift` `"coupled"`, ruling R16 of the lift-corrections
      plan) the test is on the effective incidence of the strip, not on its lift coefficient:
      with B converged the lift coefficient is a value of the table, so it does not leave the
      lift range of the table past the stall. A strip whose `alpha_e`
      (`lift_tables.effective_incidence`, with the summed corrections `D` of B) is outside the
      attached branch of its table gives the line: from the incidence of the smallest lift of
      the sweep to the incidence of the largest, at the Reynolds number and the flap angle of
      the strip (`lift_tables.strip_attached_incidence`; the rule of `drag_tables.branch_of`,
      so the incidence range that the drag branch covers). The line says that the strip is past
      the stall incidence or the end of its table (a table that rises to its end has its limit
      there), that the lift follows the table (lift coupling), that this is checked on one
      wing in steady flow up to stall, and past it with the stall delay of a time march on one wing
      and one rudder in pitch (`docs/validation/dynamic_stall.md`), and that the drag is read at the
      same incidence. The
      two engines give the same text (this method). No source: no paper of the corpus gives a stall
      test for a time march with part B; the limit is the choice of R16, and the linear read
      of the limit incidences between the Reynolds and flap nodes and their mix with
      `strip_mix` are a numerical choice. Cost if wrong: a wrong limit gives the stall line too
      early or too late; the loads do not change (it is a text and a host check).
    - `"reynolds"`: the Reynolds number of a strip is outside the axis of its table. With the
      lift factors the line says that the factors take their value at the limit too: part A
      reads them with the same Reynolds number and the same tables (lift-corrections design
      6.2, no new line).
    - `"flap"`: the flap angle of a strip is outside the axis of its table. A strip with no
      flap reads its table at flap angle 0. When that table has a hinge (the strip of a flapped
      foil outside its flap, or a part with no flap whose section has only a hinged table:
      ruling F11 of the plan `2026-11-27-force-balance`), 0 can be outside the flap axis (travel
      limits that do not hold 0), and the strip gets this line too. With the table coupling
      (`"coupled"`) the line also says that the lift of part B uses the linear flap efficiency
      of the fit past the limit (`lift_tables.flap_past_axis`, ruling R22 of the
      lift-corrections plan). It is a text only: the event is the one of the drag, so the two
      engines give it with no other read.

    The check is on the host, in fp64, for the two engines. A strip with no onset is not
    checked. With `"coupled"` on the reference engine it reads the factors of part A again
    (`read_factors`) and the summed corrections `D` of each strip that the engine gives
    (`lift_incidence`), and the limit incidences of `StripLift.attached_rad` (made at build).
    On the Warp engine the graph makes the stall test of each strip (`StripStall`: `alpha_e`,
    the limits and the flag, in fp32; ruling R18 of the lift-corrections plan) and the check
    takes it as it is: no read of the tables on the host at a step. The text is the same. A
    strip at a limit (within the fp32 resolution) can have another flag than on the reference.

    A step with no event is found first by a short test (a call of Task 10 of the plan
    `2026-11-27-force-balance`, for the step time of `advance`; the lines do not change). The
    range of the lift coefficient that `read_strip_drag` gives for a strip is a mean of the
    ranges of the cells of its two tables, with weights that are not negative. So it holds the
    range from the largest lower end to the smallest upper end of those cells. A step whose
    strips all have a lift coefficient inside that inner range (with a margin of
    `INNER_MARGIN`), a Reynolds number and a flap angle inside the axes, has no event, and the
    table is not read.
    """

    INNER_MARGIN = 1e-9
    """The margin of the short test, in units of the lift coefficient: it is far above the
    round-off of the mean of the ranges (about 1e-16)."""

    def __init__(
        self, lay: Layout, tables: StripTables, *, lift: Literal["lattice", "factors", "coupled"],
        coupling: StripLift | None = None,
    ) -> None:
        """`lift`: `Solve.lift`, the lift setting of the solve. With `"lattice"` and `"factors"`
        it changes the text of the lines only. With `"coupled"`, `coupling` is the lift record
        of the strips (`lift_tables.strip_lift`) and the stall test is on the effective
        incidence (class docstring); `"coupled"` with no record is refused (`ValueError`)."""
        if lift == "coupled" and coupling is None:
            raise ValueError('DragCheck: lift="coupled" needs the lift record (coupling)')
        self._layout = lay
        self._tables = tables
        self._factors = lift != "lattice"
        self._lift = lift
        self._coupling = coupling if lift == "coupled" else None
        self._local = np.empty(len(lay.strip_part), dtype=np.int64)
        for index in range(len(lay.part_names)):
            rows = np.flatnonzero(lay.strip_part == index)
            self._local[rows] = np.arange(len(rows))
        # The two tables of a strip: the axes of a table count where its weight is not zero.
        weight = np.stack((tables.strip_mix < 1.0, tables.strip_mix > 0.0), axis=1)
        table = tables.strip_table
        self._re_low = np.where(weight, tables.log_re0[table], np.inf).min(axis=1)
        self._re_high = np.where(
            weight, tables.log_re0[table] + tables.dlog_re[table] * (tables.n_re[table] - 1.0),
            -np.inf).max(axis=1)
        self._flap_low = np.where(weight, tables.flap0[table], np.inf).min(axis=1)
        self._flap_high = np.where(
            weight, tables.flap0[table] + tables.dflap[table] * (tables.n_flap[table] - 1.0),
            -np.inf).max(axis=1)
        # The inner range of the lift coefficient of each strip, over all the cells that a read
        # can take of its two tables (a table with fewer cells repeats its last one).
        floor = np.full(len(table), -np.inf)
        ceiling = np.full(len(table), np.inf)
        for strip, pair in enumerate(table):
            for t in pair:
                cells = (slice(0, int(tables.n_flap[t])), slice(0, int(tables.n_re[t])))
                floor[strip] = max(floor[strip], float(tables.cl_low[t][cells].max()))
                ceiling[strip] = min(ceiling[strip], float(tables.cl_high[t][cells].min()))
        self._cl_floor = floor + self.INNER_MARGIN
        self._cl_ceiling = ceiling - self.INNER_MARGIN

    def _events(
        self, drag: StripDrag, flap: NDArray[np.float64],
        incidence: NDArray[np.float64] | None = None, stall: StripStall | None = None,
    ) -> tuple[DragEvent, ...]:
        """The events of one step: `drag` of the step, the flap angles `flap` (F,) in the
        order of `Layout.flap_signals` and, with `"coupled"`, the summed corrections of part B
        `incidence` (S,) that the solve of the step used, or the stall test `stall` of the Warp
        graph (then the test reads no table on the host). `"coupled"` with neither is refused
        (`ValueError`): an engine that runs B must give one."""
        lay, tables = self._layout, self._tables
        strip_flap = np.append(np.asarray(flap, dtype=np.float64), 0.0)[lay.strip_flap]
        speed = np.asarray(drag.strip_speed_ms)
        cl = np.asarray(drag.strip_cl)
        moving = speed > 0.0
        re_low, re_high = self._re_low, self._re_high
        flap_low, flap_high = self._flap_low, self._flap_high
        # The short test (class docstring); `log_re` as `read_strip_drag` makes it.
        log_re = np.log10(np.maximum(
            np.abs(speed.astype(np.float64)) * lay.strip_chord_m / tables.viscosity_m2s, 1e-300
        ))
        coupling = self._coupling
        # With "coupled": the stall test on the effective incidence (class docstring).
        stall_test: tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.bool_]] | None = None
        if coupling is not None:
            if stall is not None:
                # The values of the Warp graph (ruling R18): no host read of the tables.
                alpha_e = np.asarray(stall.alpha_e, dtype=np.float64)
                alpha_low = np.asarray(stall.low, dtype=np.float64)
                alpha_high = np.asarray(stall.high, dtype=np.float64)
                past = np.asarray(stall.past, dtype=bool)
            elif incidence is not None:
                alpha_e, lift_re = effective_incidence(
                    coupling, cl, speed, lay.strip_chord_m, strip_flap,
                    read_factors(coupling, speed, lay.strip_chord_m), incidence)
                alpha_low, alpha_high = strip_attached_incidence(coupling, lift_re, strip_flap)
                past = moving & ((alpha_e > alpha_high) | (alpha_e < alpha_low))
            else:
                raise ValueError("DragCheck: lift=\"coupled\" needs the summed corrections of "
                                 "part B of the step (lift_incidence) or its stall test")
            stall_test = (alpha_e, np.where(alpha_e > alpha_high, alpha_high, alpha_low), past)
            in_range = ~past
        else:
            in_range = (cl > self._cl_floor) & (cl < self._cl_ceiling)
        inside = ~moving | (in_range & (log_re >= re_low) & (log_re <= re_high))
        # Each strip: a strip with no flap reads flap angle 0 (a table with no hinge has the
        # flap axis 0 only, so it is inside).
        inside &= (strip_flap >= flap_low) & (strip_flap <= flap_high)
        if inside.all():
            return ()
        _, low, high, log_re = read_strip_drag(tables, cl, speed, lay.strip_chord_m, strip_flap)
        # (kind, value, limit, outside); `value - limit` is the excess of each outside strip.
        stall_kind = stall_test or (cl, np.where(cl > high, high, low),
                               moving & ((cl > high) | (cl < low)))
        tests = (
            ("stall", *stall_kind),
            ("reynolds", log_re, np.where(log_re > re_high, re_high, re_low),
             moving & ((log_re > re_high) | (log_re < re_low))),
            ("flap", strip_flap, np.where(strip_flap > flap_high, flap_high, flap_low),
             (strip_flap > flap_high) | (strip_flap < flap_low)),
        )
        events: list[DragEvent] = []
        for index, name in enumerate(lay.part_names):
            in_part = lay.strip_part == index
            for kind, value, limit, outside in tests:
                rows = np.flatnonzero(in_part & outside)
                if len(rows) == 0:
                    continue
                worst = rows[np.argmax(np.abs(value[rows] - limit[rows]))]
                events.append(DragEvent(
                    kind, name, tuple(int(n) for n in self._local[rows]),
                    float(value[worst]), float(limit[worst]),
                ))
        return tuple(events)

    def _text(self, event: DragEvent) -> str:
        strips = ", ".join(str(n) for n in event.strips)
        where = f"{event.part}, strip {strips}" if len(event.strips) == 1 else (
            f"{event.part}, strips {strips}")
        if event.kind == "stall" and self._lift == "coupled":
            return (
                f"{where}: effective incidence {np.rad2deg(event.value):.3g} deg is past the "
                "stall incidence or the end of the section table, limit "
                f"{np.rad2deg(event.limit):.3g} deg; the lift follows the table (lift coupling), "
                "checked on one wing in steady flow up to stall, and past it with a stall delay on "
                "one wing and one rudder in pitch; the drag is read at the same incidence"
            )
        if event.kind == "stall":
            no_stall = {
                "lattice": "the lift of the lattice has no stall",
                "factors": "the lift factors have no stall",
            }[self._lift]
            return (
                f"{where}: lift coefficient {event.value:.3g} is outside the range of the "
                f"section table, limit {event.limit:.3g}; the drag takes its value at the limit; "
                f"{no_stall}"
            )
        if event.kind == "reynolds":
            taken = (
                "the drag and the lift factors take their value" if self._factors
                else "the drag takes its value"
            )
            return (
                f"{where}: Reynolds number {10.0**event.value:.3g} is outside the axis of the "
                f"section table, limit {10.0**event.limit:.3g}; {taken} at the limit"
            )
        past = ("; the lift of part B uses the linear flap efficiency of the fit past the limit"
                if self._lift == "coupled" else "")
        return (
            f"{where}: flap angle {np.rad2deg(event.value):.3g} deg is outside the axis of the "
            f"section table, limit {np.rad2deg(event.limit):.3g} deg; the drag takes its value "
            f"at the limit{past}"
        )

    def _line(self, event: DragEvent) -> HealthLine:
        """The health line of `event`: the kind of its event, the part and the strips as its
        subject, and the distance of its worst value past the limit as its number (in the values
        of `DragEvent`)."""
        return _SECTION_KINDS[event.kind].line(
            self._text(event), subject=(event.part, *(str(n) for n in event.strips)),
            number=abs(event.value - event.limit))

    def captive_lines(
        self, drag: StripDrag, flap: NDArray[np.float64],
        incidence: NDArray[np.float64] | None = None, stall: StripStall | None = None,
    ) -> tuple[HealthLine, ...]:
        """The health lines of one step or of a settled case: one for each part and kind of
        event. `flap` (F,) is the angle of each flap in rad, in the order of
        `Layout.flap_signals`. `incidence` (S,): the summed corrections of part B, or `stall`
        (S,) each: the stall test of the Warp graph (one of them is needed with `"coupled"`,
        else not read). A march gives its lines with `step_lines`."""
        return tuple(self._line(event) for event in self._events(drag, flap, incidence, stall))

    def step_lines(
        self, drag: StripDrag, flap: NDArray[np.float64],
        incidence: NDArray[np.float64] | None = None, stall: StripStall | None = None,
    ) -> tuple[HealthLine, ...]:
        """The health lines of each step of a march, as step lines of their step
        (`health.at_step`; the step is the row of the march, ruling H3): `drag` with the axis of
        the steps first, `flap` (K, F), and `incidence` (K, S) or `stall` (K, S) each (one is
        needed with `"coupled"`, else not read)."""
        flap = np.asarray(flap, dtype=np.float64).reshape(len(drag.strip_cl), -1)
        lines: list[HealthLine] = []
        for k in range(len(drag.strip_cl)):
            step = StripDrag(drag.strip_drag_n[k], drag.part_wrench[k], drag.strip_cl[k],
                             drag.strip_speed_ms[k])
            lines.extend(at_step(self.captive_lines(
                step, flap[k],
                None if incidence is None else np.asarray(incidence)[k],
                None if stall is None else StripStall(*(np.asarray(v)[k] for v in stall)),
            ), k))
        return tuple(lines)


class HingeEvent(NamedTuple):
    """One health event of the hinge value at one step: the cause (one of `HINGE_CAUSES`), the
    part, the flap (the name of its thing) and the strips (the index in the part, in the order
    of the lattice) that read the value at an end value or from a borrowed cell."""

    cause: str
    part: str
    flap: str
    strips: tuple[int, ...]


class HingeCheck:
    """The health lines of the hinge value of a flap (design "The hinge moment of a flap").

    A cell of a hinge branch has its own range of the lift coefficient; a table has its own
    Reynolds and flap axes, and cells that borrow the arrays of a cell near them. The reading
    takes the end value outside a range or an axis, and uses the borrowed arrays of a cell with
    no value of its own. `FlapMoments.causes` says where and why. This check gives one line for
    each part, flap and cause of one step (a run line; `advance` makes it a line of its step).

    The check is on the host, in fp64, for the two engines. A strip with no flap is not checked.
    """

    def __init__(self, lay: Layout) -> None:
        self._layout = lay
        self._local = np.empty(len(lay.strip_part), dtype=np.int64)
        for index in range(len(lay.part_names)):
            rows = np.flatnonzero(lay.strip_part == index)
            self._local[rows] = np.arange(len(rows))

    def _events(self, causes: NDArray[np.bool_]) -> tuple[HingeEvent, ...]:
        lay = self._layout
        events: list[HingeEvent] = []
        if not causes.any():
            return ()
        for index, name in enumerate(lay.part_names):
            for flap, signal in enumerate(lay.flap_signals):
                here = (lay.strip_part == index) & (lay.strip_flap == flap)
                for column, cause in enumerate(HINGE_CAUSES):
                    rows = np.flatnonzero(here & causes[:, column])
                    if len(rows):
                        events.append(HingeEvent(
                            cause, name, signal.part, tuple(int(n) for n in self._local[rows])
                        ))
        return tuple(events)

    _WHY: ClassVar[dict[str, str]] = {
        "lift": "the lift coefficient is outside the range of a cell of the hinge table; the "
                "hinge value is the end value of that cell",
        "borrowed": "the reading uses a cell of the hinge table with no hinge value of its own; "
                    "the cell holds the value of the nearest cell that has one",
        "flap": "the flap angle is outside the flap axis of the hinge table; the hinge value is "
                "the value at the end node",
        "reynolds": "the Reynolds number is outside the Reynolds axis of the hinge table; the "
                    "hinge value is the value at the end node",
    }

    @staticmethod
    def _text(event: HingeEvent) -> str:
        strips = ", ".join(str(n) for n in event.strips)
        where = f"{event.part}, flap {event.flap}, " + (
            f"strip {strips}" if len(event.strips) == 1 else f"strips {strips}")
        return f"{where}: {HingeCheck._WHY[event.cause]}"

    def captive_lines(self, moments: FlapMoments) -> tuple[HealthLine, ...]:
        """The health lines of one step: one for each part, flap and cause with a strip that
        reads at an end value or from a borrowed cell, with the kind of its cause and the part,
        the flap and the strips as its subject. `moments` is the value of
        `flap_section_moments` of the step."""
        return tuple(
            _HINGE_KINDS[event.cause].line(
                self._text(event),
                subject=(event.part, event.flap, *(str(n) for n in event.strips)))
            for event in self._events(moments.causes))
