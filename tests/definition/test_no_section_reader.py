# tests/definition/test_no_section_reader.py
"""Each reader of the geometry of a lifting part asks its shape (stage 1 of the craft in Python,
Task 4). Only the typed shape reads the sections. A module that makes typed parts can ask for the
typed shape of a part."""

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "hydrosandbox"

SECTION_READERS = {"definition/parts.py", "definition/typed_shape.py"}
"""The modules that can read the attribute `.sections`."""

TYPED_SHAPE_CALLERS = ("definition/", "cad/binding.py", "importers/gomboc.py")
"""The modules that can call `typed_shape(`: they make typed parts."""


def _findings_in(name: str, source: str) -> list[tuple[str, int, str]]:
    """`(module, line, what)` for each read of `.sections` and each call of `typed_shape(` that
    the module `name` (a path from the package folder) cannot make."""
    found: list[tuple[str, int, str]] = []
    for node in ast.walk(ast.parse(source, filename=name)):
        if (
            isinstance(node, ast.Attribute)
            and node.attr == "sections"
            and isinstance(node.ctx, ast.Load)
            and name not in SECTION_READERS
        ):
            found.append((name, node.lineno, "reads .sections"))
        if isinstance(node, ast.Call) and not name.startswith(TYPED_SHAPE_CALLERS):
            func = node.func
            called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if called == "typed_shape":
                found.append((name, node.lineno, "calls typed_shape("))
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
    assert _findings_in("cad/binding.py", source) == [("cad/binding.py", 1, "reads .sections")]


def test_the_package_has_modules():
    assert len(list(PACKAGE.rglob("*.py"))) > 20


def test_only_the_typed_shape_reads_the_sections():
    found = _findings()
    assert not found, "a reader does not ask the shape:\n" + "\n".join(found)
