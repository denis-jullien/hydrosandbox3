"""The worker process that owns the craft: start, limits, commands, events and the end."""

import multiprocessing
import os
import subprocess
import sys
import time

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

    def make(**options):
        made.append(Worker(SMALL, entry=ENTRY, **options))
        return made[-1]

    yield make
    for each in made:
        each.close()


async def test_ready_gives_the_params_file_and_a_picture_comes_back_in_order(shared):
    kind, info = await next_event(shared, "ready")
    assert kind == "ready"
    assert info == {"params_file": str(SMALL.with_name("small.params.json"))}
    shared.picture(3, cause="echo", files=["hull.stl"], skip=["mesh"])
    _, (first, frames) = await next_event(shared)
    assert (first, frames) == ({"type": "picture", "picture": 3, "state": "loading",
                                "cause": "echo", "files": ["hull.stl"]}, [])
    _, (second, frames) = await next_event(shared)
    assert second == {"type": "echo", "picture": 3, "cause": "echo", "files": ["hull.stl"],
                      "write": None, "skip": ["mesh"], "platform": None}
    assert frames == [b"one", b"two"]


async def test_the_process_has_its_limit_before_it_imports_the_core(shared):
    shared.picture(1, cause="limits")
    _, (found, _) = await next_event(shared, "message")
    assert found["rlimit_as"] == [8 * 2**30, 8 * 2**30]
    assert found["early"] == []  # neither hydrosandbox, nor warp, nor numpy before the limit
    assert found["pid"] == shared.pid != os.getpid()


def test_the_server_side_imports_no_core_and_no_numpy():
    code = ("import sys, hydrosandbox_studio.worker, hydrosandbox_studio.maker, "
            "hydrosandbox_studio.testing; "
            "print(sorted(n for n in ('hydrosandbox', 'numpy', 'warp') if n in sys.modules))")
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           check=True, timeout=LIMIT_S)
    assert found.stdout.strip() == "[]"


async def test_a_load_over_the_memory_limit_ends_the_process_and_a_new_one_is_ready(own):
    worker = own(memory_limit_bytes=2 * 2**30)
    await next_event(worker, "ready")
    before = worker.pid
    worker.picture(1, cause="allocate", files=[str(4 * 2**30)])
    _, ended = await next_event(worker)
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
    _, ended = await next_event(worker)
    assert ended["cause"] == "killed" and "SIGKILL" in ended["message"]
    assert (await next_event(worker))[0] == "ready"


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
    await next_event(worker, "message")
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
