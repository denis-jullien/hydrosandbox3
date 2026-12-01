"""The MiniPOC against its STEP reference (design 7.4 of the studio workbench): the measure made
by hand on 2026-11-28 (each built part of the MiniPOC against its own shells of the STEP file,
with libigl, from the vertices of the lofts: 95 % of the vertices within 0.12 mm for the
elevators, 0.31 mm for the rudders, 0.49 and 1.03 mm for the two front struts, 2.63 mm for the
front foil), made again by `hs.reference.distances` on the saved MiniPOC project.

The hand measure used a deflection of 1.0 mm and 0.1 rad for the triangles of the STEP file; the
reader's default is 1.0245 mm, so the values can move by some hundredths of a millimetre. The
front foil is 2.63 mm off at the 95th percentile because the simulator turns it 2 degrees nose up
about its quarter chord and the CAD has it at 0.

It reads the STEP file: marker `cad_slow`; run it under a memory cap
(`systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 ...`).
"""

import math
from typing import Any

import pytest
from built_crafts import saved_minipoc
from minipoc_reference import lifting_surfaces

import hydrosandbox as hs

MM = 1e-3


@pytest.fixture(scope="module")
def summaries() -> dict[str, Any]:
    vessel, plan = saved_minipoc()
    made = hs.mesh(vessel, plan)
    found = hs.reference.distances([lifting_surfaces()], made, tolerance_m=1.0 * MM)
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
        "lifting_surfaces: WingIBPort, WingIBStbd, WingOBPort, WingOBStbd",)
    assert all(summary.no_counterpart == 0 for summary in s.values())
