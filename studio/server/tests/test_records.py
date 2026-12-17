"""The records of the page (scripts/record_studio_session.py, and scripts/record_live_stream.py for
the record of a tap stream) are those of the server now, byte for byte; the scripts that start
servers give them a run folder of their own. (A byte compare of floats is true on this machine;
on another processor the last bit of a float can differ.)"""

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "record_studio_session.py"
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.py"
"""The craft file of the record `minipoc` (read only: the recorder plays a copy)."""
AGAIN = "run scripts/record_studio_session.py with no name (it makes both records)"
"""What to do when a record is not the record of the server now."""


def _recorder(script=SCRIPT):
    spec = importlib.util.spec_from_file_location(script.stem, script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the dataclass of the module reads it
    spec.loader.exec_module(module)
    return module


def _recorded(name, tmp_path, run_folder):
    """The record `name` that the server makes now, compared with the record on disk; its steps
    and the text of its session."""
    recorder = _recorder()
    files = recorder.record(name, tmp_path / "scratch")
    # the server of the script had its entry in the scratch folder, not in the run folder
    assert (tmp_path / "scratch" / "server-run").is_dir() and not run_folder.exists()
    folder = recorder.TESTING / name
    on_disk = {path.name for path in folder.iterdir()}
    assert on_disk == set(files), AGAIN
    for each, data in files.items():
        assert (folder / each).read_bytes() == data, f"{name}/{each} differs: {AGAIN}"
    text = files[recorder.SESSION_FILE].decode("utf-8")
    steps = json.loads(text)
    messages = [message for step in steps for message in step]
    assert {message["t_s"] for message in messages} == {0}
    assert messages[0]["type"] == "session" and messages[0]["folder"] == f"/record/{name}"
    assert str(tmp_path) not in text
    assert re.search(r"0x[0-9a-f]{6,}", text) is None  # no id of a Python object
    return steps


def test_the_record_small_is_the_record_that_the_server_makes_now(tmp_path, run_folder):
    steps = _recorded("small", tmp_path, run_folder)
    assert [step[-1]["state"] for step in steps[1:]] == ["complete", "failed", "complete",
                                                         "complete", "complete"]
    # the last step: a change of the parameters card makes the params file
    params = [message for message in steps[-1] if message["type"] == "params"][-1]
    assert (steps[-1][-1]["cause"], params["use"], params["exists"]) == ("param", "default", True)
    assert params["parameters"][0]["value"] == 14.0


def lines_of(craft_file, name):
    """The lines of the function `name` of `craft_file`: from its `def` to the line before the
    next `def` at the start of a line."""
    lines = craft_file.read_text().splitlines()
    first = next(k for k, line in enumerate(lines, 1) if line.startswith(f"def {name}("))
    end = next((k for k, line in enumerate(lines, 1) if k > first and line.startswith("def ")),
               len(lines) + 1)
    return range(first, end)


def test_the_record_minipoc_is_the_record_that_the_server_makes_now(tmp_path, run_folder):
    # the open of the reference boat with its two reference reads stopped while they wait
    # (their arrays are about 15 MB); the recorder fails when a stop comes too late
    [held] = _recorded("minipoc", tmp_path, run_folder)
    jobs = {header["name"]: header["state"] for header in held if header["type"] == "job"}
    assert jobs == {"mesh": "done", "reference minipoc_surfaces_and_points": "stopped",
                    "reference MINIPOC_2m_cut": "stopped", "sources": "done"}
    assert [header["error"]["kind"] for header in held if header["type"] == "reference"] == [
        "Stopped", "Stopped"]
    assert len([header for header in held if header["type"] == "part"]) == 9
    solve = [header for header in held if header["type"] == "solve"][-1]
    assert solve["mesh"]["state"] == "current"
    assert solve["tables"]["state"] == "no store"
    craft = next(header for header in held if header["type"] == "craft")
    assert craft["things"]["front_foil"]["line"] in lines_of(MINIPOC, "front_parts")
    assert craft["things"]["elevator_stbd"]["line"] in lines_of(MINIPOC, "aft_unit")
    assert len(craft["files"]) == 4
    assert len([header for header in held if header["type"] == "source"]) == 4


LIVE_SCRIPT = ROOT / "scripts" / "record_live_stream.py"
RECORD_TS = ROOT / "studio" / "web" / "src" / "lib" / "testing" / "record.ts"


def test_the_record_live_minipoc_is_the_tap_stream_of_the_server_tests_through_the_server_now():
    # the two forms of the record of a real tap stay in step: the page record is what the
    # server gives a page for the checked-in tap stream (`page` of the script), byte for byte
    recorder = _recorder(LIVE_SCRIPT)
    files = recorder.page_files(recorder.read_server())
    folder = recorder.PAGE_FORM
    again = "run scripts/record_live_stream.py page"
    assert {path.name for path in folder.iterdir()} == set(files), again
    for each, data in files.items():
        assert (folder / each).read_bytes() == data, f"live_minipoc/{each} differs: {again}"
    steps = json.loads(files[recorder.SESSION_FILE])
    messages = [message for step in steps for message in step]
    assert {message["t_s"] for message in messages} == {0.0}
    assert all(message["type"].startswith("live_") for message in messages)
    # each reply of the tap reached the page
    assert [(message["id"], message["action"]) for message in messages
            if message["type"] == "live_reply"] == [
        (1, "pause"), (2, "step"), (3, "resume"), (4, "reset")]
    assert [step[0]["state"] for step in steps[-2:]] == ["stale", "no tap"]
    # the names of the steps of record.ts are those of the script
    text = RECORD_TS.read_text()
    block = text[text.index("LIVE_MINIPOC_STEPS = ["):text.index("] as const;")]
    assert tuple(re.findall(r'"([^"]+)"', block)) == recorder.STEP_NAMES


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
