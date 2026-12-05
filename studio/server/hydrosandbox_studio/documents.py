"""In the worker process: the documents of a picture that are not arrays. The things of the
craft, its outside files, the tree and the parameters.

A thing is `{kind, label, line, rows}`: `line` is the line of the craft file that declares it
(`hs.site_line` of its declaration site), or None; each row is `{label, text}`, a value as a
text with its unit. The values come from the objects of the craft and from
`hs.describe(craft).document()`. Places and directions are in body axes at zero joint angles
(the craft holds its objects in body axes). The page computes no number.

The keys of the things: `body`; the name of each part; `flaps.<name>`; `frames.<name>` (a joint
or a mount); `actuators.<name>`; `references.<name>`; `files.<shown>` (an outside file, by its
path from the folder of the craft file); `solve`.
"""

from __future__ import annotations

import hashlib
import math
import os
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import hydrosandbox as hs
from hydrosandbox.definition.parts import flap_range
from hydrosandbox.project.params import params_path

Row = tuple[str, str]
KIND_OF_PART: Mapping[type, str] = {hs.Foil: "foil", hs.Strut: "strut", hs.Pod: "pod",
                                    hs.Propeller: "propeller", hs.PointMass: "point_mass",
                                    hs.HeightRadar: "radar"}
"""The kind of a part, by its class."""
GROUPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("mass", "Mass", ("body", "point_mass")), ("foils", "Foils", ("foil",)),
    ("struts", "Struts", ("strut",)), ("pods", "Pods", ("pod",)),
    ("propulsion", "Propulsion", ("propeller",)), ("sensors", "Sensors", ("radar",)))
"""The groups of CRAFT that list things by kind (id, label, kinds), in their order. The groups
`joints` and `actuators` come after them."""
FILE_KINDS = {"foil_file": "foil file", "solid_file": "solid file", "reference": "reference file"}
NO_STORE_NOTE = ("no store folder: the kept results are not listed; give --kept FOLDER to keep "
                 "and list them")
STORE_NOTE = "the kept results are listed after the shape"
NO_SOLVE_NOTE = "display settings: the craft file has no solve(p)"
REFUSED_PARAMS = "the params file is not valid: correct it in an editor"


def shown(path: str | os.PathLike[str], folder: Path) -> str:
    """The path from `folder`, with `/`."""
    return Path(os.path.relpath(path, folder)).as_posix()


def outside_document(outside: Sequence[hs.OutsideFile], folder: Path) -> list[dict[str, Any]]:
    """The `files` of the `craft` message: each outside file of the craft
    (`hs.outside_files`), with its path from `folder` (`shown`)."""
    return [{"path": str(each.path), "shown": shown(each.path, folder), "sha256": each.sha256,
             "kind": each.kind, "parts": list(each.parts), "references": list(each.references)}
            for each in outside]


def things(loaded: hs.Loaded, outside: Sequence[hs.OutsideFile]) -> dict[str, dict[str, Any]]:
    """The things of the `craft` message, by key (module docstring)."""
    craft, file, folder = loaded.craft, loaded.path, loaded.path.parent
    described = hs.describe(craft).document()
    body = described["craft"]["body"]
    parts = {row["name"]: row for row in described["parts"]}
    frames = {row["frame"]: row for row in described["frames"]}
    controls = {row["actuator"]: row for row in described["controls"] if row["actuator"]}
    files = {name: shown(each.path, folder) for each in outside for name in each.parts}
    found: dict[str, dict[str, Any]] = {"body": _thing("body", "body", body["declared_at"], file, [
        ("mass", _unit(body["mass_kg"], "kg")), ("centre of gravity", _place(body["cg_m"])),
        ("inertia about the centre of gravity", _unit(_matrix(body["inertia_cg_kgm2"]),
                                                      "kg m²"))])}
    for part in craft.parts:
        kind = KIND_OF_PART[type(part)]
        found[part.name] = _thing(kind, part.name, part.declared_at, file,
                                  _part_rows(part, parts[part.name], files.get(part.name)))
        if isinstance(part, hs.Foil):
            for flap in part.flaps:
                found[f"flaps.{flap.name}"] = _thing("flap", flap.name, flap.declared_at, file,
                                                     _flap_rows(part, flap))
    for item in craft.mechanism:
        found[f"frames.{item.name}"] = _thing(frames[item.name]["kind"], item.name,
                                              item.declared_at, file, _frame_rows(item))
    for actuator in craft.actuators:
        control = controls[actuator.name]
        low, high = control["limits"]
        found[f"actuators.{actuator.name}"] = _thing("actuator", actuator.name,
                                                     actuator.declared_at, file, [
            ("drives", _names(control["drives"])),
            ("time constant", _unit(actuator.time_constant_s, "s")),
            ("command", control["name"]),
            ("command limits", _limits(low, high, control["unit"]))])
    for reference in craft.references:
        placement = reference.placement
        found[f"references.{reference.name}"] = _thing("reference", reference.name,
                                                       reference.declared_at, file, [
            ("file", shown(reference.file, folder)), ("unit", reference.unit),
            ("origin", _unit(_vector(placement.at_m), "m")),
            ("axes of the file", _axes(placement.axes)),
            ("measure", "yes" if reference.measure else "no"),
            ("deflection", "the default" if reference.deflection_m is None
             else _unit(reference.deflection_m, "m"))])
    for each in outside:
        name = shown(each.path, folder)
        found[f"files.{name}"] = _thing(each.kind, name, None, file, [
            ("kind", FILE_KINDS[each.kind]), ("sha256", each.sha256),
            ("parts", _names(each.parts)), ("references", _names(each.references))])
    found["solve"] = _solve_thing(loaded.solve, file)
    return found


def tree(loaded: hs.Loaded, outside: Sequence[hs.OutsideFile],
         store_folder: Path | None) -> list[dict[str, Any]]:
    """The nodes of the `tree` message: the four sections SOURCES, CRAFT, SOLVE and RESULTS.
    The mesh and the checks wait for the second part of the picture; the kept results wait
    for their job, or are `missing` with no store folder."""
    craft, folder = loaded.craft, loaded.path.parent
    sources = []
    for each in outside:
        name = shown(each.path, folder)
        sources.append(node(f"files/{name}", name, thing=f"files.{name}", icon=each.kind,
                            built=bool(each.parts),
                            shows=[*each.parts, *(f"references.{r}" for r in each.references)]))
    groups = []
    rows: dict[str, list[dict[str, Any]]] = {kind: [] for _, _, kinds in GROUPS for kind in kinds}
    rows["body"].append(node("mass/body", "body", thing="body", icon="body"))
    for part in craft.parts:
        kind = KIND_OF_PART[type(part)]
        group = next(id for id, _, kinds in GROUPS if kind in kinds)
        flaps = part.flaps if isinstance(part, hs.Foil) else ()
        rows[kind].append(node(f"{group}/{part.name}", part.name, thing=part.name, icon=kind,
                               children=[node(f"{group}/{part.name}/flaps/{flap.name}",
                                              flap.name, thing=f"flaps.{flap.name}",
                                              icon="flap", inside=f"flaps.{flap.name}")
                                         for flap in flaps]))
    for id, label, kinds in GROUPS:
        groups.append(_group(id, label, [row for kind in kinds for row in rows[kind]]))
    groups.append(_group("joints", "Joints", _joints(craft.mechanism, None)))
    groups.append(_group("actuators", "Actuators", [
        node(f"actuators/{each.name}", each.name, thing=f"actuators.{each.name}",
             icon="actuator") for each in craft.actuators]))
    solve = [node("settings", "Settings", thing="solve", icon="settings",
                  note=NO_SOLVE_NOTE if loaded.solve is None else None),
             node("mesh", "Mesh", "waiting", icon="mesh", mark="busy"),
             node("checks", "Checks", "waiting", icon="checks", mark="busy"),
             _tables(loaded.solve)]
    results = (node("results", "Kept results", "missing", icon="results", note=NO_STORE_NOTE)
               if store_folder is None else
               node("results", "Kept results", "waiting", icon="results", mark="busy",
                    note=STORE_NOTE))
    return [node("s/sources", "SOURCES", icon="section", children=sources),
            node("s/craft", "CRAFT", icon="section",
                 children=[group for group in groups if group["children"]]),
            node("s/solve", "SOLVE", icon="section", children=solve),
            node("s/results", "RESULTS", icon="section", children=[results])]


def node(id: str, label: str, state: str = "good", *, note: str | None = None,
         count: int | None = None, thing: str | None = None, icon: str,
         mark: str | None = None, inside: str | None = None, group: str | None = None,
         gate: str | None = None, built: bool = False, shows: list[str] | None = None,
         children: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    """A node of the tree."""
    return {"id": id, "label": label, "state": state, "note": note, "count": count,
            "thing": thing, "icon": icon, "mark": mark, "inside": inside, "group": group,
            "gate": gate, "built": built, "shows": shows, "children": list(children)}


def parameters(loaded: hs.Loaded) -> list[dict[str, Any]]:
    """The `parameters` of the `params` message: each parameter that the craft file asked for,
    with its value, its range, its written value and its line."""
    return [{"name": each.name, "value": float(each.value), "low": float(each.low),
             "high": float(each.high), "written": float(each.written),
             "line": _line(each.declared_at, loaded.path)} for each in loaded.params]


def params_message(picture: int, craft_file: Path,
                   found: list[dict[str, Any]]) -> dict[str, Any]:
    """The `params` message: the params file beside `craft_file` (its path from the folder of
    the craft file, whether it exists, the SHA-256 of its bytes, the set in use and the names
    of its sets, sorted by name) and the parameters `found` (`parameters`). `refused` says that
    the params file cannot be read."""
    path = params_path(craft_file)
    data = path.read_bytes() if path.is_file() else None
    use, sets, refused = None, [], None
    if data is not None:
        try:
            read = hs.read_params(craft_file)
        except hs.HsError:
            refused = REFUSED_PARAMS
        else:
            if read is not None:
                use, sets = read.use, sorted(read.sets)
    return {"type": "params", "picture": picture, "file": shown(path, craft_file.parent),
            "exists": data is not None,
            "digest": None if data is None else hashlib.sha256(data).hexdigest(),
            "use": use, "sets": sets, "parameters": found, "refused": refused}


def _thing(kind: str, label: str, site: str | None, file: Path,
           rows: Sequence[Row]) -> dict[str, Any]:
    return {"kind": kind, "label": label, "line": _line(site, file),
            "rows": [{"label": name, "text": text} for name, text in rows]}


def _line(site: str | None, file: Path) -> int | None:
    return None if not site else hs.site_line(site, file)


def _part_rows(part: hs.Part, row: Mapping[str, Any], file: str | None) -> list[Row]:
    on = ("on", row["on"] or "body")
    if isinstance(part, hs.Foil | hs.Strut):
        ends = row["ends_on"]
        rows = [on, ("ends on", "none" if not ends
                     else ", ".join(f"{end}: {other}" for end, other in ends.items())),
                ("shape", f"typed, {len(part.sections)} sections" if file is None
                 else f"from {file}")]
        if isinstance(part, hs.Foil):
            rows.append(("flaps", _names(flap.name for flap in part.flaps)))
        return rows
    if isinstance(part, hs.Pod):
        return [on, ("nose", _place(part.nose_m)),
                ("length", _unit(part.stations[-1][0] - part.stations[0][0], "m")),
                ("largest radius", _unit(max(radius for _, radius in part.stations), "m")),
                ("stations", str(len(part.stations)))]
    if isinstance(part, hs.Propeller):
        low, high = part.limits_revps
        return [on, ("centre", _place(part.position_m)),
                ("diameter", _unit(part.diameter_m, "m")), ("axis", _direction(part.axis)),
                ("speed travel", f"{_n(low)} to {_n(high)} rev/s"),
                ("open-water curve", "none" if part.open_water is None else "given")]
    if isinstance(part, hs.PointMass):
        return [on, ("mass", _unit(part.mass_kg, "kg")), ("place", _place(part.position_m))]
    return [on, ("place", _place(part.position_m)), ("boresight", _direction(part.boresight))]


def _flap_rows(part: hs.Foil, flap: hs.Flap) -> list[Row]:
    low, high = flap.limits_rad
    if flap.span_m is not None:
        span = "; ".join(f"{element}: {_n(a)} to {_n(b)} m" for element, (a, b) in flap.span_m)
    elif flap.eta is not None:
        span = f"eta {_n(flap.eta[0])} to {_n(flap.eta[1])}"
    else:
        span = "all of the span"
    hinge = ("from the source file" if flap.hinge_x_over_c is None
             else f"{_n(flap.hinge_x_over_c)} of the chord")
    rows = [("foil", part.name), ("hinge", hinge),
            ("travel", f"{_n(math.degrees(low))} to {_n(math.degrees(high))} deg"),
            ("span", span)]
    if flap.span_m is not None:
        # a flap given in metres: the two ends as fractions of the span (`flap_range`)
        start, end = flap_range(part, flap)
        rows.append(("place on the span", f"{_n(start)} to {_n(end)} of the span"))
    return [*rows, ("command", str(flap.command))]


def _frame_rows(item: hs.Joint | hs.Mount) -> list[Row]:
    parent = ("parent", "body" if item.parent is None else item.parent.name)
    if isinstance(item, hs.Joint):
        low, high = item.limits_rad
        return [parent, ("pivot", _place(item.at_m)), ("axis", _direction(item.axis)),
                ("travel", f"{_n(math.degrees(low))} to {_n(math.degrees(high))} deg"),
                ("command", str(item.command))]
    return [parent, ("place", _place(item.at_m)),
            ("rotation", "none" if item.rotation is None else _matrix(item.rotation))]


def _joints(items: Sequence[hs.Joint | hs.Mount],
            parent: hs.Joint | hs.Mount | None) -> list[dict[str, Any]]:
    """The rows of the joints and the mounts whose parent is `parent`, each with the rows of
    its children below it."""
    return [node(f"joints/{item.name}", item.name, thing=f"frames.{item.name}",
                 icon="joint" if isinstance(item, hs.Joint) else "mount",
                 children=_joints(items, item))
            for item in items if (item.parent is None and parent is None)
            or (item.parent is not None and parent is not None
                and item.parent.name == parent.name)]


def _group(id: str, label: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    return node(id, label, icon="group", group=id, count=sum(1 for _ in _walk(rows)),
                children=rows)


def _walk(nodes: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    for each in nodes:
        yield each
        yield from _walk(each["children"])


def _tables(solve: hs.Solve | None) -> dict[str, Any]:
    tables = None if solve is None else solve.tables
    if tables == "kept":
        return node("tables", "Drag tables", "waiting", icon="tables", mark="busy",
                    note="the drag tables of the store wait for their check")
    note = ("no drag tables" if tables is None or isinstance(tables, str)
            else f"{len(tables)} drag tables given")
    return node("tables", "Drag tables", icon="tables", note=note)


def _solve_thing(solve: hs.Solve | None, file: Path) -> dict[str, Any]:
    used = hs.export.display_solve() if solve is None else solve
    tables = used.tables
    rows: list[Row] = [] if solve is not None else [("settings", NO_SOLVE_NOTE)]
    low, high = used.speed_range_ms
    small, large = used.step_ratio_limits
    rows += [("step", _unit(used.dt_s, "s")),
             ("reference speed", _unit(used.reference_speed_ms, "m/s")),
             ("speed range", f"{_n(low)} to {_n(high)} m/s"),
             ("step ratio limits", f"{_n(small)} to {_n(large)}"),
             ("engine", used.engine),
             ("drag tables", "none" if tables is None else tables if isinstance(tables, str)
              else f"{len(tables)} given"),
             ("loft tolerance", f"{_n(used.loft_tolerance)} of the mean chord"),
             ("solid cuts", used.solid_cuts),
             ("solid tolerance", f"{_n(used.solid_tolerance)} of the mean chord")]
    return _thing("solve", "solve", None if solve is None else solve.declared_at, file, rows)


def _limits(low: float, high: float, unit: str) -> str:
    """Limits of a command in the unit of the core (`"rad"` or `"rev/s"`); in degrees for
    `"rad"`, as the travel of a joint or of a flap."""
    if unit == "rad":
        low, high, unit = math.degrees(low), math.degrees(high), "deg"
    return f"{_n(low)} to {_n(high)} {unit}"


def _n(value: float) -> str:
    return f"{float(value):.6g}"


def _unit(value: float | str, unit: str) -> str:
    return f"{value if isinstance(value, str) else _n(value)} {unit}"


def _vector(values: Iterable[float]) -> str:
    return "(" + ", ".join(_n(value) for value in values) + ")"


def _place(values: Iterable[float]) -> str:
    return f"{_vector(values)} m, body axes"


def _direction(values: Iterable[float]) -> str:
    return f"{_vector(values)}, body axes"


def _matrix(rows: Iterable[Iterable[float]]) -> str:
    return "(" + ", ".join(_vector(row) for row in rows) + ")"


def _axes(axes: hs.Axes) -> str:
    return f"forward {axes.forward}, starboard {axes.starboard}, down {axes.down}"


def _names(names: Iterable[str]) -> str:
    listed = list(names)
    return ", ".join(listed) if listed else "none"
