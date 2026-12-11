import numpy as np
import pytest

from hydrosandbox.sea import spreading as sd


def test_goda_s_has_its_largest_value_at_the_peak():  # goda1978 eq. 15
    assert sd.goda_s([0.8, 1.0, 1.5], 10.0) == pytest.approx([3.27680, 10.0, 3.62887], rel=1e-5)


def test_cells_cover_a_quarter_turn_each_side():
    centres, width = sd.cell_directions(9)
    assert width == pytest.approx(np.pi / 9)
    assert centres[0] == pytest.approx(-np.pi / 2 + np.pi / 18) and centres[4] == pytest.approx(0.0)
    assert np.allclose(centres, -centres[::-1])


def test_cell_weights_sum_to_one_and_narrow_with_s():
    wide = sd.cell_weights([1.0], 10.0, 9)
    narrow = sd.cell_weights([1.0], 75.0, 9)
    assert (
        wide.shape == (1, 9)
        and wide.sum() == pytest.approx(1.0)
        and narrow.sum() == pytest.approx(1.0)
    )
    assert narrow[0, 4] > wide[0, 4] and np.allclose(wide, wide[:, ::-1])
    ratio = np.cos(sd.cell_directions(9)[0][3] / 2) ** 20  # cos^2S(theta/2), S = 10
    assert wide[0, 3] / wide[0, 4] == pytest.approx(ratio)


def test_one_cell_is_a_long_crested_system():
    assert sd.cell_weights([0.7, 1.0], 10.0, 1) == pytest.approx(np.ones((2, 1)))


def test_spread_to_s_max():  # innocenti2021 eq. A4 with the moment s/(s+1) of cos^2s(theta/2)
    assert sd.s_max_from_spread(29.0) == pytest.approx(6.8069, rel=1e-4)
    assert sd.s_max_from_spread(20.0) == pytest.approx(15.4140, rel=1e-4)
    with pytest.raises(ValueError):
        sd.s_max_from_spread(85.0)  # s would be below 0: the spread is too wide for this form
