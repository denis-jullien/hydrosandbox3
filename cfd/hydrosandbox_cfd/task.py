"""The resource, the task and the hinge check points (spec 5.8 and section 9).

The shape is that of the Inductiva Python client: a resource (`Local`, or `Cloud` for a rented
machine: `hydrosandbox_cfd.cloud`), frozen cases (`SectionCase`, or `CavitatingCase` of
`hydrosandbox_cfd.cavitation`), a `Task` with `wait()` and `results()`. The state of a task is on
disk, so that `attach(work)` finds a task again and the two resources use the same folders:

    work/
      task.json         the resource and the cases (all values and the airfoil points), in order
      00_<name>_.../    one folder for each case (the name is in task.json)
        result.json     the result record; the runner writes it last
        views/          the view files (spec 5.10)
        error.txt       the error of a runner that stopped (never with a valid result)
        ...             the OpenFOAM files of the case

A case is finished when its `result.json` reads and its key is the key of the case. `wait()` runs
each case that is not finished. Before the runner starts, the task removes all that the case
folder holds, so a run never continues the files of a killed run or of an old key.
"""

import concurrent.futures
import dataclasses
import json
import os
import re
import shutil
import sys
import threading
import traceback
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

import hydrosandbox as hs
from hydrosandbox_cfd import cloud
from hydrosandbox_cfd.case import LATER, CaseResult, SectionCase
from hydrosandbox_cfd.cavitation import CavitatingCase, CavitatingResult, run_cavitating
from hydrosandbox_cfd.cloud import Cloud, Tools
from hydrosandbox_cfd.foam import Scope
from hydrosandbox_cfd.run import run_case


def physical_cores(cpuinfo: str | None = None) -> int:
    """The physical cores of this machine (from `/proc/cpuinfo`, or its text): 2 threads of one
    core count one time. With no core numbers in the text, the count of threads."""
    text = Path("/proc/cpuinfo").read_text() if cpuinfo is None else cpuinfo
    line = re.compile(r"^(processor|physical id|core id)\s*:\s*(\d+)$", re.MULTILINE)
    blocks = [dict(line.findall(block)) for block in text.strip().split("\n\n")]
    blocks = [b for b in blocks if "processor" in b]
    cores = {(b.get("physical id"), b["core id"]) for b in blocks if "core id" in b}
    return len(cores) or len(blocks) or 1


MAX_CASES = physical_cores()
"""The largest number of cases at the same time: one physical core for each case."""
MANIFEST = "task.json"
RESULT = "result.json"
ERROR = "error.txt"
VIEWS = "views"
FORMAT = 1
"""The version of the form of `task.json`."""

Case = SectionCase | CavitatingCase
Result = CaseResult | CavitatingResult
CAVITATING = "cavitating"
"""The "kind" of a cavitating case in `task.json`. A section case has no kind."""
Runner = Callable[[Any, Path, Scope], Any]
"""The runner of one case: `run(case, folder, scope)` gives its result. The folder is empty."""
RUNNERS: dict[type, Runner] = {SectionCase: run_case, CavitatingCase: run_cavitating}


def run_any(case: Case, folder: Path, scope: Scope) -> Result:
    """Run one case with the runner of its kind."""
    return RUNNERS[type(case)](case, folder, scope)


ScopeMaker = Callable[[float], Scope]
"""What makes the scope of a run from the total memory cap in GB: `Scope` (a systemd user
slice). The tests give a scope that starts no systemd unit."""
STOPPED = "stopped by Ctrl-C before its end"


@dataclass(frozen=True)
class Local:
    """The resource of this computer: `cores` cases at the same time (one physical core for
    each case), all OpenFOAM processes of the task in one cap of `memory_gb`."""

    cores: int = MAX_CASES
    memory_gb: int = 24

    def __post_init__(self) -> None:
        if not 1 <= self.cores <= MAX_CASES:
            raise ValueError(f"Local: cores must be 1 to {MAX_CASES} (one core for each case), "
                             f"got {self.cores}")
        if not self.memory_gb > 0:
            raise ValueError(f"Local: memory_gb must be above 0, got {self.memory_gb}")


class CaseFailed(RuntimeError):
    """A case has no valid result: the runner stopped, the result is old, or the case did not
    run."""

    def __init__(self, label: str, folder: Path, reason: str):
        super().__init__(f"case {label!r} in {folder}: {reason}")
        self.label = label
        self.folder = folder
        self.reason = reason


# ---------------------------------------------------------------- the manifest


def _case_document(case: Case, folder: str) -> dict[str, Any]:
    """All the values of `case` (with the airfoil points) and the name of its folder."""
    doc: dict[str, Any] = {"folder": folder}
    if isinstance(case, CavitatingCase):
        doc["kind"] = CAVITATING
    for f in dataclasses.fields(case):
        value = getattr(case, f.name)
        if isinstance(value, hs.Airfoil):
            value = {"name": value.name, "upper": [list(p) for p in value.upper],
                     "lower": [list(p) for p in value.lower]}
        doc[f.name] = value
    for name, default in LATER.items():
        if name in doc and doc[name] == default:
            del doc[name]  # a task folder from before this field stays the same task
    return doc


def _case_of(doc: dict[str, Any]) -> Case:
    values = {k: v for k, v in doc.items() if k not in ("folder", "kind")}
    a = values["airfoil"]
    values["airfoil"] = hs.Airfoil(a["name"], a["upper"], a["lower"])
    return CavitatingCase(**values) if doc.get("kind") == CAVITATING else SectionCase(**values)


def _folder_name(index: int, case: Case) -> str:
    label = re.sub(r"[^A-Za-z0-9_.+-]", "_", case.label)
    return f"{index:02d}_{label}_{case.tag}"


Resource = Local | Cloud
KINDS: dict[str, type[Local | Cloud]] = {"local": Local, "cloud": Cloud}


def _write_manifest(work: Path, on: Resource, docs: list[dict[str, Any]]) -> None:
    kind = "cloud" if isinstance(on, Cloud) else "local"
    data = {"format": FORMAT, "on": {"kind": kind, **dataclasses.asdict(on)}, "cases": docs}
    temp = work / f".{MANIFEST}.{os.getpid()}.tmp"
    temp.write_text(json.dumps(data, indent=1))
    os.replace(temp, work / MANIFEST)


def _read_manifest(work: Path) -> dict[str, Any]:
    path = work / MANIFEST
    if not path.is_file():
        raise FileNotFoundError(f"no task in {work} (there is no {MANIFEST})")
    data = json.loads(path.read_text())
    if data.get("format") != FORMAT or data.get("on", {}).get("kind") not in KINDS:
        raise ValueError(f"{path}: format {data.get('format')!r}, resource "
                         f"{data.get('on', {}).get('kind')!r}; this version reads format "
                         f"{FORMAT} with a resource {' or '.join(KINDS)}")
    return data


# ---------------------------------------------------------------- the task


class Task:
    """The cases of one `work` folder and their runs. Make it with `submit` or `attach`."""

    def __init__(self, work: Path, cases: Sequence[Case], folders: Sequence[Path],
                 on: Resource, runner: Runner, scope: ScopeMaker = Scope,
                 tools: Tools | None = None):
        self.work = work
        self.cases = tuple(cases)
        self.folders = tuple(folders)
        self.on = on
        self.runner = runner
        self.scope = scope
        self.tools = tools
        self._stopping = threading.Event()

    def read_result(self, index: int, path: Path) -> Result:
        """The result in the file `path`, in the form of the case `index`. Raises `ValueError` when
        it does not read."""
        kind = CavitatingResult if isinstance(self.cases[index], CavitatingCase) else CaseResult
        try:
            return kind.from_json(path.read_text())
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise ValueError(f"{RESULT} does not read ({exc!r})") from exc

    def _read(self, index: int, key: str) -> Result | CaseFailed:
        """The result of the case `index` on disk, or why there is none."""
        case, folder = self.cases[index], self.folders[index]
        path = folder / RESULT
        if path.is_file():
            try:
                result = self.read_result(index, path)
            except ValueError as exc:
                return CaseFailed(case.label, folder, str(exc))
            if result.key == key:
                return result
            return CaseFailed(case.label, folder,
                              f"{RESULT} has the old key {result.key}, not {key}; run the task "
                              "again (attach and wait)")
        error = folder / ERROR
        if error.is_file():
            lines = error.read_text().splitlines()
            return CaseFailed(case.label, folder,
                              home_text(lines[0]) if lines else "the runner stopped")
        return CaseFailed(case.label, folder, f"no {RESULT}: the case did not run to its end")

    def outcomes(self) -> list[Result | CaseFailed]:
        """For each case, in the order of the cases: its result, or why it has none."""
        return [self._read(i, case.key) for i, case in enumerate(self.cases)]

    def unfinished(self) -> list[int]:
        """The numbers of the cases with no result."""
        return [i for i, o in enumerate(self.outcomes()) if isinstance(o, CaseFailed)]

    def results(self) -> list[Result]:
        """The result of each case, in the order of the cases. Raises `CaseFailed` (the first
        case with no result, and the count of the others) when a case has no result."""
        found = self.outcomes()
        failed = [o for o in found if isinstance(o, CaseFailed)]
        if failed:
            first = failed[0]
            more = f" (and {len(failed) - 1} more cases with no result)" if len(failed) > 1 else ""
            raise CaseFailed(first.label, first.folder, first.reason + more)
        return [o for o in found if not isinstance(o, CaseFailed)]

    def wait(self) -> None:
        """With a `Cloud` resource: `hydrosandbox_cfd.cloud.wait`. With `Local`: run each case
        that is not finished, `on.cores` at the same time, and return when all have stopped.
        A case whose runner raises gets `error.txt` and does not stop the others (`results` gives
        the error). All runs are in one scope (`self.scope`, made with the cap
        `on.memory_gb`); the scope closes after the last runner stops.

        On Ctrl-C (any `BaseException` in this thread) the cases not started are dropped, and the
        scope closes at once: this ends the OpenFOAM processes that run, and a runner that wants
        to start one more gets `ScopeClosed`. Then the workers are joined and the exception goes
        up. A case cut by the stop never keeps a `result.json`: it gets `error.txt`."""
        if isinstance(self.on, Cloud):
            if cloud.has_work(self):
                cloud.wait(self, self.on, self.tools or cloud.real_tools(self.on.supplier))
            return
        for line in cloud.open_rents(self.work):
            print(line, file=sys.stderr)
        todo = self.unfinished()
        if not todo:
            return
        self._stopping.clear()
        with self.scope(self.on.memory_gb) as scope:
            pool = concurrent.futures.ThreadPoolExecutor(
                max_workers=min(self.on.cores, len(todo)), thread_name_prefix="cfd-case")
            try:
                futures = [pool.submit(self._run, i, scope) for i in todo]
                for future in futures:
                    future.result()
            except BaseException:
                self._stopping.set()
                pool.shutdown(wait=False, cancel_futures=True)
                scope.close()  # ends the OpenFOAM processes that run now; no new one starts
                raise
            finally:
                pool.shutdown(wait=True)

    def _run(self, index: int, scope: Scope) -> None:
        folder = self.folders[index]
        try:
            if folder.exists():
                shutil.rmtree(folder)
            folder.mkdir(parents=True)
            self.runner(self.cases[index], folder, scope)
        except Exception as exc:  # noqa: BLE001 (any error of one case is kept; the others go on)
            text = f"{type(exc).__name__}: {exc}\n\n{traceback.format_exc()}"
            if self._stopping.is_set():
                # The stop cut the runner (`ScopeClosed`, or a solver ended by the stop): the
                # first line says so, and the error follows it.
                text = f"{STOPPED}\n{text}"
            _write_error(folder, text)
            return
        if self._stopping.is_set():
            # The runner can be in its Python steps when the task stops, and write its record
            # after: a cut case keeps no record.
            (folder / RESULT).unlink(missing_ok=True)
            (folder / ERROR).write_text(f"{STOPPED}\n")

    def clean(self) -> None:
        """In each finished case folder, delete all but `result.json` and `views/`. A case
        folder that is not finished stays as it is."""
        for i, case in enumerate(self.cases):
            if isinstance(self._read(i, case.key), CaseFailed):
                continue
            for entry in self.folders[i].iterdir():
                if entry.name in (RESULT, VIEWS):
                    continue
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()


def home_text(text: str) -> str:
    """`text` with the home folder written as `~`, so that a reason that goes into a record
    holds no path of this machine. `error.txt` keeps the full text."""
    for home in {str(Path.home().resolve()), str(Path.home())}:
        text = text.replace(home, "~")
    return text


def _write_error(folder: Path, text: str) -> None:
    """Write `text` in `folder/error.txt`. When the folder cannot be made, write nothing: the
    case then has no `result.json` and no error, and `outcomes` says that it did not run to its
    end. The other cases go on."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ERROR).write_text(text)
    except OSError:
        pass


def submit(cases: Sequence[Case], on: Resource, work: Path,
           runner: Runner = run_any, *, scope: ScopeMaker = Scope,
           tools: Tools | None = None) -> Task:
    """A task of `cases` on the resource `on`, with its state in the folder `work` (outside the
    repository). It writes `work/task.json`; `wait()` runs the cases, each in a scope made by
    `scope` (default: `Scope`, a systemd user slice). `tools`: for the tests of a `Cloud` task.

    A `work` folder with a task of the same cases is taken again (its finished cases do not run
    again), with the resource `on`. A `work` folder with a task of other cases is refused
    (`FileExistsError`)."""
    cases = tuple(cases)
    if not cases:
        raise ValueError("submit: give one case or more")
    for case in cases:
        if not isinstance(case, Case):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError(f"submit: a case is {type(case).__name__}, not SectionCase or "
                            "CavitatingCase")
    if not isinstance(on, Resource):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError(f"submit: the resource is {type(on).__name__}, not Local or Cloud")
    work = Path(work).resolve()
    docs = [_case_document(case, _folder_name(i, case)) for i, case in enumerate(cases)]
    if (work / MANIFEST).exists():
        old = _read_manifest(work)["cases"]
        if old != json.loads(json.dumps(docs)):
            raise FileExistsError(
                f"submit: {work} holds a task of other cases; use attach({str(work)!r}) to go on "
                "with it, or give another work folder")
    work.mkdir(parents=True, exist_ok=True)
    _write_manifest(work, on, docs)
    return Task(work, cases, [work / d["folder"] for d in docs], on, runner, scope, tools)


def attach(work: Path, *, runner: Runner = run_any, on: Resource | None = None,
           scope: ScopeMaker = Scope, tools: Tools | None = None) -> Task:
    """The task of the folder `work` (from `work/task.json`), with the resource of the file or
    `on`, and the scope maker `scope`. Its `wait()` runs only the cases that are not finished."""
    work = Path(work).resolve()
    data = _read_manifest(work)
    kind = KINDS[data["on"]["kind"]]
    values = {k: v for k, v in data["on"].items() if k != "kind"}
    if kind is Local:  # a folder of a computer with more cores opens here also
        values["cores"] = min(values["cores"], MAX_CASES)
    resource = kind(**values)
    cases = [_case_of(doc) for doc in data["cases"]]
    return Task(work, cases, [work / doc["folder"] for doc in data["cases"]],
                on or resource, runner, scope, tools)


# ---------------------------------------------------------------- the hinge check points


def hinge_points(airfoil: hs.Airfoil, hinge: float, re: float, *, step_deg: float = 2.0,
                 f: float = 1.0) -> tuple[SectionCase, ...]:
    """The 5 cases of the hinge slopes: incidence -step, 0, +step at flap 0, then flap -step and
    +step at incidence 0 (degrees)."""
    if not step_deg > 0.0:
        raise ValueError(f"hinge_points: step_deg must be above 0, got {step_deg}")
    s = float(step_deg)
    pairs = ((-s, 0.0), (0.0, 0.0), (s, 0.0), (0.0, -s), (0.0, s))
    return tuple(SectionCase(airfoil, hinge=hinge, flap_deg=d, alpha_deg=a, re=re, f=f)
                 for a, d in pairs)


class Slopes(NamedTuple):
    """The slopes per degree at incidence 0 and flap 0, and `ch_f` there."""

    dch_f_dalpha: float
    dch_f_ddelta: float
    ch_f0: float
    dcl_dalpha: float
    dcl_ddelta: float


_SAME = ("airfoil_sha256", "hinge", "re", "f", "radius_c", "urans_limit")


def hinge_slopes(results: Sequence[Result]) -> Slopes:
    """The central differences of the 5 check points of `hinge_points` (in any order; each
    result is found by its incidence and flap). Raises `ValueError` when a result has no value,
    when the results are not of one section, hinge, Reynolds number and grid, or when they are
    not the 5 points."""
    values = {}
    first = results[0].case if results else {}
    for r in results:
        if not isinstance(r, CaseResult):
            raise TypeError("hinge_slopes: a result is of a cavitating case, which has no flap")
        name = (f"{r.case['name']} (incidence {r.case['alpha_deg']:g}, flap "
                f"{r.case['flap_deg']:g} deg)")
        if r.value is None:
            raise ValueError(f"hinge_slopes: the case {name} has no value ({r.convergence})")
        other = [k for k in _SAME if r.case[k] != first[k]]
        if other:
            raise ValueError(f"hinge_slopes: the case {name} differs from the first case in "
                             f"{', '.join(other)}")
        values[(float(r.case["alpha_deg"]), float(r.case["flap_deg"]))] = r.value
    alphas = sorted(a for a, d in values if d == 0.0 and a != 0.0)
    flaps = sorted(d for a, d in values if a == 0.0 and d != 0.0)
    if (0.0, 0.0) not in values or len(values) != 5 or len(alphas) != 2 or alphas[0] != -alphas[1]:
        raise ValueError(
            "hinge_slopes: the results must be the 5 points of hinge_points (incidence -s, 0, +s "
            f"at flap 0; flap -s, +s at incidence 0), got (incidence, flap) {sorted(values)}")
    if len(flaps) != 2 or flaps[0] != -flaps[1]:
        raise ValueError(f"hinge_slopes: no flap pair -s, +s at incidence 0 in {sorted(values)}")
    lo_a, hi_a = values[(alphas[0], 0.0)], values[(alphas[1], 0.0)]
    lo_d, hi_d = values[(0.0, flaps[0])], values[(0.0, flaps[1])]
    da, dd = alphas[1] - alphas[0], flaps[1] - flaps[0]
    return Slopes(
        dch_f_dalpha=(hi_a.ch_f - lo_a.ch_f) / da,
        dch_f_ddelta=(hi_d.ch_f - lo_d.ch_f) / dd,
        ch_f0=values[(0.0, 0.0)].ch_f,
        dcl_dalpha=(hi_a.cl - lo_a.cl) / da,
        dcl_ddelta=(hi_d.cl - lo_d.cl) / dd,
    )
