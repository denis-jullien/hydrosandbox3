"""The wrench views of a result of a case (design 6.9, ruling T12 of stage 2): `Result.cg_m`
and `Result.wrench(part, about=...)`, on the reference engine."""

import dataclasses
import json
import math
import pickle
from collections.abc import Mapping
from functools import cache

import numpy as np
import pytest
from flight_craft import MASS_KG, mass_in_body, mass_on_joint

import hydrosandbox as hs
from hydrosandbox.case.laws import law_values
from hydrosandbox.case.result import PartLoads, result_arrays, result_from
from hydrosandbox.health import Kind, at_step
from hydrosandbox.sim import body, kept, simulator, statics

RAKE_RAD = 0.2


@cache
def _sim():
    vessel, rake = mass_on_joint()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    sim = hs.build(vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, engine="reference"))
    return sim, vessel, rake


def _cg_with_the_mass_in_the_body(rake_rad):
    """The centre of gravity of `mass_in_body(rake_rad)`, made from the masses: the sum of
    `m r` over the sum of `m` (no joint is turned)."""
    loads = statics.masses(mass_in_body(rake_rad), {})
    total = sum(load.value for load in loads)
    return sum(load.value * load.at_m for load in loads) / total


def _bits(array):
    return np.asarray(array, dtype=np.float64).tobytes()


def test_a_captive_result_gives_each_wrench_about_the_origin_and_about_the_cg():
    sim, vessel, rake = _sim()
    out = sim.captive(hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: 0.1},
                                 {rake.angle: RAKE_RAD}))
    # The centre of gravity moves with the mass on the rake joint.
    assert out.cg_m.shape == (3,)
    np.testing.assert_allclose(out.cg_m, _cg_with_the_mass_in_the_body(RAKE_RAD),
                               rtol=0.0, atol=1e-12)
    still = sim.captive(hs.Captive({hs.flight.surge: 6.0}))
    np.testing.assert_allclose(still.cg_m, _cg_with_the_mass_in_the_body(0.0), rtol=0.0,
                               atol=1e-12)
    assert abs(still.cg_m[2] - out.cg_m[2]) > 0.1 * MASS_KG * 0.3 * np.sin(RAKE_RAD) / (
        vessel.body.mass_kg + MASS_KG)
    # About the origin: the arrays of the result, bit for bit.
    total = out.wrench()
    assert total.axes == ("+x", "+y", "+z")
    assert _bits(total.as_array()) == _bits(out.total_wrench_body)
    assert _bits(total.about_m) == _bits([0.0, 0.0, 0.0])
    # About the centre of gravity: the force stays, the moment is M - r_g x F.
    moved = out.wrench(about="cg")
    force, moment = out.total_wrench_body[:3], out.total_wrench_body[3:]
    assert _bits(moved.force_n) == _bits(force)
    assert _bits(moved.about_m) == _bits(out.cg_m)
    assert _bits(moved.moment_nm) == _bits(moment - np.cross(out.cg_m, force))
    # A lifting part: its lattice wrench plus its viscous wrench (zero with no viscous record).
    front = vessel.part("front_foil", hs.Foil)
    loads = out.loads.of(front)
    part = out.wrench(front, about="cg")
    expected = loads.wrench_body + loads.viscous_wrench_body
    assert _bits(part.force_n) == _bits(expected[:3])
    assert _bits(part.moment_nm) == _bits(expected[3:] - np.cross(out.cg_m, expected[:3]))
    # The sum of the parts about the centre of gravity is the total about it.
    parts = np.array([out.wrench(p, about="cg").as_array() for p in vessel.lifting_parts()])
    np.testing.assert_allclose(parts.sum(axis=0), moved.as_array(), rtol=0.0, atol=1e-9)


def test_the_views_refuse_a_wrong_key_and_a_result_with_no_cg():
    sim, vessel, _ = _sim()
    out = sim.captive({hs.flight.surge: 6.0})
    with pytest.raises(hs.UnknownKeys, match="about="):
        out.wrench(about="pivot")  # type: ignore[arg-type]
    with pytest.raises(hs.UnknownKeys):
        out.wrench(vessel.part("prop", hs.Propeller))  # type: ignore[arg-type]
    values = {field.name: getattr(out, field.name) for field in dataclasses.fields(out)}
    values["_cg_m"] = None
    values["_cg_resolve"] = None
    bare = hs.Result(**values)
    assert _bits(bare.wrench().as_array()) == _bits(out.total_wrench_body)
    with pytest.raises(hs.MissingKeys, match="centre of gravity"):
        bare.wrench(about="cg")


def test_the_cg_is_made_only_when_a_caller_reads_it(monkeypatch):
    # Review I1 of Task 2: a case does not pay for the centre of gravity that no caller reads.
    sim, vessel, rake = _sim()
    calls = []
    real = simulator.cg_of

    def counted(matrix):
        calls.append(1)
        return real(matrix)

    monkeypatch.setattr(simulator, "cg_of", counted)
    out = sim.captive(hs.Captive({hs.flight.surge: 6.0}, {rake.angle: RAKE_RAD}))
    march = sim.prescribed(hs.Prescribed(
        {hs.flight.surge: 6.0}, {rake.angle: hs.Sine(mean=0.0, amplitude=RAKE_RAD,
                                                      frequency_hz=5.0)}, duration_s=0.02))
    out.wrench()
    out.wrench(vessel.part("front_foil", hs.Foil))
    assert calls == []
    moved = out.wrench(about="cg")
    assert len(calls) == 1
    assert _bits(out.cg_m) == _bits(moved.about_m) and len(calls) == 1  # made one time
    assert march.time_s is not None and calls == [1]
    assert march.cg_m.shape == (len(march.time_s), 3)
    assert len(calls) == 1 + len(march.time_s)  # one for each step with new joint angles
    # The fields of a read result go through pickle (as the store of `tests/sim/test_engine.py`)
    # and give the same centre of gravity.
    values = {field.name: getattr(out, field.name) for field in dataclasses.fields(out)}
    assert values["_cg_resolve"] is None
    values = {key: dict(value) if isinstance(value, Mapping) else value
              for key, value in values.items()}
    again = hs.Result(**pickle.loads(pickle.dumps(values)))
    assert _bits(again.cg_m) == _bits(out.cg_m)


def test_a_part_wrench_with_no_viscous_record_keeps_a_negative_zero():
    # Review M7 of Task 2: with no viscous record no zero is added, so -0.0 stays -0.0.
    sim, vessel, _ = _sim()
    out = sim.captive({hs.flight.surge: 6.0})
    front = vessel.part("front_foil", hs.Foil)
    loads = out.loads.of(front)
    wrench = loads.wrench_body.copy()
    wrench[0] = -0.0
    wrench[4] = -0.0
    values = {field.name: getattr(out, field.name) for field in dataclasses.fields(out)}
    values["_part_loads"] = {**out._part_loads, front.name: PartLoads(
        front, wrench, loads.strip_force_n, loads.viscous_wrench_body, loads.strip_drag_n)}
    assert values["_viscous"] is False
    part = hs.Result(**values).wrench(front)
    assert _bits(part.as_array()) == _bits(wrench)
    assert np.signbit(part.force_n[0]) and np.signbit(part.moment_nm[1])


def test_a_result_in_time_gives_the_cg_of_each_step():
    sim, vessel, rake = _sim()
    yaw = vessel.thing("yaw", hs.Joint)
    law = hs.Sine(mean=0.0, amplitude=RAKE_RAD, frequency_hz=5.0)
    out = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, {rake.angle: law},
                                       duration_s=0.02))
    assert out.time_s is not None
    steps = len(out.time_s)
    assert out.cg_m.shape == (steps, 3)
    angles = law_values(law, out.time_s)
    assert len(set(angles.tolist())) == steps  # the mass moves at each step
    for k in range(steps):
        joints = {rake.angle: float(angles[k]), yaw.angle: 0.0}
        cg = body.totals_of(body.mass_matrix(vessel, joints)).cg_m
        assert _bits(out.cg_m[k]) == _bits(cg), k
    moved = out.wrench(about="cg")
    assert moved.moment_nm.shape == (steps, 3)
    force, moment = out.total_wrench_body[:, :3], out.total_wrench_body[:, 3:]
    assert _bits(moved.moment_nm) == _bits(moment - np.cross(out.cg_m, force))


def test_a_kept_march_gives_its_records_back():
    """Design 19.46, review focus 5: the health lines of a kept march come back as records
    (`result_arrays`, the JSON of the store, `result_from`): the kind, the subject (a comma and a
    quote in it too), the number (infinity too), the origin, the step and the start-state flag.
    `HealthLine.number` is not in `==`, so the numbers are read by name too."""
    sim, vessel, rake = _sim()
    out = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, {rake.angle: RAKE_RAD},
                                       duration_s=0.02))
    assert out.time_s is not None and len(out.time_s) == 5
    odd = Kind("a_test_odd_subject").line('part "a", b: a test', subject=('a, "b"', "c'"),
                                          number=math.inf)
    late = Kind("a_test_step").line("a test of a step", subject=("front_foil",), number=0.25)
    made = dataclasses.replace(out, health_lines=(
        *out.health_lines, odd, *at_step((late,), 1), *at_step((late,), 3)))
    arrays, record = result_arrays(made)
    back = result_from(arrays, json.loads(json.dumps(record)), vessel)
    assert back.health_lines == made.health_lines
    numbers = {(line.kind.name, line.step): line.number for line in back.health_lines}
    assert numbers == {(line.kind.name, line.step): line.number for line in made.health_lines}
    assert numbers[("a_test_odd_subject", None)] == math.inf
    assert numbers[("a_test_step", 3)] == 0.25
    assert back.health == made.health
    assert "2 steps from 1 to 3: a test of a step" in back.health
    # A record of before the records (texts under `health`, no `health_lines`) is not kept: the
    # store reads it as a miss, and the march runs again (`sim.kept`).
    old = {key: value for key, value in record.items() if key != "health_lines"}
    old["health"] = list(made.health)
    with pytest.raises(KeyError, match="health_lines"):
        result_from(arrays, old, vessel)
    read = kept._read_back  # pyright: ignore[reportPrivateUsage]
    assert read(lambda: result_from(arrays, old, vessel)) is None


def test_the_made_by_of_the_mesh_and_of_a_result_hold_the_code_id():
    # Design 6.6: the code id replaces the fixed version in each `made_by`.
    sim, _, _ = _sim()
    out = sim.captive({hs.flight.surge: 6.0})
    assert out.made_by["code"] == hs.code_id() and "version" not in out.made_by
    assert sim.mesh.made_by["code"] == hs.code_id()


def test_a_result_goes_through_pickle_and_deepcopy():
    # Leftover O1 of the re-review of Tasks 2 and 3: a result pickles and copies. The state has
    # the centre of gravity (made then, as `cg_m` would make it), no resolver and no craft.
    import copy

    sim, vessel, rake = _sim()
    for how in ("pickle", "deepcopy"):
        out = sim.captive(hs.Captive({hs.flight.surge: 6.0}, {rake.angle: RAKE_RAD}))
        assert out._cg_resolve is not None  # the centre of gravity is not read before the copy
        back: hs.Result = (pickle.loads(pickle.dumps(out)) if how == "pickle"
                           else copy.deepcopy(out))
        assert back._cg_resolve is None and back._craft is None
        assert _bits(back.cg_m) == _bits(out.cg_m)
        assert _bits(back.total_wrench_body) == _bits(out.total_wrench_body)
        assert dict(back.made_by) == dict(out.made_by) and back.health == out.health
        front = vessel.part("front_foil", hs.Foil)
        assert _bits(back.loads.of(front).wrench_body) == _bits(out.loads.of(front).wrench_body)
        assert _bits(back.fields.gamma) == _bits(out.fields.gamma)
        for array in (back.total_wrench_body, back.cg_m, back.loads.of(front).wrench_body,
                      back.loads.of(front).strip_force_n, back.fields.corners):
            assert not array.flags.writeable
        with pytest.raises(TypeError):
            back.made_by["code"] = "x"  # type: ignore[index]
