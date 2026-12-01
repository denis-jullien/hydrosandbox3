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
(design 7.4; a measure, no physics). The measure is `hs.reference.distances` (the module
`hydrosandbox.reference.distances`: the points, `match`, the cap, `against`, the store). This
module adds the parts of the craft file:

- The mesh must be a mesh of the vessel of the craft.
- Each reference that `references` does not give is read with `reference` (its errors are
  placed in the craft file). `references`: the references read already, by name.
- A group name of `match` that the reference does not have is an error at
  `references.<name>.match.<part>`, with the nearest group name (`InvalidCraft`).
- The notes of a measured part (principle P7) start with the incidence of a part from a Gomboc
  source (`from.incidence_deg` or `from.incidence_rad`) and the count of rows of its table with
  a replaced cell (`chord_m`, a twist or `section`). They come from the text pass of the craft
  (`Craft.text`), not from a second read of the files.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from hydrosandbox.cad import kernel
from hydrosandbox.craft.build import Craft
from hydrosandbox.craft.files import Description, KeyPath
from hydrosandbox.craft.keys import COLUMNS, table_kind
from hydrosandbox.craft.text import TWIST, entry, named, placed
from hydrosandbox.errors import HsError, InvalidCraft, InvalidDefinition, OverBudget, nearest
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.reference import Reference, ReferenceSpec, read
from hydrosandbox.reference.distances import distances as measure_distances
from hydrosandbox.reference.measure import Distance, PartSummary
from hydrosandbox.reference.reader import BUDGET
from hydrosandbox.store import Store

__all__ = ["distances", "reference"]

_MM_PER_M = 1000.0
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
    (module docstring). `mesh` must be a mesh of the vessel of the craft (`hs.mesh` or
    `mesh_unchecked`). This function does the parts of the craft file: the vessel check, the
    read with each error placed in the file, the check of the group names of `match`, and the
    notes of a part from a Gomboc source. `hs.reference.distances` does the measure."""
    if mesh.vessel_id != craft.vessel.id:
        raise InvalidDefinition(f"the mesh is not a mesh of the craft {craft.top}: make it "
                                "from craft.vessel", data={"file": str(craft.top)})
    specs = [spec for spec in craft.references if spec.measure]
    given = dict(references or {})
    made = {spec.name: given[spec.name] if spec.name in given
            else reference(craft, spec.name, budget=budget, store=store) for spec in specs}
    _check_match(craft, specs, made)
    found = measure_distances(specs, mesh, tolerance_m=tolerance_m, cap_m=cap_m, store=store,
                              budget=budget, references=made)
    return {part: (result, numbers if result is None else dataclasses.replace(
                numbers, notes=(*_part_notes(craft, part), *numbers.notes)))
            for part, (result, numbers) in found.items()}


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
