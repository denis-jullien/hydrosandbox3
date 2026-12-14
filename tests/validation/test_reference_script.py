import dataclasses
import json
from typing import Any

import pytest

from scripts.validate_stage2a import rounded


def test_rounded_keeps_12_digits_in_dicts_lists_and_tuples():
    value = 0.1234567890123456
    found = rounded({"a": value, "b": [value, (value, 2)], "c": "text"})
    short = 0.123456789012
    assert found == {"a": short, "b": [short, [short, 2]], "c": "text"}


def test_a_failed_record_case_keeps_the_other_items_and_the_old_value_of_its_item(
        monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from scripts import validate_stage2a as script

    def good(value):
        return value

    def bad():
        raise RuntimeError("a failed case")

    jobs = [(("a", "1"), good, (1.0,)), (("a", "2"), good, (2.0,)),
            (("b", "1"), good, (3.0,)), (("b", "2"), bad, ())]
    record_file = tmp_path / "record.json"
    record_file.write_text(json.dumps({"b": {"old": 1.0}, "c": {"kept": 2.0}}))
    monkeypatch.setattr(script, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(script, "record_jobs", lambda items: jobs)
    monkeypatch.setattr(script, "RECORD_FILE", record_file)
    monkeypatch.setattr(script, "RECORD_PAGE", tmp_path / "record.md")
    monkeypatch.setattr(script, "page", lambda record: "page\n")
    monkeypatch.setattr(script, "ROOT", tmp_path)
    failed = script.run_record(["a", "b"], workers=2)
    assert failed == ["b/2"]
    record = json.loads(record_file.read_text())
    assert record["a"] == {"1": 1.0, "2": 2.0} and record["b"] == {"old": 1.0}
    assert record["c"] == {"kept": 2.0}
    monkeypatch.setattr(script, "run_record", lambda items, workers: ["b/2"])
    with pytest.raises(SystemExit) as stop:
        script.main(["--record"])
    assert stop.value.code == 1


def test_the_halving_counts_come_from_the_record():
    from scripts.validate_stage2a import _halving, _halvings

    assert _halvings({"2": 0, "3": 0, "4": 0, "8": 0, "16": 0}) == ["2", "4", "8", "16"]
    assert _halvings({"3": 0, "6": 0, "12": 0, "5": 0}) == ["3", "6", "12"]
    item = {case: {n: {"amplitude_n": a} for n, a in (("4", 1.4), ("8", 1.2), ("16", 1.1))}
            for case in ("heave", "pitch")}
    assert "from N = 4 to 8 and 8 to 16 is: heave 0.2000, 0.1000 N (ratios 2.00)" in _halving(item)


def test_a_part_writes_its_values_rounded_and_keeps_the_other_parts(monkeypatch, tmp_path):
    from scripts import validate_stage2a as script

    assert list(script.PARTS) == ["unsteady"]
    output = tmp_path / "reference.json"
    output.write_text(json.dumps({"other": {"kept": 2.0}, "unsteady": {"old": 1.0}}))
    monkeypatch.setattr(script, "OUTPUT", output)
    monkeypatch.setattr(script, "ROOT", tmp_path)
    monkeypatch.setattr(script, "PARTS", {"unsteady": lambda: {"case": [0.1234567890123456]}})
    script.main(["--unsteady"])
    assert json.loads(output.read_text()) == {"other": {"kept": 2.0},
                                              "unsteady": {"case": [0.123456789012]}}


def test_an_unknown_motion_of_the_oscillating_wing_is_refused():
    from scripts.validate_stage2a import oscillating_harmonics

    motion: Any = "roll"
    with pytest.raises(ValueError, match="motion 'roll' is not one of heave, pitch"):
        oscillating_harmonics(motion, 2)


@pytest.mark.parametrize("flap, step_ratio", [(False, 1.0), (True, 1.0), (False, 0.5)])
def test_the_stand_in_keeps_one_strip(flap, step_ratio):
    # Design 19.13, item 6: the part mesh of the rectangular wing has least_strips 1, so the
    # 2-D stand-in keeps one strip from tip to tip (no free tip width).
    import hydrosandbox as hs
    from scripts.validate_stage2a import stand_in

    vessel, plan = stand_in(8, flap=flap, step_ratio=step_ratio)
    assert plan.part(vessel, "wing").least_strips == 1
    lattice = hs.mesh_unchecked(vessel, plan).of(vessel.part("wing", hs.Foil))
    assert lattice.collocation.shape[:2] == (1, 8)
    assert lattice.eta.tolist() == [0.0, 1.0]


def test_the_layout_item_extrapolates_the_two_finest_with_an_order_of_2():
    # Item 11: v8 + (v8 - v4) / 3 for each quantity, an assumed order of 2.
    from scripts.validate_stage2a import _extrapolated

    by_factor = {"1": {"Fz": -110.0}, "2": {"Fz": -104.0}, "4": {"Fz": -101.0}, "8": {"Fz": -100.0}}
    assert _extrapolated(by_factor) == pytest.approx({"Fz": -100.0 + 1.0 / 3.0})


def test_the_layout_item_says_where_the_differences_have_an_order():
    # Item 11: the differences v1 - v2, v2 - v4, v4 - v8 and their ratios. One sign and falling: in
    # order; a change of sign or a difference that grows: not in order.
    from scripts.validate_stage2a import _differences, _in_order, _order_text

    by_factor = {"1": {"Fx": 8.0, "drag": 1.0, "Fz": 0.0, "My": 0.0},
                 "2": {"Fx": 4.0, "drag": 2.0, "Fz": 1.0, "My": 0.0},
                 "4": {"Fx": 2.0, "drag": 2.5, "Fz": 0.0, "My": 0.0},
                 "8": {"Fx": 1.0, "drag": 2.75, "Fz": 1.0, "My": 0.0}}
    steps, ratios = _differences(by_factor, "Fx")
    assert steps == [4.0, 2.0, 1.0] and ratios == [2.0, 2.0] and _in_order(steps, ratios)
    steps, ratios = _differences(by_factor, "drag")
    assert steps == [-1.0, -0.5, -0.25] and ratios == [2.0, 2.0] and _in_order(steps, ratios)
    assert not _in_order(*_differences(by_factor, "Fz"))       # the sign changes
    assert not _in_order([1.0, 0.5, 1.0], [2.0, 0.5])           # the last difference grows
    text = _order_text("a", {f: {**v, "My": 8.0 / float(f)} for f, v in by_factor.items()})
    assert text == ("a: in order for Fx, drag, My (the differences have one sign and fall, ratios 2.0 "
                    "to 2.0); not in order for Fz (the differences change sign or grow)")


def test_items_9_and_11_run_each_case_with_the_core_and_with_no_core():
    # Design 19.15: the default configuration has the core (`wake_core` 1); the record keeps the
    # value with `wake_core` 0 next to it (the keys that end with `_no_core`).
    from scripts import validate_stage2a as script

    assert script.WAKE_CORE == 1.0 and script.NO_CORE == 0.0
    crossing = {key: args for key, _, args in script.record_jobs(["wake_crossing"])}
    assert crossing == {("wake_crossing", "default"): ("default",),
                        ("wake_crossing", "default_no_core"): ("default_no_core",),
                        ("wake_crossing", "short"): ("short",)}
    layout = {key: args for key, _, args in script.record_jobs(["layout"])}
    for name, speed in (("minipoc", 6.0), ("kitefoil", 4.0)):
        for f in (1, 2, 4, 8):
            assert layout["layout", name, str(f)] == (name, speed, f, 1.0)
            assert layout["layout", f"{name}_no_core", str(f)] == (name, speed, f, 0.0)
    for m in (8, 12, 16, 20, 24, 32, 48, 64):
        assert layout["layout", "reference_boat", str(m)] == (m, m, 1.0)
        assert layout["layout", "reference_boat_no_core", str(m)] == (m, m, 0.0)
    for n in (12, 14, 18, 20):
        assert layout["layout", "reference_boat_front", str(n)] == (n, 16, 1.0)
        assert layout["layout", "reference_boat_front_no_core", str(n)] == (n, 16, 0.0)
    assert len(layout) == 2 * (8 + 8 + 4)
    settings = script.record_settings()
    assert settings["wake_core"] == 1.0 and settings["no_core"] == 0.0
    assert settings["layout_boat_strips"] == [8, 12, 16, 20, 24, 32, 48, 64]


def test_the_change_of_a_craft_with_no_core_is_computed():
    # Item 11a: the page says how much a craft changes with `wake_core` 0, from the record: the
    # largest relative difference of Fx, Fz and My of the total wrench, and the largest absolute
    # difference of Fy and of Mx and Mz, over the factors.
    from scripts.validate_stage2a import _change_text

    def case(*wrench):
        return {"total_wrench_body": list(wrench)}

    record = {"layout": {
        "a": {"1": case(-2.0, 0.5, -100.0, 0.1, 10.0, 0.01),
              "2": case(-2.0, 0.5, -100.0, 0.1, 10.0, 0.01)},
        "a_no_core": {"1": case(-2.0, 0.5, -100.0, 0.1, 10.0, 0.01),
                      "2": case(-2.0, 0.5, -99.0, 0.1, 10.0, 0.01)}}}
    assert _change_text(record, "a") == (
        "a: Fx, Fz and My differ by at most 1 %, Fy by at most 0 N, Mx and Mz by at most 0 N m")
    record["layout"]["a_no_core"]["1"] = case(-2.0, 0.5 + 2e-6, -100.0, 0.1, 10.0, 0.01 - 3e-7)
    assert _change_text(record, "a") == ("a: Fx, Fz and My differ by at most 1 %, Fy by at most "
                                         "2e-06 N, Mx and Mz by at most 3e-07 N m")


def test_item_12_runs_each_junction_case_in_the_three_variants():
    # Design 19.17 and the ruling of Task 2: "no junction core" is the wake core with the loads at
    # `junction_core` 0; `wake_core` 0 turns off the two cores.
    from scripts import validate_stage2a as script

    assert script.JUNCTION_VARIANTS == ("rule_c", "no_junction_core", "no_core")
    jobs = {key: (function, args) for key, function, args in script.record_jobs(["junction"])}
    # The places of the strut: the flat T with the strut leading edge at x = +10 to -25 mm (the
    # flat T is the place 0 and is not made twice).
    places = ("place_+10", "place_-5", "place_-10", "place_-12.5", "place_-25")
    shapes = {"flat": ((0.0, "0"), (0.001, "1"), (0.002, "2")),
              "unequal": ((0.0, "0"), (0.002, "2")),
              **{place: ((0.0, "0"), (0.002, "2")) for place in places}}
    assert list(script.TEE_SHAPES) == list(shapes)
    for place, x_m in zip(places, (0.01, -0.005, -0.01, -0.0125, -0.025), strict=True):
        assert script.TEE_SHAPES[place][:3] == (0.1, 0.1, x_m)
    for shape, gaps in shapes.items():
        for gap, gap_mm in gaps:
            assert jobs["junction", "tee_line", shape, gap_mm] == (script.tee_junction_line,
                                                                   (shape, gap))
            for variant in script.JUNCTION_VARIANTS:
                assert jobs["junction", "tee", shape, gap_mm, variant] == (
                    script.junction_tee, (shape, gap, variant))
    for plan in ("default", "fine"):
        assert jobs["junction", "boat_line", plan] == (script.boat_junction_line, (plan,))
        for variant in script.JUNCTION_VARIANTS:
            assert jobs["junction", "boat", plan, variant] == (script.junction_boat, (plan, variant))
    for n in (4, 8, 16, 32):
        assert jobs["junction", "strut_strips", str(n)] == (script.junction_strut_strips, (n,))
    # 12d (design 19.19, measure 1): the tip plates in rule C and with no junction core, and the
    # wing alone once (one part: no junction core).
    assert script.TIP_PLATE_VARIANTS == ("rule_c", "no_junction_core")
    for wing, plate in ((16, 8), (32, 16), (64, 32)):
        for variant in script.TIP_PLATE_VARIANTS:
            assert jobs["junction", "tip_plates", f"{wing}_{plate}", variant] == (
                script.junction_tip_plates, (wing, plate, variant))
    assert jobs["junction", "lone_wing", "32"] == (script.junction_lone_wing, (32,))
    assert len(jobs) == 15 * 4 + 2 * 4 + 4 + 3 * 2 + 1


def test_the_captive_of_the_record_script_is_the_captive_of_the_simulator():
    # Item 12, "no junction core": the script calls `captive_solve`, the solve of
    # `Simulator.captive`. With the junction core of the simulator it gives its floats.
    import numpy as np

    import hydrosandbox as hs
    from scripts import validate_stage2a as script

    vessel, mesh = script.tee(0.002)
    config = dataclasses.replace(mesh.solve, engine="reference")
    assert config.dt_s == script.BOAT_DT_S
    sim = hs.build(vessel, mesh, config)
    motion = {hs.flight.surge: 6.0, hs.flight.heave: 0.2, hs.flight.sway: 0.5}
    found = script._captive_parts(sim, config, motion, config.wake_core)
    result = sim.captive(hs.Captive(motion))
    assert np.array_equal(found["total"], result.total_wrench_body)
    for part in vessel.lifting_parts():
        assert np.array_equal(found["parts"][part.name], result.loads.of(part).wrench_body)
    without = script._captive_parts(sim, config, motion, 0.0)
    # With no junction core: the floats of `captive_solve` with `junction_core` 0. The foot snap
    # (design 19.23, rule F) closes the gap of 2 mm, so the pair force of design 19.17 (strut Fz
    # above 40 N before the snap) is gone: -0.015 N.
    from hydrosandbox.case.cases import BODY_VELOCITIES
    from hydrosandbox.sim import simulator

    nu = np.array([motion.get(quantity, 0.0) for quantity in BODY_VELOCITIES])
    lay = sim.layout
    direct = simulator.captive_solve(lay, config, nu, {}, simulator.largest_span_m(lay),
                                     junction_core=0.0).loads
    assert np.array_equal(without["total"], direct.total_wrench)
    assert without["parts"]["strut"][2] == pytest.approx(-0.015, abs=0.05)
    # The force check of the record is that of the simulator: the largest part difference of
    # `force_check_differences` (flat T 2 mm, snapped: 0.22 % with rule C, 0.21 % with no
    # junction core; before the snap 0.22 % and foil 9.51 %).
    assert found["force_check"]["part"] == "strut"
    assert 100.0 * found["force_check"]["difference"] == pytest.approx(0.22, abs=0.02)
    assert without["force_check"]["part"] == "strut"
    assert 100.0 * without["force_check"]["difference"] == pytest.approx(0.21, abs=0.02)
    assert script._captive_parts(sim, config, motion, None) == found
    # Design 19.21: the record keeps the value of the force check, and `Simulator.captive` gives
    # no health line from it, also for a case with a large value (`wake_core` 0, neither core):
    # its only line is that of `wake_core` 0 with a junction (ruling R11).
    # The large case is the reference boat with a sway of 0.5 m/s (front foil 1093.09 %: the
    # snapped foot of design 19.23, rule F, with no core; 968.12 % before rule E); before the
    # snap it was the flat T with a gap of 2 mm (foil 9.76 %), now 0.20 % (strut).
    assert result.health == ()
    boat, boat_mesh = script._junction_boat("default")
    sway = {hs.flight.surge: 6.0, hs.flight.sway: 0.5}
    case = script._junction_case(boat, boat_mesh, sway, script.JUNCTION_NO_CORE)
    assert case["force_check"]["part"] == "front_foil"
    assert 100.0 * case["force_check"]["difference"] == pytest.approx(1093.09, abs=0.02)
    neither = dataclasses.replace(boat_mesh.solve, wake_core=0.0, engine="reference")
    result = hs.build(boat, boat_mesh, neither).captive(hs.Captive(sway))
    kinds = [line.kind for line in result.health_lines]
    assert kinds == [simulator.JUNCTION_WITHOUT_CORE_KIND], result.health
    case = script._junction_case(vessel, mesh, motion, script.JUNCTION_NO_CORE)
    assert case["force_check"]["part"] == "strut"
    assert 100.0 * case["force_check"]["difference"] == pytest.approx(0.20, abs=0.02)
    neither = dataclasses.replace(mesh.solve, wake_core=0.0, engine="reference")
    result = hs.build(vessel, mesh, neither).captive(hs.Captive(motion))
    kinds = [line.kind for line in result.health_lines]
    assert kinds == [simulator.JUNCTION_WITHOUT_CORE_KIND], result.health


def test_item_13_runs_each_shape_and_mesh_captive_and_in_two_marches():
    # Design 19.23, record item 13: five shapes, four meshes; for each a captive case (the two
    # sways in one job) and a march for each sway.
    from scripts import validate_stage2a as script

    shapes = ("equal", "ahead_flat", "ahead_4412", "behind_flat", "behind_4412")
    assert tuple(script.JUNCTION_WAKE_SHAPES) == shapes
    assert script.JUNCTION_WAKE_MESHES == ((16, 8, 4), (32, 16, 4), (64, 32, 4), (64, 32, 8))
    jobs = {key: (function, args)
            for key, function, args in script.record_jobs(["junction_wake"])}
    for shape in shapes:
        for mesh in ("16_8_4", "32_16_4", "64_32_4", "64_32_8"):
            assert jobs["junction_wake", shape, mesh, "captive"] == (
                script.junction_wake_captive, (shape, mesh))
            for sway in ("0", "0.5"):
                assert jobs["junction_wake", shape, mesh, "march", sway] == (
                    script.junction_wake_march, (shape, mesh, sway))
    assert len(jobs) == 5 * 4 * 3


def test_the_sum_of_cause_1_has_the_sign_of_design_19_23():
    # Design 19.23, cause 1: equal chords, 16 / 8 x 4, captive with a sway of 0.5 m/s: the strut
    # foot strip plus the jump of the foil across the junction line is -0.0275 m^2/s (the strut
    # foot has -0.119). With no sway the strut has no circulation and the sum is 0.
    from scripts import validate_stage2a as script

    case = script.junction_wake_captive("equal", "16_8_4")
    assert case["0.5"]["junction_sum_m2s"] == pytest.approx(-0.0275, abs=5e-5)
    assert case["0"]["junction_sum_m2s"] == pytest.approx(0.0, abs=1e-12)
    assert case["0.5"]["patch_triangles"] == 0


def test_the_bands_of_item_13_are_read_from_the_dfz_of_the_record():
    # The three bands of design 19.23 from a record item with two meshes of one shape.
    from scripts import validate_stage2a as script

    def case(far: tuple[float, float], loads: tuple[float, float],
             march: tuple[float, float]) -> dict[str, Any]:
        def wrench(fz: float) -> list[float]:
            return [0.0, 0.0, fz, 0.0, 0.0, 0.0]
        return {"captive": {sway: {"far_field_fz_n": f, "total": wrench(n),
                                   "strut": [0.0, -300.0, -0.5, 0.0, 0.0, 0.0],
                                   "junction_sum_m2s": -0.01}
                            for sway, f, n in zip(("0", "0.5"), far, loads, strict=True)},
                "march": {sway: {"total": wrench(m)}
                          for sway, m in zip(("0", "0.5"), march, strict=True)}}

    item = {"equal": {"16_8_4": case((-200.0, -206.0), (-201.0, -207.5), (-201.0, -207.0)),
                      "32_16_4": case((-200.0, -205.0), (-201.0, -207.0), (-201.0, -209.0))}}
    bands = script.junction_wake_bands(item)["equal"]
    assert bands["band_1"] == pytest.approx(1.0)
    assert bands["band_2"] == ("32_16_4", pytest.approx(2.0))
    assert bands["band_3"] == pytest.approx(2.0)


@pytest.mark.parametrize("gap_m, keywords", [
    (0.002, {}), (0.002, {"foil_chord_m": 0.14, "strut_chord_m": 0.1, "strut_x_m": -0.01}),
    (0.0, {"foil_chord_m": 0.14, "strut_x_m": -0.01, "foil_airfoil": "4412",
           "strut_end_z_m": 0.444, "strut_y_m": 0.003, "foil_strips": 32, "strut_strips": 16,
           "chordwise": 8})])
def test_the_tee_of_the_record_script_is_the_tee_of_the_tests(gap_m, keywords):
    # Item 12a makes its own T (the script does not import from `tests`): the lattice corners of
    # each part are equal to those of `helpers.tee` (the flat T, the "unequal" T and a cambered T
    # with every keyword).
    import numpy as np
    from helpers import tee

    import hydrosandbox as hs
    from scripts import validate_stage2a as script

    vessel, mesh = script.tee(gap_m, **keywords)
    test_vessel, test_mesh = tee(gap_m, **keywords)
    for name, kind in (("foil", hs.Foil), ("strut", hs.Strut)):
        found = mesh.of(vessel.part(name, kind))
        expected = test_mesh.of(test_vessel.part(name, kind))
        assert np.array_equal(found.nodes, expected.nodes), name
        assert np.array_equal(found.ring_nodes, expected.ring_nodes), name


def test_the_tip_plates_of_the_record_script_are_the_tip_plates_of_the_tests():
    # Item 12d makes its own vessel (the script does not import from `tests`): the lattice
    # corners of each part are equal to those of `helpers.tip_plates` and `helpers.lone_wing`,
    # and `h / b` of the page is that of the plates.
    import numpy as np
    from helpers import lone_wing, tip_plates

    from scripts import validate_stage2a as script

    for (vessel, mesh), (test_vessel, test_mesh) in (
            (script.tip_plates(16, 8), tip_plates(16, 8)),
            (script.lone_wing(32), lone_wing(32))):
        names = [part.name for part in vessel.lifting_parts()]
        assert names == [part.name for part in test_vessel.lifting_parts()]
        for part, test_part in zip(vessel.lifting_parts(), test_vessel.lifting_parts(),
                                   strict=True):
            name = part.name
            found = mesh.of(part)
            expected = test_mesh.of(test_part)
            assert np.array_equal(found.nodes, expected.nodes), name
            assert np.array_equal(found.ring_nodes, expected.ring_nodes), name
    assert script.TIP_PLATE_HEIGHT_M / script.TIP_PLATE_SPAN_M == pytest.approx(1.0 / 3.0)
    assert script._hoerner_ratio() == pytest.approx(0.6122, abs=5e-5)


def test_item_14_runs_each_case_on_the_reference_in_a_job():
    # Item 14 (design 19.27, "Record"): one job for each march and each captive case gives the
    # values of the reference; the GPU part runs in the process of the record after the jobs.
    from scripts import validate_stage2a as script

    jobs = {key: (function, args) for key, function, args in script.record_jobs(["engines"])}
    assert len(jobs) == 12 + 10 + 9
    for name in script.ENGINE_MARCHES:
        assert jobs["engines", "march", name] == (script.engine_values,
                                                  ("march", name, "reference"))
    for name in script.ENGINE_CAPTIVE:
        assert jobs["engines", "captive", name] == (script.engine_values,
                                                    ("captive", name, "reference"))
    # Ruling P25: the limit cases, with the signed angle (leeway + yaw) of each.
    limit = {name: case.signed_deg for name, case in script.ENGINE_CAPTIVE.items()
             if case.band == "limit"}
    assert limit == pytest.approx({
        "leeway 70 deg yaw +0.35 rad": 90.05, "leeway 71 deg yaw +0.35 rad": 91.05,
        "leeway 75 deg yaw +0.35 rad": 95.05, "leeway 80 deg yaw +0.35 rad": 100.05,
        "leeway 85 deg yaw +0.35 rad": 105.05, "leeway 75 deg yaw -0.35 rad": 54.95,
        "leeway 80 deg yaw -0.35 rad": 59.95, "leeway 85 deg yaw -0.35 rad": 64.95,
        "leeway 85 deg no joint angle": 85.0}, abs=0.01)


def test_item_15_runs_the_lone_wing_in_jobs_and_the_craft_of_the_tests():
    # Item 15 (design 19.31): one job for each count of rings of the lone wing (the reference);
    # the GPU part runs in the process of the record after the jobs. Item 15 imports the wing
    # and the boat from `tests/validation` (`_validation`), so the values are those of the
    # functions of the tests.
    from validation import free_wake_craft, free_wake_wing

    from scripts import validate_stage2a as script

    jobs = {key: (function, args) for key, function, args in script.record_jobs(["free_wake"])}
    assert jobs == {("free_wake", "wing", "4"): (script.free_wake_wing, (4,)),
                    ("free_wake", "wing", "8"): (script.free_wake_wing, (8,))}
    assert script._validation("free_wake_wing") is free_wake_wing
    assert script._validation("free_wake_craft") is free_wake_craft
    assert script.FREE_DEFAULT_M == 0.0
    assert script.FREE_CRAFT["boat"] == ("boat", 6.0, 0.0, 1, 300)


def test_the_bands_of_the_page_of_item_14_are_those_of_the_device_package():
    from hydrosandbox.solver.device.compare import RESIDUAL_BAND, RUN_BAND
    from scripts import validate_stage2a as script

    assert script.ENGINE_RUN_BAND == RUN_BAND
    assert script.ENGINE_RESIDUAL_BAND == RESIDUAL_BAND


def test_the_cases_of_item_14_are_those_of_the_device_tests():
    # Item 14 does not import from `tests`: its craft, marches and captive cases are equal to
    # those of `tests/solver/device/cases.py`, `runs.py` and `test_captive.py` (`CAPTIVE`).
    import numpy as np
    from solver.device.cases import craft
    from solver.device.runs import PROBE_RUNS, RUNS
    from solver.device.test_captive import CAPTIVE

    from scripts import validate_stage2a as script

    assert script.ENGINE_CRAFT == ("boat", "minipoc", "t_equal", "t_ahead_flat", "t_ahead_4412",
                                   "t_behind_flat", "t_behind_4412")
    for name in script.ENGINE_CRAFT:
        vessel, mesh = script._engine_craft(name)
        test_vessel, test_mesh, lay, settings = craft(name)
        assert mesh.solve.dt_s == settings.dt_s, name
        names = [part.name for part in vessel.lifting_parts()]
        assert names == [part.name for part in test_vessel.lifting_parts()], name
        for part, test_part in zip(vessel.lifting_parts(), test_vessel.lifting_parts(),
                                   strict=True):
            assert np.array_equal(mesh.of(part).nodes, test_mesh.of(test_part).nodes), name
    # The runs of the free wake (`runs.FREE_RUNS`) are not in the script. The runs of the probe
    # and record items 1 to 14 have no free wake (design 19.31; task 7 of plan
    # 2026-11-25-free-ring-wake).
    assert script.FREE_WAKE_M is None
    assert list(script.ENGINE_MARCHES) == list(PROBE_RUNS)
    for name in PROBE_RUNS:
        run = RUNS[name]
        assert run.free_wake_m is None, name
        found = script.ENGINE_MARCHES[name]
        vessel = craft(run.craft)[0]
        assert (found.craft, script.ENGINE_STEPS, found.motion, found.gust) == (
            run.craft, run.steps, dict(run.motion), run.gust), name
        assert found.angles(vessel) == run.angles(vessel), name
        assert (found.wake_length_m, found.wake_core) == (run.wake_length_m, run.wake_core), name
    band = {name: case for name, case in script.ENGINE_CAPTIVE.items() if case.band == "run"}
    assert list(band) == list(CAPTIVE)
    for name, case in CAPTIVE.items():
        found = band[name]
        vessel, _, lay, _ = craft(case.craft)
        assert (found.craft, found.motion) == (case.craft, dict(case.motion)), name
        assert found.angles(vessel, lay) == case.angles(vessel, lay), name
