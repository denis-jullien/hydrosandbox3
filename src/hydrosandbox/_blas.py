"""The thread count of the BLAS of NumPy (OpenBLAS), for the dense work of the host: the build of a
simulator and the inverse of the matrix of a captive case.

With the default count (one thread for each logical processor) the threads of OpenBLAS wait in a
loop for each other. When other programs use some of the processors, a waiting thread keeps the
others from their work. Measured on 24 logical processors with 6 other programs: the inverse of a
matrix of 224 x 224 takes 680 ms with 24 threads and 1 ms with 1, 4, 6 or 12. The matrices here
have at most 1152 rows: one thread takes 0.13 s for that, so one thread is sufficient. The result
then also does not depend on the count of processors of the machine.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache, wraps

import numpy as np
from threadpoolctl import ThreadpoolController

__all__ = ["blas_on_one_thread"]


@cache
def _controller() -> ThreadpoolController:
    """The BLAS of NumPy, looked for one time (it reads the list of the loaded libraries)."""
    assert np.__version__  # NumPy, and so its BLAS, is loaded
    return ThreadpoolController().select(user_api="blas")


def blas_on_one_thread[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    """`function` with one BLAS thread in each call. The count of before comes back after the call,
    also after an error. The count is that of the process: a BLAS call of another Python thread in
    that time has one thread too."""

    @wraps(function)
    def limited(*args: P.args, **kwargs: P.kwargs) -> R:
        with _controller().limit(limits=1):
            return function(*args, **kwargs)

    return limited
