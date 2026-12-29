"""The table of the flapped NACA 64A-309 in cavitating flow."""

import math

import pytest
from hydrosandbox_cfd import baloga

ROWS = [(key, row) for key, rows in baloga.TABLE.items() for row in rows]


def test_the_table_has_all_cards_one_time():
    assert len(baloga.TABLE) == 37
    assert len(ROWS) == len({row.card for _, row in ROWS}) == 286


@pytest.mark.parametrize(("key", "row"), ROWS, ids=[str(row.card) for _, row in ROWS])
def test_lift_and_drag_agree_with_the_ratio_of_the_source(key, row):
    # The ratio comes from numbers with more digits: half of the last digit of lift and of drag.
    parts = [(row.cl + a) / (row.cd + b) for a in (-6e-5, 6e-5) for b in (-6e-5, 6e-5)]
    assert min(parts) - 0.006 <= row.ratio <= max(parts) + 0.006


def test_the_corrected_values_are_not_the_printed_ones():
    by_card = {row.card: row for _, row in ROWS}
    for card, (name, printed) in baloga.CORRECTED.items():
        assert getattr(by_card[card], name) != printed


def test_the_falling_rows_are_the_mean_of_the_repeated_runs():
    rows = baloga.falling(2.0, 0.0)
    assert [row.k for row in rows] == pytest.approx(
        [2.045, 1.26, 0.90, 0.53, 0.33, 0.22], abs=0.003)
    assert rows[2].cl == pytest.approx((0.4731 + 0.4538 + 0.4580 + 0.4434) / 4)
    assert all("-" not in row.mark for row in baloga.falling(1.0, 10.0))


def test_the_moment_about_the_quarter_chord():
    row = baloga.TABLE[0.0, 5.0][0]
    assert baloga.quarter(0.0, row) == pytest.approx(0.0129 - 0.25 * 0.5075)
    a = math.radians(2.0)
    row = baloga.TABLE[2.0, 5.0][0]
    assert baloga.quarter(2.0, row) == pytest.approx(
        0.0729 - 0.25 * (0.7337 * math.cos(a) + 0.0147 * math.sin(a)))
