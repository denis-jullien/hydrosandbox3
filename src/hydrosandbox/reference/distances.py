"""The distance of the parts of a mesh to references (design 7.4 of the studio workbench; a
measure, no physics).

`distances(references, mesh, tolerance_m=..., cap_m=None, store=None, budget=...,
reference_meshes=None)`
measures each foil, strut and pod of the mesh against `references` (each an `hs.Reference`)
with `measure` true. `references` is a craft (`hs.Craft`: its references, each
placement turned by the craft to a placement against the body axes) or a list of references
(each placement read against the body axes: `at_m` in body axes, `axes` the axes of the file
against the body axes; for a reference of a craft file in other axes, give the reference that the
craft turned, `craft.references`). It knows no craft file: it takes built objects only.

- Each reference of `references` has its own name: two references of one name raise
  `DuplicateName`, before the triangles of a file are read. The name is the key of a reference
  in `reference_meshes` and in the notes.
- The points of a part are all vertices of its loft (`Mesh.lofts`), body axes at zero joint
  angles. The flat end faces of a loft add no vertex of their own.
- The measure goes one way: from each vertex of the built part to the nearest triangle of the
  reference. A surface of the reference that no built vertex is near is not seen, so a part
  that is shorter than its CAD reads as right.
- `match` of a reference: for a part that is a key of it, an empty list means "not measured against
  this reference" and a list of names "against these groups only"; a part that is not a key is
  measured against all groups. A key that is not a part of the mesh raises `UnknownKeys`. With a
  craft (design 7.3): a foil or a strut that `match` does not name is measured against each group
  whose name is the name of an element of its shape (the shape of the mesh, `Mesh.shape_of`; the one
  element of a typed part has the name of the part), when the reference has such a group; else
  against all groups (with the cap). A stated limit: "all groups" also holds the groups that the
  element rule gave to another part; design 7.3 says nothing here, and this is the rule of
  before. A list of references has no parts, so this rule needs a craft. A group name
  that the reference does not have raises `UnknownKeys`, with the nearest group name or else the
  groups of the file (ruling R4). Named groups that have no triangle (each of their faces gave none)
  do not stop the measure: the part is not measured against that reference, and a note says so.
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
- The notes of a measured part: each group of a reference that it is measured against with
  faces that gave no triangles (`lacking_notes`).
- `reference_meshes`: the references read already, by name; the others are read here
  (`hs.reference.read`). Each reference is read one time (its key is `ReferenceMesh.key`).
- With `store`, the distance of each part is kept (`hs.reference.measure.KIND`; in memory, and
  on disk for a store with a folder) under the key of its points, of each reference and its
  groups (sorted), and of the cap: a second call with the same inputs does not measure again. A
  reference made by hand (no key) is not kept.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from hydrosandbox.definition import reference_file
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import Foil, Strut
from hydrosandbox.errors import DuplicateName, InvalidDefinition, UnknownKeys, nearest
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.reference.measure import JOIN, KIND, Distance, PartSummary, smallest, summary
from hydrosandbox.reference.measure import distance as point_distance
from hydrosandbox.reference.measure import key as distance_key
from hydrosandbox.reference.reader import BUDGET, ReferenceMesh, read
from hydrosandbox.store import Store

__all__ = ["CAP_OF_SIZE", "NEAREST_SHOWN", "distances", "lacking_notes"]

CAP_OF_SIZE = 0.05
"""The default cap of `distances`: this share of the longest side of the box of the lofts. A
point of a part that `match` does not limit, farther than the cap from the nearest triangle,
has no counterpart (design 7.4, ruling W26)."""
NEAREST_SHOWN = 4
"""`against` names at most this count of groups that hold the nearest triangles."""


def distances(references: Craft | Sequence[reference_file.Reference], mesh: Mesh, *,
              tolerance_m: float, cap_m: float | None = None, store: Store | None = None,
              budget: int = BUDGET,
              reference_meshes: Mapping[str, ReferenceMesh] | None = None,
              ) -> dict[str, tuple[Distance | None, PartSummary]]:
    """The distance of each foil, strut and pod of `mesh` to `references` (a craft: its
    references; or a list of `hs.Reference`) with `measure` true, and its numbers, by the name of
    the part in the order of the mesh (module docstring). `{}` when no reference has `measure`
    true. Two references of one name raise `DuplicateName`. The cap applies only to a part that
    `match` does not limit. The measure goes one way, from each vertex of the built part to the
    nearest triangle: a surface of the reference that no built vertex is near is not seen, so a
    part that is shorter than its CAD reads as right."""
    if cap_m is not None and not (isinstance(cap_m, int | float) and cap_m > 0.0):
        raise InvalidDefinition(f"cap_m={cap_m!r} must be a number > 0 (metres)",
                                data={"cap_m": repr(cap_m)})
    craft = references if isinstance(references, Craft) else None
    given_references = references.references if isinstance(references, Craft) else tuple(references)
    wrong = [type(reference).__name__ for reference in given_references
             if not isinstance(reference, reference_file.Reference)]
    if wrong:
        raise InvalidDefinition(f"references holds {', '.join(wrong)}; give hs.Reference items or "
                                "a craft", data={"argument": "references", "types": wrong})
    names = [reference.name for reference in given_references]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise DuplicateName(f"references: two references named {', '.join(twice)}; give each "
                            "reference its own name",
                            data={"argument": "references", "duplicates": twice})
    references = [reference for reference in given_references if reference.measure]
    if not references:
        return {}
    lofts = dict(mesh.lofts)
    _check_parts(references, lofts)
    if cap_m is None:
        every_m = np.vstack([each.points for each in lofts.values()])
        cap_m = CAP_OF_SIZE * float((every_m.max(axis=0) - every_m.min(axis=0)).max())
    given = dict(reference_meshes or {})
    made = {reference.name: given[reference.name] if reference.name in given
            else read(reference, budget=budget, store=store) for reference in references}
    _check_groups(references, made)
    elements = _element_names(craft, mesh, lofts)

    # The references and the groups of each part, why a reference does not measure it, its cap.
    used: dict[str, list[tuple[reference_file.Reference, tuple[str, ...] | None]]] = {}
    empty: dict[str, list[str]] = {}
    missing: dict[str, list[str]] = {}
    caps: dict[str, float] = {}
    for part in lofts:
        used[part], empty[part], missing[part] = [], [], []
        for reference in references:
            groups = reference.groups_of(part)
            if groups is None and part in elements:
                named = tuple(group.name for group in made[reference.name].groups
                              if group.name in elements[part])
                groups = named or None
            if groups == ():
                empty[part].append(f"an empty match list in references.{reference.name}")
            elif groups is not None and not any(
                    group.count for group in made[reference.name].groups if group.name in groups):
                missing[part].append(
                    f"references.{reference.name}: {', '.join(groups)} gave no triangles (each of "
                    "their faces gave none): the part is not measured against this reference")
            else:
                used[part].append((reference, groups))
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
            for reference, groups in pairs:
                names = None if groups is None else tuple(sorted(groups))
                jobs.setdefault((reference.name, names), []).append(part)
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
        notes = (*(note for reference, groups in used[part]
                   for note in lacking_notes(reference.name, made[reference.name], groups)),
                 *missing[part])
        numbers = summary(part, result, tolerance_m=tolerance_m, against=(), notes=notes)
        against = tuple(_against(reference.name, groups, numbers, len(used[part]) > 1)
                        for reference, groups in used[part])
        out[part] = (result, dataclasses.replace(numbers, against=against))
    return out


def _element_names(craft: Craft | None, mesh: Mesh,
                   lofts: Mapping[str, Any]) -> dict[str, frozenset[str]]:
    """The names of the elements of each foil and strut of the mesh (the shape of the mesh),
    by part name; empty with no craft (module docstring)."""
    if craft is None:
        return {}
    return {part.name: frozenset(element.name for element in mesh.shape_of(part).elements)
            for part in craft.parts if isinstance(part, Foil | Strut) and part.name in lofts}


def _check_parts(references: Sequence[reference_file.Reference], lofts: Mapping[str, Any]) -> None:
    """Each key of `match` is a part of the mesh (a foil, a strut or a pod): else
    `UnknownKeys` with the names that the mesh does not have."""
    unknown = sorted({part for reference in references for part, _ in reference.match
                      if part not in lofts})
    if not unknown:
        return
    near = {part: nearest(part, list(lofts)) for part in unknown}
    hints = "; ".join(f"{part} (did you mean {near[part]!r}?)" if near[part] else part
                      for part in unknown)
    raise UnknownKeys(
        f"the match of a reference names parts that the mesh does not have: {hints}. The "
        f"foils, struts and pods of the mesh are {', '.join(lofts) or 'none'}",
        data={"unknown": unknown, "nearest": near, "known": list(lofts)})


def _check_groups(references: Sequence[reference_file.Reference],
                  made: Mapping[str, ReferenceMesh]) -> None:
    """Each group name of `match` is a group of its reference (ruling R4): else `UnknownKeys`
    with the nearest group name, or with the groups of the file when no name is near."""
    lines: list[str] = []
    unknown: list[dict[str, str | None]] = []
    for reference in references:
        names = [group.name for group in made[reference.name].groups]
        for part, groups in reference.match:
            for group in groups:
                if group in names:
                    continue
                near = nearest(group, names)
                hint = f" Did you mean `{near}`?" if near else f" Its groups: {', '.join(names)}."
                lines.append(f"the reference `{reference.name}` has no group `{group}` "
                             f"({Path(reference.path).name}).{hint}")
                unknown.append({"reference": reference.name, "part": part, "group": group,
                                "nearest": near})
    if lines:
        raise UnknownKeys(f"match: {' '.join(lines)}", data={"unknown": unknown})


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


def lacking_notes(name: str, made: ReferenceMesh, groups: Collection[str] | None,
                  ) -> tuple[str, ...]:
    """A note for each group of the reference `name` (of `groups` only, when given) with faces
    that gave no triangles: the reference has no surface there to measure against."""
    return tuple(
        f"{name}: the group {group.name} has {group.faces_with_no_triangles} of {group.faces} "
        "faces with no triangles: its surface is not complete"
        for group in made.groups
        if group.faces_with_no_triangles and (groups is None or group.name in groups))


def _key(points: Any, pairs: Sequence[tuple[reference_file.Reference, tuple[str, ...] | None]],
         made: Mapping[str, ReferenceMesh], cap_m: float) -> str | None:
    """The key of a kept distance of a part; None when a reference has no key (made by hand)."""
    keys = [made[reference.name].key for reference, _ in pairs]
    if not pairs or any(key is None for key in keys):
        return None
    return distance_key(points, [(str(key), groups) for key, (_, groups) in zip(keys, pairs,
                                                                               strict=True)],
                        cap_m)
