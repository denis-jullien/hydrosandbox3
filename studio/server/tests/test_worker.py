"""The worker process that owns the craft: start, limits, commands, events and the end."""

import multiprocessing
import os
import signal
import subprocess
import sys
import time
from multiprocessing.context import SpawnProcess
from pathlib import Path

import anyio
import pytest
from hydrosandbox_studio import worker as worker_module
from hydrosandbox_studio.testing import SMALL
from hydrosandbox_studio.worker import Worker, _main

pytestmark = pytest.mark.anyio

ENTRY = "hydrosandbox_studio.testing:serve_script"
LIMIT_S = 20.0
"""The longest wait for one event of a test."""


@pytest.fixture(scope="module")
def anyio_backend():
    return "asyncio"


async def next_event(worker, kind=None, limit_s=LIMIT_S):
    """The next event of the worker (of the kind `kind`; the others are dropped)."""
    with anyio.fail_after(limit_s):
        async for event in worker.events():
            if kind is None or event[0] == kind:
                return event
    raise AssertionError("the events of the worker ended")


async def next_message(worker, kind, limit_s=LIMIT_S):
    """The header of the next message of the type `kind` (the other events are dropped)."""
    with anyio.fail_after(limit_s):
        async for event, data in worker.events():
            if event == "message" and data[0]["type"] == kind:
                return data[0]
    raise AssertionError("the events of the worker ended")


def gone(pid):
    """True when no process has the id `pid`."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


@pytest.fixture(scope="module")
def shared():
    """One worker for the tests that do not end it."""
    made = Worker(SMALL, entry=ENTRY)
    pid = made.pid
    yield made
    made.close()
    assert gone(pid)


@pytest.fixture
def own():
    """A worker of one test, for a test that ends it. `own(...)` makes it."""
    made = []

    def make(craft_file=SMALL, **options):
        made.append(Worker(craft_file, **{"entry": ENTRY, **options}))
        return made[-1]

    yield make
    for each in made:
        each.close()


async def test_ready_gives_the_params_file_and_a_picture_comes_back_in_order(shared):
    kind, info = await next_event(shared, "ready")
    assert kind == "ready"
    assert info == {"params_file": str(SMALL.with_name("small.params.json"))}
    shared.picture(3, cause="echo", files=["hull.stl"], skip=["mesh"],
                   write={"name": "mass_kg", "value": 13.0, "set": None})
    _, (first, frames) = await next_event(shared)
    assert (first, frames) == ({"type": "picture", "picture": 3, "state": "loading",
                                "cause": "echo", "files": ["hull.stl"]}, [])
    _, (second, frames) = await next_event(shared)
    assert second == {"type": "echo", "picture": 3, "cause": "echo", "files": ["hull.stl"],
                      "write": [{"name": "mass_kg", "value": 13.0, "set": None}], "skip": ["mesh"],
                      "platform": None}
    assert frames == [b"one", b"two"]


async def test_the_process_has_its_limit_before_it_imports_the_core(shared):
    shared.picture(1, cause="limits")
    found = await next_message(shared, "limits")
    assert found["rlimit_as"] == [8 * 2**30, 8 * 2**30]
    assert found["early"] == []  # neither hydrosandbox, nor warp, nor numpy before the limit
    assert found["pid"] == shared.pid != os.getpid()


def test_the_server_side_imports_no_core_and_no_numpy():
    code = ("import sys, hydrosandbox_studio.app, hydrosandbox_studio.session, "
            "hydrosandbox_studio.watch, hydrosandbox_studio.protocol, "
            "hydrosandbox_studio.worker, hydrosandbox_studio.__main__, "
            "hydrosandbox_studio.maker, hydrosandbox_studio.testing, "
            "hydrosandbox_studio.registry, hydrosandbox_studio.device, "
            "hydrosandbox_studio.live; "
            "print(sorted(n for n in ('hydrosandbox', 'numpy', 'warp', 'rclpy', "
            "'hydrosandbox_studio.tap') if n in sys.modules))")
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           check=True, timeout=LIMIT_S)
    assert found.stdout.strip() == "[]"


async def test_a_load_over_the_memory_limit_ends_the_process_and_a_new_one_is_ready(own):
    worker = own(memory_limit_bytes=2 * 2**30)
    await next_event(worker, "ready")
    before = worker.pid
    worker.picture(1, cause="allocate", files=[str(4 * 2**30)])
    _, ended = await next_event(worker, "ended")
    assert ended["cause"] == "memory"
    assert "memory limit of 2 GB" in ended["message"] and "--memory-gb" in ended["message"]
    assert await next_event(worker) == ("ready", {"params_file": str(
        SMALL.with_name("small.params.json"))})
    assert worker.pid != before and gone(before)


async def test_a_load_over_its_time_limit_ends_the_process(own):
    worker = own(load_limit_s=1.0)
    await next_event(worker, "ready")
    start = time.monotonic()
    worker.picture(1, cause="loading")
    _, (loading, _) = await next_event(worker)
    assert loading["state"] == "loading"
    kind, ended = await next_event(worker)
    assert kind == "ended" and time.monotonic() - start < 3.0
    assert ended["cause"] == "load limit"
    assert "the craft file ran for more than 1 s" in ended["message"]
    assert "--load-limit-s" in ended["message"]
    assert (await next_event(worker))[0] == "ready"


async def test_a_process_that_kills_itself_gives_killed(own):
    worker = own()
    await next_event(worker, "ready")
    worker.picture(1, cause="kill")
    _, ended = await next_event(worker, "ended")
    assert ended["cause"] == "killed" and "SIGKILL" in ended["message"]
    assert "the log of the server (stderr) has the cause" in ended["message"]
    assert "change the craft file to load it again" in ended["message"]
    assert (await next_event(worker))[0] == "ready"


async def test_a_picture_that_a_dead_process_did_not_take_goes_to_the_next_process(own):
    # The second command waits in the pipe when the process dies: it is not lost. The picture
    # that the process took (its `loading` came) is not asked again.
    worker = own()
    await next_event(worker, "ready")
    worker.picture(1, cause="kill")
    worker.picture(2, cause="echo", files=["a.stl"])
    events = []
    with anyio.fail_after(LIMIT_S):
        async for event, data in worker.events():
            events.append((event, data[0]["type"], data[0].get("picture"))
                          if event == "message" else (event, data.get("cause")))
            if event == "message" and data[0]["type"] == "echo":
                break
    assert events == [("message", "picture", 1), ("ended", "killed"), ("ready", None),
                      ("message", "picture", 2), ("message", "echo", 2)]


async def test_the_pictures_that_a_dead_process_did_not_take_join_their_files_and_writes(own):
    # the last skip is right (the session sends each stopped name in each picture): a name of
    # an older command was released; a skip by number adds its name to the pictures that wait.
    # The writes of the params file are each kept, in their order.
    worker = own()
    await next_event(worker, "ready")
    worker.picture(1, cause="kill")
    first, second = {"name": "mass_kg", "value": 13.0, "set": None}, {"use": None}
    worker.picture(2, cause="echo", files=["a.stl"], skip=["reference a", "cut wing"],
                   write=first)
    worker.picture(3, cause="echo", files=["b.stl"], skip=["cut wing"], write=second)
    worker.skip(3001, "mesh")
    # the platform text goes into the pictures that wait too: the next process gets it
    worker.platform({"platform": "P"})
    echo = await next_message(worker, "echo")
    assert (echo["picture"], echo["files"], echo["skip"], echo["write"]) == (
        3, ["a.stl", "b.stl"], ["cut wing", "mesh"], [first, second])
    assert echo["platform"] == {"platform": "P"}


async def test_end_stops_the_process_and_its_temporary_file_goes(own, tmp_path):
    worker = own()
    await next_event(worker, "ready")
    worker.picture(1, cause="write", files=[str(tmp_path / "out")])
    with anyio.fail_after(LIMIT_S):
        while not list(tmp_path.iterdir()):  # the entry writes its temporary file
            await anyio.sleep(0.02)
    before = worker.pid
    worker.end("stopped")
    assert await next_event(worker) == ("ended", {
        "cause": "stopped", "message": "the worker process was ended: stopped"})
    assert list(tmp_path.iterdir()) == []  # no file, no temporary file
    assert (await next_event(worker))[0] == "ready" and gone(before)


async def test_a_process_that_ignores_sigterm_is_killed(own, monkeypatch):
    monkeypatch.setattr(worker_module, "STOP_S", 0.3)
    worker = own()
    await next_event(worker, "ready")
    worker.picture(1, cause="deaf")
    await next_message(worker, "deaf")
    before = worker.pid
    worker.end("stopped")
    assert (await next_event(worker))[1]["cause"] == "stopped"
    assert gone(before)


async def test_a_command_sent_while_the_process_ends_goes_to_the_next_process(own):
    worker = own()
    await next_event(worker, "ready")
    before = worker.pid
    worker.end("stopped")
    worker.picture(3, cause="echo")
    assert (await next_event(worker))[0] == "ended"
    assert (await next_event(worker))[0] == "ready"
    _, (message, _) = await next_event(worker)
    assert (message["picture"], message["state"]) == (3, "loading")
    assert worker.pid != before


def test_close_ends_the_process():
    worker = Worker(SMALL, entry=ENTRY)
    pid = worker.pid
    worker.close()
    assert pid is not None and gone(pid) and worker.pid is None


def test_a_worker_whose_parent_is_not_the_server_ends_at_once():
    # The server ended before the worker asked for the parent-death signal: the parent of the
    # worker is then another process, and the worker must not run as an orphan.
    context = multiprocessing.get_context("spawn")
    mine, theirs = context.Pipe()
    process = context.Process(target=_main, args=(ENTRY, theirs, str(SMALL), None, 8 * 2**30, 1),
                              daemon=True)
    process.start()
    theirs.close()
    try:
        process.join(LIMIT_S)
        assert process.exitcode == 0
        with pytest.raises(EOFError):  # it sent no `ready` and gives no answer
            mine.recv()
    finally:
        process.kill()
        mine.close()


async def test_a_picture_that_waits_during_a_load_limit_goes_to_the_next_process(own):
    # The person saves a fix while the endless load runs: the fix is not lost.
    worker = own(load_limit_s=1.0)
    await next_event(worker, "ready")
    worker.picture(1, cause="loading")
    await next_message(worker, "picture")
    worker.picture(2, cause="echo")
    kind, ended = await next_event(worker)
    assert (kind, ended["cause"]) == ("ended", "load limit")
    assert (await next_event(worker))[0] == "ready"
    assert (await next_message(worker, "echo"))["picture"] == 2


async def test_a_process_that_ends_before_ready_does_not_start_again(own):
    worker = own(entry="hydrosandbox_studio.testing:fail_script")
    kind, ended = await next_event(worker)
    assert kind == "ended" and ended["cause"] == "killed"
    assert "the worker process ended before it was ready (exit code 1)" in ended["message"]
    assert "the log of the server (stderr) has the cause" in ended["message"]
    assert "change the craft file to try again" in ended["message"]
    with anyio.move_on_after(1.0):
        async for event in worker.events():
            pytest.fail(f"an event with no command: {event}")
    assert worker.pid is None
    worker.picture(1, cause="echo")  # one command: one start
    assert worker.pid is not None
    assert (await next_event(worker))[0] == "ended"
    assert worker.pid is None


async def quiet(worker, seconds=1.0):
    """The events of the worker in `seconds` (none is expected)."""
    got = []
    with anyio.move_on_after(seconds):
        async for event in worker.events():
            got.append(event)
    return got


def refuse(self):
    raise OSError(24, "Too many open files")


async def test_an_end_while_the_next_start_fails_gives_one_ended_and_no_loop(own, monkeypatch):
    worker = own()
    await next_event(worker, "ready")
    monkeypatch.setattr(SpawnProcess, "start", refuse)
    worker.end("stopped")
    kind, ended = await next_event(worker)
    assert kind == "ended" and ended["cause"] == "stopped"
    assert "the next worker process could not start (Too many open files)" in ended["message"]
    assert "change the craft file to try again" in ended["message"]
    assert await quiet(worker) == [] and worker.pid is None
    monkeypatch.undo()
    worker.picture(1, cause="echo")  # the start works again: one command, one process
    assert worker.pid is not None
    assert (await next_event(worker))[0] == "ready"
    assert (await next_message(worker, "echo"))["picture"] == 1


async def test_a_kill_while_the_next_start_fails_says_each_thing_one_time(own, monkeypatch):
    worker = own()
    await next_event(worker, "ready")
    monkeypatch.setattr(SpawnProcess, "start", refuse)
    os.kill(worker.pid, signal.SIGKILL)
    kind, ended = await next_event(worker)
    assert (kind, ended["cause"]) == ("ended", "killed")
    message = ended["message"]
    assert "the next worker process could not start (Too many open files)" in message
    assert message.count("the log of the server") == 1, message
    assert message.count("change the craft file") == 1, message


async def test_a_first_start_that_fails_gives_one_ended(own, monkeypatch):
    monkeypatch.setattr(SpawnProcess, "start", refuse)
    worker = own()
    kind, ended = await next_event(worker)
    assert kind == "ended" and "could not start (Too many open files)" in ended["message"]
    assert "change the craft file to try again" in ended["message"]
    assert await quiet(worker) == [] and worker.pid is None


async def test_a_cancel_pending_when_the_end_starts_still_halts_and_gives_ended(own):
    worker = own()
    await next_event(worker, "ready")
    pid = worker.pid
    os.kill(pid, signal.SIGKILL)
    with anyio.CancelScope() as scope:
        scope.cancel()
        await worker._ended(None)
    assert gone(pid)  # halted and reaped, not only detached
    assert (await next_event(worker))[0] == "ended"


async def test_a_relative_craft_path_gives_an_absolute_params_file(own, monkeypatch):
    monkeypatch.chdir(SMALL.parent.parent)
    worker = own(SMALL.relative_to(SMALL.parent.parent))
    _, info = await next_event(worker, "ready")
    monkeypatch.chdir("/")
    assert info["params_file"] == str(SMALL.with_name("small.params.json"))


async def test_a_caller_that_stops_while_a_process_ends_gets_ended_and_ready_later(
        own, monkeypatch):
    monkeypatch.setattr(worker_module, "STOP_S", 0.5)
    worker = own()
    await next_event(worker, "ready")
    worker.picture(1, cause="deaf")
    await next_message(worker, "deaf")
    worker.end("stopped")
    got = []
    with anyio.move_on_after(0.2):  # the caller stops while the halt waits
        async for event in worker.events():
            got.append(event)
    while len(got) < 2:
        got.append(await next_event(worker))
    assert got[0] == ("ended", {"cause": "stopped",
                                "message": "the worker process was ended: stopped"})
    assert got[1][0] == "ready"


def ended_or_zombie(pid, limit_s=5.0):
    """True when the process `pid` is gone or only waits to be reaped, within `limit_s`."""
    end = time.monotonic() + limit_s
    while time.monotonic() < end:
        try:
            if Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z":
                return True
        except (FileNotFoundError, ProcessLookupError):
            return True
        time.sleep(0.05)
    return False


async def test_the_end_of_a_process_also_ends_the_children_that_it_started(own):
    worker = own()
    await next_event(worker, "ready")
    worker.picture(1, cause="child")
    child = (await next_message(worker, "child"))["pid"]
    worker.end("stopped")
    assert (await next_event(worker))[0] == "ended"
    assert ended_or_zombie(child)


async def test_a_large_message_does_not_stop_the_event_loop(own):
    worker = own()
    await next_event(worker, "ready")
    gaps = []

    async def tick():
        before = time.monotonic()
        while True:
            await anyio.sleep(0.01)
            now = time.monotonic()
            gaps.append(now - before)
            before = now

    async with anyio.create_task_group() as group:
        group.start_soon(tick)
        worker.picture(1, cause="slow")
        await next_message(worker, "slow")
        group.cancel_scope.cancel()
    assert max(gaps) < 0.2, max(gaps)


async def test_each_process_hears_that_the_store_folder_did_not_exist(own, tmp_path):
    worker = own(kept=tmp_path / "kept", kept_absent=True)
    await next_message(worker, "kept_absent")
    worker.end("stopped")
    await next_message(worker, "kept_absent")  # the next process hears it too
