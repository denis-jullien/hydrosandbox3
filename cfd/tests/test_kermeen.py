"""The reference table of the cavitation trial and its comparison."""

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
