# tests/test_errors.py
from hydrosandbox.errors import HsError, UnknownKeys, nearest


def test_nearest_and_error_document():
    assert nearest("elevon_prot_cmd", ["elevon_port_cmd", "motor_cmd"]) == "elevon_port_cmd"
    assert nearest("zzz", ["elevon_port_cmd"]) is None
    err = UnknownKeys("command has 1 unknown key", data={"argument": "command", "unknown": ["x"]})
    assert isinstance(err, HsError) and err.kind == "UnknownKeys"
    assert err.document() == {"kind": "UnknownKeys", "message": "command has 1 unknown key",
                              "data": {"argument": "command", "unknown": ["x"]}}


# Added in the fix wave: the error document holds plain JSON values and is a copy (review issue 13).

def test_the_error_document_is_a_plain_json_copy():
    import json
    from typing import Any

    import numpy as np

    import hydrosandbox as hs
    from hydrosandbox.handles import BODY
    data = {"name": np.int64(3), "value": np.float32(0.5), "pair": (1, 2), "frame": BODY,
            "nested": {"rows": [np.bool_(True), {np.int64(1): "a"}]}}
    error = UnknownKeys("bad", data=data)
    doc: Any = error.document()
    assert json.loads(json.dumps(doc))["data"] == {
        "name": 3, "value": 0.5, "pair": [1, 2], "frame": "body", "nested": {"rows": [True, {"1": "a"}]}}
    doc["data"]["pair"].append(3)
    again: Any = error.document()
    assert error.data["pair"] == (1, 2) and again["data"]["pair"] == [1, 2]
    import pytest
    with pytest.raises(HsError) as caught:
        hs.Foil(np.int64(3), ())  # type: ignore[arg-type]
    assert json.loads(json.dumps(caught.value.document()))["data"]["name"] == 3


# Added in plan 1b, task 2: NaN and infinity become text, so the document is strict JSON.

def test_the_error_document_writes_nan_and_infinity_as_text():
    import json

    import numpy as np
    data = {"x": float("nan"), "high": float("inf"), "low": np.float64(-np.inf), "rows": [1.5, np.float32("nan")]}
    doc = UnknownKeys("bad", data=data).document()
    text = json.dumps(doc, allow_nan=False)
    assert json.loads(text)["data"] == {"x": "nan", "high": "inf", "low": "-inf", "rows": [1.5, "nan"]}


def test_check_real_takes_a_zero_dimension_array_of_a_real_type():
    import numpy as np
    import pytest

    from hydrosandbox._checks import check_real
    from hydrosandbox.errors import InvalidDefinition
    for value in (np.array(70.0), np.array(70), np.array(70, dtype=np.uint8), np.array(70.0, dtype=np.float32)):
        assert check_real("body", "mass_kg", value, "here.py:1") == 70.0
    for value in (np.array(True), np.array(70.0 + 0j), np.array("70"), np.array([70.0]), np.array(np.nan)):
        with pytest.raises(InvalidDefinition, match="mass_kg"):
            check_real("body", "mass_kg", value, "here.py:1")


# Added in the final fix wave of stage 0: `HsError.__reduce__` is deleted, so the default pickle
# of an exception carries the error to a worker process and back. This test pins it.

def test_an_error_goes_through_pickle_with_its_type_message_and_data():
    import pickle

    for error in (HsError("plain"),
                  UnknownKeys("command has 1 unknown key",
                              data={"argument": "command", "unknown": ["x"], "rows": (1, 2)})):
        again = pickle.loads(pickle.dumps(error))
        assert type(again) is type(error)
        assert again.message == error.message and again.args == error.args
        assert again.data == error.data
        assert again.document() == error.document()
