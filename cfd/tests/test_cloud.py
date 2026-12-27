"""The rules of a task on a rented machine: the choice, the money, a lost machine, the delete.

Two false suppliers stand in for the real ones: one deletes its machine at the run time that we
give (as Google), one does not (as Verda). A false host stands in for ssh. A false clock makes
each poll 60 s. No test here uses the network, OpenFOAM or systemd."""

import dataclasses
import json
import signal
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from hydrosandbox_cfd import cloud, foam
from hydrosandbox_cfd.__main__ import main
from hydrosandbox_cfd.case import CaseResult
from hydrosandbox_cfd.cloud import Cloud, HostLost, NotDeleted, Offer, Rented, TooExpensive
from hydrosandbox_cfd.task import CaseFailed, Local, attach, submit

from .test_task import cases, cavitating, synthetic

CHEAP = Offer("small-4", "zone-a", cores=4, memory_gb=16.0, price_per_hour=0.10, spot=True)
LARGE = Offer("large-40", "zone-a", cores=40, memory_gb=160.0, price_per_hour=1.00, spot=True)


@pytest.fixture(autouse=True)
def no_openfoam(monkeypatch):
    monkeypatch.setattr(foam, "openfoam_version", lambda: "OpenFOAM-v2412 (2412), build v2412")


@dataclass
class World:
    """A clock, the machines of a false supplier, and what the hosts do."""

    folder: Path
    deletes_itself: bool = True
    offers_: tuple[Offer, ...] = (CHEAP,)
    now: float = 1000.0
    machines: dict[str, Rented] = field(default_factory=dict)
    rents: list[tuple[str, Offer, float]] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    lost_after: list[int] = field(default_factory=list)  # for each rent: the polls until a loss
    delete_fails: bool = False
    rent_stops: BaseException | None = None
    run_stops: BaseException | None = None
    fail: float | None = None  # the incidence of a case that fails on the machine
    half: bool = False         # the first copy of each result is cut
    never_ends: bool = False
    ends_early: bool = False
    bad_copies: int = 0        # this many copies do not read
    bad_trims: bool = False
    faults: list[int] = field(default_factory=list)  # the polls with no network
    late: Rented | None = None  # a machine that comes in the list 15 s after a failed rent
    late_at: float = 0.0
    other_key: bool = False
    full: set[str] = field(default_factory=set)  # the zones with no free machine
    said: list[str] = field(default_factory=list)
    hosts: list[FalseHost] = field(default_factory=list)

    # the supplier
    supplier = "false"
    account = "account-1"
    user = "hs"

    def offers(self, spot: bool) -> list[Offer]:
        return [o for o in self.offers_ if o.spot == spot]

    def rent(self, name, offer, public_key, hours) -> Rented:
        self.rents.append((name, offer, hours))
        if offer.zone in self.full:
            raise cloud.NoOffer(f"{offer.zone} is full")
        machine = Rented(name, offer.zone, "192.0.2.1")
        if self.late_at:
            self.late, self.late_at = machine, self.now + 15.0
            raise RuntimeError("the answer is lost")
        self.machines[name] = machine
        if self.rent_stops:
            raise self.rent_stops
        return machine

    def listed(self) -> list[Rented]:
        if self.late and self.now >= self.late_at:
            self.machines[self.late.name], self.late = self.late, None
        return list(self.machines.values())

    def delete(self, name, zone) -> None:
        self.deleted.append(name)
        if not self.delete_fails:
            self.machines.pop(name, None)

    # the clock and the host
    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def host(self, machine: Rented, key: Path) -> FalseHost:
        assert key.is_file() and key.stat().st_mode & 0o77 == 0
        old = [h for h in self.hosts if h.machine.name == machine.name]
        self.hosts.append(old[0] if old else FalseHost(self, machine))
        return self.hosts[-1]

    def tools(self) -> cloud.Tools:
        return cloud.Tools(machine=lambda supplier: self, host=self.host, sleep=self.sleep,
                           clock=lambda: self.now, say=self.said.append)


class FalseHost:
    """Runs one case at each poll, on disk in `world.folder/<machine>`."""

    def __init__(self, world: World, machine: Rented):
        self.world, self.machine = world, machine
        n = len(world.hosts)
        self.lost_after = world.lost_after[n] if n < len(world.lost_after) else None
        self.polls = 0
        self.cut: set[str] = set()
        self.trimmed: list[str] = []
        self.started = False
        self.prepared = 0
        self.disk = world.folder / machine.name
        self.cores = next(o.cores for name, o, _ in reversed(world.rents) if name == machine.name)

    def prepare(self, manifest, seconds: float) -> None:
        assert seconds > 0.0
        self.prepared += 1
        self.disk.mkdir(parents=True)
        (self.disk / "task.json").write_text(json.dumps(manifest))
        self.task = attach(self.disk)
        assert self.task.on == Local(cores=min(self.cores, len(self.task.cases)),
                                     memory_gb=14)

    def start(self) -> None:
        self.started = True

    def poll(self) -> tuple[bool, list[str]]:
        self.polls += 1
        if self.polls in self.world.faults:
            raise HostLost("no route")
        if self.world.run_stops and self.polls == 2:
            raise self.world.run_stops
        gone = self.machine.name not in self.world.machines
        if gone or (self.lost_after is not None and self.polls > self.lost_after):
            self.world.machines.pop(self.machine.name, None)
            raise HostLost("no answer")
        done = self._done()
        if self.world.ends_early and done:
            return False, done
        if len(done) < len(self.task.cases) and not self.world.never_ends:
            case, folder = self.task.cases[len(done)], self.task.folders[len(done)]
            folder.mkdir()
            if case.alpha_deg == self.world.fail:
                (folder / "error.txt").write_text("OpenFoamFailed: simpleFoam failed")
            else:
                result = synthetic(case)
                if self.world.other_key:
                    result = dataclasses.replace(result, key="0" * 64)
                (folder / "result.json").write_text(result.to_json())
            done = self._done()
        return len(done) < len(self.task.cases), done

    def _done(self) -> list[str]:
        return [f.name for f in self.task.folders if f.exists()]

    def trim(self, folder: str) -> None:
        if self.world.bad_trims:
            raise cloud.CloudError("rm failed")
        self.trimmed.append(folder)

    def log(self) -> str:
        return "the last line of the run"

    def fetch(self, folder: str, into: Path) -> None:
        if self.world.bad_copies:
            self.world.bad_copies -= 1
            raise cloud.CloudError("the copy does not read")
        into.mkdir(parents=True)
        for file in (self.disk / folder).iterdir():
            text = file.read_text()
            if self.world.half and folder not in self.cut:
                text = text[: len(text) // 2]
            (into / file.name).write_text(text)
        self.cut.add(folder)


def start(world: World, tmp_path: Path, n: int = 3, **on) -> tuple:
    on.setdefault("max_cost", 5.0)
    task = submit(cases(n), on=Cloud(**on), work=tmp_path / "w", tools=world.tools())
    return task, json.loads((tmp_path / "w/task.json").read_text())


@pytest.fixture
def world(tmp_path) -> World:
    return World(tmp_path / "remote")


def test_a_cloud_task_gives_the_results_of_a_local_one_and_deletes_its_machine(world, tmp_path):
    task, manifest = start(world, tmp_path)
    assert manifest["on"] == {"kind": "cloud", "max_cost": 5.0, "cores": None, "spot": True,
                              "supplier": "google"}
    task.wait()
    assert [r.case["alpha_deg"] for r in task.results()] == [0.0, 0.5, 1.0]
    assert len(world.rents) == 1 and world.machines == {}
    name, offer, hours = world.rents[0]
    assert name.startswith("hs-cfd-") and offer is CHEAP
    assert hours == cloud.LEAST_HOURS  # less than 5 $ permit (41.7 h)
    assert not list((tmp_path / "w").glob("*key*"))
    task.wait()  # all is finished: no second machine
    assert len(world.rents) == 1


def test_only_the_cases_with_no_result_go_to_the_machine(world, tmp_path):
    task, _ = start(world, tmp_path)
    task.folders[1].mkdir()
    (task.folders[1] / "result.json").write_text(synthetic(task.cases[1]).to_json())
    task.wait()
    assert [c.alpha_deg for c in world.hosts[0].task.cases] == [0.0, 1.0]
    assert len(task.results()) == 3


def test_max_cost_has_no_default_and_must_be_above_0():
    with pytest.raises(TypeError):
        Cloud()  # pyright: ignore[reportCallIssue]
    for bad in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="max_cost"):
            Cloud(max_cost=bad)
    with pytest.raises(ValueError, match="supplier 'x' is not known; known: google"):
        Cloud(max_cost=1.0, supplier="x")


def test_an_estimate_above_max_cost_rents_nothing(world, tmp_path):
    task, _ = start(world, tmp_path, n=30, max_cost=0.5)
    with pytest.raises(TooExpensive, match=r"30 cases .* max_cost 0\.50"):
        task.wait()
    assert world.rents == [] and world.deleted == []


def test_no_offer_rents_nothing(world, tmp_path):
    task, _ = start(world, tmp_path, spot=False)
    with pytest.raises(cloud.NoOffer, match="no machine"):
        task.wait()
    assert world.rents == []


def test_a_large_task_takes_a_fast_machine_and_a_small_one_a_small_machine():
    slow = Offer("one", "z", cores=1, memory_gb=4.0, price_per_hour=0.025, spot=True)
    offers = [slow, CHEAP, LARGE]
    assert cloud.choose(offers, [1.4] * 1752, cores=None).offer is LARGE
    assert cloud.choose(offers, [1.4], cores=None).offer is slow
    # `cores` is a limit of the cases at the same time
    assert cloud.choose([LARGE], [1.0] * 40, cores=20).hours == pytest.approx(
        2.0 + cloud.SETUP_HOURS)


def test_the_time_of_a_machine_is_that_of_its_cases_one_after_the_other():
    """Two cores: 10 h on one, then 3 + 3 + 3 h on the other."""
    two = dataclasses.replace(CHEAP, cores=2)
    assert cloud.choose([two], [10.0, 3.0, 3.0, 3.0], cores=None).hours == pytest.approx(
        10.0 + cloud.SETUP_HOURS)
    assert cloud.choose([two], [3.0, 3.0, 3.0, 10.0], cores=None).hours == pytest.approx(
        13.0 + cloud.SETUP_HOURS)


def test_a_cavitating_case_has_the_time_of_its_mesh_until_one_is_finished(world, tmp_path):
    fine, coarse = cavitating(0.661, f=1.0)[0], cavitating(0.661, f=2.0)[0]
    assert fine.hours == pytest.approx(8.0 * coarse.hours)
    task = submit([fine, coarse, *cavitating(0.505, f=2.0)], on=Cloud(max_cost=9.0),
                  work=tmp_path / "w", tools=world.tools())
    assert cloud._hours(task, [0, 1, 2]) == [fine.hours, coarse.hours, coarse.hours]
    # a finished case that took half its estimate halves the others
    task.folders[1].mkdir()
    done = dataclasses.replace(synthetic(coarse), wall_s=1800.0 * coarse.hours)
    (task.folders[1] / "result.json").write_text(done.to_json())
    assert cloud._hours(task, [0, 2]) == pytest.approx([0.5 * fine.hours, 0.5 * coarse.hours])


def test_a_cloud_task_brings_the_cavitating_results(world, tmp_path):
    task = submit(cavitating(0.661, 0.505), on=Cloud(max_cost=9.0), work=tmp_path / "w",
                  tools=world.tools())
    task.wait()
    assert [r.case["k"] for r in task.results()] == [0.661, 0.505]
    assert world.machines == {}


def test_two_tasks_have_two_machines_at_the_same_time_inside_one_quota(world, tmp_path):
    """The quota of 12 cores: the first task takes 8, the second one the 4 that are left. Each
    task deletes its own machine only."""
    sizes = [dataclasses.replace(CHEAP, type=f"t-{n}", cores=n, price_per_hour=0.01 * n)
             for n in (4, 8)]
    used = {}
    world.offers = lambda spot: [
        o for o in sizes if o.cores <= 12 - sum(used[m] for m in world.machines)]
    rent = world.rent

    def counted(name, offer, public_key, hours):
        used[name] = offer.cores
        return rent(name, offer, public_key, hours)

    world.rent = counted
    first = submit(cavitating(*(0.3 + 0.1 * i for i in range(8))), on=Cloud(max_cost=9.0),
                   work=tmp_path / "a", tools=world.tools())
    second = submit(cavitating(0.5, 0.6, 0.7, 0.8, f=1.41), on=Cloud(max_cost=9.0),
                    work=tmp_path / "b", tools=world.tools())
    at_once = []

    def sleep(seconds):
        world.now += seconds
        if len(world.rents) == 1:  # the first machine works: now the second task starts
            second.wait()
            at_once.append(set(world.machines))

    first.tools = dataclasses.replace(world.tools(), sleep=sleep)
    first.wait()
    (one, big, _), (two, small, _) = world.rents
    assert (big.cores, small.cores) == (8, 4)
    assert at_once == [{one}]  # the second task deleted its machine and left the first one
    assert world.deleted == [two, one] and world.machines == {}
    assert len(first.results()) == 8 and len(second.results()) == 4
    assert any("other machines of ours" in line and one in line for line in world.said)


@pytest.mark.parametrize("stop", [RuntimeError("no"), KeyboardInterrupt()])
@pytest.mark.parametrize("where", ["rent_stops", "run_stops"])
def test_the_machine_is_deleted_after_an_error_and_after_ctrl_c(world, tmp_path, stop, where):
    setattr(world, where, stop)
    task, _ = start(world, tmp_path)
    with pytest.raises(type(stop)):
        task.wait()
    assert len(world.rents) == 1 and world.machines == {}
    assert world.deleted == [world.rents[0][0]]


def test_a_delete_that_fails_is_an_error_with_the_name(world, tmp_path):
    world.delete_fails = True
    task, _ = start(world, tmp_path)
    with pytest.raises(NotDeleted, match="cloud delete hs-cfd-") as caught:
        task.wait()
    assert world.rents[0][0] in str(caught.value)
    assert len(world.deleted) == 3  # it tried 3 times
    assert len(task.results()) == 3  # the results are here all the same


def test_a_lost_machine_is_rented_again_and_only_the_other_cases_run(world, tmp_path):
    world.lost_after = [1]
    task, _ = start(world, tmp_path)
    task.wait()
    assert len(world.rents) == 2 and world.machines == {}
    assert [c.alpha_deg for c in world.hosts[-1].task.cases] == [0.5, 1.0]
    assert len(task.results()) == 3


def test_a_machine_that_is_always_lost_stops_after_3_more_rents(world, tmp_path):
    world.lost_after = [0] * 9
    task, _ = start(world, tmp_path)
    with pytest.raises(HostLost, match="4 machines"):
        task.wait()
    assert len(world.rents) == 4 and world.machines == {}


@pytest.mark.parametrize("deletes_itself", [True, False])
def test_the_cost_limit_deletes_the_machine_and_keeps_the_finished_cases(tmp_path, deletes_itself):
    world = World(tmp_path / "remote", deletes_itself=deletes_itself, never_ends=True)
    task, _ = start(world, tmp_path, n=2, max_cost=1.0)
    with pytest.raises(cloud.CostReached, match=r"max_cost 1\.00"):
        task.wait()
    assert world.machines == {} and len(world.rents) == 1
    spent = (world.now - 1000.0) / 3600 * CHEAP.price_per_hour * cloud.MARGIN
    assert spent <= 1.0
    with pytest.raises(TooExpensive, match="spent"):  # a second wait has no money left
        task.wait()


def test_the_text_before_the_rent_says_what_a_supplier_with_no_end_time_costs(tmp_path):
    for deletes_itself in (True, False):
        world = World(tmp_path / f"r{deletes_itself}", deletes_itself=deletes_itself)
        task = submit(cases(1), on=Cloud(max_cost=1.0), work=tmp_path / f"w{deletes_itself}",
                      tools=world.tools())
        task.wait()
        text = "\n".join(world.said)
        assert "small-4" in text and "max_cost 1.00" in text
        assert ("costs money until" in text) == (not deletes_itself)


def test_a_wait_after_a_crash_goes_on_with_the_same_machine(world, tmp_path):
    task, _ = start(world, tmp_path)

    class Crash(BaseException):
        pass

    # A crash of this computer: no `finally` runs. The false delete does nothing.
    world.run_stops, world.delete_fails = Crash(), True
    with pytest.raises((Crash, NotDeleted)):
        task.wait()
    doc = json.loads((tmp_path / "w/cloud.json").read_text())
    doc["rents"][-1]["ended"] = None
    (tmp_path / "w/cloud.json").write_text(json.dumps(doc))
    (tmp_path / "w/cloud_key").write_text("key")
    (tmp_path / "w/cloud_key").chmod(0o600)
    world.run_stops, world.delete_fails = None, False

    again = attach(tmp_path / "w", tools=world.tools())
    assert again.on == Cloud(max_cost=5.0)
    again.wait()
    assert len(world.rents) == 1 and world.hosts[0].prepared == 1
    assert len(again.results()) == 3 and world.machines == {}


def test_a_case_that_fails_on_the_machine_has_its_error_here(world, tmp_path):
    world.fail = 0.5
    task, _ = start(world, tmp_path)
    task.wait()
    found = task.outcomes()
    assert isinstance(found[1], CaseFailed) and "simpleFoam failed" in found[1].reason
    assert isinstance(found[0], CaseResult) and isinstance(found[2], CaseResult)
    assert len(world.rents) == 1


def test_a_result_that_is_cut_in_the_copy_does_not_count_and_is_copied_again(world, tmp_path):
    world.half = True
    task, _ = start(world, tmp_path)
    task.wait()
    assert len(task.results()) == 3
    assert not list((tmp_path / "w").glob(".*part*"))


def test_other_machines_with_our_prefix_are_shown_and_not_deleted(world, tmp_path):
    world.machines["hs-cfd-old"] = Rented("hs-cfd-old", "zone-b", "192.0.2.9")
    task, _ = start(world, tmp_path)
    task.wait()
    assert "hs-cfd-old" in "\n".join(world.said)
    assert "hs-cfd-old" in world.machines and "hs-cfd-old" not in world.deleted


def test_the_money_of_a_lost_machine_counts(world, tmp_path):
    world.lost_after = [1]
    task, _ = start(world, tmp_path, max_cost=1.0)
    task.wait()
    assert world.rents[0][2] == pytest.approx(1.0 / (0.10 * cloud.MARGIN))
    assert world.rents[1][2] < world.rents[0][2]


def test_a_large_task_gets_the_time_that_its_money_permits(world, tmp_path):
    task, _ = start(world, tmp_path, n=30, max_cost=5.0)
    task.wait()
    assert world.rents[0][2] == pytest.approx(5.0 / (0.10 * cloud.MARGIN))


def test_a_bad_copy_or_a_failed_trim_does_not_end_the_task(world, tmp_path):
    world.bad_copies, world.bad_trims = 3, True
    task, _ = start(world, tmp_path)
    task.wait()
    assert len(task.results()) == 3 and len(world.rents) == 1


def test_a_copy_that_never_reads_is_told_with_its_folder(world, tmp_path):
    world.bad_copies = 10**6
    task, _ = start(world, tmp_path, n=1)
    with pytest.raises(cloud.CloudError, match="00_NACA.*the copy does not read"):
        task.wait()
    assert world.machines == {}


def test_a_network_fault_here_keeps_the_machine(world, tmp_path):
    world.faults = list(range(2, 12))  # 10 min with no network
    task, _ = start(world, tmp_path)
    task.wait()
    assert len(world.rents) == 1 and len(task.results()) == 3


def test_a_machine_that_is_in_the_list_but_never_answers_is_lost_after_a_time(world, tmp_path):
    world.faults = list(range(1, 10**4))
    task, _ = start(world, tmp_path)
    with pytest.raises(HostLost, match="4 machines"):
        task.wait()
    assert world.machines == {}


def test_a_second_wait_at_the_same_time_is_refused(world, tmp_path):
    task, _ = start(world, tmp_path)
    found = []

    def second(seconds):
        world.now += seconds
        if not found:
            with pytest.raises(cloud.CloudError, match="works on this folder") as caught:
                attach(tmp_path / "w", tools=world.tools()).wait()
            found.append(caught)

    task.tools = dataclasses.replace(world.tools(), sleep=second)
    task.wait()
    assert found and len(world.rents) == 1 and len(task.results()) == 3


def test_nohup_is_respected(world, tmp_path):
    task, _ = start(world, tmp_path)
    old = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        def hang_up(seconds):
            world.now += seconds
            signal.raise_signal(signal.SIGHUP)

        task.tools = dataclasses.replace(world.tools(), sleep=hang_up)
        task.wait()
    finally:
        signal.signal(signal.SIGHUP, old)
    assert len(task.results()) == 3


def test_a_result_with_another_key_stops_at_once(world, tmp_path):
    world.other_key, world.never_ends = True, False
    task, _ = start(world, tmp_path)
    with pytest.raises(cloud.CloudError, match="another key"):
        task.wait()
    assert world.hosts[0].polls == 1 and world.machines == {}


def open_rent(tmp_path, **values) -> None:
    rent = {"supplier": "google", "account": "account-1", "name": "hs-cfd-old", "zone": "z",
            "type": "t", "price_per_hour": 0.1, "started": 900.0, "hours": 1.0, "ended": None,
            "started_run": True, "cases": []}
    (tmp_path / "w/cloud.json").write_text(json.dumps({"rents": [{**rent, **values}]}))


def test_an_open_rent_of_another_account_is_refused(world, tmp_path):
    task, _ = start(world, tmp_path)
    open_rent(tmp_path, account="account-2")
    with pytest.raises(cloud.CloudError, match="hs-cfd-old .*account-2"):
        task.wait()
    assert world.rents == []


def test_an_open_rent_that_is_not_in_the_list_is_told(world, tmp_path):
    task, _ = start(world, tmp_path)
    open_rent(tmp_path)
    task.wait()
    assert "hs-cfd-old" in "\n".join(world.said) and len(task.results()) == 3


def test_a_local_task_tells_an_open_rent_of_its_folder(tmp_path, capsys):
    task = submit(cases(1), on=Local(cores=1), work=tmp_path / "w")
    open_rent(tmp_path)
    task.folders[0].mkdir()
    (task.folders[0] / "result.json").write_text(synthetic(task.cases[0]).to_json())
    task.wait()
    assert "hs-cfd-old" in capsys.readouterr().err


def test_a_machine_that_comes_after_a_lost_answer_is_deleted(world, tmp_path):
    world.late_at = 1.0
    task, _ = start(world, tmp_path)
    with pytest.raises(RuntimeError, match="answer is lost"):
        task.wait()
    assert world.late is None and world.machines == {}


def test_a_failed_case_does_not_run_again_after_a_lost_machine(world, tmp_path):
    world.fail, world.lost_after = 0.0, [1]
    task, _ = start(world, tmp_path)
    task.wait()
    assert [c.alpha_deg for c in world.hosts[-1].task.cases] == [0.5, 1.0]
    assert len(world.rents) == 2


def test_ctrl_c_copies_what_is_finished_before_the_delete(world, tmp_path):
    task, _ = start(world, tmp_path)

    def stop(seconds):
        raise KeyboardInterrupt

    task.tools = dataclasses.replace(world.tools(), sleep=stop)
    with pytest.raises(KeyboardInterrupt):
        task.wait()
    # one result at the poll before the stop, one more at the last poll
    assert sum(isinstance(o, CaseResult) for o in task.outcomes()) == 2
    assert world.machines == {}


def test_a_resume_keeps_the_logs_of_a_failed_case(world, tmp_path, monkeypatch):
    test_a_wait_after_a_crash_goes_on_with_the_same_machine(world, tmp_path)
    task = attach(tmp_path / "w", tools=world.tools())
    folder = task.folders[0]
    (folder / "result.json").unlink()
    (folder / "error.txt").write_text("E")
    (folder / "log.simpleFoam").write_text("the log")

    def fetch(name, into):
        into.mkdir()
        (into / "error.txt").write_text("E")

    host = world.hosts[0]
    monkeypatch.setattr(host, "fetch", fetch)
    assert cloud._copy(task, host, 0) == "error"
    assert (folder / "log.simpleFoam").read_text() == "the log"


def test_a_run_that_ends_early_gives_its_last_lines(world, tmp_path):
    world.ends_early = True
    task, _ = start(world, tmp_path)
    with pytest.raises(cloud.CloudError, match="2 cases .*\n?.*the last line of the run"):
        task.wait()
    assert isinstance(task.outcomes()[0], CaseResult) and world.machines == {}


def test_a_full_zone_gives_another_offer(world, tmp_path):
    other = Offer("small-4", "zone-b", cores=4, memory_gb=16.0, price_per_hour=0.11, spot=True)
    world.offers_, world.full = (CHEAP, other), {"zone-a"}
    task, _ = start(world, tmp_path)
    task.wait()
    assert [offer.zone for _, offer, _ in world.rents] == ["zone-a", "zone-b"]
    assert len(task.results()) == 3 and world.machines == {}


def test_a_case_is_trimmed_on_the_machine_only_after_a_whole_copy(world, tmp_path):
    world.half = True
    task, _ = start(world, tmp_path)
    task.wait()
    assert sorted(world.hosts[0].trimmed) == [f.name for f in task.folders]


def test_a_closed_terminal_deletes_the_machine(world, tmp_path):
    task, _ = start(world, tmp_path)
    before = signal.getsignal(signal.SIGHUP)
    tools = dataclasses.replace(world.tools(), sleep=lambda s: signal.raise_signal(signal.SIGHUP))
    task.tools = tools
    with pytest.raises(KeyboardInterrupt):
        task.wait()
    assert world.machines == {} and len(world.rents) == 1
    assert signal.getsignal(signal.SIGHUP) is before


def test_the_cloud_commands(world, tmp_path, capsys):
    world.machines["hs-cfd-old"] = Rented("hs-cfd-old", "zone-b", "192.0.2.9")
    assert main(["cloud", "offers"], tools=world.tools()) == 0
    assert "small-4" in capsys.readouterr().out
    assert main(["cloud", "list"], tools=world.tools()) == 0
    assert "hs-cfd-old" in capsys.readouterr().out
    assert main(["cloud", "delete", "other"], tools=world.tools()) == 2
    assert world.deleted == []
    assert main(["cloud", "delete", "hs-cfd-old"], tools=world.tools()) == 0
    assert world.machines == {} and world.rents == []


def test_run_without_caps_runs_the_folder_and_gives_the_exit_code(tmp_path, capsys):
    submit(cases(2), on=Local(cores=1), work=tmp_path / "w")
    scopes = []

    def runner(case, folder, scope):
        scopes.append(scope)
        if case.alpha_deg == 0.5 and len(scopes) < 3:
            raise foam.OpenFoamFailed("simpleFoam failed")
        (folder / "result.json").write_text(synthetic(case).to_json())
        return synthetic(case)

    assert main(["run", str(tmp_path / "w"), "--no-caps"], runner=runner) == 1
    assert "simpleFoam failed" in capsys.readouterr().err
    assert main(["run", str(tmp_path / "w"), "--no-caps"], runner=runner) == 0
    assert isinstance(scopes[0], foam.NoCaps) and scopes[0].command(["a"]) == ["a"]
    assert main(["run", str(tmp_path / "none")], runner=runner) == 2


def test_no_name_of_a_supplier_is_in_the_shared_files():
    package = Path(cloud.__file__).parent
    for name in ("task.py", "ssh.py"):
        assert "google" not in (package / name).read_text().lower(), name
    text = (package / "cloud.py").read_text()
    assert text.lower().count("google") == 4  # the default (1) and the table of suppliers (3)


def test_local_is_as_before(tmp_path):
    task = submit(cases(1), on=Local(cores=2), work=tmp_path / "w")
    assert json.loads((tmp_path / "w/task.json").read_text())["on"] == {
        "kind": "local", "cores": 2, "memory_gb": 24}
    assert not isinstance(task.on, Cloud)
