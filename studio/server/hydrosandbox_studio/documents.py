"""In the worker process: the documents of a picture that are not arrays. The things of the
craft, its outside files, the tree, the parameters and the `solve` message.

A thing is `{kind, label, line, rows, moves}`: `line` is the line of the craft file that
declares it (`hs.site_line` of its declaration site), or None; each row is `{label, text}`, a
value as a text with its unit; `moves` holds the keys of the things that an actuator moves (the
things that its command drives, `hs.describe(craft).document()["controls"]`: a joint gives
`frames.<name>`, a flap or a moving panel `flaps.<name>`, a propeller its part name), and is
empty for each other thing. The values come from the objects of the craft and from
`hs.describe(craft).document()`. Places and directions are in body axes at zero joint angles
(the craft holds its objects in body axes). The page computes no number.

The section SOLVE of the tree and the `solve` message come from one `SolveState`: what the
worker knows now of the mesh, its checks, its warnings and the drag tables. The section RESULTS
and the `results` message come from one `ResultsState`: what the worker knows now of the kept
results of the craft (`hs.status`).

The keys of the things: `body`; the name of each part; `flaps.<name>` (a flap or a moving panel:
a moving panel is a thing of the kind `flap`, and its first row says "moving panel"; the flaps
and the panels have one name space, ruling T5-a of the SiFly plan); `frames.<name>` (a joint
or a mount); `actuators.<name>`; `references.<name>`; `files.<shown>` (an outside file, by its
path from the folder of the craft file); `solve`.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import hydrosandbox as hs
from hydrosandbox.definition.parts import flap_range, panel_range
from hydrosandbox.project.params import params_of, params_path
from hydrosandbox_studio import sources

Row = tuple[str, str]
KIND_OF_PART: Mapping[type, str] = {hs.Foil: "foil", hs.Strut: "strut", hs.Pod: "pod",
                                    hs.Propeller: "propeller", hs.PointMass: "point_mass",
                                    hs.HeightRadar: "radar", hs.Vn300: "imu"}
"""The kind of a part, by its class."""
GROUPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("mass", "Mass", ("body", "point_mass")), ("foils", "Foils", ("foil",)),
    ("struts", "Struts", ("strut",)), ("pods", "Pods", ("pod",)),
    ("propulsion", "Propulsion", ("propeller",)), ("sensors", "Sensors", ("radar", "imu")))
"""The groups of CRAFT that list things by kind (id, label, kinds), in their order. The groups
`joints` and `actuators` come after them."""
FILE_KINDS = {"foil_file": "foil file", "solid_file": "solid file", "reference": "reference file"}
NO_STORE_NOTE = "no store folder: start with --kept FOLDER"
STORE_NOTE = "the kept results are listed after the shape"
WAITING_RESULT = "waits for the job results"
NO_SOLVE_RESULTS = "the craft file has no solve(p): the kept results are not listed"
NO_RESULT = "the store has no kept result of this craft"
NO_FOLDER = ("the store folder {folder} did not exist when the studio started: the studio made "
             "it for its reads and cuts; if the path is wrong, start again with the right --kept "
             "FOLDER")
"""The words of an empty list of kept results when the store folder did not exist at the start
of the server (`Maker.kept_absent`): a mistyped path shows."""
WAITING_PLATFORM = "the kept results wait for the platform text of the device"
NO_RESULTS_CHECK = {"failed": "the mesh failed: the kept results are not checked",
                    "stopped": "the mesh was stopped: the kept results are not checked"}
"""The words of the kept results when the solve takes the kept drag tables and the mesh failed
or was stopped: their check needs the mesh, so the job does not run."""
NO_SOLVE_NOTE = "display settings: the craft file has no solve(p)"
REFUSED_PARAMS = "the params file is not valid: correct it in an editor"
UNREADABLE_PARAMS = "the params file {file} cannot be read: {reason}; check the rights of the file"
"""The refusal of a change while the params file cannot be read."""
UNWRITABLE_PARAMS = ("the params file {file} cannot be written: {reason}; check the rights of the "
                     "file and of its folder, and the free disk space")
"""The refusal of a change that the worker could not write."""
MARK_OF_STATE = {"good": "checked", "error": "fault", "waiting": "busy", "missing": "unchecked"}
"""The mark of a state of a row of `checks` and of a gate row. The page reads the mark and has
no copy of this table."""
TABLE_NOTES = {
    "none": "no drag tables",
    "given": "the solve gives its drag tables",
    "kept": "the store keeps each drag table that a solve reads",
    "no store": ("no store folder: give a store folder (--kept FOLDER) to look for the kept "
                 "drag tables"),
}
WAITING_TABLES = "the drag tables of the store wait for the mesh"
NO_TABLE_CHECK = {"failed": "the mesh failed: the drag tables of the store are not checked",
                  "stopped": "the mesh was stopped: the drag tables of the store are not checked"}
NO_CHECK = {"failed": "the mesh failed: no check ran",
            "stopped": "the mesh was stopped: no check ran"}
WAITING_MESH = "the mesh waits for its job"


@dataclass(frozen=True)
class SolveState:
    """What the worker knows now of the mesh of a picture and of the drag tables.

    - `mesh`: `"waiting"` (the mesh job did not end), `"current"` (the mesh of now was made),
      `"failed"` (the mesh cannot be made: `message` is the error of the core) or `"stopped"`
      (the person stopped the job: `message` says it; the `solve` message says `"failed"`);
    - `changed`: while the mesh waits, the names of the ids that changed since the last mesh
      (`hs.status` names: `"shape"`, `"solve mesh"`, `"code"`);
    - `checks`: one row for each gate result of the mesh report (`checks_of`);
    - `warnings`: the warnings of the mesh, each on its thing (`warnings_of`);
    - `tables`: `"none"`, `"given"`, `"kept"`, `"missing"`, `"no store"` or `"not checked"`
      (the check gave an error: `tables_message`); None while the check of the kept drag
      tables waits for the mesh. `missing`: the jobs of the drag tables that the store does
      not keep (`table_document`)."""

    mesh: str
    changed: tuple[str, ...] = ()
    message: str | None = None
    checks: tuple[dict[str, Any], ...] = ()
    warnings: tuple[dict[str, str], ...] = ()
    tables: str | None = None
    missing: tuple[dict[str, Any], ...] = ()
    tables_message: str | None = None


@dataclass(frozen=True)
class ResultsState:
    """What the worker knows now of the kept results of a picture.

    - `state`: `"no store"` (no store folder), `"no solve"` (the craft file has no `solve(p)`),
      `"waiting"` (the job did not end), `"listed"` (`hs.status` gave the lines), `"failed"`
      (`message` says why), `"stopped"` (the person stopped the job) or `"not checked"` (the
      check needs the mesh, which failed or was stopped); for the last two `message` says it,
      and the `results` message says `"failed"`;
    - `lines`: for `"listed"`, the lines of the status (`hs.StatusLine.document()`, with no
      line of the kind `mesh`), each with `row`, the key of its row (`row_key`); for
      `"waiting"`, the lines of the last list of this craft: their rows wait (the `results`
      message holds no line of an earlier picture);
    - `store`: the store folder as a text, or None; `code`: the code id of the status;
      `no_device`: the message of `NoDevice` when the platform of the engine warp is not
      known."""

    state: str
    lines: tuple[dict[str, Any], ...] = ()
    message: str | None = None
    store: str | None = None
    code: str | None = None
    no_device: str | None = None


def shown(path: str | os.PathLike[str], folder: Path) -> str:
    """The path from `folder`, with `/`."""
    return Path(os.path.relpath(path, folder)).as_posix()


def outside_document(outside: Sequence[hs.OutsideFile], folder: Path,
                     craft: hs.Craft) -> list[dict[str, Any]]:
    """The `files` of the `craft` message: each outside file of the craft
    (`hs.outside_files`), with its path from `folder` (`shown`) and `source`, the digest that
    the `source` message of the file has for `craft` (`sources.key`: no shape is made)."""
    return [{"path": str(each.path), "shown": shown(each.path, folder), "sha256": each.sha256,
             "kind": each.kind, "parts": list(each.parts), "references": list(each.references),
             "source": sources.key(each, craft)}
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
    moved = _keys_of_driven(craft)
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
            for panel in part.panels:
                found[f"flaps.{panel.name}"] = _thing("flap", panel.name, panel.declared_at,
                                                      file, _panel_rows(part, panel))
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
            ("command limits", _limits(low, high, control["unit"]))],
            moves=[moved[name] for name in control["drives"]])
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
        places = sources.distinct(sources.placements(each, craft))
        found[f"files.{name}"] = _thing(each.kind, name, None, file, [
            ("kind", FILE_KINDS[each.kind]),
            *((f"placement {k}" if len(places) > 1 else "placement", _placement(placement))
              for k, placement in enumerate(places, 1)),
            ("sha256", each.sha256),
            ("parts", _names(each.parts)), ("references", _names(each.references))])
    found["solve"] = _solve_thing(loaded.solve, file)
    return found


def tree(loaded: hs.Loaded, outside: Sequence[hs.OutsideFile], solve: SolveState,
         results: ResultsState) -> list[dict[str, Any]]:
    """The nodes of the `tree` message: the four sections SOURCES, CRAFT, SOLVE and RESULTS.
    The rows of SOLVE say `solve` (`solve_rows`), the rows of RESULTS say `results`
    (`results_rows`)."""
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
        flaps = (*part.flaps, *part.panels) if isinstance(part, hs.Foil) else ()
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
    return [node("s/sources", "SOURCES", icon="section", children=sources),
            node("s/craft", "CRAFT", icon="section",
                 children=[group for group in groups if group["children"]]),
            node("s/solve", "SOLVE", icon="section", children=solve_rows(loaded, solve)),
            node("s/results", "RESULTS", icon="section", children=results_rows(results))]


def row_key(kind: str, label: str) -> str:
    """The key of the row of RESULTS of the line of `kind` and `label` (the identity of a line:
    `hs.status` makes one line for each kind and label): `results/` and the first 12 hex digits
    of the SHA-256 of the JSON text `[kind, label]`. A new kept result does not change it."""
    text = json.dumps([kind, label])
    return "results/" + hashlib.sha256(text.encode()).hexdigest()[:12]


def results_rows(results: ResultsState) -> list[dict[str, Any]]:
    """The rows of the section RESULTS: one row for each line, whose id and group are the key
    of the line (`row`, `row_key`); else one row `results` that says why there is none. A
    current line is `good` with the mark `checked` and the note `current`; a line that is out
    of date is `old` with the mark `unchecked` (a warning, not a fault) and the names that
    changed as its note. While the job waits, the rows of the last list wait (the mark
    `busy`), with the message of the wait as their note when there is one."""
    def row(state: str, note: str, mark: str | None = None) -> list[dict[str, Any]]:
        return [node("results", "Kept results", state, icon="results", mark=mark, note=note)]

    if results.state == "no store":
        return row("missing", NO_STORE_NOTE)
    if results.state == "no solve":
        return row("missing", NO_SOLVE_RESULTS)
    if results.state == "failed":
        return row("error", str(results.message), "fault")
    if results.state in ("stopped", "not checked"):
        return row("missing", str(results.message), "unchecked")
    if not results.lines:
        return (row("waiting", results.message or STORE_NOTE, "busy")
                if results.state == "waiting"
                else row("good", results.message or NO_RESULT))
    rows = []
    for line in results.lines:
        if results.state == "waiting":
            state, mark, note = "waiting", "busy", results.message or WAITING_RESULT
        elif line["state"] == "current":
            state, mark, note = "good", "checked", "current"
        else:
            state, mark = "old", "unchecked"
            note = f"{line['state']}: {', '.join(line['changed'])}"
        rows.append(node(line["row"], line["label"], state, note=note, icon="results",
                         mark=mark, group=line["row"]))
    return rows


def results_message(picture: int, results: ResultsState) -> dict[str, Any]:
    """The `results` message of the picture `picture` from `results`. A job that the person
    stopped, and kept results that are not checked, are `"failed"`. A list that waits holds no
    line: the lines of an earlier picture are not sent again as lines of this one."""
    listed = results.state == "listed"
    return {"type": "results", "picture": picture,
            "state": "failed" if results.state in ("stopped", "not checked") else results.state,
            "message": results.message, "store": results.store, "code": results.code,
            "no_device": results.no_device,
            "lines": [dict(line) for line in results.lines] if listed else []}


def solve_rows(loaded: hs.Loaded, solve: SolveState) -> list[dict[str, Any]]:
    """The rows of the section SOLVE: `settings` (the thing `solve`); `mesh`, which selects
    the group `mesh` (its mark and its note are the state line of the card of the mesh);
    `checks`, which selects the group `checks` and holds one row for each gate name of the
    checks (in the order of first use: its worst state, its count and how many are good);
    `tables`. A row of a mesh that waits has the mark `busy`; a failed gate or mesh, `fault`;
    a mesh that the person stopped, and a drag table that is not in the store or that cannot
    be checked with no store folder, `unchecked` (a warning, not an error: the drag tables
    row stays `good`)."""
    gates: dict[str, list[str]] = {}
    for row in solve.checks:
        gates.setdefault(row["name"], []).append(row["state"])
    gate_rows = [node(f"checks/{name}", name, _worst(states), count=len(states),
                      note=f"{states.count('good')} of {len(states)} good", icon="gate",
                      mark=MARK_OF_STATE[_worst(states)], gate=name)
                 for name, states in gates.items()]
    if solve.mesh == "waiting":
        changed = "" if not solve.changed else f" (changed: {', '.join(solve.changed)})"
        mesh = node("mesh", "Mesh", "waiting", note=f"{WAITING_MESH}{changed}", icon="mesh",
                    mark="busy", group="mesh")
        checks = node("checks", "Checks", "waiting", icon="checks", mark="busy",
                      group="checks")
    elif solve.mesh in ("failed", "stopped"):
        failed = solve.mesh == "failed"
        mesh = node("mesh", "Mesh", "error" if failed else "missing",
                    note=f"the mesh failed: {solve.message}" if failed else solve.message,
                    icon="mesh", mark="fault" if failed else "unchecked", group="mesh")
        checks = node("checks", "Checks", "missing", note=NO_CHECK[solve.mesh], icon="checks",
                      mark="unchecked", group="checks")
    else:
        state = _worst(row["state"] for row in solve.checks)
        good = sum(1 for row in solve.checks if row["state"] == "good")
        mesh = node("mesh", "Mesh", state, icon="mesh", mark=MARK_OF_STATE[state],
                    note=f"the mesh is current: {good} of {len(solve.checks)} checks good",
                    group="mesh")
        checks = node("checks", "Checks", state, note=f"{good} of {len(solve.checks)} good",
                      count=len(solve.checks), icon="checks", mark=MARK_OF_STATE[state],
                      group="checks", children=gate_rows)
    return [node("settings", "Settings", thing="solve", icon="settings",
                 note=NO_SOLVE_NOTE if loaded.solve is None else None),
            mesh, checks, _tables_row(solve)]


def solve_message(picture: int, loaded: hs.Loaded, solve: SolveState) -> dict[str, Any]:
    """The `solve` message of the picture `picture` from `solve`. `display`: the craft file has
    no `solve(p)` (the display settings are used). A mesh that the person stopped is
    `"failed"`. While the check of the kept drag tables waits for the mesh, `tables.state` is
    `"waiting"`; after a failed or stopped mesh it is `"not checked"`. The warnings are those
    of the mesh, then a warning of the thing `solve` for a stopped mesh and for drag tables
    that are missing or that are not looked for with no store folder (the note of the row
    `tables`)."""
    tables = solve.tables or ("waiting" if solve.mesh == "waiting" else "not checked")
    added = [solve.message] if solve.mesh == "stopped" else []
    if solve.tables in ("missing", "no store"):
        added.append(_tables_note(solve))
    return {"type": "solve", "picture": picture, "display": loaded.solve is None,
            "mesh": {"state": "failed" if solve.mesh == "stopped" else solve.mesh,
                     "changed": list(solve.changed), "message": solve.message},
            "checks": [dict(row) for row in solve.checks],
            "warnings": [*(dict(each) for each in solve.warnings),
                         *({"thing": "solve", "text": text} for text in added)],
            "tables": {"state": tables,
                       "missing": [dict(each) for each in solve.missing]}}


def checks_of(report: hs.GateReport) -> tuple[dict[str, Any], ...]:
    """One row of `checks` for each result of `report`, in its order: the name of the gate,
    `good` or `error` and the mark of that state, the value, the limit, the part (the key of
    its thing) and the message of the core."""
    rows = []
    for result in report.results:
        state = "good" if result.passed else "error"
        value = float(result.value)
        rows.append({"name": result.name, "state": state, "mark": MARK_OF_STATE[state],
                     "value": value if math.isfinite(value) else None, "limit": result.limit,
                     "thing": result.part, "message": result.message})
    return tuple(rows)


def warnings_of(texts: Iterable[str], craft: hs.Craft) -> tuple[dict[str, str], ...]:
    """Each warning text of the mesh on its thing: the part whose owner text
    (`part.shape.owner`, as `strut 'stay'`) starts the text; `solve` for a text of no part. The
    text is cut at `; declared at` (a kept warning can hold an old line: the page shows the
    line of the thing of now). Each text one time, in their order."""
    owners = [(part.shape.owner, part.name) for part in craft.lifting_parts()]
    found: list[dict[str, str]] = []
    for text in dict.fromkeys(texts):
        thing = next((name for owner, name in owners if text.startswith(owner)), "solve")
        found.append({"thing": thing, "text": text.split("; declared at")[0]})
    return tuple(found)


def table_document(job: Any) -> dict[str, Any]:
    """A drag table that the store does not keep (`hs.tables_needed`): its key, its airfoil, the
    id of its section, the parts that read it and the job as one line."""
    return {"key": job.key, "airfoil": job.airfoil.name, "section": job.section,
            "parts": list(job.parts), "text": str(job)}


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


ParamsBytes = tuple[bytes | None, str | None]
"""The bytes of the params file (None: there is no file, or it cannot be read) and the reason
why it cannot be read (None: it was read, or there is no file)."""


def params_bytes(craft_file: Path) -> ParamsBytes:
    """The bytes of the params file beside `craft_file` now (`ParamsBytes`)."""
    path = params_path(craft_file)
    try:
        return path.read_bytes(), None
    except FileNotFoundError:
        return None, None
    except OSError as error:
        return None, reason_of(error)


def params_message(picture: int, craft_file: Path, found: list[dict[str, Any]],
                   read: ParamsBytes, refused: Sequence[str] = (), *,
                   over: bool = False) -> dict[str, Any]:
    """The `params` message: the params file beside `craft_file` (its path from the folder of
    the craft file, whether it exists, the SHA-256 of its bytes, the set in use and the names
    of its sets, sorted by name) and the parameters `found` (`parameters`). `read`: the bytes
    of the params file that the load used (`params_bytes`); the message reads no file. `over`:
    a picture that failed (`found` can hold the values of the last load that passed): each
    parameter gets the value of the set in use of these bytes when that set names it.
    `refused` says why a change of the params file was not written (the words of the maker,
    each one time), and that the params file cannot be read or is not valid."""
    path = params_path(craft_file)
    data, reason = read
    use, sets, texts = None, [], list(refused)
    if reason is not None:
        texts.append(UNREADABLE_PARAMS.format(file=path.name, reason=reason))
    if data is not None:
        try:
            made = params_of(data, path)
        except hs.HsError:
            texts.append(REFUSED_PARAMS)
        else:
            use, sets = made.use, sorted(made.sets)
            values = {} if made.use is None or not over else made.sets[made.use]
            found = [{**each, "value": float(values[each["name"]])}
                     if each["name"] in values else each for each in found]
    return {"type": "params", "picture": picture, "file": shown(path, craft_file.parent),
            "exists": data is not None or reason is not None,
            "digest": None if data is None else hashlib.sha256(data).hexdigest(),
            "use": use, "sets": sets, "parameters": found,
            "refused": "; ".join(dict.fromkeys(texts)) or None}


def params_refusal(error: hs.HsError, path: Path) -> str:
    """The words of a refusal of a change of the params file `path` that `hs.read_params`
    refused with `error`: the file cannot be read, or it is not valid."""
    if isinstance(error.__cause__, OSError):
        return UNREADABLE_PARAMS.format(file=path.name, reason=reason_of(error.__cause__))
    return REFUSED_PARAMS


def reason_of(error: OSError) -> str:
    """The reason of `error` in words, with no path (the words name the file)."""
    return error.strerror or str(error)


def _thing(kind: str, label: str, site: str | None, file: Path, rows: Sequence[Row], *,
           moves: Sequence[str] = ()) -> dict[str, Any]:
    return {"kind": kind, "label": label, "line": _line(site, file),
            "rows": [{"label": name, "text": text} for name, text in rows],
            "moves": list(moves)}


def _keys_of_driven(craft: hs.Craft) -> dict[str, str]:
    """The key of the thing of each name that a command can drive: the joints, the mounts, the
    flaps, the moving panels and the propellers have one name space (`hs.Craft`)."""
    keys = {item.name: f"frames.{item.name}" for item in craft.mechanism}
    for part in craft.parts:
        if isinstance(part, hs.Foil):
            keys.update((thing.name, f"flaps.{thing.name}")
                        for thing in (*part.flaps, *part.panels))
        elif isinstance(part, hs.Propeller):
            keys[part.name] = part.name
    return keys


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
            if part.panels:
                rows.append(("moving panels", _names(panel.name for panel in part.panels)))
        elif part.faired_ends:
            rows.append(("faired ends", ", ".join(part.faired_ends)))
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
    if isinstance(part, hs.Vn300):
        return [on, ("place", _place(part.position_m)), ("x axis", _direction(part.x_axis)),
                ("z axis", _direction(part.z_axis))]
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
    if flap.lift_effect != 1.0:
        rows.append(("lift effect", f"{_n(flap.lift_effect)} of a sealed flap"))
    return [*rows, ("command", str(flap.command))]


def _panel_rows(part: hs.Foil, panel: hs.MovingPanel) -> list[Row]:
    """The rows of the moving panel `panel` of `part`, in the style of `_flap_rows`: a first row
    that says what it is, then the foil, the pivot, the section range (`panel_range`), the
    travel and the command."""
    low, high = panel.limits_rad
    first, last = panel_range(panel)
    return [("kind", "moving panel"), ("foil", part.name),
            ("pivot", f"{_n(panel.pivot_x_over_c)} of the chord"),
            ("sections", f"{first} to {last}"),
            ("travel", f"{_n(math.degrees(low))} to {_n(math.degrees(high))} deg"),
            ("command", str(panel.command))]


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


def _tables_row(solve: SolveState) -> dict[str, Any]:
    """The row `tables`. Drag tables that are missing, or not checked, are a warning: the row
    is `good` with the mark `unchecked`. An error of the check is `error`."""
    if solve.tables_message is not None:
        return node("tables", "Drag tables", "error", icon="tables", mark="fault",
                    note=solve.tables_message)
    if solve.tables is None and solve.mesh in ("failed", "stopped"):
        return node("tables", "Drag tables", icon="tables", mark="unchecked",
                    note=NO_TABLE_CHECK[solve.mesh])
    if solve.tables is None:
        return node("tables", "Drag tables", "waiting", icon="tables", mark="busy",
                    note=WAITING_TABLES)
    if solve.tables in ("missing", "no store"):
        return node("tables", "Drag tables", icon="tables", mark="unchecked",
                    note=_tables_note(solve))
    return node("tables", "Drag tables", icon="tables", note=TABLE_NOTES[solve.tables])


def _tables_note(solve: SolveState) -> str:
    """The note of drag tables that are missing or not looked for: what to do."""
    if solve.tables == "missing":
        return (f"{len(solve.missing)} drag tables are not in the store: make them with "
                "scripts/make_tables.py")
    return TABLE_NOTES[str(solve.tables)]


def _worst(states: Iterable[str]) -> str:
    found = set(states)
    return next((state for state in ("error", "waiting", "missing") if state in found), "good")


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


def _placement(placement: hs.Placement) -> str:
    """A placement against the body axes: the origin of the file, its axes and its unit."""
    return (f"origin {_place(placement.at_m)}; axes of the file {_axes(placement.axes)}; "
            f"unit {placement.unit}")


def _names(names: Iterable[str]) -> str:
    listed = list(names)
    return ", ".join(listed) if listed else "none"
