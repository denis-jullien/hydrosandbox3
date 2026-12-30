"""The fixture of the GPU tests (marker `gpu`): the CUDA device of Warp. With no CUDA device the
tests that take it fail with `hs.NoDevice`; they do not skip (design 19.27, decision 13).

The store of the reference results (`tests/oracle.py`, design 19.30). `--oracle stored` (the
default) keeps the marches of the fp64 reference in the cache directory of pytest;
`--oracle live` (`pixi run test-reference`) computes each of them in the session and reads no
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

# The default folder of the kept results of `hs` (decision A2): one temporary folder for the
# session, so that no test writes into the cache of the user, and an exported value does not reach
# the tests. The controller (or a run with no xdist) makes it; a worker of pytest-xdist inherits
# it. Not under `tmp_path`. Never set XDG_CACHE_HOME: Warp keeps its kernels there.
import shutil  # isort: skip
import tempfile  # isort: skip

from pathlib import Path  # isort: skip

REPO_ROOT = Path(__file__).resolve().parents[1]

KEPT_FOLDER = None
"""The folder of the kept results of this session, made by this process (None in a worker)."""

if "PYTEST_XDIST_WORKER" not in os.environ:
    KEPT_FOLDER = tempfile.mkdtemp(prefix="hs-test-kept-")
    os.environ["HYDROSANDBOX_KEPT"] = KEPT_FOLDER


def pytest_sessionstart(session):
    """Stop the session when git does not track a params file in a guarded folder (C1, R6).
    On a worker of pytest-xdist this runs too: the stop is the same."""
    stop_on_params_files(REPO_ROOT)


def pytest_unconfigure(config):
    """Remove the folder of the kept results at the end of the session."""
    if KEPT_FOLDER is not None:
        shutil.rmtree(KEPT_FOLDER, ignore_errors=True)


import oracle  # isort: skip
import wave_fixture  # isort: skip
from params_guard import stop_on_params_files  # isort: skip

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
    # Plan ruling P3: the coarse wave table is the default table before any fixture of any scope
    # is made (a module or session fixture that builds a solve reads `wave_table.DEFAULT_FILE`).
    # A test that changes it with `monkeypatch` gets it back after the test.
    wave_fixture.use_coarse_table()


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
    from hydrosandbox.solver.bodies import body_of

    # The last bits of a solved pod depend on the thread count, and `body_of` keeps it.
    body_of.cache_clear()
    oracle.set_blas_threads(RECORD_BLAS_THREADS)
    try:
        return (yield)
    finally:
        oracle.set_blas_threads(TEST_BLAS_THREADS)
        body_of.cache_clear()


FIRST_MARKS = (("validation_slow", "cad_slow"),)
"""The order of the tests on parallel workers: the marks of the longest tests first. Then the
groups, then the other tests (`_rank`). pytest-xdist sends the work units in this order only
with `--no-loadscope-reorder` (`test-all`, `test-reference`):
- `test` has no test with a mark of `FIRST_MARKS` and no `--no-loadscope-reorder`: the groups
  go first, then the short tests. pytest-xdist sorts the units by their count of tests, so the
  groups also go first, in another order; the short tests keep this order.
- `test-all` has no test with `reference_slow`: first the tests with `validation_slow` or
  `cad_slow`, then the groups, then the short tests.
- `test-reference` has only tests with `reference_slow`. The 24-thread trim of the baseline
  (`_record_trim`, 168 s) and the long marches, which also have `validation_slow` or `cad_slow`
  (the terms flight 222 s, the harsh runs, the live march of item 14, the group trim-engines
  406 s, the twin of the two engines in a flight in a sea about 358 s in each run: the tier
  runs with `--oracle live`, so it computes the reference trim and flight each time), have the
  first rank; they go out in the order of the collection, so trim-engines, the last of them,
  starts after the first round and bounds the wall. The tests with only `reference_slow` (8 s
  or less each, `tests/solver` and `tests/sim`) are last: they are the short tests that
  `_short_after_first` moves. A simulation of the dispatch at 4 workers (the times of one
  process, the measured gain of the reference engine) gives about 625 s (step 4 of the test
  diet, 2026-12-04, before the twin in a sea; the wall with the twin is not measured)."""

SHARED_SESSION_HOMES = ("tests/sim",)
"""The folders of conftest files with costly session fixtures: `tests/sim/conftest.py` builds,
trims and linearizes a craft on Warp (87 to 337 s on each of 12 workers, step 1 of the test diet,
2026-12-04). The fixtures of one craft are one chain: the name before the first "_" (`boat`,
`boat_solved`, `boat_linear`, `boat_model`)."""

SHARED_MODULES = (
    "tests/project/test_sensitivity.py",
    "tests/sim/test_actuators.py",
    "tests/sim/test_advance.py",
    "tests/sim/test_advance_force_balance.py",
    "tests/sim/test_shared_actuator.py",
    "tests/sim/test_state.py",
    "tests/sim/test_trim.py",
    "tests/sim/test_trim_force_x.py",
)
"""The test modules with costly module fixtures: each fixture took 5 s or more to make on each
worker that ran a test of the module (step 1, `-n 12`)."""

_GROUP = pytest.StashKey[str]()


def _record_trim(item: pytest.Item) -> bool:
    """A reference trim at 24 OpenBLAS threads: the flight of the reference boat in the baseline
    (`tests/baseline/test_typed_crafts.py`, 168 s on one process). It has only `reference_slow`,
    but it is long: `_rank` puts it first, not with the short tests."""
    return bool(item.get_closest_marker("record_blas_threads")
                and item.get_closest_marker("reference_slow"))


def _rank(item: pytest.Item) -> int:
    if _record_trim(item):
        return 0
    for rank, names in enumerate(FIRST_MARKS):
        if any(item.get_closest_marker(name) for name in names):
            return rank
    return len(FIRST_MARKS) + 1


def _marked_groups(item: pytest.Item) -> set[str]:
    """The names of the marks `xdist_group` of `item`."""
    return {str(mark.args[0] if mark.args else mark.kwargs.get("name", "default"))
            for mark in item.iter_markers("xdist_group")}


def _shared_setup(item: pytest.Item) -> set[str]:
    """The costly fixtures that `item` uses (`SHARED_SESSION_HOMES`, `SHARED_MODULES`): the chain
    of a session fixture, the module of a module fixture. A fixture is found by its definition,
    not by its name (a module can have its own `boat`). A parameter value that is the name of a
    fixture counts too: some tests get a fixture by `request.getfixturevalue(name)`."""
    if not isinstance(item, pytest.Function):
        return set()
    info = item._fixtureinfo
    names = set(info.name2fixturedefs)
    callspec = getattr(item, "callspec", None)
    if callspec is not None:
        names |= {value for value in callspec.params.values() if isinstance(value, str)}
    manager = item.session._fixturemanager  # pyright: ignore[reportPrivateUsage]
    found: set[str] = set()
    for name in names:
        definitions = info.name2fixturedefs.get(name) or manager.getfixturedefs(name, item)
        if not definitions:
            continue
        definition = definitions[-1]
        if definition.scope == "session" and definition.baseid in SHARED_SESSION_HOMES:
            found.add(f"{definition.baseid}:{name.split('_')[0]}")
        elif definition.scope == "module" and definition.baseid in SHARED_MODULES:
            found.add(definition.baseid)
    return found


def _set_groups(items: list[pytest.Item]) -> None:
    """The worker group of each item (`item.stash[_GROUP]`, empty for none): one name for the
    tests that share a mark `xdist_group` or a costly fixture (`_shared_setup`), joined over all
    the links. So each costly fixture is made on one
    worker. A rule of fixtures, not of test names: a new test that uses the fixture joins."""
    parent: dict[str, str] = {}

    def root(name: str) -> str:
        while parent.setdefault(name, name) != name:
            name = parent[name]
        return name

    links: list[list[str]] = []
    for item in items:
        own = sorted(_marked_groups(item)) + sorted(_shared_setup(item))
        links.append(own)
        for name in own[1:]:
            parent[root(name)] = root(own[0])
        for name in own:
            root(name)
    members: dict[str, set[str]] = {}
    for name in parent:
        members.setdefault(root(name), set()).add(name)
    names = {top: "+".join(sorted(name.removeprefix("tests/").removesuffix(".py")
                                  .replace("/", ".").replace(":", ".")
                                  for name in group))
             for top, group in members.items()}
    for item, own in zip(items, links, strict=True):
        item.stash[_GROUP] = names[root(own[0])] if own else ""


def _short_after_first(items: list[pytest.Item], workers: int) -> None:
    """Move the last `workers` tests with no group and no slow mark (short tests) to the place
    after the first `workers` work units.

    pytest-xdist (loadscope) gives each worker one unit, then a second one, and later one more
    each time the worker has 2 or fewer tests left: the unit after the running test is already
    on that worker, and it waits for the running test. So the unit after a long test of the
    first round is a short one, and the next long units go to the first free workers (a
    simulation of the dispatch with the times of one process, x2.5: 1855 s against 2306 s for
    the rank order alone, with 1854 s for the longest test; step 2 of the test diet). Measured
    (the whole suite in one pool, 12 workers, 2026-12-04): 2153 s, bounded by the longest test
    (2148 s), which started in the first round with one short test behind it. In
    `pixi run test-reference` the short tests are those with only `reference_slow`."""
    units: dict[str, list[pytest.Item]] = {}
    for item in items:
        units.setdefault(item.stash[_GROUP] or item.nodeid, []).append(item)
    short = [unit for unit in units.values() if len(unit) == 1 and not unit[0].stash[_GROUP]
             and _rank(unit[0]) > len(FIRST_MARKS)][-workers:] if workers else []
    moved = {id(unit[0]) for unit in short}
    rest = [unit for unit in units.values() if id(unit[0]) not in moved]
    items[:] = [item for unit in (*rest[:workers], *short, *rest[workers:]) for item in unit]


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """On a worker of pytest-xdist: the groups (`_set_groups`), the long tests first
    (`FIRST_MARKS`), and the group in the node id.

    pytest-xdist 3.8.0 (the last release) gives a worker test the node id `<id>@<group>` by
    `item._nodeid`, but pytest 9 reads the node id from `item._id`: with no change no test is in
    a group (measured: two tests of one group ran on two workers). This sets `item._id` to the
    node id that pytest-xdist means, from `_set_groups`, and stops the run when the node id does
    not end with `@<group>` (a new pytest or pytest-xdist): the groups must not fail with no
    sign. Only on a worker with `--dist loadgroup`."""
    if not hasattr(config, "workerinput"):
        return
    _set_groups(items)
    # A worker takes new tests when it has 2 or fewer left (pytest-xdist, loadscope), so two
    # long tests next to each other in the collection can wait on one worker (measured: the CAD
    # tier on 8 workers took 696 s for 2157 s of tests and a longest test of 225 s). Long tests
    # first: a stable sort by `FIRST_MARKS`, then the groups, then the rest in their order. The
    # tests of one group all take the lowest rank of the group. The order of the work units is
    # this order only with `--no-loadscope-reorder` (else pytest-xdist puts the units with more
    # tests first).
    ranks: dict[str, int] = {}
    for item in items:
        if group := item.stash[_GROUP]:
            ranks[group] = min(ranks.get(group, len(FIRST_MARKS)), _rank(item))
    items.sort(key=lambda item: ranks[group] if (group := item.stash[_GROUP]) else _rank(item))
    _short_after_first(items, int(config.workerinput.get("workercount", 0)))  # pyright: ignore[reportAttributeAccessIssue]
    # A RuntimeError, not a pytest.UsageError: the main process of pytest-xdist shows the text of
    # an error of a worker only for an internal error (measured with a break made on purpose: a
    # UsageError gave "no tests ran" and exit code 3 with no text).
    loadgroup = getattr(config.option, "loadgroup", None)  # set by pytest-xdist on a worker
    if loadgroup is None:
        raise RuntimeError("tests/conftest.py: pytest-xdist gave no option `loadgroup` to the "
                                "worker: the worker groups cannot be set (a new pytest-xdist?)")
    if not loadgroup:
        return
    for item in items:
        group = item.stash[_GROUP]
        if not group:
            continue
        # The parameters go into the last name: the id ends with "@<group>" after the "]". (The
        # main process parses the text again; its junit name of a test with parameters gets one
        # more "]" at the end.)
        old = item._id
        last = old.names[-1] if old.params is None else f"{old.names[-1]}[{old.params}]"
        item._id = NodeId(path=old.path, names=(*old.names[:-1], f"{last}@{group}"))
        if not item.nodeid.endswith("@" + group):
            raise RuntimeError(
                f"tests/conftest.py: the node id {item.nodeid!r} does not end with '@{group}': "
                f"the worker groups of pytest-xdist have no effect (a new pytest or pytest-xdist?)")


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
