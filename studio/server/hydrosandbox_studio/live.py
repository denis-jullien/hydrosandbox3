"""The live desk on the server side: the messages of the tap, held and relayed to each page, and
the commands of a page, relayed to the tap (design 12.5 of the live desk,
`docs/superpowers/specs/2026-12-16-studio-live-design.md`).

`Live.take` gets each message of the tap that `protocol.tap_message` passed, with its binary
frames. The server adds the fields that only it knows: `since_s` of `live_link` (the `t_s` of the
server when its state started; the state `"no tap"` of the start started at 0), `dropped` of
`live_samples` (for each page) and `t_s` (at the send, as for each message of the server).
`Live` holds:

- the newest `live_link`, `live_run`, `live_pose` and `live_tree`;
- one `live_diagnostics` with the newest status of each name that came (the tap sends each
  change of a status as it comes, design 6.3; the tree has one row for each name, 8.1), at most
  `MOST_STATUSES` names. A new epoch or a new `run_file` (a new plant process) removes them;
- the `live_samples` batches of the last `HELD_SIM_S` of sim time of the current epoch, at most
  `MOST_HELD`. A new epoch (a `live_run`, a `live_pose` or a batch of another epoch), a new
  `run_file`, or a sim time of a channel that goes back (a plant that started again with the
  same run file and epoch) drops them. A batch whose `time_s` has a value that is not finite is
  dropped (not held, not relayed).

A new page gets the held messages of `SMALL_HELD` on the path of the craft messages, at its open
(`held(small=True)`; their place in a record is fixed). The held pose and the held batches go
first into its `PageQueue` (`open_page`): a queue with its own send task (ruling L3 of the plan),
so a page that reads slowly does not delay the other pages or the messages of the craft. Then
each new message goes into the queue. In the queue, the newest of each type of `PAGE_LATEST`
replaces one that waits (at its place; also the held pose), and at most `MOST_WAITING` new
batches wait: above, the oldest new one is dropped and the next batch that is sent has the count
in `dropped`. The held batches do not count and are never dropped. The tap has a queue too
(`TAP_LATEST`): the messages of the session (`protocol.TAP_TYPES`) and the commands go to it
with no wait.

A `live_command` of a page goes to the tap with an id of the server. The reply of the tap goes
only to the page of the command, with the id of the page; a reply of an id that is not open is
dropped. A command with no reply in `reply_s` fails (`NO_REPLY`; the timer runs in the queue of
the page, which runs also while the `open` of the tap waits), a command when no tap is
linked fails at once (`NO_TAP`), a command of a page with `MOST_OPEN` commands open fails at
once (`TOO_MANY`), and when the tap link ends each open command fails (`LINK_ENDED`). A command
that comes after the link of the tap and before its first messages (`start_tap`) waits and goes
after them. When the tap link ends, the state is `"no tap"` again; the last pose, run,
diagnostics and samples stay held as old data (the page marks them by the state). The link of a
new tap drops the held run, statuses and samples of the earlier link (each page gets an empty
`live_diagnostics`); the last pose stays as an old pose until the new tap sends one (12.5).

The rows of the section LIVE (`tree`, design 8.1 and 8.2) are made here, in the shape of a row
of the tree of the worker (`documents.node`), and go to each page as `live_tree` when they
change.

This module imports the standard library and anyio only: no core, no numpy, no ROS and no
`hydrosandbox_studio.tap`.
"""

from __future__ import annotations

import array
import math
import sys
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

import anyio
import anyio.abc

Send = Callable[[dict[str, Any], list[bytes]], Awaitable[None]]
"""Send one message and its frames to one client (the same as `session.Send`)."""
Held = tuple[dict[str, Any], list[bytes]]

HELD_SIM_S = 60.0
"""The sim time of the held `live_samples` batches before the newest sample: the largest window
of a plot card (design 8.3 and 12.5; the windows 10, 30 and 60 s are `WINDOWS` of fcs-webgui
`src/lib/plotView.ts`)."""
MOST_HELD = 600
"""The most held `live_samples` batches (design 12.5, no source: 60 s at 10 batches each
second)."""
MOST_WAITING = 50
"""The most `live_samples` batches that wait in the queue of one page (design 12.5: 5 s at 10
batches each second; no source)."""
MOST_STATUSES = 64
"""The most diagnostics status names that the server holds; a new name above is not held (no
source: the plant and the M7 stand-in have fewer than 10)."""
MOST_OPEN = 4
"""The most open commands of one page; one more fails at once (no source: the command machine
of the page sends one command at a time, design 8.5)."""
REPLY_S = 10.0
"""The longest wait for the reply of the tap to a command (design 8.4: `RESET_TIMEOUT_MS =
10_000` of fcs-webgui `src/lib/sim/stores/simReset.ts`). The server makes the timeout (12.5)."""

NO_REPLY = "no reply in {seconds:g} s"
"""The message of a command with no reply in `reply_s` (design 8.4)."""
LINK_ENDED = "the link to the plant ended"
"""The message of each open command when the tap link ends (design 12.5)."""
NO_TAP = "no tap is linked: the command did not go to a plant"
"""The message of a command when no tap is linked (no design text)."""
TOO_MANY = "too many commands of this page wait for a reply: the command did not go to a plant"
"""The message of a command of a page with `MOST_OPEN` open commands (no design text)."""

LIVE_HELD = ("live_link", "live_run", "live_tree", "live_diagnostics", "live_pose")
"""The held types of one message, in the order that a new page gets them (then the batches)."""
SMALL_HELD = ("live_link", "live_run", "live_tree", "live_diagnostics")
"""The held types that a new page gets at its open, on the path of the craft messages."""
PAGE_LATEST = LIVE_HELD
"""The types whose newest message replaces one that waits in the queue of a page (12.5)."""
TAP_LATEST = ("picture", "craft", "params")
"""The types whose newest message replaces one that waits in the queue of the tap: the tap
needs only the newest picture, craft and params. A `session` and a `live_command` always go."""

WORDS = {"no tap": "No link to a plant", "no plant": "Waits for a plant", "running": "running",
         "faulted": "faulted"}
"""The note of LIVE and of the row Plant for a state of the link (design 8.2, the column "The
tree row LIVE"; "faulted": the state word, the design gives the mark only)."""
WAITING = "waiting"
"""The note of the state `waiting` when the link has no note: the state word (no design text;
the tap gives the note when it knows why, as "waits for the first command", design 8.2)."""
STALE = "no message from the plant"
"""The note of the state `stale` when the link has no note (no design text: the tap gives the
time in the note, "no message for 4 s")."""
PAUSED = "paused at t = {time_s:.3f} s"
"""The note of the state `paused`, with the sim time of the held pose (design 8.2)."""
STATE_OF = {"no tap": "missing", "no plant": "waiting", "waiting": "waiting", "running": "good",
            "paused": "good", "faulted": "error", "stale": "old"}
"""The `state` of the row Plant for each state of the link (no design text)."""
MARK_OF = {"waiting": "busy", "faulted": "fault", "stale": "fault"}
"""The mark of the row Plant for each state of the link (design 8.1); none for the others."""
LEVEL_STATE = {"ok": "good", "warn": "good", "error": "error", "stale": "old"}
"""The `state` of the row of a diagnostics status for each level (no design text)."""
LEVEL_MARK = {"error": "fault"}
"""The mark of the row of a diagnostics status (design 8.1: an ERROR status is a fault; a WARN
status has no mark). The count of the row Diagnostics is the count of the rows with a mark."""
MARKS = ("fault", "busy", "unchecked", "checked")
"""The marks of a row, the worst first (`Mark` of the page, `protocol.ts`)."""
PLANT_KNOWN = ("waiting", "running", "paused", "faulted", "stale")
"""The states in which the tree has the row Plots: a plant runs or ran in this link."""


class PageQueue:
    """The queue of the messages to one client (a page, or the tap) and its send task (`run`).

    `put` takes a message with no wait. In the queue, the newest message of each type of
    `latest` replaces one of its type that waits, at its place; at most `MOST_WAITING`
    `live_samples` batches wait: above, the oldest one is dropped, and the next batch that is
    sent has the count of the dropped batches in `dropped` (0: none). Each other message waits
    in its order and is never dropped. `run` sends the messages in their order, each with `t_s`
    (`clock`). A send that fails or that does not end in `limit_s` closes the queue and calls
    `failed` with the error, one time. `later` runs a call after a time, in the task group of
    `run`: the calls end with the queue."""

    def __init__(self, send: Send, *, clock: Callable[[], float], limit_s: float,
                 failed: Callable[[Exception], None],
                 latest: tuple[str, ...] = PAGE_LATEST) -> None:
        self.send = send
        self.clock = clock
        self.limit_s = limit_s
        self.failed = failed
        self.latest = latest
        self.closed = False
        self._items: deque[list[Any]] = deque()
        """The messages that wait, each as [type, header, frames, counted]: `counted` is true
        for a batch that counts for `MOST_WAITING` (not a held batch of the open)."""
        self._slots: dict[str, list[Any]] = {}
        """The item that waits for each type of `latest`."""
        self._batches = 0
        self._dropped = 0
        """The batches dropped since the last batch that was sent."""
        self._wake: anyio.Event | None = None
        self._group: anyio.abc.TaskGroup | None = None
        self._later: list[tuple[float, Callable[[], None]]] = []
        """The calls of `later` before `run` started."""

    @property
    def waiting(self) -> int:
        """The `live_samples` batches that wait."""
        return self._batches

    def put(self, header: dict[str, Any], frames: list[bytes] | tuple[bytes, ...] = (), *,
            held: bool = False) -> None:
        """Put a message (with no `t_s`) and its frames in the queue (class docstring). A batch
        with `held` (a held batch at the open of a page) does not count for `MOST_WAITING` and
        is never dropped."""
        if self.closed:
            return
        kind = header["type"]
        if kind in self.latest and kind in self._slots:
            self._slots[kind][1:3] = [header, list(frames)]
            return
        counted = kind == "live_samples" and not held
        item = [kind, header, list(frames), counted]
        if kind in self.latest:
            self._slots[kind] = item
        elif counted:
            if self._batches >= MOST_WAITING:
                oldest = next(each for each in self._items if each[3])
                self._items.remove(oldest)
                self._batches -= 1
                self._dropped += 1
            self._batches += 1
        self._items.append(item)
        if self._wake is not None:
            self._wake.set()

    def later(self, seconds: float, call: Callable[[], None]) -> None:
        """Run `call` after `seconds`, while the queue runs (a closed queue: never)."""
        if self.closed:
            return
        if self._group is None:
            self._later.append((seconds, call))
        else:
            self._group.start_soon(_after, seconds, call)

    def close(self) -> None:
        """Close the queue: it takes and sends nothing more, and `run` ends."""
        self.closed = True
        self._items.clear()
        self._slots.clear()
        self._batches = 0
        if self._wake is not None:
            self._wake.set()

    async def run(self) -> None:
        """Send the messages of the queue until it is closed or a send fails."""
        try:
            async with anyio.create_task_group() as group:
                self._group = group
                for seconds, call in self._later:
                    group.start_soon(_after, seconds, call)
                self._later.clear()
                await self._send_each()
                group.cancel_scope.cancel()
        finally:  # also when the link ends (a cancel): no call starts in an old task group
            self._group = None

    async def _send_each(self) -> None:
        while not self.closed:
            if not self._items:
                self._wake = anyio.Event()
                await self._wake.wait()
                continue
            item = self._items.popleft()
            kind, header, frames, counted = item
            if self._slots.get(kind) is item:
                del self._slots[kind]
            if counted:
                self._batches -= 1
            if kind == "live_samples":
                header = {**header, "dropped": self._dropped}
                self._dropped = 0
            try:
                with anyio.fail_after(self.limit_s):
                    await self.send({**header, "t_s": self.clock()}, frames)
            except Exception as error:  # noqa: BLE001 (the owner of the queue logs it)
                if not self.closed:
                    self.close()
                    self.failed(error)
                return


async def _after(seconds: float, call: Callable[[], None]) -> None:
    await anyio.sleep(seconds)
    call()


class Live:
    """The live desk of one session (module docstring). `clock` gives the `t_s` of the server
    (the seconds since the start of the session). `reply_s`: the time limit of a command."""

    def __init__(self, clock: Callable[[], float], reply_s: float = REPLY_S) -> None:
        self.clock = clock
        self.reply_s = reply_s
        self._pages: list[PageQueue] = []
        self._tap: PageQueue | None = None
        self._tap_started = False
        """The tap got its first messages (`start_tap`): new messages of the session go to it."""
        self._state = "no tap"
        self._since = 0.0
        self._note: str | None = None
        """The note of the state `no tap` (`note`)."""
        self._link_note: str | None = None
        """The note of the last `live_link` of the tap."""
        self._source: str | None = None
        """The source of the last `live_link` of the tap."""
        self._held: dict[str, Held] = {}
        self._samples: deque[tuple[dict[str, Any], list[bytes], float]] = deque()
        """The held batches, each with its newest sim time."""
        self._newest_s: float | None = None
        self._channel_s: dict[str, float] = {}
        """The newest sim time of each channel of the held batches."""
        self._run_file: str | None = None
        self._epoch: int | None = None
        self._statuses: dict[str, dict[str, Any]] = {}
        self._open: dict[int, tuple[PageQueue, int, str]] = {}
        """The open commands by the id of the server: the queue of the page, the id of the
        page and the action."""
        self._waiting: list[dict[str, Any]] = []
        """The commands that came before the first messages of the tap (`start_tap`)."""
        self._last_id = 0
        self._link()
        self._tree()

    @property
    def linked(self) -> bool:
        """A tap is linked."""
        return self._tap is not None

    # The clients

    def open_page(self, send: Send, *, limit_s: float,
                  failed: Callable[[Exception], None]) -> PageQueue:
        """The queue of a new page, with the held pose and the held batches first in it. Take
        `held(small=True)` with no wait after it and send these before the queue runs: then the
        page gets each message once, the held ones first."""
        queue = PageQueue(send, clock=self.clock, limit_s=limit_s, failed=failed)
        for header, frames in self.held():
            if header["type"] not in SMALL_HELD:
                queue.put(header, frames, held=True)
        self._pages.append(queue)
        return queue

    def close_page(self, queue: PageQueue) -> None:
        """A page went: its queue closes; its open commands get no reply."""
        queue.close()
        if queue in self._pages:
            self._pages.remove(queue)
        self._open = {number: each for number, each in self._open.items() if each[0] is not queue}

    def open_tap(self, send: Send, *, limit_s: float,
                 failed: Callable[[Exception], None]) -> bool:
        """Link a tap. False when a tap is linked already. The note of `no tap` goes (it was
        about the start of a tap): when there was one, each page gets the `live_link` with no
        note. The held run, statuses and samples of an earlier link go (the new tap sends its
        own); the last pose stays as an old pose (12.5). The state stays `no tap` until the first
        `live_link` of the tap."""
        if self._tap is not None:
            return False
        self._forget_link()
        self._tap = PageQueue(send, clock=self.clock, limit_s=limit_s, failed=failed,
                              latest=TAP_LATEST)
        self._tap_started = False
        self._waiting = []
        noted, self._note = self._note is not None, None
        self._link_note = self._source = None
        if noted and self._state == "no tap":
            self._link()
        return True

    def _forget_link(self) -> None:
        """Drop what the earlier tap link gave, but its last pose: the run, the statuses (each
        page gets an empty `live_diagnostics`), the samples, and the epoch and the run file of
        the compare. With nothing held, nothing goes to a page."""
        self._held.pop("live_run", None)
        if self._statuses:
            self._statuses.clear()
            self._diagnostics()
        self._drop_samples()
        self._epoch = self._run_file = None

    def start_tap(self, send: Send, messages: list[dict[str, Any]]) -> None:
        """The first messages of the tap `send` (`session`, then the held messages of
        `protocol.TAP_TYPES`), then the commands that waited for them; after them, `to_tap`
        sends each new one."""
        if self._tap is not None and self._tap.send is send:
            for header in [*messages, *self._waiting]:
                self._tap.put(header)
            self._waiting = []
            self._tap_started = True

    def to_tap(self, header: dict[str, Any]) -> None:
        """A new message of the session for the tap (a type of `protocol.TAP_TYPES`)."""
        if self._tap is not None and self._tap_started:
            self._tap.put(header)

    def is_tap(self, send: Send) -> bool:
        return self._tap is not None and self._tap.send is send

    def queue_of(self, send: Send) -> PageQueue | None:
        """The queue of the client `send` (a page or the tap), or None."""
        if self.is_tap(send):
            return self._tap
        return next((queue for queue in self._pages if queue.send is send), None)

    def close_tap(self) -> None:
        """The tap link ended (design 12.5): the state is `no tap`, each open command fails, the
        last pose and the other held messages stay."""
        if self._tap is None:
            return
        self._tap.close()
        self._tap = None
        self._tap_started = False
        self._waiting = []
        opened, self._open = self._open, {}
        for queue, number, action in opened.values():
            _reply(queue, number, action, False, LINK_ENDED)
        self._set_state("no tap")
        self._link()
        self._tree()

    def note(self, text: str | None) -> None:
        """The reason of the state `no tap` (design 6.4: the tap starts, a check failed, the tap
        ended; None: no `--live`). It goes to each page at once when no tap is linked."""
        self._note = text
        if self._state == "no tap":
            self._link()

    # The messages

    def held(self, *, small: bool = False) -> list[Held]:
        """The held messages: one of each type of `LIVE_HELD`, then the batches (with `dropped`
        0). With `small`: only those of `SMALL_HELD` (a new page gets them at its open)."""
        if small:
            return [self._held[kind] for kind in SMALL_HELD if kind in self._held]
        return [*(self._held[kind] for kind in LIVE_HELD if kind in self._held),
                *(({**header, "dropped": 0}, frames) for header, frames, _ in self._samples)]

    def take(self, message: dict[str, Any], frames: list[bytes]) -> None:
        """A message of the tap that `protocol.tap_message` passed, with its frames."""
        if self._tap is None:
            return
        kind = message["type"]
        if kind == "live_reply":
            self._replied(message)
            return
        if kind == "live_link":
            self._link_note, self._source = message["note"], message["source"]
            self._set_state(message["state"])
            self._link()
        elif kind == "live_run":
            self._new_epoch(message["epoch"], message["run_file"])
            self._relay(message, frames)
        elif kind == "live_pose":
            self._new_epoch(message["epoch"])
            self._relay(message, frames)
        elif kind == "live_samples":
            times = _times(frames[0])
            if not all(map(math.isfinite, times)):
                return  # a sim time that is not finite: the batch is dropped
            self._new_epoch(message["epoch"])
            self._hold_samples(message, frames, times)
            for queue in self._pages:
                queue.put(message, frames)
        elif kind == "live_diagnostics":
            for status in message["statuses"]:
                if status["name"] in self._statuses or len(self._statuses) < MOST_STATUSES:
                    self._statuses[status["name"]] = status
            self._diagnostics()
        self._tree()

    def command(self, queue: PageQueue, message: dict[str, Any]) -> None:
        """A `live_command` of the page of `queue` (`protocol.page_message`): it goes to the tap
        with an id of the server, or fails at once when no tap is linked or when the page has
        `MOST_OPEN` open commands. Before the first messages of the tap it waits for them."""
        if queue not in self._pages:
            return
        if self._tap is None:
            _reply(queue, message["id"], message["action"], False, NO_TAP)
            return
        if sum(each[0] is queue for each in self._open.values()) >= MOST_OPEN:
            _reply(queue, message["id"], message["action"], False, TOO_MANY)
            return
        self._last_id += 1
        number = self._last_id
        self._open[number] = (queue, message["id"], message["action"])
        command = {"type": "live_command", "id": number, "action": message["action"],
                   "steps": message["steps"]}
        if self._tap_started:
            self._tap.put(command)
        else:
            self._waiting.append(command)
        # in the queue of the page: the queue of the tap runs only after the `open` of the tap,
        # which can wait for the worker (`session.READY_WAIT_S`)
        queue.later(self.reply_s, lambda: self._expired(number))

    def _replied(self, message: dict[str, Any]) -> None:
        opened = self._open.pop(message["id"], None)
        if opened is not None:
            queue, number, action = opened
            _reply(queue, number, action, message["success"], message["message"])

    def _expired(self, number: int) -> None:
        opened = self._open.pop(number, None)
        if opened is not None:
            queue, page_id, action = opened
            _reply(queue, page_id, action, False, NO_REPLY.format(seconds=self.reply_s))

    def _relay(self, header: dict[str, Any], frames: list[bytes]) -> None:
        """Hold `header` as the newest of its type and put it in the queue of each page."""
        self._held[header["type"]] = (header, frames)
        for queue in self._pages:
            queue.put(header, frames)

    def _set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self._since = self.clock()

    def _link(self) -> None:
        """Hold and relay the `live_link` of now."""
        tapped = self._state != "no tap"
        self._relay({"type": "live_link", "state": self._state,
                     "note": self._link_note if tapped else self._note,
                     "since_s": self._since, "source": self._source if tapped else None}, [])

    def _diagnostics(self) -> None:
        self._relay({"type": "live_diagnostics", "statuses": list(self._statuses.values())}, [])

    def _tree(self) -> None:
        """Hold and relay the `live_tree` of now when its rows changed."""
        nodes = self.tree()
        held = self._held.get("live_tree")
        if held is None or held[0]["nodes"] != nodes:
            self._relay({"type": "live_tree", "nodes": nodes}, [])

    def _new_epoch(self, epoch: int, run_file: str | None = None) -> None:
        """A message of the epoch `epoch` (and of the run file `run_file`, for a `live_run`): at
        a new epoch or a new run file the held batches and the statuses go."""
        other_file = (run_file is not None and self._run_file is not None
                      and run_file != self._run_file)
        if other_file or (self._epoch is not None and epoch != self._epoch):
            self._drop_samples()
            if self._statuses:
                self._statuses.clear()
                self._diagnostics()
        if run_file is not None:
            self._run_file = run_file
        self._epoch = epoch

    def _drop_samples(self) -> None:
        self._samples.clear()
        self._newest_s = None
        self._channel_s = {}

    def _hold_samples(self, header: dict[str, Any], frames: list[bytes],
                      times: array.array[float]) -> None:
        """Hold a batch (its sim times `times`); drop the batches whose newest sim time is more
        than `HELD_SIM_S` before the newest sample, and the oldest above `MOST_HELD`.

        A ruling of the run of the plan (not in design 12.5): the sim time of a channel never
        goes back inside one epoch. So a channel whose first time in the batch is below its
        newest held time shows a plant that started again with the same run file and epoch:
        the held batches go, as at a new epoch. The compare is for each channel, because the
        channels of one batch come from topics that can come late against each other."""
        for channel in header["channels"]:
            first, count = channel["first"], channel["count"]
            newest_s = self._channel_s.get(channel["name"])
            if count and newest_s is not None and times[first] < newest_s:
                self._drop_samples()
                break
        for channel in header["channels"]:
            first, count = channel["first"], channel["count"]
            if count:
                name = channel["name"]
                last = max(times[first:first + count])
                self._channel_s[name] = max(last, self._channel_s.get(name, last))
        if times:
            newest = max(times)
            self._newest_s = newest if self._newest_s is None else max(self._newest_s, newest)
        else:  # a batch with no row: the time of the newest sample
            newest = -math.inf if self._newest_s is None else self._newest_s
        self._samples.append((header, frames, newest))
        while len(self._samples) > MOST_HELD:
            self._samples.popleft()
        while (self._samples and self._newest_s is not None
               and self._samples[0][2] < self._newest_s - HELD_SIM_S):
            self._samples.popleft()

    # The rows of LIVE

    def tree(self) -> list[dict[str, Any]]:
        """The rows of the section LIVE (design 8.1): with no tap, one row "No link to a
        plant"; else the row Plant, the row Diagnostics with one row for each status name that
        came, and the row Plots (when a plant runs or ran). The mark of LIVE is the worst mark
        of its rows."""
        words = self._words()
        if self._state == "no tap":
            rows = [_node("live/plant", WORDS["no tap"], "missing", thing="live.plant",
                          icon="plant")]
        else:
            rows = [_node("live/plant", "Plant", STATE_OF[self._state], note=words,
                          thing="live.plant", icon="plant", mark=MARK_OF.get(self._state))]
            if self._statuses:
                rows.append(self._diagnostics_row())
            if self._state in PLANT_KNOWN and "live_run" in self._held:
                rows.append(_node("live/plots", "Plots", icon="plot", children=[
                    _node("live/plots/flight", "Flight", thing="live.plots.flight",
                          icon="plot")]))
        return [_node("s/live", "LIVE", icon="section", note=words,
                      mark=_worst(row["mark"] for row in rows), children=rows)]

    def _words(self) -> str:
        """The note of LIVE and of the row Plant (design 8.2)."""
        state = self._state
        if state == "waiting":
            return self._link_note or WAITING
        if state == "stale":
            return self._link_note or STALE
        if state == "paused":
            pose = self._held.get("live_pose")
            return "paused" if pose is None else PAUSED.format(time_s=pose[0]["time_s"])
        return WORDS[state]

    def _diagnostics_row(self) -> dict[str, Any]:
        statuses = [_node(f"live/diagnostics/{name}", name, LEVEL_STATE[status["level"]],
                          note=status["message"] or None, thing=f"live.diagnostics.{name}",
                          icon="diagnostic", mark=LEVEL_MARK.get(status["level"]))
                    for name, status in self._statuses.items()]
        marked = sum(row["mark"] is not None for row in statuses)
        return _node("live/diagnostics", "Diagnostics", count=marked or None,
                     icon="diagnostic", mark=_worst(row["mark"] for row in statuses),
                     children=statuses)


def _times(frame: bytes) -> array.array[float]:
    """The values of a `time_s` frame (f8, little-endian). The cost for each batch: one copy of
    the frame (and a byte swap on a big-endian machine), then one pass of `math.isfinite` in C
    (`all(map(...))`) and one `max` for each channel; at most 4000 values for each channel (the
    cap of a batch of the tap, `thin.Batches` of the plan)."""
    found = array.array("d")
    found.frombytes(frame)
    if sys.byteorder == "big":
        found.byteswap()
    return found


def _reply(queue: PageQueue, number: int, action: str, success: bool, message: str) -> None:
    queue.put({"type": "live_reply", "id": number, "action": action, "success": success,
               "message": message})


def _worst(marks: Any) -> str | None:
    found = [mark for mark in marks if mark is not None]
    return min(found, key=MARKS.index) if found else None


def _node(id: str, label: str, state: str = "good", *, note: str | None = None,
          count: int | None = None, thing: str | None = None, icon: str,
          mark: str | None = None, children: list[dict[str, Any]] | None = None
          ) -> dict[str, Any]:
    """A row of the tree, in the shape of `documents.node` of the worker (that module is of the
    worker process: the server does not import it)."""
    return {"id": id, "label": label, "state": state, "note": note, "count": count,
            "thing": thing, "icon": icon, "mark": mark, "inside": None, "group": None,
            "gate": None, "built": False, "shows": None, "children": children or []}
