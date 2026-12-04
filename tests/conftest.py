"""The fixture of the GPU tests (marker `gpu`): the CUDA device of Warp. With no CUDA device the
tests that take it fail with `hs.NoDevice`; they do not skip (design 19.27, decision 13).

The store of the reference results (`tests/oracle.py`, design 19.30). `--oracle stored` (the
default) keeps the marches of the fp64 reference in the cache directory of pytest;
`--oracle live` (`pixi run test-validation`) computes each of them in the session and reads no
file; `--oracle check` (`pixi run test-oracle`) computes each of them and compares it with its
file. `oracle` is the first import: its stamp is made before the package is loaded.

The thread count of OpenBLAS (the BLAS of NumPy) changes the last bits of the fp64 reference.
Each test process, and each process that a test starts, uses `TEST_BLAS_THREADS` (1): a run on
one process and a run on parallel workers (pytest-xdist) give the same bits. The tests with the
mark `record_blas_threads` compare bits with values recorded at the default count of OpenBLAS
on the machine of the record (`RECORD_BLAS_THREADS`, 24); they run at that count. Measured
(2026-12-04): the fast baseline fails at 1, 2 and 4 threads (8 of 90 tests) and passes at 24; a
reference trim takes 170 to 181 s at 1, 2, 4 and 24 threads."""

import os  # isort: skip

TEST_BLAS_THREADS = 1
"""The OpenBLAS thread count of the tests."""

# Before NumPy is loaded: OpenBLAS reads this when it starts. The processes that the tests start
# get it too.
os.environ["OPENBLAS_NUM_THREADS"] = str(TEST_BLAS_THREADS)

import oracle  # isort: skip

from typing import Any, cast

import pytest
from _pytest.nodeid import NodeId

from hydrosandbox.solver.device import runtime

RECORD_BLAS_THREADS = 24
"""The OpenBLAS thread count of the stored bits: the baseline (`tests/baseline/typed_crafts.json`)
and `PINNED_MARCH` (`tests/solver/test_section_drag.py`) were made at the default count of
OpenBLAS (one thread for each of the 24 logical CPUs of the machine of the record)."""

oracle.set_blas_threads(TEST_BLAS_THREADS)  # also when NumPy was loaded before this file


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--oracle", choices=("stored", "live", "check"), default="stored",
                     help="the reference results of the tests: read from the store when their "
                          "key holds (stored), computed in each session with no file (live), "
                          "or computed and compared with the store (check)")


def pytest_configure(config: pytest.Config) -> None:
    cache = getattr(config, "cache", None)  # None with `-p no:cacheprovider`
    directory = None if cache is None else cache.mkdir("hs-oracle")
    oracle.use(directory, cast("oracle.Mode", config.getoption("--oracle")))


def pytest_report_header(config: pytest.Config) -> str:
    directory = oracle.directory()
    mode = config.getoption("--oracle")
    if directory is None:
        return "reference results: computed in this session, no store"
    return f"reference results: {mode}, {directory}"


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None) -> Any:
    """A test with the mark `record_blas_threads` runs at `RECORD_BLAS_THREADS`: its setup (also
    of a module or session fixture that it makes), its call and its teardown."""
    if item.get_closest_marker("record_blas_threads") is None:
        return (yield)
    oracle.set_blas_threads(RECORD_BLAS_THREADS)
    try:
        return (yield)
    finally:
        oracle.set_blas_threads(TEST_BLAS_THREADS)


FIRST_MARKS = (("reference_slow",), ("validation_slow", "cad_slow"))
"""The order of the tests on parallel workers: the marks of the longest tests first."""


def _rank(item: pytest.Item) -> int:
    for rank, names in enumerate(FIRST_MARKS):
        if any(item.get_closest_marker(name) for name in names):
            return rank
    return len(FIRST_MARKS)


def _groups(item: pytest.Item) -> str:
    """The name of the group of `item` (mark `xdist_group`); empty when it has none."""
    return "_".join(sorted({str(mark.args[0] if mark.args else mark.kwargs.get("name", "default"))
                            for mark in item.iter_markers("xdist_group")}))


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """On a worker of pytest-xdist: the long tests first (`FIRST_MARKS`), then the groups.

    The groups of pytest-xdist (mark `xdist_group`, `--dist loadgroup`) on pytest 9.
    pytest-xdist 3.8.0 (the last release) gives a worker test the node id `<id>@<group>` by
    `item._nodeid`, but pytest 9 reads the node id from `item._id`: with no change no test is in
    a group (measured: two tests of one group ran on two workers). This sets `item._id` to the
    node id that pytest-xdist means. Only on a worker with `--dist loadgroup`."""
    if hasattr(config, "workerinput"):
        # A worker takes new tests when it has 2 or fewer left (pytest-xdist, loadscope), so two
        # long tests next to each other in the collection can wait on one worker (measured: the
        # CAD tier on 8 workers took 696 s for 2157 s of tests and a longest test of 225 s).
        # Long tests first: a stable sort by `FIRST_MARKS`; the order of the rest is kept. The
        # tests of one group keep their order: all take the rank of the group.
        ranks: dict[str, int] = {}
        for item in items:
            group = _groups(item)
            if group:
                ranks[group] = min(ranks.get(group, len(FIRST_MARKS)), _rank(item))
        items.sort(key=lambda item: ranks[group] if (group := _groups(item)) else _rank(item))
    if not getattr(config.option, "loadgroup", False):
        return
    for item in items:
        group = _groups(item)
        if group and not item.nodeid.endswith("@" + group):
            # The parameters go into the last name: the id ends with "@<group>" after the "]".
            # (The main process parses the text again; its junit name of a test with parameters
            # gets one more "]" at the end.)
            old = item._id
            last = old.names[-1] if old.params is None else f"{old.names[-1]}[{old.params}]"
            item._id = NodeId(path=old.path, names=(*old.names[:-1], f"{last}@{group}"))


def pytest_sessionfinish(session: pytest.Session) -> None:
    """A worker of pytest-xdist sends its counts of the store to the main process."""
    output = getattr(session.config, "workeroutput", None)
    if output is not None:
        output["oracle_counts"] = dict(oracle.counts)


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node: Any, error: object) -> None:
    """The main process of pytest-xdist adds the counts of the store of a worker that stops."""
    for name, count in getattr(node, "workeroutput", {}).get("oracle_counts", {}).items():
        oracle.counts[name] += count


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    said = ", ".join(f"{count} {name}" for name, count in oracle.counts.items() if count)
    if said:
        terminalreporter.write_line(f"reference results: {said}")


@pytest.fixture(scope="session")
def gpu() -> Any:
    """The device `"cuda:0"` of Warp (`runtime.start(None)`)."""
    return runtime.start(None)
