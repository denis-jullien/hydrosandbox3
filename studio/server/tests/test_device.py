"""The short child process that reads the platform text of the engine warp."""

import json
import sys
import time

import anyio
import pytest
from hydrosandbox_studio import device

import hydrosandbox as hs
import hydrosandbox.sim.engines


def answer_of(capsys):
    """The one JSON line that `device.main` printed."""
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1, lines
    return json.loads(lines[0])


def test_main_prints_the_platform_text_or_why_there_is_no_device(monkeypatch, capsys):
    monkeypatch.setattr(hydrosandbox.sim.engines, "platform_of", lambda engine: "P")
    assert device.main() == 0
    assert answer_of(capsys) == {"platform": "P"}

    def no_device(engine):
        raise hs.NoDevice("m")

    monkeypatch.setattr(hydrosandbox.sim.engines, "platform_of", no_device)
    assert device.main() == 0
    assert answer_of(capsys) == {"no_device": "m"}


def test_the_real_child_gives_one_line_with_one_of_the_two_keys(tmp_path, monkeypatch):
    # the server can run in the folder of a craft file: no module of that folder runs; `read`
    # takes only a child that prints one line
    (tmp_path / "json.py").write_text("raise SystemExit(7)\n")
    monkeypatch.chdir(tmp_path)
    found = anyio.run(device.read)
    # the child starts Warp on the one GPU of the machine, which other programs share: when
    # they hold all of its memory, the start fails with words of the memory, and that is not a
    # fault of the studio
    if "failed" in found and "memory" in found["failed"].lower():
        pytest.skip(f"the GPU has no free device memory: {found['failed']}")
    assert len(found) == 1 and set(found) <= {"platform", "no_device"}, found
    assert isinstance(next(iter(found.values())), str)


def test_a_child_that_fails_or_passes_its_time_limit_gives_failed(monkeypatch):
    fault = "import sys; print('a fault', file=sys.stderr); sys.exit(3)"
    monkeypatch.setattr(device, "COMMAND", [sys.executable, "-c", fault])
    found = anyio.run(device.read)
    assert list(found) == ["failed"]
    assert "exit code 3" in found["failed"] and "a fault" in found["failed"]
    assert found["failed"].startswith("the platform of the GPU could not be read: ")
    assert found["failed"].endswith("; the kept results are not listed; start the server again "
                                    "to read it again")
    monkeypatch.setattr(device, "COMMAND", [sys.executable, "-c", "print('not JSON')"])
    found = anyio.run(device.read)
    assert list(found) == ["failed"] and "not JSON" in found["failed"]
    banner = "print('a banner'); print('{\"platform\": \"P\"}')"
    monkeypatch.setattr(device, "COMMAND", [sys.executable, "-c", banner])
    found = anyio.run(device.read)
    assert list(found) == ["failed"] and "a banner" in found["failed"]
    monkeypatch.setattr(device, "COMMAND", [sys.executable, "-c", "print('{\"other\": 1}')"])
    assert list(anyio.run(device.read)) == ["failed"]
    monkeypatch.setattr(device, "COMMAND", ["sleep", "5"])
    start = time.monotonic()
    found = anyio.run(device.read, 0.2)
    assert time.monotonic() - start < 2.0
    assert list(found) == ["failed"] and "0.2 s" in found["failed"]


@pytest.mark.parametrize("key", ["platform", "no_device"])
def test_the_line_of_the_child_is_one_object_with_one_text(key):
    assert device.answer_of(json.dumps({key: "t"}) + "\n") == {key: "t"}
    assert device.answer_of(json.dumps({key: 1}) + "\n") is None
    assert device.answer_of(json.dumps({key: "t", "other": "u"}) + "\n") is None
