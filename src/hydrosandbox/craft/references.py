"""The triangles of a reference of a craft, with each error placed in the craft file.

`reference(craft, name, budget=..., store=...)` reads the reference `name` of the top key
`references` (`hs.reference.read`, which knows no craft file) and places each `HsError` that the
read raises (design 7.3 of the studio workbench; ruling W18):

- a deflection that is a unit fault, and `OverBudget`, at `references.<name>.deflection_mm`
  when the key is written, else at the entry `references.<name>`; the message speaks in
  millimetres, the unit of the key, and says what to write;
- a unit of the spec that is not the unit of the model of a Rhino file (`UnitMismatch` with
  `file_unit`) at `references.<name>.unit`;
- each other fault (the file cannot be read, it is not an STL, it has no shape...) at
  `references.<name>.file`.

The place is `file`, `line`, `column` and `path` in the data of the error, and
`<file>:<line>: references.<name>.<key>: ` at the start of its message. The path of the
reference file is `reference_file` in the data; `text` is the `Text` of the craft. No physics.
"""

from __future__ import annotations

import math

from hydrosandbox.cad import kernel
from hydrosandbox.craft.build import Craft
from hydrosandbox.craft.files import KeyPath
from hydrosandbox.craft.text import placed
from hydrosandbox.errors import HsError, InvalidDefinition, OverBudget, nearest
from hydrosandbox.reference import Reference, ReferenceSpec, read
from hydrosandbox.reference.reader import BUDGET
from hydrosandbox.store import Store

__all__ = ["reference"]

_MM_PER_M = 1000.0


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


def _place(craft: Craft, spec: ReferenceSpec, error: HsError) -> None:
    """Place `error` in the craft file (module docstring), in place."""
    entry: KeyPath = ("references", spec.name)
    key: KeyPath = (*entry, "deflection_mm")
    written = key in craft.origins
    if isinstance(error, OverBudget) or "smallest_deflection_m" in error.data:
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
