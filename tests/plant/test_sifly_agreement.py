"""The agreement of the HS SiFly and the reduced model of its controller (controller design 7).

The reduced model of the tracking MPC of fcs-sandbox2 (FS2) and the HS SiFly craft must agree on
each item of the table of design 7. The two environments cannot import each other, so the FS2
script `packages/fcs-apps/ros/export_contract_model.py` (branch `hs3-contract`) writes the facts
of the model to `controller_model.json`, and this test reads it. The file stays outside the
repository (design open point 12: it holds data of a confidential model). Its path is the
variable `FCS_SIFLY_CONTROLLER_MODEL` (default `MODEL_DEFAULT`, design 7).

One test for each row of the table of design 7, with the tolerance of the row. The row "Shaft
ramp 100 rev/s^2 and 5 kW" is a stated gap with no test (SiFly design F4).

Confidential values: no value of the model is in this file, and no assert message gives one. A
message gives the HS value and the name of the item. The sign test writes the HS derivatives and
the derivatives of the model side by side to `AGREEMENT_FILE` in the folder of the model file,
outside the repository (design 7: "the reduced-model values (to the local record)").

The test needs the SiFly run file (mark `plant_run`): it is skipped when `HS_STORE_SIFLY` is not
set (the run file is loaded with `HS_STORE` set to that folder, as `tests/plant/test_run.py`) or
when the model file is not there. A skip is not a pass: the gate of the first closed loop
(design 8.3) needs a run of this test with the store and the model file. A missing key of the
model file, or a missing firmware file `sifly.yaml`, fails the test.

Body axes: +x forward, +y starboard, +z down. NED world.
"""

from __future__ import annotations

import importlib.util
import json
import os
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pytest
from bseries import bseries
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.export.scene import Scene, mass_totals, scene
from hydrosandbox.plant import TRUTH_NAMES, Plant, Run, load_run
from hydrosandbox.plant.standin import StandIn
from hydrosandbox.sim.body import quaternion, roll_pitch, rotation
from hydrosandbox.sim.linearize import Jacobian

ROOT = Path(__file__).parents[2]
RUN_FILE = ROOT / "vessels" / "sifly" / "plant.py"
CRAFT_FILE = ROOT / "vessels" / "sifly" / "sifly.py"
MODEL_DEFAULT = Path.home() / "claude-scratch" / "sifly-controller-model" / "controller_model.json"
"""The default path of the model file (design 7, the call of the writer)."""
MODEL_FILE = Path(os.environ.get("FCS_SIFLY_CONTROLLER_MODEL", str(MODEL_DEFAULT)))
MODEL_FORMAT = "fcs-sandbox2 sifly controller model 1"
"""The `format` of the file that `export_contract_model.py` writes (FS2 `5145f944`)."""
AGREEMENT_FILE = "hs_agreement_derivatives.json"
"""The side-by-side file of the sign test, in the folder of the model file."""
INTERFACES_DEFAULT = ("/home/denis/chGit/fcs-poc-software-workspace/fcs-poc-software/interfaces/"
                      "product_interfaces")
"""The default of `FCS_INTERFACES_SRC` of the `ros` environment of `pixi.toml`."""

SKIP_TEXT = ("A skip is not a pass: the gate of the first closed loop (controller design 8.3) "
             "needs a run of this test with the SiFly store and the model file.")

pytestmark = [
    pytest.mark.gpu,
    pytest.mark.plant_run,
    pytest.mark.skipif(
        "HS_STORE_SIFLY" not in os.environ,
        reason="needs HS_STORE_SIFLY: the folder of a store with the kept drag tables of the "
               f"SiFly. {SKIP_TEXT}"),
    pytest.mark.skipif(
        not MODEL_FILE.is_file(),
        reason=f"needs the model file {MODEL_FILE} (FCS_SIFLY_CONTROLLER_MODEL). {SKIP_TEXT}"),
]

CONTROLS = ("elevator_p_cmd", "elevator_s_cmd", "shaft_cmd")
"""The controls of the run file in the contract order (design 5.3)."""
FIRMWARE_PAIRS = (("elevator_p_cmd", "elevator_p_cmd"), ("elevator_s_cmd", "elevator_s_cmd"),
                  ("shaft_cmd", "shaft_speed"))
"""(run-file control, firmware control of `sifly.yaml`) by index (design 7, row "Controls by
index"): a new or moved firmware control fails the test."""
MODEL_PAIRS = (("elevator_p_cmd", "elevator_P"), ("elevator_s_cmd", "elevator_S"),
               ("shaft_cmd", "shaft"))
"""(run-file control, plant name of the model control) by index (design 7)."""
PANELS = (("elevator_p", "elevator_P"), ("elevator_s", "elevator_S"))
"""(HS moving panel, name of the panel in the model file)."""
STATE_BLOCKS: Mapping[str, tuple[str, ...]] = {
    "flight.position": TRUTH_NAMES[0:3],
    "flight.q": TRUTH_NAMES[3:7],
    "flight.nu": TRUTH_NAMES[7:13],
    "elevator_P.angle": ("elevator_p.angle",),
    "elevator_S.angle": ("elevator_s.angle",),
    "shaft.speed": ("shaft.speed",),
}
"""The HS state sources of each block of the state of the model (design 7, row "States by
index")."""
ROWS = ["force_x", "force_y", "force_z", "moment_x", "moment_y", "moment_z"]
"""The six rows of the wrench (`hydrosandbox.sim.trim.rows`; the rows of the model file)."""
EXPECTED_SIGNS = (
    ("moment_y", 0, -1.0), ("moment_y", 1, -1.0),
    ("force_z", 0, -1.0), ("force_z", 1, -1.0),
    ("moment_x", 0, 1.0), ("moment_x", 1, -1.0),
    ("force_x", 2, 1.0),
)
"""(row, contract index of the control, expected sign): the table "The sign test" of design 7."""


class Facts:
    """The facts of the model file. Its text form gives no value: pytest prints the arguments of
    a test that fails, and the values are confidential. A missing key raises `KeyError`: the
    test fails."""

    def __init__(self, facts: Mapping[str, Any]) -> None:
        self._facts = facts

    def __getitem__(self, key: str) -> Any:
        return self._facts[key]["value"]

    def __repr__(self) -> str:
        return "Facts(<the values of the model file are not shown>)"


@pytest.fixture(scope="module")
def facts() -> Facts:
    with MODEL_FILE.open() as handle:
        made = json.load(handle)
    assert made["format"] == MODEL_FORMAT, made["format"]
    return Facts(made["facts"])


@pytest.fixture(scope="module")
def run() -> Run:
    """The SiFly run file, loaded with `HS_STORE` set to the folder of `HS_STORE_SIFLY`."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HS_STORE", os.environ["HS_STORE_SIFLY"])
        return load_run(RUN_FILE)


@pytest.fixture(scope="module")
def sc(run: Run) -> Scene:
    return scene(run.simulator.craft, run.simulator.mesh)


@pytest.fixture(scope="module")
def state0(run: Run) -> tuple[float, ...]:
    """The state of step 0: `StandIn.state_due` of `Plant(run).record` (design 7)."""
    out = StandIn(run).state_due(Plant(run).record)
    assert out is not None
    return out.x


@pytest.fixture(scope="module")
def craft_module() -> ModuleType:
    """The craft file as a module, for its literals (as `tests/vessels/test_sifly_file.py`)."""
    spec = importlib.util.spec_from_file_location("sifly_craft_file", CRAFT_FILE)
    assert spec is not None and spec.loader is not None
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


def firmware_controls() -> list[str]:
    """The `controls` of the firmware file `$FCS_INTERFACES_SRC/../vessel/sifly.yaml` (read
    only). The default environment has no YAML reader, so this reads the one-line flow list of
    the file (`controls: [a, b, c]`); another form fails the test."""
    path = Path(os.environ.get("FCS_INTERFACES_SRC", INTERFACES_DEFAULT)).parent / "vessel" / \
        "sifly.yaml"
    lines = [line for line in path.read_text().splitlines() if line.startswith("controls:")]
    assert len(lines) == 1, (path, lines)
    listed = lines[0].removeprefix("controls:").strip()
    assert listed.startswith("[") and listed.endswith("]"), (path, listed)
    return [name.strip() for name in listed[1:-1].split(",")]


def misses(name: str, hs_value: object, model_value: object, tolerance: float, *,
           relative: bool = False) -> list[str]:
    """[] when `hs_value` and `model_value` agree within `tolerance` (the largest difference of
    a component), else one line with the HS value only (`model_value` can be a value of the
    model file: confidential). `relative`: the tolerance of each component is relative to that
    component of `model_value`; a component that is 0 there has no relative difference, so its
    tolerance is relative to the largest component of `model_value`."""
    a = np.asarray(hs_value, dtype=np.float64)
    b = np.asarray(model_value, dtype=np.float64)
    if a.shape != b.shape:
        return [f"{name}: HS shape {a.shape}, model shape {b.shape}"]
    if relative:
        bar = tolerance * np.where(b != 0.0, np.abs(b), float(np.max(np.abs(b))))
    else:
        bar = np.full(b.shape, tolerance)
    if bool(np.all(np.abs(a - b) <= bar)):
        return []
    kind = " relative" if relative else ""
    return [f"{name}: HS {a.tolist()} is not within {tolerance:g}{kind} of its pair"]


def test_controls_by_index(run, facts):
    assert [(e.control, e.scale) for e in run.controls] == [(name, 1.0) for name in CONTROLS]
    firmware = firmware_controls()
    assert len(firmware) == 3
    assert tuple(zip(CONTROLS, firmware, strict=True)) == FIRMWARE_PAIRS
    assert tuple(zip(CONTROLS, facts["controls"], strict=True)) == MODEL_PAIRS


def test_states_by_index(run, facts):
    sources = [e.source for e in run.states]
    assert sources == [*TRUTH_NAMES, "elevator_p.angle", "elevator_s.angle", "shaft.speed",
                       *(f"{name}.applied" for name in CONTROLS)]
    assert all(e.scale == 1.0 for e in run.states)
    assert facts["contract_n_x"] == len(sources) == 19
    assert facts["states"] == list(STATE_BLOCKS)
    layout = facts["state_layout"]
    assert list(layout) == list(STATE_BLOCKS)
    for block, names in STATE_BLOCKS.items():
        start, stop = layout[block]
        assert tuple(sources[start:stop]) == names, block
    start, stop = facts["contract_applied"]
    assert sources[start:stop] == [f"{name}.applied" for name in CONTROLS]


def test_period(run, facts):
    period, dt = run.controller_period_s, run.simulator.solve.dt_s
    found = misses("controller_period_s", period, facts["sample"], 1e-12)
    found += misses("controller_period_s against a whole count of dt_s", period,
                    round(period / dt) * dt, 1e-12)
    assert not found, found
    assert run.stale_periods == 2


def test_units_of_u(run, facts):
    craft = run.simulator.craft
    units = {control.name: control.unit for control in craft.controls()}
    # The two panel commands command the panel angles; the shaft command commands the propeller
    # speed.
    assert craft.thing("elevator_p", hs.MovingPanel).command.name == "elevator_p_cmd"
    assert craft.thing("elevator_s", hs.MovingPanel).command.name == "elevator_s_cmd"
    assert craft.thing("shaft", hs.Propeller).command.name == "shaft_cmd"
    assert [units[name] for name in CONTROLS] == ["rad", "rad", "rev/s"]
    assert facts["control_units"] == ["rad", "rad", "rev/s"]


def test_axes_and_quaternion_across_the_two_sides(facts):
    reference = facts["reference_attitude"]
    angles = (0.1, 0.2, 0.3)  # test values, no source (design 7)
    assert reference["roll_pitch_yaw"] == list(angles)
    q = quaternion(*angles)
    turn = rotation(q)
    found = misses("quaternion", q, reference["quaternion"], 1e-12)
    for k, axis in enumerate("xyz"):
        found += misses(f"NED image of body {axis}", turn[:, k], reference["images"][axis], 1e-12)
    assert not found, found
    # down = -height: the state holds the down position of the body origin (x2), and the model
    # gives its height as -x[down].
    assert TRUTH_NAMES[2] == "down_m"
    assert facts["height_is_minus_down"] is True
    assert facts["nu_order"] == ["u", "v", "w", "p", "q", "r"]
    assert TRUTH_NAMES[7:13] == ("u_ms", "v_ms", "w_ms", "p_rads", "q_rads", "r_rads")


def test_axes_and_quaternion_inside_hs(run, state0):
    # The pitch and the height of the row "Axes and quaternion (inside HS)" of design 7. Its
    # speed part is the next test.
    trim, x = run.trim, state0
    found = misses("pitch of x[3:7]", roll_pitch(np.array(x[3:7]))[1], trim[hs.flight.pitch],
                   1e-6)
    found += misses("x[2] against -(trim height)", x[2], -trim[hs.flight.height], 1e-6)
    assert not found, found


SPEED_ROW_REASON = ("design row wording: x[7] is the surge u = U cos(pitch); the run file pins "
                    "U = |nu|; waits for the owner")
"""Why the speed part of the row "Axes and quaternion (inside HS)" fails (team lead, plan Task 8:
a strict expected failure until Denis rules; `docs/validation/sifly_loop.md` 3.1)."""


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=SPEED_ROW_REASON)
def test_axes_and_quaternion_inside_hs_speed(run, state0):
    # The speed part of the row as design 7 words it: x[7] = the trim speed. The run file pins
    # `flight.speed`, the speed U = |nu[0:3]| (`hydrosandbox/flight.py`), and x[7] is the surge u
    # (`TRUTH_NAMES[7]`). If it passes, the strict mark fails the test: then the mark goes.
    found = misses("x[7] against the trim speed", state0[7], run.trim[hs.flight.speed], 1e-6)
    assert not found, found


def test_body_origin(run, sc, facts):
    radars = {radar.name: radar for radar in sc.radars}
    found: list[str] = []
    for name, position in facts["radar_positions"].items():
        found += misses(f"{name} position", radars[name].position_m, position, 1e-9)
        found += misses(f"{name} boresight", radars[name].boresight,
                        facts["radar_boresight"], 1e-9)
    assert sorted(radars) == sorted(facts["radar_positions"])
    found += misses("vn300 position", run.simulator.craft.part("vn300", hs.Vn300).position_m,
                    facts["vn300_position"], 1e-9)
    assert not found, found


def test_mass(sc, facts):
    # 1e-6 relative (no source, design 7): relative to the largest component of the model
    # value. The two inertias have one form: the inertia about the CG whose off-diagonal items
    # are minus the products of inertia (HS `MassTotals`, fossen2011 Eq. 3.44; the model file
    # note, fossen2011 Eq. 3.19), so I_xz is compared with its sign as it is.
    totals = mass_totals(sc)
    found = misses("mass_kg", totals.mass_kg, facts["mass"], 1e-6, relative=True)
    found += misses("cg_m", totals.cg_m, facts["cg"], 1e-6, relative=True)
    found += misses("inertia_cg_kgm2", totals.inertia_cg_kgm2, facts["inertia_cg"], 1e-6,
                    relative=True)
    assert not found, found


def test_elevator_hinge(run, sc, facts):
    # The HS sign of a panel angle: right-hand about the lateral direction m of the foil; a
    # positive angle moves the trailing edge toward the lower side (`MovingPanel`,
    # `hydrosandbox.conventions` `flap_sign`). The layout holds that axis for each panel:
    # `Layout.hinge_axis`, "a positive angle about it (right-hand rule) moves the trailing edge
    # toward the lower side". The unit vector from `hinge_a` to `hinge_b` is signed by it.
    craft, lay = run.simulator.craft, sc.layout
    elevator = next(part for part in sc.parts if part.name == "elevator")
    pictures = {flap.signal: flap for flap in elevator.flaps}
    axes = facts["elevator_hinge_axis"]
    found: list[str] = []
    for name, model_name in PANELS:
        signal = craft.thing(name, hs.MovingPanel).angle
        picture = pictures[str(signal)]
        line = picture.hinge_b - picture.hinge_a
        unit = line / np.linalg.norm(line)
        signed = unit * np.sign(unit @ lay.hinge_axis[lay.flap_signals.index(signal)])
        found += misses(f"{name} hinge axis", signed, axes[model_name], 1e-9)
    assert not found, found


def test_elevator_travel(run, facts):
    craft = run.simulator.craft
    travel = facts["elevator_travel"]
    found: list[str] = []
    for name, model_name in PANELS:
        found += misses(f"{name} limits_rad", craft.thing(name, hs.MovingPanel).limits_rad,
                        travel[model_name], 1e-9)
    assert not found, found


def actuator(run: Run, name: str) -> hs.FirstOrder:
    return next(a for a in run.simulator.craft.actuators if a.name == name)


def test_servo(run, facts):
    taus = facts["servo_time_constant"]
    for servo, (name, model_name) in zip(("servo_p", "servo_s"), PANELS, strict=True):
        made = actuator(run, servo)
        assert [thing.name for thing in made.drives] == [name]
        same = made.time_constant_s == taus[model_name]
        assert same, (servo, made.time_constant_s)


def test_shaft(run, facts):
    esc = actuator(run, "esc")
    assert [thing.name for thing in esc.drives] == ["shaft"]
    same = esc.time_constant_s == facts["shaft_time_constant"]
    assert same, esc.time_constant_s
    limits = run.simulator.craft.thing("shaft", hs.Propeller).limits_revps
    same = list(limits) == facts["shaft_limits"]
    assert same, limits


def test_propeller(run, sc, facts, craft_module):
    disc = next(p for p in sc.propellers if p.name == "shaft")
    found = misses("shaft diameter_m", disc.diameter_m, facts["propeller_diameter"], 1e-9)
    assert not found, found
    # The names: the B-series origin of the `OpenWater` record of the craft file (SiFly design
    # 9.2): its blade count, P/D and AE/A0.
    blades, pitch_ratio = craft_module.BLADES, craft_module.PITCH_RATIO
    area_ratio = craft_module.AREA_RATIO
    names = {"propeller_blades": blades, "propeller_pitch_ratio": pitch_ratio,
             "propeller_area_ratio": area_ratio,
             "propeller_series": f"B{blades}-{round(100 * area_ratio)}"}
    wrong = [f"{key}: HS {got}" for key, got in names.items() if got != facts[key]]
    assert not wrong, wrong
    # The record of the built craft is that series at the values of the model file. An extra
    # check, for the owner to rule on: the bar 1e-12 is the bar of SiFly test T-4
    # (`tests/vessels/test_sifly_file.py`, `test_the_open_water_record`), not a bar of design 7.
    record = run.simulator.craft.thing("shaft", hs.Propeller).open_water
    assert record is not None
    low, high = record.j_range
    j = np.linspace(low, high, 31)
    for kind, cubic in (("kt", record.kt), ("kq", record.kq)):
        series = bseries(kind, j, facts["propeller_pitch_ratio"],
                         facts["propeller_area_ratio"], facts["propeller_blades"])
        same = bool(np.max(np.abs(np.polyval(cubic[::-1], j) - series)) < 1e-12)
        assert same, kind


def test_trim_against_setpoints(run, facts):
    # The run file pins the speed U = |nu[0:3]| (`flight.speed`); the note of the model file says
    # that its default `speed` is the surge u. The row compares the two values as design 7
    # words it.
    setpoint = facts["default_setpoint"]
    found = misses("trim speed", run.trim[hs.flight.speed], setpoint["speed"], 1e-9)
    found += misses("trim height", run.trim[hs.flight.height], setpoint["height"], 1e-9)
    assert not found, found


def hs_matrix(jacobian: Jacobian) -> NDArray[np.float64]:
    """The six rows of `jacobian` over the three commands, in the contract order (6, 3)."""
    columns = [column.name for column in jacobian.columns]
    return np.array(jacobian.matrix[:, [columns.index(name) for name in CONTROLS]])


def model_signs(facts: Facts, hs_values: NDArray[np.float64]) -> dict[str, float]:
    """The sign of each model derivative of `EXPECTED_SIGNS`, by name. It checks the labels and
    the shape (6, 3) of the model matrix, and writes the HS and the model derivatives side by side
    to the local record (outside the repository). The model values stay in this function: a
    test that fails prints its own locals with `pytest -l`, and the values are confidential."""
    derivatives = facts["control_derivatives"]
    assert derivatives["rows"] == ROWS
    assert derivatives["columns"] == ["elevator_P.angle", "elevator_S.angle", "shaft.speed"]
    matrix = np.asarray(derivatives["matrix"], dtype=np.float64)
    assert matrix.shape == (6, 3), matrix.shape
    (MODEL_FILE.parent / AGREEMENT_FILE).write_text(json.dumps({
        "rows": ROWS, "columns": list(CONTROLS),
        "hs": hs_values.tolist(), "model": matrix.tolist()}, indent=1))
    return {f"{row}/{CONTROLS[k]}": float(np.sign(matrix[ROWS.index(row), k]))
            for row, k, _ in EXPECTED_SIGNS}


def test_signs_of_each_control(run, facts):
    # HS: the derivative of the six rows over each command at the trim of the run file (design
    # 19.32), about the body origin, body axes. The model: its six rows over its panel angles and
    # shaft speed at its level trim (the model file gives the method and the step); in a steady
    # state a command equals its angle or speed (design 7).
    jacobian = run.simulator.linearize(run.trim)
    assert [row.name for row in jacobian.rows] == ROWS
    hs_values = hs_matrix(jacobian)
    signs = model_signs(facts, hs_values)
    expected = {f"{row}/{CONTROLS[k]}": (row, k, want) for row, k, want in EXPECTED_SIGNS}
    hs_wrong = [name for name, (row, k, want) in expected.items()
                if np.sign(hs_values[ROWS.index(row), k]) != want]
    model_wrong = [name for name, (_, _, want) in expected.items() if signs[name] != want]
    assert not hs_wrong, f"HS sign differs from design 7: {hs_wrong}"
    assert not model_wrong, f"model sign differs from design 7: {model_wrong}"
