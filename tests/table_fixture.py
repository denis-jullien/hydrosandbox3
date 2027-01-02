"""A section table made from formulas, for the tests of the table record and of the drag reading.

`cl = 0.1 alpha` up to 12 deg (the value 1.2), then it falls by 0.05 for each degree.
`cd = 0.01 + 0.005 cl^2 + 0.001 flap_index + 0.002 re_index`, and 0.003 more for the tripped
setting. No tool made it: the tests of `tests/` do not import NeuralFoil.

A table with a hinge has the hinge value too, of the tripped setting (`cl[1]`): `ch_cl = cl` and
`ch = -0.02 cl - 0.3 flap_rad`, each `(F, R, A)`, with `hinge_tool` "formula", no filled point, no
empty cell and the gap 0.0. The keywords `ch` and `ch_cl` give other arrays.
"""

import numpy as np

import hydrosandbox as hs

FLAPS_RAD = np.array([-0.2, 0.0, 0.2])
RE = np.array([1e5, 10**5.5, 1e6])


def make_table(alpha_max_deg: float = 20.0, hinge: float | None = 0.7, re=RE, *,
               airfoil: hs.Airfoil | None = None, alpha=None, flaps=None, tool: str = "formula",
               n_crit: float = 9.0, trip_x_over_c: float = 0.05, ch=None, ch_cl=None,
               hinge_tool: str = "formula", lift_ends=None):
    """The formula table. With no keyword: NACA 0012, incidence -16 deg to `alpha_max_deg`,
    `FLAPS_RAD` (one flap value 0.0 with no hinge). The keywords give the airfoil, the axes and
    the other fields (the fake maker of `tests/solver/test_table_jobs.py`). `ch` and `ch_cl`
    (each `(F, R, A)`) replace the formulas of the hinge value, `hinge_tool` its tool text; a table
    with no hinge has none. `lift_ends`: the field of this name."""
    alpha = np.arange(-16.0, alpha_max_deg + 0.25, 0.5) if alpha is None else np.asarray(alpha)
    if flaps is None:
        flaps = FLAPS_RAD if hinge is not None else np.zeros(1)
    cl_line = np.where(alpha <= 12.0, 0.1 * alpha, 1.2 - 0.05 * (alpha - 12.0))
    shape = (2, flaps.size, len(re), alpha.size)
    cl = np.broadcast_to(cl_line, shape).copy()
    flap_index = np.arange(flaps.size)[None, :, None, None]
    re_index = np.arange(len(re))[None, None, :, None]
    cd = 0.01 + 0.005 * cl**2 + 0.001 * flap_index + 0.002 * re_index
    cd[1] += 0.003
    foil = hs.Airfoil.naca4("0012") if airfoil is None else airfoil
    hinge_value = {}
    if hinge is not None:
        flap_rad = flaps[:, None, None]
        hinge_value = {
            "ch": -0.02 * cl[1] - 0.3 * flap_rad + np.zeros(shape[1:]) if ch is None else ch,
            "ch_cl": cl[1].copy() if ch_cl is None else ch_cl,
            "hinge_tool": hinge_tool, "ch_filled": 0, "ch_empty": 0, "ch_cl_gap": 0.0,
        }
    return hs.SectionTable(
        section=hs.section_id(foil), name=foil.name, hinge_x_over_c=hinge, tool=tool,
        n_crit=n_crit, trip_x_over_c=trip_x_over_c, alpha_deg=alpha, re=np.asarray(re),
        flap_rad=flaps,
        cl=cl, cd=cd, cm=np.zeros(shape), confidence=np.ones(shape), lift_ends=lift_ends,
        **hinge_value,
    )
