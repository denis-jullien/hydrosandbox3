"""The sea in a case: `Prescribed(sea=, heading_deg=)`, `Solve.sea_surface`, the document of a
`Sea` (plan B, task 2)."""

import json

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.project.document import from_document, identity, to_document

SEA = hs.Sea.regular(height_m=0.1, period_s=2.5, from_deg=0.0)
MOTION = {hs.flight.surge: 6.0}


def test_a_case_with_no_sea_keeps_its_document_and_its_identity():
    case = hs.Prescribed(MOTION, duration_s=1.0)
    document = to_document(case)
    assert "sea" not in document and "heading_deg" not in document
    assert sorted(document) == ["angles", "declared_at", "duration_s", "format", "gust", "motion",
                                "type"]
    assert identity(document) == "1ad7b4f691baa8f9"       # the value on `main` fe8b2be


def test_a_case_with_a_sea_goes_through_its_document():
    case = hs.Prescribed(MOTION, duration_s=1.0, sea=SEA, heading_deg=45.0,
                         pose={hs.flight.height: -1.0})
    back = from_document(to_document(case))
    assert back.sea == SEA and back.sea.digest == SEA.digest
    assert back.heading_deg == 45.0
    assert identity(to_document(back)) == identity(to_document(case))
    other = hs.Prescribed(MOTION, duration_s=1.0, sea=SEA.scaled(2.0), heading_deg=45.0,
                          pose={hs.flight.height: -1.0})
    assert identity(to_document(other)) != identity(to_document(case))


def test_the_document_of_a_sea_holds_the_table_and_the_depth():
    sea = hs.Sea.jonswap(significant_height_m=0.2, peak_period_s=2.5, from_deg=60.0, seed=1,
                         depth_m=25.0)
    back = from_document(to_document(sea))
    assert back == sea and back.depth_m == 25.0
    for name in ("amplitude_m", "omega_rads", "toward_rad", "phase_rad"):
        assert np.array_equal(getattr(back, name), getattr(sea, name))


@pytest.mark.parametrize("fields, word", [
    ({"sea": 3.0}, "sea"),
    ({"sea": SEA, "gust": hs.SineGust((0.0, 0.0, 0.1), 2.0)}, "not both"),
    ({"heading_deg": 10.0}, "only with a sea"),
    ({"sea": SEA, "heading_deg": 400.0}, "heading_deg"),
    ({"sea": SEA, "heading_deg": float("nan")}, "heading_deg"),
])
def test_refusals_of_a_prescribed_case(fields, word):
    with pytest.raises(hs.InvalidDefinition, match=word):
        hs.Prescribed(MOTION, duration_s=1.0, **fields)


def test_a_rate_with_a_sea_is_taken():
    hs.Prescribed({hs.flight.surge: 6.0, hs.flight.yaw_rate: 0.1}, duration_s=1.0, sea=SEA)


def test_a_captive_case_refuses_a_sea():
    with pytest.raises(hs.InvalidDefinition, match="steady solve.*hs.Prescribed"):
        hs.Captive(MOTION, sea=SEA)
    hs.Captive(MOTION, sea=None)


def test_sea_surface_is_a_flow_setting_with_no_trace_at_its_default():
    base = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert base.sea_surface == "plane"
    assert "sea_surface" not in to_document(base)
    # the value on main df3096f (each wake row) with the coarse wave table of the tests
    # (tests/conftest.py)
    assert base.with_(wake_merge=0.0).flow_id == "ae8db7c1484065f1"
    calm = base.with_(sea_surface="calm")
    assert calm.flow_id != base.flow_id
    assert calm.mesh_id == base.mesh_id and calm.viscous_id == base.viscous_id
    assert from_document(to_document(calm)).sea_surface == "calm"
    with pytest.raises(hs.InvalidDefinition, match="sea_surface"):
        hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                 sea_surface="wave")  # type: ignore[arg-type]


def test_sea_surface_calm_goes_through_a_whole_project_folder(tmp_path):
    # The round trip of `tests/project/test_project.py`: save, then load. The solve keeps
    # "calm", so the flow id and the project id stay the same.
    calm = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    sea_surface="calm")
    project = hs.Project(hs.reference_boat(), calm)
    project.save(tmp_path)
    assert json.loads((tmp_path / "solve.json").read_text())["sea_surface"] == "calm"
    back = hs.Project.load(tmp_path)
    assert back.solve.sea_surface == "calm" and back.solve == calm
    assert back.solve.flow_id == calm.flow_id and back.id == project.id
