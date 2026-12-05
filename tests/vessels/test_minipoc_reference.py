"""The MiniPOC against its STEP reference (design 7.4 of the studio workbench): the measure made
by hand on 2026-11-28 (each built part of the MiniPOC against its own shells of the STEP file,
with libigl, from the vertices of the lofts: 95 % of the vertices within 0.12 mm for the
elevators, 0.31 mm for the rudders, 0.49 and 1.03 mm for the two front struts, 2.63 mm for the
front foil), made again by `hs.reference.distances` on the frozen typed MiniPOC
(`built_crafts.typed_minipoc`).

The hand measure used a deflection of 1.0 mm and 0.1 rad for the triangles of the STEP file; the
reader's default is 1.0245 mm, so the values can move by some hundredths of a millimetre. The
front foil is 2.63 mm off at the 95th percentile because the simulator turns it 2 degrees nose up
about its quarter chord and the CAD has it at 0.

Stage 3, Task 7: the references are `hs.Reference` records on the craft (`hs.Craft(...,
references=...)`), placed by `hs.Placement` (`tests/minipoc_reference.py`), and the measure takes
the craft. The bounds did not change. The name of the STEP reference is the stem of its file:
`minipoc_surfaces_and_points` (it was `lifting_surfaces`).

The test of the STEP file reads the STEP file: marker `cad_slow`; run it under a memory cap
(`systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 ...`). The test of the hull
reads the STL file only (no CAD kernel): it has no marker.
"""

import math
from typing import Any

import numpy as np
import pytest
from built_crafts import typed_minipoc
from minipoc_reference import hull, with_references

import hydrosandbox as hs

MM = 1e-3


@pytest.fixture(scope="module")
def summaries() -> dict[str, Any]:
    vessel, plan = typed_minipoc()
    craft = with_references(vessel)
    made = hs.mesh(craft, plan)
    found = hs.reference.distances(craft, made, tolerance_m=1.0 * MM)
    for name, (d, _) in found.items():  # match names the groups of each part: no cap
        assert d is None or d.cap_m == math.inf, name
    return {name: summary for name, (_, summary) in found.items()}


@pytest.mark.cad_slow
def test_the_minipoc_against_its_step(summaries):
    s = summaries
    for side in ("stbd", "port"):
        assert s[f"elevator_{side}"].p95_m == pytest.approx(0.12 * MM, abs=0.03 * MM)
        assert s[f"rudder_{side}"].p95_m == pytest.approx(0.31 * MM, abs=0.05 * MM)
        assert 0.3 * MM <= s[f"front_strut_{side}"].p95_m <= 1.3 * MM
        assert not s[f"pod_{side}"].measured
        assert s[f"pod_{side}"].p95_m is None
    assert s["front_foil"].p95_m == pytest.approx(2.63 * MM, abs=0.15 * MM)
    assert s["front_foil"].against == (
        "minipoc_surfaces_and_points: WingIBPort, WingIBStbd, WingOBPort, WingOBStbd",)
    assert all(summary.no_counterpart == 0 for summary in s.values())


def test_the_hull_reference_is_in_metres_in_the_gomboc_root_frame():
    # The hull file MINIPOC_2m_cut.stl is in metres, in the axes of the Gomboc project (the axes
    # of vessels/minipoc/minipoc.py): x forward from the transom, y to port, z up from the base
    # line. The point (x_ref_lcb_m, 0, z_datum_m) = (0.85, 0, 0.135) m is the body origin. So its box in body axes is x -0.85 to 1.15, y +-0.135, z 0.135 - 0.409 to
    # 0.135 - 0.0024 (measured 2026-11-29). This test was in tests/vessels/test_minipoc_files.py
    # (commit a748f60), on the spec of the deleted YAML file.
    made = hs.reference.read(hull())
    np.testing.assert_allclose(made.points.min(axis=0), [-0.85, -0.135, -0.274], atol=1e-3)
    np.testing.assert_allclose(made.points.max(axis=0), [1.15, 0.135, 0.1326], atol=1e-3)
