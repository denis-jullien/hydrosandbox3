"""A CFD task on a rented machine: the resource `Cloud` and the rules of the money.

This file knows no supplier. A supplier is one class behind `Machine` and one line in `SUPPLIERS`;
the moves of files and the start of the run are behind `Host` (`hydrosandbox_cfd.ssh`). Design:
`docs/superpowers/specs/2026-12-27-cfd-cloud-design.md`.

One run (`wait`): take the cases with no result, choose a machine, refuse when the estimate is
above the money that is left, rent, send, run, copy each finished case back, delete the machine
and read the list of the supplier again. The machine is deleted after each end: good, error,
Ctrl-C, cost limit. The files in the work folder:

    cloud.json      each rent: supplier, name, zone, type, price, start, longest time, end
    cloud_key       the ssh key of the machine that works now (deleted with the machine)

`cloud.json` gets the name of a machine before the request to rent it, so a stop at any moment
leaves a name to delete.
"""

import importlib
import json
import math
import os
import secrets
import shutil
import signal
import statistics
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol

from hydrosandbox_cfd.case import CaseResult

if TYPE_CHECKING:
    from hydrosandbox_cfd.task import Task

PREFIX = "hs-cfd-"
"""The first letters of the name of each machine that we rent."""
SUPPLIERS = {"google": "hydrosandbox_cfd.google:GoogleMachine"}
"""The class of each supplier. It is imported only when a task uses it."""

CASE_HOURS = 1.4
"""The time of one case on one core, until the task has finished cases: 63 core-hours for the 46
runs of 2026-12-07 (Ryzen 9 5900X)."""
SETUP_HOURS = 0.25
"""The time to start a machine and install OpenFOAM. A choice, not measured."""
MARGIN = 1.2
"""The price of cores and memory times this is the price that the rules use: it is for the disk and
the address. A choice."""
NEAR = 1.25
"""Of the offers at this times the lowest cost or less, the fastest one is taken. A choice."""
FULL_ZONES = 5
"""How many offers with no free machine a task tries before it stops."""
MORE_RENTS = 3
"""How many times a task rents again after a lost machine."""
POLL_S = 60.0
RESERVE_S = 180.0
"""The machine is stopped this long before the cost limit: time to copy and to delete."""

RECORD = "cloud.json"
KEY = "cloud_key"


class CloudError(RuntimeError):
    """A task on a rented machine cannot start or cannot go on."""


class TooExpensive(CloudError):
    """The estimate is above the money that is left. Nothing is rented."""


class NoOffer(CloudError):
    """The supplier has no machine for this task (type, zone, quota)."""


class CostReached(CloudError):
    """The task came to its cost limit. The machine is deleted; the finished cases are here."""


class HostLost(CloudError):
    """The machine does not answer, or the supplier took it back."""


class NotDeleted(CloudError):
    """A machine is perhaps still there and costs money."""


@dataclass(frozen=True)
class Offer:
    """A machine that can be rented now: `cores` physical cores, the price of cores and memory
    for one hour in US dollars."""

    type: str
    zone: str
    cores: int
    memory_gb: float
    price_per_hour: float
    spot: bool


@dataclass(frozen=True)
class Rented:
    """A machine that exists. `address` is empty until it has one."""

    name: str
    zone: str
    address: str


class Machine(Protocol):
    """All that is special to a supplier."""

    deletes_itself: bool
    """True when the supplier deletes the machine at the `hours` of `rent`, also when this
    computer is off."""
    user: str
    """The name of the ssh login."""

    def offers(self, spot: bool) -> Sequence[Offer]:
        """The machines that the account can rent now, inside its quota or balance."""
        ...

    def rent(self, name: str, offer: Offer, public_key: str, hours: float) -> Rented:
        """Make the machine `name` and return when it has an address. Its disk must go with it,
        also when a spot machine is taken back. It gets no key of the account. Raises
        `NoOffer` when the zone has no such machine free now."""
        ...

    def listed(self) -> Sequence[Rented]:
        """Our machines (the names with `PREFIX`) that exist, in all zones."""
        ...

    def delete(self, name: str, zone: str) -> None:
        """Delete the machine and its disk. No error when there is no such machine."""
        ...


class Host(Protocol):
    """The work on one rented machine. Each method raises `HostLost` when it does not answer."""

    def prepare(self, manifest: dict[str, Any]) -> None:
        """Wait for the login, send the code and the task, install the environment."""
        ...

    def start(self) -> None:
        """Start the run of the task so that a lost connection does not stop it."""
        ...

    def poll(self) -> tuple[bool, list[str]]:
        """If the run works, and the case folders that have a result or an error."""
        ...

    def fetch(self, folder: str, into: Path) -> None:
        """Copy the result, the views, the error and the logs of a case folder to `into`."""
        ...

    def trim(self, folder: str) -> None:
        """Delete all but the result and the error of a case folder: the disk is small."""
        ...

    def log(self) -> str:
        """The last lines that the run wrote."""
        ...


@dataclass(frozen=True)
class Cloud:
    """The resource of a rented machine. `max_cost` is the limit of the money of the task, for
    all its machines, in US dollars. `cores`: the most cases at the same time.
    `spot`: a cheaper machine that the supplier can take back."""

    max_cost: float
    cores: int | None = None
    spot: bool = True
    supplier: str = "google"

    def __post_init__(self) -> None:
        if not (math.isfinite(self.max_cost) and self.max_cost > 0.0):
            raise ValueError(f"Cloud: max_cost must be above 0 and finite, got {self.max_cost}")
        if self.cores is not None and self.cores < 1:
            raise ValueError(f"Cloud: cores must be 1 or more, got {self.cores}")
        if self.supplier not in SUPPLIERS:
            raise ValueError(f"Cloud: the supplier {self.supplier!r} is not known; known: "
                             f"{', '.join(SUPPLIERS)}")


class Choice(NamedTuple):
    offer: Offer
    hours: float
    cost: float


def supplier_machine(supplier: str) -> Machine:
    """The class of the supplier, made with the login of this computer."""
    module, name = SUPPLIERS[supplier].split(":")
    return getattr(importlib.import_module(module), name)()


@dataclass(frozen=True)
class Tools:
    """What `wait` uses from outside. The tests give false ones."""

    machine: Callable[[str], Machine]
    host: Callable[[Rented, Path], Host]
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.time
    say: Callable[[str], None] = print


def real_tools(supplier: str) -> Tools:
    """The supplier and ssh."""
    from hydrosandbox_cfd.ssh import SshHost

    machine = supplier_machine(supplier)
    return Tools(machine=lambda _: machine,
                 host=lambda rented, key: SshHost(rented.address, machine.user, key))


def choose(offers: Sequence[Offer], n: int, case_hours: float, cores: int | None) -> Choice:
    """The machine for `n` cases of `case_hours` on one physical core each."""
    if not offers:
        raise NoOffer("the supplier has no machine for this task now (type, zone or quota)")
    found = []
    for offer in offers:
        at_once = min(offer.cores, n, cores or n)
        hours = math.ceil(n / at_once) * case_hours + SETUP_HOURS
        found.append(Choice(offer, hours, hours * offer.price_per_hour * MARGIN))
    lowest = min(c.cost for c in found)
    return min((c for c in found if c.cost <= NEAR * lowest), key=lambda c: (c.hours, c.cost))


# ---------------------------------------------------------------- the record of the rents


def _rents(work: Path) -> list[dict[str, Any]]:
    path = work / RECORD
    return json.loads(path.read_text())["rents"] if path.is_file() else []


def _write_rents(work: Path, rents: list[dict[str, Any]]) -> None:
    temp = work / f".{RECORD}.{os.getpid()}.tmp"
    temp.write_text(json.dumps({"rents": rents}, indent=1))
    os.replace(temp, work / RECORD)


def _spent(rents: list[dict[str, Any]], now: float) -> float:
    """The money of all the rents until `now`, with `MARGIN`."""
    return sum(((now if r["ended"] is None else r["ended"]) - r["started"]) / 3600.0
               * r["price_per_hour"] * MARGIN for r in rents)


# ---------------------------------------------------------------- the run


def _todo(task: Task) -> list[int]:
    return [i for i, o in enumerate(task.outcomes()) if not isinstance(o, CaseResult)]


def _case_hours(task: Task) -> float:
    done = [o.wall_s / 3600.0 for o in task.outcomes()
            if isinstance(o, CaseResult) and o.wall_s > 0.0]
    return statistics.median(done) if done else CASE_HOURS


def _new_key(work: Path) -> str:
    """Make the ssh key of one machine and return its public part."""
    _drop_key(work)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "hs-cfd",
                    "-f", str(work / KEY)], check=True, capture_output=True)
    return (work / f"{KEY}.pub").read_text().strip()


def _drop_key(work: Path) -> None:
    for name in (KEY, f"{KEY}.pub", f"{KEY}.hosts"):
        (work / name).unlink(missing_ok=True)


@contextmanager
def _signals(change: dict[int, Any]) -> Iterator[None]:
    """Other actions for signals, only in the main thread (Python permits no other)."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    old = {number: signal.signal(number, action) for number, action in change.items()}
    try:
        yield
    finally:
        for number, action in old.items():
            signal.signal(number, action)


def _interrupt(number: int, frame: Any) -> None:
    raise KeyboardInterrupt(f"signal {number}")


STOPS: dict[int, Any] = {signal.SIGTERM: _interrupt, signal.SIGHUP: _interrupt}
"""The end of this program from outside (a closed terminal) must also delete the machine."""
HOLD: dict[int, Any] = {signal.SIGINT: signal.SIG_IGN, signal.SIGTERM: signal.SIG_IGN,
                        signal.SIGHUP: signal.SIG_IGN}
"""No signal cuts the delete."""


def _delete(machine: Machine, tools: Tools, name: str, zone: str, supplier: str) -> None:
    """Delete the machine, and read the list to see that it is gone. 3 tries."""
    why = "it is still in the list of the supplier"
    for turn in range(3):
        if turn:
            tools.sleep(10.0)
        try:
            machine.delete(name, zone)
            if all(m.name != name for m in machine.listed()):
                return
        except Exception as exc:  # noqa: BLE001 (each error means "try again, then tell")
            why = f"{type(exc).__name__}: {exc}"
    raise NotDeleted(
        f"the machine {name} ({supplier}, zone {zone}) is perhaps not deleted and costs money: "
        f"{why}. Delete it: python -m hydrosandbox_cfd cloud delete {name} --supplier {supplier}")


def has_work(task: Task) -> bool:
    """If a case has no result, or a machine of this task has no end in the record."""
    return bool(_todo(task)) or any(r["ended"] is None for r in _rents(task.work))


def wait(task: Task, on: Cloud, tools: Tools) -> None:
    """Run the cases with no result on rented machines, until each has a result or an error."""
    with _signals(STOPS):
        _wait(task, on, tools)


def _wait(task: Task, on: Cloud, tools: Tools) -> None:
    machine = tools.machine(on.supplier)
    work = task.work
    rents = _rents(work)
    there = {m.name: m for m in machine.listed()}
    for rent in rents:
        if rent["ended"] is None and rent["name"] not in there:
            # It ended while no task looked: count the time until now, or its longest time.
            rent["ended"] = min(tools.clock(), rent["started"] + 3600.0 * rent["hours"])
    _write_rents(work, rents)
    open_ = [r for r in rents if r["ended"] is None]
    others = sorted(set(there) - {r["name"] for r in open_})
    if others:
        tools.say(f"other machines of ours that exist and cost money: {', '.join(others)} "
                  "(python -m hydrosandbox_cfd cloud list)")
    for rent in open_:
        again = rent["started_run"] and (work / KEY).is_file() and there[rent["name"]].address
        try:
            if _use(task, machine, tools, rents, rent, there[rent["name"]] if again else None):
                return
        except HostLost as exc:
            tools.say(f"the machine {rent['name']} is lost ({exc})")

    losses = 0
    full: set[tuple[str, str]] = set()
    while todo := _todo(task):
        rent, offer, key = _new_rent(task, on, machine, tools, rents, todo, full)
        try:
            _use(task, machine, tools, rents, rent, None, offer, key, todo)
            return  # a case with an error does not run again in this `wait`: `outcomes` tells why
        except NoOffer as exc:
            full.add((offer.type, offer.zone))
            if len(full) >= FULL_ZONES:
                raise
            tools.say(f"no free machine ({exc}); the task tries another offer")
        except HostLost as exc:
            losses += 1
            if losses > MORE_RENTS:
                raise HostLost(f"{losses} machines were lost; the task stops ({exc})") from exc
            tools.say(f"the machine {rent['name']} is lost ({exc}); the task rents again")


def _new_rent(task: Task, on: Cloud, machine: Machine, tools: Tools,
              rents: list[dict[str, Any]], todo: list[int],
              full: set[tuple[str, str]]) -> tuple[dict[str, Any], Offer, str]:
    spent = _spent(rents, tools.clock())
    left = on.max_cost - spent
    offers = [o for o in machine.offers(on.spot) if (o.type, o.zone) not in full]
    choice = choose(offers, len(todo), _case_hours(task), on.cores)
    offer = choice.offer
    plan = (f"{len(todo)} cases on {offer.type} ({offer.cores} cores, zone {offer.zone}, "
            f"{offer.price_per_hour:.3f} for one hour): about {choice.hours:.1f} h, cost about "
            f"{choice.cost:.2f}, max_cost {on.max_cost:.2f}, spent {spent:.2f}")
    if choice.cost > left:
        raise TooExpensive(f"{plan}: the estimate is above the money that is left. Nothing is "
                           "rented")
    hours = left / (offer.price_per_hour * MARGIN)
    tools.say(plan)
    if machine.deletes_itself:
        tools.say(f"the supplier deletes the machine after {hours:.1f} h, also when this computer "
                  "is off")
    else:
        tools.say("this supplier does not delete a machine by itself: when this computer goes "
                  "off, the machine costs money until you delete it or the balance is zero")
    key = _new_key(task.work)
    rent = {"supplier": on.supplier, "name": f"{PREFIX}{secrets.token_hex(4)}",
            "zone": offer.zone, "type": offer.type, "price_per_hour": offer.price_per_hour,
            "started": tools.clock(), "hours": hours, "ended": None, "started_run": False}
    rents.append(rent)
    _write_rents(task.work, rents)
    return rent, offer, key


def _use(task: Task, machine: Machine, tools: Tools, rents: list[dict[str, Any]],
         rent: dict[str, Any], rented: Rented | None, offer: Offer | None = None,
         key: str = "", todo: Sequence[int] = ()) -> bool:
    """Work with one machine until its end, then delete it. `rented`: a machine whose run works
    already. With no `rented` and no `offer`, only delete it. True when a run came to its end."""
    work = task.work
    try:
        if rented is None and offer is None:
            return False
        if rented is None and offer is not None:
            rented = machine.rent(rent["name"], offer, key, rent["hours"])
            host = tools.host(rented, work / KEY)
            host.prepare(_manifest(task, offer, todo))
            host.start()
            rent["started_run"] = True
            _write_rents(work, rents)
        else:
            assert rented is not None
            host = tools.host(rented, work / KEY)
        _follow(task, host, tools, rent)
        return True
    finally:
        with _signals(HOLD):
            _delete(machine, tools, rent["name"], rent["zone"], rent["supplier"])
            rent["ended"] = tools.clock()
            _write_rents(work, rents)
            _drop_key(work)


def _manifest(task: Task, offer: Offer, todo: Sequence[int]) -> dict[str, Any]:
    """The `task.json` of the machine: the cases `todo` with the resource `Local`."""
    data = json.loads((task.work / "task.json").read_text())
    cores = min(offer.cores, len(todo), getattr(task.on, "cores", None) or len(todo))
    on = {"kind": "local", "cores": cores, "memory_gb": max(1, int(0.9 * offer.memory_gb))}
    return {**data, "on": on, "cases": [data["cases"][i] for i in todo]}


def _follow(task: Task, host: Host, tools: Tools, rent: dict[str, Any]) -> None:
    """Copy each finished case back until the run ends."""
    limit = rent["started"] + 3600.0 * rent["hours"] - RESERVE_S
    index = {task.folders[i].name: i for i in _todo(task)}
    copied: set[str] = set()
    last_turns = 3
    while True:
        works, finished = host.poll()
        for folder in finished:
            if folder in index and folder not in copied and _copy(task, host, index[folder]):
                copied.add(folder)
                host.trim(folder)
        if not works:
            last_turns -= 1
            if copied == set(index):
                return
            if set(finished) & set(index) <= copied or last_turns == 0:
                raise CloudError(f"the run on the machine ended with {len(index) - len(copied)} "
                                 f"cases that have no result here; its last lines:\n{host.log()}")
        if tools.clock() + POLL_S > limit:
            raise CostReached(
                f"the task came to max_cost {getattr(task.on, 'max_cost', 0.0):.2f}: the machine "
                f"is deleted, {len(_todo(task))} cases have no result")
        tools.sleep(POLL_S)


def _copy(task: Task, host: Host, i: int) -> bool:
    """Copy one case folder. True when the copy is whole: a result with the right key, or an
    error. The copy has another name until then, so a cut copy never counts."""
    folder = task.folders[i]
    part = folder.with_name(f".{folder.name}.part")
    shutil.rmtree(part, ignore_errors=True)
    try:
        host.fetch(folder.name, part)
        result = part / "result.json"
        if result.is_file():
            try:
                if CaseResult.from_json(result.read_text()).key != task.cases[i].key:
                    return False
            except (ValueError, TypeError, KeyError, AttributeError):
                return False
        elif not (part / "error.txt").is_file():
            return False
        shutil.rmtree(folder, ignore_errors=True)
        os.replace(part, folder)
        return True
    finally:
        shutil.rmtree(part, ignore_errors=True)
