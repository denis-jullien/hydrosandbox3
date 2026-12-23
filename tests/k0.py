"""The harness of the test of K0 (design 6.7; stage 4 of the craft in Python, Task 2).

Rule K0: a kept result is the result of the code of today, read back. The test: for each edit of
a list, a run with warm kept results gives the same result as a run with no store, with a
difference of exactly 0, and the warm run makes again only what the edit changes. The list has
one edit or more in each layer of the craft and in each id of the solve settings, and an undo of
each. `tests/sim/test_k0.py` runs the lists of this module.

Decisions (stage 4, Task 2):

- The small craft S (`small_craft`): the reference boat (`hs.reference_boat()`) with one height
  radar and one reference to a text STL in a temporary folder. Its solve (`small_solve`) has the
  section tables of `tests/data/tables/boat` given by hand, in the setting "tripped", so that an
  edit of the viscosity has an effect. The counts of the rule (no coarse counts: with 2
  chordwise rings the gate `step_ratio` fails).
- The engines. One trim of S takes 162.4 s on the reference engine and 1.0 s on Warp; one
  linear model takes 14.0 s on Warp (measured 2026-12-04 on one RTX 5060 Ti). The rule of the
  task: the reference engine runs trims only if one trim of S takes less than 20 s. So on the
  reference engine a run makes the mesh and the two cases only (`CASES`); on Warp it also makes
  the trim of `boat_trim` (`TRIM`), and in the slow part its linear model (`LINEAR`).
- The MiniPOC (`minipoc`): the craft file `vessels/minipoc/minipoc.py` with its solve and no
  section tables (ruling X25 of stage 3), on Warp: the mesh, the two cases and the trim of
  `minipoc_trim` (no linear model: 40.6 s). It reads no params file (`params={}`). Two edits of
  its list are edits by a parameter of the file (stage 4, Task 6): the file loaded with one
  value from outside (`hs.load(..., params={name: value})`); the undo loads it with the written
  value.
- A run (`run`): `hs.mesh`, `hs.build` (both with the store of the run), a captive case at the
  body velocity `record.NU`, a prescribed case of `STEPS` steps at `NU` (all joint and flap
  angles 0), then the trim and the linear model of the plan, then a march of `MARCH_STEPS`
  steps from the trim with its command held (`record._march`). A cold run has no store. The warm
  runs of one list share one `CountingStore`, with a temporary folder: it counts each `put`
  and each `hold` by kind, and logs each ask (`get`, `held`) with its outcome. A count of a
  kind is what the warm run makes again. The log shows where a kind came from: a count of 0
  must come with a hit of that kind in that run (the result was read from the store, not made
  again with no `put`), and a count of 1 with a miss before the keep. Each run asks the store
  for each kind of its plan (`Plan.kinds`), so the log of a warm run has each of these kinds.
- The digests (`digests`): each array by `record.digest`, each float by `repr`, each text as
  it is. The mesh: the keys of `record._mesh`, its `made_by`, the counts of each part, the
  junction texts of the gate report, the texts of its junction warnings, and whether
  `Mesh.solve` is the solve of the call (ruling Y21 of the stage 4 plan: a mesh of a hit holds
  the solve and the parts of its caller). The solve and the part objects are inputs, not values
  of the mesh. Each result: the keys of `record._result`, its health texts, its `made_by`, the
  arrays of its `fields`, and the loads of each element of each lifting part
  (`result.loads.element`: they read the strips that a result keeps); not `step_time_s` (a
  wall time). The trim: each public field (`Trim.case` by its `TrimCase.document()`, stage 4
  Task 3), `row_left` and `tolerance_of` of each row and `buoyancy_of` of each foil, strut and
  pod; and the march from it (the keys of `record._march`: the state of the trim, then each
  step), so that the settled flow state of a trim is in the default part of the gate. The
  linear model: `a`, `b`, `eigenvalues`, `states`, `inputs`, `health` and `made_by`. "Exactly
  0": the two dicts are equal (`==` on texts); a fault names each key that differs with its two
  values.
- The edits (`Edit`): each one sets one value of the base (`Edit.to`) with a function of the
  base (`Edit.change`); its undo sets the value of the base again (`Edit.base`, read from the
  base) on the edited craft or solve. So the undo is a new object, equal to the base, with no
  arithmetic that can leave a residue below the 9th digit of an id (ruling Y4). Each edit is
  far above the 9th digit. An undo is compared with the cold run of the base (one cold run of
  the base for each list: two cold runs of one craft and solve give equal digests, measured on
  both engines).
- The table of the brief (`Edit.made` of each edit of `small_edits` and `minipoc_edits`): what
  a warm run makes again for each edit, by kind
  (`KINDS`): a mesh, a trim, a linear model, a case result (the prescribed case only: a captive
  result is not kept, ruling Y14). An undo makes nothing. `KEPT_KINDS` holds the kinds that
  the code keeps today: the test checks the counts of these kinds only, and only of the kinds
  that a run makes (no trim on the reference engine). A task that keeps a kind adds it to
  `KEPT_KINDS` (one line). Kept: the mesh (Task 2), the trim (Task 4: the warm run reads the
  trim, with its settled flow state, from the store of the build; the march from it is in the
  digests), the linear model and the result of the prescribed case (Task 5: the linear model is
  kept under the key of its trim, ruling Y10; the case result under the ids of the result and
  the case document, ruling Y14).
- One fact of the code: the time step `dt_s` is in the mesh id and in the flow id of the solve
  (`hydrosandbox.mesh.solve._MESH_FIELDS` and `_FLOW_FIELDS`), so its edit moves two ids. The
  edit of `step_ratio_limits` moves the mesh id alone (a key that misses the mesh id and holds
  the flow id fails it).

Body axes: +x forward, +y starboard, +z down.
"""

from __future__ import annotations

import dataclasses
import gc
import math
import os
import subprocess
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

from numpy.typing import NDArray
from trim_craft import boat_solve

import hydrosandbox as hs
from hydrosandbox.definition.craft import walk
from hydrosandbox.handles import Control, Quantity, Signal
from hydrosandbox.sim.trim import ROW_ORDER
from hydrosandbox.store import Kept, Store
from tests.baseline import adapter, record

ROOT = Path(__file__).resolve().parents[1]

KINDS = ("mesh", "trim", "linear_model", "case_result")
"""The kinds of a count, in the order of the columns of the table."""

KEPT_KINDS: tuple[str, ...] = ("mesh", "trim", "linear_model", "case_result")
"""The kinds that the code keeps today. The test checks the counts of these kinds only. A task
that keeps a kind adds it here."""

STEPS = 5
"""The steps of the prescribed case of a run."""

MARCH_STEPS = 3
"""The steps of the march from a trim (`run`): the settled flow state of the trim is read by
the first step."""

NOTHING = (0, 0, 0, 0)
"""The counts of an edit that makes nothing again (and of each undo)."""

ALL = (1, 1, 1, 1)
"""The counts of an edit that makes each kind again."""

KEPT_MESH = (0, 1, 1, 1)
"""The counts of an edit that keeps the mesh and makes the rest again."""


class Subject(NamedTuple):
    """A craft and its solve: the input of a run."""

    craft: hs.Craft
    solve: hs.Solve


type Pins = tuple[dict[hs.Handle, float], dict[Control, Control]]


class Plan(NamedTuple):
    """What a run makes beside the mesh and the two cases: the trim of the pins and ties that
    `trim` gives for a craft (None: no trim), and its linear model."""

    trim: Callable[[hs.Craft], Pins] | None = None
    linear: bool = False

    @property
    def kinds(self) -> tuple[str, ...]:
        """The kinds that a run of this plan makes, and asks the store for."""
        made = ["mesh", "case_result"]
        if self.trim is not None:
            made.append("trim")
            if self.linear:
                made.append("linear_model")
        return tuple(kind for kind in KINDS if kind in made)


def boat_trim(craft: hs.Craft) -> Pins:
    """The straight trim of the reference boat at 6 m/s of `tests/trim_craft.boat_craft`: the
    speed and the commands of the two flaps and of `yaw` pinned, no tie."""
    pins: dict[hs.Handle, float] = {
        hs.flight.speed: 6.0,
        craft.thing("flap_port", hs.Flap).command: 0.0,
        craft.thing("flap_stbd", hs.Flap).command: 0.0,
        craft.thing("yaw", hs.Joint).command: 0.0,
    }
    return pins, {}


def minipoc_trim(craft: hs.Craft) -> Pins:
    """The straight trim of the MiniPOC at 6 m/s of `tests/trim_craft.minipoc_craft` (the
    propellers have their open-water record): the speed and the commands of `flap_port` and
    `yaw_port` pinned, each starboard command tied to its port command."""
    pins: dict[hs.Handle, float] = {
        hs.flight.speed: 6.0,
        craft.thing("flap_port", hs.Flap).command: 0.0,
        craft.thing("yaw_port", hs.Joint).command: 0.0,
    }
    ties = {
        craft.thing(f"{name}_stbd", kind).command: craft.thing(f"{name}_port", kind).command
        for name, kind in (("flap", hs.Flap), ("yaw", hs.Joint), ("rake", hs.Joint),
                           ("prop", hs.Propeller))
    }
    return pins, ties


CASES = Plan()
"""A run with the mesh and the two cases only (the reference engine)."""

TRIM = Plan(boat_trim)
"""A run of S with its trim."""

LINEAR = Plan(boat_trim, linear=True)
"""A run of S with its trim and its linear model."""

MINIPOC = Plan(minipoc_trim)
"""A run of the MiniPOC with its trim."""


class CountingStore(Store):
    """A store that counts each `put` and each `hold` by kind (`counts`), and logs each ask and
    each keep (`log`): `(kind, "hit")` for a `get` or `held` that gives a value, `(kind,
    "miss")` for one that gives None, `(kind, "kept")` for a `put` or `hold`."""

    def __init__(self, folder: Path) -> None:
        super().__init__(folder)
        self.counts: Counter[str] = Counter()
        self.log: list[tuple[str, str]] = []

    def get(self, kind: str, key: str) -> Kept | None:
        found = super().get(kind, key)
        self.log.append((kind, "miss" if found is None else "hit"))
        return found

    def held(self, kind: str, key: str) -> object | None:
        found = super().held(kind, key)
        self.log.append((kind, "miss" if found is None else "hit"))
        return found

    def put(self, kind: str, key: str, arrays: Mapping[str, NDArray[Any]],
            record: Mapping[str, Any], *, craft: str | None = None, label: str | None = None,
            made_by: Mapping[str, str] | None = None) -> Any:
        self.counts[kind] += 1
        self.log.append((kind, "kept"))
        return super().put(kind, key, arrays, record, craft=craft, label=label, made_by=made_by)

    def hold(self, kind: str, key: str, value: object, *, craft: str, label: str,
             made_by: Mapping[str, str]) -> None:
        self.counts[kind] += 1
        self.log.append((kind, "kept"))
        super().hold(kind, key, value, craft=craft, label=label, made_by=made_by)


# The craft and the solves.


_TRIANGLES = (((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
              ((1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)))


def text_stl(path: Path) -> Path:
    """A text STL of two triangles at `path` (the form of `tests/reference/test_read.py`)."""
    lines = ["solid plate"]
    for triangle in _TRIANGLES:
        lines += ["  facet normal 0 0 1", "    outer loop"]
        lines += [f"      vertex {x!r} {y!r} {z!r}" for x, y, z in triangle]
        lines += ["    endloop", "  endfacet"]
    lines.append("endsolid plate")
    path.write_text("\n".join(lines) + "\n")
    return path


def small_craft(folder: Path) -> hs.Craft:
    """The craft S: the reference boat with the height radar `radar`, one reference and one hull,
    both the text STL `plate.stl` that this call writes in `folder` (no test reads the hull)."""
    boat = hs.reference_boat()
    radar = hs.HeightRadar("radar", (0.5, 0.0, -0.3))
    return hs.Craft("small", [*boat.parts, radar], body=boat.body, actuators=boat.actuators,
                    references=(hs.Reference(text_stl(folder / "plate.stl")),),
                    hulls=(hs.Hull("hull", folder / "plate.stl"),))


def small_solve(engine: str) -> hs.Solve:
    """The solve of S on `engine`: dt 5 ms, 6 m/s, 4 to 10 m/s, the counts of the rule, the
    tables of `tests/data/tables/boat` in the setting "tripped"."""
    return boat_solve("tripped", engine=engine)


MINIPOC_FILE = ROOT / "vessels" / "minipoc" / "minipoc.py"


def minipoc(params: Mapping[str, float] | None = None) -> Subject:
    """The MiniPOC craft file with its solve and no section tables (ruling X25), on Warp. The
    values of `params` (`hs.load`; None: the values written in the file): a params file beside
    the craft file is never read."""
    loaded = hs.load(MINIPOC_FILE, params=dict(params or {}))
    assert loaded.solve is not None
    # "none": the K0 records are of before stage 5, in unbounded water (free-surface design D1).
    return Subject(loaded.craft, loaded.solve.with_(tables=None, engine="warp",
                                                    free_surface="none"))


# A craft made again with an edit. The parts of a craft are in body axes: a craft made again
# gets no axes (`tests/minipoc_reference.py`).


def remade(craft: hs.Craft, parts: list[Any] | None = None, *, body: hs.Body | None = None,
           actuators: list[hs.FirstOrder] | None = None,
           references: list[hs.Reference] | None = None,
           hulls: list[hs.Hull] | None = None) -> hs.Craft:
    """`craft` made again in body axes with `parts`, `body`, `actuators`, `references` and
    `hulls` (None: those of `craft`). The `ends_on` of each foil and strut is on the part of `parts` with that
    name, and each actuator drives the things of `parts` with the names of its things."""
    given = list(craft.parts) if parts is None else parts
    by_name = {part.name: part for part in given}
    made: dict[str, Any] = {}

    def bound(name: str) -> Any:
        if name not in made:
            part = by_name[name]
            if isinstance(part, hs.Foil | hs.Strut) and part.ends_on is not None:
                part = dataclasses.replace(
                    part, ends_on={end: bound(other.name) for end, other in part.ends_on.items()})
            made[name] = part
        return made[name]

    new_parts = [bound(part.name) for part in given]
    frames, things = walk(craft.name, new_parts, craft.declared_at)
    named: dict[str, Any] = {**frames, **things}
    acts = [dataclasses.replace(act, drives=tuple(named.get(t.name, t) for t in act.drives))
            for act in (craft.actuators if actuators is None else actuators)]
    return hs.Craft(craft.name, new_parts, body=craft.body if body is None else body,
                    actuators=acts,
                    references=craft.references if references is None else references,
                    hulls=craft.hulls if hulls is None else hulls)


def with_part(craft: hs.Craft, name: str, **fields: Any) -> hs.Craft:
    """`craft` with the part `name` changed by `fields` (`dataclasses.replace`)."""
    assert name in craft.part_names(), name
    return remade(craft, [dataclasses.replace(part, **fields) if part.name == name else part
                          for part in craft.parts])


def with_section(craft: hs.Craft, part: str, index: int, **fields: Any) -> hs.Craft:
    """`craft` with the section `index` of the part `part` changed by `fields`."""
    found = craft.part(part)
    assert isinstance(found, hs.Foil | hs.Strut)
    sections = list(found.sections)
    sections[index] = dataclasses.replace(sections[index], **fields)
    return with_part(craft, part, sections=tuple(sections))


def with_flaps(craft: hs.Craft, names: tuple[str, ...], **fields: Any) -> hs.Craft:
    """`craft` with each flap of `names` changed by `fields`."""
    parts: list[Any] = []
    for part in craft.parts:
        if isinstance(part, hs.Foil) and any(flap.name in names for flap in part.flaps):
            flaps = tuple(dataclasses.replace(flap, **fields) if flap.name in names else flap
                          for flap in part.flaps)
            part = dataclasses.replace(part, flaps=flaps)
        parts.append(part)
    return remade(craft, parts)


def with_joint(craft: hs.Craft, name: str, **fields: Any) -> hs.Craft:
    """`craft` with the joint `name` changed by `fields`: each joint and mount on it, and each
    part on one of them, is made again on the new joint."""
    made: dict[str, Any] = {}

    def frame(item: Any) -> Any:
        if item.name not in made:
            parent = None if item.parent is None else frame(item.parent)
            changes = dict(fields) if item.name == name else {}
            if parent is not item.parent:
                changes["parent"] = parent
            made[item.name] = dataclasses.replace(item, **changes) if changes else item
        return made[item.name]

    parts: list[Any] = []
    for part in craft.parts:
        on = getattr(part, "on", None)
        parts.append(part if on is None or frame(on) is on else
                     dataclasses.replace(part, on=frame(on)))
    assert name in made, name
    return remade(craft, parts)


def with_actuator(craft: hs.Craft, name: str, **fields: Any) -> hs.Craft:
    """`craft` with the actuator `name` changed by `fields`."""
    assert any(act.name == name for act in craft.actuators), name
    return remade(craft, actuators=[dataclasses.replace(act, **fields) if act.name == name
                                    else act for act in craft.actuators])


def with_reference(craft: hs.Craft, name: str, **fields: Any) -> hs.Craft:
    """`craft` with the reference `name` (the stem of its path) changed by `fields`."""
    assert any(ref.name == name for ref in craft.references), name
    return remade(craft, references=[dataclasses.replace(ref, **fields) if ref.name == name
                                     else ref for ref in craft.references])


def with_hull(craft: hs.Craft, name: str, **fields: Any) -> hs.Craft:
    """`craft` with the hull `name` changed by `fields`."""
    assert any(hull.name == name for hull in craft.hulls), name
    return remade(craft, hulls=[dataclasses.replace(hull, **fields) if hull.name == name
                                else hull for hull in craft.hulls])


# The edits.


class Edit(NamedTuple):
    """One edit of a list: `change(subject, value)` gives the subject with one value set;
    `base` is the value of the base, `to` the value of the edit. `layers` are the ids that it
    moves (a layer of `hs.CraftIds`, or `"mesh"`, `"flow"`, `"viscous"` of the solve). `made`:
    what a warm run makes again, by kind (`KINDS`)."""

    name: str
    layers: frozenset[str]
    change: Callable[[Subject, Any], Subject]
    base: Any
    to: Any
    made: tuple[int, int, int, int]

    def edited(self, subject: Subject) -> Subject:
        """`subject` with the value of the edit."""
        return self.change(subject, self.to)

    def undone(self, subject: Subject) -> Subject:
        """`subject` with the value of the base: the undo of the edit."""
        return self.change(subject, self.base)


def _craft(change: Callable[[hs.Craft, Any], hs.Craft]) -> Callable[[Subject, Any], Subject]:
    return lambda subject, value: Subject(change(subject.craft, value), subject.solve)


def _solve(name: str) -> Callable[[Subject, Any], Subject]:
    return lambda subject, value: Subject(subject.craft, subject.solve.with_(**{name: value}))


def _edit(name: str, layers: str, change: Callable[[Subject, Any], Subject], base: Any, to: Any,
          made: tuple[int, int, int, int]) -> Edit:
    return Edit(name, frozenset(layers.split()), change, base, to, made)


def small_edits(base: Subject) -> tuple[Edit, ...]:
    """The list of edits of S (the table of the brief of Task 2), with the values of `base`."""
    craft, solve = base.craft, base.solve
    twist = craft.part("front_foil", hs.Foil).sections[0].twist_rad
    flap = craft.thing("flap_port", hs.Flap)
    rake = craft.thing("rake", hs.Joint)
    prop = craft.part("prop", hs.Propeller)
    radar = craft.part("radar", hs.HeightRadar)
    tau = next(act.time_constant_s for act in craft.actuators if act.name == "rake")
    x, y, z = radar.position_m
    return (
        _edit("front foil twist of one section +0.5 deg", "shape",
              _craft(lambda c, v: with_section(c, "front_foil", 0, twist_rad=v)),
              twist, twist + math.radians(0.5), ALL),
        # Not the hinge of the brief (0.75 to 0.70): the flaps of a foil share one hinge
        # (`hydrosandbox.definition.parts`, `_flap_rule`), and the section tables of S have the
        # hinge 0.75 only (`hydrosandbox.solver.drag_tables`, `_table_for`). The place of a
        # flap is in the shape layer too.
        _edit("flap place of flap_port eta (0.0, 0.5) to (0.0, 0.45)", "shape",
              _craft(lambda c, v: with_flaps(c, ("flap_port",), eta=v)),
              flap.eta, (0.0, 0.45), ALL),
        _edit("travel of rake to (-0.30, 0.30) rad", "mechanism",
              _craft(lambda c, v: with_joint(c, "rake", limits_rad=v)),
              rake.limits_rad, (-0.30, 0.30), KEPT_MESH),
        _edit("travel of flap_port to (-0.30, 0.30) rad", "mechanism",
              _craft(lambda c, v: with_flaps(c, ("flap_port",), limits_rad=v)),
              flap.limits_rad, (-0.30, 0.30), KEPT_MESH),
        _edit("body mass +1 kg", "mass",
              _craft(lambda c, v: remade(c, body=dataclasses.replace(c.body, mass_kg=v))),
              craft.body.mass_kg, craft.body.mass_kg + 1.0, KEPT_MESH),
        _edit("propeller diameter 0.10 to 0.12 m", "propulsion",
              _craft(lambda c, v: with_part(c, "prop", diameter_m=v)),
              prop.diameter_m, 0.12, KEPT_MESH),
        _edit("radar place z +0.01 m", "sensors",
              _craft(lambda c, v: with_part(c, "radar", position_m=v)),
              radar.position_m, (x, y, z + 0.01), NOTHING),
        _edit("time constant of rake 0.05 to 0.08 s", "actuation",
              _craft(lambda c, v: with_actuator(c, "rake", time_constant_s=v)),
              tau, 0.08, NOTHING),
        _edit("measure of the reference to False", "references",
              _craft(lambda c, v: with_reference(c, "plate", measure=v)),
              craft.references[0].measure, False, NOTHING),
        _edit("place of the hull z -0.1 m", "hull",
              _craft(lambda c, v: with_hull(c, "hull", placement=v)),
              craft.hulls[0].placement, hs.Placement((0.0, 0.0, -0.1)), NOTHING),
        # dt_s is in the mesh id and in the flow id (module docstring).
        _edit("dt_s 0.005 to 0.004 s", "mesh flow", _solve("dt_s"), solve.dt_s, 0.004, ALL),
        _edit("step_ratio_limits (0.5, 2.0) to (0.45, 2.0)", "mesh", _solve("step_ratio_limits"),
              solve.step_ratio_limits, (0.45, 2.0), ALL),
        _edit("density_kgm3 to 1000", "flow", _solve("density_kgm3"), solve.density_kgm3,
              1000.0, KEPT_MESH),
        _edit("viscosity_m2s times 1.1", "viscous", _solve("viscosity_m2s"),
              solve.viscosity_m2s, solve.viscosity_m2s * 1.1, KEPT_MESH),
    )


SMALL_WARP = ("body mass +1 kg", "time constant of rake 0.05 to 0.08 s",
              "travel of flap_port to (-0.30, 0.30) rad", "density_kgm3 to 1000",
              "step_ratio_limits (0.5, 2.0) to (0.45, 2.0)")
"""The edits of S on Warp in the default tier (mass, actuation, travel of `flap_port`, solve
flow, and the edit that moves the mesh id alone: a trim key that misses the mesh id fails
it)."""


def written() -> dict[str, float]:
    """The values that the MiniPOC craft file writes for its parameters (`p.number`)."""
    return {each.name: each.written for each in hs.load(MINIPOC_FILE, params={}).params}


def _parameter(name: str) -> Callable[[Subject, Any], Subject]:
    """The change of an edit by a parameter of the MiniPOC craft file: the file loaded with the
    one value `{name: value}` (`hs.load(..., params=)`; the other parameters take their written
    values). The craft and the solve of `minipoc`; the subject of the call is not read."""
    return lambda subject, value: minipoc({name: value})


def minipoc_edits(base: Subject) -> tuple[Edit, ...]:
    """The list of edits of the MiniPOC: one time constant, one radar place, the `measure` of
    one reference, the core of the wake (solve flow), and two parameters of the craft file
    (stage 4, Task 6): the mass (`mass_kg` +1) and the incidence of the front foil
    (`incidence_deg` +0.5). The base of the list is `minipoc()`, the written values."""
    craft, solve = base.craft, base.solve
    values = written()
    tau = next(act.time_constant_s for act in craft.actuators if act.name == "rake_port")
    radar = craft.part("radar_port", hs.HeightRadar)
    x, y, z = radar.position_m
    surfaces = next(ref for ref in craft.references if ref.measure)
    return (
        _edit("time constant of rake_port 0.05 to 0.08 s", "actuation",
              _craft(lambda c, v: with_actuator(c, "rake_port", time_constant_s=v)),
              tau, 0.08, NOTHING),
        _edit("place of radar_port z +0.01 m", "sensors",
              _craft(lambda c, v: with_part(c, "radar_port", position_m=v)),
              radar.position_m, (x, y, z + 0.01), NOTHING),
        _edit(f"measure of the reference {surfaces.name} to False", "references",
              _craft(lambda c, v: with_reference(c, surfaces.name, measure=v)),
              True, False, NOTHING),
        _edit("wake_core 1.0 to 0.8", "flow", _solve("wake_core"), solve.wake_core, 0.8,
              KEPT_MESH),
        _edit("parameter mass_kg +1 kg", "mass", _parameter("mass_kg"), values["mass_kg"],
              values["mass_kg"] + 1.0, KEPT_MESH),
        _edit("parameter incidence_deg +0.5 deg", "shape", _parameter("incidence_deg"),
              values["incidence_deg"], values["incidence_deg"] + 0.5, ALL),
    )


def ids(subject: Subject) -> dict[str, str]:
    """The id of each layer of the craft (not the whole id) and the three ids of the solve."""
    found = {name: getattr(subject.craft.ids, name) for name in hs.CraftIds._fields
             if name != "whole"}
    found.update(mesh=subject.solve.mesh_id, flow=subject.solve.flow_id,
                 viscous=subject.solve.viscous_id)
    return found


# The digests.


def _value(found: dict[str, record.Value], key: str, value: object) -> None:
    """Put `value` below `key`: a mapping by the text of each key, a handle as its text, a tuple
    by index, a record with a document by its document, else `record._walk` (which refuses a
    type that it does not know)."""
    if isinstance(value, Mapping):
        for name, item in value.items():  # pyright: ignore[reportUnknownVariableType]
            _value(found, f"{key}/{name}", item)
    elif isinstance(value, Signal | Control | Quantity):
        found[key] = str(value)
    elif isinstance(value, tuple) and not hasattr(value, "_fields"):
        for index, item in enumerate(value):  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
            _value(found, f"{key}/{index}", item)
    elif callable(getattr(value, "document", None)):
        record._document(found, key, value.document())  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage]
    else:
        record._walk(found, key, value)  # pyright: ignore[reportPrivateUsage]


def mesh_values(found: dict[str, record.Value], made: hs.Mesh) -> None:
    """The values of the mesh `made` (module docstring)."""
    record._mesh(found, made)  # pyright: ignore[reportPrivateUsage]
    _value(found, "mesh/made_by", made.made_by)
    for name, counts in made.part_meshes.items():
        record._walk(found, f"mesh/part_meshes/{name}", counts)  # pyright: ignore[reportPrivateUsage]
    _value(found, "mesh/report/junctions", made.report.junctions)
    _value(found, "mesh/free_ends", made._free_ends)  # pyright: ignore[reportPrivateUsage]


ELEMENT_FIELDS = ("wrench_body", "strip_force_n", "viscous_wrench_body", "strip_drag_n")
"""The arrays of the loads of one element (`LoadsView.element`, a `PartLoads` record)."""


def result_values(found: dict[str, record.Value], key: str, craft: hs.Craft, made: hs.Mesh,
                  result: hs.Result) -> None:
    """The values of the result `result` below `key` (module docstring). The loads of each
    element of each lifting part (`result.loads.element`, the elements of `made.shape_of`) are
    below `<key>/element/<part>/<element>`: they read the strips that a result keeps
    (`PartLoads._strips`)."""
    record._result(found, key, craft, result)  # pyright: ignore[reportPrivateUsage]
    _value(found, f"{key}/health", result.health)
    _value(found, f"{key}/made_by", result.made_by)
    record._walk(found, f"{key}/fields", result.fields)  # pyright: ignore[reportPrivateUsage]
    for part in craft.lifting_parts():
        for element in made.shape_of(part).elements:
            loads = result.loads.element(part, element.name)
            for name in ELEMENT_FIELDS:
                _value(found, f"{key}/element/{part.name}/{element.name}/{name}",
                       getattr(loads, name))


def trim_values(found: dict[str, record.Value], key: str, craft: hs.Craft, trim: hs.Trim) -> None:
    """The values of the trim `trim` below `key` (module docstring)."""
    for field in dataclasses.fields(trim):
        if not field.name.startswith("_"):
            _value(found, f"{key}/{field.name}", getattr(trim, field.name))
    for row in ROW_ORDER:
        found[f"{key}/row_left/{row}"] = trim.row_left(row)
        found[f"{key}/tolerance_of/{row}"] = trim.tolerance_of(row)
    for part in craft.parts:
        if isinstance(part, hs.Foil | hs.Strut | hs.Pod):
            found[f"{key}/buoyancy_of/{part.name}"] = trim.buoyancy_of(part)


def linear_values(found: dict[str, record.Value], key: str, model: Any) -> None:
    """The values of the linear model `model` below `key` (module docstring)."""
    for name in ("a", "b", "eigenvalues", "states", "inputs", "health", "made_by"):
        _value(found, f"{key}/{name}", getattr(model, name))


def digests(found: Mapping[str, record.Value]) -> dict[str, object]:
    """The JSON form of each value (`record.stored`)."""
    return {key: record.stored(value) for key, value in found.items()}


# A run.


def run(subject: Subject, plan: Plan, store: Store | None) -> dict[str, object]:
    """The digests of one run of `subject` (module docstring) with `store` (None: a cold run).
    The simulator, the trim and the linear model are dropped before the call returns."""
    craft, solve = subject
    found: dict[str, record.Value] = {}
    made = hs.mesh(craft, solve, store=store)
    mesh_values(found, made)
    found["mesh/solve_of_the_call"] = made.solve is solve
    sim = hs.build(craft, made, solve, store=store)
    result_values(found, "captive", craft, made,
                  adapter.captive_result(sim, craft, record.NU, {}))
    result_values(found, "prescribed", craft, made,
                  adapter.prescribed_result(sim, craft, record.NU, {}, STEPS))
    if plan.trim is not None:
        pins, ties = plan.trim(craft)
        trim = sim.trim_problem(motion=hs.STRAIGHT, ties=ties).solve(pins)
        trim_values(found, "trim", craft, trim)
        if plan.linear:
            linear_values(found, "linear_model", sim.linear_model(trim))
        # The march of the recorder (`record._march`): the state of the trim, then
        # `MARCH_STEPS` steps with the command of the trim held, the joint loads at the last.
        record._march(found, "march", adapter.neutral_names(craft), sim, craft, trim,  # pyright: ignore[reportPrivateUsage]
                      lambda base: base, MARCH_STEPS, (MARCH_STEPS,))
        del trim
    del sim, made
    gc.collect()
    return digests(found)


class Warm(NamedTuple):
    """A warm run: what it made, by kind of the plan (`made`), the asks and keeps of the store
    in the run (`log`, the form of `CountingStore.log`), and its digests (`found`)."""

    made: dict[str, int]
    log: list[tuple[str, str]]
    found: dict[str, object]


def counted(subject: Subject, plan: Plan, store: CountingStore) -> Warm:
    """A warm run of `subject` with `store`."""
    before, start = Counter(store.counts), len(store.log)
    found = run(subject, plan, store)
    return Warm({kind: store.counts[kind] - before[kind] for kind in plan.kinds},
                store.log[start:], found)


def read_faults(name: str, log: list[tuple[str, str]], expected: Mapping[str, int]) -> list[str]:
    """Each kind of `expected` whose asks in `log` do not agree with its count: a kind that the
    run did not ask for, a count of 0 whose asks are not one hit (`["hit"]`), a count of 1
    whose asks are not one miss, then one keep (`["miss", "kept"]`). A run asks the store one
    time for each kind, so each ask counts: an ask more is a fault too."""
    faults: list[str] = []
    for kind, count in expected.items():
        events = [event for each, event in log if each == kind]
        if not events:
            faults.append(f"{name}: the run did not ask the store for {kind}")
        elif count == 0 and events != ["hit"]:
            faults.append(f"{name}: {kind} is not made again, and its asks are not one hit "
                          f"(asks {events})")
        elif count == 1 and events != ["miss", "kept"]:
            faults.append(f"{name}: {kind} is made one time, and its asks are not one miss, "
                          f"then one keep (asks {events})")
    return faults


def differences(name: str, warm: Mapping[str, object], cold: Mapping[str, object],
                most: int = 20) -> list[str]:
    """Each key whose warm value is not its cold value (or that one run has and the other has
    not), with the two values: at most `most` lines and the count."""
    keys = sorted(set(warm) | set(cold))
    lines = [f"{name}: {key}: warm {warm.get(key, '(none)')!r}, cold {cold.get(key, '(none)')!r}"
             for key in keys if warm.get(key, None) != cold.get(key, None) or
             (key in warm) != (key in cold)]
    if len(lines) > most:
        lines = [*lines[:most], f"{name}: ... {len(lines)} keys differ"]
    return lines


def checked(made: Mapping[str, int], expected: tuple[int, int, int, int]) -> dict[str, int]:
    """The counts of `expected` (by kind of `KINDS`) of the kinds of `made` that the code keeps
    (`KEPT_KINDS`)."""
    wanted: dict[str, int] = dict(zip(KINDS, expected, strict=True))
    return {kind: wanted[kind] for kind in made if kind in KEPT_KINDS}


def _count_faults(name: str, warm: Warm, expected: dict[str, int]) -> list[str]:
    """A count of `warm` that is not that of the table (`expected`), then `read_faults`."""
    faults: list[str] = []
    if {kind: warm.made[kind] for kind in expected} != expected:
        faults.append(f"{name}: made {warm.made}, the table gives {expected}")
    return faults + read_faults(name, warm.log, expected)


def check_list(base: Subject, edits: tuple[Edit, ...], plan: Plan, store: CountingStore,
               log: list[str] | None = None) -> list[str]:
    """Run the list `edits` on `base` (module docstring): the warm base, then for each edit the
    warm and the cold run of the edit and the warm run of its undo. Give each fault: a warm
    result that is not its cold result, a count that is not that of the table, an ask of the
    store that does not agree with the count (`read_faults`). With `log`,
    put in it the GPU memory of this process after the first two runs and at the end
    (`gpu_memory_mib`). These two readings are a report only: no test asserts them."""
    faults: list[str] = []
    cold_base = run(base, plan, None)
    warm = counted(base, plan, store)
    if log is not None:
        log.append(f"GPU memory of this process after the base runs: {gpu_memory_mib()} MiB")
    faults += differences("base", warm.found, cold_base)
    faults += _count_faults("base", warm, {kind: 1 for kind in warm.made if kind in KEPT_KINDS})
    for edit in edits:
        edited = edit.edited(base)
        warm = counted(edited, plan, store)
        faults += differences(edit.name, warm.found, run(edited, plan, None))
        faults += _count_faults(edit.name, warm, checked(warm.made, edit.made))
        warm = counted(edit.undone(edited), plan, store)
        faults += differences(f"undo of {edit.name}", warm.found, cold_base)
        faults += _count_faults(f"undo of {edit.name}", warm, checked(warm.made, NOTHING))
    if log is not None:
        log.append(f"GPU memory of this process after {2 + 3 * len(edits)} runs: "
                   f"{gpu_memory_mib()} MiB")
    return faults


def gpu_memory_mib() -> int | None:
    """The GPU memory (MiB) that this process holds, by `nvidia-smi`; None with no reading."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, check=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        pid, _, used = line.partition(",")
        if pid.strip() == str(os.getpid()):
            return int(used.strip())
    return 0

