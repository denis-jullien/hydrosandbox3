# tests/test_errors.py
from hydrosandbox.errors import HsError, UnknownKeys, nearest


def test_nearest_and_error_document():
    assert nearest("elevon_prot_cmd", ["elevon_port_cmd", "motor_cmd"]) == "elevon_port_cmd"
    assert nearest("zzz", ["elevon_port_cmd"]) is None
    err = UnknownKeys("command has 1 unknown key", data={"argument": "command", "unknown": ["x"]})
    assert isinstance(err, HsError) and err.kind == "UnknownKeys"
    assert err.document() == {"kind": "UnknownKeys", "message": "command has 1 unknown key",
                              "data": {"argument": "command", "unknown": ["x"]}}
