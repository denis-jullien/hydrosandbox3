"""The reference table of the cavitation trial and its comparison."""

import numpy as np
import pytest
from hydrosandbox_cfd import kermeen


def test_the_table_has_the_rows_of_the_design():
    rows = {a: {r.k: r[1:] for r in t} for a, t in kermeen.TABLE.items()}
    assert rows[4.0][0.661] == (0.708, 0.0410, -0.109)
    assert rows[4.0][0.505] == (0.503, 0.0514, -0.093)
    assert rows[8.0][0.971] == (0.966, 0.1135, -0.141)
    assert rows[8.0][0.358] == (0.326, 0.0659, -0.047)
    for table in kermeen.TABLE.values():
        assert [r.k for r in table] == sorted((r.k for r in table), reverse=True)


def test_the_test_itself_passes_and_a_shift_of_k_is_found():
    wet = kermeen.TABLE[4.0][0]._asdict()
    same = kermeen.compare(4.0, wet, kermeen.at(4.0, 0.661)._asdict())
    assert all(same[q]["good"] for q in ("wet lift", "lift part", "drag change", "moment change"))
    assert same["k_shift"] == pytest.approx(0.0, abs=1e-12)
    # The forces of K 0.583 at K 0.661: the lift misses, and the shift gives the reason.
    moved = kermeen.compare(4.0, wet, {**kermeen.at(4.0, 0.583)._asdict(), "k": 0.661})
    assert not moved["lift part"]["good"]
    assert moved["k_shift"] == pytest.approx(0.583 - 0.661)


def test_a_k_outside_the_table_is_refused():
    with pytest.raises(ValueError, match="outside"):
        kermeen.at(4.0, 0.1)


def test_the_start_values_are_those_of_the_scan():
    counts = {a: len(rows) for a, rows in kermeen.START.items()}
    assert counts == {0.0: 26, 2.0: 15, 4.0: 15, 8.0: 12}
    assert kermeen.START[0.0][0] == (33.09, 0.439)
    assert kermeen.START[4.0][-1] == (55.71, 0.991)
    assert kermeen.START[8.0][-1] == (48.24, 2.391)


def test_the_start_values_go_into_groups_of_one_speed():
    groups = kermeen.start_groups(4.0)
    assert [g.n for g in groups] == [1, 2, 2, 2, 2, 2, 2, 2]
    assert groups[1].speed == pytest.approx((28.05 + 28.22) / 2 * 0.3048)
    assert groups[1].k == pytest.approx((0.726 + 0.748) / 2)
    assert groups[1].re == pytest.approx(8e5 * (28.05 + 28.22) / 2 / 30.0)


def test_the_second_section_goes_through_the_ordinates_of_the_source():
    points = kermeen.points_66()
    upper = points[: len(points) // 2 + 1][::-1]
    assert upper[0] == pytest.approx((0.0, 0.0))
    assert np.interp([0.005, 0.10, 0.45, 0.95], *upper.T) == pytest.approx(
        [0.00906, 0.03496, 0.06, 0.00474], abs=5e-5)
    x, y = upper[1]  # the nose starts as a circle of the radius of the source: y^2 = 2 r x
    assert y**2 / (2.0 * x) == pytest.approx(0.00952, rel=0.03)
    assert points[::-1] * [1.0, -1.0] == pytest.approx(points)


def test_the_start_values_of_the_second_section():
    assert list(kermeen.START_66) == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
    assert kermeen.START_66[0.0].k == pytest.approx(0.35, abs=0.01)  # the text of the source
    assert kermeen.START_66[4.0] == (0.331, 0.953)
