"""A mesh kept in the memory of a store (design 6.7; ruling Y13 of the stage 4 plan, Task 2).

The key of a kept mesh is the shape id of the craft, the mesh id of the solve and the code id. A
call with the same key gives the same object and makes nothing; another key makes a new mesh. The
counts here are the calls of `sampled_shapes`: one call for each mesh that is made.
"""

import dataclasses
import warnings

import numpy as np
import pytest
from helpers import BODY_PART
from k0 import CASES, Subject, result_values, run, with_flaps, with_section
from trim_craft import boat_solve

import hydrosandbox as hs
import hydrosandbox._version
from hydrosandbox.errors import GateFailed
from hydrosandbox.mesh import mesh as mesh_module
from hydrosandbox.solver.layout import layout
from hydrosandbox.store import Store
from tests.baseline import adapter, record

AF = hs.Airfoil.naca4("0012")
# "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
SOLVE = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")


@pytest.fixture
def builds(monkeypatch):
    """The count of the meshes that are made (the calls of `sampled_shapes`)."""
    calls = []
    real = mesh_module.sampled_shapes

    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(mesh_module, "sampled_shapes", counted)
    return calls


def heavier(craft: hs.Craft) -> hs.Craft:
    """`craft` with 1 kg more on the body: another mass id, the same shape id."""
    body = dataclasses.replace(craft.body, mass_kg=craft.body.mass_kg + 1.0)
    return hs.Craft(craft.name, craft.parts, body=body, actuators=craft.actuators)


def test_a_store_gives_the_kept_mesh_and_no_store_makes_a_new_mesh(builds):
    boat, store = hs.reference_boat(), Store()
    first = hs.mesh(boat, SOLVE, store=store)
    assert hs.mesh(boat, SOLVE, store=store) is first
    assert hs.mesh_unchecked(boat, SOLVE, store=store) is first
    assert len(builds) == 1
    assert mesh_module.KIND == "mesh"
    one, two = hs.mesh(boat, SOLVE), hs.mesh(boat, SOLVE)
    assert one is not two and one is not first
    assert len(builds) == 3


def _shares_the_kept_values(made: hs.Mesh, kept: hs.Mesh) -> bool:
    """`made` holds the lattices, the lofts, the shapes, the counts, the junctions and the report
    of `kept` (the same objects: no array is copied)."""
    return (all(made.lattices[name] is lat and np.shares_memory(made.lattices[name].nodes,
                                                                 lat.nodes)
                for name, lat in kept.lattices.items())
            and made.lattices.keys() == kept.lattices.keys()
            and all(made.lofts[name] is item for name, item in kept.lofts.items())
            and all(made.part_meshes[name] is item for name, item in kept.part_meshes.items())
            and made._shapes == kept._shapes  # pyright: ignore[reportPrivateUsage]
            and made.report is kept.report and made.junctions is kept.junctions
            and made.snapped_ends is kept.snapped_ends
            and made._free_ends is kept._free_ends  # pyright: ignore[reportPrivateUsage]
            and made.made_with is kept.made_with)


def test_a_craft_with_another_mass_and_the_same_shape_gets_the_kept_mesh(builds):
    boat, store = hs.reference_boat(), Store()
    first = hs.mesh(boat, SOLVE, store=store)
    # the same part objects and the same solve: the kept mesh itself
    same_parts = heavier(boat)
    assert same_parts.ids.mass != boat.ids.mass and same_parts.ids.shape == boat.ids.shape
    assert hs.mesh(same_parts, SOLVE, store=store) is first
    # Ruling Y21: parts of its own (a second reference boat) and a solve of its own (another
    # density): the mesh holds them and shares the kept values; one build only.
    other, denser = heavier(hs.reference_boat()), SOLVE.with_(density_kgm3=1000.0)
    made = hs.mesh(other, denser, store=store)
    assert made is not first and made.solve is denser and first.solve is SOLVE
    assert made.made_with is SOLVE  # ruling Y22: the solve of the build
    assert all(made._parts[part.name] is part  # pyright: ignore[reportPrivateUsage]
               for part in other.parts if isinstance(part, hs.Foil | hs.Strut | hs.Pod))
    assert _shares_the_kept_values(made, first)
    assert made.made_by == first.made_by
    assert len(builds) == 1
    # a result through it is the cold result, bit for bit
    cold = hs.mesh(other, denser)
    assert _captive_values(other, made, denser) == _captive_values(other, cold, denser)


def test_another_mesh_id_shape_id_or_code_id_makes_a_new_mesh(builds, monkeypatch):
    boat, store = hs.reference_boat(), Store()
    first = hs.mesh(boat, SOLVE, store=store)
    # another mesh id: the time step
    finer = SOLVE.with_(dt_s=0.004)
    assert finer.mesh_id != SOLVE.mesh_id
    by_mesh = hs.mesh(boat, finer, store=store)
    # another shape id: the chord of one section
    wider = with_section(boat, "front_foil", 0, chord_m=0.11)
    assert wider.ids.shape != boat.ids.shape
    by_shape = hs.mesh(wider, SOLVE, store=store)
    # another code id (not "no-source": ruling Y16 is the test below)
    monkeypatch.setattr(mesh_module, "code_id", lambda: "0123456789abcdef")
    by_code = hs.mesh(boat, SOLVE, store=store)
    assert by_code.made_by["code"] == "0123456789abcdef"
    made = [first, by_mesh, by_shape, by_code]
    assert len({id(item) for item in made}) == 4 and len(builds) == 4
    # each key is kept: no new build
    assert hs.mesh(boat, SOLVE, store=store) is by_code
    monkeypatch.undo()
    assert hs.mesh(boat, SOLVE, store=store) is first
    assert hs.mesh(boat, finer, store=store) is by_mesh
    assert hs.mesh(wider, SOLVE, store=store) is by_shape
    assert len(builds) == 4


def test_code_with_no_source_keeps_no_mesh(builds, monkeypatch):
    # Ruling Y16: with the code id "no-source" the store keeps nothing and gives nothing.
    monkeypatch.setattr(hydrosandbox._version, "_CODE_ID", "no-source")
    boat, store = hs.reference_boat(), Store()
    assert hs.code_id() == "no-source"
    assert hs.mesh(boat, SOLVE, store=store) is not hs.mesh(boat, SOLVE, store=store)
    assert len(builds) == 2 and store.records("mesh") == ()


def _tee() -> tuple[hs.Craft, hs.Solve]:
    """The craft of `tests/mesh/test_gates.py` with a rudder foot on the elevator and no
    `ends_on`: a `JunctionWarning` (a free tip) and a failed gate `junction_clearance`."""
    elevator = hs.Foil("elevator", sections=(hs.Section((-0.85, -0.25, 0.45), 0.08, AF),
                                             hs.Section((-0.85, 0.25, 0.45), 0.08, AF)))
    rudder = hs.Strut("rudder", sections=(hs.Section((-0.85, 0.0, 0.0), 0.08, AF),
                                          hs.Section((-0.85, 0.0, 0.45), 0.08, AF)))
    craft = hs.Craft("tee", [elevator, rudder], body=BODY_PART)
    solve = SOLVE.with_part("elevator", least_strips=1).with_part("rudder", tip_inset=0.0)
    return craft, solve


def test_a_kept_mesh_gives_its_junction_warnings_and_its_gate_failure_at_each_call(builds):
    craft, solve = _tee()
    store = Store()
    texts = []
    for _ in range(3):
        with (pytest.warns(hs.JunctionWarning) as caught,
              pytest.raises(GateFailed, match="junction_clearance on elevator")):
            hs.mesh(craft, solve, store=store)
        texts.append([str(item.message) for item in caught])
        # the warning names the line of the caller, not a line of the package
        assert all(item.filename == __file__ for item in caught)
    assert texts[0] and texts[0] == texts[1] == texts[2]
    assert any("strut 'rudder': the last end is 0 m" in text for text in texts[0])
    assert len(builds) == 1
    with pytest.warns(hs.JunctionWarning) as caught:
        kept = hs.mesh_unchecked(craft, solve, store=store)
    assert [str(item.message) for item in caught] == texts[0]
    assert not kept.report.passed and len(builds) == 1


def test_the_warning_of_a_kept_mesh_names_the_site_of_the_caller(builds):
    # Review of Task 2, M2: a craft of the same shape declared at other lines gets the kept mesh;
    # its warning names its own part, not the part of the first craft.
    craft, solve = _tee()
    store = Store()
    with pytest.warns(hs.JunctionWarning) as first, pytest.raises(GateFailed):
        hs.mesh(craft, solve, store=store)
    elevator = hs.Foil("elevator", sections=(hs.Section((-0.85, -0.25, 0.45), 0.08, AF),
                                             hs.Section((-0.85, 0.25, 0.45), 0.08, AF)))
    rudder = hs.Strut("rudder", sections=(hs.Section((-0.85, 0.0, 0.0), 0.08, AF),
                                          hs.Section((-0.85, 0.0, 0.45), 0.08, AF)))
    other = hs.Craft("tee", [elevator, rudder], body=BODY_PART)
    assert other.ids.shape == craft.ids.shape
    assert rudder.declared_at != craft.part("rudder").declared_at
    with pytest.warns(hs.JunctionWarning) as second, pytest.raises(GateFailed):
        hs.mesh(other, solve, store=store)
    assert len(builds) == 1
    before = [str(item.message) for item in first]
    after = [str(item.message) for item in second]
    assert any(text.endswith(f"declared at {rudder.declared_at}") for text in after)
    assert not any(craft.part("rudder").declared_at in text for text in after)
    assert [text.rsplit("; declared at ", 1)[0] for text in after] == [
        text.rsplit("; declared at ", 1)[0] for text in before]


def test_a_kept_mesh_with_no_free_end_gives_no_warning():
    boat, store = hs.reference_boat(), Store()
    hs.mesh(boat, SOLVE, store=store)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        hs.mesh(boat, SOLVE, store=store)


def test_the_record_of_a_kept_mesh():
    boat, store = hs.reference_boat(), Store()
    made = hs.mesh(boat, SOLVE, store=store)
    hs.mesh(heavier(boat), SOLVE, store=store)
    (entry,) = store.records("mesh")
    assert entry.kind == "mesh" and entry.craft == "reference" and entry.label == "mesh"
    assert dict(entry.made_by) == made.made_by == {
        "shape": boat.ids.shape, "mesh": SOLVE.mesh_id, "code": hs.code_id()}
    assert store.folder is None  # memory only: nothing on disk (ruling Y13)


def test_a_store_with_a_folder_writes_no_mesh(tmp_path):
    store = Store(tmp_path)
    hs.mesh(hs.reference_boat(), SOLVE, store=store)
    assert "mesh" not in hs.store.ON_DISK and list(tmp_path.iterdir()) == []
    assert len(store.records("mesh")) == 1


def _layout_values(craft: hs.Craft, made: hs.Mesh) -> dict[str, object]:
    found: dict[str, record.Value] = {}
    record._layout(found, layout(craft, made))  # pyright: ignore[reportPrivateUsage]
    return {key: record.stored(value) for key, value in found.items()}


def _captive_values(craft: hs.Craft, made: hs.Mesh, solve: hs.Solve) -> dict[str, object]:
    found: dict[str, record.Value] = {}
    result = adapter.captive_result(hs.build(craft, made, solve), craft, record.NU, {})
    result_values(found, "captive", craft, made, result)
    return {key: record.stored(value) for key, value in found.items()}


def test_a_kept_mesh_serves_another_flow_setting_and_another_flap_travel():
    # Ruling Y21: the mesh of a hit holds the solve and the parts of its caller and shares the
    # kept values: the layout and a captive result of a solve of the same mesh id with another
    # density, and of a craft with another flap travel, are those of a cold mesh, bit for bit.
    boat = hs.reference_boat()
    solve = boat_solve("tripped", engine="reference")
    store = Store()
    kept = hs.mesh(boat, solve, store=store)
    denser = solve.with_(density_kgm3=1000.0)
    assert denser.mesh_id == solve.mesh_id and denser.flow_id != solve.flow_id
    travel = with_flaps(boat, ("flap_port",), limits_rad=(-0.30, 0.30))
    assert travel.ids.shape == boat.ids.shape and travel.ids.mechanism != boat.ids.mechanism
    for craft, given in ((boat, denser), (travel, solve)):
        warm = hs.mesh(craft, given, store=store)
        assert warm.solve is given and _shares_the_kept_values(warm, kept)
        assert warm._parts["front_foil"] is craft.part("front_foil")  # pyright: ignore[reportPrivateUsage]
        cold = hs.mesh(craft, given)
        assert _layout_values(craft, warm) == _layout_values(craft, cold)
        assert _captive_values(craft, warm, given) == _captive_values(craft, cold, given)
    assert kept.solve.density_kgm3 == solve.density_kgm3 == 1025.0
    # the whole run of the harness of K0 (mesh, captive and prescribed case) agrees too
    subject = Subject(travel, denser)
    assert run(subject, CASES, store) == run(subject, CASES, None)
