# tests/test_describe.py
import dataclasses
import json

import pytest

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition, UnknownKeys
from hydrosandbox.mesh.gates import mean_trailing_ring_chord_m, step_ratio, step_ratios
from hydrosandbox.mesh.mesh import lattices


def test_describe_needs_no_mesh_and_reports_the_step_ratio():
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    d = hs.describe(v, plan)
    text, doc = d.text(), d.document()
    assert v.id in text and "yaw: joint" in text and "flap_port_cmd" in text
    row = next(r for r in doc["part_mesh"] if r["part"] == "front_foil")
    assert row["chordwise"] == 4
    lo, hi = row["step_ratio"]
    # Mean trailing ring chord 0.0305 m on the cambered mean line: 0.6565 and 1.641. In planform
    # it is 0.0303 m: the chord goes from 0.10 m (tip) to 0.14 m (root), and the lattice leaves out
    # a free tip width of a quarter strip (0.1 / 4.25 m) at each tip. Assertion changed by ruling
    # of the coordinator (task 13).
    chord = mean_trailing_ring_chord_m(lattices(v, plan)["front_foil"])
    assert abs(lo - 4.0 * 0.005 / chord) < 1e-9 and abs(hi - 10.0 * 0.005 / chord) < 1e-9
    planform = (0.10 + 0.04 * 0.5 * (1.0 + 0.25 / 4.25)) / 4
    assert abs(lo - 4.0 * 0.005 / planform) < 0.01 and abs(hi - 10.0 * 0.005 / planform) < 0.02
    assert hs.describe(v).document()["part_mesh"] is None


# Tests added after the brief's test: the behaviours that the brief and the rulings mandate.

def _plan(v, dt_s=0.005):
    return hs.Solve(dt_s=dt_s, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))


def test_describe_document_has_plain_json_values_and_each_part():
    v = hs.reference_boat()
    doc = hs.describe(v, _plan(v)).document()
    assert json.loads(json.dumps(doc)) == doc            # plain JSON values only
    assert set(doc) == {"craft", "parts", "frames", "controls", "signals", "part_mesh", "solve"}
    assert doc["craft"] == {"name": "reference", "id": v.id, "declared_at": v.declared_at,
                            "body": {"mass_kg": 70.0, "cg_m": [0.0, 0.0, 0.0],
                                     "inertia_cg_kgm2": [[20.0, 0.0, 0.0], [0.0, 35.0, 0.0],
                                                         [0.0, 0.0, 35.0]],
                                     "declared_at": v.body.declared_at}}
    assert [p["name"] for p in doc["parts"]] == list(v.part_names())
    foil = next(p for p in doc["parts"] if p["name"] == "elevator")
    assert foil["type"] == "Foil" and foil["on"] == "yaw"
    assert foil["declared_at"] == v.part("elevator", hs.Foil).declared_at
    assert next(p for p in doc["parts"] if p["name"] == "front_foil")["on"] is None
    assert [f["frame"] for f in doc["frames"]] == ["body", "rake", "yaw"]
    yaw = doc["frames"][2]
    assert yaw["parent"] == "rake" and yaw["kind"] == "joint" and yaw["angle"] == "yaw.angle"
    assert yaw["axis"] == [0.0, 0.0, 1.0] and yaw["at_m"] == [-0.83, 0.0, 0.0]
    assert yaw["limits_rad"] == [-0.35, 0.35] and yaw["rotation"] is None
    prop = next(c for c in doc["controls"] if c["name"] == "prop_cmd")
    assert prop == {"name": "prop_cmd", "unit": "rev/s", "limits": [0.0, 100.0], "drives": ["prop"],
                    "travels": [[0.0, 100.0]], "actuator": "prop", "time_constant_s": 0.1}
    assert [c["name"] for c in doc["controls"]] == [str(c) for c in v.controls()]
    assert {"name": "rake.angle", "unit": "rad"} in doc["signals"]
    assert len(doc["signals"]) == len(v.signals())


def test_describe_plan_rows_are_the_lattice_counts_and_the_gate_values():
    v = hs.reference_boat()
    plan = _plan(v)
    rows = hs.describe(v, plan).document()["part_mesh"]
    assert [r["part"] for r in rows] == [p.name for p in v.lifting_parts()]
    made = lattices(v, plan)
    for part, row in zip(v.lifting_parts(), rows):
        lat = made[part.name]
        assert row["chordwise"] == plan.part(v, part.name).chordwise == lat.x_over_c.size - 1
        assert row["spanwise"] == lat.eta.size - 1
        assert row["mean_chord_m"] == pytest.approx(part.shape.mean_chord_m, rel=1e-12)
        assert row["step_ratio"] == pytest.approx(list(step_ratios(lat, plan)), rel=1e-12)
        gate = step_ratio(lat, plan)
        assert gate.value == pytest.approx(max(row["step_ratio"], key=lambda r: max(0.5 / r, r / 2.0)))
    assert hs.describe(v, plan).document()["solve"] == {
        "mesh_id": plan.mesh_id, "dt_s": 0.005, "reference_speed_ms": 6.0,
        "speed_range_ms": [4.0, 10.0], "step_ratio_limits": [0.5, 2.0],
    }


def test_describe_runs_no_gate():
    v = hs.reference_boat()
    plan = _plan(v, dt_s=0.02)                            # the step_ratio gate fails with this plan
    assert not hs.mesh_unchecked(v, plan).report.passed
    row = hs.describe(v, plan).document()["part_mesh"][0]
    assert row["step_ratio"][1] > 2.0                     # reported, not refused


def test_describe_text_has_the_tables_the_tree_and_the_plan():
    v = hs.reference_boat()
    text = hs.describe(v, _plan(v)).text()
    assert "craft: reference" in text and f"id: {v.id}" in text
    assert "body: mass 70 kg, centre of gravity (0, 0, 0) m" in text
    assert "parts (5):" in text and "front_foil   Foil       -" in text and "elevator     Foil       yaw" in text
    assert "  body\n    rake: joint at (-0.83, 0, 0) m, axis (0, 1, 0), travel -0.26 to 0.26 rad" in text
    assert "      yaw: joint at (-0.83, 0, 0) m" in text
    assert "flap_port_cmd  rad    -0.35 to 0.35  flap_port  flap_port" in text
    assert "prop_cmd       rev/s  0 to 100       prop       prop" in text
    assert "signals (9):" in text and "prop.speed       rev/s" in text
    assert "step ratio limits 0.5 to 2" in text and "0.6596 and 1.649" in text
    assert hs.describe(v).text().endswith("solve: none")


def test_describe_document_is_a_copy():
    v = hs.reference_boat()
    d = hs.describe(v)
    d.document()["craft"]["name"] = "changed"
    assert d.document()["craft"]["name"] == "reference"


def test_describe_gives_the_error_of_the_lattice():
    v = hs.reference_boat()
    plan = _plan(v)
    bad = plan.with_part("front_foil", chordwise=1)    # a foil with flaps needs chordwise >= 2
    with pytest.raises(InvalidDefinition, match="chordwise >= 2"):
        hs.describe(v, bad)
    # A part with no counts gets the rule; a name that is not a lifting part is refused.
    stranger = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                        parts={"front_foyl": hs.PartMesh(chordwise=4)})
    with pytest.raises(UnknownKeys, match="front_foyl; did you mean front_foil"):
        hs.describe(v, stranger)


# Added in the fix wave: the upper side of each lifting part is visible (review issue 3d).

def test_describe_shows_the_upper_direction_of_each_lifting_part():
    v = hs.reference_boat()
    rows = hs.describe(v, _plan(v)).document()["part_mesh"]
    assert {r["part"]: r["upper"] for r in rows} == {
        "front_foil": "-z", "front_strut": "+y", "elevator": "-z", "rudder": "+y"}
    assert "  part         chordwise  spanwise  upper" in hs.describe(v, _plan(v)).text()

    from helpers import BODY_PART

    inverted = hs.Foil("foil", sections=v.part("front_foil", hs.Foil).sections[::-1])
    w = hs.Craft("inverted", [inverted], body=BODY_PART)
    assert hs.describe(w, _plan(w)).document()["part_mesh"][0]["upper"] == "+z"


# Fix round 1 of the review of task 2: describe shows the lattice that the mesh makes, with the
# junction places of each part (design 19.13, item 1; design 6.3).

def test_describe_shows_the_lattice_of_the_mesh_with_its_junctions():

    from helpers import BODY_PART

    af = hs.Airfoil.naca4("0012")

    y_strut = -0.5 + 8.75 / 16.5                 # a strip centre of the layout with no junction
    foil = hs.Foil("f", sections=tuple(hs.Section((0.0, y, 0.45), 0.12, af) for y in (-0.5, y_strut, 0.5)))
    strut = hs.Strut("s", sections=tuple(hs.Section((0.0, y_strut, z), 0.12, af) for z in (0.0, 0.45)),
                     ends_on={"last": foil})
    v = hs.Craft("tee", [foil, strut], body=BODY_PART)
    plan = _plan(v)
    lat = hs.mesh_unchecked(v, plan).of(foil)
    assert lat.eta.size - 1 == 17                # the junction is a hard point: 9 + 8 strips
    row = next(r for r in hs.describe(v, plan).document()["part_mesh"] if r["part"] == "f")
    assert row["spanwise"] == 17
    assert row["step_ratio"] == pytest.approx(list(step_ratios(lat, plan)), rel=1e-12)


# Rule 3 of the POC craft design (6.3): describe shows the continuation of an end with a stated
# gap (`end_gap_m`); a row of a part with no stated gap has no such key.

def test_describe_shows_the_continuation_of_an_end_with_a_stated_gap():
    from helpers import BODY_PART

    af = hs.Airfoil.naca4("0012")
    wing = hs.Foil("wing", sections=tuple(hs.Section((0.0, y, 0.0), 0.5, af) for y in (-1.0, 1.0)))
    strut = hs.Strut("strut", sections=tuple(hs.Section((0.0, 0.3, z), 0.4, af)
                                             for z in (-0.65, -0.15)),
                     ends_on={"last": wing}, end_gap_m={"last": 0.16})
    v = hs.Craft("continued", [wing, strut], body=BODY_PART)
    plan = _plan(v)
    (record,) = hs.mesh_unchecked(v, plan).junctions
    described = hs.describe(v, plan)
    rows = {row["part"]: row for row in described.document()["part_mesh"]}
    assert "continued" not in rows["wing"]
    (item,) = rows["strut"]["continued"]
    assert item == {"end": "last", "other": "wing", "end_gap_m": 0.16, "moved_m": record.moved_m}
    assert item["moved_m"] == pytest.approx(0.15, abs=1e-9)
    assert ("continued: strut last end on wing, moved 0.15 m (end_gap_m 0.16 m)"
            in described.text().splitlines())


def test_a_faired_end_is_in_the_description_and_a_craft_with_none_has_no_key():
    wing = hs.Airfoil.naca4("0012")
    foil = hs.Foil("wing", (hs.Section((0.0, -0.5, 0.4), 0.1, wing),
                            hs.Section((0.0, 0.5, 0.4), 0.1, wing)))
    leg = hs.Strut("leg", (hs.Section((0.0, 0.0, 0.0), 0.1, wing),
                           hs.Section((0.0, 0.0, 0.4), 0.1, wing)), ends_on={"last": foil})
    body = hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5))
    plain, faired = (
        hs.describe(hs.Craft("c", [foil, part], body=body, axes=hs.Axes.BODY))
        for part in (leg, dataclasses.replace(leg, faired_ends=("last",))))
    assert all("faired_ends" not in row for row in plain.document()["parts"])
    assert "faired" not in plain.text()
    assert [row.get("faired_ends") for row in faired.document()["parts"]] == [None, ["last"]]
    assert "faired ends: leg last" in faired.text()
