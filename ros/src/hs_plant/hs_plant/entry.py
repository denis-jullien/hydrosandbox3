"""The entry point of each node process of `hs_plant` and `hs_scene`: `run_node` (rclpy init, make
the node, spin, stop). One SIGTERM stops the node as SIGINT does (`sigterm_as_interrupt`).
"""

import gc
import signal
from collections.abc import Callable

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.logging import get_logger
from rclpy.node import Node

__all__ = ["run_node", "sigterm_as_interrupt"]


def sigterm_as_interrupt() -> None:
    """Make SIGTERM raise KeyboardInterrupt, as SIGINT does. Call it before `rclpy.init`, in the
    main thread (`signal.signal` raises ValueError in another thread; no caller does that).

    The cause (desk follow-ups, item 7; measured on rclpy 10.0.11, source read of rclpy 10.0.10,
    `signal_handler.cpp`): the rclpy signal handler calls the handler that was set before
    `rclpy.init`, then wakes a second thread. That thread triggers the guard condition of the
    executor first and shuts the context down after. The executor wait can wake between the two,
    see a context that is still ok and wait again. After that only a timer or a new message wakes
    it. For SIGINT the first handler is Python's, so a KeyboardInterrupt is pending and the wait
    that wakes raises it. For SIGTERM the first handler was SIG_DFL, which rclpy does not call:
    a node with no timer stayed until a second SIGTERM. With this handler
    set first, the KeyboardInterrupt is pending before the guard condition is triggered."""
    signal.signal(signal.SIGTERM, signal.default_int_handler)


def run_node(make: Callable[[], Node], logger: str, what: str,
             refused: tuple[type[Exception], ...], args: list[str] | None = None) -> int:
    """Run one node in this process: 0 after a normal stop (one signal, SIGINT or SIGTERM, or a
    context shut down from outside), 1 when `make` raises one of `refused` (a fatal log line of
    `logger`: "<what> stops at start: <reason>"). A KeyboardInterrupt at any point (also while the
    node is made or destroyed) gives 0 with no traceback; `rclpy.try_shutdown` runs first.

    The objects that exist when the spin starts stay out of the passes of Python's garbage collector
    until the spin ends (`gc.freeze`). They live as long as the node, and a full pass over those of
    a plant takes 64 to 146 ms: many steps late (docs/validation/step_time.md)."""
    sigterm_as_interrupt()
    try:
        rclpy.init(args=args)
        try:
            try:
                node = make()
            except refused as error:
                get_logger(logger).fatal(f"{what} stops at start: {error}")
                return 1
            gc.collect()
            gc.freeze()
            try:
                rclpy.spin(node)
            except ExternalShutdownException:
                pass
            finally:
                gc.unfreeze()
                node.destroy_node()
            return 0
        finally:
            rclpy.try_shutdown()
    except KeyboardInterrupt:
        return 0
