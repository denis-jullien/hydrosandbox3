# tests/mesh/test_plan.py
import json

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import DuplicateName, InvalidDefinition, UnknownKeys
from hydrosandbox.mesh.plan import LEAST_STRIPS, STRUT_LEAST_STRIPS, TIP_INSET, mean_chord_m


def test_plan_ties_the_chordwise_count_to_the_time_step():
    v = hs.reference_boat(); p = v.parts
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert plan.of(p.front_foil).chordwise == 4      # mean chord 0.12 m over 0.03 m per step
    assert plan.of(p.front_strut).chordwise == 3     # 0.10 / 0.03
    assert plan.of(p.elevator).chordwise == 3 and plan.of(p.rudder).chordwise == 3
    finer = plan.with_(p.front_foil, chordwise=6)
    assert finer.of(p.front_foil).chordwise == 6 and plan.of(p.front_foil).chordwise == 4
    assert "front_foil" in str(plan) and "chordwise" in str(plan)


# Tests added after the brief: the behaviours that the brief mandates and its tests do not cover.

V = hs.reference_boat()
P = V.parts
PLAN = hs.MeshPlan.for_vessel(V, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
AF = hs.Airfoil.naca4("0012")


def test_of_and_with_name_the_nearest_part_for_an_unknown_part():
    stranger = hs.Foil("front_foyl", sections=P.front_foil.sections)
    with pytest.raises(UnknownKeys, match=r"front_foyl; did you mean front_foil\?") as caught:
        PLAN.of(stranger)
    assert caught.value.data["nearest"] == "front_foil"
    assert "test_plan.py" in str(caught.value)                  # the plan was made in this file
    with pytest.raises(UnknownKeys, match="front_foyl"):
        PLAN.with_(stranger, chordwise=6)
    with pytest.raises(TypeError, match="Foil or a Strut"):
        PLAN.of(P.motor)  # type: ignore[arg-type]


def test_with_changes_only_the_given_values_of_one_part():
    changed = PLAN.with_(P.elevator, max_ring_aspect=2.0, tip_inset=0.0)
    assert changed.of(P.elevator) == hs.PartPlan(chordwise=3, max_ring_aspect=2.0, tip_inset=0.0)
    assert PLAN.of(P.elevator) == hs.PartPlan(chordwise=3)
    for part in (P.front_foil, P.front_strut, P.rudder):
        assert changed.of(part) == PLAN.of(part)
    assert changed.dt_s == PLAN.dt_s and changed.speed_range_ms == PLAN.speed_range_ms
    plans = PLAN.part_plans()
    assert tuple(plans) == ("front_foil", "front_strut", "elevator", "rudder")
    with pytest.raises(TypeError):
        plans["front_foil"] = hs.PartPlan(chordwise=2)  # type: ignore[index]


def test_str_has_one_row_per_part():
    lines = str(PLAN).splitlines()
    assert len(lines) == 2 + 4 and lines[1].split() == ["part", "chordwise", "max_ring_aspect", "tip_inset",
                                                       "least_strips"]
    assert lines[2].split() == ["front_foil", "4", "4", "0.25", "16"]
    assert lines[3].split() == ["front_strut", "3", "4", "0.25", "8"]


def test_the_chordwise_count_stays_in_2_to_12():
    fine = hs.MeshPlan.for_vessel(V, dt_s=0.0001, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    coarse = hs.MeshPlan.for_vessel(V, dt_s=0.1, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert {plan.chordwise for plan in fine.part_plans().values()} == {12}
    assert {plan.chordwise for plan in coarse.part_plans().values()} == {2}


def test_mean_chord_is_the_mean_over_the_span_length():
    foil = hs.Foil("f", sections=(hs.Section((0.0, -0.1, 0.4), 0.10, AF),
                                  hs.Section((0.0, 0.0, 0.4), 0.20, AF),
                                  hs.Section((0.0, 0.3, 0.4), 0.20, AF)))
    assert np.isclose(mean_chord_m(foil), (0.1 * 0.15 + 0.3 * 0.20) / 0.4)
    assert np.isclose(mean_chord_m(P.front_foil), 0.12)


def test_plans_refuse_bad_values_and_name_this_file():
    for bad in ({"chordwise": 0}, {"chordwise": 2.5}, {"chordwise": True},
                {"chordwise": 4, "max_ring_aspect": 0.0}):
        with pytest.raises(InvalidDefinition, match="test_plan.py"):
            hs.PartPlan(**bad)  # type: ignore[arg-type]
    plans = (("front_foil", hs.PartPlan(chordwise=4)),)
    with pytest.raises(InvalidDefinition, match="dt_s.*test_plan.py"):
        hs.MeshPlan(dt_s=0.0, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), plans=plans)
    with pytest.raises(InvalidDefinition, match="speed_range_ms.*low < high"):
        hs.MeshPlan(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(10.0, 4.0), plans=plans)
    with pytest.raises(InvalidDefinition, match="dt_s.*test_plan.py"):
        hs.MeshPlan.for_vessel(V, dt_s=-0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    with pytest.raises(DuplicateName, match="front_foil"):
        hs.MeshPlan(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), plans=plans * 2)


# Design 19.11, item 1a: the free tip width (walree1999 §2.5).

def test_the_free_tip_width_is_a_quarter_strip_by_default():
    assert hs.PartPlan(chordwise=4).tip_inset == 0.25
    assert PLAN.of(P.elevator).tip_inset == 0.25
    changed = PLAN.with_(P.elevator, tip_inset=0.0)
    assert changed.of(P.elevator).tip_inset == 0.0 and changed.of(P.front_foil).tip_inset == 0.25


@pytest.mark.parametrize("bad", [-0.1, 1.0, True, float("nan")])
def test_a_tip_inset_out_of_0_to_1_or_not_a_real_number_is_refused(bad):
    with pytest.raises(InvalidDefinition, match="tip_inset.*test_plan.py") as caught:
        hs.PartPlan(chordwise=4, tip_inset=bad)
    assert caught.value.data["field"] == "tip_inset"


def test_the_tip_cosine_field_is_gone():
    with pytest.raises(TypeError, match="tip_cosine"):
        hs.PartPlan(chordwise=4, tip_cosine=False)  # type: ignore[call-arg]


# Design 19.17, rules A and B: `for_vessel` gives each lifting part the free tip width (the
# lattice puts it at free ends only) and a strut `least_strips` 8.

def test_for_vessel_gives_a_strut_the_tip_inset_of_a_foil_and_8_strips():
    assert STRUT_LEAST_STRIPS == 8 and LEAST_STRIPS == 16 and TIP_INSET == 0.25
    assert {type(part) for part in V.lifting_parts()} == {hs.Foil, hs.Strut}
    for part in V.lifting_parts():
        assert PLAN.of(part).tip_inset == 0.25, part.name
        expected = 16 if isinstance(part, hs.Foil) else 8
        assert PLAN.of(part).least_strips == expected, part.name
    joined = PLAN.with_(P.rudder, tip_inset=0.0)                 # a strut with no free tip width
    assert joined.of(P.rudder).tip_inset == 0.0


def test_a_plan_document_of_before_keeps_its_strut_values():
    doc = hs.to_document(PLAN)
    for name, plan in doc["plans"]:
        if name in ("front_strut", "rudder"):                    # the strut values of before
            plan["tip_inset"], plan["least_strips"] = 0.0, 1
    loaded = hs.from_document(json.loads(json.dumps(doc)))
    for strut in (P.front_strut, P.rudder):
        assert loaded.of(strut).tip_inset == 0.0 and loaded.of(strut).least_strips == 1, strut.name
    assert loaded.of(P.front_foil) == PLAN.of(P.front_foil)
    mesh = hs.mesh(V, loaded)
    for strut, strips in ((P.front_strut, 4), (P.rudder, 5)):   # the counts of max_ring_aspect only
        eta = mesh.of(strut).eta
        assert eta[0] == 0.0 and eta[-1] == 1.0 and eta.size == strips + 1, strut.name
        assert np.allclose(np.diff(eta), 1.0 / strips, rtol=0.0, atol=1e-12), strut.name


# Design 19.13, item 3: the least strip count of a part (walree1999 §3.2: "N=4 and M=16 are
# required for errors less than 1% in lift").

def test_the_least_strip_count_is_16_by_default_and_with_changes_it():
    assert hs.PartPlan(chordwise=4).least_strips == 16
    changed = PLAN.with_(P.elevator, least_strips=8)
    assert changed.of(P.elevator).least_strips == 8 and changed.of(P.front_foil).least_strips == 16
    assert changed.of(P.elevator).chordwise == PLAN.of(P.elevator).chordwise
    numpy_count = hs.PartPlan(chordwise=4, least_strips=np.int64(8)).least_strips  # pyright: ignore[reportArgumentType]
    assert numpy_count == 8 and type(numpy_count) is int


@pytest.mark.parametrize("bad", [True, 0, -1, 2.5, "8"])
def test_a_least_strip_count_that_is_not_an_integer_of_1_or_more_is_refused(bad):
    with pytest.raises(InvalidDefinition, match="least_strips.*test_plan.py") as caught:
        hs.PartPlan(chordwise=4, least_strips=bad)
    assert caught.value.data["field"] == "least_strips"
