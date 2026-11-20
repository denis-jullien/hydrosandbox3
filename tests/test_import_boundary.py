# tests/test_import_boundary.py
import ast
from pathlib import Path

FORBIDDEN = {"warp", "jax", "casadi", "aerosandbox", "rclpy", "fcs_poc_pycontrol", "vtk", "pyvista"}
ALLOWED_THIRD_PARTY = {"numpy"}

def test_core_imports_only_numpy_and_stdlib():
    import sys
    bad = []
    for path in Path("src/hydrosandbox").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
            for name in names:
                top = name.partition(".")[0]
                if top in FORBIDDEN or (top not in sys.stdlib_module_names
                                        and top not in ALLOWED_THIRD_PARTY and top != "hydrosandbox"):
                    bad.append(f"{path}: {name}")
    assert not bad, "\n".join(bad)
