"""The time march of the reference solver, with the ring wake of `katz1991` §13.12.

One step has six phases, in this order (the phase table of `reference/__init__.py`):

1. `geometry`: `Layout.geometry` at the angles of the step, and the onset at the collocation
   points (`collocation_onset`).
2. `wake_advance`: the wake rings move with the onset of the body motion; the aft corners of the
   trailing-edge rings go on their node lines (`aft_corners`, design 19.23 rule D); the wake
   geometry at the junctions comes from them (`junction.junction_wake`, design 19.23 rule E); a
   new wake row is made from the start corners `JunctionWake.lead` (`katz1991` Eq. 13.142);
   rows that are too far are dropped.
3. `assemble`: the influence matrix of the bound rings with the new aft corners (`katz1991` Eq.
   13.143a), with the patch triangles of the junctions (`kernels.add_patch`), and its inverse.
   Used again when no joint angle and no aft corner changed. The aft corners are on the node
   lines, so the chordwise bound segments of the last row are on the sides of their rings as
   `Layout.geometry` makes them.
4. `right_side`: `-(onset + wake velocity) . n` (`katz1991` Eq. 13.145).
5. `solve`: `kernels.solve`, `gamma = inverse @ right side`.
6. `loads`: `loads.loads`, with `gamma_rate` as a backward difference (`walree1999` eq. 4.69),
   and the junctions of the step.

Onset: the velocity of a point `r` of the body relative to the water is
`nu[:3] + nu[3:] x r`; the onset at `r` is its negative, plus the gust. Body axes.

The wake moves with the onset of the body motion only: no gust and no induced part (the linear
wake of `walree1999`; roll-up is for the particle wake of stage 2b). The aft corners of the
trailing-edge rings use the part of the same onset along the side of the last panel (from the
front corner of the ring to the trailing-edge node, unit vector `t`): `te_node + te_fraction *
max(0, dt_s * onset_of_body(te_node) . t) * t` (`aft_corners`). On the node line: design 19.23
rule D, no source; the size `te_fraction` of the path is of `katz1991` §13.12.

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
corners of the last step after their move). With no patch, `lead` is `[aft corner 3, aft
corner 2]`: then the leading segment of the row runs opposite to the aft segment of its
trailing-edge ring, and its aft segment runs opposite to the leading segment of the older row
behind it.

The wake at a junction (design 19.23, rule E; `willis2006` §4.1): at each step the wake of the
part that ends ahead starts at the common point of the junction line (`JunctionWake.lead`), so
each row of the march starts there. The patch triangles of the step are in the matrix (as the
trailing-edge ring is): they have the circulation of the trailing-edge ring of their strip at
this step, not that of an older step as the wake rows. They are not on the right side.

One `StepWake` for each step (design 19.25, decision 4): the wake rows of the step, their core
radii, the `JunctionWake` and the core radii of its patch (`kernels.patch_core`, when
`wake_core` is above 0). The matrix, the right side and the loads of the step take it. The part
of wake ring w is `layout.strip_part[w % S]`; the part of a patch triangle is the part of its
strip.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import check_positive, check_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.handles import Signal
from hydrosandbox.solver.layout import Geometry, Layout, read_only
from hydrosandbox.solver.reference.junction import junction_wake
from hydrosandbox.solver.reference.kernels import (
    add_patch,
    assemble,
    induced_velocity,
    march_wake_core,
    patch_core,
    solve,
)
from hydrosandbox.solver.reference.loads import loads, segment_middles
from hydrosandbox.solver.reference.wake import StepWake, check_point_part

TE_FRACTION_RANGE = (0.2, 0.3)
"""`katz1991` §13.12: the aft edge of each trailing-edge ring is at 0.2 to 0.3 of the path that
the trailing edge covered in the last step. `march` and `hs.Lattice` refuse a value outside."""

NO_FORWARD_MOTION = "no forward motion, no wake shed"
"""The health text of a step with `nu[0] <= 0`."""


@dataclass(frozen=True, eq=False)
class MarchInput:
    """Arrays over the N steps of a run, made by the simulator from a case.

    - `nu` (N, 6): the body velocities u, v, w (m/s) and p, q, r (rad/s) at each step.
    - `angles` (N,): the joint and flap angles (rad) at each step; a missing angle is 0.
    - `gust`: `gust(points_body (P, 3), time_s) -> (P, 3)`, the velocity of the water in body
      axes, or None.
    """

    nu: NDArray[np.float64]
    angles: tuple[Mapping[Signal, float], ...]
    gust: Callable[[NDArray[np.float64], float], NDArray[np.float64]] | None


@dataclass(frozen=True, eq=False)
class MarchOutput:
    """The result of `march`: K <= N steps done, R rings, S strips, W wake rings.

    - `time_s` (K,): `n * dt_s`.
    - `gamma` (K, R), m^2/s. `part_wrench` (K, parts, 6), N and N m about the body origin.
      `strip_force_n` (K, S, 3).
    - `wake_corners` (W, 4, 3), `wake_gamma` (W,): the wake at the last step, by row, the newest
      row first; in a row, one ring for each strip.
    - `patch_corners` (P, 4, 3), `patch_gamma` (P,): the patch triangles of the junctions at the
      last step (`JunctionWake.patch_corners`, design 19.23 rule E) and their circulation, that
      of the trailing-edge ring of their strip at the last step. Empty with no patch or no step.
    - `geometry`: the geometry of the last step, with the aft corners of the trailing-edge rings
      of the march. If no step was done: `Layout.geometry()` at zero angles.
    - `health`: one line for each event, in step order.

    The arrays are read-only.
    """

    time_s: NDArray[np.float64]
    gamma: NDArray[np.float64]
    part_wrench: NDArray[np.float64]
    strip_force_n: NDArray[np.float64]
    wake_corners: NDArray[np.float64]
    wake_gamma: NDArray[np.float64]
    patch_corners: NDArray[np.float64]
    patch_gamma: NDArray[np.float64]
    geometry: Geometry
    health: tuple[str, ...]


def onset_of_body(nu: NDArray[np.float64], points: NDArray[np.float64]) -> NDArray[np.float64]:
    """The onset of the body motion at `points` (..., 3): `-(nu[:3] + nu[3:] x points)`."""
    return -(nu[:3] + np.cross(nu[3:], points))


def collocation_onset(
    geometry: Geometry,
    onset: NDArray[np.float64],
    point_velocity: NDArray[np.float64],
    flap_rate: NDArray[np.float64],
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
    `normals_kinematic`, and the lift grows while the flap moves.
    """
    flap = (flap_rate * geometry.flap_arm_m)[:, None] * geometry.normals_kinematic
    return onset - point_velocity + flap


def wake_advance(
    wake_corners: NDArray[np.float64], nu: NDArray[np.float64], dt_s: float
) -> NDArray[np.float64]:
    """Phase `wake_advance`: each wake point (..., 3) moved by `dt_s` times the onset of the body
    motion at that point."""
    return wake_corners + dt_s * onset_of_body(nu, wake_corners)


def right_side(
    geometry: Geometry,
    onset: NDArray[np.float64],
    wake: StepWake,
    wake_gamma: NDArray[np.float64],
    *,
    point_part: NDArray[np.int64] | None = None,
) -> NDArray[np.float64]:
    """Phase `right_side` (`katz1991` Eq. 13.145): `-(onset . normals_kinematic + wake velocity
    . normals)` at each collocation point, (R,). All wake rings of `wake` (`wake.corners`
    (W, 4, 3), `wake_gamma` (W,)) are on the right side; the patch triangles of a junction are
    in the matrix, not here.

    The wake core (design 19.15): `wake.core_m` (W, 4), the core radii of the wake rings
    (`kernels.march_wake_core`), with `wake.part` (W,), the part of each wake ring;
    `point_part` (R,), the part of each collocation point (`kernels.induced_velocity`). A wake
    with core radii and no `point_part` is refused (`InvalidGeometry`)."""
    check_point_part("right_side", wake, point_part)
    velocity = induced_velocity(
        geometry.collocation, wake.corners, wake_gamma, core_m=wake.core_m,
        point_part=None if wake.core_m is None else point_part, ring_part=wake.part,
    )
    return -(
        np.sum(onset * geometry.normals_kinematic, axis=1)
        + np.sum(velocity * geometry.normals, axis=1)
    )


def aft_corners(
    geometry: Geometry,
    te_ring: NDArray[np.int64],
    nu: NDArray[np.float64],
    dt_s: float,
    te_fraction: float,
) -> NDArray[np.float64]:
    """Rule D of design 19.23: the aft corners (S, 2, 3) of the trailing-edge rings of a step,
    in the order of `geometry.te_nodes`.

    For strip s and side g: `t` is the unit vector from the front corner of the ring
    (`geometry.corners[te_ring[s], g]`) to the trailing-edge node `geometry.te_nodes[s, g]`, the
    direction of the side of the last panel. `path = dt_s * onset_of_body(nu, node)`. The aft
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
    path = dt_s * onset_of_body(nu, nodes)
    along = np.maximum(np.sum(path * t, axis=-1), 0.0)
    return nodes + te_fraction * along[..., None] * t


def _not_finite(values: NDArray[np.float64]) -> bool:
    return not bool(np.all(np.isfinite(values)))


def _onset_at(
    points: NDArray[np.float64],
    nu: NDArray[np.float64],
    gust: Callable[[NDArray[np.float64], float], NDArray[np.float64]] | None,
    time_s: float,
) -> NDArray[np.float64]:
    """The onset of the body motion plus the gust at `points` (P, 3)."""
    body = onset_of_body(nu, points)
    if gust is None:
        return body
    return body + np.asarray(gust(points, time_s), dtype=np.float64).reshape(points.shape)


def _checked(
    inputs: MarchInput,
    dt_s: float,
    te_fraction: float,
    wake_length_m: float,
    density_kgm3: float,
    wake_core: float,
    site: str,
) -> tuple[NDArray[np.float64], float]:
    """`inputs.nu` as an (N, 6) array and `wake_core` as a float, after the checks of the
    inputs of `march`."""
    owner = "march"
    nu = np.asarray(inputs.nu, dtype=np.float64)
    if nu.ndim != 2 or nu.shape[1] != 6:
        raise refused(owner, f"nu has the shape {nu.shape}, give (N, 6)", site, field="nu",
                      value=list(nu.shape))
    if len(inputs.angles) != len(nu):
        raise refused(
            owner,
            f"angles has {len(inputs.angles)} steps and nu has {len(nu)}: give one mapping of "
            "angles for each step",
            site,
            field="angles",
            value=len(inputs.angles),
            steps=len(nu),
        )
    for label, value in (
        ("dt_s", dt_s), ("wake_length_m", wake_length_m), ("density_kgm3", density_kgm3)
    ):
        check_positive(owner, label, value, site)
    fraction = check_real(owner, "te_fraction", te_fraction, site)
    low, high = TE_FRACTION_RANGE
    if not low <= fraction <= high:
        raise refused(
            owner,
            f"te_fraction={fraction:g} is not inside {low:g} to {high:g} (katz1991 §13.12)",
            site,
            field="te_fraction",
            value=fraction,
        )
    return nu, check_wake_core(owner, wake_core, site)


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


def _stopped_ranges(health: list[tuple[int, str]]) -> tuple[str, ...]:
    """The health lines of `(step, text)` pairs in step order. Consecutive steps with the text
    `NO_FORWARD_MOTION` (with no other line between them) give one line: `"steps <first> to
    <last>: ..."`; another text gives `"step <n>: <text>"`."""
    lines: list[str] = []
    run: list[int] = []

    def close() -> None:
        if run:
            steps = f"step {run[0]}" if len(run) == 1 else f"steps {run[0]} to {run[-1]}"
            lines.append(f"{steps}: {NO_FORWARD_MOTION}")
            run.clear()

    for step, text in health:
        if text == NO_FORWARD_MOTION and (not run or step == run[-1] + 1):
            run.append(step)
            continue
        close()
        if text == NO_FORWARD_MOTION:
            run.append(step)
        else:
            lines.append(f"step {step}: {text}")
    close()
    return tuple(lines)


def march(
    layout: Layout,
    inputs: MarchInput,
    *,
    dt_s: float,
    te_fraction: float,
    wake_length_m: float,
    density_kgm3: float,
    wake_core: float,
) -> MarchOutput:
    """March the N steps of `inputs` at the time step `dt_s` (module docstring).

    `te_fraction`: the part of the path of the trailing edge in one step at which the aft
    corners of the trailing-edge rings are put, on the node line (design 19.23 rule D,
    `aft_corners`); the size is `katz1991` §13.12 (0.2 to 0.3), the direction has no source. A
    wake row is dropped when all its leading points are farther than `wake_length_m` from their
    trailing-edge nodes; the rows behind it are dropped too. The first step of a run at which
    all wake rows are dropped (`wake_length_m` is shorter than one row) gives the health line
    `"step <n>: no wake, wake_length_m=<value> m is shorter than one wake row (said once for a
    run)"`.

    `wake_core`: `delta_v` of `walree1999` §5.2, the core diameter of a wake segment over the
    size of its wake element (design 19.15; `kernels.march_wake_core`), the core of the patch
    triangles of a junction (`kernels.patch_core`, design 19.23 rule E) and the `junction_core`
    of the loads (design 19.17, rule C; module docstring). 0 gives no core.

    A step with `nu[0] <= 0`: the aft corners stay at the trailing-edge nodes, no wake row is
    made, and `junction.junction_wake` is made with these aft corners, so at a junction the patch
    and its start corners stay (design 19.23 rule E: the wake of the part that ends ahead starts
    at the trailing-edge node of the other part on the line). `health` gets `"step <n>: no
    forward motion, no wake shed"`; consecutive such steps give one line `"steps <first> to
    <last>: no forward motion, no wake shed"`. A value that is not finite in `nu`, in an angle,
    in `gamma` or in the loads: the march stops, returns the steps before it, and `health` gets
    `"step <n>: fault, not a number in <what>"` (`nu`, `angles`, `gamma`, `the loads`). A
    singular matrix: the same, with `"step <n>: fault, singular matrix"`.

    Refused (`InvalidDefinition`): `nu` that is not (N, 6), `angles` with a length other than N,
    `dt_s` or `wake_length_m` or `density_kgm3` that is not > 0, `te_fraction` outside 0.2 to
    0.3 (`katz1991` §13.12), `wake_core` that is not a finite number of 0 or more.
    """
    nu_all, factor = _checked(
        inputs, dt_s, te_fraction, wake_length_m, density_kgm3, wake_core, caller_site()
    )
    steps = len(nu_all)
    strips = len(layout.te_ring)
    te_ring = layout.te_ring

    # The wake: preallocated for N rows, the newest row at index `first`, rows to `last`.
    rows = np.zeros((steps, strips, 4, 3))
    row_gamma = np.zeros((steps, strips))
    first = last = steps

    times: list[float] = []
    gammas: list[NDArray[np.float64]] = []
    wrenches: list[NDArray[np.float64]] = []
    strip_forces: list[NDArray[np.float64]] = []
    health: list[tuple[int, str]] = []
    no_wake_said = False
    geometry = layout.geometry()

    last_geometry: Geometry | None = None
    last_flap = np.zeros(len(layout.flap_signals))
    last_lead: NDArray[np.float64] | None = None
    patch_corners = np.zeros((0, 4, 3))
    patch_gamma = np.zeros(0)
    last_gamma = np.zeros(len(layout.ring_part))
    key: tuple[NDArray[np.float64], NDArray[np.float64]] | None = None
    inverse = np.zeros((0, 0))

    for n in range(steps):
        time_s = n * dt_s
        nu = nu_all[n]
        angles = inputs.angles[n]
        if _not_finite(nu):
            health.append((n, "fault, not a number in nu"))
            break
        if _not_finite(np.array([float(v) for v in angles.values()], dtype=np.float64)):
            health.append((n, "fault, not a number in angles"))
            break
        onset_at = partial(_onset_at, nu=nu, gust=inputs.gust, time_s=time_s)

        # 1. geometry
        moved = layout.geometry(angles)
        flap = np.array([float(angles.get(s, 0.0)) for s in layout.flap_signals])
        if last_geometry is None:
            point_velocity = np.zeros_like(moved.collocation)
            middle_velocity = np.zeros_like(moved.seg_start)
            flap_rate = np.zeros_like(flap)
        else:
            point_velocity = (moved.collocation - last_geometry.collocation) / dt_s
            middle_velocity = (
                moved.seg_start + moved.seg_end - last_geometry.seg_start - last_geometry.seg_end
            ) / (2.0 * dt_s)
            flap_rate = (flap - last_flap) / dt_s
        onset = collocation_onset(
            moved,
            onset_at(moved.collocation),
            point_velocity,
            np.append(flap_rate, 0.0)[layout.ring_flap],
        )

        # 2. wake_advance (a new array: the stored wake changes only when the step is done)
        forward = bool(nu[0] > 0.0)
        shed = False
        wake_rows = wake_advance(rows[first:last], nu, dt_s)
        wake_row_gamma = row_gamma[first:last]
        if forward:
            aft = aft_corners(moved, te_ring, nu, dt_s, te_fraction)
        else:
            aft = moved.te_nodes.copy()
            health.append((n, NO_FORWARD_MOTION))
        corners = moved.corners.copy()
        corners[te_ring, 2] = aft[:, 1]
        corners[te_ring, 3] = aft[:, 0]
        corners.setflags(write=False)
        step_geometry = dataclasses.replace(moved, corners=corners)
        junction = junction_wake(layout, step_geometry)
        lead = junction.lead
        if forward and last_lead is not None:
            shed = True
            behind = wake_advance(last_lead, nu, dt_s)
            newest = np.stack((lead[:, 0], lead[:, 1], behind[:, 1], behind[:, 0]), axis=1)
            wake_rows = np.concatenate((newest[None], wake_rows))
            wake_row_gamma = np.concatenate((last_gamma[te_ring][None], wake_row_gamma))
        distance = np.linalg.norm(wake_rows[:, :, :2] - moved.te_nodes[None], axis=-1)
        far = np.flatnonzero(distance.min(axis=(1, 2)) > wake_length_m)
        if far.size:
            if far[0] == 0 and not no_wake_said:
                no_wake_said = True
                text = (f"no wake, wake_length_m={wake_length_m:g} m is shorter than one wake "
                        "row (said once for a run)")
                health.append((n, text))
            wake_rows, wake_row_gamma = wake_rows[: far[0]], wake_row_gamma[: far[0]]
        wake_corners = wake_rows.reshape(-1, 4, 3)
        wake_gamma = wake_row_gamma.reshape(-1)
        # The wake core: the radii of the rows of this step; wake ring w is of strip w % S.
        wake_core_m = wake_part = patch_core_m = patch_part = None
        if factor > 0.0:
            wake_core_m = march_wake_core(wake_rows, layout.strip_part, factor).reshape(-1, 4)
            wake_part = np.tile(layout.strip_part, len(wake_rows))
            patch_core_m = patch_core(junction, step_geometry.te_nodes, factor)
            patch_part = layout.strip_part[junction.patch_strip]
        # One wake for the matrix, the right side and the loads of this step.
        wake = StepWake(wake_corners, core_m=wake_core_m, part=wake_part, junction=junction,
                        patch_core_m=patch_core_m, patch_part=patch_part)

        # 3. assemble
        joints = np.array([float(angles.get(s, 0.0)) for s in layout.joint_signals])
        offset = aft - moved.te_nodes
        # The key of the inverse: the joint angles and the aft-corner offsets. The patch of the
        # junctions and its core radii are functions of the geometry of the step, so of the same
        # inputs: the key stays right with the patch in the matrix.
        if key is None or not (np.array_equal(joints, key[0]) and np.array_equal(offset, key[1])):
            matrix = assemble(step_geometry.collocation, step_geometry.normals, corners)
            add_patch(matrix, step_geometry, te_ring, wake, point_part=layout.ring_part)
            try:
                inverse = np.linalg.inv(matrix)
            except np.linalg.LinAlgError:
                health.append((n, "fault, singular matrix"))
                break
            key = (joints, offset)

        # 4. right_side (the wake rows only: the patch is in the matrix); 5. solve
        right = right_side(step_geometry, onset, wake, wake_gamma, point_part=layout.ring_part)
        gamma = solve(inverse, right)
        if _not_finite(gamma):
            health.append((n, "fault, not a number in gamma"))
            break

        # 6. loads
        gamma_rate = np.zeros_like(gamma) if n == 0 else (gamma - last_gamma) / dt_s
        # A load that overflows is the fault line below, not a NumPy warning.
        with np.errstate(over="ignore", invalid="ignore"):
            out = loads(layout, step_geometry, gamma, gamma_rate,
                        onset_at(segment_middles(step_geometry)), wake, wake_gamma,
                        density_kgm3, middle_velocity=middle_velocity, junction_core=factor)
        if _not_finite(out.part_wrench) or _not_finite(out.strip_force_n):
            health.append((n, "fault, not a number in the loads"))
            break

        # The step is done: keep its state.
        first -= int(shed)
        last = first + len(wake_rows)
        rows[first:last] = wake_rows
        row_gamma[first:last] = wake_row_gamma
        times.append(time_s)
        gammas.append(gamma)
        wrenches.append(np.asarray(out.part_wrench))
        strip_forces.append(np.asarray(out.strip_force_n))
        geometry = step_geometry
        patch_corners = junction.patch_corners
        patch_gamma = gamma[te_ring[junction.patch_strip]]
        last_geometry, last_flap, last_lead, last_gamma = moved, flap, lead, gamma

    done = len(times)
    rings, parts = len(layout.ring_part), len(layout.part_names)
    return MarchOutput(
        time_s=read_only(times, np.float64),
        gamma=read_only(np.reshape(gammas, (done, rings)), np.float64),
        part_wrench=read_only(np.reshape(wrenches, (done, parts, 6)), np.float64),
        strip_force_n=read_only(np.reshape(strip_forces, (done, strips, 3)), np.float64),
        wake_corners=read_only(rows[first:last].reshape(-1, 4, 3), np.float64),
        wake_gamma=read_only(row_gamma[first:last].reshape(-1), np.float64),
        patch_corners=read_only(patch_corners, np.float64),
        patch_gamma=read_only(patch_gamma, np.float64),
        geometry=geometry,
        health=_stopped_ranges(health),
    )
