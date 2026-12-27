"""The cases of the RANS section record (spec section 6) and the command that runs them.

    pixi run -e cfd python scripts/rans_section_cases.py --work FOLDER [--only KEY ...]
        [--cores 12] [--list]

The command first checks all its arguments; no file changes before. Then it writes
`tests/validation/data/rans_section/cases.json` (the key, the values and the groups of each case
of `RECORD_CASES`), runs each case that has no kept result with its current key, and copies each
`result.json` to `tests/validation/data/rans_section/<key>.json`. A kept result with a key that
is not in `cases.json` is old: the command moves it to `tests/validation/data/rans_section/old/`
(git-ignored) and prints it; it never deletes a kept result (not with `--list` either). A case
whose runner stops with an error gets its key and the reason in `failed.json` beside them; a
later result of that case removes it from the file.

- `--work`: the folder of the case folders (outside the repository, about 20 MB a case). Each
  set of cases to run gets its own task folder `task-<digest of the keys>` in it, so a run that
  stops can start again: `attach` finds the cases that are finished.
- `--only KEY`: run only this case (give it one time or more).
- `--list`: write `cases.json`, print the cases, and run or delete nothing.

All OpenFOAM processes run in one systemd user slice with a memory cap (`hydrosandbox_cfd.Local`).
`scripts/rans_section_record.py` then writes the record from the kept results and runs no CFD.
"""

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import numpy as np
from hydrosandbox_cfd import (  # pyright: ignore[reportMissingImports]
    CaseFailed,
    CaseResult,
    Local,
    SectionCase,
    hinge_points,
    submit,
)
from hydrosandbox_cfd.__main__ import part_jobs  # pyright: ignore[reportMissingImports]
from hydrosandbox_cfd.foam import openfoam_version  # pyright: ignore[reportMissingImports]
from hydrosandbox_cfd.task import ERROR, STOPPED  # pyright: ignore[reportMissingImports]

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "validation" / "data" / "rans_section"
CASES_FILE = "cases.json"
RECORD_FILE = "record.json"
FAILED_FILE = "failed.json"
"""The cases whose runner stopped with an error (key -> reason); absent when none did."""
OLD_FOLDER = "old"
"""The folder (in the data folder, git-ignored) of the kept results with an old key."""
POC_FILE = ROOT / "tests" / "data" / "crafts" / "poc_front_b" / "poc_front_b.py"
MINIPOC_FILE = ROOT / "vessels" / "minipoc" / "minipoc.py"
PART = "front_foil"
"""The part with the flap of the two craft files."""

RE_TOLL = 1.43e6
"""The Reynolds number of the Toll check (`grumman1965`; the XFOIL check of the flap hinge load)."""
HINGE_TOLL = 0.80
"""The hinge of the verification cases (flap chord 0.20)."""
TOLL_HINGES = (0.85, 0.80, 0.70, 0.60)
"""The hinges of the validation: flap chords 0.15, 0.20, 0.30 and 0.40."""
GRIDS = (1.41421356, 1.0, 0.70710678, 0.5)
"""The grid factors of the verification (spec 6, item 1). 1 is the medium grid."""
POC_GRIDS = (1.41421356, 1.0, 0.70710678)
"""The three grids of the POC grid study (spec 6, item 4)."""
RADIUS_FAR = 60.0
"""The far-field radius of the domain check, chords (the default is 30)."""
POC_RES = (1e6, 3e6)
MINIPOC_RE = 6e5
POC_FLAPS = (5.0, 10.0)
"""The flap angles of the POC at incidence 0 (spec 6, item 6), degrees."""


def naca0009() -> hs.Airfoil:
    """The NACA 0009 of the Toll check: the aerosandbox points with 120 points on each side
    (blunt trailing edge, gap 0.00189 c), as the XFOIL check and `cfd/tests/conftest.py`."""
    shape = asb.Airfoil("naca0009").repanel(n_points_per_side=120)
    return hs.Airfoil.from_points("naca0009", np.asarray(shape.coordinates, float))


def owner_section(craft_file: Path) -> tuple[hs.Airfoil, float]:
    """The airfoil and the hinge of the one hinged table of the front foil of a craft file: the
    section of the XFOIL table (`hydrosandbox_cfd.__main__.part_jobs`)."""
    jobs = part_jobs(craft_file, PART)
    if len(jobs) != 1:
        raise SystemExit(f"{craft_file}: the part {PART!r} reads {len(jobs)} hinged tables; "
                         "the record expects one")
    hinge = jobs[0].hinge_x_over_c
    assert hinge is not None
    return jobs[0].airfoil, float(hinge)


def record_groups() -> list[tuple[str, SectionCase]]:
    """Each case of the record with its group, in the order of spec section 6. A case can be in
    two groups (the medium grid of the verification is a validation point)."""
    naca = naca0009()
    poc, poc_hinge = owner_section(POC_FILE)
    minipoc, minipoc_hinge = owner_section(MINIPOC_FILE)
    out: list[tuple[str, SectionCase]] = []
    for f in GRIDS:
        out.append(("verification grid", SectionCase(naca, hinge=HINGE_TOLL, flap_deg=0.0,
                                                     alpha_deg=2.0, re=RE_TOLL, f=f)))
    for alpha, flap in ((2.0, 0.0), (0.0, 2.0)):
        out.append(("verification radius",
                    SectionCase(naca, hinge=HINGE_TOLL, flap_deg=flap, alpha_deg=alpha,
                                re=RE_TOLL, radius_c=RADIUS_FAR)))
    for hinge in TOLL_HINGES:
        out += [("validation", case) for case in hinge_points(naca, hinge, RE_TOLL)]
    for re in POC_RES:
        out += [(f"poc {re:.0e}", case) for case in hinge_points(poc, poc_hinge, re)]
    out += [(f"minipoc {MINIPOC_RE:.0e}", case)
            for case in hinge_points(minipoc, minipoc_hinge, MINIPOC_RE)]
    for f in POC_GRIDS:
        out.append(("poc grid", SectionCase(poc, hinge=poc_hinge, flap_deg=0.0, alpha_deg=2.0,
                                            re=POC_RES[0], f=f)))
    for flap in POC_FLAPS:
        out.append(("poc flap", SectionCase(poc, hinge=poc_hinge, flap_deg=flap, alpha_deg=0.0,
                                            re=POC_RES[0])))
    return out


def _record() -> tuple[tuple[SectionCase, tuple[str, ...]], ...]:
    """The cases of `record_groups` with no repeat, each with its groups. Two cases are one case
    when all their values are equal (their key with no maker and no OpenFOAM version)."""
    found: dict[str, tuple[SectionCase, list[str]]] = {}
    for group, case in record_groups():
        same = case.key_of(maker=0, openfoam="")
        names = found.setdefault(same, (case, []))[1]
        if group not in names:
            names.append(group)
    return tuple((case, tuple(names)) for case, names in found.values())


RECORD = _record()
"""Each case of the record (no repeat) with its groups."""
RECORD_CASES: tuple[SectionCase, ...] = tuple(case for case, _ in RECORD)
"""The cases of the record (spec section 6): 44 cases."""


def unique_cases(openfoam: str) -> list[tuple[SectionCase, str, list[str]]]:
    """Each case of `RECORD` with its key for the OpenFOAM version `openfoam` and its groups."""
    return [(case, case.key_of(maker=_maker(), openfoam=openfoam), list(groups))
            for case, groups in RECORD]


def _maker() -> int:
    import hydrosandbox_cfd  # pyright: ignore[reportMissingImports]

    return int(hydrosandbox_cfd.MAKER_VERSION)


def write_cases(entries: Sequence[tuple[SectionCase, str, list[str]]], openfoam: str,
                data: Path) -> Path:
    """Write `cases.json`: the maker version, the OpenFOAM version and, for each case, its key,
    its values (`SectionCase.as_dict`) and its groups."""
    doc = {"maker": _maker(), "openfoam": openfoam,
           "cases": [{"key": key, "groups": groups, "case": case.as_dict()}
                     for case, key, groups in entries]}
    data.mkdir(parents=True, exist_ok=True)
    path = data / CASES_FILE
    path.write_text(json.dumps(doc, indent=1) + "\n")
    return path


def kept_key(path: Path) -> str | None:
    """The key in a kept result, or None when the file does not read."""
    try:
        return str(json.loads(path.read_text())["key"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def read_failed(data: Path) -> dict[str, str]:
    """The cases whose runner stopped with an error: key -> the first line of the error."""
    path = data / FAILED_FILE
    return dict(json.loads(path.read_text())) if path.is_file() else {}


def write_failed(data: Path, failed: dict[str, str], keys: Sequence[str]) -> None:
    """Write `failed.json` (only the keys of the record), or delete it when no case failed."""
    path = data / FAILED_FILE
    failed = {k: v for k, v in failed.items() if k in keys}
    if failed:
        path.write_text(json.dumps(failed, indent=1) + "\n")
    else:
        path.unlink(missing_ok=True)


def move_old_results(data: Path, keys: Sequence[str]) -> list[Path]:
    """Move each kept result whose key is not in `keys` to `data/old/` (git-ignored) and print
    it. A kept result is never deleted: a new OpenFOAM build changes every key."""
    moved = []
    for p in sorted(data.glob("*.json")):
        if p.name in (CASES_FILE, RECORD_FILE, FAILED_FILE) or p.stem in keys:
            continue
        (data / OLD_FOLDER).mkdir(exist_ok=True)
        target = data / OLD_FOLDER / p.name
        n = 1
        while target.exists():
            target = data / OLD_FOLDER / f"{p.stem}.{n}.json"
            n += 1
        p.rename(target)
        print(f"old result moved: {p.name} -> {target} (its key is not in {CASES_FILE})")
        moved.append(target)
    return moved


def task_folder(work: Path, keys: Sequence[str]) -> Path:
    """The task folder of a set of cases: one folder for each set, so `submit` never sees a task
    of other cases, and a set that stops is found again."""
    digest = hashlib.sha256(" ".join(sorted(keys)).encode()).hexdigest()[:12]
    return work / f"task-{digest}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--work", type=Path, help="the folder of the case folders "
                        "(outside the repository)")
    parser.add_argument("--only", action="append", default=[], metavar="KEY",
                        help="run only this case (give it one time or more)")
    parser.add_argument("--cores", type=int, default=12, help="cases at the same time, 1 to 12")
    parser.add_argument("--list", action="store_true",
                        help="write cases.json, print the cases and run nothing")
    parser.add_argument("--data", type=Path, default=DATA, help="the folder of the kept results")
    args = parser.parse_args(argv)

    openfoam = openfoam_version()
    entries = unique_cases(openfoam)
    keys = [key for _, key, _ in entries]
    # All the arguments are checked before a file changes.
    on = None
    if not args.list:
        unknown = sorted(set(args.only) - set(keys))
        if unknown:
            print(f"--only: no case has the key {', '.join(unknown)}", file=sys.stderr)
            return 2
        if args.work is None:
            print("give --work FOLDER (outside the repository)", file=sys.stderr)
            return 2
        try:
            on = Local(cores=args.cores)
        except ValueError as exc:
            print(f"--cores: {exc}", file=sys.stderr)
            return 2

    path = write_cases(entries, openfoam, args.data)
    print(f"{len(entries)} cases, {path}")
    kept = {key for key in keys if kept_key(args.data / f"{key}.json") == key}
    for i, (case, key, groups) in enumerate(entries):
        state = "kept" if key in kept else "to run"
        print(f"{i:2d} {key} {state:6s} {case.label} hinge {case.hinge:g} incidence "
              f"{case.alpha_deg:g} flap {case.flap_deg:g} Re {case.re:.3g} f {case.f:.4g} "
              f"radius {case.radius_c:g} ({', '.join(groups)})")
    if args.list or on is None:
        return 0
    move_old_results(args.data, keys)
    todo = [(case, key) for case, key, _ in entries
            if key not in kept and (not args.only or key in args.only)]
    if not todo:
        print("all cases to run have a kept result")
        return 0

    folder = task_folder(args.work.expanduser().resolve(), [key for _, key in todo])
    print(f"{len(todo)} cases to run in {folder}", flush=True)
    task = submit([case for case, _ in todo], on=on, work=folder)
    try:
        task.wait()
    finally:
        # Each case with a result is kept, also when another case failed or the run stopped. A
        # case whose runner stopped with an error goes to `failed.json` (key and reason), so the
        # test sees a failure and not a case that did not run.
        failed = read_failed(args.data)
        count = 0
        for (case, key), folder, outcome in zip(todo, task.folders, task.outcomes(), strict=True):
            if not isinstance(outcome, CaseFailed):
                assert isinstance(outcome, CaseResult)  # this set has no cavitating case
                (args.data / f"{outcome.key}.json").write_text(outcome.to_json() + "\n")
                failed.pop(outcome.key, None)
                value = "no value" if outcome.value is None else f"ch_f {outcome.value.ch_f:.6g}"
                print(f"kept {outcome.key}: {outcome.convergence}, {value}, "
                      f"{outcome.wall_s:.0f} s")
                continue
            count += 1
            print(f"no result: {case.label} incidence {case.alpha_deg:g} flap "
                  f"{case.flap_deg:g}: {outcome.reason}", file=sys.stderr)
            if (folder / ERROR).is_file() and outcome.reason != STOPPED:
                failed[key] = outcome.reason
        write_failed(args.data, failed, keys)
    return 1 if count else 0


if __name__ == "__main__":
    raise SystemExit(main())
