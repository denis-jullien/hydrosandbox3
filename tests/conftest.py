"""The fixture of the GPU tests (marker `gpu`): the CUDA device of Warp. With no CUDA device the
tests that take it fail with `hs.NoDevice`; they do not skip (design 19.27, decision 13).

The store of the reference results (`tests/oracle.py`, design 19.30). `--oracle stored` (the
default) keeps the marches of the fp64 reference in the cache directory of pytest;
`--oracle live` (`pixi run test-validation`) computes each of them in the session and reads no
file; `--oracle check` (`pixi run test-oracle`) computes each of them and compares it with its
file. `oracle` is the first import: its stamp is made before the package is loaded."""

import oracle  # isort: skip

from typing import Any, cast

import pytest

from hydrosandbox.solver.device import runtime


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


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    said = ", ".join(f"{count} {name}" for name, count in oracle.counts.items() if count)
    if said:
        terminalreporter.write_line(f"reference results: {said}")


@pytest.fixture(scope="session")
def gpu() -> Any:
    """The device `"cuda:0"` of Warp (`runtime.start(None)`)."""
    return runtime.start(None)
