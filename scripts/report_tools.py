"""The tooling of the report of stage 3 (`scripts/report_stage3.py`; rulings W3 and W12 of the
stage 3 plan): one physical motion on two crafts with two body origins and two sets of axes.
`tests/test_report_stage3.py` tests it.

- `moved_nu`: the same physical motion at another body origin. The craft file has its body origin
  at the CAD origin, the typed craft of stage 2 had it elsewhere: the velocity of the new origin is
  `v + omega x dr`, with `dr` the new origin in the body axes of the old craft, and the rates stay.
- `about_old_origin`: a wrench about the new origin moved to the old origin (`M + dr x F`). The
  report gives each wrench about ONE fixed physical point, the body origin of the typed craft of
  stage 2, in body axes. The two crafts have the same body axes inside the package (a craft file
  in other axes is turned to body axes), so no axis turn is needed on a result.
- `negated`: the yaw angles and the yaw commands with the other sign. The yaw axis of the
  MiniPOC craft file points body up; that of the typed MiniPOC pointed body down.
- `rebuilt`: a craft made again from the objects of another craft, with each place, direction and
  inertia changed by given functions, and joints, flaps, parts and the body given by hand (the
  variants of the steps, ruling W12).
- `moved_craft`: a typed craft moved to another origin and written in other axes (step 0).
- `captive_case`: one captive case of a `Variant` as the same physical motion, each wrench about
  the old origin.
- `wake_along`: a diagnostic: the straight wake of a captive solve along a given velocity.

Body axes: +x forward, +y starboard, +z down.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any, NamedTuple, cast

import numpy as np
from numpy.typing import ArrayLike, NDArray

import hydrosandbox as hs
from hydrosandbox.axes import turn_of
from hydrosandbox.case.cases import BODY_VELOCITIES
from hydrosandbox.definition.parts import (
    Body,
    BodyDirection,
    Flap,
    Foil,
    HeightRadar,
    Joint,
    Mount,
    Part,
    Pod,
    PointMass,
    Propeller,
    Strut,
    Thing,
    Vn300,
)
from hydrosandbox.sim import simulator as simulator_module
from hydrosandbox.store import Store
from tests.baseline import adapter

type Vec3 = tuple[float, float, float]
type Mat3 = tuple[Vec3, Vec3, Vec3]
type Array = NDArray[np.float64]


# The tooling: one physical motion on two crafts with two origins.


def moved_nu(nu: ArrayLike, dr_m: ArrayLike) -> Array:
    """The body velocity (u, v, w, p, q, r) of the same physical motion at a body origin that is
    at `dr_m` from the old one (in the body axes of the old craft): the velocity of the new origin
    is `v + omega x dr`; the rates stay."""
    values = np.asarray(nu, dtype=np.float64)
    shift = np.asarray(dr_m, dtype=np.float64)
    return np.concatenate((values[:3] + np.cross(values[3:], shift), values[3:]))


def about_old_origin(wrench: ArrayLike, dr_m: ArrayLike) -> Array:
    """A wrench (force, moment; body axes) about the new origin, about the old origin: the moment
    `M + dr x F`, with `dr` the new origin in the body axes of the old craft."""
    values = np.asarray(wrench, dtype=np.float64)
    shift = np.asarray(dr_m, dtype=np.float64)
    return np.concatenate((values[:3], values[3:] + np.cross(shift, values[:3])))


def negated(values: Mapping[str, float], names: Sequence[str]) -> dict[str, float]:
    """`values` with the value of each name of `names` negated (the yaw angles and commands)."""
    return {name: (-value if name in names else value) for name, value in values.items()}


def to_file(axes: Sequence[str], vector: Sequence[float]) -> Vec3:
    """A body vector in the file axes `axes`: the inverse of the turn of `hs.Craft` (body
    component `i` is file component `j_i` with its sign, so file component `j_i` is body component
    `i` with that sign)."""
    found = [0.0, 0.0, 0.0]
    for i, (j, negative) in enumerate(turn_of(tuple(axes))):
        found[j] = 0.0 - float(vector[i]) if negative else float(vector[i])
    return (found[0], found[1], found[2])


def matrix_to_file(axes: Sequence[str], matrix: Sequence[Sequence[float]]) -> Mat3:
    """A body matrix (an inertia) in the file axes `axes`: `R^T M R` by index and sign."""
    turn = turn_of(tuple(axes))
    found = [[0.0, 0.0, 0.0] for _ in range(3)]
    for i, (j, ni) in enumerate(turn):
        for k, (m, nk) in enumerate(turn):
            value = float(matrix[i][k])
            found[j][m] = 0.0 - value if ni != nk else value
    rows = [(row[0], row[1], row[2]) for row in found]
    return (rows[0], rows[1], rows[2])


def _same(vector: Vec3) -> Vec3:
    return vector


def _same_matrix(matrix: Mat3) -> Mat3:
    return matrix


@dataclasses.dataclass(frozen=True)
class Change:
    """How `rebuilt` makes the objects again: `place` for each place, `direction` for each given
    direction (a default `BodyDirection` stays), `matrix` for the inertia; `joints` gives new
    fields of a joint by its name (applied after `place` and `direction`), `flaps` a new flap by
    its name, `body` a new body (then `place` and `matrix` are not applied to it), `parts` a new
    part by its name (its `on`, its `ends_on` and its flaps are made again as for another part)."""

    place: Callable[[Vec3], Vec3] = _same
    direction: Callable[[Vec3], Vec3] = _same
    matrix: Callable[[Mat3], Mat3] = _same_matrix
    joints: Mapping[str, Mapping[str, Any]] = dataclasses.field(default_factory=dict)
    flaps: Mapping[str, Flap] = dataclasses.field(default_factory=dict)
    body: Body | None = None
    parts: Mapping[str, Part] = dataclasses.field(default_factory=dict)


class _Rebuild:
    """The objects of one craft made again, each one time (by its kind and name: the names of the
    parts, of the frames and of the flaps of a craft are each one time in it; a part given by
    hand replaces the part of that name)."""

    def __init__(self, change: Change) -> None:
        self.change = change
        self.done: dict[str, object] = {}

    def _direction(self, vector: Vec3) -> Vec3:
        return vector if isinstance(vector, BodyDirection) else self.change.direction(vector)

    def frame(self, item: Joint | Mount | None) -> Joint | Mount | None:
        if item is None:
            return None
        key = f"frame/{item.name}"
        if key in self.done:
            return cast(Joint | Mount, self.done[key])
        parent = self.frame(item.parent)
        made: Joint | Mount
        if isinstance(item, Joint):
            fields: dict[str, Any] = {"at_m": self.change.place(item.at_m),
                                      "axis": self.change.direction(item.axis), "parent": parent}
            fields.update(self.change.joints.get(item.name, {}))
            made = dataclasses.replace(item, **fields)
        else:
            rotation = None
            if item.rotation is not None:
                raise ValueError(f"report: the mount {item.name} has a rotation; no rule here")
            made = dataclasses.replace(item, at_m=self.change.place(item.at_m),
                                       rotation=rotation, parent=parent)
        self.done[key] = made
        return made

    def flap(self, item: Flap) -> Flap:
        key = f"flap/{item.name}"
        if key not in self.done:
            self.done[key] = self.change.flaps.get(item.name, item)
        return cast(Flap, self.done[key])

    def part(self, item: Part) -> Part:
        key = f"part/{item.name}"
        if key in self.done:
            return cast(Part, self.done[key])
        given = self.change.parts.get(item.name)
        source = item if given is None else given
        on = self.frame(source.on)
        made: Part
        if isinstance(source, Foil | Strut):
            ends = None
            if source.ends_on is not None:
                ends = {end: cast(Foil | Strut, self.part(other))
                        for end, other in source.ends_on.items()}
            sections = tuple(dataclasses.replace(section, le_m=self.change.place(section.le_m))
                             for section in source.sections)
            if isinstance(source, Foil):
                made = dataclasses.replace(source, sections=sections, on=on, ends_on=ends,
                                           flaps=tuple(self.flap(f) for f in source.flaps))
            else:
                made = dataclasses.replace(source, sections=sections, on=on, ends_on=ends)
        elif isinstance(source, Pod):
            made = dataclasses.replace(source, nose_m=self.change.place(source.nose_m), on=on)
        elif isinstance(source, Propeller):
            made = dataclasses.replace(source, position_m=self.change.place(source.position_m),
                                       axis=self._direction(source.axis), on=on)
        elif isinstance(source, PointMass):
            made = dataclasses.replace(source, position_m=self.change.place(source.position_m),
                                       on=on)
        elif isinstance(source, HeightRadar):
            made = dataclasses.replace(source, position_m=self.change.place(source.position_m),
                                       boresight=self._direction(source.boresight), on=on)
        elif isinstance(source, Vn300):
            made = dataclasses.replace(source, position_m=self.change.place(source.position_m),
                                       x_axis=self._direction(source.x_axis),
                                       z_axis=self._direction(source.z_axis), on=on)
        else:
            raise TypeError(f"report: no rule for the part kind {type(source).__name__}")
        self.done[key] = made
        return made

    def thing(self, item: Thing) -> Thing:
        if isinstance(item, Joint):
            return cast(Joint, self.frame(item))
        if isinstance(item, Flap):
            return self.flap(item)
        return cast(Thing, self.part(cast(Part, item)))

    def body(self, item: Body) -> Body:
        if self.change.body is not None:
            return self.change.body
        return Body(item.mass_kg, self.change.place(item.cg_m),
                    inertia_cg_kgm2=self.change.matrix(item.inertia_cg_kgm2))


def rebuilt(craft: hs.Craft, change: Change, *, name: str | None = None,
            axes: hs.Axes | None = None, references: bool = False) -> hs.Craft:
    """`craft` made again with `change` (`Change`), as a new `hs.Craft` in the axes `axes` (None:
    body axes). `references`: keep the references of `craft` (they are in body axes: only with
    `axes` None)."""
    rebuild = _Rebuild(change)
    parts = [rebuild.part(part) for part in craft.parts]
    actuators = [dataclasses.replace(act, drives=tuple(rebuild.thing(t) for t in act.drives))
                 for act in craft.actuators]
    refs = tuple(craft.references) if references else ()
    return hs.Craft(name or craft.name, parts, body=rebuild.body(craft.body), axes=axes,
                    actuators=actuators, references=refs)


def moved_craft(craft: hs.Craft, dr_m: Sequence[float], axes: hs.Axes,
                flipped: Sequence[str] = ()) -> hs.Craft:
    """The typed craft `craft` (body axes) with its body origin moved to `dr_m` (in its body
    axes) and written in the file axes `axes`: each place `p` becomes `p - dr` in file axes,
    each direction and the inertia are turned to file axes; `hs.Craft(axes=axes)` turns them back.
    The axis of each joint of `flipped` is negated (the same joint with the other sign of its
    angle)."""
    shift = tuple(float(v) for v in dr_m)

    def place(p: Vec3) -> Vec3:
        return to_file(axes, (p[0] - shift[0], p[1] - shift[1], p[2] - shift[2]))

    def direction(d: Vec3) -> Vec3:
        return to_file(axes, d)

    def matrix(m: Mat3) -> Mat3:
        return matrix_to_file(axes, m)

    joints = {}
    for item in craft.things():
        if isinstance(item, Joint) and item.name in flipped:
            axis = to_file(axes, (-item.axis[0], -item.axis[1], -item.axis[2]))
            joints[item.name] = {"axis": axis}
    return rebuilt(craft, Change(place=place, direction=direction, matrix=matrix,
                                 joints=joints), axes=axes)


def turned_parts(axes: hs.Axes, parts: Sequence[Part]) -> tuple[Part, ...]:
    """`parts` (written in the file axes `axes`) turned to body axes as `hs.Craft` turns them, in
    one turn (the parts of `ends_on` stay the same objects)."""
    from hydrosandbox.definition.axes import turned

    made, _, _ = turned(axes, tuple(parts), hs.Body(1.0, (0.0, 0.0, 0.0),
                                                     inertia_cg_kgm2=_UNIT), [])
    return made


_UNIT: Mat3 = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


@contextmanager
def wake_along(nu_wake: ArrayLike) -> Iterator[None]:
    """A diagnostic, not a model: inside the block the straight wake of a captive solve
    (`straight_step_wake` as `hydrosandbox.sim.simulator` calls it) runs along `-nu_wake[:3]` in
    place of the velocity of the body origin of the case. The record uses it to show that the
    difference of step 0 with rotation rates comes from the direction of that wake."""
    original = simulator_module.straight_step_wake
    given = np.asarray(nu_wake, dtype=np.float64)

    def along(layout: Any, geometry: Any, junction: Any, nu: Array, length_m: float,
              wake_core: float) -> Any:
        del nu
        return original(layout, geometry, junction, given, length_m, wake_core)

    simulator_module.straight_step_wake = along
    try:
        yield
    finally:
        simulator_module.straight_step_wake = original


class Variant(NamedTuple):
    """A craft of one step: the craft, its solve (no tables), its tables (or None), the place of
    its body origin in the body axes of the typed craft (`dr_m`), the joints whose angle has the
    other sign than in the typed craft, and the store of its kept cuts."""

    craft: hs.Craft
    solve: hs.Solve
    tables: tuple[hs.SectionTable, ...] | str | None
    dr_m: tuple[float, float, float]
    flipped: tuple[str, ...]
    store: Store | None = None


def norm(values: Array) -> float:
    """The size of a vector."""
    return float(np.linalg.norm(values))


def captive_case(variant: Variant, nu_today: ArrayLike, angles: Mapping[str, float],
                 tables: bool, wake: Array | None = None) -> dict[str, Any]:
    """One captive case (`Simulator.captive`, reference engine) of `variant`, as the same
    physical motion as the typed craft at the body velocity `nu_today` and the angles `angles`
    (by name, in the signs of the typed craft): the total wrench and the wrench of each part
    (lifting parts and pods: lattice plus viscous), about the body origin of the typed craft, in
    body axes. `wake`: the diagnostic of `wake_along` (None: the model)."""
    craft = variant.craft
    made = hs.mesh_unchecked(craft, variant.solve, store=variant.store)
    solve = variant.solve.with_(tables=variant.tables if tables else None, engine="reference")
    sim = hs.build(craft, made, solve, store=variant.store)
    nu = moved_nu(nu_today, variant.dr_m)
    motion = dict(zip(BODY_VELOCITIES, (float(v) for v in nu), strict=True))
    case = hs.Captive(motion, adapter.angles_by_name(craft, negated(angles, variant.flipped)))
    if wake is None:
        result = sim.captive(case)
    else:
        with wake_along(wake):
            result = sim.captive(case)
    parts: dict[str, list[float]] = {}
    for part in adapter.result_parts(craft):
        wrench = result.wrench(part)
        own = np.concatenate((wrench.force_n, wrench.moment_nm))
        parts[part.name] = about_old_origin(own, variant.dr_m).tolist()
    return {
        "nu": nu.tolist(),
        "total": about_old_origin(result.total_wrench_body, variant.dr_m).tolist(),
        "parts": parts,
        "cg_m": (np.asarray(result.cg_m) + np.asarray(variant.dr_m)).tolist(),
        "health": list(result.health),
        "engine": result.made_by.get("engine"),
        "failed_gates": [f"{r.name} {r.part}" for r in made.report.failed()],
        "strips": {name: int(np.count_nonzero(sim.layout.strip_part == i))
                   for i, name in enumerate(sim.layout.part_names)},
    }


