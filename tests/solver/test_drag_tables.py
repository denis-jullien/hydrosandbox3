"""The drag branch of a section table and its reading (design 19.36)."""

import dataclasses

import numpy as np
import pytest
from table_fixture import FLAPS_RAD, RE, make_table

from hydrosandbox.definition.section_table import SectionTable
from hydrosandbox.solver.drag_tables import CL_NODES, branch_of, read_drag


def _cd(cl, f, r, tripped=False):
    return 0.01 + 0.005 * cl**2 + 0.001 * f + 0.002 * r + (0.003 if tripped else 0.0)


def _read(branch, cl, f=1, r=2):
    one = np.array([cl])
    out = read_drag(branch, one, np.log10(RE[r]) * np.ones(1), FLAPS_RAD[f] * np.ones(1))
    return tuple(float(v[0]) for v in out)


def test_the_branch_ends_at_the_largest_lift():
    branch = branch_of(make_table(), "free")
    assert branch.cd.shape == (3, 3, CL_NODES)
    assert np.allclose(branch.cl_high, 1.2) and np.allclose(branch.cl_low, -1.6)
    assert not branch.open_high.any() and branch.open_low.all()
    cut = branch_of(make_table(alpha_max_deg=10.0), "tripped")
    assert cut.open_high.all()
    assert np.allclose(cut.cl_high, 1.0)
    assert branch.confidence_min == 1.0


def test_read_drag_at_nodes_and_between():
    branch = branch_of(make_table(), "free")
    cd, low, high = _read(branch, 0.5, f=1, r=2)
    assert abs(cd - _cd(0.5, 1, 2)) < 1e-12 and (low, high) == pytest.approx((-1.6, 1.2))
    tripped = branch_of(make_table(), "tripped")
    assert abs(_read(tripped, 0.5, 1, 2)[0] - _cd(0.5, 1, 2, True)) < 1e-12
    one = np.array([0.5])
    # the middle of the flap axis, between the nodes 0 and 1
    mid_flap = read_drag(branch, one, np.log10(RE[2]) * np.ones(1), np.array([-0.1]))[0][0]
    assert abs(mid_flap - 0.5 * (_cd(0.5, 0, 2) + _cd(0.5, 1, 2))) < 1e-12
    # the middle of the Reynolds axis, between the nodes 1 and 2
    mid_re = read_drag(branch, one, np.array([5.75]), np.zeros(1))[0][0]
    assert abs(mid_re - 0.5 * (_cd(0.5, 1, 1) + _cd(0.5, 1, 2))) < 1e-12


def test_read_drag_takes_the_end_value_outside():
    branch = branch_of(make_table(), "free")
    assert _read(branch, 2.0)[0] == pytest.approx(_cd(1.2, 1, 2), abs=1e-12)
    assert _read(branch, -3.0)[0] == pytest.approx(_cd(-1.6, 1, 2), abs=1e-12)
    one, zero = np.array([0.5]), np.zeros(1)
    first = read_drag(branch, one, np.log10(RE[0]) * np.ones(1), FLAPS_RAD[1] * np.ones(1))
    low = read_drag(branch, one, np.log10(RE[0]) - 1.0 + zero, FLAPS_RAD[1] * np.ones(1))
    assert all(a == b for a, b in zip(first, low, strict=True))
    last = read_drag(branch, one, np.log10(RE[2]) * np.ones(1), FLAPS_RAD[2] * np.ones(1))
    high = read_drag(branch, one, np.log10(RE[2]) + 1.0 + zero, FLAPS_RAD[2] + 1.0 + zero)
    assert all(a == b for a, b in zip(last, high, strict=True))
    flap_low = read_drag(branch, one, np.log10(RE[2]) * np.ones(1), np.array([-5.0]))
    assert flap_low[0][0] == _read(branch, 0.5, f=0, r=2)[0]


def test_a_table_with_no_flap_ignores_the_flap():
    branch = branch_of(make_table(hinge=None), "free")
    assert branch.n_flap == 1
    one = np.array([0.5])
    a = read_drag(branch, one, np.log10(RE[1]) * np.ones(1), np.array([0.3]))[0][0]
    b = read_drag(branch, one, np.log10(RE[1]) * np.ones(1), np.array([-0.3]))[0][0]
    assert a == b and abs(a - _cd(0.5, 0, 1)) < 1e-12


def test_the_reading_keeps_the_shape():
    branch = branch_of(make_table(), "free")
    cl = np.full((4, 5), 0.5)
    cd, low, high = read_drag(branch, cl, np.full((4, 5), 5.7), np.zeros((4, 5)))
    assert cd.shape == low.shape == high.shape == (4, 5)
    assert isinstance(make_table(), SectionTable)


def test_the_branch_keeps_the_confidence_of_each_cell():
    table = make_table()
    conf = table.confidence.copy()
    conf[1, 2, 1, 40] = 0.3  # inside the sweep of the tripped branch (alpha -16 to 12 deg)
    conf[0, 0, 0, 0] = 0.1  # the free branch only
    cells = branch_of(dataclasses.replace(table, confidence=conf), "tripped")
    assert cells.confidence.shape == (3, 3)
    assert cells.confidence[2, 1] == 0.3 and cells.confidence.sum() == 8 + 0.3
    assert cells.confidence_min == 0.3
    free = branch_of(dataclasses.replace(table, confidence=conf), "free")
    assert free.confidence[0, 0] == 0.1 and free.confidence_min == 0.1
    # a low value after the largest lift (alpha 20 deg) is not in the branch
    conf[1, 0, 0, -1] = 0.01
    out = branch_of(dataclasses.replace(table, confidence=conf), "tripped")
    assert out.confidence[0, 0] == 1.0
