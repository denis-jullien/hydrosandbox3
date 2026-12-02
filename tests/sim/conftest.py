"""The craft, their trims and their Jacobians of the GPU tests of `sim/`, made one time for the
whole session: `linearize` takes 9 s on the boat and 28 s on the MiniPOC. A test file that
changes a craft makes its own (as `test_advance.py` does). `propelled` is the propelled boat of
`tests/trim_craft.py` with the tripped tables (design 19.36)."""

import pytest
from trim_craft import Linear, Solved, TrimSetup, boat_craft, minipoc_craft, propelled_boat_craft
from trim_craft import linearize as _linearize
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.sim import linear


@pytest.fixture(scope="session")
def boat() -> TrimSetup:
    return boat_craft()


@pytest.fixture(scope="session")
def minipoc() -> TrimSetup:
    return minipoc_craft()


@pytest.fixture(scope="session")
def boat_solved(boat: TrimSetup) -> Solved:
    return _solve(boat)


@pytest.fixture(scope="session")
def minipoc_solved(minipoc: TrimSetup) -> Solved:
    return _solve(minipoc)


@pytest.fixture(scope="session")
def boat_linear(boat: TrimSetup, boat_solved: Solved) -> Linear:
    return _linearize(boat, boat_solved)


@pytest.fixture(scope="session")
def minipoc_linear(minipoc: TrimSetup, minipoc_solved: Solved) -> Linear:
    return _linearize(minipoc, minipoc_solved)


@pytest.fixture(scope="session")
def boat_model(boat_linear: Linear) -> hs.LinearModel:
    return linear.linear_model(boat_linear.solved.trim, boat_linear.jac)


@pytest.fixture(scope="session")
def minipoc_model(minipoc_linear: Linear) -> hs.LinearModel:
    return linear.linear_model(minipoc_linear.solved.trim, minipoc_linear.jac)


@pytest.fixture(scope="session")
def propelled() -> TrimSetup:
    return propelled_boat_craft()


@pytest.fixture(scope="session")
def propelled_solved(propelled: TrimSetup) -> Solved:
    return _solve(propelled)


@pytest.fixture(scope="session")
def propelled_linear(propelled: TrimSetup, propelled_solved: Solved) -> Linear:
    return _linearize(propelled, propelled_solved)


@pytest.fixture(scope="session")
def propelled_model(propelled_linear: Linear) -> hs.LinearModel:
    return linear.linear_model(propelled_linear.solved.trim, propelled_linear.jac)
