"""The health of a result as data (design 19.46): the record of a health line, the groups of a
condition and the one text function.

The words (`GLOSSARY.md`, section "The health of a result"):

- A **health line** (`HealthLine`) is one statement about the validity of a result: a limit of
  the model that the result is outside of, a value that was replaced or limited, or a fault.
- A **kind** (`Kind`) is what a health line says, without its values: each kind has one name
  and one form of words. The code that finds a condition makes the line with `Kind.line`. A
  test, a script or a node compares the kind, not the words.
- The **subject** is what a health line is about: the part, the strips, the section or the
  command, as a tuple of text in the order of the text. Some kinds have no subject.
- A **condition** is a kind with its subject and its origin, and the flag that tells if the
  line comes from the start-state solve of a march (`Condition`). Two lines with the same
  condition say the same thing about the same subject, with values that can differ from step
  to step.
- The **origin** tells when a health line is made. A build note (`"build"`) is made one time
  when the simulator is built. Most build notes are true for each result. Some build notes state
  a limit of one type of run or of one engine (the steady wave part in a march, the fp32 test
  solve of the GPU engine), and only the results of that type get them. A run line (`"run"`) is
  made one time for a case, a march, a trim or a linear model. A step line (`"step"`) is made
  at one step, and only a step line has a step (from 0, the count of steps that the flow state
  had made before the step).
- A **fault** is a kind (`Kind.fault`) that says that a step or a solve gave no valid result
  (the step was not made, or its loads are not a number), or that a value is known wrong (a
  truth check). A fault is a property of the kind, not an origin.

The **number** of a line is the size of its condition, and larger is worse: a count, or the
distance of a value past the limit that it broke. The number is not part of `==` (ruling H1).

`condition` gives the condition of a line. `health_records` is the check of a result that holds
lines: each item is a `HealthLine`. `grouped` gives one `Group` for each condition, with the
worst line (the largest number, or the first line when no line has a number). `worst_lines`
keeps only that line of each condition (ruling H17). `texts` gives the text of each group with
the step words of the table "The text of a group" (design 19.46, D3). No function of this
module reads a text to find a number or a step. This module imports the standard library only
(layer 0).
"""

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Literal, cast

__all__ = [
    "START_STATE_WORDS",
    "Condition",
    "Group",
    "HealthLine",
    "Kind",
    "Origin",
    "at_step",
    "build_notes",
    "condition",
    "grouped",
    "health_records",
    "of_start_state",
    "texts",
    "worst_lines",
]

type Origin = Literal["build", "run", "step"]
"""When a line is made: `"build"` a build note, `"run"` a run line, `"step"` a step line."""

_ORIGINS: tuple[Origin, ...] = ("build", "run", "step")

START_STATE_WORDS = "start state (the steady solve of step 1, plan ruling P7): "
"""The words before the text of a line of the start-state solve of a march (the words of
today, design 19.46, D3)."""


@dataclass(frozen=True)
class Kind:
    """What a health line says, without its values. Two kinds are equal when their name and
    their fault flag are equal, so a kind read from a file is equal to the kind of the code."""

    name: str
    """The name that a test, a script or a node compares (for example `"wake_on_plane"`)."""
    fault: bool = False
    """True: a line of this kind says that the step or the solve gave no valid result, or that
    a value is known wrong (a truth check)."""

    def line(self, text: str, *, subject: tuple[str, ...] = (),
             number: float | None = None) -> HealthLine:
        """A run line of this kind (origin `"run"`, no step). The march or the flight step makes
        it a step line with `at_step`, the build makes it a build note with `build_notes`."""
        return HealthLine(self, text, subject, number)


@dataclass(frozen=True)
class HealthLine:
    """One health line: its kind, its words, its subject, at most one number, its origin, its
    step and the start-state flag. A line has a step only when its origin is `"step"`."""

    kind: Kind
    text: str
    """The words, with no step words."""
    subject: tuple[str, ...] = ()
    """What the line is about (the part, the strips, the section, the command), as text."""
    number: float | None = field(default=None, compare=False)
    """The size of the condition: larger is worse. None: the line has no number. Not part of
    `==` (ruling H1)."""
    origin: Origin = "run"
    step: int | None = None
    """The step (from 0) of a step line; None for a run line and a build note."""
    start_state: bool = False
    """True: the line comes from the start-state solve of a march."""

    def __post_init__(self) -> None:
        if type(self.subject) is not tuple or not all(isinstance(s, str) for s in self.subject):
            raise TypeError(f"the subject of a health line is a tuple of str, not "
                            f"{self.subject!r}")
        if self.origin not in _ORIGINS:
            raise ValueError(f"the origin of a health line is one of {_ORIGINS}, not "
                             f"{self.origin!r}")
        if (self.step is None) == (self.origin == "step"):
            raise ValueError(f"a health line has a step only when its origin is 'step': give "
                             f"a step with origin 'step', or no step (origin {self.origin!r}, "
                             f"step {self.step!r})")
        if self.step is not None and type(self.step) is not int:
            raise TypeError(f"the step of a health line is a Python int (give int(step)), not "
                            f"{self.step!r} of type {type(self.step).__name__}")
        if self.step is not None and self.step < 0:
            raise ValueError(f"the step of a health line counts from 0, not {self.step}")

    def document(self) -> dict[str, object]:
        """The line as strict JSON values (ruling H15: `json.dumps(document, allow_nan=False)`
        works): the name of the kind, `fault`, `text`, `subject` (a list), `number`, `origin` (its
        word), `step` and `start_state`. `number` is a float when it is finite, the text `"inf"`
        or `"-inf"` for an infinity (`_INFINITY_TEXTS`, the texts of `errors._plain`), and None
        for None or a `nan` (a `nan` is no number, as in the rule of the worst line)."""
        return {
            "kind": self.kind.name,
            "fault": self.kind.fault,
            "text": self.text,
            "subject": list(self.subject),
            "number": _number_document(self.number),
            "origin": str(self.origin),
            "step": self.step,
            "start_state": self.start_state,
        }

    @classmethod
    def from_document(cls, record: Mapping[str, object]) -> HealthLine:
        """The line of a document of `document()`. Each of the eight keys must be there (the
        value of `number` and `step` can be None). The texts `"inf"` and `"-inf"` of `number`
        give `math.inf` and `-math.inf` (`_INFINITY_TEXTS`). A key that is not there or a value of
        the wrong type raises `TypeError`; another text of `number` and an origin that is not a
        word of `Origin` raise `ValueError`."""
        name = _typed(record, "kind", str)
        fault = _typed(record, "fault", bool)
        text = _typed(record, "text", str)
        subject = _typed(record, "subject", list)
        if not all(isinstance(item, str) for item in subject):
            raise TypeError(f"the subject of a health line document is a list of str, not "
                            f"{subject!r}")
        number = _typed(record, "number", object)
        if isinstance(number, str):
            if number not in _INFINITY_TEXTS:
                raise ValueError(f"the number of a health line document is a number, None or "
                                 f"one of {tuple(_INFINITY_TEXTS)}, not {number!r}")
            number = _INFINITY_TEXTS[number]
        if number is not None and (isinstance(number, bool)
                                   or not isinstance(number, int | float)):
            raise TypeError(f"the number of a health line document is a number or None, not "
                            f"{number!r}")
        origin = _typed(record, "origin", str)
        if origin not in _ORIGINS:
            raise ValueError(f"the origin of a health line document is one of {_ORIGINS}, not "
                             f"{origin!r}")
        step = _typed(record, "step", object)
        if step is not None and (isinstance(step, bool) or not isinstance(step, int)):
            raise TypeError(f"the step of a health line document is an int or None, not "
                            f"{step!r}")
        return cls(
            Kind(name, fault),
            text,
            tuple(cast(list[str], subject)),
            None if number is None else float(number),
            cast(Origin, origin),
            step,
            _typed(record, "start_state", bool),
        )


_INFINITY_TEXTS: Mapping[str, float] = MappingProxyType({"inf": math.inf, "-inf": -math.inf})
"""The texts of an infinite `number` in a health document (`HealthLine.document`): those of
`errors._plain` (`str(float)`), so the document is strict JSON (ruling H15)."""


def _number_document(number: float | None) -> float | str | None:
    """The JSON value of the number of a line (`HealthLine.document`)."""
    if number is None or math.isnan(number):
        return None
    if math.isinf(number):
        return "inf" if number > 0 else "-inf"
    return float(number)


def _typed[T](record: Mapping[str, object], key: str, kind: type[T]) -> T:
    """The value of `key` in a document, of the type `kind`."""
    if key not in record:
        raise TypeError(f"a health line document has the key {key!r}; give it")
    value = record[key]
    if not isinstance(value, kind):
        raise TypeError(f"the value of {key!r} of a health line document is a {kind.__name__}, "
                        f"not {value!r}")
    return value


type Condition = tuple[Kind, tuple[str, ...], Origin, bool]
"""The condition of a line: its kind, its subject, its origin and its start-state flag."""


def condition(line: HealthLine) -> Condition:
    """The condition of `line` (`Condition`): two lines of one condition say the same thing
    about the same subject. The text, the number and the step are not part of it. `grouped`
    keys each line that is not a build note by its condition."""
    return (line.kind, line.subject, line.origin, line.start_state)


def health_records(lines: Iterable[HealthLine], owner: str) -> tuple[HealthLine, ...]:
    """`lines` as a tuple. An item that is not a `HealthLine` raises `TypeError`; `owner` names
    the result in the message (for example `"a Trim"`). The check of each result that holds
    health lines (`Result`, `Outputs`, `Trim`, `Jacobian`, `LinearModel`, `Sensitivity`)."""
    found = tuple(lines)
    for line in found:
        if not isinstance(line, HealthLine):
            raise TypeError(f"each item of the health lines of {owner} is a HealthLine (make one "
                            f"with `Kind(...).line(text)`), not {type(line).__name__} {line!r}")
    return found


@dataclass(frozen=True)
class Group:
    """The lines of one condition: the worst line, the first and the last step, the number of
    lines and if each line has the text of the worst line."""

    line: HealthLine
    """The worst line of the condition: the line with the largest number, or the first line
    when no line has a number."""
    first: int | None
    """The first step of the lines; None when the lines have no step."""
    last: int | None
    """The last step of the lines; None when the lines have no step."""
    count: int
    """The number of lines of the condition."""
    uniform: bool
    """True: each line of the group has the text of `line` (ruling H2)."""

    def document(self) -> dict[str, object]:
        """The document of `line` with the keys `first`, `last` and `count`."""
        return {**self.line.document(), "first": self.first, "last": self.last,
                "count": self.count}


def at_step(lines: Iterable[HealthLine], step: int) -> tuple[HealthLine, ...]:
    """The lines as step lines of `step`. A run line gets the origin `"step"` and the step. A
    step line of `step` stays as it is; a step line of another step raises `ValueError`. A build
    note stays as it is (it is not a line of a step). The start-state flag stays."""
    found: list[HealthLine] = []
    for line in lines:
        if line.origin == "build" or line.step == step:
            found.append(line)
        elif line.step is not None:
            raise ValueError(f"a line of step {line.step} cannot be a line of step {step}: "
                             f"give the lines of one step ({line.text!r})")
        else:
            found.append(replace(line, origin="step", step=step))
    return tuple(found)


def build_notes(lines: Iterable[HealthLine]) -> tuple[HealthLine, ...]:
    """The lines as build notes. A run line gets the origin `"build"`; a build note stays as it
    is. A step line raises `ValueError`: a line of a step is not a build note."""
    found: list[HealthLine] = []
    for line in lines:
        if line.origin == "step":
            raise ValueError(f"a line of step {line.step} cannot be a build note: give run "
                             f"lines ({line.text!r})")
        found.append(line if line.origin == "build" else replace(line, origin="build"))
    return tuple(found)


def of_start_state(lines: Iterable[HealthLine]) -> tuple[HealthLine, ...]:
    """The lines as lines of the start-state solve of a march. A run line and a step line get
    the flag; their origin and step stay. A build note raises `ValueError`: it is not a line of
    a solve."""
    found: list[HealthLine] = []
    for line in lines:
        if line.origin == "build":
            raise ValueError(f"a build note cannot be a line of the start state: give run or "
                             f"step lines ({line.text!r})")
        found.append(line if line.start_state else replace(line, start_state=True))
    return tuple(found)


@dataclass(frozen=True)
class _Found:
    """A group and the distinct steps of its lines, in increasing order."""

    group: Group
    steps: tuple[int, ...]


def _has_number(line: HealthLine) -> bool:
    return line.number is not None and not math.isnan(line.number)


def _step_of(line: HealthLine) -> int:
    """The step of a line for the choice of the worst line; 0 for a line with no step (the lines
    of one group all have a step or all have none)."""
    return 0 if line.step is None else line.step


def _class(group: Group) -> int:
    """The place of the class of a group in the order of `grouped`: 0 a fault kind, 1 a run line
    of the start state, 2 another run line, 3 a step line, 4 a build note."""
    line = group.line
    if line.kind.fault:
        return 0
    if line.origin == "run":
        return 1 if line.start_state else 2
    return 3 if line.origin == "step" else 4


def _found(lines: Iterable[HealthLine]) -> tuple[_Found, ...]:
    """The groups of `grouped` with the distinct steps of each group."""
    conditions: dict[object, list[HealthLine]] = {}
    for index, line in enumerate(lines):
        key = (index,) if line.origin == "build" else condition(line)
        conditions.setdefault(key, []).append(line)
    found: list[_Found] = []
    for members in conditions.values():
        numbered = [line for line in members if _has_number(line)]
        # `min` and `max` give the first of equal keys: the first line given at one step.
        worst = (max(numbered, key=lambda line: (cast(float, line.number), -_step_of(line)))
                 if numbered else min(members, key=_step_of))
        steps = tuple(sorted({line.step for line in members if line.step is not None}))
        group = Group(worst, steps[0] if steps else None, steps[-1] if steps else None,
                      len(members), all(line.text == worst.text for line in members))
        found.append(_Found(group, steps))
    found.sort(key=lambda item: (_class(item.group), (item.group.first or 0)
                                 if _class(item.group) == 3 else 0))
    return tuple(found)


def grouped(lines: Iterable[HealthLine]) -> tuple[Group, ...]:
    """One group for each condition (the kind, the subject, the origin and the start-state
    flag). A build note is a group of its own.

    The worst line of a group: the line with the largest number (a `nan` is no number), and the
    first line when no line has a number. In a tie of the largest number, the first line of the
    tie. For step lines "first" is the smallest step (two lines at one step: the first given), so
    the order of the step lines given does not change a group; for run lines it is the first
    given.

    The order: the groups of a fault kind; the run lines, those of the start state first; the
    step lines by their first step; the build notes. In each class, the order of the first line
    of each group in `lines`."""
    return tuple(item.group for item in _found(lines))


def worst_lines(lines: Iterable[HealthLine]) -> tuple[HealthLine, ...]:
    """The worst line of each condition: `Group.line` of each group of `grouped`, in its order
    (ruling H17). A build note stays (it is a group of its own). Use it where lines with no step
    are gathered (a trim, a settled march, a Jacobian, an actuator step): for such lines the
    texts do not change (`texts(worst_lines(lines)) == texts(lines)`). For step lines it removes
    the steps of the other lines of a group, so their step words change."""
    return tuple(group.line for group in grouped(lines))


def _steps_words(steps: tuple[int, ...]) -> str:
    """The steps of a group: `"step 12"`, `"steps 12 to 40"` for consecutive steps, else
    `"37 steps from 12 to 4000"`."""
    first, last = steps[0], steps[-1]
    if len(steps) == 1:
        return f"step {first}"
    if last - first + 1 == len(steps):
        return f"steps {first} to {last}"
    return f"{len(steps)} steps from {first} to {last}"


def texts(lines: Iterable[HealthLine], *, steps: bool = True) -> tuple[str, ...]:
    """The text of each group of `grouped`, in its order (design 19.46, D3). `T` is the text of
    the worst line, with `START_STATE_WORDS` before it for a line of the start state.

    - A group with no step (a run line, a build note, run lines that repeat): `T`.
    - One distinct step: `"step 12: T"`.
    - More steps, each line with the text `T`: `"steps 12 to 40: T"`.
    - More steps, texts that differ, a line with a number: `"steps 12 to 40, worst at step 31:
      T"`. With no number (a `nan` is no number): `"steps 12 to 40, values of step 12: T"`.
    - Steps with gaps: `"37 steps from 12 to 4000"` in place of `"steps 12 to 40"`.

    The step words come before the start-state words. `steps=False` (the lines of one flight
    step): `T` of each group, with no step words."""
    found: list[str] = []
    for item in _found(lines):
        group = item.group
        text = (START_STATE_WORDS if group.line.start_state else "") + group.line.text
        if not steps or not item.steps:
            found.append(text)
        elif len(item.steps) == 1 or group.uniform:
            found.append(f"{_steps_words(item.steps)}: {text}")
        elif _has_number(group.line):
            found.append(f"{_steps_words(item.steps)}, worst at step {group.line.step}: {text}")
        else:
            found.append(f"{_steps_words(item.steps)}, values of step {group.line.step}: {text}")
    return tuple(found)
