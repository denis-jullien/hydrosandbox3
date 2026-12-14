import dataclasses
import inspect
import json
import math
from functools import cache
from pathlib import Path

import numpy as np
import pytest
from built_crafts import typed_project
from helpers import tee

import hydrosandbox as hs
from hydrosandbox.case.cases import BODY_VELOCITIES
from hydrosandbox.sim import engines, simulator
from hydrosandbox.validation.wings import rectangular


@cache
def _reference_mesh():
    vessel = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    return vessel, hs.mesh(vessel, plan)


def _reference_sim(density_kgm3=1025.0):
    vessel, mesh = _reference_mesh()
    return hs.build(vessel, mesh, dataclasses.replace(mesh.solve, density_kgm3=density_kgm3, engine="reference")), vessel


def test_captive_of_the_reference_boat_gives_lift_and_drag_signs():
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    sim = hs.build(vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, engine="reference"))
    # (a) Surge only: the drag opposes the motion (CLAUDE.md), the cambered front foil lifts.
    level = sim.captive({hs.flight.surge: 6.0})
    assert level.total_wrench_body[0] < 0.0 and level.total_wrench_body[2] < 0.0
    # (b) The brief asserted total_wrench_body[0] < 0 here. With the incidence from the heave, the
    # lift is normal to the onset flow and has a forward body component, so the body x force can
    # be positive (Task 3: +18.6 N on a flat wing). The drag is the force along the onset flow.
    out = sim.captive({hs.flight.surge: 6.0, hs.flight.heave: 0.2})
    assert out.time_s is None and out.total_wrench_body.shape == (6,)
    onset = -np.array([6.0, 0.0, 0.2]) / np.hypot(6.0, 0.2)
    assert out.total_wrench_body[:3] @ onset > 0.0 and out.total_wrench_body[2] < 0.0
    front = out.loads.of(vessel.part("front_foil", hs.Foil))
    assert front.wrench_body[2] < 0.0
    assert out.made_by["engine"] == "reference-numpy" and "vessel" not in out.made_by
    assert tuple(out.made_by) == simulator.RESULT_IDS  # the ids of hs.status for a result
    # Task 7: the layers of the craft that a result reads (no actuation, no sensors).
    ids = vessel.ids
    assert {key: out.made_by[key] for key in ("shape", "mechanism", "mass", "propulsion")} == {
        "shape": ids.shape, "mechanism": ids.mechanism, "mass": ids.mass,
        "propulsion": ids.propulsion}
    assert "actuation" not in out.made_by and "sensors" not in out.made_by
    assert out.health == ()


def test_the_strip_rows_of_a_result_are_read_only():
    # The simulator gives one array of the rows of a part to each result: a write to it must
    # raise, else it changes each result of the simulator.
    sim, vessel = _reference_sim()
    out = sim.captive({hs.flight.surge: 6.0})
    for part in vessel.lifting_parts():
        strips = out.loads.of(part)._strips  # pyright: ignore[reportPrivateUsage]
        assert strips is not None
        with pytest.raises(ValueError, match="read-only"):
            strips.rows[0] = 0


def test_prescribed_gives_a_time_series_with_one_row_a_step():
    sim, vessel = _reference_sim()
    out = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0, hs.flight.heave: 0.2}, duration_s=0.1))
    assert out.time_s is not None and out.time_s.shape == (21,)
    assert out.total_wrench_body.shape == (21, 6)
    assert out.loads.of(vessel.part("elevator", hs.Foil)).wrench_body.shape == (21, 6)
    assert out.step_time_s > 0.0


def test_wrong_keys_are_all_named_in_one_error():
    sim, vessel = _reference_sim()
    other = hs.Signal("other", "angle", "rad")
    with pytest.raises(hs.UnknownKeys) as error:
        sim.captive(hs.Captive({hs.flight.surge: 6.0}, {other: 0.1}))
    assert "other.angle" in str(error.value)
    with pytest.raises(hs.InvalidDefinition, match="limits_rad"):
        sim.captive(hs.Captive({hs.flight.surge: 6.0}, {vessel.thing("flap_port", hs.Flap).angle: 1.0}))


def test_a_solve_with_other_mesh_settings_than_the_mesh_is_refused():
    # The time step is one field of `hs.Solve`; the build refuses a solve whose mesh id is not
    # the mesh id of the solve of the mesh (another step, speed or part counts), with the site
    # of the solve. Other flow settings are accepted.
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    mesh = hs.mesh(vessel, plan)
    other = hs.Solve(dt_s=0.004, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     engine="reference", free_surface="none")  # the solve of this test
    with pytest.raises(hs.InvalidDefinition, match="0.005") as error:
        hs.build(vessel, mesh, other)
    assert "0.004" in str(error.value) and error.value.data["field"] == "solve"
    assert error.value.data["site"] == f"{__file__}:{_line_of('# the solve of this test') - 1}"
    assert error.value.data["mesh_id"] == other.mesh_id != error.value.data["mesh"]
    with pytest.raises(hs.InvalidDefinition, match="mesh id"):
        hs.build(vessel, mesh, plan.with_part("rudder", chordwise=2))
    flow = dataclasses.replace(plan, wake_core=0.5, density_kgm3=1000.0, engine="reference")
    assert hs.build(vessel, mesh, flow).solve is flow
    # A solve of `with_` has the site of that call: the refusal names its line.
    # The refusal tells a person to give a solve with the mesh settings of the mesh, by `with_`.
    with pytest.raises(hs.InvalidDefinition,
                       match="give your solve with the mesh settings of the mesh") as error:
        hs.build(vessel, mesh, mesh.solve.with_(dt_s=0.004))  # the with_ of this test
    assert ("(`solve.with_(...)`), or make the mesh again with this solve and no store "
            "(`hs.mesh(craft, solve)`): a store gives back the kept mesh of the first solve"
            ) in str(error.value)
    assert error.value.data["site"] == f"{__file__}:{_line_of('# the with_ of this test')}"
    # The id holds 9 significant digits; the three values of the engine must be equal too.
    near = mesh.solve.with_(dt_s=0.005 * (1.0 + 1e-12), engine="reference")
    assert near.mesh_id == mesh.solve.mesh_id and near.dt_s != mesh.solve.dt_s
    with pytest.raises(hs.InvalidDefinition, match="mesh settings of the solve"):
        hs.build(vessel, mesh, near)


def test_te_fraction_outside_the_source_range_is_refused():
    with pytest.raises(hs.InvalidDefinition, match="katz1991"):
        hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), te_fraction=0.5)


def test_gust_with_a_rotation_is_refused():
    sim, _ = _reference_sim()
    gust = hs.SineGust(amplitude_ms=(0.0, 0.0, -0.1), wavelength_m=2.0)
    with pytest.raises(hs.InvalidDefinition, match="a gust needs a motion with no rotation, declared at "):
        sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0, hs.flight.pitch_rate: 0.1},
                                     duration_s=0.1, gust=gust))


def test_simulator_identity_changes_with_the_configuration():
    a, _ = _reference_sim()
    b, _ = _reference_sim(density_kgm3=1000.0)
    assert a.id != b.id and "density_kgm3" in " ".join(hs.compare(a.document(), b.document()))


def test_the_simulator_document_holds_the_ids_of_the_layers_that_it_reads():
    # Task 7: the ids of the layers of the craft (no document of the craft), all but the sensors.
    sim, vessel = _reference_sim()
    ids = vessel.ids
    assert sim.document()["craft"] == {"shape": ids.shape, "mechanism": ids.mechanism,
                                       "mass": ids.mass, "propulsion": ids.propulsion,
                                       "actuation": ids.actuation}
    assert "vessel" not in sim.document()
    _, mesh = _reference_mesh()
    solve = dataclasses.replace(mesh.solve, engine="reference")
    radar = hs.build(_edited(vessel, _SAME_SHAPE["a radar"]), mesh, solve)
    assert radar.id == sim.id  # no code of the simulator reads a radar
    slower = hs.build(_edited(vessel, _SAME_SHAPE["a time constant"]), mesh, solve)
    assert slower.id != sim.id  # the time march reads the law of each actuator
    line = (f"craft.actuation: {json.dumps(ids.actuation)} -> "
            f"{json.dumps(slower.craft.ids.actuation)}")
    assert hs.compare(sim.document(), slower.document()) == [line]


# Added: the rulings of the dispatch and the parts of the simulator that the brief does not test.


def test_all_unknown_angles_and_all_angles_outside_the_limits_are_in_one_error():
    sim, vessel = _reference_sim()
    other = hs.Signal("other", "angle", "rad")
    with pytest.raises(hs.UnknownKeys) as unknown:
        sim.captive(hs.Captive({hs.flight.surge: 6.0}, {other: 0.1, vessel.part("prop", hs.Propeller).speed: 1.0}))
    assert unknown.value.data["keys"] == ["other.angle", "prop.speed"]  # in the order of the text
    assert "test_simulator.py" in str(unknown.value)  # the declaration site of the case
    with pytest.raises(hs.InvalidDefinition, match="limits_rad") as limits:
        sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0},
                                     {vessel.thing("rake", hs.Joint).angle: hs.Step(0.0, 0.3, at_s=0.05), vessel.thing("flap_stbd", hs.Flap).angle: -0.4},
                                     duration_s=0.1))
    assert limits.value.data["keys"] == ["flap_stbd.angle", "rake.angle"]


def test_the_joint_and_flap_angles_of_a_captive_case_change_the_loads():
    sim, vessel = _reference_sim()
    base = sim.captive({hs.flight.surge: 6.0})
    flap = sim.captive(hs.Captive({hs.flight.surge: 6.0}, {vessel.thing("flap_port", hs.Flap).angle: 0.1}))
    rake = sim.captive(hs.Captive({hs.flight.surge: 6.0}, {vessel.thing("rake", hs.Joint).angle: 0.05}))
    # A positive flap angle moves the trailing edge down: more lift (more negative Fz) on the foil.
    assert flap.loads.of(vessel.part("front_foil", hs.Foil)).wrench_body[2] < base.loads.of(vessel.part("front_foil", hs.Foil)).wrench_body[2]
    assert rake.loads.of(vessel.part("elevator", hs.Foil)).wrench_body[2] != pytest.approx(base.loads.of(vessel.part("elevator", hs.Foil)).wrench_body[2])


def test_a_captive_case_with_a_rotation_rate_reports_the_straight_wake():
    sim, _ = _reference_sim()
    out = sim.captive({hs.flight.surge: 6.0, hs.flight.yaw_rate: 0.1})
    assert out.health == ("captive: rotation rate with a straight wake",)
    assert [line.kind for line in out.health_lines] == [simulator.ROTATION_WITH_STRAIGHT_WAKE_KIND]


def test_part_loads_add_up_to_the_total_and_strips_to_the_part():
    sim, vessel = _reference_sim()
    out = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0, hs.flight.heave: 0.2}, duration_s=0.02))
    parts = [out.loads.of(part) for part in vessel.lifting_parts()]
    np.testing.assert_allclose(sum(p.wrench_body for p in parts), out.total_wrench_body, atol=1e-9)
    front = out.loads.of(vessel.part("front_foil", hs.Foil))
    np.testing.assert_allclose(front.strip_force_n.sum(axis=1), front.wrench_body[:, :3], atol=1e-9)
    with pytest.raises(hs.UnknownKeys, match="front_foil"):
        out.loads.of(hs.Foil("front_fol", sections=vessel.part("front_foil", hs.Foil).sections))


def test_fields_of_a_settled_result_are_the_steady_rings_and_the_straight_wake():
    # The wake rings, then the patch triangles of rule E (design 19.23): the front strut ends
    # 30 mm ahead of the front foil, one triangle with the circulation of the strut foot strip.
    sim, _ = _reference_sim()
    out = sim.captive({hs.flight.surge: 6.0})
    fields, lay = out.fields, sim.layout
    strips = len(lay.te_ring)
    foot = int(np.flatnonzero(lay.strip_part == lay.part_names.index("front_strut"))[-1])
    assert fields.corners.shape == lay.corners.shape and fields.gamma.shape == (len(lay.ring_part),)
    assert fields.wake_corners.shape == (strips + 1, 4, 3)
    np.testing.assert_array_equal(fields.wake_gamma[:strips], fields.gamma[lay.te_ring])
    assert fields.wake_gamma[strips] == fields.gamma[lay.te_ring[foot]]
    np.testing.assert_array_equal(fields.wake_corners[strips, 2], fields.wake_corners[strips, 3])
    assert fields.part_names == lay.part_names
    # 100 spans of the lattice of the front foil, along the onset flow -x. The foil is 0.8 m; each
    # half (the root is a flap end and a junction) has 8 strips of 0.4 / 8.25 m (least_strips 16)
    # and the lattice ends a quarter strip inside each tip.
    span = 0.8 - 2 * 0.25 * 0.4 / 8.25
    np.testing.assert_allclose(fields.wake_corners[:strips, 2] - fields.wake_corners[:strips, 1],
                               [[-100 * span, 0.0, 0.0]] * strips)
    with pytest.raises(ValueError, match="read-only"):
        fields.gamma[0] = 1.0


@pytest.mark.reference_slow
def test_a_long_gust_acts_as_the_heave_of_the_same_velocity():
    # A vertical gust of very long wavelength is a uniform water velocity (0, 0, -0.2): the onset
    # of a heave of +0.2 m/s. The wake differs (the gust does not move it), so not to round-off.
    sim, _ = _reference_sim()
    gust = hs.SineGust(amplitude_ms=(0.0, 0.0, -0.2), wavelength_m=1e6)
    with_gust = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.05, gust=gust))
    heave = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0, hs.flight.heave: 0.2}, duration_s=0.05))
    level = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.05))
    fz = [run.total_wrench_body[-1, 2] for run in (with_gust, heave, level)]
    assert fz[0] == pytest.approx(fz[1], rel=0.01) and abs(fz[0] - fz[2]) > 0.2 * abs(fz[1] - fz[2])


def test_gust_velocity_follows_its_definition():
    gust = hs.SineGust(amplitude_ms=(0.0, 0.0, 0.1), wavelength_m=2.0, along=(2.0, 0.0, 0.0), phase_rad=0.5)
    points = np.array([[0.0, 0.0, 0.0], [0.5, 3.0, 1.0], [1.0, 0.0, 0.0]])
    expected = 0.1 * np.cos(2.0 * np.pi * points[:, 0] / 2.0 + 0.5)
    np.testing.assert_allclose(gust.velocity_ms(points)[:, 2], expected, atol=1e-15)
    np.testing.assert_allclose(gust.velocity_ms(points)[:, :2], 0.0)


def test_a_march_fault_gives_the_steps_before_it_and_the_fault_line(monkeypatch):
    sim, _ = _reference_sim()
    real = engines.march

    def with_a_nan(layout, inputs, settings, **kwargs):
        nu = np.array(inputs.nu)
        nu[3, 2] = np.nan
        return real(layout, type(inputs)(nu, inputs.angles, inputs.gust), settings, **kwargs)

    monkeypatch.setattr(engines, "march", with_a_nan)
    out = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.05))
    assert out.time_s is not None and out.time_s.shape == (3,) and out.total_wrench_body.shape == (3, 6)
    # Ruling H16: the fault record is read by `kind.fault`, not by its place.
    (fault,) = [line for line in out.health_lines if line.kind.fault]
    assert (fault.origin, fault.step) == ("step", 3)


def test_a_fault_at_step_0_of_a_march(monkeypatch):
    """Design 19.46, review focus 4: a fault at the first step of a march gives a result with no
    step, and the fault line has the step 0 (the row of a march from rest, ruling H3)."""
    sim, _ = _reference_sim()
    real = engines.march

    def with_a_nan(layout, inputs, settings, **kwargs):
        nu = np.array(inputs.nu)
        nu[0, 0] = np.nan
        return real(layout, type(inputs)(nu, inputs.angles, inputs.gust), settings, **kwargs)

    monkeypatch.setattr(engines, "march", with_a_nan)
    result = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.02))
    assert result.time_s is not None and len(result.time_s) == 0
    assert "step 0: fault, not a number in nu" in result.health
    (fault,) = [line for line in result.health_lines if line.kind.fault]
    assert (fault.origin, fault.step) == ("step", 0)


def test_build_refuses_a_mesh_of_another_shape_and_accepts_an_unchecked_mesh():
    # Task 7 (design 6.6): the build compares the shape id of the mesh with the shape id of the
    # craft. A section of another chord is another shape: the error names the shape layer.
    vessel, mesh = _reference_mesh()
    other = _edited(vessel, lambda doc: _set_records(doc, "Section", None, chord_m=0.11))
    with pytest.raises(hs.InvalidDefinition, match="the shape layer differs") as error:
        hs.build(other, mesh, dataclasses.replace(mesh.solve, engine="reference"))
    assert error.value.data["layer"] == "shape" and error.value.data["field"] == "mesh"
    assert error.value.data["mesh_shape"] == mesh.shape_id == vessel.ids.shape
    assert error.value.data["craft_shape"] == other.ids.shape != vessel.ids.shape
    unchecked = hs.mesh_unchecked(vessel, mesh.solve)
    assert hs.build(vessel, unchecked, dataclasses.replace(unchecked.solve, engine="reference")).id == hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference")).id


def _edited(craft, edit):
    """`craft` made again from its document after `edit(doc)`."""
    doc = hs.to_document(craft)
    edit(doc)
    return hs.from_document(doc)


def _set_records(doc, kind, name, **fields):
    """Set `fields` in each record of the type `kind` (with the name `name`, or any name for
    None) of `doc`, at each depth: a joint is in the chain of each part on it."""
    if isinstance(doc, dict):
        if doc.get("type") == kind and name in (None, doc.get("name")):
            doc.update(fields)
        for value in doc.values():
            _set_records(value, kind, name, **fields)
    elif isinstance(doc, list):
        for value in doc:
            _set_records(value, kind, name, **fields)


_RADAR = {"type": "HeightRadar", "name": "radar", "position_m": [0.5, 0.0, -0.3]}
_OPEN_WATER = {"type": "OpenWater", "kt": [0.5, -0.3, 0.0, 0.0], "kq": [0.05, -0.03, 0.0, 0.0],
               "j_range": [0.2, 1.2]}

_SAME_SHAPE = {
    "the name of the craft": lambda doc: doc.update(name="other"),
    "a mass of the body": lambda doc: doc["body"].update(mass_kg=71.0),
    "a time constant": lambda doc: _set_records(doc, "FirstOrder", "rake", time_constant_s=0.07),
    "a radar": lambda doc: doc["parts"].append(dict(_RADAR)),
    "the place and the travel of a joint": lambda doc: _set_records(
        doc, "Joint", "rake", at_m=[-0.84, 0.0, 0.01], limits_rad=[-0.3, 0.3]),
    "the travel of a flap": lambda doc: _set_records(doc, "Flap", "flap_port",
                                                     limits_rad=[-0.3, 0.3]),
    "a propeller": lambda doc: _set_records(doc, "Propeller", "prop", position_m=[0.1, 0.0, 0.2],
                                            open_water=dict(_OPEN_WATER)),
    "a point mass on a joint": lambda doc: doc["parts"].append(
        {"type": "PointMass", "name": "ballast", "mass_kg": 1.5, "position_m": [-1.1, 0.0, 0.0],
         "on": next(part["on"] for part in doc["parts"] if part.get("on") is not None)}),
}
"""Edits of the reference boat that keep its shape: each layer but the shape."""


@pytest.mark.parametrize("edit", list(_SAME_SHAPE))
def test_a_mesh_is_good_for_a_craft_with_the_same_shape(edit):
    # Task 7 (design 6.6): a mesh reads the shape layer only. The mesh of the edited craft is the
    # mesh of the reference boat, bit for bit, and the build accepts the mesh of the boat.
    vessel, mesh = _reference_mesh()
    other = _edited(vessel, _SAME_SHAPE[edit])
    assert other.ids.shape == vessel.ids.shape and other.id != vessel.id
    again = hs.mesh_unchecked(other, mesh.solve)
    assert again.made_by == mesh.made_by
    assert again.report.document() == mesh.report.document()
    assert (again.junctions, again.junction_notes, again.snapped_ends) == (
        mesh.junctions, mesh.junction_notes, mesh.snapped_ends)
    assert dict(again.part_meshes) == dict(mesh.part_meshes)
    for name, lattice in mesh.lattices.items():
        for field in dataclasses.fields(lattice):
            a, b = getattr(lattice, field.name), getattr(again.lattices[name], field.name)
            assert np.asarray(a).tobytes() == np.asarray(b).tobytes(), (name, field.name)
    for name, loft in mesh.lofts.items():
        for field in dataclasses.fields(loft):
            a, b = getattr(loft, field.name), getattr(again.lofts[name], field.name)
            assert np.asarray(a).tobytes() == np.asarray(b).tobytes(), (name, field.name)
    sim = hs.build(other, mesh, dataclasses.replace(mesh.solve, engine="reference"))
    assert sim.craft is other and sim.mesh is mesh


def test_result_document_has_the_parts_by_name_and_the_made_by():
    sim, vessel = _reference_sim()
    case = hs.Captive({hs.flight.surge: 6.0})
    doc = sim.captive(case).document()
    assert doc["type"] == "Result" and doc["time_s"] is None
    assert [part["name"] for part in doc["parts"]] == [p.name for p in vessel.lifting_parts()]
    assert doc["made_by"]["case"] == hs.identity(hs.to_document(case))
    # The ids of a solve made apart with the same settings, not of the solve of the simulator.
    apart = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     engine="reference", free_surface="none")
    assert {key: doc["made_by"][key] for key in ("mesh", "flow", "viscous")} == {
        "mesh": apart.mesh_id, "flow": apart.flow_id, "viscous": apart.viscous_id}
    assert "mesh_plan" not in doc["made_by"] and "config" not in doc["made_by"]
    hs.identity(doc)  # plain data


# Fix round 1 of Task 5.


def test_a_flap_angle_law_in_degrees_is_refused():
    sim, boat = _reference_sim()
    flap = boat.thing("flap_port", hs.Flap).angle  # a law in degrees is refused
    with pytest.raises(hs.LooksLikeDegrees):
        sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, {flap: hs.Sine(0.0, 5.0, frequency_hz=1.0)},
                                     duration_s=0.3))


def test_a_law_on_the_rate_of_a_joint_is_refused():
    """Ruling T3 (amended): the rate stays a signal of the state and of the outputs; a joint owns
    its angle, so a captive or a prescribed case cannot set its rate. The error is that of an
    unknown key: it names the signal, and the known signals are the angles."""
    sim, boat = _reference_sim()
    rake = boat.thing("rake", hs.Joint)
    cases = (
        lambda: sim.captive(hs.Captive({hs.flight.surge: 6.0}, {rake.rate: 0.1})),
        lambda: sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, {rake.rate: hs.Hold(0.1)},
                                             duration_s=0.01)),
    )
    for case in cases:
        with pytest.raises(hs.UnknownKeys, match="unknown angle signal.*rake.rate") as caught:
            case()
        assert caught.value.data["keys"] == ["rake.rate"]
        known = [str(key) for key in caught.value.data["known"]]  # type: ignore[union-attr]
        assert "rake.angle" in known and all(key.endswith(".angle") for key in known)


def test_a_captive_angle_in_degrees_is_refused():
    p = hs.reference_boat()
    with pytest.raises(hs.LooksLikeDegrees):
        hs.Captive({hs.flight.surge: 6.0}, {p.thing("flap_port", hs.Flap).angle: 5.0})


def test_build_names_the_site_of_its_call_and_refuses_wrong_types():
    vessel, mesh = _reference_mesh()
    config = dataclasses.replace(mesh.solve, engine="reference")
    # Another shape (Task 7: a craft with another name only has the shape of the mesh).
    other = _edited(vessel, lambda doc: _set_records(doc, "Section", None, chord_m=0.11))
    with pytest.raises(hs.InvalidDefinition) as error:
        hs.build(other, mesh, config)  # the build call of this test
    assert error.value.data["site"] == f"{__file__}:{_line_of('# the build call of this test')}"
    with pytest.raises(hs.InvalidDefinition, match="craft"):
        hs.build(mesh, mesh, config)  # pyright: ignore[reportArgumentType]
    with pytest.raises(hs.InvalidDefinition, match="mesh"):
        hs.build(vessel, vessel, config)  # pyright: ignore[reportArgumentType]
    with pytest.raises(hs.InvalidDefinition, match="solve is Mesh, give Solve"):
        hs.build(vessel, mesh, mesh)  # pyright: ignore[reportArgumentType]


def _line_of(text):
    """The number of the first line of this file that holds `text`."""
    lines = Path(__file__).read_text().splitlines()
    return next(number for number, line in enumerate(lines, 1) if text in line)


def test_the_wake_length_of_the_configuration_reaches_the_march():
    vessel, mesh = _reference_mesh()
    case = hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.05)
    default_sim = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference"))
    short_sim = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, wake_length_m=0.1, engine="reference"))
    default, short = default_sim.prescribed(case), short_sim.prescribed(case)
    strips = len(default_sim.layout.te_ring)
    # 11 steps shed 10 rows, 0.03 m apart: all inside 2 lattice spans (1.552 m); 0.1 m keeps 3 or 4.
    # After the rows the fields hold one patch triangle: the front strut ends 30 mm ahead of the
    # front foil (design 19.23, rule E).
    assert divmod(len(default.fields.wake_gamma), strips) == (10, 1)
    assert divmod(len(short.fields.wake_gamma), strips) in ((3, 1), (4, 1))


def test_the_default_wake_of_the_reference_boat_reaches_two_lattice_spans_behind_the_last_surface():
    # Design 9.3: "a resolved wake of 1.5 to 2 spans behind the last surface". The reference boat
    # at zero joint angles: the foremost trailing edge is the strut, x = -0.01 - 0.10 = -0.11 m;
    # the aftmost are the elevator and the rudder, x = -0.85 - 0.08 = -0.93 m; the largest span
    # is the lattice of the front foil: 0.8 m less a free tip width of a quarter strip
    # (0.4 / 8.25 m, 8 strips in each half) at each tip, 0.7758 m. Default: 0.82 + 2 * 0.7758 =
    # 2.3715 m.
    sim, _ = _reference_sim()
    span = 0.8 - 2 * 0.25 * 0.4 / 8.25
    assert simulator.default_wake_length_m(sim.layout) == pytest.approx(0.82 + 2.0 * span, rel=1e-12)


def test_the_default_wake_of_a_single_wing_is_two_lattice_spans():
    # A flat rectangular wing, AR 6, chord 0.1 m (span 0.6 m), 4 x 12, dt = c / (4 U), 6 m/s: one
    # row is U dt = 0.025 m. The lattice span is 0.6 * 12 / 12.5 = 0.576 m (free tip width 0.25
    # of a strip at each tip). The newest row starts te_fraction U dt behind the trailing edge,
    # so the row k (newest 0) starts at (k + 0.2) 0.025 m: 2 spans (1.152 m) keep the rows 0 to 45.
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=4, spanwise=12, speed_ms=6.0)
    sim = hs.build(vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, engine="reference"))
    assert simulator.default_wake_length_m(sim.layout) == pytest.approx(1.152, rel=1e-12)
    run = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=59 * plan.dt_s))
    assert run.time_s is not None and len(run.time_s) == 60            # 59 rows shed
    assert len(run.fields.wake_gamma) == 46 * 12


def test_loads_of_refuses_a_key_that_is_not_a_lifting_part_of_the_vessel():
    sim, vessel = _reference_sim()
    out = sim.captive({hs.flight.surge: 6.0})
    names = "front_foil, front_strut, elevator, rudder"
    with pytest.raises(hs.UnknownKeys) as text:
        out.loads.of("front_foil")  # pyright: ignore[reportArgumentType, reportCallIssue]  # the text key of this test
    message = text.value.message
    assert "not the text 'front_foil'" in message and names in message
    assert f"{__file__}:{_line_of('# the text key of this test')}" in message
    assert text.value.data["nearest"] == ["front_foil"]
    with pytest.raises(hs.UnknownKeys, match=f"a Flap, not a lifting part.*{names}"):
        out.loads.of(vessel.thing("flap_port", hs.Flap))  # pyright: ignore[reportArgumentType, reportCallIssue]
    other = hs.Foil("front_foil", sections=vessel.part("elevator", hs.Foil).sections)
    with pytest.raises(hs.UnknownKeys, match="not the part 'front_foil' of the craft") as same_name:
        out.loads.of(other)
    assert names in same_name.value.message
    # An equal part (the same definition) is the same key (design rule 3: identity by value).
    same = hs.Foil("front_foil", sections=vessel.part("front_foil", hs.Foil).sections,
                   flaps=vessel.part("front_foil", hs.Foil).flaps)
    np.testing.assert_array_equal(out.loads.of(same).wrench_body,
                                  out.loads.of(vessel.part("front_foil", hs.Foil)).wrench_body)


# Stage 2b, the wake core (design 19.15).


def _flow(**fields):
    """The solve of the reference boat (dt 5 ms, 6 m/s, 4 to 10 m/s) with the flow `fields`."""
    # "none" unless `fields` gives it: the checks of stages 2 and 3 are in unbounded water (D1).
    fields = {"free_surface": "none", **fields}
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), **fields)


def test_lattice_wake_core_is_delta_v_of_the_source_and_refuses_a_value_below_zero():
    assert _flow().wake_core == 1.0                         # walree1999 §5.2: delta_v = 1.0
    assert _flow(wake_core=0).wake_core == 0.0              # no core: the law before
    for bad in (-0.5, float("nan"), float("inf")):
        with pytest.raises(hs.InvalidDefinition) as caught:
            _flow(wake_core=bad)
        assert caught.value.data["field"] == "wake_core"
        assert "test_simulator.py" in caught.value.message
    with pytest.raises(hs.InvalidDefinition) as negative:
        _flow(wake_core=-0.5)
    assert negative.value.data["value"] == -0.5
    doc = hs.to_document(_flow(wake_core=0.5))
    assert doc["wake_core"] == 0.5
    assert hs.from_document(doc).wake_core == 0.5


def test_two_configurations_that_differ_in_wake_core_only_have_different_identities():
    vessel, mesh = _reference_mesh()
    with_core = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference"))
    without = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, wake_core=0.0, engine="reference"))
    assert with_core.id != without.id
    assert "wake_core" in " ".join(hs.compare(with_core.document(), without.document()))


def test_one_part_gives_the_same_result_for_each_wake_core():
    # Design 19.15, item 3: the wake of a part has no core on its own points, so a lifting part
    # alone gives the same floats for each delta_v.
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=4, spanwise=8, speed_ms=6.0)
    mesh = hs.mesh(vessel, plan)
    motion = {hs.flight.surge: 6.0, hs.flight.heave: 0.3}
    captive, prescribed = [], []
    for factor in (0.0, 1.0, 2.0):
        sim = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, wake_core=factor, engine="reference"))
        captive.append(sim.captive(motion))
        prescribed.append(sim.prescribed(hs.Prescribed(motion, duration_s=19 * plan.dt_s)))
    assert prescribed[0].time_s is not None and len(prescribed[0].time_s) == 20
    for runs in (captive, prescribed):
        for other in runs[1:]:
            assert np.array_equal(other.total_wrench_body, runs[0].total_wrench_body)
            assert np.array_equal(other.fields.gamma, runs[0].fields.gamma)


def test_prescribed_gives_the_wake_core_of_the_configuration_to_the_march(monkeypatch):
    real, seen = engines.march, []

    def spy(*args, **kwargs):
        seen.append(inspect.signature(real).bind(*args, **kwargs).arguments["settings"].wake_core)
        return real(*args, **kwargs)

    monkeypatch.setattr(engines, "march", spy)
    vessel, mesh = _reference_mesh()
    case = hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.005)
    for factor in (0.0, 1.5):
        hs.build(vessel, mesh, dataclasses.replace(mesh.solve, wake_core=factor, engine="reference")).prescribed(case)
    assert seen == [0.0, 1.5]


# The free wake (design 19.31; task 7 of plan 2026-11-25-free-ring-wake).


def test_lattice_free_wake_m_is_0_by_default_and_refuses_a_value_that_is_not_a_length():
    assert _flow().free_wake_m == 0.0
    assert _flow(free_wake_m=None).free_wake_m is None
    assert _flow(free_wake_m=math.inf).free_wake_m == math.inf
    with pytest.raises(hs.InvalidDefinition, match="free_wake_m") as refusal:
        _flow(free_wake_m=-1.0)
    # The text names no design section and no stage.
    assert str(refusal.value).startswith(
        "Solve: free_wake_m=-1.0 is not None, 0 or a length in m, or math.inf, declared at ")
    # Added: the owner, the field, the value and the site of the refusal.
    for bad in (-1.0, math.nan, "inf"):
        with pytest.raises(hs.InvalidDefinition) as caught:
            hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     free_wake_m=bad)  # pyright: ignore[reportArgumentType]
        data = caught.value.data
        assert data["owner"] == "Solve" and data["field"] == "free_wake_m"
        assert data["value"] is bad                         # the value as given (also nan)
        assert str(data["site"]).startswith(f"{__file__}:")
        assert caught.value.message.startswith("Solve")
        assert "test_simulator.py" in caught.value.message
    assert isinstance(_flow(free_wake_m=1).free_wake_m, float)


@pytest.mark.parametrize("value", [0.0, 0.4, math.inf, None])
def test_free_wake_m_goes_through_a_document(value):
    config = _flow(free_wake_m=value)
    text = json.dumps(hs.to_document(config), allow_nan=False)
    assert hs.from_document(json.loads(text)) == config


def test_the_flow_id_leaves_out_free_wake_m_at_its_default_and_keeps_none():
    # The default 0.0 (the free wake) is not in the canonical text, as each field at its
    # default; None (the wake of design 19.25) is, so the two have two flow ids.
    doc = hs.to_document(_flow())
    del doc["free_wake_m"]
    assert hs.from_document(doc) == _flow()
    assert hs.from_document(doc).flow_id == _flow().flow_id != _flow(free_wake_m=None).flow_id
    assert _flow(free_wake_m=None).mesh_id == _flow().mesh_id


def test_the_identity_of_a_document_is_the_identity_of_its_read_value_written_again():
    default = hs.to_document(_flow())
    no_field = hs.to_document(_flow())
    del no_field["free_wake_m"]
    for doc in (default, no_field):
        assert hs.identity(doc) == hs.identity(hs.to_document(hs.from_document(doc)))


def test_free_wake_m_inf_is_the_text_inf_in_a_document():
    # Added: JSON has no infinity, so `math.inf` is the text "inf"; a number and None are as they
    # are; another text is refused by the check of `hs.Solve`.
    docs = {value: hs.to_document(_flow(free_wake_m=value)) for value in (math.inf, 0.4, None)}
    assert [doc["free_wake_m"] for doc in docs.values()] == ["inf", 0.4, None]
    bad = {**docs[0.4], "free_wake_m": "infinity"}
    with pytest.raises(hs.InvalidDefinition) as caught:
        hs.from_document(bad)
    assert caught.value.data["field"] == "free_wake_m"


def test_two_configurations_that_differ_in_free_wake_m_only_have_different_identities():
    # None against the default, on the reference boat (as the test of wake_core).
    vessel, mesh = _reference_mesh()
    free = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference"))
    fixed = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, free_wake_m=None, engine="reference"))
    assert free.id != fixed.id
    assert "free_wake_m" in " ".join(hs.compare(free.document(), fixed.document()))
    # The default is the free wake (0.0): it has its own identity, not the one of None.
    same = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, free_wake_m=0.0, engine="reference"))
    assert same.id == free.id
    assert same.id != fixed.id
    # A document at the default and a document with no field are one solve: no line.
    bare = free.document()
    del bare["solve"]["free_wake_m"]
    assert hs.compare(free.document(), bare) == []


def test_prescribed_gives_free_wake_m_to_the_march(monkeypatch):
    # As test_prescribed_gives_the_wake_core_of_the_configuration_to_the_march: the settings
    # that `march` gets have the free_wake_m of the configuration.
    real, seen = engines.march, []

    def spy(*args, **kwargs):
        seen.append(inspect.signature(real).bind(*args, **kwargs).arguments["settings"].free_wake_m)
        return real(*args, **kwargs)

    monkeypatch.setattr(engines, "march", spy)
    vessel, mesh = _reference_mesh()
    case = hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.005)
    for value in (0.4, None):
        hs.build(vessel, mesh, dataclasses.replace(mesh.solve, free_wake_m=value, engine="reference")).prescribed(case)
    hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference")).prescribed(case)
    assert seen == [0.4, None, 0.0]


def test_a_captive_case_does_not_change_with_free_wake_m():
    # Reference boat, reference engine: the part wrenches of a captive case with free_wake_m=None
    # and with the default have the same bytes (design 19.31, rule 7: the captive solve keeps a
    # straight wake).
    vessel, mesh = _reference_mesh()
    motion = {hs.flight.surge: 6.0, hs.flight.heave: 0.2, hs.flight.sway: 0.5}
    results = [hs.build(vessel, mesh, dataclasses.replace(mesh.solve, free_wake_m=value, engine="reference")).captive(motion)
               for value in (None, 0.0, math.inf)]
    for other in results[1:]:
        for part in vessel.lifting_parts():
            assert other.loads.of(part).wrench_body.tobytes() == results[0].loads.of(part).wrench_body.tobytes()


# The settings of the reference boat case of `scripts/validate_stage2a.py` (`BOAT_DT_S`,
# `BOAT_SPEED_MS`, `BOAT_SPEED_RANGE_MS`): a test does not import the script.
BOAT_DT_S = 0.005
BOAT_SPEED_MS = 6.0
BOAT_SPEED_RANGE_MS = (4.0, 10.0)


def _elevator_fx_fz(front_strips, wake_core):
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=BOAT_DT_S, reference_speed_ms=BOAT_SPEED_MS,
                    speed_range_ms=BOAT_SPEED_RANGE_MS, free_surface="none")
    plan = plan.with_part("front_foil", least_strips=front_strips)
    plan = plan.with_part("elevator", least_strips=16)
    config = dataclasses.replace(plan, wake_core=wake_core, engine="reference")
    sim = hs.build(vessel, hs.mesh(vessel, plan), config)
    out = sim.captive({hs.flight.surge: BOAT_SPEED_MS})
    wrench = out.loads.of(vessel.part("elevator", hs.Foil)).wrench_body
    return float(wrench[0]), float(wrench[2])


def test_the_elevator_load_of_the_reference_boat_holds_when_the_front_foil_strips_change():
    # Design 19.15, "What it gives": captive at 6 m/s, 12, 16 and 20 strips on the front foil and
    # 16 on the elevator. The values are those of the prototype (with the core) and of `main`
    # (with no core). The band of 1.5 % has no source: it pins the measured spread of 0.8 %.
    # The elevator Fx pins the core at the segment middles (the loads): 1.6135, 1.6323, 1.6380 N
    # with the core (spread 1.5 %), 1.3222, 1.2639, 1.0017 N with `wake_core` 0 (26.8 %). The
    # limit of 3 % on its spread has no source: it pins the measured spread.
    strips = (12, 16, 20)
    cored_fx, cored = np.array([_elevator_fx_fz(m, 1.0) for m in strips]).T
    plain_fx, plain = np.array([_elevator_fx_fz(m, 0.0) for m in strips]).T
    assert np.all(np.abs(cored / cored.mean() - 1.0) <= 0.015), cored
    np.testing.assert_allclose(cored, [74.82, 75.27, 75.40], rtol=0.0, atol=0.5)
    np.testing.assert_allclose(plain, [65.81, 55.88, 57.27], rtol=0.0, atol=0.05)
    assert np.ptp(plain) / plain.mean() > 0.10, plain
    np.testing.assert_allclose(cored_fx, [1.6135, 1.6323, 1.6380], rtol=0.0, atol=0.02)
    assert np.ptp(cored_fx) / cored_fx.mean() < 0.03, cored_fx
    assert np.ptp(plain_fx) / plain_fx.mean() > 0.10, plain_fx


# Design 19.17, rules A and B: the free tip width at free ends only, `least_strips` 8 for a strut.


def test_the_craft_have_the_rings_of_design_19_17():
    vessel, mesh = _reference_mesh()                       # hs.mesh: no gate fails
    strips = [mesh.of(part).eta.size - 1 for part in vessel.lifting_parts()]
    assert strips == [16, 8, 16, 8]
    rings = {"reference": sum(lat.collocation.shape[0] * lat.collocation.shape[1]
                              for lat in mesh.lattices.values())}
    for craft in ("minipoc", "kitefoil"):
        project = typed_project(craft)
        made = hs.mesh(project.craft, project.solve)
        rings[craft] = sum(lat.collocation.shape[0] * lat.collocation.shape[1]
                           for lat in made.lattices.values())
    assert rings == {"reference": 160, "minipoc": 216, "kitefoil": 195}


# Design 19.17, rule C: the junction core of the loads (no source; the reference is the flat T).

TEE_MOTION = {hs.flight.surge: 6.0, hs.flight.heave: 0.2, hs.flight.sway: 0.5}


def _tee_loads(gap_m, wake_core=1.0):
    vessel, mesh = tee(gap_m)
    sim = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, wake_core=wake_core, engine="reference"))
    out = sim.captive(TEE_MOTION)
    return (out.loads.of(vessel.part("foil", hs.Foil)).wrench_body,
            out.loads.of(vessel.part("strut", hs.Strut)).wrench_body)


def test_a_strut_on_a_foil_with_a_gap_gets_the_loads_of_the_conformal_junction():
    # The flat T of design 19.17, measure 2. With no gap the foot segments of the strut are on
    # the junction segments of the foil (the reference). Design 19.23, rule F: a gap of 2 mm is
    # closed by the foot snap, so the T with the gap gets the loads of no gap, with the junction
    # core and with no core (before the snap: strut Fz +0.291 N with the core, above 40 N with
    # no core, the pair force of design 19.17).
    for gap_m in (0.0, 0.002):
        foil, strut = _tee_loads(gap_m)
        assert foil[2] == pytest.approx(-231.436, abs=0.05), gap_m
        assert strut[2] == pytest.approx(-0.026, abs=0.05), gap_m
        assert strut[1] == pytest.approx(-307.096, abs=0.05), gap_m
        _, strut = _tee_loads(gap_m, wake_core=0.0)
        assert strut[2] == pytest.approx(-0.015, abs=0.05), gap_m


def test_the_sum_of_a_strut_and_its_foil_does_not_move_with_the_junction_core():
    # Design 19.17, rule C, item 3: the pair radius keeps the sum. This holds for the flat T,
    # where the nodes of the two junction lines are in line; where they are not, the sum of no
    # junction core moves with the place of the nodes (design 19.18, correction 7). With the
    # foot snap (design 19.23, rule F; the gap of 2 mm is closed): -231.462 N with the junction
    # core, -231.403 N with no junction core and the wake core (`captive_solve` with
    # `junction_core` 0); before the snap -231.289 N and -231.251 N. `wake_core` 0 also removes
    # the wake core: -230.863 N (before the snap -230.708 N).
    with_core = sum(part[2] for part in _tee_loads(0.002))
    vessel, mesh = tee(0.002)
    config = dataclasses.replace(mesh.solve, engine="reference")
    lay = hs.build(vessel, mesh, config).layout
    nu = np.array([TEE_MOTION.get(quantity, 0.0) for quantity in BODY_VELOCITIES])
    out = simulator.captive_solve(lay, config, nu, {}, simulator.largest_span_m(lay),
                                  junction_core=0.0).loads
    without = float(out.total_wrench[2])
    assert with_core == pytest.approx(-231.462, abs=0.05)
    assert without == pytest.approx(-231.403, abs=0.05)
    assert abs(with_core - without) < 0.1, (with_core, without)


def test_the_reference_boat_with_sway():
    # Design 19.17, "Expected numbers". With no sway a strut in the plane of symmetry carries no
    # load: the values of design 19.16. With a sway: the values with the foot snap of design
    # 19.23, rule F (the front strut foot moves 4.34 mm down onto the front foil lattice), and
    # rule E (the front strut ends 30 mm ahead of the foil: its wake starts at the foil corner,
    # with a patch). Before rule E: front foil Fz -601.489, strut Fy -311.302, strut Fz 0.013,
    # rudder Fy -191.716, elevator Fz 80.336, total Fy -504.549, Fz -521.214, Mz 177.781.
    sim, vessel = _reference_sim()
    still = sim.captive({hs.flight.surge: 6.0})
    assert still.loads.of(vessel.part("front_foil", hs.Foil)).wrench_body[2] == pytest.approx(-595.689, abs=0.05)
    assert still.loads.of(vessel.part("elevator", hs.Foil)).wrench_body[2] == pytest.approx(75.269, abs=0.05)
    assert still.total_wrench_body[4] == pytest.approx(10.741, abs=0.05)
    out = sim.captive({hs.flight.surge: 6.0, hs.flight.sway: 0.5})
    strut = out.loads.of(vessel.part("front_strut", hs.Strut)).wrench_body
    assert out.loads.of(vessel.part("front_foil", hs.Foil)).wrench_body[2] == pytest.approx(-600.997, abs=0.05)
    assert strut[1] == pytest.approx(-312.086, abs=0.05)
    assert strut[2] == pytest.approx(0.081, abs=0.05)
    assert out.loads.of(vessel.part("rudder", hs.Strut)).wrench_body[1] == pytest.approx(-192.618, abs=0.05)
    assert out.loads.of(vessel.part("elevator", hs.Foil)).wrench_body[2] == pytest.approx(77.728, abs=0.05)
    total = out.total_wrench_body
    assert total[1] == pytest.approx(-505.600, abs=0.05)
    assert total[2] == pytest.approx(-523.345, abs=0.05)
    assert total[5] == pytest.approx(178.554, abs=0.05)


# Design 19.19, decision 2 and design 19.21: the force check is a diagnostic value for the record
# (`force_check_differences`), with no limit and no health line. The scale is the sum over the
# parts of the sizes of their free-stream forces (design 19.20, correction 1; no source).

MEASURED_BOAT_PERCENT = 1093.09
"""The reference boat (default plan, surge 6 m/s, sway 0.5 m/s) with neither core: the force
check of the front foil. The snapped strut foot (design 19.23, rule F) is a fraction of a
millimetre from the junction segments of the foil, and with no core the pair forces are large
(design 19.23: "the snap needs rule C"). Before rule E (design 19.23): 968.12 %. Before the
snap the large value was that of the flat T with a gap of 2 mm and neither core (foil 9.758 %);
the snap closes that gap (strut 0.203 %)."""


def _largest_difference(vessel, mesh, motion, angles=None, config=None, junction_core=None):
    """The part and the percent of the largest difference of `force_check_differences` of the
    captive solve of `motion` (a mapping of flight quantities), or None when there is no check."""
    config = dataclasses.replace(config or mesh.solve, engine="reference")
    lay = hs.build(vessel, mesh, config).layout
    nu = np.array([motion.get(quantity, 0.0) for quantity in BODY_VELOCITIES])
    solved = simulator.captive_solve(lay, config, nu, angles or {}, simulator.largest_span_m(lay),
                                     junction_core=junction_core)
    difference = simulator.force_check_differences(lay, solved.geometry, solved.gamma,
                                                   solved.junction.lead, nu,
                                                   solved.loads.part_wrench, config.density_kgm3)
    if difference is None:
        return None
    assert difference.shape == (len(lay.part_names),)
    worst = int(np.argmax(difference))
    return lay.part_names[worst], 100.0 * float(difference[worst])


BOAT_JUNCTION_LINE = (
    "wake_core 0 with a junction (front_strut on front_foil, rudder on elevator): the loads at "
    "the junction have no core and are not valid (design 19.23)"
)


def test_the_force_check_gives_no_health_line():
    # Design 19.21: a case with a large force check value gets no line from the force check in
    # `Simulator.captive`; the value stays in `force_check_differences`. The large case is the
    # reference boat with neither core (`wake_core` 0; design 19.23, rule F): its one line is
    # that of `wake_core` 0 with a junction (ruling R11), not a force check line. The reference
    # boat with the cores: no line.
    sway = {hs.flight.surge: 6.0, hs.flight.sway: 0.5}
    vessel, mesh = _reference_mesh()
    config = dataclasses.replace(mesh.solve, wake_core=0.0, engine="reference")
    assert hs.build(vessel, mesh, config).captive(sway).health == (BOAT_JUNCTION_LINE,)
    found = _largest_difference(vessel, mesh, sway, config=config)
    assert found is not None and found[0] == "front_foil"
    assert found[1] == pytest.approx(MEASURED_BOAT_PERCENT, abs=0.02)
    sim, _ = _reference_sim()
    assert sim.captive(sway).health == ()


def test_wake_core_0_with_a_junction_gives_a_health_line():
    # Ruling R11 (design 19.23): `wake_core` 0 on a mesh with junction records gives one health
    # line on each captive and each prescribed result; the loads are computed as before. The
    # default `wake_core` and a lone wing with `wake_core` 0 give no line.
    from helpers import lone_wing

    vessel, mesh = _reference_mesh()
    plain = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, wake_core=0.0, engine="reference"))
    sway = {hs.flight.surge: 6.0, hs.flight.sway: 0.5}
    assert plain.captive(sway).health == (BOAT_JUNCTION_LINE,)
    turn = {**sway, hs.flight.yaw_rate: 0.1}
    assert plain.captive(turn).health == (simulator.ROTATION_WITH_STRAIGHT_WAKE,
                                          BOAT_JUNCTION_LINE)
    march = plain.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.02))
    assert march.health == (BOAT_JUNCTION_LINE,)
    sim, _ = _reference_sim()
    assert sim.captive(sway).health == ()
    assert sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.02)).health == ()
    wing, wing_mesh = lone_wing(16)
    lone = hs.build(wing, wing_mesh, dataclasses.replace(wing_mesh.solve, wake_core=0.0, engine="reference"))
    assert lone.captive({hs.flight.surge: 6.0, hs.flight.heave: 0.42}).health == ()
    assert lone.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.02)).health == ()
    tee_vessel, tee_mesh = tee(0.002)
    on_tee = hs.build(tee_vessel, tee_mesh, dataclasses.replace(tee_mesh.solve, wake_core=0.0, engine="reference"))
    tee_line = ("wake_core 0 with a junction (strut on foil): the loads at the junction have no "
                "core and are not valid (design 19.23)")
    assert on_tee.captive(TEE_MOTION).health == (tee_line,)


def test_wake_core_0_with_a_snapped_end_and_no_record_gives_the_health_line():
    # Ruling R16: the line is made when the mesh has a snapped junction end, with a record or
    # with a note only. The strut is on a hinge frame: its foot is snapped onto the foil and
    # gets a note and no record (final review of the branch, `probe_weld`, b: foil Fz -947 N
    # with the cores, -1610 N with `wake_core` 0). A craft with no junction gets no line.
    from helpers import AF, BODY_PART, lone_wing

    hinge = hs.Joint("rake", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))
    foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.14, AF)
                                          for y_m in (-0.4, 0.0, 0.4)))
    strut = hs.Strut("strut", sections=(hs.Section((-0.01, 0.0, 0.0), 0.1, AF),
                                        hs.Section((-0.01, 0.0, 0.448), 0.1, AF)), on=hinge,
                     ends_on={"last": foil})
    vessel = hs.Craft("hinged_tee", [foil, strut], body=BODY_PART,
                      actuators=[hs.FirstOrder("rake", hinge, 0.05)])
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    mesh = hs.mesh_unchecked(vessel, plan)
    assert mesh.junctions == ()
    assert mesh.junction_notes == ("strut end 1: foil is on another frame, no wake rule",)
    no_core = dataclasses.replace(mesh.solve, wake_core=0.0, engine="reference")
    line = ("wake_core 0 with a junction (strut on foil): the loads at the junction have no "
            "core and are not valid (design 19.23)")
    sim = hs.build(vessel, mesh, no_core)
    assert sim.captive(TEE_MOTION).health == (line,)
    assert sim.prescribed(hs.Prescribed(TEE_MOTION, duration_s=0.01)).health == (line,)
    assert hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference")).captive(TEE_MOTION).health == ()
    wing, wing_mesh = lone_wing(16)
    lone = hs.build(wing, wing_mesh, dataclasses.replace(wing_mesh.solve, wake_core=0.0,
                                                         engine="reference"))
    assert lone.captive({hs.flight.surge: 6.0, hs.flight.heave: 0.42}).health == ()


def test_no_force_check_value_for_one_part_a_rotation_rate_or_no_free_stream():
    from helpers import lone_wing

    wing, wing_mesh = lone_wing(16)
    assert _largest_difference(wing, wing_mesh, {hs.flight.surge: 6.0, hs.flight.heave: 0.42}) \
        is None
    vessel, mesh = _reference_mesh()
    turn = {hs.flight.surge: 6.0, hs.flight.sway: 0.5, hs.flight.yaw_rate: 0.1}
    assert _largest_difference(vessel, mesh, turn) is None
    sim, _ = _reference_sim()
    assert sim.captive(turn).health == (simulator.ROTATION_WITH_STRAIGHT_WAKE,)
    # No free stream: a captive case refuses a speed of 0; the check of the solve at a body
    # velocity of 0 gives no value (no division by zero).
    with pytest.raises(hs.InvalidDefinition):
        hs.Captive({hs.flight.surge: 0.0})
    nu = np.array([6.0, 0.5, 0.0, 0.0, 0.0, 0.0])
    lay = sim.layout
    solved = simulator.captive_solve(lay, sim.solve, nu, {},
                                     simulator.largest_span_m(lay))
    with np.errstate(all="raise"):
        assert simulator.force_check_differences(lay, solved.geometry, solved.gamma,
                                                 solved.junction.lead, np.zeros(6),
                                                 solved.loads.part_wrench,
                                                 1025.0) is None
    # A T at incidence 0 with no sway (symmetric sections): each free-stream force is zero to
    # round-off, so the scale is at or below `FORCE_CHECK_FLOOR_N`.
    vessel, mesh = tee(0.002)
    assert _largest_difference(vessel, mesh, {hs.flight.surge: 6.0}) is None


def test_the_end_plate_thrust_stays():
    # Design 19.19, measure 1: a wing between two tip plates, 32 / 16 strips. The drag (the
    # force against the body velocity) with the narrow rule C is that of no junction core,
    # 4.582 N; rule C of design 19.17 gave 6.362 N. The band of 0.005 N has no source (the
    # expected numbers of design 19.19).
    from helpers import tip_plates

    vessel, mesh = tip_plates(32, 16)
    sim = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference"))
    out = sim.captive({hs.flight.surge: 6.0, hs.flight.heave: 0.42})
    velocity = np.array([6.0, 0.0, 0.42])
    drag = -float(out.total_wrench_body[:3] @ velocity) / float(np.linalg.norm(velocity))
    assert drag == pytest.approx(4.582, abs=0.005)


def test_the_force_check_differences_with_and_without_the_junction_core():
    # `force_check_differences` with the narrow rule C (`junction_core` None) and with
    # `junction_core` 0 (the wake core stays): the values of record item 12. The reference boat
    # at the default plan with a sway of 0.25 and 0.5 m/s, the flat T with a gap of 2 mm, with
    # the foot snap of design 19.23, rule F (before it: 0.32, 0.49, front_foil 6.69, 0.22, foil
    # 9.51 %), and rule E (the free-stream force from the start corners of the wake; before it
    # 0.33, 0.50, front_foil 1036.25 %). With no junction core the snapped foot of the boat is a
    # fraction of a millimetre from the junction segments of the foil: a large value (design
    # 19.23, "the snap needs rule C").
    reference = _reference_mesh()
    for (vessel, mesh), motion, core, part, expected in (
        (reference, {hs.flight.surge: 6.0, hs.flight.sway: 0.25}, None, "front_strut", 0.17),
        (reference, {hs.flight.surge: 6.0, hs.flight.sway: 0.5}, None, "front_strut", 0.29),
        (reference, {hs.flight.surge: 6.0, hs.flight.sway: 0.5}, 0.0, "front_foil", 1041.37),
        (tee(0.002), TEE_MOTION, None, "strut", 0.22),
        (tee(0.002), TEE_MOTION, 0.0, "strut", 0.21),
    ):
        found = _largest_difference(vessel, mesh, motion, junction_core=core)
        assert found is not None and found[0] == part, (motion, core, found)
        assert found[1] == pytest.approx(expected, abs=0.02), (motion, core, found)


def test_the_force_check_with_a_joint_angle():
    # `free_stream_force` reads the start corners of the wake (`junction.lead`), which the joint
    # angles move. The reference boat with a yaw angle of 0.2 rad and no sway: the rudder has the
    # largest difference, 0.29 % (final review probe), and the case has no health line.
    sim, vessel = _reference_sim()
    angles = {vessel.thing("yaw", hs.Joint).angle: 0.2}
    assert sim.captive(hs.Captive({hs.flight.surge: 6.0}, angles)).health == ()
    found = _largest_difference(*_reference_mesh(), {hs.flight.surge: 6.0}, angles=angles)
    assert found is not None and found[0] == "rudder"
    assert found[1] == pytest.approx(0.29, abs=0.02)


def test_the_force_check_where_the_part_forces_cancel():
    # The review case: the reference boat with no sway at a heave of -0.330 m/s, where the
    # front foil and the elevator have free-stream forces of about 160 N that cancel (total
    # 0.18 N). The scale of the size of the total gave "elevator ... 58.1 %"; the sum of the
    # part sizes gives about 0.03 %.
    vessel, mesh = _reference_mesh()
    for heave in (-0.330, -0.335, -0.336):
        found = _largest_difference(vessel, mesh, {hs.flight.surge: 6.0, hs.flight.heave: heave})
        assert found is not None, heave
        assert found[1] == pytest.approx(0.03, abs=0.01), (heave, found)
