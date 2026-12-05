"""The records of the page (scripts/record_studio_session.py) are those of the server now."""

import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "record_studio_session.py"


def _recorder():
    spec = importlib.util.spec_from_file_location("record_studio_session", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the dataclass of the module reads it
    spec.loader.exec_module(module)
    return module


def test_the_record_small_is_the_record_that_the_server_makes_now(tmp_path):
    recorder = _recorder()
    files = recorder.record("small", tmp_path)
    folder = recorder.TESTING / "small"
    on_disk = {path.name for path in folder.iterdir()}
    assert on_disk == set(files), "run scripts/record_studio_session.py small"
    for name, data in files.items():
        assert (folder / name).read_bytes() == data, (
            f"{name} differs: run scripts/record_studio_session.py small")
    steps = json.loads(files[recorder.SESSION_FILE])
    assert [step[-1]["state"] for step in steps[1:]] == ["complete", "failed", "complete",
                                                         "complete", "complete"]
    # the last step: a change of the parameters card makes the params file
    params = [message for message in steps[-1] if message["type"] == "params"][-1]
    assert (steps[-1][-1]["cause"], params["use"], params["exists"]) == ("param", "default", True)
    assert params["parameters"][0]["value"] == 14.0
    messages = [message for step in steps for message in step]
    assert {message["t_s"] for message in messages} == {0}
    assert messages[0]["type"] == "session" and messages[0]["folder"] == "/record/small"
    text = files[recorder.SESSION_FILE].decode("utf-8")
    assert str(tmp_path) not in text
    assert re.search(r"0x[0-9a-f]{6,}", text) is None  # no id of a Python object
