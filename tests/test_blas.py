"""The thread limit of the BLAS of NumPy (`hydrosandbox._blas`)."""

import numpy as np
import pytest
from threadpoolctl import ThreadpoolController, threadpool_limits

from hydrosandbox._blas import blas_on_one_thread
from hydrosandbox.sim.simulator import Simulator
from hydrosandbox.solver.bodies import body_of
from hydrosandbox.solver.device.solve import finite_inverse


def _threads() -> set[int]:
    """The thread count of the BLAS of NumPy. SciPy can bring one of its own (`scipy.libs`): the
    code under test does not use it."""
    return {one["num_threads"] for one in ThreadpoolController().select(user_api="blas").info()
            if "scipy" not in one["filepath"]}


def test_a_limited_function_has_one_thread_and_gives_the_count_back() -> None:
    @blas_on_one_thread
    def count(fail: bool) -> set[int]:
        if fail:
            raise ValueError("stop")
        return _threads()

    with threadpool_limits(limits=3, user_api="blas"):
        assert _threads() == {3}
        assert count(False) == {1}
        assert _threads() == {3}
        with pytest.raises(ValueError, match="stop"):
            count(True)
        assert _threads() == {3}


def test_the_dense_work_of_the_host_is_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    """The build of a simulator and the inverse of a captive case."""
    seen: list[set[int]] = []
    raw = np.linalg.inv
    monkeypatch.setattr(np.linalg, "inv", lambda matrix: (seen.append(_threads()), raw(matrix))[1])
    with threadpool_limits(limits=3, user_api="blas"):
        assert finite_inverse(np.diag([2.0, 4.0])) is not None
    assert seen == [{1}]
    assert hasattr(Simulator.__init__, "__wrapped__")


def test_the_kept_pod_does_not_depend_on_the_threads_of_the_first_caller() -> None:
    stations = ((0.0, 0.0), (0.2, 0.05), (0.6, 0.06), (1.0, 0.0))
    made = []
    for threads in (1, 12):
        body_of.cache_clear()
        with threadpool_limits(limits=threads, user_api="blas"):
            body = body_of(stations)
        made.append((body._inverse, body.strength(body.normals)))
    body_of.cache_clear()
    for one, other in zip(*made, strict=True):
        assert np.array_equal(one, other)
