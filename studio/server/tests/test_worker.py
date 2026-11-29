"""The worker process of the costly steps: one job at a time, a memory limit, stop and close."""

import multiprocessing
import os
import signal

import anyio
import pytest
from hydrosandbox_studio.worker import Worker, _serve

pytestmark = pytest.mark.anyio

STEPS = {name: f"hydrosandbox_studio.testing:{name}"
         for name in ("echo", "sleep_then", "write_slowly", "allocate", "fails", "limits")}
LIMIT_S = 60.0
"""The longest wait for one result of a test."""


async def next_result(worker):
    """The next result of the worker."""
    with anyio.fail_after(LIMIT_S):
        async for result in worker.results():
            return result
    raise AssertionError("the results of the worker ended")


async def next_result_of(worker, job):
    """The next result of the job `job`; the results of other jobs are dropped."""
    while True:
        result = await next_result(worker)
        if result[0] == job:
            return result


@pytest.fixture
async def worker():
    made = Worker(STEPS)
    yield made
    made.close()


async def test_a_job_gives_its_document(worker):
    job = worker.submit("echo", {"a": 1})
    assert await next_result(worker) == (job, "done", {"a": 1})


async def test_jobs_run_one_at_a_time_in_order(worker):
    first = worker.submit("sleep_then", {"seconds": 0.5, "then": {"n": 1}})
    second = worker.submit("sleep_then", {"seconds": 0.0, "then": {"n": 2}})
    assert worker.running == first
    one, two = await next_result(worker), await next_result(worker)
    assert (one[0], one[1], one[2]["then"]) == (first, "done", {"n": 1})
    assert (two[0], two[1], two[2]["then"]) == (second, "done", {"n": 2})
    assert two[2]["start"] >= one[2]["end"]  # the second job started after the first ended
    assert second == first + 1 and worker.running is None


async def test_a_stopped_job_leaves_nothing_and_the_next_job_runs(worker, tmp_path):
    job = worker.submit("write_slowly", {"file": str(tmp_path / "out")})
    with anyio.fail_after(LIMIT_S):
        while not list(tmp_path.iterdir()):  # the job writes its temporary file
            await anyio.sleep(0.02)
    worker.stop(job)
    assert await next_result(worker) == (job, "stopped", None)
    assert list(tmp_path.iterdir()) == []  # no file, no temporary file
    assert (await next_result_of(worker, worker.submit("echo", {})))[1] == "done"


async def test_stop_of_a_waiting_job_removes_it_from_the_queue(worker):
    first = worker.submit("sleep_then", {"seconds": 0.3, "then": {}})
    second = worker.submit("echo", {"b": 2})
    third = worker.submit("echo", {"c": 3})
    worker.stop(second)
    results = [await next_result(worker) for _ in range(3)]
    assert results[0] == (second, "stopped", None)
    assert [(r[0], r[1]) for r in results[1:]] == [(first, "done"), (third, "done")]


async def test_a_job_over_the_memory_limit_fails_and_the_worker_answers_after_it():
    worker = Worker(STEPS, memory_limit_bytes=2 * 2**30)
    try:
        worker.submit("limits", {})
        before = (await next_result(worker))[2]["pid"]
        worker.submit("allocate", {"bytes": 4 * 2**30})
        _, state, error = await next_result(worker)
        assert state == "failed" and "memory" in error["message"]
        assert error["message"] == ("the job passed its memory limit of 2 GB (the option "
                                    "--memory-gb of hs studio sets the limit)")
        _, state, after = await next_result_of(worker, worker.submit("limits", {}))
        assert state == "done" and after["pid"] != before  # a new process after the error
        with pytest.raises(ProcessLookupError):
            os.kill(before, 0)
    finally:
        worker.close()


async def test_an_error_of_the_core_comes_back_as_its_document(worker):
    job = worker.submit("fails", {"message": "a fault of a test", "data": {"field": "x"}})
    found = await next_result(worker)
    assert found == (job, "failed", {"kind": "InvalidDefinition", "message": "a fault of a test",
                                     "data": {"field": "x"}})


async def test_the_process_has_its_limit_before_it_imports_the_core(worker):
    worker.submit("limits", {})
    _, state, found = await next_result(worker)
    assert state == "done" and found["rlimit_as"] == [8 * 2**30, 8 * 2**30]
    assert found["early"] == []  # neither hydrosandbox nor warp before the limit
    assert found["pid"] != os.getpid()


async def test_a_process_killed_by_the_system_fails_its_job_and_a_new_process_answers(worker):
    worker.submit("limits", {})
    _, _, found = await next_result(worker)
    job = worker.submit("sleep_then", {"seconds": 30.0, "then": {}})
    await anyio.sleep(0.2)
    os.kill(found["pid"], signal.SIGKILL)  # the system ends the process
    number, state, error = await next_result(worker)
    assert (number, state) == (job, "failed")
    assert "ended with no answer" in error["message"] and "memory limit of 8 GB" in (
        error["message"]) and "--memory-gb" in error["message"]
    assert (await next_result_of(worker, worker.submit("echo", {})))[1] == "done"


async def test_close_ends_the_process():
    worker = Worker(STEPS)
    worker.submit("limits", {})
    _, _, found = await next_result(worker)
    worker.close()
    with pytest.raises(ProcessLookupError):
        os.kill(found["pid"], 0)


async def test_a_worker_whose_parent_is_not_the_server_ends_at_once():
    # The server ended before the worker asked for the parent-death signal: the parent of the
    # worker is then another process, and the worker must not run a job as an orphan.
    context = multiprocessing.get_context("spawn")
    mine, theirs = context.Pipe()
    process = context.Process(target=_serve, args=(theirs, STEPS, 8 * 2**30, 1), daemon=True)
    process.start()
    theirs.close()
    try:
        process.join(LIMIT_S)
        assert process.exitcode == 0
        with pytest.raises(EOFError):  # it read no job and gives no answer
            mine.recv()
    finally:
        process.kill()
        mine.close()
