"""The station tables of a hull: cuts, areas and axes, on a box with a known answer."""

import os
from concurrent.futures import ProcessPoolExecutor
from math import cos, radians, sin
from multiprocessing import get_context

import numpy as np
import oracle
import pytest

from hydrosandbox.hull.section import added_mass_m2
from hydrosandbox.hull.tables import PANELS, cut, one_blas_thread, station_tables, wet_lines


def _box(x=(0.0, 2.0), y=(-0.2, 0.3), z=(-0.4, 0.1)) -> np.ndarray:
    """A closed box in body axes, its triangles outward."""
    c = np.array([(a, b, d) for a in x for b in y for d in z])
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tri = [c[[q[0], q[i], q[i + 1]]] for q in quads for i in (1, 2)]
    middle = c.mean(axis=0)
    return np.array([t if np.dot(np.cross(t[1] - t[0], t[2] - t[0]), t[0] - middle) > 0
                     else t[::-1] for t in tri])


def test_a_cut_is_one_closed_contour_with_the_water_outside():
    (loop,) = cut(_box(), 0.7)
    assert loop[0] == pytest.approx(loop[-1])
    (y0, z0), (y1, z1) = loop[:-1].T, loop[1:].T
    assert np.sum(0.5 * (z0 + z1) * (y1 - y0)) == pytest.approx(0.25)
    with pytest.raises(ValueError, match="not closed"):
        cut(_box()[:-1], 1.0)  # a side has a hole


def test_the_box_upright():
    t = station_tables(_box(), stations=4, heel_rad=[0.0], immersions=6)
    d = t.immersion_m[1:-1]
    assert t.x_m == pytest.approx([0.25, 0.75, 1.25, 1.75])
    assert t.lowest_m == pytest.approx(0.1)
    assert t.area_m2[2, 0, 1:-1] == pytest.approx(0.5 * d)
    assert t.centroid_m[2, 0, 1:-1, 0] == pytest.approx(0.05)
    assert t.centroid_m[2, 0, 1:-1, 1] == pytest.approx(0.1 - 0.5 * d)
    assert t.beam_m[2, 0, 1:-1] == pytest.approx(0.5)
    assert t.girth_m[2, 0, 1:-1] == pytest.approx(0.5 + 2 * d)
    assert t.side_m[2, 0, 1:-1] == pytest.approx(d)
    assert not t.area_m2[2, 0, 0]
    # Roll about the origin of the station: the direct solve with the lever in it.
    k = 3
    water = 0.1 - t.immersion_m[k]
    a = added_mass_m2([[(-0.2, 0.0), (-0.2, 0.1 - water), (0.3, 0.1 - water), (0.3, 0.0)]],
                      per_run=PANELS)
    got = t.added_m[2, 0, k]
    assert got[:2, :2] == pytest.approx(a[:2, :2], abs=1e-12)
    assert got[2, 2] == pytest.approx(a[2, 2] - 2 * water * a[0, 2] + water**2 * a[0, 0])


def test_the_tables_start_at_a_stern_edge():
    t = station_tables(_box(), stations=3, heel_rad=[0.0], immersions=3, from_x_m=0.5)
    assert t.x_m == pytest.approx([0.75, 1.25, 1.75]) and t.length_m == pytest.approx(0.5)
    with pytest.raises(ValueError, match="not on the mesh"):
        station_tables(_box(), stations=3, heel_rad=[0.0], immersions=3, from_x_m=2.0)


def test_heel_puts_starboard_down():
    h = radians(20.0)
    t = station_tables(_box(), stations=1, heel_rad=[-h, 0.0, h], immersions=5)
    assert t.lowest_m[0, 2] == pytest.approx(0.3 * sin(h) + 0.1 * cos(h))  # the starboard bilge
    assert t.centroid_m[0, 2, 0, 0] == pytest.approx(0.3 * cos(h) - 0.1 * sin(h))
    assert t.lowest_m[0, 0] == pytest.approx(0.2 * sin(h) + 0.1 * cos(h))  # the port bilge


def test_a_section_all_below_the_water_keeps_its_area():
    (loop,) = cut(_box(), 0.7)
    (line,) = wet_lines([loop], -1.0)
    assert len(line) == len(loop)
    assert not wet_lines([loop], 0.2)


def test_a_worker_has_one_blas_thread(monkeypatch):
    monkeypatch.setenv("OPENBLAS_NUM_THREADS", "4")
    monkeypatch.delenv("OMP_NUM_THREADS", raising=False)
    with one_blas_thread(), ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool:
        assert pool.submit(oracle.blas_threads).result() == 1
    assert os.environ["OPENBLAS_NUM_THREADS"] == "4" and "OMP_NUM_THREADS" not in os.environ
