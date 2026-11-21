"""A guard of the unsteady physics in the default suite (`pixi run test`).

The 2-D heave case of the band `test_theodorsen_heave` at k = 0.25 (8 rings, `te_fraction` 0.2,
wake 75 chords; `tests/validation/test_unsteady_bands.py`) with the same limits as that band:
amplitude 2 % and phase 2 degrees against `theodorsen_lift` (`bisplinghoff1955` eq. 5-311, design
19.7). Measured: +1.04 % and +0.48 degrees. Of the three reduced frequencies of the band, k = 0.25
is the shortest run and the largest difference.
"""

from validation.test_unsteady_bands import _check, heave_lift


def test_heave_at_k_025_is_inside_the_theodorsen_band():
    _check(*heave_lift(0.25))
