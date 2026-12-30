"""Lift and moment of two airship hulls against the angle of attack, read on 2026-12-30 from the
figures of `allen1951` (NACA RM A50L07): fig. 2 (R-101) and fig. 7 (U.S.S. Akron), pixels against
the printed grid at two times the size of the corpus image. The reading error is about 0.01 in the
coefficients and 0.2 deg. The coefficients are on the largest section and the length; the moment is
about `centre` (lengths from the nose).

The shape: R-101 from the outline in fig. 2 (one pixel is 3 % of the radius). No source of the
corpus gives the ordinates of the Akron: `nsh1993` gives its length 5.98 m, its diameter 1.01 m and
its volume 3.27 m3, and a spheroid of that length and diameter has 2.3 % less volume."""

import numpy as np

_R101_PIXELS = ((0, 0.0), (26, 18.0), (56, 27.0), (106, 33.5), (156, 35.5), (206, 34.0),
                (256, 30.0), (311, 21.0), (361, 11.0), (413, 0.0))
_t = np.linspace(0.0, np.pi, 41)

HULLS = {
    "R-101": {
        "stations": tuple((x / 413.0, r / 413.0) for x, r in _R101_PIXELS),
        "centre": 0.4491,
        "lift": ((5.0, 0.046), (10.1, 0.113), (15.2, 0.20), (20.1, 0.354)),
        "moment": ((5.0, 0.075), (10.0, 0.145), (15.0, 0.197), (20.0, 0.243)),
    },
    "Akron": {
        "stations": tuple((float(x), float(r)) for x, r in zip(
            (1.0 - np.cos(_t)) / 2.0, np.sin(_t) * 1.01 / 5.98 / 2.0, strict=True)),
        "centre": 0.464,
        "lift": ((6.4, 0.078), (9.5, 0.151), (12.3, 0.217), (15.4, 0.317), (18.4, 0.423),
                 (20.5, 0.504)),
        "moment": ((3.3, 0.056), (6.4, 0.103), (9.4, 0.144), (12.4, 0.182), (15.4, 0.210),
                   (18.4, 0.238), (20.4, 0.256)),
    },
}
