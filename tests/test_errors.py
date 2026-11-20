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
    data = {"name": np.int64(3), "value": np.float32(0.5), "pair": (1, 2), "frame": hs.BODY,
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
