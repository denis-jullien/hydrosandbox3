"""Rule E in the march (design 19.23): the newest wake row of the part that ends ahead starts at
the common point of the junction line, and the patch triangles of each step are in the matrix
and in the loads with the circulation of the trailing-edge ring at that step."""

import numpy as np
from helpers import lone_wing, tee

import hydrosandbox as hs
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.junction import junction_wake
from hydrosandbox.solver.reference.kernels import WAKE_CORE
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import FlowSettings

SETTINGS = FlowSettings(dt_s=0.005, te_fraction=0.2, wake_length_m=3.0, density_kgm3=1025.0,
                        wake_core=WAKE_CORE, free_wake_m=None)
SWAY = np.array([6.0, 0.5, 0.2, 0.0, 0.0, 0.0])
NO_CORE_LINE = ("wake_core 0 with a junction (strut on foil): the loads at the junction have no "
                "core and are not valid (design 19.23)")

# `part_wrench` of the lone wing of 16 strips, 10 steps at `SWAY`, `SETTINGS`, at the commit
# before rule E in the march (8108ea8): Fz of each step and the wrench of the last step.
WING_FZ = [-56.37530577876938, -128.9330761759158, -130.15961735750417, -132.84469106541127,
           -135.5873072860728, -138.0731049674881, -140.24347432365388, -142.1125721826545,
           -143.7146227285889, -145.0867700153806]
WING_LAST = [3.439557128127397, -0.014060867697465229, -145.0867700153806,
             -0.7202209859104586, -2.0272608392720284, 0.003724491004848635]


def _march(lay, steps):
    nu = np.tile(SWAY, (steps, 1))
    return march(lay, MarchInput(nu, ({},) * steps, None), SETTINGS)


def _on_line(lay, line):
    """The `(strip, side)` pairs of the node line `line`."""
    return [(int(s), int(g)) for s, g in np.argwhere(lay.strip_line == line)]


def test_newest_row_starts_at_the_common_corner():
    # The strut ends 30 mm ahead of the foil trailing edge: the strut foot strip gets the patch,
    # and its newest wake row starts at the aft corner of the foil strips on the junction line.
    vessel, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, foil_strips=16, strut_strips=8)
    lay = layout(vessel, mesh)
    out = _march(lay, 2)
    strips = len(lay.te_ring)
    assert out.wake_corners.shape == (strips, 4, 3)
    newest = out.wake_corners[:strips]
    (line_a, line_b), = lay.junction_line
    (foot, side), = _on_line(lay, line_a)
    assert lay.part_names[lay.strip_part[foot]] == "strut"
    common = out.patch_corners[-1, 2]
    np.testing.assert_array_equal(newest[foot, side], common)
    aft = out.geometry.corners[lay.te_ring][:, [3, 2]]
    for strip, foil_side in _on_line(lay, line_b):
        np.testing.assert_array_equal(aft[strip, foil_side], common)
        np.testing.assert_array_equal(newest[strip, foil_side], common)
    # The patch is that of `junction_wake` at the last geometry, with the circulation of the
    # trailing-edge ring of the foot strip at the last step.
    junction = junction_wake(lay, out.geometry)
    np.testing.assert_array_equal(out.patch_corners, junction.patch_corners)
    np.testing.assert_array_equal(out.patch_gamma, out.gamma[-1, lay.te_ring[junction.patch_strip]])
    assert set(junction.patch_strip.tolist()) == {foot}


def test_no_junction_march_is_unchanged():
    vessel, mesh = lone_wing(16)
    lay = layout(vessel, mesh)
    out = _march(lay, 10)
    np.testing.assert_allclose(out.part_wrench[:, 0, 2], WING_FZ, rtol=1e-12)
    np.testing.assert_allclose(out.part_wrench[-1, 0], WING_LAST, rtol=1e-12, atol=1e-12)
    assert out.patch_corners.shape == (0, 4, 3)
    assert out.patch_gamma.shape == (0,)


def test_prescribed_fields_list_the_patch_after_the_wake():
    vessel, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, foil_strips=16, strut_strips=8)
    # `free_wake_m=None`: the march of `SETTINGS` (design 19.31, "Which engine runs which test").
    model = hs.Lattice(wake_length_m=3.0, free_wake_m=None)
    sim = hs.build(vessel, mesh, hs.Config(dt_s=0.005, model=model), engine="reference")
    result = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0, hs.flight.sway: 0.5,
                                           hs.flight.heave: 0.2}, duration_s=0.01))
    out = _march(sim.layout, 3)
    fields = result.fields
    wake = len(out.wake_corners)
    assert len(fields.wake_corners) == wake + len(out.patch_corners) > wake
    np.testing.assert_array_equal(fields.wake_corners[:wake], out.wake_corners)
    np.testing.assert_array_equal(fields.wake_corners[wake:], out.patch_corners)
    np.testing.assert_array_equal(fields.wake_gamma[wake:], out.patch_gamma)


def test_wake_core_zero_march_is_finite_on_the_tee():
    # No wake core and so no patch core: the loads stay finite, and the result has the health
    # line of ruling R11.
    vessel, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, foil_strips=16, strut_strips=8)
    config = hs.Config(dt_s=0.005, model=hs.Lattice(wake_length_m=3.0, wake_core=0.0))
    result = hs.build(vessel, mesh, config, engine="reference").prescribed(
        hs.Prescribed({hs.flight.surge: 6.0, hs.flight.sway: 0.5, hs.flight.heave: 0.2},
                      duration_s=0.05))
    assert np.all(np.isfinite(result.total_wrench_body))
    assert result.health == (NO_CORE_LINE,)
