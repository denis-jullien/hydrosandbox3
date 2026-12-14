"""The result of a case: loads of each part, settled or in time, with what made them.

A result is a computed value: it compares and hashes by identity. Its arrays are read-only.
Forces in N, moments in N m about the body origin, body axes. `Result.wrench` gives a wrench of
the result as an `hs.Wrench`, about the body origin or about the centre of gravity (design 6.9).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, overload

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._site import caller_site
from hydrosandbox.definition.parts import Foil, LiftingPart, Pod, Propeller, Strut
from hydrosandbox.definition.shape import Element
from hydrosandbox.errors import InvalidGeometry, MissingKeys, UnknownKeys, nearest
from hydrosandbox.health import HealthLine, grouped, texts
from hydrosandbox.wrench import ORIGIN, Wrench

if TYPE_CHECKING:
    from hydrosandbox.definition.craft import Craft


def _read_only(values: ArrayLike, dtype: type) -> NDArray[Any]:
    array = np.array(values, dtype=dtype)
    array.setflags(write=False)
    return array


def _restore(item: Any, state: dict[str, Any]) -> None:
    """Set the fields of a frozen record from the state of `pickle` or `copy`, then make its
    arrays read-only and its mappings read-only again (`__post_init__`): a copy of an array is
    writable."""
    for name, value in state.items():
        object.__setattr__(item, name, value)
    item.__post_init__()


@dataclass(frozen=True, eq=False)
class Fields:
    """The lattice and the wake of the last step, body axes. R rings, W wake rings.

    - `corners` (R, 4, 3), `gamma` (R,) in m^2/s, `ring_part` (R,): the index of the part of
      each ring in `part_names`.
    - `wake_corners` (W, 4, 3), `wake_gamma` (W,).

    For a settled result: the steady `gamma` and the straight wake rings (a captive case keeps a
    straight wake for each `hs.Solve.free_wake_m`). For a march: the wake rows of the state after
    the last step. With the free wake (`hs.Solve.free_wake_m` not None, design 19.31) these rows
    are after the free move of the last step, not the rows that the solve of that step used.
    """

    corners: NDArray[np.float64]
    gamma: NDArray[np.float64]
    ring_part: NDArray[np.int64]
    part_names: tuple[str, ...]
    wake_corners: NDArray[np.float64]
    wake_gamma: NDArray[np.float64]

    def __post_init__(self) -> None:
        for name in ("corners", "gamma", "wake_corners", "wake_gamma"):
            object.__setattr__(self, name, _read_only(getattr(self, name), np.float64))
        object.__setattr__(self, "ring_part", _read_only(self.ring_part, np.int64))

    def __setstate__(self, state: dict[str, Any]) -> None:
        _restore(self, state)


class ElementStrips(NamedTuple):
    """The strips of one element of a lifting part (design 6.4): the element `name`, its range
    `eta_from` to `eta_to` in the shape that the mesh was made from (ruling W13 of the stage 3
    plan: `Mesh.shape_of`, `Layout.shape_of`), and `strips` (n,), the index of each of its
    strips in the strips of the part (the order of the lattice). `element_strips` makes them."""

    name: str
    eta_from: float
    eta_to: float
    strips: NDArray[np.int64]


def element_strips(elements: Sequence[Element], eta: ArrayLike, owner: str, same_eta: float
                   ) -> tuple[ElementStrips, ...]:
    """The strips of each element of `elements` (the elements of the shape that the lattice was
    made from), from `eta` (n + 1,), the node `eta` of the n strips of the lattice
    (`LatticeMesh.eta`). A strip is in an element when its two node lines are in the range of
    the element, each end widened by `same_eta`: the lattice puts a node line on each break
    (design 6.4), and it takes two hard points nearer than `same_eta` as one (the caller gives
    `mesh.lattice.SAME_ETA`), so the node line of a break can be another hard point within
    `same_eta` of it (measured: 0.5 for a break at 0.4999999999999998).

    No strip crosses a break, so each strip is in exactly one element. A strip in no element or
    in two raises `InvalidGeometry` (`owner` names the part): the shape and the lattice do not
    agree."""
    nodes = np.asarray(eta, dtype=np.float64)
    low, high = nodes[:-1], nodes[1:]
    found = tuple(
        ElementStrips(item.name, item.eta_from, item.eta_to,
                      _read_only(np.flatnonzero((low >= item.eta_from - same_eta)
                                                & (high <= item.eta_to + same_eta)), np.int64))
        for item in elements
    )
    count = np.zeros(len(low), dtype=np.int64)
    for item in found:
        count[item.strips] += 1
    wrong = np.flatnonzero(count != 1)
    if wrong.size:
        strip = int(wrong[0])
        raise InvalidGeometry(
            f"{owner}: the strip {strip} (eta {float(low[strip])!r} to {float(high[strip])!r}) "
            f"is in {int(count[strip])} elements, not one; the elements are "
            f"{', '.join(f'{e.name} ({e.eta_from!r} to {e.eta_to!r})' for e in elements)}",
            data={"owner": owner, "strip": strip, "elements": [e.name for e in elements]},
        )
    return found


class PartStrips(NamedTuple):
    """What `LoadsView.element` reads of one lifting part, made by the simulator (design 6.4):

    - `moment_nm` (S, 3) settled or (K, S, 3) in time: the moment about the body origin of the
      lattice loads of each strip of the run, all the parts (one array for all the parts, not a
      copy for each part), or None from an engine that gives none;
    - `drag_moment_nm`: the same for the section drag of each strip, None with no section
      tables;
    - `rows` (n,): the strips of the part in these arrays (the order of the lattice);
    - `elements`: the strips of each element of the part (`ElementStrips`, an index in `rows`).

    The arrays are those of the engine (read-only); a `PartLoads` keeps a reference, so a view of
    the loads pays for no copy of them."""

    moment_nm: NDArray[np.float64] | None
    drag_moment_nm: NDArray[np.float64] | None
    rows: NDArray[np.int64]
    elements: tuple[ElementStrips, ...]


@dataclass(frozen=True, eq=False)
class PartLoads:
    """The loads of one part: `part`, the lifting part of the craft of the simulator.

    - `wrench_body` (6,) settled or (K, 6) in time, and `strip_force_n` (strips, 3) or
      (K, strips, 3): the lattice, with the strips of the part in the order of the lattice.
    - `viscous_wrench_body` (6,) or (K, 6): the section drag of the part plus the junction drag
      of the part (design 19.36), plus with a free surface the drag of a strut at the waterline
      (free-surface design 5.6). `strip_drag_n` (strips, 3) or (K, strips, 3): the section drag
      of each strip. Both are zero when the solve has no section tables.

    Private, for `LoadsView.element`: `_strips`, the moments of the strips and the strips of
    each element (`PartStrips`). A record of a simulator has it; a record made by hand or a
    record of an element has None.
    """

    part: LiftingPart = field(repr=False)
    wrench_body: NDArray[np.float64]
    strip_force_n: NDArray[np.float64]
    viscous_wrench_body: NDArray[np.float64]
    strip_drag_n: NDArray[np.float64]
    _strips: PartStrips | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        for name in ("wrench_body", "strip_force_n", "viscous_wrench_body", "strip_drag_n"):
            object.__setattr__(self, name, _read_only(getattr(self, name), np.float64))

    def __setstate__(self, state: dict[str, Any]) -> None:
        _restore(self, state)
        # The arrays of `_strips` of a copy are writable: read-only views of them (a flag on a
        # view, not a copy, so an array that the parts share stays one array in memory).
        strips = self._strips
        if strips is not None:
            object.__setattr__(self, "_strips", PartStrips(
                _read_only_view(strips.moment_nm), _read_only_view(strips.drag_moment_nm),
                _read_only_view(strips.rows),
                tuple(item._replace(strips=_read_only_view(item.strips))
                      for item in strips.elements)))


def _read_only_view[T: np.ndarray | None](array: T) -> T:
    """`array` when it is None or read-only, else a read-only view of it (no copy)."""
    if array is None or not array.flags.writeable:
        return array
    view = array.view()
    view.setflags(write=False)
    return view


@dataclass(frozen=True, eq=False)
class PodLoads:
    """The loads of one pod: `part`, the pod of the craft of the simulator; `wrench_body` (6,)
    settled or (K, 6) in time, the pod drag (design 19.36). Zero when the solve has no
    section tables."""

    part: Pod = field(repr=False)
    wrench_body: NDArray[np.float64]

    def __post_init__(self) -> None:
        object.__setattr__(self, "wrench_body", _read_only(self.wrench_body, np.float64))

    def __setstate__(self, state: dict[str, Any]) -> None:
        _restore(self, state)


class PropellerLoad(NamedTuple):
    """The load of one propeller (`sim.propulsion.propeller_loads`, design 19.36).
    `advance_ratio` is the `J` that the curve used (clipped to the range), or `nan` for a stopped
    propeller. `wrench_body` (6,) is the force and the moment about the body origin; it is zero
    for a stopped or a reversed propeller."""

    propeller: str
    thrust_n: float
    torque_nm: float
    power_w: float
    advance_ratio: float
    wrench_body: NDArray[np.float64]


class LoadsView:
    """The loads of the parts, the pods and the propellers of a result, by part.

    `propellers`: the part and the `PropellerLoad` of each propeller with an
    `OpenWater` record, by name, for a step of `advance` (design 19.36, "Outputs"). None for a
    result with no propeller term (a captive or a prescribed case): a propeller is then not a
    key.

    `craft`: the craft of the simulator, or None. With it, `of` also takes the object of the
    craft file of a part (`Craft.own`)."""

    def __init__(
        self,
        parts: Mapping[str, PartLoads],
        pods: Mapping[str, PodLoads] | None = None,
        propellers: Mapping[str, tuple[Propeller, PropellerLoad]] | None = None,
        craft: Craft | None = None,
    ) -> None:
        self._parts = MappingProxyType(dict(parts))
        self._pods = MappingProxyType(dict(pods or {}))
        self._propellers = None if propellers is None else MappingProxyType(dict(propellers))
        self._craft = craft

    @overload
    def of(self, part: LiftingPart) -> PartLoads: ...

    @overload
    def of(self, part: Pod) -> PodLoads: ...

    @overload
    def of(self, part: Propeller) -> PropellerLoad: ...

    def of(self, part: LiftingPart | Pod | Propeller) -> PartLoads | PodLoads | PropellerLoad:
        """The loads of `part`, a lifting part, a pod or (in a step of `advance`) a propeller
        with an `OpenWater` record: a part object of the craft of the simulator (for example
        `craft.part("front_foil")`). A part equal to it is the same key. With the craft of the
        simulator (a result of a simulator), the part as the craft file writes it is the same
        key too (`Craft.own`: a craft in other axes).

        Raise `UnknownKeys` for another key: a text, a part of another kind, a propeller with no
        `OpenWater` record, a part with an unknown name, or a part with the name of a known part
        and another definition. The error gives the nearest name, the names of the lifting
        parts, of the pods and of the propellers, and the site of the call."""
        return self._found(part, "loads.of")

    def _found(
        self, part: LiftingPart | Pod | Propeller, call: str
    ) -> PartLoads | PodLoads | PropellerLoad:
        """The lookup of `of` and of `element` (`call` names the method in an error)."""
        props = self._propellers
        if props is not None and isinstance(part, Propeller):
            held = props.get(part.name)
            if held is not None and (held[0] == part or self._own(part, held[0])):
                return held[1]
        pods = list(self._pods)
        known = list(self._parts) + pods + list(props or {})
        is_pod = isinstance(part, Pod)
        lifting = isinstance(part, Foil | Strut) or is_pod
        found: PartLoads | PodLoads | None = None
        if lifting:
            found = self._pods.get(part.name) if is_pod else self._parts.get(part.name)
        if found is not None and (found.part == part or self._own(part, found.part)):
            return found
        site = caller_site()
        name = part if isinstance(part, str) else getattr(part, "name", None)
        key = name if isinstance(name, str) else repr(part)
        hint = nearest(key, known)
        propeller = props is not None and isinstance(part, Propeller)
        if found is not None or (propeller and key in (props or {})):
            reason = (
                f"the given part is not the part {key!r} of the craft of the simulator (same "
                "name, other definition)"
            )
        elif isinstance(part, str):
            handle = f"craft.part({hint!r})" if hint is not None else "a part of craft.parts"
            reason = f"give the part object ({handle}), not the text {key!r}"
        elif lifting:
            shown = f"; did you mean {hint}?" if hint is not None else ""
            reason = f"no loads of the part {key!r}{shown}"
        elif propeller:
            reason = (
                f"no loads of the propeller {key!r}: a propeller has loads only with an "
                "open-water record"
            )
        else:
            reason = f"{key!r} is a {type(part).__name__}, not a lifting part or a pod"
        listed = ", ".join(self._parts)
        if pods:
            listed += f"; the pods are {', '.join(pods)}"
        if props:
            listed += f"; the propellers with an open-water record are {', '.join(props)}"
        raise UnknownKeys(
            f"result: {call}: {reason}. The lifting parts of the craft of the simulator are "
            f"{listed}; called at {site}",
            data={"keys": [key], "nearest": [hint], "known": known, "site": site},
        )

    def _own(self, part: LiftingPart | Pod | Propeller, held: object) -> bool:
        """True when the craft of the simulator gives `held` for `part` (`Craft.own`): `part`
        is the object of the craft file. False with no craft, or when the craft refuses it."""
        if self._craft is None:
            return False
        try:
            own = self._craft.own(part)
        except UnknownKeys:
            return False
        return own is held or own == held

    def element(self, part: LiftingPart, element_name: str) -> PartLoads:
        """The loads of the element `element_name` of the lifting part `part` (design 6.4): the
        sum of the loads of the strips of the element, about the body origin in body axes, in a
        `PartLoads` record (settled or in time, as `of`). `part` is a part object, found as `of`
        finds it (the object of the craft, an equal object, or the object as the craft file
        writes it); the element name is a text. The elements are those of the shape that the
        mesh was made from (`Mesh.shape_of`, ruling W13 of the stage 3 plan), kept in the
        result when it was made: the exact shape of the part is not read.

        A part with one element (a typed part: the element has the name of the part): the
        element gives the record of `of(part)` itself, with all its terms.

        An element of a part with two elements or more: the strips whose two node lines are in
        the range of the element (no strip crosses a break: each strip is in one element). The
        record holds the terms of the strips only:

        - `wrench_body`: the force of the strips (`strip_force_n`) and their moment, from the
          segments and the rings of each strip (the terms of the part wrench; a chordwise segment
          on the line between two strips gives half of its force and moment to each strip, so a
          segment on a break gives half to each element);
        - `strip_force_n`, `strip_drag_n`: the rows of the strips of the element;
        - `viscous_wrench_body`: the section drag of the strips and its moment (zero with no
          section tables).

        It leaves out the terms of a part that are not loads of a strip: the junction drag of a
        strut end (`viscous_wrench_body` of the part has it) and the loads of the pods and of the
        propellers (`of(pod)`, `of(propeller)`). So the sum of the element loads of a part is
        the part load to the round-off of the order of the sums (fp64 on the reference engine,
        fp32 on the GPU engine), less the junction drag of the part.

        A part that `of` refuses gives the error of `of`; a pod (no elements) and an element name
        that the part does not have raise `UnknownKeys`, the second with the nearest name and
        the names of the elements of the part. A record that holds no elements or no moments of
        its strips (made by hand, not by a simulator) raises `MissingKeys`."""
        site = caller_site()
        loads = self._found(part, "loads.element")
        if not isinstance(loads, PartLoads):
            raise UnknownKeys(
                f"result: loads.element: {part.name!r} is a {type(part).__name__}, which has no "
                f"elements; give a lifting part; called at {site}",
                data={"keys": [part.name], "known": list(self._parts), "site": site},
            )
        part_name = loads.part.name
        strips_of = loads._strips
        if strips_of is None:
            raise MissingKeys(
                f"result: loads.element: the loads of the part {part_name!r} hold no elements "
                f"(the record was not made by a simulator); called at {site}",
                data={"keys": [element_name], "site": site},
            )
        elements = strips_of.elements
        names = [item.name for item in elements]
        found = next((item for item in elements if item.name == element_name), None)
        if found is None:
            hint = nearest(element_name, names)
            shown = f"; did you mean {hint}?" if hint is not None else ""
            raise UnknownKeys(
                f"result: loads.element: the part {part_name!r} has no element "
                f"{element_name!r}{shown}. Its elements are {', '.join(names)}; called at {site}",
                data={"keys": [element_name], "nearest": [hint], "known": names, "site": site},
            )
        if len(elements) == 1:
            return loads
        moment, drag_moment = strips_of.moment_nm, strips_of.drag_moment_nm
        if moment is None:
            raise MissingKeys(
                f"result: loads.element: the loads of the part {part_name!r} hold no moments of "
                f"its strips (the record was not made by a simulator); called at {site}",
                data={"keys": [element_name], "site": site},
            )
        strips = found.strips
        rows = strips_of.rows[strips]
        force = loads.strip_force_n[..., strips, :]
        wrench = np.concatenate((force.sum(axis=-2), moment[..., rows, :].sum(axis=-2)), axis=-1)
        drag = loads.strip_drag_n[..., strips, :]
        viscous = (
            np.zeros_like(wrench) if drag_moment is None
            else np.concatenate((drag.sum(axis=-2), drag_moment[..., rows, :].sum(axis=-2)),
                                axis=-1)
        )
        return PartLoads(loads.part, wrench, force, viscous, drag)


@dataclass(frozen=True, eq=False)
class SeaRecord:
    """The record of the sea of a march in a sea (plan B of stage 6, task 7), one value for each
    step that the march made (K,), read-only:

    - `height_m`: the sea height (positive up) at the horizontal place of the body origin, at
      the frame of the step (`sea.height_at` of the body origin);
    - `plane_miss_m`: the largest |sea height - plane| at the fit points of the step
      (`sea.Plane.miss_m` of the fit of the step: the wave plane or the calm plane)."""

    height_m: NDArray[np.float64]
    plane_miss_m: NDArray[np.float64]

    def __post_init__(self) -> None:
        for name in ("height_m", "plane_miss_m"):
            object.__setattr__(self, name, _read_only(getattr(self, name), np.float64))

    def __setstate__(self, state: dict[str, Any]) -> None:
        _restore(self, state)


@dataclass(frozen=True)
class SeaStepRecord:
    """The record of the sea of one step of a free flight in a sea (`Outputs.sea`, plan C of
    stage 6, ruling C7): the values of `SeaRecord` for that step, made by the same function
    (`sim.sea_report.sea_record`), so that the two cannot differ. The frame of the step is that
    of the START of the step, at the place of the body before the update: after a step at the
    time `Outputs.time_s - dt_s` (`Outputs.time_s` is the time at the end of the step); after a
    step with a fault (`Outputs.stepped` False: the time of the state as it is) at the time
    `Outputs.time_s`.

    - `height_m`: the sea height (positive up) at the horizontal place of the body origin, at
      the frame of the step;
    - `plane_miss_m`: the largest |sea height - plane| at the fit points of the step."""

    height_m: float
    plane_miss_m: float


@dataclass(frozen=True, eq=False)
class Result:
    """The result of a case.

    - `time_s` (K,), or None for a settled result.
    - `total_wrench_body` (6,) or (K, 6): the sum over the parts of the lattice wrench, the
      viscous wrench of each part and the wrench of each pod.
    - `_part_loads`, `_pod_loads`: `PartLoads` by part name, in the order of the lifting parts,
      and `PodLoads` by pod name. Private: read them with `loads.of(part)`, the part object is
      the key.
    - `_viscous`: true when the solve had section tables (design 19.36); the document
      has the keys of the section drag and of the pods only then.
    - `health_lines`: the health lines of the run (`hydrosandbox.health`), not grouped: the run
      lines and the build notes, and for a case in time the step lines of each step (the step
      from 0, the row of `time_s`). `health` is their text (a property).
    - `step_time_s`: the mean wall time of one flow step (on the GPU engine with a device
      synchronisation after each step). A result read back from a store has the value of the
      run that made it.
    - `made_by`: the identities of the layers of the craft that the result reads (`shape`,
      `mechanism`, `mass`, `propulsion`: `Craft.ids`, design 6.6), of the solve (`mesh`,
      `flow`, `viscous`: the three ids of `hs.Solve`) and of the case, the engine
      (`"warp-fp32"` or `"reference-numpy"`), the platform of the engine (the numpy version,
      or the GPU, the driver and the Warp version: `sim.engines.platform_of`) and the code id
      (`hs.code_id`): `sim.simulator.RESULT_IDS`.
    - `fields`: the lattice and the wake of the last step.
    - `sea`: the `SeaRecord` of a march in a sea (`Prescribed.sea`), or None for a case with no
      sea.
    - `_cg_m` (3,) or (K, 3): the centre of gravity of all the masses at the joint angles of the
      case (one row for each step in time), or None. Private: read it with `cg_m`.
    - `_craft`: the craft of the simulator, or None. `loads.of` and `wrench` give it to the
      `LoadsView` (`Craft.own`: the part as the craft file writes it). It is not in the document
      of the result.
    - `_cg_resolve`: the function that makes `_cg_m` (a simulator gives it), or None. `cg_m`
      calls it at the first read only, keeps the value in `_cg_m` and then sets it to None. So a
      case pays for the centre of gravity only when a caller reads it.

    `pickle` and `copy` take a result. The state has `cg_m` (made then if it was not read) and no
    resolver, and it does not have `_craft`: the craft is for lookups only. So `loads.of` and
    `wrench` of a loaded or copied result take a part of the craft (`craft.part(name)`) or an
    equal part, not the object as a craft file in other axes writes it (`Craft.own`). A result
    is `eq=False`: a copy is never `==` its source. Compare the loads or `made_by`.
    """

    time_s: NDArray[np.float64] | None
    total_wrench_body: NDArray[np.float64]
    _part_loads: Mapping[str, PartLoads] = field(repr=False)
    health_lines: tuple[HealthLine, ...]
    step_time_s: float
    made_by: Mapping[str, str]
    fields: Fields
    sea: SeaRecord | None = None
    _pod_loads: Mapping[str, PodLoads] = field(default_factory=dict, repr=False)
    _viscous: bool = False
    _cg_m: NDArray[np.float64] | None = field(default=None, repr=False)
    _cg_resolve: Callable[[], NDArray[np.float64]] | None = field(default=None, repr=False)
    _craft: Craft | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.time_s is not None:
            object.__setattr__(self, "time_s", _read_only(self.time_s, np.float64))
        object.__setattr__(
            self, "total_wrench_body", _read_only(self.total_wrench_body, np.float64)
        )
        object.__setattr__(self, "_part_loads", MappingProxyType(dict(self._part_loads)))
        object.__setattr__(self, "_pod_loads", MappingProxyType(dict(self._pod_loads)))
        lines = tuple(self.health_lines)
        for line in lines:
            if not isinstance(line, HealthLine):
                raise TypeError(f"each item of the health lines of a Result is a HealthLine "
                                f"(make one with `Kind(...).line(text)`), not "
                                f"{type(line).__name__} {line!r}")
        object.__setattr__(self, "health_lines", lines)
        object.__setattr__(self, "made_by", MappingProxyType(dict(self.made_by)))
        if self._cg_m is not None:
            object.__setattr__(self, "_cg_m", _read_only(self._cg_m, np.float64))

    def __getstate__(self) -> dict[str, Any]:
        # `pickle` and `copy` cannot copy a read-only mapping or the resolver of a simulator: the
        # state holds plain dicts, the centre of gravity and no craft (class docstring).
        state = dict(self.__dict__)
        if self._cg_resolve is not None:
            state["_cg_m"] = self.cg_m
        state["_cg_resolve"] = None
        state["_craft"] = None
        for name in ("_part_loads", "_pod_loads", "made_by"):
            state[name] = dict(state[name])
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        _restore(self, state)

    @property
    def health(self) -> tuple[str, ...]:
        """The text of each condition of `health_lines` (`health.texts`): with the step words for
        a case in time, with no step words for a settled case. The order: the faults, the run
        lines, the step lines by their first step, the build notes."""
        return texts(self.health_lines, steps=self.time_s is not None)

    @property
    def loads(self) -> LoadsView:
        """The loads by part: `result.loads.of(part)`."""
        return LoadsView(self._part_loads, self._pod_loads, craft=self._craft)

    @property
    def cg_m(self) -> NDArray[np.float64]:
        """The centre of gravity of all the masses (the rigid body and each point mass), body
        axes, at the joint angles of the case: (3,) for a settled result, (K, 3) in time. It is
        made at the first read (`_cg_resolve`). A result that was not made by a simulator has
        none: `MissingKeys`."""
        if self._cg_m is None and self._cg_resolve is not None:
            object.__setattr__(self, "_cg_m", _read_only(self._cg_resolve(), np.float64))
            object.__setattr__(self, "_cg_resolve", None)
        if self._cg_m is None:
            raise MissingKeys(
                "result: no centre of gravity: the result was not made by a simulator",
                data={"keys": ["cg_m"]},
            )
        return self._cg_m

    def wrench(
        self, part: LiftingPart | Pod | None = None, *,
        about: Literal["origin", "cg"] = "origin",
    ) -> Wrench:
        """A wrench of the result in body axes: (3,) arrays settled, (K, 3) in time.

        - `part` None: `total_wrench_body`. A lifting part: its lattice wrench plus its viscous
          wrench (the two terms of the part in the total; with no section tables the lattice
          wrench alone). A pod: its drag wrench. The part object is the key, as for `loads.of`.
        - `about="origin"`: about the body origin, the values of the result. `about="cg"`:
          the same wrench about `cg_m` (`Wrench.about`; in time, about the centre of gravity
          of each step).

        In the axes of the craft file (design 6.9): `result.wrench(part, about=...)
        .in_axes(craft.axes)` turns the force, the moment and the point by index and sign. The
        origin of the file is the body origin. In a craft file in other axes, `part` is a part
        of the craft (`craft.part(name)`) or the object as the file writes it (`Craft.own`).
        """
        if part is None:
            values = self.total_wrench_body
        else:
            loads = self.loads.of(part)
            values = loads.wrench_body
            if isinstance(loads, PartLoads) and self._viscous:
                # With no section tables the viscous wrench is zero: no sum, so that a -0.0
                # of the lattice wrench stays -0.0.
                values = values + loads.viscous_wrench_body
        wrench = Wrench(values[..., :3], values[..., 3:], ORIGIN)
        if about == "origin":
            return wrench
        if about == "cg":
            return wrench.about(self.cg_m)
        raise UnknownKeys(
            f"result: wrench: about={about!r} is not 'origin' or 'cg'; called at "
            f"{caller_site()}",
            data={"keys": [str(about)], "known": ["origin", "cg"]},
        )

    def document(self) -> dict[str, Any]:
        """The result as plain data: `type`, `made_by`, `time_s` (a list or None),
        `total_wrench_body`, `parts` (one record for each part: `name`, `wrench_body`,
        `strip_force_n`), `health` (the texts), `health_lines` (the document of each group of
        `health.grouped`: the document of its worst line with `first`, `last` and `count`; design
        19.46, D6) and `step_time_s`. The fields are not in the document. With
        section tables each part also has `viscous_wrench_body` and `strip_drag_n`, and the
        document has `pods` (one record for each pod: `name`, `wrench_body`); with none, the
        document has the keys of a result with no section tables.

        `step_time_s` is a wall time, and the identity of a document has no field outside it
        (`hs.identity` reads all fields but `declared_at` and the top-level `format`). So the
        identity of a result document is not reproducible: two runs of one case give two
        identities. Compare the loads, or `made_by`, in its place."""
        parts = []
        for name, loads in self._part_loads.items():
            record = {
                "name": name,
                "wrench_body": loads.wrench_body.tolist(),
                "strip_force_n": loads.strip_force_n.tolist(),
            }
            if self._viscous:
                record["viscous_wrench_body"] = loads.viscous_wrench_body.tolist()
                record["strip_drag_n"] = loads.strip_drag_n.tolist()
            parts.append(record)
        document: dict[str, Any] = {
            "type": "Result",
            "made_by": dict(self.made_by),
            "time_s": None if self.time_s is None else self.time_s.tolist(),
            "total_wrench_body": self.total_wrench_body.tolist(),
            "parts": parts,
        }
        if self._viscous:
            document["pods"] = [
                {"name": name, "wrench_body": loads.wrench_body.tolist()}
                for name, loads in self._pod_loads.items()
            ]
        document["health"] = list(self.health)
        document["health_lines"] = [group.document() for group in grouped(self.health_lines)]
        document["step_time_s"] = self.step_time_s
        return document


# The kept form of a result: arrays and a plain record, not a pickle (the store reads no pickle).


def result_arrays(result: Result) -> tuple[dict[str, NDArray[Any]], dict[str, Any]]:
    """The arrays and the record of `result`, for a store (`hydrosandbox.sim.kept`).

    - The arrays hold each number at full precision: `total_wrench_body`, `time_s` (not for a
      settled result), `step_time_s` (0-d), `cg_m`, the fields (`fields/<name>`), the loads of
      each part (`parts/<name>/<field>`), its strips (`parts/<name>/rows`), the strips of each
      element (`parts/<name>/element/<k>`, k in the order of the elements) and their ranges
      (`parts/<name>/element_eta`, (n, 2)), the loads of each pod (`pods/<name>/wrench_body`),
      and each array of strip moments one time (`strips/<j>`): the parts share one array of a
      run, and the read gives them one array again.
    - The record holds texts, ints and flags, and as floats only the numbers of the health
      lines: the names of the parts, of the pods and of the elements, the index of the strip
      moments of each part, the health lines (the key `health_lines`: `HealthLine.document()` of
      each line, not grouped; a number is a float, the text `"inf"` or `"-inf"`, or None),
      `made_by` (a list of pairs: a JSON object does not keep its order in a store), `viscous`,
      and a flag for each value that can be None. No field of the record changes from run to
      run. `step_time_s` (a wall time) is in the arrays.
    - The record of the sea (`Result.sea`): the arrays `sea/height_m` and `sea/plane_miss_m`
      and the flag `sea` (true), only for a result with a sea. A result with no sea has no
      `sea` key and no `sea/...` array, so its kept form is that of a result of before the sea
      (plan B of stage 6, task 7), and a kept record with no `sea` key reads as `sea=None`.

    `cg_m` is made here if it was not read (as `pickle` does): the centre of gravity is kept, not
    the function that makes it."""
    arrays: dict[str, NDArray[Any]] = {
        "total_wrench_body": result.total_wrench_body,
        "step_time_s": np.array(float(result.step_time_s), dtype=np.float64),
    }
    if result.time_s is not None:
        arrays["time_s"] = result.time_s
    has_cg = result._cg_m is not None or result._cg_resolve is not None
    if has_cg:
        arrays["cg_m"] = result.cg_m
    fields_of = result.fields
    for name in ("corners", "gamma", "ring_part", "wake_corners", "wake_gamma"):
        arrays[f"fields/{name}"] = getattr(fields_of, name)
    shared: dict[int, int] = {}

    def index_of(array: NDArray[np.float64] | None) -> int | None:
        if array is None:
            return None
        if id(array) not in shared:
            shared[id(array)] = len(shared)
            arrays[f"strips/{shared[id(array)]}"] = array
        return shared[id(array)]

    parts: list[dict[str, Any]] = []
    for name, loads in result._part_loads.items():
        for field_name in ("wrench_body", "strip_force_n", "viscous_wrench_body",
                           "strip_drag_n"):
            arrays[f"parts/{name}/{field_name}"] = getattr(loads, field_name)
        strips = loads._strips
        part: dict[str, Any] = {"name": name, "strips": strips is not None}
        if strips is not None:
            part["moment"] = index_of(strips.moment_nm)
            part["drag_moment"] = index_of(strips.drag_moment_nm)
            part["elements"] = [item.name for item in strips.elements]
            arrays[f"parts/{name}/rows"] = strips.rows
            arrays[f"parts/{name}/element_eta"] = np.array(
                [[item.eta_from, item.eta_to] for item in strips.elements],
                dtype=np.float64).reshape(len(strips.elements), 2)
            for k, item in enumerate(strips.elements):
                arrays[f"parts/{name}/element/{k}"] = item.strips
        parts.append(part)
    for name, pod in result._pod_loads.items():
        arrays[f"pods/{name}/wrench_body"] = pod.wrench_body
    record: dict[str, Any] = {
        "parts": parts,
        "pods": list(result._pod_loads),
        "field_parts": list(fields_of.part_names),
        "settled": result.time_s is None,
        "cg": has_cg,
        "viscous": bool(result._viscous),
        "health_lines": [line.document() for line in result.health_lines],
        "made_by": [[name, value] for name, value in result.made_by.items()],
    }
    if result.sea is not None:
        arrays["sea/height_m"] = result.sea.height_m
        arrays["sea/plane_miss_m"] = result.sea.plane_miss_m
        record["sea"] = True
    return arrays, record


def result_from(arrays: Mapping[str, NDArray[Any]], record: Mapping[str, Any],
                craft: Craft) -> Result:
    """The `Result` of the arrays and the record of `result_arrays`, for `craft`: the craft of
    the simulator that asks. Each part of the loads is the part of `craft` with its name, and
    `craft` is the craft of the result (`loads.of` takes the object of the craft file too,
    `Craft.own`). The parts of a run share one array of strip moments again. `step_time_s` is
    the wall time of the run that made the result. `cg_m` is the kept value. A record with no
    `sea` key (a result with no sea, or a result kept before the sea) gives `sea=None`. The
    health lines are read with `HealthLine.from_document`: a record with no `health_lines` key
    (a record of before the records) raises `KeyError`, so the store takes it as not kept
    (`sim.kept`)."""
    lifting = {part.name: part for part in craft.lifting_parts()}
    pods_of = {part.name: part for part in craft.parts if isinstance(part, Pod)}
    pool: dict[int, NDArray[np.float64]] = {}

    def moments(index: Any) -> NDArray[np.float64] | None:
        if index is None:
            return None
        j = int(index)
        if j not in pool:
            pool[j] = _read_only(arrays[f"strips/{j}"], np.float64)
        return pool[j]

    parts: dict[str, PartLoads] = {}
    for part in record["parts"]:
        name = str(part["name"])
        strips: PartStrips | None = None
        if part["strips"]:
            eta = arrays[f"parts/{name}/element_eta"]
            elements = tuple(
                ElementStrips(str(element), float(eta[k, 0]), float(eta[k, 1]),
                              _read_only(arrays[f"parts/{name}/element/{k}"], np.int64))
                for k, element in enumerate(part["elements"]))
            strips = PartStrips(moments(part["moment"]), moments(part["drag_moment"]),
                                _read_only(arrays[f"parts/{name}/rows"], np.int64), elements)
        parts[name] = PartLoads(
            lifting[name], arrays[f"parts/{name}/wrench_body"],
            arrays[f"parts/{name}/strip_force_n"], arrays[f"parts/{name}/viscous_wrench_body"],
            arrays[f"parts/{name}/strip_drag_n"], _strips=strips)
    return Result(
        time_s=None if record["settled"] else arrays["time_s"],
        total_wrench_body=arrays["total_wrench_body"],
        _part_loads=parts,
        health_lines=tuple(HealthLine.from_document(line) for line in record["health_lines"]),
        step_time_s=float(arrays["step_time_s"]),
        made_by={str(name): str(value) for name, value in record["made_by"]},
        fields=Fields(
            corners=arrays["fields/corners"], gamma=arrays["fields/gamma"],
            ring_part=arrays["fields/ring_part"],
            part_names=tuple(str(name) for name in record["field_parts"]),
            wake_corners=arrays["fields/wake_corners"], wake_gamma=arrays["fields/wake_gamma"]),
        sea=SeaRecord(arrays["sea/height_m"], arrays["sea/plane_miss_m"])
        if record.get("sea", False) else None,
        _pod_loads={str(name): PodLoads(pods_of[str(name)], arrays[f"pods/{name}/wrench_body"])
                    for name in record["pods"]},
        _viscous=bool(record["viscous"]),
        _cg_m=arrays["cg_m"] if record["cg"] else None,
        _craft=craft,
    )
