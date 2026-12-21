# tests/definition/test_parts.py
import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition, LooksLikeDegrees

AF = hs.Airfoil.naca4("0012")
S0 = hs.Section((0.0, -0.4, 0.45), 0.10, AF)
S1 = hs.Section((0.0, 0.4, 0.45), 0.10, AF)

def test_handles_come_from_parts():
    flap = hs.Flap("flap_port", 0.75, limits_rad=(-0.35, 0.35))
    assert str(flap.angle) == "flap_port.angle" and flap.angle.unit == "rad"
    assert str(flap.command) == "flap_port_cmd" and flap.command.unit == "rad"
    prop = hs.Propeller("prop", (0.0, 0.0, 0.0), 0.1, limits_revps=(0.0, 100.0))
    assert str(prop.speed) == "prop.speed" and prop.speed.unit == "rev/s"

def test_declared_at_names_this_file():
    for made in (hs.Flap("a", 0.75, limits_rad=(-0.1, 0.1)),
                 hs.Joint("j", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.1, 0.1)),
                 hs.Mount("m", (0.0, 0.0, 0.0)),
                 hs.FirstOrder("a", hs.Flap("a", 0.75, limits_rad=(-0.1, 0.1)), 0.05)):
        assert made.declared_at.split(":")[0].endswith("test_parts.py")

def test_degree_value_in_a_radian_field_is_refused():
    with pytest.raises(LooksLikeDegrees, match="twist_rad=5 looks like degrees"):
        hs.Section((0.0, 0.0, 0.0), 0.1, AF, twist_rad=5)
    with pytest.raises(LooksLikeDegrees, match="limits_rad"):
        hs.Flap("a", 0.75, limits_rad=(-20, 20))


FLAP_S = hs.Flap("s", 0.75, limits_rad=(-0.1, 0.1))


@pytest.mark.parametrize("build", [
    lambda: hs.Foil("f", sections=(S0,)),
    lambda: hs.Section((0, 0, 0), -0.1, AF),
    lambda: hs.Flap("s", 1.2, limits_rad=(-0.1, 0.1)),
    lambda: hs.FirstOrder("s", hs.Flap("s", 0.75, limits_rad=(-0.1, 0.1)), 0.0),
    lambda: hs.Flap("s", 0.75, limits_rad=(0.1, -0.1)),
    lambda: hs.Propeller("p", (0.0, 0.0, 0.0), 0.1, limits_revps=(10.0, 0.0)),
    lambda: hs.FirstOrder("s", [], 0.05),
    lambda: hs.FirstOrder("s", hs.Foil("f", sections=(S0, S1)), 0.05),  # type: ignore[arg-type]
    lambda: hs.FirstOrder("s", [FLAP_S, FLAP_S], 0.05),  # one thing two times
    lambda: hs.FirstOrder("s", hs.Flap("s", 0.75, limits_rad=(-0.1, 0.1)), 0.05, limits=(0.1, -0.1)),
    lambda: hs.Body(mass_kg=-1.0, cg_m=(0, 0, 0), inertia_cg_kgm2=((1, 0, 0), (0, 1, 0), (0, 0, 1))),
    lambda: hs.Body(mass_kg=70.0, cg_m=(0, 0, 0), inertia_cg_kgm2=((1, 2, 0), (0, 1, 0), (0, 0, 1))),
    lambda: hs.Foil("a.b", sections=(S0, S1)),
])
def test_invalid_parts_are_refused(build):
    with pytest.raises((InvalidDefinition, ValueError)):
        build()


# Added in the fix wave: a pod station of radius 0 inside the pod is refused (deferred line 49).

def test_a_pod_refuses_a_radius_of_zero_inside_and_accepts_it_at_the_ends():
    ends = hs.Pod("pod", nose_m=(0.1, 0.0, 0.45), stations=((0.0, 0.0), (0.05, 0.02), (0.4, 0.0)))
    assert ends.stations[0][1] == 0.0 and ends.stations[-1][1] == 0.0
    with pytest.raises(InvalidDefinition, match=r"stations\[2\]: radius 0 at x 0.2 inside the pod.*test_parts.py"):
        hs.Pod("pod", nose_m=(0.1, 0.0, 0.45),
               stations=((0.0, 0.0), (0.05, 0.02), (0.2, 0.0), (0.3, 0.02), (0.4, 0.0)))


# Added in the fix wave: the number check refuses a bool and a text (review issue 8).

@pytest.mark.parametrize("value", [True, False, "70", "1.0", np.bool_(True), None, [70.0]])
def test_a_number_field_refuses_a_bool_a_text_and_other_types(value):
    with pytest.raises(InvalidDefinition, match="mass_kg=.* give a real number"):
        hs.Body(mass_kg=value, cg_m=(0, 0, 0), inertia_cg_kgm2=((1, 0, 0), (0, 1, 0), (0, 0, 1)))
    with pytest.raises(InvalidDefinition, match="le_m=.* give a real number"):
        hs.Section((0.0, value, 0.0), 0.1, AF)


def test_integers_and_numpy_reals_are_numbers():
    body = hs.Body(mass_kg=70, cg_m=(0, np.int64(0), np.float32(0.5)),  # type: ignore[arg-type]
                   inertia_cg_kgm2=((1, 0, 0), (0, 1, 0), (0, 0, 1)))
    assert body.mass_kg == 70.0 and isinstance(body.mass_kg, float) and body.cg_m == (0.0, 0.0, 0.5)


# Added in the fix wave: the flap rule of one foil is a rule of `Foil` (review issue 9).

def test_a_foil_refuses_flaps_with_two_hinges_or_an_overlap_by_itself():
    a = hs.Flap("a", 0.75, limits_rad=(-0.3, 0.3), eta=(0.0, 0.6))
    with pytest.raises(InvalidDefinition, match=r"foil 'f': the flaps have hinge_x_over_c 0.75, 0.7.*test_parts.py"):
        hs.Foil("f", sections=(S0, S1), flaps=(a, hs.Flap("b", 0.7, limits_rad=(-0.3, 0.3), eta=(0.6, 1.0))))
    with pytest.raises(InvalidDefinition, match=r"foil 'f': the flaps at eta \(0, 0.6\) and \(0.5, 1\) overlap"):
        hs.Foil("f", sections=(S0, S1), flaps=(a, hs.Flap("b", 0.75, limits_rad=(-0.3, 0.3), eta=(0.5, 1.0))))


# Added in the fix wave: equality by value (deferred line 19).

def test_a_foil_from_lists_equals_and_hashes_as_a_foil_from_tuples():
    flap = hs.Flap("s", 0.75, limits_rad=(-0.3, 0.3))
    lists = hs.Foil("f", sections=[hs.Section([0.0, -0.4, 0.45], 0.10, AF), hs.Section([0.0, 0.4, 0.45], 0.10, AF)],  # type: ignore[arg-type]
                    flaps=[flap])  # type: ignore[arg-type]
    tuples = hs.Foil("f", sections=(S0, S1), flaps=(flap,), declared_at="elsewhere.py:1")
    assert lists == tuples and hash(lists) == hash(tuples) and lists.declared_at != tuples.declared_at
    assert isinstance(lists.sections, tuple) and lists.sections[0].le_m == (0.0, -0.4, 0.45)

def test_open_water_has_floats_and_a_zero_wake_fraction_by_default():
    record = hs.OpenWater(kt=(1, 2, 3, 4), kq=(4, 3, 2, 1), j_range=(0.2, 1.6))
    assert record.kt == (1.0, 2.0, 3.0, 4.0) and record.j_range == (0.2, 1.6)
    assert record.wake_fraction == 0.0
    assert hs.Propeller("p", (0, 0, 0), 0.1, limits_revps=(0.0, 100.0)).open_water is None


def test_the_fit_of_the_minipoc_curve():
    # The CFD curve file of the MiniPOC (J, KT, 10KQ, EtaO). The coefficients are typed from the
    # open-water record of the vessel that vessels/minipoc/define.py gives at commit 2beb7ca
    # (vessels/minipoc/project/vessel.json).
    from pathlib import Path

    path = Path(__file__).parents[2] / "vessels/minipoc/assets/minipoc_propeller_cfd_curves.csv"
    data = np.loadtxt(path, delimiter=",", skiprows=1)
    j, kt, kq = data[:, 0], data[:, 1], data[:, 2] / 10.0
    record, (kt_residual, kq_residual) = hs.OpenWater.fit(j, kt, kq)
    assert record.kt == pytest.approx(
        (0.5035587577722782, -0.4243095738009328, 0.12525724771644892, -0.03902437847649612),
        abs=1e-15,
    )
    assert record.kq == pytest.approx(
        (0.09940552094870123, -0.08903956476276433, 0.051152362882355154, -0.02094901252906911),
        abs=1e-15,
    )
    assert record.j_range == (0.2, 1.6) and record.wake_fraction == 0.0
    assert record.declared_at.split(":")[0].endswith("test_parts.py")
    # The residuals: the largest error at the points, over the largest value of each curve.
    assert kt_residual == np.abs(np.polyval(record.kt[::-1], j) - kt).max() / np.abs(kt).max()
    assert kq_residual == np.abs(np.polyval(record.kq[::-1], j) - kq).max() / np.abs(kq).max()
    assert 0.0 < kt_residual < 0.0025 and 0.0 < kq_residual < 0.010

    # A cubic through 4 points has no residual; the wake fraction goes to the record.
    j4 = np.array([0.1, 0.5, 0.9, 1.3])
    exact, residuals = hs.OpenWater.fit(j4, 0.4 - 0.3 * j4**3, 0.05 + 0.01 * j4, wake_fraction=0.1)
    assert exact.kt == pytest.approx((0.4, 0.0, 0.0, -0.3), abs=1e-12)
    assert exact.kq == pytest.approx((0.05, 0.01, 0.0, 0.0), abs=1e-12)
    assert residuals == pytest.approx((0.0, 0.0), abs=1e-12) and exact.wake_fraction == 0.1
    with pytest.raises(InvalidDefinition, match="4 or more"):
        hs.OpenWater.fit(j4[:3], j4[:3], j4[:3])
    with pytest.raises(InvalidDefinition, match="kq"):
        hs.OpenWater.fit(j4, j4, j4[:3])


def test_a_flap_by_elements_keeps_the_names_and_has_no_eta():
    flap = hs.Flap("flap", limits_deg=(-9, 15), elements=("Inner", "Outer"))
    assert flap.elements == ("Inner", "Outer") and flap.eta is None and flap.span_m is None
    assert hs.Flap("flap", limits_deg=(-9, 15)).elements is None


def test_one_element_name_as_a_text_is_one_element():
    flap = hs.Flap("flap", limits_deg=(-9, 15), elements="Inner")
    assert flap.elements == ("Inner",)
    assert flap == hs.Flap("flap", limits_deg=(-9, 15), elements=["Inner"])


@pytest.mark.parametrize(("given", "text"), [
    ({"eta": (0.0, 0.5), "elements": "A"}, r"eta and elements are both given.*eta .*span_m .*elements"),
    ({"span_m": {"A": (0.0, 0.1)}, "elements": "A"}, "span_m and elements are both given"),
    ({"eta": (0.0, 0.5), "span_m": {"A": (0.0, 0.1)}, "elements": "A"}, "are all given"),
    ({"elements": ()}, "elements has no element"),
    ({"elements": ("A", "A")}, "the element 'A' comes two times"),
    ({"elements": ("A", 3)}, "the element name 3 is not a text"),
    ({"elements": ""}, "is not a text"),
    ({"elements": 3}, "elements=3 is not a sequence"),
])
def test_two_places_of_a_flap_and_a_bad_elements_value_are_refused(given, text):
    with pytest.raises(InvalidDefinition, match=text):
        hs.Flap("flap", limits_deg=(-9, 15), **given)


def test_a_typed_foil_refuses_a_flap_by_elements():
    flap = hs.Flap("flap", 0.7, limits_deg=(-9, 15), elements="wing")
    with pytest.raises(InvalidDefinition, match="the flap 'flap' is given by elements; a foil "
                       "with sections has no elements: give eta"):
        hs.Foil("wing", sections=(S0, S1), flaps=(flap,))


def test_the_order_of_the_element_names_of_a_flap_does_not_matter():
    from hydrosandbox.project.document import to_document
    one = hs.Flap("f", 0.7, limits_deg=(-9, 15), elements=("B", "A"))
    two = hs.Flap("f", 0.7, limits_deg=(-9, 15), elements=("A", "B"))
    assert one == two and one.elements == ("A", "B")
    document = {**to_document(one), "declared_at": ""}
    assert document == {**to_document(two), "declared_at": ""}
