"""The record of a health line, the groups of a condition and the text of a group (design 19.46,
"The record" [D1], "The number and the worst line" [D2], "The text of a group" [D3])."""

import ast
import json
import math
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.health import (
    START_STATE_WORDS,
    Group,
    HealthLine,
    Kind,
    at_step,
    build_notes,
    condition,
    grouped,
    health_records,
    of_start_state,
    texts,
    worst_lines,
)
from scripts.validate_lift import run_lines, stated_kinds

K = Kind("wake_on_plane")
PACKAGE = Path(__file__).resolve().parents[1] / "src" / "hydrosandbox"


def run(steps, texts=None, numbers=None):
    """Step lines of `K`, one for each step: the text `T` (or the text of `texts`) and no number
    (or the number of `numbers`)."""
    steps = list(steps)
    texts = texts or ["T"] * len(steps)
    numbers = numbers or [None] * len(steps)
    return tuple(line for step, text, number in zip(steps, texts, numbers, strict=True)
                 for line in at_step([K.line(text, number=number)], step))


# One test for each row of the table "The text of a group" (design 19.46, D3).

def test_one_step():
    assert texts(run([12])) == ("step 12: T",)


def test_consecutive_steps_with_one_text():
    assert texts(run(range(12, 41))) == ("steps 12 to 40: T",)


def test_a_number_that_differs_names_the_worst_step():
    lines = run([12, 13, 14], texts=["2 T", "9 T", "4 T"], numbers=[2, 9, 4])
    assert texts(lines) == ("steps 12 to 14, worst at step 13: 9 T",)


def test_texts_that_differ_with_no_number_name_the_first_step():
    assert texts(run([12, 13], texts=["a", "b"])) == ("steps 12 to 13, values of step 12: a",)


def test_steps_with_gaps_give_their_count():
    assert texts(run([12, 13, 4000])) == ("3 steps from 12 to 4000: T",)


def test_steps_with_gaps_and_a_worst_step():
    lines = run([12, 13, 4000], texts=["2 T", "9 T", "4 T"], numbers=[2, 9, 4])
    assert texts(lines) == ("3 steps from 12 to 4000, worst at step 13: 9 T",)


def test_steps_with_gaps_and_texts_that_differ_with_no_number():
    lines = run([12, 13, 4000], texts=["a", "b", "c"])
    assert texts(lines) == ("3 steps from 12 to 4000, values of step 12: a",)


def test_an_equal_number_with_texts_that_differ_names_the_first_of_the_largest():
    lines = run([3, 4], texts=["a", "b"], numbers=[5, 5])
    assert texts(lines) == ("steps 3 to 4, worst at step 3: a",)


def test_one_flight_step_has_no_step_words():
    assert texts(run([7]), steps=False) == ("T",)


def test_a_start_state_line_has_its_words():
    assert texts(of_start_state([K.line("T")])) == (START_STATE_WORDS + "T",)


def test_run_lines_that_repeat_give_one_line_with_no_step_words():
    assert texts([K.line("1 T", number=1), K.line("3 T", number=3)]) == ("3 T",)


def test_a_build_note_is_its_text():
    assert texts(build_notes([K.line("T")])) == ("T",)


# The rules that the table does not show.

def test_two_lines_of_one_condition_at_one_step_are_one_step():
    lines = run([12, 12], texts=["2 T", "9 T"], numbers=[2, 9])
    (group,) = grouped(lines)
    assert group.count == 2 and (group.first, group.last) == (12, 12)
    assert texts(lines) == ("step 12: 9 T",)
    # The distinct steps give the words: 12, 12, 13 are two consecutive steps.
    lines = run([12, 12, 13], texts=["2 T", "9 T", "4 T"], numbers=[2, 9, 4])
    assert texts(lines) == ("steps 12 to 13, worst at step 12: 9 T",)


def test_a_start_state_line_of_a_step_has_the_step_words_first():
    (line,) = at_step(of_start_state([K.line("T")]), 0)
    assert line.start_state and line.step == 0
    assert texts([line]) == ("step 0: " + START_STATE_WORDS + "T",)
    assert texts([line], steps=False) == (START_STATE_WORDS + "T",)


def test_the_order_of_the_lines_given_does_not_change_the_group():
    # No number: the line of the smallest step. A tie of the largest number: the line of the
    # smallest step among them. Two lines at one step: the first given.
    for lines in (run([12, 13, 14], texts=["a", "b", "c"]),
                  run([12, 13, 14], texts=["a", "b", "c"], numbers=[1, 9, 9]),
                  run([12, 12, 13], texts=["a", "b", "c"], numbers=[9, 9, 1])):
        backward = tuple(sorted(lines, key=lambda line: -(line.step or 0)))
        assert backward != lines and grouped(backward) == grouped(lines)
        assert texts(backward) == texts(lines)
    assert texts(reversed(run([12, 13], texts=["a", "b"]))) == (
        "steps 12 to 13, values of step 12: a",)
    assert texts(reversed(run([12, 13, 14], texts=["a", "b", "c"], numbers=[1, 9, 9]))) == (
        "steps 12 to 14, worst at step 13: b",)
    # Run lines have no step: the first given.
    assert texts([K.line("b"), K.line("a")]) == ("b",)


def test_a_run_line_and_a_step_line_of_one_kind_and_subject_are_two_groups():
    lines = (K.line("T", subject=("front",)), *at_step([K.line("T", subject=("front",))], 4))
    groups = grouped(lines)
    assert [(g.line.origin, g.first, g.count) for g in groups] == [("run", None, 1), ("step", 4, 1)]
    assert texts(lines) == ("T", "step 4: T")


def test_the_order_is_faults_run_lines_step_lines_build_notes():
    fault = Kind("flow_not_finite", fault=True)
    lines = (
        *build_notes([K.line("note")]),
        *at_step([Kind("late").line("late")], 9),
        *at_step([Kind("early").line("early")], 2),
        K.line("run"),
        *of_start_state([K.line("seed")]),
        *at_step([fault.line("fault at a step")], 5),
        fault.line("fault"),
    )
    assert texts(lines) == ("step 5: fault at a step", "fault", START_STATE_WORDS + "seed", "run",
                            "step 2: early", "step 9: late", "note")


def test_two_subjects_are_two_conditions():
    lines = (*at_step([K.line("a", subject=("front",)), K.line("b", subject=("rear",))], 3),
             *at_step([K.line("a", subject=("front",)), K.line("b", subject=("rear",))], 4))
    groups = grouped(lines)
    assert [(g.line.subject, g.first, g.last, g.count) for g in groups] == [
        (("front",), 3, 4, 2), (("rear",), 3, 4, 2)]
    assert texts(lines) == ("steps 3 to 4: a", "steps 3 to 4: b")


def test_lines_of_other_kinds_at_the_same_steps_do_not_break_a_group():
    # Moved from the tests of the march grouping of `reference.march` (task 2 of the plan of
    # design 19.46): the cut, plane and wave lines of a march step come between the lines of
    # `NO_FORWARD_MOTION`; each kind and subject keeps one group for its steps.
    from hydrosandbox.solver.reference.cut import FOIL_CUTS_SURFACE_KIND
    from hydrosandbox.solver.reference.step import NO_FORWARD_MOTION, NO_FORWARD_MOTION_KIND
    from hydrosandbox.solver.reference.waves import WAVE_DEPTH_FLOOR_KIND
    from hydrosandbox.solver.surface import WAKE_ON_PLANE, WAKE_ON_PLANE_KIND

    def foil(names):
        return FOIL_CUTS_SURFACE_KIND.line(f"foil {names} cuts", subject=tuple(names.split()))

    def plane(count):
        return WAKE_ON_PLANE_KIND.line(WAKE_ON_PLANE.format(count=count), number=count)

    stop = NO_FORWARD_MOTION_KIND.line(NO_FORWARD_MOTION)
    floor = WAVE_DEPTH_FLOOR_KIND.line("floor 4", number=4)
    lines = (*at_step([foil("elevator"), plane(3), stop], 2),
             *at_step([foil("elevator"), plane(7), floor, stop], 3),
             *at_step([foil("elevator front_foil"), stop], 4),
             *at_step([foil("elevator"), plane(1)], 6))
    assert texts(lines) == (
        "3 steps from 2 to 6: foil elevator cuts",
        "3 steps from 2 to 6, worst at step 3: " + WAKE_ON_PLANE.format(count=7),
        f"steps 2 to 4: {NO_FORWARD_MOTION}",
        "step 3: floor 4",
        "step 4: foil elevator front_foil cuts",
    )


def test_build_notes_are_not_put_together():
    notes = build_notes([K.line("T"), K.line("T")])
    assert [g.count for g in grouped(notes)] == [1, 1]
    assert texts(notes) == ("T", "T")


def test_the_number_is_not_part_of_equality():
    assert K.line("T", number=1.0) == K.line("T", number=2.0)
    assert hash(K.line("T", number=1.0)) == hash(K.line("T", number=2.0))
    assert K.line("T") != K.line("U")
    assert Kind("a") == Kind("a") and Kind("a") != Kind("a", fault=True)


def test_a_group_is_uniform_when_each_line_has_the_text_of_its_line():
    (same,) = grouped(run([1, 2], numbers=[1, 2]))
    (other,) = grouped(run([1, 2], texts=["a", "b"]))
    assert same.uniform and not other.uniform
    assert isinstance(same, Group)
    # Equal texts with numbers that differ give the range with no worst step (H2).
    assert texts(run([1, 2], numbers=[1, 2])) == ("steps 1 to 2: T",)


def test_worst_lines_keeps_the_worst_line_of_each_condition():
    # Ruling H17: one record for each condition, the line of its group; a build note stays.
    other = Kind("other_kind")
    note = K.line("note")
    lines = (K.line("a 1", number=1.0), other.line("o", subject=("x",)), K.line("a 3", number=3.0),
             *build_notes([note, note]), other.line("o", subject=("y",)),
             K.line("a nan", number=math.nan), K.line("a 2", number=2.0))
    found = worst_lines(lines)
    assert found == tuple(group.line for group in grouped(lines))
    assert [(line.text, line.number) for line in found] == [
        ("a 3", 3.0), ("o", None), ("o", None), ("note", None), ("note", None)]
    assert [line.subject for line in found[1:3]] == [("x",), ("y",)]
    # For lines with no step, the texts do not change (question 23).
    assert texts(found) == texts(lines)
    assert worst_lines(found) == found
    assert worst_lines([]) == ()


def test_the_condition_of_a_line_is_its_kind_subject_origin_and_start_state():
    line = K.line("T", subject=("front_foil", "3, 4"), number=2.0)
    assert condition(line) == (K, ("front_foil", "3, 4"), "run", False)
    # The text, the number and the step are not part of the condition.
    assert condition(K.line("other words", subject=("front_foil", "3, 4"), number=9.0)) == \
        condition(line)
    assert condition(at_step([line], 4)[0]) == (K, ("front_foil", "3, 4"), "step", False)
    assert condition(of_start_state([line])[0])[3] is True
    assert condition(build_notes([line])[0])[2] == "build"
    # `grouped` keys the lines (not the build notes) by their condition.
    lines = (line, K.line("T", subject=("front_foil", "5")), K.line("U", subject=line.subject))
    assert [condition(group.line) for group in grouped(lines)] == [
        condition(line), (K, ("front_foil", "5"), "run", False)]


def test_health_records_gives_a_tuple_and_refuses_an_item_that_is_not_a_record():
    line = K.line("T")
    assert health_records(iter([line]), "a Trim") == (line,)
    assert health_records([], "a Trim") == ()
    words = ("each item of the health lines of a Trim is a HealthLine (make one with "
             "`Kind(...).line(text)`), not str 'T'")
    with pytest.raises(TypeError, match=re.escape(words)):
        health_records([line, "T"], "a Trim")  # pyright: ignore[reportArgumentType]


# The stored forms (design 19.46, D6).

def test_a_document_gives_the_record_back():     # review focus 5
    line = Kind("section_stall").line('a "b", c', subject=("front, foil", "3"), number=math.inf)
    document = line.document()
    assert document["number"] == "inf"                  # ruling H15: strict JSON
    back = HealthLine.from_document(json.loads(json.dumps(document, allow_nan=False)))
    assert back == line
    assert back.number == math.inf
    low = Kind("section_stall").line("d", number=-math.inf)
    assert HealthLine.from_document(json.loads(json.dumps(
        low.document(), allow_nan=False))).number == -math.inf


def test_a_document_of_a_nan_number_has_no_number():  # ruling H15
    line = Kind("section_stall").line("d", number=math.nan)
    document = line.document()
    assert document["number"] is None
    back = HealthLine.from_document(json.loads(json.dumps(document, allow_nan=False)))
    assert back == line and back.number is None


def test_a_document_with_another_text_as_its_number_is_refused():
    document = Kind("section_stall").line("d", number=1.0).document()
    with pytest.raises(ValueError, match="'Infinity'"):
        HealthLine.from_document({**document, "number": "Infinity"})


def test_a_document_of_a_fault_step_line_of_the_start_state_gives_the_record_back():
    (line,) = at_step(of_start_state([Kind("step_fault", fault=True).line("x", number=2)]), 7)
    document = line.document()
    assert document == {"kind": "step_fault", "fault": True, "text": "x", "subject": [],
                        "number": 2.0, "origin": "step", "step": 7, "start_state": True}
    assert type(document["number"]) is float and type(document["origin"]) is str
    back = HealthLine.from_document(json.loads(json.dumps(document)))
    assert back == line and back.kind == Kind("step_fault", fault=True) and back.number == 2.0


def test_a_document_of_a_group_is_the_document_of_its_line_and_its_steps():
    (group,) = grouped(run([12, 13], texts=["2 T", "9 T"], numbers=[2, 9]))
    document = group.document()
    assert document == {**group.line.document(), "first": 12, "last": 13, "count": 2}
    assert document["text"] == "9 T" and document["step"] == 13
    assert json.loads(json.dumps(document)) == document


def test_a_document_with_a_wrong_value_is_refused():
    good = K.line("T").document()
    with pytest.raises(ValueError, match="origin"):
        HealthLine.from_document({**good, "origin": "later"})
    with pytest.raises(TypeError, match="subject"):
        HealthLine.from_document({**good, "subject": "front"})
    for key in good:
        with pytest.raises(TypeError, match=key):
            HealthLine.from_document({k: v for k, v in good.items() if k != key})


# The edges of the review focus.

def test_no_line_gives_no_group_and_no_text():   # review focus 1
    assert grouped(()) == ()
    assert texts(()) == ()
    assert texts((), steps=False) == ()


def test_nan_never_wins_over_a_finite_number():  # review focus 2
    lines = run([1, 2, 3], texts=["nan", "1", "nan"], numbers=[math.nan, 1, math.nan])
    assert grouped(lines)[0].line.text == "1"
    # Infinity is a number: it wins, and the first of two wins.
    lines = run([1, 2, 3], texts=["1", "inf a", "inf b"], numbers=[1, math.inf, math.inf])
    assert grouped(lines)[0].line.text == "inf a"
    # With no number but nan, the first line is the worst.
    lines = run([1, 2], texts=["a", "b"], numbers=[math.nan, math.nan])
    assert texts(lines) == ("steps 1 to 2, values of step 1: a",)


def test_at_step_refuses_a_line_of_another_step():
    (line,) = at_step([K.line("T")], 3)
    assert at_step([line], 3) == (line,)
    with pytest.raises(ValueError, match="step 3"):
        at_step([line], 4)


# What each helper does to each origin.

def test_at_step_gives_a_build_note_back_as_it_is():
    (note,) = build_notes([K.line("T")])
    assert at_step([note], 3) == (note,) and note.origin == "build" and note.step is None


def test_the_helpers_set_the_origin_the_step_and_the_flag():
    line = K.line("T")
    assert (line.origin, line.step, line.start_state) == ("run", None, False)
    (stepped,) = at_step([line], 0)
    assert (stepped.origin, stepped.step) == ("step", 0)
    (note,) = build_notes([line])
    assert (note.origin, note.step) == ("build", None)
    assert build_notes([note]) == (note,)
    (seed,) = of_start_state([stepped])
    assert (seed.origin, seed.step, seed.start_state) == ("step", 0, True)


def test_the_helpers_refuse_a_line_that_cannot_take_the_change():
    (stepped,) = at_step([K.line("T")], 2)
    with pytest.raises(ValueError, match="build note"):
        build_notes([stepped])
    (note,) = build_notes([K.line("T")])
    with pytest.raises(ValueError, match="build note"):
        of_start_state([note])
    with pytest.raises(ValueError, match="step"):
        at_step([K.line("T")], -1)


def test_a_record_refuses_a_step_that_does_not_agree_with_its_origin():
    with pytest.raises(ValueError, match="step"):
        HealthLine(K, "T", origin="step")
    with pytest.raises(ValueError, match="step"):
        HealthLine(K, "T", origin="run", step=3)
    with pytest.raises(TypeError, match="subject"):
        HealthLine(K, "T", subject=["front"])  # pyright: ignore[reportArgumentType]


def test_a_record_refuses_a_step_that_is_not_an_int():
    for step in (True, np.int64(3), 3.0):
        with pytest.raises(TypeError, match="int"):
            HealthLine(K, "T", origin="step", step=step)  # pyright: ignore[reportArgumentType]
        with pytest.raises(TypeError, match="int"):
            at_step([K.line("T")], step)  # pyright: ignore[reportArgumentType]


# The public place and the kinds of `src`.

def test_the_module_is_public():
    assert hs.health.HealthLine is HealthLine
    assert hs.HealthLine is HealthLine and "HealthLine" in hs.__all__


def _kind_calls(tree):
    """The calls `Kind(...)` and `<module>.Kind(...)` of the module `tree`."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = (node.func.id if isinstance(node.func, ast.Name)
                    else node.func.attr if isinstance(node.func, ast.Attribute) else None)
            if name == "Kind":
                yield node


def _call_name(node):
    """The name of the function of the call `node`: `f(...)` and `<module>.f(...)` give `"f"`."""
    func = node.func
    return func.id if isinstance(func, ast.Name) else func.attr if isinstance(
        func, ast.Attribute) else None


def _kind_replacements(tree):
    """The calls `replace(..., kind=...)` and `<module>.replace(..., kind=...)` of `tree`: they
    give a line a kind that is not the kind of its `.line` call."""
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and _call_name(node) == "replace"
                and any(keyword.arg == "kind" for keyword in node.keywords)):
            yield node


def test_the_guard_of_the_kinds_sees_a_replace_with_a_kind():
    found = [ast.unparse(node) for node in _kind_replacements(ast.parse(
        "replace(line, kind=K)\ndataclasses.replace(line, kind=K)\nreplace(line, text='T')"))]
    assert found == ["replace(line, kind=K)", "dataclasses.replace(line, kind=K)"]


def test_each_kind_of_src_has_one_name():
    # Ruling H4: each kind is made with a literal name, as the value of a module-level
    # assignment, and no import renames `Kind`. health.py itself is left out: `from_document`
    # makes a kind with the name of a record.
    paths = [path for path in sorted(PACKAGE.rglob("*.py")) if path != PACKAGE / "health.py"]
    assert len(paths) > 20, f"only {len(paths)} files under {PACKAGE}"
    names: Counter[str] = Counter()
    not_literal: list[str] = []
    not_module_level: list[str] = []
    renamed: list[str] = []
    replaced: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text())
        replaced += [f"{path.relative_to(PACKAGE)}:{node.lineno}"
                     for node in _kind_replacements(tree)]
        at_module_level = {id(statement.value) for statement in tree.body
                           if isinstance(statement, ast.Assign | ast.AnnAssign)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import | ast.ImportFrom):
                renamed += [f"{path.relative_to(PACKAGE)}:{node.lineno}" for alias in node.names
                            if alias.name.rpartition(".")[2] == "Kind"
                            and alias.asname not in (None, "Kind")]
        for call in _kind_calls(tree):
            place = f"{path.relative_to(PACKAGE)}:{call.lineno}"
            if id(call) not in at_module_level:
                not_module_level.append(place)
            first = call.args[0] if call.args else None
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                names[first.value] += 1
            else:
                not_literal.append(place)
    assert not renamed, f"an import renames Kind: {renamed}"
    assert not replaced, f"a replace call gives a line another kind: {replaced}"
    assert not not_module_level, f"a Kind call that is not a module-level value: {not_module_level}"
    assert not not_literal, f"a Kind call with no literal first name: {not_literal}"
    used_twice = sorted(name for name, count in names.items() if count > 1)
    assert not used_twice, f"a kind name used more than one time: {used_twice}"


def test_each_build_note_that_is_not_a_note_of_the_simulator_is_kept_by_the_scripts():
    # Final review, Important 1 (ruling H19): a kind that `src` makes a build note at a place
    # that is not `Simulator._build_notes` is a stated limit of a run, which only the results of
    # that type of run get. `run_lines` of `scripts/validate_lift.py` keeps such a line by its
    # kind (`stated_kinds`). A third such kind fails here until `stated_kinds` names it.
    paths = [path for path in sorted(PACKAGE.rglob("*.py")) if path != PACKAGE / "health.py"]
    literals: dict[str, str] = {}   # the name of a kind constant: the name of its kind
    simulator_notes: list[str] = []
    found: dict[str, list[str]] = {}   # the place of a call: the names of its kind constants
    for path in paths:
        tree = ast.parse(path.read_text())
        for statement in tree.body:
            if (isinstance(statement, ast.Assign | ast.AnnAssign)
                    and isinstance(statement.value, ast.Call)
                    and _call_name(statement.value) == "Kind"):
                targets = (statement.targets if isinstance(statement, ast.Assign)
                           else [statement.target])
                first = statement.value.args[0]   # a literal: `test_each_kind_of_src_has_one_name`
                for target in targets:
                    if isinstance(target, ast.Name) and isinstance(first, ast.Constant):
                        literals[target.id] = str(first.value)
        own = {id(node.value) for node in ast.walk(tree)
               if isinstance(node, ast.Assign | ast.AnnAssign)
               and any(isinstance(target, ast.Attribute) and target.attr == "_build_notes"
                       for target in (node.targets if isinstance(node, ast.Assign)
                                      else [node.target]))}
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and _call_name(node) == "build_notes"):
                continue
            place = f"{path.relative_to(PACKAGE)}:{node.lineno}"
            if id(node) in own:
                simulator_notes.append(place)
                continue
            found[place] = [inner.func.value.id for inner in ast.walk(node)
                            if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Attribute)
                            and inner.func.attr == "line" and isinstance(inner.func.value, ast.Name)]
    assert len(simulator_notes) == 1, f"the build notes of the simulator: {simulator_notes}"
    no_kind = [place for place, names in found.items() if not names]
    assert not no_kind, f"a build_notes call with no `<KIND>.line(...)` in it: {no_kind}"
    made = {literals[name] for names in found.values() for name in names}
    assert made == {kind.name for kind in stated_kinds()}, found
    # `run_lines` keeps a build note of these kinds and leaves out another build note.
    kept = build_notes(kind.line("T") for kind in stated_kinds())
    assert run_lines((*build_notes([Kind("a_test_note").line("T")]), *kept)) == kept
