"""The mesh of a section: a structured C-grid of 13 blocks, as a plan of `system/blockMeshDict`.

This is the mesher A of the 2-D RANS spike (`scripts/mesh_block.py`, 2026-12-06), rewritten for the
package (spec 5.2). The code puts every edge point itself: each block edge is a `polyLine` or a
straight line with a per-cell grading, so `blockMesh` only fills the inside of the blocks.

The topology:
- Four wall segments (upper aft, upper fore, lower fore, lower aft). Each has an inner block (from
  the wall to an offset curve at about 0.085 c) and an outer block (to the far field).
- Upper and lower wake blocks, inner and outer.
- A base block behind the blunt trailing edge. It runs to the outlet as a strip that widens.

The far field is a semicircle of radius `radius_c` about the trailing edge, with straight lines to
the outlet at `radius_c` aft of the trailing edge. One factor `f` refines all sizes (1 = medium).
The module is pure: it needs no OpenFOAM and no foamlib. foamlib writes the dict (Task 5).
"""

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox_cfd.shape import trailing_edge_gap

# ------------------------------------------------------------------ the values of spec 5.2

RE_REF = 1.43e6
"""The Reynolds number of the reference first cell."""
FIRST_CELL_REF = 2.16e-5
"""The first cell height normal to the wall at `RE_REF` and f = 1, in chords."""
RE_EXPONENT = -0.9
"""The first cell height scales as `Re ** RE_EXPONENT`."""

H_LE = 6e-4
"""The cell length along the wall at the leading edge, in chords."""
H_TE_MAX = 6e-4
"""The largest cell length along the wall at the trailing edge (hTE = min(this, base / 20))."""
BASE_CELLS_MIN = 20
"""hTE = base / 20 when the base is thinner than 20 x `H_TE_MAX` (Denis, 2026-12-06)."""
H_HINGE = 1e-3
"""The cell length along the wall at the hinge, in chords."""
H_MAX = 4e-3
"""The largest cell length along the wall, in chords."""
G_WALL = 0.1
"""The growth of the cell length along the wall, per chord of arc length."""

# The wall-normal distribution of the spike: y_k = H1 / (R - 1) (exp(c k) - 1), with c close to
# f (R - 1). With H1 = 2.0e-5 and R = 1.15 at f = 1 and Re 1.43e6 this gives the values of spec
# 5.2: first cell 2.16e-5 c, growth 1.162, 82 cells, 43 of them in the inner layer to 0.085 c.
H1_REF = 2.0e-5
"""The scale of the wall-normal distribution at `RE_REF` (it scales as the first cell)."""
NORMAL_R = 1.15
"""The growth parameter of the wall-normal distribution (the cell ratio is about exp(f (R - 1)))."""
INNER_LAYER = 0.08
"""The inner layer ends at the first wall-normal point at or above this height, in chords."""
H1_OUTLET = 6e-3
"""The first wall-normal cell at the outlet (the wake cut relaxes downstream), in chords."""
G_WAKE = 0.12
"""The growth of the cell length along the wake, per chord."""
BETA_FAR = 0.2
"""The far points: 0 = along the normals, 1 = uniform in arc length."""
SIGMA_SMALL = 0.002
"""The width (arc length, chords) of the normal smoothing away from the hinge."""
SIGMA_HINGE = 0.03
"""The width (arc length, chords) of the normal smoothing near the hinge."""
HINGE_BAND = 0.06
"""The arc length about each hinge vertex where `SIGMA_HINGE` applies, in chords."""
KINK_DEG = 2.0
"""A polygon turn above this angle is a kink: a wall mesh point moves onto it."""
SPAN = 1.0
"""The depth of the 2-D slab (one cell), in chords."""
CLOSED_GAP = 1e-9
"""A trailing-edge gap below this value (chords) is zero: the trailing edge is closed."""

PATCHES = {"foil_main": "wall", "foil_flap": "wall", "farfield": "patch"}
"""The patch names and types; `frontAndBack` (type `empty`) is the fourth patch."""


class MeshRefused(ValueError):
    """The mesher cannot mesh this section. The message gives the reason and the place."""


def first_cell(re: float) -> float:
    """The first cell height normal to the wall at f = 1, in chords: 2.16e-5 c at Re 1.43e6,
    scaled as `Re ** -0.9` (spec 5.2)."""
    return FIRST_CELL_REF * (re / RE_REF) ** RE_EXPONENT


@dataclass(frozen=True)
class MeshPlan:
    """The plan of a mesh.

    `block_mesh_dict` is the content of `system/blockMeshDict` in the form that foamlib writes
    (the header is foamlib's). `wall_points` are the wall mesh points in Selig order (shape
    `(n, 2)`). `n_cells` is the cell count, `base_cells` the cell count across the base. `hte`
    is the cell length at the trailing edge before the factor f. `layer` gives the wall-normal
    values: `n_normal`, `n_inner`, `first_cell`, `growth`, `inner_height`.
    """

    block_mesh_dict: dict[str, Any]
    wall_points: NDArray[np.float64]
    n_cells: int
    base_cells: int
    hte: float
    layer: dict[str, float] = field(default_factory=dict)


# ------------------------------------------------------------------ geometry helpers


def _arclen(p: NDArray[np.float64]) -> NDArray[np.float64]:
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])


def _point_at(poly: NDArray[np.float64], s_poly: NDArray[np.float64], s) -> NDArray[np.float64]:
    return np.column_stack([np.interp(s, s_poly, poly[:, 0]), np.interp(s, s_poly, poly[:, 1])])


def _distribute(s0: float, s1: float, hfun, nsamp: int = 40001) -> NDArray[np.float64]:
    """Points in [s0, s1] with the local size `hfun(s)` (f already in it), the ends included."""
    s = np.linspace(s0, s1, nsamp)
    xi = np.concatenate([[0.0], np.cumsum(0.5 * (1 / hfun(s[1:]) + 1 / hfun(s[:-1])) * np.diff(s))])
    n = max(2, round(float(xi[-1])))
    return np.interp(np.linspace(0, xi[-1], n + 1), xi, s)


def _geom_dist(first: float, total: float, n: int) -> NDArray[np.float64]:
    """y_k = A (exp(c k) - 1), k = 0..n, with y_1 = first and y_n = total (c by bisection)."""
    lo, hi = 1e-9, 5.0
    c = 0.5 * (lo + hi)
    for _ in range(200):
        c = 0.5 * (lo + hi)
        if (np.exp(c) - 1) / (np.exp(c * n) - 1) * total > first:
            lo = c
        else:
            hi = c
    a = total / (np.exp(c * n) - 1)
    return a * (np.exp(c * np.arange(n + 1)) - 1)


def _tangent(poly: NDArray[np.float64], s_poly: NDArray[np.float64], s) -> NDArray[np.float64]:
    """The polygon tangent at the arc positions `s`: p(s + eps) - p(s - eps), eps = 1e-5 c (the
    spike's value), with p clipped to the polygon ends. It is the sum of the unit directions of
    the segments, each times its length inside [s - eps, s + eps]. This form has no difference of
    two near points, so the rounding error stays at the last digits."""
    eps = 1e-5
    d = np.diff(poly, axis=0)
    length = np.diff(s_poly)
    unit = np.divide(d, length[:, None], out=np.zeros_like(d), where=length[:, None] > 0)
    s = np.asarray(s, dtype=np.float64)[:, None]
    # The segment ends relative to each point, then the window [-eps, eps] cut at the polygon
    # ends: a point on a vertex gets the weight eps on each side exactly.
    hi = np.minimum(np.minimum(s_poly[None, 1:] - s, eps), s_poly[-1] - s)
    lo = np.maximum(np.maximum(s_poly[None, :-1] - s, -eps), -s)
    return np.maximum(hi - lo, 0.0) @ unit


def _insert_hinge(xy: NDArray[np.float64], lo: int, hi: int, hinge_x: float, side: str):
    """Put a vertex at x = hinge_x exactly on the first polygon segment of [lo, hi) that crosses
    it. A point closer than 1e-9 c moves onto x = hinge_x. Return the polygon and the index."""
    for i in range(lo, hi):
        a, b = xy[i], xy[i + 1]
        if (a[0] - hinge_x) * (b[0] - hinge_x) <= 0 and a[0] != b[0]:
            if abs(a[0] - hinge_x) < 1e-9 or abs(b[0] - hinge_x) < 1e-9:
                j = i if abs(a[0] - hinge_x) < 1e-9 else i + 1
                xy = xy.copy()
                xy[j, 0] = hinge_x
                return xy, j
            t = (hinge_x - a[0]) / (b[0] - a[0])
            p = a + t * (b - a)
            p[0] = hinge_x
            return np.insert(xy, i + 1, p, axis=0), i + 1
    raise MeshRefused(f"the {side} side does not cross the hinge x = {hinge_x:.4f} c")


def _quad_area(a: NDArray[np.float64], b: NDArray[np.float64]) -> NDArray[np.float64]:
    """The signed area of each quad between the point rows a and b."""
    p0, p1, p2, p3 = a[:-1], a[1:], b[1:], b[:-1]

    def cross(u, v):
        return u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]

    return 0.5 * (cross(p0, p1) + cross(p1, p2) + cross(p2, p3) + cross(p3, p0))


# ------------------------------------------------------------------ the plan


def plan_mesh(
    points: NDArray[np.float64],
    hinge_xy: tuple[float, float],
    re: float,
    f: float = 1.0,
    radius_c: float = 30.0,
) -> MeshPlan:
    """The plan of the C-grid about the section `points` (Selig order, chord 1, blunt trailing
    edge). The wall has a vertex at x = hinge on each side; the flap patch `foil_flap` is the
    wall aft of it and the base. Only the x of `hinge_xy` sets the mesh.

    Raises `MeshRefused` for a closed trailing edge, for a side that does not cross the hinge
    and for a folded quad of the inner or the outer layer (before `blockMesh` runs).
    """
    xy0 = np.asarray(points, dtype=np.float64)
    gap = trailing_edge_gap(xy0)
    if gap < CLOSED_GAP:
        raise MeshRefused(
            f"the trailing edge is closed (base {gap:.3g} c): this mesher needs a blunt trailing "
            "edge with a base to resolve"
        )
    hte = min(H_TE_MAX, gap / BASE_CELLS_MIN)
    h1 = H1_REF * (re / RE_REF) ** RE_EXPONENT
    hinge_x = float(hinge_xy[0])

    # The section with a vertex at x = hinge on each side.
    xy, ihu = _insert_hinge(xy0, 0, int(np.argmin(xy0[:, 0])), hinge_x, "upper")
    ile = int(np.argmin(xy[:, 0]))
    xy, ihl = _insert_hinge(xy, ile, len(xy) - 1, hinge_x, "lower")
    ile = int(np.argmin(xy[:, 0]))
    n_xy = len(xy)

    # Each side is built from its trailing edge to the leading edge with the same code: the upper
    # side on the polygon in Selig order, the lower side on the reversed polygon. So a mirror
    # section gives a mirror mesh to the last digits.
    fwd = (xy, _arclen(xy), ihu, ihl, ile)
    rev_xy = xy[::-1]
    rev = (rev_xy, _arclen(rev_xy), n_xy - 1 - ihl, n_xy - 1 - ihu, n_xy - 1 - ile)

    def build_side(poly, s_poly, i_h, i_h_other, i_le):
        """The wall mesh points of one side (trailing edge to leading edge), their arc
        positions, the tangents and the cell count from the trailing edge to the hinge."""
        s_end = s_poly[-1]
        s_h, s_h_other, s_le = s_poly[i_h], s_poly[i_h_other], s_poly[i_le]

        def hwall(s):
            return f * np.minimum.reduce([
                np.full_like(s, H_MAX),
                H_LE + G_WALL * np.abs(s - s_le),
                hte + G_WALL * np.minimum(s, s_end - s),
                H_HINGE + G_WALL * np.minimum(np.abs(s - s_h), np.abs(s - s_h_other)),
            ])

        # The wall points of each segment, then the kinks: a wall point moves onto a polygon
        # kink when its neighbours stay spaced well enough.
        sw = [_distribute(0.0, s_h, hwall), _distribute(s_h, s_le, hwall)]
        d = np.diff(poly[: i_le + 1], axis=0)
        turn = np.degrees(np.diff(np.unwrap(np.arctan2(d[:, 1], d[:, 0]))))
        kinks = [s_poly[i + 1] for i in range(len(turn)) if abs(turn[i]) > KINK_DEG]
        for k in kinks:
            for arr in sw:
                if arr[0] < k < arr[-1]:
                    j = int(np.argmin(np.abs(arr - k)))
                    if (0 < j < len(arr) - 1 and arr[j - 1] < k < arr[j + 1]
                            and min(k - arr[j - 1], arr[j + 1] - k)
                            > 0.3 * (arr[j + 1] - arr[j - 1]) / 2):
                        arr[j] = k
        s_side = np.concatenate([sw[0], sw[1][1:]])
        pts = _point_at(poly, s_poly, s_side)
        tangent = _tangent(poly, s_poly, s_side)
        n_aft = len(sw[0]) - 1
        pts[0], pts[n_aft], pts[-1] = poly[0], poly[i_h], poly[i_le]
        return s_side, pts, tangent, n_aft

    s_u, wall_u, tan_u, n_ua = build_side(*fwd)
    s_l, wall_l, tan_l, n_la = build_side(*rev)
    # Selig order: the upper side, then the lower side from the leading edge to the trailing edge.
    wall = np.vstack([wall_u, wall_l[::-1][1:]])
    i_hu, i_le = n_ua, len(wall_u) - 1
    i_tel = len(wall) - 1
    i_hl = i_tel - n_la
    # The arc position of each wall point in Selig order, for the normal smoothing.
    s_all = np.concatenate([s_u, (s_u[-1] + s_l[-1]) - s_l[::-1][1:]])
    near = np.concatenate([
        np.abs(s_u - s_u[n_ua]) < HINGE_BAND, (np.abs(s_l - s_l[n_la]) < HINGE_BAND)[::-1][1:]])

    # Outward normals (Selig order is counter-clockwise: the tangent turned by -90 deg), smoothed
    # with a Gaussian in arc length (wider near the hinge, so that the inner layer does not fold
    # at the concave kink of a turned flap).
    t = np.vstack([tan_u, -tan_l[::-1][1:]])
    phi = np.unwrap(np.arctan2(t[:, 1], t[:, 0]))
    sig = np.where(near, SIGMA_HINGE, SIGMA_SMALL)
    weights = np.exp(-0.5 * ((s_all[None, :] - s_all[:, None]) / sig[:, None]) ** 2)
    phis = (weights @ phi) / weights.sum(axis=1)
    normal = np.column_stack([np.sin(phis), -np.cos(phis)])

    # The wall-normal distribution.
    n_tot = round(float(np.log(1 + (NORMAL_R - 1) * radius_c / h1) / (f * (NORMAL_R - 1))))
    cc = np.log(1 + (NORMAL_R - 1) * radius_c / h1) / n_tot
    ywall = h1 / (NORMAL_R - 1) * (np.exp(cc * np.arange(n_tot + 1)) - 1)
    n_in = int(np.searchsorted(ywall, INNER_LAYER))
    d_in = ywall[n_in]
    yout = _geom_dist(f * H1_OUTLET, radius_c, n_tot)
    offset = wall + d_in * normal

    # The far points on the C: a circle about (x_te, 0); the upper wall maps to 90..180 deg and
    # the lower wall to 180..270 deg. Each angle step stays positive (a small minimum step).
    x_te = 0.5 * (xy[0, 0] + xy[-1, 0])
    centre = np.array([x_te, 0.0])

    def far_theta(idx, th0, th1):
        v = offset[idx] + radius_c * normal[idx] - centre
        th = np.unwrap(np.arctan2(v[:, 1], v[:, 0]) % (2 * np.pi))
        ds = np.hypot(*np.diff(wall[idx], axis=0).T)
        inc = np.maximum(np.diff(th) * np.sign(th1 - th0), 0.0) + 0.3 * ds / radius_c
        u = np.concatenate([[0], np.cumsum(inc)])
        u /= u[-1]
        su = np.concatenate([[0], np.cumsum(ds)])
        su /= su[-1]
        u = (1 - BETA_FAR) * u + BETA_FAR * su
        return th0 + (th1 - th0) * u

    th_u = far_theta(np.arange(0, i_le + 1), np.pi / 2, np.pi)
    th_l = far_theta(np.arange(i_tel, i_le - 1, -1), 1.5 * np.pi, np.pi)
    th = np.concatenate([th_u, th_l[::-1][1:]])
    far = np.column_stack([x_te + radius_c * np.cos(th), radius_c * np.sin(th)])

    # The fold test: in Selig order each wall-to-offset and offset-to-far quad turns clockwise
    # (negative area). A positive area is a fold.
    for layer_name, a_row, b_row in (("inner", wall, offset), ("outer", offset, far)):
        bad = np.flatnonzero(_quad_area(a_row, b_row) > 0)
        if bad.size:
            i = int(bad[0])
            x_fold = 0.5 * (wall[i, 0] + wall[i + 1, 0])
            side = "upper" if i < i_le else "lower"
            raise MeshRefused(
                f"folded {layer_name} layer at x = {x_fold:.4f} c on the {side} side "
                f"({bad.size} quads)"
            )

    # The wake.
    lw = radius_c
    nw = round(float(np.log(1 + G_WAKE * lw / hte) / (f * G_WAKE)))
    cw = np.log(1 + G_WAKE * lw / hte) / nw
    xw = hte / G_WAKE * (np.exp(cw * np.arange(nw + 1)) - 1)
    x_out = x_te + lw
    te_u, te_l = xy[0], xy[-1]
    tb = _distribute(0.0, gap, lambda s: np.minimum(
        f * (h1 + (NORMAL_R - 1) * np.minimum(s, gap - s)), f * hte))
    nb = len(tb) - 1

    # Vertices (2-D) and edges.
    verts: dict[str, NDArray[np.float64]] = {}
    for nm, i in (("TEu", 0), ("Hu", i_hu), ("LE", i_le), ("Hl", i_hl), ("TEl", i_tel)):
        verts[nm] = wall[i]
        verts["o" + nm] = offset[i]
        verts["F" + nm] = far[i]
    # The base strip widens downstream, so that its cells at the outlet match the wake-cut cells.
    ymid = 0.5 * (te_u[1] + te_l[1])
    hb = max(gap, nb * yout[1])
    verts["Wu"] = np.array([x_out, ymid + hb / 2])
    verts["Wl"] = np.array([x_out, ymid - hb / 2])
    verts["Wou"] = np.array([x_out, ymid + hb / 2 + yout[n_in]])
    verts["Wol"] = np.array([x_out, ymid - hb / 2 - yout[n_in]])
    verts["Wfu"] = np.array([x_out, radius_c])
    verts["Wfl"] = np.array([x_out, -radius_c])

    # edges[(a, b)] = (polyLine inner points or None, mesh point positions as arc fractions a->b)
    edges: dict[tuple[str, str], tuple[NDArray[np.float64] | None, NDArray[np.float64]]] = {}

    def frac_of(pts):
        s = _arclen(pts)
        return s / s[-1]

    # The edges of each side run from its trailing edge to the leading edge (the lower side on
    # the reversed polygon), so that the two sides have the same arithmetic.
    sides = (
        (("TEu", "Hu", "LE"), s_u, n_ua, xy, ihu, ile, np.arange(0, i_le + 1)),
        (("TEl", "Hl", "LE"), s_l, n_la, rev_xy, n_xy - 1 - ihl, n_xy - 1 - ile,
         np.arange(i_tel, i_le - 1, -1)),
    )
    for (te, h, le), s_o, n_a, poly, p_h, p_le, rows in sides:
        segments = ((te, h, 0, n_a, 0, p_h), (h, le, n_a, len(rows) - 1, p_h, p_le))
        for a, b, k0, k1, p0, p1 in segments:
            # The wall edge goes through the section points; the mesh points are at arc
            # fractions of the polygon.
            r = rows[k0:k1 + 1]
            edges[(a, b)] = (poly[p0 + 1:p1], (s_o[k0:k1 + 1] - s_o[k0]) / (s_o[k1] - s_o[k0]))
            edges[("o" + a, "o" + b)] = (offset[r][1:-1], frac_of(offset[r]))
            edges[("F" + a, "F" + b)] = (far[r][1:-1], frac_of(far[r]))
    y_in = ywall[:n_in + 1] / ywall[n_in]
    y_o = ywall[n_in:] - ywall[n_in]
    for nm in ("TEu", "Hu", "LE", "Hl", "TEl"):
        edges[(nm, "o" + nm)] = (None, y_in)
        edges[("o" + nm, "F" + nm)] = (None, y_o / y_o[-1])
    fw = xw / xw[-1]
    for a, b in (("TEu", "Wu"), ("TEl", "Wl"), ("oTEu", "Wou"), ("oTEl", "Wol")):
        edges[(a, b)] = (None, fw)
    # The far edges above and below the wake: the first cell is the far-arc cell next to it.
    for a, b, i0, i1 in (("FTEu", "Wfu", 0, 1), ("FTEl", "Wfl", len(far) - 1, len(far) - 2)):
        xf = _geom_dist(float(np.hypot(*(far[i1] - far[i0]))), lw, nw)
        edges[(a, b)] = (None, xf / xf[-1])
    y_out_in = yout[:n_in + 1] / yout[n_in]
    y_out_o = yout[n_in:] - yout[n_in]
    edges[("Wu", "Wou")] = (None, y_out_in)
    edges[("Wl", "Wol")] = (None, y_out_in)
    edges[("Wou", "Wfu")] = (None, y_out_o / y_out_o[-1])
    edges[("Wol", "Wfl")] = (None, y_out_o / y_out_o[-1])
    edges[("TEl", "TEu")] = (None, tb / tb[-1])
    edges[("Wl", "Wu")] = (None, np.linspace(0, 1, nb + 1))

    # Blocks: corners counter-clockwise (a, b, c, d); a->b is x1, a->d is x2.
    blocks = [
        ("uai", ("Hu", "TEu", "oTEu", "oHu"), {"x2min": "foil_flap"}),
        ("ufi", ("LE", "Hu", "oHu", "oLE"), {"x2min": "foil_main"}),
        ("lfi", ("Hl", "LE", "oLE", "oHl"), {"x2min": "foil_main"}),
        ("lai", ("TEl", "Hl", "oHl", "oTEl"), {"x2min": "foil_flap"}),
        ("uao", ("oHu", "oTEu", "FTEu", "FHu"), {"x2max": "farfield"}),
        ("ufo", ("oLE", "oHu", "FHu", "FLE"), {"x2max": "farfield"}),
        ("lfo", ("oHl", "oLE", "FLE", "FHl"), {"x2max": "farfield"}),
        ("lao", ("oTEl", "oHl", "FHl", "FTEl"), {"x2max": "farfield"}),
        ("uwi", ("TEu", "Wu", "Wou", "oTEu"), {"x1max": "farfield"}),
        ("uwo", ("oTEu", "Wou", "Wfu", "FTEu"), {"x1max": "farfield", "x2max": "farfield"}),
        ("lwi", ("oTEl", "Wol", "Wl", "TEl"), {"x1max": "farfield"}),
        ("lwo", ("FTEl", "Wfl", "Wol", "oTEl"), {"x1max": "farfield", "x2min": "farfield"}),
        ("base", ("TEl", "Wl", "Wu", "TEu"), {"x1min": "foil_flap", "x1max": "farfield"}),
    ]

    def edge_fr(a, b):
        if (a, b) in edges:
            return edges[(a, b)][1]
        return 1 - edges[(b, a)][1][::-1]

    names = list(verts)
    idx = {nm: i for i, nm in enumerate(names)}
    nv = len(names)

    def grading(fr):
        return [[float(x), 1, 1] for x in np.diff(fr)]

    def hex_ids(corner_names):
        v = [idx[nm] for nm in corner_names]
        return v + [i + nv for i in v]

    vertex_list = [[float(verts[nm][0]), float(verts[nm][1]), z]
                   for z in (0.0, SPAN) for nm in names]
    block_list: list[Any] = []
    n_cells = 0
    for name, (a, b, c, dd), _ in blocks:
        g1, g1b = grading(edge_fr(a, b)), grading(edge_fr(dd, c))
        g2, g2b = grading(edge_fr(a, dd)), grading(edge_fr(b, c))
        if len(g1) != len(g1b) or len(g2) != len(g2b):
            raise AssertionError(f"block {name}: edge counts differ")
        n_cells += len(g1) * len(g2)
        block_list += ["hex", hex_ids((a, b, c, dd)), name, [len(g1), len(g2), 1], "edgeGrading",
                       [g1, g1b, g1b, g1, g2, g2b, g2b, g2, 1, 1, 1, 1]]
    edge_list: list[Any] = []
    for (a, b), (curve, _) in edges.items():
        if curve is None:
            continue
        for z, off in ((0.0, 0), (SPAN, nv)):
            edge_list += ["polyLine", idx[a] + off, idx[b] + off,
                          [[float(p[0]), float(p[1]), z] for p in curve]]
    faces = {"x1min": (0, 4, 7, 3), "x1max": (1, 2, 6, 5), "x2min": (0, 1, 5, 4),
             "x2max": (3, 7, 6, 2)}
    boundary: list[Any] = []
    for patch, kind in PATCHES.items():
        patch_faces = []
        for _, corner_names, patch_of in blocks:
            v = hex_ids(corner_names)
            patch_faces += [[v[k] for k in faces[side]]
                            for side, p in patch_of.items() if p == patch]
        boundary.append((patch, {"type": kind, "faces": patch_faces}))
    empty_faces = []
    for _, corner_names, _ in blocks:
        v = hex_ids(corner_names)
        empty_faces += [[v[0], v[3], v[2], v[1]], [v[4], v[5], v[6], v[7]]]
    boundary.append(("frontAndBack", {"type": "empty", "faces": empty_faces}))

    return MeshPlan(
        block_mesh_dict={
            "scale": 1,
            "vertices": vertex_list,
            "blocks": block_list,
            "edges": edge_list,
            "boundary": boundary,
            "mergePatchPairs": [],
        },
        wall_points=wall,
        n_cells=n_cells,
        base_cells=nb,
        hte=hte,
        layer={"n_normal": n_tot, "n_inner": n_in, "first_cell": float(ywall[1]),
               "growth": float(np.exp(cc)), "inner_height": float(d_in)},
    )
