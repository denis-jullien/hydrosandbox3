"""The test of K0 (design 6.7), the gate of stage 4 of the craft in Python.

For each edit of a list, a run with warm kept results gives the same result as a run with no
store, with a difference of exactly 0, and the warm run makes again only what the table of
`tests/k0.py` says (the kinds of `KEPT_KINDS`). The harness, the craft, the edits and the
decisions are in `tests/k0.py`.

The default tier: S on the reference engine with each edit (the mesh and the two cases; a trim
of S takes 162 s there), and S on Warp with the edits of `SMALL_WARP` (with the trim). The mark
`validation_slow`: each edit of S on Warp with the trim and the linear model, and the list of the
MiniPOC craft file on Warp (with the trim).
"""

import pytest
from k0 import (
    CASES,
    KINDS,
    LINEAR,
    MINIPOC,
    SMALL_WARP,
    TRIM,
    CountingStore,
    Subject,
    check_list,
    differences,
    ids,
    minipoc,
    minipoc_edits,
    small_craft,
    small_edits,
    small_solve,
)

import hydrosandbox as hs
from hydrosandbox.mesh import mesh as mesh_module
from hydrosandbox.sim import simulator
from hydrosandbox.store import Store


@pytest.fixture(scope="module")
def craft_s(tmp_path_factory):
    return small_craft(tmp_path_factory.mktemp("small_craft"))


def _layers(subject: Subject) -> set[str]:
    return set(ids(subject))


def _check_the_list(base: Subject, edits) -> None:
    before = ids(base)
    for edit in edits:
        edited = edit.edited(base)
        moved = {name for name, value in ids(edited).items() if value != before[name]}
        assert moved == edit.layers, (edit.name, moved)
        assert ids(edit.undone(edited)) == before, edit.name
        assert len(edit.made) == len(KINDS)


SMALL_MOVES = {
    "front foil twist of one section +0.5 deg": {"shape"},
    "flap place of flap_port eta (0.0, 0.5) to (0.0, 0.45)": {"shape"},
    "travel of rake to (-0.30, 0.30) rad": {"mechanism"},
    "travel of flap_port to (-0.30, 0.30) rad": {"mechanism"},
    "body mass +1 kg": {"mass"},
    "propeller diameter 0.10 to 0.12 m": {"propulsion"},
    "radar place z +0.01 m": {"sensors"},
    "time constant of rake 0.05 to 0.08 s": {"actuation"},
    "measure of the reference to False": {"references"},
    "dt_s 0.005 to 0.004 s": {"mesh", "flow"},
    "step_ratio_limits (0.5, 2.0) to (0.45, 2.0)": {"mesh"},
    "density_kgm3 to 1000": {"flow"},
    "viscosity_m2s times 1.1": {"viscous"},
}
"""The ids that each edit of S moves, written here (not read from `Edit.layers`)."""


def test_each_edit_of_s_moves_the_id_of_its_layer_and_no_other(craft_s):
    base = Subject(craft_s, small_solve("reference"))
    edits = small_edits(base)
    _check_the_list(base, edits)
    assert {edit.name: set(edit.layers) for edit in edits} == SMALL_MOVES
    # one edit or more in each layer of the craft and in each id of the solve
    assert set().union(*(edit.layers for edit in edits)) == _layers(base)
    # each id of the solve is the only id that one edit moves at least
    for name in ("mesh", "flow", "viscous"):
        assert any(edit.layers == {name} for edit in edits), name
    assert set(SMALL_WARP) <= {edit.name for edit in edits}


def test_each_edit_of_the_minipoc_moves_the_id_of_its_layer_and_no_other():
    base = minipoc()
    edits = minipoc_edits(base)
    _check_the_list(base, edits)
    assert {layer for edit in edits for layer in edit.layers} == {
        "actuation", "sensors", "references", "flow"}


def test_k0_of_s_on_the_reference_engine(craft_s, tmp_path):
    base = Subject(craft_s, small_solve("reference"))
    faults = check_list(base, small_edits(base), CASES, CountingStore(tmp_path))
    assert not faults, "\n".join(faults)


@pytest.mark.gpu
def test_k0_of_s_on_warp(craft_s, tmp_path):
    base = Subject(craft_s, small_solve("warp"))
    edits = tuple(edit for edit in small_edits(base) if edit.name in SMALL_WARP)
    faults = check_list(base, edits, TRIM, CountingStore(tmp_path))
    assert not faults, "\n".join(faults)


@pytest.mark.gpu
@pytest.mark.validation_slow
def test_k0_of_s_on_warp_with_each_edit_and_the_linear_model(craft_s, tmp_path):
    base = Subject(craft_s, small_solve("warp"))
    log: list[str] = []
    faults = check_list(base, small_edits(base), LINEAR, CountingStore(tmp_path), log)
    print("\n".join(log))
    assert not faults, "\n".join(faults)


@pytest.mark.gpu
@pytest.mark.validation_slow
def test_k0_of_the_minipoc_craft_file_on_warp(tmp_path):
    base = minipoc()
    log: list[str] = []
    faults = check_list(base, minipoc_edits(base), MINIPOC, CountingStore(tmp_path), log)
    print("\n".join(log))
    assert not faults, "\n".join(faults)


def test_a_difference_names_the_key_and_the_two_values():
    warm = {"mesh/a": "1", "trim/b": "2.0", "only/warm": 1}
    cold = {"mesh/a": "1", "trim/b": "2.5", "only/cold": None}
    assert differences("edit", warm, cold) == [
        "edit: only/cold: warm '(none)', cold None",
        "edit: only/warm: warm 1, cold '(none)'",
        "edit: trim/b: warm '2.0', cold '2.5'",
    ]
    assert differences("edit", warm, dict(warm)) == []
    many = differences("edit", {str(n): n for n in range(30)}, {}, most=3)
    assert len(many) == 4 and many[-1] == "edit: ... 30 keys differ"


def _drop_the_shape_id(monkeypatch) -> None:
    """The key of a kept mesh without the shape id: a planted fault."""
    real = mesh_module.key_of
    monkeypatch.setattr(mesh_module, "key_of",
                        lambda kind, shape, mesh, code: real(kind, mesh, code))


def test_k0_finds_a_stale_mesh(craft_s, tmp_path, monkeypatch):
    # The gate can fail: with a mesh key that misses the shape id and the check of the build
    # that refuses a mesh of another shape turned off (`check_shape`), the stale mesh of the
    # base reaches the run of the twist edit: the digests of its results differ from the cold
    # run, and the count of the mesh is 0, not 1. (A mesh of a hit holds the parts of its caller
    # (ruling Y21), so `Mesh._name_of` takes them: `check_shape` is the one net.)
    _drop_the_shape_id(monkeypatch)
    monkeypatch.setattr(simulator, "check_shape", lambda *args, **kwargs: None)
    base = Subject(craft_s, small_solve("reference"))
    twist = small_edits(base)[:1]
    faults = check_list(base, twist, CASES, CountingStore(tmp_path))
    name = twist[0].name
    assert any(line.startswith((f"{name}: captive/", f"{name}: prescribed/"))
               for line in faults), faults
    assert any("the table gives {'mesh': 1}" in line for line in faults), faults


def test_the_build_refuses_a_stale_mesh(craft_s, monkeypatch):
    # The first net: with only the key patched, the build refuses the mesh of the base for the
    # craft of the twist edit (`check_shape`: the shape layer differs).
    _drop_the_shape_id(monkeypatch)
    base = Subject(craft_s, small_solve("reference"))
    edited = small_edits(base)[0].edited(base)
    store = Store()
    stale = hs.mesh(base.craft, base.solve, store=store)
    assert hs.mesh(edited.craft, edited.solve, store=store).shape_id == stale.shape_id
    with pytest.raises(hs.InvalidDefinition, match="the shape layer differs"):
        hs.build(edited.craft, hs.mesh(edited.craft, edited.solve, store=store), edited.solve)


@pytest.mark.gpu
def test_k0_finds_a_stale_trim(craft_s, tmp_path, monkeypatch):
    # The gate can fail for a trim too: with a trim key that misses the mass id (a planted
    # fault), the warm run of the mass edit reads the trim of the base: the march from it differs
    # from the cold run, and the count of the trim is 0, not 1.
    from hydrosandbox.sim import kept

    real = kept.trim_key
    monkeypatch.setattr(kept, "trim_key", lambda made_by, case: real(
        {name: value for name, value in made_by.items() if name != "mass"}, case))
    base = Subject(craft_s, small_solve("warp"))
    mass = tuple(edit for edit in small_edits(base) if edit.name == "body mass +1 kg")
    faults = check_list(base, mass, TRIM, CountingStore(tmp_path))
    name = mass[0].name
    # (the first 20 keys in text order are those of the march, then the count of the keys)
    assert any(line.startswith(f"{name}: march/") for line in faults), faults
    assert any("the table gives {'mesh': 0, 'trim': 1}" in line for line in faults), faults
