"""The state of the link to the plant, from the ROS graph and the messages (design 8.2 of the
live desk). The server adds the state "no tap"; the page computes no state.

One state at each instant, the first that applies in this order: no plant, stale, faulted,
paused, waiting, running. When none applies (a plant on the graph whose step count did not
rise in the last `RUNNING_S` and that has no note that tells why), the last state stays if it
was waiting or running (a choice of the builder: the table of 8.2 has no row for this; it stops
a flicker between two states). Else the state is waiting, with a note of the tap when it knows
why (`NO_TRUTH`, `RESUMED`) or the other notes of the plant, or no note (the server then shows
the state word).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

STALE_S = 3.0
"""The wall time with no message of the plant (any topic) after which the link is stale
(design 8.2, no source: three periods of the 1 Hz repeat of `/diagnostics`)."""
RUNNING_S = 0.5
"""The plant is running when its step count rose in this last wall time (design 8.2, no
source)."""
LOCKSTEP_HOLD_S = 1.0
"""A lockstep note "waits for the answer of step N" is the state waiting only when it lasts more
than this wall time (design 8.2, no source; it stops the flicker of two changes for each
controller period)."""

FIRST_COMMAND = "waits for the first command"
"""The note of a plant at step 0 that waits for its first command (`hydrosandbox.plant.core`)."""
ANSWER = "waits for the answer of step "
"""The start of the lockstep note "waits for the answer of step N" (`hydrosandbox.plant.core`)."""
FAULTED = "faulted"
"""The note of a plant that faulted (`hydrosandbox.plant.core`)."""
NO_TRUTH = "waits for the first truth"
"""The note of the tap for a plant on the graph that has sent no truth of this epoch yet (no
design text)."""
RESUMED = "resumed, no step yet"
"""The note of the tap for a plant that left the pause and has made no step since (no design
text)."""


class LinkState:
    """The state of the link and its note, at each call of `update`."""

    def __init__(self) -> None:
        self._seen_s: float | None = None  # the wall time of the last message, or of the plant
        self._known = False  # the plant is on the graph
        self._last: tuple[int, int] | None = None  # (epoch, step) of the last truth
        self._rose_s: float | None = None
        self._answer: str | None = None
        self._answer_s = 0.0
        self._state: str | None = None
        self._note: str | None = None

    def update(self, now_s: float, *, publishers: int, run: Mapping[str, Any] | None,
               truth: Mapping[str, Any] | None, notes: list[str], any_message: bool,
               fault: str | None = None) -> tuple[str, str | None]:
        """The state word and its note at the wall time `now_s`.

        `publishers`: the publishers of the truth topic on the graph. `run`, `truth`: the
        newest `PlantRun` and `PlantTruth` records (or None). `notes`: the notes of the plant
        now (each text of its status "hs_plant: notes"). `any_message`: a message of the plant
        (any topic) came at `now_s`. `fault`: the first health line of a fault, for the note of
        the state faulted (None: the note is "faulted").
        """
        if any_message:
            self._seen_s = now_s
        if publishers > 0 and not self._known:
            self._seen_s = now_s if self._seen_s is None else max(self._seen_s, now_s)
        self._known = publishers > 0
        self._step(now_s, truth)
        answer = next((note for note in notes if note.startswith(ANSWER)), None)
        if answer != self._answer:
            self._answer, self._answer_s = answer, now_s
        state = self._state_now(now_s, run, truth, notes, fault)
        self._state, self._note = state
        return state

    def _step(self, now_s: float, truth: Mapping[str, Any] | None) -> None:
        """Keep the wall time of the last rise of the step count. A new epoch, or a lower step
        (a new plant process), is not a rise."""
        if truth is None:
            return
        key = (int(truth["epoch"]), int(truth["step"]))
        if self._last is not None and key[0] == self._last[0] and key[1] > self._last[1]:
            self._rose_s = now_s
        elif self._last is not None and key != self._last:
            self._rose_s = None
        self._last = key

    def _state_now(self, now_s: float, run: Mapping[str, Any] | None,
                   truth: Mapping[str, Any] | None, notes: list[str],
                   fault: str | None) -> tuple[str, str | None]:
        if not self._known:
            return "no plant", None
        age = now_s - (self._seen_s if self._seen_s is not None else now_s)
        if age >= STALE_S:
            return "stale", f"no message for {int(age)} s"
        if FAULTED in notes:
            return "faulted", fault or FAULTED
        other = "; ".join(note for note in notes
                          if note not in (FIRST_COMMAND, FAULTED) and not note.startswith(ANSWER))
        if run is not None and run["paused"]:
            return "paused", other or None
        if FIRST_COMMAND in notes and (truth is None or int(truth["step"]) == 0):
            return "waiting", FIRST_COMMAND
        if self._answer is not None and now_s - self._answer_s > LOCKSTEP_HOLD_S:
            return "waiting", self._answer
        if self._rose_s is not None and now_s - self._rose_s <= RUNNING_S:
            return "running", other or None
        if self._state == "paused" or (self._state == "waiting" and self._note == RESUMED):
            return "waiting", RESUMED
        if truth is None:
            return "waiting", NO_TRUTH
        if self._state in ("waiting", "running"):
            return self._state, other or None
        return "waiting", other or None
