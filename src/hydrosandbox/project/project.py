"""Project: a vessel, its mesh plan, its import report and its CAD binding, kept as a folder of
JSON documents.

The folder holds `vessel.json`, `mesh_plan.json` and, when the vessel was imported,
`import_report.json`; when parts came from a STEP file, `cad_binding.json`. Each file is the
document of its object (see `hydrosandbox.project.document`), written with indent 1, sorted keys
and a newline at the end.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hydrosandbox._site import caller_site
from hydrosandbox.cad.binding import Binding
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.errors import HsError, InvalidDefinition, MissingKeys
from hydrosandbox.mesh.import_report import ImportReport
from hydrosandbox.mesh.plan import MeshPlan
from hydrosandbox.project.document import from_document, identity, to_document

VESSEL_FILE = "vessel.json"
PLAN_FILE = "mesh_plan.json"
REPORT_FILE = "import_report.json"
BINDING_FILE = "cad_binding.json"


@dataclass(frozen=True)
class Project:
    """A vessel, its mesh plan, its import report (None for a vessel that was not imported) and
    its CAD binding (None for a vessel with no part from a STEP file). The plan has one part plan
    per lifting part of the vessel. `hs check` and `hs mesh` give the import report to the mesh;
    the gate `source_position` reads it. The binding keeps how the parts were cut from the STEP
    file (`hydrosandbox.cad.binding`)."""

    vessel: Vessel[Any]
    plan: MeshPlan
    import_report: ImportReport | None = None
    binding: Binding | None = None

    def __post_init__(self) -> None:
        site = caller_site()
        _matched(self.vessel, self.plan, f"declared at {site}", {"site": site})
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
        """Read `vessel.json` and `mesh_plan.json` from `folder`, and `import_report.json` and
        `cad_binding.json` when the file is there."""
        root = Path(folder)
        missing = [name for name in (VESSEL_FILE, PLAN_FILE) if not (root / name).is_file()]
        if missing:
            raise MissingKeys(
                f"project folder {root}: {', '.join(missing)} is missing",
                data={"folder": str(root), "missing": missing},
            )
        vessel = _read(root / VESSEL_FILE, Vessel)
        plan = _read(root / PLAN_FILE, MeshPlan)
        _matched(vessel, plan, f"in the project folder {root}", {"folder": str(root)})
        report_path = root / REPORT_FILE
        report = _read(report_path, ImportReport) if report_path.is_file() else None
        binding_path = root / BINDING_FILE
        binding = _read(binding_path, Binding) if binding_path.is_file() else None
        return cls(vessel, plan, report, binding)

    def save(self, folder: str | Path) -> None:
        """Write `vessel.json` and `mesh_plan.json` in `folder`, `import_report.json` when there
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
        files: list[tuple[str, object]] = [(VESSEL_FILE, self.vessel), (PLAN_FILE, self.plan)]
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
        """The identity of the pair: `identity({"vessel": vessel.id, "plan": plan.id})`. The
        import report and the binding are not part of it."""
        return identity({"vessel": self.vessel.id, "plan": self.plan.id})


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


def _matched(vessel: object, plan: object, where: str, data: dict[str, object]) -> None:
    """Refuse a plan that names a part that is not a lifting part of the vessel, or that has no
    plan for a lifting part."""
    if not isinstance(vessel, Vessel):
        raise InvalidDefinition(
            f"project: vessel is {type(vessel).__name__}, give a Vessel, {where}",
            data={"field": "vessel", **data},
        )
    if not isinstance(plan, MeshPlan):
        raise InvalidDefinition(
            f"project: plan is {type(plan).__name__}, give a MeshPlan, {where}",
            data={"field": "plan", **data},
        )
    lifting = [part.name for part in vessel.lifting_parts()]
    planned = [name for name, _ in plan.plans]
    extra = [name for name in planned if name not in lifting]
    missing = [name for name in lifting if name not in planned]
    if not extra and not missing:
        return
    faults: list[str] = []
    if extra:
        faults.append(f"plans for {', '.join(extra)}, not a lifting part of the vessel")
    if missing:
        faults.append(f"no plan for the lifting part(s) {', '.join(missing)}")
    raise InvalidDefinition(
        f"project: the mesh plan does not match vessel {vessel.name!r}: {'; '.join(faults)}, "
        f"{where}",
        data={"vessel": vessel.name, "extra": extra, "missing": missing, **data},
    )
