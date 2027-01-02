"""One flow step of the reference solver, with the ring wake of `katz1991` §13.12, and the state
between two steps (design 19.25, decisions 1 to 3 and 6 to 8).

`step(layout, settings, state, inputs)` runs one step. `FlowSettings` holds the settings of a
run, `FlowState` the state between two steps, `StepInput` the inputs of one step. `march.march`
is a loop over `step`.

One step has seven phases, in this order (the phase table of `reference/__init__.py`):

1. `geometry`: `Layout.geometry` at the angles of the step, and the onset at the collocation
   points (`collocation_onset`). With `FlowSettings.lift` (and tables), also part A of the lift
   corrections (lift-corrections design 6.2): the factors of each strip at the speed of the
   strip onset (below), read once (`lift_tables.read_factors`), and their `RingLift`
   (`kernels.ring_lift`). `collocation_onset` and `right_side` take it.
2. `wake_advance` (`march_wake`): the wake rings move with the onset of the body motion (and the
   water velocity of the sea, below); the aft corners of the trailing-edge rings go on their
   node lines (`aft_corners`, design 19.23 rule D); the wake geometry at the junctions comes
   from them (`junction.junction_wake`, design 19.23 rule E); a new wake row is made from the
   start corners `JunctionWake.lead` (`katz1991` Eq. 13.142); rows that are too far are
   dropped, and the last live row is cut at `wake_length_m` (`cut_last_row`, design 19.33).
3. `assemble`: the influence matrix of the bound rings with the new aft corners (`katz1991` Eq.
   13.143a), with the patch triangles of the junctions (`kernels.add_patch`), and its inverse.
   Used again while the joint angles, the aft corners and `wake_core` do not change (the core
   radii of the patch come from `wake_core`). The aft corners are on the node lines, so the
   chordwise bound segments of the last row are on the sides of their rings as
   `Layout.geometry` makes them.
4. `right_side`: `-(onset + wake velocity) . n` (`katz1991` Eq. 13.145); with a `RingLift`,
   the kinematic part of `kernels.kinematic_normal`.
5. `solve`: `kernels.solve`, `gamma = inverse @ right side`. With part B of the lift
   corrections (`StripLift.mode` `"coupled"`, lift-corrections design 6.3): the solve of
   part A has the incidence `state.lift_incidence` added to the added incidence of each strip;
   then `StripLift.passes` passes, each: `lift_tables.coupling_pass` on the circulation of the
   last solve, its `d_alpha` added to the incidence of the strip (the right side changes by
   `-scale * speed_ms * d_alpha` at each ring of the strip), and a solve again with the same
   inverse. A last `coupling_pass` on the last circulation gives the residual of the step
   (`StepOutput.lift_residual`; its `d_alpha` is not used). Above `COUPLING_BAND` the health
   gets `coupling_line`. The sum of the corrections is `FlowState.lift_incidence` of the next
   step. The count of passes is fixed (no early stop), as in the Warp graph.
6. `loads`: `loads.loads`, with `gamma_rate` as a backward difference (`walree1999` eq. 4.69),
   and the junctions of the step. With `FlowSettings.tables`, also the section drag of the
   strips (`drag.section_drag`, design 19.36) with the onset of the strips (below).
7. `wake_free` (`free_wake.wake_free`, design 19.31), only when `FlowSettings.free_wake_m` is
   not None and `nu[0] > 0` (rule 9 of amendment 1: no node is free on a step with no forward
   motion; no source). Then each free wake node of the step (the corners of the wake rows and
   the start corners `lead`) moves by its weight times `dt_s` times the induced velocity at the
   node of the bound rings, the wake rings and the patch triangles of the step (`katz1991`
   Eq. 13.153). The state gets the moved rows and start corners; the loads of the step do not
   change.

The calm-water plane (free-surface design 5.1, 5.2, 5.7): with `FlowSettings.free_surface` not
`"none"` each step needs `StepInput.pose`, the pose of the state at the start of the step
(`solver.surface.Pose`). Then the negative image (`reference.image`) is in each sum with a real
source: the matrix (`image.image_matrix` for the bound rings, `kernels.add_patch` with
`kernels.image_targets` for the patch triangles), the right side (the wake rings), the loads
(the bound rings, the wake rings and the patch triangles) and the free-wake convection, with the
wake-node rule of design 5.7 (`surface.WAKE_ON_PLANE`, no source). The pose is in the key of the
stored inverse. With `"none"` no code of the image or of the cut runs, and with no sea the pose
is not read (with a sea a pose that is given is checked against the plane of the sea step,
`StepInput`).

The wave part (free-surface design 5.5, `reference.waves`), with `"wave"` (`FlowSettings.wave`):
phase `right_side` gets the wave velocity at the collocation points from the circulation of the
step before (`FlowState.gamma`: one step of lag, `godo2023` eq. 16-17; zeros at the first step of
a state at rest), and phase `loads` gets the wave velocity at the segment middles from the
circulation of this step (after the passes of part B; no lag). The matrix of the march has no
wave part, so the stored inverse and its key do not change. The frame and k0 come from `nu` and
the pose of the step (`waves.wave_frame`); the sources and the receivers from the wet geometry and
the cut. The lines of the wave part (low speed, depth floor, clamped reads; `waves.wave_lines`)
are in the health of the step.

The cut at the plane (free-surface design 5.3, `reference.cut`): with a pose, phase `geometry`
cuts the geometry of the step (`cut.cut`) before phase `wake_advance`. A strut that the plane
crosses gets the wetted-span layout (`cut.wet_geometry`): the collocation points, the segment
middles, the strip points, the trailing-edge nodes (so the new wake row) and the panel areas of
the step are those of the laid-out strut. Their velocities from the motion of the joints are the
differences of the same lattice points on the uncut geometries of this step and of the last
(`FlowState.moved` stays uncut). A dry ring (the zero form of a foil or of a strut with no single
end in the water) gets an identity row, a zero column and a zero right side (`cut.dry_rows`),
also in each pass of part B; a dry strip gets no correction of part B (`d_alpha` 0, no residual:
it has no section in the water; no source). The section drag uses `Cut.strip_wet` and the
unsteady load `Cut.ring_wet`. A foil or a strut in the zero form gives the health line
`cut.FOIL_CUTS_SURFACE` or `cut.STRUT_CUTS_SURFACE`; a foil shallower than 0.25 of its chord
gives `cut.SHALLOW_PART` (`walree1999`).

Onset: the velocity of a point `r` of the body relative to the water is
`nu[:3] + nu[3:] x r`; the onset at `r` is its negative, plus the gust. Body axes.

The sea (`StepInput.sea`, a `sea_step.SeaStep`; spec 5.2, 5.3 of the sea design): at each place
where the step reads the onset (the strip points, the collocation points, the segment middles)
the onset is `body + water_velocity(sea, points)`, in this order, where a gust would be
(`walree1999` section 4.3; `martin1967` eq. 15, 17a, 52). The decay depth comes from
`sea.plane` (the wave plane or the calm plane), also with `free_surface="none"`; the time of
the sea is `sea.frame.time_s`, not `steps_done * dt_s`. A gust and a sea in one step is a
fault of the code (`ValueError`; the case refuses it before).

The onset of the strips (`strip_onset` (S, 3), the input `V` of `drag.section_drag`, design
19.36 item 1): with `p = moved.strip_point` (`Geometry.strip_point` at the angles of the step)
and `p_last = state.moved.strip_point` (the step before),
`strip_onset = onset_of_body(nu, p) + gust(p, time_s) - (p - p_last) / dt_s`: the body onset,
the gust (or the water velocity of the sea), and minus the velocity of the point from the
motion of its joint, as the velocity of the segment middles (`middle_velocity`). The last term
is zero at the first step of a state (`state.moved` None). The flap rate is not in it (no
source for the drag of a flap in an unsteady motion). Part A of the lift corrections reads its
factors at the Reynolds number of `|strip_onset|` (lift-corrections design 6.2: the speed of
the drag read).

In phase `wake_advance` the wake moves with the onset of the body motion: no gust and no
induced part. With `free_wake_m` None this is the full move of the wake (the linear wake of
`walree1999`); with a value, phase `wake_free` adds the induced part at the free nodes (design
19.31). The gust does not move the wake. The sea does: with a sea and
`FlowSettings.sea_moves_wake` True, the rows of the state and the start corners of the last
step move with the onset plus the water velocity of the sea (`walree1999` section 5.2, "Wake
roll-up effect": "adding the wave orbital velocity components to the velocity components
induced at the wake element corner points"). This is one place for the fixed and the free
wake: phase `wake_free` does not change. The aft corners of the trailing-edge rings and the
patch do not get the sea, as they do not get the gust (a stated limit of the designer).

The aft corners of the trailing-edge rings use the part of the body onset along the side of
the last panel (from the front corner of the ring to the trailing-edge node, unit vector `t`):
`te_node + te_fraction * max(0, dt_s * (onset_of_body(te_node) - node_velocity) . t) * t`
(`aft_corners`; `node_velocity` is the velocity of the node from its joint, design 19.34). On
the node line: design 19.23 rule D, no source; the size `te_fraction` of the path is of
`katz1991` §13.12.

The wake core (design 19.15, `walree1999` §5.2): the wake segments have a solid-body core at
the points of the other lifting parts (the collocation points of the right side and the segment
middles of the loads). The radii come from `kernels.march_wake_core` on the wake rows of the
step, after the rows of the step are made and cut; the right side and the loads of one step use
the same radii. `wake_core` 0 gives no core.

The junction core (design 19.17, rule C; no source, the reference is the flat T of design
19.17): the loads of each step get `junction_core=wake_core`, and `loads.loads` makes the radii
of the bound rings from the geometry that they get (the geometry of that step). The core acts at
the load points only.

Wake ring corners: the corner order of `kernels.straight_wake`. The newest row is
`[lead 0 now, lead 1 now, lead 1 of the last step, lead 0 of the last step]` (the start
corners of the last step after their move: phase `wake_free` of the last step, then
`wake_advance`). With no patch, `lead` is `[aft corner 3, aft corner 2]`: then the leading
segment of the row runs opposite to the aft segment of its trailing-edge ring, and its aft
segment runs opposite to the leading segment of the older row behind it.

The wake at a junction (design 19.23, rule E; `willis2006` §4.1): at each step the wake of the
part that ends ahead starts at the common point of the junction line (`JunctionWake.lead`), so
each row of the march starts there. The patch triangles of the step are in the matrix (as the
trailing-edge ring is): they have the circulation of the trailing-edge ring of their strip at
this step, not that of an older step as the wake rows. They are not on the right side.

One `StepWake` for each step (design 19.25, decision 4): the wake rows of the step, their core
radii, the `JunctionWake` and the core radii of its patch (`kernels.patch_core`, when
`wake_core` is above 0). The matrix, the right side and the loads of the step take it. The part
of wake ring w is `layout.strip_part[w % S]`; the part of a patch triangle is the part of its
strip. The captive solve makes the same record from the straight wake (`straight_step_wake`).

The state (design 19.25, decisions 1 and 7): `step` makes each value of the step in new arrays
and writes them into the state only when the step is done (the loads and, with `free_wake_m`
not None, the moved wake nodes are finite). A step with a fault writes nothing: the state stays
the last valid state (section 6, rule 13). `step` does not write an array of the state in
place; it puts new arrays in the state. The wake rows are the rows that exist; the reference
has no fixed capacity.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, fields
from functools import partial
from typing import TYPE_CHECKING, Any, Literal, NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import check_positive, check_real, refused
from hydrosandbox._cross import cross
from hydrosandbox._site import caller_site
from hydrosandbox.errors import MissingKeys
from hydrosandbox.handles import Signal
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.mesh.solve import (
    TE_FRACTION_RANGE,
    check_free_wake,
    check_wake_core,
    check_wake_merge,
)
from hydrosandbox.solver import stall_delay
from hydrosandbox.solver.drag_tables import StripDrag, StripTables
from hydrosandbox.solver.layout import Geometry, Layout
from hydrosandbox.solver.lift_tables import (
    COUPLING_BAND,
    StripLift,
    advance_delay,
    coupling_line,
    coupling_pass,
    lattice_cl,
    part_b_drag,
    read_factors,
    strip_pitch_rate,
)
from hydrosandbox.solver.load_slopes import SlopeFlow
from hydrosandbox.solver.reference.cut import cut, cut_lines, dry_rows, wet_geometry
from hydrosandbox.solver.reference.drag import section_drag
from hydrosandbox.solver.reference.far_wake import merged_wake
from hydrosandbox.solver.reference.free_wake import wake_free
from hydrosandbox.solver.reference.image import image_matrix, image_velocity
from hydrosandbox.solver.reference.junction import JunctionWake, junction_wake
from hydrosandbox.solver.reference.kernels import (
    RingLift,
    add_patch,
    assemble,
    image_targets,
    induced_velocity,
    kinematic_normal,
    march_wake_core,
    patch_core,
    ring_lift,
    solve,
    straight_wake,
    straight_wake_core,
)
from hydrosandbox.solver.reference.loads import Loads, loads, segment_middles
from hydrosandbox.solver.reference.wake import StepWake, check_point_part
from hydrosandbox.solver.reference.waves import (
    WaveSetup,
    wave_frame,
    wave_lines,
    wave_sources,
    wave_velocity,
)
from hydrosandbox.solver.sea_step import SeaStep, water_velocity
from hydrosandbox.solver.surface import (
    FREE_SURFACES,
    WAKE_ON_PLANE,
    WAKE_ON_PLANE_KIND,
    Pose,
    depth,
)
from hydrosandbox.solver.ventilation import AIR_PASSES, AirInput, air_pass, wet_line

if TYPE_CHECKING:
    from hydrosandbox.solver.pod_flow import PodFlow  # it reads `onset_of_body` of this module

NO_FORWARD_MOTION = "no forward motion, no wake shed"
"""The health text of a step with `nu[0] <= 0`."""
NO_FORWARD_MOTION_KIND = Kind("no_forward_motion")
"""The kind of `NO_FORWARD_MOTION`."""

NO_WAKE_LINE = ("no wake, wake_length_m={length:g} m is shorter than one wake row (said once "
                "for a run)")
"""The text of `march_wake` when the cut leaves no row (one time for a state; the two
engines)."""
NO_WAKE_KIND = Kind("no_wake")
"""The kind of `NO_WAKE_LINE`."""

FAULT_LINE = "fault, not a number in {what}"
"""The fault text of a step with a value that is not finite: `what` is `nu`, `angles`,
`gamma`, `the loads` or `the wake` (the two engines; `not_a_number_line`)."""
NOT_A_NUMBER_KIND = Kind("not_a_number", fault=True)
"""The kind of `FAULT_LINE`; the subject is `what`."""

SINGULAR_LINE = "fault, singular matrix"
"""The fault text of a step whose matrix `numpy.linalg.inv` refuses."""
SINGULAR_MATRIX_KIND = Kind("singular_matrix", fault=True)
"""The kind of `SINGULAR_LINE`."""


def not_a_number_line(what: str) -> HealthLine:
    """The fault line `FAULT_LINE` of `what` (`nu`, `angles`, `gamma`, `the loads` or `the
    wake`), with `what` as its subject."""
    return NOT_A_NUMBER_KIND.line(FAULT_LINE.format(what=what), subject=(what,))

CAPTIVE_SOLVES = 4
"""The largest count of runs of the solve (`solve.CAPTIVE_ITERATIONS` iterations each) in a captive
case (ruling P19). A numerical choice with no source: two times the measured need. When the flow is
less than about 90 degrees from the straight run of each part (the joint angle of the part
counted with its sign), 2 runs are enough on the boat and the MiniPOC up to a beam flow of the
craft with no joint angle and for a pure heave (on the host in fp32:
`controller/captive_restart.log` of the run records of plan 2026-11-24-stage2b-warp-engine; on
the device: `tests/solver/device/test_captive.py`, `FAR`). The boat at 6 m/s with the aft yaw
joint (ruling P25, `controller/limit_probe.log`; record item 14 gives the count of runs of each
case): with +0.35 rad it is in band up to a signed angle of 91.1 degrees and not at 95.1; with
+0.2 rad in band at 91.5 and not at 96.5; with -0.35 rad each leeway up to 89 degrees is in
band. Past the limit the 4 runs do not bring the residual into the band and the case gets the
residual line; the reference gives the same wrong loads there (at 95.1 degrees the largest part
force of the two engines is the same to 4 digits, 5.865e4 N). The simulator gives its own
health line for a flow more than 90 degrees from the chord of a part, on the two engines
(`sim.validity`, design 19.29). At the level of the GPU engine a reverse surge (120 and 180
degrees) does not converge (`captive_restart.log`); `hs.Captive` refuses a surge of 0 or less.

The same count sets the passes of part B of the lift corrections in a captive case on the two
engines (`simulator.captive_solve`, ruling R4 of the lift-corrections plan). It is here, in a
module that does not import Warp, so that the reference engine reads it with no Warp."""


@dataclass(frozen=True)
class FlowSettings:
    """The settings of a run of steps (design 19.25, decision 2).

    - `dt_s`: the time step, s.
    - `te_fraction`: the part of the path of the trailing edge in one step at which the aft
      corners of the trailing-edge rings are put, on the node line (design 19.23 rule D,
      `aft_corners`); the size is `katz1991` §13.12 (0.2 to 0.3), the direction has no source.
    - `wake_length_m`: a wake row is dropped when all its leading points are farther than
      `wake_length_m` from their trailing-edge nodes; the rows behind it are dropped too. Then
      the last live row is cut: the wake ends at `wake_length_m` on its nearest line
      (`cut_last_row`, design 19.33; the nearest line and the one fraction for the row have
      no source).
    - `density_kgm3`: the density of the water.
    - `wake_core`: `delta_v` of `walree1999` §5.2, the core diameter of a wake segment over the
      size of its wake element (design 19.15; `kernels.march_wake_core`), the core of the patch
      triangles of a junction (`kernels.patch_core`, design 19.23 rule E) and the `junction_core`
      of the loads (design 19.17, rule C). 0 gives no core.
    - `free_wake_m`: which wake nodes move with the flow (design 19.31, rule 3). A node moves
      by its weight times the step. The weight is 0 for a node whose body x is not more than the
      x of the aftmost trailing-edge node minus `free_wake_m`, and rises linearly to 1 over two
      wake rows (`2 * nu[0] * dt_s`) ahead of that limit (amendment 2; the ramp has no source).
      None: no node moves (the wake of design 19.25). 0: the limit is the aftmost trailing
      edge. A length in m: the limit is this distance behind it. `math.inf`: each weight is 1.
      On a step with `nu[0] <= 0` no node is free, with each value (rule 9 of amendment 1; no
      source). Sources: `godo2023` §2.5.2, `willis2006` §5.2.3. The place of the limit has no
      source.
    - `tables`: the section tables of the strips (`drag_tables.strip_tables`), or None (the
      default). With tables each step also gives the section drag of the strips
      (`StepOutput.drag`); with None it gives no drag and calls no function of the drag.
    - `lift`: the lift tables of the strips (`lift_tables.strip_lift`), or None (the default; also
      for `Solve.lift="lattice"`). With a record (and `tables`) each step applies part A of the
      lift corrections (module docstring), and with `StripLift.mode` `"coupled"` part B after
      it (phase `solve`); with None it calls no function of part A or B.
    - `free_surface`: `"none"` (the default: unbounded water), `"image"` (the negative image
      about the calm-water plane, free-surface design 5.2) or `"wave"` (the image and the wave
      part of design 5.5, `reference.waves`). With a value that is not `"none"` each step needs
      a pose (`StepInput.pose`).
    - `wave`: the wave table and the lowest speed of k0 (`waves.WaveSetup`), needed with
      `"wave"` and not read with another value.
    - `sea_moves_wake`: with a sea (`StepInput.sea`), True (the default) moves the wake with the
      water velocity of the sea too (`walree1999` section 5.2, "Wake roll-up effect"); False
      moves it with the onset of the body motion only, as a gust (the seam of check P3 of sea
      plan B; the reference engine only). Not read with no sea.

    - `pods`: the tables of the flow that the pods make at the lattice (`pod_flow.PodFlow`), or
      None (the default): no pod changes the flow.
    - `wake_merge`: the share of the merged rows of the far wake (`far_wake`): a merged row is
      not longer than this share of its distance behind the craft. 0 (the default): the sums
      read each row.

    Refused (`InvalidDefinition`, owner `FlowSettings`, with the field and `declared_at`):
    `dt_s`, `wake_length_m` or `density_kgm3` that is not a finite number > 0, `te_fraction`
    outside 0.2 to 0.3, `wake_core` that is not a finite number of 0 or more, `free_wake_m` that
    is not None, 0 or a length in m, or `math.inf`, `free_surface` that is not one of
    `surface.FREE_SURFACES`, `free_surface="wave"` with no `wave`, `sea_moves_wake` that is not
    a bool, `wake_merge` that is not 0 to 1. The numbers are stored as floats.
    """

    dt_s: float
    te_fraction: float
    wake_length_m: float
    density_kgm3: float
    wake_core: float
    free_wake_m: float | None
    tables: StripTables | None = None
    lift: StripLift | None = None
    free_surface: Literal["none", "image", "wave"] = "none"
    wave: WaveSetup | None = None
    sea_moves_wake: bool = True
    pods: PodFlow | None = None
    wake_merge: float = 0.0
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        owner, site = "FlowSettings", self.declared_at
        for label in ("dt_s", "wake_length_m", "density_kgm3"):
            object.__setattr__(self, label, check_positive(owner, label, getattr(self, label),
                                                           site))
        fraction = check_real(owner, "te_fraction", self.te_fraction, site)
        low, high = TE_FRACTION_RANGE
        if not low <= fraction <= high:
            raise refused(
                owner,
                f"te_fraction={fraction:g} is not inside {low:g} to {high:g} (katz1991 §13.12)",
                site,
                field="te_fraction",
                value=fraction,
            )
        object.__setattr__(self, "te_fraction", fraction)
        object.__setattr__(self, "wake_core", check_wake_core(owner, self.wake_core, site))
        object.__setattr__(self, "free_wake_m", check_free_wake(owner, self.free_wake_m, site))
        object.__setattr__(self, "wake_merge", check_wake_merge(owner, self.wake_merge, site))
        if not isinstance(self.free_surface, str) or self.free_surface not in FREE_SURFACES:
            raise refused(
                owner,
                f"free_surface={self.free_surface!r} is not a setting; give one of "
                f"{FREE_SURFACES}",
                site,
                field="free_surface",
                value=self.free_surface,
            )
        if not isinstance(self.sea_moves_wake, bool):
            raise refused(
                owner,
                f"sea_moves_wake={self.sea_moves_wake!r} is not a bool; give True or False",
                site,
                field="sea_moves_wake",
                value=repr(self.sea_moves_wake),
            )
        if self.free_surface == "wave" and not isinstance(self.wave, WaveSetup):
            raise refused(
                owner,
                'free_surface="wave" needs the wave table: give wave=WaveSetup(table, '
                "min_speed_ms) (hs.build loads the table of the solve)",
                site,
                field="wave",
                value=repr(self.wave),
            )


@dataclass(frozen=True, eq=False)
class StepInput:
    """The inputs of one step.

    - `nu` (6,): the body velocities u, v, w (m/s) and p, q, r (rad/s).
    - `angles`: the joint and flap angles (rad); a missing angle is 0.
    - `gust`: `gust(points_body (P, 3), time_s) -> (P, 3)`, the velocity of the water in body
      axes, or None.
    - `pose`: the pose of the plane of the step (`solver.surface.Pose`), or None. Needed when
      `FlowSettings.free_surface` is not `"none"`. With no sea it is the pose against calm water
      at the start of the step, and with `"none"` it is not read. With a sea it must be the
      plane of the sea step, `sea.plane`, for each `free_surface` value (below).
    - `sea`: the sea of the step (`sea_step.SeaStep`), or None. Its water velocity is in the
      onset (module docstring). Not with a gust. A `pose` that is given with a sea is the
      plane of the sea, `sea.plane`: the same `z0_m` and the same `down` values, else `step`
      raises `ValueError` (the image at one plane and the decay depth of the sea from another
      is a wrong step with no line). This check is for each `free_surface` value, also
      `"none"`.
    - `air`: the ventilated strips (`ventilation.AirInput`), or None (each strip is wet). It
      needs a lift record and a pose.
    """

    nu: NDArray[np.float64]
    angles: Mapping[Signal, float]
    gust: Callable[[NDArray[np.float64], float], NDArray[np.float64]] | None = None
    pose: Pose | None = None
    sea: SeaStep | None = None
    air: AirInput | None = None


type InverseKey = (
    tuple[NDArray[np.float64], NDArray[np.float64], float]
    | tuple[NDArray[np.float64], NDArray[np.float64], float, NDArray[np.float64]]
)
"""The key of a stored inverse (`FlowState.inverse_key`): the joint angles, the aft-corner
offsets (S, 2, 3) and `wake_core`, and with the image of the calm-water plane also the pose as
`(z0_m, down[0], down[1], down[2])`. A step with `free_surface="none"` makes the key of three."""


def _key_with(key: InverseKey, made: Callable[[NDArray[np.float64]], NDArray[np.float64]]
              ) -> InverseKey:
    """`key` with `made` applied to each array of it (a copy or a read-only view)."""
    if len(key) == 4:
        return (made(key[0]), made(key[1]), key[2], made(key[3]))
    return (made(key[0]), made(key[1]), key[2])


def _frozen[T: np.generic](array: NDArray[T]) -> NDArray[T]:
    """`array` itself, made read-only (no copy)."""
    array.setflags(write=False)
    return array


def _copied[T: np.generic](array: NDArray[T]) -> NDArray[T]:
    return _frozen(np.copy(array))


@dataclass(eq=False)
class FlowState:
    """The state between two steps (design 19.25, decision 1). K wake rows, S strips, R rings,
    F flaps.

    - `steps_done`: the count of steps done. The time of the next step is `steps_done * dt_s`.
    - `wake_rows` (K, S, 4, 3), `wake_row_gamma` (K, S): the wake rows and their circulation,
      the newest row first. The rows are after the free move of the last step done (phase
      `wake_free`; with `free_wake_m` None, the rows that the solve of that step used).
    - `gamma` (R,): the circulation of the last step done; zeros at the start.
    - `lead` (S, 2, 3) or None: the start corners (`JunctionWake.lead`) of the last step done,
      after the free move of that step (with `free_wake_m` None, as the step made them).
    - `moved`: the geometry of the last step done, before the aft corners, or None.
    - `flap` (F,): the flap angles of the last step done; zeros at the start.
    - `inverse` (R, R) and `inverse_key`, or None and None: the stored inverse of the matrix and
      its key, the joint angles, the aft-corner offsets (S, 2, 3) and the `wake_core` of the
      step that made it, and with the image also its pose (`InverseKey`). A step with another
      key makes the matrix and the inverse again.
    - `no_wake_said`: True when the health text "no wake" was given for this state.
    - `lift_incidence` (S,): the sum of the corrections `d_alpha` (rad) of part B of the lift
      corrections of each strip after the last step done (lift-corrections design 6.3, "the
      correction is a state of the march"); zeros at the start. A step with part B
      (`StripLift.mode` `"coupled"`) and a step with air (`StepInput.air`, each lift mode) read
      and change it. A step with neither puts it back to zeros.
    - `stall_delay` (S, 6): the state of the stall delay of each strip (`stall_delay`, its column
      names); zeros at the start, for a dry strip and with no part B. Zeros mean "steady in the
      next step".

    `step` writes the state only when a step is done, and puts new arrays in it: it does not
    write an array of the state in place. The arrays are read-only.

    A state goes on only with the layout that made it. `step` does not check this: a state of
    another layout with the same shapes gives values with no message. The state does not keep
    the settings. The time of a step is `steps_done * dt_s`, so a step with another `dt_s` than
    the steps before it gives a time that is not the time that went by. A change of `wake_core`
    makes the inverse again (it is in the key). A change of `te_fraction` or `dt_s` changes the
    aft-corner offsets when the trailing edge moves along its node line (`aft_corners`), and
    then the inverse is made again too.
    """

    steps_done: int
    wake_rows: NDArray[np.float64]
    wake_row_gamma: NDArray[np.float64]
    gamma: NDArray[np.float64]
    lead: NDArray[np.float64] | None
    moved: Geometry | None
    flap: NDArray[np.float64]
    inverse: NDArray[np.float64] | None
    inverse_key: InverseKey | None
    no_wake_said: bool
    lift_incidence: NDArray[np.float64]
    stall_delay: NDArray[np.float64]

    @classmethod
    def start(cls, layout: Layout) -> FlowState:
        """A new state of `layout`: no step done, no wake row, no stored inverse."""
        strips = len(layout.te_ring)
        return cls(
            steps_done=0,
            wake_rows=_frozen(np.zeros((0, strips, 4, 3))),
            wake_row_gamma=_frozen(np.zeros((0, strips))),
            gamma=_frozen(np.zeros(len(layout.ring_part))),
            lead=None,
            moved=None,
            flap=_frozen(np.zeros(len(layout.flap_signals))),
            inverse=None,
            inverse_key=None,
            no_wake_said=False,
            lift_incidence=_frozen(np.zeros(strips)),
            stall_delay=_frozen(stall_delay.start(strips)),
        )

    def copy(self) -> FlowState:
        """A snapshot: a new copy of each array; `moved` is shared (a `Geometry` is frozen and
        its arrays are read-only)."""
        return FlowState(
            steps_done=self.steps_done,
            wake_rows=_copied(self.wake_rows),
            wake_row_gamma=_copied(self.wake_row_gamma),
            gamma=_copied(self.gamma),
            lead=None if self.lead is None else _copied(self.lead),
            moved=self.moved,
            flap=_copied(self.flap),
            inverse=None if self.inverse is None else _copied(self.inverse),
            inverse_key=None if self.inverse_key is None else _key_with(self.inverse_key, _copied),
            no_wake_said=self.no_wake_said,
            lift_incidence=_copied(self.lift_incidence),
            stall_delay=_copied(self.stall_delay),
        )

    def host_form(self) -> tuple[dict[str, NDArray[Any]], dict[str, Any]]:
        """The state as host arrays and a plain record (a kept trim): each array
        of the state (`moved` as `moved_<field>` of `Geometry`; the inverse key as
        `inverse_joints`, `inverse_offset` and `inverse_core`, its `wake_core`, and with the
        image `inverse_pose`; also `lift_incidence` and `stall_delay`), and the record
        `steps_done`, `no_wake_said` and a flag for each part that can be None (`lead`,
        `moved`, `inverse`). No copy is made: the arrays of a state are read-only."""
        arrays: dict[str, NDArray[Any]] = {
            "wake_rows": self.wake_rows, "wake_row_gamma": self.wake_row_gamma,
            "gamma": self.gamma, "flap": self.flap, "lift_incidence": self.lift_incidence,
            "stall_delay": self.stall_delay,
        }
        if self.lead is not None:
            arrays["lead"] = self.lead
        if self.moved is not None:
            for item in fields(Geometry):
                arrays[f"moved_{item.name}"] = getattr(self.moved, item.name)
        if self.inverse is not None and self.inverse_key is not None:
            arrays["inverse"] = self.inverse
            arrays["inverse_joints"], arrays["inverse_offset"] = self.inverse_key[:2]
            arrays["inverse_core"] = np.array(self.inverse_key[2], dtype=np.float64)
            if len(self.inverse_key) == 4:
                arrays["inverse_pose"] = self.inverse_key[3]
        record = {"steps_done": int(self.steps_done), "no_wake_said": bool(self.no_wake_said),
                  "lead": self.lead is not None, "moved": self.moved is not None,
                  "inverse": self.inverse is not None and self.inverse_key is not None}
        return arrays, record

    @classmethod
    def from_host_form(cls, arrays: Mapping[str, NDArray[Any]], record: Mapping[str, Any]
                       ) -> FlowState:
        """A new state from the arrays and the record of `host_form`, with the same bits: a
        read-only copy of each array. A step of it gives the bits of a step of the state that
        was kept (also the stored inverse, so the matrix is not made again).

        A host form with no `lift_incidence` (a state kept before part B of the lift corrections)
        is refused (`MissingKeys`, with the name): its correction is not known. One with no
        `stall_delay` (kept before the stall delay) starts with a steady section."""
        if "lift_incidence" not in arrays:
            raise MissingKeys(
                "FlowState.from_host_form: saved state has no lift_incidence (a state kept "
                "before part B of the lift corrections); make the state again",
                data={"keys": ["lift_incidence"]},
            )
        moved = None
        if record["moved"]:
            moved = Geometry(**{item.name: _copied(np.asarray(arrays[f"moved_{item.name}"]))
                                for item in fields(Geometry)})
        inverse, key = None, None
        if record["inverse"]:
            inverse = _copied(np.asarray(arrays["inverse"]))
            key = (_copied(np.asarray(arrays["inverse_joints"])),
                   _copied(np.asarray(arrays["inverse_offset"])),
                   float(arrays["inverse_core"]))
            if "inverse_pose" in arrays:
                key = (*key, _copied(np.asarray(arrays["inverse_pose"])))
        return cls(
            steps_done=int(record["steps_done"]),
            wake_rows=_copied(np.asarray(arrays["wake_rows"])),
            wake_row_gamma=_copied(np.asarray(arrays["wake_row_gamma"])),
            gamma=_copied(np.asarray(arrays["gamma"])),
            lead=_copied(np.asarray(arrays["lead"])) if record["lead"] else None,
            moved=moved,
            flap=_copied(np.asarray(arrays["flap"])),
            inverse=inverse,
            inverse_key=key,
            no_wake_said=bool(record["no_wake_said"]),
            lift_incidence=_copied(np.asarray(arrays["lift_incidence"])),
            stall_delay=_copied(np.asarray(
                arrays.get("stall_delay", stall_delay.start(len(arrays["lift_incidence"]))))),
        )


@dataclass(frozen=True, eq=False)
class StepOutput:
    """The result of a step that is done. R rings, W wake rings, P patch triangles.

    - `time_s`: `steps_done * dt_s` of the state before the step.
    - `gamma` (R,), m^2/s. `loads`: `loads.loads` of the step.
    - `geometry`: the geometry of the step, with the aft corners of the trailing-edge rings.
    - `wake`: the `StepWake` of the step, the wake that the solve of the step used (before
      phase `wake_free`); `wake_gamma` (W,): the circulation of its rings.
    - `patch_gamma` (P,): the circulation of the patch triangles of `wake.junction`, that of the
      trailing-edge ring of their strip at this step.
    - `health_lines`: the health lines of the step (run lines, no step: the march gives them
      their step).
    - `drag`: the section drag of the strips (`drag.section_drag`) with `FlowSettings.tables`,
      else None.
    - `lift_residual`: the residual of part B of the lift corrections, the largest
      `|cl_t - cl_l|` of the strips after the last pass (module docstring, phase `solve`);
      0.0 with no part B.
    - `lift_incidence` (S,), rad: the summed corrections of part B that the last solve of the
      step used (the new `FlowState.lift_incidence`); with no part B, that of the state.
    - `strip_wet` (S,) or None: the area fraction of each strip of the cut at the calm-water
      plane (`cut.Cut.strip_wet`, 0 for a dry strip); None with no cut (`free_surface` "none").
    - `air_margin` (S,): with `StepInput.air` only, the margin of `ventilation.ventilated_cl`
      (above 0: the strip is in the cavity); else None.
    - `slope_flow`: what the slopes of the loads need of the step (`solver.load_slopes`).

    The arrays are read-only. `gamma` and `wake_gamma` can be arrays of the state;
    `patch_gamma` is a copy.
    """

    time_s: float
    gamma: NDArray[np.float64]
    loads: Loads
    geometry: Geometry
    wake: StepWake
    wake_gamma: NDArray[np.float64]
    patch_gamma: NDArray[np.float64]
    health_lines: tuple[HealthLine, ...]
    drag: StripDrag | None
    slope_flow: SlopeFlow
    lift_residual: float = 0.0
    lift_incidence: NDArray[np.float64] | None = None
    strip_wet: NDArray[np.float64] | None = None
    air_margin: NDArray[np.float64] | None = None


@dataclass(frozen=True)
class StepFault:
    """The result of a step with a fault: the state is as it was before the step.

    - `time_s`: the time of the step.
    - `health_lines`: the lines of this step, with one line of a fault kind (run lines, no
      step).
    """

    time_s: float
    health_lines: tuple[HealthLine, ...]


class WakePhase(NamedTuple):
    """The phase `wake_advance` of a march step (`march_wake`).

    - `geometry`: `moved` with the aft corners of the step.
    - `junction`: the wake geometry of the junctions (`junction.junction_wake`).
    - `wake`: the `StepWake` of the step.
    - `rows` (K, S, 4, 3), `row_gamma` (K, S): the wake rows of the step and their circulation.
    - `offset` (S, 2, 3): the aft corners minus the trailing-edge nodes.
    - `health_lines`: the health lines of the phase (run lines, no step).
    - `no_wake_said`: the mark "no wake, said once" after the phase.
    """

    geometry: Geometry
    junction: JunctionWake
    wake: StepWake
    rows: NDArray[np.float64]
    row_gamma: NDArray[np.float64]
    offset: NDArray[np.float64]
    health_lines: tuple[HealthLine, ...]
    no_wake_said: bool


def onset_of_body(nu: NDArray[np.float64], points: NDArray[np.float64]) -> NDArray[np.float64]:
    """The onset of the body motion at `points` (..., 3): `-(nu[:3] + nu[3:] x points)`."""
    return -(nu[:3] + cross(nu[3:], points))


def collocation_onset(
    geometry: Geometry,
    onset: NDArray[np.float64],
    point_velocity: NDArray[np.float64],
    flap_rate: NDArray[np.float64],
    *,
    lift: RingLift | None = None,
) -> NDArray[np.float64]:
    """Phase `geometry`: the fluid velocity relative to each collocation point (R, 3), without
    the induced part.

    `onset` (R, 3): the onset of the body motion plus the gust at the collocation points.
    `point_velocity` (R, 3): the velocity of each collocation point relative to the body (the
    motion of its group): it is subtracted. `flap_rate` (R,): the rate of the flap angle of the
    ring, 0 for a ring with no flap.

    Flap rule: a growing positive flap angle moves the surface behind the hinge toward the lower
    side (`-normals`) at `flap_rate * flap_arm_m`. The water then meets the surface as if it
    came from the lower side: the onset gets `+flap_rate * flap_arm_m` along
    `normals_kinematic`, and the lift grows while the flap moves. The same rule holds for all
    rings of a moving panel, about its pivot: `flap_arm_m` is negative ahead of the pivot
    (`Layout.ring_arm_sign`), where the surface moves toward the upper side.

    With a `RingLift` (part A, lift-corrections design 6.2) the flap turns by `f_d` times its
    angle, so the rate is `lift.flap_factor * flap_rate` along `lift.normals_kinematic`: the flap
    keeps one effective angle in time.
    """
    if lift is None:
        flap = (flap_rate * geometry.flap_arm_m)[:, None] * geometry.normals_kinematic
    else:
        flap = (lift.flap_factor * flap_rate * geometry.flap_arm_m)[:, None] * (
            lift.normals_kinematic
        )
    return onset - point_velocity + flap


def wake_advance(
    wake_corners: NDArray[np.float64],
    nu: NDArray[np.float64],
    dt_s: float,
    sea: SeaStep | None = None,
) -> NDArray[np.float64]:
    """Phase `wake_advance`: each wake point (..., 3) moved by `dt_s` times the onset of the body
    motion at that point. With a sea, the water velocity of the sea at the point is added to
    the onset (`walree1999` section 5.2, "Wake roll-up effect": "adding the wave orbital
    velocity components to the velocity components induced at the wake element corner
    points").

    The place and the time of the read of the sea (designer, first order in `dt_s`): the
    points are the corners before the move, in the body axes of the step before, but `sea`
    has the frame and the time of this step (the end of the move). So the read is at a place
    about `U dt_s` ahead of the corner, at the end time of the move: in the axes of the body,
    a phase lead of `w_e dt_s` (`w_e` the encounter frequency; 0.03 rad at an encounter
    period of 1 s and 5 ms). The Warp kernel `_sea_kernels.sea_step` reads at the same place
    and time. Cost if wrong: the move of the wake only (P3: the sea moves the wake and the
    lift changes by 0.02 %)."""
    if sea is None:
        return wake_corners + dt_s * onset_of_body(nu, wake_corners)
    return wake_corners + dt_s * (
        onset_of_body(nu, wake_corners) + water_velocity(sea, wake_corners)
    )


def right_side(
    geometry: Geometry,
    onset: NDArray[np.float64],
    wake: StepWake,
    wake_gamma: NDArray[np.float64],
    *,
    point_part: NDArray[np.int64] | None = None,
    lift: RingLift | None = None,
    pose: Pose | None = None,
) -> NDArray[np.float64]:
    """Phase `right_side` (`katz1991` Eq. 13.145): `-(onset . normals_kinematic + wake velocity
    . normals)` at each collocation point, (R,). All wake rings of `wake` (`wake.corners`
    (W, 4, 3), `wake_gamma` (W,)) are on the right side; the patch triangles of a junction are
    in the matrix, not here.

    With a `RingLift` (part A, lift-corrections design 6.2) the kinematic part is that of
    `kernels.kinematic_normal`: `-(scale * (onset . lift.normals_kinematic + speed_ms *
    incidence_rad) + wake velocity . normals)`. The wake part gets no factor.

    The wake core (design 19.15): `wake.core_m` (W, 4), the core radii of the wake rings
    (`kernels.march_wake_core`), with `wake.part` (W,), the part of each wake ring;
    `point_part` (R,), the part of each collocation point (`kernels.induced_velocity`). A wake
    with core radii and no `point_part` is refused (`InvalidGeometry`).

    `pose`: None (unbounded water), or the pose of the negative image (free-surface design
    5.2): the wake velocity then also has the image of the wake rings, `-M v(x~)` at the
    mirrored collocation points (each keeps the part of its real point). The onset gets no
    image."""
    check_point_part("right_side", wake, point_part)
    wake_at = partial(
        induced_velocity, corners=wake.corners, gamma=wake_gamma, core_m=wake.core_m,
        point_part=None if wake.core_m is None else point_part, ring_part=wake.part,
    )
    velocity = wake_at(geometry.collocation)
    if pose is not None:
        velocity = velocity + image_velocity(pose, geometry.collocation, wake_at)
    return -(
        kinematic_normal(onset, geometry, lift)
        + np.sum(velocity * geometry.normals, axis=1)
    )


def te_node_velocity(
    moved: Geometry, last: Geometry | None, dt_s: float
) -> NDArray[np.float64]:
    """The velocity (S, 2, 3) of the trailing-edge nodes from the motion of their joints, as
    `point_velocity` of the collocation points: `(moved.te_nodes - last.te_nodes) / dt_s`.
    Zeros when `last` is None (the first step of a state)."""
    if last is None:
        return np.zeros_like(moved.te_nodes)
    return (moved.te_nodes - last.te_nodes) / dt_s


def aft_corners(
    geometry: Geometry,
    te_ring: NDArray[np.int64],
    nu: NDArray[np.float64],
    dt_s: float,
    te_fraction: float,
    node_velocity: NDArray[np.float64],
) -> NDArray[np.float64]:
    """Rule D of design 19.23: the aft corners (S, 2, 3) of the trailing-edge rings of a step,
    in the order of `geometry.te_nodes`.

    For strip s and side g: `t` is the unit vector from the front corner of the ring
    (`geometry.corners[te_ring[s], g]`) to the trailing-edge node `geometry.te_nodes[s, g]`, the
    direction of the side of the last panel. `path = dt_s * (onset_of_body(nu, node) -
    node_velocity[s, g])`: the water goes against the node with the body onset minus the
    velocity of the node from the motion of its joint (design 19.34). `node_velocity` (S, 2, 3)
    is `te_node_velocity`; zeros when the node has no joint motion (a captive case). The aft
    corner is `node + te_fraction * max(0, path . t) * t`: it is on the node line, and a path
    with a negative part along `t` gives the node.

    The size (`te_fraction` of the path of one step) is of `katz1991` §13.12. The direction
    along the node line has no source (design 19.23, causes 2 and 3): an aft corner that moves
    sideways off its node line makes a distance between the trailing line and the ring edges
    next to it, and at a strut-foil junction the loads then do not converge with the mesh. On
    the node line, the side of the ring is the line of the chordwise bound segment of the last
    row.
    """
    nodes = geometry.te_nodes
    side = nodes - geometry.corners[te_ring][:, :2]
    t = side / np.linalg.norm(side, axis=-1, keepdims=True)
    path = dt_s * (onset_of_body(nu, nodes) - node_velocity)
    along = np.maximum(np.sum(path * t, axis=-1), 0.0)
    return nodes + te_fraction * along[..., None] * t


def cut_fraction(
    last_row: NDArray[np.float64], te_nodes: NDArray[np.float64], wake_length_m: float
) -> float:
    """The cut fraction `t` of the last live wake row (design 19.33): `last_row` (S, 4, 3),
    `te_nodes` (S, 2, 3).

    For strip `s` and side `g` (side 0: corners 0 and 3; side 1: corners 1 and 2): `p` is the
    leading node minus `te_nodes[s, g]`, `q` the aft node minus it, `d = q - p`, `L =
    wake_length_m`. The fraction `f(s, g)` is 1 when `|q| <= L`, 0 when `|p| > L`, else the
    root in [0, 1] of `|p + f d| = L`, in the form with no cancellation for `b >= 0` (`b = 2 p
    . d`). With `b < 0` and `c = |p|^2 - L^2` near 0 (a last row that points to its
    trailing-edge node, a wake of about one row after a reverse) the denominator cancels, and at
    `c = 0` the result is 0. `t` is the largest
    `f(s, g)`: the line that is nearest to its trailing edge gives it. The place of the cut
    inside a row, the nearest line and the one fraction for the row have no source. The cut of
    the wake at a distance is of design 9.3 (`alvarez2024a` §IV.A) and `shaler2023` §2.1."""
    lead = last_row[:, [0, 1]] - te_nodes
    aft = last_row[:, [3, 2]] - te_nodes
    d = aft - lead
    a = np.sum(d * d, axis=-1)
    b = 2.0 * np.sum(lead * d, axis=-1)
    c = np.sum(lead * lead, axis=-1) - wake_length_m * wake_length_m
    denominator = b + np.sqrt(np.maximum(b * b - 4.0 * a * c, 0.0))
    positive = denominator > 0.0
    root = np.clip(-2.0 * c / np.where(positive, denominator, 1.0), 0.0, 1.0)
    root = np.where(positive, root, 0.0)
    fraction = np.where(np.linalg.norm(aft, axis=-1) <= wake_length_m, 1.0,
                        np.where(np.linalg.norm(lead, axis=-1) > wake_length_m, 0.0, root))
    return float(fraction.max())


def cut_last_row(
    wake_rows: NDArray[np.float64], te_nodes: NDArray[np.float64], wake_length_m: float
) -> NDArray[np.float64]:
    """The wake rows (K, S, 4, 3) with the last live row cut at `wake_length_m` (design 19.33).

    With `t = cut_fraction(...)`: when K is 0 or `t` is 1, the result is `wake_rows` itself.
    Else it is a new array: each aft corner (2 and 3) of row K - 1 is `lead + t * (aft -
    lead)`, with one `t` for the row. So two lines with equal bits keep equal bits. Each other
    row keeps its bits. The wake then ends at `wake_length_m` on its nearest line (the nearest
    line and the one fraction for the row have no source)."""
    if len(wake_rows) == 0:
        return wake_rows
    fraction = cut_fraction(wake_rows[-1], te_nodes, wake_length_m)
    if fraction >= 1.0:
        return wake_rows
    cut = wake_rows.copy()
    last = cut[-1]
    last[:, 3] = last[:, 0] + fraction * (last[:, 3] - last[:, 0])
    last[:, 2] = last[:, 1] + fraction * (last[:, 2] - last[:, 1])
    return cut


def march_wake(
    layout: Layout,
    settings: FlowSettings,
    state: FlowState,
    moved: Geometry,
    nu: NDArray[np.float64],
    *,
    node_velocity: NDArray[np.float64] | None = None,
    sea: SeaStep | None = None,
) -> WakePhase:
    """Phase `wake_advance` of a march step (module docstring): the wake of `state` moved by one
    step of `nu` (and of the sea `sea` when `settings.sea_moves_wake` is True), the aft corners
    of `moved` and the junction wake, a new row when the step sheds one, the cut at
    `settings.wake_length_m` (the rows, then the last live row), the core radii and the
    `StepWake`. Makes new arrays; `state` does not change.

    A step with `nu[0] <= 0`: the aft corners stay at the trailing-edge nodes, no wake row is
    made, and `junction.junction_wake` is made with these aft corners, so at a junction the patch
    and its start corners stay (design 19.23 rule E: the wake of the part that ends ahead starts
    at the trailing-edge node of the other part on the line). The health gets
    `NO_FORWARD_MOTION`. No row is shed while `state.lead` is None (the first step). The first
    cut of all rows of a state (`wake_length_m` is shorter than one row) gives the health line
    `NO_WAKE_LINE`.

    `node_velocity` (S, 2, 3) or None: the velocity of the trailing-edge nodes from the motion of
    their joints; None gives `te_node_velocity(moved, state.moved, dt_s)`. With the cut at the
    plane (free-surface design 5.3) `moved` is the wet geometry of the step and the caller gives
    the velocity of the same lattice points on the uncut geometries (`cut.wet_geometry`).

    `sea`: the sea of the step or None. The two moves of the wake (the rows of the state and the
    start corners of the last step) get it when `settings.sea_moves_wake` is True, else None.
    The aft corners (`aft_corners`) and the patch do not get it (as the gust; a stated limit of
    the designer)."""
    dt_s, te_ring = settings.dt_s, layout.te_ring
    if node_velocity is None:
        node_velocity = te_node_velocity(moved, state.moved, dt_s)
    health: list[HealthLine] = []
    no_wake_said = state.no_wake_said
    forward = bool(nu[0] > 0.0)
    wake_sea = sea if settings.sea_moves_wake else None
    wake_rows = wake_advance(state.wake_rows, nu, dt_s, wake_sea)
    wake_row_gamma = state.wake_row_gamma
    if forward:
        aft = aft_corners(moved, te_ring, nu, dt_s, settings.te_fraction, node_velocity)
    else:
        aft = moved.te_nodes.copy()
        health.append(NO_FORWARD_MOTION_KIND.line(NO_FORWARD_MOTION))
    corners = moved.corners.copy()
    corners[te_ring, 2] = aft[:, 1]
    corners[te_ring, 3] = aft[:, 0]
    corners.setflags(write=False)
    step_geometry = dataclasses.replace(moved, corners=corners)
    junction = junction_wake(layout, step_geometry)
    lead = junction.lead
    if forward and state.lead is not None:
        behind = wake_advance(state.lead, nu, dt_s, wake_sea)
        newest = np.stack((lead[:, 0], lead[:, 1], behind[:, 1], behind[:, 0]), axis=1)
        wake_rows = np.concatenate((newest[None], wake_rows))
        wake_row_gamma = np.concatenate((state.gamma[te_ring][None], wake_row_gamma))
    distance = np.linalg.norm(wake_rows[:, :, :2] - moved.te_nodes[None], axis=-1)
    far = np.flatnonzero(distance.min(axis=(1, 2)) > settings.wake_length_m)
    if far.size:
        if far[0] == 0 and not no_wake_said:
            no_wake_said = True
            health.append(NO_WAKE_KIND.line(NO_WAKE_LINE.format(length=settings.wake_length_m)))
        wake_rows, wake_row_gamma = wake_rows[: far[0]], wake_row_gamma[: far[0]]
    wake_rows = cut_last_row(wake_rows, moved.te_nodes, settings.wake_length_m)
    # The wake core: the radii of the rows of this step; wake ring w is of strip w % S.
    factor = settings.wake_core
    wake_core_m = wake_part = patch_core_m = patch_part = None
    if factor > 0.0:
        wake_core_m = march_wake_core(wake_rows, layout.strip_part, factor).reshape(-1, 4)
        wake_part = np.tile(layout.strip_part, len(wake_rows))
        patch_core_m = patch_core(junction, step_geometry.te_nodes, factor)
        patch_part = layout.strip_part[junction.patch_strip]
    # One wake for the matrix, the right side and the loads of this step.
    wake = StepWake(wake_rows.reshape(-1, 4, 3), core_m=wake_core_m, part=wake_part,
                    junction=junction, patch_core_m=patch_core_m, patch_part=patch_part)
    return WakePhase(step_geometry, junction, wake, wake_rows, wake_row_gamma,
                     aft - moved.te_nodes, tuple(health), no_wake_said)


def straight_step_wake(
    layout: Layout,
    geometry: Geometry,
    junction: JunctionWake,
    nu: NDArray[np.float64],
    length_m: float,
    wake_core: float,
) -> StepWake:
    """Phase `wake_advance` of the captive solve: the straight wake (`kernels.straight_wake`)
    of `length_m` from the start corners `junction.lead` along the onset of the body velocity
    `nu` (6,), with the core radii of `kernels.straight_wake_core` and the core radii of the
    patch of `junction` (`kernels.patch_core`) when `wake_core` is above 0, in one `StepWake`
    (design 19.25, decision 4). `geometry`: the geometry that `junction` comes from."""
    corners = straight_wake(junction.lead, -nu[:3], length_m)
    wake_core_m = wake_part = patch_core_m = patch_part = None
    if wake_core > 0.0:
        wake_core_m = straight_wake_core(corners, layout.strip_part, wake_core)
        wake_part = layout.strip_part
        patch_core_m = patch_core(junction, geometry.te_nodes, wake_core)
        patch_part = layout.strip_part[junction.patch_strip]
    return StepWake(corners, core_m=wake_core_m, part=wake_part, junction=junction,
                    patch_core_m=patch_core_m, patch_part=patch_part)


def _not_finite(values: NDArray[np.float64]) -> bool:
    return not bool(np.all(np.isfinite(values)))


def _same_pose(key: InverseKey, pose_key: NDArray[np.float64] | None) -> bool:
    """True when the pose part of `key` is `pose_key`: a key of three with no pose (no image),
    or a key of four with the same pose values."""
    if len(key) == 4:
        return pose_key is not None and np.array_equal(key[3], pose_key)
    return pose_key is None


def _onset_at(
    points: NDArray[np.float64],
    nu: NDArray[np.float64],
    gust: Callable[[NDArray[np.float64], float], NDArray[np.float64]] | None,
    time_s: float,
    sea: SeaStep | None = None,
) -> NDArray[np.float64]:
    """The onset of the body motion plus the gust, or plus the water velocity of the sea, at
    `points` (P, 3) (`walree1999` section 4.3; `martin1967` eq. 15, 17a, 52). The sea has its
    own time (`sea.frame.time_s`); `time_s` is the time of the gust. The caller does not give a
    gust and a sea."""
    body = onset_of_body(nu, points)
    if sea is not None:
        return body + water_velocity(sea, points)
    if gust is None:
        return body
    return body + np.asarray(gust(points, time_s), dtype=np.float64).reshape(points.shape)


def step(
    layout: Layout, settings: FlowSettings, state: FlowState, inputs: StepInput
) -> StepOutput | StepFault:
    """One flow step (module docstring) at the time `state.steps_done * settings.dt_s`.

    `gamma_rate` is zero at the first step of a state (`steps_done` 0). With
    `settings.free_wake_m` not None, phase `wake_free` then moves the free wake nodes (the
    rows and `lead`) in new arrays; with None, or with `nu[0] <= 0` (rule 9 of amendment 1,
    no source), it is not called and the state keeps the rows and `lead` of the wake phase.
    When the loads and the moved nodes are finite, the step writes `state`: `steps_done + 1`,
    the wake rows of the step (after `wake_free`) and their circulation, `gamma`, `lead` (after
    `wake_free`), `moved`, `flap`, the inverse and its key when the step made them again,
    `no_wake_said`, `lift_incidence` (with part B). Then it
    returns `StepOutput`.

    The stored inverse is used again when the joint angles, the aft-corner offsets and
    `settings.wake_core` are those of its key (`FlowState`), and with the image the pose too.
    With `settings.free_surface` not `"none"` and no `inputs.pose`, `ValueError` (a fault of the
    code, not of the input; the state does not change). A gust and a sea in `inputs`: also
    `ValueError`. A pose and a sea whose plane is not that pose (`StepInput.sea`): also
    `ValueError`. `state` must come from `layout` (not checked), and the time is
    `steps_done * settings.dt_s`: a step with another `dt_s` than the steps before it gives a
    time that is not the time that went by. The time of the sea is `inputs.sea.frame.time_s`
    (module docstring).

    A fault writes nothing in `state` and returns `StepFault`, with the health lines of the step
    and one line of a fault kind: `FAULT_LINE` (`not_a_number_line`) for a value that is not
    finite in `nu`, in an angle, in `gamma`, in the loads or in a moved wake node (`nu`,
    `angles`, `gamma`, `the loads` (also the section drag), `the wake`: design 19.31 rule 8),
    and `SINGULAR_LINE`. The health lines are run lines with no step (`march.march` gives them
    their step, `health.at_step`).
    """
    dt_s, te_ring = settings.dt_s, layout.te_ring
    time_s = state.steps_done * dt_s
    if inputs.gust is not None and inputs.sea is not None:
        raise ValueError(
            "step: the inputs have a gust and a sea (StepInput.gust and StepInput.sea); the case "
            "refuses them in one run (a fault of the code, not of the input)"
        )
    if inputs.pose is not None and inputs.sea is not None:
        plane = inputs.sea.plane
        if inputs.pose.z0_m != plane.z0_m or not np.array_equal(inputs.pose.down, plane.down):
            raise ValueError(
                "step: the pose of the step (StepInput.pose) and the plane of the sea step "
                "(SeaStep.plane) are not the same plane: "
                f"z0_m {inputs.pose.z0_m!r} and {plane.z0_m!r}, down "
                f"{np.asarray(inputs.pose.down).tolist()} and {np.asarray(plane.down).tolist()} "
                "(a fault of the code, not of the input)"
            )
    # The pose (free-surface design 5.1): read only with the image; with "none", no new code runs.
    pose = None
    if settings.free_surface != "none":
        pose = inputs.pose
        if pose is None:
            raise ValueError(
                f"step: free_surface={settings.free_surface!r} needs the pose of the step "
                "(StepInput.pose); the caller gave none (a fault of the code, not of the input)"
            )
    nu = np.asarray(inputs.nu, dtype=np.float64)
    angles = inputs.angles
    if _not_finite(nu):
        return StepFault(time_s, (not_a_number_line("nu"),))
    if _not_finite(np.array([float(v) for v in angles.values()], dtype=np.float64)):
        return StepFault(time_s, (not_a_number_line("angles"),))
    onset_at = partial(_onset_at, nu=nu, gust=inputs.gust, time_s=time_s, sea=inputs.sea)

    # 1. geometry; with a pose, the cut at the plane (design 5.3). `moved` stays uncut; `wet`
    # and `last` are the same lattice points at this step and at the last step.
    moved = layout.geometry(angles)
    wet, last, made, dry, strip_dry = moved, state.moved, None, None, None
    health_cut: tuple[HealthLine, ...] = ()
    if pose is not None:
        made = cut(layout, moved, pose)
        wet = wet_geometry(layout, moved, made)
        if last is not None:
            last = wet_geometry(layout, last, made)
        dry, strip_dry = made.dry, made.strip_wet == 0.0
        health_cut = cut_lines(made.foils_cut, made.struts_cut, made.shallow)
    flap = np.array([float(angles.get(s, 0.0)) for s in layout.flap_signals])
    if last is None:
        point_velocity = np.zeros_like(wet.collocation)
        middle_velocity = np.zeros_like(wet.seg_start)
        flap_rate = np.zeros_like(flap)
    else:
        point_velocity = (wet.collocation - last.collocation) / dt_s
        middle_velocity = (
            wet.seg_start + wet.seg_end - last.seg_start - last.seg_end
        ) / (2.0 * dt_s)
        flap_rate = (flap - state.flap) / dt_s
    strip_onset, lift, factors, speed = None, None, None, None
    coupled = settings.lift is not None and settings.lift.mode == "coupled"
    air = inputs.air
    if air is not None and (settings.lift is None or settings.tables is None or pose is None):
        raise ValueError("step: ventilated strips need section tables, a lift record and a pose "
                         "(a fault of the code, not of the input)")
    if settings.tables is not None:
        # The onset of the strips (module docstring): body onset, gust, minus the joint motion.
        strip_velocity = (
            np.zeros_like(wet.strip_point) if last is None
            else (wet.strip_point - last.strip_point) / dt_s
        )
        strip_onset = onset_at(wet.strip_point) - strip_velocity
        if settings.lift is not None:
            # Part A: the factors at the speed of the drag read, once per step.
            speed = np.sqrt(np.sum(strip_onset * strip_onset, axis=1))
            factors = read_factors(settings.lift, speed, layout.strip_chord_m)
            # Part B: the solve of part A starts from the corrections of the last step.
            start = (
                dataclasses.replace(
                    factors, incidence_rad=factors.incidence_rad + state.lift_incidence)
                if coupled or air is not None else factors
            )
            lift = ring_lift(layout, wet, start, speed, flap)
    onset = collocation_onset(
        wet,
        onset_at(wet.collocation),
        point_velocity,
        np.append(flap_rate, 0.0)[layout.ring_flap],
        lift=lift,
    )

    # 2. wake_advance (new arrays: the state changes only when the step is done)
    phase = march_wake(layout, settings, state, wet, nu,
                       node_velocity=te_node_velocity(wet, last, dt_s), sea=inputs.sea)
    health = [*health_cut, *phase.health_lines]
    step_geometry, wake = phase.geometry, phase.wake
    wake_gamma = phase.row_gamma.reshape(-1)
    # The wake that the sums read: the far rows are merged (`far_wake`).
    read_wake, read_gamma = merged_wake(wake, phase.rows, phase.row_gamma,
                                        step_geometry.te_nodes, settings.wake_merge)

    # 3. assemble
    joints = np.array([float(angles.get(s, 0.0)) for s in layout.joint_signals])
    # The key of the inverse: the joint angles, the aft-corner offsets and `wake_core`. The
    # matrix holds the bound rings and the patch triangles of the junctions with their core
    # radii. The geometry of the step and the patch come from the joint angles and the aft
    # corners; the patch core radii come from `settings.wake_core` (`kernels.patch_core`). A state
    # can go on with other settings, so `wake_core` is in the key. With the image the matrix
    # also depends on the pose: the key then has it too (a key of four).
    # The wet part of the pods depends on the joints and the pose, which are in the key.
    pod_wet, pod_water = None, None
    if settings.pods is not None:
        pod_wet = settings.pods.wet(layout, angles, pose)
        at = settings.pods.read_m.reshape(-1, 3)
        pod_water = (induced_velocity(
            at, read_wake.corners, read_gamma, core_m=read_wake.core_m,
            point_part=None if read_wake.core_m is None else np.full(len(at), -1),
            ring_part=read_wake.part) + onset_at(at) - onset_of_body(nu, at)).reshape(
                settings.pods.read_m.shape)
    inverse, key = state.inverse, state.inverse_key
    pose_key = None if pose is None else np.array([pose.z0_m, *pose.down], dtype=np.float64)
    if inverse is None or key is None or not (
        np.array_equal(joints, key[0]) and np.array_equal(phase.offset, key[1])
        and settings.wake_core == key[2] and _same_pose(key, pose_key)
    ):
        matrix = assemble(step_geometry.collocation, step_geometry.normals, step_geometry.corners)
        if pose is not None:
            matrix += image_matrix(pose, step_geometry.collocation, step_geometry.normals,
                                   step_geometry.corners)
        add_patch(matrix, step_geometry, te_ring, wake, point_part=layout.ring_part)
        if pose is not None:
            add_patch(matrix, image_targets(pose, step_geometry), te_ring, wake,
                      point_part=layout.ring_part)
        if settings.pods is not None and pod_wet is not None:
            matrix += settings.pods.matrix(step_geometry.normals, pod_wet)
        if dry is not None:
            dry_rows(matrix, dry)
        try:
            inverse = np.linalg.inv(matrix)
        except np.linalg.LinAlgError:
            return StepFault(time_s, (*health, SINGULAR_MATRIX_KIND.line(SINGULAR_LINE)))
        key = ((joints, phase.offset, settings.wake_core) if pose_key is None
               else (joints, phase.offset, settings.wake_core, pose_key))

    # 4. right_side (the wake rows only: the patch is in the matrix); 5. solve
    right = right_side(step_geometry, onset, read_wake, read_gamma, point_part=layout.ring_part,
                       lift=lift, pose=pose)
    if settings.pods is not None and pod_wet is not None and pod_water is not None:
        made_flow = settings.pods.velocity(pod_wet, nu, pod_water, None)[:len(right)]
        right = right - np.sum(made_flow * step_geometry.normals, axis=1)
    lag = None
    if settings.wave is not None and settings.free_surface == "wave" and pose is not None:
        # The wave part (design 5.5): the circulation of the step before (one step of lag).
        frame, k0, low = wave_frame(pose, nu, settings.wave.min_speed_ms)
        sources = wave_sources(layout, step_geometry, made, pose)
        lagged, counts = wave_velocity(settings.wave.table, sources, state.gamma,
                                       step_geometry.collocation, pose, frame, k0,
                                       receive=sources.ring_receiver)
        right = right - np.sum(lagged * step_geometry.normals, axis=1)
        lag = (frame, k0, low, sources, counts)
    if dry is not None:
        right[dry] = 0.0
    gamma = solve(inverse, right)
    if _not_finite(gamma):
        return StepFault(time_s, (*health, not_a_number_line("gamma")))
    # A step with no air and no part B has no correction: the state goes back to 0.
    incidence = (state.lift_incidence if coupled or air is not None
                 else np.zeros_like(state.lift_incidence))
    residual, air_margin = 0.0, None
    delay = None
    if coupled and settings.lift is not None and factors is not None and speed is not None:
        # The stall delay: one time in the step, at the first solve; the passes hold it.
        delay = advance_delay(
            settings.lift, state.stall_delay,
            lattice_cl(gamma[te_ring], speed, layout.strip_chord_m), speed, layout.strip_chord_m,
            np.append(flap, 0.0)[layout.strip_flap], factors, incidence,
            strip_pitch_rate(settings.lift, layout, moved, state.moved, nu, flap_rate, dt_s), dt_s)
        if strip_dry is not None:
            delay[strip_dry] = 0.0
    if (air is not None and settings.lift is not None and lift is not None
            and factors is not None and speed is not None and pose is not None):
        # The ventilated strips (ventilation design 3 and 7): the passes of
        # `ventilation.air_pass`.
        chord = layout.strip_chord_m
        strip_flap = np.append(flap, 0.0)[layout.strip_flap]
        line = wet_line(layout, settings.lift)
        deep = depth(pose, wet.strip_point)
        for count in range(AIR_PASSES + 1):
            made_pass = air_pass(line, factors, lattice_cl(gamma[te_ring], speed, chord), speed,
                                 chord, strip_flap, incidence, deep, air,
                                 settings.lift if coupled else None, delay)
            d_alpha, air_margin = made_pass.d_alpha, made_pass.margin
            if strip_dry is not None:
                # A dry strip has no load: its summed correction goes back to 0.
                d_alpha[strip_dry] = -incidence[strip_dry]
                air_margin[strip_dry] = 0.0
            if count == AIR_PASSES:
                # The residual of part B is that of the wet strips.
                known = air.free
                if strip_dry is not None:
                    known = known & ~strip_dry
                residual = float(np.max(np.abs(made_pass.difference[known]), initial=0.0))
                break
            incidence = incidence + d_alpha
            right = right - lift.scale * lift.speed_ms * d_alpha[layout.ring_strip]
            if dry is not None:
                right[dry] = 0.0
            gamma = solve(inverse, right)
            if _not_finite(gamma):
                return StepFault(time_s, (*health, not_a_number_line("gamma")))
    elif (coupled and settings.lift is not None and lift is not None and factors is not None
            and speed is not None):
        # Part B (module docstring, phase `solve`): a fixed count of passes.
        chord = layout.strip_chord_m
        strip_flap = np.append(flap, 0.0)[layout.strip_flap]
        for _ in range(settings.lift.passes):
            d_alpha, _ = coupling_pass(settings.lift, lattice_cl(gamma[te_ring], speed, chord),
                                       speed, chord, strip_flap, factors, incidence, delay)
            if strip_dry is not None:
                d_alpha[strip_dry] = 0.0
            incidence = incidence + d_alpha
            right = right - lift.scale * lift.speed_ms * d_alpha[layout.ring_strip]
            if dry is not None:
                right[dry] = 0.0
            gamma = solve(inverse, right)
            if _not_finite(gamma):
                return StepFault(time_s, (*health, not_a_number_line("gamma")))
        _, difference = coupling_pass(settings.lift, lattice_cl(gamma[te_ring], speed, chord),
                                      speed, chord, strip_flap, factors, incidence, delay)
        if strip_dry is not None:
            difference[strip_dry] = 0.0
        residual = float(np.max(np.abs(difference), initial=0.0))
    if residual > COUPLING_BAND:
        health.append(coupling_line(residual))

    # 6. loads; the wave part with the circulation of this step (no lag, design 5.5)
    gamma_rate = np.zeros_like(gamma) if state.steps_done == 0 else (gamma - state.gamma) / dt_s
    middle_wave = None
    if lag is not None and settings.wave is not None and pose is not None:
        frame, k0, low, sources, counts = lag
        middle_wave, more = wave_velocity(settings.wave.table, sources, gamma,
                                          segment_middles(step_geometry), pose, frame, k0,
                                          receive=sources.middle_receiver)
        counts = {name: counts.get(name, 0) + more.get(name, 0) for name in ("floor", "clamped")}
        health.extend(wave_lines(sources, counts, low))
    if settings.pods is not None and pod_wet is not None and pod_water is not None:
        made_flow = settings.pods.velocity(pod_wet, nu, pod_water, gamma)[len(gamma):]
        middle_wave = made_flow if middle_wave is None else middle_wave + made_flow
    # A load that overflows is the fault text below, not a NumPy warning.
    with np.errstate(over="ignore", invalid="ignore"):
        out = loads(layout, step_geometry, gamma, gamma_rate,
                    onset_at(segment_middles(step_geometry)), read_wake, read_gamma,
                    settings.density_kgm3, middle_velocity=middle_velocity,
                    junction_core=settings.wake_core, pose=pose,
                    ring_wet=None if made is None else made.ring_wet, wave_velocity=middle_wave)
    drag = None
    if settings.tables is not None and strip_onset is not None:
        with np.errstate(over="ignore", invalid="ignore"):
            # With part B the drag is read at the incidence of the strip, not at its lift.
            coefficient = None
            if (coupled and settings.lift is not None and factors is not None
                    and speed is not None):
                coefficient = part_b_drag(
                    settings.lift, lattice_cl(gamma[te_ring], speed, layout.strip_chord_m), speed,
                    layout.strip_chord_m, np.append(flap, 0.0)[layout.strip_flap], factors,
                    incidence, delay)
            drag = section_drag(layout, step_geometry, gamma, strip_onset, settings.tables,
                                flap, settings.density_kgm3,
                                wet=None if made is None else made.strip_wet,
                                coefficient=coefficient)
    if (
        _not_finite(out.part_wrench) or _not_finite(out.strip_force_n)
        or (drag is not None and _not_finite(drag.part_wrench))
    ):
        return StepFault(time_s, (*health, not_a_number_line("the loads")))

    # 7. wake_free (design 19.31): the free nodes move, in new arrays. None: no call.
    rows, lead = phase.rows, phase.junction.lead
    if settings.free_wake_m is not None and bool(nu[0] > 0.0):
        # A node that overflows is the fault text below, not a NumPy warning.
        with np.errstate(over="ignore", invalid="ignore"):
            rows, lead, on_plane = wake_free(
                layout, settings, step_geometry, gamma, read_wake, phase.rows, read_gamma,
                phase.junction.lead, float(nu[0]) * settings.dt_s, pose=pose)
        if _not_finite(rows) or _not_finite(lead):
            return StepFault(time_s, (*health, not_a_number_line("the wake")))
        if on_plane:
            health.append(WAKE_ON_PLANE_KIND.line(WAKE_ON_PLANE.format(count=on_plane),
                                                  number=on_plane))

    used, rings = inverse, len(gamma)
    middle = segment_middles(step_geometry)
    slope_flow = SlopeFlow(
        respond=lambda own, right: used[np.ix_(own, own)] @ right,
        collocation=step_geometry.collocation, normals=step_geometry.normals,
        onset=onset_at(step_geometry.collocation) - point_velocity,
        normals_kinematic=(step_geometry.normals_kinematic if lift is None
                           else lift.normals_kinematic),
        scale=np.ones(rings) if lift is None else lift.scale,
        area_m2=layout.area_m2 if made is None else layout.area_m2 * made.ring_wet,
        dry=np.zeros(rings, dtype=bool) if dry is None else dry,
        middle=middle, segment=step_geometry.seg_end - step_geometry.seg_start,
        velocity=out.segment_velocity_ms, middle_onset=onset_at(middle) - middle_velocity,
        gamma=gamma, density_kgm3=settings.density_kgm3)

    # The step is done: write the state.
    state.steps_done += 1
    state.wake_rows = _frozen(rows)
    state.wake_row_gamma = _frozen(phase.row_gamma)
    state.gamma = _frozen(gamma)
    state.lead = _frozen(lead)
    state.moved = moved
    state.flap = _frozen(flap)
    state.inverse = _frozen(inverse)
    state.inverse_key = _key_with(key, _frozen)
    state.no_wake_said = phase.no_wake_said
    state.lift_incidence = _frozen(incidence)
    state.stall_delay = _frozen(
        stall_delay.start(len(te_ring)) if delay is None else delay)
    return StepOutput(
        time_s=time_s,
        gamma=gamma,
        loads=out,
        geometry=step_geometry,
        wake=wake,
        wake_gamma=_frozen(wake_gamma),
        patch_gamma=_frozen(gamma[te_ring[phase.junction.patch_strip]]),
        health_lines=tuple(health),
        drag=drag,
        slope_flow=slope_flow,
        lift_residual=residual,
        lift_incidence=state.lift_incidence,
        strip_wet=None if made is None else made.strip_wet,
        air_margin=air_margin,
    )
