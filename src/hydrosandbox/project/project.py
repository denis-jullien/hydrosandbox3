"""Project: a craft and its solve settings, kept as a folder of JSON documents.

The folder holds `craft.json` and `solve.json`. Each file is the document of its object (see
`hydrosandbox.project.document`), written with indent 1, sorted keys and a newline at the end.
A file of another name in the folder is not read (`import_report.json` and `cad_binding.json` of
before stage 3: the import report and the CAD binding were deleted in stage 3, Task 9).

The craft document holds the path of each outside file (the `.foil` or STEP file of a part, a
reference) as the craft file wrote it: from the folder of the craft file. No folder is recorded
in the document. `Project.load` reads a relative path from the parent of the project folder
(`files_base`), or from the folder that it is given (`files_from`). `Project.save` refuses a
craft with a relative path that a load would not find from the parent of the folder that it
saves into: a saved project stands beside its craft file (`vessels/projects.py` writes
`vessels/<craft>/project` beside `vessels/<craft>/<craft>.py`). An open-water record keeps no
path (`hs.OpenWater.read`), so it has no file to find.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from hydrosandbox._site import absolute_path, caller_site
from hydrosandbox.definition.craft import Craft
from hydrosandbox.errors import HsError, InvalidDefinition, MissingKeys
from hydrosandbox.mesh.solve import Solve, given_parts
from hydrosandbox.project.document import from_document, identity, to_document

CRAFT_FILE = "craft.json"
SOLVE_FILE = "solve.json"
OLD_PLAN_FILE = "mesh_plan.json"
"""The file of the mesh settings of a project folder of before `hs.Solve`. `load` does not read
it; it names it in the message of a folder with no `solve.json`."""
OLD_VESSEL_FILE = "vessel.json"
"""The file of the craft of a project folder of before `hs.Craft`. `load` does not read it; it
names it in the message of a folder with no `craft.json`."""


@dataclass(frozen=True)
class Project:
    """A craft and its solve settings (`Solve`). Each name of `solve.parts` is a lifting part
    of the craft; a lifting part that it does not name gets the counts of the rule
    (`Solve.part`). A solve with section tables is refused: its document holds
    the digests of the tables, not the tables, so `load` could not read the saved folder. Keep
    the tables as files (`<folder>/tables`), read them with `hs.read_section_tables` and give
    them to the solve after the load (`project.solve.with_(tables=...)`)."""

    craft: Craft
    solve: Solve

    def __post_init__(self) -> None:
        site = caller_site()
        _matched(self.craft, self.solve, f"declared at {site}", {"site": site})

    @classmethod
    def load(cls, folder: str | Path, *, files_from: str | Path | None = None) -> Project:
        """Read `craft.json` and `solve.json` from `folder`.

        `files_from`: the folder that a relative path of an outside file of the craft (the
        shape source of a part, a reference) is read from: the folder of the craft file that the
        project was written from, because the documents hold the paths as the craft file wrote
        them. None: the parent of `folder`, the place of a project written beside its craft
        file (`vessels/<craft>/project` for `vessels/<craft>/<craft>.py`, `vessels/projects.py`).
        The current folder plays no part. An absolute path is read as it is."""
        root = Path(folder)
        missing = [name for name in (CRAFT_FILE, SOLVE_FILE) if not (root / name).is_file()]
        if missing:
            old = [
                f"the form of before `{since}` ({old_name})"
                for name, old_name, since in (
                    (CRAFT_FILE, OLD_VESSEL_FILE, "hs.Craft"),
                    (SOLVE_FILE, OLD_PLAN_FILE, "hs.Solve"),
                )
                if name in missing and (root / old_name).is_file()
            ]
            hint = (
                f"; the folder has {' and '.join(old)}: write it again from its craft file "
                "(`hs.Project(craft, solve).save(folder)`)"
                if old else ""
            )
            raise MissingKeys(
                f"project folder {root}: {', '.join(missing)} is missing{hint}",
                data={"folder": str(root), "missing": missing},
            )
        base = files_base(root) if files_from is None else Path(files_from).resolve()
        craft = _read(root / CRAFT_FILE, Craft, str(base))
        solve = _read(root / SOLVE_FILE, Solve)
        _matched(craft, solve, f"in the project folder {root}", {"folder": str(root)})
        return cls(craft, solve)

    def save(self, folder: str | Path) -> None:
        """Write `craft.json` and `solve.json` in `folder`. Make the folder if needed. No other
        file of the folder is written or removed.

        Refuses, and writes nothing, when a relative path of an outside file of the craft (the
        shape source of a part, a reference) has no file in the parent of `folder` (`files_base`,
        where `load` reads it): save the project beside its craft file. An absolute path is not
        checked."""
        root = Path(folder)
        if root.exists() and not root.is_dir():
            raise InvalidDefinition(
                f"project folder {root} is not a folder", data={"folder": str(root)}
            )
        _found_from(self.craft, root)
        root.mkdir(parents=True, exist_ok=True)
        for name, obj in ((CRAFT_FILE, self.craft), (SOLVE_FILE, self.solve)):
            text = json.dumps(to_document(obj), indent=1, sort_keys=True)
            (root / name).write_text(text + "\n")

    @property
    def id(self) -> str:
        """The identity of the craft and of the solve: `identity({"craft": craft.id, "mesh":
        solve.mesh_id, "flow": solve.flow_id, "viscous": solve.viscous_id})`, with the id of the
        whole craft (`Craft.id`, ruling T17)."""
        solve = self.solve
        return identity({"craft": self.craft.id, "mesh": solve.mesh_id, "flow": solve.flow_id,
                         "viscous": solve.viscous_id})


def files_base(folder: str | Path) -> Path:
    """The folder that `Project.load` reads a relative path of an outside file from when it is
    given no `files_from`: the parent of the project folder (an absolute path)."""
    return Path(folder).resolve().parent


def _outside_files(craft: Craft) -> list[tuple[str, str]]:
    """The owner and the path of each outside file of the craft: the shape source of a part
    (a `.foil` or STEP file), each reference and each hull."""
    found: list[tuple[str, str]] = []
    for part in craft.parts:
        path = getattr(getattr(part, "source", None), "path", None)
        if isinstance(path, str):
            found.append((f"part {part.name!r}", path))
    for reference in craft.references:
        found.append((f"reference {reference.name!r}", reference.path))
    found += [(f"hull {hull.name!r}", hull.path) for hull in craft.hulls]
    return found


def _found_from(craft: Craft, root: Path) -> None:
    """Refuse a relative path of an outside file of `craft` that has no file in
    `files_base(root)` (`Project.save`)."""
    base = files_base(root)
    for owner, path in _outside_files(craft):
        if Path(path).expanduser().is_absolute():
            continue
        tried = absolute_path(path, str(base))
        if Path(tried).is_file():
            continue
        raise InvalidDefinition(
            f"project folder {root}: a load would not find the file {path!r} of the {owner}: "
            f"hs.Project.load reads a relative path of the craft from the parent of the project "
            f"folder, {base}, and there is no file at {tried}. Save the project in a folder "
            "beside the craft file (its parent is the folder of the craft file), or give an "
            "absolute path in the craft file. A project folder copied to another place loads "
            "with hs.Project.load(folder, files_from=<the folder of the craft file>)",
            data={"folder": str(root), "file": path, "owner": owner, "files_from": str(base),
                  "tried": tried},
        )


def _read[T](path: Path, kind: type[T], files_from: str | None = None) -> T:
    """The object of the JSON document in `path`. An error names the file."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except UnicodeDecodeError as error:
        raise InvalidDefinition(
            f"{path}: not UTF-8 (byte {error.start}: {error.reason})",
            data={"file": str(path), "byte": error.start},
        ) from error
    except json.JSONDecodeError as error:
        raise InvalidDefinition(
            f"{path}:{error.lineno}: not JSON ({error.msg})",
            data={"file": str(path), "line": error.lineno},
        ) from error
    if not isinstance(doc, dict):
        raise InvalidDefinition(
            f"{path}: a JSON {type(doc).__name__}, give a {kind.__name__} document",
            data={"file": str(path)},
        )
    try:
        obj = from_document(doc, files_from=files_from)
    except HsError as error:
        raise type(error)(f"{path}: {error.message}", data={**error.data, "file": str(path)}) from (
            error
        )
    if not isinstance(obj, kind):
        raise InvalidDefinition(
            f"{path}: a {type(obj).__name__} document, give a {kind.__name__} document",
            data={"file": str(path), "type": type(obj).__name__},
        )
    return obj


def _matched(craft: object, solve: object, where: str, data: dict[str, object]) -> None:
    """Refuse a solve with section tables given by hand (`tables="kept"` is a setting, and is
    kept), and a solve whose `parts` names a part that is not a lifting part of the craft."""
    if not isinstance(craft, Craft):
        raise InvalidDefinition(
            f"project: craft is {type(craft).__name__}, give a Craft, {where}",
            data={"field": "craft", **data},
        )
    if not isinstance(solve, Solve):
        raise InvalidDefinition(
            f"project: solve is {type(solve).__name__}, give a Solve, {where}",
            data={"field": "solve", **data},
        )
    if isinstance(solve.tables, tuple):
        raise InvalidDefinition(
            "project: the solve has section tables; a project keeps no tables (the document of "
            "the solve holds their digests, and load could not read it): give a solve with no "
            "tables, keep the tables as files in <folder>/tables, read them with "
            "hs.read_section_tables and give them after the load "
            f"(project.solve.with_(tables=...)), {where}",
            data={"field": "solve", "tables": len(solve.tables), **data},
        )
    lifting = [part.name for part in craft.lifting_parts()]
    named = list(given_parts(solve))
    extra = [name for name in named if name not in lifting]
    if not extra:
        return
    raise InvalidDefinition(
        f"project: the solve does not match craft {craft.name!r}: part meshes for "
        f"{', '.join(extra)}, not a lifting part of the craft, {where}",
        data={"craft": craft.name, "extra": extra, **data},
    )
