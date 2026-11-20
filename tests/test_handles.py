# tests/test_handles.py
import pytest

from hydrosandbox.handles import BODY, Control, Frame, Quantity, Signal


def test_handle_equality_ignores_unit_and_size():
    assert Signal("flap", "angle", "rad") == Signal("flap", "angle")
    assert Control("flap_cmd", "rad") == Control("flap_cmd")
    assert Quantity("nu", 6) == Quantity("nu")
    assert {Signal("a", "x"): 1}[Signal("a", "x", "rad")] == 1

def test_handle_text_and_names():
    assert str(Signal("flap", "angle")) == "flap.angle"
    assert str(Control("flap_cmd")) == "flap_cmd"
    assert str(BODY) == "body" and BODY == Frame("body")
    for bad in ("", "a.b"):
        with pytest.raises(ValueError):
            Signal(bad, "x")
