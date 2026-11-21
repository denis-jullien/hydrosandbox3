from scripts.validate_stage2a import _rounded


def test_rounded_keeps_12_digits_in_dicts_lists_and_tuples():
    value = 0.1234567890123456
    found = _rounded({"a": value, "b": [value, (value, 2)], "c": "text"})
    short = 0.123456789012
    assert found == {"a": short, "b": [short, [short, 2]], "c": "text"}
