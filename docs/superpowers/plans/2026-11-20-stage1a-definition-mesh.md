# Stage 1a: Vessel Definition, Lattice Mesh, Export and `hs` Command: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A user can define a vessel from typed parts, mesh it to a vortex lattice and a closed surface loft, pass build gates, see it in ParaView, save it as a project folder, and drive all of this from the `hs` command. No flow solver.

**Architecture:** One Python package, `hydrosandbox`, with frozen definition records, handles as keys, a frame tree for placement, a mesh layer that works on the CPU with NumPy, and plain-document serialisation with identities. The solver, the simulator object and the Warp kernels arrive in stage 2 and use only what this plan produces.

**Tech Stack:** Python 3.14, NumPy, pixi (one lock), pytest, basedpyright (strict on examples and typing tests), ruff. No Warp, no CAD kernel and no VTK library in this plan.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md` (sections 5 to 8, 6.2, 6.3, stage 1 of section 14).

**Scope split.** Stage 1 of the spec is two plans. This plan (1a) ends with the synthetic reference boat. Plan 1b adds the importers: the CAD session with its binding file (kitefoil from its STEP file) and the MiniPOC from its `.foil` files. Plan 1b needs a CAD kernel and is written after 1a is merged. Not in 1a either: the optional structural data on a part (beam, collision shape; stage 4 and later) and the cut of a strut at the waterline (stage 5).

**One deviation from the spec example.** The spec example shows `vessel.hinge(...)` and `vessel.attach(...)`. A vessel that changes after it is built cannot have a stable identity. In this plan a frame is created on a `FrameTree`, and each part is given its frame at construction (`frame=`). The vessel is frozen.

## Global Constraints

- Body axes are forward, starboard, down. World axes are north, east, down. SI units. Angles in radians.
- A field name carries its unit (`mass_kg`, `limits_rad`, `chord_m`). `_deg` does not appear in this plan.
- A joint angle is positive by the right-hand rule about its declared axis.
- No string and no array position is a public key. Keys are handles made by parts.
- No global state. No module-level mutable object in `src/hydrosandbox`.
- Core dependencies: `numpy` only. `src/hydrosandbox` imports no `warp`, `jax`, `casadi`, `aerosandbox`, `rclpy`, `fcs_poc_pycontrol`, `vtk`, `pyvista`.
- pixi only; one `pixi.lock`; the package also installs with `pip install .`.
- Errors carry data and text, and name the file and line where the object was declared.
- Tests use tolerances. No digest or bitwise pin of a numeric array. The full test run stays under one minute.
- Mesh defects must fail at build, by name, never show first as a strange load. A gate reports; it does not repair the mesh (user ruling: report, never auto-fix).
- After each change of the mesh code, render the reference boat and look at the pictures (user rule: look at each mesh).
- Comments and documents in simple technical English.
- Commits: one line, short subject plus the load-bearing facts, no co-author line. Work on branch `stage1a-definition-mesh`.

## Review Focus

1. **A degree value in a radian field** (`twist_rad=5`). Expected: an error that says it looks like degrees. Test in Task 4.
2. **A mesh defect of a kind that cost weeks before.** Three cases, each from the earlier records: a part with almost no thickness (the mast of `hydrosandbox` had zero thickness for a month); a sliver strip (one sliver panel carried 128 % of the rear-wing lift; 1.1 mm strips at a flap end broke the linear element); a control point that lies on an edge of another part (in `fcs-sandbox2` a panel had 3.7 times the circulation of its neighbours). Expected: the gates `loft_min_thickness`, `ring_min_width` and `junction_clearance` fail and name the part. Tests in Task 9.
3. **A wrong wiring**: two parts with one name, a flap that reads a handle of a part that is not in the vessel, a part on a frame that is not in the tree. Expected: one error that lists every offender with the nearest name and the declaration site. Tests in Task 6.
4. **An airfoil file in a different form**: Lednicer order, a chord that is not 1, a rotated or shifted section, repeated points. Expected: the same normalised section, or an error that names the bad point. Tests in Task 3.
5. **A time step that does not fit the chord** (a small elevator with a long step). Expected: the plan prints the ratio and the gate `step_ratio` fails. Test in Task 9.

---

## File Structure

```
pixi.toml, pyproject.toml, README.md
src/hydrosandbox/
  __init__.py          public names (re-exports)
  py.typed
  conventions.py       CONVENTIONS
  errors.py            HsError and its kinds, nearest()
  _site.py             caller_site()
  handles.py           Signal, Control, Quantity, Frame, BODY
  flight.py            the flight namespace
  units.py             angle guard, angle display
  definition/airfoil.py, parts.py, frames.py, vessel.py, reference.py
  mesh/plan.py, lattice.py, loft.py, gates.py, mesh.py
  project/document.py, project.py, typegen.py
  export/vtk.py, paraview.py
  describe.py
  cli.py
examples/reference_boat.py
scripts/interface_summary.py
tests/  (one test file per source file, plus tests/typing/, test_pyright.py, test_readme.py, test_import_boundary.py)
```

---

### Task 1: Package scaffold and conventions

**Files:**
- Create: `pixi.toml`, `pyproject.toml`, `src/hydrosandbox/__init__.py`, `src/hydrosandbox/py.typed`, `src/hydrosandbox/conventions.py`
- Modify: `.gitignore` (add `.pixi/`, `__pycache__/`, `*.egg-info/`, `.pytest_cache/`, `.ruff_cache/`)
- Test: `tests/test_conventions.py`, `tests/test_import_boundary.py`

**Interfaces:**
- Produces: `hydrosandbox.CONVENTIONS` (frozen `Conventions`), `hydrosandbox.__version__ = "0.1.0"`; pixi tasks `test`, `typecheck`, `lint`.

- [ ] **Step 1: Write `pixi.toml` and `pyproject.toml`**

`pixi.toml`: workspace `hydrosandbox3`, channel `https://prefix.dev/conda-forge`, platform `linux-64`, `python = "3.14.*"`; `[pypi-dependencies]`: `hydrosandbox = { path = ".", editable = true }`, `pytest >= 9`, `basedpyright >= 1.40.2`, `ruff >= 0.14`; tasks: `test = "pytest -q"`, `typecheck = "basedpyright"`, `lint = "ruff check src tests examples"`.

`pyproject.toml`: build backend `hatchling`; `requires-python = ">=3.14"`; `dependencies = ["numpy>=2"]`; `[project.scripts] hs = "hydrosandbox.cli:main"`; `[tool.pytest.ini_options] testpaths = ["tests"]`, `pythonpath = [".", "tests"]`; `[tool.basedpyright] typeCheckingMode = "standard"`, `strict = ["examples", "tests/typing"]`, `extraPaths = ["src", "tests"]`, `pythonVersion = "3.14"`; `[tool.ruff] line-length = 100`.

- [ ] **Step 2: Write the failing tests**

```python
# tests/test_conventions.py
import dataclasses, pytest
import hydrosandbox as hs

def test_conventions_are_declared_and_frozen():
    c = hs.CONVENTIONS
    assert c.body_axes == "forward-starboard-down"
    assert c.world_axes == "north-east-down"
    assert c.angle_unit == "rad"
    assert c.joint_sign == "right-hand rule about the declared axis"
    assert c.height == "positive up, of the body origin above calm water"
    assert c.wave_elevation == "positive up"
    assert c.quaternion == "scalar first"
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.angle_unit = "deg"  # type: ignore[misc]
```

```python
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
```

- [ ] **Step 3: Run the tests and see them fail**

Run: `pixi run test`
Expected: FAIL, `module 'hydrosandbox' has no attribute 'CONVENTIONS'`.

- [ ] **Step 4: Implement `Conventions` (frozen dataclass with the seven fields above) and `CONVENTIONS` in `conventions.py`; re-export from `__init__.py` with `__version__`**

- [ ] **Step 5: Run the tests**

Run: `pixi run test`
Expected: 2 passed.

- [ ] **Step 6: Commit**

```bash
git checkout -b stage1a-definition-mesh
git add pixi.toml pixi.lock pyproject.toml .gitignore src tests
git commit -m "Package scaffold: pixi, Python 3.14, numpy only; CONVENTIONS frozen; import boundary test"
```

---

### Task 2: Errors, declaration site, handles, flight quantities

**Files:**
- Create: `src/hydrosandbox/errors.py`, `_site.py`, `handles.py`, `flight.py`
- Test: `tests/test_errors.py`, `tests/test_handles.py`, `tests/test_flight.py`

**Interfaces:**
- Produces:
  - `class HsError(Exception)` with `kind: str`, `data: dict[str, object]`, `document() -> dict[str, object]` (`{"kind", "message", "data"}`). Kinds, each a subclass: `UnknownKeys`, `MissingKeys`, `DuplicateName`, `LooksLikeDegrees`, `UnitMismatch`, `InvalidGeometry`, `GateFailed`, `InvalidDefinition`.
  - `nearest(name: str, candidates: Iterable[str]) -> str | None` (`difflib.get_close_matches`, cutoff 0.6).
  - `caller_site() -> str`: `"path:line"` of the first frame outside the `hydrosandbox` package.
  - `Signal(part: str, name: str, unit: str | None = None)`, `Control(name: str, unit: str | None = None)`, `Quantity(name: str, size: int = 1, unit: str | None = None)`, `Frame(name: str)`, `BODY = Frame("body")`, `Handle = Signal | Control | Quantity`. All frozen. Equality ignores `unit` and `size`. `str(Signal) == "part.name"`, `str(Control) == name`, `str(Quantity) == name`. A name is not empty and has no `"."`.
  - `flight`: one read-only object with 16 `Quantity` fields; iterating it gives them in order.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_handles.py
import pytest
from hydrosandbox.handles import BODY, Control, Frame, Quantity, Signal

def test_handle_equality_ignores_unit_and_size():
    assert Signal("flap", "angle", "rad") == Signal("flap", "angle")
    assert Control("flap_cmd", "rad") == Control("flap_cmd")
    assert Quantity("nu", 6) == Quantity("nu")
    assert {Signal("a", "x"): 1}[Signal("a", "x", "rad")] == 1

def test_handle_text_and_names():
    assert str(Signal("flap", "angle")) == "flap.angle"
    assert str(Control("flap_cmd")) == "flap_cmd"
    assert str(BODY) == "body" and BODY == Frame("body")
    for bad in ("", "a.b"):
        with pytest.raises(ValueError):
            Signal(bad, "x")
```

```python
# tests/test_flight.py
import pytest
import hydrosandbox as hs

EXPECTED = [  # copied from fcs_poc_pycontrol/core/flight.py: name, size, unit
    ("position", 3, "m"), ("q", 4, None), ("nu", 6, None), ("height", 1, "m"), ("down", 1, "m"),
    ("roll", 1, "rad"), ("pitch", 1, "rad"), ("surge", 1, "m/s"), ("sway", 1, "m/s"),
    ("heave", 1, "m/s"), ("roll_rate", 1, "rad/s"), ("pitch_rate", 1, "rad/s"),
    ("yaw_rate", 1, "rad/s"), ("turn_rate", 1, "rad/s"), ("climb_rate", 1, "m/s"),
    ("speed", 1, "m/s"),
]

def test_flight_quantities_match_the_contract():
    assert [(q.name, q.size, q.unit) for q in hs.flight] == EXPECTED
    assert hs.flight.height.name == "height"

def test_flight_contract_against_pycontrol_when_installed():
    fpc = pytest.importorskip("fcs_poc_pycontrol")
    ours = {q.name: (q.size, q.unit) for q in hs.flight}
    theirs = {q.name: (q.size, q.unit) for q in fpc.flight}
    assert ours == theirs
```

```python
# tests/test_errors.py
from hydrosandbox.errors import HsError, UnknownKeys, nearest

def test_nearest_and_error_document():
    assert nearest("elevon_prot_cmd", ["elevon_port_cmd", "motor_cmd"]) == "elevon_port_cmd"
    assert nearest("zzz", ["elevon_port_cmd"]) is None
    err = UnknownKeys("command has 1 unknown key", data={"argument": "command", "unknown": ["x"]})
    assert isinstance(err, HsError) and err.kind == "UnknownKeys"
    assert err.document() == {"kind": "UnknownKeys", "message": "command has 1 unknown key",
                              "data": {"argument": "command", "unknown": ["x"]}}
```

- [ ] **Step 2: Run and see them fail**

Run: `pixi run test tests/test_handles.py tests/test_flight.py tests/test_errors.py`
Expected: FAIL, import errors.

- [ ] **Step 3: Implement the four modules; re-export `flight`, `BODY`, the handle types and the error kinds from `hydrosandbox/__init__.py`**

`HsError.__init__(self, message: str, *, data: dict[str, object] | None = None)`. `kind` is the class name. `caller_site` walks `sys._getframe` as pycontrol's `core/site.py` does.

- [ ] **Step 4: Run the tests**

Run: `pixi run test`
Expected: all pass (the pycontrol contract test is skipped when the package is absent).

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "Handles (Signal, Control, Quantity, Frame), 16 flight quantities equal to pycontrol's, error kinds with data"
```

---

### Task 3: Angle guard and airfoil

**Files:**
- Create: `src/hydrosandbox/units.py`, `src/hydrosandbox/definition/__init__.py`, `src/hydrosandbox/definition/airfoil.py`
- Test: `tests/test_units.py`, `tests/definition/test_airfoil.py`

**Interfaces:**
- Produces:
  - `angle_rad(value: float, name: str) -> float`: returns `value`; raises `LooksLikeDegrees` when `abs(value) > 1.6`, with the text `"{name}={value:g} looks like degrees ({value:g} rad = {deg:.0f} deg): give radians"` and `data={"name", "value"}`.
  - `show_angle(value: float) -> str`: `"-0.0210 rad (-1.20 deg)"` form (4 and 2 decimals).
  - `Airfoil` (frozen): `name: str`, `upper: tuple[tuple[float, float], ...]`, `lower: tuple[tuple[float, float], ...]` (each from x/c = 0 to 1, x strictly increasing). Constructors `Airfoil.naca4(code: str, n: int = 81)`, `Airfoil.from_dat(path: str | Path)`, `Airfoil.from_points(name: str, xy: ArrayLike)`. Methods `camber(x_over_c) -> NDArray`, `thickness(x_over_c) -> NDArray` (full thickness over chord), `surface(x_over_c, side: Literal["upper", "lower"]) -> NDArray`; property `thickness_ratio: float`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_units.py
import pytest
from hydrosandbox.errors import LooksLikeDegrees
from hydrosandbox.units import angle_rad, show_angle

def test_angle_guard():
    assert angle_rad(0.26, "twist_rad") == 0.26
    with pytest.raises(LooksLikeDegrees, match=r"twist_rad=5 looks like degrees \(5 rad = 286 deg\)"):
        angle_rad(5, "twist_rad")

def test_show_angle():
    assert show_angle(-0.021) == "-0.0210 rad (-1.20 deg)"
```

```python
# tests/definition/test_airfoil.py
import numpy as np, pytest
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.errors import InvalidGeometry

def test_naca_values():
    a = Airfoil.naca4("0012")
    assert abs(float(a.thickness(np.array([0.3]))[0]) - 0.12) < 4e-4
    assert np.allclose(a.camber(np.linspace(0, 1, 11)), 0.0, atol=1e-12)
    c = Airfoil.naca4("4412")
    assert abs(float(c.camber(np.array([0.4]))[0]) - 0.04) < 1e-4
    assert abs(c.thickness_ratio - 0.12) < 4e-4

def _selig(a, scale=1.0, shift=(0.0, 0.0), turn=0.0):
    pts = np.array(list(a.upper[::-1]) + list(a.lower[1:]))
    c, s = np.cos(turn), np.sin(turn)
    return (pts @ np.array([[c, s], [-s, c]])) * scale + np.array(shift)

def test_dat_forms_and_normalisation(tmp_path):
    a = Airfoil.naca4("4412")
    selig = tmp_path / "selig.dat"
    np.savetxt(selig, _selig(a), header="NACA 4412", comments="")
    led = tmp_path / "lednicer.dat"
    n = len(a.upper)
    led.write_text("NACA 4412\n%d. %d.\n\n" % (n, n)
                   + "\n".join("%.8f %.8f" % p for p in a.upper) + "\n\n"
                   + "\n".join("%.8f %.8f" % p for p in a.lower) + "\n")
    x = np.linspace(0.05, 0.95, 19)
    ref = Airfoil.from_points("ref", _selig(a))      # the same loop through the same normalisation
    for other in (Airfoil.from_dat(selig), Airfoil.from_dat(led),
                  Airfoil.from_points("moved", _selig(a, scale=0.14, shift=(0.3, -0.2), turn=0.035))):
        assert np.allclose(other.camber(x), ref.camber(x), atol=2e-5)
        assert np.allclose(other.thickness(x), ref.thickness(x), atol=2e-5)
    assert np.allclose(ref.thickness(x), a.thickness(x), atol=2e-3)   # geometric chord against the NACA x axis

def test_bad_sections_are_refused():
    a = Airfoil.naca4("0012")
    crossed = np.array(list(a.upper[::-1]) + [(x, -y + 0.2 * (0.3 < x < 0.6)) for x, y in a.upper[1:]])
    with pytest.raises(InvalidGeometry, match="point"):
        Airfoil.from_points("crossed", crossed)
```

- [ ] **Step 2: Run and see them fail**

Run: `pixi run test tests/test_units.py tests/definition/test_airfoil.py`
Expected: FAIL, import errors.

- [ ] **Step 3: Implement `units.py` and `airfoil.py`**

Normalisation of a point loop, in this order: remove repeated points; find the leading edge as the point farthest from the trailing-edge midpoint; move it to the origin; rotate so that the trailing-edge midpoint is on +x; scale the chord to 1; split into upper and lower at the leading edge; check that x increases on each surface and that upper is above lower between x = 0.01 and 0.99. A failed check raises `InvalidGeometry` with the index and the coordinates of the first bad point in `data`. `from_dat` reads Selig order (one loop from the trailing edge) and Lednicer order (two blocks after a counts line). `naca4` uses the 4-digit thickness polynomial with a closed trailing edge (last coefficient −0.1036) and cosine-spaced x, with the thickness added at right angles to the camber line. It keeps the NACA x axis as the chord line and does not go through the normalisation; a point loop does. The two chord lines differ a little on a cambered section (the farthest point from the trailing edge is not the NACA origin), which is why the test compares point loops with a point loop. `camber` and `thickness` interpolate linearly on the stored points.

- [ ] **Step 4: Run the tests**

Run: `pixi run test`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "Airfoil: NACA 4-digit, Selig and Lednicer .dat, one normalisation; degree guard above 1.6 rad"
```

---

### Task 4: Parts

**Files:**
- Create: `src/hydrosandbox/definition/parts.py`
- Test: `tests/definition/test_parts.py`

**Interfaces:**
- Consumes: `Signal`, `Control`, `Frame`, `BODY`, `caller_site`, `angle_rad`, `Airfoil`, error kinds.
- Produces (all frozen dataclasses; each has `name: str` first and `declared_at: str = field(default_factory=caller_site, compare=False, repr=False)` last):
  - `Servo(name, time_constant_s: float, limits_rad: tuple[float, float])` with properties `angle -> Signal(name, "angle", "rad")`, `rate -> Signal(name, "rate", "rad/s")`, `command -> Control(f"{name}_cmd", "rad")`.
  - `Shaft(name, time_constant_s: float, limits_revps: tuple[float, float])` with `speed -> Signal(name, "speed", "rev/s")`, `command -> Control(f"{name}_cmd", "rev/s")`.
  - `Section(le_m: Vec3, chord_m: float, airfoil: Airfoil, twist_rad: float = 0.0)` (no name).
  - `Flap(angle: Signal, hinge_x_over_c: float, eta_from: float = 0.0, eta_to: float = 1.0)` (no name; `eta` is the fraction of the span length along the sections).
  - `Foil(name, sections: tuple[Section, ...], flaps: tuple[Flap, ...] = (), frame: Frame = BODY)`.
  - `Strut(name, sections: tuple[Section, ...], frame: Frame = BODY)`.
  - `Pod(name, nose_m: Vec3, stations: tuple[tuple[float, float], ...], frame: Frame = BODY)`; a station is `(x_from_nose_m, radius_m)`, the axis is −x of the frame.
  - `Propeller(name, shaft_speed: Signal, diameter_m: float, position_m: Vec3, axis: Vec3 = (1.0, 0.0, 0.0), frame: Frame = BODY)`.
  - `RigidBody(name, mass_kg: float, cg_m: Vec3, inertia_cg_kgm2: Mat3)`.
  - `PointMass(name, mass_kg: float, position_m: Vec3, frame: Frame = BODY)`.
  - `HeightRadar(name, position_m: Vec3, boresight: Vec3 = (0.0, 0.0, 1.0), frame: Frame = BODY)`.
  - `Vec3 = tuple[float, float, float]`, `Mat3 = tuple[Vec3, Vec3, Vec3]`, `LiftingPart = Foil | Strut`, `Part = Servo | Shaft | Foil | Strut | Pod | Propeller | RigidBody | PointMass | HeightRadar`.
- Section order rule (used by Task 8): the span direction `s` goes from the first section to the last. The chord direction `c` goes from leading to trailing edge. The upper side of the section is `c × s`. List a foil from port to starboard to have its upper side up.

- [ ] **Step 1: Write the failing tests**

```python
# tests/definition/test_parts.py
import pytest
import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition, LooksLikeDegrees, UnitMismatch

AF = hs.Airfoil.naca4("0012")
S0 = hs.Section((0.0, -0.4, 0.45), 0.10, AF)
S1 = hs.Section((0.0, 0.4, 0.45), 0.10, AF)

def test_handles_come_from_parts():
    servo = hs.Servo("flap_port", time_constant_s=0.05, limits_rad=(-0.35, 0.35))
    assert str(servo.angle) == "flap_port.angle" and servo.angle.unit == "rad"
    assert str(servo.command) == "flap_port_cmd" and servo.command.unit == "rad"
    motor = hs.Shaft("motor", time_constant_s=0.1, limits_revps=(0.0, 100.0))
    assert str(motor.speed) == "motor.speed" and motor.speed.unit == "rev/s"

def test_declared_at_names_this_file():
    assert hs.Servo("a", time_constant_s=0.05, limits_rad=(-0.1, 0.1)).declared_at.split(":")[0].endswith("test_parts.py")

def test_degree_value_in_a_radian_field_is_refused():
    with pytest.raises(LooksLikeDegrees, match="twist_rad=5 looks like degrees"):
        hs.Section((0.0, 0.0, 0.0), 0.1, AF, twist_rad=5)
    with pytest.raises(LooksLikeDegrees, match="limits_rad"):
        hs.Servo("a", time_constant_s=0.05, limits_rad=(-20, 20))

def test_wiring_checks_the_unit():
    motor = hs.Shaft("motor", time_constant_s=0.1, limits_revps=(0.0, 100.0))
    with pytest.raises(UnitMismatch, match="motor.speed in rev/s, and expects rad"):
        hs.Flap(motor.speed, hinge_x_over_c=0.75)

@pytest.mark.parametrize("build", [
    lambda: hs.Foil("f", sections=(S0,)),
    lambda: hs.Section((0, 0, 0), -0.1, AF),
    lambda: hs.Flap(hs.Servo("s", time_constant_s=0.05, limits_rad=(-0.1, 0.1)).angle, hinge_x_over_c=1.2),
    lambda: hs.Servo("s", time_constant_s=0.0, limits_rad=(-0.1, 0.1)),
    lambda: hs.Servo("s", time_constant_s=0.05, limits_rad=(0.1, -0.1)),
    lambda: hs.RigidBody("b", mass_kg=-1.0, cg_m=(0, 0, 0), inertia_cg_kgm2=((1, 0, 0), (0, 1, 0), (0, 0, 1))),
    lambda: hs.RigidBody("b", mass_kg=70.0, cg_m=(0, 0, 0), inertia_cg_kgm2=((1, 2, 0), (0, 1, 0), (0, 0, 1))),
    lambda: hs.Foil("a.b", sections=(S0, S1)),
])
def test_invalid_parts_are_refused(build):
    with pytest.raises((InvalidDefinition, ValueError)):
        build()
```

- [ ] **Step 2: Run and see them fail**

Run: `pixi run test tests/definition/test_parts.py`
Expected: FAIL, `module 'hydrosandbox' has no attribute 'Servo'`.

- [ ] **Step 3: Implement `parts.py` with the checks in `__post_init__`; re-export every part type and `Airfoil` from `hydrosandbox/__init__.py`**

Checks: name rule; at least 2 sections; chord > 0; `angle_rad` on `twist_rad` and on each of `limits_rad`; `0 < hinge_x_over_c < 1`; `0 <= eta_from < eta_to <= 1`; time constants > 0; limits in order; mass > 0; inertia symmetric and positive definite; `Flap.angle.unit == "rad"` and `Propeller.shaft_speed.unit == "rev/s"`, else `UnitMismatch` with the text `"{reader} reads {signal} in {given}, and expects {expected}"`.

- [ ] **Step 4: Run the tests**

Run: `pixi run test`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "Parts as frozen records: 9 part types, handles from parts, unit check at wiring, declaration site"
```

---

### Task 5: Frame tree

**Files:**
- Create: `src/hydrosandbox/definition/frames.py`
- Test: `tests/definition/test_frames.py`

**Interfaces:**
- Consumes: `Frame`, `BODY`, `Signal`, `angle_rad`, error kinds.
- Produces:
  - `Pose` (frozen): `rotation: NDArray` (3, 3), `position_m: NDArray` (3,); `Pose.identity()`, `compose(other: Pose) -> Pose`, `apply(points: ArrayLike) -> NDArray`, `inverse() -> Pose`. A pose maps coordinates of a frame to coordinates of its parent (or of the body).
  - `FrameTree`: `fixed(name: str, *, parent: Frame = BODY, at_m: Vec3, rotation: Mat3 | None = None) -> Frame`; `revolute(name: str, *, parent: Frame = BODY, at_m: Vec3, axis: Vec3, angle: Signal) -> Frame`; `frames() -> tuple[Frame, ...]` (BODY first, parents before children); `parent(frame: Frame) -> Frame | None`; `joint_signals() -> tuple[Signal, ...]`; `pose(frame: Frame, angles: Mapping[Signal, float] | None = None) -> Pose` (body from frame; a missing angle is 0 when `angles` is `None`, and a `MissingKeys` error when a mapping is given without it); `freeze() -> None`; `frozen: bool`; `__str__` prints the tree.

- [ ] **Step 1: Write the failing tests**

```python
# tests/definition/test_frames.py
import numpy as np, pytest
import hydrosandbox as hs
from hydrosandbox.errors import DuplicateName, InvalidDefinition, MissingKeys, UnknownKeys

RAKE = hs.Servo("rake", time_constant_s=0.05, limits_rad=(-0.26, 0.26))
YAW = hs.Servo("yaw", time_constant_s=0.05, limits_rad=(-0.35, 0.35))

def test_revolute_joint_follows_the_right_hand_rule():
    tree = hs.FrameTree()
    aft = tree.revolute("aft_rake", at_m=(-0.83, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=RAKE.angle)
    point_in_frame = np.array([-0.02, 0.0, 0.45])       # the body point (-0.85, 0, 0.45) at zero angle
    assert np.allclose(tree.pose(aft).apply(point_in_frame), [-0.85, 0.0, 0.45])
    moved = tree.pose(aft, {RAKE.angle: 0.1}).apply(point_in_frame)
    assert np.allclose(moved, [-0.8049751, 0.0, 0.4497486], atol=1e-7)

def test_chained_joints_and_order():
    tree = hs.FrameTree()
    rake = tree.revolute("aft_rake", at_m=(-0.83, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=RAKE.angle)
    yaw = tree.revolute("aft_yaw", parent=rake, at_m=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), angle=YAW.angle)
    assert tree.frames() == (hs.BODY, rake, yaw)
    assert tree.parent(yaw) == rake and tree.joint_signals() == (RAKE.angle, YAW.angle)
    both = tree.pose(yaw, {RAKE.angle: 0.1, YAW.angle: 0.2})
    by_hand = tree.pose(rake, {RAKE.angle: 0.1}).compose(
        hs.Pose(np.array([[np.cos(0.2), -np.sin(0.2), 0], [np.sin(0.2), np.cos(0.2), 0], [0, 0, 1]]), np.zeros(3)))
    assert np.allclose(both.rotation, by_hand.rotation) and np.allclose(both.position_m, by_hand.position_m)
    with pytest.raises(MissingKeys, match="yaw.angle"):
        tree.pose(yaw, {RAKE.angle: 0.1})

def test_tree_errors_and_print():
    tree = hs.FrameTree()
    tree.fixed("mast_top", at_m=(0.2, 0.0, -0.9))
    with pytest.raises(DuplicateName, match="mast_top"):
        tree.fixed("mast_top", at_m=(0.0, 0.0, 0.0))
    with pytest.raises(UnknownKeys, match="nowhere"):
        tree.fixed("x", parent=hs.Frame("nowhere"), at_m=(0.0, 0.0, 0.0))
    tree.freeze()
    with pytest.raises(InvalidDefinition, match="frozen"):
        tree.fixed("late", at_m=(0.0, 0.0, 0.0))
    assert "mast_top" in str(tree) and str(tree).splitlines()[0].startswith("body")
```

- [ ] **Step 2: Run and see them fail**

Run: `pixi run test tests/definition/test_frames.py`
Expected: FAIL, `module 'hydrosandbox' has no attribute 'FrameTree'`.

- [ ] **Step 3: Implement `frames.py`; re-export `FrameTree` and `Pose`**

A revolute joint rotates by Rodrigues' formula about its unit axis, placed at `at_m` in the parent. `pose(frame)` composes from the body down to the frame. The joint axis is normalised at declaration; a zero axis raises `InvalidDefinition`. The signal of a revolute joint must have the unit `rad`.

- [ ] **Step 4: Run the tests**

Run: `pixi run test`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "Frame tree: fixed and revolute joints keyed by handles, forward kinematics, right-hand rule test"
```

---

### Task 6: Vessel

**Files:**
- Create: `src/hydrosandbox/definition/vessel.py`, `tests/helpers.py`
- Test: `tests/definition/test_vessel.py`

**Interfaces:**
- Consumes: parts, `FrameTree`, handles, error kinds, `nearest`.
- Produces: `class Vessel(Generic[P])` with `P` bound to `tuple[Any, ...]`:
  - `Vessel(name: str, parts: P, *, frames: FrameTree | None = None)`; attributes `name: str`, `parts: P`, `frames: FrameTree` (frozen by the vessel).
  - `part_names() -> tuple[str, ...]`, `fields() -> tuple[str, ...]` (the NamedTuple field names), `controls() -> tuple[Control, ...]`, `signals() -> tuple[Signal, ...]`, `lifting_parts() -> tuple[LiftingPart, ...]`, `rigid_body() -> RigidBody`, `part(name: str) -> Part`.
  - `resolve(text: str) -> Handle`: the one string door. It accepts `"flap_port_cmd"`, `"flap_port.angle"` and a flight quantity name.

- [ ] **Step 1: Write the failing tests**

```python
# tests/helpers.py  (shared by later tests; `tests` is on the pytest path)
from typing import NamedTuple
import hydrosandbox as hs

AF = hs.Airfoil.naca4("0012")
SEC = (hs.Section((0.0, -0.4, 0.45), 0.10, AF), hs.Section((0.0, 0.4, 0.45), 0.10, AF))
BODY_PART = hs.RigidBody("body", mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                         inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
SERVO = hs.Servo("flap", time_constant_s=0.05, limits_rad=(-0.35, 0.35))

class Small(NamedTuple):
    body: hs.RigidBody
    foil: hs.Foil
    flap: hs.Servo

def small(foil=None, servo=SERVO, frames=None):
    foil = foil or hs.Foil("foil", sections=SEC, flaps=(hs.Flap(servo.angle, hinge_x_over_c=0.75),))
    return hs.Vessel("small", Small(BODY_PART, foil, servo), frames=frames)
```

```python
# tests/definition/test_vessel.py
import pytest
import hydrosandbox as hs
from helpers import BODY_PART, SEC, SERVO, Small, small
from hydrosandbox.errors import DuplicateName, InvalidDefinition, UnknownKeys

def test_vessel_lists_its_handles_and_resolves_text():
    v = small()
    assert v.fields() == ("body", "foil", "flap") and v.part_names() == ("body", "foil", "flap")
    assert v.controls() == (SERVO.command,) and SERVO.angle in v.signals()
    assert v.resolve("flap_cmd") == SERVO.command and v.resolve("flap.angle") == SERVO.angle
    assert v.resolve("height") == hs.flight.height
    with pytest.raises(UnknownKeys, match=r"flap_cdm; did you mean flap_cmd\?"):
        v.resolve("flap_cdm")
    assert v.frames.frozen

def test_all_wiring_faults_come_in_one_error():
    other = hs.Servo("ghost", time_constant_s=0.05, limits_rad=(-0.1, 0.1))
    foil = hs.Foil("foil", sections=SEC, flaps=(hs.Flap(other.angle, hinge_x_over_c=0.75),),
                   frame=hs.Frame("nowhere"))
    with pytest.raises(UnknownKeys) as caught:
        small(foil=foil)
    text = str(caught.value)
    assert "ghost.angle" in text and "nowhere" in text and "test_vessel.py" in text   # the foil was declared here
    assert len(caught.value.data["unknown"]) == 2      # type: ignore[arg-type]

def test_duplicate_names_and_missing_body():
    twin = hs.Servo("foil", time_constant_s=0.05, limits_rad=(-0.1, 0.1))
    with pytest.raises(DuplicateName, match="2 parts claim the part name 'foil'"):
        hs.Vessel("v", Small(BODY_PART, hs.Foil("foil", sections=SEC), twin))
    class NoBody(NamedTuple):
        foil: hs.Foil
    with pytest.raises(InvalidDefinition, match="one RigidBody"):
        hs.Vessel("v", NoBody(hs.Foil("foil", sections=SEC)))
    with pytest.raises(TypeError, match="NamedTuple"):
        hs.Vessel("v", (BODY_PART,))     # type: ignore[arg-type]

def test_overlapping_flaps_are_refused():
    a = hs.Flap(SERVO.angle, hinge_x_over_c=0.75, eta_from=0.0, eta_to=0.6)
    b = hs.Flap(SERVO.angle, hinge_x_over_c=0.75, eta_from=0.5, eta_to=1.0)
    with pytest.raises(InvalidDefinition, match="overlap"):
        small(foil=hs.Foil("foil", sections=SEC, flaps=(a, b)))
```

- [ ] **Step 2: Run and see them fail**

Run: `pixi run test tests/definition/test_vessel.py`
Expected: FAIL, `module 'hydrosandbox' has no attribute 'Vessel'`.

- [ ] **Step 3: Implement `vessel.py`; re-export `Vessel`**

The constructor collects every wiring fault before it raises: each signal read by a `Flap`, a `Propeller` or a revolute joint that no part of the vessel produces, and each `part.frame` that is not in the tree. One `UnknownKeys` error lists them, each line as `"{key}; did you mean {nearest}? (declared at {site})"` when a near name exists. `data["unknown"]` is the list of offenders. Flaps of one foil must share one `hinge_x_over_c` and must not overlap in `eta`.

- [ ] **Step 4: Run the tests**

Run: `pixi run test`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "Vessel: NamedTuple of parts, all wiring faults in one error, one string door (resolve)"
```

---

### Task 7: Reference boat and example

**Files:**
- Create: `src/hydrosandbox/definition/reference.py`, `examples/reference_boat.py`, `examples/__init__.py`
- Test: `tests/definition/test_reference.py`

**Interfaces:**
- Produces: `class ReferenceParts(NamedTuple)` with fields `body: RigidBody`, `front_foil: Foil`, `front_strut: Strut`, `elevator: Foil`, `rudder: Strut`, `flap_port: Servo`, `flap_stbd: Servo`, `rake: Servo`, `yaw: Servo`, `motor: Shaft`, `prop: Propeller`; `reference_boat() -> Vessel[ReferenceParts]`. Both re-exported from `hydrosandbox`.

Values (the synthetic 70 kg T-foil boat of `fcs-sandbox2/packages/fcs-sim/src/fcs_sim/reference_vessel.py`, not a real craft):

| Part | Values |
|---|---|
| `body` | 70.0 kg, CG (0, 0, 0), inertia diag (20, 35, 35) kg·m² |
| `front_foil` | NACA 4412; sections port tip LE (−0.05, −0.40, 0.45) chord 0.10; root LE (0, 0, 0.45) chord 0.14; starboard tip LE (−0.05, 0.40, 0.45) chord 0.10; flaps: `flap_port.angle` eta 0 to 0.5, `flap_stbd.angle` eta 0.5 to 1, hinge at 0.75 |
| `front_strut` | NACA 0012, chord 0.10; LE (−0.01, 0, 0) to (−0.01, 0, 0.45) |
| `elevator` | NACA 0012, chord 0.08; three sections: LE (−0.85, −0.22, 0.45), (−0.85, 0, 0.45), (−0.85, 0.22, 0.45); the middle one is there because the rudder foot stands on it; frame `aft_yaw` |
| `rudder` | NACA 0012, chord 0.08; LE (−0.85, 0, 0) to (−0.85, 0, 0.45); frame `aft_yaw` |
| `flap_port`, `flap_stbd` | time constant 0.05 s, limits ±0.35 rad |
| `rake` | 0.05 s, ±0.26 rad; `yaw`: 0.05 s, ±0.35 rad |
| `motor` | 0.1 s, 0 to 100 rev/s; `prop`: diameter 0.1 m at (0, 0, 0), reads `motor.speed` |
| frames | `aft_rake`: revolute at (−0.83, 0, 0) about (0, 1, 0), angle `rake.angle`; `aft_yaw`: child of `aft_rake` at (0, 0, 0) about (0, 0, 1), angle `yaw.angle` |

Section coordinates of the elevator and the rudder are given in body axes at zero joint angles; the mesh layer keeps them so.

- [ ] **Step 1: Write the failing test**

```python
# tests/definition/test_reference.py
import hydrosandbox as hs

def test_reference_boat():
    v = hs.reference_boat()
    p = v.parts
    assert v.name == "reference" and p.body.mass_kg == 70.0
    assert {str(c) for c in v.controls()} == {"flap_port_cmd", "flap_stbd_cmd", "rake_cmd", "yaw_cmd", "motor_cmd"}
    assert [part.name for part in v.lifting_parts()] == ["front_foil", "front_strut", "elevator", "rudder"]
    assert p.elevator.frame == hs.Frame("aft_yaw") and v.frames.parent(hs.Frame("aft_yaw")) == hs.Frame("aft_rake")
    assert p.front_foil.flaps[0].angle == p.flap_port.angle and p.front_foil.flaps[0].eta_to == 0.5
```

- [ ] **Step 2: Run and see it fail**

Run: `pixi run test tests/definition/test_reference.py`
Expected: FAIL, `module 'hydrosandbox' has no attribute 'reference_boat'`.

- [ ] **Step 3: Implement `reference.py`. Write `examples/reference_boat.py`: it builds the boat and prints the vessel name, the part names, the controls and `str(vessel.frames)`**

- [ ] **Step 4: Run the test and the example**

Run: `pixi run test && pixi run python examples/reference_boat.py`
Expected: tests pass; the example prints 11 part names, 5 controls and a tree with `aft_rake` and `aft_yaw`.

- [ ] **Step 5: Commit**

```bash
git add src tests examples
git commit -m "Reference boat: 70 kg T-foil, 4 lifting parts, 5 controls, aft pair on a rake and yaw chain"
```

---

### Task 8: Mesh plan and lattice

**Files:**
- Create: `src/hydrosandbox/mesh/__init__.py`, `src/hydrosandbox/mesh/plan.py`, `src/hydrosandbox/mesh/lattice.py`
- Test: `tests/mesh/test_plan.py`, `tests/mesh/test_lattice.py`

**Interfaces:**
- Consumes: `Vessel`, `Foil`, `Strut`, `Airfoil`.
- Produces:
  - `PartPlan(chordwise: int, max_ring_aspect: float = 4.0, tip_cosine: bool = True)` (frozen).
  - `MeshPlan` (frozen): `dt_s: float`, `reference_speed_ms: float`, `speed_range_ms: tuple[float, float]`, `step_ratio_limits: tuple[float, float] = (0.5, 2.0)`; `MeshPlan.for_vessel(vessel, *, dt_s: float, reference_speed_ms: float, speed_range_ms: tuple[float, float]) -> MeshPlan`; `of(part: LiftingPart) -> PartPlan`; `with_(part: LiftingPart, **changes: Any) -> MeshPlan` (a copy); `part_plans() -> Mapping[str, PartPlan]`; `__str__` prints one row per part.
  - Chordwise rule of `for_vessel`: `chordwise = min(12, max(2, round(mean_chord_m / (reference_speed_ms * dt_s))))` (`walree1999` §5.2: the time step is tied to the chordwise panel).
  - `Lattice` (frozen): `part: str`; `nodes: NDArray` (n_span + 1, n_chord + 1, 3), panel corners on the mean surface, body axes at zero joint angles; `ring_nodes: NDArray`, same shape, each node moved aft by a quarter of its local panel chord; `collocation: NDArray` (n_span, n_chord, 3), the centre of the three-quarter chord line of each panel; `normals: NDArray` (n_span, n_chord, 3), unit, toward the upper side; `flap: NDArray` of int (n_span, n_chord), −1 or the index of the flap in `part.flaps`; `eta: NDArray` (n_span + 1,); `x_over_c: NDArray` (n_chord + 1,). The ring and collocation placement is `katz1991` §12.3.
  - `lattice(part: LiftingPart, plan: PartPlan) -> Lattice`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/mesh/test_plan.py
import hydrosandbox as hs

def test_plan_ties_the_chordwise_count_to_the_time_step():
    v = hs.reference_boat(); p = v.parts
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert plan.of(p.front_foil).chordwise == 4      # mean chord 0.12 m over 0.03 m per step
    assert plan.of(p.front_strut).chordwise == 3     # 0.10 / 0.03
    assert plan.of(p.elevator).chordwise == 3 and plan.of(p.rudder).chordwise == 3
    finer = plan.with_(p.front_foil, chordwise=6)
    assert finer.of(p.front_foil).chordwise == 6 and plan.of(p.front_foil).chordwise == 4
    assert "front_foil" in str(plan) and "chordwise" in str(plan)
```

```python
# tests/mesh/test_lattice.py
import numpy as np, pytest
import hydrosandbox as hs
from hydrosandbox.mesh.lattice import lattice

V = hs.reference_boat(); P = V.parts

@pytest.mark.parametrize("n", range(2, 9))
def test_the_hinge_is_always_on_a_ring_edge(n):
    lat = lattice(P.front_foil, hs.PartPlan(chordwise=n))
    assert np.isclose(lat.x_over_c, 0.75).any() and lat.x_over_c[0] == 0.0 and lat.x_over_c[-1] == 1.0
    assert lat.nodes.shape == (len(lat.eta), n + 1, 3)

def test_flap_rings_and_span_breaks():
    lat = lattice(P.front_foil, hs.PartPlan(chordwise=4))
    assert np.isclose(lat.eta, 0.5).any()                       # root station and flap ends
    mid = 0.5 * (lat.eta[:-1] + lat.eta[1:])
    aft = 0.5 * (lat.x_over_c[:-1] + lat.x_over_c[1:]) > 0.75
    assert (lat.flap[mid < 0.5][:, aft] == 0).all() and (lat.flap[mid > 0.5][:, aft] == 1).all()
    assert (lat.flap[:, ~aft] == -1).all()

def test_rings_and_collocation_points_follow_the_quarter_and_three_quarter_rule():
    lat = lattice(P.front_strut, hs.PartPlan(chordwise=4, tip_cosine=False))   # chord 0.10, LE at x = -0.01
    panel = 0.10 / 4
    assert np.allclose(lat.nodes[0, :, 0], -0.01 - panel * np.arange(5))
    assert np.allclose(lat.ring_nodes[0, :, 0], lat.nodes[0, :, 0] - 0.25 * panel)
    assert np.allclose(lat.collocation[0, :, 0], -0.01 - panel * (np.arange(4) + 0.75))
    assert np.allclose(np.linalg.norm(lat.normals, axis=-1), 1.0)

def test_normals_point_to_the_upper_side_and_nodes_are_on_the_camber_line():
    lat = lattice(P.front_foil, hs.PartPlan(chordwise=4))
    assert (lat.normals[..., 2] < 0).all()                      # up is -z
    root = int(np.argmin(np.abs(lat.eta - 0.5)))
    camber = P.front_foil.sections[1].airfoil.camber(lat.x_over_c) * 0.14
    assert np.allclose(lat.nodes[root, :, 2], 0.45 - camber, atol=1e-9)

def test_ring_aspect_is_limited_and_tips_are_refined():
    lat = lattice(P.elevator, hs.PartPlan(chordwise=3, max_ring_aspect=2.0))
    widths = np.diff(lat.eta) * 0.44
    assert widths.max() <= 2.0 * (0.08 / 3) + 1e-12
    assert widths[0] < widths[len(widths) // 2]                 # half-cosine toward the free tip
```

- [ ] **Step 2: Run and see them fail**

Run: `pixi run test tests/mesh`
Expected: FAIL, `module 'hydrosandbox' has no attribute 'MeshPlan'`.

- [ ] **Step 3: Implement `plan.py` and `lattice.py`; re-export `MeshPlan` and `PartPlan`**

Lattice rules:
- Chordwise edges. With no flap: uniform. With flaps: `n_fore = max(1, min(N - 1, round(N * hinge)))` uniform edges from 0 to the hinge, and `N - n_fore` uniform edges from the hinge to 1.
- Spanwise break points: the section stations and the flap ends, in `eta`. With `tip_cosine`, a segment that ends at a free tip (the first and the last station) has half-cosine spacing, fine toward the tip; a segment with a free tip at each end has full cosine spacing. The ring count of a segment is the smallest count, at least 1, for which its widest ring is not wider than `max_ring_aspect` times the mean ring chord of the part.
- A node at `(eta, x_over_c)`: interpolate the leading edge, the chord and the twist linearly between the two stations; the airfoil camber is taken from the nearer station. Directions: `s` from the first to the last station; `c` from leading to trailing edge, which is −x of the body rotated by the twist about `s`; upper side `u = c × s`. Node = LE + chord · (x_over_c · c + camber(x_over_c) · u).
- Normal of a panel: the unit cross product of its two diagonals, with the sign that gives a positive dot product with `u`.

- [ ] **Step 4: Run the tests**

Run: `pixi run test`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "Mesh plan (chordwise count from c/(U dt)) and vortex lattice: hinge on an edge, quarter and three-quarter rule"
```

---

### Task 9: Surface loft, gates, `hs.mesh`

**Files:**
- Create: `src/hydrosandbox/mesh/loft.py`, `src/hydrosandbox/mesh/gates.py`, `src/hydrosandbox/mesh/mesh.py`
- Test: `tests/mesh/test_loft.py`, `tests/mesh/test_gates.py`

**Interfaces:**
- Consumes: `lattice`, `Lattice`, `MeshPlan`, `Vessel`, parts.
- Produces:
  - `Loft` (frozen): `part: str`, `points: NDArray` (n, 3), `quads: NDArray` of int (m, 4), `tris: NDArray` of int (k, 3); `volume_m3() -> float` (signed, by the divergence theorem); `min_thickness_m() -> float`.
  - `loft(part: Foil | Strut | Pod, *, around: int = 40) -> Loft`: a closed surface. A lifting part is closed at each tip by quads between the upper and the lower surface points. A pod is a body of revolution with a point at the nose and at the tail (triangles there).
  - `GateResult(name: str, part: str, passed: bool, value: float, limit: str, message: str)`, `GateReport(results: tuple[GateResult, ...])` with `passed: bool`, `failed() -> tuple[GateResult, ...]`, `table() -> str`, `document() -> dict[str, Any]`.
  - `Mesh` (frozen): `plan: MeshPlan`, `lattices: Mapping[str, Lattice]`, `lofts: Mapping[str, Loft]`, `report: GateReport`; `of(part: LiftingPart) -> Lattice`; `loft_of(part: Foil | Strut | Pod) -> Loft`.
  - `mesh(vessel: Vessel[Any], plan: MeshPlan) -> Mesh`: raises `GateFailed` when a gate fails; `data` holds `report.document()`.
  - `mesh_unchecked(vessel: Vessel[Any], plan: MeshPlan) -> Mesh`: the same without the raise.

Gates and limits:

| Gate | Passes when |
|---|---|
| `loft_volume_positive` | `volume_m3() > 0` |
| `loft_min_thickness` | `min_thickness_m() > 1e-4 × mean chord` (lifting parts) |
| `chordwise_min` | chordwise count ≥ 2 |
| `ring_aspect` | largest ring width over ring chord ≤ `max_ring_aspect` × 1.01 |
| `ring_min_width` | the narrowest ring of a part is not narrower than 0.1 × the mean ring chord of the part; the message names the two break points that are too close |
| `junction_clearance` | no collocation point of a part is closer than 0.05 × its ring chord to a ring edge of a different part; the message names the two parts and the distance |
| `normals` | each normal is unit within 1e-9 and has a positive dot product with its neighbours |
| `step_ratio` | `U × dt_s / mean_trailing_ring_chord_m` is inside `step_ratio_limits` (ends included) at the two ends of `speed_range_ms`; the mean is over the span |

The limits of `step_ratio` (0.5 to 2.0), `ring_min_width` (0.1) and `junction_clearance` (0.05) are first settings of a mesh guard, not physics. Stage 2 measures the error over the speed range and sets the first one. A gate never moves a break point or merges two rings; it fails and says what is wrong.

A part whose end stands on a different part needs a break point of that part at the foot. The reference boat has one under the front strut (the root section of the front foil) and one under the rudder (the middle section of the elevator).

- [ ] **Step 1: Write the failing tests**

```python
# tests/mesh/test_loft.py
import numpy as np
import hydrosandbox as hs
from hydrosandbox.mesh.loft import loft

P = hs.reference_boat().parts

def test_strut_loft_is_closed_and_has_the_section_volume():
    L = loft(P.front_strut, around=80)
    area = 0.6851 * 0.12 * 0.10 ** 2            # NACA 4-digit section area, 0.685 t c^2 (closed TE: a little less)
    assert 0.9 * area * 0.45 < L.volume_m3() < 1.02 * area * 0.45
    assert abs(L.min_thickness_m()) < 0.012 and L.min_thickness_m() > 0.0
    edges = {}
    for face in list(L.quads) + list(L.tris):
        for a, b in zip(face, np.roll(face, -1)):
            if a != b:
                edges[(min(a, b), max(a, b))] = edges.get((min(a, b), max(a, b)), 0) + 1
    assert set(edges.values()) == {2}           # watertight: each edge is shared by two faces

def test_pod_loft_volume():
    pod = hs.Pod("pod", nose_m=(0.1, 0.0, 0.45), stations=((0.0, 0.0), (0.05, 0.02), (0.30, 0.02), (0.35, 0.0)))
    exact = np.pi * 0.02 ** 2 * (0.25 + 2 * 0.05 / 3)
    assert abs(loft(pod, around=64).volume_m3() - exact) / exact < 0.01
```

```python
# tests/mesh/test_gates.py
import numpy as np, pytest
import hydrosandbox as hs
from helpers import BODY_PART, SERVO, Small
from hydrosandbox.errors import GateFailed

PLAN = dict(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))

def test_reference_boat_passes_all_gates():
    v = hs.reference_boat()
    m = hs.mesh(v, hs.MeshPlan.for_vessel(v, **PLAN))
    assert m.report.passed and set(m.lattices) == {"front_foil", "front_strut", "elevator", "rudder"}
    assert m.of(v.parts.front_foil).x_over_c.size == 5
    assert "step_ratio" in m.report.table()

def test_a_part_with_almost_no_thickness_fails_its_gate():
    x = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, 41)))          # 1 to 0
    y = 2.0e-6 * x * (1.0 - x)                                      # a film: 5e-7 of the chord thick
    loop = np.concatenate([np.stack([x, y], 1), np.stack([x[::-1][1:], -y[::-1][1:]], 1)])
    film = hs.Airfoil.from_points("film", loop)                     # a valid section, but far too thin
    sec = (hs.Section((0.0, -0.4, 0.45), 0.10, film), hs.Section((0.0, 0.4, 0.45), 0.10, film))
    v = hs.Vessel("thin", Small(BODY_PART, hs.Foil("foil", sections=sec), SERVO))
    with pytest.raises(GateFailed, match="loft_min_thickness.*foil") as caught:
        hs.mesh(v, hs.MeshPlan.for_vessel(v, **PLAN))
    assert caught.value.data["passed"] is False

def test_a_sliver_strip_fails_its_gate():
    servo = hs.Servo("flap", time_constant_s=0.05, limits_rad=(-0.35, 0.35))
    af = hs.Airfoil.naca4("0012")
    sec = (hs.Section((0.0, -0.4, 0.45), 0.10, af), hs.Section((0.0, 0.0, 0.45), 0.10, af),
           hs.Section((0.0, 0.4, 0.45), 0.10, af))
    flap = hs.Flap(servo.angle, hinge_x_over_c=0.75, eta_from=0.0, eta_to=0.501)   # ends 0.8 mm past the root station
    v = hs.Vessel("sliver", Small(BODY_PART, hs.Foil("foil", sections=sec, flaps=(flap,)), servo))
    report = hs.mesh_unchecked(v, hs.MeshPlan.for_vessel(v, **PLAN)).report
    bad = [g for g in report.failed() if g.name == "ring_min_width"]
    assert bad and bad[0].part == "foil" and "0.5" in bad[0].message and "0.501" in bad[0].message

def test_a_foot_with_no_break_point_under_it_fails_the_junction_gate():
    from typing import NamedTuple
    af = hs.Airfoil.naca4("0012")
    class Tee(NamedTuple):
        body: hs.RigidBody
        elevator: hs.Foil
        rudder: hs.Strut
    elevator = hs.Foil("elevator", sections=(hs.Section((-0.85, -0.22, 0.45), 0.08, af),
                                             hs.Section((-0.85, 0.22, 0.45), 0.08, af)))
    rudder = hs.Strut("rudder", sections=(hs.Section((-0.85, 0.0, 0.0), 0.08, af),
                                          hs.Section((-0.85, 0.0, 0.45), 0.08, af)))
    v = hs.Vessel("tee", Tee(BODY_PART, elevator, rudder))
    plan = hs.MeshPlan.for_vessel(v, **PLAN)
    lat = hs.mesh_unchecked(v, plan).of(elevator)
    assert (lat.nodes.shape[0] - 1) % 2 == 1          # an odd ring count: a control point at y = 0, under the rudder
    failed = {(g.name, g.part) for g in hs.mesh_unchecked(v, plan).report.failed()}
    assert ("junction_clearance", "elevator") in failed

def test_a_time_step_too_long_for_the_chord_fails_the_step_ratio_gate():
    v = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.02, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    report = hs.mesh_unchecked(v, plan).report
    failed = {(g.name, g.part) for g in report.failed()}
    assert ("step_ratio", "elevator") in failed and not report.passed
    with pytest.raises(GateFailed, match="step_ratio"):
        hs.mesh(v, plan)
```

- [ ] **Step 2: Run and see them fail**

Run: `pixi run test tests/mesh/test_loft.py tests/mesh/test_gates.py`
Expected: FAIL, import errors.

- [ ] **Step 3: Implement `loft.py`, `gates.py`, `mesh.py`; re-export `mesh`, `mesh_unchecked`, `Mesh`**

Loft of a lifting part: at each spanwise station of the part's lattice `eta`, one closed loop of `around` points from the section (upper surface from trailing to leading edge, then lower surface back, cosine spacing in x); quads between loops; tip quads between the upper and the lower point of the same x. Orient the faces so that the volume is positive when the section has a positive thickness; do not flip faces to make a negative volume positive. `min_thickness_m` is the smallest distance between the upper and the lower point over x from 0.05 to 0.9.

- [ ] **Step 4: Run the tests**

Run: `pixi run test`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "Surface loft, 8 build gates, hs.mesh: thin part, sliver strip, foot with no break point and long time step fail by name"
```

---

### Task 10: ParaView export

**Files:**
- Create: `src/hydrosandbox/export/__init__.py`, `src/hydrosandbox/export/vtk.py`, `src/hydrosandbox/export/paraview.py`, `src/hydrosandbox/export/pictures.py`
- Test: `tests/export/test_vtk.py`, `tests/export/test_paraview.py`, `tests/export/test_pictures.py`

**Interfaces:**
- Consumes: `Mesh`, `Lattice`, `Loft`.
- Produces:
  - `to_display(points: ArrayLike) -> NDArray`: body axes to display axes, `(x, y, z) -> (x, -y, -z)` (z up). This is the only place where the axes change.
  - `write_vtp(path: Path, points: ArrayLike, polys: Sequence[Sequence[int]], *, cell_data: Mapping[str, ArrayLike] | None = None, point_data: Mapping[str, ArrayLike] | None = None, verts: bool = False) -> None`: VTK XML PolyData, ASCII. With `verts=True` and no polys, each point is a vertex cell.
  - `paraview(mesh: Mesh, folder: str | Path) -> list[Path]` (public as `hs.export.paraview`): writes `lattice_<part>.vtp` (panel quads with cell data `flap`, `strip`, `chord_index`, `normal`), `collocation_<part>.vtp` (points with `normal`), `loft_<part>.vtp`, and `index.json` (`{"frame": "display, z up", "files": [...]}`). All coordinates and vectors are in display axes.
  - `pictures(folder: str | Path, *, views: Sequence[str] = ("iso", "top", "side", "front")) -> list[Path]` (public as `hs.export.pictures`): runs `pvpython` off screen on an exported folder and writes one PNG per view (`mesh_<view>.png`, 1600 × 1000, lattice as a surface with edges coloured by `flap`, loft as a transparent surface, collocation points as dots). It raises `InvalidDefinition` with a clear text when `pvpython` is not on the path. A person or an agent opens these files to look at the mesh.

- [ ] **Step 1: Write the failing tests**

```python
# tests/export/test_vtk.py
import xml.etree.ElementTree as ET
import numpy as np
from hydrosandbox.export.vtk import to_display, write_vtp

def test_display_axes():
    assert np.allclose(to_display([[1.0, 2.0, 3.0]]), [[1.0, -2.0, -3.0]])

def test_vtp_file(tmp_path):
    path = tmp_path / "a.vtp"
    write_vtp(path, [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], [[0, 1, 2, 3]],
              cell_data={"flap": [1], "normal": [[0.0, 0.0, 1.0]]})
    piece = ET.parse(path).getroot().find("PolyData/Piece")
    assert piece is not None and piece.get("NumberOfPoints") == "4" and piece.get("NumberOfPolys") == "1"
    names = {a.get("Name"): a for a in piece.find("CellData")}
    assert set(names) == {"flap", "normal"} and names["normal"].get("NumberOfComponents") == "3"
```

```python
# tests/export/test_paraview.py
import json, shutil, subprocess
import pytest
import hydrosandbox as hs

def _mesh():
    v = hs.reference_boat()
    return hs.mesh(v, hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))

def test_export_writes_one_set_of_files_per_part(tmp_path):
    files = hs.export.paraview(_mesh(), tmp_path)
    names = {f.name for f in files}
    assert {"lattice_front_foil.vtp", "collocation_front_foil.vtp", "loft_front_foil.vtp", "index.json"} <= names
    assert json.loads((tmp_path / "index.json").read_text())["frame"] == "display, z up"

@pytest.mark.skipif(shutil.which("pvpython") is None, reason="ParaView is not installed")
def test_paraview_reads_the_lattice(tmp_path):
    m = _mesh()
    hs.export.paraview(m, tmp_path)
    lat = m.lattices["front_foil"]
    cells = (lat.nodes.shape[0] - 1) * (lat.nodes.shape[1] - 1)
    code = ("from paraview.simple import XMLPolyDataReader; "
            f"r = XMLPolyDataReader(FileName=[r'{tmp_path / 'lattice_front_foil.vtp'}']); "
            "r.UpdatePipeline(); print(r.GetDataInformation().GetNumberOfCells())")
    out = subprocess.run(["pvpython", "-c", code], capture_output=True, text=True, timeout=120)
    assert out.stdout.strip().splitlines()[-1] == str(cells)
```

```python
# tests/export/test_pictures.py
import shutil
import pytest
import hydrosandbox as hs

@pytest.mark.skipif(shutil.which("pvpython") is None, reason="ParaView is not installed")
def test_pictures_are_written(tmp_path):
    v = hs.reference_boat()
    m = hs.mesh(v, hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))
    hs.export.paraview(m, tmp_path)
    files = hs.export.pictures(tmp_path, views=("iso", "top"))
    assert [f.name for f in files] == ["mesh_iso.png", "mesh_top.png"]
    assert all(f.stat().st_size > 10_000 for f in files)
```

- [ ] **Step 2: Run and see them fail**

Run: `pixi run test tests/export`
Expected: FAIL, import errors.

- [ ] **Step 3: Implement `vtk.py`, `paraview.py` and `pictures.py`; expose `hydrosandbox.export.paraview` and `hydrosandbox.export.pictures`**

- [ ] **Step 4: Run the tests, then look at the pictures**

Run: `pixi run test`
Expected: all pass, including the two `pvpython` tests on this machine.

Then export the reference boat, write the four pictures, and open each PNG. Check by eye: the hinge line at 0.75 chord on the front foil, the two flap colours, a break point under the strut and under the rudder, finer rings at the free tips, the normals of the foils up. Say in the task report what was seen.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "ParaView export: ASCII .vtp writer with no dependency, display axes z up, pvpython read-back, PNG pictures per view"
```

---

### Task 11: Documents, identity, project folder

**Files:**
- Create: `src/hydrosandbox/project/__init__.py`, `src/hydrosandbox/project/document.py`, `src/hydrosandbox/project/project.py`
- Modify: `src/hydrosandbox/definition/vessel.py` (add `Vessel.id`), `src/hydrosandbox/mesh/mesh.py` (add `Mesh.made_by`)
- Test: `tests/project/test_document.py`, `tests/project/test_project.py`

**Interfaces:**
- Consumes: all definition types, `MeshPlan`, `PartPlan`.
- Produces:
  - `FORMAT_VERSION = 1`.
  - `to_document(obj: object) -> dict[str, Any]`: for a part, a `Section`, a `Flap`, an `Airfoil`, a handle, a `FrameTree`, a `Vessel`, a `MeshPlan`, a `PartPlan`. Each dictionary has `"type"`. A handle is written as its text with its kind (`{"type": "Signal", "part": ..., "name": ..., "unit": ...}`). `declared_at` is written but is not part of the identity. A vessel document has `"format": 1`, `"name"`, `"fields"` (the NamedTuple field names in order), `"parts"`, `"frames"`.
  - `from_document(doc: Mapping[str, Any]) -> Any`: the inverse. A vessel comes back as `Vessel[Any]` with a NamedTuple made from `"fields"`.
  - `identity(doc: Mapping[str, Any]) -> str`: 16 hex digits of the SHA-256 of a canonical form: keys sorted, each float written with 9 significant digits (`format(x, ".9g")`), an integer-valued float equal to the integer, `declared_at` and `format` removed.
  - `compare(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]`: one line per difference, by path, parts named by their name: `"parts[body].mass_kg: 70 -> 73"`. `declared_at` is ignored. Public as `hs.compare`.
  - `Vessel.id -> str`; `MeshPlan.id -> str`; `Mesh.made_by -> dict[str, str]` with keys `vessel`, `plan`, `code` (`hydrosandbox.__version__`). `mesh()` now needs the vessel id: `Mesh` gets the field `vessel_id: str`.
  - `Project` (frozen): `vessel: Vessel[Any]`, `plan: MeshPlan`; `Project.load(folder: str | Path) -> Project`; `save(folder: str | Path) -> None` (writes `vessel.json` and `mesh_plan.json`, indent 1, sorted keys); `id -> str`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/project/test_document.py
import copy, pytest
import hydrosandbox as hs
from hydrosandbox.errors import MissingKeys, UnknownKeys
from hydrosandbox.project.document import from_document, identity, to_document

def test_round_trip_keeps_the_vessel():
    v = hs.reference_boat()
    doc = to_document(v)
    back = from_document(doc)
    assert to_document(back) == doc and back.id == v.id
    assert back.parts.front_foil.flaps[1].angle == v.parts.flap_stbd.angle
    assert back.fields() == v.fields()

def test_identity_rounds_numbers_and_ignores_the_declaration_site():
    doc = to_document(hs.reference_boat())
    same, other = copy.deepcopy(doc), copy.deepcopy(doc)
    body = next(p for p in same["parts"] if p["name"] == "body")
    body["mass_kg"] = 70                     # integer in place of 70.0
    body["declared_at"] = "elsewhere.py:1"
    assert identity(same) == identity(doc) and len(identity(doc)) == 16
    body["mass_kg"] = 70.000000001
    assert identity(same) == identity(doc)
    next(p for p in other["parts"] if p["name"] == "body")["mass_kg"] = 70.1
    assert identity(other) != identity(doc)

def test_compare_lists_the_differences_by_path():
    from hydrosandbox.project.document import compare
    doc = to_document(hs.reference_boat())
    new = copy.deepcopy(doc)
    next(p for p in new["parts"] if p["name"] == "body")["mass_kg"] = 73.0
    assert compare(doc, doc) == []
    assert compare(doc, new) == ["parts[body].mass_kg: 70 -> 73"]

def test_bad_documents_are_refused_with_data():
    doc = to_document(hs.reference_boat())
    wrong = copy.deepcopy(doc); wrong["parts"][1]["type"] = "Foyl"
    with pytest.raises(UnknownKeys, match=r"Foyl; did you mean Foil\?"):
        from_document(wrong)
    short = copy.deepcopy(doc); del short["parts"][0]["mass_kg"]
    with pytest.raises(MissingKeys, match="mass_kg"):
        from_document(short)
```

```python
# tests/project/test_project.py
import hydrosandbox as hs

def test_project_folder_round_trip(tmp_path):
    v = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    project = hs.Project(v, plan.with_(v.parts.front_foil, chordwise=6))
    project.save(tmp_path)
    assert {p.name for p in tmp_path.iterdir()} == {"vessel.json", "mesh_plan.json"}
    back = hs.Project.load(tmp_path)
    assert back.id == project.id and back.plan.of(back.vessel.parts.front_foil).chordwise == 6
    m = hs.mesh(back.vessel, back.plan)
    assert m.made_by == {"vessel": v.id, "plan": back.plan.id, "code": hs.__version__}
```

- [ ] **Step 2: Run and see them fail**

Run: `pixi run test tests/project`
Expected: FAIL, import errors.

- [ ] **Step 3: Implement `document.py` and `project.py`; add `Vessel.id`, `MeshPlan.id`, `Mesh.vessel_id` and `Mesh.made_by`; re-export `Project` and `compare`**

Use one table of record types in `document.py` (type name to class). Fields of a dataclass are read with `dataclasses.fields`; a tuple becomes a list and comes back as a tuple.

- [ ] **Step 4: Run the tests**

Run: `pixi run test`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "Documents and identity (16 hex digits, 9 significant digits), project folder, made_by on a mesh"
```

---

### Task 12: Typed class from a vessel document

**Files:**
- Create: `src/hydrosandbox/project/typegen.py`
- Test: `tests/project/test_typegen.py`

**Interfaces:**
- Consumes: `Project`, `Vessel`.
- Produces: `typed_module(project: Project, *, folder: str = ".") -> str`: Python source with a class `<Name>Parts(NamedTuple)` (the vessel name in CamelCase), one field per part with its part type, and `def load(folder: str | Path = "<folder>") -> hs.Vessel[<Name>Parts]` that loads the project and checks the field names and types.

- [ ] **Step 1: Write the failing test**

```python
# tests/project/test_typegen.py
import hydrosandbox as hs
from hydrosandbox.project.typegen import typed_module

def test_generated_module_loads_a_typed_vessel(tmp_path):
    v = hs.reference_boat()
    project = hs.Project(v, hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))
    project.save(tmp_path)
    source = typed_module(project, folder=str(tmp_path))
    assert "class ReferenceParts(NamedTuple):" in source
    assert "    front_foil: hs.Foil" in source and "    motor: hs.Shaft" in source
    scope: dict[str, object] = {}
    exec(compile(source, "generated.py", "exec"), scope)
    loaded = scope["load"]()                      # type: ignore[operator]
    assert isinstance(loaded.parts.front_foil, hs.Foil) and loaded.id == v.id
```

- [ ] **Step 2: Run and see it fail**

Run: `pixi run test tests/project/test_typegen.py`
Expected: FAIL, import error.

- [ ] **Step 3: Implement `typed_module`**

- [ ] **Step 4: Run the tests**

Run: `pixi run test`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "Typed NamedTuple class generated from a vessel document, with a checked load function"
```

---

### Task 13: `describe` and the `hs` command

**Files:**
- Create: `src/hydrosandbox/describe.py`, `src/hydrosandbox/cli.py`
- Modify: `examples/reference_boat.py` (print `hs.describe(vessel, plan).text()`)
- Test: `tests/test_describe.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `describe(vessel: Vessel[Any], plan: MeshPlan | None = None) -> Description`; `Description.text() -> str`, `Description.document() -> dict[str, Any]` with the keys `vessel` (`name`, `id`), `parts`, `frames`, `controls`, `signals`, `plan` (a list of rows, or `None`). Content: vessel name and id; one row per part (name, type, frame, declaration site); the frame tree; controls with unit and limits; signals; and, with a plan, one row per lifting part (`part`, `chordwise`, `spanwise`, `mean_chord_m`, and `step_ratio`: `U × dt / mean trailing ring chord` at the two ends of the speed range).
  - `main(argv: Sequence[str] | None = None) -> int`, the `hs` entry point. Commands: `hs new-reference <folder>` (writes the reference boat project with `dt_s=0.005`, reference speed 6 m/s, speed range 4 to 10 m/s); `hs describe <folder>`; `hs check <folder>`; `hs mesh <folder> --out <dir> [--pictures]` (with `--pictures` it also writes the PNG files); `hs project types <folder>`. Option `--json` on every command. Exit codes: 0 success, 1 a gate failed, 2 a definition or usage error. With `--json`, an error is printed to stdout as `{"error": HsError.document()}`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_describe.py
import hydrosandbox as hs

def test_describe_needs_no_mesh_and_reports_the_step_ratio():
    v = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    d = hs.describe(v, plan)
    text, doc = d.text(), d.document()
    assert v.id in text and "aft_yaw" in text and "flap_port_cmd" in text
    row = next(r for r in doc["plan"] if r["part"] == "front_foil")
    assert row["chordwise"] == 4
    lo, hi = row["step_ratio"]                       # mean trailing ring chord 0.03 m: 0.667 and 1.667
    assert abs(lo - 4.0 * 0.005 / 0.03) < 1e-9 and abs(hi - 10.0 * 0.005 / 0.03) < 1e-9
    assert hs.describe(v).document()["plan"] is None
```

```python
# tests/test_cli.py
import json
from hydrosandbox.cli import main

def run(capsys, *args):
    code = main(list(args))
    return code, capsys.readouterr().out

def test_cli_flow(tmp_path, capsys):
    boat = tmp_path / "boat"
    assert run(capsys, "new-reference", str(boat))[0] == 0
    code, out = run(capsys, "--json", "describe", str(boat))
    assert code == 0 and json.loads(out)["vessel"]["name"] == "reference"
    code, out = run(capsys, "--json", "check", str(boat))
    assert code == 0 and json.loads(out)["passed"] is True
    code, out = run(capsys, "mesh", str(boat), "--out", str(tmp_path / "vtk"))
    assert code == 0 and (tmp_path / "vtk" / "lattice_front_foil.vtp").exists()
    code, out = run(capsys, "project", "types", str(boat))
    assert code == 0 and "class ReferenceParts(NamedTuple):" in out

def test_cli_reports_a_failed_gate_and_a_bad_document(tmp_path, capsys):
    boat = tmp_path / "boat"
    assert run(capsys, "new-reference", str(boat))[0] == 0
    plan = json.loads((boat / "mesh_plan.json").read_text()); plan["dt_s"] = 0.02
    (boat / "mesh_plan.json").write_text(json.dumps(plan))
    code, out = run(capsys, "--json", "check", str(boat))
    assert code == 1 and json.loads(out)["passed"] is False
    vessel = json.loads((boat / "vessel.json").read_text()); vessel["parts"][1]["type"] = "Foyl"
    (boat / "vessel.json").write_text(json.dumps(vessel))
    code, out = run(capsys, "--json", "describe", str(boat))
    assert code == 2 and json.loads(out)["error"]["kind"] == "UnknownKeys"
```

- [ ] **Step 2: Run and see them fail**

Run: `pixi run test tests/test_describe.py tests/test_cli.py`
Expected: FAIL, import errors.

- [ ] **Step 3: Implement `describe.py` and `cli.py` (argparse); re-export `describe`; update the example**

A saved plan keeps `dt_s` when a part plan is not overridden: `hs check` re-derives nothing; it uses the stored part plans. When `mesh_plan.json` has a `dt_s` that differs from the one its part plans were made for, the gates decide; the command does not repair the plan.

- [ ] **Step 4: Run the tests and the command**

Run: `pixi run test && pixi run hs new-reference /tmp/claude-hs-demo && pixi run hs describe /tmp/claude-hs-demo`
Expected: tests pass; the command prints the part table, the frame tree and the plan table.

- [ ] **Step 5: Commit**

```bash
git add src tests examples
git commit -m "hs describe and the hs command (new-reference, describe, check, mesh, project types) with JSON output and exit codes"
```

---

### Task 14: Type gate, README test, interface summary

**Files:**
- Create: `README.md`, `tests/typing/typed_api.py`, `tests/test_pyright.py`, `tests/test_readme.py`, `scripts/interface_summary.py`, `docs/interface.md`
- Test: the three test files above

**Interfaces:**
- Consumes: the public names of `hydrosandbox`.
- Produces: `scripts/interface_summary.py` with `summary() -> str` (one line per public name of `hydrosandbox.__all__`, with its signature from `inspect.signature`) and a `__main__` that writes `docs/interface.md`.

- [ ] **Step 1: Write `tests/typing/typed_api.py`**

The file name has no `test_` prefix and its function is not collected by pytest: the wrong lines must be refused by the type checker, and they would raise if they ran. The file must type-check under basedpyright strict, except on the marked lines. It holds at least these six wrong lines, each on its own line and ending with the marker:

```python
import hydrosandbox as hs

def typed_surface() -> None:
    v = hs.reference_boat()
    p = v.parts
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert plan.of(p.front_foil).chordwise == 4
    _ = p.front_fiol  # expect-error[reportAttributeAccessIssue]
    plan.of("front_foil")  # expect-error[reportArgumentType]
    plan.of(p.motor)  # expect-error[reportArgumentType]
    hs.Flap("flap_port.angle", hinge_x_over_c=0.75)  # expect-error[reportArgumentType]
    hs.Servo("s", time_constant_s=0.05, limits_rad=0.35)  # expect-error[reportArgumentType]
    hs.FrameTree().revolute("j", at_m=(0.0, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=p.rake.command)  # expect-error[reportArgumentType]
```

- [ ] **Step 2: Write `tests/test_pyright.py`**

Copy the method of `fcs-poc-pycontrol/tests/test_pyright.py`: run `python -m basedpyright --outputjson --pythonpath <sys.executable> examples tests/typing`; fail on each error that is not on a marked line; fail on each marked line that is not refused with its rule; require at least 6 marked lines and at least 2 files analysed.

- [ ] **Step 3: Write `README.md` and `tests/test_readme.py`**

The README has one `python` block that builds the reference boat, makes a plan, meshes it, prints `mesh.report.table()` and exports to a temporary folder. `test_readme.py` extracts each fenced `python` block of `README.md` and runs it with `exec`; it fails if the README has no such block.

- [ ] **Step 4: Write `scripts/interface_summary.py` and a test in `tests/test_readme.py`**

```python
def test_interface_summary_is_current():
    from scripts.interface_summary import summary
    assert Path("docs/interface.md").read_text() == summary()
```

- [ ] **Step 5: Run everything**

Run: `pixi run python scripts/interface_summary.py && pixi run test && pixi run typecheck && pixi run lint`
Expected: all tests pass in under one minute; basedpyright reports errors only on the marked lines; ruff reports nothing.

- [ ] **Step 6: Commit**

```bash
git add README.md docs/interface.md scripts tests
git commit -m "Type gate (6 lines that strict pyright must refuse), README code run as a test, interface summary file"
```

---

## Exit check of this plan

- `pixi run test` passes in under one minute, with the `pvpython` read-back test.
- `pixi run hs new-reference boat && pixi run hs check boat && pixi run hs mesh boat --out boat/vtk` runs, and `pixi run hs mesh boat --out boat/vtk --pictures` writes the four PNG pictures. Look at each picture, and open `boat/vtk/lattice_front_foil.vtp` in ParaView once (project rule: look at each mesh).
- The plan for 1b (CAD session, kitefoil, MiniPOC importer) can start from `hs.Vessel`, `hs.MeshPlan`, `hs.mesh` and the document format with no change to them.
