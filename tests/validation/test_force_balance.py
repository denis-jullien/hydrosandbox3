"""The records of the force balance (design 19.36, "Tests and records" 6, 10 and 11; the record
items 17 to 19 of `scripts/validate_stage2a.py`): the data files against their source lines, the
items of the record file against the craft of today, and the tripped drag against the free drag
of the tables of the three craft.

No case runs on the GPU here: the script makes the record file. The last test reads the tables
of the craft on the host."""

import dataclasses
import json
import math
from collections.abc import Callable
from typing import Any, Literal

import numpy as np
import pytest
from built_crafts import typed_project, typed_tables
from sim.test_trim_force_x import (
    ANGLE_BAND_DEG,
    FREE,
    MINIPOC_FREE,
    MINIPOC_TRIPPED,
    SHAFT_BAND_REVPS,
    TRIPPED,
)
from trim_craft import boat_solve, propelled_boat

import hydrosandbox as hs
from hydrosandbox.solver.drag_tables import read_strip_drag, strip_tables
from hydrosandbox.solver.layout import layout
from scripts import validate_stage2a as script

# martinezbarbera2025 Tables B1 to B3 at h_c = 9.5 (corpus lines 528 to 604): alpha (deg),
# U (m/s), N, C_l, U(C_l), C_d, U(C_d).
ROWS = (
    (-5.0, 3.5, 2, -0.1145, 0.0057, 0.0465, 0.0020),
    (-5.0, 4.0, 2, -0.1126, 0.0046, 0.0446, 0.0016),
    (-2.5, 3.5, 1, 0.1206, 0.0058, 0.0481, 0.0020),
    (-2.5, 4.0, 1, 0.1221, 0.0047, 0.0462, 0.0016),
    (-1.25, 3.5, 1, 0.2415, 0.0074, 0.0518, 0.0020),
    (-1.25, 4.0, 1, 0.2407, 0.0066, 0.0500, 0.0017),
    (0.0, 4.0, 5, 0.3708, 0.0091, 0.0660, 0.0020),
    (0.0, 3.5, 3, 0.3643, 0.0096, 0.0649, 0.0023),
    (1.25, 3.5, 1, 0.4793, 0.0117, 0.0702, 0.0023),
    (1.25, 4.0, 1, 0.4791, 0.0113, 0.0677, 0.0020),
    (2.5, 3.5, 1, 0.5927, 0.0140, 0.0818, 0.0025),
    (2.5, 4.0, 1, 0.5954, 0.0137, 0.0792, 0.0022),
    (5.0, 3.5, 2, 0.8308, 0.0193, 0.1116, 0.0030),
    (5.0, 4.0, 2, 0.8426, 0.0194, 0.1081, 0.0028),
    (10.0, 3.5, 1, 1.1505, 0.0259, 0.2272, 0.0053),
)
KEYS = ("alpha_deg", "speed_ms", "n", "cl", "u_cl", "cd", "u_cd")
TRIPPED_ABOVE_RE = 3e5  # the Reynolds number of the test of the plan (task 12)
NU = 1.189e-6  # the default viscosity of `hs.Solve` (design 19.36)


def _record(item: str) -> dict[str, Any]:
    return json.loads(script.RECORD_FILE.read_text())[item]


def test_the_data_files_have_the_values_of_the_source_lines():
    tank = json.loads(script.MARTINEZ_FILE.read_text())
    assert [tuple(row[key] for key in KEYS) for row in tank["rows"]] == list(ROWS)
    assert all(isinstance(row["n"], int) for row in tank["rows"])
    assert (tank["reference_area_m2"], tank["mean_chord_m"], tank["submergence_h_over_c"]) == (
        0.0590, 0.0735, 9.5)
    # Not stated in the paper: 1000 kg/m3 (a call of the plan) and fresh water at 20 deg C of
    # ittc2024 Table 1.
    assert (tank["water"]["density_kgm3"], tank["water"]["viscosity_m2s"]) == (1000.0, 1.0034e-6)
    assert "not stated" in tank["water"]["density_note"].lower()
    assert "not stated" in tank["water"]["viscosity_note"].lower()
    rans = json.loads(script.OCANA_FILE.read_text())
    assert (rans["cd_total"], rans["cd_pressure"], rans["cd_friction"],
            rans["cd_friction_scatter"], rans["cd_potential"]) == (
        0.02594, 0.00942, 0.01583, 0.00069, 0.00618)
    assert (rans["reading_error"], rans["reference_area_m2"], rans["reynolds"],
            rans["speed_ms"], rans["alpha_deg"], rans["mast_span_m"]) == (
        0.002, 0.059, 1.0e6, 10.0, 0.0, 0.2)


def _ids(vessel: Any, solve: hs.Solve) -> dict[str, str]:
    """The ids of a trim of `vessel` with `solve` that the record keeps."""
    return {"vessel": vessel.id, "mesh": solve.mesh_id, "flow": solve.flow_id,
            "viscous": solve.viscous_id}


def _boat_identities(transition: Literal["tripped", "free"] | None) -> dict[str, str]:
    return _ids(propelled_boat(), boat_solve(transition))


def _minipoc_identities(transition: Literal["tripped", "free"] | None) -> dict[str, str]:
    project = typed_project("minipoc")
    solve = project.solve
    if transition is not None:
        solve = dataclasses.replace(solve, tables=typed_tables("minipoc"), transition=transition)
    return _ids(project.craft, solve)


def test_the_record_of_the_trims_is_current():
    """Item 17: each trim was made by the vessel, the solve and the configuration of today,
    solves its three rows, holds its thrust against its drag terms, and gives the speed back with
    its shaft pinned (design 19.36, test 6). The MiniPOC has its linear model for the three
    settings."""
    item = _record("force_balance_trim")
    identities: dict[str, Callable[[Literal["tripped", "free"] | None], dict[str, str]]] = {
        "propelled_boat": _boat_identities, "minipoc": _minipoc_identities}
    assert set(item) == set(script.TRIM_CRAFT_NAMES)
    assert set(item["propelled_boat"]) == set(script.TRANSITIONS)
    assert set(item["minipoc"]) == {*script.TRANSITIONS, "none"}
    for craft, cases in item.items():
        for setting, case in cases.items():
            transition = None if setting == "none" else setting
            made_by = {key: case["made_by"][key] for key in ("vessel", "mesh", "flow", "viscous")}
            assert made_by == identities[craft](transition), (craft, setting)
            assert case["speed_ms"] == 6.0
            assert all(speed > 0.0 for speed in case["shaft_revps"].values())
            if setting == "none":
                continue
            for row, left in case["rows_left"].items():
                assert abs(left) <= case["tolerance"][row], (craft, setting, row)
            thrust = case["force_x_n"]["propeller"]
            assert abs(thrust - case["drag_n"]) <= case["tolerance"]["force_x"]
            assert thrust == pytest.approx(sum(p["thrust_n"] for p in case["propellers"].values()))
            assert case["speed_back_ms"] == pytest.approx(6.0, abs=1e-3)
        tripped, free = (cases[s]["shaft_revps"] for s in script.TRANSITIONS)
        assert all(tripped[k] > free[k] for k in tripped), craft
    # The record is tied to the pins of `tests/sim/test_trim_force_x.py` (pitch deg, rake deg,
    # shaft speed rev/s), with their bands.
    pins = {("propelled_boat", "tripped"): TRIPPED, ("propelled_boat", "free"): FREE,
            ("minipoc", "tripped"): MINIPOC_TRIPPED, ("minipoc", "free"): MINIPOC_FREE}
    for (craft, setting), (pitch, rake, shaft) in pins.items():
        case = item[craft][setting]
        assert case["pitch_deg"] == pytest.approx(pitch, abs=ANGLE_BAND_DEG), (craft, setting)
        assert case["rake_deg"] == pytest.approx(rake, abs=ANGLE_BAND_DEG), (craft, setting)
        for speed in case["shaft_revps"].values():
            assert speed == pytest.approx(shaft, abs=SHAFT_BAND_REVPS), (craft, setting)
    for setting in ("none", *script.TRANSITIONS):
        model = item["minipoc"][setting]["linear"]
        assert len(model["eigenvalues"]) == 8
        assert model["thrust_slope_nsm"] < 0.0  # the thrust falls with the surge
        assert all(math.isfinite(value) for pair in model["eigenvalues"] for value in pair)


def test_the_kitefoil_record_is_finite_and_has_the_two_settings():
    """Item 18: the two settings, each row of the tank and the RANS case, made by the vessel and
    the configuration of today; each coefficient is finite and the drag is the sum of its terms
    (the kitefoil has no junction)."""
    item = _record("kitefoil_drag")
    tank = json.loads(script.MARTINEZ_FILE.read_text())
    water = tank["water"]
    project = typed_project("kitefoil")
    assert set(item) == set(script.TRANSITIONS)
    for transition in script.TRANSITIONS:
        setting = item[transition]
        solve = dataclasses.replace(
            project.solve, density_kgm3=water["density_kgm3"], free_wake_m=None,
            tables=typed_tables("kitefoil"), transition=transition,
            viscosity_m2s=water["viscosity_m2s"], engine="reference")
        assert setting["vessel"] == project.craft.id
        assert setting["made_by_solve"] == {"flow": solve.flow_id, "viscous": solve.viscous_id}
        assert len(setting["tank"]) == len(tank["rows"])
        for case in (*setting["tank"], setting["rans"]):
            assert set(case["cd_section"]) == {"front_wing", "stabiliser", "mast"}
            values = [case["cl"], case["cd"], case["cd_induced"], case["cd_fuselage"],
                      case["cd_mast_wet"], *case["cd_section"].values()]
            assert all(math.isfinite(value) for value in values)
            terms = case["cd_induced"] + sum(case["cd_section"].values()) + case["cd_fuselage"]
            assert case["cd"] == pytest.approx(terms, rel=1e-9)
            assert 0.0 < case["cd_mast_wet"] < case["cd_section"]["mast"]
    for tripped, free in zip(item["tripped"]["tank"], item["free"]["tank"], strict=True):
        # The lift factors (the default `lift="factors"`) come from the tables of the setting
        # (decision D2 of the lift corrections): the lift of the two settings differs. With the
        # lift of the lattice it was the same.
        assert tripped["cl"] != pytest.approx(free["cl"], rel=1e-6)
        # The section drag of the tripped setting is the larger. The total is not compared any
        # more: with the lift factors the free lift is higher (at 10 deg 1.256 against 1.158),
        # and its induced drag makes the free total the larger there (0.1233 against 0.1192).
        assert sum(tripped["cd_section"].values()) > sum(free["cd_section"].values())


def test_the_record_of_the_step_times_has_each_case():
    """Item 19: three p50 values of each case, the host part is the whole minus the flow step,
    and the load of the machine is in the record (design 19.36, record 11)."""
    item = _record("force_balance_step_time")
    assert list(item["cases"]) == sorted(
        f"{name}/{script._setting_key(t)}" for name, t in script.STEP_TIME_CASES)
    for key, case in item["cases"].items():
        assert len(case["whole_ms"]) == len(case["flow_ms"]) == script.STEP_TIME_REPEATS, key
        assert all(0.0 < f < w for w, f in zip(case["whole_ms"], case["flow_ms"], strict=True))
        assert case["host_ms"] == pytest.approx(
            [w - f for w, f in zip(case["whole_ms"], case["flow_ms"], strict=True)])
        assert len(case["load_average_before"]) == 3 and case["free_wake_m"] == 0.0
    assert "load_average_before" in item and "gpu_before" in item


def test_the_page_has_the_sections_of_items_17_to_19():
    text = script.RECORD_PAGE.read_text()
    for title in ("## 17. The force balance: the trims with the drag and the thrust",
                  "## 18. The kitefoil against the towing tank and the RANS",
                  "## 19. The step time with the terms of design 19.36"):
        assert title in text
    for words in ("This is a comparison with no band", "The lift has the lift factors",
                  "The mast is wet over its full span here", "The kitefoil has no junction term",
                  "laminar-turbulent transition regime", "The confidence of NeuralFoil is low"):
        assert words in text


def _part_drag(vessel: Any, mesh: hs.Mesh, viscous: hs.Solve
               ) -> dict[str, tuple[float, float]]:
    """The Reynolds number of each lifting part at the reference speed of its solve (on its mean
    chord, the strip area over the strip width) and its drag coefficient at `cl = 0` and flap 0
    (the mean of the strips, by strip area)."""
    lay = layout(vessel, mesh)
    tables, _ = strip_tables(vessel, lay, viscous)
    count, speed = len(lay.strip_part), mesh.solve.reference_speed_ms
    cd = read_strip_drag(tables, np.zeros(count), np.full(count, speed), lay.strip_chord_m,
                         np.zeros(count))[0]
    out = {}
    for index, part in enumerate(vessel.lifting_parts()):
        rows = lay.strip_part == index
        area = lay.strip_chord_m[rows] * lay.strip_width_m[rows]
        chord = area.sum() / lay.strip_width_m[rows].sum()
        out[part.name] = (speed * chord / NU, float((cd[rows] * area).sum() / area.sum()))
    return out


def _craft() -> dict[str, tuple[Any, hs.Mesh, Callable[[Any], hs.Solve]]]:
    vessel = hs.reference_boat()
    plan = boat_solve()
    out: dict[str, tuple[Any, hs.Mesh, Callable[[Any], hs.Solve]]] = {
        "boat": (vessel, hs.mesh(vessel, plan), boat_solve)}
    for name in ("minipoc", "kitefoil"):
        project = typed_project(name)
        mesh = hs.mesh(project.craft, project.solve)
        out[name] = (project.craft, mesh,
                     lambda t, name=name, solve=project.solve: dataclasses.replace(
                         solve, tables=typed_tables(name), transition=t))
    return out


def test_the_tripped_drag_is_above_the_free_drag_above_3e5():
    """For each lifting part of the boat (6 m/s), the MiniPOC (6 m/s) and the kitefoil (4 m/s):
    above a Reynolds number of 3e5 the tripped `cd` at `cl = 0` is above the free one. Below it
    the ratio is printed only (a laminar bubble can make the free drag as high: design 19.36,
    "What the probe measured")."""
    below = []
    for name, (vessel, mesh, viscous) in _craft().items():
        tripped, free = (_part_drag(vessel, mesh, viscous(t)) for t in ("tripped", "free"))
        for part, (reynolds, cd) in tripped.items():
            ratio = cd / free[part][1]
            print(f"{name} {part}: Re {reynolds:.3g}, cd tripped {cd:.5f}, free "
                  f"{free[part][1]:.5f}, ratio {ratio:.3f}")
            if reynolds > TRIPPED_ABOVE_RE:
                assert cd > free[part][1], (name, part, reynolds)
            else:
                below.append((name, part))
    assert below  # the MiniPOC elevators and the kitefoil stabiliser are below 3e5
