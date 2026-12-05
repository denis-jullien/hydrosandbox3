"""The records of the page (scripts/record_studio_session.py) are those of the server now; the
scripts that start servers give them a run folder of their own."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "record_studio_session.py"


def _recorder(script=SCRIPT):
    spec = importlib.util.spec_from_file_location(script.stem, script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the dataclass of the module reads it
    spec.loader.exec_module(module)
    return module


def test_the_record_small_is_the_record_that_the_server_makes_now(tmp_path, run_folder):
    recorder = _recorder()
    files = recorder.record("small", tmp_path / "scratch")
    # the server of the script had its entry in the scratch folder, not in the run folder
    assert (tmp_path / "scratch" / "server-run").is_dir() and not run_folder.exists()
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


def test_the_measure_script_gives_its_server_a_run_folder_of_its_own(tmp_path, monkeypatch):
    measure = _recorder(ROOT / "scripts" / "measure_viewer.py")
    found = []

    class Started(Exception):
        pass

    def popen(command, **options):
        found.append(options.get("env"))
        raise Started

    monkeypatch.setattr(measure.subprocess, "Popen", popen)
    with pytest.raises(Started):
        measure.start_server(tmp_path / "out" / "small" / "small.py")
    assert found[0] is not None
    assert found[0]["HYDROSANDBOX_STUDIO_RUN"] == str(tmp_path / "out" / "server-run")
