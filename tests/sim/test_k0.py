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


def test_each_edit_of_s_moves_the_id_of_its_layer_and_no_other(craft_s):
    base = Subject(craft_s, small_solve("reference"))
    edits = small_edits(base)
    _check_the_list(base, edits)
    # one edit or more in each layer of the craft and in each id of the solve
    assert set().union(*(edit.layers for edit in edits)) == _layers(base)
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
