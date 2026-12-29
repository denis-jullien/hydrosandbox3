"""The cavity that closes on the foil, in potential flow (`hydrosandbox_cfd.partial`)."""

import numpy as np
import pytest
from hydrosandbox_cfd import brewer, cavity, partial
from hydrosandbox_cfd.shape import naca_16, selig

import hydrosandbox as hs


def test_the_first_pass_is_4_percent_above_the_converged_k():
    """`kinnas1993` Fig. 3b. K itself, 1.097 in its Fig. 4, is a miss: 1.018 here (design 14.2)."""
    first, last = (partial.partial_cavity(naca_16(0.06), 4.0, length=0.4, passes=n).k
                   for n in (1, 30))
    assert first / last == pytest.approx(1.04, abs=0.01)


def test_the_result_does_not_depend_on_the_number_of_panels(monkeypatch):
    flows = []
    for n in (100, 150):
        monkeypatch.setattr(partial, "N", n)
        flows.append(partial.partial_cavity(brewer.points(), 3.5, length=0.2, start=0.02))
    assert flows[1].k == pytest.approx(flows[0].k, rel=0.005)
    assert flows[1].cl == pytest.approx(flows[0].cl, rel=0.005)


@pytest.mark.parametrize(("length", "end", "k"), [
    (0.4, 0.1, 0.731),  # `kinnas1993` Fig. 6
    (0.5, 0.15, 0.67585),  # `krishnaswamy2000` 3.3.2
])
def test_gate_2_the_converged_k_is_that_of_the_source(length, end, k):
    flow = partial.partial_cavity(naca_16(0.06), 3.0, length=length, end=end)
    assert flow.k == pytest.approx(k, rel=0.02)


@pytest.mark.parametrize(("alpha", "length", "end", "cl"), [
    (3.0, 0.4, 0.1, 0.37906),  # `krishnaswamy2000` Table 5.3
    (4.0, 0.6, 0.2, 0.562673),  # Table 5.1
    (4.0, 0.6, 0.1, 0.568202),
])
def test_the_lift_is_that_of_the_source(alpha, length, end, cl):
    flow = partial.partial_cavity(naca_16(0.06), alpha, length=length, end=end)
    assert flow.cl == pytest.approx(cl, rel=0.03)


def test_the_wet_flow_round_the_cavity_has_its_pressure_on_it():
    """The check of `kinnas1993` Fig. 6b: the converged shape as a solid body."""
    flow = partial.partial_cavity(brewer.points(), 3.5, length=0.3, start=0.02,
                                  height=brewer.HEIGHT)
    solid = partial.solid(flow.line, brewer.HEIGHT)
    middle = np.flatnonzero(flow.vapour)[5:-20]
    assert 1.0 - solid[middle] ** 2 == pytest.approx(-flow.k * np.ones(len(middle)), abs=0.01)
    assert abs(flow.line[flow.vapour_ends[1]] - flow.foil[flow.vapour_ends[1]]) < 1e-6


def test_a_very_short_cavity_has_the_lift_of_the_wet_flow():
    section = naca_16(0.06)
    wet = cavity.wet(section, 3.0)
    assert partial.partial_cavity(section, 3.0, length=0.01).cl == pytest.approx(wet.cl, rel=0.02)


def test_a_cavity_must_end_on_the_foil_behind_its_start():
    for start, length in ((0.0, 1.0), (0.3, 0.3)):
        with pytest.raises(ValueError, match="on the foil"):
            partial.partial_cavity(naca_16(0.06), 3.0, length=length, start=start)


def test_a_cavity_with_its_surface_in_the_foil_is_refused():
    """NACA 4412 at a low incidence has no low pressure at the nose for a cavity from there."""
    with pytest.raises(partial.NoCavity, match="in the foil"):
        partial.partial_cavity(selig(hs.Airfoil.naca4("4412", n=161)), 2.8, length=0.4, start=0.01)
