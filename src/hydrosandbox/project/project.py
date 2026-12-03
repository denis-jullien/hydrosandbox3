"""Project: a craft, its solve settings, its import report and its CAD binding, kept as a folder
of JSON documents.

The folder holds `craft.json`, `solve.json` and, when the craft was imported,
`import_report.json`; when parts came from a STEP file, `cad_binding.json`. Each file is the
document of its object (see `hydrosandbox.project.document`), written with indent 1, sorted keys
and a newline at the end.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from hydrosandbox._site import caller_site
from hydrosandbox.cad.binding import Binding
from hydrosandbox.definition.craft import Craft
from hydrosandbox.errors import HsError, InvalidDefinition, MissingKeys
from hydrosandbox.mesh.import_report import ImportReport
from hydrosandbox.mesh.solve import Solve, given_parts
from hydrosandbox.project.document import from_document, identity, to_document

CRAFT_FILE = "craft.json"
SOLVE_FILE = "solve.json"
REPORT_FILE = "import_report.json"
BINDING_FILE = "cad_binding.json"
OLD_PLAN_FILE = "mesh_plan.json"
"""The file of the mesh settings of a project folder of before `hs.Solve`. `load` does not read
it; it names it in the message of a folder with no `solve.json`."""
OLD_VESSEL_FILE = "vessel.json"
"""The file of the craft of a project folder of before `hs.Craft`. `load` does not read it; it
names it in the message of a folder with no `craft.json`."""


@dataclass(frozen=True)
class Project:
    """A craft, its solve settings (`Solve`), its import report (None for a craft that was not
    imported) and its CAD binding (None for a craft with no part from a STEP file). Each name of
    `solve.parts` is a lifting part of the craft; a lifting part that it does not name gets the
    counts of the rule (`Solve.part`). A solve with section tables is refused: its document holds
    the digests of the tables, not the tables, so `load` could not read the saved folder. Keep
    the tables as files (`<folder>/tables`), read them with `hs.read_section_tables` and give
    them to the solve after the load (`project.solve.with_(tables=...)`).
    `hs check` and `hs mesh` give the import report to the mesh; the gate `source_position`
    reads it. The binding keeps how the parts were cut from the STEP file
    (`hydrosandbox.cad.binding`)."""

    craft: Craft
    solve: Solve
    import_report: ImportReport | None = None
    binding: Binding | None = None

    def __post_init__(self) -> None:
        site = caller_site()
        _matched(self.craft, self.solve, f"declared at {site}", {"site": site})
        for label, value, kind, text in (
            ("import_report", self.import_report, ImportReport, "an ImportReport"),
            ("binding", self.binding, Binding, "a Binding"),
        ):
            if value is not None and not isinstance(value, kind):
                raise InvalidDefinition(
                    f"project: {label} is {type(value).__name__}, give {text} or None, declared "
                    f"at {site}",
                    data={"field": label, "site": site},
                )

    @classmethod
    def load(cls, folder: str | Path) -> Project:
        """Read `craft.json` and `solve.json` from `folder`, and `import_report.json` and
        `cad_binding.json` when the file is there."""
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
                f"; the folder has {' and '.join(old)}: write it again from its define.py "
                "(`hs.Project(craft, solve).save(folder)`)"
                if old else ""
            )
            raise MissingKeys(
                f"project folder {root}: {', '.join(missing)} is missing{hint}",
                data={"folder": str(root), "missing": missing},
            )
        craft = _read(root / CRAFT_FILE, Craft)
        solve = _read(root / SOLVE_FILE, Solve)
        _matched(craft, solve, f"in the project folder {root}", {"folder": str(root)})
        report_path = root / REPORT_FILE
        report = _read(report_path, ImportReport) if report_path.is_file() else None
        binding_path = root / BINDING_FILE
        binding = _read(binding_path, Binding) if binding_path.is_file() else None
        return cls(craft, solve, report, binding)

    def save(self, folder: str | Path) -> None:
        """Write `craft.json` and `solve.json` in `folder`, `import_report.json` when there
        is a report and `cad_binding.json` when there is a binding. Make the folder if needed.

        With no report (no binding), remove an `import_report.json` (a `cad_binding.json`) that
        an earlier save left in `folder`, so that `load` gives this project again. No other file
        is removed."""
        root = Path(folder)
        if root.exists() and not root.is_dir():
            raise InvalidDefinition(
                f"project folder {root} is not a folder", data={"folder": str(root)}
            )
        root.mkdir(parents=True, exist_ok=True)
        files: list[tuple[str, object]] = [(CRAFT_FILE, self.craft), (SOLVE_FILE, self.solve)]
        for name, obj in ((REPORT_FILE, self.import_report), (BINDING_FILE, self.binding)):
            if obj is not None:
                files.append((name, obj))
            else:
                (root / name).unlink(missing_ok=True)
        for name, obj in files:
            text = json.dumps(to_document(obj), indent=1, sort_keys=True)
            (root / name).write_text(text + "\n")

    @property
    def id(self) -> str:
        """The identity of the craft and of the solve: `identity({"craft": craft.id, "mesh":
        solve.mesh_id, "flow": solve.flow_id, "viscous": solve.viscous_id})`, with the id of the
        whole craft (`Craft.id`, ruling T17). The import report and the binding are not part of
        it."""
        solve = self.solve
        return identity({"craft": self.craft.id, "mesh": solve.mesh_id, "flow": solve.flow_id,
                         "viscous": solve.viscous_id})


def _read[T](path: Path, kind: type[T]) -> T:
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
        obj = from_document(doc)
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
