"""Formulas of a craft file: parse, check, evaluate and solve.

A number of a craft file is a number or a formula (design 8). A formula holds:

- numbers;
- names of values, and names of points such as `rudder.first.le.x`;
- `+ - * /`, `**`, a unary minus or plus, and parentheses;
- the functions `sin cos tan asin acos atan atan2 sqrt abs min max rad deg`;
- the constant `pi`.

The text is read with `ast.parse` and checked against a fixed list of node kinds. It is never
passed to `eval`, `exec` or `compile`. This unit knows no part and no point. A dotted name is
one name: its text goes to the lookup, and the lookup answers it.
"""

from __future__ import annotations

import ast
import copy
import difflib
import math
import re
from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Any

__all__ = ("RESERVED", "FormulaError", "Values", "evaluate", "names_of", "solve")

MAX_TEXT = 500
MAX_DEPTH = 50

_FUNCTIONS: Mapping[str, tuple[Callable[..., Any], int, int | None]] = MappingProxyType(
    {
        # name: (function, fewest arguments, most arguments or None for no limit)
        "sin": (math.sin, 1, 1),
        "cos": (math.cos, 1, 1),
        "tan": (math.tan, 1, 1),
        "asin": (math.asin, 1, 1),
        "acos": (math.acos, 1, 1),
        "atan": (math.atan, 1, 1),
        "atan2": (math.atan2, 2, 2),
        "sqrt": (math.sqrt, 1, 1),
        "abs": (abs, 1, 1),
        "min": (min, 2, None),
        "max": (max, 2, None),
        "rad": (math.radians, 1, 1),
        "deg": (math.degrees, 1, 1),
    }
)

RESERVED: frozenset[str] = frozenset(_FUNCTIONS) | {"pi"}
"""Names that a value cannot have: the functions and `pi`."""

_NAME = re.compile(r"[a-z][a-z0-9_]*")
_CAN_HOLD = (
    "A formula holds numbers, names of values, + - * / **, a unary minus, parentheses, "
    "the functions " + " ".join(_FUNCTIONS) + ", the constant pi, and names of points "
    "such as rudder.first.le.x or rudder.at(0.5).le.z."
)

_BINARY: Mapping[type[ast.operator], Callable[[float, float], float]] = MappingProxyType(
    {
        ast.Add: lambda a, b: a + b,
        ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b,
        ast.Pow: lambda a, b: a**b,
    }
)


class FormulaError(Exception):
    """A formula or a value is wrong.

    `name` is the value name or the formula text where the error is. `chain` is the names of a
    loop, such as `("a", "b", "a")`, and `()` for any other error. The caller adds the file
    and the line.
    """

    def __init__(self, name: str, message: str, chain: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.name = name
        self.message = message
        self.chain = chain


class _Bad(Exception):
    """Internal: a problem in a formula, without the name of the place."""


def _number(node: ast.expr) -> float | None:
    """Return a plain number of the formula as a float, else None."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        inner = _number(node.operand)
        if inner is None:
            return None
        return -inner if isinstance(node.op, ast.USub) else inner
    if isinstance(node, ast.Constant):
        value = node.value
        if isinstance(value, bool) or not isinstance(value, int | float):
            return None
        try:
            result = float(value)
        except OverflowError:
            raise _Bad(f"The number {str(value)[:20]}... is too large.") from None
        if not math.isfinite(result):
            raise _Bad("A number in a formula must be finite.")
        return result
    return None


def _name_rule(name: str) -> str:
    return (
        f"'{name}' is not a valid name. A name is lowercase: it starts with a letter a to z "
        "and has only the letters a to z, digits and underscores, as in beam_m."
    )


def _check_name(part: str) -> None:
    if not _NAME.fullmatch(part):
        raise _Bad(_name_rule(part))


def _dotted(node: ast.expr, inner: bool = False) -> str:
    """Return the text of a name or of a chain of attributes, with `.at(<number>)` allowed."""
    if isinstance(node, ast.Name):
        _check_name(node.id)
        if node.id in RESERVED:
            raise _Bad(f"'{node.id}' is a function or a constant. It has no parts.")
        return node.id
    if isinstance(node, ast.Attribute):
        _check_name(node.attr)
        return f"{_dotted(node.value, inner=True)}.{node.attr}"
    if inner and isinstance(node, ast.Call):
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and func.attr == "at"
            and len(node.args) == 1
            and not node.keywords
        ):
            eta = _number(node.args[0])
            if eta is not None:
                if eta == 0.0:
                    eta = 0.0  # fold -0.0 into 0.0: one text for one place
                return f"{_dotted(func.value, inner=True)}.at({eta!r})"
        raise _Bad("The only call on a part is <part>.at(<number>), as in rudder.at(0.5).le.x.")
    raise _Bad(_CAN_HOLD)


def _check(node: ast.AST, depth: int, names: set[str]) -> None:
    """Walk the tree. Refuse each node kind that is not in the fixed list. Collect names."""
    if depth > MAX_DEPTH:
        raise _Bad(f"The formula is nested more than {MAX_DEPTH} levels. Make it shorter.")
    if isinstance(node, ast.Expression):
        _check(node.body, depth + 1, names)
    elif isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        _check(node.left, depth + 1, names)
        _check(node.right, depth + 1, names)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        _check(node.operand, depth + 1, names)
    elif isinstance(node, ast.Constant):
        if _number(node) is None:
            raise _Bad(_CAN_HOLD)
    elif isinstance(node, ast.Name):
        if node.id in _FUNCTIONS:
            raise _Bad(f"'{node.id}' is a function. Write {node.id}(...) with its arguments.")
        if node.id != "pi":
            names.add(_dotted(node))
    elif isinstance(node, ast.Attribute):
        names.add(_dotted(node))
    elif isinstance(node, ast.Call):
        if not (isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS):
            raise _Bad(_CAN_HOLD)
        name = node.func.id
        _, fewest, most = _FUNCTIONS[name]
        if node.keywords or any(isinstance(a, ast.Starred) for a in node.args):
            raise _Bad(f"{name}(...) takes plain arguments only.")
        count = len(node.args)
        if count < fewest or (most is not None and count > most):
            wanted = f"{fewest}" if most == fewest else f"{fewest} or more"
            raise _Bad(f"{name}(...) takes {wanted} argument(s). It got {count}.")
        for arg in node.args:
            _check(arg, depth + 1, names)
    else:
        raise _Bad(_CAN_HOLD)


def _parse(text: str) -> tuple[ast.Expression, frozenset[str]]:
    """Parse and check a formula text. Return the tree and the names it reads."""
    if not isinstance(text, str):
        raise FormulaError(repr(text), "A formula is text. Write a number or a text.")
    if len(text) > MAX_TEXT:
        raise FormulaError(
            text[:40] + "...", f"The formula has {len(text)} characters. The limit is {MAX_TEXT}."
        )
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        reason = getattr(error, "msg", None) or type(error).__name__
        raise FormulaError(text, f"The formula does not parse ({reason}). {_CAN_HOLD}") from None
    names: set[str] = set()
    try:
        _check(tree, 0, names)
    except _Bad as problem:
        raise FormulaError(text, str(problem)) from None
    return tree, frozenset(names)


def names_of(text: str) -> frozenset[str]:
    """Return the names that a formula reads.

    A dotted name is one name: `rudder.first.le.x`, or `rudder.at(0.5).le.z` with the number
    in its shortest `repr`. Functions and `pi` are not names. Raise `FormulaError` when the
    text is not a valid formula.
    """
    return _parse(text)[1]


def _finite(value: object) -> float:
    if isinstance(value, bool | complex) or not isinstance(value, int | float):
        raise _Bad("A result is not a real number. Check the roots and the powers.")
    result = float(value)
    if not math.isfinite(result):
        raise _Bad("A result is not finite (inf or nan). Check the divisions and the powers.")
    return result


def _eval(node: ast.AST, lookup: Callable[[str], float]) -> float:
    try:
        if isinstance(node, ast.Expression):
            return _eval(node.body, lookup)
        if isinstance(node, ast.Constant):
            number = _number(node)
            assert number is not None
            return number
        if isinstance(node, ast.Name | ast.Attribute):
            if isinstance(node, ast.Name) and node.id == "pi":
                return math.pi
            return _finite(lookup(_dotted(node)))
        if isinstance(node, ast.UnaryOp):
            value = _eval(node.operand, lookup)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp):
            left = _eval(node.left, lookup)
            right = _eval(node.right, lookup)
            return _finite(_BINARY[type(node.op)](left, right))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            function = _FUNCTIONS[node.func.id][0]
            return _finite(function(*[_eval(arg, lookup) for arg in node.args]))
    except ZeroDivisionError:
        raise _Bad("Division by zero.") from None
    except OverflowError:
        raise _Bad("A result is too large for a float.") from None
    except ValueError:
        raise _Bad(
            "A function got an argument out of its range (sqrt of a negative number, "
            "asin or acos outside -1 to 1)."
        ) from None
    raise AssertionError("unchecked node")  # pragma: no cover


def evaluate(text: str, lookup: Callable[[str], float]) -> float:
    """Return the value of a formula.

    `lookup` answers each name that the formula reads, dotted names included. It gets the
    whole dotted text, such as `rudder.at(0.5).le.z`. It must raise `FormulaError` for a name
    it does not know. The range of the eta in `at(...)` and an extra attribute (`.x.y`) are
    the job of the lookup. Another exception of the lookup is not caught. Each result must
    be a number (not a bool) and finite. Raise `FormulaError` for a text that does not parse,
    a forbidden syntax, a division by zero, a function out of its range or a result that is
    not finite.
    """
    tree, _ = _parse(text)
    try:
        return _eval(tree, lookup)
    except _Bad as problem:
        raise FormulaError(text, str(problem)) from None


def _check_value(name: object, raw: object) -> float | str:
    """Check one name and one raw value. Return a float or the formula text."""
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise FormulaError(str(name), _name_rule(str(name)))
    if name in RESERVED:
        raise FormulaError(
            name, f"'{name}' is a function or a constant of formulas. Choose another name."
        )
    if isinstance(raw, str):
        return raw
    return _plain_number(name, raw)


def _plain_number(where: str, raw: object) -> float:
    """Return a number given where a formula is expected, as a finite float."""
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        raise FormulaError(where, f"'{where}' must be a number or a formula text, not {raw!r}.")
    try:
        number = float(raw)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        raise FormulaError(where, f"'{where}' must be a finite number.")
    return number


class Values:
    """The values of a craft, solved on demand.

    Each value is a number or a formula text. `get(name)` evaluates a value when it is
    asked for and keeps the result. A value that is asked for while it is being evaluated is
    a loop: the `FormulaError` has the names in `chain`. A dotted name in a formula goes to
    `lookup`. `lookup` can call `get` again, for example when a point needs other values.
    Without a `lookup`, a dotted name is an error.

    The contract of `lookup`: it gets the whole dotted text, such as `rudder.at(0.5).le.z`
    (the eta in its shortest `repr`, `-0.0` written as `0.0`). It must raise `FormulaError`
    for a name it does not know. The range of the eta and an extra attribute (`.x.y`) are
    its job. It must return a finite number, not a bool. Another exception that it raises is
    not caught.
    """

    def __init__(
        self,
        values: Mapping[str, float | int | str],
        lookup: Callable[[str], float] | None = None,
    ) -> None:
        """Check each name and each kind of value. Raise `FormulaError`. Evaluate nothing."""
        self._raw = {name: _check_value(name, value) for name, value in values.items()}
        self._lookup = lookup
        self._points: Callable[[str], float] | None = None
        self._done: dict[str, float] = {}
        self._reads: dict[str, frozenset[str]] = {}
        self._path: list[str] = []
        self._on_path: dict[str, int] = {}

    def names(self) -> tuple[str, ...]:
        """Return the names of the values, in the order given."""
        return tuple(self._raw)

    def view(self, points: Callable[[str], float]) -> Values:
        """The same values with another lookup for the points of a formula given to `evaluate`.

        The view and `self` share the values and their results: a value is solved one time. A
        value reads its own points with the lookup of `self` (the values are one map for the
        whole craft). A placed piece reads its formulas through a view: its points are in the
        axes of the piece. `points` has the contract of `lookup`.
        """
        other = copy.copy(self)
        other._points = points
        return other

    def _resolve(self, name: str) -> float:
        """Answer one name of a formula: a point goes to the lookup, a value to `get`."""
        if "." not in name:
            return self.get(name)
        if self._lookup is None:
            where = self._path[-1] if self._path else name
            raise FormulaError(where, _unknown(where, name, self._raw))
        return _finite_or_error(name, self._lookup(name))

    def evaluate(self, text: str | float) -> float:
        """Evaluate one formula (a table cell, a field) with the rules of the values.

        A number is its own value. A text is a formula that can read values and points.
        """
        if not isinstance(text, str):
            return _plain_number(repr(text), text)
        tree, _ = _parse(text)
        try:
            return _eval(tree, self._resolve if self._points is None else self._direct)
        except _Bad as problem:
            raise FormulaError(text, str(problem)) from None

    def _direct(self, name: str) -> float:
        """Answer one name of a formula of a view: a point goes to the lookup of the view."""
        if "." not in name:
            return self.get(name)
        assert self._points is not None
        return _finite_or_error(name, self._points(name))

    def get(self, name: str) -> float:
        """Return the value `name`. Evaluate it, and the values it reads, if not done."""
        if name in self._done:
            return self._done[name]
        if name not in self._raw:
            where = self._path[-1] if self._path else name
            raise FormulaError(where, _unknown(where, name, self._raw))
        if name in self._on_path:
            chain = (*self._path[self._on_path[name] :], name)
            raise FormulaError(
                chain[-2], "The values read each other: " + " -> ".join(chain) + ".", chain
            )
        base = len(self._path)
        self._push(name)
        try:
            # Iterative walk over the plain names, so a long chain of values is safe.
            while len(self._path) > base:
                top = self._path[-1]
                for dep in sorted(self._plain_reads(top)):
                    if dep in self._done:
                        continue
                    if dep not in self._raw:
                        raise FormulaError(top, _unknown(top, dep, self._raw))
                    if dep in self._on_path:
                        chain = (*self._path[self._on_path[dep] :], dep)
                        raise FormulaError(
                            top,
                            "The values read each other: " + " -> ".join(chain) + ".",
                            chain,
                        )
                    self._push(dep)
                    break
                else:
                    self._done[top] = self._finish(top)
                    self._pop()
        finally:
            while len(self._path) > base:
                self._pop()
        return self._done[name]

    def _push(self, name: str) -> None:
        self._on_path[name] = len(self._path)
        self._path.append(name)

    def _pop(self) -> None:
        del self._on_path[self._path.pop()]

    def _plain_reads(self, name: str) -> frozenset[str]:
        """Return the plain (not dotted) names that the value reads."""
        if name not in self._reads:
            item = self._raw[name]
            if isinstance(item, str):
                try:
                    found = names_of(item)
                except FormulaError as error:
                    raise FormulaError(name, error.message) from None
            else:
                found = frozenset()
            self._reads[name] = frozenset(n for n in found if "." not in n)
        return self._reads[name]

    def _finish(self, name: str) -> float:
        """Evaluate the value `name`, when the plain names that it reads are done."""
        item = self._raw[name]
        if not isinstance(item, str):
            return item
        tree, _ = _parse(item)
        try:
            return _eval(tree, self._resolve)
        except _Bad as problem:
            raise FormulaError(name, str(problem)) from None


def _finite_or_error(name: str, value: object) -> float:
    try:
        return _finite(value)
    except _Bad as problem:
        raise FormulaError(name, f"The point '{name}': {problem}") from None


def solve(
    values: Mapping[str, float | int | str], lookup: Callable[[str], float] | None = None
) -> dict[str, float]:
    """Return the number of each value. The values can be in any order.

    This is `Values(values, lookup)` asked for each name. Raise `FormulaError` for a loop
    (`chain` has the names, such as `("a", "b", "a")`), a name that no value has, a name that
    a value cannot have, a result that is not finite, a text that does not parse and a
    forbidden syntax.
    """
    solved = Values(values, lookup)
    return {name: solved.get(name) for name in solved.names()}


def _unknown(name: str, dep: str, known: Mapping[str, object]) -> str:
    """Message for a name that no value has."""
    if "." in dep:
        return (
            f"The value '{name}' reads the point '{dep}'. No point lookup is given here, "
            "so a point has no value. Use points in the description, not in the values."
        )
    near = difflib.get_close_matches(dep, list(known), n=1)
    hint = f" Did you mean '{near[0]}'?" if near else ""
    return f"The value '{name}' reads '{dep}'. No value has this name.{hint}"
