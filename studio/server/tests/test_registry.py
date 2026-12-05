"""The registry of the studio servers that run: the run folder, the entries and the lock of a
start."""

import fcntl
import hashlib
import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from hydrosandbox_studio import registry
from hydrosandbox_studio.registry import RUN_VARIABLE, Entry


@pytest.fixture
def craft(tmp_path):
    """A craft file (the registry does not read it)."""
    path = tmp_path / "boat" / "craft.py"
    path.parent.mkdir()
    path.write_text("def craft(p):\n    pass\n")
    return path


def listening():
    """A socket of the test that listens on a free port of 127.0.0.1."""
    found = socket.socket()
    found.bind(("127.0.0.1", 0))
    found.listen()
    return found


def entry_file(name, craft_file, port, pid):
    """Write an entry of another server by hand; give its path."""
    path = registry.folder() / name
    path.write_text(json.dumps({"craft": str(craft_file), "port": port, "pid": pid}))
    return path


def ended_pid():
    """The process id of a child that ended and was reaped."""
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(timeout=10.0)
    return child.pid


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_the_run_folder_is_the_variable_else_the_runtime_folder_else_a_temporary_one(
        tmp_path, monkeypatch, craft):
    named = tmp_path / "named" / "run"
    monkeypatch.setenv(RUN_VARIABLE, str(named))
    assert registry.folder() == named and mode(named) == 0o700
    digest = hashlib.sha256(str(craft.resolve()).encode()).hexdigest()[:12]
    assert registry.log_path(craft) == named / f"studio-{digest}.log"
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    monkeypatch.delenv(RUN_VARIABLE)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    assert registry.folder() == runtime / "hydrosandbox"
    assert mode(runtime / "hydrosandbox") == 0o700
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.delenv("XDG_RUNTIME_DIR")
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))
    assert registry.folder() == temporary / f"hydrosandbox-{os.getuid()}"
    assert mode(temporary / f"hydrosandbox-{os.getuid()}") == 0o700


def test_an_entry_is_found_while_its_port_listens(craft):
    with listening() as server:
        port = server.getsockname()[1]
        path = registry.write(craft, port)
        assert path == registry.folder() / f"studio-{os.getpid()}.json"
        assert json.loads(path.read_text()) == {"craft": str(craft.resolve()), "port": port,
                                                "pid": os.getpid()}
        assert [each.name for each in registry.folder().iterdir()] == [path.name]
        found = registry.find(craft.parent / ".." / "boat" / "craft.py")  # not resolved
        assert found == Entry(craft.resolve(), port, os.getpid(), path)
        registry.remove(path)
        assert not path.exists()
        registry.remove(path)  # a path that is gone raises nothing
        assert registry.find(craft) is None


def test_a_stale_entry_gives_none_and_its_file_goes(craft):
    # a server that was killed, and a pid that is alive but has no server on the port
    shut = socket.socket()
    shut.bind(("127.0.0.1", 0))  # bound and not listening: a connect is refused
    with listening() as server, shut:
        killed = entry_file("studio-1.json", craft, server.getsockname()[1], ended_pid())
        assert registry.find(craft) is None
        assert not killed.exists()
        no_server = entry_file("studio-2.json", craft, shut.getsockname()[1], os.getpid())
        assert registry.find(craft) is None
        assert not no_server.exists()
        # a file that is not an entry is ignored and stays
        text = registry.folder() / "studio-3.json"
        text.write_text("not json")
        bad = entry_file("studio-4.json", craft, server.getsockname()[1], 0)
        assert registry.find(craft) is None
        assert text.exists() and bad.exists()


def test_of_two_live_entries_of_one_craft_file_the_newer_wins(craft, tmp_path):
    other = tmp_path / "other.py"
    other.write_text("")
    with listening() as one, listening() as two, listening() as three:
        mine = registry.write(craft, one.getsockname()[1])
        parent = entry_file("studio-5.json", craft, two.getsockname()[1], os.getppid())
        another = entry_file("studio-6.json", other.resolve(), three.getsockname()[1],
                             os.getppid())
        now = time.time()
        os.utime(mine, (now - 20, now - 20))
        os.utime(parent, (now - 10, now - 10))
        assert registry.find(craft) == Entry(craft.resolve(), two.getsockname()[1],
                                             os.getppid(), parent)
        os.utime(mine, (now, now))
        assert registry.find(craft) == Entry(craft.resolve(), one.getsockname()[1],
                                             os.getpid(), mine)
        # an entry of another craft file is not given, also when it is the newest
        os.utime(another, (now + 10, now + 10))
        assert registry.find(craft).path == mine  # type: ignore[union-attr]
        assert registry.find(other).path == another  # type: ignore[union-attr]


def test_the_lock_of_a_start_holds_one_process_at_a_time():
    with registry.lock():
        second = os.open(registry.folder() / "start.lock", os.O_RDWR)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(second, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(second)
    second = os.open(registry.folder() / "start.lock", os.O_RDWR)
    try:
        fcntl.flock(second, fcntl.LOCK_EX | fcntl.LOCK_NB)  # free after the block
    finally:
        os.close(second)


def test_the_lock_of_a_start_has_a_time_limit():
    with registry.lock():
        start = time.monotonic()
        with pytest.raises(TimeoutError) as late, registry.lock(limit_s=0.1):
            pass
        assert 0.1 <= time.monotonic() - start < 1.0
    words = str(late.value)
    assert str(registry.folder() / "start.lock") in words and "hs lsp" in words
    assert "delete" not in words  # a new file while a holder runs would give two starts
    assert registry.LOCK_WAIT_S > 20.0  # longer than a find and a start of a language server


def zombie():
    """A child that ended and is not reaped yet (a zombie), and its process."""
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    end = time.monotonic() + 10.0
    while time.monotonic() < end:
        state = Path(f"/proc/{child.pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        if state == "Z":
            return child
        time.sleep(0.01)
    raise AssertionError("the child did not end")


def test_an_entry_whose_pid_is_not_a_server_of_the_user_is_stale(craft):
    # a pid that is too large, a process of another user (init), and a zombie: each with a
    # port that listens
    child = zombie()
    try:
        with listening() as server:
            port = server.getsockname()[1]
            files = [entry_file(f"studio-{n}.json", craft, port, pid)
                     for n, pid in ((1, 2**40), (2, 1), (3, child.pid))]
            assert registry.find(craft) is None
            assert [path.exists() for path in files] == [False, False, False]
    finally:
        child.wait(timeout=10.0)


def test_a_temporary_run_folder_of_another_mode_is_refused(tmp_path, monkeypatch):
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.delenv(RUN_VARIABLE)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))
    found = temporary / f"hydrosandbox-{os.getuid()}"
    found.mkdir(mode=0o755)
    found.chmod(0o755)
    with pytest.raises(PermissionError) as refused:
        registry.folder()
    words = str(refused.value)
    assert str(found) in words and "755" in words and RUN_VARIABLE in words
    found.rmdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(mode=0o700)
    found.symlink_to(elsewhere)  # a link is refused too
    with pytest.raises(PermissionError):
        registry.folder()
    found.unlink()
    assert registry.folder() == found and mode(found) == 0o700  # made new: right
