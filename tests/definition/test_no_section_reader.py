# tests/definition/test_no_section_reader.py
"""Each reader of the geometry of a lifting part asks its shape (stage 1 of the craft in Python,
Task 4). Only the typed shape reads the sections. No module out of `definition/` asks for the
typed shape of a part, and only `definition/` and the package `__init__.py` import the module of
the typed shape (ruling S10: no module of `mesh/` imports it). The solid kind imports two names
of it only (`TYPED_SHAPE_NAMES`). The CAD binding, which asked for the typed shape, was deleted
in stage 3, Task 9."""

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "hydrosandbox"

SECTION_READERS = {"definition/parts.py", "definition/typed_shape.py", "definition/axes.py",
                   "definition/reflection.py"}
"""The modules that can read the attribute `sections` (`.sections` or `getattr(x, "sections")`).
`definition/axes.py` turns a craft file in other axes to body axes (Task 8 of stage 2): it makes
each section again with its leading edge turned. `definition/reflection.py` (`hs.reflected`, Task
10 of stage 3) makes each section of a typed part again with its leading edge mirrored. Both
change the definition; they read no geometry."""

TYPED_SHAPE_CALLERS = ("definition/",)
"""The modules that can call `typed_shape(`."""

TYPED_SHAPE_MODULE = "hydrosandbox.definition.typed_shape"

TYPED_SHAPE_IMPORTERS = ("definition/", "__init__.py")
"""The modules that can import `TYPED_SHAPE_MODULE`: `definition/` and the package
`__init__.py` (it exports `TypedShape` and `StationFrames`). `__init__.py` is the file of
the package folder only, not the `__init__.py` of a subpackage."""


TYPED_SHAPE_NAMES = {"cad/solid_file.py": frozenset({"station_frames", "StationFrames"})}
"""The modules that can import these names, and only these, from `TYPED_SHAPE_MODULE`: the solid
kind needs the frames of the station rule at the leading edges of its stations for the inverse of
its strip sections (ruling X22 of the fix rounds of Task 8 of stage 3)."""


def _allowed(name: str, allowed: tuple[str, ...]) -> bool:
    """True when the module `name` is a folder of `allowed` (a name that ends in "/") or one of
    its files (an exact name)."""
    return any(name.startswith(item) if item.endswith("/") else name == item for item in allowed)


def _imports_typed_shape(node: ast.Import | ast.ImportFrom) -> bool:
    """True when `node` imports the module of the typed shape, or a name from it."""
    if isinstance(node, ast.Import):
        return any(alias.name == TYPED_SHAPE_MODULE
                   or alias.name.startswith(TYPED_SHAPE_MODULE + ".") for alias in node.names)
    if node.level != 0 or node.module is None:
        return False
    if node.module == TYPED_SHAPE_MODULE:
        return True
    return any(f"{node.module}.{alias.name}" == TYPED_SHAPE_MODULE for alias in node.names)


def _findings_in(name: str, source: str) -> list[tuple[str, int, str]]:
    """`(module, line, what)` for each read of the sections, each call of `typed_shape(` and
    each import of the module of the typed shape that the module `name` (a path from the package
    folder) cannot make."""
    found: list[tuple[str, int, str]] = []
    for node in ast.walk(ast.parse(source, filename=name)):
        if (
            isinstance(node, ast.Attribute)
            and node.attr == "sections"
            and isinstance(node.ctx, ast.Load)
            and name not in SECTION_READERS
        ):
            found.append((name, node.lineno, "reads .sections"))
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and node.args[1].value == "sections"
            and name not in SECTION_READERS
        ):
            found.append((name, node.lineno, "reads .sections"))
        if isinstance(node, ast.Call) and not _allowed(name, TYPED_SHAPE_CALLERS):
            func = node.func
            called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if called == "typed_shape":
                found.append((name, node.lineno, "calls typed_shape("))
        if (
            isinstance(node, ast.Import | ast.ImportFrom)
            and _imports_typed_shape(node)
            and not _allowed(name, TYPED_SHAPE_IMPORTERS)
            and not (
                isinstance(node, ast.ImportFrom)
                and node.module == TYPED_SHAPE_MODULE
                and {alias.name for alias in node.names} <= TYPED_SHAPE_NAMES.get(name, set())
            )
        ):
            found.append((name, node.lineno, "imports the typed shape"))
    return sorted(found)


def _findings() -> list[str]:
    found: list[tuple[str, int, str]] = []
    for path in PACKAGE.rglob("*.py"):
        found += _findings_in(path.relative_to(PACKAGE).as_posix(), path.read_text())
    return [f"{name}:{line}: {what}" for name, line, what in sorted(found)]


def test_the_walk_finds_a_section_read_and_a_typed_shape_call():
    source = "a = part.sections[0]\nb = typed_shape(part)\nc = shape_mod.typed_shape(part)\n"
    assert _findings_in("sim/new.py", source) == [
        ("sim/new.py", 1, "reads .sections"),
        ("sim/new.py", 2, "calls typed_shape("),
        ("sim/new.py", 3, "calls typed_shape("),
    ]
    assert _findings_in("definition/typed_shape.py", source) == []
    assert _findings_in("cad/solid_file.py", source) == [
        ("cad/solid_file.py", 1, "reads .sections"),
        ("cad/solid_file.py", 2, "calls typed_shape("),
        ("cad/solid_file.py", 3, "calls typed_shape("),
    ]
    # The gomboc importer makes typed parts but does not call `typed_shape(` (Task 4 M3).
    assert _findings_in("importers/gomboc.py", source) == [
        ("importers/gomboc.py", 1, "reads .sections"),
        ("importers/gomboc.py", 2, "calls typed_shape("),
        ("importers/gomboc.py", 3, "calls typed_shape("),
    ]


def test_the_walk_finds_a_getattr_of_the_sections():
    source = 'a = getattr(part, "sections")\nb = getattr(part, "sections", ())\nc = getattr(part, name)\n'
    assert _findings_in("mesh/new.py", source) == [
        ("mesh/new.py", 1, "reads .sections"),
        ("mesh/new.py", 2, "reads .sections"),
    ]
    assert _findings_in("definition/parts.py", source) == []


def test_the_walk_finds_an_import_of_the_typed_shape():
    # An alias does not hide the import (Task 4 M4).
    source = (
        "from hydrosandbox.definition.typed_shape import typed_shape as ts\n"
        "import hydrosandbox.definition.typed_shape\n"
        "from hydrosandbox.definition import typed_shape\n"
        "from hydrosandbox.definition import shape\n"
        "from hydrosandbox.definition.shape import Shape\n"
    )
    assert _findings_in("mesh/new.py", source) == [
        ("mesh/new.py", 1, "imports the typed shape"),
        ("mesh/new.py", 2, "imports the typed shape"),
        ("mesh/new.py", 3, "imports the typed shape"),
    ]
    for name in ("definition/parts.py", "__init__.py"):
        assert _findings_in(name, source) == []
    assert _findings_in("cad/__init__.py", source) == [
        ("cad/__init__.py", 1, "imports the typed shape"),
        ("cad/__init__.py", 2, "imports the typed shape"),
        ("cad/__init__.py", 3, "imports the typed shape"),
    ]


def test_the_package_has_modules():
    assert len(list(PACKAGE.rglob("*.py"))) > 20


def test_only_the_typed_shape_reads_the_sections():
    found = _findings()
    assert not found, "a reader does not ask the shape:\n" + "\n".join(found)


def test_the_solid_kind_imports_only_the_two_names_of_the_station_frames():
    allowed = "from hydrosandbox.definition.typed_shape import StationFrames, station_frames\n"
    assert _findings_in("cad/solid_file.py", allowed) == []
    other = ("from hydrosandbox.definition.typed_shape import typed_shape\n"
             "import hydrosandbox.definition.typed_shape\n"
             "b = typed_shape(part)\n")
    assert _findings_in("cad/solid_file.py", other) == [
        ("cad/solid_file.py", 1, "imports the typed shape"),
        ("cad/solid_file.py", 2, "imports the typed shape"),
        ("cad/solid_file.py", 3, "calls typed_shape("),
    ]
