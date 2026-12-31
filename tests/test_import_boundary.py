# tests/test_import_boundary.py
import ast
import sys
from pathlib import Path

import pytest

FORBIDDEN = {"warp", "jax", "casadi", "aerosandbox", "neuralfoil", "rclpy", "fcs_poc_pycontrol",
             "vtk", "pyvista", "scipy", "cadquery", "OCP", "fcs_vessels", "pterasoftware",
             "hydrosandbox_cfd", "foamlib"}
ALLOWED_THIRD_PARTY = {"numpy"}
KERNEL = "hydrosandbox.cad.kernel"  # the one module that imports OCP, inside its functions only
RHINO = "hydrosandbox.rhino"  # the one module that imports rhino3dm, inside its functions only
MEASURE = "hydrosandbox.reference.measure"  # the one module that imports igl (libigl), inside its functions only
DEVICE = "hydrosandbox.solver.device"  # the GPU engine: its modules alone import warp
FMU_DRIVE = "hydrosandbox.plant.fmu_drive"  # the one module that imports fmpy, inside its functions only
HOST_KERNELS = "hydrosandbox.kernels"  # the one module that imports numba (sensors design 10.2)
BLAS = "hydrosandbox._blas"  # the one module that imports threadpoolctl

# Paths from this file, so that the test reads the package from any working folder.
SRC = Path(__file__).resolve().parents[1] / "src"
PACKAGE = SRC / "hydrosandbox"


def _modules():
    """(module name, path) of each module of the package. Fails if there is none."""
    found = []
    for path in sorted(PACKAGE.rglob("*.py")):
        parts = list(path.relative_to(SRC).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        found.append((".".join(parts), path))
    assert len(found) > 20, f"only {len(found)} modules under {PACKAGE}"
    return found


def _imports(module, path):
    """(imported module, imported names, in a function) for each import of `module`, function-level
    imports included. A relative import is made absolute."""
    tree = ast.parse(path.read_text())
    in_function = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            in_function.update(id(inner) for inner in ast.walk(node) if inner is not node)
    package = module if path.name == "__init__.py" else module.rpartition(".")[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, [], id(node) in in_function
        elif isinstance(node, ast.ImportFrom):
            name = node.module or ""
            if node.level:
                base = package.split(".")[: len(package.split(".")) - node.level + 1]
                name = ".".join([*base, name] if name else base)
            yield name, [alias.name for alias in node.names], id(node) in in_function


def test_core_imports_only_numpy_and_stdlib():
    bad = []
    for module, path in _modules():
        for name, _, in_function in _imports(module, path):
            top = name.partition(".")[0]
            if top == "OCP" and module == KERNEL and in_function:
                continue
            if top == "warp" and module.startswith(DEVICE + "."):
                continue
            if top == "rhino3dm" and module == RHINO and in_function:
                continue
            if top == "igl" and module == MEASURE and in_function:
                continue
            if top == "fmpy" and module == FMU_DRIVE and in_function:
                continue
            if top == "numba" and module == HOST_KERNELS:
                continue
            if top == "threadpoolctl" and module == BLAS:
                continue
            if top in FORBIDDEN or (top not in sys.stdlib_module_names
                                    and top not in ALLOWED_THIRD_PARTY and top != "hydrosandbox"):
                bad.append(f"{path}: {name}")
    assert not bad, "\n".join(bad)


ROOT = SRC.parent
OUTSIDE_ALLOWED = {
    # The FORBIDDEN names that a file outside the package may import directly, by folder.
    # tests/: the tests of the GPU engine (tests/solver/device, tests/validation) drive warp.
    # scripts/: stage 2a validation (warp), the cross-check of the `crosscheck` environment
    # (pterasoftware) and the maker of the drag tables of the `tables` environment
    # (scripts/make_tables.py: neuralfoil and aerosandbox; the test of the maker loads the script
    # in a fixture, in the environment `tables`, and imports neither at the top). scipy is in
    # none: it is in the default environment only because libigl needs it. The maker also imports
    # the shared section shape of the CFD package (hydrosandbox_cfd.shape). The LL runners of the
    # comparison pages (scripts/compare_ll.py: jax and aerosandbox) run with the Python of
    # fcs-sandbox2.
    "tests": {"warp"},
    "scripts": {"warp", "pterasoftware", "aerosandbox", "neuralfoil",
                "hydrosandbox_cfd", "jax"},
    "vessels": set(),
    "examples": set(),  # the examples and the crafts of the guide docs/write-a-craft.md
    "studio/server": set(),  # the studio server (environment `studio`)
    # ros/: the ROS nodes and their tests (environment `ros`). rclpy is the one name of FORBIDDEN
    # that they use; the message packages are not in FORBIDDEN. The scan reads the text only, so
    # it passes in the default environment, where rclpy is not installed.
    "ros": {"rclpy"},
}


def test_tests_scripts_and_vessels_import_no_forbidden_name_but_the_allowed_ones():
    bad, seen = [], 0
    for folder, allowed in OUTSIDE_ALLOWED.items():
        for path in sorted((ROOT / folder).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            seen += 1
            for name, _, _ in _imports(folder, path):
                top = name.partition(".")[0]
                if top in FORBIDDEN and top not in allowed:
                    bad.append(f"{path.relative_to(ROOT)}: {name}")
    assert seen > 50, f"only {seen} files under {', '.join(OUTSIDE_ALLOWED)}"
    assert not bad, "\n".join(bad)


def test_only_the_kernel_imports_ocp_and_only_inside_its_functions():
    found = [(module, in_function) for module, path in _modules()
             for name, _, in_function in _imports(module, path) if name.partition(".")[0] == "OCP"]
    assert found, "no module imports OCP"
    assert {module for module, _ in found} == {KERNEL}, found
    assert all(in_function for _, in_function in found), found


def test_only_the_rhino_module_imports_rhino3dm_and_only_inside_its_functions():
    found = [(module, in_function) for module, path in _modules()
             for name, _, in_function in _imports(module, path)
             if name.partition(".")[0] == "rhino3dm"]
    assert found, "no module imports rhino3dm"
    assert {module for module, _ in found} == {RHINO}, found
    assert all(in_function for _, in_function in found), found


def test_only_the_distance_module_imports_igl_and_only_inside_its_functions():
    found = [(module, in_function) for module, path in _modules()
             for name, _, in_function in _imports(module, path) if name.partition(".")[0] == "igl"]
    assert found, "no module imports igl"
    assert {module for module, _ in found} == {MEASURE}, found
    assert all(in_function for _, in_function in found), found


def test_only_the_fmu_drive_imports_fmpy_and_only_inside_its_functions():
    found = [(module, in_function) for module, path in _modules()
             for name, _, in_function in _imports(module, path) if name.partition(".")[0] == "fmpy"]
    assert found, "no module imports fmpy"
    assert {module for module, _ in found} == {FMU_DRIVE}, found
    assert all(in_function for _, in_function in found), found


def test_import_hydrosandbox_does_not_import_fmpy():
    # POC hydraulics design 5.3: FMPy is imported only when an FMU drive is made.
    import subprocess

    code = ("import sys, hydrosandbox, hydrosandbox.plant, hydrosandbox.plant.fmu_drive\n"
            "assert 'fmpy' not in sys.modules, 'fmpy imported'\n")
    subprocess.run([sys.executable, "-c", code], check=True)


def test_import_hydrosandbox_does_not_import_igl():
    # Design 7.4 of the studio workbench: libigl (and the scipy that it imports) is optional for
    # the core.
    import subprocess

    code = ("import sys, hydrosandbox, hydrosandbox.reference, hydrosandbox.reference.measure\n"
            "assert 'igl' not in sys.modules, 'igl imported'\n"
            "assert 'scipy' not in sys.modules, 'scipy imported'\n")
    subprocess.run([sys.executable, "-c", code], check=True)


def test_import_hydrosandbox_does_not_import_rhino3dm():
    # Design 6 of the studio workbench: rhino3dm is optional for the core.
    import subprocess

    code = ("import sys, hydrosandbox, hydrosandbox.reference, hydrosandbox.rhino\n"
            "assert 'rhino3dm' not in sys.modules, 'rhino3dm imported'\n")
    subprocess.run([sys.executable, "-c", code], check=True)


def test_only_the_host_kernels_import_numba_and_the_others_import_them_in_functions():
    found = {module for module, path in _modules()
             for name, _, _ in _imports(module, path) if name.partition(".")[0] == "numba"}
    assert found == {HOST_KERNELS}, found
    users = [(module, in_function) for module, path in _modules()
             for name, names, in_function in _imports(module, path)
             if name == HOST_KERNELS or (name == "hydrosandbox" and "kernels" in names)]
    assert users, "no module imports the host kernels"
    assert all(in_function for _, in_function in users), users


def test_import_hydrosandbox_does_not_import_numba():
    # Sensors design 10.2: `import numba` costs about 160 ms; the other modules import the
    # kernels inside their functions.
    import subprocess

    code = "import sys, hydrosandbox; assert 'numba' not in sys.modules, 'numba imported'"
    subprocess.run([sys.executable, "-c", code], check=True)


def test_only_the_device_package_imports_warp():
    found = {module for module, path in _modules()
             for name, _, _ in _imports(module, path) if name.partition(".")[0] == "warp"}
    assert found, "no module imports warp"
    assert all(module.startswith(DEVICE + ".") for module in found), found


def test_import_hydrosandbox_does_not_import_warp():
    # Design 19.27, decision 2: `import hydrosandbox` does not start Warp.
    import subprocess

    code = "import sys, hydrosandbox; assert 'warp' not in sys.modules, 'warp imported'"
    subprocess.run([sys.executable, "-c", code], check=True)


@pytest.mark.parametrize("surface, pose", [
    ("none", ""),
    # The default "wave": the image, the cut and the wave part of the reference engine, with
    # the coarse table of the tests (plan ruling P3).
    ("wave", ", pose={hs.flight.height: 0.3, hs.flight.pitch: 0.0}"),
])
def test_a_build_with_the_reference_engine_does_not_import_warp(surface, pose):
    # Design 19.27, decision 2: the engine "reference" needs no GPU and does not start Warp.
    import subprocess

    from tests.wave_fixture import COARSE_TABLE

    code = ("import sys, hydrosandbox as hs\n"
            "from pathlib import Path\n"
            "from hydrosandbox.solver import wave_table\n"
            f"wave_table.DEFAULT_FILE = Path({str(COARSE_TABLE)!r})\n"
            "vessel = hs.reference_boat()\n"
            "plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, "
            f"speed_range_ms=(4.0, 10.0), engine='reference', free_surface={surface!r})\n"
            "sim = hs.build(vessel, hs.mesh(vessel, plan), plan)\n"
            f"sim.captive(hs.Captive({{hs.flight.surge: 6.0}}{pose}))\n"
            "assert 'warp' not in sys.modules, 'warp imported'\n")
    subprocess.run([sys.executable, "-c", code], check=True)


# Added in the fix wave: the direction of the imports (design §5) and no private name across modules.

LAYERS = {
    # base: no import of a higher layer
    "_blas": 0,                         # the one module that imports threadpoolctl
    "_checks": 0, "_cross": 0, "_site": 0, "_version": 0, "conventions": 0, "errors": 0,
    "flight": 0,
    "kernels": 0,                       # the compiled kernels; the one module that imports numba
    "handles": 0, "stl": 0, "health": 0, "units": 0, "wrench": 0, "axes": 0, "placement": 0,
    "store": 0,                         # the kept results; Shape.sampled names its type
    "_python_file": 0,                  # runs a craft file or a run file (hs.load, hs.plant.load_run)
    "definition": 1,
    "sea": 1,                           # the sea on the host; imports layer 0 only
    "rhino": 1,                         # the one module that imports rhino3dm; imports layer 0 only
    "case": 2, "mesh": 2,               # one layer, and neither imports the other
    "cad": 3,                           # the CAD session and the solid kind; may import definition and mesh
    "solver": 3,                        # the flow solver; may import definition and mesh, not case
    "sensors": 3,                       # stateful sensors; may import health, sea, definition, case
    "hull": 3,                          # the hull in the water; its forces and its kept tables; may import definition and sea
    "sim": 4,                           # joins case and solver
    "export": 5, "project": 5,          # one layer, and none of them imports another; export may import rhino (export.rhino)
    "importers": 5,                     # reads source files; may import definition, mesh and cad
    "reference": 5,                     # reads a reference file; may import definition, mesh, cad and rhino
    "validation": 5,
    "plant": 5,                         # the core of the ROS plant node; may import sim, sensors and sea
    "describe": 6,
    "cli": 7,
    "": 8,                              # hydrosandbox/__init__.py: the public surface
}

APART = {
    # (source, target) that the layer numbers allow and the design forbids: `sim` joins them.
    ("solver", "case"),
}

EXCEPTIONS = {
    # `Craft.ids` and `Solve.mesh_id` call the identity of the document module, inside the property.
    ("hydrosandbox.definition.craft", "hydrosandbox.project.document"),
    ("hydrosandbox.mesh.solve", "hydrosandbox.project.document"),
    # `section_id` names an airfoil with the number rule of the identity of the document module.
    ("hydrosandbox.definition.section_table", "hydrosandbox.project.document"),
    # `Mesh.of` and `Mesh.loft_of` compare the shape entry of a part that is not the part of the
    # mesh.
    ("hydrosandbox.mesh.mesh", "hydrosandbox.project.document"),
    # `shape_scene` keys the picture of a part by the identity of its shape entry.
    ("hydrosandbox.export.scene", "hydrosandbox.project.document"),
    # `Simulator.id`, `Simulator.document` and `Result.made_by` use the documents of the solve
    # and the case (the craft gives its layer ids, `Craft.ids`).
    ("hydrosandbox.sim.simulator", "hydrosandbox.project.document"),
    # `Solve.wave_table_key` reads the key of the wave table file for the flow id with
    # `free_surface="wave"` (plan ruling P3, carry C3), inside the property; only that module of
    # the solver layer.
    ("hydrosandbox.mesh.solve", "hydrosandbox.solver.wave_table"),
}


def _component(module):
    rest = module.removeprefix("hydrosandbox").removeprefix(".")
    return rest.partition(".")[0]


def test_each_import_goes_down_the_layer_table():
    bad, used = [], set()
    for module, path in _modules():
        source = _component(module)
        assert source in LAYERS, f"{module} is not in the layer table"
        for name, _, in_function in _imports(module, path):
            if name != "hydrosandbox" and not name.startswith("hydrosandbox."):
                continue
            target = _component(name)
            if source == "" or target == source:
                continue                            # the top, or inside one package
            if (module, name) in EXCEPTIONS and in_function:
                used.add((module, name))
                continue
            if target == "" or LAYERS[target] > LAYERS[source] or (
                LAYERS[target] == LAYERS[source] and LAYERS[source] > 0
            ) or (source, target) in APART:
                bad.append(f"{module} ({source}, layer {LAYERS[source]}) imports {name} "
                           f"({target or 'hydrosandbox'}, layer {LAYERS[target]})")
    assert not bad, "\n".join(bad)
    assert used == EXCEPTIONS, f"an exception is not used any more: {EXCEPTIONS - used}"


def test_no_module_imports_a_private_name_of_another_module():
    bad = []
    for module, path in _modules():
        for name, names, _ in _imports(module, path):
            if not name.startswith("hydrosandbox"):
                continue
            private = [n for n in names if n.startswith("_") and not n.startswith("__")]
            if private:
                bad.append(f"{module}: from {name} import {', '.join(private)}")
    assert not bad, "\n".join(bad)
    suppressed = [f"{path}:{k}" for _, path in _modules()
                  for k, line in enumerate(path.read_text().splitlines(), start=1)
                  if "pyright: ignore[reportPrivateUsage]" in line]
    assert not suppressed, "\n".join(suppressed)


def test_importers_is_an_attribute_of_hs_and_ocp_is_not_imported():
    # Fix wave of 1b: `hs.importers.gomboc` needs numpy only; `import hydrosandbox` imports no
    # CAD kernel.
    import subprocess

    code = ("import sys, hydrosandbox as hs\n"
            "assert hs.importers.gomboc.read_foil is not None\n"
            "assert 'importers' in hs.__all__\n"
            "assert 'OCP' not in sys.modules, 'OCP imported'\n")
    subprocess.run([sys.executable, "-c", code], check=True)


def test_the_core_names_the_studio_server_only_as_a_string_of_the_studio_command():
    # The core does not import `hydrosandbox_studio` (design 4 of the studio workbench): only
    # `cli/studio.py` names it, as a text for `find_spec` and `python -m`.
    named = sorted(path.relative_to(SRC).as_posix() for path in SRC.rglob("*")
                   if path.is_file() and "__pycache__" not in path.parts
                   and b"hydrosandbox_studio" in path.read_bytes())
    assert named == ["hydrosandbox/cli/studio.py"], named
    studio = PACKAGE / "cli" / "studio.py"
    imported = [name for name, _, _ in _imports("hydrosandbox.cli.studio", studio)]
    assert not [name for name in imported if name.partition(".")[0] == "hydrosandbox_studio"]
