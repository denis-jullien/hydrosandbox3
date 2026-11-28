"""Tests of the formula unit: parse, check, evaluate and solve."""

from __future__ import annotations

import math

import pytest

from hydrosandbox.craft.formula import (
    RESERVED,
    FormulaError,
    Values,
    evaluate,
    names_of,
    solve,
)


def _no_lookup(name: str) -> float:
    raise AssertionError(f"lookup called for {name}")


@pytest.mark.parametrize(
    "text, expected",
    [
        ("6.057625 / 2 - 0.167312", 6.057625 / 2 - 0.167312),
        ("-(beam_m / 2 - 0.237)", -(6.057625 / 2 - 0.237)),
        ("2 ** 3 + sqrt(16) * abs(-1)", 12.0),
        ("sin(rad(30)) + deg(pi)", math.sin(math.radians(30)) + 180.0),
        ("min(1, 2) + max(3, 4) + atan2(1, 1)", 5.0 + math.atan2(1, 1)),
        ("+beam_m", 6.057625),
        ("cos(0) + tan(0) + asin(1) + acos(1) + atan(0)", 1.0 + math.pi / 2),
        ("max(1, 5, 3) - min(4, 2, 9)", 3.0),
    ],
)
def test_a_formula_gives_the_value_of_python(text, expected):
    result = evaluate(text, {"beam_m": 6.057625}.__getitem__)
    assert result == pytest.approx(expected, rel=0, abs=1e-15)


def test_a_number_is_its_own_value():
    assert solve({"a": 3, "b": 2.5}) == {"a": 3.0, "b": 2.5}
    assert evaluate(" 4 ", _no_lookup) == 4.0


def test_values_in_any_order():
    expected = {"a": 7.0, "b": 6.0, "c": 3.0}
    assert solve({"a": "b + 1", "b": "c * 2", "c": 3}) == expected
    assert solve({"c": 3, "b": "c * 2", "a": "b + 1"}) == expected
    result = solve({"a": "b + 1", "b": "c * 2", "c": 3})
    assert all(type(v) is float for v in result.values())


def test_a_loop_names_its_chain():
    with pytest.raises(FormulaError) as info:
        solve({"a": "b + 1", "b": "a * 2"})
    assert info.value.chain == ("a", "b", "a")
    assert "a -> b -> a" in str(info.value)


def test_a_value_that_reads_itself_is_a_loop():
    with pytest.raises(FormulaError) as info:
        solve({"a": "a + 1"})
    assert info.value.chain == ("a", "a")


def test_a_name_that_does_not_exist():
    with pytest.raises(FormulaError) as info:
        solve({"beam_m": 6.0, "y_m": "beem_m / 2"})
    assert info.value.name == "y_m"
    assert info.value.chain == ()
    assert "beem_m" in str(info.value)
    assert "beam_m" in str(info.value)  # the nearest name


def test_a_division_by_zero_is_an_error():
    with pytest.raises(FormulaError, match="zero"):
        evaluate("1 / 0", _no_lookup)
    with pytest.raises(FormulaError, match="zero"):
        solve({"a": "1 / b", "b": 0})
    with pytest.raises(FormulaError):
        evaluate("0 ** -1", _no_lookup)


@pytest.mark.parametrize(
    "text",
    ["sqrt(-1)", "asin(2)", "acos(-2)", "(-8) ** 0.5", "10 ** 400", "9.0 ** 999", "1e308 * 10"],
)
def test_a_result_that_is_not_a_number_is_an_error(text):
    with pytest.raises(FormulaError):
        evaluate(text, _no_lookup)


def test_a_lookup_result_that_is_not_finite_is_an_error():
    with pytest.raises(FormulaError):
        evaluate("a + 1", {"a": math.inf}.__getitem__)
    with pytest.raises(FormulaError):
        evaluate("a", {"a": math.nan}.__getitem__)


@pytest.mark.parametrize(
    "text",
    [
        "__import__('os')",
        "a if b else c",
        "[1, 2]",
        "x.y()",
        "lambda: 1",
        "'text'",
        "a == b",
        "a and b",
        "not a",
        "a // b",
        "a % b",
        "a[0]",
        "{1: 2}",
        "True",
        "None",
        "1j",
        "(a := 1)",
        "sin(x=1)",
        "sin",
        "sin()",
        "sin(1, 2)",
        "min(1)",
        "atan2(1)",
        "unknown(1)",
        "rudder.at(0.5)",
        "rudder.at()",
        "rudder.at(a).le.x",
        "rudder.at(0.5, 1).le.x",
        "rudder.first().le",
        "sin(1).x",
        "pi.x",
        "_hidden + 1",
        "a._hidden",
        "1 +",
        "",
        "a b",
        "a; b",
    ],
)
def test_other_syntax_is_refused(text):
    with pytest.raises(FormulaError):
        names_of(text)
    with pytest.raises(FormulaError):
        evaluate(text, lambda name: 1.0)


def test_the_message_of_a_refused_syntax_says_what_a_formula_can_hold():
    with pytest.raises(FormulaError) as info:
        names_of("a if b else c")
    assert "numbers" in str(info.value)
    assert info.value.name == "a if b else c"


def test_a_text_that_is_too_long_or_too_deep_is_refused():
    with pytest.raises(FormulaError, match="500"):
        names_of("1 + " * 200 + "1")
    with pytest.raises(FormulaError):
        names_of("abs(" * 60 + "1" + ")" * 60)
    with pytest.raises(FormulaError):
        names_of("-" * 100 + "1")
    # A formula at the limit still works.
    assert evaluate("(" * 40 + "1" + ")" * 40, _no_lookup) == 1.0


def test_a_dotted_name_is_one_name():
    assert names_of("rudder.first.le.x + beam_m") == {"rudder.first.le.x", "beam_m"}
    assert names_of("rudder.at(0.5).le.z") == {"rudder.at(0.5).le.z"}
    assert names_of("rudder.at( 1 ).te.x") == {"rudder.at(1.0).te.x"}
    assert names_of("rudder.at(0.25).qc.y * 2") == {"rudder.at(0.25).qc.y"}


def test_names_of_leaves_out_functions_and_pi():
    assert names_of("sin(rad(a)) + pi * 2") == {"a"}
    assert names_of("1 + 2") == frozenset()


def test_evaluate_gives_the_dotted_text_to_the_lookup():
    seen: list[str] = []

    def lookup(name: str) -> float:
        seen.append(name)
        return 2.0

    result = evaluate("rudder.first.le.x + rudder.at(0.5).le.z * beam_m", lookup)
    assert result == 6.0
    assert seen == ["rudder.first.le.x", "rudder.at(0.5).le.z", "beam_m"]


def test_a_name_must_start_with_a_letter():
    with pytest.raises(FormulaError):
        solve({"_a": 1})
    with pytest.raises(FormulaError):
        solve({"1a": 1})
    with pytest.raises(FormulaError):
        solve({"a.b": 1})
    with pytest.raises(FormulaError):
        solve({"a b": 1})


def test_a_value_named_as_a_function_is_refused():
    with pytest.raises(FormulaError, match="sin"):
        solve({"sin": 1})
    with pytest.raises(FormulaError, match="pi"):
        solve({"pi": 3})


def test_reserved_names():
    expected = {
        "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
        "sqrt", "abs", "min", "max", "rad", "deg", "pi",
    }  # fmt: skip
    assert RESERVED == expected


def test_a_value_of_a_wrong_kind_is_refused():
    with pytest.raises(FormulaError):
        solve({"a": True})  # type: ignore[dict-item]
    with pytest.raises(FormulaError):
        solve({"a": None})  # type: ignore[dict-item]
    with pytest.raises(FormulaError):
        solve({"a": math.inf})
    with pytest.raises(FormulaError):
        solve({"a": math.nan})


def test_an_error_in_a_value_names_the_value():
    with pytest.raises(FormulaError) as info:
        solve({"a": "1 +", "b": 2})
    assert info.value.name == "a"
    with pytest.raises(FormulaError) as info:
        solve({"a": "b / 0", "b": 2})
    assert info.value.name == "a"


def test_a_dotted_name_in_a_value_is_not_a_value():
    with pytest.raises(FormulaError, match="rudder.first.le.x"):
        solve({"a": "rudder.first.le.x + 1"})


def test_a_long_chain_of_values_does_not_hit_the_recursion_limit():
    values: dict[str, float | int | str] = {"v0": 1}
    for i in range(1, 3000):
        values[f"v{i}"] = f"v{i - 1} + 1"
    assert solve(values)["v2999"] == 3000.0


# Values on demand, with a lookup for points.


def test_a_value_can_use_a_point_through_the_lookup():
    points = {"rudder.first.le.x": -2.5, "rudder.at(0.5).le.z": 0.25}
    values = Values(
        {"beam_m": 6.0, "x_pivot_m": "rudder.first.le.x + beam_m / 2", "z": "rudder.at(0.5).le.z"},
        points.__getitem__,
    )
    assert values.get("x_pivot_m") == -2.5 + 3.0
    assert values.get("z") == 0.25
    assert solve({"a": "p.first.le.x * 2"}, {"p.first.le.x": 4.0}.__getitem__) == {"a": 8.0}


def test_the_lookup_can_ask_for_another_value():
    calls: list[str] = []

    def lookup(name: str) -> float:
        calls.append(name)
        return values.get("offset_m") + 1.0  # the point needs another value

    values = Values({"offset_m": "2 * 3", "a": "p.first.le.x * 2"}, lookup)
    assert values.get("a") == 14.0
    assert calls == ["p.first.le.x"]


def test_a_loop_through_a_point_is_an_error_with_a_chain():
    def lookup(name: str) -> float:
        return values.get("a")  # the point of p needs the value a

    values = Values({"a": "p.first.le.x + 1"}, lookup)
    with pytest.raises(FormulaError) as info:
        values.get("a")
    assert info.value.chain[0] == "a"
    assert info.value.chain[-1] == "a"
    assert "a" in str(info.value)


def test_a_loop_through_a_point_and_two_values_names_the_values_in_order():
    def lookup(name: str) -> float:
        return values.get("b")

    values = Values({"a": "p.first.le.x", "b": "a + 1"}, lookup)
    with pytest.raises(FormulaError) as info:
        values.get("a")
    assert info.value.chain == ("a", "b", "a")


def test_evaluate_of_a_number_a_value_and_a_point():
    values = Values({"beam_m": 6.0}, {"rudder.first.le.x": 1.5}.__getitem__)
    assert values.evaluate(3) == 3.0
    assert type(values.evaluate(3)) is float
    assert values.evaluate(2.5) == 2.5
    assert values.evaluate("beam_m / 2") == 3.0
    assert values.evaluate("rudder.first.le.x + beam_m") == 7.5
    with pytest.raises(FormulaError):
        values.evaluate(True)  # type: ignore[arg-type]
    with pytest.raises(FormulaError):
        values.evaluate("nothing_m")
    with pytest.raises(FormulaError, match="zero"):
        values.evaluate("1 / (beam_m - 6)")


def test_a_dotted_name_without_a_lookup_is_an_error():
    with pytest.raises(FormulaError, match="rudder.first.le.x"):
        Values({"a": 1}).evaluate("rudder.first.le.x")


def test_a_value_asked_two_times_is_evaluated_one_time():
    calls: list[str] = []

    def lookup(name: str) -> float:
        calls.append(name)
        return 2.0

    values = Values({"a": "p.first.le.x + 1", "b": "a * 2", "c": "a + b"}, lookup)
    assert values.get("c") == 9.0
    assert values.get("c") == 9.0
    assert values.get("a") == 3.0
    assert calls == ["p.first.le.x"]


def test_values_checks_the_names_when_it_is_built():
    with pytest.raises(FormulaError, match="sin"):
        Values({"sin": 1})
    with pytest.raises(FormulaError, match="pi"):
        Values({"pi": 1})
    with pytest.raises(FormulaError):
        Values({"_a": 1})
    # A bad formula is not read before it is asked for.
    values = Values({"good": 1, "bad": "1 +"})
    assert values.get("good") == 1.0
    with pytest.raises(FormulaError) as info:
        values.get("bad")
    assert info.value.name == "bad"


def test_names_lists_the_values_in_the_order_given():
    assert Values({"b": 1, "a": "b"}).names() == ("b", "a")


@pytest.mark.parametrize("name", ["Beam_m", "beamM", "BEAM", "a-b", "é"])
def test_a_name_with_a_capital_letter_is_refused(name):
    with pytest.raises(FormulaError, match="lowercase"):
        solve({name: 1})
    with pytest.raises(FormulaError, match="lowercase"):
        names_of(f"{name} + 1" if name.isidentifier() else "Beam_m + 1")


def test_a_part_name_in_a_dotted_name_is_lowercase_too():
    with pytest.raises(FormulaError, match="lowercase"):
        names_of("Rudder.first.le.x")
    with pytest.raises(FormulaError, match="lowercase"):
        names_of("rudder.First.le.x")


def test_at_zero_and_at_minus_zero_give_one_lookup_text():
    assert names_of("p.at(-0).le.x") == names_of("p.at(0).le.x") == {"p.at(0.0).le.x"}
    assert names_of("p.at(-0.0).le.x") == {"p.at(0.0).le.x"}
    assert names_of("p.at(-0.5).le.x") == {"p.at(-0.5).le.x"}


@pytest.mark.parametrize("answer", [True, False, None, "1", 1j])
def test_a_lookup_that_does_not_give_a_number_is_an_error(answer):
    with pytest.raises(FormulaError, match="not a real number"):
        evaluate("p.first.le.x", lambda name: answer)  # type: ignore[arg-type,return-value]
    with pytest.raises(FormulaError):
        Values({"a": "p.first.le.x"}, lambda name: answer).get("a")  # type: ignore[arg-type,return-value]


def test_an_exception_of_the_lookup_is_not_caught():
    def lookup(name: str) -> float:
        raise KeyError(name)

    with pytest.raises(KeyError):
        evaluate("p.first.le.x", lookup)
    with pytest.raises(KeyError):
        Values({"a": "p.first.le.x"}, lookup).get("a")


def test_the_module_holds_no_writable_container():
    import hydrosandbox.craft.formula as module

    for name, item in vars(module).items():
        if name.startswith("__"):
            continue
        assert not isinstance(item, list | dict | set | bytearray), name


def test_a_view_reads_the_points_of_its_formulas_with_its_own_lookup():
    calls: list[str] = []

    def craft(name: str) -> float:
        calls.append(name)
        return 10.0

    values = Values({"a": 2, "b": "p.first.le.x + a"}, craft)
    view = values.view(lambda name: 100.0)  # a piece: its points are in its own axes
    assert view.evaluate("p.first.le.x + a") == 102.0
    assert view.evaluate("b") == 12.0  # a value reads its points with the lookup of the craft
    assert values.evaluate("p.first.le.x") == 10.0
    assert values.get("b") == 12.0
    assert calls == ["p.first.le.x", "p.first.le.x"]  # `b` is solved one time for both
