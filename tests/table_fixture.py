"""A section table made from formulas, for the tests of the table record and of the drag reading.

`cl = 0.1 alpha` up to 12 deg (the value 1.2), then it falls by 0.05 for each degree.
`cd = 0.01 + 0.005 cl^2 + 0.001 flap_index + 0.002 re_index`, and 0.003 more for the tripped
setting. No tool made it: the tests of `tests/` do not import NeuralFoil.
"""

import numpy as np

import hydrosandbox as hs

FLAPS_RAD = np.array([-0.2, 0.0, 0.2])
RE = np.array([1e5, 10**5.5, 1e6])


def make_table(alpha_max_deg: float = 20.0, hinge: float | None = 0.7, re=RE):
    alpha = np.arange(-16.0, alpha_max_deg + 0.25, 0.5)
    flaps = FLAPS_RAD if hinge is not None else np.zeros(1)
    cl_line = np.where(alpha <= 12.0, 0.1 * alpha, 1.2 - 0.05 * (alpha - 12.0))
    shape = (2, flaps.size, len(re), alpha.size)
    cl = np.broadcast_to(cl_line, shape).copy()
    flap_index = np.arange(flaps.size)[None, :, None, None]
    re_index = np.arange(len(re))[None, None, :, None]
    cd = 0.01 + 0.005 * cl**2 + 0.001 * flap_index + 0.002 * re_index
    cd[1] += 0.003
    foil = hs.Airfoil.naca4("0012")
    return hs.SectionTable(
        section=hs.section_id(foil), name=foil.name, hinge_x_over_c=hinge, tool="formula",
        n_crit=9.0, trip_x_over_c=0.05, alpha_deg=alpha, re=np.asarray(re), flap_rad=flaps,
        cl=cl, cd=cd, cm=np.zeros(shape), confidence=np.ones(shape),
    )
