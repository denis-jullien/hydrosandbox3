"""The task (resource / case / task, state on disk), the hinge slopes and the command. A fake runner
stands in for `run_case` and a fake scope for `Scope`: no test here runs OpenFOAM or makes a
systemd unit."""

import dataclasses
import inspect
import json
import signal
import threading
import time
from pathlib import Path

import pytest
from hydrosandbox_cfd import foam, task
from hydrosandbox_cfd.__main__ import main
from hydrosandbox_cfd.case import CaseResult, SectionCase
from hydrosandbox_cfd.cavitation import CavitatingCase, CavitatingResult
from hydrosandbox_cfd.post import Coefficients
from hydrosandbox_cfd.task import (
    Case,
    CaseFailed,
    Local,
    Result,
    attach,
    hinge_points,
    hinge_slopes,
    submit,
)

import hydrosandbox as hs
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[2]
MINIPOC = ROOT / "vessels/minipoc/minipoc.py"


@pytest.fixture(autouse=True)
def no_openfoam(monkeypatch):
    """The key reads the OpenFOAM version: a fixed text, so that no test starts `simpleFoam`."""
    monkeypatch.setattr(foam, "openfoam_version", lambda: "OpenFOAM-v2412 (2412), build v2412")


SCOPES: list[foam.Scope] = []
"""Each fake scope that a test made, in order."""


class FakeScope(foam.Scope):
    """The `Scope` with its closed state, but no systemd: no session check, and a start of the
    slice is a test failure."""

    def __init__(self, memory_gb: float = foam.TOTAL_GB):
        super().__init__(memory_gb)
        SCOPES.append(self)

    @staticmethod
    def _check_session() -> None:
        pass

    def _start(self) -> None:
        raise AssertionError("a test scope must not start a systemd slice")


def synthetic(case: Case) -> Result:
    """A result record with linear coefficients in the incidence `a` and the flap `d` (deg)."""
    if isinstance(case, CavitatingCase):
        value = {"t": 35.0, "cl": 0.7, "cd": 0.04, "cm": -0.1, "k": case.k, "vapour": 0.02}
        return CavitatingResult(
            key=case.key, case=case.as_dict(), openfoam=foam.openfoam_version(), mesh={}, wet={},
            wet_two_phase=value, t_end=case.end, timed_out=False, steps=1, seconds_per_step=1.0,
            value=value, halves=[value, value], wall_s=0.0)
    a, d = case.alpha_deg, case.flap_deg
    ch_f = -0.18 - 0.007 * a - 0.011 * d
    value = Coefficients(cl=0.2 + 0.11 * a + 0.05 * d, cd=0.01, cm=-0.03,
                         ch=ch_f * (1.0 - case.hinge) ** 2, ch_f=ch_f)
    return CaseResult(
        key=case.key, case=case.as_dict(), mesh={}, steady={"class": "converged"}, urans=None,
        value=value, health={"flags": ["cd not verified"]}, wall_s=0.0,
        openfoam=foam.openfoam_version(),
    )


class Fake:
    """A runner that writes a synthetic `result.json` after `sleep_s`, keeps each case it gets
    and what its folder held at the call, and counts the runs at the same time."""

    def __init__(self, sleep_s: float = 0.0, fail=lambda case: False):
        self.sleep_s = sleep_s
        self.fail = fail
        self.lock = threading.Lock()
        self.now = 0
        self.most = 0
        self.calls: list[Case] = []
        self.seen: list[list[str] | None] = []

    def __call__(self, case: Case, folder: Path, scope: foam.Scope) -> Result:
        with self.lock:
            self.calls.append(case)
            self.seen.append(sorted(p.name for p in folder.iterdir()) if folder.exists() else None)
            self.now += 1
            self.most = max(self.most, self.now)
        try:
            time.sleep(self.sleep_s)
            if self.fail(case):
                raise foam.OpenFoamFailed(f"simpleFoam failed with code 1 in {folder}")
            result = synthetic(case)
            (folder / "result.json").write_text(result.to_json())
            return result
        finally:
            with self.lock:
                self.now -= 1


def cases(n: int, hinge: float = 0.8) -> list[SectionCase]:
    airfoil = hs.Airfoil.naca4("0009")
    return [SectionCase(airfoil, hinge=hinge, flap_deg=0.0, alpha_deg=0.5 * i, re=1e6)
            for i in range(n)]


def cavitating(*ks: float, f: float = 2.0) -> list[CavitatingCase]:
    return [CavitatingCase(hs.Airfoil.naca4("4412"), 4.0, k, height=14 / 3, re=8e5, chord=0.0762,
                           speed=9.144, f=f) for k in ks]


def debris(folder: Path) -> None:
    """The files of a killed run: mesh, settings, a time folder, a log; no result."""
    for sub in ("constant/polyMesh", "system", "1200", "postProcessing/forcesAll/0"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    (folder / "1200/U").write_text("partial")
    (folder / "log.simpleFoam").write_text("Time = 1200")


def test_the_physical_cores_count_two_threads_of_a_core_one_time():
    def cpus(*pairs):
        return "\n\n".join(f"processor\t: {i}\nphysical id\t: {p}\ncore id\t\t: {c}\nflags\t: x"
                           for i, (p, c) in enumerate(pairs)) + "\n\n"

    assert task.physical_cores(cpus((0, 0), (0, 1), (0, 0), (0, 1))) == 2
    assert task.physical_cores(cpus((0, 0), (1, 0))) == 2
    assert task.physical_cores("processor\t: 0\n\nprocessor\t: 1\n") == 2  # no core numbers
    assert task.MAX_CASES == task.physical_cores()


def test_a_folder_of_a_larger_computer_still_opens(tmp_path, monkeypatch):
    submit(cases(1), on=Local(cores=2), work=tmp_path / "w")
    monkeypatch.setattr(task, "MAX_CASES", 1)
    assert attach(tmp_path / "w").on == Local(cores=1)


def test_a_task_holds_the_two_kinds_of_case_and_reads_them_again(tmp_path):
    both = [*cases(1), *cavitating(0.661, 0.505)]
    fake = Fake()
    submit(both, on=Local(cores=2), work=tmp_path / "w", runner=fake, scope=FakeScope).wait()
    again = attach(tmp_path / "w", runner=fake, scope=FakeScope)
    assert list(again.cases) == both
    assert [type(r) for r in again.results()] == [CaseResult, CavitatingResult, CavitatingResult]
    assert again.results()[1].case["k"] == 0.661
    assert again.unfinished() == []
    again.wait()
    assert len(fake.calls) == 3


def test_a_result_of_the_other_kind_does_not_count(tmp_path):
    work = submit(cavitating(0.661), on=Local(), work=tmp_path / "w")
    work.folders[0].mkdir()
    (work.folders[0] / "result.json").write_text(synthetic(cases(1)[0]).to_json())
    assert work.unfinished() == [0]


def test_each_kind_of_case_has_its_runner(tmp_path, monkeypatch):
    ran = []
    for kind in (SectionCase, CavitatingCase):
        monkeypatch.setitem(task.RUNNERS, kind,
                            lambda case, folder, scope, kind=kind: ran.append((kind, case)))
    both = [*cases(1), *cavitating(0.661)]
    submit(both, on=Local(cores=1), work=tmp_path / "w", scope=FakeScope).wait()
    assert ran == [(SectionCase, both[0]), (CavitatingCase, both[1])]


def test_at_most_cores_cases_run_at_once(tmp_path):
    fake = Fake(sleep_s=0.05)
    task = submit(cases(30), on=Local(cores=4), work=tmp_path / "w", runner=fake, scope=FakeScope)
    task.wait()
    assert len(fake.calls) == 30
    assert fake.most == 4
    assert all(seen == [] for seen in fake.seen)  # each runner gets an empty folder
    assert [r.case["alpha_deg"] for r in task.results()] == [0.5 * i for i in range(30)]


def test_a_task_found_again_skips_finished_cases(tmp_path):
    work = tmp_path / "w"
    bad = Fake(fail=lambda case: case.alpha_deg >= 1.5)
    task = submit(cases(5), on=Local(cores=2), work=work, runner=bad, scope=FakeScope)
    task.wait()  # a failed case does not stop the others
    assert len(bad.calls) == 5
    with pytest.raises(CaseFailed, match="simpleFoam failed"):
        task.results()
    assert [isinstance(o, CaseResult) for o in task.outcomes()] == [
        True, True, True, False, False]
    assert (task.folders[3] / "error.txt").is_file()
    assert not (task.folders[3] / "result.json").exists()

    good = Fake()
    again = attach(work, runner=good, scope=FakeScope)
    assert again.cases == task.cases and again.on == Local(cores=2)
    again.wait()
    assert sorted(c.alpha_deg for c in good.calls) == [1.5, 2.0]
    assert good.seen == [[], []]  # error.txt is removed before the run
    assert len(again.results()) == 5


def test_a_killed_case_runs_again_from_the_start(tmp_path):
    fake = Fake()
    task = submit(cases(1), on=Local(cores=1), work=tmp_path / "w", runner=fake, scope=FakeScope)
    debris(task.folders[0])
    task.wait()
    assert fake.seen == [[]]
    assert sorted(p.name for p in task.folders[0].iterdir()) == ["result.json"]
    assert task.results()[0].key == task.cases[0].key


def test_an_old_key_runs_again(tmp_path):
    fake = Fake()
    task = submit(cases(1), on=Local(cores=1), work=tmp_path / "w", runner=fake, scope=FakeScope)
    folder = task.folders[0]
    folder.mkdir(parents=True)
    old = dataclasses.replace(synthetic(task.cases[0]), key="0123456789abcdef")
    (folder / "result.json").write_text(old.to_json())
    with pytest.raises(CaseFailed, match="0123456789abcdef"):
        task.results()
    task.wait()
    assert len(fake.calls) == 1 and fake.seen == [[]]
    assert task.results()[0].key == task.cases[0].key


def test_a_partial_result_runs_again(tmp_path):
    fake = Fake()
    task = submit(cases(1), on=Local(cores=1), work=tmp_path / "w", runner=fake, scope=FakeScope)
    task.folders[0].mkdir(parents=True)
    (task.folders[0] / "result.json").write_text('{"key": "')
    task.wait()
    assert len(fake.calls) == 1


def test_clean_keeps_the_result_and_the_views(tmp_path):
    task = submit(cases(2), on=Local(cores=1), work=tmp_path / "w", runner=Fake(), scope=FakeScope)
    done, open_ = task.folders
    debris(done)
    (done / "views").mkdir()
    (done / "views/wall.json").write_text("{}")
    (done / "result.json").write_text(synthetic(task.cases[0]).to_json())
    debris(open_)
    before = sorted(p.relative_to(open_) for p in open_.rglob("*"))
    task.clean()
    assert sorted(p.name for p in done.iterdir()) == ["result.json", "views"]
    assert (done / "views/wall.json").is_file()
    assert sorted(p.relative_to(open_) for p in open_.rglob("*")) == before


def test_submit_refuses_a_work_folder_of_other_cases(tmp_path):
    work = tmp_path / "w"
    submit(cases(2), on=Local(cores=1), work=work, runner=Fake(), scope=FakeScope)
    same = submit(cases(2), on=Local(cores=3), work=work, runner=Fake(), scope=FakeScope)
    assert attach(work).on == Local(cores=3)
    assert len(same.cases) == 2
    with pytest.raises(FileExistsError, match="other cases"):
        submit(cases(3), on=Local(cores=1), work=work, runner=Fake(), scope=FakeScope)


def test_local_keeps_the_process_limits():
    with pytest.raises(ValueError, match="12"):
        Local(cores=13)
    with pytest.raises(ValueError, match="cores"):
        Local(cores=0)
    with pytest.raises(ValueError, match="memory"):
        Local(memory_gb=0)


def test_the_default_scope_is_the_systemd_scope(tmp_path):
    made = submit(cases(1), on=Local(cores=1), work=tmp_path / "w")
    assert made.scope is foam.Scope
    assert attach(tmp_path / "w").scope is foam.Scope
    assert inspect.signature(main).parameters["scope"].default is foam.Scope


def test_a_closed_scope_starts_no_process(tmp_path):
    scope = FakeScope()
    scope.close()
    assert scope.closed
    with pytest.raises(foam.ScopeClosed, match="blockMesh"):
        scope.run(["blockMesh"], tmp_path, "blockMesh")
    assert not (tmp_path / "log.blockMesh").exists()

    def closes_then_runs(case, folder, scope):
        scope.close()  # as the task does on Ctrl-C, between two processes of the runner
        scope.run(["simpleFoam"], folder, "simpleFoam")
        return synthetic(case)

    made = submit(cases(1), on=Local(cores=1), work=tmp_path / "w", runner=closes_then_runs,
                  scope=FakeScope)
    made.wait()
    folder = made.folders[0]
    assert (folder / "error.txt").read_text().startswith("ScopeClosed")
    assert not (folder / "result.json").exists()
    assert not (folder / "log.simpleFoam").exists()


def test_ctrl_c_stops_the_task_at_once(tmp_path):
    """Ctrl-C while two cases run: one waits for its next process, one is in its Python post
    step and writes its record after the stop. Three cases wait in the queue."""
    running = threading.Barrier(3)

    def blocked(case, folder, scope):
        running.wait(timeout=5)
        end = time.monotonic() + 5
        while not scope.closed and time.monotonic() < end:
            time.sleep(0.01)
        if case.alpha_deg == 0.0:
            scope.run(["pimpleFoam"], folder, "pimpleFoam")  # its next process
        result = synthetic(case)  # the post step: no process
        (folder / "result.json").write_text(result.to_json())
        return result

    SCOPES.clear()
    made = submit(cases(5), on=Local(cores=2), work=tmp_path / "w", runner=blocked,
                  scope=FakeScope)
    main_thread = threading.main_thread().ident
    assert main_thread is not None

    def ctrl_c():
        running.wait(timeout=5)
        signal.pthread_kill(main_thread, signal.SIGINT)

    threading.Thread(target=ctrl_c, daemon=True).start()
    t0 = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        made.wait()
    assert time.monotonic() - t0 < 2.0
    (scope,) = SCOPES
    assert scope.closed
    assert not any((f / "result.json").exists() for f in made.folders)
    first, second = made.folders[:2]
    # Both cut cases say "stopped" on the first line (the cases script then does not keep them
    # as failed); the first one keeps the error of its runner after it.
    first_lines = (first / "error.txt").read_text().splitlines()
    assert first_lines[0] == task.STOPPED and first_lines[1].startswith("ScopeClosed")
    assert (second / "error.txt").read_text().strip() == task.STOPPED
    cut = made.outcomes()[:2]
    assert all(isinstance(o, CaseFailed) and o.reason == task.STOPPED for o in cut)
    assert not any(f.exists() for f in made.folders[2:])  # the queued cases did not start


def test_a_case_folder_that_cannot_be_cleared_does_not_stop_the_other_cases(tmp_path):
    fake = Fake()
    made = submit(cases(3), on=Local(cores=2), work=tmp_path / "w", runner=fake,
                  scope=FakeScope)
    made.folders[1].write_text("a file where the case folder goes")  # rmtree and mkdir fail
    made.wait()  # does not raise
    found = made.outcomes()
    assert isinstance(found[0], CaseResult) and isinstance(found[2], CaseResult)
    assert isinstance(found[1], CaseFailed)
    assert "did not run to its end" in found[1].reason


def test_hinge_points():
    airfoil = hs.Airfoil.naca4("0009")
    points = hinge_points(airfoil, 0.8, 1e6, step_deg=2.0, f=0.71)
    assert [(c.alpha_deg, c.flap_deg) for c in points] == [
        (-2.0, 0.0), (0.0, 0.0), (2.0, 0.0), (0.0, -2.0), (0.0, 2.0)]
    assert all(c.hinge == 0.8 and c.re == 1e6 and c.f == 0.71 and c.airfoil == airfoil
               for c in points)


def test_hinge_slopes():
    points = hinge_points(hs.Airfoil.naca4("0009"), 0.8, 1e6)
    results = [synthetic(c) for c in reversed(points)]  # the order does not matter
    slopes = hinge_slopes(results)
    assert slopes.dch_f_dalpha == pytest.approx(-0.007, abs=1e-12)
    assert slopes.dch_f_ddelta == pytest.approx(-0.011, abs=1e-12)
    assert slopes.ch_f0 == pytest.approx(-0.18, abs=1e-12)
    assert slopes.dcl_dalpha == pytest.approx(0.11, abs=1e-12)
    assert slopes.dcl_ddelta == pytest.approx(0.05, abs=1e-12)

    no_value = dataclasses.replace(results[0], value=None, steady={"class": "not settled"})
    with pytest.raises(ValueError, match="not settled"):
        hinge_slopes([no_value, *results[1:]])
    with pytest.raises(ValueError, match="incidence"):
        hinge_slopes(results[:4])  # results[4] is the case alpha -2
    with pytest.raises(TypeError, match="cavitating"):
        hinge_slopes([synthetic(cavitating(0.661)[0]), *results[1:]])


def test_the_command_finds_the_part(tmp_path, capsys):
    fake = Fake()
    code = main(["hinge", str(MINIPOC), "front_foil", "--re", "1e6", "--work",
                 str(tmp_path / "w"), "--cores", "2"], runner=fake, scope=FakeScope)
    out = capsys.readouterr().out
    assert code == 0
    loaded = hs.load(MINIPOC)
    assert loaded.solve is not None
    (job,) = [j for j in hs.tables_needed(loaded.craft, loaded.solve, store=Store())
              if "front_foil" in j.parts]
    assert len(fake.calls) == 5
    for case in fake.calls:
        assert case.hinge == pytest.approx(0.5948, abs=1e-4)
        assert case.airfoil == job.airfoil
        assert case.re == 1e6
    report = json.loads(out)
    (check,) = report["checks"]
    assert check["airfoil"] == job.airfoil.name
    assert check["slopes"]["dch_f_ddelta"] == pytest.approx(-0.011, abs=1e-12)
    assert [c["flags"] for c in check["cases"]] == [["cd not verified"]] * 5

    code = main(["hinge", str(MINIPOC), "rudder_stbd", "--re", "1e6", "--work",
                 str(tmp_path / "r")], runner=fake, scope=FakeScope)
    assert code == 2
    assert "rudder_stbd" in capsys.readouterr().err
    code = main(["hinge", str(MINIPOC), "keel", "--re", "1e6", "--work",
                 str(tmp_path / "k")], runner=fake, scope=FakeScope)
    assert code == 2
    assert "keel" in capsys.readouterr().err


def test_a_part_with_no_flap_on_a_hinged_table_is_refused(tmp_path, capsys, monkeypatch):
    # The table of a section gets the hinge of any part that reads it, and lists every part that
    # reads it. So a part with no flap can be in the parts of a hinged table.
    found = hs.tables_needed

    def shared(craft, solve, *, store):
        return tuple(dataclasses.replace(j, parts=(*j.parts, "rudder_stbd"))
                     if "front_foil" in j.parts else j for j in found(craft, solve, store=store))

    monkeypatch.setattr(hs, "tables_needed", shared)
    fake = Fake()
    code = main(["hinge", str(MINIPOC), "rudder_stbd", "--re", "1e6", "--work",
                 str(tmp_path / "r")], runner=fake, scope=FakeScope)
    assert code == 2
    assert "rudder_stbd" in capsys.readouterr().err
    assert fake.calls == []


def test_the_command_exits_1_when_a_case_has_no_value(tmp_path, capsys):
    fake = Fake(fail=lambda case: case.flap_deg > 0.0)
    code = main(["hinge", str(MINIPOC), "front_foil", "--re", "1e6", "--work",
                 str(tmp_path / "w")], runner=fake, scope=FakeScope)
    assert code == 1
    (check,) = json.loads(capsys.readouterr().out)["checks"]
    assert check["slopes"] is None
    assert "simpleFoam failed" in check["cases"][4]["error"]
    assert check["cases"][4]["value"] is None


def test_the_reason_of_a_failed_case_holds_no_path_of_this_machine(tmp_path):
    def runner(case, folder, scope):
        raise foam.OpenFoamFailed(f"simpleFoam failed with code 1 in {Path.home()}/w/c "
                                  "(see log.simpleFoam)")
    made = submit(cases(1), on=Local(cores=1), work=tmp_path / "w", runner=runner,
                  scope=FakeScope)
    made.wait()
    (found,) = made.outcomes()
    assert isinstance(found, CaseFailed)
    assert "in ~/w/c" in found.reason
    assert str(Path.home()) not in found.reason
    assert str(Path.home()) in (made.folders[0] / "error.txt").read_text()  # the full text stays


def test_a_solver_starts_in_its_own_session(tmp_path, monkeypatch):
    seen = {}

    class Recorder:
        def __init__(self, argv, **kwargs):
            seen.update(kwargs)

        def poll(self):
            return 0

    class Quiet(FakeScope):
        def _start(self) -> None:
            pass

    monkeypatch.setattr(foam.subprocess, "Popen", Recorder)
    scope = Quiet()
    scope.start(["simpleFoam"], tmp_path, "simpleFoam")
    scope.close()
    assert seen["start_new_session"] is True  # a Ctrl-C in the terminal goes to Python only
