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

import fcntl
import heapq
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
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol

if TYPE_CHECKING:
    from hydrosandbox_cfd.task import Task

PREFIX = "hs-cfd-"
"""The first letters of the name of each machine that we rent."""
SUPPLIERS = {"google": "hydrosandbox_cfd.google:GoogleMachine"}
"""The class of each supplier. It is imported only when a task uses it."""

SETUP_HOURS = 0.25
"""The time to start a machine and install OpenFOAM. A choice, not measured."""
MARGIN = 1.2
"""The price of an offer times this is the price that the rules use. A choice."""
NEAR = 1.25
"""Of the offers at this times the lowest cost or less, the fastest one is taken. A choice."""
FULL_ZONES = 5
"""How many offers with no free machine a task tries before it stops."""
MORE_RENTS = 3
"""How many times a task rents again after a lost machine."""
POLL_S = 60.0
RESERVE_S = 180.0
"""The machine is stopped this long before the cost limit: time to copy and to delete."""

LEAST_HOURS = 12.0
LONGEST = 5.0
"""The longest time of a machine is this times the estimate, `LEAST_HOURS` or more, and never more
than the money permits: a small task with a large `max_cost` must not leave a machine for days.
A choice."""
OFFLINE_S = 1800.0
"""A machine that is in the list of the supplier but does not answer is lost after this time. A
choice."""

RECORD = "cloud.json"
LOCK = "cloud.lock"
KEY = "cloud_key"


class CloudError(RuntimeError):
    """A task on a rented machine cannot start or cannot go on."""


class TooExpensive(CloudError):
    """The estimate is above the money that is left. Nothing is rented."""


class NoOffer(CloudError):
    """The supplier has no machine for this task (type, zone, quota)."""


class CostReached(CloudError):
    """The machine came to its longest time (from `max_cost`). It is deleted; the finished cases
    are here."""


class HostLost(CloudError):
    """The machine does not answer, or the supplier took it back."""


class OtherKey(CloudError):
    """A result is of another version of the package or of OpenFOAM."""


class NotDeleted(CloudError):
    """A machine is perhaps still there and costs money."""


@dataclass(frozen=True)
class Offer:
    """A machine that can be rented now: `cores` physical cores, the price of all (cores, memory,
    disk, address) for one hour in US dollars."""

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
    account: str
    """The account or project that pays: a machine is found again only there."""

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

    def prepare(self, manifest: dict[str, Any], seconds: float) -> None:
        """Wait for the login, send the code and the task, install the environment, all in
        `seconds` or less."""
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


def choose(offers: Sequence[Offer], case_hours: Sequence[float], cores: int | None) -> Choice:
    """The machine for cases that take `case_hours`, on one physical core each."""
    if not offers:
        raise NoOffer("the supplier has no machine for this task now (type, zone or quota)")
    found = []
    for offer in offers:
        hours = _all_hours(case_hours, min(offer.cores, cores or offer.cores)) + SETUP_HOURS
        found.append(Choice(offer, hours, hours * offer.price_per_hour * MARGIN))
    lowest = min(c.cost for c in found)
    return min((c for c in found if c.cost <= NEAR * lowest), key=lambda c: (c.hours, c.cost))


def _all_hours(case_hours: Sequence[float], cores: int) -> float:
    """The time of all the cases: each core takes the next case when it is free."""
    free = [0.0] * min(cores, len(case_hours))
    for hours in case_hours:
        heapq.heapreplace(free, free[0] + hours)
    return max(free)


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


def _hours(task: Task, todo: Sequence[int]) -> list[float]:
    """The time of each case of `todo`: its estimate, times the median of (time / estimate) of the
    finished cases."""
    walls = [getattr(o, "wall_s", 0.0) for o in task.outcomes()]  # an error has no time
    rates = [wall / (3600.0 * case.hours) for case, wall in zip(task.cases, walls, strict=True)
             if wall > 0.0]
    rate = statistics.median(rates) if rates else 1.0
    return [rate * task.cases[i].hours for i in todo]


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
    # A signal that this program ignores stays ignored (`nohup`).
    old = {number: signal.signal(number, action) for number, action in change.items()
           if signal.getsignal(number) is not signal.SIG_IGN}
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


def _delete(machine: Machine, tools: Tools, rent: dict[str, Any], looks: int) -> None:
    """Delete the machine, and read the list `looks` times, 10 s apart, to see that it is not
    there. 3 tries."""
    name = rent["name"]
    why = "it is still in the list of the supplier"
    for turn in range(3):
        if turn:
            tools.sleep(10.0)
        try:
            machine.delete(name, rent["zone"])
            for look in range(looks):
                if look:
                    tools.sleep(10.0)
                if any(m.name == name for m in machine.listed()):
                    break
            else:
                return
        except Exception as exc:  # noqa: BLE001 (each error means "try again, then tell")
            why = f"{type(exc).__name__}: {exc}"
    raise NotDeleted(
        f"the machine {name} ({rent['supplier']}, {rent['account']}, zone {rent['zone']}) is "
        f"perhaps not deleted and costs money: {why}. Delete it: python -m hydrosandbox_cfd "
        f"cloud delete {name} --supplier {rent['supplier']}")


def open_rents(work: Path) -> list[str]:
    """A line for each machine of the folder that has no end in the record (no login needed)."""
    return [f"the machine {r['name']} ({r['supplier']}, {r['account']}, zone {r['zone']}) of "
            f"{work} has no end in {RECORD}: it perhaps works and costs money"
            for r in _rents(work) if r["ended"] is None]


def has_work(task: Task) -> bool:
    """If a case has no result, or a machine of this task has no end in the record."""
    return bool(task.unfinished()) or bool(open_rents(task.work))


def wait(task: Task, on: Cloud, tools: Tools) -> None:
    """Run the cases with no result on rented machines, until each has a result or an error.
    One `wait` at a time for one folder: a second one is refused."""
    with open(task.work / LOCK, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise CloudError(f"another program works on this folder: {task.work}") from exc
        with _signals(STOPS):
            _Run(task, on, tools).wait()


class _Run:
    """One `wait` of a task."""

    def __init__(self, task: Task, on: Cloud, tools: Tools):
        self.task, self.on, self.tools = task, on, tools
        self.work = task.work
        self.machine = tools.machine(on.supplier)
        self.rents = _rents(task.work)
        self.failed: set[int] = set()
        """The cases that gave an error on a machine in this `wait`: they do not run again."""
        self.full: set[tuple[str, str]] = set()
        """(type, zone) of the offers with no free machine."""

    def _todo(self) -> list[int]:
        return [i for i in self.task.unfinished() if i not in self.failed]

    def _save(self) -> None:
        _write_rents(self.work, self.rents)

    def wait(self) -> None:
        there = {m.name: m for m in self.machine.listed()}
        open_ = self._open(there)
        others = sorted(set(there) - {r["name"] for r in open_})
        if others:
            self.tools.say(f"other machines of ours that exist and cost money: "
                           f"{', '.join(others)} (python -m hydrosandbox_cfd cloud list)")
        for rent in open_:
            rented = there[rent["name"]]
            again = rent["started_run"] and (self.work / KEY).is_file() and rented.address
            try:
                self._use(rent, partial(self._host, rented) if again else None)
            except HostLost as exc:
                self.tools.say(f"the machine {rent['name']} is lost ({exc})")

        losses = 0
        while todo := self._todo():
            rent, offer, key = self._new_rent(todo)
            try:
                self._use(rent, partial(self._begin, rent, offer, key, todo))
            except NoOffer as exc:
                self.full.add((offer.type, offer.zone))
                if len(self.full) >= FULL_ZONES:
                    raise
                self.tools.say(f"no free machine ({exc}); the task tries another offer")
            except HostLost as exc:
                losses += 1
                if losses > MORE_RENTS:
                    raise HostLost(f"{losses} machines were lost; the task stops ({exc})") from exc
                self.tools.say(f"the machine {rent['name']} is lost ({exc}); the task rents again")

    def _open(self, there: dict[str, Rented]) -> list[dict[str, Any]]:
        """The machines of the record that exist. A machine that is not in the list has ended."""
        for rent in self.rents:
            if rent["ended"] is not None:
                continue
            if (rent["supplier"], rent["account"]) != (self.on.supplier, self.machine.account):
                raise CloudError(
                    f"the machine {rent['name']} of this folder is at {rent['supplier']}, "
                    f"{rent['account']}, and has no end in {RECORD}; the login is now at "
                    f"{self.on.supplier}, {self.machine.account}. Log in there first")
            if rent["name"] not in there:
                # It ended while no task looked: count the time until now, or its longest time.
                rent["ended"] = min(self.tools.clock(), rent["started"] + 3600.0 * rent["hours"])
                self.tools.say(f"the machine {rent['name']} is not in the list of the supplier: "
                               "it ended while no task looked")
        self._save()
        return [r for r in self.rents if r["ended"] is None]

    def _new_rent(self, todo: list[int]) -> tuple[dict[str, Any], Offer, str]:
        """Choose a machine, check the money and write its name in the record."""
        on, say = self.on, self.tools.say
        spent = _spent(self.rents, self.tools.clock())
        left = on.max_cost - spent
        offers = [o for o in self.machine.offers(on.spot) if (o.type, o.zone) not in self.full]
        choice = choose(offers, _hours(self.task, todo), on.cores)
        offer = choice.offer
        plan = (f"{len(todo)} cases on {offer.type} ({offer.cores} cores, zone {offer.zone}, "
                f"{offer.price_per_hour:.3f} $ for one hour): about {choice.hours:.1f} h, cost "
                f"about {choice.cost:.2f} $, max_cost {on.max_cost:.2f}, spent {spent:.2f}")
        if choice.cost > left:
            raise TooExpensive(f"{plan}: the estimate is above the money that is left. Nothing "
                               "is rented")
        hours = min(left / (offer.price_per_hour * MARGIN),
                    max(LEAST_HOURS, LONGEST * choice.hours))
        say(plan)
        if self.machine.deletes_itself:
            say(f"the supplier deletes the machine after {hours:.1f} h, also when this computer "
                "is off")
        else:
            say("this supplier does not delete a machine by itself: when this computer goes "
                "off, the machine costs money until you delete it or the balance is zero")
        key = _new_key(self.work)
        rent = {"supplier": on.supplier, "account": self.machine.account,
                "name": f"{PREFIX}{secrets.token_hex(4)}", "zone": offer.zone,
                "type": offer.type, "price_per_hour": offer.price_per_hour,
                "started": self.tools.clock(), "hours": hours, "ended": None,
                "started_run": False,
                "cases": [self.task.folders[i].name for i in todo]}
        self.rents.append(rent)
        self._save()
        return rent, offer, key

    def _host(self, rented: Rented) -> Host:
        return self.tools.host(rented, self.work / KEY)

    def _begin(self, rent: dict[str, Any], offer: Offer, key: str, todo: Sequence[int]) -> Host:
        """Rent the machine and start the run."""
        host = self._host(self.machine.rent(rent["name"], offer, key, rent["hours"]))
        host.prepare(_manifest(self.task, offer, todo), self._limit(rent) - self.tools.clock())
        host.start()
        rent["started_run"] = True
        self._save()
        return host

    @staticmethod
    def _limit(rent: dict[str, Any]) -> float:
        """The time at which the work on the machine stops."""
        return rent["started"] + 3600.0 * rent["hours"] - RESERVE_S

    def _use(self, rent: dict[str, Any], begin: Callable[[], Host] | None) -> None:
        """Work with one machine until its end, then delete it. `begin` gives its host with a run
        that works; `None`: only delete the machine."""
        looks = 3  # a machine can come in the list after a request with a lost answer
        try:
            if begin is not None:
                host = begin()
                looks = 1
                self._follow(host, rent)
        except NoOffer:
            looks = 1
            raise
        finally:
            with _signals(HOLD):
                _delete(self.machine, self.tools, rent, looks)
                rent["ended"] = self.tools.clock()
                self._save()
                _drop_key(self.work)

    def _follow(self, host: Host, rent: dict[str, Any]) -> None:
        """Copy each finished case back until the run ends."""
        clock, limit = self.tools.clock, self._limit(rent)
        copies = _Copies(self.task, rent["cases"], host, self.tools.say, self.failed)
        last_turns = 3
        answered = clock()
        while True:
            try:
                works = copies.turn()
                answered = clock()
            except HostLost as exc:
                if clock() - answered > OFFLINE_S or not self._exists(rent["name"]):
                    raise
                if answered + POLL_S > clock():
                    self.tools.say(f"no answer of the machine ({exc}); the task tries again")
                works = True
            if copies.complete:
                return
            if not works:
                last_turns -= 1
                if copies.all_listed_are_here or last_turns == 0:
                    raise CloudError(f"the run on the machine ended with {copies.missing()}; its "
                                     f"last lines:\n{host.log()}")
            if clock() + POLL_S > limit:
                raise CostReached(
                    f"the machine is at its longest time ({rent['hours']:.1f} h, max_cost "
                    f"{self.on.max_cost:.2f}) and is deleted: {copies.missing()}. A new `wait` "
                    "goes on, if money is left")
            try:
                self.tools.sleep(POLL_S)
            except KeyboardInterrupt:
                with suppress(Exception):
                    copies.turn()
                raise

    def _exists(self, name: str) -> bool:
        """If the machine is in the list of the supplier. No answer of the supplier means that
        the network here has a fault: then the machine perhaps works."""
        try:
            return any(m.name == name and m.address for m in self.machine.listed())
        except Exception:  # noqa: BLE001 (each error is "no answer")
            return True


class _Copies:
    """The cases of one machine and which of them are here."""

    def __init__(self, task: Task, sent: Sequence[str], host: Host,
                 say: Callable[[str], None], failed: set[int]):
        self.task, self.host, self.say, self.failed = task, host, say, failed
        self.index = {task.folders[i].name: i for i in task.unfinished()
                      if task.folders[i].name in sent}
        self.here: set[str] = set()
        self.listed: set[str] = set()
        self.why: dict[str, str] = {}

    @property
    def complete(self) -> bool:
        return self.here == set(self.index)

    @property
    def all_listed_are_here(self) -> bool:
        return self.listed <= self.here

    def missing(self) -> str:
        lost = [name for name in self.index if name not in self.here]
        reasons = "".join(f"; {name}: {self.why[name]}" for name in lost if name in self.why)
        return f"{len(lost)} cases that have no result here{reasons}"

    def turn(self) -> bool:
        """Copy the cases that finished since the last turn. True when the run works."""
        works, finished = self.host.poll()
        self.listed = set(finished) & set(self.index)
        for name in sorted(self.listed - self.here):
            try:
                found = _copy(self.task, self.host, self.index[name])
            except (HostLost, OtherKey):
                raise
            except CloudError as exc:
                self.why[name] = str(exc)
                continue
            self.here.add(name)
            if found == "error":
                self.failed.add(self.index[name])
            try:
                self.host.trim(name)
            except HostLost:
                raise
            except CloudError as exc:
                self.say(f"the machine keeps the files of {name}: {exc}")
        return works


def _manifest(task: Task, offer: Offer, todo: Sequence[int]) -> dict[str, Any]:
    """The `task.json` of the machine: the cases `todo` with the resource `Local`."""
    data = json.loads((task.work / "task.json").read_text())
    cores = min(offer.cores, len(todo), getattr(task.on, "cores", None) or len(todo))
    on = {"kind": "local", "cores": cores, "memory_gb": max(1, int(0.9 * offer.memory_gb))}
    return {**data, "on": on, "cases": [data["cases"][i] for i in todo]}


def _copy(task: Task, host: Host, i: int) -> str:
    """Copy one case folder: "result" or "error". The copy has another name until it is whole, so
    a cut copy never counts. Raises `CloudError` for a copy that is not whole, and `OtherKey`."""
    folder = task.folders[i]
    part = folder.with_name(f".{folder.name}.part")
    shutil.rmtree(part, ignore_errors=True)
    try:
        host.fetch(folder.name, part)
        result, error = part / "result.json", part / "error.txt"
        if result.is_file():
            try:
                key = task.read_result(i, result).key
            except ValueError as exc:
                raise CloudError(f"the copy of {exc}") from exc
            if key != task.cases[i].key:
                raise OtherKey(f"the result of {folder.name} has another key ({key[:12]}) than "
                               f"the case here ({task.cases[i].key[:12]}): the versions of the "
                               "package or of OpenFOAM are different")
        elif not error.is_file():
            raise CloudError("the copy has no result.json and no error.txt")
        elif (folder / "error.txt").is_file() and (
                (folder / "error.txt").read_bytes() == error.read_bytes()):
            return "error"  # it is here already, with its logs; the machine has them no more
        found = "result" if result.is_file() else "error"
        shutil.rmtree(folder, ignore_errors=True)
        os.replace(part, folder)
        return found
    finally:
        shutil.rmtree(part, ignore_errors=True)
