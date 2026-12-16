"""The pace of `/diagnostics` of the nodes of `hs_plant` (ROS node design 5.2; ruling P20, Denis
2026-12-16: the limit is for the topic, so each node that publishes on it uses this one class).
"""

__all__ = ["DIAGNOSTICS_MIN_INTERVAL_NS", "DIAGNOSTICS_PERIOD_NS", "DiagnosticsPace"]

DIAGNOSTICS_PERIOD_NS = 1_000_000_000
"""The period of the repeat of `/diagnostics`: 1 s of wall time (design 5.2, "1 Hz")."""

DIAGNOSTICS_MIN_INTERVAL_NS = 100_000_000
"""The shortest wall time between two `/diagnostics` messages of one node: at most 10 messages
per second (ruling P20; no source, a number of Denis's session of 2026-12-16). A fault goes out
at once (`DiagnosticsPace`)."""


class DiagnosticsPace:
    """When a node sends `/diagnostics` (ruling P20). The times are steady wall times in
    ns. A change of the health kinds or of the notes goes out at once when it is a fault (an
    ERROR status) or when the last message is `DIAGNOSTICS_MIN_INTERVAL_NS` or more before it;
    else it is held, and goes out (with the newest record) as soon as the interval allows. With
    no change a message goes out `DIAGNOSTICS_PERIOD_NS` after the last one."""

    def __init__(self) -> None:
        self._sent_ns: int | None = None
        self._held = False

    def change(self, now_ns: int, *, fault: bool) -> bool:
        """A change at `now_ns`: True when it goes out now, else False (the change is held)."""
        if (fault or self._sent_ns is None
                or now_ns - self._sent_ns >= DIAGNOSTICS_MIN_INTERVAL_NS):
            return True
        self._held = True
        return False

    def due(self, now_ns: int) -> bool:
        """True when a message goes out at `now_ns` with no new change: nothing sent yet, a held
        change after the interval, or the repeat."""
        if self._sent_ns is None:
            return True
        since_ns = now_ns - self._sent_ns
        return (since_ns >= DIAGNOSTICS_PERIOD_NS
                or (self._held and since_ns >= DIAGNOSTICS_MIN_INTERVAL_NS))

    def sent(self, now_ns: int) -> None:
        """A message went out at `now_ns`: nothing is held."""
        self._sent_ns = now_ns
        self._held = False
