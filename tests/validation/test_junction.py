"""The junction of a strut and a foil (design 19.17), through the public interface: the flat T
with a gap of 2 mm against no gap (rule C), the side force of the front strut of the reference
boat with sway against the strip count of the struts (rule B), and the sum of the "unequal" T
with a gap of 2 mm against no gap (rule C). Record item 12 gives the same cases with more
values."""

import pytest
from helpers import tee

import hydrosandbox as hs

pytestmark = pytest.mark.validation_slow

TEE_STILL = {hs.flight.surge: 6.0, hs.flight.heave: 0.2}
TEE_SWAY = {**TEE_STILL, hs.flight.sway: 0.5}


def _tee_fz(gap_m):
    """Foil Fz with no sway, foil Fz and strut Fz with a sway of 0.5 m/s (N), default `Lattice`."""
    vessel, mesh = tee(gap_m)
    sim = hs.build(vessel, mesh, hs.Config(dt_s=0.005))
    still = sim.captive(TEE_STILL).loads
    sway = sim.captive(TEE_SWAY).loads
    p = vessel.parts
    return (still.of(p.foil).wrench_body[2], sway.of(p.foil).wrench_body[2],
            sway.of(p.strut).wrench_body[2])


def test_a_gap_of_2_mm_at_the_strut_foot_gives_the_loads_of_no_gap():
    """Flat T of design 19.17, measure 2, surge 6 m/s and heave 0.2 m/s. With a sway of 0.5 m/s
    and a gap of 2 mm, rule C (the junction core) gives about the loads of no gap: the strut Fz
    is below 1.0 N in size, and the change of the foil Fz with the sway differs from that of no
    gap by less than 0.5 N. Record item 12a: strut Fz +0.290 N; change -6.692 N against -6.549 N.
    With no junction core the strut Fz is +49.963 N. The limits 1.0 N and 0.5 N are limits of the
    plan; they have no source."""
    still, sway, _ = _tee_fz(0.0)
    still_gap, sway_gap, strut_gap = _tee_fz(0.002)
    assert abs(strut_gap) < 1.0, strut_gap
    change, change_gap = sway - still, sway_gap - still_gap
    assert abs(change_gap - change) < 0.5, (change_gap, change)


def _front_strut_fy(least_strips=None):
    vessel = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    if least_strips is not None:
        for strut in (vessel.parts.front_strut, vessel.parts.rudder):
            plan = plan.with_(strut, least_strips=least_strips)
    sim = hs.build(vessel, hs.mesh(vessel, plan), hs.Config(dt_s=0.005))
    out = sim.captive({hs.flight.surge: 6.0, hs.flight.sway: 0.5})
    return out.loads.of(vessel.parts.front_strut).wrench_body[1]


def test_the_strut_side_force_of_the_default_plan_is_near_the_fine_plan():
    """Reference boat, surge 6 m/s and sway 0.5 m/s: the front strut Fy of the default plan
    (`least_strips` 8 on a strut, rule B) differs from that with `least_strips` 32 on the two
    struts by less than 2 %. Record item 12c: -305.264 N against -301.102 N (32 strips), 1.38 %.
    The limit of 2 % is a limit of the plan; it has no source."""
    default, fine = _front_strut_fy(), _front_strut_fy(32)
    assert abs(default - fine) < 0.02 * abs(fine), (default, fine)


def _sum_change(gap_m):
    """The change of the foil Fz plus the strut Fz with the sway (N) of the "unequal" T: foil
    chord 0.14 m, strut chord 0.10 m with its leading edge 10 mm aft."""
    vessel, mesh = tee(gap_m, foil_chord_m=0.14, strut_chord_m=0.1, strut_x_m=-0.01)
    sim = hs.build(vessel, mesh, hs.Config(dt_s=0.005))
    return sim.captive(TEE_SWAY).total_wrench_body[2] - sim.captive(TEE_STILL).total_wrench_body[2]


def test_rule_c_keeps_the_sum_when_the_junction_segments_do_not_face_each_other():
    """The "unequal" T of record item 12a (design 19.18, correction 7): the chords of the front
    junction of the reference boat, so the nodes of the two junction lines are not in line. With
    rule C the change of the foil Fz plus the strut Fz with a sway of 0.5 m/s at a gap of 2 mm
    differs from that of no gap by less than 0.5 N (record item 12a: 0.007 N; with no junction
    core the two differ by 3.722 N). The limit of 0.5 N is a limit of the plan; it has no
    source."""
    no_gap, gap = _sum_change(0.0), _sum_change(0.002)
    assert abs(gap - no_gap) < 0.5, (gap, no_gap)
