"""The triangles of a reference of a craft, with each error placed in the craft file.

`reference(craft, name, budget=..., store=...)` reads the reference `name` of the top key
`references` (`hs.reference.read`, which knows no craft file) and places each `HsError` that the
read raises (design 7.3 of the studio workbench; ruling W18):

- a deflection that is a unit fault, and `OverBudget`, at `references.<name>.deflection_mm`
  when the key is written, else at the entry `references.<name>`; the message speaks in
  millimetres, the unit of the key, and says what to write;
- a unit of the spec that is not the unit of the model of a Rhino file (`UnitMismatch` with
  `file_unit`) at `references.<name>.unit`;
- a file over the size limit of its format (`OverBudget` with `size_mb` and `largest_mb`) and
  each other fault (the file cannot be read, it is not an STL, it has no shape...) at
  `references.<name>.file`.

The place is `file`, `line`, `column` and `path` in the data of the error, and
`<file>:<line>: references.<name>.<key>: ` at the start of its message. The path of the
reference file is `reference_file` in the data; `text` is the `Text` of the craft. No physics.

`distances(craft, mesh, tolerance_m=..., cap_m=None, store=None, budget=..., references=None)`
measures each foil, strut and pod of the mesh against the references with `measure: true`
(design 7.4; a measure, no physics):

- The points of a part are all vertices of its loft (`Mesh.lofts`), body axes at zero joint
  angles. The flat end faces of a loft add no vertex of their own.
- The measure goes one way: from each vertex of the built part to the nearest triangle of the
  reference. A surface of the reference that no built vertex is near is not seen, so a part
  that is shorter than its CAD reads as right.
- `match` of a reference: for a part that is a key of it, an empty list means "not measured
  against this reference" and a list of names "against these groups only"; a part that is not a
  key is measured against all groups. A name that the reference does not have is an error at
  `references.<name>.match.<part>`, with the nearest group name (`InvalidCraft`). Named groups
  that have no triangle (each of their faces gave none) do not stop the measure: the part is
  not measured against that reference, and a note says so.
- Several references: the distance of a point is the smallest over them
  (`hs.reference.measure.smallest`). A part with an empty list in each reference is not
  measured: its `Distance` is None and its notes say why.
- `against`: for a reference whose `match` names the groups of the part, the reference and
  those names (`lifting_surfaces: StrutStbd`). For a reference that `match` does not limit, the
  groups that hold the nearest triangles of the points in the numbers, with their share, the
  largest first: at most four, then the share of the others (`lifting_surfaces: StrutPort 62 %,
  WingIBPort 38 %`). The shares are `PartSummary.nearest`.
- The cap (ruling W26): it says "the reference has no surface here", so it applies only to a
  part that `match` does not limit in at least one of its references: a point of that part
  farther than the cap from each triangle has no counterpart and is not in the numbers. A part
  measured only against named groups has every point in the numbers (its cap is `math.inf`). The
  default cap (`cap_m` None) is `CAP_OF_SIZE` of the longest side of the box of all lofts.
- The notes of a measured part (principle P7): the incidence of a part from a Gomboc source
  (`from.incidence_deg` or `from.incidence_rad`), the count of rows of its table with a replaced
  cell (`chord_m`, a twist or `section`), and each group of a reference that it is measured
  against with faces that gave no triangles. They come from the text pass of the craft
  (`Craft.text`), not from a second read of the files.
- `references`: the references read already (by name, with `reference` for this craft); the
  others are read here. Each reference is read one time (its key is `Reference.key`).
- With `store`, the distance of each part is kept (`hs.reference.measure.KIND`, in memory) under
  the key of its points, of each reference and its groups (sorted), and of the cap: a second
  call with the same inputs does not measure again. A reference made by hand (no key) is not
  kept.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from hydrosandbox.cad import kernel
from hydrosandbox.craft.build import Craft
from hydrosandbox.craft.files import Description, KeyPath
from hydrosandbox.craft.keys import COLUMNS, table_kind
from hydrosandbox.craft.text import TWIST, entry, named, placed
from hydrosandbox.errors import HsError, InvalidCraft, InvalidDefinition, OverBudget, nearest
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.reference import Reference, ReferenceSpec, read
from hydrosandbox.reference.measure import JOIN, KIND, Distance, PartSummary, smallest, summary
from hydrosandbox.reference.measure import distance as point_distance
from hydrosandbox.reference.measure import key as distance_key
from hydrosandbox.reference.reader import BUDGET
from hydrosandbox.store import Store

__all__ = ["CAP_OF_SIZE", "NEAREST_SHOWN", "distances", "lacking_notes", "reference"]

_MM_PER_M = 1000.0
CAP_OF_SIZE = 0.05
"""The default cap of `distances`: this share of the longest side of the box of the lofts. A
point of a part that `match` does not limit, farther than the cap from the nearest triangle,
has no counterpart (design 7.4, ruling W26)."""
NEAREST_SHOWN = 4
"""`against` names at most this count of groups that hold the nearest triangles."""
_REPLACING = (*COLUMNS["stations_gomboc"].optional, *TWIST)
"""The cells of a table of a `.foil` source that replace the value of the source."""


def reference(craft: Craft, name: str, *, budget: int = BUDGET,
              store: Store | None = None) -> Reference:
    """The triangles of the reference `name` of `craft` (module docstring). A name that the
    craft does not have raises `InvalidDefinition` with the nearest name."""
    spec = next((spec for spec in craft.references if spec.name == name), None)
    if spec is None:
        names = [spec.name for spec in craft.references]
        near = nearest(name, names)
        raise InvalidDefinition(
            f"the craft has no reference {name!r}" + (f"; did you mean {near!r}?" if near else
                                                      f"; it has {', '.join(names) or 'none'}"),
            data={"name": name, "nearest": near, "references": names})
    try:
        return read(spec, budget=budget, store=store)
    except HsError as error:
        _place(craft, spec, error)
        raise


def distances(craft: Craft, mesh: Mesh, *, tolerance_m: float, cap_m: float | None = None,
              store: Store | None = None, budget: int = BUDGET,
              references: Mapping[str, Reference] | None = None,
              ) -> dict[str, tuple[Distance | None, PartSummary]]:
    """The distance of each foil, strut and pod of `mesh` to the references of `craft` with
    `measure: true`, and its numbers, by the final name of the part in the order of the mesh
    (module docstring). `{}` when no reference has `measure: true`. `mesh` must be a mesh of
    the vessel of the craft (`hs.mesh` or `mesh_unchecked`). The cap applies only to a part that
    `match` does not limit. The measure goes one way, from each vertex of the built part to the
    nearest triangle: a surface of the reference that no built vertex is near is not seen, so a
    part that is shorter than its CAD reads as right."""
    if mesh.vessel_id != craft.vessel.id:
        raise InvalidDefinition(f"the mesh is not a mesh of the craft {craft.top}: make it "
                                "from craft.vessel", data={"file": str(craft.top)})
    if cap_m is not None and not (isinstance(cap_m, int | float) and cap_m > 0.0):
        raise InvalidDefinition(f"cap_m={cap_m!r} must be a number > 0 (metres)",
                                data={"cap_m": repr(cap_m)})
    specs = [spec for spec in craft.references if spec.measure]
    if not specs:
        return {}
    lofts = dict(mesh.lofts)
    if cap_m is None:
        every_m = np.vstack([each.points for each in lofts.values()])
        cap_m = CAP_OF_SIZE * float((every_m.max(axis=0) - every_m.min(axis=0)).max())
    given = dict(references or {})
    made = {spec.name: given[spec.name] if spec.name in given
            else reference(craft, spec.name, budget=budget, store=store) for spec in specs}
    _check_match(craft, specs, made)

    # The references and the groups of each part, why a reference does not measure it, its cap.
    used: dict[str, list[tuple[ReferenceSpec, tuple[str, ...] | None]]] = {}
    empty: dict[str, list[str]] = {}
    missing: dict[str, list[str]] = {}
    caps: dict[str, float] = {}
    for part in lofts:
        used[part], empty[part], missing[part] = [], [], []
        for spec in specs:
            groups = spec.match.get(part)
            if groups == ():
                empty[part].append(f"an empty match list in references.{spec.name}")
            elif groups is not None and not any(
                    group.count for group in made[spec.name].groups if group.name in groups):
                missing[part].append(
                    f"references.{spec.name}: {', '.join(groups)} gave no triangles (each of "
                    "their faces gave none): the part is not measured against this reference")
            else:
                used[part].append((spec, groups))
        limited = all(groups is not None for _, groups in used[part])
        caps[part] = math.inf if limited else cap_m

    found: dict[str, Distance] = {}
    for part, pairs in used.items():
        key = _key(lofts[part].points, pairs, made, caps[part])
        kept = None if store is None or key is None else store.get(KIND, key)
        if kept is not None:
            found[part] = Distance(kept.arrays["distance_m"], kept.arrays["group"],
                                   tuple(kept.record["groups"]),
                                   kept.arrays["distance_m"] > caps[part], caps[part],
                                   kept.record["deflection_m"])

    # One call of the measure for each reference and set of groups (sorted): the parts that use
    # them are measured together, so that the search tree of the triangles is made one time.
    jobs: dict[tuple[str, tuple[str, ...] | None], list[str]] = {}
    for part, pairs in used.items():
        if pairs and part not in found:
            for spec, groups in pairs:
                names = None if groups is None else tuple(sorted(groups))
                jobs.setdefault((spec.name, names), []).append(part)
    parts: dict[str, list[tuple[str, Distance]]] = {}
    for (name, groups), names in jobs.items():
        points_m = np.vstack([lofts[part].points for part in names])
        joined = point_distance(points_m, made[name], groups=groups, cap_m=math.inf)
        at = 0
        for part in names:
            n = len(lofts[part].points)
            each_m = joined.distance_m[at:at + n]
            parts.setdefault(part, []).append((name, Distance(
                each_m, joined.group[at:at + n], joined.groups, each_m > caps[part], caps[part],
                joined.deflection_m)))
            at += n
    for part, named_distances in parts.items():
        found[part] = result = smallest(named_distances, cap_m=caps[part])
        key = _key(lofts[part].points, used[part], made, caps[part])
        if store is not None and key is not None:
            store.put(KIND, key, {"distance_m": result.distance_m, "group": result.group},
                      {"groups": list(result.groups), "deflection_m": result.deflection_m})

    out: dict[str, tuple[Distance | None, PartSummary]] = {}
    for part in lofts:
        result = found.get(part)
        if result is None:
            out[part] = (None, summary(part, None, tolerance_m=tolerance_m, against=(),
                                       notes=(*empty[part], *missing[part])))
            continue
        notes = (*_part_notes(craft, part),
                 *(note for spec, groups in used[part]
                   for note in lacking_notes(spec.name, made[spec.name], groups)),
                 *missing[part])
        numbers = summary(part, result, tolerance_m=tolerance_m, against=(), notes=notes)
        against = tuple(_against(spec.name, groups, numbers, len(used[part]) > 1)
                        for spec, groups in used[part])
        out[part] = (result, dataclasses.replace(numbers, against=against))
    return out


def _against(name: str, groups: tuple[str, ...] | None, numbers: PartSummary,
             several: bool) -> str:
    """What a part was measured against in the reference `name` (module docstring)."""
    if groups is not None:
        return f"{name}: {', '.join(groups)}"
    if numbers.points == 0:
        return f"{name}: no point within the cap"
    prefix = f"{name}{JOIN}"
    shares = [(group.removeprefix(prefix), share) for group, share in numbers.nearest
              if not several or group.startswith(prefix)]
    if not shares:
        return f"{name}: 0 % (the other references are nearer)"
    shown = [f"{group} {_percent(share)}" for group, share in shares[:NEAREST_SHOWN]]
    rest = sum(share for _, share in shares[NEAREST_SHOWN:])
    if len(shares) > NEAREST_SHOWN:
        shown.append(f"others {_percent(rest)}")
    return f"{name}: {', '.join(shown)}"


def _percent(share: float) -> str:
    percent = share * 100.0
    return "< 1 %" if 0.0 < percent < 0.5 else f"{percent:.0f} %"


def lacking_notes(name: str, made: Reference, groups: Collection[str] | None,
                  ) -> tuple[str, ...]:
    """A note for each group of the reference `name` (of `groups` only, when given) with faces
    that gave no triangles: the reference has no surface there to measure against."""
    return tuple(
        f"{name}: the group {group.name} has {group.faces_with_no_triangles} of {group.faces} "
        "faces with no triangles: its surface is not complete"
        for group in made.groups
        if group.faces_with_no_triangles and (groups is None or group.name in groups))


def _key(points: Any, pairs: Sequence[tuple[ReferenceSpec, tuple[str, ...] | None]],
         made: Mapping[str, Reference], cap_m: float) -> str | None:
    """The key of the kept distance of a part; None when a reference has no key (made by hand)."""
    keys = [made[spec.name].key for spec, _ in pairs]
    if not pairs or any(key is None for key in keys):
        return None
    return distance_key(points, [(str(key), groups) for key, (_, groups) in zip(keys, pairs,
                                                                               strict=True)],
                        cap_m)


def _check_match(craft: Craft, specs: Sequence[ReferenceSpec],
                 made: dict[str, Reference]) -> None:
    """Each group name of `match` is a group of its reference: else `InvalidCraft`, at
    `references.<name>.match.<part>`, with the nearest group name."""
    errors: list[dict[str, Any]] = []
    for spec in specs:
        names = [group.name for group in made[spec.name].groups]
        for part, groups in spec.match.items():
            for group in groups:
                if group in names:
                    continue
                near = nearest(group, names)
                hint = f" Did you mean `{near}`?" if near else f" Its groups: {', '.join(names)}."
                found = entry(craft.text.description, "UnknownName",
                              ("references", spec.name, "match", part),
                              f"the reference `{spec.name}` has no group `{group}` "
                              f"({spec.file.name}).{hint}")
                if near:
                    found["nearest"] = near
                errors.append(found)
    if errors:
        error = InvalidCraft.from_errors(errors)
        error.text = craft.text
        raise error


def _part_notes(craft: Craft, part: str) -> tuple[str, ...]:
    """The facts of the description that move a part from a Gomboc source against its
    reference: its incidence and the count of rows of its table with a replaced cell."""
    made = craft.names.get(part)
    if made is None:
        return ()
    description: Description = (craft.text.description if made.piece is None
                                 else craft.text.pieces[made.piece])
    written = str(made.key[-1])
    spec = named(description.data, "parts").get(written)
    if not isinstance(spec, dict) or table_kind(
            spec, named(description.data, "sources")) != "stations_gomboc":
        return ()
    notes: list[str] = []
    origin = spec.get("from")
    for unit in ("deg", "rad"):
        if isinstance(origin, dict) and f"incidence_{unit}" in origin:
            path: KeyPath = ("parts", written, "from", f"incidence_{unit}")
            given = origin[f"incidence_{unit}"]
            value = (craft.text.origin_of(path, made.piece).result if isinstance(given, str)
                     else float(given))
            if value:  # None: a formula with an error, which the load reports
                turned = (f"{abs(value):g} degrees" if unit == "deg" else
                          f"{abs(value):g} rad ({math.degrees(abs(value)):.3g} degrees)")
                notes.append(f"turned {turned} nose {'up' if value > 0 else 'down'} about the "
                             f"quarter chord (from.incidence_{unit})")
    stations = spec.get("stations")
    if isinstance(stations, str):
        file = (description.folder_of(("parts", written, "stations")) / stations).resolve()
        table = craft.text.tables.get(file)
        if table is not None:
            rows = sum(1 for row in table.rows
                       if any(row.get(column, "").strip() for column in _REPLACING))
            if rows:
                notes.append(f"{rows} row{'s' if rows > 1 else ''} with replaced cells "
                             f"(chord_m, twist or section in {Path(stations).name})")
    return tuple(notes)


def _place(craft: Craft, spec: ReferenceSpec, error: HsError) -> None:
    """Place `error` in the craft file (module docstring), in place."""
    entry: KeyPath = ("references", spec.name)
    key: KeyPath = (*entry, "deflection_mm")
    written = key in craft.origins
    if "largest_mb" in error.data:  # the size of the file
        path = (*entry, "file")
    elif isinstance(error, OverBudget) or "smallest_deflection_m" in error.data:
        path = key if written else entry
        error.message = _deflection_message(spec, error, written)
        error.args = (error.message,)
    elif "file_unit" in error.data:
        path = (*entry, "unit")
    else:
        path = (*entry, "file")
    error.data["reference_file"] = str(spec.file)
    error.message = f"{'.'.join(path)}: {error.message}"
    placed(error, craft.origins[path], path=list(path))
    error.text = craft.text


def _deflection_message(spec: ReferenceSpec, error: HsError, written: bool) -> str:
    """The message of a deflection fault or of `OverBudget`, in millimetres."""
    data = error.data
    given = "" if spec.deflection_m is None else f"deflection_mm {_mm(spec.deflection_m)}: "
    if "smallest_deflection_m" in data:
        smallest = _up(_number(data, "smallest_deflection_m"))
        default = _mm(_number(data, "default_deflection_m"))
        size = _mm(_number(data, "size_m"))
        return (f"{given}under {smallest} mm, {kernel.SMALLEST_DEFLECTION_OF_SIZE:g} of the size "
                f"of the shapes of the file ({size} mm): a value that small is a unit fault. The "
                f"value is in millimetres: write {smallest} or more (with no deflection_mm the "
                f"deflection is {default} mm)")
    if "deflection_m" not in data:  # a mesh file: the deflection does not change its count
        return error.message
    count, budget = data["count"], data["budget"]
    deflection = _mm(_number(data, "deflection_m"))
    if data.get("estimated"):
        finest = _up(_number(data, "finest_deflection_m"))
        default = _mm(_number(data, "default_deflection_m"))
        complete = data.get("complete", True)
        what = (f"face {data['face']} of the group {data['group']} would have about {count} "
                f"triangles, more than the budget of {data['face_budget']} for one face"
                if "face_budget" in data else
                f"{'about' if complete else 'at least about'} {count} triangles, more than the "
                f"budget of {budget}")
        if complete:
            return (f"{given}{what} (an estimate from the count at the default deflection, "
                    f"{default} mm). Write deflection_mm: {finest} or more")
        return (f"{given}{what} (an estimate from the count at the default deflection, "
                f"{default} mm; the file was not read to its end). Write deflection_mm: at least "
                f"{finest}; a value near it may still be refused by the shapes that were not "
                "counted")
    if "counted_at_deflection_m" in data:  # over the budget at the default already
        default = _mm(_number(data, "counted_at_deflection_m"))
        return (f"{given}at least {count} triangles at the default deflection of {default} mm "
                f"already, more than the budget of {budget}: write deflection_mm larger than "
                f"{default}, or take shapes out of the file")
    advice = "write a larger deflection_mm" if written else (
        f"add deflection_mm larger than {deflection} (the deflection that was used)")
    return (f"{given}at least {count} triangles at a deflection of {deflection} mm, more than "
            f"the budget of {budget}: {advice}, or take shapes out of the file")


def _number(data: dict[str, object], key: str) -> float:
    value = data[key]
    if not isinstance(value, int | float):
        raise TypeError(f"the data {key!r} of the error is not a number: {value!r}")
    return float(value)


def _mm(value_m: float) -> str:
    """A length in millimetres with 4 significant digits and no round-off noise."""
    return f"{value_m * _MM_PER_M:.4g}"


def _up(value_m: float) -> str:
    """A length in millimetres with 4 significant digits, rounded up (a smallest value)."""
    value = value_m * _MM_PER_M
    step = 10.0 ** (math.floor(math.log10(value)) - 3)
    return f"{math.ceil(value / step - 1e-9) * step:.4g}"
