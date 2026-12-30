"""The junction drag and the pod drag of the host (design 19.36). Each expected value is made in
the test by another path than the code: the formulas written out, the stations summed by hand,
the pose of a frame by `FrameTree.motion`."""

import dataclasses
from typing import Literal

import numpy as np
import pytest
from built_crafts import typed_project
from flight_craft import with_parts
from helpers import tip_plates

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.definition.parts import frame_of
from hydrosandbox.sea.frame import SeaFrame
from hydrosandbox.sim import body
from hydrosandbox.sim.appendages import (
    JUNCTION_NOT_A_STRUT_KIND,
    JUNCTION_THIN_STRUT_KIND,
    JunctionItem,
    appendage_loads,
    appendages,
    friction_free,
    friction_tripped,
    junction_coefficient,
    strut_loads,
    waterline_items,
)
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.sea_step import sea_steps, water_velocity
from hydrosandbox.solver.surface import Pose, pose_of

RHO, NU = 1025.0, 1.189e-6
FORWARD = np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.0])


def _made(vessel, solve=None):
    plan = solve or hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    mesh = hs.mesh(vessel, plan)
    return vessel, appendages(vessel, mesh, layout(vessel, mesh))


@pytest.fixture(scope="module")
def boat():
    return _made(hs.reference_boat())


@pytest.fixture(scope="module")
def minipoc():
    project = typed_project("minipoc")
    vessel = project.craft
    mesh = hs.mesh(vessel, project.solve)
    return vessel, appendages(vessel, mesh, layout(vessel, mesh))


@pytest.fixture(scope="module")
def kitefoil():
    project = typed_project("kitefoil")
    vessel = project.craft
    mesh = hs.mesh(vessel, project.solve)
    return vessel, appendages(vessel, mesh, layout(vessel, mesh))


def _zero_angles(vessel):
    return {signal: 0.0 for signal in frame_tree_of(vessel).joint_signals()}


def _viscous(transition: Literal["tripped", "free"] = "tripped"):
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), tables=(),
                    transition=transition, viscosity_m2s=NU)


def test_friction_lines():
    assert friction_tripped(1.904e6) == pytest.approx(0.00409, abs=5e-6)
    assert friction_free(1.904e6) == pytest.approx(0.00321, abs=5e-6)


def _laminar(re):
    return 1.327 / np.sqrt(re)


def _transition(re):
    return 0.074 / re**0.2 - 1700.0 / re


def _ittc(re):
    return 0.075 / (np.log10(re) - 2.0) ** 2


def test_the_friction_lines_above_the_crossing_keep_their_values():
    """Ruling F10: above the crossing of the laminar and the transition line (`Re` 4.87e5) the
    free value is the transition line, bit for bit; above `Re` 1e4 the tripped value is the
    ITTC 57 line, bit for bit. So the pod drag of the saved craft at 6 m/s does not change."""
    for re in (4.9e5, 6.348e5, 1.0e6, 1.904e6, 1.0e7):
        assert friction_free(re) == 0.074 / re**0.2 - 1700.0 / re
    for re in (1.0e4, 6.348e4, 1.904e6, 1.0e7):
        assert friction_tripped(re) == 0.075 / (float(np.log10(re)) - 2.0) ** 2


def test_the_free_line_is_the_larger_line_and_is_continuous_at_the_crossing():
    low, high = 1e5, 1e7  # bisection of laminar - transition (another path than the code)
    for _ in range(200):
        middle = np.sqrt(low * high)
        low, high = (middle, high) if _laminar(middle) > _transition(middle) else (low, middle)
    crossing = low
    print(f"\ncrossing Re {crossing:.6g}, C_F {_laminar(crossing):.6g}")
    assert crossing == pytest.approx(4.87e5, rel=1e-3)
    assert friction_free(crossing * (1 - 1e-9)) == pytest.approx(
        friction_free(crossing * (1 + 1e-9)), rel=1e-8
    )
    assert friction_free(crossing) == pytest.approx(0.00190, abs=5e-6)
    for re in (100.0, 1e4, 1e5, 2.8e5, 4.8e5):
        assert friction_free(re) == pytest.approx(_laminar(re), rel=1e-15, abs=0)
        assert friction_free(re) > 0.0


def test_the_tripped_line_has_a_floor_below_re_1e4():
    """A numerical floor against the singular point at `Re` 100 (ruling F10): the value at 1e4."""
    for re in (1e4 * (1 - 1e-9), 5e3, 100.0, 100.0 * (1 + 1e-9), 1.0, 1e-6):
        assert friction_tripped(re) == pytest.approx(0.01875, rel=1e-15, abs=0)
    assert friction_tripped(0.0) == 0.0 and friction_free(0.0) == 0.0


@pytest.mark.parametrize("transition", ["tripped", "free"])
def test_the_pod_drag_is_a_drag_at_low_speed(minipoc, transition):
    """Ruling F10: the pod of the MiniPOC has `force_x < 0` at each forward speed, also below the
    crossing of the free lines (1.53 m/s on this pod) and near the singular point of the ITTC 57
    line (`Re` 100); a speed of 0 gives no force and no error."""
    vessel, items = minipoc
    angles = _zero_angles(vessel)
    length = items.pods[0].length_m
    at_100 = 100.0 * NU / length
    speeds = (0.2, 0.5, 0.8, 1.2, 2.0, 6.0, at_100, at_100 * (1 + 1e-9), at_100 * (1 - 1e-9))
    for speed in speeds:
        nu = np.array([speed, 0.0, 0.0, 0.0, 0.0, 0.0])
        loads = appendage_loads(items, frame_tree_of(vessel), nu, angles, _viscous(transition), RHO)
        print(f"\n{transition} {speed:.6g} m/s: pod force_x {loads.pod_wrench[:, 0]}")
        assert np.all(np.isfinite(loads.pod_wrench))
        assert np.all(loads.pod_wrench[:, 0] < 0.0)
    still = appendage_loads(items, frame_tree_of(vessel), np.zeros(6), angles, _viscous(transition), RHO)
    assert not still.pod_wrench.any()


def test_the_junction_coefficient():
    assert junction_coefficient(0.18) == pytest.approx(0.5008, abs=1e-4)
    assert junction_coefficient(0.12) == pytest.approx(0.1948, abs=1e-4)
    assert junction_coefficient(0.05) == 0.0


def _hand_pod_area(pod):
    area = 0.0
    for (x0, r0), (x1, r1) in zip(pod.stations[:-1], pod.stations[1:], strict=True):
        area += np.pi * (r0 + r1) * np.hypot(x1 - x0, r1 - r0)
    return area


def test_the_pod_drag_of_the_minipoc(minipoc):
    vessel, items = minipoc
    assert len(items.pods) == 2
    item = items.pods[0]
    assert item.wetted_m2 == pytest.approx(0.0595, rel=2e-3)
    assert item.wetted_m2 == pytest.approx(_hand_pod_area(item.pod), rel=1e-12)
    assert item.length_m == pytest.approx(0.3774, abs=5e-5)
    assert item.diameter_m == pytest.approx(0.055, abs=5e-5)
    angles = _zero_angles(vessel)
    tripped = appendage_loads(items, frame_tree_of(vessel), FORWARD, angles, _viscous(), RHO)
    free = appendage_loads(items, frame_tree_of(vessel), FORWARD, angles, _viscous("free"), RHO)
    force = tripped.pod_wrench[0, :3]
    assert force[0] == pytest.approx(-4.97, rel=0.01)
    assert force[1] == pytest.approx(0.0, abs=1e-9) and force[2] == pytest.approx(0.0, abs=1e-9)
    ratio = free.pod_wrench[0, 0] / tripped.pod_wrench[0, 0]
    assert ratio == pytest.approx(0.00321 / 0.00409, rel=2e-3)


def _end_section(part, end):
    section = part.sections[0 if end == 0 else -1]
    return section.airfoil.thickness_ratio * section.chord_m, section.airfoil.thickness_ratio


def test_the_junctions_of_the_minipoc_and_the_boat(boat, minipoc):
    for (vessel, items), count in ((minipoc, 4), (boat, 2)):
        assert len(items.junctions) == count
        loads = appendage_loads(
            items, frame_tree_of(vessel), FORWARD, _zero_angles(vessel), _viscous(), RHO
        )
        for row, item in enumerate(items.junctions):
            thickness, ratio = _end_section(item.part, 1)
            want = 0.5 * RHO * 6.0**2 * thickness**2 * max(17.0 * ratio**2 - 0.05, 0.0)
            assert item.thickness_m == pytest.approx(thickness, rel=1e-12)
            assert loads.junction_wrench[row, 0] == pytest.approx(-want, rel=1e-9)
        assert loads.total[0] == pytest.approx(
            loads.junction_wrench[:, 0].sum() + loads.pod_wrench[:, 0].sum()
        )
    assert {item.part.name for item in minipoc[1].junctions} == {
        "front_strut_port",
        "front_strut_stbd",
        "rudder_port",
        "rudder_stbd",
    }


def test_a_junction_on_a_rake_frame_moves_with_it(minipoc):
    vessel, items = minipoc
    index = next(i for i, item in enumerate(items.junctions) if item.part.name == "rudder_port")
    item = items.junctions[index]
    signal = frame_tree_of(vessel).joint_signal(frame_of(item.part))
    assert signal is not None
    angles = _zero_angles(vessel)
    angles[signal] = 0.15
    loads = appendage_loads(items, frame_tree_of(vessel), FORWARD, angles, _viscous(), RHO)
    pose = frame_tree_of(vessel).motion(frame_of(item.part), angles)
    point = pose.rotation @ item.point_m + pose.position_m
    assert not np.allclose(point, item.point_m)
    force = loads.junction_wrench[index, :3]
    onset = -(FORWARD[:3])
    assert force @ onset > 0.0 and np.allclose(np.cross(force, onset), 0.0, atol=1e-9)
    assert loads.junction_wrench[index, 3:] == pytest.approx(np.cross(point, force), abs=1e-9)
    # The item at zero angles gives another arm.
    flat = appendage_loads(items, frame_tree_of(vessel), FORWARD, _zero_angles(vessel), _viscous(), RHO)
    assert not np.allclose(flat.junction_wrench[index, 3:], loads.junction_wrench[index, 3:])


def _pod_centre(pod):
    """The centre of volume of the stations (frusta, by the formula of a frustum), in body axes
    at zero joint angles: the axis goes from the nose along -x."""
    volume = moment = 0.0
    for (x0, r0), (x1, r1) in zip(pod.stations[:-1], pod.stations[1:], strict=True):
        h, sum_r = x1 - x0, r0 * r0 + r0 * r1 + r1 * r1
        part = np.pi * h / 3.0 * sum_r
        volume += part
        moment += part * (x0 + h * (r0 * r0 + 2.0 * r0 * r1 + 3.0 * r1 * r1) / (4.0 * sum_r))
    return np.array(pod.nose_m) - np.array([moment / volume, 0.0, 0.0])


def _side_loads(vessel, items, nu, angles, pose=None):
    """The side load of each pod by another path: the kinetic energy of the water. With `T` half of
    `nu . A nu`, the force is `-omega x dT/dv` and the moment `-omega x dT/domega - v x dT/dv`
    (`newman2018` section 4.13), and the viscous part is a sum over the slices of the axis."""
    out = []
    for item in items.pods:
        frame = frame_tree_of(vessel).motion(item.frame, angles)
        rotation, position = np.array(frame.rotation), np.array(frame.position_m)
        centre = rotation @ item.point_m + position

        def energy(value, rotation=rotation, centre=centre, item=item):
            local = np.concatenate([rotation.T @ (value[:3] + np.cross(value[3:], centre)),
                                    rotation.T @ value[3:]])
            return 0.5 * RHO * local @ item.added @ local

        slope = np.array([(energy(nu + e) - energy(nu - e)) / 2.0 for e in np.eye(6)])
        wrench = -np.concatenate([np.cross(nu[3:], slope[:3]),
                                  np.cross(nu[3:], slope[3:]) + np.cross(nu[:3], slope[:3])])
        for middle, radius in zip(item.slices.middle_m, item.slices.radius_m,
                                  strict=True):
            point = rotation @ middle + position
            onset = -(nu[:3] + np.cross(nu[3:], point))
            across = onset - (onset @ rotation[:, 0]) * rotation[:, 0]
            force = (0.5 * RHO * np.linalg.norm(across) * across * 2.0 * radius
                     * item.length_m / 12 * 1.2 * item.eta)
            wrench += np.concatenate([force, np.cross(point, force)])
        out.append(wrench)
    return np.array(out)


def test_the_points_of_the_pod_and_the_junction_drag(minipoc):
    """M8 of the final review: the point of each pod and junction force by another path. The
    point at zero joint angles comes from the vessel (the centre of volume of the pod stations;
    the middle of the chord of the welded end of the strut, which has no twist), it is moved by
    `FrameTree.motion` (a `Pose`), and then the force is the formula and the moment `p x F`. The
    side load of a pod in an oblique flow is taken out (`_side_loads`)."""
    vessel, items = minipoc
    nu = np.array([6.0, 0.2, -0.28, 0.0, 0.1, 0.05])
    angles = {signal: 0.03 for signal in frame_tree_of(vessel).joint_signals()}
    loads = appendage_loads(items, frame_tree_of(vessel), nu, angles, _viscous(), RHO)
    places = []
    for item in items.junctions:
        end = item.part.sections[-1]
        assert end.twist_rad == 0.0
        places.append((item.frame, np.array(end.le_m) - np.array([0.5 * end.chord_m, 0.0, 0.0])))
    places += [(item.frame, _pod_centre(item.pod)) for item in items.pods]
    wrench = np.concatenate((loads.junction_wrench,
                             loads.pod_wrench - _side_loads(vessel, items, nu, angles)))
    moved = 0
    for (frame, rest), (force, moment), item in zip(
        places, wrench.reshape(-1, 2, 3), (*items.junctions, *items.pods), strict=True
    ):
        pose = frame_tree_of(vessel).motion(frame, angles)
        point = np.array(pose.rotation) @ rest + np.array(pose.position_m)
        moved += not np.allclose(point, rest)
        onset = -(nu[:3] + np.cross(nu[3:], point))
        speed = np.linalg.norm(onset)
        if isinstance(item, JunctionItem):
            size = item.thickness_m**2 * max(17.0 * item.t_over_c**2 - 0.05, 0.0)
        else:
            d_l = item.diameter_m / item.length_m
            size = (item.wetted_m2 * _ittc(speed * item.length_m / NU)
                    * (1.0 + 1.5 * d_l**1.5 + 7.0 * d_l**3))
        want = 0.5 * RHO * speed**2 * size * onset / speed
        np.testing.assert_allclose(force, want, rtol=1e-9)
        np.testing.assert_allclose(moment, np.cross(point, force), rtol=1e-9, atol=1e-12)
    print(f"\n{len(places)} points, {moved} moved by a joint")
    assert moved >= 2


def test_a_pod_in_an_oblique_flow_turns_away_from_the_flow(minipoc):
    """The turning moment of ideal flow, `U^2 (m_side - m_axial) sin(a) cos(a)`, makes the angle of
    attack larger: with the flow from below (heave down) the nose goes up."""
    vessel, items = minipoc
    angle = np.radians(2.0)
    nu = np.array([6.0 * np.cos(angle), 0.0, 6.0 * np.sin(angle), 0.0, 0.0, 0.0])
    angles = _zero_angles(vessel)
    tree = frame_tree_of(vessel)
    loads = appendage_loads(items, tree, nu, angles, _viscous(), RHO)
    item = items.pods[0]
    turn = RHO * (item.added[2, 2] - item.added[0, 0]) * 36.0 * np.sin(angle) * np.cos(angle)
    drag = loads.pod_wrench[0]
    about_centre = drag[4] - np.cross(item.point_m, drag[:3])[1]
    viscous = _side_loads(vessel, items, nu, angles)[0]
    want = viscous[4] - np.cross(item.point_m, viscous[:3])[1]
    assert turn == pytest.approx(0.87, rel=0.05)
    assert about_centre == pytest.approx(want, rel=1e-6)
    assert about_centre > 0.8 * turn


def test_the_part_of_a_pod_above_the_water_has_no_side_load(minipoc):
    vessel, items = minipoc
    angles, tree = _zero_angles(vessel), frame_tree_of(vessel)
    nu = np.array([6.0, 0.0, 0.3, 0.0, 0.0, 0.0])
    down = np.array([0.0, 0.0, 1.0])
    depth = float(items.pods[0].slices.middle_m[0, 2])

    def added(z0):
        return appendage_loads(items, tree, nu, angles, _viscous(), RHO,
                               pose=Pose(z0, down)).pod_added[0, 2, 2]

    full = appendage_loads(items, tree, nu, angles, _viscous(), RHO).pod_added[0, 2, 2]
    assert added(1.0) == pytest.approx(full)
    assert added(-depth) == pytest.approx(0.5 * full)
    assert added(-depth - 1.0) == 0.0


def test_the_kitefoil_has_no_junction_and_one_pod(kitefoil):
    vessel, items = kitefoil
    assert items.junctions == () and len(items.pods) == 1
    nu = np.array([4.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    loads = appendage_loads(items, frame_tree_of(vessel), nu, _zero_angles(vessel), _viscous(), RHO)
    assert loads.junction_wrench.shape == (0, 6)
    assert loads.pod_wrench[0, 0] < 0.0


def test_no_motion_gives_no_force(minipoc):
    vessel, items = minipoc
    loads = appendage_loads(
        items, frame_tree_of(vessel), np.zeros(6), _zero_angles(vessel), _viscous(), RHO
    )
    assert not loads.total.any()


def test_a_thin_strut_gives_a_note_and_no_term():
    base = hs.reference_boat()
    strut = base.part("front_strut", hs.Strut)
    thin = hs.Airfoil.naca4("0004")
    sections = tuple(dataclasses.replace(s, airfoil=thin) for s in strut.sections)
    vessel = with_parts(base, name="thin",
                        front_strut=dataclasses.replace(strut, sections=sections))
    vessel, items = _made(vessel)
    row = next(i for i, item in enumerate(items.junctions) if item.part.name == "front_strut")
    assert items.junctions[row].coefficient == 0.0
    (note,) = [note for note in items.notes
               if note.kind == JUNCTION_THIN_STRUT_KIND and note.subject[0] == "front_strut"]
    assert len(note.subject) == 2 and all(name in note.text for name in note.subject)
    assert "0.054" in note.text and note.number is None
    loads = appendage_loads(items, frame_tree_of(vessel), FORWARD, _zero_angles(vessel), _viscous(), RHO)
    assert not loads.junction_wrench[row].any()
    assert loads.junction_wrench[1 - row, 0] < 0.0


def test_a_junction_on_a_part_that_is_not_a_strut_gives_a_note_and_no_item():
    craft, mesh = tip_plates(4, 2)   # the wing ends on two plates: the part is the wing
    items = appendages(craft, mesh, layout(craft, mesh))
    assert items.junctions == ()
    notes = [note for note in items.notes if note.kind == JUNCTION_NOT_A_STRUT_KIND]
    assert [note.subject for note in notes] == [("wing", "plate_port"), ("wing", "plate_stbd")]
    assert all(note.number is None for note in notes)


LONG = hs.Sea.regular(height_m=6.0, period_s=60.0, from_deg=0.0)   # wave length 5.6 km
FRAME = SeaFrame(np.array([0.0, 0.0, -0.2]),
                 body.rotation(body.quaternion(0.0, np.radians(3.0), np.radians(30.0))), 22.5)
FIT = (np.array([[0.0, 0.0, 0.5], [-2.0, 0.3, 0.6]]), np.array([0.5, 0.5]))
STEP = sea_steps(LONG, (FRAME,), *FIT, "plane")[0]
WATER = water_velocity(STEP, np.zeros((1, 3)))[0]   # about (0.18, -0.11, 0.23) m/s, body axes
SEA_NU = np.array([6.0, 0.2, 0.1, 0.0, 0.05, 0.1])


def _relative(nu):
    out = nu.copy()
    out[:3] -= WATER
    return out


def _sees_the_sea(load):
    """`load(nu, sea)` is a wrench: a sea is a relative velocity (spec 5.2, ruling C4)."""
    in_sea, calm, moved = load(SEA_NU, STEP), load(SEA_NU, None), load(_relative(SEA_NU), None)
    scale = np.abs(calm).max()
    assert np.abs(in_sea - moved).max() <= 2e-3 * scale   # the sea is a relative velocity
    assert np.abs(in_sea - calm).max() >= 2e-2 * scale    # and the test sees the sea


def test_the_long_sea_has_a_water_velocity_on_each_body_axis():
    assert np.all(np.abs(WATER) > 0.1)


def test_the_junction_wrench_in_a_sea_is_the_wrench_at_the_relative_velocity(minipoc):
    vessel, items = minipoc
    angles = _zero_angles(vessel)
    tree = frame_tree_of(vessel)
    _sees_the_sea(lambda nu, sea: appendage_loads(
        items, tree, nu, angles, _viscous(), RHO, sea=sea).junction_wrench)


def test_the_pod_wrench_in_a_sea_is_the_wrench_at_the_relative_velocity(minipoc):
    vessel, items = minipoc
    angles = _zero_angles(vessel)
    tree = frame_tree_of(vessel)
    _sees_the_sea(lambda nu, sea: appendage_loads(
        items, tree, nu, angles, _viscous(), RHO, sea=sea).pod_wrench)


def test_the_strut_waterline_wrench_in_a_sea_is_the_wrench_at_the_relative_velocity():
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    mesh = hs.mesh(vessel, plan)
    items = waterline_items(vessel, mesh, layout(vessel, mesh))
    tree = frame_tree_of(vessel)
    angles = _zero_angles(vessel)
    pose = pose_of(0.3, 0.0, 0.0)   # the same calm pose in the three calls
    _sees_the_sea(lambda nu, sea: strut_loads(
        items, tree, nu, angles, RHO, pose, sea=sea).wrench)
